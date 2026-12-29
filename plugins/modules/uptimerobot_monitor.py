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
module: uptimerobot_monitor
short_description: Create, update or delete an UptimeRobot monitor
version_added: '6.0.2'
description:
    - Manages a single UptimeRobot monitor end-to-end (create, update, pause/resume, delete) against the API v3.
    - Identification is by I(friendly_name); the value must be unique on the account. Re-running a task with the same I(friendly_name) updates the existing monitor in place and only reports C(changed=true) when one of the given options actually differs.
    - Options that are not given leave the monitor as it is. Every given option is compared against the monitor, including I(http_password).
    - I(type) is only honoured on create, since UptimeRobot does not allow changing the type of a monitor.
    - Monitors that track a third-party provider are managed by M(linuxfabrik.lfops.uptimerobot_provider).
author:
    - Linuxfabrik GmbH, Zurich, Switzerland (info (at) linuxfabrik (dot) ch)
requirements:
    - python >= 3.9
options:
    api_key:
        description:
            - UptimeRobot API key. When unset, the module reads I(api_key_file) (default C(~/.uptimerobot)) and finally falls back to the C(UPTIMEROBOT_API_KEY) environment variable.
        type: str
        required: false
        no_log: true
    api_key_file:
        description:
            - Path to a file whose first line is the UptimeRobot API key. Tilde-expanded.
        type: str
        required: false
        default: '~/.uptimerobot'
    friendly_name:
        description:
            - Display name of the monitor. Used as the idempotency key, so it must be unique on the account.
        type: str
        required: true
    state:
        description:
            - C(present) creates the monitor when missing, or updates it in place when present.
            - C(absent) deletes the monitor identified by I(friendly_name). When the monitor does not exist, the module exits with C(changed=false).
        type: str
        choices: ['absent', 'present']
        default: 'present'
    url:
        description:
            - URL, host or IP to monitor. Required when creating a monitor of any type but C(beat), which gets its URL from UptimeRobot (see RV(monitor.heartbeat_url)).
        type: str
        required: false
    type:
        description:
            - Monitor type. C(http) for HTTP(S) checks, C(keyw) for keyword checks, C(ping) for ICMP, C(port) for TCP-port checks, C(beat) for heartbeat.
            - Required when creating a new monitor. Only honoured on create; UptimeRobot rejects type changes on existing monitors.
        type: str
        choices: ['beat', 'http', 'keyw', 'ping', 'port']
        required: false
    sub_type:
        description:
            - For I(type=C(port)), a preset that stands for its port (C(http) 80, C(https) 443, C(ftp) 21, C(smtp) 25, C(pop3) 110, C(imap) 143). C(custom) means "use the explicit I(port) value".
            - An explicit I(port) takes precedence.
        type: str
        choices: ['custom', 'ftp', 'http', 'https', 'imap', 'pop3', 'smtp']
        required: false
    port:
        description:
            - Port number for I(type=C(port)). Required on create unless I(sub_type) names a preset.
        type: int
        required: false
    keyword_type:
        description:
            - For I(type=C(keyw)), C(exist) alerts when the keyword is found in the response body, C(notex) alerts when it is missing. Required when creating a keyword monitor.
        type: str
        choices: ['exist', 'notex']
        required: false
    keyword_case_type:
        description:
            - For I(type=C(keyw)), C(cs) makes the search case-sensitive, C(ci) case-insensitive. A keyword monitor is created with C(cs) unless told otherwise.
        type: str
        choices: ['ci', 'cs']
        required: false
    keyword_value:
        description:
            - Keyword to look for in the response body. Required when creating a keyword monitor.
        type: str
        required: false
    interval:
        description:
            - Check interval in seconds. UptimeRobot enforces a per-plan minimum. A monitor is created with C(300) unless told otherwise.
        type: int
        required: false
    timeout:
        description:
            - Per-check timeout in seconds, at most C(60). Not used by I(type=C(beat)). A monitor is created with C(30) unless told otherwise.
        type: int
        required: false
    grace_period:
        description:
            - For I(type=C(beat)), the seconds to wait past the expected heartbeat before alerting.
        type: int
        required: false
    status:
        description:
            - C(up) resumes the monitor, C(paused) pauses it. A monitor created with I(status=C(paused)) is paused right after its creation.
        type: str
        choices: ['paused', 'up']
        required: false
    http_username:
        description:
            - Username for HTTP authentication. Only meaningful for I(type=C(http)) and I(type=C(keyw)).
        type: str
        required: false
    http_password:
        description:
            - Password for HTTP authentication. It is compared against the monitor, but never returned or shown in a diff.
        type: str
        required: false
        no_log: true
    http_auth_type:
        description:
            - Authentication scheme used together with I(http_username) and I(http_password).
        type: str
        choices: ['basic', 'bearer', 'digest', 'none']
        required: false
    http_method:
        description:
            - HTTP method to use for I(type=C(http)) and I(type=C(keyw)) monitors. UptimeRobot uses C(head) unless told otherwise.
        type: str
        choices: ['delete', 'get', 'head', 'options', 'patch', 'post', 'put']
        required: false
    post_type:
        description:
            - Format of the I(post_value) payload. C(raw data) is sent as JSON.
        type: str
        choices: ['key-value', 'raw data']
        required: false
    post_value:
        description:
            - Payload to send with C(POST) / C(PUT) / C(PATCH) requests. A string that holds a JSON object or array is sent as such.
        type: str
        required: false
    custom_http_headers:
        description:
            - Extra HTTP headers to send with each check, as a dict or as a JSON object string. The headers are replaced as a whole; pass an empty dict to remove all of them.
        type: raw
        required: false
    accepted_statuscodes:
        description:
            - HTTP status codes that count as up, as codes (C(401)), inclusive ranges (C(200-299)) or classes (C(2xx)), each given as a string. Every other code counts as down. Without it, UptimeRobot treats 2xx and 3xx codes as up.
            - UptimeRobot only knows a fixed set of codes, and whole classes. A range is therefore sent as the known codes it covers, or as the class if it covers all of them. An item that matches no known code fails the task.
        type: list
        elements: str
        required: false
    ignore_ssl_errors:
        description:
            - When C(true), accept invalid or self-signed TLS certificates and only fail on connection-level errors.
        type: bool
        required: false
    ssl_expiration_reminder:
        description:
            - Whether UptimeRobot notifies when the TLS certificate is about to expire.
        type: bool
        required: false
        version_added: '11.0.0'
    domain_expiration_reminder:
        description:
            - Whether UptimeRobot notifies when the domain is about to expire.
        type: bool
        required: false
        version_added: '11.0.0'
    follow_redirects:
        description:
            - Whether the check follows HTTP redirects.
        type: bool
        required: false
        version_added: '11.0.0'
    ssl_expiration_period_days:
        description:
            - Days before the expiry of the TLS certificate on which UptimeRobot notifies, at most 10 values from C(0) to C(365). UptimeRobot only notifies while I(ssl_expiration_reminder) is on. Only for I(type=C(http)) and I(type=C(keyw)).
            - The list is replaced on every run; an empty list returns to the days UptimeRobot notifies on by itself.
        type: list
        elements: int
        required: false
        version_added: '11.0.0'
    application_error_retries:
        description:
            - How often UptimeRobot repeats a check that was answered with an HTTP 4xx or 5xx status before the monitor counts as down, from C(0) to C(3). Only for I(type=C(http)) and I(type=C(keyw)). UptimeRobot repeats it 3 times unless told otherwise.
        type: int
        required: false
        version_added: '11.0.0'
    ip_version:
        description:
            - IP version the check uses. C(any) prefers IPv4 and falls back to IPv6, which is what UptimeRobot does unless told otherwise. Not for I(type=C(beat)).
        type: str
        choices: ['any', 'ipv4', 'ipv6']
        required: false
        version_added: '11.0.0'
    port_alert_condition:
        description:
            - For I(type=C(port)), C(closed) alerts when the port does not answer, C(open) alerts when it does. A port monitor is created with C(closed) unless told otherwise.
        type: str
        choices: ['closed', 'open']
        required: false
        version_added: '11.0.0'
    regions:
        description:
            - Regions the monitor is checked from, C(na) (North America), C(eu) (Europe), C(as) (Asia) and C(oc) (Oceania). Without it, UptimeRobot picks the region when it creates the monitor and keeps it.
            - The list is replaced on every run and needs at least one region. Whether a region can be chosen, and more than one of them, depends on the plan of the account.
        type: list
        elements: str
        choices: ['as', 'eu', 'na', 'oc']
        required: false
        version_added: '11.0.0'
    response_time_threshold:
        description:
            - Response time from which on UptimeRobot alerts about a slow response, in milliseconds from C(1) to C(60000). It applies to every region of the monitor.
            - C(auto) lets UptimeRobot learn the threshold from the response times of the monitor, which takes 7 days on a monitor without history. C(off) or C(0) removes it. A monitor is created without a threshold unless told otherwise.
        type: str
        required: false
        version_added: '11.0.0'
    custom_fields:
        description:
            - Key-value metadata of the monitor, at most 20 keys. The fields are replaced as a whole; pass an empty dict to remove all of them. Needs a paid plan.
        type: dict
        required: false
        version_added: '11.0.0'
    tags:
        description:
            - Tags of the monitor. UptimeRobot creates a missing tag. The list is replaced on every run; pass an empty list to remove all tags.
        type: list
        elements: str
        required: false
        version_added: '11.0.0'
    group:
        description:
            - Name of an existing monitor group to put the monitor into. An empty string takes it out of its group. An unknown name fails the task.
        type: str
        required: false
        version_added: '11.0.0'
    alert_contacts:
        description:
            - Alert contacts to attach to the monitor. Each item references an existing alert contact, either by its friendly name as a string, or as a dict with the keys below. The list is replaced on every run; pass an empty list to detach all contacts. A monitor is created without contacts unless told otherwise.
            - Dict key C(friendly_name) is the friendly name of an existing alert contact, required if C(id) is not given. An unknown name fails the play.
            - Dict key C(id) is the numeric ID of an existing alert contact and takes precedence over C(friendly_name).
            - Dict keys C(threshold) and C(recurrence) override I(alert_threshold) and I(alert_recurrence) for this contact.
        type: list
        elements: raw
        required: false
    alert_recurrence:
        description:
            - Re-alert interval in minutes for all I(alert_contacts) that do not set their own C(recurrence). C(0), the default, disables re-alerting.
        type: int
        required: false
    alert_threshold:
        description:
            - Alert delay in minutes for all I(alert_contacts) that do not set their own C(threshold). C(0), the default, means alert immediately.
        type: int
        required: false
    mwindows:
        description:
            - Maintenance windows to attach to the monitor. Each item references an existing maintenance window. The list is replaced on every run; pass an empty list to detach all windows.
            - An item is either the friendly name of a maintenance window, or a dict with I(id) or I(friendly_name). A name is resolved against the maintenance windows of the account; an unknown name fails the play. I(id) takes precedence over I(friendly_name) when both are set.
        type: list
        elements: raw
        required: false
