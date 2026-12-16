# Ansible Role linuxfabrik.lfops.timezone

This role sets the system timezone (the `/etc/localtime` symlink, which `date`, system logs, cron jobs and journald all use). On Windows, it sets the Windows timezone.


*Available since LFOps `2.0.0`.*


## Tags

`timezone`

* Sets the timezone.
* Triggers: none.


## Optional Role Variables

`timezone__timezone`

* Set timezone. Have a look at the [Wikipedia List](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones) for the options.
* Type: String.
* Default: `'Europe/Zurich'`

`timezone__windows_timezone`

* Windows only. The Windows name of the timezone, as listed by `tzutil /l`. Only needed if the role does not know the Windows name of `timezone__timezone`, in which case it aborts.
* Type: String.
* Default: the Windows name of `timezone__timezone`, e.g. `'W. Europe Standard Time'` for `'Europe/Zurich'`

Example:
```yaml
# optional
timezone__timezone: 'Europe/Zurich'
timezone__windows_timezone: 'W. Europe Standard Time'
```


## License

[The Unlicense](https://unlicense.org/)


## Author Information

[Linuxfabrik GmbH, Zurich](https://www.linuxfabrik.ch)
