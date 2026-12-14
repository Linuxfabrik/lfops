#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the uptimerobot_account_info module.

main() is driven through the shared ansible module harness. The HTTP layer
is replaced at its lowest level, `fetch_url()` in the uptimerobot
module_util, by a fake that serves canned UptimeRobot v3 responses in the
order they are queued and records every request, so no real API call is
made. The on-disk response cache is redirected into a per-test temporary
directory. Covered: the account comes back with its keys in snake case, where the API key is taken from (argument, file, environment), the module never reports a change, HTTP and transport errors end in fail_json, and the API key never shows up in the result or the module log. The collection import is wired up by
tests/conftest.py.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import io
import json
import os
import shutil
import tempfile
import unittest
import unittest.mock

import ansible_harness
from ansible.module_utils import basic
from ansible_collections.linuxfabrik.lfops.plugins.module_utils import uptimerobot as ur
from ansible_collections.linuxfabrik.lfops.plugins.modules import (
    uptimerobot_account_info as mod,
)

# Not the plain 'linuxfabrik' placeholder: TestApiKeyNotLeaked searches the
# result for the key.
_API_KEY = 'linuxfabrik-ur-api-key'

_ACCOUNT = {
    'activeSubscription': {
        'expirationDate': '2027-01-12T15:57:06Z',
        'monitorLimit': 50,
        'plan': 'Solo',
        'status': 'active',
    },
    'dependencyMonitorLimit': 10,
    'dependencyMonitorsCount': 2,
    'email': 'user@example.com',
    'fullName': 'Example User',
    'monitorLimit': 50,
    'monitorsCount': 10,
    'smsCredits': 0,
}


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

    def _queue(self):
        self.fake.responses.append((200, _ACCOUNT))


class TestAccountDetails(_ModuleTestCase):
    def test_returns_account_with_snake_case_keys(self):
        self._queue()
        result = self._run({'api_key': _API_KEY})
        self.assertFalse(result['changed'])
        self.assertEqual(
            result['account'],
            {
                'active_subscription': {
                    'expiration_date': '2027-01-12T15:57:06Z',
                    'monitor_limit': 50,
                    'plan': 'Solo',
                    'status': 'active',
                },
                'dependency_monitor_limit': 10,
                'dependency_monitors_count': 2,
                'email': 'user@example.com',
                'full_name': 'Example User',
                'monitor_limit': 50,
                'monitors_count': 10,
                'sms_credits': 0,
            },
        )
        self.assertEqual(result['debug']['operation'], 'read')
        self.assertEqual(result['debug']['fields'], sorted(result['account']))

    def test_reads_the_account_once(self):
        self._queue()
        self._run({'api_key': _API_KEY})
        self.assertEqual(self._paths(), ['user/me'])
        request = self.fake.requests[0]
        self.assertEqual(request['method'], 'GET')
        self.assertEqual(request['headers']['Authorization'], 'Bearer ' + _API_KEY)

    def test_check_mode_still_reads(self):
        self._queue()
        result = self._run({'api_key': _API_KEY, '_ansible_check_mode': True})
        self.assertFalse(result['changed'])
        self.assertEqual(result['account']['monitor_limit'], 50)


class TestApiKeyResolution(_ModuleTestCase):
    def setUp(self):
        super().setUp()
        self.tmp_dir = tempfile.mkdtemp(prefix='lfops_uptimerobot_key_')
        env_patcher = unittest.mock.patch.dict(os.environ)
        env_patcher.start()
        self._patchers.append(env_patcher)
        os.environ.pop(ur.ENV_API_KEY, None)

    def tearDown(self):
        super().tearDown()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _sent_key(self):
        return self.fake.requests[0]['headers']['Authorization']

    def test_key_from_file(self):
        key_file = os.path.join(self.tmp_dir, 'uptimerobot')
        with open(key_file, 'w') as fh:
            fh.write('linuxfabrik-from-file\n')
        self._queue()
        self._run({'api_key_file': key_file})
        self.assertEqual(self._sent_key(), 'Bearer linuxfabrik-from-file')

    def test_argument_wins_over_file(self):
        key_file = os.path.join(self.tmp_dir, 'uptimerobot')
        with open(key_file, 'w') as fh:
            fh.write('linuxfabrik-from-file\n')
        self._queue()
        self._run({'api_key': _API_KEY, 'api_key_file': key_file})
        self.assertEqual(self._sent_key(), 'Bearer ' + _API_KEY)

    def test_key_from_environment(self):
        os.environ[ur.ENV_API_KEY] = 'linuxfabrik-from-env'
        self._queue()
        self._run({'api_key_file': os.path.join(self.tmp_dir, 'missing')})
        self.assertEqual(self._sent_key(), 'Bearer linuxfabrik-from-env')

    def test_no_key_fails_without_calling_the_api(self):
        result = self._fail({'api_key_file': os.path.join(self.tmp_dir, 'missing')})
        self.assertIn('No UptimeRobot API key found', result['msg'])
        self.assertEqual(self.fake.requests, [])


class TestErrors(_ModuleTestCase):
    def test_http_error_is_reported(self):
        self.fake.responses.append((500, 'HTTP Error 500: Internal Server Error'))
        result = self._fail({'api_key': _API_KEY})
        self.assertIn('Could not fetch UptimeRobot account details', result['msg'])
        self.assertIn('HTTP 500', result['msg'])

    def test_connection_error_is_reported(self):
        self.fake.responses.append((-1, 'Request failed: <urlopen error timed out>'))
        result = self._fail({'api_key': _API_KEY})
        self.assertIn('timed out', result['msg'])

    def test_non_json_body_is_reported(self):
        self.fake.responses.append((200, b'<html>maintenance</html>'))
        result = self._fail({'api_key': _API_KEY})
        self.assertIn('Could not parse JSON', result['msg'])

    def test_unexpected_answer_is_reported(self):
        self.fake.responses.append((200, ['not', 'an', 'object']))
        result = self._fail({'api_key': _API_KEY})
        self.assertIn('Unexpected answer', result['msg'])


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
