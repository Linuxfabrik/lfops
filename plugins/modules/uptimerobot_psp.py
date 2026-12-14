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
module: uptimerobot_psp
short_description: Create, update or delete an UptimeRobot Public Status Page
version_added: '6.0.2'
description:
    - Manages a single UptimeRobot Public Status Page (PSP) end-to-end (create, update, pause/resume, delete) through API v3.
    - Identification is by I(friendly_name); the value must be unique on the account. Re-running a task with the same I(friendly_name) updates the existing PSP in place and reports C(changed=false) when nothing differs.
    - Only the options that are given are compared and changed. I(monitors) replaces the monitors of the page; their order does not matter. A page created without I(monitors) and I(all_monitors) shows no monitor.
    - UptimeRobot returns neither the password nor the sort order of a page. A non-empty I(password) is therefore sent on every run and reports C(changed=true); leave it out to keep the password a page has. I(sort) is applied when the page is created and whenever another option changes it.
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
        description: Display name of the status page. Used as the idempotency key, so it must be unique on the account.
        type: str
        required: true
    state:
        description: C(present) creates the PSP when missing, or updates it in place when present. C(absent) deletes it; when the PSP does not exist, the module exits with C(changed=false).
        type: str
        choices: ['absent', 'present']
        default: 'present'
    monitors:
        description:
            - Monitors to display on the status page. Each item references an existing monitor, either by its friendly name as a string, or as a dict with the keys below.
            - Dict key C(friendly_name) is the friendly name of an existing monitor, required if C(id) is not given. An unknown name fails the play.
            - Dict key C(id) is the numeric ID of an existing monitor and takes precedence over C(friendly_name).
            - An empty list removes all monitors from the page. Mutually exclusive with I(all_monitors).
        type: list
        elements: raw
    all_monitors:
        description: When C(true), the page shows every monitor of the account, including those created later. Mutually exclusive with I(monitors).
        type: bool
    custom_domain:
        description: Custom domain to host the status page under (e.g. C(status.example.com)). An empty string removes it.
        type: str
        aliases: ['custom_url']
    password:
        description: Password to protect the status page. An empty string removes the protection. See the notes on idempotency above.
        type: str
        no_log: true
    sort:
        description: Sort order of the monitors on the page. See the notes on idempotency above.
        type: str
        choices: ['a-z', 'down-up-paused', 'up-down-paused', 'z-a']
    hide_url_links:
        description: When C(true), the page does not show the "Powered by UptimeRobot" link.
        type: bool
    status:
        description: C(active) publishes the page, C(paused) takes it offline. A page created with C(paused) is paused right after its creation.
        type: str
        choices: ['active', 'paused']
"""

EXAMPLES = r"""
# 1) Create-or-update a public status page. Monitors are referenced by their
#    friendly_name; the module resolves them to numeric IDs at runtime.
- name: 'Public status page for example.com'
  linuxfabrik.lfops.uptimerobot_psp:
    friendly_name: 'Status - example.com'
    custom_domain: 'status.example.com'
    monitors:
      - '001 www.example.com/index.php/login'
      - friendly_name: '001 office.example.com/hosting/discovery'
    sort: 'a-z'
    status: 'active'
    state: 'present'

# 2) Password-protected page that shows every monitor of the account.
- linuxfabrik.lfops.uptimerobot_psp:
    friendly_name: 'Internal status'
    all_monitors: true
    password: '{{ vault_psp_password }}'
    sort: 'down-up-paused'
    state: 'present'

# 3) Pause a status page without changing its content.
- linuxfabrik.lfops.uptimerobot_psp:
    friendly_name: 'Status - example.com'
    status: 'paused'
    state: 'present'

# 4) Delete a stale status page.
- linuxfabrik.lfops.uptimerobot_psp:
    friendly_name: 'old-status-page'
    state: 'absent'
