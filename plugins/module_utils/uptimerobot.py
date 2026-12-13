#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Shared client for the UptimeRobot API used by the linuxfabrik.lfops.uptimerobot_*
modules.

Currently targets UptimeRobot API v2 (POST + form-urlencoded, API key in body),
because v2 is fully specified and all five resources are covered by
linuxfabrik-lib's `lib.uptimerobot`. The one exception is the creation of
recurring maintenance windows, which v2 no longer accepts, see `new_mwindow()`;
that goes to v3 (https://cdn.uptimerobot.com/api/openapi.yaml). Migration to v3 is local
to this file: change the endpoint URLs / request shape in `_request()` and the
per-resource methods, modules don't have to change.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import hashlib
import html
import json
import os
import time
from urllib.parse import quote, urlencode

from ansible.module_utils.urls import fetch_url

API_BASE = 'https://api.uptimerobot.com/v2/'
API_BASE_V3 = 'https://api.uptimerobot.com/v3/'
ENV_API_KEY = 'UPTIMEROBOT_API_KEY'
DEFAULT_API_KEY_FILE = '~/.uptimerobot'

# When the API returns 429 (rate limit), wait this many seconds and retry once.
DEFAULT_RATE_LIMIT_RETRY_SECONDS = 10

# --- Read-side response cache ------------------------------------------------
# A single Ansible play that loops uptimerobot_monitor over N items would
# otherwise call getMonitors / getAlertContacts / getMWindows N times each.
# We cache those responses on disk for a short window so the per-item work
# becomes a (cache hit, diff, return) round-trip instead of three full API
# calls. Mutating endpoints (newX / editX / deleteX) invalidate the matching
# cached read; everything else falls back to a real API call after the TTL.
CACHE_TTL_SECONDS = 60
CACHE_DIR = os.path.join(os.path.expanduser('~/.cache'), 'ansible-uptimerobot')

_CACHEABLE_GETS = frozenset(
    {
        'getAlertContacts',
        'getMWindows',
        'getMonitors',
        'getPSPs',
    }
)
_WRITE_INVALIDATES = {
    'deleteAlertContact': 'getAlertContacts',
    'deleteMWindow': 'getMWindows',
    'deletePSP': 'getPSPs',
    'editMWindow': 'getMWindows',
    'editPSP': 'getPSPs',
    'newMWindow': 'getMWindows',
    'newPSP': 'getPSPs',
}

# --- Human-readable -> UptimeRobot wire values -------------------------------
# These come 1:1 from linuxfabrik-lib's lib/uptimerobot.py replace_maps.
# Keep them in sync if upstream changes.

MONITOR_TYPE = {'http': 1, 'keyw': 2, 'ping': 3, 'port': 4, 'beat': 5}
MONITOR_STATUS_READ = {0: 'paused', 1: 'wait', 2: 'up', 8: 'seems_down', 9: 'down'}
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
# The HTTP status codes UptimeRobot knows. v2 getMonitors reports exactly these
# as `up` or `down`, and v3 takes none but these in `successHttpResponseCodes`
# (besides whole classes such as `2xx`). Verified against the UptimeRobot API
# v2 and v3 on 2026-12-13.
HTTP_STATUS_CODES = (
    200, 201, 202, 203, 204, 205, 206, 207, 208, 226,
    300, 301, 302, 303, 304, 305, 306, 307, 308,
    400, 401, 402, 403, 404, 405, 406, 407, 408, 409, 410, 411, 412, 413, 414,
    415, 416, 417, 418, 421, 422, 423, 424, 426, 428, 429, 430, 431, 440, 449,
    450, 451, 494, 495, 496, 497, 499,
    500, 501, 502, 503, 504, 505, 508, 509, 510, 511, 520, 521, 522, 523, 524,
    525, 526, 527, 530, 598, 599,
)  # fmt: skip
KEYWORD_TYPE = {'exist': 1, 'notex': 2}
KEYWORD_CASE_TYPE = {'cs': 0, 'ci': 1}
HTTP_AUTH_TYPE = {'basic': 1, 'digest': 2}
HTTP_METHOD = {
    'head': 1,
    'get': 2,
    'post': 3,
    'put': 4,
    'patch': 5,
    'delete': 6,
    'options': 7,
}
POST_TYPE = {'key-value': 1, 'raw data': 2}

MWINDOW_TYPE = {'once': 1, 'daily': 2, 'weekly': 3, 'monthly': 4}
MWINDOW_DAY = {
    'mon': 1,
    'tue': 2,
    'wed': 3,
    'thu': 4,
    'fri': 5,
    'sat': 6,
    'sun': 7,
}
MWINDOW_STATUS = {'paused': 0, 'active': 1}

PSP_SORT = {'a-z': 1, 'z-a': 2, 'up-down-paused': 3, 'down-up-paused': 4}
PSP_STATUS = {'paused': 0, 'active': 1}

ALERT_CONTACT_TYPE_READ = {
    1: 'sms',
    2: 'email',
    3: 'twitter_dm',
    5: 'web-hook',
    6: 'pushbullet',
    7: 'zapier',
    8: 'pushover',
    9: 'hipchat',
    10: 'slack',
    11: 'voice-call',
    12: 'splunk',
    13: 'pagerduty',
    14: 'opsgenie',
    15: 'ms_teams',
    16: 'google_chat',
    17: 'discord',
    18: 'mattermost',
}


def _translate(value, mapping):
    """Translate a single value via mapping; return original if unknown."""
    if isinstance(value, str) and value in mapping:
        return mapping[value]
    return value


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


# --- Wire format helpers -----------------------------------------------------


def alert_contacts_wire(items):
    """Build the v2 wire string for alert_contacts.

    Input: list of dicts with keys `id`, `threshold` (int seconds, 0 = immediately),
    `recurrence` (int minutes, 0 = no recurrence).
    Wire format: 'id_threshold_recurrence-id_threshold_recurrence-...'.
    """
    parts = []
    for item in items:
        parts.append(
            f'{item["id"]}_{item.get("threshold", 0)}_{item.get("recurrence", 0)}'
        )
    return '-'.join(parts)


def mwindows_wire(ids):
    """Build the v2 wire string for mwindows.

    Input: list of integer mwindow IDs.
    Wire format: 'id-id-id' (dash-separated).
    """
    return '-'.join(str(i) for i in ids)


def monitors_wire(ids):
    """Build the v2 wire string for the PSP `monitors` field (comma-separated)."""
    return ','.join(str(i) for i in ids)


# --- Core HTTP ---------------------------------------------------------------


# Keys we never want to leak into module.log() output.
_SENSITIVE_KEYS = frozenset(('api_key', 'http_password', 'password'))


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


def _request(module, api_key, endpoint, params, result_key):
    """POST against the v2 API and return (success, result).

    On success, `result` is a list of items (or a scalar dict for single-resource
    endpoints, e.g. account). On failure, `result` is an error message string.

    Handles offset-pagination automatically. Retries once on HTTP 429. Cacheable
    read endpoints are served from a short-lived on-disk cache; mutating
    endpoints invalidate the matching read cache after a successful call.
    """
    if endpoint in _CACHEABLE_GETS:
        cached = _cache_read(endpoint, api_key, params)
        if cached is not None:
            n = len(cached) if isinstance(cached, list) else 1
            module.log(
                f'uptimerobot: cache HIT {endpoint} ({n} items, ttl={CACHE_TTL_SECONDS}s)'
            )
            return True, cached

    success, result = _request_uncached(module, api_key, endpoint, params, result_key)

    if success:
        if endpoint in _CACHEABLE_GETS:
            _cache_write(endpoint, api_key, params, result)
        elif endpoint in _WRITE_INVALIDATES:
            _cache_invalidate(_WRITE_INVALIDATES[endpoint])

    return success, result


def _request_uncached(module, api_key, endpoint, params, result_key):
    url = API_BASE + endpoint
    body = dict(params)
    body['api_key'] = api_key
    body['format'] = 'json'

    module.log(f'uptimerobot: POST {endpoint} keys={_safe_keys(params)}')

    aggregated = []
    offset = 0
    pages = 0

    while True:
        body['offset'] = offset
        encoded = urlencode(body, doseq=True).encode('utf-8')
        headers = {
            'Cache-Control': 'no-cache',
            'Content-Type': 'application/x-www-form-urlencoded',
        }
        resp, info = fetch_url(
            module,
            url,
            data=encoded,
            headers=headers,
            method='POST',
            timeout=20,
        )
        status = info.get('status', -1)
        pages += 1

        if status == 429:
            retry_after = int(
                info.get('retry-after') or DEFAULT_RATE_LIMIT_RETRY_SECONDS
            )
            sleep_for = min(retry_after, 60)
            module.warn(
                f'uptimerobot: rate limited on {endpoint} (HTTP 429); sleeping {sleep_for}s and retrying once',
            )
            time.sleep(sleep_for)
            resp, info = fetch_url(
                module,
                url,
                data=encoded,
                headers=headers,
                method='POST',
                timeout=20,
            )
            status = info.get('status', -1)

        if status < 200 or status >= 300:
            module.log(f'uptimerobot: POST {endpoint} -> HTTP {status}')
            return False, f'HTTP {status} from {url}: {_error_from_info(info)}'

        try:
            payload = json.loads(resp.read().decode('utf-8'))
        except (ValueError, AttributeError) as exc:
            return False, f'Could not parse JSON from {url}: {exc}'

        if payload.get('stat') != 'ok':
            err = payload.get('error') or {}
            module.log(
                f'uptimerobot: POST {endpoint} stat=fail type={err.get("type", "unknown")}'
            )
            return False, f'{err.get("type", "unknown")}: {err.get("message", payload)}'

        if payload.get(result_key) is None:
            # Some endpoints return only `stat: 'ok'` (e.g. delete, edit when no
            # detail is included). Fall back to the message field if present.
            module.log(
                f'uptimerobot: POST {endpoint} stat=ok (no {result_key} in payload)'
            )
            return True, payload.get('message', payload)

        item = payload[result_key]
        if isinstance(item, list):
            aggregated += item
        else:
            module.log(f'uptimerobot: POST {endpoint} stat=ok pages={pages}')
            return True, item

        # getMonitors, getMWindows and getPSPs nest `total` in `pagination`,
        # getAlertContacts puts it at the top level, so its records past the first
        # page were lost. Step by what the page held, which also stays right if a
        # `limit` is ever sent. Verified against the UptimeRobot v2 API on 2026-10-09.
        pagination = payload.get('pagination') or (
            payload if 'total' in payload else {}
        )
        if not pagination or not item:
            break
        offset += len(item)
        if offset >= int(pagination.get('total', 0)):
            break

    module.log(
        f'uptimerobot: POST {endpoint} stat=ok pages={pages} items={len(aggregated)}'
    )
    return True, aggregated


def _error_from_info(info):
    """The reason UptimeRobot gives for a rejected request.

    fetch_url() puts the HTTP reason phrase ("Bad Request") into `msg` and the
    response body into `body`. The body is what names the cause, as JSON:
    `{"stat": "fail", "error": {"type": ..., "message": ...}}` on v2, and an
    object with a `message` (a string or a list of strings) on v3. Fall back to
    the raw body, then to the reason phrase.
    """
    body = info.get('body') or b''
    if isinstance(body, bytes):
        body = body.decode('utf-8', errors='replace')
    try:
        payload = json.loads(body)
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        error = payload.get('error')
        if isinstance(error, dict) and (error.get('type') or error.get('message')):
            return f'{error.get("type", "unknown")}: {error.get("message", "")}'
        message = payload.get('message')
        if isinstance(message, list):
            return '; '.join(str(m) for m in message)
        if message:
            return str(message)
    return body.strip()[:500] or info.get('msg') or ''


def _request_v3(module, api_key, method, path, payload):
    """Send one JSON request to the v3 API and return (success, result).

    Only used where v2 falls short (see `new_mwindow()`). v3 takes the same API
    key as a bearer token. No pagination and no cache: this is for writes.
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
    if status < 200 or status >= 300:
        module.log(f'uptimerobot: {method} v3/{path} -> HTTP {status}')
        return False, f'HTTP {status} from {url}: {_error_from_info(info)}'
    try:
        body = resp.read().decode('utf-8')
        # DELETE /monitors/{id} answers 200 without a body
        return True, json.loads(body) if body.strip() else None
    except (ValueError, AttributeError) as exc:
        return False, f'Could not parse JSON from {url}: {exc}'


def _filter_keys(params, allowed):
    """Drop keys not in `allowed` and drop None / empty-string values."""
    out = {}
    for key, value in params.items():
        if key not in allowed:
            continue
        if value is None or value == '':
            continue
        out[key] = value
    return out


def _translate_keys(params, mapping_per_key):
    """For each key in `mapping_per_key`, translate the value via the mapping
    (e.g. 'http' -> 1) when the value is a string and present in the map.
    """
    for key, mapping in mapping_per_key.items():
        if key in params and isinstance(params[key], str):
            params[key] = _translate(params[key], mapping)
    return params


# --- Per-resource API: monitors ---------------------------------------------


def get_monitors(module, api_key, search=None):
    """Return the full list of monitors with enum-style fields translated to
    their human-readable labels (matching the user-facing parameter names).
    Optional case-insensitive substring `search` against the friendly name
    (handled by the API).
    """
    params = {}
    if search:
        params['search'] = search
    # Ask the API to include the optional fields we want to diff against.
    # Without `http_request_details=True` the API returns http_method, post_*,
    # custom headers, etc. as null. The literal `True` here is intentional —
    # the API rejects the int `1` on this particular flag.
    params['alert_contacts'] = 1
    params['custom_http_headers'] = 1
    params['custom_http_statuses'] = 1
    params['mwindows'] = 1
    params['http_request_details'] = True
    success, monitors = _request(module, api_key, 'getMonitors', params, 'monitors')
    if not success:
        return success, monitors
    if not isinstance(monitors, list):
        # an endpoint that returned only `stat: ok` yields the message fallback
        return True, monitors
    for item in monitors:
        _translate_monitor_response(item)
    return True, monitors


# API-response field translations (integer IDs -> labels). Mirrors the
# read-direction `replace_map` in linuxfabrik-lib's get_monitors(). Only
# fields that the API actually returns as integers are listed.
_MONITOR_RESPONSE_MAPS = (
    ('keyword_type', KEYWORD_TYPE),
    ('keyword_case_type', KEYWORD_CASE_TYPE),
    ('http_method', HTTP_METHOD),
    ('auth_type', HTTP_AUTH_TYPE),
)


def _translate_monitor_response(item):
    """Translate a single monitor dict in-place: API integer IDs -> labels,
    matching the user-facing parameter names.
    """
    for field, write_map in _MONITOR_RESPONSE_MAPS:
        if field in item and item[field] is not None:
            read_map = {v: k for k, v in write_map.items()}
            item[field] = read_map.get(item[field], item[field])
    # The API returns the HTTP-auth field as `auth_type`, but the modules use
    # `http_auth_type` (matching the v2 write parameter). Mirror the value so
    # the diff can read it under either name.
    if 'auth_type' in item and 'http_auth_type' not in item:
        item['http_auth_type'] = item['auth_type']
    if 'type' in item and item['type'] is not None:
        read_type = {v: k for k, v in MONITOR_TYPE.items()}
        item['type'] = read_type.get(item['type'], item['type'])
    if 'status' in item and item['status'] is not None:
        item['status'] = MONITOR_STATUS_READ.get(item['status'], item['status'])
    for contact in item.get('alert_contacts') or []:
        if 'type' in contact and contact['type'] is not None:
            contact['type'] = ALERT_CONTACT_TYPE_READ.get(
                contact['type'], contact['type']
            )


# --- Per-resource API: maintenance windows ----------------------------------


_MWINDOW_TRANSLATIONS = {
    'type': MWINDOW_TYPE,
    'value': MWINDOW_DAY,
    'status': MWINDOW_STATUS,
}


def get_mwindows(module, api_key):
    success, mwindows = _request(module, api_key, 'getMWindows', {}, 'mwindows')
    if not success:
        return success, mwindows
    if not isinstance(mwindows, list):
        return True, mwindows
    for item in mwindows:
        _translate_mwindow_response(item)
    return True, mwindows


def _translate_mwindow_response(item):
    """API integer IDs -> labels for maintenance windows."""
    if 'status' in item and item['status'] is not None:
        read_status = {v: k for k, v in MWINDOW_STATUS.items()}
        item['status'] = read_status.get(item['status'], item['status'])
    if 'type' in item and item['type'] is not None:
        read_type = {v: k for k, v in MWINDOW_TYPE.items()}
        item['type'] = read_type.get(item['type'], item['type'])
    # `value` is a dash-separated list of day-IDs for weekly windows
    # (e.g. "1-3-5"), or a list of day-of-month integers for monthly.
    # Translate weekday IDs back to labels; leave monthly numbers alone, as
    # day 1 to 7 of the month would otherwise read as a weekday. `type` has
    # already been translated to its label above.
    if item.get('type') == 'weekly' and item.get('value') is not None:
        read_day = {v: k for k, v in MWINDOW_DAY.items()}
        if isinstance(item['value'], str) and '-' in item['value']:
            parts = []
            for token in item['value'].split('-'):
                try:
                    parts.append(read_day.get(int(token), token))
                except (TypeError, ValueError):
                    parts.append(token)
            item['value'] = '-'.join(parts)
        else:
            try:
                item['value'] = read_day.get(int(item['value']), item['value'])
            except (TypeError, ValueError):
                pass


_MWINDOW_RECURRING = ('daily', 'monthly', 'weekly')


def _mwindow_days(window_type, value):
    """`value` as the `days` list of v3: weekday numbers (1 = Monday, as in v2)
    for a weekly window, days of the month (-1 = last day) for a monthly one.
    Accepts the labels and the dash-joined lists the module documents."""
    if window_type not in ('monthly', 'weekly') or value in (None, ''):
        return []
    days = []
    # a leading '-' is the "last day of the month" marker, not a separator
    tokens = ['-1'] if str(value) == '-1' else str(value).split('-')
    for token in tokens:
        token = token.strip().lower()
        if window_type == 'weekly' and token in MWINDOW_DAY:
            days.append(MWINDOW_DAY[token])
        else:
            days.append(int(token))
    return days


def _translate_mwindow_v3(item):
    """A v3 maintenance window in the shape `get_mwindows()` produces."""
    window = {
        'duration': item.get('duration'),
        'friendly_name': item.get('name'),
        'id': item.get('id'),
        'start_time': item.get('time'),
        'status': item.get('status'),
        'type': item.get('interval'),
    }
    days = item.get('days') or []
    if days:
        if item.get('interval') == 'weekly':
            read_day = {v: k for k, v in MWINDOW_DAY.items()}
            window['value'] = '-'.join(read_day.get(day, str(day)) for day in days)
        else:
            window['value'] = '-'.join(str(day) for day in days)
    return window


def _new_recurring_mwindow(module, api_key, params):
    """Create a daily, weekly or monthly maintenance window through the v3 API.

    v2 `newMWindow` rejects these with "invalid_parameter: date field is not
    allowed for "daily" interval" (or "weekly"), whatever `start_time` looks
    like, although no date is sent. A `once` window is still accepted by v2. v3
    `POST /v3/maintenance-windows` without a `date` creates them, and v2
    `getMWindows` / `editMWindow` handle the result like any other window.
    Verified against api.uptimerobot.com on 2026-11-04 for daily and weekly
    windows.

    Returns the window in the shape `get_mwindows()` produces.
    """
    start_time = str(params['start_time'])
    if len(start_time) == 5:  # HH:MM, v3 wants HH:mm:ss
        start_time += ':00'
    payload = {
        'duration': int(params['duration']),
        'interval': params['type'],
        'name': params['friendly_name'],
        'time': start_time,
    }
    days = _mwindow_days(params['type'], params.get('value'))
    if days:
        payload['days'] = days
    success, result = _request_v3(
        module, api_key, 'POST', 'maintenance-windows', payload
    )
    if not success:
        return success, result
    _cache_invalidate('getMWindows')
    return True, _translate_mwindow_v3(result)


def new_mwindow(module, api_key, params):
    if params.get('type') in _MWINDOW_RECURRING:
        return _new_recurring_mwindow(module, api_key, params)
    allowed = {'friendly_name', 'type', 'value', 'start_time', 'duration'}
    body = _filter_keys(params, allowed)
    body = _translate_keys(body, _MWINDOW_TRANSLATIONS)
    return _request(module, api_key, 'newMWindow', body, 'mwindow')


def edit_mwindow(module, api_key, params):
    allowed = {
        'id',
        'friendly_name',
        'type',
        'value',
        'start_time',
        'duration',
        'status',
    }
    body = _filter_keys(params, allowed)
    body = _translate_keys(body, _MWINDOW_TRANSLATIONS)
    return _request(module, api_key, 'editMWindow', body, 'mwindow')


def delete_mwindow(module, api_key, mwindow_id):
    return _request(module, api_key, 'deleteMWindow', {'id': mwindow_id}, 'mwindow')


# --- Per-resource API: public status pages (PSPs) ---------------------------


_PSP_TRANSLATIONS = {
    'sort': PSP_SORT,
    'status': PSP_STATUS,
}


def get_psps(module, api_key):
    success, psps = _request(module, api_key, 'getPSPs', {}, 'psps')
    if not success:
        return success, psps
    if not isinstance(psps, list):
        return True, psps
    for item in psps:
        _translate_psp_response(item)
    return True, psps


def _translate_psp_response(item):
    """API integer IDs -> labels for PSPs."""
    if 'sort' in item and item['sort'] is not None:
        read_sort = {v: k for k, v in PSP_SORT.items()}
        item['sort'] = read_sort.get(item['sort'], item['sort'])
    if 'status' in item and item['status'] is not None:
        read_status = {v: k for k, v in PSP_STATUS.items()}
        item['status'] = read_status.get(item['status'], item['status'])
    # The API returns the custom-domain field as `custom_url` but write requests
    # use `custom_domain`. Mirror so the diff reads it under the write-side name.
    if 'custom_url' in item and 'custom_domain' not in item:
        item['custom_domain'] = item['custom_url']


def new_psp(module, api_key, params):
    # `status` is not allowed on create per upstream; only edit_psp accepts it.
    allowed = {
        'friendly_name',
        'monitors',
        'custom_domain',
        'password',
        'sort',
        'hide_url_links',
    }
    body = _filter_keys(params, allowed)
    body = _translate_keys(body, _PSP_TRANSLATIONS)
    return _request(module, api_key, 'newPSP', body, 'psp')


def edit_psp(module, api_key, params):
    allowed = {
        'id',
        'friendly_name',
        'monitors',
        'custom_domain',
        'password',
        'sort',
        'hide_url_links',
        'status',
    }
    body = _filter_keys(params, allowed)
    body = _translate_keys(body, _PSP_TRANSLATIONS)
    return _request(module, api_key, 'editPSP', body, 'psp')


def delete_psp(module, api_key, psp_id):
    return _request(module, api_key, 'deletePSP', {'id': psp_id}, 'psp')


# --- Per-resource API: alert contacts ---------------------------------------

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
#   no-cache` does not. GET /monitors/{id} is not cached.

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

_MONITORS_V3_CACHE = 'v3monitors'


def _fresh_limit():
    """A page size for GET /monitors that gets around the cache of the API.

    It changes every second and only repeats after 100 seconds, while the
    cache keeps an answer for 60. With up to 200 per page the size itself does
    not matter much, `_list_v3()` follows the pages.
    """
    return 101 + int(time.time()) % 100


def _invalidate_monitor_caches():
    _cache_invalidate('getMonitors')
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


def monitor_from_v3(item):
    """Translate a v3 monitor into the names and values of the module options.

    `item` has been through `_strip_password()`: the digest of the HTTP password
    is passed on as `http_password_digest`, a clear text password is ignored.
    """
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
        'post_type': _reverse(POST_TYPE_V3, item.get('postValueType')),
        'post_value': post_value,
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
        success, items = _list_v3(module, api_key, f'monitors?limit={_fresh_limit()}')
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
    just before, hence `_fresh_limit()`. The monitor itself is then read by
    ID, which is never cached.
    """
    success, monitors = _list_v3(
        module,
        api_key,
        f'monitors?limit={_fresh_limit()}&name={quote(provider["name"])}',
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


# Status read map for alert contacts (write side has no equivalent because
# v2 does not allow create/edit; this is read-only for inspection).
ALERT_CONTACT_STATUS_READ = {
    0: 'not activated',
    1: 'paused',
    2: 'active',
}


def get_alert_contacts(module, api_key):
    success, contacts = _request(
        module, api_key, 'getAlertContacts', {}, 'alert_contacts'
    )
    if not success:
        return success, contacts
    if not isinstance(contacts, list):
        return True, contacts
    for item in contacts:
        _translate_alert_contact_response(item)
    return True, contacts


def _translate_alert_contact_response(item):
    """API integer IDs -> labels for alert contacts."""
    if 'status' in item and item['status'] is not None:
        item['status'] = ALERT_CONTACT_STATUS_READ.get(item['status'], item['status'])
    if 'type' in item and item['type'] is not None:
        item['type'] = ALERT_CONTACT_TYPE_READ.get(item['type'], item['type'])


def delete_alert_contact(module, api_key, contact_id):
    return _request(
        module, api_key, 'deleteAlertContact', {'id': contact_id}, 'alert_contact'
    )


# --- Per-resource API: account ----------------------------------------------


def get_account_details(module, api_key):
    return _request(module, api_key, 'getAccountDetails', {}, 'account')


# --- Idempotency helpers ----------------------------------------------------


def find_by_friendly_name(items, friendly_name):
    """Return the first item whose `friendly_name` exactly equals the argument,
    or None.
    """
    for item in items:
        if item.get('friendly_name') == friendly_name:
            return item
    return None


def resolve_friendly_names(items, names, kind):
    """Resolve a list of friendly_names to a list of integer IDs.

    `items` is the full list returned by e.g. get_alert_contacts. `names` is
    the list of friendly_names supplied by the user. `kind` is a label
    (e.g. 'alert_contact') used in the error message.

    Returns a list of IDs (ints) in the order of `names`. Raises ValueError
    on the first unresolved name.
    """
    by_name = {item.get('friendly_name'): item for item in items}
    out = []
    for name in names:
        if name not in by_name:
            raise ValueError(
                f'{kind} with friendly_name {name!r} not found on UptimeRobot',
            )
        out.append(int(by_name[name]['id']))
    return out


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


def diff_for_update(current, desired, fields):
    """Return the subset of `desired` that differs from `current` for the given
    `fields`. Used to decide whether an edit call is needed and what to send.

    Compares stringified values to side-step type mismatches (e.g. API returns
    an int, user passes a string).
    """
    out = {}
    for field in fields:
        if field not in desired:
            continue
        cur = current.get(field)
        des = desired.get(field)
        if str(cur) != str(des):
            out[field] = des
    return out
