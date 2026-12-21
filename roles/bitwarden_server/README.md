# Ansible Role linuxfabrik.lfops.bitwarden_server

This role runs a self-hosted [Bitwarden](https://bitwarden.com/) server, the Standard deployment with Microsoft SQL Server Express, as rootless Podman containers of the upstream images `ghcr.io/bitwarden/*`. It replaces the upstream installer `bitwarden.sh`: the role generates the configuration that the installer would, and a timer keeps the containers on the latest Bitwarden release.


*Available in the next LFOps release.*


## How the Role Behaves

* One container per upstream service (`mssql`, `web`, `attachments`, `api`, `identity`, `sso`, `admin`, `icons`, `notifications`, `events`, `nginx`, and `scim` if `bitwarden_server__scim_enabled` is set), named `bitwarden-<service>`, runs as the user `bitwarden-server`. The data lives below its home directory (`bitwarden_server__user_home_directory`, `/opt/bitwarden-server` by default), laid out like the upstream `bwdata` directory, and belongs to that user. The nginx container listens on `127.0.0.1` only (port `8080` by default, `bitwarden_server__port`). An Apache vHost publishes it with plain HTTP on port 80, for a reverse proxy in front that terminates TLS, see "Reverse Proxy in Front of Bitwarden" below. The reverse proxy talks to Apache, not to nginx: Podman's port forwarding hides the address of the sender from nginx, so only Apache, which sees it, can tell the reverse proxy from other clients and pass on the client address it forwards.
* `mssql`, `web` and `attachments` are only attached to an internal network without outbound access, as upstream does. Every container has fixed addresses on its networks, so a restarted service is reachable again without restarting nginx.
* The secrets (SQL Server password, installation key, identity keys, SMTP password) are stored as user-scoped systemd credentials in `.config/credstore.encrypted/` below the home directory, encrypted with the host key in `/var/lib/systemd/`. When a container starts, systemd decrypts them into `/run/user/<uid>/bitwarden-<service>/` (tmpfs, removed when the container stops), and the services read them from there. The secrets are therefore never in plain text on disk, not even in Podman's container storage, and not in a backup. The role passes the identity certificate password to `openssl` on stdin, so it does not show up on a command line either. With a TPM2 chip, the credentials are bound to the Secure Boot state: after a firmware or Secure Boot change, the containers do not start until the role runs again. A service refuses to start without its secrets.
* The role creates the signing certificate of the identity server (`identity/identity.pfx`, valid for 100 years) once, with the same `openssl` calls as the upstream installer, and never replaces it.
* `bitwarden-server-dump.timer` dumps the database to `/backup/bitwarden-server/vault.bak` every night, see `bitwarden_server__dump_on_calendar`. The dump is verified (`RESTORE VERIFYONLY`) before it replaces the previous one, so there is always exactly one nightly dump, which the [duplicity](https://github.com/Linuxfabrik/lfops/tree/main/roles/duplicity) role backs up from `/backup`, together with the attachments and the rest of the home directory. The duplicity defaults leave out the container images and the live database files below `/opt/bitwarden-server`; with another home directory, exclude `.local/share/containers` and `mssql/data` there yourself. Run the dump by hand with `systemctl start bitwarden-server-dump.service`. The dump switches the database `vault` to the `SIMPLE` recovery model at its first run, unless someone takes log backups, as the backup script of the upstream image does, since in `FULL` its transaction log would grow without limit.
* After a successful run, `bitwarden-server-dump.service` updates the modification time of the empty file `/var/lib/bitwarden-server-dump/last-success`. Monitoring checks the age of this file, which every user may read, instead of the dump itself.
* `bitwarden-server-update.timer` updates the containers to the latest release of [bitwarden/self-host](https://github.com/bitwarden/self-host/releases), the release the upstream `bitwarden.sh update` installs, see `bitwarden_server__update_on_calendar`. It pulls the new images, dumps the database to `/backup/bitwarden-server/vault-pre-update.bak` (the newest one only, so that the next nightly dump does not replace it before the backup picks it up), restarts all containers with the new images and removes the old ones; the `admin` container migrates the database at start. The update takes the server down for about a minute. Run it by hand with `systemctl start bitwarden-server-update.service`. `bitwarden_server__version` only sets the release of the first installation; afterwards, the update service owns the image tags, and the role never changes them. It never moves to an older release, and it fails every night while a container does not run.
* Both timers run system units as the user `bitwarden-server`, so a failed dump or update shows up in `systemctl --failed` and in the monitoring.
* Logs: every container logs to the journal of the user (`journalctl --user-unit bitwarden-api-container.service` as `bitwarden-server`, or `journalctl _UID=<uid>` as root). The services also write their upstream log files to `logs/` below the home directory and delete them themselves after about a month.
* Bitwarden switches its own rate limit off on self-hosted servers, so nginx limits the logins and token refreshes per client address, see `bitwarden_server__login_rate_limit`. A client above the limit gets the status 429.
* New accounts can only be created by invitation from an organization, see `bitwarden_server__disable_user_registration`. The first account therefore needs one run with registration open, see "Post-Installation Steps".
* On the first installation, the role ends with a message on how to create the first account.
* A change to the configuration or the secrets restarts the affected containers.


## Known Limitations

* Needs systemd 256 or newer (RHEL 10+, Debian 13+, Ubuntu 26.04+) for the user-scoped credentials. The role aborts on older systems before it changes anything.
* Key Connector, which only Enterprise organizations use, is not deployed.
* SQL Server takes the SA password from the first start only. Changing `bitwarden_server__mssql_sa_password` later locks the services out of the database; change it in SQL Server first (`ALTER LOGIN sa WITH PASSWORD = ...`). Likewise, `bitwarden_server__identity_certificate_password` has to stay the one `identity.pfx` was created with.
* The subnets of the container networks only take effect on the first installation: Podman keeps an existing network. To change them, stop the containers and remove the networks with `podman network rm` as `bitwarden-server` before running the role.
* `--check` on a host where the user `bitwarden-server` does not exist yet previews nothing of this role.
* An update cannot be rolled back, since the database is migrated. Restore the dump of the previous version together with its images instead.


## Dependent Roles

Any [LFOps playbook](https://github.com/Linuxfabrik/lfops/blob/main/playbooks/README.md) that installs this role runs these for you. Optional ones can be disabled via the playbook's skip variables.

* The user `bitwarden-server` must exist with lingering enabled, so that its containers run without a login (role: [linuxfabrik.lfops.login](https://github.com/Linuxfabrik/lfops/tree/main/roles/login)).
* Podman must be installed and the containers and networks deployed as Quadlets (role: [linuxfabrik.lfops.podman_containers](https://github.com/Linuxfabrik/lfops/tree/main/roles/podman_containers)).
* Apache httpd must publish the server to the reverse proxy (role: [linuxfabrik.lfops.apache_httpd](https://github.com/Linuxfabrik/lfops/tree/main/roles/apache_httpd)).
* On RHEL, SELinux must allow Apache to connect to the containers (roles: [linuxfabrik.lfops.policycoreutils](https://github.com/Linuxfabrik/lfops/tree/main/roles/policycoreutils), [linuxfabrik.lfops.selinux](https://github.com/Linuxfabrik/lfops/tree/main/roles/selinux)).

These roles are not enabled by default; enable them via the playbook's skip variables if needed:

* A Let's Encrypt certificate for a TLS vHost of your own on this host (role: [linuxfabrik.lfops.acme_sh](https://github.com/Linuxfabrik/lfops/tree/main/roles/acme_sh)), with the Linuxfabrik repository that serves acme.sh (role: [linuxfabrik.lfops.repo_linuxfabrik](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_linuxfabrik)).


## Requirements

* At least 2000 MB of memory for SQL Server, as the kernel reports it (`MemTotal`); a VM with 2 GB usually reports less. 10 GB of free disk space in the home directory of `bitwarden-server`: the images of a release take about 4 GB, and `bitwarden-server-update` refuses to update with less than 5 GB free, since it keeps both releases until it is done. The role checks the space before the first installation.
* An installation ID and key per server, requested at <https://bitwarden.com/host>. The installation ID, `bitwarden_server__cloud_region` and any paid subscription of an organization on the server must be in the same Bitwarden region; the region matters for the push relay and for paid subscriptions. The role checks the ID against the region before it changes anything, as the upstream installer does.
* An SMTP relay the server can send its mails (invitations, verification codes, emergency access) through. The role does not install a mail server; for a Postfix on this host, see `bitwarden_server__smtp_host`.
* Outbound HTTPS access from the host to `ghcr.io` (images), `api.github.com` and `raw.githubusercontent.com` (update check), the Bitwarden push relay (`push.bitwarden.com` or `push.bitwarden.eu`, unless `bitwarden_server__push_relay_enabled` is off) and `api.bitwarden.com` or `api.bitwarden.eu` (license and billing checks), and to the websites the `icons` service fetches favicons from.
* A reverse proxy in front of the host that terminates TLS for the domain, see "Reverse Proxy in Front of Bitwarden" below. The web vault and the clients only work over HTTPS.
* The kernel module `tun`, which rootless container networking needs. The [kernel_modules](https://github.com/Linuxfabrik/lfops/tree/main/roles/kernel_modules) role, which `setup_basic` runs, blocks it by default, so allow it in the inventory:

    ```yaml
    kernel_modules__modules__host_var:
      - name: 'tun'
        enabled: true
    ```

Manual steps:

* Set up the reverse proxy, see "Reverse Proxy in Front of Bitwarden" below.


## Reverse Proxy in Front of Bitwarden

The Bitwarden vHost of `setup_bitwarden_server` serves plain HTTP on port 80 (`bitwarden_server__vhost_virtualhost_port`). TLS ends on the reverse proxy, which forwards everything to that vHost, including the WebSockets below `/notifications/` that the clients use for the live sync. On the reverse proxy, in this example with `vault.example.com` as `bitwarden_server__domain` and `bitwarden-host.example.com` as the Bitwarden host:

```apache
ProxyErrorOverride  Off
ProxyPreserveHost   On
ProxyTimeout        60
LimitRequestBody    529530880
<Location /admin>
    Require ip 192.0.2.0/24
</Location>
ProxyPass           /notifications/hub http://bitwarden-host.example.com/notifications/hub upgrade=websocket
ProxyPassReverse    /notifications/hub http://bitwarden-host.example.com/notifications/hub
ProxyPass           /notifications/anonymous-hub http://bitwarden-host.example.com/notifications/anonymous-hub upgrade=websocket
ProxyPassReverse    /notifications/anonymous-hub http://bitwarden-host.example.com/notifications/anonymous-hub
ProxyPass           / http://bitwarden-host.example.com/
ProxyPassReverse    / http://bitwarden-host.example.com/
```

The same with the `proxy` template of the [apache_httpd](https://github.com/Linuxfabrik/lfops/tree/main/roles/apache_httpd) role, including TLS; the template sets `ProxyErrorOverride`, `ProxyPreserveHost` and `ProxyTimeout` from `conf_proxy_error_override`, `conf_proxy_preserve_host` and `conf_proxy_timeout`, and turns `ProxyErrorOverride` on unless told otherwise:

```yaml
acme_sh__certificates:
  - name: 'vault.example.com'

apache_httpd__mods__host_var:
  - filename: 'proxy_http'
    enabled: true
    state: 'present'
    template: 'proxy_http'
apache_httpd__vhosts__host_var:
  - conf_server_name: 'vault.example.com'
    virtualhost_port: 80
    template: 'redirect'
  - conf_server_name: 'vault.example.com'
    virtualhost_port: 443
    template: 'proxy'
    allowed_http_methods:
      - 'DELETE'
      - 'GET'
      - 'HEAD'
      - 'OPTIONS'
      - 'PATCH'
      - 'POST'
      - 'PUT'
    conf_proxy_error_override: 'Off'
    conf_proxy_preserve_host: 'On'
    conf_proxy_timeout: 60
    raw: |-
      LimitRequestBody 529530880
      # ssl_module
      SSLEngine on
      SSLCertificateFile      /etc/pki/tls/certs/vault.example.com.crt
      SSLCertificateKeyFile   /etc/pki/tls/private/vault.example.com.key
      SSLCertificateChainFile /etc/pki/tls/certs/vault.example.com-chain.crt
      # authz_core_module
      <Location /admin>
          Require ip 192.0.2.0/24
      </Location>
      # proxy_module and other
      ProxyPass /notifications/hub http://bitwarden-host.example.com/notifications/hub upgrade=websocket
      ProxyPassReverse /notifications/hub http://bitwarden-host.example.com/notifications/hub
      ProxyPass /notifications/anonymous-hub http://bitwarden-host.example.com/notifications/anonymous-hub upgrade=websocket
      ProxyPassReverse /notifications/anonymous-hub http://bitwarden-host.example.com/notifications/anonymous-hub
      ProxyPass / http://bitwarden-host.example.com/
      ProxyPassReverse / http://bitwarden-host.example.com/
```

* `proxy_http` is disabled by default in the `apache_httpd` role; without it, Apache cannot forward to the Bitwarden host.
* `ProxyErrorOverride Off` is mandatory: the clients read the JSON body of error responses, for example the answer to a login that asks for the second factor. With `On`, which the `proxy` template sets by default, Apache replaces it with its own error page, and logins with two-step login fail.
* `LimitRequestBody` lets attachments and Sends of up to 500 MB through, the limit of the server; the default of the `apache_httpd` role is 100 KB. The Bitwarden vHost sets the same limit.
* `ProxyPreserveHost On` passes the domain on, so that the Bitwarden host selects the Bitwarden vHost by its `ServerName`.
* `<Location /admin>` limits the System Administrator Portal to your own networks, here `192.0.2.0/24`; the clients do not use it. Open the login link it mails from one of these networks as well.
* The clients use the `HEAD`, `PATCH`, `PUT` and `DELETE` methods, which the `proxy` template of `apache_httpd` only allows when listed in `allowed_http_methods`.
* Set no `Content-Security-Policy` or other security headers on the reverse proxy: the nginx of Bitwarden sends its own, and a second CSP breaks the web vault.
* `X-Forwarded-Proto` is not needed here: the Bitwarden vHost on the Bitwarden host sets it.

If the reverse proxy or the Bitwarden host runs the `apache-404` jail of the `fail2ban` role, exclude the favicons: the web vault and the browser extension load one per entry, and `/icons/` answers with 404 for every website that has none. A user with a few such entries otherwise exceeds the jail's limit when opening the vault and is banned. fail2ban removes the timestamp from the line before it applies these expressions, so do not match it with `\[...\]`:

```yaml
fail2ban__filter_apache_404_ignoreregex:
  - '^[^"]*"GET /icons/[^/ ]+/icon\.png '
```

On the Bitwarden host, trust the reverse proxy with `apache_httpd__mod_remoteip_internal_proxy`, so that nginx rate-limits and Bitwarden logs the address of the client instead of the one of the proxy. Without it, all users share a single login rate limit:

```yaml
apache_httpd__mod_remoteip_internal_proxy:
  - '192.0.2.10'
```


## Post-Installation Steps

* Create the first account. Without an invitation from an organization, Bitwarden only accepts a registration while registration is open, and the System Administrator Portal cannot create or invite users. Run the playbook with `--extra-vars 'bitwarden_server__disable_user_registration=false'` (after the first installation, `--tags podman_containers` is enough) and register at `https://<domain>/`.
* Create the organization. Every organization on a self-hosted server comes from one in the Bitwarden cloud, in the region of `bitwarden_server__cloud_region`. There, the owner downloads its license file under Admin Console > Billing > Subscription and enters the installation ID of this server. On this server, the owner uploads the file with "New organization" in the web vault. One subscription allows one self-hosted organization.
* Run the playbook again with `--tags podman_containers` but without the extra variable, which closes the registration. From then on, new users join by invitation from the organization.
* Enterprise organizations: turn on the policy "Require two-step login" under Admin Console > Settings > Policies before you invite the users. The role cannot set it, since it is stored in the database. Members without two-step login lose access to the organization the moment it is turned on. Owners and admins are exempt, so check their accounts yourself.
* A personal Premium license is downloaded under Settings > Subscription in the Bitwarden cloud and uploaded at the same place on this server. Both accounts need the same email address.


## Tags

`bitwarden_server`

* Checks the systemd version, the memory, the disk space and the installation ID.
* Installs curl, jq and openssl.
* Creates the directories below the home, the identity certificate, the nginx configuration and `app-id.json`.
* Stores the secrets as user-scoped systemd credentials.
* Creates the version drop-ins of the Quadlets on the first run.
* Stops the SCIM container if `bitwarden_server__scim_enabled` has been turned off; the `podman_containers` role then removes it.
* Deploys `/usr/local/libexec/bitwarden-server-dump`, `/usr/local/libexec/bitwarden-server-update`, their services and timers, and creates `/backup/bitwarden-server`.
* Enables the timers while `bitwarden_server__container_state` is `started`, otherwise disables them.
* Triggers: the end-of-play message about the first account, on the first installation. `systemctl --user restart` of the containers whose configuration or secrets changed.

`bitwarden_server:configure`

* Installs curl, jq and openssl.
* Creates the directories below the home, the identity certificate, the nginx configuration and `app-id.json`.
* Stores the secrets as user-scoped systemd credentials.
* Deploys `/usr/local/libexec/bitwarden-server-update`, `bitwarden-server-update.service` and `bitwarden-server-update.timer`.
* Triggers: the end-of-play message about the first account, on the first installation. `systemctl --user restart` of the containers whose configuration or secrets changed.

`bitwarden_server:containers`

* Creates the version drop-ins of the Quadlets on the first run.
* Stops the SCIM container if `bitwarden_server__scim_enabled` has been turned off; the `podman_containers` role then removes it.
* Triggers: none.

`bitwarden_server:dump`

* Deploys `/usr/local/libexec/bitwarden-server-dump`, `bitwarden-server-dump.service` and `bitwarden-server-dump.timer`, and creates `/backup/bitwarden-server`.
* Triggers: none.

`bitwarden_server:state`

* Enables or disables `bitwarden-server-dump.timer` and `bitwarden-server-update.timer`.
* Triggers: none.

`bitwarden_server:update`

* Not run by default, only when the tag is given explicitly.
* Runs `bitwarden-server-update.service`, which updates the containers to the latest Bitwarden release.
* Triggers: none.


## Mandatory Role Variables

`bitwarden_server__domain`

* The domain under which the users reach Bitwarden. The server lives at `https://<domain>/`.
* Type: String.

`bitwarden_server__identity_certificate_password`

* The password that protects the signing key of the identity server. Has to stay the same once the server is installed. A random string, like the 32 letters and digits the upstream installer generates, for example from `tr --delete --complement 'A-Za-z0-9' < /dev/urandom | head --bytes=32`.
* Type: String.

`bitwarden_server__installation`

* The installation ID and key from <https://bitwarden.com/host>, one pair per server.
* Type: Dictionary.
* Subkeys:

    * `id`:

        * Mandatory. The installation ID, a GUID.
        * Type: String.

    * `key`:

        * Mandatory. The installation key.
        * Type: String.

`bitwarden_server__internal_identity_key`

* The key the services authenticate to the identity server with. A random string, like the 64 letters and digits the upstream installer generates, for example from `tr --delete --complement 'A-Za-z0-9' < /dev/urandom | head --bytes=64`.
* Type: String.

`bitwarden_server__kdf_default_hash_key`

* Before a login, the server tells anyone the key derivation settings of an email address. For an address without an account, it derives plausible ones from this key; without the key, all unknown addresses get the same answer, which helps to find out who has an account. A random string, like `bitwarden_server__internal_identity_key`. It should stay the same, since a changed answer for the same address gives it away.
* Type: String.

`bitwarden_server__mssql_sa_password`

* The password of the SQL Server login `sa`, which the services use. SQL Server demands at least 8 characters from three of the classes upper case, lower case, digits and symbols; the role checks this before it changes anything. Has to stay the same once the server is installed, see "Known Limitations".
* Type: String.

`bitwarden_server__oidc_identity_client_key`

* The client secret of the OIDC client of the identity server. A random string of 64 letters and digits, like `bitwarden_server__internal_identity_key`.
* Type: String.

`bitwarden_server__smtp_host`

* The SMTP relay the server sends its mails through. For a Postfix on this host, use `'host.containers.internal'`, since `localhost` is the container itself, together with `bitwarden_server__smtp_port: 25` and `bitwarden_server__smtp_start_tls: false`. Postfix then sees the containers as the host's own address, so it has to listen there and relay for it, with the [postfix](https://github.com/Linuxfabrik/lfops/tree/main/roles/postfix) role for example `postfix__inet_interfaces: 'all'` and `postfix__mynetworks` with `127.0.0.0/8` and `'{{ ansible_facts["default_ipv4"]["address"] }}/32'`; keep port 25 closed in the host firewall.
* Type: String.

`bitwarden_server__version`

* The release of [bitwarden/self-host](https://github.com/bitwarden/self-host/releases) to install, without the leading `v`, for example `'2026.11.0'`. Only used for the first installation, see "How the Role Behaves".
* Type: String.

Example:
```yaml
# mandatory
bitwarden_server__domain: 'vault.example.com'
bitwarden_server__identity_certificate_password: "{{ lookup('linuxfabrik.lfops.bitwarden_item',
    {
      'hostname': inventory_hostname,
      'purpose': 'Bitwarden identity certificate',
      'username': 'identity.pfx',
      'password_length': 32,
      'collection_id': lfops__bitwarden_collection_id,
      'organization_id': lfops__bitwarden_organization_id,
    },
  )['password'] }}"
bitwarden_server__installation:
  id: '6a2d5b0e-3f7c-4c1e-9d8a-0b1c2d3e4f50'
  key: 'linuxfabrik'
bitwarden_server__internal_identity_key: "{{ lookup('linuxfabrik.lfops.bitwarden_item',
    {
      'hostname': inventory_hostname,
      'purpose': 'Bitwarden internal identity key',
      'username': 'internal-identity',
      'password_length': 64,
      'collection_id': lfops__bitwarden_collection_id,
      'organization_id': lfops__bitwarden_organization_id,
    },
  )['password'] }}"
bitwarden_server__kdf_default_hash_key: 'linuxfabrik'
bitwarden_server__mssql_sa_password: 'Linuxfabrik-1'
bitwarden_server__oidc_identity_client_key: 'linuxfabrik'
bitwarden_server__smtp_host: 'mail.example.com'
bitwarden_server__version: '2026.11.0'
```


## Optional Role Variables

`bitwarden_server__admins__host_var` / `bitwarden_server__admins__group_var`

* The users who may log into the System Administrator Portal at `https://<domain>/admin`, with a link the server mails to them. The portal shows the version and the configuration, and lists and deletes users and organizations; it cannot create or invite users.
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `name`:

        * Mandatory. The email address.
        * Type: String.

    * `state`:

        * Optional. `present` or `absent`.
        * Type: String.
        * Default: `'present'`

`bitwarden_server__cloud_region`

* The Bitwarden cloud region the installation ID was requested in. Selects the push relay and the cloud API the server talks to.
* Type: String. One of `EU`, `US`.
* Default: `'EU'`
* Deviates from the upstream default `US`: the data of the push relay and of the license checks stays in the EU.

`bitwarden_server__container_enabled`

* Whether the containers start at boot.
* Type: Bool.
* Default: `true`

`bitwarden_server__container_state`

* The state of the containers. The dump and update timers only run while it is `started`.
* Type: String. One of `absent`, `present`, `started`, `stopped`.
* Default: `'started'`

`bitwarden_server__disable_user_registration`

* Whether new users can only join by invitation from an organization. The first account needs one run with `false`, see "Post-Installation Steps".
* Type: Bool.
* Default: `true`
* Deviates from the upstream default `false`: on a server reachable from the Internet, anyone could otherwise create an account.

`bitwarden_server__dump_on_calendar`

* When the database dump runs. See `man systemd.time`.
* Type: String.
* Default: `'*-*-* 21:{{ 59 | random(seed=inventory_hostname) }}:00'`

`bitwarden_server__enable_cloud_communication`

* Whether the server syncs the license of an organization with the Bitwarden cloud, for example after a change of the seats or a renewal. The first license file is still uploaded by hand, see "Post-Installation Steps".
* Type: Bool.
* Default: `false`

`bitwarden_server__installation_check`

* Whether the role checks the installation ID against the Bitwarden cloud of `bitwarden_server__cloud_region` before it changes anything. Turn it off where the host cannot reach `api.bitwarden.com` or `api.bitwarden.eu`.
* Type: Bool.
* Default: `true`

`bitwarden_server__internal_network_subnet`

* The subnet of the container network without outbound access, a `/24`. Change it before the first installation if it collides with a network the containers have to reach.
* Type: String.
* Default: `'10.89.250.0/24'`

`bitwarden_server__login_rate_limit`

* How many logins and token refreshes per minute a client address may send on average, see also `bitwarden_server__login_rate_limit_burst`. Every client refreshes its token about once an hour while it is in use. Raise it if many users share one public address.
* Type: Number.
* Default: `10`

`bitwarden_server__login_rate_limit_burst`

* How many logins and token refreshes a client address may send at once on top of `bitwarden_server__login_rate_limit`, for example when an office starts work behind one public address.
* Type: Number.
* Default: `30`

`bitwarden_server__mail_from`

* The sender (From) address of the mails. Bitwarden calls the setting `globalSettings__mail__replyToEmail`.
* Type: String.
* Default: `'no-reply@{{ bitwarden_server__domain }}'`

`bitwarden_server__new_device_verification`

* Whether a login with the master password from an unknown device needs a code the server sends by mail. Applies to accounts without two-step login that are older than 24 hours; users can turn it off for their own account.
* Type: Bool.
* Default: `true`
* Deviates from the upstream default `false`: on a server reachable from the Internet, the master password would otherwise be the only protection of an account without two-step login.

`bitwarden_server__port`

* The port on `127.0.0.1` nginx listens on, for the Apache vHost.
* Type: Number.
* Default: `8080`

`bitwarden_server__public_network_subnet`

* The subnet of the container network with outbound access, a `/24`. Change it before the first installation if it collides with a network the containers have to reach.
* Type: String.
* Default: `'10.89.251.0/24'`

`bitwarden_server__push_relay_enabled`

* Whether the server sends push notifications to the mobile apps through the Bitwarden push relay, so that they sync changes at once.
* Type: Bool.
* Default: `true`

`bitwarden_server__scim_enabled`

* Whether to run the SCIM service, through which an identity provider manages the members and groups of an Enterprise organization. Turn it on for the organization as well, in the Admin Console under Settings > SCIM provisioning, which shows the URL (`https://<domain>/scim/v2/<organization ID>`) and the API key for the identity provider. The API key is the only protection of that URL, so if the identity provider has fixed addresses, restrict `/scim` to them on the reverse proxy. Without this variable, the Admin Console offers SCIM all the same, but the URL does not work.
* Type: Bool.
* Default: `false`

`bitwarden_server__smtp_login`

* The login at the SMTP relay. Empty for a relay without authentication.
* Type: Dictionary.
* Default: `{}`
* Subkeys:

    * `username`:

        * Mandatory. The user name.
        * Type: String.

    * `password`:

        * Mandatory. The password.
        * Type: String.

`bitwarden_server__smtp_port`

* The port of the SMTP relay.
* Type: Number.
* Default: `587`

`bitwarden_server__smtp_ssl`

* Whether the connection to the SMTP relay uses implicit TLS (usually port 465).
* Type: Bool.
* Default: `false`

`bitwarden_server__smtp_start_tls`

* Whether the connection to the SMTP relay is upgraded with STARTTLS.
* Type: Bool.
* Default: `true`
* Deviates from the upstream default `false`: the mails contain login links and verification codes.

`bitwarden_server__update_on_calendar`

* When the update service checks for a new Bitwarden release and installs it. See `man systemd.time`.
* Type: String.
* Default: `'*-*-* 04:{{ 59 | random(seed=inventory_hostname) }}:00'`

`bitwarden_server__update_timer_enabled`

* Whether Bitwarden is updated automatically. Without it, run `systemctl start bitwarden-server-update.service` yourself; Bitwarden only supports current releases.
* Type: Bool.
* Default: `true`

`bitwarden_server__user_home_directory`

* Home directory of the user `bitwarden-server`, which holds the data, the credentials and the container storage.
* Type: String.
* Default: `'/opt/bitwarden-server'`

`bitwarden_server__vhost_virtualhost_port`

* The port of the Apache vHost the reverse proxy forwards to.
* Type: Number.
* Default: `80`

`bitwarden_server__web_version`

* The tag of the image `ghcr.io/bitwarden/web` for the first installation, for a release whose `webVersion` in `version.json` differs from its `coreVersion`.
* Type: String.
* Default: `'{{ bitwarden_server__version }}'`

Example:
```yaml
# optional
bitwarden_server__admins__host_var:
  - name: 'admin@example.com'
    state: 'present'
bitwarden_server__cloud_region: 'EU'
bitwarden_server__container_enabled: true
bitwarden_server__container_state: 'started'
bitwarden_server__disable_user_registration: true
bitwarden_server__dump_on_calendar: '*-*-* 21:15:00'
bitwarden_server__enable_cloud_communication: false
bitwarden_server__installation_check: true
bitwarden_server__internal_network_subnet: '10.89.250.0/24'
bitwarden_server__login_rate_limit: 10
bitwarden_server__login_rate_limit_burst: 30
bitwarden_server__mail_from: 'no-reply@example.com'
bitwarden_server__new_device_verification: true
bitwarden_server__port: 8080
bitwarden_server__public_network_subnet: '10.89.251.0/24'
bitwarden_server__push_relay_enabled: true
bitwarden_server__smtp_login:
  username: 'bitwarden@example.com'
  password: 'linuxfabrik'
bitwarden_server__smtp_port: 587
bitwarden_server__smtp_ssl: false
bitwarden_server__smtp_start_tls: true
bitwarden_server__update_on_calendar: '*-*-* 04:15:00'
bitwarden_server__update_timer_enabled: true
bitwarden_server__user_home_directory: '/opt/bitwarden-server'
bitwarden_server__vhost_virtualhost_port: 80
bitwarden_server__web_version: '2026.11.0'
```


## Troubleshooting

**`bitwarden-server-update.service` fails with `Could not remove the unused image`**

* The update itself is done, only the old image of the named service is still there, usually because a container still uses it. The next run removes it once the container runs the new image, or remove it with `podman rmi` as `bitwarden-server`.

**The run aborts with `The installation ID ... is unknown in the Bitwarden ... region`**

* The installation ID was requested in the other region, or not at all. Request one at <https://bitwarden.com/host> in the region of `bitwarden_server__cloud_region`, or set `bitwarden_server__cloud_region` to the region the ID was requested in.


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
