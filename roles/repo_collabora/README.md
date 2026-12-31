# Ansible Role linuxfabrik.lfops.repo_collabora

This role deploys the official package repository for [Collabora Enterprise](https://www.collaboraonline.com/) (a self-hostable web-based office suite based on LibreOffice).

*Available since LFOps `2.0.0`.*


## How the Role Behaves

* With a mirror URL, the role expects the repository at `<mirror URL>/el/<major version>/<architecture>/CollaboraOnline_<version>_customer/` on the Red Hat family and at `<mirror URL>/CollaboraOnline/<version>/customer-deb-<customer token>` on Debian and Ubuntu.


## Known Limitations

* HTTP basic auth for a mirror is supported on the Red Hat family only.


## Tags

`repo_collabora`

* Deploys the Collabora Enterprise Repository.
* Triggers: none.


## Mandatory Role Variables

`repo_collabora__customer_token`

* The Customer Token to the Collabora Enterprise subscription.
* Type: String.

`repo_collabora__version`

* The version of Collabora Enterprise to be installed.
* Type: String.

Example:
```yaml
# mandatory
repo_collabora__customer_token: 'Example-Company-eragf35eb18692b7c0ufd3f03199a39i2233h5k8'
repo_collabora__version: '24.04'
```


## Optional Role Variables

`repo_collabora__basic_auth_login`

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

`repo_collabora__mirror_url`

* Set the URL to a custom mirror server providing the repository. Defaults to `lfops__repo_mirror_url` to allow easily setting the same URL for all `repo_*` roles. If `lfops__repo_mirror_url` is not set, the default mirrors of the repo are used.
* Type: String.
* Default: `'{{ lfops__repo_mirror_url | d("") }}'`

Example:
```yaml
# optional
repo_collabora__basic_auth_login:
  username: 'my-username'
  password: 'linuxfabrik'
repo_collabora__mirror_url: 'https://mirror.example.com'
```


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
