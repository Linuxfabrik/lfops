#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Shared client for the UptimeRobot API v3 used by the
linuxfabrik.lfops.uptimerobot_* modules.

The API takes JSON and the API key as a bearer token, and is described at
https://cdn.uptimerobot.com/api/openapi.yaml. All knowledge about it is local
to this file: the modules work with the names and values of their options.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import hashlib
import html
import json
import os
import random
import time
from urllib.parse import quote

from ansible.module_utils.urls import fetch_url

API_BASE_V3 = 'https://api.uptimerobot.com/v3/'
ENV_API_KEY = 'UPTIMEROBOT_API_KEY'
DEFAULT_API_KEY_FILE = '~/.uptimerobot'

# When the API returns 429 (rate limit), wait this many seconds and retry once.
DEFAULT_RATE_LIMIT_RETRY_SECONDS = 10

# --- Read-side response cache ------------------------------------------------
# A single Ansible play that loops uptimerobot_monitor over N items would
# otherwise list the monitors, alert contacts and maintenance windows N times
# each. Those lists are kept on disk for a short time, so the work per item is
# a cache hit and a comparison. A write drops the lists it touches; everything
# else is read from the API again after CACHE_TTL_SECONDS.
CACHE_TTL_SECONDS = 60
CACHE_DIR = os.path.join(os.path.expanduser('~/.cache'), 'ansible-uptimerobot')

# --- Values shared by the modules ---------------------------------------------

# The port a `sub_type` preset of a port monitor stands for. UptimeRobot itself
# only stores the port.
MONITOR_SUB_TYPE_PORT = {
    'http': 80,
    'https': 443,
    'ftp': 21,
    'smtp': 25,
    'pop3': 110,
    'imap': 143,
}
# The HTTP status codes UptimeRobot knows. v3 takes none but these in
# `successHttpResponseCodes` (besides whole classes such as `2xx`). Verified
# against the UptimeRobot API v3 on 2026-12-13.
HTTP_STATUS_CODES = (
    200, 201, 202, 203, 204, 205, 206, 207, 208, 226,
    300, 301, 302, 303, 304, 305, 306, 307, 308,
    400, 401, 402, 403, 404, 405, 406, 407, 408, 409, 410, 411, 412, 413, 414,
    415, 416, 417, 418, 421, 422, 423, 424, 426, 428, 429, 430, 431, 440, 449,
    450, 451, 494, 495, 496, 497, 499,
    500, 501, 502, 503, 504, 505, 508, 509, 510, 511, 520, 521, 522, 523, 524,
    525, 526, 527, 530, 598, 599,
)  # fmt: skip
MWINDOW_DAY = {
    'mon': 1,
    'tue': 2,
    'wed': 3,
    'thu': 4,
    'fri': 5,
    'sat': 6,
    'sun': 7,
}

# --- Auth --------------------------------------------------------------------


def resolve_api_key(module, api_key, api_key_file):
    """Resolve API key in this order:
    1. `api_key` module argument (if non-empty),
    2. `api_key_file` (if set and readable; also tries DEFAULT_API_KEY_FILE),
    3. ENV_API_KEY environment variable.

    Calls `module.fail_json` if nothing yielded a key.
    """
    if api_key:
        module.log('uptimerobot: api_key resolved from module argument')
        return api_key

    candidates = []
    if api_key_file:
        candidates.append(os.path.expanduser(api_key_file))
    else:
        candidates.append(os.path.expanduser(DEFAULT_API_KEY_FILE))

    for path in candidates:
        try:
            with open(path) as fh:
                value = fh.read().strip()
                if value:
                    module.log(f'uptimerobot: api_key resolved from file {path}')
                    return value
        except OSError:
            pass

    env = os.environ.get(ENV_API_KEY, '').strip()
    if env:
        module.log(f'uptimerobot: api_key resolved from env {ENV_API_KEY}')
        return env

    module.fail_json(
        msg=(
            'No UptimeRobot API key found. Provide one via the `api_key` parameter, '
            f'an `api_key_file` (default: {DEFAULT_API_KEY_FILE}), or the {ENV_API_KEY} '
            'environment variable.'
        )
    )


# --- Core HTTP ---------------------------------------------------------------


# Keys we never want to leak into module.log() output.
_SENSITIVE_KEYS = frozenset(('api_key', 'httpPassword', 'password'))


def _safe_keys(params):
    """Return a sorted list of params keys with sensitive values masked.

    Used for module.log() so we can see which fields a call is sending
    without leaking secrets to syslog.
    """
    return sorted(f'{k}=<redacted>' if k in _SENSITIVE_KEYS else k for k in params)


def _cache_key(endpoint, api_key, params):
    """Stable hash of endpoint + api_key + params; truncated for filename use."""
    serialized = json.dumps(params or {}, sort_keys=True, default=str)
    blob = f'{endpoint}|{api_key}|{serialized}'
    return hashlib.sha256(blob.encode('utf-8')).hexdigest()[:16]


def _cache_path(endpoint, api_key, params):
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
    except OSError:
        return None
    return os.path.join(
        CACHE_DIR,
        f'{endpoint}-{_cache_key(endpoint, api_key, params)}.json',
    )


def _cache_read(endpoint, api_key, params):
    path = _cache_path(endpoint, api_key, params)
    if not path:
        return None
    try:
        st = os.stat(path)
    except OSError:
        return None
    if time.time() - st.st_mtime > CACHE_TTL_SECONDS:
        return None
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _cache_write(endpoint, api_key, params, data):
    path = _cache_path(endpoint, api_key, params)
    if not path:
        return
    try:
        with open(path, 'w') as fh:
            json.dump(data, fh)
        # Tighten permissions: cache contains the full UR resource list which
        # is otherwise behind an API key.
        os.chmod(path, 0o600)
    except OSError:
        pass


