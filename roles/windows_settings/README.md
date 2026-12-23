# Ansible Role linuxfabrik.lfops.windows_settings

This role applies basic settings to Windows Server: services, paging file, NetBIOS, time limit for disconnected Remote Desktop sessions, drive letter of the CD-ROM drive, appearance of the desktop, and activation against a KMS server.


*Available in the next LFOps release.*


## How the Role Behaves

* Stops and disables the services DiagTrack (Connected User Experiences and Telemetry) and SysMain (formerly Superfetch). A service that does not exist on the host is skipped.
* Sets one paging file of a fixed size and removes the paging files on all other disks. The role aborts if the disk does not have enough space. The change takes effect with the next reboot. The role does not reboot the host, but reports at the end of the run that a reboot is needed.
* Disables NetBIOS over TCP/IP on all network adapters that have an IP address.
* Logs off Remote Desktop sessions that have been disconnected for 8 hours, including whatever still runs in them. The role sets the limit on the RDP listener, on standalone servers and domain controllers alike. It applies to sessions that log on afterwards, without a reboot. A Group Policy that sets "Set time limit for disconnected sessions" takes precedence.
* Moves the CD-ROM drive to `Z:`, so that `D:` is free for a data disk. Further CD-ROM drives get `Y:`, `X:` and so on. The role aborts if another drive uses the letter.
* Adjusts the visual effects for best performance and sets the desktop background. Both only apply to the account Ansible logs in with, from its next logon on.
* Activates Windows against a KMS server if `windows_settings__kms_server` is set. Windows needs a KMS client key for that, which the images of cloud providers usually contain. The run fails if the KMS server, port TCP 1688, does not answer.


## Tags

`windows_settings`

* Applies all settings.
* Triggers: none.

`windows_settings:background`

* Sets the desktop background.
* Triggers: none.

`windows_settings:cdrom`

* Moves the CD-ROM drive to another drive letter.
* Triggers: none.

`windows_settings:kms`

* Activates Windows against a KMS server.
* Triggers: none.

`windows_settings:netbios`

* Disables NetBIOS over TCP/IP.
* Triggers: none.

`windows_settings:pagefile`

* Sets the paging file.
* Triggers: none.

`windows_settings:rdp`

* Sets the time limit for disconnected Remote Desktop sessions.
* Triggers: none.

`windows_settings:state`

* Stops and disables services.
* Triggers: none.

`windows_settings:visual_effects`

* Adjusts the visual effects for best performance.
* Triggers: none.


## Optional Role Variables

`windows_settings__background_color`

* The color of the desktop background as three numbers for red, green and blue, which also removes the wallpaper. Use it to tell servers apart, for example `'232 17 35'` (red) for production and `'16 137 62'` (green) for test servers. Empty leaves the background as it is.
* Type: String.
* Default: `''`

`windows_settings__cdrom_drive_letter`

* The drive letter of the CD-ROM drive. Empty leaves it as it is.
* Type: String.
* Default: `'Z'`
* Deviates from the upstream default, the first free letter: a CD-ROM drive on `D:` would push a data disk added later to another letter.

`windows_settings__disable_netbios`

* Whether to disable NetBIOS over TCP/IP. `false` leaves the setting as it is.
* Type: Bool.
* Default: `true`
* Deviates from the upstream default `false`: name resolution by NetBIOS broadcast lets anyone in the same network answer for another host and collect password hashes.

`windows_settings__disable_visual_effects`

* Whether to disable the visual effects of the desktop. `false` leaves them as they are.
* Type: Bool.
* Default: `true`
* Deviates from the upstream default `false`: animations and font smoothing slow down Remote Desktop sessions.

`windows_settings__disabled_services__host_var` / `windows_settings__disabled_services__group_var`

* The services to stop and disable.
* Type: List of dictionaries.
* Default: `DiagTrack`, `SysMain`
* Deviates from the upstream default, where both start automatically: DiagTrack sends usage data to Microsoft, and SysMain preloads applications into memory, which benefits desktops rather than servers.

* Subkeys:

    * `name`:

        * Mandatory. The name of the service, not its display name.
        * Type: String.

    * `state`:

        * Optional. `absent` leaves the service as it is. It does not enable a service that was disabled before.
        * Type: String.
        * Default: `'present'`

`windows_settings__kms_server`

* The KMS server to activate Windows against. Empty leaves the activation alone.
* Type: String.
* Default: `''`

`windows_settings__pagefile_drive_letter`

* The disk the paging file is on.
* Type: String.
* Default: `'C'`

`windows_settings__pagefile_size`

* The size of the paging file in MB. `0` leaves the paging files as they are.
* Type: Number.
* Default: `8192`
* Deviates from the upstream default, a size managed by Windows: a paging file that grows under memory pressure fills up the disk at the worst moment.

`windows_settings__rdp_max_disconnection_time`

* The number of minutes after which Windows logs off a disconnected Remote Desktop session. `0` leaves the limit as it is.
* Type: Number.
* Default: `480`
* Deviates from the upstream default, no limit: a session that is disconnected instead of logged off keeps its programs, memory and one of the two administrative sessions for good.

Example:
```yaml
# optional
windows_settings__background_color: '232 17 35'
windows_settings__cdrom_drive_letter: 'Z'
windows_settings__disable_netbios: true
windows_settings__disable_visual_effects: true
windows_settings__disabled_services__host_var:
  - name: 'Spooler'
  - name: 'SysMain'
    state: 'absent'
windows_settings__kms_server: 'kms.example.com'
windows_settings__pagefile_drive_letter: 'D'
windows_settings__pagefile_size: 8192
windows_settings__rdp_max_disconnection_time: 480
```


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
