# Ansible Role linuxfabrik.lfops.mariadb_server

This role installs and configures a [MariaDB](https://mariadb.org/) server.

It also tunes the following Kernel settings:

* `fs.aio-max-nr = 1048576`
* `vm.swapiness = 10`

Note that this role does NOT let you specify a particular MariaDB server version. It simply installs the latest available MariaDB server version from the repos configured in the system. If you want or need to install a specific MariaDB server version, use the [linuxfabrik.lfops.repo_mariadb](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_mariadb) beforehand.

This role is compatible with the following MariaDB versions:

* 10.6 LTS, except on RHEL 10, for which MariaDB publishes no 10.6 packages
* 10.11 LTS
* 11.4 LTS
* 11.8 LTS

The role provides the `mariadb_server:upgrade` tag to update the MariaDB server. The tag upgrades to the newest available version, therefore make sure to switch the module stream or update the repository (optionally using the [linuxfabrik.lfops.repo_mariadb](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_mariadb) role). A run without the tag leaves an installed MariaDB server on its version, also after the repository was switched.

By default, Ansible runs each task on all hosts affected by a play before starting the next task on any host, using 5 forks. This role manages one MariaDB host at a time (serially), e.g. to make cluster management as reliable and save as possible.


*Available since LFOps `2.0.0`.*


## How the Role Behaves

* `mariadb-dump.service` runs with `Nice=19`, best-effort IO priority 7 and `CPUWeight=` / `IOWeight=` of `20` (systemd default: `100`), so the dump does not slow down the application on a busy host. The weights only take effect under contention. `IOWeight=` only has an effect on block devices that use the BFQ IO scheduler; with `none` or `mq-deadline`, as on a RHEL 9 VM with virtio disks, it is ignored. The IO class is deliberately not `idle`: `mydumper` holds a read lock on every non-InnoDB table (MyISAM, Aria, most of `mysql.*`) until it has dumped that table, and an idle dump could stretch that lock and keep writes waiting.
* After a successful run, `mariadb-dump.service` updates the modification time of the empty file `/var/lib/mariadb-dump/last-success`. Monitoring checks the age of this file, which every user may read, instead of the dump itself.
* The login of `mariadb_server__dump_user` is stored as the systemd credential `mariadb-dump-login.cnf`. With systemd 251 and newer (RHEL 9 and newer, Debian 12 and newer, Ubuntu 24.04 and newer), it is encrypted in `/etc/credstore.encrypted/` with the host key `/var/lib/systemd/credential.secret`, which the default backup does not include, and `mariadb-dump.service` decrypts it to `/run/credentials/mariadb-dump.service/` while it runs. On RHEL 8 and Ubuntu 22.04, it stays in plain text in `/etc/credstore/`, readable by root only. Root can read it either way. The password does not show up in the process list; mydumper older than 0.14.5-1, as shipped by some distributions, still gets it on the command line.
* Run the dump with `systemctl start mariadb-dump.service`. Started directly, `/usr/local/libexec/mariadb-dump` cannot read the encrypted login.
* On a host with a TPM2 chip, the encrypted login is also bound to the Secure Boot state. After a firmware or Secure Boot update, the dump fails until the role runs again.
* The log rotation truncates the log files in place (`copytruncate`) and does not flush the logs afterwards, so it needs no MariaDB login.


## Dependent Roles

Any [LFOps playbook](https://github.com/Linuxfabrik/lfops/blob/main/playbooks/README.md) that installs this role runs these for you. Optional ones can be disabled via the playbook's skip variables.

* On RHEL-compatible systems, the EPEL repository must be enabled (role: [linuxfabrik.lfops.repo_epel](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_epel)).
* The `python3-PyMySQL` library must be installed (role: [linuxfabrik.lfops.python](https://github.com/Linuxfabrik/lfops/tree/main/roles/python)).
* Optional: the official [MariaDB Package Repository](https://mariadb.com/docs/server/server-management/install-and-upgrade-mariadb/mariadb-package-repository-setup-and-usage) (role: [linuxfabrik.lfops.repo_mariadb](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_mariadb)) provides a specific MariaDB version.
* Optional: a repository for [mydumper](https://github.com/mydumper/mydumper) (role: [linuxfabrik.lfops.repo_mydumper](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_mydumper)) provides the mydumper backup tool.


## Requirements

Manual steps:

* On some machines you may need to set `ansible_python_interpreter: '/usr/bin/python3'` to prevent the error `A MySQL module is required: for Python 2.7 either PyMySQL, or MySQL-python, or for Python 3.X mysqlclient or PyMySQL. Consider setting ansible_python_interpreter to use the intended Python version.`.


## Tags

`mariadb_server`

* Install mariadb-server.
* Optionally install galera-4 and rsync.
* Plus all of the tags below, except `mariadb_server:galera_new_cluster` and `mariadb_server:upgrade`.
* Triggers: mariadb.service restart.

`mariadb_server:clone_datadir`

* If the current `datadir` directory (dir1) on the MariaDB server is different from the one in the Ansible inventory (dir2), copy dir1 to dir2 and configure MariaDB accordingly. MariaDB must be up and running to perform this task. For disaster recovery purposes, you will need to remove dir1 yourself.
* Triggers: mariadb.service restart.

`mariadb_server:configure`

* Deploy MariaDB server configuration file.
* Deploy MariaDB logrotate configuration file.
* Enable/Disable `mariadb.service`.
* Install mydumper/myloader.
* Grant backup privileges on dbs.tables.
* Deploy `mariadb-dump.service`.
* Enable `mariadb-dump.timer`.
* Triggers: mariadb.service restart.

`mariadb_server:dare`

* Deploys the keyfile for the [File Key Management Encryption Plugin](https://mariadb.com/docs/server/security/encryption/data-at-rest-encryption/key-management-and-encryption-plugins/file-key-management-encryption-plugin) and restarts MariaDB if necessary.
* Triggers: mariadb.service restart.

`mariadb_server:databases`

* Create or delete mariadb databases.
* Triggers: none.

`mariadb_server:dump`

* Install mydumper/myloader.
* Grant backup privileges on dbs.tables.
* Deploy `mariadb-dump.service`.
* Enable `mariadb-dump.timer`.
* Triggers: none.

`mariadb_server:galera_new_cluster`

* Runs `galera_new_cluster`, but only if `mariadb_server__run_galera_new_cluster` is true. Use in combination with `--extra-vars='{"mariadb_server__run_galera_new_cluster": true}'`.
* Triggers: none.

`mariadb_server:secure_installation`

* Remove all "root" users.
* Run `mariadb-secure-installation`.
* Apply some universal CIS hardenings.
* Triggers: none.

`mariadb_server:state`

* Enable/Disable `mariadb.service`.
* Triggers: none.

`mariadb_server:sys_schema`

* Install sys schema from https://github.com/FromDual/mariadb-sys/archive/refs/heads/master.tar.gz.
* Triggers: none.

`mariadb_server:upgrade`

* Not run by default, only when the tag is given explicitly.
* Remove old mariadb-server package.
* Install latest mariadb-server.
* Update all other installed MariaDB packages and galera-4 on Red Hat.
* Deploy MariaDB server configuration file.
* Deploy MariaDB logrotate configuration file.
* Enable/Disable `mariadb.service`.
* Run `mysql_upgrade`.
* Triggers: mariadb.service restart.

`mariadb_server:users`

* Create DBA.
* Create, update or delete MariaDB users.
* Triggers: none.


## Mandatory Role Variables

`mariadb_server__admin_user`

* The main user account for the database administrator. To create additional ones, use the `mariadb_server__users__*` variables.
* Type: Dictionary.
* Subkeys:

    * `username`:

        * Mandatory. Username.
        * Type: String.

    * `password`:

        * Mandatory. Password.
        * Type: String.

    * `host`:

        * Optional. Host-part(s).
        * Type: List.
        * Default: `["localhost", "127.0.0.1", "::1"]`

    * `old_password`:

        * Optional. The old password. Set this when changing the password.
        * Type: String.

Example:
```yaml
# mandatory
mariadb_server__admin_user:
  username: 'mariadb-admin'
  password: 'linuxfabrik'
  # old_password: 'previous-linuxfabrik'
```


## Recommended Role Variables

`mariadb_server__dump_user`

* For mydumper: User to whom backup privileges are granted to. Setting this user automatically enables daily MariaDB-Dumps.
* Type: Dictionary.
* Default: unset
* Subkeys:

    * `username`:

        * Mandatory. Username.
        * Type: String.

    * `password`:

        * Mandatory. Password.
        * Type: String.

    * `priv`:

        * Optional. User privileges.
        * Type: List.
        * Default: `["*.*:binlog monitor,event,lock tables,reload,select,show view,super,trigger"]`

    * `state`:

        * Optional. Possible Options: `present`, `absent`.
        * Type: String.
        * Default: `'present'`

Example:
```yaml
# recommended
mariadb_server__dump_user:
  username: 'mariadb-backup'
  password: 'linuxfabrik'
  state: 'present'
```


## Optional Role Variables - Specific to this role

`mariadb_server__databases__host_var` / `mariadb_server__databases__group_var`

* List of dictionaries of databases to create.
* For the usage in `host_vars` / `group_vars` (can only be used in one group at a time).
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `name`:

        * Mandatory. Name of the database schema.
        * Type: String.

    * `collation`:

        * Optional. DB collation.
        * Type: String.
        * Default: empty; the database inherits the server default (`mariadb_server__cnf_collation_server__combined_var`).

    * `encoding`:

        * Optional. DB encoding (character set).
        * Type: String.
        * Default: empty; the database inherits the server default (`mariadb_server__cnf_character_set_server__combined_var`).

    * `state`:

        * Optional. `present` or `absent`.
        * Type: String.

`mariadb_server__datadir_mode__host_var` / `mariadb_server__datadir_mode__group_var`

* Mode (permissions) of the MariaDB `datadir`. Use `0o750` for CIS, but make sure that the socket is not inside the datadir in that case, else other users (eg apache) cannot reach it.
* Type: Octal.
* Default: `0o755`

`mariadb_server__dump_compress`

* For mydumper: Compress output files. One of `''` or `false` (no compression, extremely fast), `'ZSTD'` or `'GZIP'` (both very slow).
* Type: String or Bool.
* Default: `''` (no compression)

`mariadb_server__dump_directory`

* For mydumper: Dump output directory name.
* Type: String.
* Default: `'/backup/mariadb-dump'`

`mariadb_server__dump_long_query_guard`

* For mydumper: Set long query timer in seconds.
* Type: Number.
* Default: `60`

`mariadb_server__dump_mydumper_package`

* For mydumper: Name of the "mydumper" package. Also takes an URL to GitHub if no repo server is available, see the example below.
* Type: String.
* Default: `'mydumper'`

`mariadb_server__dump_on_calendar`

* For mydumper: The `OnCalendar` definition for the systemd timer. Have a look at `man systemd.time(7)` for the format.
* Type: String.
* Default: `'*-*-* 21:{{ 59 | random(start=0, seed=inventory_hostname) }}:00'`

`mariadb_server__dump_raw`

* For mydumper: Any additional parameters you want to add.
* Type: String.
* Default: `''`

`mariadb_server__dump_threads`

* For mydumper: The number of threads to use for dumping data. `0` means to use number of CPUs.
* Type: Number.
* Default: `0`

`mariadb_server__enabled`

* Enables or disables the Systemd unit.
* Type: Bool.
* Default: `true`

`mariadb_server__logrotate`

* Log files are rotated `count` days before being removed or mailed to the address specified in a `logrotate` mail directive. If count is `0`, old versions are removed rather than rotated. If count is `-1`, old logs are not removed at all (use with caution, may waste performance and disk space).
* Type: Number.
* Default: `{{ logrotate__rotate | d(14) }}`

`mariadb_server__roles__group_var` / `mariadb_server__roles__host_var`

* List of dictionaries of MariaDB roles.
* For the usage in `host_vars` / `group_vars` (can only be used in one group at a time).
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `name`:

        * Mandatory. Role name.
        * Type: String.

    * `priv`:

        * Mandatory. List of privileges for the role.
        * Type: List.

    * `state`:

        * Optional. Possible Options: `present`, `absent`.
        * Type: String.
        * Default: `'present'`

`mariadb_server__service_limit_memlock`

* Systemd: LimitMEMLOCK setting.
* Type: Number.
* Default: `524288`

`mariadb_server__service_limit_nofile`

* Systemd: Resource limit directive for the number of file descriptors.
* Type: Number.
* Default: `65536`
* Deviates from the upstream default `32768`: MariaDB needs `table_open_cache` times `table_open_cache_instances` times 2 file handles plus `max_connections`, and 32768 leaves room for only 8 of the 16 table cache instances a host with many CPUs can use.
* The role sets the highest of this value, `65536` and the limit `mariadb.service` gets without the role (the `LimitNOFILE` of the unit file the package ships, else the default of systemd), and leaves `LimitNOFILE` out of its drop-in when that limit is already the highest, so it never lowers the limit.

`mariadb_server__service_timeout_start_sec`

* Systemd: Configures the time to wait for start-up. If the MariaDB server does not signal start-up completion within the configured time, the service will be considered failed and will be shut down again.
* Type: String.
* Default: `'15min'`

`mariadb_server__service_timeout_stop_sec`

* Systemd: First, it configures the time to wait for the ExecStop= command. Second, it configures the time to wait for the MariaDB server itself to stop. If the MariaDB server doesn't terminate in the specified time, it will be forcibly terminated by SIGKILL.
* Type: String.
* Default: `'15min'`

`mariadb_server__skip_sys_schema`

* Skip the deployment of the MariaDB sys schema (a collection of views, functions and procedures to help MariaDB administrators get insight in to MariaDB Database usage). If a `sys` schema exists, it will never be overwritten.
* Type: Bool.
* Default: `false`

`mariadb_server__state`

* Controls the Systemd service. One of `started`, `stopped`, `reloaded`.
* Type: String.
* Default: `'started'`

`mariadb_server__users__host_var` / `mariadb_server__users__group_var`

* List of dictionaries of users to create (this is NOT used for the first DBA user - use `mariadb_server__admin_user` for that).
* For the usage in `host_vars` / `group_vars` (can only be used in one group at a time).
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `username`:

        * Mandatory. Username.
        * Type: String.

    * `host`:

        * Mandatory. Host-part. Part of the entry's unique identity, so it must be set explicitly (commonly `'localhost'`).
        * Type: String.

    * `password`:

        * Optional. Password.
        * Type: String.

    * `plugin`:

        * Optional. Plugin to authenticate the user with.
        * Type: String.

    * `plugin_hash_string`:

        * Optional. String the plugin stores for the user, passed on as it is (`IDENTIFIED VIA <plugin> AS ...`). With `unix_socket` on MariaDB 11.6 and newer, this is the operating system user that may log in as this account, which gives `root` a passwordless account with few privileges, for example for a `FLUSH SSL` after a certificate renewal.
        * Type: String.

    * `tls_requires`:

        * Optional. Specify for client TLS auth. Have a look at the example.
        * Type: Dictionary.

    * `priv`:

        * Optional. List of privileges for the user. Note: Never set to `[]`, the least privileges are `['*.*:USAGE']`.
        * Type: List.

    * `roles`:

        * Optional. List of roles.
        * Type: List.
        * Default: `[]`

    * `default_role`:

        * Optional. Default role for the user, will be activated upon login.
        * Type: String.

    * `state`:

        * Optional. Possible Options: `present`, `absent`.
        * Type: String.
        * Default: `'present'`


Example:
```yaml
# optional - role variables
mariadb_server__databases__host_var:
  - name: 'mydb'
    collation: 'utf8mb4_unicode_ci'
    encoding: 'utf8mb4'
    state: 'present'
mariadb_server__datadir_mode__host_var: 0o750
mariadb_server__dump_compress: 'GZIP'
mariadb_server__dump_directory: '/backup/mariadb-dump'
mariadb_server__dump_long_query_guard: 60
mariadb_server__dump_mydumper_package: 'https://github.com/mydumper/mydumper/releases/download/v0.12.6-1/mydumper-0.12.6-1.el8.x86_64.rpm'
mariadb_server__dump_on_calendar: '*-*-* 21:{{ 59 | random(start=0, seed=inventory_hostname) }}:00'
mariadb_server__dump_raw: ''
mariadb_server__dump_threads: 4
mariadb_server__enabled: true
mariadb_server__logrotate: 7
mariadb_server__roles__host_var:
  - name: 'dba'
    priv:
      - '*.*:ALL'
    state: 'present'
  - name: 'read_only'
    priv:
      - '*.*:SELECT'
    state: 'present'
mariadb_server__service_limit_memlock: 524288
mariadb_server__service_limit_nofile: 131072
mariadb_server__service_timeout_start_sec: '15min'
mariadb_server__service_timeout_stop_sec: '15min'
mariadb_server__skip_sys_schema: false
mariadb_server__state: 'started'
mariadb_server__users__host_var:
  - username: 'user1'
    host: 'localhost'
    password: 'linuxfabrik'
    priv:
      - '{{ icingaweb2_db }}.*:create view,delete,drop,execute,index,insert,select,update'
      - 'wiki.*:ALL'
    state: 'present'
  - username: 'mariadb-dump'
    host: '127.0.0.1'
    password: 'linuxfabrik'
    priv:
      - '*.*:event,lock tables,reload,select,show view,super,trigger'
    state: 'present'
  # user with client TLS auth
  - username: 'admin1'
    host: 'localhost'
    tls_requires:
      subject: '/CN=admin1' # Note: Make sure to include the CN in the SAN of the certificate.
    priv:
      - '*.*:ALL'
    state: 'present'
  # user with `unix_socket` auth
  - username: 'mariadb_admin'
    host: 'localhost'
    plugin: 'unix_socket'
    state: 'present'
  # user with roles
  - username: 'user2'
    password: 'linuxfabrik'
    roles:
      - 'dba'
      - 'read_only'
    default_role: 'read_only'
    state: 'present'
```


## Optional Role Variables - `mariadb_server__cnf_*` Config Directives

Variables for `z00-linuxfabrik.cnf` directives and their default values, defined and supported by this role.

`mariadb_server__cnf_aria_pagecache_buffer_size__group_var` / `mariadb_server__cnf_aria_pagecache_buffer_size__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/aria/aria-system-variables#aria_pagecache_buffer_size)
* Type: String.
* Default: `'128M'`

`mariadb_server__cnf_bind_address__group_var` / `mariadb_server__cnf_bind_address__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#bind_address)
* Type: String.
* Default: `''`

`mariadb_server__cnf_binlog_cache_size__group_var` / `mariadb_server__cnf_binlog_cache_size__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#binlog_cache_size)
* Type: Number.
* Default: `32768`

`mariadb_server__cnf_binlog_expire_logs_seconds__group_var` / `mariadb_server__cnf_binlog_expire_logs_seconds__host_var`

* Only available in MariaDB 10.6+. [mariadb.com](https://mariadb.com/docs/server/ha-and-performance/standard-replication/replication-and-binary-log-system-variables#binlog_expire_logs_seconds)
* Type: Number.
* Default: `0`

`mariadb_server__cnf_binlog_format__group_var` / `mariadb_server__cnf_binlog_format__host_var`

* [mariadb.com](https://mariadb.com/docs/server/ha-and-performance/standard-replication/replication-and-binary-log-system-variables#binlog_format)
* Type: String.
* Default: `'MIXED'`

`mariadb_server__cnf_bulk_insert_buffer_size__group_var` / `mariadb_server__cnf_bulk_insert_buffer_size__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#bulk_insert_buffer_size)
* Type: String.
* Default: `'8M'`

`mariadb_server__cnf_character_set_server__group_var` / `mariadb_server__cnf_character_set_server__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#character_set_server)
* Type: String.
* Default: `'utf8mb4'`
* Deviates from the upstream default `latin1` on 10.6, 10.11 and 11.4: `latin1` is a compatibility default that mangles any text outside its own character range, and MariaDB itself moved to `utf8mb4` in 11.6, so 11.8 already ships this value.

`mariadb_server__cnf_collation_server__group_var` / `mariadb_server__cnf_collation_server__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#collation_server)
* Changing this value on a host with existing databases does not change those databases, only the ones created afterwards without an explicit collation. The host then holds both, and joining or unioning text columns across a database created under each one fails with `ER 1267` / `ER 1271`, "Illegal mix of collations".
* Note that importing a dump made with a different collation, eg `utf8mb4_unicode_ci` (10.6, 10.11) and `utf8mb4_uca1400_ai_ci` (11.4, 11.8), does not adopt this value either. `mariadb-dump` writes the source collation into its `CREATE DATABASE` and `CREATE TABLE` statements, so the restored database keeps the collation of the host it came from and differs from everything created locally.
* The UCA-14.0.0 collations do not exist before MariaDB 10.10, which is why 10.6 cannot use them.
* Type: String.
* Default: 10.11-: `'utf8mb4_unicode_ci'`, 11.4+: `'utf8mb4_uca1400_ai_ci'`
* Deviates from the upstream default `latin1_swedish_ci` on 10.6, 10.11 and 11.4, following `character_set_server` to a Unicode collation. 11.8 ships `utf8mb4_uca1400_ai_ci` itself.

`mariadb_server__cnf_datadir__group_var` / `mariadb_server__cnf_datadir__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#datadir)
* Type: String.
* Default: `'/var/lib/mysql/'`

`mariadb_server__cnf_default_storage_engine__group_var` / `mariadb_server__cnf_default_storage_engine__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#default_storage_engine)
* Type: String.
* Default: `'InnoDB'`

`mariadb_server__cnf_eq_range_index_dive_limit__group_var` / `mariadb_server__cnf_eq_range_index_dive_limit__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#eq_range_index_dive_limit)
* Type: Number.
* Default: `200`

`mariadb_server__cnf_extra_max_connections__group_var` / `mariadb_server__cnf_extra_max_connections__host_var`

* [mariadb.com](https://mariadb.com/docs/server/ha-and-performance/optimization-and-tuning/buffers-caches-and-threads/thread-pool/thread-pool-system-status-variables#extra_max_connections)
* Type: Number.
* Default: `3`
* Deviates from the upstream default `1`: one connection is gone as soon as a single session on the extra port hangs, which leaves no way in at exactly the wrong moment. Three allows a second look while the first session is stuck.

`mariadb_server__cnf_extra_port__group_var` / `mariadb_server__cnf_extra_port__host_var`

* [mariadb.com](https://mariadb.com/docs/server/ha-and-performance/optimization-and-tuning/buffers-caches-and-threads/thread-pool/thread-pool-system-status-variables#extra_port)
* Type: Number.
* Default: `3307`
* Deviates from the upstream default `0`, which disables the extra port: a second listener with its own connection budget keeps an administrator able to log in when `max_connections` is exhausted, which is the situation where a database server most needs to be reachable. Remember to leave the port closed in the firewall for everyone else.

`mariadb_server__cnf_general_log__group_var` / `mariadb_server__cnf_general_log__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#general_log)
* Type: String.
* Default: `'OFF'`

`mariadb_server__cnf_general_log_file__group_var` / `mariadb_server__cnf_general_log_file__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#general_log_file)
* Type: String.
* Default: `'/var/log/mariadb/mariadb-general.log'`

`mariadb_server__cnf_innodb_adaptive_hash_index__group_var` / `mariadb_server__cnf_innodb_adaptive_hash_index__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_adaptive_hash_index)
* Type: String.
* Default: `'OFF'`

`mariadb_server__cnf_innodb_adaptive_hash_index_parts__group_var` / `mariadb_server__cnf_innodb_adaptive_hash_index_parts__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_adaptive_hash_index_parts)
* Type: Number.
* Default: `8`

`mariadb_server__cnf_innodb_autoinc_lock_mode__group_var` / `mariadb_server__cnf_innodb_autoinc_lock_mode__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_autoinc_lock_mode)
* Type: Number.
* Default: `1`

`mariadb_server__cnf_innodb_buffer_pool_chunk_size__group_var` / `mariadb_server__cnf_innodb_buffer_pool_chunk_size__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_buffer_pool_chunk_size) (Deprecated and ignored: MariaDB 10.11.12, MariaDB 11.4.6, MariaDB 11.8.2; no longer written to the generated config on these versions, value is derived automatically from `innodb_buffer_pool_size`)
* Type: String or Number.
* Default: 10.6: `'128M'`, 10.11+: unset (the directive is not written, MariaDB derives the value)

`mariadb_server__cnf_innodb_buffer_pool_size__group_var` / `mariadb_server__cnf_innodb_buffer_pool_size__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_buffer_pool_size)
* Raise this on a dedicated database server, where 50 to 70 percent of the RAM is the usual target, and lower it on a small host that also runs Apache and PHP.
* Type: String.
* Default: `'512M'`
* Deviates from the upstream default `'128M'`: this is the setting that decides whether InnoDB serves from memory or from disk, and a database with any real amount of data outgrows 128M immediately.

`mariadb_server__cnf_innodb_doublewrite__group_var` / `mariadb_server__cnf_innodb_doublewrite__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_doublewrite)
* Type: String.
* Default: `'ON'`

`mariadb_server__cnf_innodb_file_per_table__group_var` / `mariadb_server__cnf_innodb_file_per_table__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_file_per_table) (Deprecated: MariaDB 11.0; no longer written to the generated config on MariaDB 11.x)
* Type: String.
* Default: `'ON'`

`mariadb_server__cnf_innodb_flush_log_at_trx_commit__group_var` / `mariadb_server__cnf_innodb_flush_log_at_trx_commit__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_flush_log_at_trx_commit)
* Type: Number.
* Default: `1`

`mariadb_server__cnf_innodb_flush_neighbors__group_var` / `mariadb_server__cnf_innodb_flush_neighbors__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_flush_neighbors)
* Type: Number.
* Default: `0`
* Deviates from the upstream default `1`: flushing neighbouring pages turns random writes into sequential ones, which only pays off on rotational disks and is pure write amplification on SSD and NVMe. Set it back to `1` on a host that really does run on spinning disks.

`mariadb_server__cnf_innodb_io_capacity__group_var` / `mariadb_server__cnf_innodb_io_capacity__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_io_capacity)
* Type: Number.
* Default: `200`

`mariadb_server__cnf_innodb_linux_aio__group_var` / `mariadb_server__cnf_innodb_linux_aio__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_linux_aio). `auto` uses io_uring where the kernel allows it and falls back to libaio otherwise, `io_uring` turns native AIO off entirely where the kernel blocks io_uring. Needs MariaDB 10.11.14, 11.4.8 or 11.8.3 or newer in the respective series; older releases ignore it with a warning in the MariaDB error log. The role does not write it for MariaDB 10.6.
* Type: String. One of `auto`, `aio`, `io_uring`.
* Default: `'aio'` on RHEL, `'auto'` on Debian / Ubuntu
* Deviates from the upstream default `auto` on RHEL: the RHEL 9 and 10 kernels block io_uring (`kernel.io_uring_disabled = 2`), so a MariaDB from the MariaDB repository logs a warning on every start before it falls back to libaio, which `aio` uses right away. Set it to `'auto'` on a host where io_uring is enabled on purpose.

`mariadb_server__cnf_innodb_log_buffer_size__group_var` / `mariadb_server__cnf_innodb_log_buffer_size__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_log_buffer_size)
* Type: String.
* Default: `'16M'`

`mariadb_server__cnf_innodb_log_file_size__group_var` / `mariadb_server__cnf_innodb_log_file_size__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_log_file_size)
* Type: String.
* Default: a quarter of `mariadb_server__cnf_innodb_buffer_pool_size`, at least `'96M'` and at most `'2048M'` (`'128M'` with the default buffer pool of `'512M'`)
* Deviates from the upstream default `'96M'`: a redo log that is small compared to the buffer pool forces frequent checkpoints and limits write throughput. The cap keeps shutdown and crash recovery short, since a larger redo log lets more changed pages pile up that a clean shutdown has to write first, and a shutdown that exceeds `mariadb_server__service_timeout_stop_sec` is killed and followed by a crash recovery. Raise it on a host with heavy write load where `mysql-innodb-log-waits` reports redo log pressure.

