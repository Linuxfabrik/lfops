# Ansible Role linuxfabrik.lfops.certmonger

This role requests certificates from the certificate authority of [FreeIPA](https://www.freeipa.org/) with [certmonger](https://pagure.io/certmonger), which also renews them before they expire. Certificates and keys are stored in the same place and under the same names as the ones of the [linuxfabrik.lfops.acme_sh](https://github.com/Linuxfabrik/lfops/tree/main/roles/acme_sh) role:

* `/etc/pki/tls/certs/<name>.crt`
* `/etc/pki/tls/private/<name>.key`

The certificate of the certificate authority is `/etc/ipa/ca.crt` on every host that is joined to FreeIPA.


*Available in the next LFOps release.*


## How the Role Behaves

* A certificate is requested once. On later runs the role leaves a certificate that certmonger tracks without an error alone, also if its `alternative_names` changed in the inventory, see [Troubleshooting](#troubleshooting).
* A request that certmonger could not complete is removed and sent again on every run, until the certificate is issued. The run fails with the reason the certificate authority gave.
* The key is an RSA key that belongs to `root` and is readable by `root` only (`0600`). certmonger writes the key and the certificate anew on every renewal, with the owner and mode it has on record. For a service that does not run as `root`, such as a database server, set `key_owner` and `key_mode`, otherwise the service cannot read its key after the first renewal. The group may be one that only exists once the service is installed.
* The `reload_cmd` of every certificate ends up in `/usr/local/libexec/certmonger-reload`, which certmonger calls after it saved a certificate. On hosts with SELinux the script has the type `certmonger_unconfined_exec_t`, since certmonger itself may neither reload other services nor run their clients. Changing a `reload_cmd`, `key_owner` or `key_mode` in the inventory takes effect on the next run, without a new certificate.
* Renewing is up to certmonger: it requests a new certificate when the current one nears its end, saves it to the same path and then runs the `reload_cmd`.


## Known Limitations

* The certificate authority of FreeIPA only issues certificates with RSA keys in its default profile.


## Requirements

* The host is joined to FreeIPA, for example with the [linuxfabrik.lfops.freeipa_client](https://github.com/Linuxfabrik/lfops/tree/main/roles/freeipa_client) role.
* Every name and alternative name of a certificate is the name of a host in FreeIPA. For the name of the host itself, this is the case after the join.

Manual steps:

* For every other name, add a host entry to FreeIPA and let the requesting host manage it:

    ```bash
    ipa host-add db.example.com --force
    ipa host-add-managedby db.example.com --hosts=host1.example.com
    ```


## Tags

`certmonger`

* Installs certmonger, manages its service and requests certificates.
* Triggers: none.

`certmonger:certs`

* Deploys the reload script and requests certificates.
* Triggers: none.

`certmonger:state`

* Manages the state of the certmonger service.
* Triggers: none.


## Optional Role Variables

`certmonger__certificates__host_var` / `certmonger__certificates__group_var`

* List of certificates that should be requested. Entries are identified by `name`.
* For the usage in `host_vars` / `group_vars` (can only be used in one group at a time).
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `name`:

        * Mandatory. Host name the certificate is issued for. Also the name of the certmonger request and of the files.
        * Type: String.

    * `alternative_names`:

        * Optional. Subject Alternative Names (SAN) for the certificate.
        * Type: List.
        * Default: unset

    * `key_mode`:

        * Optional. Mode of the key file.
        * Type: String.
        * Default: `'0600'`

    * `key_owner`:

        * Optional. Owner and group of the key file, as `user:group`.
        * Type: String.
        * Default: `'root:root'`

    * `reload_cmd`:

        * Optional. Command certmonger runs after it saved a renewed certificate, to make the service use it.
        * Type: String.
        * Default: unset

    * `state`:

        * Optional. `present` or `absent`. With `absent`, certmonger stops renewing the certificate; the certificate and its key stay on the host.
        * Type: String.
        * Default: `'present'`

`certmonger__key_size`

* Size of the RSA key that is generated for a certificate, in bits.
* Type: Number.
* Default: `3072`
* Deviates from the upstream default `2048`: 3072 bits is the smallest RSA key size that offers 128 bits of security.

`certmonger__reload_cmd`

* Command certmonger runs after it saved a renewed certificate. Takes precedence over the `reload_cmd` subkey of every certificate.
* Type: String.
* Default: unset

`certmonger__service_enabled`

* Enables or disables the certmonger service, analogous to `systemctl enable/disable`.
* Type: Bool.
* Default: `true`

`certmonger__service_state`

* Changes the state of the certmonger service, analogous to `systemctl start/stop`. Possible options: `started`, `stopped`.
* Type: String.
* Default: `'started'`

Example:
```yaml
# optional
certmonger__certificates__host_var:
  - name: 'host1.example.com'
  - name: 'db.example.com'
    alternative_names:
      - 'db-internal.example.com'
    key_mode: '0640'
    key_owner: 'root:postgres'
    reload_cmd: 'systemctl reload postgresql-18.service'
  - name: 'old.example.com'
    state: 'absent'
certmonger__key_size: 3072
certmonger__reload_cmd: 'systemctl reload httpd.service'
certmonger__service_enabled: true
certmonger__service_state: 'started'
```


## Reload Commands

A `reload_cmd` has to make the service read the certificate again without interrupting it.

* PostgreSQL: `systemctl reload postgresql-18.service`. Set `key_owner: 'root:postgres'` and `key_mode: '0640'`.
* MariaDB: `mariadb --user=certmonger --execute="FLUSH SSL"`. A `systemctl reload` or a `SIGHUP` does not make MariaDB read its certificate again. The command runs as `root` without a password, so it needs an account for that, see `plugin_hash_string` in the [mariadb_server](https://github.com/Linuxfabrik/lfops/tree/main/roles/mariadb_server) role. Set `key_owner: 'root:mysql'` and `key_mode: '0640'`.


## Troubleshooting

**The run fails with `does not match name or aliases of principal` or `The service principal for subject alt name ... does not exist`**

* A name or alternative name has no host entry in FreeIPA, or the requesting host does not manage it. See [Requirements](#requirements).

**Replace an issued certificate, for example after changing its `alternative_names`**

* Run on the control node:

    ```bash
    ansible MYHOST --inventory=$INV --become --module-name=command --args "ipa-getcert stop-tracking --id db.example.com"
    ansible-playbook --inventory=$INV linuxfabrik.lfops.certmonger
    ```


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
