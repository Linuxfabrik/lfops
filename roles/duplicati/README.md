# Ansible Role linuxfabrik.lfops.duplicati

This role installs [Duplicati](https://duplicati.com/) on Windows Server and configures a daily, encrypted, file-based backup to [OpenStack Object Storage ("Swift")](https://wiki.openstack.org/wiki/Swift) or to an SMB share. For Linux, use the [duplicity](https://github.com/Linuxfabrik/lfops/tree/main/roles/duplicity) role.


*Available in the next LFOps release.*


## How the Role Behaves

* The backup is a scheduled task, `Linuxfabrik Duplicati Backup`, that runs as SYSTEM. The role does not set up the Duplicati service with its web interface, and does not manage backup jobs that were created there.
* The task reads all files from a volume snapshot (VSS), so files in use are backed up as well. If Windows cannot create the snapshot, the backup fails.
* The task ends with the result `0` if the backup succeeded, including when there was nothing to upload, `2` if there were warnings (for example a file that could not be read) and `3`, `50`, `100` or `200` if it failed or is incomplete. Monitor it with the [scheduled-task](https://github.com/Linuxfabrik/monitoring-plugins/tree/main/check-plugins/scheduled-task) check. With `duplicati__mail_url`, Duplicati also sends a mail on warnings and errors, but not if it cannot start at all.
* The script, its parameter files with the secrets, the local database and the logs of the last 30 days are in `C:\Program Files\Linuxfabrik\Duplicati`, accessible by SYSTEM and administrators only. The directory is not part of the backup.
* The controller downloads the MSI package from GitHub, checks it against `duplicati__sha256` and copies it to the host. The host only needs access to the backup target. The role installs the package if the host has another version. It never reboots the host, but reports at the end of the run if a reboot is needed.
* The role does not send usage reports to the Duplicati project.


### Restoring Files

Run these commands in a PowerShell that was started as administrator. `duplicati.ps1` passes the target, the login and the passphrase to Duplicati, and takes any [Duplicati command](https://docs.duplicati.com/duplicati-programs/command-line-interface-cli) with its arguments.

```powershell
cd "$env:ProgramFiles\Linuxfabrik\Duplicati"
Set-ExecutionPolicy -Scope Process Bypass

# find a file in all backups
.\duplicati.ps1 find '*report.xlsx'

# restore a directory of the newest backup to another place
.\duplicati.ps1 restore 'C:\data\reports\*' '--restore-path=C:\restore'

# restore the state of a certain day
.\duplicati.ps1 restore 'C:\data\reports\*' '--restore-path=C:\restore' '--time=2026-10-01'
```

To restore the data of a lost host, run the role on the replacement with the same inventory and `duplicati__task_enabled: false`, and add `'--no-local-db=true'` to the `restore` command. Afterwards, run `.\duplicati.ps1 repair` to rebuild the local database from the backup, and enable the task again.


## Known Limitations

* `C:\Windows` is not part of the backup. That includes the IIS configuration, the scheduled tasks, and the databases of Active Directory, AD CS and the DHCP server. Export them to a directory that is backed up, or back up the system state with Windows Server Backup. A domain controller cannot be restored from this backup.
* Databases such as Microsoft SQL Server need a dump to a directory that is backed up.
* Only `C:\` is backed up by default. Add every further disk to `duplicati__backup_sources__host_var`.


## Tags

`duplicati`

* Installs and configures Duplicati.
* Triggers: none.

`duplicati:configure`

* Deploys the script and the parameter files, and manages the scheduled task.
* Triggers: none.

`duplicati:dump`

* Manages the scheduled task.
* Triggers: none.

`duplicati:state`

* Manages the scheduled task.
* Triggers: none.


## Mandatory Role Variables

`duplicati__login`

* The login of the Swift storage or the SMB server.
* Type: Dictionary.

* Subkeys:

    * `username`:

        * Mandatory. The username.
        * Type: String.

    * `password`:

        * Mandatory. The password.
        * Type: String.

    * `domain`:

        * Optional. The Windows domain of the user. SMB only.
        * Type: String.

`duplicati__passphrase`

* The passphrase the backup is encrypted with (AES-256). Without it, nobody can restore the backup, so store it outside of the host, for example in Bitwarden, before the first backup runs. It cannot be changed for an existing backup: Duplicati then refuses to run until the old value is back or the backup goes to an empty target.
* Type: String.

`duplicati__sha256`

* The SHA-256 checksum of `duplicati-<version>-win-x64-gui.msi`, shown next to the file on the [release page](https://github.com/duplicati/duplicati/releases). The role aborts if the download does not match.
* Type: String.

`duplicati__version`

* The Duplicati release to install, as named on the release page without the leading `v`.
* Type: String.

Example:
```yaml
# mandatory
duplicati__login:
  username: 'SBI-MF827483'
  password: 'linuxfabrik'
duplicati__passphrase: 'linuxfabrik'
duplicati__sha256: '37a2d505470d21eb288e77b71a2c48187db728955c7a43074f75191e1296cbc3'
duplicati__version: '2.4.1.2_stable_2026-11-30'
```


## Optional Role Variables

`duplicati__backend`

* The storage backend. Possible options: `smb`, `swift`.
* Type: String.
* Default: `'swift'`

`duplicati__backup_sources__host_var` / `duplicati__backup_sources__group_var`

* The paths to back up. A path that does not exist ends the backup with a warning.
* Type: List of dictionaries.
* Default: `C:\`

* Subkeys:

    * `path`:

        * Mandatory. The path of a disk, directory or file.
        * Type: String.

    * `state`:

        * Optional. Either `present` or `absent`.
        * Type: String.
        * Default: `'present'`

`duplicati__excludes__host_var` / `duplicati__excludes__group_var`

* What to leave out of the backup, as [Duplicati filters](https://docs.duplicati.com/security-and-secrets/filters-in-duplicati). Directories end with a backslash, `*` and `?` are wildcards, names in curly brackets are filter groups of Duplicati.
* Type: List of dictionaries.
* Default: The filter groups `{CacheFiles}`, `{OperatingSystem}`, `{SystemFiles}` and `{TemporaryFiles}`, and the few files of Windows that not even SYSTEM can read. See `defaults/main.yml`.

* Subkeys:

    * `filter`:

        * Mandatory. The filter.
        * Type: String.

    * `state`:

        * Optional. Either `present` or `absent`.
        * Type: String.
        * Default: `'present'`

`duplicati__keep_time`

* How long backups are kept. Time formats: `D`, `W`, `M` or `Y`. The newest backup is always kept.
* Type: String.
* Default: `'90D'`

`duplicati__mail_from`

* The sender of the mails.
* Type: String.
* Default: `'{{ mailto_root__from | d("") }}'`

`duplicati__mail_login`

* The login of the mail server, if it needs one.
* Type: Dictionary.
* Default: `{}`

* Subkeys:

    * `username`:

        * Mandatory. The username.
        * Type: String.

    * `password`:

        * Mandatory. The password.
        * Type: String.

`duplicati__mail_to`

* The recipients of the mails.
* Type: List of strings.
* Default: `'{{ mailto_root__to | d([]) }}'`

`duplicati__mail_url`

* The mail server, for example `smtp://mail.example.com:587/?starttls=always`. Empty disables the mails.
* Type: String.
* Default: `''`

`duplicati__schedule_time`

* The start time of the daily backup, `HH:MM`. A backup missed while the host was down starts as soon as the host is up again.
* Type: String.
* Default: `'23:MM'`, with a minute that differs per host

`duplicati__smb_path`

* The directory on the SMB share. Each host needs its own. The first backup creates it.
* Type: String.
* Default: `'{{ inventory_hostname }}'`

`duplicati__smb_server`

* The SMB server. Mandatory for the backend `smb`.
* Type: String.
* Default: `''`

`duplicati__smb_share`

* The name of the SMB share. Mandatory for the backend `smb`.
* Type: String.
* Default: `''`

`duplicati__swift_authurl`

* The authentication URL (Keystone v3) of the Swift storage.
* Type: String.
* Default: `'https://swiss-backup02.infomaniak.com/identity/v3'`

`duplicati__swift_container`

* The Swift container. Each host needs its own.
* Type: String.
* Default: `'{{ inventory_hostname }}'`

`duplicati__swift_domain_name`

* The Keystone domain of the user.
* Type: String.
* Default: `'Default'`

`duplicati__swift_region`

* The region of the Swift storage.
* Type: String.
* Default: `'RegionOne'`

`duplicati__swift_tenantname`

* The Swift tenant (project).
* Type: String.
* Default: `'sb_project_{{ duplicati__login["username"] }}'`

`duplicati__task_enabled`

* Whether the scheduled task is enabled.
* Type: Bool.
* Default: `true`

Example:
```yaml
# optional
duplicati__backend: 'smb'
duplicati__backup_sources__host_var:
  - path: 'D:\'
duplicati__excludes__host_var:
  - filter: 'D:\iso\'
duplicati__keep_time: '90D'
duplicati__mail_from: 'noreply@example.com'
duplicati__mail_login:
  username: 'noreply@example.com'
  password: 'linuxfabrik'
duplicati__mail_to:
  - 'root@example.com'
duplicati__mail_url: 'smtp://mail.example.com:587/?starttls=always'
duplicati__schedule_time: '23:15'
duplicati__smb_path: 'server01'
duplicati__smb_server: 'nas.example.com'
duplicati__smb_share: 'backup'
duplicati__task_enabled: true
```


## Troubleshooting

**The backup fails with `Found ... remote files that are not recorded in local storage`**

* The local database is missing or outdated, for example after the host was set up again. If no other host uses the same target, run `duplicati.ps1 repair`.

**The backup ends with the result `2`**

* Look for `[Warning` in the newest file in `C:\Program Files\Linuxfabrik\Duplicati\log`. Add files that cannot be read and do not matter to `duplicati__excludes__host_var`.


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
