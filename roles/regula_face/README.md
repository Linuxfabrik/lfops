# Ansible Role linuxfabrik.lfops.regula_face

This role installs and configures the web service of the [Regula Face SDK](https://docs.regulaforensics.com/) from the RPM package `face-rec-service-cpu`.


*Available in the next LFOps release.*


## How the Role Behaves

* The package is installed in `regula_face__version`, and the playbook locks it to that version with `dnf versionlock`. A full version such as `'8.5.863.2091'` is installed exactly, and no system update moves it. A minor release such as `'8.5'` installs its newest build and locks to the minor release: a system update then installs newer builds of it on its own, restarts the service and has it migrate its database, while the role leaves an installed build alone. To move to another version or minor release, raise the variable and run the whole playbook, or at least `--tags dnf_versionlock,regula_face`: without the lock for the new version, dnf does not find it, and the role stops. Regula asks for a backup of the database before an update. The lock of the former version stays in the lock list; remove it through [dnf_versionlock](https://github.com/Linuxfabrik/lfops/tree/main/roles/dnf_versionlock) with `state: 'absent'`.
* The package starts `face-rec-service.service` right after its installation and restarts it after an update, and the service then creates or migrates its tables in the database. The role therefore creates the user `regula` and deploys the configuration before it installs the package, so that the first start finds its final settings. Never restart the service while it migrates: MariaDB cannot roll back a half-done migration, and the service does not start again until the database is restored.
* `/opt/regula/face-rec-service/config.yaml` is re-rendered on every run and holds only what the role sets; the service uses its built-in default for everything else. Settings the role has no variable for go into `regula_face__raw`. No backup copy is kept, as the file holds the database password.
* The package ships a `.env` file that points the storage to S3 with example credentials, and the service takes from it whatever `config.yaml` does not set. The role deploys it empty and sets the storage to the local file system.
* Detecting and comparing faces works out of the box. The liveness detection and the identification are off, see `regula_face__liveness_enabled` and `regula_face__search_enabled`.
* The service has no authentication, listens on all addresses of the host and speaks plain HTTP. The role manages neither the firewall nor TLS: restrict `regula_face__port` to the hosts of the applications, or put a reverse proxy in front of it.
* The demo web application is off, see `regula_face__demo_app_enabled`.
* The license is an online license: the host has to reach `lic.regulaforensics.com` and `lic2.regulaforensics.com` on port 443. Without a valid license, the service starts, but `/api/readyz` answers `400`. If `regula_face__license_b64` is set, the run fails in that case.
* The service keeps its data below `/opt/regula/face-rec-service`: the liveness sessions in `faceapi-sessions` and the persons of the identification in `faceapi-persons`, and its log files in `logs/`. The service rotates its log files daily and keeps 30 of them. It keeps sessions and persons for good, as Regula ships it, unless `regula_face__liveness_cleanup_enabled` or `regula_face__search_cleanup_enabled` is set. [duplicity](https://github.com/Linuxfabrik/lfops/tree/main/roles/duplicity) backs up `/opt`, the database is covered by the dump of [mariadb_server](https://github.com/Linuxfabrik/lfops/tree/main/roles/mariadb_server).


## Known Limitations

* Regula supports RHEL 9 only and publishes no repository for other releases. On RHEL 10 the role installs the packages built for RHEL 9.
* The role sets up the connection to MariaDB only. Another database takes its own `service.database.connectionString` in `regula_face__raw`.
* Downgrades are not supported.
* According to Regula, the identification is only supported in the container image, not in the RPM package. The role configures it nevertheless.
* The role installs the CPU variant of the package, on x86_64 only.


## Dependent Roles

Any [LFOps playbook](https://github.com/Linuxfabrik/lfops/blob/main/playbooks/README.md) that installs this role runs these for you. Optional ones can be disabled via the playbook's skip variables.

* The Regula repository must be enabled (role: [linuxfabrik.lfops.repo_regula](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_regula)).
* The package must be locked to its version (role: [linuxfabrik.lfops.dnf_versionlock](https://github.com/Linuxfabrik/lfops/tree/main/roles/dnf_versionlock)).
* Optional: a MariaDB server with the database and the account of the service (role: [linuxfabrik.lfops.mariadb_server](https://github.com/Linuxfabrik/lfops/tree/main/roles/mariadb_server)). Skip it if the database runs on another host.
* Optional: OpenSearch as the vector database of the identification (role: [linuxfabrik.lfops.opensearch](https://github.com/Linuxfabrik/lfops/tree/main/roles/opensearch)). The playbook runs it if `regula_face__search_enabled` is set; skip it if OpenSearch runs on another host.


## Requirements

* A license from Regula for the Face SDK.
* 4.5 GB of RAM per worker, according to Regula.
* MariaDB 10.7 or newer.
* For the identification: OpenSearch 2.19 or newer. On a single node, set its default replica count to 0, see the [opensearch](https://github.com/Linuxfabrik/lfops/tree/main/roles/opensearch) role, otherwise the index of the service keeps the cluster yellow.
* For the liveness detection: HTTPS between the clients and the service, which takes a reverse proxy.


## Tags

`regula_face`

* Installs the package.
* Deploys the license and the configuration.
* Ensures the service is in the desired state and waits until it answers.
* Triggers: face-rec-service.service restart.

`regula_face:configure`

* Deploys the license and the configuration.
* Triggers: face-rec-service.service restart.

`regula_face:state`

* Manages the service state (start, stop, enable, disable).
* Triggers: none.


## Mandatory Role Variables

`regula_face__database_login`

* The MariaDB account of the service. The playbook creates it. Username and password may only consist of letters, digits and the characters `.`, `_`, `~` and `-`, as the service cannot read a connection string with percent-encoded characters.
* Type: Dictionary.
* Subkeys:

    * `password`:

        * Mandatory. Password.
        * Type: String.

    * `username`:

        * Mandatory. Username.
        * Type: String.

`regula_face__version`

* The version of `face-rec-service-cpu` to install: a full version, or major.minor for the newest build of that minor release, see "How the Role Behaves". `dnf list --showduplicates face-rec-service-cpu` lists what the repository offers.
* Type: String.

Example:
```yaml
# mandatory
regula_face__database_login:
  username: 'regula_faceapi'
  password: 'linuxfabrik'
regula_face__version: '8.5.863.2091'
```


## Recommended Role Variables

`regula_face__license_b64`

* The content of the license file `regula.license`, Base64-encoded (`base64 --wrap=0 regula.license`), as the file is binary. The role writes it to `/opt/regula/face-rec-service/extBin/unix/regula.license`. Without it, the role leaves a license on the host alone.
* Type: String.
* Default: unset

Example:
```yaml
# recommended
regula_face__license_b64: 'bGludXhmYWJyaWs='
```


## Optional Role Variables

`regula_face__database_host`

* Host of the MariaDB server.
* Type: String.
* Default: `'127.0.0.1'`

`regula_face__database_name`

* Name of the MariaDB database. The playbook creates it.
* Type: String.
* Default: `'regula_faceapi_db'`

`regula_face__database_port`

* Port of the MariaDB server.
* Type: Number.
* Default: `3306`

`regula_face__demo_app_enabled`

* Serves the demo web application of Regula at the root URL of the service.
* Type: Bool.
* Default: `false`
* Deviates from the upstream default `true`: Regula recommends to turn it off in production, since it is meant for testing and adds a web frontend to a service without authentication.

`regula_face__liveness_cleanup_enabled`

* Lets the HouseKeeper of the service remove the liveness transactions that are older than `regula_face__liveness_keep_for`, from the database and from `faceapi-sessions`.
* Type: Bool.
* Default: `false`

`regula_face__liveness_enabled`

* Enables the liveness detection, which stores its sessions in the database and below `faceapi-sessions`.
* Type: Bool.
* Default: `false`

`regula_face__liveness_keep_for`

* Seconds after which a liveness transaction is removed. Only has an effect together with `regula_face__liveness_cleanup_enabled`. The default is one year.
* Type: Number.
* Default: `31536000`

`regula_face__logging_level`

* Log level of the web server.
* Type: String. One of `CRITICAL`, `DEBUG`, `ERROR`, `INFO`, `WARNING`.
* Default: `'INFO'`

`regula_face__metrics_enabled`

* Serves Prometheus metrics at `/metrics`.
* Type: Bool.
* Default: `true`

`regula_face__opensearch_host`

* Host of the OpenSearch server of the identification.
* Type: String.
* Default: `'127.0.0.1'`

`regula_face__opensearch_login`

* The OpenSearch account of the service. Mandatory if `regula_face__search_enabled` is set. The role does not create it.
* Type: Dictionary.
* Default: unset
* Subkeys:

    * `password`:

        * Mandatory. Password.
        * Type: String.

    * `username`:

        * Mandatory. Username.
        * Type: String.

`regula_face__opensearch_port`

* Port of the OpenSearch server.
* Type: Number.
* Default: `9200`

`regula_face__opensearch_use_ssl`

* Connects to OpenSearch over HTTPS. Set it to `false` for an OpenSearch whose security plugin is disabled.
* Type: Bool.
* Default: `true`
* Deviates from the upstream default `false`: the login would otherwise cross the network in plain text, and OpenSearch as deployed by LFOps only answers over HTTPS.

`regula_face__opensearch_verify_certs`

* Verifies the certificate of the OpenSearch server.
* Type: Bool.
* Default: `true`
* Deviates from the upstream default `false`: without it, anyone on the path can pose as the OpenSearch server and read the login.

`regula_face__port`

* TCP port the service listens on.
* Type: Number.
* Default: `41101`

`regula_face__raw`

* Settings for `config.yaml` the role has no variable for, in the structure of `/opt/regula/face-rec-service/config.yaml.example`. They are merged over the settings of the role and win.
* Type: Dictionary.
* Default: `{}`

`regula_face__search_cleanup_enabled`

* Lets the HouseKeeper of the service remove the persons of the identification that are older than `regula_face__search_keep_for`, from the database, the vector database and `faceapi-persons`. These are the persons a search runs against.
* Type: Bool.
* Default: `false`

`regula_face__search_enabled`

* Enables the identification (1:N search), which stores its persons in the database, below `faceapi-persons` and in OpenSearch.
* Type: Bool.
* Default: `false`

`regula_face__search_keep_for`

* Seconds after which a person of the identification is removed. Only has an effect together with `regula_face__search_cleanup_enabled`. The default is one year.
* Type: Number.
* Default: `31536000`

`regula_face__service_enabled`

* Enables or disables the service, analogous to `systemctl enable/disable`.
* Type: Bool.
* Default: `true`

`regula_face__service_state`

* Changes the state of the service, analogous to `systemctl start/stop/restart`.
* Type: String. One of `restarted`, `started`, `stopped`.
* Default: `'started'`

`regula_face__timeout`

* Seconds after which a worker that does not answer is restarted.
* Type: Number.
* Default: `120`

`regula_face__workers`

* Number of worker processes. Each one handles one request at a time and counts as an instance of the license.
* Type: Number.
* Default: `1`

Example:
```yaml
# optional
regula_face__database_host: '192.0.2.10'
regula_face__database_name: 'regula_faceapi_db'
regula_face__database_port: 3306
regula_face__demo_app_enabled: false
regula_face__liveness_cleanup_enabled: true
regula_face__liveness_enabled: true
regula_face__liveness_keep_for: 2592000 # 30 days
regula_face__logging_level: 'WARNING'
regula_face__metrics_enabled: true
regula_face__opensearch_host: '127.0.0.1'
regula_face__opensearch_login:
  username: 'regula-face'
  password: 'linuxfabrik'
regula_face__opensearch_port: 9200
regula_face__opensearch_use_ssl: true
regula_face__opensearch_verify_certs: true
regula_face__port: 41101
regula_face__raw:
  service:
    webServer:
      logging:
        formatter: 'json'
regula_face__search_enabled: true
regula_face__service_enabled: true
regula_face__service_state: 'started'
regula_face__timeout: 60
regula_face__workers: 2
```


## Troubleshooting

**The run aborts with `The service runs, but rejects the license`**

* The reason is in `/opt/regula/face-rec-service/logs/app/facesdk-reader-app.log`, for example `ONLINE_LICENSE_INACTIVE` for a license Regula has not activated or has withdrawn. Check that the host reaches the license servers, and ask Regula about the state of the license.


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
