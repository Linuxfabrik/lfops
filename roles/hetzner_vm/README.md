# Ansible Role linuxfabrik.lfops.hetzner_vm

This role creates and manages servers (virtual machines) and volumes at the [Hetzner console](https://console.hetzner.cloud)

* Installs the VM with the provided t-shirt-size / flavor / server-type (or removes it)
* Rescales the VM (for this the VM must be stopped before changing type)
* Turns Hetzner backups on/off
* Selects the image to install
* Selects the location
* Deploys the SSH keys from the Hetzner portal
* Hands user data, such as a cloud-init configuration, to a server on creation
* Upgrades disks
* Manages additional volumes (just attaches/removes them to/from the VM, but does not mount/unmount them in any way)
* Manages networks, subnets and routes
* Manages primary IPs that outlive the VM
* Manages firewall rules

This role does not configure the VM's network interfaces.


*Available since LFOps `2.0.0`.*


## How the Role Behaves

Without `hetzner_vm__primary_ipv4` / `hetzner_vm__primary_ipv6`, Hetzner creates the public addresses together with the server and deletes them with it, so a server that is removed and created again comes back with other addresses. With these variables, the role creates each address as a primary IP of its own, in `hetzner_vm__location` and without "Auto Delete", and assigns it to the server. `hetzner_vm__state: 'absent'` removes the server only, and the next server with the same variables gets the same address.

On an existing server, setting these variables replaces its current address by the named one. Hetzner only changes the primary IP of a stopped server, so run the role with `hetzner_vm__state: 'stopped'` or `hetzner_vm__force: true`. The former address stays in the project if "Auto Delete" is off, otherwise Hetzner deletes it once the server is gone. To keep the current address of a server instead, rename its primary IP in Hetzner (your project > Primary IPs, or `hcloud primary-ip update --name`) to the name given in the variable before the run; the role then only switches off "Auto Delete".


## Known Limitations

The role must be run with Ansible's `linear` strategy (the default) as soon as `hetzner_vm__primary_ipv4` or `hetzner_vm__primary_ipv6` is set. With Mitogen's `mitogen_linear`, the `hetzner.hcloud.primary_ip` module fails with `ImportError: attempted relative import with no known parent package`. The bundled `playbooks/hetzner_vm.yml` sets `strategy: 'linear'` explicitly.

The `hetzner.hcloud` collection declares ansible-core 2.19 or newer as a requirement. With an older ansible-core, Ansible prints the warning `Collection hetzner.hcloud does not support Ansible version ...` on every run; the modules this role uses work regardless.

It is currently not possible to start a server with only an internal network *and* a fixed IP (see https://github.com/ansible-collections/hetzner.hcloud/issues/172). As a workaround, the server can be created with `hetzner_vm__state: 'stopped'` and then started:
```bash
ansible-playbook --inventory=inventory linuxfabrik.lfops.hetzner_vm --extra-vars="hetzner_vm__state='stopped'"
ansible-playbook --inventory=inventory linuxfabrik.lfops.hetzner_vm --extra-vars="hetzner_vm__state='started'"
```


## Requirements

Manual steps:

* Install the Python libraries `python-dateutil` and `requests` on the Ansible control node (use `pip install --user --upgrade python-dateutil requests`). The `hetzner.hcloud` collection ships its own copy of the `hcloud` library.
* Import your public SSH-key into Hetzner (your project > Security > SSH Keys).
* Optional: for `hetzner_vm__primary_ipv4` / `hetzner_vm__primary_ipv6`, use `hetzner.hcloud` 6.4.0 or newer.
* Optional: install the [hcloud command line tool](https://github.com/hetznercloud/cli/releases).


## Tags

`hetzner_vm`

* Creates and manages the server.
* Triggers: none.

`hetzner_vm:firewalls`

* Manages the provider firewalls of the host.
* Triggers: none.


## Mandatory Role Variables

`hetzner_vm__api_token`

* Set the Hetzner API token. API tokens can be managed in your project > Security > API Tokens. The API token requires read and write permissions.
* Type: String.

`hetzner_vm__enable_public_ipv4`

* Choose if the VM should have a public IPv4 address.
* Type: Bool.
* Default: `false`

`hetzner_vm__enable_public_ipv6`

* Choose if the VM should have a public IPv6 address.
* Type: Bool.
* Default: `false`

`hetzner_vm__image`

* The Hetzner image to use for the server. Accepts either an image name (for example `rocky-9`; see `hcloud image list`) or a numeric image ID.
* Snapshots have no name, so a server based on your own snapshot is created by giving its ID. Find it in your project > Snapshots, or with `hcloud image list --type snapshot`.
* Type: String.

`hetzner_vm__location`

* The Hetzner location the instance should run in. The possible options can be obtained using `hcloud location list`.
* Type: String.

`hetzner_vm__networks`

* A list of dictionaries defining which networks should be attached to this instance. It also allows the creation of new internal networks, or setting a fixed IP for the instance.
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `name`:

        * Mandatory. The name of an existing network, or the network which should be created.
        * Type: String.

    * `cidr`:

        * Optional. If this is given, a new network with this cidr is created.
        * Type: String.

    * `fixed_ip`:

        * Optional. The fixed IP of this instance. This can be used for attach to an existing network, or when creating a new one.
        * Type: String.

    * `state`:

        * Optional. State of the network attachment.
        * Type: String.
        * Default: `'present'`

    * `routes`:

        * Optional. Routes for this network, with `destination` and `gateway` subkeys.
        * Type: List.
        * Default: `[]`

`hetzner_vm__server_type`

* The Hetzner server type. This defines the number of CPU cores, the CPU type, the disk space and the memory size. The possible options can be obtained using `hcloud server-type list`. Note that you cannot upgrade a running instance (otherwise you'll get `server must be stopped before changing type`). Either stop the instance using `hetzner_vm__state: 'stopped'` or set `hetzner_vm__force: true`. Also have a look at `hetzner_vm__upgrade_disk`.
* Type: String.

You also need ONE of these:

Example:
```yaml
# mandatory
hetzner_vm__api_token: 'V5bg8DsrWxgbydkiS6RrE2Jcbcw1eWEZxh26Oms2t6ZhTWfg25r60ua9upCZgt79ui'
hetzner_vm__image: 'rocky-8'
# or a snapshot of your own, by ID:
# hetzner_vm__image: '123456789'
hetzner_vm__location: 'nbg1'
hetzner_vm__server_type: 'cx11'

# one of these
hetzner_vm__enable_public_ipv4: false
hetzner_vm__enable_public_ipv6: false
hetzner_vm__networks:
  - name: 'net-test01'
    cidr: '10.126.219.0/24'
    fixed_ip: '10.126.219.12'
    state: 'present'
    routes:
      - destination: '0.0.0.0/0'
        gateway: '10.126.219.2'
```


## Optional Role Variables

`hetzner_vm__backups`

* Choose if Hetzner itself should make backups of the volumes. Note that backups cost an additional 20% of the server price. Volumes are not included in backups.
* Type: Bool.
* Default: `false`

`hetzner_vm__firewall_rules`

* List of firewall rules that should be applied to the server.
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `direction`:

        * Mandatory. Either `in` or `out`.
        * Type: String.

    * `port`:

        * Mandatory. Single port or range, in the form of `1024-5000`.
        * Type: Number or String.

    * `protocol`:

        * Mandatory. Either `tcp`, `udp`, `icmp`.
        * Type: String.

    * `source_ips`:

        * Mandatory. List of allowed CIDR source addresses.
        * Type: List.

`hetzner_vm__force`

* Force the update of the server. This may power off the server. The rescaling process will usually take just a few minutes. Also have a look at `hetzner_vm__upgrade_disk`.
* Type: Bool.
* Default: `false`

`hetzner_vm__name`

* The name of the server. By default, it uses the Ansible inventory name.
* Type: String.
* Default: `'{{ inventory_hostname }}'`

`hetzner_vm__primary_ipv4`

* Name of the primary IPv4 address of the server. The role creates it if it does not exist, and never deletes it (see "How the Role Behaves"). Needs `hetzner_vm__enable_public_ipv4: true`.
* Type: String.
* Default: `''`

`hetzner_vm__primary_ipv6`

* Name of the primary IPv6 address of the server. The role creates it if it does not exist, and never deletes it (see "How the Role Behaves"). Needs `hetzner_vm__enable_public_ipv6: true`.
* Type: String.
* Default: `''`

`hetzner_vm__ssh_keys`

* List of SSH-key names that should be placed on the server. The names have to match the SSH-keys deposited in Hetzner.
* Type: List.
* Default: `[]`

`hetzner_vm__state`

* The state of the server. Possible options: `absent`, `present`, `rebuild`, `restarted`, `started`, `stopped`.
* Type: String.
* Default: `'started'`

`hetzner_vm__upgrade_disk`

* Resize the disk when resizing the server. This will prevent downgrades to a `hetzner_vm__server_type` with a smaller disk later on, as the disk cannot be shrunk.
* Type: Bool.
* Default: `false`

`hetzner_vm__user_data`

* User data for the server, typically a cloud-init configuration starting with `#cloud-config`. Use it to have the server come up with an unprivileged user with sudo, so that the first Ansible run does not have to log in as root, which the [sshd](https://github.com/Linuxfabrik/lfops/tree/main/roles/sshd) role refuses by default. Only applied when the server is created or rebuilt; a later change has no effect on an existing server.
* Type: String.
* Default: `''`

`hetzner_vm__volumes`

* Dictionary of volumes that should be managed and attached to this server.
* Type: List of dictionaries.
* Default: `[]`
* Subkeys:

    * `name`:

        * Mandatory. The name of the volume.
        * Type: String.

    * `size`:

        * Mandatory. The size in GBs. Has to be higher than 10. Note that shrinking of volumes is not supported.
        * Type: Number.

    * `format`:

        * Optional. The format of the volume. Possible options: `xfs`, `ext4`.
        * Type: String.
        * Default: `'xfs'`

    * `state`:

        * Optional. The state of the volume. Possible options: `present`, `absent`.
        * Type: String.
        * Default: `'present'`

Example:
```yaml
# optional
hetzner_vm__backups: false
hetzner_vm__firewall_rules:
  - direction: 'in'
    port: 22
    protocol: 'tcp'
    source_ips:
      - 0.0.0.0/0
      - ::/0
hetzner_vm__force: false
hetzner_vm__name: '{{ inventory_hostname }}'
hetzner_vm__primary_ipv4: '{{ inventory_hostname }}-ipv4'
hetzner_vm__primary_ipv6: '{{ inventory_hostname }}-ipv6'
hetzner_vm__ssh_keys:
  - 'alice'
  - 'bob'
hetzner_vm__state: 'started'
hetzner_vm__upgrade_disk: false
hetzner_vm__user_data: |
  #cloud-config
  users:
    - name: 'linuxfabrik'
      ssh_authorized_keys:
        - 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI... alice@example.com'
      sudo: 'ALL=(ALL) NOPASSWD:ALL'
hetzner_vm__volumes:
  - name: '{{ inventory_hostname }}-data'
    size: '100'
```


## Troubleshooting

**Resizing the disk while rescaling**

* When a small VM is later rescaled to a larger one, the disk size stays the same. This is intentional: Hetzner disks cannot be shrunk, so growing the disk would block any later scale-down. To resize the disk anyway, scale the VM back down, set `hetzner_vm__upgrade_disk` to `true`, and then scale it back up.


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
