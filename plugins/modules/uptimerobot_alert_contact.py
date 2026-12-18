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
module: uptimerobot_alert_contact
short_description: Create, update or delete an UptimeRobot alert contact
version_added: '6.0.2'
description:
    - Manages a single alert contact on UptimeRobot through API v3. E-mail contacts and webhooks can be created and changed, every other contact of the user the API key belongs to (SMS, voice, mobile app, Slack, ...) can be deleted.
    - Identification is by I(id) or, without it, by I(friendly_name), which then must be unique on the account. With I(id), a differing I(friendly_name) renames the contact.
    - Only the options that are given are compared and changed. A contact that already matches is left alone.
    - The contacts of the team (those UptimeRobot lists for every member) can only be managed in the web UI. The module refuses to change or delete them.
    - UptimeRobot does not allow two e-mail contacts with the same address or two webhooks with the same URL.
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
        description: Display name of the alert contact. Exact match. Required if I(id) is not given, and to create a contact.
        type: str
    id:
        description: Numeric ID of the alert contact. Required if I(friendly_name) is not given. Takes precedence when both are set.
        type: int
    state:
        description: C(present) creates the contact when missing, or updates it in place. C(absent) deletes it; when the contact does not exist, the module exits with C(changed=false).
        type: str
        choices: ['absent', 'present']
        default: 'present'
    type:
        description: Kind of the contact. Required to create a contact. Cannot be changed afterwards.
        type: str
        choices: ['email', 'webhook']
    value:
        description:
            - The e-mail address (I(type=email)) or the URL to notify (I(type=webhook)). Required to create a contact.
            - The address of an e-mail contact cannot be changed afterwards.
        type: str
    notify_on:
        description: The events the contact is notified about. UptimeRobot defaults to C(up_and_down).
        type: str
        choices: ['down', 'none', 'up', 'up_and_down']
    ssl_expiration_reminder:
        description: Whether the contact is reminded of expiring TLS certificates and domains.
        type: bool
    status:
        description: C(paused) keeps the contact but stops notifying it. E-mail contacts only; a webhook cannot be paused.
        type: str
        choices: ['active', 'paused']
    post_value:
        description:
            - What a webhook sends, as a JSON object (a dict or a string holding JSON). May use the variables of UptimeRobot such as C(*monitorFriendlyName*) and C(*alertTypeFriendlyName*).
            - I(type=webhook) only.
        type: raw
    send_as_json:
        description: Send I(post_value) as a JSON body. I(type=webhook) only.
        type: bool
    send_as_post_parameters:
        description: Send I(post_value) as POST parameters. I(type=webhook) only.
        type: bool
    send_as_query_string:
        description: Append the default variables of UptimeRobot to the URL as a query string. I(type=webhook) only.
        type: bool
    custom_http_headers:
        description: HTTP headers a webhook sends along. An empty dict removes all of them. I(type=webhook) only.
        type: dict
"""

EXAMPLES = r"""
# 1) An e-mail contact that is only told about outages.
- name: 'Alert contact for the on-call mailbox'
  linuxfabrik.lfops.uptimerobot_alert_contact:
    friendly_name: 'oncall@example.com'
    type: 'email'
    value: 'oncall@example.com'
    notify_on: 'down'

# 2) A webhook that posts JSON.
- linuxfabrik.lfops.uptimerobot_alert_contact:
    friendly_name: 'Chat'
    type: 'webhook'
    value: 'https://chat.example.com/hooks/linuxfabrik'
    post_value:
      text: '*monitorFriendlyName* is *alertTypeFriendlyName*'
    send_as_json: true

# 3) Pause a contact without changing anything else.
- linuxfabrik.lfops.uptimerobot_alert_contact:
    friendly_name: 'oncall@example.com'
    status: 'paused'

