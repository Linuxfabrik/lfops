# Ansible Role linuxfabrik.lfops.hapi_fhir

This role runs a [HAPI FHIR](https://hapifhir.io/) server, the open source FHIR server of the [hapi-fhir-jpaserver-starter](https://github.com/hapifhir/hapi-fhir-jpaserver-starter) project, as a Podman container against an existing PostgreSQL database. It installs FHIR implementation guides, loads FHIR resources, and optionally enables HAPI FHIR Master Data Management (MDM).


*Available in the next LFOps release.*


## How the Role Behaves

* The container runs the upstream image `docker.io/hapiproject/hapi` as a rootful Quadlet, `hapi-fhir-container.service`. The server inside runs as the unprivileged UID 65532, without capabilities, without the right to gain privileges and on a read-only root file system. It keeps all its data in the database, so the container has no volume and can be removed and recreated at any time.
* The server has no authentication: whoever reaches the port reads and writes every resource. The container uses the network of the host and listens on all its addresses, so that the host firewall alone decides who gets through, which it would not for a port published by Podman. Restrict `hapi_fhir__port` to the hosts of the applications.
* `/etc/hapi-fhir/application.yaml` is re-rendered on every run and merged by the server over the settings of the image. Settings the role has no variable for go into `hapi_fhir__raw`.
* The database login is stored as the systemd credential `hapi-fhir-database-login.yaml`, not in `application.yaml`. With systemd 251 and newer (RHEL 9 and newer), it is encrypted in `/etc/credstore.encrypted/` with the host key `/var/lib/systemd/credential.secret`, which the default backup does not include; with an older systemd (RHEL 8), it is stored in plain text in `/etc/credstore/`, readable by root only. When the service starts, `/usr/local/libexec/hapi-fhir-database-login` puts it into `/run/hapi-fhir/` (tmpfs, removed when the service stops), from where the server reads it.
* On a host with a TPM2 chip, the encrypted login is also bound to the Secure Boot state. After a firmware or Secure Boot update, the container does not start until the role runs again.
* The first start creates the database schema and downloads and installs the implementation guides, which takes several minutes. The playbook waits for up to 15 minutes until the server answers on `/fhir/metadata`.
* The resources of `hapi_fhir__resources__*_var` are sent to the running server after every start. A resource whose content already matches is left alone, so nothing is reported as changed. This also brings them back after the database was recreated empty.
* A change to the configuration restarts the container. An image update takes a change of `hapi_fhir__version`; there is no automatic update.
* Cross-origin requests from browsers and the Model Context Protocol endpoint are off, see `hapi_fhir__cors_allowed_origins` and `hapi_fhir__mcp_enabled`.
* The full-text index of the server (Hibernate Search) is off, since it would need a writable directory. Searches with `_content` and `_text` do not work, and the server logs `HSEARCH800001` when it tries to pre-expand a ValueSet; both are harmless for everything else.
* The role copies the file of `hapi_fhir__database_ca_file` to `/etc/hapi-fhir/database-ca.crt`, which is what the container reads. After the certificate authority was replaced, run the role again.
* This role does not manage the firewall, TLS or the database. Applications reach the server over plain HTTP.


## Known Limitations

* One server per host.
* PostgreSQL only.


## Dependent Roles

Any [LFOps playbook](https://github.com/Linuxfabrik/lfops/blob/main/playbooks/README.md) that installs this role runs these for you. Optional ones can be disabled via the playbook's skip variables.

* Podman must be installed and the container deployed as a Quadlet (role: [linuxfabrik.lfops.podman_containers](https://github.com/Linuxfabrik/lfops/tree/main/roles/podman_containers)).


## Requirements

* Outbound HTTPS access from the host to `docker.io` for the image, and to `packages.fhir.org` or the `package_url` of each implementation guide.
* At least 2 GB RAM for the server.

Manual steps:

* Deploy a PostgreSQL server first, on this or another host, by running the [linuxfabrik.lfops.postgresql_server](https://github.com/Linuxfabrik/lfops/tree/main/roles/postgresql_server) role, with a database owned by the account of `hapi_fhir__database_login` and a `pg_hba.conf` entry for this host:
```yaml
postgresql_server__databases__host_var:
  - name: 'hapi_fhir'
    owner: 'hapi_fhir'
postgresql_server__pg_hba_host_entries__host_var:
  - type: 'host'
    database: 'hapi_fhir'
    user: 'hapi_fhir'
    address: '192.0.2.10/32'
postgresql_server__users__host_var:
  - username: 'hapi_fhir'
    password: 'linuxfabrik'
```
* Allow the hosts of the applications to reach `hapi_fhir__port` in the host firewall, and nobody else.


## Tags

`hapi_fhir`

* Stores the database login as a systemd credential.
* Deploys the configuration and the MDM rules.
* Waits for the server and creates, updates or deletes the FHIR resources (in the playbook, after the container was started).
* Triggers: hapi-fhir-container.service restart.

`hapi_fhir:configure`

* Stores the database login as a systemd credential.
* Deploys the configuration and the MDM rules.
* Triggers: hapi-fhir-container.service restart.

`hapi_fhir:resources`

* Waits for the server and creates, updates or deletes the FHIR resources.
* Triggers: none.


## Mandatory Role Variables

`hapi_fhir__database_host`

* Host name or address of the PostgreSQL server. The container uses the network of the host, so `127.0.0.1` is a server on the same host.
* Type: String.

`hapi_fhir__database_login`

* The PostgreSQL account of the server. It has to own the database, since the server creates and migrates its schema itself, and needs no further privileges.
* Type: Dictionary.
* Subkeys:

    * `username`:

        * Mandatory. Username.
        * Type: String.

    * `password`:

        * Mandatory. Password.
        * Type: String.

`hapi_fhir__version`

* The tag of the container image, see the [tags of hapiproject/hapi](https://hub.docker.com/r/hapiproject/hapi/tags). Use a tag of the default (distroless) image, not a `-tomcat` one.
* Type: String.

Example:
```yaml
# mandatory
hapi_fhir__database_host: 'db.example.com'
hapi_fhir__database_login:
  username: 'hapi_fhir'
  password: 'linuxfabrik'
hapi_fhir__version: 'v9.0.0-1'
```


## Optional Role Variables

`hapi_fhir__container_enabled`

* Whether the container starts at boot.
* Type: Bool.
* Default: `true`

`hapi_fhir__container_state`

* The state of the container. With `present`, the Quadlet is deployed but the container is neither started nor stopped; `absent` stops it and removes the Quadlet.
* Type: String. One of `absent`, `present`, `started`, `stopped`.
* Default: `'started'`

`hapi_fhir__cors_allowed_origins`

* Origins from which browsers may send cross-origin requests to the server, for example the URL of a web application that talks to the server directly.
* Type: List of strings.
* Default: `[]`
* Deviates from the upstream default `['*']`, with which any web page open in the browser of a user inside the network can read and change the resources of the server, which has no authentication.

`hapi_fhir__database_ca_file`

* Path on the host to the certificate (PEM) of the certificate authority that issued the certificate of the PostgreSQL server, for example `/etc/ipa/ca.crt` on a host joined to FreeIPA. If set, the server only connects to the database with TLS, and only if the certificate was issued by this authority for the name in `hapi_fhir__database_host` (`sslmode=verify-full`). Left empty, the connection is encrypted if the database server offers it, but its certificate is not verified.
* Type: String.
* Default: `''`

`hapi_fhir__database_name`

* Name of the PostgreSQL database.
* Type: String.
* Default: `'hapi_fhir'`

`hapi_fhir__database_port`

* Port of the PostgreSQL server.
* Type: Number.
* Default: `5432`

`hapi_fhir__implementation_guides__host_var` / `hapi_fhir__implementation_guides__group_var`

* FHIR implementation guides (packages) the server installs when it starts. A package that is not installed yet is downloaded at the next start of the container.
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `name`:

        * Mandatory. Id of the package, for example `hl7.fhir.us.core`.
        * Type: String.

    * `version`:

        * Mandatory. Version of the package.
        * Type: String.

    * `install_mode`:

        * Optional. `STORE_AND_INSTALL` also installs the conformance resources of the package (profiles, value sets, search parameters), `STORE_ONLY` only keeps the package for validation.
        * Type: String.
        * Default: `'STORE_AND_INSTALL'`

    * `package_url`:

        * Optional. URL of the package archive, for a package that is not in the registry at `packages.fhir.org`.
        * Type: String.
        * Default: unset

    * `state`:

        * Optional. `present` or `absent`. `absent` only takes the package off the list; what the server already installed stays in the database.
        * Type: String.
        * Default: `'present'`

`hapi_fhir__java_tool_options`

* Options for the JVM, for example the heap size. Without it, the JVM takes up to a quarter of the memory of the host as heap.
* Type: String.
* Default: `''`

`hapi_fhir__mcp_enabled`

* Whether the server offers its Model Context Protocol endpoint (`/mcp/messages`), through which AI tools query the FHIR API.
* Type: Bool.
* Default: `false`
* Deviates from the upstream default `true`: the endpoint is a second, unauthenticated way to the same data that hardly any installation needs.

`hapi_fhir__mdm_rules`

* The [MDM rules](https://hapifhir.io/hapi-fhir/docs/server_jpa_mdm/mdm_rules.html). Setting them enables Master Data Management: the server links resources that describe the same person or organization to a golden resource. The rules are deployed to `/etc/hapi-fhir/mdm-rules.json`. To keep them in a JSON file next to the inventory, read it with `{{ lookup("ansible.builtin.file", inventory_dir ~ "/host_files/" ~ inventory_hostname ~ "/etc/hapi-fhir/mdm-rules.json") | from_json }}`.
* Type: Dictionary.
* Default: `{}` (MDM is off)

`hapi_fhir__port`

* The port the server listens on, on all addresses of the host.
* Type: Number.
* Default: `8080`

`hapi_fhir__raw`

* Raw YAML for settings of the server the role has no variable for, see the [application.yaml of the image](https://github.com/hapifhir/hapi-fhir-jpaserver-starter/blob/master/src/main/resources/application.yaml). It is appended to `/etc/hapi-fhir/application.yaml` as a further YAML document and wins over the settings of the role.
* Type: String.
* Default: `''`

`hapi_fhir__resources__host_var` / `hapi_fhir__resources__group_var`

* FHIR resources the server has to contain, for example an Organization or a SearchParameter. Items are identified by `name`.
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `name`:

        * Mandatory. Resource type and id as `<ResourceType>/<id>`, for example `Organization/example`. Both are set in the resource from here, whatever `content` says.
        * Type: String.

    * `content`:

        * Mandatory for `state: 'present'` resources. The resource. To keep it in a JSON file next to the inventory, read it with `lookup("ansible.builtin.file", ...) | from_json`.
        * Type: Dictionary.

    * `state`:

        * Optional. `present` or `absent`.
        * Type: String.
        * Default: `'present'`

Example:
```yaml
# optional
hapi_fhir__container_enabled: true
hapi_fhir__container_state: 'started'
hapi_fhir__cors_allowed_origins:
  - 'https://app.example.com'
hapi_fhir__database_ca_file: '/etc/ipa/ca.crt'
hapi_fhir__database_name: 'hapi_fhir'
hapi_fhir__database_port: 5432
hapi_fhir__implementation_guides__host_var:
  - name: 'hl7.fhir.us.core'
    version: '6.1.0'
hapi_fhir__java_tool_options: '-Xmx2g'
hapi_fhir__mcp_enabled: false
hapi_fhir__mdm_rules:
  version: '1'
  mdmTypes:
    - 'Patient'
  candidateSearchParams:
    - resourceType: 'Patient'
      searchParams:
        - 'birthdate'
  candidateFilterSearchParams: []
  matchFields:
    - name: 'family-name'
      resourceType: 'Patient'
      resourcePath: 'name.family'
      matcher:
        algorithm: 'SOUNDEX'
  matchResultMap:
    family-name: 'POSSIBLE_MATCH'
hapi_fhir__port: 8080
hapi_fhir__raw: |-
  hapi:
    fhir:
      server_address: 'https://fhir.example.com/fhir'
hapi_fhir__resources__host_var:
  - name: 'Organization/example'
    content:
      name: 'Example Hospital'
  - name: 'Organization/old-example'
    state: 'absent'
```


## Troubleshooting

**The playbook fails at `curl http://127.0.0.1:8080/fhir/metadata` after 15 minutes**

* The server did not come up. `journalctl --unit=hapi-fhir-container.service` shows why, usually the database (`Connection refused`: `listen_addresses` or the firewall of the database host; `no pg_hba.conf entry`; `password authentication failed`; with `hapi_fhir__database_ca_file`: `PKIX path building failed` for a certificate of another authority, `Hostname ... is invalid` for a certificate that does not contain the name in `hapi_fhir__database_host`, `The server does not support SSL`) or an implementation guide that cannot be downloaded. `hapi-fhir-database-login` failing right at the start means that the login cannot be decrypted; run the role again.


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
