#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the uptimerobot_psp_info module.

main() is driven through the shared ansible module harness. The HTTP layer
is replaced at its lowest level, `fetch_url()` in the uptimerobot
module_util, by a fake that serves canned UptimeRobot v3 responses in the
order they are queued and records every request, so no real API call is
made. The on-disk response cache is redirected into a per-test temporary
directory. Covered: the pages come back with the names and values of the module options, a page that shows all monitors, the exact-match friendly_name filter, the module never reports a change, HTTP errors end in fail_json, and the API key never shows up in the result or the module log. The collection import is wired up by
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
    uptimerobot_psp_info as mod,
)

# Not the plain 'linuxfabrik' placeholder: TestApiKeyNotLeaked searches the
# result for the key.
_API_KEY = 'linuxfabrik-ur-api-key'


def _psp(psp_id, name, **fields):
    """One public status page as v3 returns it."""
    psp = {
        'customDomain': '',
        'friendlyName': name,
        'hideUrlLinks': False,
        'id': psp_id,
        'isPasswordSet': False,
        'monitorIds': [],
        'monitorsCount': 0,
        'status': 'ENABLED',
        'urlKey': 'linuxfabrik' + str(psp_id),
    }
    psp.update(fields)
    return psp


_PSPS = [
    _psp(4321, 'Status - example.com', monitorIds=[805000102, 805000101]),
    _psp(
        4322,
        'Internal status',
        customDomain='status.example.com',
        hideUrlLinks=True,
        isPasswordSet=True,
        monitorIds=[0],
        status='PAUSED',
    ),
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

    def _queue(self, psps=None):
        data = _PSPS if psps is None else psps
        self.fake.responses.append((200, {'data': data, 'nextLink': None}))


class TestListPsps(_ModuleTestCase):
    def test_returns_psps_with_the_names_of_the_module_options(self):
        self._queue()
        result = self._run({'api_key': _API_KEY})
        self.assertFalse(result['changed'])
        self.assertEqual(result['debug'], {'operation': 'list', 'count': 2})
        self.assertEqual(
            result['psps'],
            [
                {
                    'custom_domain': '',
                    'friendly_name': 'Status - example.com',
                    'hide_url_links': False,
                    'id': 4321,
                    'monitors': [805000101, 805000102],
                    'password_set': False,
                    'standard_url': 'https://stats.uptimerobot.com/linuxfabrik4321',
                    'status': 'active',
                },
                {
                    'custom_domain': 'status.example.com',
                    'friendly_name': 'Internal status',
                    'hide_url_links': True,
                    'id': 4322,
                    # stands for every monitor of the account
                    'monitors': [0],
                    'password_set': True,
                    'standard_url': 'https://stats.uptimerobot.com/linuxfabrik4322',
                    'status': 'paused',
                },
            ],
        )

    def test_reads_the_list_once(self):
        self._queue()
        self._run({'api_key': _API_KEY})
        self.assertEqual(self._paths(), ['psps'])
        request = self.fake.requests[0]
        self.assertEqual(request['method'], 'GET')
        self.assertEqual(request['headers']['Authorization'], 'Bearer ' + _API_KEY)

    def test_empty_account(self):
        self._queue([])
        result = self._run({'api_key': _API_KEY})
        self.assertEqual(result['psps'], [])
        self.assertEqual(result['debug']['count'], 0)

    def test_check_mode_still_reads(self):
        self._queue()
        result = self._run({'api_key': _API_KEY, '_ansible_check_mode': True})
        self.assertFalse(result['changed'])
        self.assertEqual(len(result['psps']), 2)


class TestFriendlyNameFilter(_ModuleTestCase):
    def test_exact_match_returns_one_element_list(self):
        self._queue()
        result = self._run({'api_key': _API_KEY, 'friendly_name': 'Internal status'})
        self.assertEqual([p['id'] for p in result['psps']], [4322])
        self.assertEqual(result['debug']['count'], 1)

    def test_no_match_returns_empty_list(self):
        self._queue()
        result = self._run({'api_key': _API_KEY, 'friendly_name': 'internal status'})
        self.assertEqual(result['psps'], [])


class TestErrors(_ModuleTestCase):
    def test_http_error_is_reported(self):
        self.fake.responses.append((500, 'HTTP Error 500: Internal Server Error'))
        result = self._fail({'api_key': _API_KEY})
        self.assertIn('Could not list PSPs', result['msg'])
        self.assertIn('HTTP 500', result['msg'])

    def test_unexpected_answer_is_reported(self):
        self.fake.responses.append((200, ['not', 'an', 'object']))
        result = self._fail({'api_key': _API_KEY})
        self.assertIn('Could not list PSPs', result['msg'])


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