"""


EXAMPLES = r"""
# 1) Create-or-update a simple HTTPS monitor. Idempotent: re-running with the
#    same values reports `changed=false`.
- name: 'Manage a simple HTTPS monitor'
  linuxfabrik.lfops.uptimerobot_monitor:
    api_key: '{{ uptimerobot__api_key }}'
    friendly_name: '001 www.example.com/index.php/login'
    url: 'https://www.example.com/index.php/login'
    type: 'http'
    interval: 120
    http_method: 'get'
    alert_contacts:
      - 'monitoring@example.com'
    alert_threshold: 1
    mwindows:
      - 'weekly mon 03:30-05:30'
    state: 'present'

# 2) Keyword monitor: alert if the page does NOT contain "OK" (case-insensitive).
- name: 'Keyword-monitor a healthcheck endpoint'
  linuxfabrik.lfops.uptimerobot_monitor:
    friendly_name: '001 healthcheck.example.com'
    url: 'https://healthcheck.example.com/status'
    type: 'keyw'
    keyword_type: 'notex'
    keyword_case_type: 'ci'
    keyword_value: 'OK'
    interval: 60
    alert_contacts:
      - friendly_name: 'monitoring@example.com'
        threshold: 1
        recurrence: 0
    state: 'present'

# 3) Protected area: only the Basic Auth prompt (401) counts as up, a 200
#    would mean the area is publicly readable.
- name: 'Expect a Basic Auth prompt'
  linuxfabrik.lfops.uptimerobot_monitor:
    friendly_name: '001 protected.example.com'
    url: 'https://protected.example.com'
    type: 'http'
    accepted_statuscodes:
      - '401'
    state: 'present'

