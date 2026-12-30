# Ansible Role linuxfabrik.lfops.repo_proxysql

This role deploys the [ProxySQL Package Repository](https://proxysql.com/documentation/installing-proxysql/).


*Available since LFOps `3.0.0`.*


## Tags

`repo_proxysql`

* Deploys the ProxySQL Package Repository.
* Triggers: none.


## Mandatory Role Variables

`repo_proxysql__version__host_var` / `repo_proxysql__version__group_var`

* The version of the ProxySQL repository which should be installed. For the usage in `host_vars` / `group_vars` (can only be used in one group at a time).
* Supported: `3.1`. ProxySQL maintains one series for the community at a time, and earlier series only get fixes for its paying customers, see the [ProxySQL release policy](https://proxysql.com/documentation/release-policy).
* On RHEL 8, ProxySQL comes from the AlmaLinux 8 builds, which may lag behind the RHEL 9 and 10 builds.
* Type: String.

Example:
```yaml
# mandatory
repo_proxysql__version__host_var: '3.1'
```


## Optional Role Variables

`repo_proxysql__basic_auth_login`

* Use HTTP basic auth to login to the repository. Only takes effect together with a custom mirror URL; the default public repositories do not use basic auth. Defaults to `lfops__repo_basic_auth_login`, making it easy to set this for all `repo_*` roles.
* Type: Dictionary.
* Default: `'{{ lfops__repo_basic_auth_login | d("") }}'`
* Subkeys:

    * `password`:

        * Mandatory. Password.
        * Type: String.

    * `username`:

        * Mandatory. Username.
        * Type: String.

`repo_proxysql__mirror_url`

* Set the URL to a custom mirror server providing the repository at `<mirror URL>/el/<major version>/<architecture>/proxysql-<version>/`, for example `el/9/x86_64/proxysql-3.1/`. Defaults to `lfops__repo_mirror_url` to allow easily setting the same URL for all `repo_*` roles. If `lfops__repo_mirror_url` is not set, the default mirrors of the repo are used.
* Type: String.
* Default: `'{{ lfops__repo_mirror_url | d("") }}'`

Example:
```yaml
# optional
repo_proxysql__basic_auth_login:
  username: 'my-username'
  password: 'linuxfabrik'
repo_proxysql__mirror_url: 'https://mirror.example.com'
```


## Troubleshooting

**The run aborts with `ProxySQL X.Y is not supported by this role`**

* `repo_proxysql__version__host_var` / `repo_proxysql__version__group_var` names a series ProxySQL no longer maintains for the community, or one this role does not cover yet. Set a supported version. A host that runs an older series gets the newer one with its next package update, so read the ProxySQL release notes first.


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
