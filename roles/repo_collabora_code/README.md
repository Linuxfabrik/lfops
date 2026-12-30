# Ansible Role linuxfabrik.lfops.repo_collabora_code

This role deploys the official [Collabora CODE Repository](https://docs.fedoraproject.org/en-US/collabora_code/).


*Available since LFOps `2.0.0`.*


## How the Role Behaves

* With a mirror URL, the role expects the repository at `<mirror URL>/el/<major version>/<architecture>/CollaboraOnline_CODE/` on the Red Hat family and at `<mirror URL>/CollaboraOnline/CODE-deb` on Debian and Ubuntu.


## Known Limitations

* HTTP basic auth for a mirror is supported on the Red Hat family only.


## Tags

`repo_collabora_code`

* Deploys the Collabora CODE Repository.
* Triggers: none.


## Optional Role Variables

`repo_collabora_code__basic_auth_login`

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

`repo_collabora_code__mirror_url`

* Set the URL to a custom mirror server providing the repository. Defaults to `lfops__repo_mirror_url` to allow easily setting the same URL for all `repo_*` roles. If `lfops__repo_mirror_url` is not set, the default mirrors of the repo are used.
* Type: String.
* Default: `'{{ lfops__repo_mirror_url | d("") }}'`

Example:
```yaml
# optional
repo_collabora_code__basic_auth_login:
  username: 'my-username'
  password: 'linuxfabrik'
repo_collabora_code__mirror_url: 'https://mirror.example.com'
```


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