# 4) Check from Europe only, over IPv4, and alert if an answer takes longer
#    than two seconds.
- name: 'Monitor from Europe'
  linuxfabrik.lfops.uptimerobot_monitor:
    friendly_name: '001 intranet.example.com'
    url: 'https://intranet.example.com'
    type: 'http'
    regions:
      - 'eu'
    ip_version: 'ipv4'
    response_time_threshold: 2000
    state: 'present'

# 5) Pause / resume a monitor. The API key is taken from the environment.
- name: 'Pause a monitor before a deployment'
  linuxfabrik.lfops.uptimerobot_monitor:
    friendly_name: '001 www.example.com/index.php/login'
    status: 'paused'
    state: 'present'
  environment:
    UPTIMEROBOT_API_KEY: '{{ uptimerobot__api_key }}'

- name: 'Resume the monitor after the deployment'
  linuxfabrik.lfops.uptimerobot_monitor:
    friendly_name: '001 www.example.com/index.php/login'
    status: 'up'
    state: 'present'

# 6) Bulk-pause every monitor of a given prefix (e.g. before a deployment
#    that would otherwise trigger spurious down-alerts):
- name: 'Inventory monitors to pause'
  linuxfabrik.lfops.uptimerobot_monitor_info:
    search: '001 '
  register: 'ur_to_pause'