"""

RETURN = r"""
psp:
    description:
        - The status page after the run, with the names and values of the module options plus C(id), C(password_set) and C(standard_url). C(monitors) is the sorted list of monitor IDs, C([0]) for a page that shows all monitors. On delete, the last known state of the PSP.
        - Empty dict when there was nothing to delete.
        - In check mode, a preview of what the run would have written.
    type: dict
    returned: always
debug:
    description: Diagnostic information about the operation (one of C(create), C(update), C(delete), C(noop), each optionally suffixed with C( (check_mode))). Stable enough to assert against, not stable enough to be load-bearing.
    type: dict
    returned: always
    sample:
        operation: 'update'
        friendly_name: 'Status - example.com'
        psp_id: 4321
        diff_fields: ['monitors']
"""

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.linuxfabrik.lfops.plugins.module_utils import uptimerobot as ur

# module option -> field of POST /psps and PATCH /psps/{id}
_FIELDS = {
    'custom_domain': 'customDomain',
    'friendly_name': 'friendlyName',
    'hide_url_links': 'hideUrlLinks',
    'monitors': 'monitorIds',
    # the name of the API field, not a password
    'password': 'password',  # nosec B105
    'sort': 'sort',
    'status': 'status',
}


def _resolve_monitor_ids(module, api_key, items):
    """Return the sorted IDs of the monitors given by name, dict or ID."""
    normalized = []
    for item in items:
        if isinstance(item, str):
            item = {'friendly_name': item}
        if not isinstance(item, dict) or not (
            item.get('friendly_name') or item.get('id')
        ):
            module.fail_json(
                msg='Each item of `monitors` must be a friendly name, or a dict '
                f'with `friendly_name` or `id`. Got: {item!r}'
            )
        normalized.append(item)
    by_name = {}
    if any(not item.get('id') for item in normalized):
        success, monitors = ur.list_monitors(module, api_key)
        if not success:
            module.fail_json(msg=f'Could not list monitors: {monitors}')
        by_name = {m.get('friendly_name'): m for m in monitors}
    ids = set()
    for item in normalized:
        monitor_id = item.get('id')
        if not monitor_id:
            name = item['friendly_name']
            if name not in by_name:
                module.fail_json(msg=f'Monitor {name!r} not found on UptimeRobot')
            monitor_id = by_name[name]['id']
        ids.add(int(monitor_id))
    return sorted(ids)


def _desired(module, api_key):
    """The options the caller has set, ready to be compared."""
    desired = {}
    for option in ('custom_domain', 'hide_url_links', 'password', 'sort', 'status'):
        value = module.params.get(option)
        if value is not None:
            desired[option] = value
    if module.params.get('all_monitors'):
        desired['monitors'] = list(ur.PSP_ALL_MONITORS)
    elif module.params.get('monitors') is not None:
        desired['monitors'] = _resolve_monitor_ids(
            module, api_key, module.params['monitors']
        )
    return desired


def _wire(option, value):
    if option == 'sort':
        return ur.PSP_SORT_V3[value]
    if option == 'status':
        return ur.PSP_STATUS_V3[value]
    return value


def _body(fields):
    return {_FIELDS[option]: _wire(option, value) for option, value in fields.items()}


def _masked(fields):
    return {
        option: '<masked>' if option == 'password' else value
        for option, value in fields.items()
    }


def main():
    argument_spec = dict(
        api_key=dict(type='str', no_log=True),
        api_key_file=dict(type='str', default='~/.uptimerobot'),
        friendly_name=dict(type='str', required=True),
        state=dict(type='str', choices=['absent', 'present'], default='present'),
        monitors=dict(type='list', elements='raw'),
        all_monitors=dict(type='bool'),
        custom_domain=dict(type='str', aliases=['custom_url']),
        password=dict(type='str', no_log=True),
        sort=dict(
            type='str', choices=['a-z', 'down-up-paused', 'up-down-paused', 'z-a']
        ),
        hide_url_links=dict(type='bool'),
        status=dict(type='str', choices=['active', 'paused']),
    )
    module = AnsibleModule(argument_spec=argument_spec, supports_check_mode=True)
    if module.params.get('all_monitors') and module.params.get('monitors'):
        module.fail_json(msg='`all_monitors` and `monitors` are mutually exclusive.')
    api_key = ur.resolve_api_key(
        module, module.params.get('api_key'), module.params.get('api_key_file')
    )
    friendly_name = module.params['friendly_name']
    state = module.params['state']

    success, psps = ur.get_psps(module, api_key)
    if not success:
        module.fail_json(msg=f'Could not list PSPs: {psps}')
    current = ur.find_by_friendly_name(psps, friendly_name)
    module.log(
        f'uptimerobot_psp: friendly_name={friendly_name!r} existing={bool(current)} '
        f'(out of {len(psps)} PSPs on the account)'
    )
    debug = {'friendly_name': friendly_name}
    if current:
        debug['psp_id'] = current['id']

    if state == 'absent':
        if current is None:
            debug.update(operation='noop', reason='PSP not present')
            module.exit_json(changed=False, psp={}, debug=debug)
        delete_diff = {
            'before': {
                key: current.get(key)
                for key in ('custom_domain', 'friendly_name', 'id')
            },
            'after': {},
        }
        if module.check_mode:
            debug['operation'] = 'delete (check_mode)'
            module.exit_json(changed=True, psp=current, diff=delete_diff, debug=debug)
        success, result = ur.delete_psp(module, api_key, current['id'])
        if not success:
            module.fail_json(msg=f'Could not delete PSP {friendly_name!r}: {result}')
        debug['operation'] = 'delete'
        module.exit_json(changed=True, psp=current, diff=delete_diff, debug=debug)

    desired = _desired(module, api_key)

    if current is None:
        fields = {'friendly_name': friendly_name}
        fields.update(desired)
        # a new page has neither, so there is nothing to remove
        for option in ('custom_domain', 'password'):
            if fields.get(option) == '':
                del fields[option]
        # the API ignores `status` on create
        status = fields.pop('status', None)
        create_diff = {'before': {}, 'after': _masked(dict(fields, **desired))}
        if module.check_mode:
            debug['operation'] = 'create (check_mode)'
            module.exit_json(
                changed=True,
                psp=_masked(dict(fields, **desired)),
                diff=create_diff,
                debug=debug,
            )
        success, result = ur.create_psp(module, api_key, _body(fields))
        if not success:
            module.fail_json(msg=f'Could not create PSP {friendly_name!r}: {result}')
        if status and result.get('status') != status:
            success, result = ur.update_psp(
                module, api_key, result['id'], _body({'status': status})
            )
            if not success:
                module.fail_json(
                    msg=f'PSP {friendly_name!r} was created, but its status could '
                    f'not be set: {result}'
                )
        debug.update(operation='create', psp_id=result.get('id'))
        module.exit_json(changed=True, psp=result, diff=create_diff, debug=debug)

    changes = {}
    for option, value in desired.items():
        if option == 'password':
            # only whether a password is set can be compared
            if value != '' or current.get('password_set'):
                changes[option] = value
        elif option != 'sort' and current.get(option) != value:
            changes[option] = value
    if not changes:
        debug.update(operation='noop', reason='no diff')
        module.exit_json(changed=False, psp=current, debug=debug)

    debug['diff_fields'] = sorted(changes)
    update_diff = {
        'before': {
            option: current.get(option) for option in changes if option != 'password'
        },
        'after': _masked(changes),
    }
    if module.check_mode:
        preview = dict(current)
        preview.update(_masked(changes))
        debug['operation'] = 'update (check_mode)'
        module.exit_json(changed=True, psp=preview, diff=update_diff, debug=debug)
    fields = dict(changes)
    if 'sort' in desired:
        # not reported by the API, so it rides along with every update
        fields['sort'] = desired['sort']
    success, result = ur.update_psp(module, api_key, current['id'], _body(fields))
    if not success:
        module.fail_json(msg=f'Could not edit PSP {friendly_name!r}: {result}')
    debug['operation'] = 'update'
    module.exit_json(changed=True, psp=result, diff=update_diff, debug=debug)


if __name__ == '__main__':
    main()
