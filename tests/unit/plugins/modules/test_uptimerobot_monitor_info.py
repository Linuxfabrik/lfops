#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the uptimerobot_monitor_info module.

main() is driven through the shared ansible module harness. The HTTP layer
is replaced at its lowest level, `fetch_url()` in the uptimerobot
module_util, by a fake that serves canned UptimeRobot v3 responses in the
order they are queued and records every request, so no real API call is
made. The on-disk response cache is redirected into a per-test temporary
directory. Covered: the monitors come back with the names and values of the module options and without the HTTP password, third-party providers are left out, the search and friendly_name filters, pages are followed to the last one, one retry after a rate limit, the module never reports a change, HTTP errors end in fail_json, and the API key never shows up in the result or the module log. The collection import is wired up by
tests/conftest.py.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import io
import json
import shutil
import tempfile
import unittest
import unittest.mock

import ansible_harness
from ansible.module_utils import basic
from ansible_collections.linuxfabrik.lfops.plugins.module_utils import uptimerobot as ur
from ansible_collections.linuxfabrik.lfops.plugins.modules import (
    uptimerobot_monitor_info as mod,
)

# Not the plain 'linuxfabrik' placeholder: TestApiKeyNotLeaked searches the
# result for the key.
_API_KEY = 'linuxfabrik-ur-api-key'


def _monitor(monitor_id, name, **fields):
    """One monitor as v3 returns it (the fields the module looks at)."""
    monitor = {
        'assignedAlertContacts': [],
        'friendlyName': name,
        'httpMethodType': 'GET',
        'httpPassword': '',
        'id': monitor_id,
        'interval': 300,
        'maintenanceWindows': [],
        'status': 'UP',
        'tags': [],
        'timeout': 30,
        'type': 'HTTP',
        'url': 'https://www.example.com',
    }
    monitor.update(fields)
    return monitor


_MONITORS = [
    _monitor(805000101, '001 www.example.com', httpPassword='linuxfabrik-secret'),
    _monitor(
        805000102,
        '001 mail.example.com',
        status='PAUSED',
        type='PORT',
        url='mail.example.com',
        port=25,
    ),
    _monitor(805000103, '002 WWW.example.org', status='DOWN'),
    _monitor(805000104, 'GitHub', type='THIRD_PARTY_SERVICE'),
]


class _FakeFetchUrl:
    """Stand-in for fetch_url() in the uptimerobot module_util.

    Serves the queued (HTTP status, payload) tuples in order and records
    every request (method, URL and headers). For a status other than 2xx
    the payload is the error message fetch_url() would put into
    `info['msg']`.
    """

    def __init__(self):
        self.responses = []
        self.requests = []

    def __call__(self, module, url, data=None, headers=None, method=None, **_kwargs):
        self.requests.append({'url': url, 'method': method, 'headers': headers})
        if not self.responses:
            raise AssertionError(f'unexpected API call to {url}')
        status, payload = self.responses.pop(0)
        info = {'status': status, 'url': url}
        if status < 200 or status >= 300:
            info['msg'] = payload
            return None, info
        if isinstance(payload, bytes):
            return io.BytesIO(payload), info
        return io.BytesIO(json.dumps(payload).encode('utf-8')), info


class _ModuleTestCase(unittest.TestCase):
    def setUp(self):
        self.cache_dir = tempfile.mkdtemp(prefix='lfops_uptimerobot_cache_')
        self.fake = _FakeFetchUrl()
        self.log_lines = []
        log_lines = self.log_lines

        def _log(module, msg, log_args=None):
            log_lines.append(msg)

        self._patchers = [
            unittest.mock.patch.object(ur, 'fetch_url', self.fake),
            unittest.mock.patch.object(ur, 'CACHE_DIR', self.cache_dir),
            unittest.mock.patch.object(basic.AnsibleModule, 'log', _log),
            ansible_harness.patch_module(),
        ]
        for p in self._patchers:
            p.start()

    def tearDown(self):
        for p in reversed(self._patchers):
            p.stop()
        shutil.rmtree(self.cache_dir, ignore_errors=True)

    def _run(self, args):
        ansible_harness.set_module_args(args)
        try:
            mod.main()
        except ansible_harness.AnsibleExitJson as exc:
            return exc.args[0]
        raise AssertionError('module did not call exit_json')

    def _fail(self, args):
        ansible_harness.set_module_args(args)
        with self.assertRaises(ansible_harness.AnsibleFailJson) as ctx:
            mod.main()
        return ctx.exception.args[0]

    def _paths(self):
        return [r['url'].split('/v3/', 1)[1].split('?')[0] for r in self.fake.requests]

    def _queue(self, monitors=None):
        data = _MONITORS if monitors is None else monitors
        self.fake.responses.append((200, {'data': data, 'nextLink': None}))


