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
module: uptimerobot_provider
short_description: Track the status page of a third-party provider on UptimeRobot
version_added: '11.0.0'
description:
    - Tracks the incidents a provider such as Cloudflare, GitHub or Hetzner publishes on its status page, as a UptimeRobot "third party" monitor. UptimeRobot alerts the assigned alert contacts when the provider reports an outage.
    - Identification is by I(name), the name of the provider in the UptimeRobot catalog. There is one monitor per provider, and UptimeRobot names it after the provider. Re-running a task updates the monitor in place and only reports C(changed=true) when a setting differs.
    - Uses the UptimeRobot API v3. The number of providers an account may track depends on the plan.
    - Unlike other monitors, a provider monitor has no interval, cannot be paused and cannot be assigned to a maintenance window.
author:
    - Linuxfabrik GmbH, Zurich, Switzerland (info (at) linuxfabrik (dot) ch)
options:
    api_key:
        description:
            - UptimeRobot API key. See C(uptimerobot_monitor) for the resolution order.
        type: str
        no_log: true
    api_key_file:
        description:
            - Path to a file whose first line is the UptimeRobot API key. Tilde-expanded.
        type: str
        default: '~/.uptimerobot'
    name:
        description:
            - Name of the provider as listed in the UptimeRobot catalog, for example C(Cloudflare). Matched case-insensitively. If no provider has this name, the module fails and lists the catalog entries that come close.
        type: str
        required: true
    state:
        description:
            - C(present) starts tracking the provider, or updates the existing monitor in place.
            - C(absent) stops tracking the provider. When it is not tracked, the module exits with C(changed=false).
        type: str
        choices: ['absent', 'present']
        default: 'present'
    components:
        description:
            - Parts of the provider to track, so that an incident elsewhere does not alert. Each item is the name of a component as shown on the provider's status page, or its numeric ID.
            - A component that has children stands for itself and all of its children. If a name occurs more than once, give its parent as well, separated by C( > ), for example C(CH-DK-2 > Compute).
            - An empty list tracks the whole provider. When omitted, the components of an existing monitor are left untouched, and a new monitor tracks the whole provider.
            - If a name does not match, the module fails and lists the components of the provider.
        type: list
        elements: raw
    severity:
        description:
            - Which incidents alert. C(all) for every incident, C(major) for major outages only, C(none) to stay silent.
            - When omitted, an existing monitor keeps its setting, and a new monitor gets C(all).
        type: str
        choices: ['all', 'major', 'none']
    incremental_updates:
        description:
            - Whether to also alert on each update the provider posts to an incident that already alerted.
            - When omitted, an existing monitor keeps its setting, and a new monitor gets C(false).
        type: bool
    maintenance_notifications:
        description:
            - Whether to alert on maintenance the provider announces.
            - When omitted, an existing monitor keeps its setting, and a new monitor gets C(true).
        type: bool
    alert_contacts:
        description:
            - Alert contacts to notify, in the same form as for C(uptimerobot_monitor). Each item is the friendly name of an alert contact, or a dict with C(friendly_name) or C(id) and optionally C(threshold) and C(recurrence).
            - An empty list removes all alert contacts. When omitted, the alert contacts of an existing monitor are left untouched, and a new monitor gets none.
        type: list
        elements: raw
    alert_threshold:
        description:
            - Minutes to wait before alerting, for every alert contact that does not set its own C(threshold). C(0) alerts at once.
        type: int
    alert_recurrence:
        description:
            - Minutes after which the alert is repeated, for every alert contact that does not set its own C(recurrence). C(0) alerts once.
        type: int
"""


EXAMPLES = r"""
# 1) Track a whole provider and alert on major outages only.
- name: 'Track GitHub'
  linuxfabrik.lfops.uptimerobot_provider:
    name: 'GitHub'
    severity: 'major'
    alert_contacts:
      - 'monitoring@example.com'

# 2) Track only the parts in use. A parent such as `CH-DK-2` would stand for
#    all of its services; `CH-DK-2 > Compute` picks one of them, since every
#    zone has a component of that name.
- name: 'Track Exoscale in the zone in use'
  linuxfabrik.lfops.uptimerobot_provider:
    name: 'Exoscale'
    components:
      - 'CH-DK-2 > Compute'
      - 'CH-DK-2 > Managed Private Networks'
      - 'Global'
    alert_contacts:
      - 'monitoring@example.com'

