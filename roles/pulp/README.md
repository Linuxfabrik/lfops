# Ansible Role linuxfabrik.lfops.pulp

This role installs [Pulp 3](https://pulpproject.org/) as a mirror for RPM repositories and as a caching proxy for Python package indexes such as PyPI: rootless Podman containers of the `ghcr.io/pulp/pulp-minimal` image (API, content app and workers), PostgreSQL on the host, and an Apache vHost for a reverse proxy in front that terminates TLS. It mirrors the upstream repositories with their original, signed metadata, so clients only change the URL, keeps them in sync with one systemd timer per repository, and protects selected repositories and indexes with HTTP basic authentication.


*Available in the next LFOps release.*


## How the Role Behaves

* Mirroring: every repository is synchronized with the sync policy `mirror_complete` by default. Pulp then publishes the upstream metadata unchanged, including `repomd.xml.asc`, so clients keep `gpgcheck=1` and `repo_gpgcheck=1` with the upstream key. Pulp refuses `mirror_complete` for repositories that use `xml:base`, keep packages outside the repository root or ship delta RPMs; set `sync_policy: 'mirror_content_only'` for those. Pulp then writes metadata of its own, which are not signed, so clients need `repo_gpgcheck=0` for them (`gpgcheck=1` still checks the packages).
* Every package is downloaded during the sync (download policy `immediate`), and a repository keeps one version only. There is no rollback to an earlier repository version: sync against another upstream instead.
* Each repository gets a `pulp-sync@<name>.timer`, every 2 hours by default. A sync runs `pulp-sync <name>`, which waits for the Pulp task, so the syncs of one repository never overlap. A failed sync fails its unit, where `systemctl --failed` and the monitoring pick it up. Pulp skips a sync if the upstream `repomd.xml` did not change. The timer also runs the first sync, so a repository added to the inventory stays empty until then; `systemctl start 'pulp-sync@<name>.service'` or `pulp-sync <name>` syncs it right away. Pulp itself removes once a day what no repository has referenced for 24 hours, which the mirror syncs leave behind, and deletes finished tasks after 30 to 60 days.
* URL layout: the Apache vHost forwards everything below `/` to the content app, so the `base_path` of a repository is its path on the mirror (e.g. `https://mirror.example.com/rocky/10/BaseOS/x86_64/os/`). If the path follows the layout of the upstream, clients only change the start of their URL. The content app lists the repositories and their directories, but leaves out the guarded ones. The REST API is published on `127.0.0.1:24817` only and not forwarded.
* Python indexes: an entry of `pulp__python_indexes__*_var` is a pull-through cache at `https://mirror.example.com/pypi/<name>/simple/`. The package lists always come from the upstream index, so new releases are available immediately, releases removed there disappear, and nothing can be installed while the upstream is down. A file is downloaded when the first client asks for it, and removed from the cache one to two days later, however often it was used in between. There is no sync. Pulp leaves a temporary file behind for each request of a package list, so `pulp-tmp-cleanup.timer` removes the files in `/opt/pulp/storage/tmp` that are older than an hour.
* Access to a Python index: an access group protects the files, while everybody may read the package lists. Without one, anybody can download all of the upstream index through the mirror and fill its storage. pip takes the login from the URL of the index, in `/etc/pip.conf` (see `python_venv__pip_index_login` of the [python_venv](https://github.com/Linuxfabrik/lfops/tree/main/roles/python_venv) role), `~/.config/pip/pip.conf` or on the command line. Special characters in it have to be percent-encoded:

    ```ini
    [global]
    index-url = https://customer-a:linuxfabrik@mirror.example.com/pypi/cache/simple/
    ```

* Access: a repository that no access group selects is public. One that an access group selects requires HTTP basic authentication from a member of the group, see `pulp__access_groups__host_var`. An access group that names a repository that is not in the inventory, or whose labels match none, aborts the run, so that a typo does not leave a repository public. The content app answers with 403 without a `WWW-Authenticate` header, so clients have to send the credentials right away, as dnf does with `username=` and `password=` in the `.repo` file:

    ```ini
    [customer-a-internal]
    name=Internal packages of customer A
    baseurl=https://mirror.example.com/customer-a/el/10/x86_64/internal/
    gpgcheck=1
    password=linuxfabrik
    repo_gpgcheck=0
    username=customer-a
    ```

* Storage: the packages are stored below `/opt/pulp/storage` by default, or in an S3 object storage with `pulp__storage_backend: 's3'`. With S3, the content app streams the files from the object storage, so clients only ever talk to the mirror.
* S3 patch: with S3, `/usr/local/libexec/pulp-patch-s3` runs before each start of a container and corrects one line each in copies of two files of Pulp, which the container then uses. Without it, large syncs fill `/`: uploaded temporary files stay open, and a sync downloads more than the 5 GB it may hold on disk. If a line is no longer there, for example after an update, the containers start with the original file and the script logs a warning. To monitor this, run the check plugin [journald-query](https://linuxfabrik.github.io/monitoring-plugins/check-plugins/journald-query/) with `--identifier=pulp-patch-s3 --priority=warning --since=-7d --unit='user@*.service'`.
* Updates: the containers carry `AutoUpdate=registry`, and `podman-auto-update.timer` of the user `pulp` pulls the tag in `pulp__version` again once a day and restarts the containers whose image changed, which interrupts a running sync until its next run. On its start, the API container migrates the database; the content app and the workers wait for it. Which releases arrive by themselves depends on the tag, see `pulp__version`.
* Secrets: the database password, the Django `SECRET_KEY`, the database encryption key and the S3 keys are stored as user-scoped systemd credentials of the user `pulp` (`~pulp/.config/credstore.encrypted/`). Each container decrypts them at its start into its runtime directory and mounts them read-only below `/run/secrets/`; they are in no file below `/etc` and in no container environment. The login of the Pulp admin for the sync units is the system credential `/etc/credstore.encrypted/pulp-cli.toml`. Without a TPM2 chip, a copy of the disk is enough to decrypt the credentials. With a TPM2 chip, they are bound to the Secure Boot state, so after a firmware or Secure Boot change the containers and the timers fail to start until the role runs again.
* The containers run as the unprivileged user `pulp` with lingering enabled, without capabilities, with `NoNewPrivileges`, and confined by SELinux (`container_t`). They reach every service that listens on the loopback address of the host, which is how they connect to PostgreSQL. A changed configuration or secret restarts them.
* `/usr/local/sbin/pulp-admin` runs [pulp-cli](https://github.com/pulp/pulp-cli) as the Pulp admin against the local API, e.g. `pulp-admin status` or `pulp-admin task list --state failed`. Run it as root.
* The role manages the Pulp admin user, its password and the objects described in the inventory. Objects created by hand through the API stay untouched. A repository, access group or user deleted from the inventory stays in Pulp: a repository is then still served, but no longer synchronized. Set `state: 'absent'` first to remove it.
* Backups: the database is dumped by the `postgresql_server` role. The container images and the packages below `/opt/pulp/storage` are excluded from the duplicity backup, since Pulp can download them again. With the local storage, the database alone is therefore not enough to restore the mirror, see "Troubleshooting".


## Known Limitations

* RHEL 10 and its clones only: pulp-cli comes from EPEL, the SELinux setup is written for the Red Hat family, and only RHEL 10 is tested.
* RPM repositories and Python indexes only. A Python index is always a cache, a complete copy of selected projects is not supported.
* A repository belongs to at most one access group, since a distribution carries one content guard. A repository that two access groups select aborts the run.
* Pulp does not return the login and the client key of a remote, and the passwords of its users. The role sets them when it creates the remote or the user; use `update_credentials` or `update_password` to change them.


## Dependent Roles

Any [LFOps playbook](https://github.com/Linuxfabrik/lfops/blob/main/playbooks/README.md) that installs this role runs these for you. Optional ones can be disabled via the playbook's skip variables.

* The EPEL repository must be enabled (role: [linuxfabrik.lfops.repo_epel](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_epel)), and with it CRB on Rocky (role: [linuxfabrik.lfops.repo_baseos](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_baseos)). It provides pulp-cli.
* The `tun` kernel module must not be blocked (role: [linuxfabrik.lfops.kernel_modules](https://github.com/Linuxfabrik/lfops/tree/main/roles/kernel_modules)). The rootless containers network through pasta, which needs it.
* PostgreSQL must be installed, with the database and its user (roles: [linuxfabrik.lfops.repo_postgresql](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_postgresql), [linuxfabrik.lfops.python](https://github.com/Linuxfabrik/lfops/tree/main/roles/python), [linuxfabrik.lfops.postgresql_server](https://github.com/Linuxfabrik/lfops/tree/main/roles/postgresql_server)).
* `semanage` must be available, and Apache must be allowed to connect to the content app (roles: [linuxfabrik.lfops.policycoreutils](https://github.com/Linuxfabrik/lfops/tree/main/roles/policycoreutils), [linuxfabrik.lfops.selinux](https://github.com/Linuxfabrik/lfops/tree/main/roles/selinux)).
* The user `pulp` must exist with lingering enabled (role: [linuxfabrik.lfops.login](https://github.com/Linuxfabrik/lfops/tree/main/roles/login)).
* Podman must be installed and the Quadlets deployed (role: [linuxfabrik.lfops.podman_containers](https://github.com/Linuxfabrik/lfops/tree/main/roles/podman_containers)).
* Apache httpd must serve the mirror (role: [linuxfabrik.lfops.apache_httpd](https://github.com/Linuxfabrik/lfops/tree/main/roles/apache_httpd)), with the vHost this role injects: plain HTTP on port 80 for the reverse proxy in front.

These roles are not enabled by default; enable them via the playbook's skip variables if needed:

* Without a reverse proxy in front, the TLS certificate of `pulp__domain` can be requested from Let's Encrypt (role: [linuxfabrik.lfops.acme_sh](https://github.com/Linuxfabrik/lfops/tree/main/roles/acme_sh)), together with the repository providing acme.sh (role: [linuxfabrik.lfops.repo_linuxfabrik](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_linuxfabrik)), see "Reverse Proxy in Front of Pulp" below.


## Requirements

* A reverse proxy in front of the host that terminates TLS for `pulp__domain`, see "Reverse Proxy in Front of Pulp" below. Pulp builds its URLs with `https://`.
* Outbound HTTPS access from the host to `ghcr.io` and to the upstream repositories.
* Disk space for the images (3 GB, checked before the installation) and, with the local storage, for all mirrored packages. With S3, up to 5 GB per worker for running downloads.
* Optional: an S3 bucket with an access key, see `pulp__storage_backend`.

Manual steps:

* Allow the `tun` kernel module in the inventory, so that the `kernel_modules` role, which `setup_basic` runs, does not block it again:

    ```yaml
    kernel_modules__modules__host_var:
      - name: 'tun'
        enabled: true
    ```


## Reverse Proxy in Front of Pulp

The vHost of `setup_pulp` serves plain HTTP on port 80 (`pulp__vhost_virtualhost_port`). TLS ends on the reverse proxy, which forwards everything to that vHost and passes the `Host` header on, since the vHost only answers to `pulp__domain`. On the reverse proxy, in this example with `mirror.example.com` as `pulp__domain` and `pulp-host.example.com` as the Pulp host:

```apache
ProxyPreserveHost   On
ProxyTimeout        600
ProxyPass           / http://pulp-host.example.com/
ProxyPassReverse    / http://pulp-host.example.com/
```

So that the logs and fail2ban on the Pulp host see the clients instead of the proxy, list the proxy in `apache_httpd__mod_remoteip_internal_proxy` there.

Switch off the `apache-4xx` jail of the `fail2ban` role, which is enabled by default, on the host the clients connect to. A client whose `.repo` file points to a repository the mirror does not have, or that lacks the credentials for a guarded one, otherwise collects enough 404 or 403 responses to be banned, and with it every host behind the same address:

```yaml
fail2ban__jails__host_var:
  - filename: 'z10-apache-4xx'
    state: 'absent'
```

Without a reverse proxy, the vHost terminates TLS itself. An inventory entry with the same `conf_server_name` and `virtualhost_port` is merged into the vHost of the role key by key, so its `raw` replaces the one of the role and repeats it:

```yaml
pulp__vhost_virtualhost_port: 443
setup_pulp__skip_acme_sh: false

acme_sh__certificates:
  - name: 'mirror.example.com'

apache_httpd__vhosts__host_var:
  - conf_server_name: 'mirror.example.com'
    virtualhost_port: 80
    template: 'redirect'
  - conf_server_name: 'mirror.example.com'
    virtualhost_port: 443
    raw: |-
      # ssl_module
      SSLEngine on
      SSLCertificateFile      /etc/pki/tls/certs/mirror.example.com.crt
      SSLCertificateKeyFile   /etc/pki/tls/private/mirror.example.com.key
      SSLCertificateChainFile /etc/pki/tls/certs/mirror.example.com-chain.crt

      RequestHeader unset X-Forwarded-For
      RequestHeader unset X-Forwarded-Host
      RequestHeader unset X-Forwarded-Port
      RequestHeader set X-Forwarded-Proto "https"

      # for each entry of pulp__python_indexes, here `cache`
      <Location "/pypi/cache/simple/">
          RequestHeader unset Authorization
      </Location>
      ProxyPass /pypi/cache/simple/ http://127.0.0.1:24817/pypi/pypi/cache/simple/
      ProxyPassReverse /pypi/cache/simple/ /pypi/pypi/cache/simple/

      ProxyPass / http://127.0.0.1:24816/
      ProxyPassReverse / http://127.0.0.1:24816/
```


## Tags

`pulp`

* Installs pulp-cli, deploys `/etc/pulp/settings.py` and the secrets, sets the password of the Pulp admin, and manages the access groups, users, repositories, Python indexes and sync timers. Removes surplus workers after `pulp__workers` was lowered.
* The containers themselves are deployed by the `podman_containers` tag, and have to exist.
* Triggers: restart of the containers.

`pulp:configure`

* Deploys `/etc/pulp/settings.py`, the secrets of the containers, `pulp-admin`, `pulp-patch-s3`, `pulp-sync` and the units of the timers.
* Triggers: restart of the containers.

`pulp:python_indexes`

* Sets the password of the Pulp admin, and manages the Python indexes. The vHost, which forwards to them, is deployed by the `apache_httpd` tag.
* Triggers: none.

`pulp:rbac`

* Sets the password of the Pulp admin, and manages the access groups, their content guards, and the users. `pulp:repositories` and `pulp:python_indexes` assign the content guards, so run all three tags after a change to the access groups. Removing an access group that a repository still uses aborts the run.
* Triggers: none.

`pulp:repositories`

* Sets the password of the Pulp admin, and manages the remotes, repositories and distributions.
* Triggers: none.

`pulp:state`

* Enables or disables the timers.
* Triggers: none.


## Mandatory Role Variables

`pulp__admin_login`

* Login of the Pulp admin user. The role creates it, sets its password and manages Pulp through it.
* Type: Dictionary. Keys `username` and `password`.

`pulp__database_fields_key`

* Key Pulp encrypts the credentials of the remotes with in the database: 32 random bytes encoded with base64 (`openssl rand -base64 32`). Without it, Pulp cannot read these credentials anymore, so keep it safe.
* Type: String.

`pulp__database_login`

* Login of the PostgreSQL user owning the Pulp database.
* Type: Dictionary. Keys `username` and `password`.

`pulp__domain`

* Domain of the mirror. Apache serves it, Pulp builds its content URLs from `https://<pulp__domain>`, and the TLS certificate is expected under this name.
* Type: String.

`pulp__secret_key`

* Django `SECRET_KEY` of Pulp, at least 50 characters.
* Type: String.

`pulp__version`

* Tag of the [`ghcr.io/pulp/pulp-minimal`](https://github.com/pulp/pulp-oci-images/pkgs/container/pulp-minimal) image. The role deploys it on every run, and `podman-auto-update.timer` pulls it again once a day:

    * `stable` follows the latest release, minor releases and their database migrations included.
    * The tag of a minor release such as `3.126` follows its patch releases only. Changing it to the next minor release upgrades Pulp on the next run.

* Type: String.

Example:
```yaml
# mandatory
pulp__admin_login:
  username: 'admin'
  password: 'linuxfabrik'
# 43 random characters of the base64 alphabet plus the padding make the 32 bytes Pulp expects
pulp__database_fields_key: "{{ lookup('linuxfabrik.lfops.bitwarden_item',
    {
      'hostname': inventory_hostname,
      'purpose': 'Pulp database encryption key',
      'username': 'database_fields.symmetric.key',
      'password_length': 43,
      'password_choice': 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/',
      'collection_id': lfops__bitwarden_collection_id,
      'organization_id': lfops__bitwarden_organization_id,
    },
  )['password'] ~ '=' }}"
pulp__database_login:
  username: 'pulp'
  password: 'linuxfabrik'
pulp__domain: 'mirror.example.com'
pulp__secret_key: 'linuxfabrik-linuxfabrik-linuxfabrik-linuxfabrik-linuxfabrik'
pulp__version: 'stable'
```


## Optional Role Variables

`pulp__access_groups__host_var` / `pulp__access_groups__group_var`

* Access groups. Each one becomes a Pulp group and an `RBACContentGuard` of the same name, the repositories and Python indexes it selects get that guard, and the members of the group may download from them. What no access group selects is public. An access group needs `labels` or `repositories`.
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `name`:

        * Mandatory. Name of the access group, of its Pulp group and of its content guard.
        * Type: String.

    * `description`:

        * Optional. Description of the content guard.
        * Type: String.
        * Default: `'Download access for <name>'`

    * `labels`:

        * Optional. Selects the repositories and Python indexes whose `labels` contain all of these. They have to match at least one entry of `pulp__repositories__*_var` or `pulp__python_indexes__*_var`. Combined with `repositories`, both select.
        * Type: Dictionary.
        * Default: `{}`

    * `repositories`:

        * Optional. Selects these repositories and Python indexes by name. They have to be in `pulp__repositories__*_var` or `pulp__python_indexes__*_var`.
        * Type: List of strings.
        * Default: `[]`

    * `state`:

        * Optional. `present` or `absent`. `absent` removes the Pulp group and the content guard, which makes its repositories public again unless another access group selects them.
        * Type: String.
        * Default: `'present'`

`pulp__api_workers`

* Number of gunicorn workers in the API container.
* Type: Number.
* Default: `2`

`pulp__auto_update_on_calendar`

* When `podman-auto-update.timer` of the user `pulp` pulls the image again, in systemd calendar format. By default in an hour without syncs and after the hosts that update at night have fetched their packages.
* Type: String.
* Default: `'*-*-* 05:40:00'`

`pulp__container_enabled`

* Whether the containers start at boot.
* Type: Bool.
* Default: `true`

`pulp__container_state`

* State of the containers. With `stopped`, the role leaves the API objects alone and disables the timers.
* Type: String. One of `started`, `stopped`.
* Default: `'started'`

`pulp__content_workers`

* Number of gunicorn workers in the content container.
* Type: Number.
* Default: `2`

`pulp__database_name`

* Name of the PostgreSQL database.
* Type: String.
* Default: `'pulp'`

`pulp__python_indexes__host_var` / `pulp__python_indexes__group_var`

* Python package indexes. Each entry is a pull-through cache of an upstream index such as PyPI, the only kind the role supports, see "How the Role Behaves". Creates a remote and a distribution of the same name in Pulp.
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `name`:

        * Mandatory. Name of the index, the `<name>` in `/pypi/<name>/simple/`. Lower case letters, digits, `.`, `_` and `-`. No repository in `pulp__repositories__*_var` may have the same name.
        * Type: String.

    * `excludes`:

        * Optional. Projects the index does not offer, optionally with a version specifier, e.g. `django<4`.
        * Type: List of strings.
        * Default: `[]`

    * `includes`:

        * Optional. Offers only these projects, optionally with a version specifier. Their dependencies have to be listed as well.
        * Type: List of strings.
        * Default: `[]`, which offers every project

    * `labels`:

        * Optional. Key/value pairs that `pulp__access_groups` select indexes by.
        * Type: Dictionary.

    * `state`:

        * Optional. `present` or `absent`. `absent` removes the distribution and the remote.
        * Type: String.
        * Default: `'present'`

    * `url`:

        * Optional. URL of the upstream index, without `simple/`. It cannot be the cache of another Pulp.
        * Type: String.
        * Default: `'https://pypi.org/'`

`pulp__repositories__host_var` / `pulp__repositories__group_var`

* RPM repositories to mirror. Each entry becomes a remote, a repository and a distribution of the same name in Pulp, and a sync timer.
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `name`:

        * Mandatory. Name of the repository in Pulp, and the instance of its sync timer.
        * Type: String.

    * `remote`:

        * Mandatory. The upstream repository.
        * Type: Dictionary.
        * Subkeys:

            * `url`:

                * Mandatory. URL of the upstream repository, the directory that holds `repodata/`.
                * Type: String.

            * `ca_cert`:

                * Optional. PEM certificate of the CA the upstream TLS certificate is checked against.
                * Type: String.

            * `client_cert`:

                * Optional. PEM client certificate for the upstream, e.g. for the Red Hat CDN.
                * Type: String.

            * `client_key`:

                * Optional. PEM key of the client certificate. See `update_credentials`.
                * Type: String.

            * `download_concurrency`:

                * Optional. Number of parallel downloads from the upstream.
                * Type: Number.

            * `login`:

                * Optional. HTTP basic authentication for the upstream, with the keys `username` and `password`. See `update_credentials`.
                * Type: Dictionary.

            * `proxy_url`:

                * Optional. HTTP proxy to the upstream.
                * Type: String.

            * `rate_limit`:

                * Optional. Maximum number of requests per second to the upstream.
                * Type: Number.

            * `tls_validation`:

                * Optional. Whether to check the TLS certificate of the upstream.
                * Type: Bool.

    * `base_path`:

        * Optional. Path of the repository on the mirror, e.g. `rocky/10/BaseOS/x86_64/os`.
        * Type: String.
        * Default: `name`

    * `description`:

        * Optional. Description of the repository in Pulp.
        * Type: String.

    * `labels`:

        * Optional. Key/value pairs that `pulp__access_groups` select repositories by.
        * Type: Dictionary.

    * `state`:

        * Optional. `present` or `absent`. `absent` removes the distribution, the repository, the remote and the sync timer; Pulp deletes the packages one to two days later.
        * Type: String.
        * Default: `'present'`

    * `sync_on_calendar`:

        * Optional. When the repository is synchronized, in systemd calendar format.
        * Type: String.
        * Default: `pulp__sync_on_calendar`

    * `sync_policy`:

        * Optional. `mirror_complete` publishes the upstream metadata unchanged. `mirror_content_only` is for the repositories that Pulp refuses to mirror completely, see "How the Role Behaves".
        * Type: String.
        * Default: `'mirror_complete'`

    * `update_credentials`:

        * Optional. Sends the `login` and the `client_key` to Pulp on every run, which is how they are changed on an existing remote. Remove it afterwards, otherwise the role reports a change on every run.
        * Type: Bool.
        * Default: `false`

`pulp__storage_backend`

* Where Pulp stores the packages. `local` is `/opt/pulp/storage` on the host, `s3` is an S3 object storage, see "Optional Role Variables - S3 Storage". Changing it does not move the existing packages.
* Type: String. One of `local`, `s3`.
* Default: `'local'`

`pulp__sync_on_calendar`

* When a repository is synchronized, unless it sets its own `sync_on_calendar`, in systemd calendar format. Each timer additionally waits a random delay of up to 15 minutes.
* Type: String.
* Default: `'*-*-* 00/2:{{ 59 | random(seed=inventory_hostname) }}:00'`

`pulp__user_home_directory`

* Home directory of the user `pulp`, which also holds the local storage.
* Type: String.
* Default: `'/opt/pulp'`

`pulp__users__host_var` / `pulp__users__group_var`

* Pulp users, the consumers of the guarded repositories. Their access groups grant them the download access.
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `username`:

        * Mandatory. Username.
        * Type: String.

    * `email`:

        * Optional. Email address.
        * Type: String.

    * `first_name`:

        * Optional. First name.
        * Type: String.

    * `groups`:

        * Optional. The access groups the user is a member of.
        * Type: List of strings.
        * Default: `[]`

    * `is_active`:

        * Optional. `false` locks the user out without deleting it.
        * Type: Bool.

    * `last_name`:

        * Optional. Last name.
        * Type: String.

    * `password`:

        * Optional. Password for the HTTP basic authentication. Set when the user is created, see `update_password`.
        * Type: String.

    * `state`:

        * Optional. `present` or `absent`.
        * Type: String.
        * Default: `'present'`

    * `update_password`:

        * Optional. Sends the `password` on every run, which is how it is changed. Remove it afterwards, otherwise the role reports a change on every run.
        * Type: Bool.
        * Default: `false`

`pulp__vhost_virtualhost_port`

* Port of the Apache vHost of the mirror, see "Reverse Proxy in Front of Pulp".
* Type: Number.
* Default: `80`

`pulp__workers`

* Number of worker containers. Each one runs one task at a time, such as a sync.
* Type: Number.
* Default: `2`

Example:
```yaml
# optional
pulp__access_groups__host_var:
  - name: 'customer-a'
    labels:
      customer: 'a'
pulp__api_workers: 2
pulp__auto_update_on_calendar: '*-*-* 05:15:00'
pulp__container_enabled: true
pulp__container_state: 'started'
pulp__content_workers: 4
pulp__database_name: 'pulp'
pulp__python_indexes__host_var:
  - name: 'cache'
    labels:
      customer: 'a'
pulp__repositories__host_var:
  - name: 'el10-baseos'
    base_path: 'rocky/10/BaseOS/x86_64/os'
    remote:
      url: 'https://dl.rockylinux.org/pub/rocky/10/BaseOS/x86_64/os/'
  - name: 'el10-epel'
    base_path: 'epel/10/Everything/x86_64'
    remote:
      url: 'https://dl.fedoraproject.org/pub/epel/10/Everything/x86_64/'
    sync_on_calendar: '*-*-* 00/4:30:00'
  - name: 'customer-a-internal'
    base_path: 'customer-a/el/10/x86_64/internal'
    labels:
      customer: 'a'
    remote:
      url: 'https://repo.example.com/internal/el10/'
      login:
        username: 'mirror'
        password: 'linuxfabrik'
    sync_policy: 'mirror_content_only'
pulp__storage_backend: 's3'
pulp__sync_on_calendar: '*-*-* 00/2:10:00'
pulp__user_home_directory: '/opt/pulp'
pulp__users__host_var:
  - username: 'customer-a'
    password: 'linuxfabrik'
    groups:
      - 'customer-a'
pulp__vhost_virtualhost_port: 80
pulp__workers: 4
```


## Optional Role Variables - S3 Storage

With `pulp__storage_backend: 's3'`, Pulp stores the packages in an S3 object storage. `pulp__s3_bucket_name`, `pulp__s3_endpoint_url` and `pulp__s3_login` are then mandatory.

`pulp__s3_bucket_name`

* Name of the bucket.
* Type: String.

`pulp__s3_endpoint_url`

* URL of the object storage.
* Type: String.

`pulp__s3_login`

* Access key (`username`) and secret key (`password`) of the object storage.
* Type: Dictionary.
* Default: `{}`

`pulp__s3_region_name`

* Region of the object storage, if it needs one.
* Type: String.
* Default: `''`

Example:
```yaml
# optional
pulp__s3_bucket_name: 'mirror'
pulp__s3_endpoint_url: 'https://fsn1.your-objectstorage.com'
pulp__s3_login:
  username: 'linuxfabrik'
  password: 'linuxfabrik'
pulp__s3_region_name: 'fsn1'
```


## Troubleshooting

**A sync fails with "This repository uses features which are incompatible with 'mirror' sync"**

* The upstream uses `xml:base`, packages outside the repository root or delta RPMs. Set `sync_policy: 'mirror_content_only'` for the repository, and `repo_gpgcheck=0` on its clients.

**A sync failed**

* `journalctl --unit 'pulp-sync@<name>.service'` shows the error. The instance name is systemd-escaped (`el10\x2dbaseos` for `el10-baseos`); `systemctl list-timers 'pulp-sync@*'` lists them. Sync by hand with the plain name: `pulp-sync el10-baseos`.

**The run fails at "Wait for the Pulp API and a worker", or a container does not start**

* The containers log to the journal: `journalctl CONTAINER_NAME=pulp-api` (also `pulp-content`, `pulp-worker-1`, ...). `systemctl --machine=pulp@ --user status 'pulp-*'` shows their units.

**The mirror answers with 500 after a restore**

* The backup contains the database, but not the packages of the local storage. A sync does not download them again, because the database still lists them. Start with an empty database instead of the restored one: the role creates everything that is in the inventory again, and the syncs download the packages. Objects created by hand through the API are lost.

    ```bash
    systemctl --machine=pulp@ --user stop 'pulp-*'
    runuser --user postgres -- dropdb pulp
    rm --recursive --force /opt/pulp/storage/media/artifact
    ```

    Then run the playbook without tags.


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