`mariadb_server__cnf_innodb_max_dirty_pages_pct__group_var` / `mariadb_server__cnf_innodb_max_dirty_pages_pct__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_max_dirty_pages_pct)
* Type: Number.
* Default: `90`

`mariadb_server__cnf_innodb_max_purge_lag__group_var` / `mariadb_server__cnf_innodb_max_purge_lag__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_max_purge_lag)
* Type: Number.
* Default: `0`

`mariadb_server__cnf_innodb_monitor_disable__group_var` / `mariadb_server__cnf_innodb_monitor_disable__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_monitor_disable)
* Type: String.
* Default: `''`

`mariadb_server__cnf_innodb_open_files__group_var` / `mariadb_server__cnf_innodb_open_files__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_open_files)
* Type: Number.
* Default: `0`

`mariadb_server__cnf_innodb_print_all_deadlocks__group_var` / `mariadb_server__cnf_innodb_print_all_deadlocks__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_print_all_deadlocks)
* Type: String.
* Default: `'OFF'`

`mariadb_server__cnf_innodb_purge_batch_size__group_var` / `mariadb_server__cnf_innodb_purge_batch_size__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_purge_batch_size)
* Type: Number.
* Default: `127`

`mariadb_server__cnf_innodb_read_io_threads__group_var` / `mariadb_server__cnf_innodb_read_io_threads__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_read_io_threads)
* Type: Number.
* Default: `4`

`mariadb_server__cnf_innodb_snapshot_isolation__group_var` / `mariadb_server__cnf_innodb_snapshot_isolation__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_snapshot_isolation).
* Note that `'ON'` requires support from the application: a transaction in `REPEATABLE READ` that tries to modify a row another transaction changed after its snapshot was taken is aborted with `ER_CHECKREAD`. The application has to catch that error and retry the transaction, otherwise the write fails under concurrent load. Turn it on only for applications that are known to handle it.
* Type: String.
* Default: `'OFF'`
* Deviates from the upstream default on MariaDB 11.8, which ships it on; 10.6, 10.11 and 11.4 ship it off.
* Needs MariaDB 10.6.18 or 10.11.8 or newer in the respective series; older releases ignore it with a warning in the MariaDB error log.

