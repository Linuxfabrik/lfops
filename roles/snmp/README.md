# Ansible Role linuxfabrik.lfops.snmp

[SNMP](http://www.net-snmp.org/) (Simple Network Management Protocol) is the de-facto standard for querying device metrics (CPU, RAM, interface counters, ...) from monitoring systems like LibreNMS, Icinga or Prometheus (via `snmp_exporter`). This role installs the `net-snmp` daemon (`snmpd`) and deploys an `snmpd.conf` with the configured read-only community plus contact / location info.


*Available since LFOps `2.0.0`.*


## How the Role Behaves

* The deployed `snmpd.conf` is the one of RHEL 10, which does not answer the community `public`. RHEL 8 and 9 ship it with `public` enabled.
* The read-only community grants SNMPv1 and SNMPv2c read access to the whole MIB tree and is sent in cleartext. Restrict access to UDP port 161 with the firewall.
* snmpd runs the `extend` commands as `root`. The role does not deploy the scripts they call (e.g. `distro` from [librenms-agent](https://github.com/librenms/librenms-agent)).


## Tags

`snmp`

* Installs and configures snmp.
* Triggers: snmpd.service restart.

`snmp:state`

* Starts, stops or restarts the snmp daemon.
* Triggers: none.


## Mandatory Role Variables

`snmp__rocommunity`

* The SNMPv1 and SNMPv2c read-only community. Must not be `public` or `private`, and may only contain `A-Z a-z 0-9 . _ ~ @ % + = : , / -`, not starting with `-`.
* Type: String.

Example:
```yaml
# mandatory
snmp__rocommunity: 'linuxfabrik'
```


## Optional Role Variables

`snmp__extends__host_var` / `snmp__extends__group_var`

* Commands whose output snmpd publishes in the NET-SNMP-EXTEND-MIB, e.g. for the OS and hardware detection of LibreNMS.
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `name`:

        * Mandatory. Name of the entry. May only contain `A-Z a-z 0-9 . _ -` and must start with a letter or digit.
        * Type: String.

    * `command`:

        * Mandatory, unless `state` is `absent`. The command with its arguments.
        * Type: String.

    * `state`:

        * Optional. `present` or `absent`.
        * Type: String.
        * Default: `'present'`

`snmp__rocommunity_source`

* Host name, IPv4 address or IPv4 network (e.g. `192.0.2.0/24`) the read-only community is accepted from. `default` accepts any IPv4 source.
* Type: String.
* Default: `'default'`

`snmp__snmpd_service_enabled`

* Enables or disables the snmpd service, analogous to `systemctl enable/disable`.
* Type: Bool.
* Default: `true`

`snmp__snmpd_service_state`

* Changes the state of the snmpd service, analogous to `systemctl start/stop/restart/reload`.
* Type: String. One of `reloaded`, `restarted`, `started`, `stopped`.
* Default: `'started'` if `snmp__snmpd_service_enabled` is `true`, else `'stopped'`

`snmp__syscontact`

* Sets the systemcontact information.
* Type: String.
* Default: `'Root <root@localhost>'`

`snmp__syslocation`

* Sets the location of the system.
* Type: String.
* Default: `'unknown'`

Example:
```yaml
# optional
snmp__extends__host_var:
  - name: 'distro'
    command: '/usr/bin/distro'
  - name: 'hardware'
    command: '/bin/cat /sys/devices/virtual/dmi/id/product_name'
  - name: 'manufacturer'
    command: '/bin/cat /sys/devices/virtual/dmi/id/sys_vendor'
  - name: 'serial'
    command: '/bin/cat /sys/devices/virtual/dmi/id/product_serial'
snmp__rocommunity_source: '192.0.2.10'
snmp__snmpd_service_enabled: true
snmp__snmpd_service_state: 'started'
snmp__syscontact: 'webmaster@example.com'
snmp__syslocation: 'Datacenter Zurich'
```


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
