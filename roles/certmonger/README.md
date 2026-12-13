# Ansible Role linuxfabrik.lfops.certmonger

This role requests certificates from the certificate authority of [FreeIPA](https://www.freeipa.org/) with [certmonger](https://pagure.io/certmonger), which also renews them before they expire. Certificates and keys are stored in the same place and under the same names as the ones of the [linuxfabrik.lfops.acme_sh](https://github.com/Linuxfabrik/lfops/tree/main/roles/acme_sh) role:

* `/etc/pki/tls/certs/<name>.crt`
* `/etc/pki/tls/private/<name>.key`

The certificate of the certificate authority is `/etc/ipa/ca.crt` on every host that is joined to FreeIPA.


*Available in the next LFOps release.*


## How the Role Behaves

* A certificate is requested once. On later runs the role leaves a certificate that certmonger tracks without an error alone, also if its `alternative_names` or `reload_cmd` changed in the inventory, see [Troubleshooting](#troubleshooting).
* A request that certmonger could not complete is removed and sent again on every run, until the certificate is issued. The run fails with the reason the certificate authority gave.
* The key is an RSA key that belongs to `root` and is readable by `root` only (`0600`). A role that uses the key for a service running as another user changes its group and mode; certmonger keeps both when it renews the certificate.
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

* Requests certificates.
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
    reload_cmd: 'systemctl reload postgresql-18.service'
  - name: 'old.example.com'
    state: 'absent'
certmonger__key_size: 3072
certmonger__reload_cmd: 'systemctl reload httpd.service'
certmonger__service_enabled: true
certmonger__service_state: 'started'
```


## Troubleshooting

**The run fails with `does not match name or aliases of principal` or `The service principal for subject alt name ... does not exist`**

* A name or alternative name has no host entry in FreeIPA, or the requesting host does not manage it. See [Requirements](#requirements).

**Replace an issued certificate, for example after changing its `alternative_names` or `reload_cmd`**

* Run on the control node:

    ```bash
    ansible MYHOST --inventory=$INV --become --module-name=command --args "ipa-getcert stop-tracking --id db.example.com"
    ansible-playbook --inventory=$INV linuxfabrik.lfops.certmonger
    ```


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
