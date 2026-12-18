#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the uptimerobot_mwindow_info module.

main() is driven through the shared ansible module harness. The HTTP layer
is replaced at its lowest level, `fetch_url()` in the uptimerobot
module_util, by a fake that serves canned UptimeRobot v3
`GET /maintenance-windows` responses and records every request, so no real
API call is made. The on-disk response cache is redirected into a per-test
temporary directory. Covered: the windows come back with the names and
values of the module options, weekdays as labels while monthly day numbers
are passed through, the exact-match friendly_name filter, pages are
followed to the last one, the module never reports a change, HTTP errors
end in fail_json, and the API key never shows up in the result or the
module log. The collection import is wired up by tests/conftest.py.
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
    uptimerobot_mwindow_info as mod,
)

# Not the plain 'linuxfabrik' placeholder: TestApiKeyNotLeaked searches the
# result for the key.
_API_KEY = 'linuxfabrik-ur-api-key'


def _mwindow(mwindow_id, name, interval, days, status='active', **fields):
    """One maintenance window as v3 returns it."""
    window = {
        'date': None,
        'days': days,
        'duration': 120,
        'id': mwindow_id,
        'interval': interval,
        'monitorIds': [],
        'name': name,
        'status': status,
        'time': '03:30:00',
    }
    window.update(fields)
    return window


def _page(mwindows, next_link=None):
    return {'data': mwindows, 'nextLink': next_link}


def _account_page():
    return _page(
        [
            _mwindow(581, 'migration', 'once', [], status='paused', date='2027-06-01'),
            _mwindow(582, 'daily 03:30-05:30', 'daily', [0], monitorIds=[7, 3]),
            _mwindow(583, 'weekly mon-wed-fri 03:30-05:30', 'weekly', [1, 3, 5]),
            _mwindow(584, 'weekly sun 03:30-05:30', 'weekly', [7]),
            _mwindow(585, 'monthly 15-28 03:30-05:30', 'monthly', [15, 28]),
        ]
    )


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


class TestListMwindows(_ModuleTestCase):
    def test_returns_windows_with_labels(self):
        self.fake.responses.append((200, _account_page()))
        result = self._run({'api_key': _API_KEY})
        self.assertFalse(result['changed'])
        self.assertEqual(result['debug'], {'operation': 'list', 'count': 5})
        self.assertEqual(
            [
                (w['id'], w['type'], w.get('value'), w['status'])
                for w in result['mwindows']
            ],
            [
                (581, 'once', None, 'paused'),
                (582, 'daily', None, 'active'),
                (583, 'weekly', 'mon-wed-fri', 'active'),
                (584, 'weekly', 'sun', 'active'),
                # day-of-month numbers are not weekday IDs
                (585, 'monthly', '15-28', 'active'),
            ],
        )
        self.assertEqual(
            result['mwindows'][2],
            {
                'days': [1, 3, 5],
                'duration': 120,
                'friendly_name': 'weekly mon-wed-fri 03:30-05:30',
                'id': 583,
                'monitor_ids': [],
                'start_time': '03:30',
                'status': 'active',
                'type': 'weekly',
                'value': 'mon-wed-fri',
            },
        )
        self.assertEqual(result['mwindows'][0]['start_time'], '2027-06-01 03:30')
        self.assertEqual(result['mwindows'][1]['days'], [])
        self.assertEqual(result['mwindows'][1]['monitor_ids'], [3, 7])

    def test_monthly_days_one_to_seven_are_not_weekdays(self):
        # the day-of-month range 1..7 overlaps with the weekday IDs mon..sun
        self.fake.responses.append(
            (
                200,
                _page(
                    [
                        _mwindow(586, 'monthly 1', 'monthly', [1]),
                        _mwindow(587, 'monthly 1-15', 'monthly', [1, 15]),
                        _mwindow(588, 'monthly 7-28', 'monthly', [7, 28]),
                    ]
                ),
            )
        )
        result = self._run({'api_key': _API_KEY})
        self.assertEqual(
            [w['value'] for w in result['mwindows']], ['1', '1-15', '7-28']
        )

    def test_reads_the_list_once_with_the_key_as_bearer_token(self):
        self.fake.responses.append((200, _account_page()))
        self._run({'api_key': _API_KEY})
        self.assertEqual(len(self.fake.requests), 1)
        request = self.fake.requests[0]
        self.assertEqual(request['method'], 'GET')
        self.assertRegex(
            request['url'],
            r'^https://api\.uptimerobot\.com/v3/maintenance-windows\?limit=\d+$',
        )
        self.assertEqual(request['headers']['Authorization'], 'Bearer ' + _API_KEY)

    def test_empty_account(self):
        self.fake.responses.append((200, _page([])))
        result = self._run({'api_key': _API_KEY})
        self.assertEqual(result['mwindows'], [])
        self.assertEqual(result['debug']['count'], 0)

    def test_check_mode_still_reads(self):
        self.fake.responses.append((200, _account_page()))
        result = self._run({'api_key': _API_KEY, '_ansible_check_mode': True})
        self.assertFalse(result['changed'])
        self.assertEqual(len(result['mwindows']), 5)


class TestFriendlyNameFilter(_ModuleTestCase):
    def test_exact_match_returns_one_element_list(self):
        self.fake.responses.append((200, _account_page()))
        result = self._run(
            {'api_key': _API_KEY, 'friendly_name': 'weekly mon-wed-fri 03:30-05:30'}
        )
        self.assertEqual(len(result['mwindows']), 1)
        self.assertEqual(result['mwindows'][0]['id'], 583)
        self.assertEqual(result['mwindows'][0]['value'], 'mon-wed-fri')
        self.assertEqual(result['debug']['count'], 1)

    def test_no_match_returns_empty_list(self):
        for name in ('missing', 'weekly', 'DAILY 03:30-05:30'):
            with self.subTest(name=name):
                self.fake.responses.append((200, _account_page()))
                result = self._run({'api_key': _API_KEY, 'friendly_name': name})
                self.assertEqual(result['mwindows'], [])
                self.assertEqual(result['debug']['count'], 0)
                # drop the cached response so every subtest hits the fake
                shutil.rmtree(self.cache_dir, ignore_errors=True)


class TestPagination(_ModuleTestCase):
    def test_follows_the_next_link(self):
        first = [_mwindow(i, f'daily {i:03d}', 'daily', []) for i in range(50)]
        second = [_mwindow(i, f'daily {i:03d}', 'daily', []) for i in range(50, 55)]
        next_link = ur.API_BASE_V3 + 'maintenance-windows?limit=150&cursor=49'
        self.fake.responses.append((200, _page(first, next_link)))
        self.fake.responses.append((200, _page(second)))
        result = self._run({'api_key': _API_KEY})
        self.assertEqual([w['id'] for w in result['mwindows']], list(range(55)))
        self.assertEqual(self.fake.requests[1]['url'], next_link)


class TestErrors(_ModuleTestCase):
    def test_http_error_is_reported(self):
        self.fake.responses.append((500, 'HTTP Error 500: Internal Server Error'))
        result = self._fail({'api_key': _API_KEY})
        self.assertIn('Could not list maintenance windows', result['msg'])
        self.assertIn('HTTP 500', result['msg'])

    def test_unexpected_answer_is_reported(self):
        self.fake.responses.append((200, ['not', 'an', 'object']))
        result = self._fail({'api_key': _API_KEY})
        self.assertIn('Could not list maintenance windows', result['msg'])


class TestApiKeyNotLeaked(_ModuleTestCase):
    def test_not_in_result_or_log(self):
        self.fake.responses.append((200, _account_page()))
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
