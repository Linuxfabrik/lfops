# Ansible Role linuxfabrik.lfops.postgresql_server

This role installs and configures a [PostgreSQL](https://www.postgresql.org/) server.


*Available since LFOps `2.0.0`.*


## How the Role Behaves

* PostgreSQL is installed from the PostgreSQL Yum Repository, not from the distribution packages. The cluster lives in `/var/lib/pgsql/<version>/data` and runs as `postgresql-<version>.service`. The role does not upgrade the data: changing `postgresql_server__version` on an existing host installs and initializes a second, empty cluster next to the old one, which fails to start while the old one listens on the same port.
* Settings that only take effect after a restart (`postgresql_server__conf_listen_addresses`, `__conf_max_connections`, `__conf_port`) are written to `conf.d/z00-linuxfabrik.conf`, and changing them restarts PostgreSQL. `postgresql_server__conf_password_encryption` is written to `conf.d/z00-linuxfabrik-reload.conf`, and a change there or in `pg_hba.conf` only reloads PostgreSQL, which keeps open connections.
* Before the reload or restart, the role checks the configuration files with `postgres -C` and asks the running server for errors in `pg_hba.conf` through the `pg_hba_file_rules` view. A broken setting aborts the run with the error message, and the running server keeps its current configuration. The file with the error is already deployed at that point: fix the inventory and run the role again before PostgreSQL is restarted for any other reason.
* The role only configures TLS once `postgresql_server__conf_ssl_cert_file` and `postgresql_server__conf_ssl_key_file` are set. The role does not issue certificates, it uses the files another role or tool put on the host, see [TLS](#tls). Enabling TLS, or replacing the certificate, only reloads PostgreSQL.
* `postgresql-dump.service` runs with `Nice=19`, best-effort IO priority 7 and `CPUWeight=` / `IOWeight=` of `20` (systemd default: `100`), so the dump does not slow down the application on a busy host. The weights only take effect under contention. `IOWeight=` only has an effect on block devices that use the BFQ IO scheduler; with `none` or `mq-deadline`, as on a RHEL 9 VM with virtio disks, it is ignored.
* After a successful run, `postgresql-dump.service` updates the modification time of the empty file `/var/lib/postgresql-dump/last-success`. Monitoring checks the age of this file, which every user may read, instead of the dump itself.


## Dependent Roles

Any [LFOps playbook](https://github.com/Linuxfabrik/lfops/blob/main/playbooks/README.md) that installs this role runs these for you. Optional ones can be disabled via the playbook's skip variables.

* The `python3-psycopg2` library must be installed (role: [linuxfabrik.lfops.python](https://github.com/Linuxfabrik/lfops/tree/main/roles/python)).
* The [PostgreSQL Yum Repository](https://yum.postgresql.org/) must be enabled (role: [linuxfabrik.lfops.repo_postgresql](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_postgresql)).


## Tags

`postgresql_server`

* Installs and configures PostgreSQL, and manages its users, databases, privileges and the dump timer.
* Triggers: postgresql-<version>.service reload or restart, after the configuration check.

`postgresql_server:state`

* Manages the state of the PostgreSQL service.
* Triggers: none.

`postgresql_server:users`

* Creates, updates and deletes PostgreSQL users.
* Triggers: none.

`postgresql_server:databases`

* Creates, updates and deletes PostgreSQL databases.
* Triggers: none.

`postgresql_server:privs`

* Creates, updates and deletes PostgreSQL privileges.
* Triggers: none.

`postgresql_server:dump`

* Configures database dumping (backups).
* Triggers: none.


## Mandatory Role Variables

`postgresql_server__version`

* The major version of PostgreSQL to install from the PostgreSQL Yum Repository, for example `'18'`. The latest minor release of that version is installed.
* Type: String.

Example:
```yaml
# mandatory
postgresql_server__version: '18'
```


## Optional Role Variables

`postgresql_server__conf_listen_addresses`

* List of IP address(es) to listen on. Use `*` for all.
* Type: List.
* Default: `['localhost']`

`postgresql_server__conf_max_connections`

* Determines the maximum number of concurrent connections to the database server.
* Type: Number.
* Default: `100`

`postgresql_server__conf_password_encryption`

* Determines the algorithm to use to encrypt passwords when creating new users / roles or changing their passwords. Possible options: `'scram-sha-256'`, `'md5'`. PostgreSQL deprecates MD5 passwords and logs a warning for them.
* Type: String.
* Default: `'scram-sha-256'`

`postgresql_server__conf_port`

* The TCP port the server listens on.
* Type: Number.
* Default: `5432`

`postgresql_server__conf_ssl_ca_file`

* Path to a file with the certificate authorities that PostgreSQL trusts when a client presents a certificate (`clientcert=verify-ca`, `clientcert=verify-full` or the `cert` method in `pg_hba.conf`). Not needed to encrypt connections: the chain of the server certificate belongs in `postgresql_server__conf_ssl_cert_file`.
* Type: String.
* Default: `''`

`postgresql_server__conf_ssl_cert_file`

* Path to the server certificate, followed by its intermediate certificates in the same file. Setting it together with `postgresql_server__conf_ssl_key_file` enables TLS.
* Type: String.
* Default: `''`

`postgresql_server__conf_ssl_key_file`

* Path to the private key of the server certificate, without a passphrase. The role sets its owner to `root`, its group to `postgres` and its mode to `0640`, which PostgreSQL insists on.
* Type: String.
* Default: `''`

`postgresql_server__conf_ssl_min_protocol_version`

* The oldest TLS version the server accepts, for example `'TLSv1.3'`. Only used when TLS is enabled.
* Type: String.
* Default: `'TLSv1.2'`

`postgresql_server__databases__host_var` / `postgresql_server__databases__group_var`

* List of dictionaries of databases to create.
* For the usage in `host_vars` / `group_vars` (can only be used in one group at a time).
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `name`:

        * Mandatory. Name of the database.
        * Type: String.

    * `lc_collate`:

        * Optional. Collation order of the database. Only used when the database is created, PostgreSQL cannot change it afterwards.
        * Type: String.
        * Default: `'C.UTF-8'`
        * Deviates from the upstream default, the locale of the template database, which `initdb` takes from the environment of the host: `C.UTF-8` exists on every host, also where only the minimal glibc language pack is installed, and does not change its sort order with a glibc update. It sorts by code point, not by language rules (`B` before `a`); set `'en_US.UTF-8'` or another installed locale for linguistic sorting.

    * `lc_ctype`:

        * Optional. Character classification of the database. Only used when the database is created, PostgreSQL cannot change it afterwards.
        * Type: String.
        * Default: `'C.UTF-8'`
        * Deviates from the upstream default for the same reason as `lc_collate`.

    * `encoding`:

        * Optional. DB encoding.
        * Type: String.
        * Default: `'UTF-8'`

    * `template`:

        * Optional. DB template.
        * Type: String.
        * Default: `'template0'`

    * `owner`:

        * Optional. DB owner.
        * Type: String.
        * Default: `'postgres'`

    * `state`:

        * Optional. `present` or `absent`.
        * Type: String.
        * Default: `'present'`

`postgresql_server__dump_directory`

* The directory where `postgresql-dump` stores its dumps: one file `dump-<database>.sql.gz` per database, and `globals.sql.gz` with the roles and tablespaces, which pg_dump does not include in a database dump. Restore `globals.sql.gz` first. The directory is emptied at the start of every dump.
* Type: String.
* Default: `'/backup/postgresql-dump'`

`postgresql_server__dump_on_calendar`

* Sets the `OnCalendar=` directive for `postgresql-dump.timer`.
* Type: String.
* Default: `'*-*-* 21:{{ 59 | random(start=0, seed=inventory_hostname) }}:00'`

`postgresql_server__enabled`

* Enables or disables the service, analogous to `systemctl enable/disable`. Possible options: `true`, `false`.
* Type: Bool.
* Default: `true`

`postgresql_server__login_password`

* The password for the `postgres` user to establish the PostgreSQL session.
* Type: String.
* Default: unset

`postgresql_server__pg_hba_host_entries__host_var` / `postgresql_server__pg_hba_host_entries__group_var`

* [Client authentication](https://www.postgresql.org/docs/current/auth-pg-hba-conf.html) records for TCP/IP connections (`host`, `hostssl`, `hostnossl`, `hostgssenc`, `hostnogssenc`). Entries are identified by `type`, `database`, `user` and `address` together.
* PostgreSQL uses the first record that matches a connection. The role renders the entries from the inventory in their inventory order, followed by the role defaults, which are catch-all records. An entry that uses the same identifying keys as a default replaces that default in place.
* For the usage in `host_vars` / `group_vars` (can only be used in one group at a time).
* Type: List of dictionaries.
* Default:

    ```yaml
    - type: 'host'
      database: 'all'
      user: 'all'
      address: '127.0.0.1/32'
      auth_method: 'scram-sha-256'
    - type: 'host'
      database: 'all'
      user: 'all'
      address: '::1/128'
      auth_method: 'scram-sha-256'
    ```

* Subkeys:

    * `type`:

        * Mandatory. Record type. One of `host`, `hostgssenc`, `hostnogssenc`, `hostnossl`, `hostssl`.
        * Type: String.

    * `database`:

        * Mandatory. Database name(s) this record matches, for example `all` or `db1,db2`.
        * Type: String.

    * `user`:

        * Mandatory. Database user name(s) this record matches, for example `all` or `user1`.
        * Type: String.

    * `address`:

        * Mandatory. Client address(es) this record matches, for example `192.0.2.0/24`, `all`, `samenet` or a host name.
        * Type: String.

    * `auth_method`:

        * Optional. Authentication method for a connection that matches this record.
        * Type: String.
        * Default: `'scram-sha-256'`

    * `auth_options`:

        * Optional. Options for the `auth_method`.
        * Type: String.
        * Default: `''`

    * `state`:

        * Optional. `present` or `absent`.
        * Type: String.
        * Default: `'present'`

`postgresql_server__pg_hba_local_entries__host_var` / `postgresql_server__pg_hba_local_entries__group_var`

* [Client authentication](https://www.postgresql.org/docs/current/auth-pg-hba-conf.html) records of type `local`, for connections over the Unix-domain socket. Entries are identified by `database` and `user` together.
* PostgreSQL uses the first record that matches a connection. The role renders the entries from the inventory in their inventory order, followed by the role defaults, which are catch-all records. An entry that uses the same identifying keys as a default replaces that default in place.
* For the usage in `host_vars` / `group_vars` (can only be used in one group at a time).
* Type: List of dictionaries.
* Default:

    ```yaml
    - database: 'all'
      user: 'postgres'
      auth_method: 'peer'
    - database: 'all'
      user: 'all'
      auth_method: 'scram-sha-256'
    ```

* Subkeys:

    * `database`:

        * Mandatory. Database name(s) this record matches, for example `all` or `db1,db2`.
        * Type: String.

    * `user`:

        * Mandatory. Database user name(s) this record matches, for example `all` or `user1`.
        * Type: String.

    * `auth_method`:

        * Optional. Authentication method for a connection that matches this record.
        * Type: String.
        * Default: `'scram-sha-256'`

    * `auth_options`:

        * Optional. Options for the `auth_method`.
        * Type: String.
        * Default: `''`

    * `state`:

        * Optional. `present` or `absent`.
        * Type: String.
        * Default: `'present'`

`postgresql_server__privs__host_var` / `postgresql_server__privs__group_var`

* List of dictionaries containing PostgreSQL privileges to apply. Entries are identified by `objs` and `roles` together.
* For the usage in `host_vars` / `group_vars` (can only be used in one group at a time).
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `roles`:

        * Mandatory. List of roles the privileges are granted to or revoked from.
        * Type: List of strings.

    * `privs`:

        * Optional. List of privileges to grant/revoke.
        * Type: List of strings.
        * Default: unset

    * `type`:

        * Optional. Type of database object to set privileges on.
        * Type: String.
        * Default: `'database'`

    * `objs`:

        * Mandatory. List of database objects (of type `type`) to set privileges on.
        * Type: List of strings.

    * `grant_option`:

        * Optional. Whether the roles may grant/revoke the specified privileges/group memberships to others. Only has an effect when `state` is `present`.
        * Type: Bool.
        * Default: `false`

    * `state`:

        * Optional. Whether the privileges are granted or revoked. Possible options: `present`, `absent`.
        * Type: String.
        * Default: `'present'`

`postgresql_server__state`

* Changes the state of the service, analogous to `systemctl start/stop/restart/reload`. Possible options: `started`, `stopped`, `restarted`, `reloaded`.
* Type: String.
* Default: `'started'`

`postgresql_server__users__host_var` / `postgresql_server__users__group_var`

* List of dictionaries of users to create.
* For the usage in `host_vars` / `group_vars` (can only be used in one group at a time).
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `username`:

        * Mandatory. Username.
        * Type: String.

    * `password`:

        * Optional. Password.
        * Type: String.
        * Default: unset

    * `role_attr_flags`:

        * Optional. List of [PostgreSQL user attributes](https://www.postgresql.org/docs/current/role-attributes.html).
        * Type: List of strings.
        * Default: unset

    * `state`:

        * Optional. `present` or `absent`.
        * Type: String.
        * Default: `'present'`


Example:
```yaml
# optional
postgresql_server__conf_listen_addresses:
  - 'localhost'
postgresql_server__conf_max_connections: 100
postgresql_server__conf_password_encryption: 'scram-sha-256'
postgresql_server__conf_port: 5432
postgresql_server__conf_ssl_ca_file: '/etc/pki/tls/certs/ca.crt'
postgresql_server__conf_ssl_cert_file: '/etc/pki/tls/certs/db.example.com-fullchain.crt'
postgresql_server__conf_ssl_key_file: '/etc/pki/tls/private/db.example.com.key'
postgresql_server__conf_ssl_min_protocol_version: 'TLSv1.2'
postgresql_server__databases__host_var:
  - name: 'database1'
    owner: 'user1'
    lc_collate: 'en_US.UTF-8'
    lc_ctype: 'en_US.UTF-8'
    state: 'present'
postgresql_server__dump_directory: '/backup/postgresql-dump'
postgresql_server__dump_on_calendar: '*-*-* 21:30:00'
postgresql_server__enabled: true
postgresql_server__login_password: 'linuxfabrik'
postgresql_server__pg_hba_host_entries__host_var:
  - type: 'hostssl'
    database: 'database1'
    user: 'user1'
    address: '192.0.2.0/24'
postgresql_server__pg_hba_local_entries__host_var:
  - database: 'all'
    user: 'all'
    auth_method: 'reject'
  - database: 'database1'
    user: 'user1'
postgresql_server__privs__host_var:
  - privs:
      - 'CONNECT'
    type: 'database'
    objs:
      - 'database1'
    roles:
      - 'user1'
    state: 'present'
postgresql_server__state: 'started'
postgresql_server__users__host_var:
  - username: 'user1'
    password: 'linuxfabrik'
    state: 'present'
```


## TLS

The role takes the paths of a certificate and its key and leaves issuing and renewing them to the tool that owns them. The certificate has to be on the host before the role runs with the paths set, otherwise the run aborts before it changes the configuration.

* Point `postgresql_server__conf_ssl_cert_file` to the certificate including its chain. With [linuxfabrik.lfops.acme_sh](https://github.com/Linuxfabrik/lfops/tree/main/roles/acme_sh), that is `/etc/pki/tls/certs/<name>-fullchain.crt`, and the key is `/etc/pki/tls/private/<name>.key`.
* PostgreSQL reads the certificate when it starts and on every reload. Have the tool that renews the certificate reload PostgreSQL afterwards, which keeps open connections:

    ```yaml
    acme_sh__certificates:
      - name: 'db.example.com'
        reload_cmd: 'systemctl reload postgresql-18.service'
    ```

* With TLS enabled, PostgreSQL offers encryption but still accepts unencrypted connections for `host` records. To enforce it, use `hostssl` records in `postgresql_server__pg_hba_host_entries__*_var` and remove the `host` records for the same addresses.
* A client only detects a forged server if it verifies the certificate, for example with `sslmode=verify-full` and the certificate authority in `sslrootcert` (libpq) or the trust store of the application.


## Troubleshooting

**The run aborts with `This host has a PostgreSQL cluster of the distribution package in /var/lib/pgsql/data`**

* The host runs PostgreSQL from the distribution packages, which the role does not manage. Move the data to the PostgreSQL Yum Repository release before running the role, for example: dump the cluster with `pg_dumpall`, stop and disable `postgresql.service`, rename `/var/lib/pgsql/data`, run the role, and restore the dump into the new cluster.


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
