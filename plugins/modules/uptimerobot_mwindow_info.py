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
module: uptimerobot_mwindow_info
short_description: List UptimeRobot maintenance windows
version_added: '6.0.2'
description:
    - Returns every maintenance window on the account, read from the UptimeRobot API v3.
    - Each window comes with the names and values of the options of M(linuxfabrik.lfops.uptimerobot_mwindow), that is C(friendly_name), C(type), C(value) (weekdays as labels such as C(mon-wed-fri), days of the month as numbers), C(start_time) in the time zone of the account, C(duration) in minutes and C(status). C(days) holds the numbers behind C(value), C(monitor_ids) the monitors that reference the window.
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
            - Filter the returned list to the maintenance window whose C(friendly_name) is an exact match for this value. The result is still a list (length 0 or 1) for shape stability.
        type: str
"""


EXAMPLES = r"""
# 1) List every maintenance window on the account.
- name: 'Capture all maintenance windows'
  linuxfabrik.lfops.uptimerobot_mwindow_info:
  register: 'ur_mwindows'

- ansible.builtin.debug:
    msg: '{{ ur_mwindows.mwindows | length }} maintenance windows defined'

# 2) Look up a single window by its friendly_name (auto-synthesised
#    `<type> [<value>] <start_time>-<end_time>` form is fine).
- linuxfabrik.lfops.uptimerobot_mwindow_info:
    friendly_name: 'weekly mon 03:30-05:30'
  register: 'ur_window'

- ansible.builtin.debug:
    msg: 'Window status: {{ ur_window.mwindows[0].status }}'

# 3) Inventory check: list all PAUSED windows (e.g. before kicking off a
#    deployment that needs them re-activated).
- linuxfabrik.lfops.uptimerobot_mwindow_info:
  register: 'ur_all'

- ansible.builtin.debug:
    msg: >-
      Paused windows: {{
        ur_all.mwindows
        | selectattr("status", "equalto", "paused")
        | map(attribute="friendly_name")
        | list
      }}
"""


RETURN = r"""
mwindows:
    description: List of maintenance window dicts. Empty list when nothing matched.
    type: list
    returned: always
    elements: dict
debug:
    description: Diagnostic information about the API call. Stable enough to assert against, not stable enough to be load-bearing.
    type: dict
    returned: always
    sample:
        operation: 'list'
        count: 4
"""


from ansible.module_utils.basic import AnsibleModule
from ansible_collections.linuxfabrik.lfops.plugins.module_utils import uptimerobot as ur


def main():
    argument_spec = dict(
        api_key=dict(type='str', no_log=True),
        api_key_file=dict(type='str', default='~/.uptimerobot'),
        friendly_name=dict(type='str'),
    )

    module = AnsibleModule(argument_spec=argument_spec, supports_check_mode=True)

    api_key = ur.resolve_api_key(
        module, module.params.get('api_key'), module.params.get('api_key_file')
    )
    friendly_name = module.params.get('friendly_name')

    module.log('uptimerobot_mwindow_info: fetching maintenance windows')
    success, mwindows = ur.get_mwindows(module, api_key)
    if not success:
        module.fail_json(msg=f'Could not list maintenance windows: {mwindows}')

    if friendly_name:
        match = ur.find_by_friendly_name(mwindows, friendly_name)
        mwindows = [match] if match else []

    module.exit_json(
        changed=False,
        mwindows=mwindows,
        debug={
            'operation': 'list',
            'count': len(mwindows),
        },
    )


if __name__ == '__main__':
    main()
