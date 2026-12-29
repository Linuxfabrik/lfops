# Ansible Role linuxfabrik.lfops.repo_debian_base

This role deploys the base package repositories of Debian and Ubuntu, allowing you to point the host at a custom mirror server. It writes `/etc/apt/sources.list` on Debian 12 and 13 and on Ubuntu 22.04, and `/etc/apt/sources.list.d/ubuntu.sources` on Ubuntu 24.04 and 26.04, which is where each release keeps them. Any other distribution or version fails.

A custom mirror is expected to serve Debian below `/debian` and `/debian-security`, and Ubuntu below `/ubuntu`, security updates included.

After deploying the sources list, the role removes any `.rpmnew` / `.dpkg-dist` / `.ucf-dist` siblings if `lfops__remove_rpmnew_rpmsave: true` is set globally. By default these files are kept.


*Available since LFOps `2.0.0`.*


## Tags

`repo_debian_base`

* Deploys the base package repositories.
* Triggers: none.


## Optional Role Variables

`repo_debian_base__mirror_url`

* Set the URL to a custom mirror server providing the repository. Defaults to `lfops__repo_mirror_url` to allow easily setting the same URL for all `repo_*` roles. If `lfops__repo_mirror_url` is not set either, the default Debian or Ubuntu mirrors are used.
* Type: String.
* Default: `'{{ lfops__repo_mirror_url | d("") }}'`

Example:
```yaml
# optional
repo_debian_base__mirror_url: 'https://mirror.example.com'
```


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