- name: 'Pause them all'
  linuxfabrik.lfops.uptimerobot_monitor:
    friendly_name: '{{ item.friendly_name }}'
    status: 'paused'
    state: 'present'
  loop: '{{ ur_to_pause.monitors }}'
  loop_control:
    label: '{{ item.friendly_name }}'

# 7) Delete a stale monitor.
- name: 'Delete a monitor'
  linuxfabrik.lfops.uptimerobot_monitor:
    friendly_name: 'old-monitor'
    state: 'absent'

# Debugging hints:
#   * Tail per-call syslog: `journalctl --identifier ansible-uptimerobot_monitor --follow`
#   * Inspect the structured operation summary: `register: r` + `debug var=r.debug`.
#   * Use `--check --diff` to preview create/update/delete without API writes.
"""


RETURN = r"""
monitor:
    description:
        - The monitor after the run, with the names and values of the module options. On delete, its last known state.
        - Empty dict when there was nothing to delete (state=absent and monitor not present).
        - In check mode, a preview of what the run would have written.
        - The HTTP password is never part of it.
    type: dict
    returned: always
    sample:
        id: 794294
        friendly_name: '001 www.example.com/index.php/login'
        url: 'https://www.example.com/index.php/login'
        type: 'http'
        interval: 120
        status: 'up'
        heartbeat_url: null
debug:
    description: Diagnostic information about the operation (one of C(create), C(update), C(delete), C(noop), each optionally suffixed with C( (check_mode))). Stable enough to assert against, not stable enough to be load-bearing.
    type: dict
    returned: always
    sample:
        operation: 'update'
        friendly_name: '001 www.example.com/index.php/login'
        monitor_id: 794294
        diff_fields: ['interval']
