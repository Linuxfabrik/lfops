# Ansible Role linuxfabrik.lfops.repo_icinga

This role deploys the [Icinga Package Repository](https://packages.icinga.com/).


*Available since LFOps `2.0.0`.*


## How the Role Behaves

* On openSUSE and SLES, the role declares the package vendors `Icinga.com` and `Icinga GmbH` as equivalent in `/etc/zypp/vendors.d/icinga.conf`. Icinga renamed the vendor of its packages, and zypper otherwise skips updates from one to the other. The vendor check stays in place for all other packages.


## Requirements

* For RHEL (and compatible) hosts an [Icinga Repo Subscription](https://www.linuxfabrik.ch/en/products/icinga-subscriptions) is required: set `repo_icinga__basic_auth_login`, or `repo_icinga__mirror_url` for a mirror that provides the repositories at `<mirror URL>/el/<major version>/<architecture>/icinga-stable-release/` and `.../icinga-snapshot-builds/`. Without either, the role aborts on these hosts. Fedora hosts use the public repository.


## Tags

`repo_icinga`

* Deploys the Icinga Package Repository.
* On openSUSE and SLES, deploys `/etc/zypp/vendors.d/icinga.conf`.
* Triggers: none.


## Optional Role Variables

`repo_icinga__basic_auth_login`

* Use HTTP basic auth to login to the repository. Use this if you have an [Icinga Subscription](https://icinga.com/subscription/). Defaults to `lfops__repo_basic_auth_login`, making it easy to set this for all `repo_*` roles.
* Type: Dictionary.
* Default: `'{{ lfops__repo_basic_auth_login | d("") }}'`
* Subkeys:

    * `password`:

        * Mandatory. Password.
        * Type: String.

    * `username`:

        * Mandatory. Username.
        * Type: String.

`repo_icinga__mirror_url`

* Set the URL to a custom mirror server providing the repository. Defaults to `lfops__repo_mirror_url` to allow easily setting the same URL for all `repo_*` roles. If `lfops__repo_mirror_url` is not set, the default mirrors of the repo are used.
* Type: String.
* Default: `'{{ lfops__repo_mirror_url | d("") }}'`

`repo_icinga__use_subscription_url`

* Only relevant for OpenSUSE & SLES. Set this to `true` if you are using an [Icinga Subscription](https://icinga.com/subscription/). Changes the repository URLs to point to `/subscription/sles`. Also works in conjunction with `repo_icinga__mirror_url`.
* Type: Bool.
* Default: `false`

Example:
```yaml
# optional
repo_icinga__basic_auth_login:
  username: 'my-username'
  password: 'linuxfabrik'
repo_icinga__mirror_url: 'https://mirror.example.com'
repo_icinga__use_subscription_url: true
```


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
