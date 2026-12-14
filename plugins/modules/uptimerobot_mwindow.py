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
module: uptimerobot_mwindow
short_description: Create, update or delete an UptimeRobot maintenance window
version_added: '6.0.2'
description:
    - Manages a single UptimeRobot maintenance window (create, update, pause/resume, delete) against the API v3.
    - Identification is by I(friendly_name). When omitted, the module synthesises one as C("<type> [<value>] <start_time>-<end_time>") (e.g. C(weekly mon 03:30-05:30), C(daily 02:00-02:30)) so re-runs stay idempotent without having to invent a name.
    - Every given option is compared against the window, and only what differs is sent. With a synthesised name, a changed schedule also changes the name, which creates a new window next to the old one. Pass I(friendly_name) to change the schedule of a window in place.
    - Provide either I(end_time) or I(duration), not both. When I(end_time) is given, the duration in minutes is computed automatically (wrapping over midnight when C(end_time < start_time)).
    - All times are in the time zone of the UptimeRobot account.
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
            - Display name of the window. When omitted, the module synthesises one from I(type), I(value), I(start_time) and I(end_time), also to find the window to delete on I(state=absent).
        type: str
    state:
        description: C(present) creates or updates, C(absent) deletes. When the window does not exist on I(state=absent), the module exits with C(changed=false).
        type: str
        choices: ['absent', 'present']
        default: 'present'
    type:
        description: Recurrence type. Required when creating a new window.
        type: str
        choices: ['daily', 'monthly', 'once', 'weekly']
    value:
        description:
            - For I(type=C(weekly)), the weekday as a label (C(mon), C(tue), ..., C(sun)). Multiple weekdays can be passed as a dash-joined list (e.g. C(mon-wed-fri)).
            - For I(type=C(monthly)), the day of the month as a number C(1)..C(31), or C(-1) for the last day. Multiple days can be passed as a dash-joined list (e.g. C(1-15)).
            - For I(type=C(once)) and I(type=C(daily)), unused.
        type: str
    start_time:
        description:
            - For I(type=C(once)), a date and time as C(YYYY-MM-DD HH:MM).
            - For I(type=C(daily))/C(weekly)/C(monthly), an C(HH:MM) wall-clock time.
        type: str
    end_time:
        description:
            - C(HH:MM) wall-clock time. Combined with I(start_time) to compute I(duration) automatically; wraps over midnight when end < start. Mutually exclusive with I(duration).
        type: str
    duration:
        description: Duration of the window in minutes. Mutually exclusive with I(end_time).
        type: int
    status:
        description: C(active) resumes the window, C(paused) pauses it. A window created with I(status=C(paused)) is paused right after its creation.
        type: str
        choices: ['active', 'paused']
"""


EXAMPLES = r"""
# 1) Create-or-update a weekly window. friendly_name is auto-synthesised as
#    "weekly mon 03:30-05:30" so re-runs are idempotent without naming it.
- name: 'Weekly Monday-night maintenance window'
  linuxfabrik.lfops.uptimerobot_mwindow:
    type: 'weekly'
    value: 'mon'
    start_time: '03:30'
    end_time: '05:30'
    state: 'present'

# 2) Daily window (no `value` for type=daily).
- linuxfabrik.lfops.uptimerobot_mwindow:
    type: 'daily'
    start_time: '02:00'
    end_time: '02:30'
    state: 'present'

# 3) Override the auto-name and pass a literal duration in minutes.
- linuxfabrik.lfops.uptimerobot_mwindow:
    friendly_name: 'cert-renewal'
    type: 'weekly'
    value: 'sun'
    start_time: '04:00'
    duration: 120
    state: 'present'

# 4) Pause an existing window without changing schedule.
- linuxfabrik.lfops.uptimerobot_mwindow:
    friendly_name: 'weekly mon 03:30-05:30'
    status: 'paused'
    state: 'present'

# 5) Delete a stale window by friendly_name.
- linuxfabrik.lfops.uptimerobot_mwindow:
    friendly_name: 'old-window'
    state: 'absent'
"""


RETURN = r"""
mwindow:
    description:
        - The maintenance window after the run, with the names and values of the module options, plus C(days) (the numbers behind I(value)) and C(monitor_ids) (the monitors that reference the window). On delete, its last known state.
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
        friendly_name: 'weekly mon 03:30-05:30'
        mwindow_id: 12345
        diff_fields: ['duration']