def _cache_invalidate(endpoint):
    """Drop every cached response file for `endpoint` (across all api keys /
    param combinations). Cheap glob-style cleanup; the matching read endpoint
    will repopulate on the next call.
    """
    try:
        for fname in os.listdir(CACHE_DIR):
            if fname.startswith(endpoint + '-') and fname.endswith('.json'):
                try:
                    os.remove(os.path.join(CACHE_DIR, fname))
                except OSError:
                    pass
    except OSError:
        pass


def _error_from_info(info):
    """The reason UptimeRobot gives for a rejected request.

    fetch_url() puts the HTTP reason phrase ("Bad Request") into `msg` and the
    response body into `body`. The body is what names the cause, as JSON:
    an object with a `message` (a string or a list of strings). Fall back to the
    raw body, then to the reason phrase.
    """
    body = info.get('body') or b''
    if isinstance(body, bytes):
        body = body.decode('utf-8', errors='replace')
    try:
        payload = json.loads(body)
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        message = payload.get('message')
        if isinstance(message, list):
            return '; '.join(str(m) for m in message)
        if message:
            return str(message)
    return body.strip()[:500] or info.get('msg') or ''


# What `fetch_url()` told about the last v3 call (status and response headers).
_LAST_V3_INFO = {}


def _request_v3(module, api_key, method, path, payload):
    """Send one JSON request to the v3 API and return (success, result).

    The API key goes along as a bearer token. No pagination and no cache
    here, see `_list_v3()` and the callers.
    Retries once on HTTP 429.
    """
    # a `nextLink` of a paginated v3 response is already a full URL
    url = path if path.startswith('https://') else API_BASE_V3 + path
    headers = {
        'Accept': 'application/json',
        'Authorization': f'Bearer {api_key}',
        'Content-Type': 'application/json',
    }
    data = json.dumps(payload).encode('utf-8') if payload is not None else None
    module.log(f'uptimerobot: {method} v3/{path} keys={_safe_keys(payload or {})}')
    resp, info = fetch_url(
        module, url, data=data, headers=headers, method=method, timeout=20
    )
    status = info.get('status', -1)
    if status == 429:
        sleep_for = min(
            int(info.get('retry-after') or DEFAULT_RATE_LIMIT_RETRY_SECONDS), 60
        )
        module.warn(
            f'uptimerobot: rate limited on v3/{path} (HTTP 429); sleeping {sleep_for}s and retrying once',
        )
        time.sleep(sleep_for)
        resp, info = fetch_url(
            module, url, data=data, headers=headers, method=method, timeout=20
        )
        status = info.get('status', -1)
    _LAST_V3_INFO.clear()
    _LAST_V3_INFO.update(info)
    if status < 200 or status >= 300:
        module.log(f'uptimerobot: {method} v3/{path} -> HTTP {status}')
        return False, f'HTTP {status} from {url}: {_error_from_info(info)}'
    try:
        body = resp.read().decode('utf-8')
        # DELETE /monitors/{id} answers 200 without a body
        return True, json.loads(body) if body.strip() else None
    except (ValueError, AttributeError) as exc:
        return False, f'Could not parse JSON from {url}: {exc}'


