#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the uptimerobot_alert_contact_info module.

main() is driven through the shared ansible module harness. The HTTP layer
is replaced at its lowest level, `fetch_url()` in the uptimerobot
module_util, by a fake that serves canned UptimeRobot v3 responses in the
order they are queued and records every request, so no real API call is
made. The on-disk response cache is redirected into a per-test temporary
directory. Covered: the personal contacts, the integrations and the contacts of the team come back as one list with the names and values of the module options, a contact is listed once, the exact-match friendly_name filter, the module never reports a change, HTTP errors end in fail_json, and the API key never shows up in the result or the module log. The collection import is wired up by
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
    uptimerobot_alert_contact_info as mod,
)

# Not the plain 'linuxfabrik' placeholder: TestApiKeyNotLeaked searches the
# result for the key.
_API_KEY = 'linuxfabrik-ur-api-key'

_PERSONAL = [
    {
        'enableNotificationsFor': 'UpAndDown',
        'friendlyName': 'monitoring@example.com',
        'id': 7068316,
        'sslExpirationReminder': True,
        'status': 'Active',
        'type': 'Email',
        'value': 'monitoring@example.com',
    },
    {
        'enableNotificationsFor': 'Down',
        'friendlyName': None,
        'id': 7068317,
        'sslExpirationReminder': False,
        'status': 'Paused',
        'type': 'ProSms',
        'value': '+41000000000',
    },
]
_INTEGRATIONS = [
    {
        'customHeaders': {'X-Token': 'linuxfabrik'},
        'customValue': '{"postValue":"{\\"text\\": \\"*monitorFriendlyName*\\"}","sendJSON":"1"}',
        'customValue3': '1',
        'customValue4': '0',
        'enableNotificationsFor': 'Up',
        'friendlyName': 'Chat',
        'id': 7068162,
        'sslExpirationReminder': False,
        'status': 'Active',
        'type': 'Webhook',
        'value': 'https://chat.example.com/hooks/linuxfabrik',
    },
    {
        'customHeaders': None,
        'customValue': None,
        'enableNotificationsFor': 'UpAndDown',
        'friendlyName': 'Ops channel',
        'id': 7068163,
        'sslExpirationReminder': False,
        'status': 'Active',
        'type': 'Slack',
        'value': 'https://hooks.example.com/linuxfabrik',
    },
]
_TEAM = [
    {
        'notifyOnly': False,
        'orgAlertContactId': None,
        'alertContacts': [
            # the personal contacts are listed here once more
            {
                'id': 7068316,
                'name': 'monitoring@example.com',
                'status': 'Active',
                'type': 'Email',
                'value': 'monitoring@example.com',
            },
        ],
    },
    {
        'notifyOnly': True,
        'orgAlertContactId': 20001,
        'alertContacts': [
            {
                'id': 7068318,
                'name': 'team@example.com',
                'recurrence': 0,
                'status': 'Active',
                'threshold': 0,
                'type': 'Email',
                'value': 'team@example.com',
            },
        ],
    },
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

    def _queue(self, personal=None, integrations=None, team=None):
        for items, default in ((personal, _PERSONAL), (integrations, _INTEGRATIONS)):
            data = default if items is None else items
            self.fake.responses.append((200, {'data': data, 'nextLink': None}))
        self.fake.responses.append((200, _TEAM if team is None else team))


class TestListAlertContacts(_ModuleTestCase):
    def test_returns_all_kinds_as_one_list(self):
        self._queue()
        result = self._run({'api_key': _API_KEY})
        self.assertFalse(result['changed'])
        self.assertEqual(result['debug'], {'operation': 'list', 'count': 5})
        self.assertEqual(
            [
                (c['id'], c['kind'], c['type'], c['status'], c['friendly_name'])
                for c in result['alert_contacts']
            ],
            [
                (7068316, 'personal', 'email', 'active', 'monitoring@example.com'),
                (7068317, 'personal', 'prosms', 'paused', ''),
                (7068162, 'integration', 'webhook', 'active', 'Chat'),
                (7068163, 'integration', 'slack', 'active', 'Ops channel'),
                (7068318, 'team', 'email', 'active', 'team@example.com'),
            ],
        )

    def test_personal_contact(self):
        self._queue()
        result = self._run({'api_key': _API_KEY})
        self.assertEqual(
            result['alert_contacts'][0],
            {
                'friendly_name': 'monitoring@example.com',
                'id': 7068316,
                'kind': 'personal',
                'notify_on': 'up_and_down',
                'ssl_expiration_reminder': True,
                'status': 'active',
                'type': 'email',
                'value': 'monitoring@example.com',
            },
        )
        self.assertEqual(result['alert_contacts'][1]['notify_on'], 'down')

    def test_webhook_settings_are_unpacked(self):
        self._queue()
        result = self._run({'api_key': _API_KEY})
        self.assertEqual(
            result['alert_contacts'][2],
            {
                'custom_http_headers': {'X-Token': 'linuxfabrik'},
                'friendly_name': 'Chat',
                'id': 7068162,
                'kind': 'integration',
                'notify_on': 'up',
                'post_value': '{"text": "*monitorFriendlyName*"}',
                'send_as_json': True,
                'send_as_post_parameters': True,
                'send_as_query_string': False,
                'ssl_expiration_reminder': False,
                'status': 'active',
                'type': 'webhook',
                'value': 'https://chat.example.com/hooks/linuxfabrik',
            },
        )
        # other integrations carry no webhook settings
        self.assertNotIn('post_value', result['alert_contacts'][3])

    def test_team_contact_has_only_what_the_api_tells(self):
        self._queue()
        result = self._run({'api_key': _API_KEY})
        self.assertEqual(
            result['alert_contacts'][4],
            {
                'friendly_name': 'team@example.com',
                'id': 7068318,
                'kind': 'team',
                'status': 'active',
                'type': 'email',
                'value': 'team@example.com',
            },
        )

    def test_reads_the_three_lists_once(self):
        self._queue()
        self._run({'api_key': _API_KEY})
        self.assertEqual(
            self._paths(),
            ['alert-contacts', 'integrations', 'user/all-alert-contacts'],
        )
        for request in self.fake.requests:
            self.assertEqual(request['method'], 'GET')
            self.assertEqual(request['headers']['Authorization'], 'Bearer ' + _API_KEY)

    def test_empty_account(self):
        self._queue([], [], [])
        result = self._run({'api_key': _API_KEY})
        self.assertEqual(result['alert_contacts'], [])
        self.assertEqual(result['debug']['count'], 0)

    def test_check_mode_still_reads(self):
        self._queue()
        result = self._run({'api_key': _API_KEY, '_ansible_check_mode': True})
        self.assertFalse(result['changed'])
        self.assertEqual(len(result['alert_contacts']), 5)


class TestFriendlyNameFilter(_ModuleTestCase):
    def test_exact_match_returns_one_element_list(self):
        self._queue()
        result = self._run({'api_key': _API_KEY, 'friendly_name': 'Chat'})
        self.assertEqual([c['id'] for c in result['alert_contacts']], [7068162])
        self.assertEqual(result['debug']['count'], 1)

    def test_no_match_returns_empty_list(self):
        for name in ('missing', 'chat', 'monitoring'):
            with self.subTest(name=name):
                self._queue()
                result = self._run({'api_key': _API_KEY, 'friendly_name': name})
                self.assertEqual(result['alert_contacts'], [])
                # drop the cached response so every subtest hits the fake
                shutil.rmtree(self.cache_dir, ignore_errors=True)


class TestErrors(_ModuleTestCase):
    def test_http_error_is_reported(self):
        self.fake.responses.append((500, 'HTTP Error 500: Internal Server Error'))
        result = self._fail({'api_key': _API_KEY})
        self.assertIn('Could not list alert contacts', result['msg'])
        self.assertIn('HTTP 500', result['msg'])

    def test_error_on_a_later_list_fails_without_partial_result(self):
        self.fake.responses.append((200, {'data': _PERSONAL, 'nextLink': None}))
        self.fake.responses.append((200, {'data': _INTEGRATIONS, 'nextLink': None}))
        self.fake.responses.append((503, 'HTTP Error 503: Service Unavailable'))
        result = self._fail({'api_key': _API_KEY})
        self.assertIn('HTTP 503', result['msg'])
        self.assertNotIn('alert_contacts', result)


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