# 3) Stop tracking a provider.
- name: 'Stop tracking Quad9'
  linuxfabrik.lfops.uptimerobot_provider:
    name: 'Quad9'
    state: 'absent'
"""


RETURN = r"""
provider:
    description:
        - The provider monitor after the run. On delete, its last known state. Empty dict when there was nothing to delete.
        - In check mode, a preview of what the run would have written.
    type: dict
    returned: always
    sample:
        alert_contacts:
            - id: 7068316
              recurrence: 0
              threshold: 0
        components: [117484, 117489]
        current_state: 'operational'
        id: 805013240
        incremental_updates: false
        maintenance_notifications: true
        name: 'Exoscale'
        provider_id: 4508
        severity: 'major'
        url: 'https://exoscalestatus.com/'
debug:
    description: Diagnostic information about the operation (one of C(create), C(update), C(delete), C(noop), each optionally suffixed with C( (check_mode))). Stable enough to assert against, not stable enough to be load-bearing.
    type: dict
    returned: always
    sample:
        operation: 'update'
        name: 'Exoscale'
        monitor_id: 805013240
        diff_fields: ['severity']
"""


from ansible.module_utils.basic import AnsibleModule
from ansible_collections.linuxfabrik.lfops.plugins.module_utils import uptimerobot as ur

PATH_SEPARATOR = ' > '

# what a new monitor gets when the caller does not say otherwise
# (verified against the UptimeRobot API v3 on 2026-12-13)
API_DEFAULTS = {
    'incremental_updates': False,
    'maintenance_notifications': True,
    'severity': 'all',
}


def _walk(components, parents=()):
    """Yield (path, component) for every component of the tree, depth first.
    `path` is the tuple of names from the top level down to the component.
    """
    for component in components or []:
        path = (*parents, component.get('name'))
        yield path, component
        yield from _walk(component.get('children'), path)


def _with_descendants(component):
    ids = [component['id']]
    for child in component.get('children') or []:
        ids.extend(_with_descendants(child))
    return ids


def _resolve_components(tree, wanted):
    """Resolve component names, paths or IDs to the sorted list of IDs to track.

    A component with children stands for itself and all of its children.
    Raises ValueError on an unknown or ambiguous item.
    """
    nodes = list(_walk(tree))
    by_id = {component['id']: component for _path, component in nodes}
    ids = set()
    for item in wanted:
        if isinstance(item, bool) or not isinstance(item, (int, str)):
            raise ValueError(
                f'Each item of `components` must be a name or an ID. Got: {item!r}'
            )
        text = str(item).strip()
        if text.isdigit():
            if int(text) not in by_id:
                raise ValueError(f'has no component with the ID {text}')
            ids.update(_with_descendants(by_id[int(text)]))
            continue
        matches = [(path, c) for path, c in nodes if path[-1] == text]
        if not matches:
            # not a plain name, so read it as a path, given in full or from
            # any parent downwards
            parts = tuple(part.strip() for part in text.split(PATH_SEPARATOR))
            matches = [(path, c) for path, c in nodes if path[-len(parts) :] == parts]
        if not matches:
            top_level = ', '.join(sorted(str(c.get('name')) for c in tree or []))
            raise ValueError(
                f'has no component {text!r}. Its top-level components: {top_level}'
            )
        if len(matches) > 1:
            paths = ', '.join(
                sorted(repr(PATH_SEPARATOR.join(path)) for path, _c in matches)
            )
            raise ValueError(
                f'has more than one component {text!r}. Name the parent as well, '
                f'one of: {paths}'
            )
        ids.update(_with_descendants(matches[0][1]))
    return sorted(ids)


def _component_labels(tree, ids):
    """Component IDs as readable paths for the diff, unknown IDs as they are."""
    paths = {c['id']: PATH_SEPARATOR.join(path) for path, c in _walk(tree)}
    return sorted(str(paths.get(i, i)) for i in ids)


def _contacts_key(contacts):
    return sorted(
        (int(c['id']), int(c.get('threshold') or 0), int(c.get('recurrence') or 0))
        for c in contacts
    )


def _translate(monitor):
    """v3 monitor -> the flat, snake_case shape the module returns and diffs."""
    tracked = (monitor.get('config') or {}).get('thirdPartyService') or {}
    notify = tracked.get('notify') or {}
    return {
        'alert_contacts': [
            {
                'id': c.get('alertContactId'),
                'recurrence': c.get('recurrence'),
                'threshold': c.get('threshold'),
            }
            for c in monitor.get('assignedAlertContacts') or []
        ],
        # null stands for the whole provider
        'components': sorted(set(tracked.get('trackedComponentIds') or [])),
        'current_state': tracked.get('currentState'),
        'id': monitor.get('id'),
        'incremental_updates': notify.get('incrementalUpdates'),
        'maintenance_notifications': tracked.get('maintenanceNotificationsEnabled'),
        'name': monitor.get('friendlyName'),
        'provider_id': tracked.get('providerId'),
        'severity': notify.get('severity'),
        'url': monitor.get('url'),
    }


def _diff(current, desired):
    """Names of the settings in `desired` that differ from `current`."""
    fields = []
    for field, value in sorted(desired.items()):
        if field == 'alert_contacts':
            if _contacts_key(current[field]) != _contacts_key(value):
                fields.append(field)
        elif current.get(field) != value:
            fields.append(field)
    return fields


def _update_body(current, desired, fields):
    """Body of the PATCH that brings `fields` from `current` to `desired`."""
    body = {}
    tracked = {}
    if 'components' in fields:
        tracked['trackedComponentIds'] = desired['components'] or None
    if 'severity' in fields or 'incremental_updates' in fields:
        # the API takes the two only together
        merged = dict(current, **desired)
        tracked['notify'] = {
            'incrementalUpdates': bool(merged['incremental_updates']),
            'severity': merged['severity'],
        }
    if 'maintenance_notifications' in fields:
        tracked['maintenanceNotificationsEnabled'] = desired[
            'maintenance_notifications'
        ]
    if tracked:
        body['config'] = {'thirdPartyService': tracked}
    if 'alert_contacts' in fields:
        body['assignedAlertContacts'] = _contacts_wire(desired['alert_contacts'])
    return body


def _contacts_wire(contacts):
    return [
        {
            'alertContactId': c['id'],
            'recurrence': c['recurrence'],
            'threshold': c['threshold'],
        }
        for c in contacts
    ]


def _readable(tree, state, fields):
    """The `fields` of `state` for the diff, with component names instead of IDs."""
    out = {}
    for field in fields:
        value = state.get(field)
        if field == 'components':
            value = _component_labels(tree, value) or 'all'
        out[field] = value
    return out


def _find_provider(module, api_key, name):
    success, found = ur.search_providers(module, api_key, name)
    if not success:
        module.fail_json(msg=f'Could not search the provider catalog: {found}')
    for provider in found:
        if str(provider.get('name', '')).lower() == name.lower():
            return provider
    close = ', '.join(sorted(str(p.get('name')) for p in found)) or 'none'
    module.fail_json(
        msg=f'UptimeRobot has no provider named {name!r}. Close matches: {close}'
    )


def main():
    argument_spec = dict(
        api_key=dict(type='str', no_log=True),
        api_key_file=dict(type='str', default='~/.uptimerobot'),
        name=dict(type='str', required=True),
        state=dict(type='str', choices=['absent', 'present'], default='present'),
        components=dict(type='list', elements='raw'),
        severity=dict(type='str', choices=list(ur.PROVIDER_SEVERITIES)),
        incremental_updates=dict(type='bool'),
        maintenance_notifications=dict(type='bool'),
        alert_contacts=dict(type='list', elements='raw'),
        alert_threshold=dict(type='int'),
        alert_recurrence=dict(type='int'),
    )
    module = AnsibleModule(argument_spec=argument_spec, supports_check_mode=True)
    params = module.params
    suffix = ' (check_mode)' if module.check_mode else ''

    api_key = ur.resolve_api_key(module, params.get('api_key'), params['api_key_file'])
    provider = _find_provider(module, api_key, params['name'])
    name = provider['name']

    success, monitor = ur.get_provider_monitor(module, api_key, provider)
    if not success:
        module.fail_json(msg=f'Could not look up the monitor of {name!r}: {monitor}')
    current = _translate(monitor) if monitor else None

    if params['state'] == 'absent':
        if current is None:
            module.exit_json(
                changed=False,
                provider={},
                debug={
                    'operation': 'noop',
                    'reason': 'provider not tracked',
                    'name': name,
                },
            )
        if not module.check_mode:
            success, result = ur.delete_provider_monitor(module, api_key, current['id'])
            if not success:
                module.fail_json(msg=f'Could not stop tracking {name!r}: {result}')
        module.exit_json(
            changed=True,
            provider=current,
            diff={'before': {'state': 'present'}, 'after': {'state': 'absent'}},
            debug={
                'operation': 'delete' + suffix,
                'name': name,
                'monitor_id': current['id'],
            },
        )

    # --- desired state: only what the caller set ------------------------------
    desired = {}
    tree = []
    if params['components'] is not None:
        success, detail = ur.get_provider(module, api_key, provider['id'])
        if not success:
            module.fail_json(msg=f'Could not read the components of {name!r}: {detail}')
        tree = detail.get('components') or []
        try:
            desired['components'] = _resolve_components(tree, params['components'])
        except ValueError as exc:
            module.fail_json(msg=f'Provider {name!r} {exc}')
    for field in ('incremental_updates', 'maintenance_notifications', 'severity'):
        if params[field] is not None:
            desired[field] = params[field]
    if params['alert_contacts'] is not None:
        desired['alert_contacts'] = ur.resolve_alert_contacts(
            module,
            api_key,
            params['alert_contacts'],
            default_threshold=params['alert_threshold'] or 0,
            default_recurrence=params['alert_recurrence'] or 0,
        )

    created = current is None
    if created:
        # A new monitor without `assignedAlertContacts` would inherit the
        # default alert contact of the account, so always say which ones.
        desired.setdefault('alert_contacts', [])
        if module.check_mode:
            preview = dict(
                API_DEFAULTS,
                components=[],
                name=name,
                provider_id=provider['id'],
                url=provider.get('statusPageUrl'),
            )
            preview.update(desired)
            module.exit_json(
                changed=True,
                provider=preview,
                diff={'before': {}, 'after': _readable(tree, preview, sorted(desired))},
                debug={
                    'operation': 'create' + suffix,
                    'name': name,
                    'sent_keys': sorted(desired),
                },
            )
        tracked = {'providerId': provider['id']}
        if desired.get('components'):
            tracked['trackedComponentIds'] = desired['components']
        if 'severity' in desired or 'incremental_updates' in desired:
            merged = dict(API_DEFAULTS, **desired)
            tracked['notify'] = {
                'incrementalUpdates': merged['incremental_updates'],
                'severity': merged['severity'],
            }
        body = {
            'assignedAlertContacts': _contacts_wire(desired['alert_contacts']),
            'config': {'thirdPartyService': tracked},
            'type': ur.PROVIDER_MONITOR_TYPE,
        }
        success, monitor = ur.new_provider_monitor(module, api_key, body)
        if not success:
            module.fail_json(msg=f'Could not start tracking {name!r}: {monitor}')
        # what create does not take (`maintenance_notifications`) follows as an update
        current = _translate(monitor)

    fields = _diff(current, desired)
    if not fields and not created:
        module.exit_json(
            changed=False,
            provider=current,
            debug={
                'operation': 'noop',
                'reason': 'no diff',
                'name': name,
                'monitor_id': current['id'],
            },
        )

    update_diff = {
        'before': {} if created else _readable(tree, current, fields),
        'after': _readable(tree, desired, sorted(desired) if created else fields),
    }
    after = dict(current, **{field: desired[field] for field in fields})
    if fields and not module.check_mode:
        success, monitor = ur.edit_provider_monitor(
            module, api_key, current['id'], _update_body(current, desired, fields)
        )
        if not success:
            module.fail_json(msg=f'Could not update the monitor of {name!r}: {monitor}')
        after = _translate(monitor)

    debug = {
        'operation': ('create' if created else 'update') + suffix,
        'name': name,
        'monitor_id': current['id'],
    }
    if created:
        debug['sent_keys'] = sorted(desired)
    else:
        debug['diff_fields'] = fields
    module.exit_json(changed=True, provider=after, diff=update_diff, debug=debug)


if __name__ == '__main__':
    main()