# --- Monitors (v3) -----------------------------------------------------------
# Verified against the UptimeRobot API v3 on 2026-12-13:
# * POST /monitors needs `interval`, and `timeout` for every type but
#   HEARTBEAT. An unknown body field is answered with HTTP 400.
# * The type of a monitor cannot be changed.
# * Pausing and resuming are separate calls (POST /monitors/{id}/pause and
#   /start, both idempotent), not a field of the monitor.
# * `successHttpResponseCodes` takes strings, either a code UptimeRobot knows
#   (HTTP_STATUS_CODES) or a class such as `2xx`, and returns them as sent. A
#   range such as `200-204`, an unknown code or an empty list is not rejected,
#   the monitor silently falls back to `2xx` and `3xx`.
# * `httpPassword` comes back in clear text. `authType` reads HTTP_BASIC on
#   a monitor without credentials.
# * `postValueData` comes back as an object if it was sent as an object or as
#   a JSON string, and as a string otherwise.
# * `tagNames` creates missing tags and replaces the list; tags keep their
#   case. `groupId` 0 stands for no group.
# * Monitors created long ago can report `=` in `friendlyName` and `url` as
#   `&#061;`.
# * DELETE /monitors/{id} answers 200 without a body.
# * GET /monitors is answered from a cache for 60 seconds (`x-cache: HIT`),
#   so it misses a monitor created in the meantime and still shows a deleted
#   one. The cache is keyed by the query parameters the API knows: another
#   `limit` gets a fresh answer, an unknown parameter or `Cache-Control:
#   no-cache` does not. A cached answer carries the header `x-cache: HIT`, a
#   fresh one `x-cache: MISS`. GET /monitors/{id} is not cached.
#
# Verified against the UptimeRobot API v3 on 2026-12-28:
# * `regionData` takes `{'REGION': [...]}` on create and update and comes back
#   as `regionalData`, with `MANUAL_SELECTED: true`. A monitor created without
#   it runs from a region UptimeRobot picks (`MANUAL_SELECTED: false`). An
#   update that sends `MANUAL_SELECTED: false` is answered with 200 and keeps
#   the region. Another PATCH leaves the region alone.
# * `responseTimeThreshold` is write-only and always reads 0. The value comes
#   back per region in `regionalData.THRESHOLD`, with
#   `responseTimeThresholdMode: manual`. 0 or the mode `off` removes it, and
#   the mode `manual` without a value on a monitor that has none stays `off`.
#   A region that is taken away takes its threshold along.
# * `config` is merged key by key on update: a key that is not sent stays, null
#   removes it. No setting at all reads as null or {}. A key that does not fit
#   the type of the monitor is answered with HTTP 400.
# * A null in `config` on create is answered with HTTP 500 and still leaves a
#   monitor behind. As long as it exists, every list that includes it and GET
#   on the monitor itself answer HTTP 500. DELETE on its ID works.
# * Of the keys of `config`, `applicationErrorRetries` (0 to 3), `ipVersion`
#   and `sslExpirationPeriodDays` (at most 10 values from 0 to 365, accepted
#   with `sslExpirationReminder` off as well) are offered. `apiAssertions`,
#   `dnsRecords`, `udp` and `visualComparison` belong to monitor types that are
#   not offered, `thirdPartyService` to uptimerobot_provider.
# * `responseTimeThreshold` takes 1 to 60000.
# * `customFields` is replaced as a whole, takes at most 20 keys and reads null
#   or {} without fields.
# * `portAlertCondition` is taken on create as well and is only reported for
#   port monitors, CLOSED unless told otherwise. On any other type it is
#   answered with HTTP 400.
#
# Verified against the UptimeRobot API v3 on 2026-12-29:
# * Without `applicationErrorRetries` a check that is answered with HTTP 500 is
#   repeated 3 times, as with 3. With 1 it is repeated once, with 0 not at all.
#   Counted as the requests that reach the monitored URL, about 14 seconds
#   apart.
# * `sslExpirationPeriodDays` is removed by null and by an empty list alike.
#   The monitor then reads like one that never had the key.
# * The mode `auto` on a monitor without history reads back per region in
#   `autoThresholds` with `status: learning`, `daysCollected: 0` and a
#   `readyAt` 7 days ahead. The OpenAPI description speaks of the response
#   times of the last 28 days; that window was not measured.
# * `customFields` is accepted on a paid plan. The OpenAPI description limits
#   it to paid plans (error 009-013); the free plan was not measured.

# v3 knows more types: DNS, API, UDP and VISUAL_COMPARISON need a `config` block
# of their own and are not offered. THIRD_PARTY_SERVICE is what
# uptimerobot_provider manages.
MONITOR_TYPE_V3 = {
    'beat': 'HEARTBEAT',
    'http': 'HTTP',
    'keyw': 'KEYWORD',
    'ping': 'PING',
    'port': 'PORT',
}
# The complete list of v3. A monitor that is not paused compares as `up`.
MONITOR_STATUS_V3_READ = {
    'DOWN': 'down',
    'LOOKS_DOWN': 'seems_down',
    'PAUSED': 'paused',
    'STARTED': 'wait',
    'UP': 'up',
}
KEYWORD_TYPE_V3 = {'exist': 'ALERT_EXISTS', 'notex': 'ALERT_NOT_EXISTS'}
# The complete list of v3.
HTTP_AUTH_TYPE_V3 = {
    'basic': 'HTTP_BASIC',
    'bearer': 'BEARER',
    'digest': 'DIGEST',
    'none': 'NONE',
}
# v3 also knows QUERY, a method still in draft at the IETF. Not offered.
HTTP_METHODS_V3 = ('delete', 'get', 'head', 'options', 'patch', 'post', 'put')
POST_TYPE_V3 = {'key-value': 'KEY_VALUE', 'raw data': 'RAW_JSON'}
# The complete list of v3. Without a value (null), UptimeRobot prefers IPv4 and
# falls back to IPv6.
IP_VERSION_V3 = {'any': None, 'ipv4': 'ipv4Only', 'ipv6': 'ipv6Only'}
# The complete list of v3.
PORT_ALERT_CONDITIONS_V3 = ('closed', 'open')
# The complete list of v3: North America, Europe, Asia, Oceania.
REGIONS_V3 = ('as', 'eu', 'na', 'oc')

_MONITORS_V3_CACHE = 'v3monitors'


_FRESH_LIST_ATTEMPTS = 10


def _list_v3_fresh(module, api_key, path, query=''):
    """GET a v3 list that the API answers from its cache, and get around it.

    The cache is keyed by `limit`, and a cached answer says so in its
    `x-cache: HIT` header. So take a random page size and, if the answer still
    comes from the cache (a task that ran a moment ago, or a colleague, used
    the same one), take another. The first page tells: the following ones
    carry the same `limit`.
    """
    tried = set()
    result = None
    for _attempt in range(_FRESH_LIST_ATTEMPTS):
        limit = random.choice([n for n in range(101, 201) if n not in tried])
        tried.add(limit)
        success, result = _request_v3(
            module, api_key, 'GET', f'{path}?limit={limit}{query}', None
        )
        if not success:
            return False, result
        if not isinstance(result, dict):
            return False, f'Unexpected answer from v3/{path}: {result!r}'
        if str(_LAST_V3_INFO.get('x-cache', '')).upper() != 'HIT':
            break
        module.log(f'uptimerobot: v3/{path}?limit={limit} came from the API cache')
    else:
        return False, (
            f'UptimeRobot answered v3/{path} from its cache '
            f'{_FRESH_LIST_ATTEMPTS} times in a row.'
        )
    items = list(result.get('data') or [])
    if result.get('nextLink'):
        success, more = _list_v3(module, api_key, result['nextLink'])
        if not success:
            return False, more
        items.extend(more)
    return True, items


