# Ansible Role linuxfabrik.lfops.regula_document_reader

This role installs and configures the web service of the [Regula Document Reader SDK](https://docs.regulaforensics.com/) from the RPM package `regula-document-reader-webapi`.


*Available in the next LFOps release.*


## How the Role Behaves

* The package is installed in `regula_document_reader__version`, and the playbook locks it to that version with `dnf versionlock`. A full version such as `'9.11.324220.2422'` is installed exactly, and no system update moves it. A minor release such as `'9.11'` installs its newest build and locks to the minor release: a system update then installs newer builds of it on its own, restarts the service and has it migrate its database, while the role leaves an installed build alone. To move to another version or minor release, raise the variable and run the whole playbook, or at least `--tags dnf_versionlock,regula_document_reader`: without the lock for the new version, dnf does not find it, and the role stops. Regula asks for a backup of the database before an update. The lock of the former version stays in the lock list; remove it through [dnf_versionlock](https://github.com/Linuxfabrik/lfops/tree/main/roles/dnf_versionlock) with `state: 'absent'`.
* The package starts `regula-document-reader-webapi.service` right after its installation and restarts it after an update, and the service then creates or migrates its tables in the database. The role therefore creates the user `regula` and deploys the configuration before it installs the package, so that the first start finds its final settings. Never restart the service while it migrates: MariaDB cannot roll back a half-done migration, and the service does not start again until the database is restored.
* `/opt/regula/document-reader-webapi/config.yaml` is re-rendered on every run and holds only what the role sets; the service uses its built-in default for everything else. Settings the role has no variable for go into `regula_document_reader__raw`. No backup copy is kept, as the file holds the database password.
* The service has no authentication, listens on all addresses of the host and speaks plain HTTP. The role manages neither the firewall nor TLS: restrict `regula_document_reader__port` to the hosts of the applications, or put a reverse proxy in front of it.
* The demo web application is off, see `regula_document_reader__demo_app_enabled`.
* The license is an online license: the host has to reach `lic.regulaforensics.com` and `lic2.regulaforensics.com` on port 443. Without a valid license, the service starts, but `/api/readyz` answers `400`. If `regula_document_reader__license_b64` is set, the run fails in that case.
* The service keeps its data below `/opt/regula/document-reader-webapi`: the transactions of the Session API in `docreader-transactions`, and its log files in `logs/`. The service rotates its log files daily and keeps 30 of them. It keeps the transactions for good, as Regula ships it, unless `regula_document_reader__session_api_cleanup_enabled` is set. [duplicity](https://github.com/Linuxfabrik/lfops/tree/main/roles/duplicity) backs up `/opt`, the database is covered by the dump of [mariadb_server](https://github.com/Linuxfabrik/lfops/tree/main/roles/mariadb_server).


## Known Limitations

* Regula supports RHEL 9 only and publishes no repository for other releases. On RHEL 10 the role installs the packages built for RHEL 9.
* The role sets up the connection to MariaDB only. Another database takes its own `service.database.connectionString` in `regula_document_reader__raw`.
* Downgrades are not supported.


## Dependent Roles

Any [LFOps playbook](https://github.com/Linuxfabrik/lfops/blob/main/playbooks/README.md) that installs this role runs these for you. Optional ones can be disabled via the playbook's skip variables.

* The Regula repository must be enabled (role: [linuxfabrik.lfops.repo_regula](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_regula)).
* The package must be locked to its version (role: [linuxfabrik.lfops.dnf_versionlock](https://github.com/Linuxfabrik/lfops/tree/main/roles/dnf_versionlock)).
* Optional: a MariaDB server with the database and the account of the service (role: [linuxfabrik.lfops.mariadb_server](https://github.com/Linuxfabrik/lfops/tree/main/roles/mariadb_server)). Skip it if the database runs on another host.


## Requirements

* A license from Regula for the Document Reader SDK.
* 3.5 GB of RAM per worker, according to Regula.
* MariaDB 10.7 or newer.
* Regula asks for the package `libxcrypt-compat`, which the role installs.


## Tags

`regula_document_reader`

* Installs the package.
* Deploys the license and the configuration.
* Ensures the service is in the desired state and waits until it answers.
* Triggers: regula-document-reader-webapi.service restart.

`regula_document_reader:configure`

* Deploys the license and the configuration.
* Triggers: regula-document-reader-webapi.service restart.

`regula_document_reader:state`

* Manages the service state (start, stop, enable, disable).
* Triggers: none.


## Mandatory Role Variables

`regula_document_reader__database_login`

* The MariaDB account of the service. The playbook creates it.
* Type: Dictionary.
* Subkeys:

    * `password`:

        * Mandatory. Password.
        * Type: String.

    * `username`:

        * Mandatory. Username.
        * Type: String.

`regula_document_reader__version`

* The version of `regula-document-reader-webapi` to install: a full version, or major.minor for the newest build of that minor release, see "How the Role Behaves". `dnf list --showduplicates regula-document-reader-webapi` lists what the repository offers.
* Type: String.

Example:
```yaml
# mandatory
regula_document_reader__database_login:
  username: 'regula_docreader'
  password: 'linuxfabrik'
regula_document_reader__version: '9.11.324220.2422'
```


## Recommended Role Variables

`regula_document_reader__license_b64`

* The content of the license file `regula.license`, Base64-encoded (`base64 --wrap=0 regula.license`), as the file is binary. The role writes it to `/opt/regula/document-reader-webapi/extBin/unix/regula.license`. Without it, the role leaves a license on the host alone.
* Type: String.
* Default: unset

Example:
```yaml
# recommended
regula_document_reader__license_b64: 'bGludXhmYWJyaWs='
```


## Optional Role Variables

`regula_document_reader__database_host`

* Host of the MariaDB server.
* Type: String.
* Default: `'127.0.0.1'`

`regula_document_reader__database_name`

* Name of the MariaDB database. The playbook creates it.
* Type: String.
* Default: `'regula_docreader_db'`

`regula_document_reader__database_port`

* Port of the MariaDB server.
* Type: Number.
* Default: `3306`

`regula_document_reader__demo_app_enabled`

* Serves the demo web application of Regula at the root URL of the service.
* Type: Bool.
* Default: `false`
* Deviates from the upstream default `true`: Regula recommends to turn it off in production, since it is meant for testing and adds a web frontend to a service without authentication.

`regula_document_reader__logging_level`

* Log level of the web server.
* Type: String. One of `CRITICAL`, `DEBUG`, `ERROR`, `INFO`, `WARNING`.
* Default: `'INFO'`

`regula_document_reader__metrics_enabled`

* Serves Prometheus metrics at `/metrics`.
* Type: Bool.
* Default: `false`

`regula_document_reader__port`

* TCP port the service listens on.
* Type: Number.
* Default: `8080`

`regula_document_reader__raw`

* Settings for `config.yaml` the role has no variable for, in the structure of `/opt/regula/document-reader-webapi/config.yaml.example`. They are merged over the settings of the role and win.
* Type: Dictionary.
* Default: `{}`

`regula_document_reader__service_enabled`

* Enables or disables the service, analogous to `systemctl enable/disable`.
* Type: Bool.
* Default: `true`

`regula_document_reader__service_state`

* Changes the state of the service, analogous to `systemctl start/stop/restart`.
* Type: String. One of `restarted`, `started`, `stopped`.
* Default: `'started'`

`regula_document_reader__session_api_cleanup_enabled`

* Lets the HouseKeeper of the service remove the transactions of the Session API that are older than `regula_document_reader__session_api_keep_for`, from the database and from `docreader-transactions`.
* Type: Bool.
* Default: `false`

`regula_document_reader__session_api_enabled`

* Enables the server-side verification (Session API), which stores its transactions in the database and below `docreader-transactions`.
* Type: Bool.
* Default: `false`

`regula_document_reader__session_api_keep_for`

* Seconds after which a transaction of the Session API is removed. Only has an effect together with `regula_document_reader__session_api_cleanup_enabled`. The default is one year.
* Type: Number.
* Default: `31536000`

`regula_document_reader__timeout`

* Seconds after which a worker that does not answer is restarted.
* Type: Number.
* Default: `30`

`regula_document_reader__workers`

* Number of worker processes. Each one handles one request at a time and counts as an instance of the license.
* Type: Number.
* Default: `1`

Example:
```yaml
# optional
regula_document_reader__database_host: '192.0.2.10'
regula_document_reader__database_name: 'regula_docreader_db'
regula_document_reader__database_port: 3306
regula_document_reader__demo_app_enabled: false
regula_document_reader__logging_level: 'WARNING'
regula_document_reader__metrics_enabled: true
regula_document_reader__port: 8080
regula_document_reader__raw:
  service:
    webServer:
      logging:
        formatter: 'json'
regula_document_reader__service_enabled: true
regula_document_reader__service_state: 'started'
regula_document_reader__session_api_cleanup_enabled: true
regula_document_reader__session_api_enabled: true
regula_document_reader__session_api_keep_for: 2592000 # 30 days
regula_document_reader__timeout: 60
regula_document_reader__workers: 2
```


## Troubleshooting

**The run aborts with `The service runs, but rejects the license`**

* The reason is in `/opt/regula/document-reader-webapi/logs/app/docreader-app.log`, for example `ONLINE_LICENSE_INACTIVE` for a license Regula has not activated or has withdrawn. Check that the host reaches the license servers, and ask Regula about the state of the license.


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