`mariadb_server__cnf_innodb_strict_mode__group_var` / `mariadb_server__cnf_innodb_strict_mode__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_strict_mode)
* Type: String.
* Default: `'ON'`

`mariadb_server__cnf_innodb_sync_spin_loops__group_var` / `mariadb_server__cnf_innodb_sync_spin_loops__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_sync_spin_loops)
* Type: Number.
* Default: `30`

`mariadb_server__cnf_innodb_write_io_threads__group_var` / `mariadb_server__cnf_innodb_write_io_threads__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_write_io_threads)
* Type: Number.
* Default: `4`

`mariadb_server__cnf_interactive_timeout__group_var` / `mariadb_server__cnf_interactive_timeout__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#interactive_timeout)
* Type: Number.
* Default: `28800`

`mariadb_server__cnf_join_buffer_size__group_var` / `mariadb_server__cnf_join_buffer_size__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#join_buffer_size)
* Type: String.
* Default: `'256K'`

`mariadb_server__cnf_key_buffer_size__group_var` / `mariadb_server__cnf_key_buffer_size__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#key_buffer_size)
* Type: String.
* Default: `'128M'`

`mariadb_server__cnf_local_infile__group_var` / `mariadb_server__cnf_local_infile__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#local_infile)
* Type: String.
* Default: `'ON'`

`mariadb_server__cnf_lock_wait_timeout__group_var` / `mariadb_server__cnf_lock_wait_timeout__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#lock_wait_timeout)
* Type: Number.
* Default: `86400`