def _invalidate_monitor_caches():
    _cache_invalidate(_MONITORS_V3_CACHE)


def password_digest(password, api_key):
    """What a HTTP password is compared by, so the clear text stays off the disk.

    The digest is keyed with the API key: without the key it cannot be
    guessed at, and who has the key can read the password from the API anyway.
    """
    if not password:
        return ''
    return hashlib.pbkdf2_hmac(
        'sha256', password.encode('utf-8'), api_key.encode('utf-8'), 100000
    ).hex()


def _reverse(mapping, value):
    for label, wire in mapping.items():
        if wire == value:
            return label
    return value.lower() if isinstance(value, str) else value


def _response_time_threshold_from_v3(item):
    """The slow-response threshold of a v3 monitor the way the module option
    takes it: 'auto', 'off' or the milliseconds as a string.

    Thresholds that differ between the regions, which the module does not
    offer, are spelled out (`eu=5000, na=7000`) and so never compare as equal.
    """
    mode = item.get('responseTimeThresholdMode')
    if mode in ('auto', 'off'):
        return mode
    regional = item.get('regionalData') or {}
    thresholds = regional.get('THRESHOLD') or {}
    if not thresholds:
        return 'off'
    regions = regional.get('REGION') or sorted(thresholds)
    values = {thresholds.get(region) for region in regions}
    if len(values) == 1 and None not in values:
        return str(int(values.pop()))
    return ', '.join(f'{region}={thresholds.get(region)}' for region in sorted(regions))


def monitor_from_v3(item):
    """Translate a v3 monitor into the names and values of the module options.

    `item` has been through `_strip_password()`: the digest of the HTTP password
    is passed on as `http_password_digest`, a clear text password is ignored.
    """
    config = item.get('config') or {}
    post_value = item.get('postValueData')
    if isinstance(post_value, (dict, list)):
        post_value = json.dumps(post_value, sort_keys=True)
    monitor_type = item.get('type')
    return {
        'accepted_statuscodes': [
            str(code) for code in item.get('successHttpResponseCodes') or []
        ],
        'alert_contacts': sorted(
            (
                {
                    'id': int(contact['alertContactId']),
                    'threshold': int(contact.get('threshold') or 0),
                    'recurrence': int(contact.get('recurrence') or 0),
                }
                for contact in item.get('assignedAlertContacts') or []
            ),
            key=lambda contact: contact['id'],
        ),
        'application_error_retries': config.get('applicationErrorRetries'),
        'custom_fields': item.get('customFields') or {},
        # no headers come back as {} from a single monitor and as [] in the list
        'custom_http_headers': item.get('customHttpHeaders') or {},
        'domain_expiration_reminder': item.get('domainExpirationReminder'),
        'follow_redirects': item.get('followRedirections'),
        'friendly_name': html.unescape(item.get('friendlyName') or ''),
        'grace_period': item.get('gracePeriod'),
        'group_id': int(item.get('groupId') or 0),
        'heartbeat_url': item.get('heartbeatUrl'),
        'http_auth_type': _reverse(HTTP_AUTH_TYPE_V3, item.get('authType')),
        'http_method': (item.get('httpMethodType') or '').lower() or None,
        'http_password_digest': item.get('httpPasswordDigest') or '',
        'http_username': item.get('httpUsername') or '',
        'id': item.get('id'),
        'ignore_ssl_errors': (
            None if item.get('checkSSLErrors') is None else not item['checkSSLErrors']
        ),
        'interval': item.get('interval'),
        'ip_version': _reverse(IP_VERSION_V3, config.get('ipVersion')),
        'keyword_case_type': (
            None
            if monitor_type != 'KEYWORD'
            else ('ci' if item.get('keywordCaseType') == 1 else 'cs')
        ),
        'keyword_type': _reverse(KEYWORD_TYPE_V3, item.get('keywordType')),
        'keyword_value': item.get('keywordValue') or '',
        'mwindows': sorted(
            int(window['id']) for window in item.get('maintenanceWindows') or []
        ),
        'port': item.get('port'),
        'port_alert_condition': (item.get('portAlertCondition') or '').lower() or None,
        'post_type': _reverse(POST_TYPE_V3, item.get('postValueType')),
        'post_value': post_value,
        'regions': sorted((item.get('regionalData') or {}).get('REGION') or []),
        'response_time_threshold': _response_time_threshold_from_v3(item),
        'ssl_expiration_period_days': sorted(
            config.get('sslExpirationPeriodDays') or []
        ),
        'ssl_expiration_reminder': item.get('sslExpirationReminder'),
        'status': MONITOR_STATUS_V3_READ.get(item.get('status'), item.get('status')),
        'tags': sorted(
            tag.get('name') if isinstance(tag, dict) else tag
            for tag in item.get('tags') or []
        ),
        'timeout': item.get('timeout'),
        'type': _reverse(MONITOR_TYPE_V3, monitor_type),
        'url': html.unescape(item.get('url') or ''),
    }


def _strip_password(item, api_key):
    """Replace the clear text HTTP password of a v3 monitor by its digest."""
    if isinstance(item, dict) and 'httpPassword' in item:
        item['httpPasswordDigest'] = password_digest(item.pop('httpPassword'), api_key)
    return item


