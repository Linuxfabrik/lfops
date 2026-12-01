# Ansible Role linuxfabrik.lfops.tools

This role ensures that some additional tools are installed and the Bash environment is configured.

Tools that this role installs:

* bash-completion
* cloud-guest-utils on Debian and Ubuntu, cloud-utils-growpart on RHEL
* jq
* lsof
* nano
* rsync
* sudo
* vim
* wget

This role sets some new Bash alias for:

* dmesg
* poweroff
* reboot
* whatismyip

Bash:

* export EDITOR
* Keeps an unlimited history with timestamps (`HISTSIZE=-1`, `HISTFILESIZE=-1`, `HISTTIMEFORMAT="%Y-%m-%d %T "`), without duplicates and commands that start with a space (`HISTCONTROL=ignoreboth`), and appends to the history file, so parallel sessions do not overwrite each other's commands (`shopt -s histappend`).
* Colorizes the Bash prompt and sets it to something like `[17:30:19 user@server rocky9 .../www/html/wp-content]$ `. The distribution is the `ID` and the major `VERSION_ID` from `/etc/os-release`. After a failed command, the prompt shows its exit code on a red background in front of the `$`: `[17:30:19 user@server rocky9 ~]1$ `.


*Available since LFOps `2.0.0`.*


## How the Role Behaves

* On Debian and Ubuntu, `/etc/bash.bashrc` also loads the history settings, since these distributions only source `/etc/profile.d` in login shells, and a non-login shell such as `sudo -s` would shorten the history file to 500 lines.
* On Debian and Ubuntu, `~/.bashrc` sets its own history limits and prompt. The role removes `HISTSIZE` and `HISTFILESIZE` and appends a block that loads `/etc/profile.d/prompt.sh` in `/etc/skel/.bashrc` and in the existing `~/.bashrc` of root and of all users from UID 1000 on; the rest of these files stays as it is. A size limit set there on purpose is removed as well.


## Dependent Roles

Any [LFOps playbook](https://github.com/Linuxfabrik/lfops/blob/main/playbooks/README.md) that installs this role runs these for you. Optional ones can be disabled via the playbook's skip variables.

* On RHEL-compatible systems, the EPEL repository must be enabled (role: [linuxfabrik.lfops.repo_epel](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_epel)).


## Tags

`tools`

* Installs and configures some tools.
* Triggers: none.


## Optional Role Variables

`tools__editor`

* Set the standard editor, for example for editing crontabs.
* Type: String.
* Default: `'nano'`

`tools__icinga2_api_url`

* The URL of the Icinga2 API (usually on the Icinga2 Master). This will be used to set a downtime for the corresponding host and all its services in the `reboot` alias.
* Type: String.
* Default: `'https://{{ icinga2_agent__icinga2_master_host | d(icinga2_agent__icinga2_master_cn | d("")) }}:{{ icinga2_agent__icinga2_master_port | d(5665) }}'`

`tools__icinga2_api_user_login`

* The Icinga2 API User to set the downtime for the corresponding host and all its services in the `reboot` alias. The role writes it into `/usr/local/sbin/schedule-icinga-downtime`, which only root may read and run, and which the alias calls. Defaults to the downtime API user the `icinga2_master` role creates. When neither is set, the alias sets no downtime.
* Type: Dictionary.
* Default: `'{{ icinga2_master__downtime_api_user | d({}) }}'`

`tools__icinga2_hostname`

* The hostname of the Icinga2 host on which the downtime should be set.
* Type: String.
* Default: `'{{ ansible_facts["nodename"] }}'`

`tools__prompt_ps1`

* Set a custom primary prompt for bash. This is displayed before each command.
* Type: String.
* Default: green, if the host is in an Ansible group whose name contains `test` (e.g. `test` or `env_test`); yellow, if a group name contains `stage`; red otherwise, assuming a productive machine.

`tools__prompt_short_pwd`

* Set to `true` to shorten every directory in the prompt but the last to its first character, like fish does: `/var/www/html` becomes `/v/w/html`. Otherwise the prompt shows the last three directories (`PROMPT_DIRTRIM=3`).
* Type: Bool.
* Default: `false`

`tools__prompt_use_fqdn`

* Set to `true` to show the FQDN in the prompt.
* Type: Bool.
* Default: `false`

Example:

```yaml
# optional
tools__editor: 'vim'
tools__icinga2_api_url: 'https://icinga.example.com:5665'
tools__icinga2_api_user_login:
  username: 'downtime-user'
  password: 'linuxfabrik'
tools__icinga2_hostname: 'myhost.example.com'
tools__prompt_ps1: '[\[\033[0;34m\]\t \u@\h \w$NO_COLOR]\$ '
tools__prompt_short_pwd: true
tools__prompt_use_fqdn: true
```


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