"""


import re

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.linuxfabrik.lfops.plugins.module_utils import uptimerobot as ur

_TIME = re.compile(r'^([01]\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?$')
_DATE_TIME = re.compile(r'^(\d{4}-\d{2}-\d{2})[ T](.+)$')


def _hhmm_to_minutes(hhmm):
    h, m = hhmm.split(':')[:2]
    return int(h) * 60 + int(m)


def _compute_duration(start_time, end_time):
    """For daily/weekly/monthly windows: derive duration in minutes from
    start_time / end_time (both 'HH:MM'). Wraps over midnight if end < start.
    """
    start = _hhmm_to_minutes(start_time)
    end = _hhmm_to_minutes(end_time)
    duration = end - start
    if duration <= 0:
        duration += 24 * 60
    return duration


def _synthesise_name(params):
    parts = [params['type']]
    if params.get('value'):
        parts.append(str(params['value']))
    parts.append(f'{params["start_time"]}-{params["end_time"]}')
    return ' '.join(parts)


def _clock(text):
    """'HH:MM' or 'HH:MM:SS' as the 'HH:MM:SS' the API takes."""
    match = _TIME.match(text)
    if not match:
        raise ValueError(f'{text!r} is not a time of the form HH:MM')
    return f'{match.group(1)}:{match.group(2)}:{match.group(3) or "00"}'


def _split_start_time(window_type, start_time):
    """Return `(date, time)` of a start time, `date` being None for a recurring
    window. A `once` window takes 'YYYY-MM-DD HH:MM', a recurring one 'HH:MM'.

    Raises ValueError if `start_time` has another form.
    """
    text = str(start_time).strip()
    if window_type != 'once':
        return None, _clock(text)
    match = _DATE_TIME.match(text)
    if not match:
        raise ValueError(
            f'{text!r} is not a date and time of the form YYYY-MM-DD HH:MM'
        )
    return match.group(1), _clock(match.group(2))


def _comparable_start(window_type, start_time):
    """A start time in the form `ur.mwindow_from_v3()` reports it."""
    date, clock = _split_start_time(window_type, start_time)
    if clock.endswith(':00'):
        clock = clock[:5]
    return f'{date} {clock}' if date else clock


def _desired(module, current):
    """Collect the options the user set, in the form they are compared in
    (the one of `ur.mwindow_from_v3()`).
    """
    params = module.params
    desired = {}
    window_type = params.get('type') or (current or {}).get('type')
    if params.get('type'):
        desired['type'] = params['type']

    if params.get('start_time'):
        try:
            desired['start_time'] = _comparable_start(window_type, params['start_time'])
        except ValueError as exc:
            module.fail_json(msg=f'Invalid `start_time`: {exc}')

    duration = params.get('duration')
    if duration is None and params.get('end_time'):
        if not params.get('start_time'):
            module.fail_json(
                msg='`start_time` is required when `end_time` is given (so duration can be computed).'
            )
        try:
            duration = _compute_duration(
                _split_start_time(window_type, params['start_time'])[1],
                _clock(params['end_time']),
            )
        except ValueError as exc:
            module.fail_json(msg=f'Invalid `start_time` or `end_time`: {exc}')
    if duration is not None:
        desired['duration'] = duration

    if window_type in ('monthly', 'weekly') and params.get('value'):
        try:
            desired['days'] = ur.mwindow_days(window_type, params['value'])
        except ValueError:
            module.fail_json(
                msg=f'Invalid `value` {params["value"]!r} for a {window_type} '
                'maintenance window.'
            )
    elif params.get('type') and window_type in ('daily', 'once'):
        # a window that becomes daily or once loses its days
        desired['days'] = []

    if params.get('status'):
        desired['status'] = params['status']
    return desired


def _body(window_type, fields):
    """Translate fields into the body of a v3 create or update call."""
    body = {}
    for field, value in fields.items():
        if field == 'days':
            body['days'] = value
        elif field == 'duration':
            body['duration'] = int(value)
        elif field == 'start_time':
            date, clock = _split_start_time(window_type, value)
            body['time'] = clock
            if date:
                body['date'] = date
        elif field == 'status':
            body['status'] = value
        elif field == 'type':
            body['interval'] = value
    return body


def main():
    argument_spec = dict(
        api_key=dict(type='str', no_log=True),
        api_key_file=dict(type='str', default='~/.uptimerobot'),
        friendly_name=dict(type='str'),
        state=dict(type='str', choices=['absent', 'present'], default='present'),
        type=dict(type='str', choices=['daily', 'monthly', 'once', 'weekly']),
        value=dict(type='str'),
        start_time=dict(type='str'),
        end_time=dict(type='str'),
        duration=dict(type='int'),
        status=dict(type='str', choices=['active', 'paused']),
    )

    module = AnsibleModule(
        argument_spec=argument_spec,
        supports_check_mode=True,
        mutually_exclusive=[['end_time', 'duration']],
    )

    api_key = ur.resolve_api_key(
        module, module.params.get('api_key'), module.params.get('api_key_file')
    )
    state = module.params['state']

    # Synthesise friendly_name when the user didn't pass one. This also holds
    # for `state: absent`: without a name there is no window to look for, and
    # the entry would be skipped without a word.
    friendly_name = module.params.get('friendly_name')
    if not friendly_name:
        if not (
            module.params.get('type')
            and module.params.get('start_time')
            and module.params.get('end_time')
        ):
            module.fail_json(
                msg='Either pass `friendly_name` or pass `type`, `start_time`, `end_time` so it can be synthesised.'
            )
        friendly_name = _synthesise_name(module.params)

    module.log(f'uptimerobot_mwindow: looking up friendly_name={friendly_name!r}')
    success, mwindows = ur.get_mwindows(module, api_key)
    if not success:
        module.fail_json(msg=f'Could not list maintenance windows: {mwindows}')
    current = (
        ur.find_by_friendly_name(mwindows, friendly_name) if friendly_name else None
    )
    module.log(
        f'uptimerobot_mwindow: existing={bool(current)} (out of {len(mwindows)} mwindows on the account)'
    )

    if state == 'absent':
        if current is None:
            module.exit_json(
                changed=False,
                mwindow={},
                debug={
                    'operation': 'noop',
                    'reason': 'mwindow not present',
                    'friendly_name': friendly_name,
                },
            )
        delete_diff = {
            'before': {
                'friendly_name': current.get('friendly_name'),
                'id': current.get('id'),
                'type': current.get('type'),
            },
            'after': {},
        }
        operation = 'delete'
        if module.check_mode:
            operation += ' (check_mode)'
        else:
            module.log(f'uptimerobot_mwindow: deleting id={current["id"]}')
            success, result = ur.delete_mwindow(module, api_key, current['id'])
            if not success:
                module.fail_json(
                    msg=f'Could not delete maintenance window {friendly_name!r}: {result}'
                )
        module.exit_json(
            changed=True,
            mwindow=current,
            diff=delete_diff,
            debug={
                'operation': operation,
                'friendly_name': friendly_name,
                'mwindow_id': current['id'],
            },
        )

    desired = _desired(module, current)

    if current is None:
        # Create. type/start_time/duration are required for new mwindows.
        for required in ('type', 'start_time'):
            if not desired.get(required):
                module.fail_json(
                    msg=f'`{required}` is required when creating a new maintenance window.'
                )
        if not desired.get('duration'):
            module.fail_json(
                msg='Either `end_time` or `duration` is required when creating a new maintenance window.'
            )
        if desired['type'] in ('monthly', 'weekly') and not desired.get('days'):
            module.fail_json(
                msg=f'`value` is required when creating a {desired["type"]} '
                'maintenance window.'
            )
        # UptimeRobot ignores `status` on create, so pausing follows.
        paused = desired.get('status') == 'paused'
        body = _body(
            desired['type'], {k: v for k, v in desired.items() if k != 'status'}
        )
        if not body.get('days'):
            body.pop('days', None)
        body['name'] = friendly_name
        preview = dict(desired, friendly_name=friendly_name)
        create_diff = {'before': {}, 'after': preview}
        debug = {
            'operation': 'create',
            'friendly_name': friendly_name,
            'sent_keys': sorted(body),
        }
        if module.check_mode:
            debug['operation'] += ' (check_mode)'
            module.exit_json(
                changed=True, mwindow=preview, diff=create_diff, debug=debug
            )
        module.log(
            f'uptimerobot_mwindow: creating friendly_name={friendly_name!r} sent_keys={sorted(body)}'
        )
        success, result = ur.create_mwindow(module, api_key, body)
        if not success:
            module.fail_json(
                msg=f'Could not create maintenance window {friendly_name!r}: {result}'
            )
        if paused:
            success, paused_result = ur.update_mwindow(
                module, api_key, result['id'], {'status': 'paused'}
            )
            if not success:
                module.fail_json(
                    msg=f'Created maintenance window {friendly_name!r}, but could '
                    f'not pause it: {paused_result}'
                )
            result = paused_result
        module.exit_json(changed=True, mwindow=result, diff=create_diff, debug=debug)

    # Update: every option the user set is compared, and only what differs is sent.
    changes = {
        field: value for field, value in desired.items() if current.get(field) != value
    }
    if not changes:
        module.log(f'uptimerobot_mwindow: id={current["id"]} no diff -> changed=false')
        module.exit_json(
            changed=False,
            mwindow=current,
            debug={
                'operation': 'noop',
                'reason': 'no diff',
                'friendly_name': friendly_name,
                'mwindow_id': current['id'],
            },
        )

    module.log(f'uptimerobot_mwindow: id={current["id"]} diff_fields={sorted(changes)}')
    update_diff = {
        'before': {field: current.get(field) for field in changes},
        'after': dict(changes),
    }
    debug = {
        'operation': 'update',
        'friendly_name': friendly_name,
        'mwindow_id': current['id'],
        'diff_fields': sorted(changes),
    }
    if module.check_mode:
        debug['operation'] += ' (check_mode)'
        preview = dict(current)
        preview.update(changes)
        module.exit_json(changed=True, mwindow=preview, diff=update_diff, debug=debug)

    window_type = desired.get('type') or current.get('type')
    to_send = dict(changes)
    if 'type' in changes and 'days' in desired:
        # the days of the former type mean nothing to the new one
        to_send['days'] = desired['days']
    if 'start_time' in changes and window_type == 'once':
        to_send['start_time'] = desired['start_time']
    success, result = ur.update_mwindow(
        module, api_key, current['id'], _body(window_type, to_send)
    )
    if not success:
        module.fail_json(
            msg=f'Could not edit maintenance window {friendly_name!r}: {result}'
        )
    module.exit_json(changed=True, mwindow=result, diff=update_diff, debug=debug)


if __name__ == '__main__':
    main()