def list_monitors(module, api_key):
    """Return all monitors but the provider monitors, see `monitor_from_v3()`.

    The raw list is kept on disk for CACHE_TTL_SECONDS and dropped by every
    write of this collection, so a play over many monitors fetches it once per
    change instead of once per task.
    """
    items = _cache_read(_MONITORS_V3_CACHE, api_key, {})
    if items is None:
        success, items = _list_v3_fresh(module, api_key, 'monitors')
        if not success:
            return False, items
        for item in items:
            _strip_password(item, api_key)
        _cache_write(_MONITORS_V3_CACHE, api_key, {}, items)
    return True, [
        monitor_from_v3(item)
        for item in items
        if item.get('type') != PROVIDER_MONITOR_TYPE
    ]


def _monitor_write(module, api_key, method, path, body):
    success, result = _request_v3(module, api_key, method, path, body)
    _invalidate_monitor_caches()
    if not success:
        return False, result
    result = _unwrap_v3(result)
    if isinstance(result, dict) and 'id' in result:
        return True, monitor_from_v3(_strip_password(result, api_key))
    return True, result


def create_monitor(module, api_key, body):
    return _monitor_write(module, api_key, 'POST', 'monitors', body)


def update_monitor(module, api_key, monitor_id, body):
    return _monitor_write(module, api_key, 'PATCH', f'monitors/{monitor_id}', body)


def pause_monitor(module, api_key, monitor_id, paused):
    action = 'pause' if paused else 'start'
    return _monitor_write(
        module, api_key, 'POST', f'monitors/{monitor_id}/{action}', None
    )


def delete_monitor(module, api_key, monitor_id):
    """Delete the monitor. A monitor that is already gone counts as deleted."""
    success, result = _monitor_write(
        module, api_key, 'DELETE', f'monitors/{monitor_id}', None
    )
    if not success and _is_not_found(result):
        return True, None
    return success, result


def get_monitor_groups(module, api_key):
    """Return the monitor groups as a list of {'id', 'name', ...}."""
    return _list_v3(module, api_key, 'monitor-groups')


# --- Maintenance windows (v3) -------------------------------------------------
# Verified against the UptimeRobot API v3 on 2026-12-13:
# * `time` is HH:mm:ss (HH:mm is rejected) in the time zone of the account,
#   not in UTC.
# * A `once` window needs a `date`, the recurring ones do not take one.
# * `days` holds weekday numbers (1 = Monday) for a weekly window and days of
#   the month (-1 = last day) for a monthly one, and comes back sorted. A daily
#   window reports [] or, if it was created long ago, [0].
# * `status` is ignored on create and has to follow as an update.
# * PATCH changes any part of the schedule in place, including `interval`.
# * Names are not unique: a second POST with the same name creates a second
#   window.
# * DELETE answers 204 without a body, and 404 for a window that is gone.
# * GET /maintenance-windows is cached for 60 seconds like GET /monitors, see
#   "Monitors (v3)".

_MWINDOWS_V3_CACHE = 'v3mwindows'


def mwindow_days(window_type, value):
    """`value` as the `days` list of v3, sorted: weekday numbers (1 = Monday)
    for a weekly window, days of the month (-1 = last day) for a monthly one.
    Accepts the labels and the dash-joined lists the module documents.

    Raises ValueError for a day that is neither a label nor a number.
    """
    if window_type not in ('monthly', 'weekly') or value in (None, ''):
        return []
    days = []
    # '-1' is the last day of the month: keep its sign apart from the separator
    text = str(value).strip().lower().replace('--1', '-last')
    if text.startswith('-1'):
        text = 'last' + text[2:]
    for day in text.split('-'):
        day = day.strip()
        if day == 'last':
            days.append(-1)
        elif window_type == 'weekly' and day in MWINDOW_DAY:
            days.append(MWINDOW_DAY[day])
        else:
            days.append(int(day))
    return sorted(set(days))


def mwindow_from_v3(item):
    """Translate a v3 maintenance window into the names and values of the
    module options. `start_time` is HH:MM for a recurring window and
    YYYY-MM-DD HH:MM for a `once` window.
    """
    window_type = item.get('interval')
    start_time = item.get('time') or ''
    if start_time.endswith(':00') and len(start_time) == 8:
        start_time = start_time[:5]
    if window_type == 'once' and item.get('date'):
        start_time = f'{item["date"]} {start_time}'
    days = (
        sorted(item.get('days') or []) if window_type in ('monthly', 'weekly') else []
    )
    window = {
        'days': days,
        'duration': item.get('duration'),
        'friendly_name': item.get('name'),
        'id': item.get('id'),
        'monitor_ids': sorted(item.get('monitorIds') or []),
        'start_time': start_time,
        'status': item.get('status'),
        'type': window_type,
    }
    if days:
        read_day = {v: k for k, v in MWINDOW_DAY.items()}
        if window_type == 'weekly':
            window['value'] = '-'.join(read_day.get(day, str(day)) for day in days)
        else:
            window['value'] = '-'.join(str(day) for day in days)
    return window


def _invalidate_mwindow_caches():
    # the monitors list their maintenance windows
    _cache_invalidate(_MWINDOWS_V3_CACHE)
    _invalidate_monitor_caches()


def get_mwindows(module, api_key):
    """Return all maintenance windows, see `mwindow_from_v3()`.

    The raw list is kept on disk for CACHE_TTL_SECONDS and dropped by every
    write to a maintenance window.
    """
    items = _cache_read(_MWINDOWS_V3_CACHE, api_key, {})
    if items is None:
        success, items = _list_v3_fresh(module, api_key, 'maintenance-windows')
        if not success:
            return False, items
        _cache_write(_MWINDOWS_V3_CACHE, api_key, {}, items)
    return True, [mwindow_from_v3(item) for item in items]