"""


import json

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.linuxfabrik.lfops.plugins.module_utils import uptimerobot as ur

# Options that are compared and sent as they are, with their v3 name.
_PLAIN_FIELDS = {
    'custom_fields': 'customFields',
    'domain_expiration_reminder': 'domainExpirationReminder',
    'follow_redirects': 'followRedirections',
    'grace_period': 'gracePeriod',
    'http_username': 'httpUsername',
    'interval': 'interval',
    'keyword_value': 'keywordValue',
    'port': 'port',
    'ssl_expiration_reminder': 'sslExpirationReminder',
    'timeout': 'timeout',
    'url': 'url',
}
# Options that are part of `config`, with their v3 name.
_CONFIG_FIELDS = {
    'application_error_retries': 'applicationErrorRetries',
    'ip_version': 'ipVersion',
    'ssl_expiration_period_days': 'sslExpirationPeriodDays',
}
_HIDDEN = '(hidden)'


def _apply_sub_type_port(desired, sub_type):
    """Add the port a `sub_type` preset stands for, unless `port` is set.

    UptimeRobot only stores the port, so a preset takes effect and compares
    through its port.
    """
    preset_port = ur.MONITOR_SUB_TYPE_PORT.get(sub_type)
    if preset_port is not None and 'port' not in desired:
        desired['port'] = preset_port
    return desired


def _resolve_mwindows(module, api_key, items):
    """Resolve the user-supplied list of maintenance windows to sorted IDs."""
    wanted = []
    for item in items:
        if isinstance(item, dict):
            wanted.append((item.get('id'), item.get('friendly_name')))
        else:
            wanted.append((None, str(item)))

    by_name = {}
    if any(wid is None for wid, _name in wanted):
        success, mwindows = ur.get_mwindows(module, api_key)
        if not success:
            module.fail_json(msg=f'Could not list maintenance windows: {mwindows}')
        by_name = {m.get('friendly_name'): m for m in mwindows}

    ids = []
    for wid, name in wanted:
        if wid is None:
            if name not in by_name:
                module.fail_json(
                    msg=f'Maintenance window {name!r} not found on UptimeRobot'
                )
            wid = by_name[name]['id']
        ids.append(int(wid))
    return sorted(set(ids))


def _resolve_group(module, api_key, name):
    """Resolve the name of a monitor group to its ID. '' stands for no group."""
    if not name:
        return 0
    success, groups = ur.get_monitor_groups(module, api_key)
    if not success:
        module.fail_json(msg=f'Could not list monitor groups: {groups}')
    for group in groups:
        if group.get('name') == name:
            return int(group['id'])
    known = ', '.join(sorted(repr(g.get('name')) for g in groups)) or 'none'
    module.fail_json(
        msg=f'Monitor group {name!r} not found on UptimeRobot. Known groups: {known}'
    )


def _expand_statuscodes(items, strict=True):
    """Return the set of status codes UptimeRobot knows that `items` cover.

    An item is a code ('401'), an inclusive range ('200-299') or a class
    ('2xx'). With `strict`, an item that is malformed or covers no known code
    raises ValueError; without, it is skipped (for what the API reports).
    """
    codes = set()
    for item in items:
        text = str(item).strip().lower()
        if len(text) == 3 and text[0].isdigit() and text.endswith('xx'):
            low = int(text[0]) * 100
            high = low + 99
        else:
            bounds = [bound.strip() for bound in text.split('-')]
            if len(bounds) > 2 or not all(bound.isdigit() for bound in bounds):
                if strict:
                    raise ValueError(
                        f'{item!r} is neither a status code, a range nor a class'
                    )
                continue
            low, high = int(bounds[0]), int(bounds[-1])
        matches = [code for code in ur.HTTP_STATUS_CODES if low <= code <= high]
        if not matches and strict:
            raise ValueError(f'UptimeRobot knows no status code matching {item!r}')
        codes.update(matches)
    if not codes and strict:
        raise ValueError('the list is empty')
    return codes


def _statuscodes_wire(codes):
    """Return `codes` the way v3 takes them: a class that is covered by all of
    its known codes as '2xx', any other code on its own, sorted.
    """
    wire = []
    for klass in sorted({code // 100 for code in ur.HTTP_STATUS_CODES}):
        known = [code for code in ur.HTTP_STATUS_CODES if code // 100 == klass]
        if all(code in codes for code in known):
            wire.append(f'{klass}xx')
        else:
            wire.extend(str(code) for code in known if code in codes)
    return wire


def _normalize_custom_http_headers(value):
    """Return the headers as a dict. `value` is a dict or a JSON object string.

    Raises ValueError if `value` is neither.
    """
    if value is None or value == '':
        return {}
    if not isinstance(value, dict):
        try:
            value = json.loads(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f'not valid JSON ({exc})') from None
        if not isinstance(value, dict):
            raise ValueError('not a JSON object')
    return {str(name): str(content) for name, content in value.items()}


def _post_value_wire(value):
    """What is sent as `postValueData`: the object or array a JSON string
    holds, and any other string as it is.
    """
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return value
    return parsed if isinstance(parsed, (dict, list)) else value


def _post_value_key(value):
    """The form `post_value` is compared in, see `monitor_from_v3()`."""
    wire = _post_value_wire(value)
    if isinstance(wire, (dict, list)):
        return json.dumps(wire, sort_keys=True)
    return wire


def _response_time_threshold(value):
    """Return `value` as 'auto', 'off' or the milliseconds as a string, the
    form of `ur.monitor_from_v3()`. Raises ValueError for anything else.
    """
    text = str(value).strip().lower()
    if text in ('auto', 'off'):
        return text
    if not text.isdigit() or int(text) > 60000:
        raise ValueError(
            f"{value!r} is neither 'auto', 'off' nor milliseconds from 0 to 60000"
        )
    return str(int(text)) if int(text) else 'off'


def _desired(module, api_key):
    """Collect the options the user set, in the form they are compared in
    (the one of `ur.monitor_from_v3()`).
    """
    params = module.params
    desired = {}
    for field in (
        *sorted(_PLAIN_FIELDS),
        'application_error_retries',
        'http_auth_type',
        'http_method',
        'http_password',
        'ignore_ssl_errors',
        'ip_version',
        'keyword_case_type',
        'keyword_type',
        'port_alert_condition',
        'post_type',
        'status',
    ):
        value = params.get(field)
        if value is not None and value != '':
            desired[field] = value
    _apply_sub_type_port(desired, params.get('sub_type'))
    if 'custom_fields' in desired:
        desired['custom_fields'] = {
            str(name): str(content)
            for name, content in desired['custom_fields'].items()
        }
    if params.get('regions') is not None:
        if not params['regions']:
            module.fail_json(msg='`regions` needs at least one region.')
        desired['regions'] = sorted(set(params['regions']))
    if params.get('response_time_threshold') not in (None, ''):
        try:
            desired['response_time_threshold'] = _response_time_threshold(
                params['response_time_threshold']
            )
        except ValueError as exc:
            module.fail_json(msg=f'Invalid `response_time_threshold`: {exc}')
    if params.get('ssl_expiration_period_days') is not None:
        desired['ssl_expiration_period_days'] = sorted(
            set(params['ssl_expiration_period_days'])
        )
    if params.get('post_value') not in (None, ''):
        desired['post_value'] = _post_value_key(params['post_value'])
    if params.get('custom_http_headers') is not None:
        try:
            desired['custom_http_headers'] = _normalize_custom_http_headers(
                params['custom_http_headers']
            )
        except ValueError as exc:
            module.fail_json(
                msg=f'`custom_http_headers` must be a dict or a JSON object: {exc}'
            )
    if params.get('accepted_statuscodes') is not None:
        try:
            desired['accepted_statuscodes'] = _statuscodes_wire(
                _expand_statuscodes(params['accepted_statuscodes'])
            )
        except ValueError as exc:
            module.fail_json(msg=f'Invalid `accepted_statuscodes`: {exc}')
    if params.get('tags') is not None:
        desired['tags'] = sorted(set(params['tags']))
    if params.get('group') is not None:
        desired['group_id'] = _resolve_group(module, api_key, params['group'])
    if params.get('alert_contacts') is not None:
        desired['alert_contacts'] = sorted(
            ur.resolve_alert_contacts(
                module,
                api_key,
                params['alert_contacts'],
                default_threshold=params.get('alert_threshold') or 0,
                default_recurrence=params.get('alert_recurrence') or 0,
            ),
            key=lambda contact: contact['id'],
        )
    if params.get('mwindows') is not None:
        desired['mwindows'] = _resolve_mwindows(module, api_key, params['mwindows'])
    return desired


def _changes(current, desired, api_key):
    """Return {field: (before, after)} for every desired field that differs
    from the monitor. Both values are fit for a diff: no password in them.
    """
    changes = {}
    for field, want in desired.items():
        if field == 'http_password':
            if ur.password_digest(want, api_key) != current.get('http_password_digest'):
                changes[field] = (_HIDDEN, f'{_HIDDEN[:-1]}, changed)')
            continue
        have = current.get(field)
        if field == 'url' and current.get('type') == 'beat':
            # the URL of a heartbeat monitor is its token, given by UptimeRobot
            continue
        if field == 'status':
            have = 'paused' if have == 'paused' else 'up'
        if field == 'accepted_statuscodes':
            if _expand_statuscodes(have or [], strict=False) != _expand_statuscodes(
                want
            ):
                changes[field] = (have, want)
            continue
        if have != want:
            changes[field] = (have, want)
    return changes


def _body(desired):
    """Translate desired fields into the body of a v3 create or update call.
    `status` is not part of it, see `ur.pause_monitor()`.
    """
    body = {}
    for field, value in desired.items():
        if field in _PLAIN_FIELDS:
            body[_PLAIN_FIELDS[field]] = value
        elif field in _CONFIG_FIELDS:
            if field == 'ip_version':
                value = ur.IP_VERSION_V3[value]
            # null removes a setting, see "Monitors (v3)"
            body.setdefault('config', {})[_CONFIG_FIELDS[field]] = (
                None if value == [] else value
            )
        elif field == 'accepted_statuscodes':
            body['successHttpResponseCodes'] = value
        elif field == 'alert_contacts':
            body['assignedAlertContacts'] = [
                {
                    'alertContactId': contact['id'],
                    'threshold': contact['threshold'],
                    'recurrence': contact['recurrence'],
                }
                for contact in value
            ]
        elif field == 'custom_http_headers':
            body['customHttpHeaders'] = value
        elif field == 'group_id':
            body['groupId'] = value
        elif field == 'http_auth_type':
            body['authType'] = ur.HTTP_AUTH_TYPE_V3[value]
        elif field == 'http_method':
            body['httpMethodType'] = value.upper()
        elif field == 'http_password':
            body['httpPassword'] = value
        elif field == 'ignore_ssl_errors':
            body['checkSSLErrors'] = not value
        elif field == 'keyword_case_type':
            body['keywordCaseType'] = 1 if value == 'ci' else 0
        elif field == 'keyword_type':
            body['keywordType'] = ur.KEYWORD_TYPE_V3[value]
        elif field == 'mwindows':
            body['maintenanceWindowsIds'] = value
        elif field == 'port_alert_condition':
            body['portAlertCondition'] = value.upper()
        elif field == 'post_type':
            body['postValueType'] = ur.POST_TYPE_V3[value]
        elif field == 'post_value':
            body['postValueData'] = _post_value_wire(value)
        elif field == 'regions':
            body['regionData'] = {'REGION': value}
        elif field == 'response_time_threshold':
            if value in ('auto', 'off'):
                body['responseTimeThresholdMode'] = value
            else:
                body['responseTimeThreshold'] = int(value)
                body['responseTimeThresholdMode'] = 'manual'
        elif field == 'tags':
            body['tagNames'] = value
    return body


def _create_body(module, friendly_name, desired):
    """The body that creates the monitor, with what v3 insists on filled in."""
    monitor_type = module.params.get('type')
    if not monitor_type:
        module.fail_json(msg='`type` is required when creating a new monitor.')
    wanted = dict(desired)
    wanted.setdefault('interval', 300)
    # without the key, the contacts are not ours to predict
    wanted.setdefault('alert_contacts', [])
    if monitor_type == 'beat':
        wanted.pop('url', None)
    else:
        if not wanted.get('url'):
            module.fail_json(msg='`url` is required when creating a new monitor.')
        wanted.setdefault('timeout', 30)
    if monitor_type == 'keyw':
        for field in ('keyword_type', 'keyword_value'):
            if field not in wanted:
                module.fail_json(
                    msg=f'`{field}` is required when creating a keyword monitor.'
                )
        wanted.setdefault('keyword_case_type', 'cs')
    if monitor_type == 'port' and 'port' not in wanted:
        module.fail_json(
            msg='`port`, or a `sub_type` that stands for one, is required when '
            'creating a port monitor.'
        )
    body = _body(wanted)
    # a new monitor has no setting to remove, and a null in `config` breaks
    # the account on create, see "Monitors (v3)"
    config = {k: v for k, v in body.pop('config', {}).items() if v is not None}
    if config:
        body['config'] = config
    body['friendlyName'] = friendly_name
    body['type'] = ur.MONITOR_TYPE_V3[monitor_type]
    return body


def _readable(monitor):
    """The monitor as it is returned: without the digest of its password."""
    return {k: v for k, v in (monitor or {}).items() if k != 'http_password_digest'}


def _preview(desired):
    preview = {k: v for k, v in desired.items() if k != 'http_password'}
    if 'http_password' in desired:
        preview['http_password'] = _HIDDEN
    return preview


def main():
    argument_spec = dict(
        api_key=dict(type='str', required=False, no_log=True),
        api_key_file=dict(type='str', required=False, default='~/.uptimerobot'),
        friendly_name=dict(type='str', required=True),
        state=dict(type='str', choices=['absent', 'present'], default='present'),
        url=dict(type='str'),
        type=dict(type='str', choices=sorted(ur.MONITOR_TYPE_V3)),
        sub_type=dict(
            type='str',
            choices=['custom', 'ftp', 'http', 'https', 'imap', 'pop3', 'smtp'],
        ),
        port=dict(type='int'),
        keyword_type=dict(type='str', choices=sorted(ur.KEYWORD_TYPE_V3)),
        keyword_case_type=dict(type='str', choices=['ci', 'cs']),
        keyword_value=dict(type='str'),
        interval=dict(type='int'),
        timeout=dict(type='int'),
        grace_period=dict(type='int'),
        status=dict(type='str', choices=['paused', 'up']),
        http_username=dict(type='str'),
        http_password=dict(type='str', no_log=True),
        http_auth_type=dict(type='str', choices=sorted(ur.HTTP_AUTH_TYPE_V3)),
        http_method=dict(type='str', choices=list(ur.HTTP_METHODS_V3)),
        post_type=dict(type='str', choices=sorted(ur.POST_TYPE_V3)),
        post_value=dict(type='str'),
        accepted_statuscodes=dict(type='list', elements='str'),
        alert_recurrence=dict(type='int'),
        alert_threshold=dict(type='int'),
        custom_http_headers=dict(type='raw'),
        ignore_ssl_errors=dict(type='bool'),
        ssl_expiration_reminder=dict(type='bool'),
        domain_expiration_reminder=dict(type='bool'),
        follow_redirects=dict(type='bool'),
        ssl_expiration_period_days=dict(type='list', elements='int'),
        application_error_retries=dict(type='int'),
        ip_version=dict(type='str', choices=sorted(ur.IP_VERSION_V3)),
        port_alert_condition=dict(
            type='str', choices=list(ur.PORT_ALERT_CONDITIONS_V3)
        ),
        regions=dict(type='list', elements='str', choices=list(ur.REGIONS_V3)),
        response_time_threshold=dict(type='str'),
        custom_fields=dict(type='dict'),
        tags=dict(type='list', elements='str'),
        group=dict(type='str'),
        alert_contacts=dict(type='list', elements='raw'),
        mwindows=dict(type='list', elements='raw'),
    )

    module = AnsibleModule(argument_spec=argument_spec, supports_check_mode=True)

    api_key = ur.resolve_api_key(
        module, module.params.get('api_key'), module.params.get('api_key_file')
    )
    friendly_name = module.params['friendly_name']
    state = module.params['state']

    module.log(f'uptimerobot_monitor: looking up friendly_name={friendly_name!r}')

    # Step 1: locate the monitor by friendly_name.
    success, monitors = ur.list_monitors(module, api_key)
    if not success:
        module.fail_json(msg=f'Could not list monitors: {monitors}')
    current = ur.find_by_friendly_name(monitors, friendly_name)
    module.log(
        f'uptimerobot_monitor: existing={bool(current)} (out of {len(monitors)} monitors on the account)'
    )

    # --- absent -------------------------------------------------------------
    if state == 'absent':
        if current is None:
            module.exit_json(
                changed=False,
                monitor={},
                debug={
                    'operation': 'noop',
                    'reason': 'monitor not present',
                    'friendly_name': friendly_name,
                },
            )
        delete_diff = {
            'before': {
                'friendly_name': current.get('friendly_name'),
                'id': current.get('id'),
                'url': current.get('url'),
            },
            'after': {},
        }
        operation = 'delete'
        if module.check_mode:
            operation += ' (check_mode)'
        else:
            module.log(
                f'uptimerobot_monitor: deleting id={current["id"]} friendly_name={friendly_name!r}'
            )
            success, result = ur.delete_monitor(module, api_key, current['id'])
            if not success:
                module.fail_json(
                    msg=f'Could not delete monitor {friendly_name!r}: {result}'
                )
        module.exit_json(
            changed=True,
            monitor=_readable(current),
            diff=delete_diff,
            debug={
                'operation': operation,
                'friendly_name': friendly_name,
                'monitor_id': current['id'],
            },
        )

    # Step 2: what the user asked for (only the options actually set).
    desired = _desired(module, api_key)

    # --- present, create ----------------------------------------------------
    if current is None:
        body = _create_body(module, friendly_name, desired)
        paused = desired.get('status') == 'paused'
        preview = dict(
            _preview(desired),
            friendly_name=friendly_name,
            type=module.params['type'],
        )
        create_diff = {'before': {}, 'after': preview}
        debug = {
            'operation': 'create',
            'friendly_name': friendly_name,
            'sent_keys': sorted(body),
        }
        if module.check_mode:
            debug['operation'] += ' (check_mode)'
            module.exit_json(
                changed=True, monitor=preview, diff=create_diff, debug=debug
            )
        module.log(
            f'uptimerobot_monitor: creating friendly_name={friendly_name!r} sent_keys={sorted(body)}'
        )
        success, result = ur.create_monitor(module, api_key, body)
        if not success:
            module.fail_json(
                msg=f'Could not create monitor {friendly_name!r}: {result}'
            )
        if paused:
            success, paused_result = ur.pause_monitor(
                module, api_key, result['id'], True
            )
            if not success:
                module.fail_json(
                    msg=f'Created monitor {friendly_name!r}, but could not pause '
                    f'it: {paused_result}'
                )
            result = paused_result
        module.exit_json(
            changed=True, monitor=_readable(result), diff=create_diff, debug=debug
        )

    # --- present, update ----------------------------------------------------
    changes = _changes(current, desired, api_key)
    if not changes:
        module.log(f'uptimerobot_monitor: id={current["id"]} no diff -> changed=false')
        module.exit_json(
            changed=False,
            monitor=_readable(current),
            debug={
                'operation': 'noop',
                'reason': 'no diff',
                'friendly_name': friendly_name,
                'monitor_id': current['id'],
            },
        )

    module.log(f'uptimerobot_monitor: id={current["id"]} diff_fields={sorted(changes)}')
    update_diff = {
        'before': {field: pair[0] for field, pair in changes.items()},
        'after': {field: pair[1] for field, pair in changes.items()},
    }
    debug = {
        'operation': 'update',
        'friendly_name': friendly_name,
        'monitor_id': current['id'],
        'diff_fields': sorted(changes),
    }

    if module.check_mode:
        debug['operation'] += ' (check_mode)'
        preview = _readable(current)
        preview.update(update_diff['after'])
        module.exit_json(changed=True, monitor=preview, diff=update_diff, debug=debug)

    result = current
    if set(changes) - {'status'}:
        # Everything the user set goes along, not only what differs: options
        # such as the credentials or the keyword settings belong together.
        wanted = dict(desired)
        if current.get('type') == 'beat':
            wanted.pop('url', None)
        if 'response_time_threshold' not in changes:
            # not verified whether a repeated `auto` restarts the learning
            wanted.pop('response_time_threshold', None)
        success, result = ur.update_monitor(
            module, api_key, current['id'], _body(wanted)
        )
        if not success:
            module.fail_json(msg=f'Could not edit monitor {friendly_name!r}: {result}')
    if 'status' in changes:
        success, result = ur.pause_monitor(
            module, api_key, current['id'], desired['status'] == 'paused'
        )
        if not success:
            action = 'pause' if desired['status'] == 'paused' else 'resume'
            module.fail_json(
                msg=f'Could not {action} monitor {friendly_name!r}: {result}'
            )
    module.exit_json(
        changed=True, monitor=_readable(result), diff=update_diff, debug=debug
    )


if __name__ == '__main__':
    main()