`mariadb_server__cnf_log_bin__group_var` / `mariadb_server__cnf_log_bin__host_var`

* [mariadb.com](https://mariadb.com/docs/server/ha-and-performance/standard-replication/replication-and-binary-log-system-variables#log_bin). Attention: the variable is *not* a boolean! Instead it either requires a string to enable it, or has to be unset. For convenience this role unsets the variable if it is set to `'OFF'`.
* Type: String.
* Default: `''`

`mariadb_server__cnf_log_bin_trust_function_creators__group_var` / `mariadb_server__cnf_log_bin_trust_function_creators__host_var`

* [mariadb.com](https://mariadb.com/docs/server/ha-and-performance/standard-replication/replication-and-binary-log-system-variables#log_bin_trust_function_creators)
* Type: String.
* Default: `'OFF'`

`mariadb_server__cnf_log_error__group_var` / `mariadb_server__cnf_log_error__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#log_error)
* Type: String.
* Default: `'/var/log/mariadb/mariadb.log'`
* Deviates from the upstream default, which leaves the variable unset so the error log goes to stderr: a fixed path outside the data directory can be handed to logrotate and to the `mysql-logfile` check, and it does not change when the host is renamed. Note the consequence: naming a file takes the error log out of stderr, so systemd captures nothing and `journalctl -u mariadb` stays empty. Look in the file, not in the journal.

`mariadb_server__cnf_log_slave_updates__host_var` / `mariadb_server__cnf_log_slave_updates__group_var`

* [mariadb.com](https://mariadb.com/docs/server/ha-and-performance/standard-replication/replication-and-binary-log-system-variables#log_slave_updates)
* Type: String.
* Default: `'OFF'`

`mariadb_server__cnf_long_query_time__group_var` / `mariadb_server__cnf_long_query_time__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#long_query_time)
* Type: Number.
* Default: `10`

`mariadb_server__cnf_lower_case_table_names__group_var` / `mariadb_server__cnf_lower_case_table_names__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#lower_case_table_names)
* Type: Number.
* Default: `0`

`mariadb_server__cnf_max_allowed_packet__group_var` / `mariadb_server__cnf_max_allowed_packet__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#max_allowed_packet)
* Type: String.
* Default: `'16M'`

`mariadb_server__cnf_max_connections__group_var` / `mariadb_server__cnf_max_connections__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#max_connections)
* Type: Number.
* Default: `64`
* Deviates from the upstream default `151`: every connection can allocate its own sort, join and read buffers, so the ceiling is really a memory budget, and 64 covers what most applications open. An application that needs more is not left to guess: the `mysql-connections` check plugin warns once the current connections pass 85 percent of this value, which is the signal to raise it. The extra port keeps an administrator able to log in while it is exhausted.

`mariadb_server__cnf_max_heap_table_size__group_var` / `mariadb_server__cnf_max_heap_table_size__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#max_heap_table_size)
* Type: String.
* Default: `'16M'`

`mariadb_server__cnf_net_read_timeout__group_var` / `mariadb_server__cnf_net_read_timeout__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#net_read_timeout)
* Type: Number.
* Default: `30`

`mariadb_server__cnf_net_write_timeout__group_var` / `mariadb_server__cnf_net_write_timeout__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#net_write_timeout)
* Type: Number.
* Default: `60`

`mariadb_server__cnf_performance_schema__group_var` / `mariadb_server__cnf_performance_schema__host_var`

* [mariadb.com](https://mariadb.com/docs/server/reference/system-tables/performance-schema/performance-schema-system-variables#performance_schema)
* Type: String.
* Default: `'ON'`
* Deviates from the upstream default `'OFF'` because the Linuxfabrik Monitoring Plugins depend on it: `mysql-index-health` reads the `sys` views that the Performance Schema populates and reports UNKNOWN without it, and `mysql-memory` reads its footprint through `SHOW ENGINE PERFORMANCE_SCHEMA STATUS`. Enabling it needs a restart, so a host that only turns it on once a problem appears cannot diagnose that problem. It is not free: measured on MariaDB 11.8.9 with `max_connections` at 64, it costs roughly 95 MiB of resident memory.

`mariadb_server__cnf_plugin_maturity__group_var` / `mariadb_server__cnf_plugin_maturity__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#plugin_maturity). Left empty, so the server keeps its own default and the setting is omitted from the configuration file.
* Type: String.
* Default: `''`

`mariadb_server__cnf_query_cache_limit__group_var` / `mariadb_server__cnf_query_cache_limit__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#query_cache_limit)
* Type: String.
* Default: `'1M'`

`mariadb_server__cnf_query_cache_size__group_var` / `mariadb_server__cnf_query_cache_size__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#query_cache_size)
* Type: Number.
* Default: `0`

`mariadb_server__cnf_query_cache_type__group_var` / `mariadb_server__cnf_query_cache_type__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#query_cache_type)
* Type: String.
* Default: `'OFF'`

`mariadb_server__cnf_server_id__group_var` / `mariadb_server__cnf_server_id__host_var`

* [mariadb.com](https://mariadb.com/docs/server/ha-and-performance/standard-replication/replication-and-binary-log-system-variables#server_id)
* Type: Number.
* Default: `1`

`mariadb_server__cnf_server_raw`

* Raw content which will be appended to the `[server]` section of the MariaDB cnf.
* Type: String.
* Default: unset

`mariadb_server__cnf_skip_name_resolve__group_var` / `mariadb_server__cnf_skip_name_resolve__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#skip_name_resolve)
* Type: String.
* Default: `'OFF'`

`mariadb_server__cnf_slow_query_log__group_var` / `mariadb_server__cnf_slow_query_log__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#slow_query_log)
* Type: String.
* Default: `'OFF'`

`mariadb_server__cnf_slow_query_log_file__group_var` / `mariadb_server__cnf_slow_query_log_file__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#slow_query_log_file)
* Type: String.
* Default: `'/var/log/mariadb/mariadb-slowquery.log'`

`mariadb_server__cnf_socket__group_var` / `mariadb_server__cnf_socket__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#socket)
* Type: String.
* Default: RHEL: `'/var/lib/mysql/mysql.sock'` (follows `mariadb_server__cnf_datadir`), Debian: `'/run/mysqld/mysqld.sock'`

`mariadb_server__cnf_sort_buffer_size__group_var` / `mariadb_server__cnf_sort_buffer_size__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#sort_buffer_size)
* Type: String.
* Default: `'2M'`

`mariadb_server__cnf_sql_mode__group_var` / `mariadb_server__cnf_sql_mode__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#sql_mode)
* Type: String.
* Default: `'STRICT_TRANS_TABLES,ERROR_FOR_DIVISION_BY_ZERO,NO_AUTO_CREATE_USER,NO_ENGINE_SUBSTITUTION'`

`mariadb_server__cnf_table_definition_cache__group_var` / `mariadb_server__cnf_table_definition_cache__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#table_definition_cache)
* Type: Number.
* Default: `600`
* Deviates from the upstream default `400`: the schemas of `sys` and `mysql` alone hold 133 tables, so Nextcloud (463 tables in total) or Icinga Director with IcingaDB (503) exceed 400, and every cached definition costs memory, so it stays close to that.

`mariadb_server__cnf_table_open_cache__group_var` / `mariadb_server__cnf_table_open_cache__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#table_open_cache)
* Type: Number.
* Default: `2000`

`mariadb_server__cnf_table_open_cache_instances__group_var` / `mariadb_server__cnf_table_open_cache_instances__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#table_open_cache_instances)
* Type: Number.
* Default: `8`
* MariaDB lowers the value at startup to what the open files limit allows, without logging it: each instance needs `table_open_cache` times 2 file handles on top of `max_connections`. With `table_open_cache = 2000`, the open files limit the role sets fits 16 instances; for more, raise `mariadb_server__service_limit_nofile`.

`mariadb_server__cnf_tls_version__group_var` / `mariadb_server__cnf_tls_version__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#tls_version)
* Type: String.
* Default: `'TLSv1.2,TLSv1.3'`

`mariadb_server__cnf_tmp_table_size__group_var` / `mariadb_server__cnf_tmp_table_size__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#tmp_table_size)
* Type: String.
* Default: `'16M'`

`mariadb_server__cnf_tmpdir__group_var` / `mariadb_server__cnf_tmpdir__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#tmpdir)
* Type: String.
* Default: `''` (means it defaults either to `$TMPDIR` or `/tmp`)

`mariadb_server__cnf_wait_timeout__group_var` / `mariadb_server__cnf_wait_timeout__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#wait_timeout)
* Type: Number.
* Default: `28800`

Example:
```yaml
# optional - cnf directives
mariadb_server__cnf_aria_pagecache_buffer_size__host_var: '128M'
mariadb_server__cnf_bind_address__host_var: '0.0.0.0'
mariadb_server__cnf_binlog_cache_size__host_var: 32768
mariadb_server__cnf_binlog_expire_logs_seconds__host_var: '9000' # 2.5hrs
mariadb_server__cnf_binlog_format__host_var: 'MIXED'
mariadb_server__cnf_bulk_insert_buffer_size__host_var: '8M'
mariadb_server__cnf_character_set_server__host_var: 'utf8mb4'
mariadb_server__cnf_collation_server__host_var: 'utf8mb4_unicode_ci'
mariadb_server__cnf_datadir__host_var: '/data/mariadb'
mariadb_server__cnf_default_storage_engine__host_var: 'InnoDB'
mariadb_server__cnf_eq_range_index_dive_limit__host_var: 200
mariadb_server__cnf_extra_max_connections__host_var: 10
mariadb_server__cnf_extra_port__host_var: 3308
mariadb_server__cnf_general_log__host_var: 'OFF'
mariadb_server__cnf_general_log_file__host_var: '/var/log/mariadb/mariadb-general.log'
mariadb_server__cnf_innodb_adaptive_hash_index__host_var: 'OFF'
mariadb_server__cnf_innodb_adaptive_hash_index_parts__host_var: 8
mariadb_server__cnf_innodb_autoinc_lock_mode__host_var: 2
mariadb_server__cnf_innodb_buffer_pool_chunk_size__host_var: '{{ (mariadb_server__cnf_innodb_buffer_pool_size__host_var / 64 ) | int }}'
mariadb_server__cnf_innodb_buffer_pool_size__host_var: '{{ (ansible_facts["memtotal_mb"] * 0.8) | int }}M'
mariadb_server__cnf_innodb_doublewrite__host_var: 1
mariadb_server__cnf_innodb_file_per_table__host_var: 'ON'
mariadb_server__cnf_innodb_flush_log_at_trx_commit__host_var: 1
mariadb_server__cnf_innodb_flush_neighbors__host_var: 0
mariadb_server__cnf_innodb_io_capacity__host_var: 200
mariadb_server__cnf_innodb_log_buffer_size__host_var: '20M'
mariadb_server__cnf_innodb_log_file_size__host_var: '1G'
mariadb_server__cnf_innodb_max_dirty_pages_pct__host_var: 90
mariadb_server__cnf_innodb_max_purge_lag__host_var: 0
mariadb_server__cnf_innodb_monitor_disable__host_var: 'all'
mariadb_server__cnf_innodb_open_files__host_var: 0
mariadb_server__cnf_innodb_print_all_deadlocks__host_var: 'OFF'
mariadb_server__cnf_innodb_purge_batch_size__host_var: 127
mariadb_server__cnf_innodb_read_io_threads__host_var: 4
mariadb_server__cnf_innodb_snapshot_isolation__host_var: 'OFF'
mariadb_server__cnf_innodb_strict_mode__host_var: 'ON'
mariadb_server__cnf_innodb_sync_spin_loops__host_var: 30
mariadb_server__cnf_innodb_write_io_threads__host_var: 4
mariadb_server__cnf_interactive_timeout__host_var: 28800
mariadb_server__cnf_join_buffer_size__host_var: '256K'
mariadb_server__cnf_key_buffer_size__host_var: '128M'
mariadb_server__cnf_local_infile__host_var: 'ON'
mariadb_server__cnf_lock_wait_timeout__host_var: 86400
mariadb_server__cnf_log_bin__host_var: 'log_bin'
mariadb_server__cnf_log_bin_trust_function_creators__host_var: 'OFF'
mariadb_server__cnf_log_error__host_var: '/var/log/mariadb/mariadb.log'
mariadb_server__cnf_log_slave_updates__host_var: 'ON'
mariadb_server__cnf_long_query_time__host_var: 10
mariadb_server__cnf_lower_case_table_names__host_var: 0
mariadb_server__cnf_max_allowed_packet__host_var: '16M'
mariadb_server__cnf_max_connections__host_var: 64
mariadb_server__cnf_max_heap_table_size__host_var: '16M'
mariadb_server__cnf_net_read_timeout__host_var: 30
mariadb_server__cnf_net_write_timeout__host_var: 60
mariadb_server__cnf_performance_schema__host_var: 'ON'
mariadb_server__cnf_plugin_maturity__host_var: 'gamma'
mariadb_server__cnf_query_cache_limit__host_var: '1M'
mariadb_server__cnf_query_cache_size__host_var: 0
mariadb_server__cnf_query_cache_type__host_var: 'OFF'
mariadb_server__cnf_server_id__host_var: 1
mariadb_server__cnf_server_raw: |
  encrypt-binlog
  encrypt-tmp-disk-tables
  encrypt-tmp-files
  innodb-encrypt-log
mariadb_server__cnf_skip_name_resolve__host_var: 'ON'
mariadb_server__cnf_slow_query_log__host_var: 'OFF'
mariadb_server__cnf_slow_query_log_file__host_var: '/var/log/mariadb/mariadb-slowquery.log'
mariadb_server__cnf_socket__host_var: '/var/run/mariadb/mariadb.sock' # use /var/run instead of /run to avoid collisions with selinux fcontexts (`File spec /run/mariadb/mariadb\.sock conflicts with equivalency rule '/run /var/run'`)
mariadb_server__cnf_sort_buffer_size__host_var: '2M'
mariadb_server__cnf_sql_mode__host_var: 'STRICT_TRANS_TABLES,ERROR_FOR_DIVISION_BY_ZERO,NO_AUTO_CREATE_USER,NO_ENGINE_SUBSTITUTION'
mariadb_server__cnf_table_definition_cache__host_var: 400
mariadb_server__cnf_table_open_cache__host_var: 3000
mariadb_server__cnf_table_open_cache_instances__host_var: 16
mariadb_server__cnf_tls_version__host_var: 'TLSv1.2,TLSv1.3'
mariadb_server__cnf_tmp_table_size__host_var: '16M'
mariadb_server__cnf_tmpdir__host_var: '/data/tmpdir'
mariadb_server__cnf_wait_timeout__host_var: 28800
```


## Optional Role Variables - `mariadb_server__cnf_*` Config Directives for SSL/TLS

This are a several options and system variables related to [SSL/TLS Connections](https://mariadb.com/docs/server/security/encryption/data-in-transit-encryption/securing-connections-for-client-and-server).

Variables for `z00-linuxfabrik.cnf` directives and their default values, defined and supported by this role for SSL/TLS.

`mariadb_server__cnf_client_ssl_ca__group_var` / `mariadb_server__cnf_client_ssl_ca__host_var`

* Client configuration. Path to the SSL CA file. Will be used to verify the server cert.
* Type: String.
* Default: `'{{ mariadb_server__cnf_ssl_ca__combined_var }}'`

`mariadb_server__cnf_client_ssl_cert__group_var` / `mariadb_server__cnf_client_ssl_cert__host_var`

* Client configuration. Path to an SSL cert that will be used to authenticate against the server.
* Type: String.
* Default: `''`

`mariadb_server__cnf_client_ssl_key__group_var` / `mariadb_server__cnf_client_ssl_key__host_var`

* Client configuration. Path to an SSL key that will be used to authenticate against the server.
* Type: String.
* Default: `''`

`mariadb_server__cnf_client_ssl_verify_server_cert__group_var` / `mariadb_server__cnf_client_ssl_verify_server_cert__host_var`

* Client configuration. Enables/disables verification of the server cert.
* Type: Bool.
* Default: 10.11-: `false`, 11.4+: `true`

`mariadb_server__cnf_require_secure_transport__group_var` / `mariadb_server__cnf_require_secure_transport__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#require_secure_transport)
* Type: String.
* Default: `'OFF'`

`mariadb_server__cnf_ssl_ca__group_var` / `mariadb_server__cnf_ssl_ca__host_var`

* [mariadb.com](https://mariadb.com/docs/server/security/encryption/data-in-transit-encryption/ssltls-system-variables#ssl_ca). Note: the CA should be world-readable (e.g. so that both the server & client can access it).
* Type: String.
* Default: `''`

`mariadb_server__cnf_ssl_cert__group_var` / `mariadb_server__cnf_ssl_cert__host_var`

* [mariadb.com](https://mariadb.com/docs/server/security/encryption/data-in-transit-encryption/ssltls-system-variables#ssl_cert). Note: the role sets the mode of the file to `0644`.
* Type: String.
* Default: `''`

`mariadb_server__cnf_ssl_key__group_var` / `mariadb_server__cnf_ssl_key__host_var`

* [mariadb.com](https://mariadb.com/docs/server/security/encryption/data-in-transit-encryption/ssltls-system-variables#ssl_key). Note: the role sets the owner of the file to `root`, its group to `mysql` and its mode to `0640`, so MariaDB can read it and the tool that issued the certificate can keep renewing it.
* Type: String.
* Default: `''`

Example:
```yaml
# optional - SSL/TLS directives
mariadb_server__cnf_client_ssl_ca__host_var: '/etc/pki/tls/certs/ca.crt'
mariadb_server__cnf_client_ssl_cert__host_var: '/etc/pki/tls/certs/admin1.crt'
mariadb_server__cnf_client_ssl_key__host_var: '/etc/pki/tls/private/admin1.key'
mariadb_server__cnf_client_ssl_verify_server_cert__host_var: true
mariadb_server__cnf_require_secure_transport__host_var: 'ON'
mariadb_server__cnf_ssl_ca__host_var: '/etc/pki/tls/certs/ca.crt'
mariadb_server__cnf_ssl_cert__host_var: '/etc/pki/tls/certs/mariadb-server.crt'
mariadb_server__cnf_ssl_key__host_var: '/etc/pki/tls/private/mariadb-server.key'
```


## Optional Role Variables - `mariadb_server__cnf_*` Config Directives for DARE

To enable [Data Encryption at rest](https://mariadb.com/docs/server/security/encryption/data-at-rest-encryption) (DARE) using the [File Key Management plugin](https://mariadb.com/docs/server/security/encryption/data-at-rest-encryption/key-management-and-encryption-plugins/file-key-management-encryption-plugin), you have to [define the DARE keys](https://mariadb.com/docs/server/security/encryption/data-at-rest-encryption/key-management-and-encryption-plugins/file-key-management-encryption-plugin#creating-the-key-file) in your inventory like so (every encryption key itself needs to be provided in hex-encoded form using 128-bit/16-byte/32 chars, 192-bit/24-byte/48 chars or 256-bit/32-byte/64 chars):

```yaml
# using 256-bit/32-byte/64 chars encryption keys
mariadb_server__dare_keys:
  - key_id: 1
    key: 'a7addd9adea9978fda19f21e6be987880e68ac92632ca052e5bb42b1a506939a'
  - key_id: 2
    key: '49c16acc2dffe616710c9ba9a10b94944a737de1beccb52dc1560abfdd67388b'
  - key_id: 100
    key: '8db1ee74580e7e93ab8cf157f02656d356c2f437d548d5bf16bf2a56932954a3'
```

Variables for `z00-linuxfabrik.cnf` directives and their default values, defined and supported by this role for DARE.

MariaDB ships every one of these switches off. The role turns them all on, because encryption at rest is only meaningful as all-or-nothing: encrypting the tables while the redo log, the binary log and the temporary files stay in plaintext leaves the same rows readable on disk. None of it reaches the configuration file unless `mariadb_server__dare_keys` is set, so a host without DARE keys is unaffected. Note that the key file becomes as critical as the data itself, and that `mariabackup` needs it as well.

`mariadb_server__cnf_encrypt_binlog__group_var` / `mariadb_server__cnf_encrypt_binlog__host_var`

* [mariadb.com](https://mariadb.com/docs/server/ha-and-performance/standard-replication/replication-and-binary-log-system-variables#encrypt_binlog)
* Type: String.
* Default: `'ON'`
* Deviates from the upstream default `'OFF'`, see the note at the top of this section.

`mariadb_server__cnf_encrypt_tmp_files__group_var` / `mariadb_server__cnf_encrypt_tmp_files__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#encrypt_tmp_files)
* Type: String.
* Default: `'ON'`
* Deviates from the upstream default `'OFF'`, see the note at the top of this section.

`mariadb_server__cnf_file_key_management_encryption_algorithm__group_var` / `mariadb_server__cnf_file_key_management_encryption_algorithm__host_var`

* [mariadb.com](https://mariadb.com/docs/server/security/encryption/data-at-rest-encryption/key-management-and-encryption-plugins/file-key-management-encryption-plugin#file_key_management_encryption_algorithm)
* Type: String.
* Default: `'AES_CTR'`

`mariadb_server__cnf_file_key_management_filename__group_var` / `mariadb_server__cnf_file_key_management_filename__host_var`

* [mariadb.com](https://mariadb.com/docs/server/security/encryption/data-at-rest-encryption/key-management-and-encryption-plugins/file-key-management-encryption-plugin#file_key_management_filename)
* Type: String.
* Default: `'/etc/my.cnf.d/keyfile'`

`mariadb_server__cnf_innodb_default_encryption_key_id__group_var` / `mariadb_server__cnf_innodb_default_encryption_key_id__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_default_encryption_key_id)
* Type: Number.
* Default: `1`

`mariadb_server__cnf_innodb_encrypt_log__group_var` / `mariadb_server__cnf_innodb_encrypt_log__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_encrypt_log)
* Type: String.
* Default: `'ON'`
* Deviates from the upstream default `'OFF'`, see the note at the top of this section.

`mariadb_server__cnf_innodb_encrypt_tables__group_var` / `mariadb_server__cnf_innodb_encrypt_tables__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_encrypt_tables)
* Type: String.
* Default: `'ON'`
* Deviates from the upstream default `'OFF'`, see the note at the top of this section.

`mariadb_server__cnf_innodb_encrypt_temporary_tables__group_var` / `mariadb_server__cnf_innodb_encrypt_temporary_tables__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_encrypt_temporary_tables)
* Type: String.
* Default: `'ON'`
* Deviates from the upstream default `'OFF'`, see the note at the top of this section.

`mariadb_server__cnf_innodb_encryption_rotate_key_age__group_var` / `mariadb_server__cnf_innodb_encryption_rotate_key_age__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_encryption_rotate_key_age)
* Type: Number.
* Default: `1`

`mariadb_server__cnf_innodb_encryption_threads__group_var` / `mariadb_server__cnf_innodb_encryption_threads__host_var`

* [mariadb.com](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_encryption_threads)
* Type: Number.
* Default: `4`
* Deviates from the upstream default `0`, which runs no background threads at all, so tables that already exist are never encrypted and keys are never rotated. Any non-zero value makes the feature work; `4` is a starting point, not a tuned figure.

`mariadb_server__cnf_plugin_load_add__group_var` / `mariadb_server__cnf_plugin_load_add__host_var`

* [mariadb.com](https://mariadb.com/docs/server/reference/plugins/plugin-overview#installing-a-plugin-with-plugin-load-add)
* Type: String.
* Default: `'file_key_management'`

Example:
```yaml
# optional - DARE directives
mariadb_server__cnf_encrypt_binlog__host_var: 'ON'
mariadb_server__cnf_encrypt_tmp_files__host_var: 'ON'
mariadb_server__cnf_file_key_management_encryption_algorithm__host_var: 'AES_CTR'
mariadb_server__cnf_file_key_management_filename__host_var: '/etc/my.cnf.d/keyfile'
mariadb_server__cnf_innodb_default_encryption_key_id__host_var: 1
mariadb_server__cnf_innodb_encrypt_log__host_var: 'ON'
mariadb_server__cnf_innodb_encrypt_tables__host_var: 'ON'
mariadb_server__cnf_innodb_encrypt_temporary_tables__host_var: 'ON'
mariadb_server__cnf_innodb_encryption_rotate_key_age__host_var: 1
mariadb_server__cnf_innodb_encryption_threads__host_var: 4
mariadb_server__cnf_plugin_load_add__host_var: 'file_key_management'
```


## Optional Role Variables - `mariadb_server__cnf_*` Config Directives for MariaDB Audit Plugin

This are a several options and system variables related to the [MariaDB Audit Plugin](https://mariadb.com/docs/server/reference/plugins/mariadb-audit-plugin).

`server_audit` is set to `FORCE_PLUS_PERMANENT`, which always enables the plugin. If the plugin cannot be initialized, then the server will fail to start with an error. In addition, the plugin cannot be uninstalled with `UNINSTALL SONAME` or `UNINSTALL PLUGIN` while the server is running.

`mariadb_server__cnf_server_audit_events`

* [mariadb.com](https://mariadb.com/docs/server/reference/plugins/mariadb-audit-plugin/mariadb-audit-plugin-options-and-system-variables#server_audit_events)
* Type: String.
* Default: `'CONNECT,QUERY_DDL'`

`mariadb_server__cnf_server_audit_excl_users`

* [mariadb.com](https://mariadb.com/docs/server/reference/plugins/mariadb-audit-plugin/mariadb-audit-plugin-options-and-system-variables#server_audit_excl_users)
* Type: String.
* Default: `''`

`mariadb_server__cnf_server_audit_file_path`

* [mariadb.com](https://mariadb.com/docs/server/reference/plugins/mariadb-audit-plugin/mariadb-audit-plugin-options-and-system-variables#server_audit_file_path)
* Type: String.
* Default: `'/var/log/mariadb/server_audit.log'`

`mariadb_server__cnf_server_audit_file_rotate_now`

* [mariadb.com](https://mariadb.com/docs/server/reference/plugins/mariadb-audit-plugin/mariadb-audit-plugin-options-and-system-variables#server_audit_file_rotate_now)
* Type: String.
* Default: `'OFF'`

`mariadb_server__cnf_server_audit_file_rotate_size`

* [mariadb.com](https://mariadb.com/docs/server/reference/plugins/mariadb-audit-plugin/mariadb-audit-plugin-options-and-system-variables#server_audit_file_rotate_size)
* Type: String.
* Default: `'10M'`

`mariadb_server__cnf_server_audit_file_rotations`

* [mariadb.com](https://mariadb.com/docs/server/reference/plugins/mariadb-audit-plugin/mariadb-audit-plugin-options-and-system-variables#server_audit_file_rotations)
* Type: Number.
* Default: `9`

`mariadb_server__cnf_server_audit_incl_users`

* [mariadb.com](https://mariadb.com/docs/server/reference/plugins/mariadb-audit-plugin/mariadb-audit-plugin-options-and-system-variables#server_audit_incl_users)
* Type: String.
* Default: `''`

`mariadb_server__cnf_server_audit_logging`

* [mariadb.com](https://mariadb.com/docs/server/reference/plugins/mariadb-audit-plugin/mariadb-audit-plugin-options-and-system-variables#server_audit_logging)
* Type: String.
* Default: `'ON'`

`mariadb_server__cnf_server_audit_output_type`

* [mariadb.com](https://mariadb.com/docs/server/reference/plugins/mariadb-audit-plugin/mariadb-audit-plugin-options-and-system-variables#server_audit_output_type)
* Type: String.
* Default: `'file'`

`mariadb_server__cnf_server_audit_query_log_limit`

* [mariadb.com](https://mariadb.com/docs/server/reference/plugins/mariadb-audit-plugin/mariadb-audit-plugin-options-and-system-variables#server_audit_query_log_limit)
* Type: Number.
* Default: `1024`

`mariadb_server__cnf_server_audit_syslog_facility`

* [mariadb.com](https://mariadb.com/docs/server/reference/plugins/mariadb-audit-plugin/mariadb-audit-plugin-options-and-system-variables#server_audit_syslog_facility)
* Type: String.
* Default: `'LOG_USER'`

`mariadb_server__cnf_server_audit_syslog_ident`

* [mariadb.com](https://mariadb.com/docs/server/reference/plugins/mariadb-audit-plugin/mariadb-audit-plugin-options-and-system-variables#server_audit_syslog_ident)
* Type: String.
* Default: `'mysql-server_auditing'`

`mariadb_server__cnf_server_audit_syslog_info`

* [mariadb.com](https://mariadb.com/docs/server/reference/plugins/mariadb-audit-plugin/mariadb-audit-plugin-options-and-system-variables#server_audit_syslog_info)
* Type: String.
* Default: `''`

`mariadb_server__cnf_server_audit_syslog_priority`

* [mariadb.com](https://mariadb.com/docs/server/reference/plugins/mariadb-audit-plugin/mariadb-audit-plugin-options-and-system-variables#server_audit_syslog_priority)
* Type: String.
* Default: `'LOG_INFO'`

Example:
```yaml
# optional - MariaDB Audit Plugin directives
mariadb_server__cnf_server_audit_events: 'CONNECT,QUERY_DDL'
mariadb_server__cnf_server_audit_excl_users: ''
mariadb_server__cnf_server_audit_file_path: '/var/log/mariadb/server_audit.log'
mariadb_server__cnf_server_audit_file_rotate_now: 'OFF'
mariadb_server__cnf_server_audit_file_rotate_size: '10M'
mariadb_server__cnf_server_audit_file_rotations: '9'
mariadb_server__cnf_server_audit_incl_users: ''
mariadb_server__cnf_server_audit_logging: 'ON'
mariadb_server__cnf_server_audit_output_type: 'FILE'
mariadb_server__cnf_server_audit_query_log_limit: '1024'
mariadb_server__cnf_server_audit_syslog_facility: 'LOG_USER'
mariadb_server__cnf_server_audit_syslog_ident: 'mysql-server_auditing'
mariadb_server__cnf_server_audit_syslog_info: ''
mariadb_server__cnf_server_audit_syslog_priority: 'LOG_INFO'
```


## Optional Role Variables - `mariadb_server__cnf_*` Config Directives for Galera

Install the first node with `--extra-vars='{"mariadb_server__run_galera_new_cluster": true}'` to bootstrap the cluster. Then run the role against the remaining nodes to add them to the cluster.

Set `mariadb_server__admin_user` to the same value for all nodes. Once the nodes are joined, users and databases will be shared, so they only need to be created on one of the nodes.

It is easily possible to add further nodes at a later date (e.g. two additional nodes to an existing 3-node system).

For Galera to work, also set the following variables:
```yaml
mariadb_server__cnf_bind_address__group_var: '0.0.0.0'
mariadb_server__cnf_binlog_format__group_var: 'ROW'
mariadb_server__cnf_default_storage_engine__group_var: 'InnoDB'
mariadb_server__cnf_innodb_autoinc_lock_mode__group_var: 2 # ensure the InnoDB locking mode for generating auto-increment values is set to interleaved lock mode
mariadb_server__cnf_innodb_doublewrite__group_var: 'ON' # this is the default value, and should not be changed
mariadb_server__cnf_innodb_flush_log_at_trx_commit__group_var: 0 #  inconsistencies can always be fixed by recovering from another node
```

`mariadb_server__cnf_sst_encrypt`

* [mariadb.com](https://mariadb.com/docs/galera-cluster/high-availability/state-snapshot-transfers-ssts-in-galera-cluster/mariadb-backup-sst-method#tls)
* Type: Number.
* Default: unset

`mariadb_server__cnf_sst_tcert`

* [mariadb.com](https://mariadb.com/docs/galera-cluster/high-availability/state-snapshot-transfers-ssts-in-galera-cluster/mariadb-backup-sst-method#tls)
* Type: String.
* Default: unset

`mariadb_server__cnf_sst_tkey`

* [mariadb.com](https://mariadb.com/docs/galera-cluster/high-availability/state-snapshot-transfers-ssts-in-galera-cluster/mariadb-backup-sst-method#tls)
* Type: String.
* Default: unset

`mariadb_server__cnf_wsrep_cluster_addresses`

* [mariadb.com](https://mariadb.com/docs/galera-cluster/reference/galera-cluster-system-variables#wsrep_cluster_address). DNS names work as well, IPs are preferred for performance.
* Type: List of strings.
* Default: unset

`mariadb_server__cnf_wsrep_cluster_name`

* [mariadb.com](https://mariadb.com/docs/galera-cluster/reference/galera-cluster-system-variables#wsrep_cluster_name)
* Type: String.
* Default: `'lfops_galera_cluster'`

`mariadb_server__cnf_wsrep_gtid_mode__group_var` / `mariadb_server__cnf_wsrep_gtid_mode__host_var`

* [mariadb.com](https://mariadb.com/docs/galera-cluster/reference/galera-cluster-system-variables#wsrep_gtid_mode)
* Type: String.
* Default: `'OFF'`

`mariadb_server__cnf_wsrep_log_conflicts__group_var` / `mariadb_server__cnf_wsrep_log_conflicts__host_var`

* [mariadb.com](https://mariadb.com/docs/galera-cluster/reference/galera-cluster-system-variables#wsrep_log_conflicts)
* Type: String.
* Default: `'OFF'`

`mariadb_server__cnf_wsrep_node_address`

* [mariadb.com](https://mariadb.com/docs/galera-cluster/reference/galera-cluster-system-variables#wsrep_node_address)
* Type: String.
* Default: `'{{ ansible_facts["default_ipv4"]["address"] }}'`

`mariadb_server__cnf_wsrep_node_name`

* [mariadb.com](https://mariadb.com/docs/galera-cluster/reference/galera-cluster-system-variables#wsrep_node_name)
* Type: String.
* Default: `'{{ ansible_facts["nodename"] }}'`

`mariadb_server__cnf_wsrep_on`

* [mariadb.com](https://mariadb.com/docs/galera-cluster/reference/galera-cluster-system-variables#wsrep_on). Also installs the packages required for Galera.
* Type: Bool.
* Default: `false`

`mariadb_server__cnf_wsrep_provider_options`

* [mariadb.com](https://mariadb.com/docs/galera-cluster/reference/galera-cluster-system-variables#wsrep_provider_options)
* Type: String.
* Default: `'gcache.size=300M; gcache.page_size=300M'`

`mariadb_server__cnf_wsrep_retry_autocommit__group_var` / `mariadb_server__cnf_wsrep_retry_autocommit__host_var`

* [mariadb.com](https://mariadb.com/docs/galera-cluster/reference/galera-cluster-system-variables#wsrep_retry_autocommit)
* Type: Number.
* Default: `1`

`mariadb_server__cnf_wsrep_slave_threads`

* [mariadb.com](https://mariadb.com/docs/galera-cluster/reference/galera-cluster-system-variables#wsrep_slave_threads). Four slave threads can typically saturate one CPU core.
* Type: Number.
* Default: `'{{ 1 if ansible_facts["processor_nproc"] == 1 else (ansible_facts["processor_nproc"] * 2) }}'`

`mariadb_server__run_galera_new_cluster`

* [mariadb.com](https://mariadb.com/docs/server/server-management/starting-and-stopping-mariadb/mariadbd-options#-wsrep-new-cluster). Do not set in the inventory, use via `--extra-vars`. This bootstraps the Galera cluster. Only set this to `true` during the deployment of the first node, or when recovering / restarting a stopped cluster.
* Type: Bool.
* Default: `false`

Example:
```yaml
# optional - Galera directives
mariadb_server__cnf_sst_encrypt: 3 # TLS using OpenSSL encryption with Galera-compatible certificates and keys
mariadb_server__cnf_sst_tcert: '{{ mariadb_server__cnf_ssl_cert__combined_var }}'
mariadb_server__cnf_sst_tkey: '{{ mariadb_server__cnf_ssl_key__combined_var }}'
mariadb_server__cnf_wsrep_cluster_addresses:
  - '192.0.2.10'
  - '192.0.2.20'
  - '192.0.2.30'
mariadb_server__cnf_wsrep_cluster_name: 'lfops_galera_cluster'
mariadb_server__cnf_wsrep_gtid_mode__host_var: 'ON'
mariadb_server__cnf_wsrep_log_conflicts__host_var: 'ON'
mariadb_server__cnf_wsrep_node_address: '192.0.2.10'
mariadb_server__cnf_wsrep_node_name: 'db10'
mariadb_server__cnf_wsrep_on: true
mariadb_server__cnf_wsrep_provider_options: 'gcache.size=300M; gcache.page_size=300M'
mariadb_server__cnf_wsrep_retry_autocommit__host_var: 3
mariadb_server__cnf_wsrep_slave_threads: 4
mariadb_server__cnf_wsrep_sst_auth: 'sst_user:linuxfabrik'
mariadb_server__cnf_wsrep_sst_method: 'mariabackup'
```


## Troubleshooting

**`A MySQL module is required: for Python 2.7 either PyMySQL, or MySQL-python, or for Python 3.X mysqlclient or PyMySQL. Consider setting ansible_python_interpreter to use the intended Python version.`**

* Install the `python3-PyMySQL` library. This can be done using the [linuxfabrik.lfops.python](https://github.com/Linuxfabrik/lfops/tree/main/roles/python) role, or run the full `mariadb_server` playbook, not limited by some tags.

**I always get `[Warning] Access denied for user 'root'@'localhost'` in mariadb.log when running this role.**

* This is due to `check_implicit_admin: true`. This checks if MariaDB allows login as root/nopassword before trying the supplied credentials. If successful, the login_user/login_password passed will be ignored. This is especially needed for the first run of this role.

**I get `IndexError: list index out of range` during "Create, update or delete MariaDB users".**

* Check that the user's `priv` is not set to `[]`. The lowest privileges allowed are `['*.*:USAGE']`.

**The run aborts with `MariaDB X.Y is not supported by this role`**

* The enabled repositories offer a MariaDB version this role ships no configuration template and vars file for. Either pin the host to a supported version, or add the matching `roles/mariadb_server/templates/etc/my.cnf.d/<version>-z00-linuxfabrik.cnf.j2` and `roles/mariadb_server/vars/<version>.yml`, and list the version in `roles/mariadb_server/vars/main.yml`.


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
