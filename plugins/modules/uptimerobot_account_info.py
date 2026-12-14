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
module: uptimerobot_account_info
short_description: Read UptimeRobot account details
version_added: '6.0.2'
description:
    - Returns the account the API key belongs to, read through UptimeRobot API v3 (C(GET /user/me)), with its keys in snake case. These are the e-mail address, the name, the number of monitors and third-party providers in use together with their limits, the SMS credits and the subscription.
    - UptimeRobot counts monitors and third-party providers apart, each with a limit of its own. For the number of monitors that are up, down or paused, use M(linuxfabrik.lfops.uptimerobot_monitor_info).
    - Read-only; the module always reports C(changed=false) and is safe to run in check mode.
author:
    - Linuxfabrik GmbH, Zurich, Switzerland (info (at) linuxfabrik (dot) ch)
options:
    api_key:
        description:
            - UptimeRobot API key. When unset, the module reads I(api_key_file) (default C(~/.uptimerobot)) and finally falls back to the C(UPTIMEROBOT_API_KEY) environment variable.
        type: str
        no_log: true
    api_key_file:
        description: Path to a file whose first line is the UptimeRobot API key. Tilde-expanded.
        type: str
        default: '~/.uptimerobot'
"""


EXAMPLES = r"""
# 1) Read account quota and current usage. The API key comes from
#    ~/.uptimerobot when no parameter is given.
- name: 'Capture UptimeRobot account info'
  linuxfabrik.lfops.uptimerobot_account_info:
  register: 'ur_account'

- ansible.builtin.debug:
    msg: >-
      {{ ur_account.account.monitors_count }}/{{ ur_account.account.monitor_limit }}
      monitors used; subscription expires
      {{ ur_account.account.active_subscription.expiration_date }}

# 2) Same call but with an explicit key file (any reachable path is fine).
- linuxfabrik.lfops.uptimerobot_account_info:
    api_key_file: '/etc/ansible/secrets/uptimerobot.key'
  register: 'ur_account'

# 3) Fail the play early if the account is over 90% of its monitor quota.
- linuxfabrik.lfops.uptimerobot_account_info:
  register: 'ur_account'

- ansible.builtin.assert:
    that: 'ur_account.account.monitors_count / ur_account.account.monitor_limit < 0.9'
    fail_msg: 'UptimeRobot quota is nearly exhausted; bump the plan or delete stale monitors.'
"""


RETURN = r"""
account:
    description: Account details as returned by C(GET /user/me), keys in snake case.
    type: dict
    returned: always
    sample:
        active_subscription:
            expiration_date: '2027-01-12T15:57:06Z'
            monitor_limit: 50
            plan: 'Solo'
            status: 'active'
        dependency_monitor_limit: 10
        dependency_monitors_count: 2
        email: 'user@example.com'
        full_name: 'Example User'
        monitor_limit: 50
        monitors_count: 10
        sms_credits: 0
debug:
    description: Diagnostic information about the API call. Stable enough to assert against, not stable enough to be load-bearing.
    type: dict
    returned: always
    sample:
        operation: 'read'
        fields: ['active_subscription', 'dependency_monitor_limit', 'dependency_monitors_count', 'email', 'full_name', 'monitor_limit', 'monitors_count', 'sms_credits']
"""


from ansible.module_utils.basic import AnsibleModule
from ansible_collections.linuxfabrik.lfops.plugins.module_utils import uptimerobot as ur


def main():
    argument_spec = dict(
        api_key=dict(type='str', no_log=True),
        api_key_file=dict(type='str', default='~/.uptimerobot'),
    )

    module = AnsibleModule(
        argument_spec=argument_spec,
        supports_check_mode=True,
    )

    api_key = ur.resolve_api_key(
        module, module.params.get('api_key'), module.params.get('api_key_file')
    )
    module.log('uptimerobot_account_info: fetching account details')
    success, account = ur.get_account_details(module, api_key)
    if not success:
        module.fail_json(msg=f'Could not fetch UptimeRobot account details: {account}')
    module.log(
        f'uptimerobot_account_info: monitors={account.get("monitors_count")} '
        f'of {account.get("monitor_limit")}'
    )
    module.exit_json(
        changed=False,
        account=account,
        debug={
            'operation': 'read',
            'fields': sorted(account.keys()),
        },
    )


if __name__ == '__main__':
    main()
