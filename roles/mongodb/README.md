# Ansible Role linuxfabrik.lfops.mongodb

This role installs and configures a [MongoDB](https://www.mongodb.com/) server, and configures daily database dumps. Optionally, it allows setting up a replica set across multiple members.

Important: When setting up a replica set across members, make sure that there is no data being written on any member until all members have joined the replica set. Else you need to [manually prepare the data files](https://www.mongodb.com/docs/manual/tutorial/expand-replica-set/#data-files) on the to-be-added secondary before joining.

This role is only compatible with the following MongoDB versions:

* 7.0
* 8.0
* 9.0


*Available since LFOps `2.0.0`.*


## How the Role Behaves

* The playbooks that install MongoDB (`mongodb`, `setup_graylog_datanode`, `setup_graylog_server`, `setup_rocketchat`) set the kernel the way the series in `repo_mongodb__version` needs it, through the kernel_settings role: `vm.swappiness` 1, and for MongoDB 8.0 and newer, which are built with Google's TCMalloc, transparent hugepages `always`, their defrag `defer+madvise` and `khugepaged/max_ptes_none` 0. For 7.0, transparent hugepages are `never`. mongod reads these values when it starts and logs a startup warning for each one that differs.
* `mongodb-dump.service` runs with `Nice=19`, best-effort IO priority 7 and `CPUWeight=` / `IOWeight=` of `20` (systemd default: `100`), so the dump does not slow down the application on a busy host. The weights only take effect under contention. `IOWeight=` only has an effect on block devices that use the BFQ IO scheduler; with `none` or `mq-deadline`, as on a RHEL 9 VM with virtio disks, it is ignored. The IO class is deliberately not `idle`: the file-based method keeps the instance write-locked while it copies the data directory, and an idle copy could stretch that lock.
* The password of `mongodb__dump_user` is stored as the systemd credential `mongodb-dump-login.json`. With systemd 251 and newer (RHEL 9 and newer, Debian 12 and newer, Ubuntu 24.04 and newer), it is encrypted in `/etc/credstore.encrypted/` with the host key `/var/lib/systemd/credential.secret`, which the default backup does not include, and `mongodb-dump.service` decrypts it to `/run/credentials/mongodb-dump.service/` while it runs. On RHEL 8 and Ubuntu 22.04, it stays in plain text in `/etc/credstore/`, readable by root only. Root can read it either way. The password does not show up in the process list.
* Run the dump with `systemctl start mongodb-dump.service`. Started directly, `/usr/local/libexec/mongodb-dump` cannot read the encrypted password.
* On a host with a TPM2 chip, the encrypted password is also bound to the Secure Boot state. After a firmware or Secure Boot update, the dump fails until the role runs again.
* `mongodb-dump.service` fails if `mongodump` fails, so a broken dump shows up as a failed unit.
* After a successful run, `mongodb-dump.service` updates the modification time of the empty file `/var/lib/mongodb-dump/last-success`. Monitoring checks the age of this file, which every user may read, instead of the dump itself. A run that skips the dump because of `mongodb__dump_only_if_hidden` leaves the file alone, so check the dump age on the hidden member only.
* With `mongodb__dump_method_file_based`, `mongodb-dump.service` write-locks the instance (`db.fsyncLock()`) while it copies the data directory, and fails without copying anything if it cannot lock it. For this, the role grants `mongodb__dump_user` the MongoDB role `lfopsFsyncLock`, which only allows the `fsync` and `unlock` actions, in addition to the built-in `backup` role. Disabling the file-based method drops the role again.
* The playbook `linuxfabrik.lfops.mongodb` manages one host at a time (`serial: 1`). After restarting `mongod.service`, the role waits until the replica set is healthy again before Ansible moves on to the next member, so a restart never takes more than one member down. The members follow the inventory order, not their role in the replica set, so restarting the primary triggers an election.


## Known Limitations

* On Debian 13 and Ubuntu 26.04, MongoDB offers 9.0 only.
* On Ubuntu 24.04, MongoDB offers 8.0 and 9.0 only.
* The `mongodb:upgrade` tag does not order the members of a replica set by their role. Upgrade the primary last by running it with `--limit`, see [Upgrading MongoDB](#upgrading-mongodb).


## Dependent Roles

Any [LFOps playbook](https://github.com/Linuxfabrik/lfops/blob/main/playbooks/README.md) that installs this role runs these for you. Optional ones can be disabled via the playbook's skip variables.

* The official [MongoDB repository](https://www.mongodb.com/docs/manual/tutorial/install-mongodb-on-red-hat/#install-mongodb-community-edition) must be enabled (role: [linuxfabrik.lfops.repo_mongodb](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_mongodb)).
* On Rocky 9+, the EPEL repository (role: [linuxfabrik.lfops.repo_epel](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_epel)) and the CRB ("Code Ready Builder") repository (role: [linuxfabrik.lfops.repo_baseos](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_baseos)) must be enabled so `python3-virtualenv` can be installed.


## Replica Set Setup

Important: When setting up a replica set across members, make sure that there is no data being written on any member until all members have joined the replica set. Else you need to [manually prepare the data files](https://www.mongodb.com/docs/manual/tutorial/expand-replica-set/#data-files) on the to-be-added secondary before joining.

To setup a replica set from scratch:

* Choose a name via the `mongodb__conf_replication_repl_set_name__*_var` (needs to be the same for all members).
* Make sure that the cluster members can reach each other by setting `mongodb__conf_net_bind_ip` accordingly.
* For production use, also make sure that `mongodb__conf_security_authorization` is enabled and `mongodb__keyfile_content` is set for all members.
* Set `mongodb__repl_set_skip_init` for all the secondaries.
* Rollout against the secondaries.
* Set `mongodb__repl_set_members` on the primary (see below).
* Rollout against the primary to initiate the replica set with the given members.
* Check the state of the cluster by using `mongosh --username mongodb-admin --password --eval 'rs.status()'` on any member. The output should contain all configured members.


## Upgrading MongoDB

MongoDB upgrades one major release at a time (7.0 to 8.0, then 8.0 to 9.0), and each step needs the featureCompatibilityVersion (FCV) of the installed series. The FCV decides which features and data formats are active. While it stays on the old series, the old binaries can still be installed again; after raising it, a downgrade needs MongoDB support. Read the [release notes](https://www.mongodb.com/docs/manual/release-notes/) of the target series before upgrading, they list incompatibilities with kernel or OpenSSL versions that the upgrade procedure does not mention.

1. Make sure a recent dump exists: `systemctl start mongodb-dump.service`.
2. Stop the applications using MongoDB.
3. Set `repo_mongodb__version` to the next series, e.g. `'8.0'`.
4. Run the playbook with `--tags repo_mongodb,kernel_settings,mongodb:upgrade`, so the kernel settings of the new series are in place before mongod starts again. The role aborts before changing anything if the repository offers a series the installed one cannot be upgraded to, or if the FCV is not the installed series. Otherwise, it stops `mongod.service`, upgrades the `mongodb-org*` packages, deploys `/etc/mongod.conf` for the new series and starts `mongod.service` again.
5. Start the applications again.
6. After a burn-in period, set `mongodb__feature_compatibility_version` to the new series, e.g. `'8.0'`, and run the playbook with `--tags mongodb:fcv`. Until then, every run of the role reminds you at the end of the play.

On a replica set with several members, upgrade one member per run with `--limit`: the secondaries first, then run `rs.stepDown()` on the primary and upgrade it last. Raise the FCV once all members run the new series.


## Tags

`mongodb`

* Installs and configures MongoDB.
* Plus all of the tags below, except `mongodb:upgrade`.
* Triggers: restart mongod.service.

`mongodb:dump`

* Configures the database dumping (backups).
* Triggers: none.

`mongodb:fcv`

* Sets the featureCompatibilityVersion to `mongodb__feature_compatibility_version`, on the primary only.
* Reports at the end of the play if the featureCompatibilityVersion is older than the installed series.
* Triggers: none.

`mongodb:state`

* Manages the state of the mongod service.
* Triggers: none.

`mongodb:upgrade`

* Not run by default, only when the tag is given explicitly.
* Upgrades MongoDB to the newest version the repository offers, see [Upgrading MongoDB](#upgrading-mongodb).
* Triggers: none.

`mongodb:users`

* Manages the MongoDB users.
* Triggers: none.


## Recommended Role Variables

`mongodb__admin_user`

* The main user account for the database administrator. This is required when authorization is enabled by `mongodb__conf_security_authorization`. To create additional ones, use the `mongodb__users__*_var` variables.
* Type: Dictionary.
* Default: unset
* Subkeys:

    * `username`:

        * Mandatory. Username.
        * Type: String.

    * `password`:

        * Mandatory. Password.
        * Type: String.

`mongodb__conf_security_authorization`

* [mongodb.com](https://www.mongodb.com/docs/manual/reference/configuration-options/#mongodb-setting-security.authorization)
* Must be enabled to manage MongoDB users. The role authenticates as `mongodb__admin_user`, which only exists when authorization is enabled. Defining `mongodb__admin_user`, `mongodb__dump_user` or `mongodb__users__*_var` while this is disabled aborts the role.
* Type: Bool.
* Default: `false`

`mongodb__dump_user`

* The MongoDB user for dumping the database when Role-Based Access Control is enabled (`mongodb__conf_security_authorization`).
* Type: Dictionary.
* Default: unset
* Subkeys:

    * `auth_database`:

        * Optional. Database to authenticate against.
        * Type: String.
        * Default: `'admin'`

    * `username`:

        * Mandatory. Username.
        * Type: String.

    * `password`:

        * Mandatory. Password.
        * Type: String.

Example:
```yaml
# recommended
mongodb__admin_user:
  username: 'mongodb-admin'
  password: 'linuxfabrik'
mongodb__conf_security_authorization: true
mongodb__dump_user:
  username: 'mongodb-dump'
  password: 'linuxfabrik'
```


## Optional Role Variables

`mongodb__conf_net_bind_ip`

* List of the IPs on which MongoDB should be available. Make sure that the first address in the list is reachable by the server itself, and to set the first address to `'localhost'` if you need to use the [localhost exception](https://www.mongodb.com/docs/manual/core/localhost-exception/) to create the first DBA. Have a look at [mongodb.com](https://www.mongodb.com/docs/manual/reference/configuration-options/#mongodb-setting-net.bindIp).
* Type: List.
* Default: `['localhost']`

`mongodb__conf_net_port`

* The port on which MongoDB should be available.
* Type: Number.
* Default: `27017`

`mongodb__conf_replication_oplog_size_mb`

* [mongodb.com](https://www.mongodb.com/docs/manual/reference/configuration-options/#mongodb-setting-replication.oplogSizeMB)
* Type: Number.
* Default: unset

`mongodb__conf_replication_repl_set_name__host_var` / `mongodb__conf_replication_repl_set_name__group_var`

* Set this to enable replication. Have a look at [mongodb.com](https://www.mongodb.com/docs/manual/reference/configuration-options/#mongodb-setting-replication.replSetName). Will be initiated automatically (have a look at `mongodb__repl_set_skip_init`). For the usage in `host_vars` / `group_vars` (can only be used in one group at a time).
* Type: String.
* Default: unset

`mongodb__conf_storage_directory_per_db`

* [mongodb.com](https://www.mongodb.com/docs/manual/reference/configuration-options/#mongodb-setting-storage.directoryPerDB)
* Type: Bool.
* Default: `true`

`mongodb__conf_storage_engine_raw`

* [mongodb.com](https://www.mongodb.com/docs/manual/reference/configuration-options/#mongodb-setting-storage.engine)
* Type: String.
* Default: unset

`mongodb__conf_storage_journal_commit_interval_ms`

* [mongodb.com](https://www.mongodb.com/docs/manual/reference/configuration-options/#mongodb-setting-storage.journal.commitIntervalMs)
* Type: Number.
* Default: `100`

`mongodb__conf_storage_journal_enabled`

* Enable or disable the durability journal to ensure data files remain valid and recoverable.
* Type: Bool.
* Default: `true`

`mongodb__dump_method_file_based`

* Use this to create file based backups by locking the instance and copying its data directory (`/var/lib/mongo`, `/var/lib/mongodb` on Debian and Ubuntu) below `mongodb__dump_method_file_based_backup_dir`. This is recommended when using `mongodb__dump_method_mongodump` is too slow.
* Type: Bool.
* Default: `false`

`mongodb__dump_method_file_based_backup_dir`

* Where to store the file-based backup.
* Type: String.
* Default: `'/backup/var-lib-mongo'`

`mongodb__dump_method_mongodump`

* Use `mongodump` to create database dumps. This is recommended since it allows the most flexible restores.
* Type: Bool.
* Default: `true`

`mongodb__dump_method_mongodump_backup_dir`

* Where to store the `mongodump`-based backup.
* Type: String.
* Default: `'/backup/mongodb-dump'`

`mongodb__dump_on_calendar`

* The `OnCalendar` definition for the systemd timer. Have a look at `man systemd.time(7)` for the format.
* Type: String.
* Default: `'*-*-* 21:{{ 59 | random(start=0, seed=inventory_hostname) }}:00'`

`mongodb__dump_only_if_hidden`

* Use this to only run the backup if the instance is hidden. This is useful in a MongoDB cluster setup.
* Type: Bool.
* Default: `false`

`mongodb__dump_use_oplog`

* Use this to capture incoming write operations during the dump operation to ensure that the backups reflect a consistent data state. Note that this only works on cluster setups or with replica sets. Such a dump has to be restored with `mongorestore --oplogReplay`, otherwise the captured operations are ignored and the restore is as inconsistent as one taken without this option.
* Type: Bool.
* Default: `false`

`mongodb__feature_compatibility_version`

* The [featureCompatibilityVersion](https://www.mongodb.com/docs/manual/reference/command/setFeatureCompatibilityVersion/) to set on the primary, e.g. `'8.0'`. Raising it cannot be undone without MongoDB support, see [Upgrading MongoDB](#upgrading-mongodb). It cannot be newer than the installed series. Empty leaves it alone.
* Type: String.
* Default: `''`

`mongodb__repl_set_skip_init`

* Set this to skip the initiation of the replica set. Note: Set this on all secondaries when setting up a replica set across members.
* Type: Bool.
* Default: `false`

`mongodb__service_enabled`

* Enables or disables the service, analogous to `systemctl enable/disable`.
* Type: Bool.
* Default: `true`

`mongodb__service_state`

* Changes the state of the service, analogous to `systemctl start/stop/restart/reload`. Possible options: `started`, `stopped`, `restarted`, `reloaded`.
* Type: String.
* Default: `'started'`

`mongodb__users__group_var` / `mongodb__users__host_var`

* List of dictionaries of users to create (this is NOT used for the first DBA user - here, use `mongodb__admin_user`). For the usage in `host_vars` / `group_vars` (can only be used in one group at a time). Requires `mongodb__conf_security_authorization` to be enabled.
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `username`:

        * Mandatory. Username.
        * Type: String.

    * `password`:

        * Mandatory. Password.
        * Type: String.

    * `database`:

        * Mandatory. Database in which the user should be.
        * Type: String.

    * `roles`:

        * Optional. Either name of one of the [built-in roles](https://www.mongodb.com/docs/manual/reference/built-in-roles), or list of dictionaries with `db` and `role`.
        * Type: String or List.

    * `state`:

        * Optional. State of the user. Possible options: `present`, `absent`.
        * Type: String.
        * Default: `'present'`

Example:
```yaml
# optional
mongodb__conf_net_bind_ip:
  - '127.0.0.1'
mongodb__conf_net_port: 27017
mongodb__conf_replication_oplog_size_mb: 50
mongodb__conf_replication_repl_set_name__host_var: 'replSet1'
mongodb__conf_storage_directory_per_db: true
mongodb__conf_storage_engine_raw: |-
  engine: "wiredTiger"
    wiredTiger:
      engineConfig:
        cacheSizeGB: 1
        journalCompressor: none
        directoryForIndexes: false
      collectionConfig:
        blockCompressor: none
      indexConfig:
        prefixCompression: false
mongodb__conf_storage_journal_commit_interval_ms: 100
mongodb__conf_storage_journal_enabled: true
mongodb__dump_method_file_based: false
mongodb__dump_method_file_based_backup_dir: '/backup/var-lib-mongo'
mongodb__dump_method_mongodump: true
mongodb__dump_method_mongodump_backup_dir: '/backup/mongodb-dump'
mongodb__dump_on_calendar: ''
mongodb__dump_only_if_hidden: false
mongodb__dump_use_oplog: true
mongodb__feature_compatibility_version: '8.0'
mongodb__service_enabled: true
mongodb__service_state: 'started'
mongodb__repl_set_skip_init: false
mongodb__users__host_var:
  - username: 'app1'
    password: 'linuxfabrik'
    database: 'app1'
    roles: 'readWrite'
    state: 'present'
```


## Optional Role Variables - Replica Set

`mongodb__keyfile_content`

* The content of the MongoDB keyfile which is used for [internal authentication](https://www.mongodb.com/docs/manual/core/security-internal-authentication/) between the members. Setting this automatically adjusts the MongoDB config to use the keyfile. The content can be generated using `openssl rand -base64 756`.
* Type: String.
* Default: unset

`mongodb__repl_set_members`

* List of dictionaries of all the members (including the primary) which should be part of the replica set.
* Type: List of dictionaries.
* Default: `['localhost:27017']`
* Subkeys:

    * `host`:

        * Mandatory. Hostname and optionally, the port number, of the set member.
        * Type: String.

    * Any other [Replica Set Configuration Field](https://www.mongodb.com/docs/manual/reference/replica-configuration/#replica-set-configuration-fields).

Example:
```yaml
# replica set
mongodb__keyfile_content: |-
  5Ku/Zd0QhNCiWICdejkGEPOKhhI08mYNJAKY1RBec8OiEmcNFIWMgiMcKaLLYFmY
  sD2WteR5ebZltlsp2wFuQ6V29iwnZ3m7MALDH6nQZ72cHbgaicaEL7fz8epPr9N+
  Xfdn5gt9AyTQIspTBa2l6fjAC2kGBhpf0qTHOpCZw/IWQJcnEBp80ymAjEub5MnS
  yn5dG+QJ0c28jHRnEdQbK2Ss1In21qAPEvlwa/3btB+fOxFMR3COlt/55I+10izx
  ABuUlwHMj4j4snh7JFOd7qbEsN5XE8zFvcnUlw1CxWtg6RvGJ5tCkliW1UcLZ0NF
  MXX3b6pbee5d5SgpyzXVgenLvaXO3CIi1mY2G2+8+8fcLd4D4c9phAnzARsMLdUR
  ACYv+0qs7A6JdvItnmNKDbF2pTsJMGa92+c/zSbay2bHiv0Gx9kX/HbLdMbSsFCn
  TCFN0OwhakRIhGOf1utYu2l03mE007bu+8kDzr+ZnDu6ih4NGt28OzWxzgZU8qlT
  vz7UOeNz4S9TCsx3exqwhKssOEfTmuUckkKINeXYvCzO9RdxTpznApth8DihdLg8
  8Nb4CajaahCmyQ4yYKYIh5N8hQ3CioFWe9ZC+fq/0Rz/UTXbET7Y453CdEHa6TBe
  tjJlBcMFbDgvemKcGW7JPCC5EdfGIQIlcOhgpWKgduevXr2+07YG2LxuN7pw/pGV
  oeC/Dm1WMHqb81jjrjnf2gENDRPtniHr/GyXQmNnB9e+WqBgwkqYzrMEu/jqbo7e
  SErBq6Nd1BdhveaPnTanQjDaEHnC6s5LS+vDBZcJue+kx/OqIbVHmxbm0DziOTM9
  2q1LXXSUxOVPlFmlM0xf45qLHtZ6d1i2Ejz1JOOPvzpbF61s0S7NslUh5RL+411p
  S4W8KlvezgcANfLzsADMez5tdGsgHoZ3Jn0aUql/5fGKLGg/aQO3ah5JGrXfWt5X
  n4HrWwbzWW5Nw2pRC6kcjgwfTWsjoVrNtGTViPZ156x3vYt5
mongodb__repl_set_members:
  - host: 'node1.example.com'
  - host: 'node2.example.com:27018'
  - host: 'node3.example.com'
```


## Troubleshooting

**The run aborts with `MongoDB X.Y is not supported by this role on <os_family>`**

* The enabled repositories offer a MongoDB version this role has no configuration template for on this OS family. Either pin the host to a supported version, or add the matching `roles/mongodb/templates/etc/<os_family>-<version>-mongod.conf.j2` template and list the version in `roles/mongodb/vars/main.yml`.


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