def _mwindow_write(module, api_key, method, path, body):
    success, result = _request_v3(module, api_key, method, path, body)
    _invalidate_mwindow_caches()
    if not success:
        return False, result
    result = _unwrap_v3(result)
    if isinstance(result, dict) and 'id' in result:
        return True, mwindow_from_v3(result)
    return True, result


def create_mwindow(module, api_key, body):
    return _mwindow_write(module, api_key, 'POST', 'maintenance-windows', body)


def update_mwindow(module, api_key, mwindow_id, body):
    return _mwindow_write(
        module, api_key, 'PATCH', f'maintenance-windows/{mwindow_id}', body
    )


def delete_mwindow(module, api_key, mwindow_id):
    """Delete the window. A window that is already gone counts as deleted."""
    success, result = _mwindow_write(
        module, api_key, 'DELETE', f'maintenance-windows/{mwindow_id}', None
    )
    if not success and _is_not_found(result):
        return True, None
    return success, result


# --- Third-party providers (v3 only) -----------------------------------------
# UptimeRobot watches the status page of a provider (Cloudflare, GitHub, ...)
# as a monitor of the type THIRD_PARTY_SERVICE. v2 knows neither the provider
# catalog nor this monitor type.
#
# Verified against the UptimeRobot API v3 on 2026-12-13:
# * One monitor per provider: a second POST for the same provider answers 201
#   with the existing monitor.
# * The monitor takes its name and URL from the catalog. `friendlyName`,
#   `interval`, `maintenanceWindowsIds` and `tagNames` are rejected, and it
#   cannot be paused.
# * `providerId` is only accepted on create, `maintenanceNotificationsEnabled`
#   only on update. `notify` needs both of its keys.
# * `trackedComponentIds` comes back as sent (unsorted, duplicates kept); an
#   empty list is stored as null, which stands for every component.
# * The list of monitors is cached, see "Monitors (v3)".

PROVIDER_MONITOR_TYPE = 'THIRD_PARTY_SERVICE'
PROVIDER_SEVERITIES = ('all', 'major', 'none')


def _is_not_found(result):
    """True if `result` is the error string of `_request_v3()` for an HTTP 404."""
    return isinstance(result, str) and result.startswith('HTTP 404 ')


def _unwrap_v3(result):
    """Single v3 objects come bare or wrapped in `data`, depending on the endpoint."""
    if isinstance(result, dict) and isinstance(result.get('data'), dict):
        return result['data']
    return result


def _list_v3(module, api_key, path):
    """GET a v3 list endpoint and follow `nextLink` until the last page."""
    items = []
    while path:
        success, result = _request_v3(module, api_key, 'GET', path, None)
        if not success:
            return False, result
        if not isinstance(result, dict):
            return False, f'Unexpected answer from v3/{path}: {result!r}'
        items.extend(result.get('data') or [])
        path = result.get('nextLink')
    return True, items


def search_providers(module, api_key, name):
    """Return the catalog entries whose name or component names match `name`."""
    return _list_v3(module, api_key, f'third-party-providers?search={quote(name)}')


def get_provider(module, api_key, provider_id):
    """Return one catalog entry including its component tree."""
    success, result = _request_v3(
        module, api_key, 'GET', f'third-party-providers/{provider_id}', None
    )
    return success, _unwrap_v3(result) if success else result


def get_provider_monitor(module, api_key, provider):
    """Return the monitor that tracks `provider` (a catalog entry), or None.

    The list is cached on the server side, which would hide a monitor created
    just before, hence `_list_v3_fresh()`. The monitor itself is then read by
    ID, which is never cached.
    """
    success, monitors = _list_v3_fresh(
        module, api_key, 'monitors', f'&name={quote(provider["name"])}'
    )
    if not success:
        return False, monitors
    for monitor in monitors:
        tracked = (monitor.get('config') or {}).get('thirdPartyService') or {}
        if (
            monitor.get('type') == PROVIDER_MONITOR_TYPE
            and tracked.get('providerId') == provider['id']
        ):
            success, result = _request_v3(
                module, api_key, 'GET', f'monitors/{monitor["id"]}', None
            )
            if success:
                return True, _unwrap_v3(result)
            if _is_not_found(result):
                return True, None
            return False, result
    return True, None


def new_provider_monitor(module, api_key, body):
    success, result = _request_v3(module, api_key, 'POST', 'monitors', body)
    _invalidate_monitor_caches()
    return success, _unwrap_v3(result) if success else result


def edit_provider_monitor(module, api_key, monitor_id, body):
    success, result = _request_v3(
        module, api_key, 'PATCH', f'monitors/{monitor_id}', body
    )
    _invalidate_monitor_caches()
    return success, _unwrap_v3(result) if success else result


def delete_provider_monitor(module, api_key, monitor_id):
    """Delete the monitor. A monitor that is already gone counts as deleted."""
    success, result = _request_v3(
        module, api_key, 'DELETE', f'monitors/{monitor_id}', None
    )
    _invalidate_monitor_caches()
    if not success and _is_not_found(result):
        return True, None
    return success, result


