# Ansible Role linuxfabrik.lfops.uptimerobot

This role applies a declarative UptimeRobot configuration (alert contacts, maintenance windows, monitors, third-party providers and public status pages) against an [UptimeRobot](https://uptimerobot.com/) account.

UptimeRobot is a hosted uptime-monitoring service. You configure *monitors* (HTTP / keyword / port / ping / heartbeat checks), wire them up to *alert contacts* (email, SMS, webhook, Slack, ...), schedule *maintenance windows* during which alerts are suppressed, and optionally publish a *public status page* (PSP) that aggregates a set of monitors. Everything lives in UptimeRobot's cloud; there is no agent on your hosts.


*Available since LFOps `6.0.2`.*


## How the Role Behaves

The role does not deploy any software on the target hosts. It runs on the Ansible controller, talks to the UptimeRobot HTTP API, and brings the account into the desired state. Run it on `localhost` (or any host that has outbound HTTPS to `api.uptimerobot.com`).

The role works with six concepts that map 1:1 to UptimeRobot's data model and to one Ansible CRUD module each (plus a parallel set of read-only `*_info` modules — see the migration section below):

* **Monitor** (`linuxfabrik.lfops.uptimerobot_monitor`) — a single check (URL, host, heartbeat). Carries its own interval, timeout, HTTP method, optional auth, optional keyword search, and references to alert contacts and maintenance windows.
* **Maintenance window** (`linuxfabrik.lfops.uptimerobot_mwindow`) — a recurring or one-off time slot in which monitors that reference it stop alerting. `daily`, `weekly`, `monthly`, or `once`.
* **Provider** (`linuxfabrik.lfops.uptimerobot_provider`) — a third-party provider such as Cloudflare, GitHub or Hetzner, whose status page UptimeRobot tracks. Alerts when the provider reports an outage, optionally only for the components in use. How many providers an account may track depends on the plan.
* **Public Status Page / PSP** (`linuxfabrik.lfops.uptimerobot_psp`) — a public web page that shows the current state of a hand-picked subset of monitors. Optional custom domain, optional password.
* **Alert contact** (`linuxfabrik.lfops.uptimerobot_alert_contact`) — a notification target (email address, SMS number, webhook, ...). E-mail contacts and webhooks can be created and changed, every other contact of the user the API key belongs to can be deleted. The contacts of the team are managed in the UptimeRobot web UI.
* **Account** (`linuxfabrik.lfops.uptimerobot_account_info`) — read-only. Returns account-level facts (email, number and limit of monitors and third-party providers, SMS credits, subscription).

The role chains the five CRUD modules in the right order: alert contacts and maintenance windows first, then monitors (which reference both by name), then providers, finally PSPs (which reference monitors by name).

At the end of a run the role reports what it finds in the account but not in the inventory. It only reports and never changes or deletes anything on its own:

* Monitors that exist at UptimeRobot but are missing in `uptimerobot__monitors`. If several inventories share one UptimeRobot account, give each a `prefix` in `uptimerobot__monitor_defaults`: the report then only covers the monitors whose name starts with that prefix. To get rid of a reported monitor, add it to the inventory, with `state: 'absent'` if it is to be deleted.
* Maintenance windows that no monitor uses. This is only reported by an inventory that manages maintenance windows, that is, one with a non-empty `uptimerobot__mwindows`.

All modules use UptimeRobot API v3 (JSON, API key as bearer token), which is described at <https://uptimerobot.com/api/v3/>. What the API expects stays local to `plugins/module_utils/uptimerobot.py` and does not show in the role's variables or task layout.


### API Limits and Wire-Format Quirks

UptimeRobot's API has a few sharp edges that are useful to know up front. The modules absorb most of them, but the limits affect playbook design.

* **Rate limits** are per API key:
    * Free plan: 10 requests/minute.
    * Pro plan: `monitor_limit × 2` requests/minute, capped at 5000/min.
    * On HTTP 429 the response carries `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset` and `Retry-After`. The wrapper sleeps for `Retry-After` (capped at 60s) and retries once; a second 429 fails the task with the rate-limit headers in the message. For inventories with hundreds of monitors, run the role serially (no `serial:` / no `forks` against `localhost`) and consider a Pro key.
* **Pagination**: lists come in pages. The wrapper pages through automatically.
* **`custom_http_headers`** is sent as a JSON object. Pass it as a dict in the inventory or as a JSON object string; anything else fails the task. An empty dict removes the headers from the monitor.
* **`accepted_statuscodes`** lists the HTTP status codes that count as up, as codes, inclusive ranges or classes, e.g. `['200-299', '401']` or `['2xx', '401']`. Every other code counts as down. UptimeRobot only knows a fixed set of codes (for example 200 to 208 and 226, but not 209 to 225) and whole classes. A range is therefore sent as the known codes it covers, or as the class if it covers all of them; an item that matches no known code fails the task.
* **`http_password`** is compared against the monitor like any other option. It is never returned by a module or shown in a diff, and the on-disk cache holds a digest instead of the password.
* **Pausing** is not a property of a monitor but an action. `status: 'paused'` on a monitor that does not exist yet creates it and pauses it right away, so it might run one check in between.
* **Empty lists** in `alert_contacts`, `mwindows` and `tags` detach everything, an empty `custom_http_headers` dict removes all headers. Leaving the key out keeps what the monitor has.
* **Old monitors** can report a `=` in their name or URL as `&#061;`. The module decodes it, so such a monitor is found and does not show up as changed.
* **Maintenance window times** are in the time zone of the UptimeRobot account, not in UTC. The role compares the whole schedule of a window (type, days, start time, duration), so a window whose start time was stored wrongly is corrected.
* **PSP `password` and `sort`** are not reported by UptimeRobot. A non-empty `password` is therefore sent on every run and shows up as changed; leave it out to keep the password a page has. `sort` is applied when the page is created and whenever another option changes it.
* **PSP `monitors`**: a page created without `monitors` shows no monitor. `all_monitors: true` shows every monitor of the account.
* **Alert contacts**: the address of an e-mail contact and the type of a contact cannot be changed afterwards, and a webhook cannot be paused. UptimeRobot allows neither two e-mail contacts with the same address nor two webhooks with the same URL.
* **Monitor `type` is immutable** — UptimeRobot will not change a monitor's type after creation. Recreate the monitor (`state: 'absent'` then `state: 'present'`) if you need to switch.


### Performance / Caching

To keep the per-item API cost down when the role loops a CRUD module over a long list, `module_utils.uptimerobot` writes the lists of monitors, maintenance windows, alert contacts and public status pages to a short-lived on-disk cache under `~/.cache/ansible-uptimerobot/` with a 60-second TTL. Cache files are mode `0600` because they hold the full resource list returned by the API.

* **Read calls** check the cache first; a hit replaces the (paginated) HTTP request entirely.
* **Mutating calls** drop the cached lists they touch, so the next read sees the post-write state.
* **UptimeRobot itself** answers its lists from a cache of its own for 60 seconds. The modules notice a cached answer and ask again, so a monitor, window, contact or page created or changed a moment ago is seen right away.
* Cache files are per-engineer (the path is in your `$HOME`), so different engineers running against the same UptimeRobot account don't share state.
* If you need to force a fresh read, delete the directory:

    ```
    rm -rf ~/.cache/ansible-uptimerobot/
    ```

Typical impact: a `--check` run over 56 monitors goes from 56 times the list of monitors, alert contacts and maintenance windows to one of each (the rest hit cache). Idempotent re-runs of the same playbook within a minute are nearly free.


## Requirements

* An UptimeRobot account.
* An UptimeRobot API key with write access (account-wide). Pass it via `uptimerobot__api_key`, via `uptimerobot__api_key_file` (default `~/.uptimerobot`), or via the `UPTIMEROBOT_API_KEY` environment variable. The modules try those three sources in that order.
* Outbound HTTPS from the controller to `https://api.uptimerobot.com/`.


## Tags

`uptimerobot`

* Runs everything: alert contacts, then maintenance windows, then monitors, then providers, then public status pages.
* Triggers: none.

`uptimerobot:mwindows`

* Apply maintenance windows only.

`uptimerobot:monitors`

* Apply monitors only. Alert contacts and maintenance windows referenced by name must already exist.

`uptimerobot:providers`

* Apply providers only.

`uptimerobot:psps`

* Apply public status pages only. Monitors referenced by name must already exist.

`uptimerobot:alert_contacts`

* Apply alert contacts only.

`uptimerobot:report`

* Only report the monitors missing in the inventory and the maintenance windows no monitor uses.


## Optional Role Variables

`uptimerobot__alert_contacts`

* List of alert contacts to manage. E-mail contacts and webhooks can be created and changed, every other contact of the user the API key belongs to can only be deleted. The contacts of the team are managed in the UptimeRobot web UI.
* Type: List of dictionaries.
* Default: `[]`

* Subkeys:

    * `friendly_name`:

        * Mandatory unless `id` is given. Display name of the contact, which identifies it.
        * Type: String.

    * `id`:

        * Optional. Numeric ID of the contact. Takes precedence over `friendly_name`, which then renames the contact.
        * Type: Number.

    * `type`:

        * Mandatory on create. `'email'` or `'webhook'`.
        * Type: String.

    * `value`:

        * Mandatory on create. The e-mail address or the URL to notify.
        * Type: String.

    * `notify_on`:

        * Optional. The events the contact is notified about: `'up_and_down'`, `'down'`, `'up'` or `'none'`.
        * Type: String.

    * `ssl_expiration_reminder`:

        * Optional. Whether the contact is reminded of expiring TLS certificates and domains.
        * Type: Bool.

    * `status`:

        * Optional. `'active'` or `'paused'`. E-mail contacts only.
        * Type: String.

    * `post_value`:

        * Optional. What a webhook sends, as a JSON object.
        * Type: Dictionary or string.

    * `send_as_json`, `send_as_post_parameters`, `send_as_query_string`:

        * Optional. How a webhook sends its data.
        * Type: Bool.

    * `custom_http_headers`:

        * Optional. HTTP headers a webhook sends along.
        * Type: Dictionary.

    * `state`:

        * Optional. `'present'` or `'absent'`.
        * Type: String.
        * Default: `'present'`

`uptimerobot__api_key`

* UptimeRobot API key. If empty, the modules fall back to `uptimerobot__api_key_file` and finally to the `UPTIMEROBOT_API_KEY` environment variable. The Bitwarden lookup plugin (`linuxfabrik.lfops.bitwarden_item`) is the recommended way to populate this in production inventories.
* Type: String.
* Default: `''`

`uptimerobot__api_key_file`

* Path to a file containing the API key. Convenient for workstation use.
* Type: String.
* Default: `''` (the modules then probe `~/.uptimerobot`).

`uptimerobot__monitor_defaults`

* Options that apply to every monitor in `uptimerobot__monitors` that does not set them itself, to keep the list of monitors short. Takes every subkey of `uptimerobot__monitors` except `friendly_name`. A value is replaced as a whole: a monitor with its own `mwindows` list gets only those windows, and `mwindows: []` gives it none.
* Type: Dictionary.
* Default: `{}`

`uptimerobot__monitors`

* List of monitors to manage. The role synthesises each monitor's `friendly_name` as `'<prefix> <url-without-protocol>'` (a Linuxfabrik convention to keep monitor names self-documenting and groupable). To use a literal name instead, pass `friendly_name` directly.
* Type: List of dictionaries.
* Default: `[]`

* Subkeys (anything accepted by `linuxfabrik.lfops.uptimerobot_monitor` is honoured):

    * `prefix`:

        * Optional. Customer / project / inventory prefix that gets prepended to the synthesised `friendly_name`. To keep names readable, the prefix is collapsed when the URL host already starts with it (e.g. `prefix: '001'` plus URL `https://001-app.example.com/login` becomes friendly_name `001-app.example.com/login` instead of `001 001-app.example.com/login`). Without a prefix, the name is the URL without the protocol. Usually set once in `uptimerobot__monitor_defaults`.
        * Type: String.

    * `url`:

        * Mandatory. URL or host or heartbeat token to monitor. Has to be unique across all your monitors.
        * Type: String.

    * `friendly_name`:

        * Optional. Takes precedence over the synthesised name.
        * Type: String.

    * `type`:

        * Optional. `'http'` (default), `'keyw'` (keyword check), `'ping'` (ICMP), `'port'` (TCP port), `'beat'` (heartbeat). Only honoured on create — UptimeRobot does not allow changing the type after creation.
        * Type: String.

    * `sub_type`:

        * Optional. For `type: 'port'`: which protocol/port preset (`'http'`, `'https'`, `'ftp'`, `'smtp'`, `'pop3'`, `'imap'`, `'custom'`). A preset stands for its port (80, 443, 21, 25, 110, 143), `'custom'` means "use the explicit `port` value". UptimeRobot does not keep the preset itself, so the role compares and changes it through the port.
        * Type: String.

    * `port`:

        * Optional. TCP port for `type: 'port'`. Required on create unless `sub_type` names a preset, and takes precedence over the port of any `sub_type`.
        * Type: Number.

    * `port_alert_condition`:

        * Optional. For `type: 'port'`: `'closed'` alerts when the port does not answer, `'open'` alerts when it does. A port monitor is created with `'closed'` unless told otherwise.
        * Type: String.

    * `keyword_type` / `keyword_case_type` / `keyword_value`:

        * Optional. For `type: 'keyw'`. `keyword_type` is `'exist'` (alert when keyword is present) or `'notex'` (alert when keyword is missing). `keyword_case_type` is `'cs'` or `'ci'`; a keyword monitor is created with `'cs'` unless told otherwise. `keyword_value` is the literal string searched for in the response body. `keyword_type` and `keyword_value` are required when creating a keyword monitor.
        * Type: String.

    * `interval`:

        * Optional. Check interval in seconds. UptimeRobot enforces a per-plan minimum. A monitor is created with `300` unless told otherwise.
        * Type: Number.

    * `timeout`:

        * Optional. Per-check timeout in seconds, at most `60`. Not used by `type: 'beat'`. A monitor is created with `30` unless told otherwise.
        * Type: Number.

    * `grace_period`:

        * Optional. For `type: 'beat'`: seconds to wait past the expected heartbeat before alerting.
        * Type: Number.

    * `status`:

        * Optional. `'up'` resumes the monitor, `'paused'` pauses it. A monitor created with `'paused'` is paused right after its creation.
        * Type: String.

    * `http_method`:

        * Optional. HTTP method for HTTP(S) monitors (`'get'`, `'head'`, `'post'`, `'put'`, `'patch'`, `'delete'`, `'options'`). UptimeRobot uses `'head'` unless told otherwise.
        * Type: String.

    * `http_username` / `http_password` / `http_auth_type`:

        * Optional. Auth credentials for HTTP(S) monitors. `http_auth_type` is `'basic'`, `'bearer'`, `'digest'` or `'none'`.
        * Type: String.

    * `post_type` / `post_value`:

        * Optional. Request body payload for `POST` / `PUT` / `PATCH` checks. `post_type` is `'key-value'` or `'raw data'`, which is sent as JSON. A `post_value` that holds a JSON object or array is sent as such.
        * Type: String.

    * `custom_http_headers`:

        * Optional. Extra HTTP headers. Pass a dict or a JSON object string. The headers are replaced as a whole.
        * Type: Dict / String.

    * `accepted_statuscodes`:

        * Optional. HTTP status codes that count as up, as codes (`'401'`), inclusive ranges (`'200-299'`) or classes (`'2xx'`). Every other code counts as down. Without it, UptimeRobot treats 2xx and 3xx codes as up.
        * Type: List of strings.

    * `ignore_ssl_errors`:

        * Optional. If `true`, accept invalid / self-signed TLS certificates.
        * Type: Bool.

    * `ssl_expiration_reminder`:

        * Optional. Whether UptimeRobot notifies when the TLS certificate is about to expire.
        * Type: Bool.

    * `domain_expiration_reminder`:

        * Optional. Whether UptimeRobot notifies when the domain is about to expire.
        * Type: Bool.

    * `follow_redirects`:

        * Optional. Whether the check follows HTTP redirects.
        * Type: Bool.

    * `ssl_expiration_period_days`:

        * Optional. Days before the expiry of the TLS certificate on which UptimeRobot notifies, at most 10 values from `0` to `365`. UptimeRobot only notifies while `ssl_expiration_reminder` is on. Only for `type: 'http'` and `'keyw'`. The list is replaced on every run; an empty list returns to the days UptimeRobot notifies on by itself.
        * Type: List of numbers.

    * `application_error_retries`:

        * Optional. How often UptimeRobot repeats a check that was answered with an HTTP 4xx or 5xx status before the monitor counts as down, from `0` to `3`. Only for `type: 'http'` and `'keyw'`. UptimeRobot repeats it 3 times unless told otherwise.
        * Type: Number.

    * `ip_version`:

        * Optional. IP version the check uses: `'ipv4'`, `'ipv6'` or `'any'`, which prefers IPv4 and falls back to IPv6 and is what UptimeRobot does unless told otherwise. Not for `type: 'beat'`.
        * Type: String.

    * `regions`:

        * Optional. Regions the monitor is checked from: `'na'` (North America), `'eu'` (Europe), `'as'` (Asia), `'oc'` (Oceania). Without it, UptimeRobot picks the region when it creates the monitor and keeps it. The list is replaced on every run and needs at least one region. Whether a region can be chosen, and more than one of them, depends on the plan of the account. Usually set once in `uptimerobot__monitor_defaults`, for example where a firewall only lets one region in.
        * Type: List of strings.

    * `response_time_threshold`:

        * Optional. Response time from which on UptimeRobot alerts about a slow response, in milliseconds from `1` to `60000`. It applies to every region of the monitor. `'auto'` lets UptimeRobot learn the threshold from the response times of the monitor, which takes 7 days on a monitor without history. `'off'` or `0` removes it. A monitor is created without a threshold unless told otherwise.
        * Type: Number / String.

    * `custom_fields`:

        * Optional. Key-value metadata of the monitor, at most 20 keys. The fields are replaced as a whole; an empty dict removes all of them. Needs a paid plan.
        * Type: Dict.

    * `tags`:

        * Optional. Tags of the monitor. UptimeRobot creates a missing tag. The list is replaced on every run.
        * Type: List of strings.

    * `group`:

        * Optional. Name of an existing monitor group to put the monitor into. An empty string takes it out of its group.
        * Type: String.

    * `alert_contacts`:

        * Optional. Existing alert contacts to notify, each given as its friendly name. A monitor is created without contacts unless told otherwise. An item may also be a `{friendly_name | id, threshold, recurrence}` dict, whose `threshold` and `recurrence` then override `alert_threshold` and `alert_recurrence` for that contact.
        * Type: List of strings or dictionaries.

    * `alert_recurrence`:

        * Optional. Re-alert interval in minutes for the `alert_contacts` (0 = no recurrence).
        * Type: Number.
        * Default: `0`

    * `alert_threshold`:

        * Optional. Alert delay in minutes for the `alert_contacts` (0 = immediately).
        * Type: Number.
        * Default: `0`

    * `mwindows`:

        * Optional. Existing maintenance windows during which the monitor does not alert, each given as its friendly name. An item may also be a `{friendly_name | id}` dict.
        * Type: List of strings or dictionaries.

    * `state`:

        * Optional. `'present'` (default) creates or updates the monitor; `'absent'` deletes it.
        * Type: String.

`uptimerobot__mwindows`

* List of maintenance windows to manage. The role synthesises each window's `friendly_name` as `'<type> [<value>] <start_time>-<end_time>'` (e.g. `weekly mon 03:30-05:30`). Pass `friendly_name` to override. With a synthesised name, a changed schedule changes the name and therefore creates a new window next to the old one; with a `friendly_name`, the schedule of the window is changed in place.
* Type: List of dictionaries.
* Default: `[]`

* Subkeys:

    * `type`:

        * Mandatory on create. Recurrence type: `'once'`, `'daily'`, `'weekly'`, `'monthly'`.
        * Type: String.

    * `value`:

        * For `type: 'weekly'`: day-of-week (`'mon'`..`'sun'`), several joined by a dash (`'mon-wed-fri'`).
        * For `type: 'monthly'`: day-of-month (`'1'`..`'31'`, `'-1'` for the last day), several joined by a dash (`'1-15'`).
        * Otherwise: unused.
        * Type: String.

    * `start_time`:

        * Mandatory on create. For `type: 'once'`: `'YYYY-MM-DD HH:MM'`. For `type: 'daily'` / `'weekly'` / `'monthly'`: `'HH:MM'`. In the time zone of the UptimeRobot account.
        * Type: String.

    * `end_time`:

        * Optional. `'HH:MM'`. Used together with `start_time` to compute `duration`. You can give either `end_time` or `duration`, not both.
        * Type: String.

    * `duration`:

        * Optional. Window duration in minutes.
        * Type: Number.

    * `status`:

        * Optional. `'active'` or `'paused'`. A window created with `'paused'` is paused right after its creation.
        * Type: String.

    * `friendly_name`:

        * Optional. Overrides the synthesised name.
        * Type: String.

    * `state`:

        * Optional. `'present'` (default) or `'absent'`.
        * Type: String.

`uptimerobot__providers`

* List of third-party providers whose status page UptimeRobot tracks. UptimeRobot alerts the given alert contacts when the provider reports an outage. There is one entry per provider, and UptimeRobot names the monitor after the provider. Unlike a monitor, a provider has no interval, cannot be paused and cannot be assigned to a maintenance window.
* Type: List of dictionaries.
* Default: `[]`

* Subkeys:

    * `name`:

        * Mandatory. Name of the provider as listed in the UptimeRobot catalog, for example `'Cloudflare'`. If no provider has this name, the run fails and lists the catalog entries that come close.
        * Type: String.

    * `components`:

        * Optional. Parts of the provider to track, so that an incident elsewhere does not alert. Each item is the name of a component as shown on the status page of the provider. A component that has children stands for itself and all of its children. If a name occurs more than once, give its parent as well, separated by ` > `, for example `'CH-DK-2 > Compute'`. If a name does not match, the run fails and lists the components of the provider. An empty list tracks the whole provider.
        * Type: List of strings.
        * Default: the whole provider

    * `severity`:

        * Optional. Which incidents alert: `'all'`, `'major'` (major outages only) or `'none'`.
        * Type: String.
        * Default: `'all'`

    * `incremental_updates`:

        * Optional. Whether to also alert on each update the provider posts to an incident that already alerted.
        * Type: Bool.
        * Default: `false`

    * `maintenance_notifications`:

        * Optional. Whether to alert on maintenance the provider announces.
        * Type: Bool.
        * Default: `true`

    * `alert_contacts`:

        * Optional. Alert contacts to notify, in the same form as for a monitor.
        * Type: List.
        * Default: none

    * `alert_threshold`:

        * Optional. Minutes to wait before alerting, for every alert contact that does not set its own `threshold`.
        * Type: Number.
        * Default: `0`

    * `alert_recurrence`:

        * Optional. Minutes after which the alert is repeated, for every alert contact that does not set its own `recurrence`.
        * Type: Number.
        * Default: `0`

    * `state`:

        * Optional. `'present'` or `'absent'`.
        * Type: String.
        * Default: `'present'`

`uptimerobot__psps`

* List of public status pages to manage. Identified by `friendly_name`.
* Type: List of dictionaries.
* Default: `[]`

* Subkeys:

    * `friendly_name`:

        * Mandatory.
        * Type: String.

    * `monitors`:

        * Optional. Existing monitors to show, each given as its friendly name or as a `{friendly_name | id}` dict. An empty list removes all monitors from the page.
        * Type: List.

    * `all_monitors`:

        * Optional. If `true`, the page shows every monitor of the account, including those created later. Not together with `monitors`.
        * Type: Bool.

    * `custom_domain` / `custom_url`:

        * Optional. Custom domain to host the status page (e.g. `'status.example.com'`). `custom_url` is an alias for compatibility with older inventories. An empty string removes the domain.
        * Type: String.

    * `password`:

        * Optional. Password-protect the page. An empty string removes the protection.
        * Type: String.

    * `sort`:

        * Optional. Sort order of the listed monitors: `'a-z'`, `'z-a'`, `'up-down-paused'`, `'down-up-paused'`.
        * Type: String.

    * `hide_url_links`:

        * Optional. If `true`, the page does not show the "Powered by UptimeRobot" link.
        * Type: Bool.

    * `status`:

        * Optional. `'active'` or `'paused'`. A page created with `'paused'` is paused right after its creation.
        * Type: String.

    * `state`:

        * Optional. `'present'` (default) or `'absent'`.
        * Type: String.

`uptimerobot__report_drift`

* Whether the role reports the monitors missing in the inventory and the maintenance windows no monitor uses at the end of a run.
* Type: Bool.
* Default: `true`


## Example Inventory

A complete `group_vars/lfops_uptimerobot.yml` covering all five lists:

```yaml
uptimerobot__api_key: "{{ lookup('linuxfabrik.lfops.bitwarden_item', {
    'hostname': 'uptimerobot.com',
    'purpose': 'API key',
    'username': 'main',
    'collection_id': lfops__bitwarden_collection_id,
    'organization_id': lfops__bitwarden_organization_id,
  })['password'] }}"

# alternatively, point at a file holding the key instead of setting it inline
# uptimerobot__api_key_file: '~/.uptimerobot'

uptimerobot__mwindows:
  - type: 'weekly'
    value: 'mon'
    start_time: '03:30'
    end_time: '05:30'
    status: 'active'
    state: 'present'
  - type: 'daily'
    start_time: '21:22'
    end_time: '21:32'
    status: 'active'
    state: 'present'

# what most monitors have in common
uptimerobot__monitor_defaults:
  prefix: '001'
  interval: 60
  http_method: 'get'
  alert_contacts:
    - 'monitoring@example.com'
  alert_threshold: 1
  mwindows:
    - 'weekly mon 03:30-05:30'
  # the firewall only lets requests from Europe in
  regions:
    - 'eu'

uptimerobot__monitors:
  - url: 'https://www.example.com/index.php/login'

  - url: 'https://shop.example.com'
    interval: 300
    mwindows:
      - 'daily 21:22-21:32'
      - 'weekly mon 03:30-05:30'

  # only the Basic Auth prompt counts as up, a 200 would mean the area is public
  - url: 'https://protected.example.com'
    accepted_statuscodes:
      - '401'

  # third-party service, alerts during our maintenance window as well
  - url: 'https://status.example.org'
    mwindows: []

  - url: 'https://legacy.example.com'
    state: 'absent'

uptimerobot__providers:
  - name: 'GitHub'
    severity: 'major'
    alert_contacts:
      - 'monitoring@example.com'
    state: 'present'

  # only what is in use: one zone, plus the services that have no zone
  - name: 'Exoscale'
    components:
      - 'CH-DK-2 > Compute'
      - 'CH-DK-2 > Managed Private Networks'
      - 'Global'
    alert_contacts:
      - 'monitoring@example.com'
    state: 'present'

uptimerobot__psps:
  - friendly_name: 'Status - example.com'
    custom_domain: 'status.example.com'
    monitors:
      - '001 www.example.com/index.php/login'
    sort: 'a-z'
    status: 'active'
    state: 'present'

uptimerobot__alert_contacts:
  - friendly_name: 'monitoring@example.com'
    type: 'email'
    value: 'monitoring@example.com'
  - id: 7068316
    state: 'absent'
```


## Running the Role

The shipped playbook already targets `hosts: lfops_uptimerobot` internally, so put `localhost` (or wherever you keep your API key) into that group and run:

```bash
ansible-playbook --inventory path/to/inventory linuxfabrik.lfops.uptimerobot

# Only push maintenance windows:
ansible-playbook --inventory path/to/inventory linuxfabrik.lfops.uptimerobot --tags uptimerobot:mwindows

# Dry-run with per-resource diff output:
ansible-playbook --inventory path/to/inventory linuxfabrik.lfops.uptimerobot --check --diff
```

For ad-hoc / read-only queries against UptimeRobot, the modules can be invoked directly without the role -- either from the shell (one-shot) or from a playbook task. Both forms read the API key from `~/.uptimerobot` by default; pass `api_key_file=...` or `api_key=...` to override.

**Shell one-liners** (no inventory, no playbook -- the module runs against the implicit `localhost`):

```bash
# Account stats: monitor quota, SMS credits, plan / expiry
ansible localhost -m linuxfabrik.lfops.uptimerobot_account_info

# All monitors / one monitor / search prefix
ansible localhost -m linuxfabrik.lfops.uptimerobot_monitor_info
ansible localhost -m linuxfabrik.lfops.uptimerobot_monitor_info \
    -a 'friendly_name="001 www.example.com/index.php/login"'
ansible localhost -m linuxfabrik.lfops.uptimerobot_monitor_info -a 'search="001 "'

# Maintenance windows / alert contacts / public status pages
ansible localhost -m linuxfabrik.lfops.uptimerobot_mwindow_info
ansible localhost -m linuxfabrik.lfops.uptimerobot_alert_contact_info
ansible localhost -m linuxfabrik.lfops.uptimerobot_psp_info

# Pause one monitor (a CRUD call -- changed=true on first run, idempotent after)
ansible localhost -m linuxfabrik.lfops.uptimerobot_monitor \
    -a 'friendly_name="001 maintenance-mode.example.com" status=paused state=present'
```

The `[WARNING] No inventory was parsed, only implicit localhost is available` line you see in that mode is harmless -- the modules don't need a real inventory.

**Playbook task** (when the result needs to drive a downstream task, run on every host of a group, or chain through `register:` / `assert:`):

```yaml
- name: 'Check UptimeRobot account quota'
  linuxfabrik.lfops.uptimerobot_account_info:
  register: 'ur_account'
  delegate_to: 'localhost'

- name: 'Pause one monitor'
  linuxfabrik.lfops.uptimerobot_monitor:
    friendly_name: '001 maintenance-mode.example.com'
    status: 'paused'
    state: 'present'
  delegate_to: 'localhost'
```


## Read-Only Inspection

Each resource type has a parallel `*_info` module for read-only queries -- useful for ad-hoc inspection, dynamic inventories, or driving downstream tasks:

| Resource | Read-only module |
|---|---|
| Account | `linuxfabrik.lfops.uptimerobot_account_info` |
| Monitors | `linuxfabrik.lfops.uptimerobot_monitor_info` |
| Maintenance windows | `linuxfabrik.lfops.uptimerobot_mwindow_info` |
| Alert contacts | `linuxfabrik.lfops.uptimerobot_alert_contact_info` |
| Public status pages | `linuxfabrik.lfops.uptimerobot_psp_info` |

All info modules accept `friendly_name:` to filter to a single resource and (where supported by the API) `search:` for a server-side substring filter. Enum-style fields come back as labels (e.g. `http_method: 'get'`, `status: 'up'`), matching the user-facing parameter values you write in your inventory.

```yaml
- linuxfabrik.lfops.uptimerobot_monitor_info:
    friendly_name: '001 www.example.com'
  register: 'ur_monitor'

- ansible.builtin.debug:
    var: 'ur_monitor.monitors[0].interval'
```

To bulk-pause / -resume monitors or status pages, loop the matching CRUD module with `state: 'present'` over the result of the `*_info` module:

```yaml
- linuxfabrik.lfops.uptimerobot_psp_info:
  register: 'ur_psps'

- linuxfabrik.lfops.uptimerobot_psp:
    friendly_name: '{{ item.friendly_name }}'
    status: 'paused'   # or 'active' to resume
    state: 'present'
  loop: '{{ ur_psps.psps }}'
  loop_control:
    label: '{{ item.friendly_name }}'
```


## Troubleshooting

The CRUD modules emit verbose output through three channels — useful when iterating against a live API:

* **`module.log()`** lines go to syslog under the tag `ansible-linuxfabrik.lfops.uptimerobot_<resource>` (the full collection FQDN; that's the identifier Ansible uses when calling modules through a collection). They cover: API-key resolution source, lookup result (existing monitor / window / PSP found or not), every HTTP request (method and path plus the names of the fields sent, never their values), response status, diff field list.
* **`module.warn()`** is used on rate-limit retries (HTTP 429) so the playbook output shows how often the modules had to back off.
* The **`debug`** key in every module's return value carries a structured summary (`operation`, `friendly_name`, resource id, `diff_fields` or `sent_keys`).

### Tailing the syslog channel

The syslog tag is `ansible-linuxfabrik.lfops.uptimerobot_<resource>` (one tag per resource type). On a controller running systemd / journald:

```
# Live tail while a playbook runs:
journalctl --identifier ansible-linuxfabrik.lfops.uptimerobot_monitor --follow

# Everything from the last run, all UR resources at once:
journalctl --since '5 minutes ago' \
    --identifier ansible-linuxfabrik.lfops.uptimerobot_account_info \
    --identifier ansible-linuxfabrik.lfops.uptimerobot_alert_contact \
    --identifier ansible-linuxfabrik.lfops.uptimerobot_alert_contact_info \
    --identifier ansible-linuxfabrik.lfops.uptimerobot_monitor \
    --identifier ansible-linuxfabrik.lfops.uptimerobot_monitor_info \
    --identifier ansible-linuxfabrik.lfops.uptimerobot_mwindow \
    --identifier ansible-linuxfabrik.lfops.uptimerobot_mwindow_info \
    --identifier ansible-linuxfabrik.lfops.uptimerobot_psp \
    --identifier ansible-linuxfabrik.lfops.uptimerobot_psp_info
```

On a sysv / non-journald host, the same lines land in `/var/log/messages` (Red Hat-family) or `/var/log/syslog` (Debian-family). Filter with `grep ansible-uptimerobot_`.

The tag prefix is fixed in `module_utils/uptimerobot.py`; it does not change with `--verbose` and does not need any extra configuration on the controller.

### Reading the debug dict from the playbook side

Every CRUD and info module returns a `debug:` key alongside the resource payload. Capture it with `register:` and inspect it directly — much more compact than `-vvv`-level Ansible chatter:

```yaml
- linuxfabrik.lfops.uptimerobot_monitor:
    friendly_name: '001 www.example.com'
    url: 'https://www.example.com'
    type: 'http'
    interval: 30
    state: 'present'
  register: 'ur_result'

- ansible.builtin.debug:
    var: 'ur_result.debug'
```

Typical values you will see:

* `operation`: `'noop'`, `'create'`, `'create (check_mode)'`, `'update'`, `'update (check_mode)'`, `'delete'`, `'delete (check_mode)'`, `'list'`, `'read'`.
* `reason`: only set for `noop`, e.g. `'no diff'` or `'monitor not present'`.
* `friendly_name`, `monitor_id` / `mwindow_id` / `psp_id`: identifiers of the resource the module touched.
* `diff_fields`: list of field names that actually differ between current and desired state — what an `update` will send to the API, or what a `--check` `update (check_mode)` would send.
* `sent_keys`: list of field names included in a `create`'s body.
* `count`: number of items returned (info modules only).

Combined with `--check --diff`, the `debug` dict makes it cheap to investigate false-positive `changed: true` (typically a missing read-side translation or a desired-vs-current normalisation gap).


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