class TestListMonitors(_ModuleTestCase):
    def test_returns_monitors_with_the_names_of_the_module_options(self):
        self._queue()
        result = self._run({'api_key': _API_KEY})
        self.assertFalse(result['changed'])
        self.assertEqual(result['debug'], {'operation': 'list', 'count': 3})
        self.assertEqual(
            [
                (m['id'], m['friendly_name'], m['type'], m['status'])
                for m in result['monitors']
            ],
            [
                (805000101, '001 www.example.com', 'http', 'up'),
                (805000102, '001 mail.example.com', 'port', 'paused'),
                (805000103, '002 WWW.example.org', 'http', 'down'),
            ],
        )
        self.assertEqual(result['monitors'][0]['interval'], 300)
        self.assertEqual(result['monitors'][1]['port'], 25)

    def test_http_password_is_not_returned(self):
        self._queue()
        result = self._run({'api_key': _API_KEY})
        self.assertNotIn('linuxfabrik-secret', json.dumps(result))

    def test_providers_are_left_out(self):
        self._queue()
        result = self._run({'api_key': _API_KEY})
        self.assertNotIn('GitHub', [m['friendly_name'] for m in result['monitors']])

    def test_reads_the_list_once(self):
        self._queue()
        self._run({'api_key': _API_KEY})
        self.assertEqual(self._paths(), ['monitors'])
        self.assertEqual(self.fake.requests[0]['method'], 'GET')

    def test_empty_account(self):
        self._queue([])
        result = self._run({'api_key': _API_KEY})
        self.assertEqual(result['monitors'], [])
        self.assertEqual(result['debug']['count'], 0)

    def test_check_mode_still_reads(self):
        self._queue()
        result = self._run({'api_key': _API_KEY, '_ansible_check_mode': True})
        self.assertFalse(result['changed'])
        self.assertEqual(len(result['monitors']), 3)


class TestFilters(_ModuleTestCase):
    def test_search_is_a_case_insensitive_substring(self):
        self._queue()
        result = self._run({'api_key': _API_KEY, 'search': 'www'})
        self.assertEqual([m['id'] for m in result['monitors']], [805000101, 805000103])
        # filtered on our side: the request is the same as without `search`
        self.assertNotIn('www', self.fake.requests[0]['url'])

    def test_friendly_name_exact_match(self):
        self._queue()
        result = self._run(
            {'api_key': _API_KEY, 'friendly_name': '001 mail.example.com'}
        )
        self.assertEqual([m['id'] for m in result['monitors']], [805000102])
        self.assertEqual(result['debug']['count'], 1)

    def test_friendly_name_no_match(self):
        self._queue()
        result = self._run({'api_key': _API_KEY, 'friendly_name': '001 mail'})
        self.assertEqual(result['monitors'], [])

    def test_search_and_friendly_name_combined(self):
        self._queue()
        result = self._run(
            {
                'api_key': _API_KEY,
                'search': '002',
                'friendly_name': '001 www.example.com',
            }
        )
        self.assertEqual(result['monitors'], [])


class TestPagination(_ModuleTestCase):
    def test_follows_the_next_link(self):
        next_link = ur.API_BASE_V3 + 'monitors?limit=150&cursor=805000102'
        self.fake.responses.append(
            (200, {'data': _MONITORS[:2], 'nextLink': next_link})
        )
        self.fake.responses.append((200, {'data': _MONITORS[2:], 'nextLink': None}))
        result = self._run({'api_key': _API_KEY})
        self.assertEqual(len(result['monitors']), 3)
        self.assertEqual(self.fake.requests[1]['url'], next_link)

    def test_error_on_later_page_fails_without_partial_result(self):
        next_link = ur.API_BASE_V3 + 'monitors?limit=150&cursor=805000102'
        self.fake.responses.append(
            (200, {'data': _MONITORS[:2], 'nextLink': next_link})
        )
        self.fake.responses.append((500, 'HTTP Error 500: Internal Server Error'))
        result = self._fail({'api_key': _API_KEY})
        self.assertIn('HTTP 500', result['msg'])
        self.assertNotIn('monitors', result)


class TestRateLimit(_ModuleTestCase):
    def test_retries_once_after_429(self):
        self.fake.responses.append((429, 'HTTP Error 429: Too Many Requests'))
        self._queue()
        with unittest.mock.patch.object(ur.time, 'sleep') as sleep:
            result = self._run({'api_key': _API_KEY})
        self.assertEqual(len(self.fake.requests), 2)
        self.assertEqual(sleep.call_count, 1)
        self.assertEqual(len(result['monitors']), 3)

    def test_second_429_fails(self):
        self.fake.responses.append((429, 'HTTP Error 429: Too Many Requests'))
        self.fake.responses.append((429, 'HTTP Error 429: Too Many Requests'))
        with unittest.mock.patch.object(ur.time, 'sleep'):
            result = self._fail({'api_key': _API_KEY})
        self.assertEqual(len(self.fake.requests), 2)
        self.assertIn('HTTP 429', result['msg'])


class TestErrors(_ModuleTestCase):
    def test_http_error_is_reported(self):
        self.fake.responses.append((500, 'HTTP Error 500: Internal Server Error'))
        result = self._fail({'api_key': _API_KEY})
        self.assertIn('Could not list monitors', result['msg'])
        self.assertIn('HTTP 500', result['msg'])


class TestApiKeyNotLeaked(_ModuleTestCase):
    def test_not_in_result_or_log(self):
        self._queue()
        result = self._run({'api_key': _API_KEY})
        self.assertNotIn(_API_KEY, json.dumps(result))
        for line in self.log_lines:
            self.assertNotIn(_API_KEY, line)

    def test_not_in_failure_message(self):
        self.fake.responses.append((401, 'HTTP Error 401: Unauthorized'))
        result = self._fail({'api_key': _API_KEY})
        self.assertNotIn(_API_KEY, json.dumps(result))
        for line in self.log_lines:
            self.assertNotIn(_API_KEY, line)


if __name__ == '__main__':
    unittest.main()
