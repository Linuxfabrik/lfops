# Ansible Role linuxfabrik.lfops.freeradius

This role installs and configures [FreeRADIUS](https://www.freeradius.org/) for the following use cases, which can be combined:

* Logins to network devices (e.g. SSH to a switch) with an LDAP or Active Directory account. The LDAP groups of the user decide which reply the device gets, for example the privilege level.
* Network access by EAP-TLS (IEEE 802.1X): a device presents a client certificate, which must be valid, not revoked and on an allowlist. The allowlist entry can add reply attributes, for example a VLAN.
* Network access by MAC address (MAC authentication bypass) for devices without 802.1X support, against an allowlist.

Sites and modules of your own extend it, for example with a status server for monitoring.


*Available in the next LFOps release.*


## How the Role Behaves

* Everything the role manages lives below `linuxfabrik/` in the FreeRADIUS configuration directory (`/etc/raddb` on RHEL, `/etc/freeradius/3.0` on Debian and Ubuntu). The role templates `radiusd.conf` and `dictionary` so that FreeRADIUS loads only this directory; the modules and sites the package ships stay on disk, but are never loaded. Files and directories belong to `root` and the group of the service (`radiusd` on RHEL, `freerad` on Debian and Ubuntu), with mode `0640` / `0750`.
* Requests are dispatched in this order: EAP (EAP-TLS) if the request carries an EAP message, MAC authentication if the condition of the NAS type of the client matches (`freeradius__nas_types__*_var`), otherwise a login against LDAP. Without the `ldap` module, such a login is rejected.
* While no LDAP server is reachable, a login gets no answer at all instead of a reject, so that the network device asks the next configured RADIUS server.
* The RADIUS clients, the LDAP bind password and the password of the private key are written in plain text into the configuration, since FreeRADIUS reads them only from there. The backup copies next to these files keep earlier values. Only the certificates and the private key get no backup copies.
* `auth.log` in the log directory of FreeRADIUS gets one line per answered request, with the result, the client, the user or certificate, the matching policy and device class, or the reason of a reject. Forward it to your log server for auditing. In the values that a client chooses, special characters are escaped (`"` becomes `=22`). The role ships a logrotate drop-in for it, but does not install logrotate.
* A configuration change is checked with `radiusd -C` (`freeradius -C` on Debian and Ubuntu) before FreeRADIUS is restarted. The restart is skipped when the service was just started in the same run, when `freeradius__service_state` is `stopped`, and when `lfops__skip_restart_handlers` is set.
* The CRLs of `freeradius__crl_urls` are fetched every 5 minutes by `freeradius-fetch-crl.timer` and installed only if their signature matches a CA of `freeradius__tls_ca`; a failed download keeps the previous CRL. FreeRADIUS reloads the CRLs every 5 minutes on its own. The FreeRADIUS package of RHEL 8 cannot reload them, so there the fetch restarts FreeRADIUS after a CRL has changed. The role fetches the CRLs once before the first start, since FreeRADIUS rejects every client certificate whose issuer has no CRL.
* With the `ldap` module, the role sets `NETWORK_TIMEOUT` in `/etc/openldap/ldap.conf` on RHEL 9 and 10, since their FreeRADIUS package does not apply its own connect timeout to LDAPS and StartTLS. This applies to all LDAP clients of the host.
* Sites and modules of your own (`freeradius__sites__*_var`, `freeradius__modules__*_var` with `template: 'raw'`) are deployed as given. `radiusd -C` checks their syntax, but not whether a site listens on a port that another site already uses, for example 1812 of the site `default`: FreeRADIUS then fails to start.
* The role refuses to run while `linuxfabrik/sites-enabled` holds a site that is not in `freeradius__sites__*_var`, before it changes anything, for the same reason. Files it does not manage in the other directories below `linuxfabrik/` are only reported, see `freeradius__report_unmanaged`.
* `raw` on a module or site from a template of the role is appended inside its module or `server` section. It can add settings and subsections, but not change the ones the template already sets: FreeRADIUS uses the first one. Change those through the role variables.
* To answer the requests with a site of your own, disable the site `default`, which frees port 1812, see `freeradius__sites__*_var`. The modules, the allowlists and the policies in `policy.d/linuxfabrik` stay available to it. While the module `eap` is enabled, your site needs `eap` in its `authenticate` section, otherwise FreeRADIUS does not start.
* This role does not manage the firewall. Open `1812/udp` for the RADIUS clients.


## Known Limitations

* A client secret, `freeradius__ldap_bind["password"]` and `freeradius__tls_key_password` must not end with a backslash or contain a backslash in front of a single quote: FreeRADIUS cannot read them. The role refuses such values.
* Client certificates are checked against the CRL of their issuer only. A revoked intermediate CA is not detected.
* The site `default` listens on IPv4 only.
* No clustering. For redundancy, deploy several RADIUS servers with the same inventory and enter all of them on the network devices, which turn to the next one when a server does not answer.
* The sites of the role do no RADIUS accounting, no proxying and no EAP method other than EAP-TLS (no PEAP, no EAP-TTLS).
* `freeradius__eap_tls_match: 'san_dns'` looks at the first DNS name in the subject alternative name only.
* On RHEL 8, `auth.log` shows no certificate name (`cert=""`) for a client certificate that is rejected during the TLS handshake, for example a revoked one. The EAP identity (`identity=`) is still logged.


## Requirements

* A server certificate for FreeRADIUS and the CA certificates that issue the client certificates, if `eap` is enabled.

Manual steps:

* Optional: on RHEL, clients that still use SHA-1 signatures in the TLS handshake need a crypto policy that allows them: set it by running the [crypto_policy](https://github.com/Linuxfabrik/lfops/blob/main/playbooks/crypto_policy.yml) playbook (role: [linuxfabrik.lfops.crypto_policy](https://github.com/Linuxfabrik/lfops/tree/main/roles/crypto_policy)).


## Tags

`freeradius`

* Installs FreeRADIUS and deploys its configuration, modules, sites, allowlists, certificates, the CRL fetch timer and the logrotate drop-in for `auth.log`.
* Ensures the service is in the desired state.
* Triggers: radiusd.service / freeradius.service restart.

`freeradius:certs`

* Deploys the CA bundle, the server certificate and key, and the CRL fetch script and timer.
* Triggers: radiusd.service / freeradius.service restart.

`freeradius:configure`

* Deploys the configuration, the modules, the sites, the allowlists and the LDAP network timeout.
* Triggers: radiusd.service / freeradius.service restart.

`freeradius:logrotate`

* Deploys the logrotate drop-in for `auth.log`.
* Triggers: none.

`freeradius:state`

* Manages the state of the service.
* Triggers: none.


## Mandatory Role Variables

`freeradius__clients__host_var` / `freeradius__clients__group_var`

* The RADIUS clients (network devices) that may send requests.
* Type: List of dictionaries.
* Subkeys:

    * `name`:

        * Mandatory. Short name of the client, shown as `client=` in `auth.log`.
        * Type: String.

    * `ipaddr`:

        * Mandatory. IP address or network of the client.
        * Type: String.

    * `nas_type`:

        * Mandatory. Vendor of the device, one of the `name`s in `freeradius__nas_types__*_var`.
        * Type: String.

    * `secret`:

        * Mandatory. Shared secret.
        * Type: String.

    * `require_message_authenticator`:

        * Optional. Reject requests without a Message-Authenticator attribute (protection against BlastRADIUS, CVE-2024-3596).
        * Type: Bool.
        * Default: `true`
        * Deviates from the upstream default, which requires the attribute only once a client has sent it (`auto`), or not at all on Debian 12: without it, an attacker on the network path can forge an Access-Accept. Set it to `false` only for devices that cannot send the attribute.

    * `state`:

        * Optional. `present` or `absent`.
        * Type: String.
        * Default: `'present'`

`freeradius__modules__host_var` / `freeradius__modules__group_var`

* The FreeRADIUS modules, deployed to `linuxfabrik/mods-available` and, if enabled, linked into `linuxfabrik/mods-enabled`. The sites of the role use the modules from its templates that are enabled. With the site `default`, enable at least one of `eap` (only together with `eap_tls_allowlist`), `ldap` or `mac_allowlist`. A module from a template of the role that is not listed is removed. For a module of your own, install the package it needs yourself, for example `freeradius-rest`.
* Type: List of dictionaries.
* Default:

    ```yaml
    - name: 'auth_line'
      template: 'auth_line'
    ```

* Subkeys:

    * `name`:

        * Mandatory. Name of the module file. With a template of the role, the name of the template. `always` and `expr` are taken by the modules the role links from the package.
        * Type: String.

    * `template`:

        * Mandatory. One of the templates of the role, `auth_line` (one line per request in `auth.log`), `eap` and `eap_tls_allowlist` (network access by EAP-TLS), `ldap` (logins against LDAP) and `mac_allowlist` (network access by MAC address), or `raw` for a module of your own.
        * Type: String.

    * `enabled`:

        * Optional. Link the module into `mods-enabled` (`true`), otherwise remove the link (`false`).
        * Type: Bool.
        * Default: `true`

    * `raw`:

        * Optional, mandatory with `template: 'raw'`. With `template: 'raw'`, the complete content of the module file, e.g. `rest monitoring { ... }`; with a template of the role, settings appended inside its module section. Mark it with `!unsafe` if it contains `{{` or `{%`.
        * Type: String.

    * `state`:

        * Optional. `present` or `absent`.
        * Type: String.
        * Default: `'present'`

Example:
```yaml
# mandatory
freeradius__clients__group_var:
  - name: 'switch01'
    ipaddr: '192.0.2.11'
    secret: 'linuxfabrik'
    nas_type: 'cisco'
  - name: 'wlc01'
    ipaddr: '192.0.2.20'
    secret: 'linuxfabrik'
    nas_type: 'cisco'
freeradius__modules__group_var:
  - name: 'eap'
    template: 'eap'
  - name: 'eap_tls_allowlist'
    template: 'eap_tls_allowlist'
  - name: 'ldap'
    template: 'ldap'
  - name: 'mac_allowlist'
    template: 'mac_allowlist'
```


## Optional Role Variables

`freeradius__dictionary_attributes__host_var` / `freeradius__dictionary_attributes__group_var`

* Additional server-side attributes, for example for `check` or `reply` items of the allowlists. `Policy-Name`, `Device-Class` and `Reject-Reason` are always defined, with the numbers 3000 to 3002. Attributes numbered up to 3999 never go into a RADIUS packet.
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `name`:

        * Mandatory. Name of the attribute.
        * Type: String.

    * `number`:

        * Mandatory. Number of the attribute, 3003 to 3999.
        * Type: Number.

    * `type`:

        * Mandatory. Type of the attribute, e.g. `string`, `integer`, `ipaddr`.
        * Type: String.

    * `state`:

        * Optional. `present` or `absent`.
        * Type: String.
        * Default: `'present'`

`freeradius__nas_types__host_var` / `freeradius__nas_types__group_var`

* The vendors of the RADIUS clients, and how each one sends a MAC authentication request. The condition is FreeRADIUS unlang; a request from a client of this NAS type that matches it is checked against the MAC allowlist, every other request without EAP is a login. Since a MAC address could also be typed in as a user name at a login prompt, keep the condition as narrow as the vendor allows.
* Type: List of dictionaries.
* Default:

    ```yaml
    - name: 'cisco'
      mac_auth_condition: '&Service-Type == Call-Check'
    ```

* Subkeys:

    * `name`:

        * Mandatory. Name of the NAS type, as used in `freeradius__clients__*_var` and `freeradius__ldap_group_policies__*_var`.
        * Type: String.

    * `mac_auth_condition`:

        * Mandatory. unlang condition that is true for a MAC authentication request of this vendor.
        * Type: String.

    * `state`:

        * Optional. `present` or `absent`.
        * Type: String.
        * Default: `'present'`

`freeradius__logrotate`

* Number of days the rotated `auth.log` files are kept.
* Type: Number.
* Default: `{{ logrotate__rotate | d(14) }}`

`freeradius__report_unmanaged`

* Report the files in `mods-available`, `mods-enabled`, `policy.d` and `sites-available` below `linuxfabrik/` that the role does not manage, for example ones left from a configuration made by hand. The role lists them at the end of the run and leaves them in place.
* Type: Bool.
* Default: `true`

`freeradius__service_enabled`

* Enables or disables the service, analogous to `systemctl enable/disable`.
* Type: Bool.
* Default: `true`

`freeradius__service_state`

* Changes the state of the service, analogous to `systemctl start/stop/restart/reload`.
* Type: String. One of `reloaded`, `restarted`, `started`, `stopped`.
* Default: `'started'`

`freeradius__sites__host_var` / `freeradius__sites__group_var`

* The FreeRADIUS sites (virtual servers), deployed to `linuxfabrik/sites-available` and, if enabled, linked into `linuxfabrik/sites-enabled`. A site that listens needs a port of its own: 1812 belongs to `default`, unless you disable that site. `check-eap-tls` is enabled by default only if the module `eap` is.
* Type: List of dictionaries.
* Default:

    ```yaml
    - name: 'check-eap-tls'
      template: 'check-eap-tls'
    - name: 'default'
      template: 'default'
    ```

* Subkeys:

    * `name`:

        * Mandatory. Name of the site file. With a template of the role, the name of the template.
        * Type: String.

    * `template`:

        * Mandatory. One of the templates of the role, `check-eap-tls` (checks a client certificate against the allowlist, called by the module `eap` and required by it) and `default` (listens on 1812 and answers all requests), or `raw` for a site of your own.
        * Type: String.

    * `enabled`:

        * Optional. Link the site into `sites-enabled` (`true`), otherwise remove the link (`false`).
        * Type: Bool.
        * Default: `true`

    * `raw`:

        * Optional, mandatory with `template: 'raw'`. With `template: 'raw'`, the complete content of the site file, `server <name> { ... }`; with a template of the role, sections appended inside its `server` section, for example a `listen` section. Mark it with `!unsafe` if it contains `{{` or `{%`.
        * Type: String.

    * `state`:

        * Optional. `present` or `absent`.
        * Type: String.
        * Default: `'present'`

Example:
```yaml
# optional
freeradius__dictionary_attributes__group_var:
  - name: 'Location'
    number: 3010
    type: 'string'
freeradius__logrotate: 7
freeradius__modules__group_var:
  - name: 'monitoring_ok'
    template: 'raw'
    raw: |
      always monitoring_ok {
          rcode = ok
      }
freeradius__nas_types__group_var:
  # not verified against a device
  - name: 'aruba'
    mac_auth_condition: '&Service-Type == Call-Check'
freeradius__report_unmanaged: true
freeradius__service_enabled: true
freeradius__service_state: 'started'
freeradius__sites__group_var:
  # answers Status-Server requests on localhost, e.g. for monitoring
  - name: 'status'
    template: 'raw'
    raw: |
      server status {
          listen {
              type = status
              ipaddr = 127.0.0.1
              port = 18121
          }
          authorize {
              ok
              Autz-Type Status-Server {
                  monitoring_ok
              }
          }
      }
```


## Mandatory Role Variables - EAP-TLS

Mandatory with the `eap` module.

`freeradius__crl_urls`

* URLs of the CRLs, one per CA that issues client certificates (`http://`, `https://` or `file://`, DER or PEM). Mandatory as long as `freeradius__eap_check_crl` is `true`: a client certificate whose issuer has no CRL is rejected.
* Type: List of strings.
* Default: `[]`

`freeradius__tls_ca`

* PEM bundle of the CAs that issue the client certificates, including their intermediate CAs. List no other CA here: every certificate from a CA of the bundle whose name is on the allowlist gets network access. `freeradius__ldap_tls_ca` takes the CAs of the LDAP servers.
* Type: String.
* Default: `''`

`freeradius__tls_cert`

* PEM certificate of the RADIUS server, presented to the EAP-TLS clients.
* Type: String.
* Default: `''`

`freeradius__tls_key`

* PEM private key of the RADIUS server.
* Type: String.
* Default: `''`

Example:
```yaml
# mandatory
freeradius__crl_urls:
  - 'http://pki.example.com/issuing-ca.crl'
freeradius__tls_ca: '{{ lookup("ansible.builtin.file", inventory_dir ~ "/host_files/" ~ inventory_hostname ~ "/etc/raddb/linuxfabrik/certs/ca.pem") }}'
freeradius__tls_cert: '{{ lookup("ansible.builtin.file", inventory_dir ~ "/host_files/" ~ inventory_hostname ~ "/etc/raddb/linuxfabrik/certs/radius.pem") }}'
freeradius__tls_key: '{{ lookup("ansible.builtin.file", inventory_dir ~ "/host_files/" ~ inventory_hostname ~ "/etc/raddb/linuxfabrik/certs/radius.key") }}'
```


## Optional Role Variables - EAP-TLS

`freeradius__eap_allow_expired_crl`

* Accept client certificates while the CRL of their issuer is past its next update, for example when the CA has not published a new CRL in time.
* Type: Bool.
* Default: `false`

`freeradius__eap_check_crl`

* Check client certificates against the CRL of their issuer.
* Type: Bool.
* Default: `true`
* Deviates from the upstream default `no`: without it, a revoked certificate keeps network access until it expires.

`freeradius__eap_cipher_list`

* OpenSSL cipher list for EAP-TLS.
* Type: String.
* Default: `'PROFILE=SYSTEM'` (the crypto policy of the system) on RHEL, `'DEFAULT'` on Debian and Ubuntu

`freeradius__eap_tls_allowlist__host_var` / `freeradius__eap_tls_allowlist__group_var`

* The client certificates that get network access by EAP-TLS, for wired and wireless access alike. A certificate must additionally be issued by a CA of `freeradius__tls_ca`, be valid and not revoked.
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `name`:

        * Mandatory. CN or first DNS name in the SAN of the certificate, see `freeradius__eap_tls_match`. Case-insensitive.
        * Type: String.

    * `check`:

        * Optional. Further conditions as FreeRADIUS check items, all of which must match, e.g. `Called-Station-SSID == "EXAMPLE"` or `NAS-IP-Address == 192.0.2.11`.
        * Type: List of strings.

    * `comment`:

        * Optional. Comment above the entry in the allowlist file.
        * Type: String.

    * `device_class`:

        * Optional. Device class, shown as `class=` in `auth.log`.
        * Type: String.

    * `reply`:

        * Optional. Reply attributes for an accepted device, e.g. a VLAN with `Tunnel-Type := VLAN`, `Tunnel-Medium-Type := IEEE-802` and `Tunnel-Private-Group-Id := "42"`.
        * Type: List of strings.

    * `state`:

        * Optional. `present` or `absent`.
        * Type: String.
        * Default: `'present'`

`freeradius__eap_tls_match`

* Which name of the client certificate is looked up in `freeradius__eap_tls_allowlist__*_var`: the common name (`cn`) or the first DNS name in the subject alternative name (`san_dns`). Many device certificates carry their name in the CN only; the deprecation of the CN as identity concerns server certificates (RFC 9525), not this lookup.
* Type: String. One of `cn`, `san_dns`.
* Default: `'cn'`

`freeradius__eap_tls_max_version`

* Highest TLS version for EAP-TLS. Raise it to `'1.3'` only after testing the devices: some clients offer TLS 1.3 without implementing it correctly and then fail to connect.
* Type: String. One of `'1.0'`, `'1.1'`, `'1.2'`, `'1.3'`.
* Default: `'1.2'`

`freeradius__eap_tls_min_version`

* Lowest TLS version for EAP-TLS.
* Type: String. One of `'1.0'`, `'1.1'`, `'1.2'`, `'1.3'`.
* Default: `'1.2'`

`freeradius__tls_key_password`

* Password of `freeradius__tls_key`, empty if the key is not encrypted.
* Type: String.
* Default: `''`

Example:
```yaml
# optional
freeradius__eap_allow_expired_crl: false
freeradius__eap_check_crl: true
freeradius__eap_cipher_list: 'PROFILE=SYSTEM'
freeradius__eap_tls_allowlist__group_var:
  - name: 'printer01.example.com'
    device_class: 'printer'
  - name: 'phone01'
    device_class: 'phone'
    reply:
      - 'Cisco-AVPair = "device-traffic-class=voice"'
  - name: 'smartphone01'
    device_class: 'smartphone'
    check:
      - 'Called-Station-SSID == "EXAMPLE"'
    reply:
      - 'Tunnel-Type := VLAN'
      - 'Tunnel-Medium-Type := IEEE-802'
      - 'Tunnel-Private-Group-Id := "42"'
freeradius__eap_tls_match: 'cn'
freeradius__eap_tls_max_version: '1.2'
freeradius__eap_tls_min_version: '1.2'
freeradius__tls_key_password: 'linuxfabrik'
```


## Mandatory Role Variables - LDAP

Mandatory with the `ldap` module.

`freeradius__ldap_base_dn`

* Base DN for the searches of users and groups.
* Type: String.
* Default: `''`

`freeradius__ldap_bind`

* DN and password FreeRADIUS binds with.
* Type: Dictionary.
* Default: `{}`
* Subkeys:

    * `username`:

        * Mandatory. Bind DN.
        * Type: String.

    * `password`:

        * Mandatory. Password.
        * Type: String.

`freeradius__ldap_servers`

* URLs of the LDAP servers, in the order they are tried. Either all `ldaps://`, or all `ldap://`, which is encrypted with StartTLS, see `freeradius__ldap_start_tls`.
* Type: List of strings.
* Default: `[]`

Example:
```yaml
# mandatory
freeradius__ldap_base_dn: 'dc=example,dc=com'
freeradius__ldap_bind:
  username: 'cn=freeradius,ou=service,dc=example,dc=com'
  password: 'linuxfabrik'
freeradius__ldap_servers:
  - 'ldaps://dc01.example.com'
  - 'ldaps://dc02.example.com'
```


## Optional Role Variables - LDAP

A filter with a nested FreeRADIUS expansion such as `%{%{Stripped-User-Name}:-%{User-Name}}` contains `{%`, which Ansible takes for Jinja: mark such a filter with `!unsafe`.

`freeradius__ldap_group_filter`

* LDAP filter for group objects.
* Type: String.
* Default: `'(objectClass=group)'` (Active Directory)

`freeradius__ldap_group_membership_filter`

* LDAP filter that finds the groups of a user.
* Type: String.
* Default: `'(member=%{control:LDAP-UserDN})'`

`freeradius__ldap_group_policies__host_var` / `freeradius__ldap_group_policies__group_var`

* Which reply a login gets, by LDAP group of the user and NAS type of the client. The first matching entry in list order wins; a login that matches none is rejected. Entries are merged on `group` and `nas_type`.
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `group`:

        * Mandatory. Name of the LDAP group.
        * Type: String.

    * `nas_type`:

        * Mandatory. NAS type of the client, one of the `name`s in `freeradius__nas_types__*_var`.
        * Type: String.

    * `policy_name`:

        * Optional. Name shown as `policy=` in `auth.log`.
        * Type: String.
        * Default: the value of `group`

    * `reply`:

        * Optional. Reply attributes, e.g. `Cisco-AVPair := "shell:priv-lvl=15"` for Cisco or `Service-Type := Administrative-User` for other vendors.
        * Type: List of strings.

    * `state`:

        * Optional. `present` or `absent`.
        * Type: String.
        * Default: `'present'`

`freeradius__ldap_network_timeout`

* Seconds to wait for the TCP connect and TLS handshake to an LDAP server, before the next server is tried.
* Type: Number.
* Default: `3`
* Deviates from the upstream default of 10 seconds, which on RHEL 9 and 10 does not apply to LDAPS and StartTLS, leaving only the much longer TCP connect timeout of the kernel. With a domain controller down, the network device would otherwise give up before FreeRADIUS reaches the next one.

`freeradius__ldap_pool_max`

* Maximum number of connections to LDAP, as a number or a reference to another FreeRADIUS setting. More connections pay off only with many logins at once.
* Type: Number or string.
* Default: `'${thread[pool].max_servers}'`

`freeradius__ldap_pool_min`

* Minimum number of connections to LDAP. FreeRADIUS always starts without a connection, so that it also starts while no LDAP server is reachable.
* Type: Number.
* Default: `1`
* Deviates from the upstream default `${thread[pool].min_spare_servers}` (3): a RADIUS server for logins to network devices needs no idle connections, and every connection is one more bind to the domain controllers.

`freeradius__ldap_pool_spare`

* Number of idle connections to LDAP to keep open.
* Type: Number.
* Default: `0`
* Deviates from the upstream default `${thread[pool].max_spare_servers}` (10), for the same reason as `freeradius__ldap_pool_min`.

`freeradius__ldap_res_timeout`

* Seconds to wait for the result of an LDAP operation.
* Type: Number.
* Default: `5`
* Deviates from the upstream default `20`: the network device gives up after a few seconds anyway.

`freeradius__ldap_start_tls`

* Encrypt the connection to `ldap://` servers with StartTLS. Without effect on `ldaps://` servers, which are always encrypted. With `false`, the bind password and the password of every login go over the network in plain text.
* Type: Bool.
* Default: `true`
* Deviates from the upstream default `no`, for that reason.

`freeradius__ldap_tls_ca`

* PEM bundle of the CAs that issue the certificates of the LDAP servers. If empty, the CAs of the `ldap.conf` of the system apply.
* Type: String.
* Default: the value of `freeradius__tls_ca`

`freeradius__ldap_user_filter`

* LDAP filter for the user object.
* Type: String.
* Default: `'(&(sAMAccountName=%{User-Name})(!(userAccountControl:1.2.840.113556.1.4.803:=2)))'` (Active Directory, without disabled accounts)

Example:
```yaml
# optional
freeradius__ldap_group_filter: '(objectClass=groupOfNames)'
freeradius__ldap_group_membership_filter: '(member=%{control:LDAP-UserDN})'
freeradius__ldap_group_policies__group_var:
  - group: 'network-admins'
    nas_type: 'cisco'
    policy_name: 'switch admin'
    reply:
      - 'Cisco-AVPair := "shell:priv-lvl=15"'
freeradius__ldap_network_timeout: 3
freeradius__ldap_pool_max: 8
freeradius__ldap_pool_min: 1
freeradius__ldap_pool_spare: 0
freeradius__ldap_res_timeout: 5
freeradius__ldap_start_tls: true
freeradius__ldap_tls_ca: '{{ lookup("ansible.builtin.file", inventory_dir ~ "/host_files/" ~ inventory_hostname ~ "/etc/raddb/linuxfabrik/certs/ldap-ca.pem") }}'
freeradius__ldap_user_filter: '(uid=%{User-Name})'
```


## Optional Role Variables - MAC Authentication

`freeradius__mac_allowlist__host_var` / `freeradius__mac_allowlist__group_var`

* The MAC addresses that get network access by MAC authentication, for wired and wireless access alike. Less secure than EAP-TLS, since a MAC address is easily spoofed: narrow entries down with `check` where possible.
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `name`:

        * Mandatory. MAC address, written as the network device sends it as user name (Cisco: `00005e005301`). Case-insensitive.
        * Type: String.

    * `check`:

        * Optional. Further conditions as FreeRADIUS check items, all of which must match, e.g. `NAS-Port-Id == "GigabitEthernet1/0/21"`.
        * Type: List of strings.

    * `comment`:

        * Optional. Comment above the entry in the allowlist file.
        * Type: String.

    * `device_class`:

        * Optional. Device class, shown as `class=` in `auth.log`.
        * Type: String.

    * `reply`:

        * Optional. Reply attributes for an accepted device.
        * Type: List of strings.

    * `state`:

        * Optional. `present` or `absent`.
        * Type: String.
        * Default: `'present'`

Example:
```yaml
# optional
freeradius__mac_allowlist__group_var:
  - name: '00005e005301'
    comment: 'label printer in the warehouse'
    device_class: 'printer'
    check:
      - 'NAS-IP-Address == 192.0.2.11'
      - 'NAS-Port-Id == "GigabitEthernet1/0/21"'
```


## Troubleshooting

**Why was a request rejected or not answered?**

* `auth.log` names the reason of every reject (`reason=`). For more, stop the service and run `radiusd -X` (`freeradius -X` on Debian and Ubuntu) in the foreground.

**`reason="certificate rejected: unable to get certificate CRL (OpenSSL error 3)"`**

* The CA of the client certificate has no CRL: add its URL to `freeradius__crl_urls`, and check `systemctl status freeradius-fetch-crl.service`.

**`reason="certificate rejected: CRL has expired (OpenSSL error 12)"`**

* The CA did not publish a new CRL in time, or the download fails (`journalctl --unit freeradius-fetch-crl.service`). Fix the CRL distribution; `freeradius__eap_allow_expired_crl: true` lets clients in until then.

**The handler `freeradius: validate config; restart freeradius` fails without a message**

* `radiusd -C` writes the reason to `radius.log` in the log directory of FreeRADIUS.

**FreeRADIUS fails to start, `radiusd -X` reports `Address already in use`**

* Two sites listen on the same port, for example a site of `freeradius__sites__*_var` on 1812 next to the site `default`. Give the site a port of its own, or disable `default`.

**A login gets no answer, `reason="LDAP not reachable"`**

* No LDAP server of `freeradius__ldap_servers` answered within `freeradius__ldap_network_timeout`. Check the connection and the certificate of the LDAP servers (`ldapsearch -H ldaps://... -x`).


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
