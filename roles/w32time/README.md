# Ansible Role linuxfabrik.lfops.w32time

This role configures the time source of Windows Server, using the Windows Time service (`w32time`). For Linux, use the [chrony](https://github.com/Linuxfabrik/lfops/tree/main/roles/chrony) role.


*Available in the next LFOps release.*


## How the Role Behaves

* A host outside of a domain takes its time from `w32time__ntp_servers`.
* A domain member takes its time from the domain, as Kerberos needs it, and the role leaves the configured NTP servers alone. The same goes for a domain controller, except for the PDC emulator: it is the time source of the domain and takes its time from `w32time__ntp_servers`.
* When the PDC emulator role moves to another domain controller, run the role against both.
* The time source set by a group policy takes precedence over this role.
* To check the result, call `w32tm /query /status` on the host.


## Tags

`w32time`

* Configures the time source, and starts and enables the Windows Time service.
* Triggers: w32time restart.


## Optional Role Variables

`w32time__ntp_servers`

* The NTP servers to use as time source.
* Type: List of strings.
* Default: `['linuxfabrik.pool.ntp.org']`
* Deviates from the upstream default `time.windows.com`: `linuxfabrik.pool.ntp.org` is the vendor zone of Linuxfabrik in the NTP Pool, which the `chrony` role uses as well. Its addresses change, so set fixed servers where a firewall only lets NTP through to fixed addresses.

`w32time__type`

* Where the host takes its time from: `NT5DS` for the domain, `NTP` for `w32time__ntp_servers`.
* Type: String.
* Default: `'NT5DS'` on domain members and on domain controllers without the PDC emulator role, else `'NTP'`

Example:
```yaml
# optional
w32time__ntp_servers:
  - 'ntp1.example.com'
  - 'ntp2.example.com'
w32time__type: 'NTP'
```


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
