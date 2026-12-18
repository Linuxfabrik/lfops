# Ansible Role linuxfabrik.lfops.repo_regula

This role deploys the package repository of [Regula](https://docs.regulaforensics.com/), which serves the Document Reader SDK and the Face SDK.


*Available in the next LFOps release.*


## Known Limitations

* Regula publishes the repository for RHEL 9 only. The role deploys it on every release of the Red Hat family; the packages are verified on RHEL 9 and 10.


## Tags

`repo_regula`

* Deploys the Regula package repository and its signing key.
* Triggers: none.


## Optional Role Variables

`repo_regula__basic_auth_login`

* Use HTTP basic auth to login to the repository. Only takes effect together with a custom mirror URL; the repository of the vendor does not use basic auth. Defaults to `lfops__repo_basic_auth_login`, making it easy to set this for all `repo_*` roles.
* Type: Dictionary.
* Default: `'{{ lfops__repo_basic_auth_login | d("") }}'`
* Subkeys:

    * `password`:

        * Mandatory. Password.
        * Type: String.

    * `username`:

        * Mandatory. Username.
        * Type: String.

`repo_regula__mirror_url`

* Set the URL to a custom mirror server providing the repository. Defaults to `lfops__repo_mirror_url` to allow easily setting the same URL for all `repo_*` roles. If `lfops__repo_mirror_url` is not set, the repository of the vendor is used.
* Type: String.
* Default: `'{{ lfops__repo_mirror_url | d("") }}'`

Example:
```yaml
# optional
repo_regula__basic_auth_login:
  username: 'my-username'
  password: 'linuxfabrik'
repo_regula__mirror_url: 'https://mirror.example.com'
```


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
