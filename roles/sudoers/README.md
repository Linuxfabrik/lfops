# Ansible Role linuxfabrik.lfops.sudoers

This role manages files in `/etc/sudoers.d` and has `visudo` check each of them before it goes live.


*Available in the next LFOps release.*


## How the Role Behaves

* Each file is rendered to a temporary file and checked with `visudo --check` before it replaces the one in `/etc/sudoers.d`. A file with a syntax error aborts the run, and the file on the host stays as it was. This matters because a broken file in `/etc/sudoers.d` affects every user of sudo, the Ansible user included.
* After the files are in place, `visudo --check --file=/etc/sudoers` checks `/etc/sudoers` together with everything it includes. This finds what a single file does not show, for example an alias that two files define. The run aborts on such a finding with the files already deployed; sudo skips the entries it cannot parse and keeps working with the rest.
* The files belong to `root:root` with mode `0440`. A timestamped backup is kept next to a file that is overwritten. sudo does not read these copies, as it skips every file whose name contains a `.` or ends in `~`.
* For the same reason a file name may only consist of letters, digits, `_` and `-`. The role refuses any other name, since sudo would ignore the file without a message.
* sudo reads the files in `/etc/sudoers.d` in lexical order, and the last matching rule wins. Use a numeric prefix such as `50-` to place a file.
* The role only touches the files listed in `sudoers__files__*_var`. Other files in `/etc/sudoers.d` stay, such as those of packages, of cloud-init or of the [login](https://github.com/Linuxfabrik/lfops/tree/main/roles/login) and [monitoring_plugins](https://github.com/Linuxfabrik/lfops/tree/main/roles/monitoring_plugins) roles. To remove a file, list it with `state: 'absent'`.
* `/etc/sudoers` itself is not managed. It has to include `/etc/sudoers.d`, as the supported distributions ship it.
* Without an entry in `sudoers__files__*_var` the role does nothing.


## Requirements

* sudo with `visudo` must be installed. The role does not install it.


## Tags

`sudoers`

* Removes and deploys the files in `/etc/sudoers.d` and checks the result with `visudo`.
* Triggers: none.


## Optional Role Variables

`sudoers__files__host_var` / `sudoers__files__group_var`

* The files to manage in `/etc/sudoers.d`.
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `name`:

        * Mandatory. Name of the file in `/etc/sudoers.d`. Letters, digits, `_` and `-` only.
        * Type: String.

    * `content`:

        * Mandatory unless `state` is `absent`. The content of the file in the syntax of `sudoers(5)`.
        * Type: String.

    * `state`:

        * Optional. State of the file, one of `present`, `absent`.
        * Type: String.
        * Default: `'present'`

Example:
```yaml
# optional
sudoers__files__host_var:
  - name: '50-backup-operators'
    content: |-
      Cmnd_Alias BACKUP = /usr/local/sbin/backup-now, /usr/bin/systemctl restart backup.service
      %backup-operators ALL=(root) NOPASSWD: BACKUP
  - name: '60-deploy'
    content: 'deploy ALL=(appuser) NOPASSWD: ALL'
  - name: 'old-rules'
    state: 'absent'
```


## Troubleshooting

**The run aborts at `Deploy the files in /etc/sudoers.d` with `failed to validate`**

* `visudo` rejected the content of the file. The message names the line. Nothing was changed on the host for this file; correct `content` and run the role again.

**The run aborts with ``sudoers: `visudo --check --file=/etc/sudoers` reports errors``**

* The files of this role are valid on their own, but not together with the rest of the sudo configuration, for example because an alias is defined twice. The message names the file and the line. Rename the alias or remove the duplicate and run the role again.


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
