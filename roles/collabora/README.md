# Ansible Role linuxfabrik.lfops.collabora

This role installs and configures either [Collabora Online Development Edition](https://www.collaboraonline.com/code/) or [Collabora Online Enterprise Edition](https://www.collaboraonline.com/collabora-online/). Note: To use Collabora Enterprise, you need an active [Collabora Subscription](https://www.collaboraonline.com/subscriptions/).


*Available since LFOps `2.0.0`.*


## How the Role Behaves

* `/etc/coolwsd/coolwsd.xml` is deployed from one template per maintenance release, for Collabora CODE and Collabora Enterprise alike: the first three parts of the installed version pick it, so 26.04.6.1 and 26.04.6.2 share the `26.04.6` template. Collabora does not follow semantic versioning, and a build within a maintenance release may change defaults and behaviour. The template follows the newest build, so keep hosts on the newest build of their maintenance release. The role keeps no backup copy of `coolwsd.xml` and removes the ones earlier runs left, since the file holds the DeepL key and the hash of the admin password.
* The service account `cool`, which the `coolwsd` package creates with `/bin/bash` on the Red Hat family, gets `/sbin/nologin` as its shell (on Debian and Ubuntu, the package already sets `/usr/sbin/nologin`), so no one logs in as `cool`, and Lynis does not report its application directory `/opt/cool` as a home directory with too open permissions (HOME-9304). To run a command as `cool`, use `sudo -u cool <command>` or `su --shell /bin/bash cool`.
* coolwsd logs to `/var/log/coolwsd/coolwsd.log` and rotates the file itself, daily and on every start, keeping the newest `collabora__logrotate` archives. It needs a directory of its own for that, since it runs as `cool` and cannot rename files in `/var/log`. The role removes `/etc/logrotate.d/coolwsd`, since coolwsd never reopens its log file and logrotate could only rotate it by restarting the service, which interrupts the open editing sessions.
* On Debian and Ubuntu, Collabora recommends `apt full-upgrade` for the update to a new release series (for example 25.04 to 26.04), since plain `apt upgrade` holds back packages whose update has to remove others.
* With `collabora__coolwsd_admin_console_login`, the role sets the login of the admin console and of the metrics endpoint `/cool/getMetrics`. `coolwsd.xml` holds the password only as a PBKDF2 hash (`admin_console.secure_password`, as `coolconfig set-admin-password` writes it). For the [collabora-stats](https://github.com/Linuxfabrik/monitoring-plugins/tree/main/check-plugins/collabora-stats) check plugin, the role also writes the password in plain text to `.collabora` in the home of the Icinga2 user (`/var/spool/icinga2/.collabora`, owner `icinga`, on the Red Hat family, `/var/lib/nagios/.collabora`, owner `nagios`, on Debian and Ubuntu, mode `0600`), but only where that home exists, so deploy the Icinga2 agent first. On Debian and Ubuntu, set the service variable `collabora_stats_password_file` to `/var/lib/nagios/.collabora`, and with another username than `admin` pass it to the plugin with `--username`. Without the variable, the admin console has no login and the file is removed.


## Dependent Roles

Any [LFOps playbook](https://github.com/Linuxfabrik/lfops/blob/main/playbooks/README.md) that installs this role runs these for you. Optional ones can be disabled via the playbook's skip variables.

* The official [Collabora CODE Repository](https://docs.fedoraproject.org/en-US/collabora_code/) must be enabled (role: [linuxfabrik.lfops.repo_collabora_code](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_collabora_code)).

These roles are not enabled by default; enable them via the playbook's skip variables if needed:

* The Collabora Enterprise repository can be enabled instead (role: [linuxfabrik.lfops.repo_collabora](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_collabora)).


## Requirements

Manual steps:

* Put a reverse proxy in front of coolwsd that terminates TLS (with the default `collabora__coolwsd_ssl_termination: true`) and forwards `/browser`, `/hosting/discovery`, `/hosting/capabilities`, the WebSockets `/cool/ws` (Collabora Online 26.04 and later) and `/cool/<document>/ws`, the rest of `/cool`, and the health checks `/livez` and `/readyz` (26.04.3 and later) to port 9980, as described in [Proxy settings](https://sdk.collaboraonline.com/docs/installation/Proxy_settings.html). On Apache httpd, set `AllowEncodedSlashes NoDecode` and keep `retry=0` on the `ProxyPass` lines. An example for a Nextcloud host is in [linuxfabrik.lfops.nextcloud](https://github.com/Linuxfabrik/lfops/tree/main/roles/nextcloud#connecting-collabora-online).
* Optional: `/livez` and `/readyz` need no authentication and name the checks that fail. Restrict them on the reverse proxy to the monitoring and load balancer hosts (`Require ip` on Apache httpd).
* Add `Disallow: /browser/*` to the `robots.txt` of the Collabora hostname.


## Tags

`collabora`

* Installs and configures either Collabora CODE or Collabora Enterprise.
* Triggers: coolwsd.service restart.

`collabora:configure`

* Deploys `/etc/coolwsd/coolwsd.xml`, creates the log directory `/var/log/coolwsd` and removes `/etc/logrotate.d/coolwsd`.
* Triggers: coolwsd.service restart.

`collabora:spell_check`

* Installs the language packages (spell checking, thesaurus, hyphenation).
* Triggers: none.

`collabora:state`

* Manages the state of the coolwsd systemd service.
* Triggers: none.


## Optional Role Variables

`collabora__coolwsd_admin_console_logging_metrics_fetch`

* Whether coolwsd logs every authenticated access to the metrics endpoint. A monitoring check every minute writes a log line every minute.
* Type: Bool.
* Default: `false`
* Deviates from the upstream default `true`: the collabora-stats check plugin fetches the metrics every minute, which would fill the log with one line per check.

`collabora__coolwsd_admin_console_login`

* The login of the admin console and of the metrics endpoint `/cool/getMetrics`, see "How the Role Behaves". Use `admin` as the username, the default of the collabora-stats check plugin.
* Type: Dictionary.
* Default: unset (the admin console has no login)
* Subkeys:

    * `password`:

        * Mandatory. Password.
        * Type: String.

    * `username`:

        * Mandatory. Username.
        * Type: String.

`collabora__coolwsd_allowed_languages__host_var` / `collabora__coolwsd_allowed_languages__group_var`

* List of dictionaries containing the supported languages of Writing Aids (spell checker, grammar checker, thesaurus, hyphenation) on this instance. Allowing too many has negative effect on startup performance.
* Type: List of dictionaries.
* Default:

    * `'de_AT'`
    * `'de_CH'`
    * `'de_DE'`
    * `'en_AU'`
    * `'en_CA'`
    * `'en_GB'`
    * `'en_US'`
    * `'fr'`
    * `'it_IT'`

* Subkeys:

    * `name`:

        * Mandatory. Name of the language.
        * Type: String.

    * `state`:

        * Optional. Either `present` or `absent`.
        * Type: String.
        * Default: `'present'`

`collabora__coolwsd_content_security_policy`

* List of CSP policy-directives. See https://w3.org/TR/CSP2.
* Type: List of strings.
* Default: `[]`

`collabora__coolwsd_deepl_api_url`

* URL for the deepl API. Only works if `collabora__coolwsd_deepl_enabled` is true.
* Type: String.
* Default: `'https://api-free.deepl.com/v2/translate'`

`collabora__coolwsd_deepl_auth_key`

* Auth Key generated by your deepl account. Only works if `collabora__coolwsd_deepl_enabled` is true.
* Type: String.
* Default: `''`

`collabora__coolwsd_deepl_enabled`

* If true, shows translate option as a menu entry in the compact view and as an icon in the tabbed view.
* Type: Bool.
* Default: `false`

`collabora__coolwsd_experimental_features`

* If experimental features should be enabled or not.
* Type: Bool.
* Default: `false`

`collabora__coolwsd_logging_file_enable`

* If coolwsd should write to a logfile or not.
* Type: Bool.
* Default: `true`

`collabora__coolwsd_lok_allow`

* Allowed hosts as an external data source inside edited files, used for example by inserted graphics (PostMessage Action_InsertGraphic), the =WEBSERVICE() function and external cell references. Each entry is a network in CIDR notation, which only matches URLs with an IP address as host, or a regular expression matched against the host of the URL. The WOPI hosts and the host a document was loaded from are always allowed; every other host is denied. From Collabora Online Enterprise 24.04.21, 25.04.15 and 26.04.6 and CODE 26.04.6 on, the post_allow hosts and private networks are not allowed implicitly.
* Type: List of strings.
* Default: `[]`

`collabora__coolwsd_out_of_focus_timeout_secs`

* The maximum number of seconds before dimming and stopping updates when the browser tab is no longer in focus.
* Type: Number.
* Default: `120`

`collabora__coolwsd_post_allow`

* List of client IP addresses to allow for POST(REST).
* Type: List of strings.
* Default: `[]`

`collabora__coolwsd_ssl_enable`

* Controls whether SSL encryption between coolwsd and the network is enabled (do not disable for production deployment).
* Type: Bool.
* Default: `false`

`collabora__coolwsd_ssl_settings_ca_file_path`

* Path to the ca file. Set this when coolwsd is SSL-terminating.
* Type: String.
* Default: `'/etc/coolwsd/ca-chain.cert.pem'`

`collabora__coolwsd_ssl_settings_cert_file_path`

* Path to the cert file. Set this when coolwsd is SSL-terminating.
* Type: String.
* Default: `'/etc/coolwsd/cert.pem'`

`collabora__coolwsd_ssl_settings_key_file_path`

* Path to the key file. Set this when coolwsd is SSL-terminating.
* Type: String.
* Default: `'/etc/coolwsd/key.pem'`

`collabora__coolwsd_ssl_settings_ssl_verification`

* Enable or disable SSL verification of hosts remote to coolwsd. If true SSL verification will be strict, otherwise certs of hosts will not be verified. This covers the connections coolwsd opens itself, above all the ones to the WOPI host (Nextcloud and the like) for reading and writing the documents, and along with them the remote configuration and font downloads and the allowed external data sources. It does not affect the certificate coolwsd presents to browsers, which is `collabora__coolwsd_ssl_enable` and `collabora__coolwsd_ssl_termination`.
* Type: Bool.
* Default: `true`
* Applies to every supported version except 24.04.4, whose `coolwsd.xml` has no such setting.

`collabora__coolwsd_ssl_termination`

* Enable if coolwsd is behind a SSL-terminating proxy and therefore should act as if its using https but actually receives http.
* Type: Bool.
* Default: `true`

`collabora__coolwsd_storage_wopi__host_var` / `collabora__coolwsd_storage_wopi__group_var`

* List of dictionaries containing regex pattern of hostname to allow access to the backend storage. Usually the hostname application that uses Collabora CODE, for example Nextcloud.
* Type: List of dictionaries.
* Default: `localhost`, which can be removed by setting it to `state: 'absent'`.

* Subkeys:

    * `name`:

        * Mandatory. Regex pattern of the hostname, without a scheme. The role prefixes it with `https://`, which coolwsd requires to parse the hostname out of the entry. The scheme is not used for matching, so it does not have to match how the WOPI host is actually reached.
        * Type: String.

    * `state`:

        * Optional. Either `present` or `absent`.
        * Type: String.
        * Default: `'present'`

`collabora__coolwsd_welcome_enable`

* Controls whether the welcome screen should be shown to the users on new install and updates.
* Type: Bool.
* Default: `false`
* Applies to the versions whose `coolwsd.xml` carries the `welcome.enable` option: CODE 24.04.7 to 24.04.10 and 26.04.2, Enterprise 24.04.13 to 24.04.21, 25.04.12 to 25.04.15 and 26.04.2 to 26.04.6. The other versions ship no such option and ignore the variable.

`collabora__language_packages__host_var` / `collabora__language_packages__group_var`

* A list of dictionaries containing additional packages to be installed for language support (spell checking, thesaurus, etc).
* Collabora also loads thesauri from the distribution's `mythes-*` packages and hyphenation patterns from its `hyphen-*` packages, and on RHEL 10 spell checking dictionaries from its `hunspell-*` packages, so these can be added here for languages or components Collabora does not ship, for example `mythes-el` for a Greek thesaurus on RHEL 8 and 9. On RHEL 8 and 9, `hunspell-*` installs into `/usr/share/myspell`, where Collabora does not look. Every language also has to be listed in `collabora__coolwsd_allowed_languages__*_var`.
* Type: List of dictionaries.
* Default: `collaboraoffice-dict` and `collaboraofficebasis` for de, en, fr, it

* Subkeys:

    * `name`:

        * Mandatory. Name of the package.
        * Type: String.

    * `state`:

        * Optional. Either `present` or `absent`.
        * Type: String.
        * Default: `'present'`

`collabora__logrotate`

* Number of rotated log files coolwsd keeps. coolwsd rotates `/var/log/coolwsd/coolwsd.log` daily and on every start, so frequent restarts shorten the history. At least `1`.
* Type: Number.
* Default: `{{ logrotate__rotate | d(14) }}`
* Deviates from the upstream default `10`: keeps the log history as long as that of the other LFOps roles.

`collabora__service_enabled`

* Enables or disables the coolwsd service, analogous to `systemctl enable/disable`.
* Type: Bool.
* Default: `true`

`collabora__service_state`

* Changes the state of the coolwsd service, analogous to `systemctl start/stop/restart/reload`.
* Type: String. One of `reloaded`, `restarted`, `started`, `stopped`.
* Default: `'started'` if `collabora__service_enabled` is `true`, else `'stopped'`

`collabora__use_code`

* Use Collabora CODE Edition instead of Collabora Enterprise Edition.
* Type: Bool.
* Default: `true`

Example:
```yaml
# optional
collabora__coolwsd_admin_console_logging_metrics_fetch: false
collabora__coolwsd_admin_console_login:
  username: 'admin'
  password: 'linuxfabrik'
collabora__coolwsd_allowed_languages__group_var: []
collabora__coolwsd_allowed_languages__host_var:
  - name: 'de_AT'
    state: 'present'
  - name: 'it_IT'
    state: 'present'
collabora__coolwsd_content_security_policy:
  - 'frame-ancestors https://office.example.com'
collabora__coolwsd_deepl_api_url: 'https://api-free.deepl.com/v2/translate'
collabora__coolwsd_deepl_auth_key: 'd3ca0484-915a-4214-80a5-b75f95238d9c:fx'
collabora__coolwsd_deepl_enabled: false
collabora__coolwsd_experimental_features: false
collabora__coolwsd_logging_file_enable: true
collabora__coolwsd_lok_allow: []
collabora__coolwsd_out_of_focus_timeout_secs: 120
collabora__coolwsd_post_allow: []
collabora__coolwsd_ssl_enable: false
collabora__coolwsd_ssl_settings_ca_file_path: '/etc/coolwsd/ca-chain.cert.pem'
collabora__coolwsd_ssl_settings_cert_file_path: '/etc/coolwsd/cert.pem'
collabora__coolwsd_ssl_settings_key_file_path: '/etc/coolwsd/key.pem'
collabora__coolwsd_ssl_settings_ssl_verification: true
collabora__coolwsd_ssl_termination: true
collabora__coolwsd_storage_wopi__group_var: []
collabora__coolwsd_storage_wopi__host_var:
  - name: 'cloud\.example\.com'
    state: 'present'
collabora__coolwsd_welcome_enable: true
collabora__language_packages__group_var: []
collabora__language_packages__host_var:
  - name: 'collaboraoffice-dict-de'
    state: 'absent'
  # el
  - name: 'collaboraoffice-dict-el'
    state: 'present'
  - name: 'collaboraofficebasis-el'
    state: 'present'
  # es
  - name: 'collaboraoffice-dict-es'
  - name: 'collaboraofficebasis-es'
collabora__logrotate: 7
collabora__service_enabled: true
collabora__service_state: 'started'
collabora__use_code: false
```


## Troubleshooting

**The run aborts with `Collabora CODE X.Y.Z is not supported by this role`**

* The enabled repository offers a Collabora version this role has no `coolwsd.xml` template for. Either pin the host to a supported version, or add the matching `roles/collabora/templates/etc/coolwsd/<version>-coolwsd-code.xml.j2` template (`<version>-coolwsd.xml.j2` for Collabora Enterprise) and list the version in `roles/collabora/vars/main.yml`.


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