# 4) Delete by friendly_name, or by the ID from uptimerobot_alert_contact_info.
- linuxfabrik.lfops.uptimerobot_alert_contact:
    friendly_name: 'old-pager@example.com'
    state: 'absent'

- linuxfabrik.lfops.uptimerobot_alert_contact:
    id: 7068316
    state: 'absent'
"""

RETURN = r"""
alert_contact:
    description:
        - The alert contact after the run, with the names and values of the module options plus C(id) and C(kind) (C(personal), C(integration) or C(team)). On delete, the last known state of the contact.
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
        contact_id: 7068316
        friendly_name: 'oncall@example.com'
        diff_fields: ['notify_on']
"""

import json

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.linuxfabrik.lfops.plugins.module_utils import uptimerobot as ur

_KIND = {'email': 'personal', 'webhook': 'integration'}
# module option -> field of PATCH /alert-contacts/{id}
_PERSONAL_FIELDS = {
    'friendly_name': 'friendlyName',
    'notify_on': 'enableNotificationsFor',
    'ssl_expiration_reminder': 'sslExpirationReminder',
    'status': 'isActive',
}
# module option -> field of the `data` of a webhook
_WEBHOOK_FIELDS = {
    'custom_http_headers': 'customHeaders',
    'friendly_name': 'friendlyName',
    'notify_on': 'enableNotificationsFor',
    'post_value': 'postValue',
    'send_as_json': 'sendAsJSON',
    'send_as_post_parameters': 'sendAsPostParameters',
    'send_as_query_string': 'sendAsQueryString',
    'ssl_expiration_reminder': 'sslExpirationReminder',
    'value': 'urlToNotify',
}
# A PATCH with `postValue` resets the flags that are not sent along, so these
# always travel together.
_WEBHOOK_POST_OPTIONS = (
    'post_value',
    'send_as_json',
    'send_as_post_parameters',
    'send_as_query_string',
)
_WEBHOOK_ONLY = ('custom_http_headers', *_WEBHOOK_POST_OPTIONS)


def _parsed(post_value):
    """What two POST values are compared by: the JSON they stand for."""
    if isinstance(post_value, str):
        try:
            return json.loads(post_value)
        except ValueError:
            return post_value
    return post_value


def _desired(module):
    """The options the caller has set, ready to be compared."""
    desired = {}
    for option in (
        'custom_http_headers',
        'friendly_name',
        'notify_on',
        'post_value',
        'send_as_json',
        'send_as_post_parameters',
        'send_as_query_string',
        'ssl_expiration_reminder',
        'status',
        'type',
        'value',
    ):
        value = module.params.get(option)
        if value is not None:
            desired[option] = value
    post_value = desired.get('post_value')
    if post_value not in (None, '') and not isinstance(
        _parsed(post_value), (dict, list)
    ):
        module.fail_json(msg='`post_value` must be a JSON object or empty.')
    if isinstance(post_value, (dict, list)):
        desired['post_value'] = json.dumps(post_value, sort_keys=True)
    return desired


def _changes(current, desired):
    """The subset of `desired` that differs from `current`."""
    changes = {}
    for option, value in desired.items():
        have = current.get(option)
        if option == 'post_value':
            if _parsed(have) != _parsed(value):
                changes[option] = value
        elif have != value:
            changes[option] = value
    return changes


def _wire(option, value):
    if option == 'notify_on':
        return ur.NOTIFY_ON_V3[value]
    if option == 'status':
        return value == 'active'
    return value


def _body(contact_type, fields, current=None):
    """The request body that writes `fields` (module option -> value)."""
    if contact_type != 'webhook':
        return {
            _PERSONAL_FIELDS[option]: _wire(option, value)
            for option, value in fields.items()
            if option in _PERSONAL_FIELDS
        }
    fields = dict(fields)
    if current and any(option in fields for option in _WEBHOOK_POST_OPTIONS):
        for option in _WEBHOOK_POST_OPTIONS:
            fields.setdefault(option, current.get(option))
    data = {
        _WEBHOOK_FIELDS[option]: _wire(option, value)
        for option, value in fields.items()
        if option in _WEBHOOK_FIELDS
    }
    return {'type': 'Webhook', 'data': data}


def _check_update(module, current, changes):
    """Fail on a change UptimeRobot does not offer."""
    name = current.get('friendly_name') or current['id']
    if not changes:
        return
    if current['kind'] == 'team':
        module.fail_json(
            msg=f'Alert contact {name!r} belongs to the team and can only be '
            'managed in the web UI of UptimeRobot.'
        )
    if 'type' in changes:
        module.fail_json(
            msg=f'Alert contact {name!r} is of the type {current["type"]!r}, '
            'which cannot be changed. Delete the contact and create it anew.'
        )
    if current['type'] == 'webhook':
        if 'status' in changes:
            module.fail_json(msg=f'Webhook {name!r} cannot be paused.')
        return
    if current['kind'] == 'integration':
        module.fail_json(
            msg=f'Alert contact {name!r} is of the type {current["type"]!r}, '
            'which this module can only delete.'
        )
    if 'value' in changes:
        module.fail_json(
            msg=f'The value of alert contact {name!r} cannot be changed. '
            'Delete the contact and create it anew.'
        )
    for option in _WEBHOOK_ONLY:
        if option in changes:
            module.fail_json(msg=f'`{option}` needs a contact of the type webhook.')


def _masked(fields):
    """A webhook URL and its POST value can carry a token: keep them out of
    the diff.
    """
    return {
        option: '<masked>' if option in ('post_value', 'value') else value
        for option, value in fields.items()
    }


def main():
    argument_spec = dict(
        api_key=dict(type='str', no_log=True),
        api_key_file=dict(type='str', default='~/.uptimerobot'),
        friendly_name=dict(type='str'),
        id=dict(type='int'),
        state=dict(type='str', choices=['absent', 'present'], default='present'),
        type=dict(type='str', choices=['email', 'webhook']),
        value=dict(type='str'),
        notify_on=dict(type='str', choices=['down', 'none', 'up', 'up_and_down']),
        ssl_expiration_reminder=dict(type='bool'),
        status=dict(type='str', choices=['active', 'paused']),
        post_value=dict(type='raw'),
        send_as_json=dict(type='bool'),
        send_as_post_parameters=dict(type='bool'),
        send_as_query_string=dict(type='bool'),
        custom_http_headers=dict(type='dict'),
    )
    module = AnsibleModule(
        argument_spec=argument_spec,
        supports_check_mode=True,
        required_one_of=[['friendly_name', 'id']],
    )
    api_key = ur.resolve_api_key(
        module, module.params.get('api_key'), module.params.get('api_key_file')
    )
    contact_id = module.params.get('id')
    friendly_name = module.params.get('friendly_name')
    state = module.params['state']

    success, contacts = ur.get_alert_contacts(module, api_key)
    if not success:
        module.fail_json(msg=f'Could not list alert contacts: {contacts}')
    if contact_id is not None:
        current = next((c for c in contacts if c['id'] == contact_id), None)
    else:
        current = ur.find_by_friendly_name(contacts, friendly_name)
    module.log(
        f'uptimerobot_alert_contact: id={contact_id} friendly_name={friendly_name!r} '
        f'existing={bool(current)} (out of {len(contacts)} contacts)'
    )
    debug = {'friendly_name': friendly_name}
    if current:
        debug['contact_id'] = current['id']
        debug['friendly_name'] = current.get('friendly_name')

    if state == 'absent':
        if current is None:
            debug.update(operation='noop', reason='alert contact not present')
            module.exit_json(changed=False, alert_contact={}, debug=debug)
        if current['kind'] == 'team':
            module.fail_json(
                msg=f'Alert contact {debug["friendly_name"]!r} belongs to the team '
                'and can only be managed in the web UI of UptimeRobot.'
            )
        delete_diff = {
            'before': {
                key: current.get(key) for key in ('friendly_name', 'id', 'type')
            },
            'after': {},
        }
        if module.check_mode:
            debug['operation'] = 'delete (check_mode)'
            module.exit_json(
                changed=True, alert_contact=current, diff=delete_diff, debug=debug
            )
        success, result = ur.delete_alert_contact(
            module, api_key, current['kind'], current['id']
        )
        if not success:
            module.fail_json(
                msg=f'Could not delete alert contact {debug["friendly_name"]!r}: '
                f'{result}'
            )
        debug['operation'] = 'delete'
        module.exit_json(
            changed=True, alert_contact=current, diff=delete_diff, debug=debug
        )

    desired = _desired(module)

    if current is None:
        if contact_id is not None:
            module.fail_json(msg=f'There is no alert contact with the ID {contact_id}.')
        for option in ('type', 'value'):
            if option not in desired:
                module.fail_json(msg=f'`{option}` is required to create a contact.')
        contact_type = desired['type']
        if contact_type == 'email':
            for option in _WEBHOOK_ONLY:
                if option in desired:
                    module.fail_json(
                        msg=f'`{option}` needs a contact of the type webhook.'
                    )
            # what POST /alert-contacts does not take is set right afterwards
            create = {
                'type': 'Email',
                'friendlyName': friendly_name,
                'value': desired['value'],
            }
            if 'notify_on' in desired:
                create['enableNotificationsFor'] = _wire(
                    'notify_on', desired['notify_on']
                )
        else:
            if 'status' in desired:
                module.fail_json(msg='A webhook cannot be paused.')
            fields = dict(desired)
            # the API insists on a POST value
            fields.setdefault('post_value', '')
            create = _body('webhook', fields)
        create_diff = {'before': {}, 'after': _masked(desired)}
        if module.check_mode:
            debug['operation'] = 'create (check_mode)'
            module.exit_json(
                changed=True, alert_contact=desired, diff=create_diff, debug=debug
            )
        success, result = ur.create_alert_contact(
            module, api_key, _KIND[contact_type], create
        )
        if not success:
            module.fail_json(
                msg=f'Could not create alert contact {friendly_name!r}: {result}'
            )
        follow_up = _changes(result, desired)
        follow_up.pop('value', None)
        if follow_up:
            success, result = ur.update_alert_contact(
                module,
                api_key,
                result['kind'],
                result['id'],
                _body(contact_type, follow_up, result),
            )
            if not success:
                module.fail_json(
                    msg=f'Alert contact {friendly_name!r} was created, but could '
                    f'not be updated: {result}'
                )
        debug.update(operation='create', contact_id=result.get('id'))
        module.exit_json(
            changed=True, alert_contact=result, diff=create_diff, debug=debug
        )

    changes = _changes(current, desired)
    _check_update(module, current, changes)
    if not changes:
        debug.update(operation='noop', reason='no diff')
        module.exit_json(changed=False, alert_contact=current, debug=debug)

    debug['diff_fields'] = sorted(changes)
    update_diff = {
        'before': _masked({option: current.get(option) for option in changes}),
        'after': _masked(changes),
    }
    if module.check_mode:
        preview = dict(current)
        preview.update(changes)
        debug['operation'] = 'update (check_mode)'
        module.exit_json(
            changed=True, alert_contact=preview, diff=update_diff, debug=debug
        )
    success, result = ur.update_alert_contact(
        module,
        api_key,
        current['kind'],
        current['id'],
        _body(current['type'], changes, current),
    )
    if not success:
        module.fail_json(
            msg=f'Could not edit alert contact {debug["friendly_name"]!r}: {result}'
        )
    debug['operation'] = 'update'
    module.exit_json(changed=True, alert_contact=result, diff=update_diff, debug=debug)


if __name__ == '__main__':
    main()
