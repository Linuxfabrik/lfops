# Ansible Role linuxfabrik.lfops.blocky

This role installs and configures blocky, a DNS proxy and ad-blocker for the local network written in Go.

This Ansible role does not provide a way to template the blocky configuration file -- it is simply far too dynamic. The sample configuration it deploys when `blocky__config_yml` is unset serves the Prometheus metrics on `http://127.0.0.1:4000/metrics`, which the [blocky-stats](https://linuxfabrik.github.io/monitoring-plugins/check-plugins/blocky-stats/) check reads. Keep `ports.http` and `prometheus.enable: true` in your own configuration to monitor blocky. The HTTP port also serves the REST API, which has no authentication and can disable blocking, so bind it to `127.0.0.1` unless clients need it. Also it does not currently support multiple blocky instances synchronizing their caches and locking state via redis. If you have multiple instances, just deploy the same config.yml to a group of blocky instances, and you will be fine.


On Ubuntu, `systemd-resolved` listens on `127.0.0.53:53`, so blocky cannot bind port 53 on all addresses, as the sample configuration does, and stops a few seconds after its start. Either bind blocky to the address of the host (`ports.dns: '192.0.2.10:53'` in `blocky__config_yml`), or switch the stub listener off (`DNSStubListener=no` in `/etc/systemd/resolved.conf`).

*Available since LFOps `3.0.0`.*


## Tags

`blocky`

* Downloads blocky from GitHub to the Ansible control node, copies it to the remote host, configures Systemd, applies a default configuration, and overrides it with a custom configuration (if available).
* Triggers: blocky.service restart.

`blocky:configure`

* Copies and applies a custom blocky configuration file.
* Triggers: blocky.service restart.

`blocky:state`

* Enable/disable the default blocky service.
* Triggers: none.


## Optional Role Variables

`blocky__config_yml`

* The config YAML for blocky to deploy.
* Type: String.
* Default: unset

`blocky__service_enabled`

* Enables or disables the service, analogous to `systemctl enable/disable`.
* Type: Bool.
* Default: `true`

`blocky__service_state`

* Changes the state of the blocky service, analogous to `systemctl start/stop/restart/reload`.
* Type: String. One of `reloaded`, `restarted`, `started`, `stopped`.
* Default: `'started'` if `blocky__service_enabled` is `true`, else `'stopped'`

`blocky__version`

* The version of blocky to install. Possible options: `'latest'`, or any from https://github.com/0xERR0R/blocky/releases.
* Type: String.
* Default: `'latest'`

Example:
```yaml
# optional
blocky__config_yml: '{{ lookup("ansible.builtin.file",
    "{{ inventory_dir }}/group_vars/blocky/files/etc/blocky/config.yml")
  }}'  # example of how to deploy the config as a file
blocky__service_enabled: true
blocky__service_state: 'started'
blocky__version: 'latest'
```


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