# --- Alert contacts (v3) -------------------------------------------------------
# v3 splits what v2 called alert contacts over three endpoints:
# * /alert-contacts: the personal contacts of the user the API key belongs to
#   (e-mail, SMS, voice, mobile app).
# * /integrations: webhooks, Slack, ... (`{'type': ..., 'data': {...}}` on
#   write).
# * /user/all-alert-contacts: the contacts of every member of the team. This
#   is the only place that lists the contacts of the team itself, which can
#   only be managed in the web UI.
#
# Verified against the UptimeRobot API v3 on 2026-12-13:
# * All three lists are answered from the cache described at "Monitors (v3)".
# * POST /alert-contacts creates an e-mail contact that is active right away.
#   Its address cannot be changed afterwards (PATCH ignores `value`), and a
#   second contact with the same address is answered with HTTP 409.
# * `enableNotificationsFor` takes and returns `UpAndDown`, `Down`, `Up` and
#   `None`.
# * A webhook reports its URL as `value`, the POST value and `sendAsJSON` as a
#   JSON string in `customValue` (`{"postValue": "...", "sendJSON": "1"}`),
#   `sendAsPostParameters` as `customValue3` and `sendAsQueryString` as
#   `customValue4`. The POST value has to be JSON. A PATCH with `postValue`
#   resets the flags that are not sent along. A second webhook with the same
#   URL is answered with HTTP 409.
# * PATCH /integrations/{id} needs the `type` next to `data`. An integration
#   cannot be paused.
# * DELETE answers 200 without a body, and 404 for a contact that is gone.

_CONTACTS_V3_CACHE = 'v3contacts'

NOTIFY_ON_V3 = {
    'down': 'Down',
    'none': 'None',
    'up': 'Up',
    'up_and_down': 'UpAndDown',
}
# Where a contact is written to: `kind` -> path. Team contacts are read-only.
_CONTACT_PATHS = {'integration': 'integrations', 'personal': 'alert-contacts'}


def contact_from_v3(item, kind):
    """Translate a v3 alert contact or integration to the names and values of
    the module options. `kind` is `personal`, `integration` or `team`.
    """
    contact = {
        'friendly_name': item.get('friendlyName') or item.get('name') or '',
        'id': int(item['id']),
        'kind': kind,
        'status': str(item.get('status') or '').lower(),
        'type': str(item.get('type') or '').lower(),
        'value': item.get('value'),
    }
    if kind == 'team':
        return contact
    contact['notify_on'] = _reverse(NOTIFY_ON_V3, item.get('enableNotificationsFor'))
    contact['ssl_expiration_reminder'] = bool(item.get('sslExpirationReminder'))
    if contact['type'] == 'webhook':
        try:
            custom = json.loads(item.get('customValue') or '{}')
        except ValueError:
            custom = {}
        if not isinstance(custom, dict):
            custom = {}
        contact['custom_http_headers'] = item.get('customHeaders') or {}
        contact['post_value'] = custom.get('postValue') or ''
        contact['send_as_json'] = str(custom.get('sendJSON')) == '1'
        contact['send_as_post_parameters'] = str(item.get('customValue3')) == '1'
        contact['send_as_query_string'] = str(item.get('customValue4')) == '1'
    return contact


def get_alert_contacts(module, api_key):
    """Return every alert contact a monitor can notify, see `contact_from_v3()`.

    The list is kept on disk for CACHE_TTL_SECONDS and dropped by every write
    to an alert contact.
    """
    contacts = _cache_read(_CONTACTS_V3_CACHE, api_key, {})
    if contacts is not None:
        return True, contacts
    contacts = []
    for kind in ('personal', 'integration'):
        success, items = _list_v3_fresh(module, api_key, _CONTACT_PATHS[kind])
        if not success:
            return False, items
        contacts.extend(contact_from_v3(item, kind) for item in items)
    success, groups = _request_v3(
        module, api_key, 'GET', 'user/all-alert-contacts', None
    )
    if not success:
        return False, groups
    if not isinstance(groups, list):
        return False, f'Unexpected answer from v3/user/all-alert-contacts: {groups!r}'
    known = {contact['id'] for contact in contacts}
    for group in groups:
        for item in group.get('alertContacts') or []:
            # the personal contacts are listed here once more
            if int(item['id']) not in known:
                known.add(int(item['id']))
                contacts.append(contact_from_v3(item, 'team'))
    _cache_write(_CONTACTS_V3_CACHE, api_key, {}, contacts)
    return True, contacts


def _contact_write(module, api_key, method, kind, contact_id, body):
    path = _CONTACT_PATHS[kind]
    if contact_id is not None:
        path = f'{path}/{contact_id}'
    success, result = _request_v3(module, api_key, method, path, body)
    _cache_invalidate(_CONTACTS_V3_CACHE)
    if not success:
        return False, result
    result = _unwrap_v3(result)
    if isinstance(result, dict) and 'id' in result:
        return True, contact_from_v3(result, kind)
    return True, result


def create_alert_contact(module, api_key, kind, body):
    return _contact_write(module, api_key, 'POST', kind, None, body)


def update_alert_contact(module, api_key, kind, contact_id, body):
    return _contact_write(module, api_key, 'PATCH', kind, contact_id, body)


def delete_alert_contact(module, api_key, kind, contact_id):
    """Delete the contact. A contact that is already gone counts as deleted."""
    success, result = _contact_write(module, api_key, 'DELETE', kind, contact_id, None)
    if not success and _is_not_found(result):
        return True, None
    return success, result


# --- Public status pages (v3) --------------------------------------------------
# Verified against the UptimeRobot API v3 on 2026-12-13:
# * GET /psps is answered from the cache described at "Monitors (v3)".
# * `status` is ignored on create, the page starts as ENABLED. A page created
#   without `monitorIds` shows no monitor.
# * `monitorIds: [0]` stands for every monitor of the account and is reported
#   back as `[0]`. `[]` detaches all monitors.
# * `sort` is accepted, but no answer reports it.
# * The password is not returned, only `isPasswordSet`. An empty `password`
#   removes the protection.
# * An unknown body field is ignored, an unknown monitor ID is answered with
#   HTTP 403.
# * The page is served at https://stats.uptimerobot.com/<urlKey>.
# * DELETE answers 200 without a body, and 404 for a page that is gone.

