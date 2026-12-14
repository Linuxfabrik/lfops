#!/usr/bin/python
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
---
module: uptimerobot_monitor_info
short_description: List UptimeRobot monitors
version_added: '6.0.2'
description:
    - Returns every monitor on the account, read through UptimeRobot API v3. The third-party providers that M(linuxfabrik.lfops.uptimerobot_provider) manages are not included.
    - Each monitor comes with the names and values of the options of M(linuxfabrik.lfops.uptimerobot_monitor), plus C(id) and the current C(status) (C(paused), C(wait), C(up), C(seems_down) or C(down)). The HTTP password is not returned.
    - Read-only; the module always reports C(changed=false) and is safe to run in check mode.
author:
    - Linuxfabrik GmbH, Zurich, Switzerland (info (at) linuxfabrik (dot) ch)
options:
    api_key:
        description: UptimeRobot API key. See C(uptimerobot_monitor) for the resolution order.
        type: str
        no_log: true
    api_key_file:
        description: Path to a file whose first line is the UptimeRobot API key. Tilde-expanded.
        type: str
        default: '~/.uptimerobot'
    friendly_name:
        description:
            - Filter the returned list to the monitor whose C(friendly_name) is an exact match for this value. The result is still a list (length 0 or 1) for shape stability. Applied client-side after I(search) has narrowed the API response.
        type: str
    search:
        description:
            - Case-insensitive substring filter on the friendly name. Combine with I(friendly_name) to narrow further.
        type: str
"""


EXAMPLES = r"""
# 1) Quick ad-hoc list of every monitor on the account. The API key is read
#    from ~/.uptimerobot when not passed.
- name: 'Capture all monitors'
  linuxfabrik.lfops.uptimerobot_monitor_info:
  register: 'ur_monitors'

- ansible.builtin.debug:
    msg: '{{ ur_monitors.monitors | length }} monitors total'

# 2) Filter by friendly_name (exact match). Returns at most one entry.
- name: 'Capture one monitor by friendly_name'
  linuxfabrik.lfops.uptimerobot_monitor_info:
    friendly_name: '001 www.example.com'
  register: 'ur_monitor'

- ansible.builtin.debug:
    msg: 'Status: {{ ur_monitor.monitors[0].status }} ({{ ur_monitor.monitors[0].interval }}s interval)'

# 3) Substring filter, useful for prefixed inventories.
- linuxfabrik.lfops.uptimerobot_monitor_info:
    search: '001 '
  register: 'ur_001'

- ansible.builtin.debug:
    msg: '{{ ur_001.monitors | map(attribute="friendly_name") | list }}'

# 4) Drive a maintenance task: pause every monitor matching a prefix while a
#    deployment is in progress (see uptimerobot_monitor for the pause action).
- linuxfabrik.lfops.uptimerobot_monitor_info:
    search: '001 '
  register: 'ur_to_pause'

- linuxfabrik.lfops.uptimerobot_monitor:
    friendly_name: '{{ item.friendly_name }}'
    status: 'paused'
    state: 'present'
  loop: '{{ ur_to_pause.monitors }}'
  loop_control:
    label: '{{ item.friendly_name }}'

# 5) Reporting — list monitors that are currently down or seem down.
- linuxfabrik.lfops.uptimerobot_monitor_info:
  register: 'ur_all'

- ansible.builtin.debug:
    msg: >-
      Down: {{
        ur_all.monitors
        | selectattr("status", "in", ["down", "seems_down"])
        | map(attribute="friendly_name")
        | list
      }}
"""


RETURN = r"""
monitors:
    description: List of monitor dicts. Empty list when nothing matched.
    type: list
    returned: always
    elements: dict
debug:
    description: Diagnostic information about the API call. Stable enough to assert against, not stable enough to be load-bearing.
    type: dict
    returned: always
    sample:
        operation: 'list'
        count: 17
"""


from ansible.module_utils.basic import AnsibleModule
from ansible_collections.linuxfabrik.lfops.plugins.module_utils import uptimerobot as ur


def main():
    argument_spec = dict(
        api_key=dict(type='str', no_log=True),
        api_key_file=dict(type='str', default='~/.uptimerobot'),
        friendly_name=dict(type='str'),
        search=dict(type='str'),
    )

    module = AnsibleModule(argument_spec=argument_spec, supports_check_mode=True)

    api_key = ur.resolve_api_key(
        module, module.params.get('api_key'), module.params.get('api_key_file')
    )
    search = (module.params.get('search') or '').lower()
    friendly_name = module.params.get('friendly_name')

    module.log(f'uptimerobot_monitor_info: fetching monitors search={search!r}')
    success, monitors = ur.list_monitors(module, api_key)
    if not success:
        module.fail_json(msg=f'Could not list monitors: {monitors}')
    if search:
        monitors = [
            m for m in monitors if search in (m.get('friendly_name') or '').lower()
        ]

    if friendly_name:
        match = ur.find_by_friendly_name(monitors, friendly_name)
        monitors = [match] if match else []

    module.exit_json(
        changed=False,
        monitors=monitors,
        debug={
            'operation': 'list',
            'count': len(monitors),
        },
    )


if __name__ == '__main__':
    main()
