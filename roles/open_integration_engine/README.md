# Ansible Role linuxfabrik.lfops.open_integration_engine

This role runs [Open Integration Engine](https://openintegrationengine.org/), the community fork of Mirth Connect that receives, transforms and forwards HL7 v2, CDA, FHIR and other messages, as a Podman container against an existing PostgreSQL database.

This role is compatible with the following Open Integration Engine versions:

* 4.7.0 and newer


*Available in the next LFOps release.*


## How the Role Behaves

* The controller downloads the release from GitHub, checks it against the published SHA-256 sum and unpacks it to `/opt/open-integration-engine-<version>` on the host. The container is the unmodified `docker.io/library/eclipse-temurin` image with that directory mounted read-only, since the project does not maintain an image of its own. It runs as a rootful Quadlet, `open-integration-engine-container.service`, with the server as the unprivileged UID 65532, without capabilities and on a read-only root file system.
* The container uses the network of the host. Every port a channel listens on is therefore open on the host right away and needs no setting in this role, and the host firewall alone decides who reaches it.
* The Administrator and the REST API listen on `open_integration_engine__https_port` with a certificate the server generates itself. They give access to all messages, so allow only the hosts of the administrators. The unencrypted port of the server is off.
* All passwords are stored in the systemd credential `open-integration-engine-mirth.properties`. With systemd 251 and newer (RHEL 9 and newer), it is encrypted in `/etc/credstore.encrypted/` with the host key `/var/lib/systemd/credential.secret`, which the default backup does not include; with an older systemd (RHEL 8), it is stored in plain text in `/etc/credstore/`, readable by root only. When the service starts, `/usr/local/libexec/open-integration-engine-properties` puts it into `/run/open-integration-engine/` (tmpfs, removed when the service stops), from where the server reads it.
* On a host with a TPM2 chip, the encrypted credential is also bound to the Secure Boot state. After a firmware or Secure Boot update, the container does not start until the role runs again.
* `/var/lib/open-integration-engine` holds what is not in the database: the keystore with the encryption key and the certificate of the server, the configuration map (`configuration.properties`) and the server ID. The [duplicity](https://github.com/Linuxfabrik/lfops/tree/main/roles/duplicity) role backs it up. Without the keystore, the server starts with a new key and can no longer read messages that a channel stored encrypted.
* `open_integration_engine__admin_password` only applies when the server creates its database. Change the password in the Administrator afterwards; the role does not reset it.
* The files of `open_integration_engine__ca_files` are imported into the Java truststore at every start of the container. Both they and `open_integration_engine__database_ca_file` are copied to `/etc/open-integration-engine/`, so run the role again after a certificate authority was replaced.
* An HTTP Sender checks that the certificate of its destination comes from a trusted certificate authority, but not that it was issued for the name of the destination. This is how the server works.
* Changing `open_integration_engine__version` updates the server, which then migrates its database by itself. The role refuses an older version than the installed one, see [Going back to an Older Release](#going-back-to-an-older-release).
* Channels, code templates, alerts and users belong to the operator. The role neither creates nor changes them, see [Importing and Backing up Channels](#importing-and-backing-up-channels).
* This role does not manage the firewall, the database or TLS for the ports of the channels.


## Known Limitations

* One server per host.
* PostgreSQL only.
* Extensions cannot be installed, since the program files are read-only.
* Passwords must not contain `${`, which the server would replace.


## Dependent Roles

Any [LFOps playbook](https://github.com/Linuxfabrik/lfops/blob/main/playbooks/README.md) that installs this role runs these for you. Optional ones can be disabled via the playbook's skip variables.

* Podman must be installed and the container deployed as a Quadlet (role: [linuxfabrik.lfops.podman_containers](https://github.com/Linuxfabrik/lfops/tree/main/roles/podman_containers)).


## Requirements

* Outbound HTTPS access from the controller to `github.com`, and from the host to `docker.io` for the Java image.

Manual steps:

* Deploy a PostgreSQL server first, on this or another host, by running the [linuxfabrik.lfops.postgresql_server](https://github.com/Linuxfabrik/lfops/tree/main/roles/postgresql_server) role, with a database owned by the account of `open_integration_engine__database_login` and a `pg_hba.conf` entry for this host. The server opens up to 40 connections:
```yaml
postgresql_server__databases__host_var:
  - name: 'open_integration_engine'
    owner: 'open_integration_engine'
postgresql_server__pg_hba_host_entries__host_var:
  - type: 'hostssl'
    database: 'open_integration_engine'
    user: 'open_integration_engine'
    address: '192.0.2.10/32'
postgresql_server__users__host_var:
  - username: 'open_integration_engine'
    password: 'linuxfabrik'
```
* Allow the administrators to reach `open_integration_engine__https_port` in the host firewall, and the sending systems to reach the ports of the channels.


## Importing and Backing up Channels

Channels are imported in the Administrator or through the REST API. An imported channel only runs after it was deployed, and so does every later change to it or to one of its code templates: until then, the previous revision keeps running.

The Administrator refuses exports with a higher version number than its own, which includes those of BridgeLink (e.g. `26.3.1`). The REST API accepts them, but ignores the code template libraries inside a channel export. Without them, the channel starts nevertheless and answers with HTTP 500 (`ReferenceError: "..." is not defined` in the log). Import the libraries first, from the channel export itself, as separately exported ones can have another revision. This replaces all libraries on the server, so put those of all channels into the two files.

Run on the host, with the admin password in the file `password` (without a newline at the end). `xmllint` is in the package `libxml2`:

```bash
api='https://127.0.0.1:8443/api'
curl --insecure --cookie-jar cookies --header 'X-Requested-With: curl' \
    --data-urlencode 'username=admin' --data-urlencode 'password@password' "$api/users/_login"

# import the code template libraries of a channel
(echo '<list>'; xmllint --xpath '//codeTemplateLibrary' channel.xml; echo '</list>') > libraries.xml
(echo '<list>'; xmllint --xpath '//codeTemplate' channel.xml; echo '</list>') > templates.xml
curl --insecure --cookie cookies --header 'X-Requested-With: curl' --header 'Accept: application/xml' \
    --form 'libraries=@libraries.xml;type=application/xml' \
    --form 'updatedCodeTemplates=@templates.xml;type=application/xml' \
    "$api/codeTemplateLibraries/_bulkUpdate?override=true"

# import and deploy the channel
curl --insecure --cookie cookies --header 'X-Requested-With: curl' \
    --header 'Content-Type: application/xml' --data-binary @channel.xml "$api/channels?override=true"
curl --insecure --cookie cookies --header 'X-Requested-With: curl' \
    --request POST "$api/channels/<channel id>/_deploy?returnErrors=true"

# export all channels, code templates, alerts and settings to one file
curl --insecure --cookie cookies --header 'X-Requested-With: curl' \
    --header 'Accept: application/xml' --output backup.xml "$api/server/configuration"
```

Check after an import:

* A channel export does not contain the values of the configuration map (`$cfg('...')` in scripts). Set them in the Administrator under "Settings > Configuration Map".
* Host names in the channels have to resolve on this host. Names of containers on the previous server do not.
* A channel processes one message at a time, unless "Max Processing Threads" of its source is raised. Until then, a slow destination delays all other senders.
* With the message storage "Development" or "Production", the content of every message, including HTTP headers with tokens, stays in the database until it is pruned. Set the storage and the pruning per channel, and enable the Data Pruner in the settings.

For a full backup, dump the PostgreSQL database, which also holds the messages and the users, and back up `/var/lib/open-integration-engine`. The two belong together.


## Going back to an Older Release

An older release cannot work with the database of a newer one: it does not recognize the version of the schema and starts to migrate it from scratch. Dump the database before every update. To go back:

1. `systemctl stop open-integration-engine-container.service`
2. Restore the dump from before the update into an empty database, and `/var/lib/open-integration-engine` from the same time.
3. Remove `/opt/open-integration-engine-<newer version>`.
4. Set `open_integration_engine__version` to the older release and run the playbook.


## Tags

`open_integration_engine`

* Downloads and unpacks the release.
* Stores the passwords as a systemd credential.
* Deploys the configuration and the certificates.
* Waits for the server and removes the files of the previous release (in the playbook, after the container was started).
* Triggers: open-integration-engine-container.service restart.

`open_integration_engine:configure`

* Stores the passwords as a systemd credential.
* Deploys the configuration and the certificates.
* Triggers: open-integration-engine-container.service restart.


## Mandatory Role Variables

`open_integration_engine__admin_password`

* Password of the account `admin`. Only used when the server creates its database.
* Type: String.

`open_integration_engine__database_host`

* Host name or address of the PostgreSQL server. The container uses the network of the host, so `127.0.0.1` is a server on the same host.
* Type: String.

`open_integration_engine__database_login`

* The PostgreSQL account of the server. It has to own the database, since the server creates and migrates its schema itself, and needs no further privileges.
* Type: Dictionary.
* Subkeys:

    * `username`:

        * Mandatory. Username.
        * Type: String.

    * `password`:

        * Mandatory. Password.
        * Type: String.

`open_integration_engine__java_image_tag`

* The tag of the [eclipse-temurin](https://hub.docker.com/_/eclipse-temurin/tags) image the server runs in. Use a `jre` tag of Java 17 or 21 based on UBI (`-ubi9-minimal`, `-ubi10-minimal`). Those based on UBI 10 need a CPU with x86-64-v3. A tag such as `21-jre-ubi10-minimal` moves with every Java update, but Podman only pulls it once; name the full version to update Java with the inventory.
* Type: String.

`open_integration_engine__keystore_password`

* Password of the keystore in `/var/lib/open-integration-engine`. Do not change it later, since the server can then no longer open the existing keystore.
* Type: String.

`open_integration_engine__version`

* The [release](https://github.com/OpenIntegrationEngine/engine/releases) to install.
* Type: String.

Example:
```yaml
# mandatory
open_integration_engine__admin_password: 'linuxfabrik'
open_integration_engine__database_host: 'db.example.com'
open_integration_engine__database_login:
  username: 'open_integration_engine'
  password: 'linuxfabrik'
open_integration_engine__java_image_tag: '21-jre-ubi10-minimal'
open_integration_engine__keystore_password: 'linuxfabrik'
open_integration_engine__version: '4.7.0'
```


## Optional Role Variables

`open_integration_engine__ca_files`

* Paths on the host to certificates (PEM) of certificate authorities the channels have to trust in addition to the public ones, for example `/etc/ipa/ca.crt` on a host joined to FreeIPA. Without it, HTTPS destinations with a certificate of an internal authority fail with `PKIX path building failed`.
* Type: List of strings.
* Default: `[]`

`open_integration_engine__container_enabled`

* Whether the container starts at boot.
* Type: Bool.
* Default: `true`

`open_integration_engine__container_state`

* The state of the container. With `present`, the Quadlet is deployed but the container is neither started nor stopped; `absent` stops it and removes the Quadlet.
* Type: String. One of `absent`, `present`, `started`, `stopped`.
* Default: `'started'`

`open_integration_engine__database_ca_file`

* Path on the host to the certificate (PEM) of the certificate authority that issued the certificate of the PostgreSQL server. If set, the server only connects to the database with TLS, and only if the certificate was issued by this authority for the name in `open_integration_engine__database_host` (`sslmode=verify-full`). Left empty, the connection is encrypted if the database server offers it, but its certificate is not verified.
* Type: String.
* Default: `''`

`open_integration_engine__database_name`

* Name of the PostgreSQL database.
* Type: String.
* Default: `'open_integration_engine'`

`open_integration_engine__database_port`

* Port of the PostgreSQL server.
* Type: Number.
* Default: `5432`

`open_integration_engine__https_host`

* IPv4 address or host name the Administrator and the REST API listen on. It does not affect the channels, which set their address themselves.
* Type: String.
* Default: `'0.0.0.0'`

`open_integration_engine__https_port`

* Port of the Administrator and the REST API.
* Type: Number.
* Default: `8443`

`open_integration_engine__java_max_heap`

* Maximum heap size of the JVM (`-Xmx`). The server holds several copies of a message in memory. The default was enough for single messages of 20 MB. If the memory does not suffice, an HTTP Listener can answer with status 200 and an empty body although the message was not processed (`OutOfMemoryError` in the log).
* Type: String.
* Default: `'1g'`
* Deviates from the upstream default `256m`, with which a message of 15 MB already got lost this way.

`open_integration_engine__properties__host_var` / `open_integration_engine__properties__group_var`

* Further properties of the server, see the [mirth.properties](https://github.com/OpenIntegrationEngine/engine/blob/main/server/conf/mirth.properties) of the project. Properties that have a variable of their own in this role are refused.
* Type: List of dictionaries.
* Default: the values of the project, except for `http.port`.
* Deviates from the upstream default `8080` for `http.port`, which is `0` (off): the port serves the Administrator download unencrypted, and channels often want to use it.
* Subkeys:

    * `name`:

        * Mandatory. Name of the property.
        * Type: String.

    * `value`:

        * Mandatory for `state: 'present'` properties. Value, written to the file as it is. A backslash has to be doubled.
        * Type: String.

    * `state`:

        * Optional. `present` or `absent`. `absent` leaves the property to the default in the code of the server, which can differ from the one of the file.
        * Type: String.
        * Default: `'present'`

Example:
```yaml
# optional
open_integration_engine__ca_files:
  - '/etc/ipa/ca.crt'
open_integration_engine__container_enabled: true
open_integration_engine__container_state: 'started'
open_integration_engine__database_ca_file: '/etc/ipa/ca.crt'
open_integration_engine__database_name: 'open_integration_engine'
open_integration_engine__database_port: 5432
open_integration_engine__https_host: '0.0.0.0'
open_integration_engine__https_port: 8443
open_integration_engine__java_max_heap: '2g'
open_integration_engine__properties__host_var:
  - name: 'password.minlength'
    value: '20'
```


## Troubleshooting

**The playbook fails at `curl --insecure https://127.0.0.1:8443/api/server/status` after 15 minutes**

* The web server did not come up. `journalctl --unit=open-integration-engine-container.service` shows why:

    * `Error establishing connection to database, aborting startup`: the database, with the reason at the end of the line. With `open_integration_engine__database_ca_file`, `could not be verified by hostnameverifier` means that the certificate does not contain the name in `open_integration_engine__database_host`.
    * `Keystore was tampered with, or password was incorrect`: `open_integration_engine__keystore_password` does not match the existing keystore. The log says `server successfully started` nevertheless.
    * `Failed to migrate database schema`: the database belongs to another release.
    * `CPU does not support x86-64-v3`: use a Java image based on UBI 9.

**`Open Integration Engine ... is installed, and its database does not work with ...`**

* See [Going back to an Older Release](#going-back-to-an-older-release).


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
