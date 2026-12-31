# Ansible Role linuxfabrik.lfops.python_venv

This role creates and manages various [Python 3 virtual environments (venv)](https://docs.python.org/3/library/venv.html). These are placed below `/opt/python-venv/` on the target system.


*Available since LFOps `1.0.0`.*


## How the Role Behaves

* A venv is rebuilt from scratch when its Python minor release differs from the one of `python_executable`, for example after `python_executable` changed from `python3` (Python 3.6 on RHEL 8) to `python3.11`, or after a distribution upgrade moved `python3` to a new minor release. Packages installed into the venv by hand are lost in the process; the role reinstalls the `packages` of the venv. A patch release update (3.11.9 to 3.11.13) keeps the venv.
* `/etc/pip.conf` applies to every pip on the host, not only to the venvs of this role.


## Dependent Roles

Any [LFOps playbook](https://github.com/Linuxfabrik/lfops/blob/main/playbooks/README.md) that installs this role runs these for you. Optional ones can be disabled via the playbook's skip variables.

* Python 3 must be installed (role: [linuxfabrik.lfops.python](https://github.com/Linuxfabrik/lfops/tree/main/roles/python)).


## Requirements

Manual steps:

* On Rocky 9+, enable the EPEL repository by running the [repo_epel](https://github.com/Linuxfabrik/lfops/blob/main/playbooks/repo_epel.yml) playbook (role: [linuxfabrik.lfops.repo_epel](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_epel)) and the CRB ("Code Ready Builder") repository by running the [repo_baseos](https://github.com/Linuxfabrik/lfops/blob/main/playbooks/repo_baseos.yml) playbook (role: [linuxfabrik.lfops.repo_baseos](https://github.com/Linuxfabrik/lfops/tree/main/roles/repo_baseos)). Both are required to install `python3-virtualenv`. Otherwise you get `No match for argument: python3-virtualenv` or `nothing provides python3-wheel-wheel needed by python3-virtualenv-20.21.1-1.el9.noarch from epel`.


## Tags

`python_venv`

* Creates and manages the virtual environments.
* Triggers: none.


## Optional Role Variables

`python_venv__pip_cert`

* Path to PEM-encoded CA certificate bundle. Set this to use the system CA store instead of pip's built-in certficates. See 'SSL Certificate Verification' in pip documentation for more information.
* Type: String.
* Default: unset

`python_venv__pip_conf_global_index_url`

* URL of the package index pip uses instead of PyPI, for example a caching mirror, written to `/etc/pip.conf`. Without a login, see `python_venv__pip_index_login`.
* Type: String.
* Default: `''`

`python_venv__pip_conf_global_retries`

* Number of times pip retries a failed network operation, written to `/etc/pip.conf`. Raise this on hosts with a flaky connection to the package index.
* Type: Number.
* Default: `0`

`python_venv__pip_index_login`

* Login for `python_venv__pip_conf_global_index_url`. It is part of the URL in `/etc/pip.conf`, which is then readable for `root` only: pip run by any other user ignores the file and uses PyPI.
* Type: Dictionary. Keys `username` and `password`.
* Default: `{}`

`python_venv__venvs__host_var` / `python_venv__venvs__group_var`

* Dictionary containing definitions for the virtual environments.
* Subkeys:

    * `exposed_binaries`:

        * Optional. List of binaries which should be linked to `/usr/local/bin` for easier access on the command line. The binaries are expected to exist below `/opt/python-venv/name/bin/`.
        * Type: List.

    * `name`:

        * Mandatory. The name of the virtual environment. Will be used for the folder name below `/opt/python-venv`.
        * Type: String.

    * `package_requirements`:

        * Optional. These packages will be installed before installing the pip `packages` using the default package manager (e.g. `dnf`).
        * Type: List.

    * `packages`:

        * Mandatory. These packages will be installed in the virtual environment using `pip`.
        * Type: List.

    * `pip_constraints`:

        * Optional. List of pip [constraints](https://pip.pypa.io/en/stable/user_guide/#constraints-files) applied when installing `packages`. They are written to `/opt/python-venv/name/constraints.txt` and passed to `pip` via `--constraint`. Use this to pin transitive dependencies (for example to force a version that drops a deprecated, compiler-requiring sub-dependency) without listing them as direct `packages`.
        * Type: List.

    * `system_site_packages`:

        * Optional. Allows the virtual environment to access the system site-packages dir.
        * Type: Bool.
        * Default: `true`

    * `python_executable`:

        * Optional. The Python executable to use for the virtual environment.
        * Type: String.
        * Default: `'python3'`

    * `state`:

        * Optional. State of venv. Either `absent` or `present`.
        * Type: String.
        * Default: `'present'`

* For the usage in `host_vars` / `group_vars` (can only be used in one group at a time).
* Type: List of dictionaries.
* Default: `[]`

Example:

```yaml
# optional
python_venv__pip_cert: '/etc/pki/tls/certs/ca-bundle.crt' # system CA bundle on RHEL 8
python_venv__pip_conf_global_index_url: 'https://mirror.example.com/pypi/cache/simple/'
python_venv__pip_conf_global_retries: 3
python_venv__pip_index_login:
  username: 'customer-a'
  password: 'linuxfabrik'
python_venv__venvs__host_var:
  - name: 'clamav-fangfrisch'
    packages:
      - 'fangfrisch'
    exposed_binaries:
      - 'fangfrisch'
    package_requirements:
      - 'python39'
      - 'python39-devel'
    python_executable: 'python3.9'
  - name: 'duplicity'
    packages:
      - 'duplicity'
    package_requirements:
      - 'python3.11'
    pip_constraints:
      - 'oslo.config>=9'
      - 'oslo.i18n>=5'
      - 'oslo.serialization>=5'
      - 'oslo.utils>=7'
    python_executable: 'python3.11'
    exposed_binaries:
      - 'duplicity'
python_venv__venvs__group_var: []
```


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
