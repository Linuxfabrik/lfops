# Ansible Role linuxfabrik.lfops.chrony

This role installs and configures [chrony](https://chrony.tuxfamily.org/), a NTP daemon. This role configures Chrony

* to act like a client
* by specifying `chrony__allow` to act like a NTP-server providing time syncing to other clients


*Available since LFOps `2.0.0`.*


## How the Role Behaves

* The configuration is fully templated: `/etc/chrony.conf` on the Red Hat family, `/etc/chrony/chrony.conf` on Debian and Ubuntu, each close to the file the distribution ships. Out-of-band edits are overwritten on the next run (a timestamped backup is kept).
* chronyd uses only the sources from `chrony__ntp_pools` and `chrony__ntp_servers`, by default the Linuxfabrik vendor zone `linuxfabrik.pool.ntp.org` of the NTP Pool. If both are set to `[]`, the role aborts, since the host would have no time source. The distribution's default pools, time sources from DHCP and, on Debian and Ubuntu, `/etc/chrony/sources.d` are not used. Ubuntu 26.04 ships its default pools in `/etc/chrony/sources.d`, where chronyd would prefer them over every source from the inventory.
* On Debian and Ubuntu, drop-ins in `/etc/chrony/conf.d` are read at the beginning of the deployed `chrony.conf`, so the role's settings win over a drop-in that sets the same directive. Debian 13 and Ubuntu 26.04 read them at the end of their own `chrony.conf`, where a drop-in would win. Directives that add something instead of replacing it still take effect from a drop-in: a `pool`, `server` or `sourcedir` there adds time sources next to the ones from the inventory, and with the `prefer` option chronyd uses only those. Likewise, `allow` and `deny` add access rules.
* The deployed `chrony.conf` loads no key file, so NTP sources are not authenticated with symmetric keys. RHEL 10's own `chrony.conf` does the same, while RHEL 8 and 9, Debian and Ubuntu load a key file that holds no keys (`/etc/chrony.keys`, `/etc/chrony/chrony.keys`).


## Requirements

Manual steps:

* Optional: With `chrony__ntpsigndsocket`, give the chrony user access to the Samba socket. Samba stops the whole domain controller unless the socket directory is owned by `root` with mode `0750`, so grant access through its group: `chrony` on the Red Hat family, `_chrony` on Debian and Ubuntu. On the Red Hat family, SELinux also blocks chronyd from the socket, since Samba runs as `unconfined_service_t`. For example, with the [files](https://github.com/Linuxfabrik/lfops/tree/main/roles/files) and [selinux](https://github.com/Linuxfabrik/lfops/tree/main/roles/selinux) roles:

    ```yaml
    files__directories__host_var:
      - path: '/var/lib/samba/ntp_signd'
        owner: 'root'
        group: 'chrony'  # '_chrony' on Debian and Ubuntu
        mode: 0o750
    selinux__modules__host_var:
      - name: 'chronyd_ntp_signd'
        content_te: |
          module chronyd_ntp_signd 1.0;

          require {
              type chronyd_t;
              type samba_var_t;
              type unconfined_service_t;
              class sock_file write;
              class unix_stream_socket connectto;
          }

          # Of the samba_var_t sockets, DAC lets the chrony user reach only this one, the others
          # are in /var/lib/samba/private (0700). connectto also covers abstract sockets of other
          # unconfined services, which no file permission guards.
          allow chronyd_t samba_var_t:sock_file write;
          allow chronyd_t unconfined_service_t:unix_stream_socket connectto;
    ```


## Tags

`chrony`

* Installs and configures chrony.
* Triggers: chrony service restart (`chronyd.service` on the Red Hat family, `chrony.service` on Debian and Ubuntu).

`chrony:state`

* Manages the state of the chrony service.
* Triggers: none.


## Optional Role Variables

`chrony__allow`

* A list of subnets which are allowed to access the server as a NTP server. Setting this effectively turns this server into a NTP server.
* Type: List.
* Default: `[]`

`chrony__bindaddress`

* On which address chrony should listen. Can be used to restrict access to a certain address.
* Type: String.
* Default: unset

`chrony__binddevice`

* To which network interface chrony should bind. Can be used to restrict access to certain interfaces. Note that this does not work with enforcing SELinux. Try using `chrony__bindaddress`.
* Type: String.
* Default: unset

`chrony__clientloglimit`

* Memory in bytes that chronyd may use to track the clients it serves, which `chrony__ratelimit` needs. The chrony default of 524288 bytes covers 4096 addresses; a public NTP server sees far more, so give it at least 16777216 bytes (131072 addresses).
* Type: Number.
* Default: unset

`chrony__ntp_pools`

* A list of NTP server pools. Same as `chrony__ntp_servers`, except that it is used to specify a pool of NTP servers rather than a single NTP server. A pool name has to resolve to several addresses, of which chronyd uses up to four. Put a hostname with a single address into `chrony__ntp_servers`, since chronyd keeps resolving a pool name until it gets four sources from it.
* Type: List.
* Default: `['linuxfabrik.pool.ntp.org']` if `chrony__ntp_servers` is empty, else `[]`
* Deviates from the distributions, which ship their own vendor zones of the NTP Pool: `linuxfabrik.pool.ntp.org` is the vendor zone of Linuxfabrik. Like any pool, its addresses change, so a firewall that only lets NTP through to fixed addresses blocks it; set `chrony__ntp_servers` to fixed servers there.

`chrony__ntp_servers`

* A list of NTP servers which should be used as a time source. The `iburst` option is always used, meaning chronyd will start with a burst of 4-8 requests in order to make the first update of the clock sooner.
* Type: List.
* Default: `[]`

`chrony__ntpsigndsocket`

* Directory of the `ntp_signd` socket on a Samba Active Directory domain controller, usually `/var/lib/samba/ntp_signd`. Windows domain members take their time from the domain controller and only accept signed answers (MS-SNTP); with this set, chronyd has Samba sign them, without it chronyd leaves their requests unanswered. Needs `chrony__allow` and the manual steps under Requirements. On Debian and Ubuntu, the AppArmor profile of chronyd only allows the socket in `/var/lib/samba/ntp_signd`.
* MS-SNTP requests are not authenticated, so any client in `chrony__allow` can get answers signed with the password hash of a computer account and try to crack it offline. Restrict `chrony__allow` to the networks of the domain members.
* Type: String.
* Default: unset

`chrony__ratelimit`

* Options of the `ratelimit` directive, which limits the responses to clients that poll too often, for example `'interval 1 burst 16'` (at most one response every 2 seconds on average, bursts of up to 16). Only takes effect together with `chrony__allow`. The `kod` option, which asks a client to poll less often, needs chrony 4.6 or newer and is not available on RHEL 8.
* Type: String.
* Default: unset

`chrony__service_enabled`

* Enables or disables the chrony service, analogous to `systemctl enable/disable`.
* Type: Bool.
* Default: `true`

`chrony__service_state`

* Changes the state of the chrony service, analogous to `systemctl start/stop/restart/reload`.
* Type: String. One of `reloaded`, `restarted`, `started`, `stopped`.
* Default: `'started'` if `chrony__service_enabled` is `true`, else `'stopped'`

Example:
```yaml
# optional
chrony__allow:
  - '192.0.2.0/24' # whole subnet
  - '198.51.100.8' # only this address
chrony__bindaddress: '192.0.2.1'
chrony__binddevice: 'eth0'
chrony__clientloglimit: 16777216
chrony__ntp_pools:
  - 'ch.pool.ntp.org'
chrony__ntp_servers:
  - '192.0.2.2'
chrony__ntpsigndsocket: '/var/lib/samba/ntp_signd'
chrony__ratelimit: 'interval 1 burst 16'
chrony__service_enabled: true
chrony__service_state: 'started'
```


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