_PSPS_V3_CACHE = 'v3psps'
PSP_ALL_MONITORS = [0]
PSP_SORT_V3 = {
    'a-z': 'FriendlyNameAsc',
    'down-up-paused': 'StatusDownUpPaused',
    'up-down-paused': 'StatusUpDownPaused',
    'z-a': 'FriendlyNameDesc',
}
PSP_STATUS_V3 = {'active': 'ENABLED', 'paused': 'PAUSED'}


def psp_from_v3(item):
    """Translate a v3 status page to the names and values of the module options."""
    return {
        'custom_domain': item.get('customDomain') or '',
        'friendly_name': item.get('friendlyName'),
        'hide_url_links': bool(item.get('hideUrlLinks')),
        'id': item.get('id'),
        'monitors': sorted(int(m) for m in item.get('monitorIds') or []),
        'password_set': bool(item.get('isPasswordSet')),
        'standard_url': f'https://stats.uptimerobot.com/{item.get("urlKey")}',
        'status': _reverse(PSP_STATUS_V3, item.get('status')),
    }


def get_psps(module, api_key):
    """Return all public status pages, see `psp_from_v3()`.

    The raw list is kept on disk for CACHE_TTL_SECONDS and dropped by every
    write to a status page.
    """
    items = _cache_read(_PSPS_V3_CACHE, api_key, {})
    if items is None:
        success, items = _list_v3_fresh(module, api_key, 'psps')
        if not success:
            return False, items
        _cache_write(_PSPS_V3_CACHE, api_key, {}, items)
    return True, [psp_from_v3(item) for item in items]


def _psp_write(module, api_key, method, path, body):
    success, result = _request_v3(module, api_key, method, path, body)
    _cache_invalidate(_PSPS_V3_CACHE)
    if not success:
        return False, result
    result = _unwrap_v3(result)
    if isinstance(result, dict) and 'id' in result:
        return True, psp_from_v3(result)
    return True, result


def create_psp(module, api_key, body):
    return _psp_write(module, api_key, 'POST', 'psps', body)


def update_psp(module, api_key, psp_id, body):
    return _psp_write(module, api_key, 'PATCH', f'psps/{psp_id}', body)


def delete_psp(module, api_key, psp_id):
    """Delete the page. A page that is already gone counts as deleted."""
    success, result = _psp_write(module, api_key, 'DELETE', f'psps/{psp_id}', None)
    if not success and _is_not_found(result):
        return True, None
    return success, result


# --- Account (v3) --------------------------------------------------------------


def _snake_case(name):
    return ''.join('_' + c.lower() if c.isupper() else c for c in name)


def _snake_case_keys(value):
    if isinstance(value, dict):
        return {_snake_case(k): _snake_case_keys(v) for k, v in value.items()}
    return value


def get_account_details(module, api_key):
    """Return GET /user/me with its keys in snake case.

    v3 counts the monitors (`monitors_count`) apart from the third-party
    providers (`dependency_monitors_count`), each with a limit of its own.
    Verified against the UptimeRobot API v3 on 2026-12-13.
    """
    success, result = _request_v3(module, api_key, 'GET', 'user/me', None)
    if not success:
        return False, result
    if not isinstance(result, dict):
        return False, f'Unexpected answer from v3/user/me: {result!r}'
    return True, _snake_case_keys(result)


# --- Idempotency helpers ----------------------------------------------------


def find_by_friendly_name(items, friendly_name):
    """Return the first item whose `friendly_name` exactly equals the argument,
    or None.
    """
    for item in items:
        if item.get('friendly_name') == friendly_name:
            return item
    return None


def resolve_alert_contacts(
    module, api_key, items, default_threshold=0, default_recurrence=0
):
    """Resolve the user-supplied list of alert contacts to a list of dicts
    {'id', 'threshold', 'recurrence'}.

    An item is a friendly name or a dict {friendly_name|id, threshold, recurrence}.
    Items without own `threshold` / `recurrence` take the defaults. Fails the
    module on a malformed item or an unknown friendly name.
    """
    normalized = []
    for item in items or []:
        if isinstance(item, str):
            item = {'friendly_name': item}
        if not isinstance(item, dict) or not (
            item.get('friendly_name') or item.get('id')
        ):
            module.fail_json(
                msg='Each item of `alert_contacts` must be a friendly name, or a '
                f'dict with `friendly_name` or `id`. Got: {item!r}'
            )
        normalized.append(item)
    by_name = {}
    if any(not item.get('id') for item in normalized):
        success, contacts = get_alert_contacts(module, api_key)
        if not success:
            module.fail_json(msg=f'Could not list alert contacts: {contacts}')
        by_name = {c.get('friendly_name'): c for c in contacts}

    resolved = []
    for item in normalized:
        contact_id = item.get('id')
        if contact_id is None:
            name = item['friendly_name']
            if name not in by_name:
                module.fail_json(msg=f'Alert contact {name!r} not found on UptimeRobot')
            contact_id = by_name[name]['id']
        resolved.append(
            {
                'id': int(contact_id),
                'threshold': int(item.get('threshold', default_threshold)),
                'recurrence': int(item.get('recurrence', default_recurrence)),
            }
        )
    return resolved
