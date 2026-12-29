#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the uptimerobot_monitor module.

main() is driven through the shared ansible module harness against an
in-memory fake of the UptimeRobot API. The fake replaces `fetch_url` in
the uptimerobot module_util, which is the only place that talks HTTP, so
request encoding, error handling and translation run for real. It serves
the v3 monitor endpoints with the quirks seen on the real API (`interval`
and `timeout` required on create, an unknown body field rejected, pausing
as a call of its own, the HTTP password in clear text, a DELETE answered
without a body, the region and the response time threshold written with
other fields than they are read from, `config` merged key by key on update
and a null in it fatal on create) plus the v3 monitor groups, maintenance
windows and alert contacts, and records every call. The on-disk read cache
is pointed at a fresh temporary directory per test. The collection import
is wired up by tests/conftest.py.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import copy
import io
import json
import os
import shutil
import tempfile
import unittest
import unittest.mock
from urllib.parse import urlsplit

import ansible_harness
from ansible_collections.linuxfabrik.lfops.plugins.module_utils import uptimerobot as ur
from ansible_collections.linuxfabrik.lfops.plugins.modules import (
    uptimerobot_monitor as mod,
)

API_KEY = 'linuxfabrik'
NAME = '001 www.example.com'
URL = 'https://www.example.com'

# one personal contact, and one of the team that only the list of all users has
_CONTACTS = [
    {'id': 7068316, 'friendlyName': 'monitoring@example.com', 'type': 'Email'},
]
_TEAM_CONTACTS = [
    {
        'alertContacts': [
            {'id': 7068316, 'name': 'monitoring@example.com', 'type': 'Email'},
            {'id': 7068317, 'name': 'ops@example.com', 'type': 'Email'},
        ],
    },
]
_MWINDOWS = [
    {'id': 254625, 'name': 'daily 03:00-05:00', 'interval': 'daily', 'days': []},
    {'id': 254626, 'name': 'weekly mon 03:30-05:30', 'interval': 'weekly', 'days': [1]},
]
_GROUPS = [{'id': 40405, 'name': 'Websites'}]

_WRITABLE = frozenset(
    (
        'assignedAlertContacts',
        'authType',
        'checkSSLErrors',
        'config',
        'customFields',
        'customHttpHeaders',
        'domainExpirationReminder',
        'followRedirections',
        'friendlyName',
        'gracePeriod',
        'groupId',
        'httpMethodType',
        'httpPassword',
        'httpUsername',
        'interval',
        'keywordCaseType',
        'keywordType',
        'keywordValue',
        'maintenanceWindowsIds',
        'port',
        'portAlertCondition',
        'postValueData',
        'postValueType',
        'regionData',
        'responseTimeThreshold',
        'responseTimeThresholdMode',
        'sslExpirationReminder',
        'successHttpResponseCodes',
        'tagNames',
        'timeout',
        'type',
        'url',
    )
)


def _contact(contact_id, threshold=0, recurrence=0):
    return {
        'alertContactId': contact_id,
        'recurrence': recurrence,
        'threshold': threshold,
    }


def _monitor(monitor_id=805000001, **fields):
    """A HTTP monitor the way v3 reports one that was created with defaults."""
    monitor = {
        'assignedAlertContacts': [],
        'authType': 'HTTP_BASIC',
        'autoThresholds': {},
        'checkSSLErrors': True,
        'config': None,
        'customFields': None,
        'customHttpHeaders': {},
        'domainExpirationReminder': True,
        'followRedirections': True,
        'friendlyName': NAME,
        'gracePeriod': 30,
        'groupId': 0,
        'heartbeatUrl': None,
        'httpMethodType': 'GET',
        'httpPassword': '',
        'httpUsername': '',
        'id': monitor_id,
        'interval': 60,
        'keywordCaseType': 0,
        'keywordType': None,
        'keywordValue': '',
        'maintenanceWindows': [],
        'port': None,
        'postValueData': None,
        'postValueType': None,
        'regionalData': {
            'INFRASTRUCTURE': 'New',
            'MANUAL_SELECTED': False,
            'REGION': ['na'],
        },
        'responseTimeThreshold': 0,
        'responseTimeThresholdMode': 'off',
        'sslExpirationReminder': True,
        'status': 'UP',
        'successHttpResponseCodes': ['2xx', '3xx'],
        'tags': [],
        'timeout': 30,
        'type': 'HTTP',
        'url': URL,
    }
    monitor.update(fields)
    return monitor


class _FakeUptimeRobot:
    """In-memory UptimeRobot API, plugged in as `fetch_url`."""

    def __init__(self):
        self.calls = []
        self.monitors = []
        # (method, first path segment) -> HTTP status to answer with
        self.failures = {}
        self._next_id = 805000100

    # --- plumbing ----------------------------------------------------------

    def fetch_url(self, module, url, data=None, headers=None, method=None, **_kwargs):
        path = urlsplit(url).path.split('/v3/', 1)[1]
        body = json.loads(data.decode('utf-8')) if data else None
        self.calls.append((method, path, body))
        assert headers['Authorization'] == 'Bearer ' + API_KEY
        segments = path.split('/')
        failure = self.failures.get((method, segments[0]))
        if failure:
            return self._answer(failure, {'message': 'Internal Server Error'})
        handler = getattr(self, f'_{method.lower()}_{segments[0].replace("-", "_")}')
        return self._answer(*handler(segments[1:], body))

    @staticmethod
    def _answer(status, payload):
        # a successful DELETE comes without a body
        raw = b'' if payload is None else json.dumps(payload).encode('utf-8')
        if 200 <= status < 300:
            return io.BytesIO(raw), {'status': status, 'msg': 'OK'}
        return None, {'status': status, 'msg': f'HTTP Error {status}', 'body': raw}

    def v3_writes(self):
        return [c for c in self.calls if c[0] in ('DELETE', 'PATCH', 'POST')]

    def lists(self):
        return [c for c in self.calls if c[0] == 'GET' and c[1] == 'monitors']

    # --- alert contacts ---------------------------------------------------

    def _get_alert_contacts(self, rest, body):
        return 200, {'data': copy.deepcopy(_CONTACTS), 'nextLink': None}

    def _get_integrations(self, rest, body):
        return 200, {'data': [], 'nextLink': None}

    def _get_user(self, rest, body):
        assert rest == ['all-alert-contacts'], rest
        return 200, copy.deepcopy(_TEAM_CONTACTS)

    # --- endpoints ---------------------------------------------------------

    def _find(self, monitor_id):
        for monitor in self.monitors:
            if str(monitor['id']) == str(monitor_id):
                return monitor
        return None

    def _get_maintenance_windows(self, rest, body):
        return 200, {'data': copy.deepcopy(_MWINDOWS), 'nextLink': None}

    def _get_monitor_groups(self, rest, body):
        return 200, {'data': copy.deepcopy(_GROUPS), 'nextLink': None}

    def _get_monitors(self, rest, body):
        return 200, {'data': copy.deepcopy(self.monitors), 'nextLink': None}

    @staticmethod
    def _apply(monitor, body):
        for key, value in body.items():
            if key == 'tagNames':
                monitor['tags'] = [
                    {'id': 225000 + i, 'name': name, 'color': 'blue'}
                    for i, name in enumerate(value)
                ]
            elif key == 'maintenanceWindowsIds':
                monitor['maintenanceWindows'] = [{'id': wid} for wid in value]
            elif key == 'config':
                config = dict(monitor.get('config') or {})
                config.update(value)
                config = {k: v for k, v in config.items() if v is not None}
                monitor['config'] = config or None
            elif key == 'regionData':
                regional = monitor['regionalData']
                regional['MANUAL_SELECTED'] = True
                regional['REGION'] = list(value['REGION'])
            elif key not in ('responseTimeThreshold', 'responseTimeThresholdMode'):
                monitor[key] = value
        # the threshold is written as one number and read per region
        regional = monitor['regionalData']
        mode = body.get('responseTimeThresholdMode')
        if body.get('responseTimeThreshold'):
            mode = 'manual'
            regional['THRESHOLD'] = dict.fromkeys(
                regional['REGION'], body['responseTimeThreshold']
            )
        elif mode in ('auto', 'off') or body.get('responseTimeThreshold') == 0:
            mode = mode or 'off'
            regional.pop('THRESHOLD', None)
        elif 'THRESHOLD' in regional:
            mode = 'manual'
            regional['THRESHOLD'] = {
                region: regional['THRESHOLD'].get(region)
                for region in regional['REGION']
            }
        if mode == 'manual' and 'THRESHOLD' not in regional:
            mode = 'off'
        if mode:
            monitor['responseTimeThresholdMode'] = mode

    def _post_monitors(self, rest, body):
        if rest:
            monitor = self._find(rest[0])
            if monitor is None:
                return 404, {'message': 'Monitor not found'}
            monitor['status'] = {'pause': 'PAUSED', 'start': 'STARTED'}[rest[1]]
            return 201, copy.deepcopy(monitor)
        unknown = set(body) - _WRITABLE
        if unknown:
            return 400, {'message': [f'property {k} should not exist' for k in unknown]}
        if 'portAlertCondition' in body and body['type'] != 'PORT':
            return 400, {'message': 'only allowed for PORT monitors', 'code': '009-036'}
        if None in (body.get('config') or {}).values():
            return 500, {'message': 'Internal server error', 'code': '000-013'}
        required = ['interval']
        if body['type'] != 'HEARTBEAT':
            required.append('timeout')
        missing = [key for key in required if key not in body]
        if missing:
            return 400, {'message': [f'{key} must be a number' for key in missing]}
        monitor = _monitor(self._next_id, httpMethodType=None, status='STARTED')
        if body['type'] == 'HEARTBEAT':
            monitor['url'] = '5df2ab13c3254e91db61095048cccd27df86be7b'
            monitor['heartbeatUrl'] = 'https://heartbeat.example.com/m805-5df2ab13'
        self._apply(monitor, body)
        self._next_id += 1
        self.monitors.append(monitor)
        return 201, copy.deepcopy(monitor)

    def _patch_monitors(self, rest, body):
        monitor = self._find(rest[0])
        if monitor is None:
            return 404, {'message': 'Monitor not found'}
        unknown = set(body) - _WRITABLE
        if unknown:
            return 400, {'message': [f'property {k} should not exist' for k in unknown]}
        if 'type' in body:
            return 400, {'message': 'Monitor type cannot be changed', 'code': '009-015'}
        if 'portAlertCondition' in body and monitor['type'] != 'PORT':
            return 400, {'message': 'only allowed for PORT monitors', 'code': '009-036'}
        self._apply(monitor, body)
        return 200, copy.deepcopy(monitor)

    def _delete_monitors(self, rest, body):
        monitor = self._find(rest[0])
        if monitor is None:
            return 404, {'message': 'Monitor not found'}
        self.monitors.remove(monitor)
        return 200, None


class _Base(unittest.TestCase):
    def setUp(self):
        self.api = _FakeUptimeRobot()
        self.cache_dir = tempfile.mkdtemp(prefix='lfops_uptimerobot_monitor_')
        self._patchers = [
            unittest.mock.patch.object(ur, 'fetch_url', self.api.fetch_url),
            unittest.mock.patch.object(ur, 'CACHE_DIR', self.cache_dir),
            ansible_harness.patch_module(),
        ]
        for p in self._patchers:
            p.start()

    def tearDown(self):
        for p in reversed(self._patchers):
            p.stop()
        shutil.rmtree(self.cache_dir, ignore_errors=True)

    def _args(self, **kwargs):
        args = {'api_key': API_KEY, 'friendly_name': NAME}
        args.update(kwargs)
        return args

    def _run(self, check_mode=False, **kwargs):
        args = self._args(**kwargs)
        if check_mode:
            args['_ansible_check_mode'] = True
        ansible_harness.set_module_args(args)
        try:
            mod.main()
        except ansible_harness.AnsibleExitJson as exc:
            return exc.args[0]
        raise AssertionError('module did not call exit_json')

    def _fail(self, **kwargs):
        ansible_harness.set_module_args(self._args(**kwargs))
        with self.assertRaises(ansible_harness.AnsibleFailJson) as ctx:
            mod.main()
        return ctx.exception.args[0]

    def _have(self, **fields):
        monitor = _monitor(**fields)
        self.api.monitors.append(monitor)
        return monitor


class TestCreate(_Base):
    def test_http_monitor_gets_what_the_api_insists_on(self):
        result = self._run(url=URL, type='http')
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'create')
        self.assertEqual(
            self.api.v3_writes(),
            [
                (
                    'POST',
                    'monitors',
                    {
                        'assignedAlertContacts': [],
                        'friendlyName': NAME,
                        'interval': 300,
                        'timeout': 30,
                        'type': 'HTTP',
                        'url': URL,
                    },
                )
            ],
        )
        self.assertEqual(result['monitor']['id'], 805000100)
        self.assertEqual(result['monitor']['type'], 'http')

    def test_all_http_options_are_translated(self):
        self._run(
            url=URL,
            type='http',
            interval=60,
            timeout=10,
            http_method='post',
            http_username='user',
            http_password='linuxfabrik',
            http_auth_type='digest',
            post_type='raw data',
            post_value='{"b": 1}',
            custom_http_headers={'X-Probe': 1},
            accepted_statuscodes=['200-299', '401'],
            ignore_ssl_errors=True,
            ssl_expiration_reminder=False,
            domain_expiration_reminder=False,
            follow_redirects=False,
            tags=['web', 'prod', 'web'],
            group='Websites',
            alert_contacts=['ops@example.com', {'id': 7068316, 'threshold': 5}],
            alert_threshold=1,
            alert_recurrence=30,
            mwindows=[{'friendly_name': 'weekly mon 03:30-05:30'}, {'id': 254625}],
        )
        self.assertEqual(
            self.api.v3_writes()[0][2],
            {
                'assignedAlertContacts': [
                    _contact(7068316, threshold=5, recurrence=30),
                    _contact(7068317, threshold=1, recurrence=30),
                ],
                'authType': 'DIGEST',
                'checkSSLErrors': False,
                'customHttpHeaders': {'X-Probe': '1'},
                'domainExpirationReminder': False,
                'followRedirections': False,
                'friendlyName': NAME,
                'groupId': 40405,
                'httpMethodType': 'POST',
                'httpPassword': 'linuxfabrik',
                'httpUsername': 'user',
                'interval': 60,
                'maintenanceWindowsIds': [254625, 254626],
                'postValueData': {'b': 1},
                'postValueType': 'RAW_JSON',
                'sslExpirationReminder': False,
                'successHttpResponseCodes': ['2xx', '401'],
                'tagNames': ['prod', 'web'],
                'timeout': 10,
                'type': 'HTTP',
                'url': URL,
            },
        )

    def test_region_threshold_and_config_are_translated(self):
        result = self._run(
            url=URL,
            type='http',
            regions=['na', 'eu', 'eu'],
            response_time_threshold=2000,
            ip_version='ipv4',
            ssl_expiration_period_days=[30, 7],
            application_error_retries=0,
            custom_fields={'team': 'ops', 'tier': 1},
        )
        body = self.api.v3_writes()[0][2]
        self.assertEqual(body['regionData'], {'REGION': ['eu', 'na']})
        self.assertEqual(body['responseTimeThreshold'], 2000)
        self.assertEqual(body['responseTimeThresholdMode'], 'manual')
        self.assertEqual(
            body['config'],
            {
                'applicationErrorRetries': 0,
                'ipVersion': 'ipv4Only',
                'sslExpirationPeriodDays': [7, 30],
            },
        )
        self.assertEqual(body['customFields'], {'team': 'ops', 'tier': '1'})
        self.assertEqual(result['monitor']['regions'], ['eu', 'na'])
        self.assertEqual(result['monitor']['response_time_threshold'], '2000')
        # and the monitor compares as equal right away
        again = self._run(
            regions=['eu', 'na'],
            response_time_threshold='2000',
            ip_version='ipv4',
            ssl_expiration_period_days=[7, 30],
            application_error_retries=0,
            custom_fields={'team': 'ops', 'tier': '1'},
        )
        self.assertFalse(again['changed'])

    def test_a_new_monitor_has_no_setting_to_remove(self):
        self._run(
            url=URL,
            type='http',
            ip_version='any',
            ssl_expiration_period_days=[],
            response_time_threshold='off',
        )
        body = self.api.v3_writes()[0][2]
        self.assertNotIn('config', body)
        self.assertEqual(body['responseTimeThresholdMode'], 'off')
        self.assertNotIn('responseTimeThreshold', body)

    def test_port_monitor_alerts_on_an_open_port(self):
        result = self._run(
            url='www.example.com', type='port', port=23, port_alert_condition='open'
        )
        self.assertEqual(self.api.v3_writes()[0][2]['portAlertCondition'], 'OPEN')
        self.assertEqual(result['monitor']['port_alert_condition'], 'open')

    def test_regions_and_threshold_are_validated(self):
        self.assertIn('at least one region', self._fail(regions=[])['msg'])
        self.assertIn('value of regions must be', self._fail(regions=['us'])['msg'])
        for value in ('fast', '-1', '60001', '1.5'):
            self.assertIn(
                'Invalid `response_time_threshold`',
                self._fail(response_time_threshold=value)['msg'],
            )
        self.assertEqual(self.api.v3_writes(), [])

    def test_keyword_monitor_is_case_sensitive_unless_told_otherwise(self):
        self._run(url=URL, type='keyw', keyword_type='notex', keyword_value='OK')
        body = self.api.v3_writes()[0][2]
        self.assertEqual(body['type'], 'KEYWORD')
        self.assertEqual(body['keywordType'], 'ALERT_NOT_EXISTS')
        self.assertEqual(body['keywordCaseType'], 0)
        self.assertEqual(body['keywordValue'], 'OK')

    def test_keyword_monitor_needs_type_and_value(self):
        msg = self._fail(url=URL, type='keyw', keyword_value='OK')['msg']
        self.assertIn('`keyword_type` is required', msg)
        msg = self._fail(url=URL, type='keyw', keyword_type='exist')['msg']
        self.assertIn('`keyword_value` is required', msg)
        self.assertEqual(self.api.v3_writes(), [])

    def test_maintenance_windows_as_plain_names(self):
        self._run(
            url=URL,
            type='http',
            mwindows=['weekly mon 03:30-05:30', 'daily 03:00-05:00'],
        )
        self.assertEqual(
            self.api.v3_writes()[0][2]['maintenanceWindowsIds'], [254625, 254626]
        )
        msg = self._fail(url=URL, type='http', mwindows=['nope'])['msg']
        self.assertIn("Maintenance window 'nope' not found", msg)

    def test_port_preset_stands_for_its_port(self):
        self._run(url='www.example.com', type='port', sub_type='https')
        self.assertEqual(self.api.v3_writes()[0][2]['port'], 443)

    def test_explicit_port_wins_over_the_preset(self):
        self._run(url='www.example.com', type='port', sub_type='https', port=8443)
        self.assertEqual(self.api.v3_writes()[0][2]['port'], 8443)

    def test_port_monitor_needs_a_port(self):
        msg = self._fail(url='www.example.com', type='port', sub_type='custom')['msg']
        self.assertIn('`port`', msg)

    def test_heartbeat_monitor_has_neither_url_nor_timeout(self):
        result = self._run(type='beat', grace_period=120, url='ignored')
        self.assertEqual(
            self.api.v3_writes()[0][2],
            {
                'assignedAlertContacts': [],
                'friendlyName': NAME,
                'gracePeriod': 120,
                'interval': 300,
                'type': 'HEARTBEAT',
            },
        )
        self.assertTrue(result['monitor']['heartbeat_url'].startswith('https://'))

    def test_paused_monitor_is_created_and_then_paused(self):
        result = self._run(url=URL, type='http', status='paused')
        self.assertEqual(
            [(w[0], w[1]) for w in self.api.v3_writes()],
            [('POST', 'monitors'), ('POST', 'monitors/805000100/pause')],
        )
        self.assertNotIn('status', self.api.v3_writes()[0][2])
        self.assertEqual(result['monitor']['status'], 'paused')

    def test_type_and_url_are_required(self):
        self.assertIn('`type` is required', self._fail(url=URL)['msg'])
        self.assertIn('`url` is required', self._fail(type='http')['msg'])

    def test_check_mode_writes_nothing(self):
        result = self._run(
            check_mode=True, url=URL, type='http', http_password='linuxfabrik'
        )
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'create (check_mode)')
        self.assertEqual(self.api.v3_writes(), [])
        self.assertEqual(result['diff']['after']['http_password'], '(hidden)')

    def test_unknown_references_fail_before_any_write(self):
        for kwargs, needle in (
            ({'alert_contacts': ['nobody@example.com']}, 'Alert contact'),
            ({'mwindows': [{'friendly_name': 'nope'}]}, 'Maintenance window'),
            ({'group': 'nope'}, "Known groups: 'Websites'"),
            ({'accepted_statuscodes': ['299']}, 'knows no status code'),
            ({'custom_http_headers': '[1]'}, 'not a JSON object'),
        ):
            msg = self._fail(url=URL, type='http', **kwargs)['msg']
            self.assertIn(needle, msg)
        self.assertEqual(self.api.v3_writes(), [])

    def test_api_error_is_reported(self):
        self.api.failures[('POST', 'monitors')] = 500
        msg = self._fail(url=URL, type='http')['msg']
        self.assertIn('Could not create monitor', msg)
        self.assertIn('HTTP 500', msg)


class TestUpdate(_Base):
    def test_matching_monitor_is_left_alone(self):
        self._have(
            assignedAlertContacts=[_contact(7068317, 1), _contact(7068316, 1)],
            authType='HTTP_BASIC',
            customHttpHeaders={'X-Probe': '1'},
            httpPassword='linuxfabrik',
            httpUsername='user',
            maintenanceWindows=[{'id': 254626}, {'id': 254625}],
            postValueData={'a': [2], 'b': 1},
            postValueType='RAW_JSON',
            successHttpResponseCodes=['401'],
            tags=[{'id': 2, 'name': 'web'}, {'id': 1, 'name': 'prod'}],
        )
        result = self._run(
            url=URL,
            type='http',
            interval=60,
            timeout=30,
            status='up',
            http_method='get',
            http_username='user',
            http_password='linuxfabrik',
            http_auth_type='basic',
            post_type='raw data',
            post_value='{"b": 1, "a": [2]}',
            custom_http_headers='{"X-Probe": "1"}',
            accepted_statuscodes=['401'],
            ignore_ssl_errors=False,
            ssl_expiration_reminder=True,
            domain_expiration_reminder=True,
            follow_redirects=True,
            tags=['web', 'prod'],
            group='',
            alert_contacts=['monitoring@example.com', 'ops@example.com'],
            alert_threshold=1,
            mwindows=[{'id': 254625}, {'friendly_name': 'weekly mon 03:30-05:30'}],
        )
        self.assertFalse(result['changed'])
        self.assertEqual(result['debug']['operation'], 'noop')
        self.assertEqual(self.api.v3_writes(), [])

    def test_only_the_given_options_are_compared(self):
        self._have(interval=30, httpUsername='user', httpPassword='linuxfabrik')
        self.assertFalse(self._run()['changed'])
        self.assertFalse(self._run(url=URL)['changed'])

    def test_changed_option_is_sent_with_everything_the_user_set(self):
        self._have()
        result = self._run(url=URL, type='http', interval=300, http_method='get')
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['diff_fields'], ['interval'])
        self.assertEqual(
            result['diff'], {'before': {'interval': 60}, 'after': {'interval': 300}}
        )
        # the type cannot be changed and is never sent
        self.assertEqual(
            self.api.v3_writes(),
            [
                (
                    'PATCH',
                    'monitors/805000001',
                    {'httpMethodType': 'GET', 'interval': 300, 'url': URL},
                )
            ],
        )
        self.assertEqual(result['monitor']['interval'], 300)

    def test_region_is_left_alone_unless_given(self):
        self._have()
        self.assertFalse(self._run(regions=['na'])['changed'])
        self._run(interval=300)
        self.assertEqual(self.api.v3_writes()[0][2], {'interval': 300})

    def test_region_is_changed(self):
        self._have()
        result = self._run(regions=['eu'])
        self.assertEqual(
            result['diff'],
            {'before': {'regions': ['na']}, 'after': {'regions': ['eu']}},
        )
        self.assertEqual(
            self.api.v3_writes(),
            [('PATCH', 'monitors/805000001', {'regionData': {'REGION': ['eu']}})],
        )
        self.assertFalse(self._run(regions=['eu'])['changed'])

    def test_threshold_is_set_learned_and_removed(self):
        self._have()
        self.assertFalse(self._run(response_time_threshold='off')['changed'])
        self.assertFalse(self._run(response_time_threshold=0)['changed'])
        self.assertTrue(self._run(response_time_threshold=1500)['changed'])
        self.assertFalse(self._run(response_time_threshold=1500)['changed'])
        self.assertTrue(self._run(response_time_threshold='auto')['changed'])
        self.assertFalse(self._run(response_time_threshold='auto')['changed'])
        self.assertTrue(self._run(response_time_threshold=0)['changed'])
        self.assertEqual(
            [call[2] for call in self.api.v3_writes()],
            [
                {'responseTimeThreshold': 1500, 'responseTimeThresholdMode': 'manual'},
                {'responseTimeThresholdMode': 'auto'},
                {'responseTimeThresholdMode': 'off'},
            ],
        )

    def test_unchanged_threshold_is_not_sent_again(self):
        self._have(responseTimeThresholdMode='auto')
        self._run(response_time_threshold='auto', interval=300)
        self.assertEqual(self.api.v3_writes()[0][2], {'interval': 300})

    def test_threshold_that_differs_between_regions_is_a_change(self):
        self._have(
            regionalData={
                'REGION': ['eu', 'na'],
                'THRESHOLD': {'eu': 5000, 'na': 7000},
            },
            responseTimeThresholdMode='manual',
        )
        result = self._run(response_time_threshold=5000)
        self.assertEqual(
            result['diff']['before'], {'response_time_threshold': 'eu=5000, na=7000'}
        )
        self.assertFalse(self._run(response_time_threshold=5000)['changed'])

    def test_config_settings_are_removed_one_by_one(self):
        self._have(
            config={
                'applicationErrorRetries': 1,
                'ipVersion': 'ipv6Only',
                'sslExpirationPeriodDays': [30, 7],
            }
        )
        self.assertFalse(
            self._run(
                ip_version='ipv6',
                ssl_expiration_period_days=[7, 30],
                application_error_retries=1,
            )['changed']
        )
        result = self._run(ip_version='any', ssl_expiration_period_days=[])
        self.assertEqual(
            sorted(result['debug']['diff_fields']),
            ['ip_version', 'ssl_expiration_period_days'],
        )
        self.assertEqual(
            self.api.v3_writes()[0][2],
            {'config': {'ipVersion': None, 'sslExpirationPeriodDays': None}},
        )
        self.assertEqual(self.api.monitors[0]['config'], {'applicationErrorRetries': 1})
        self.assertFalse(
            self._run(ip_version='any', ssl_expiration_period_days=[])['changed']
        )

    def test_custom_fields_are_replaced_as_a_whole(self):
        self._have(customFields={'team': 'ops', 'tier': '1'})
        self.assertFalse(self._run(custom_fields={'tier': 1, 'team': 'ops'})['changed'])
        self.assertTrue(self._run(custom_fields={})['changed'])
        self.assertEqual(self.api.v3_writes()[0][2], {'customFields': {}})
        self.assertFalse(self._run(custom_fields={})['changed'])

    def test_port_alert_condition_of_another_type_is_reported(self):
        self._have()
        result = self._fail(port_alert_condition='open')
        self.assertIn('only allowed for PORT monitors', result['msg'])

    def test_password_is_compared_but_never_shown(self):
        self._have(httpUsername='user', httpPassword='old-secret')
        result = self._run(http_username='user', http_password='linuxfabrik')
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['diff_fields'], ['http_password'])
        self.assertEqual(self.api.v3_writes()[0][2]['httpPassword'], 'linuxfabrik')
        dumped = json.dumps(result)
        self.assertNotIn('old-secret', dumped)
        self.assertNotIn('linuxfabrik', dumped)
        self.assertNotIn('digest', dumped)
        # the second run finds the password in place
        self.assertFalse(
            self._run(http_username='user', http_password='linuxfabrik')['changed']
        )

    def test_password_does_not_reach_the_disk_cache(self):
        self._have(httpPassword='old-secret')
        self._run()
        cached = ''
        for name in os.listdir(self.cache_dir):
            with open(os.path.join(self.cache_dir, name)) as fh:
                cached += fh.read()
        self.assertIn(NAME, cached)
        self.assertNotIn('old-secret', cached)

    def test_pausing_is_a_call_of_its_own(self):
        self._have()
        result = self._run(status='paused')
        self.assertEqual(
            self.api.v3_writes(), [('POST', 'monitors/805000001/pause', None)]
        )
        self.assertEqual(result['monitor']['status'], 'paused')
        self.assertFalse(self._run(status='paused')['changed'])

    def test_resuming_follows_the_update(self):
        self._have(status='PAUSED')
        result = self._run(status='up', interval=300)
        self.assertEqual(
            self.api.v3_writes(),
            [
                ('PATCH', 'monitors/805000001', {'interval': 300}),
                ('POST', 'monitors/805000001/start', None),
            ],
        )
        self.assertEqual(result['debug']['diff_fields'], ['interval', 'status'])

    def test_a_monitor_that_is_down_is_not_paused(self):
        for status in ('DOWN', 'LOOKS_DOWN', 'STARTED', 'UP'):
            self.api.monitors = []
            self._have(status=status)
            for name in os.listdir(self.cache_dir):
                os.remove(os.path.join(self.cache_dir, name))
            self.assertFalse(self._run(status='up')['changed'], status)

    def test_statuscodes_compare_by_the_codes_they_cover(self):
        # the way a monitor set through API v2 reports "2xx and 3xx"
        enumerated = [str(code) for code in ur.HTTP_STATUS_CODES if 200 <= code <= 399]
        self._have(successHttpResponseCodes=enumerated)
        self.assertFalse(self._run(accepted_statuscodes=['200-399'])['changed'])
        self.assertFalse(self._run(accepted_statuscodes=['3xx', '2xx'])['changed'])
        result = self._run(accepted_statuscodes=['200-299', '401'])
        self.assertTrue(result['changed'])
        self.assertEqual(
            self.api.v3_writes()[0][2], {'successHttpResponseCodes': ['2xx', '401']}
        )

    def test_part_of_a_class_is_sent_code_by_code(self):
        self._have()
        self._run(accepted_statuscodes=['200-204', '301'])
        self.assertEqual(
            self.api.v3_writes()[0][2],
            {'successHttpResponseCodes': ['200', '201', '202', '203', '204', '301']},
        )

    def test_empty_lists_detach_and_omitted_lists_stay(self):
        self._have(
            assignedAlertContacts=[_contact(7068316, 1)],
            customHttpHeaders={'X-Probe': '1'},
            maintenanceWindows=[{'id': 254625}],
            tags=[{'id': 1, 'name': 'prod'}],
        )
        self.assertFalse(self._run(interval=60)['changed'])
        result = self._run(
            alert_contacts=[], custom_http_headers={}, mwindows=[], tags=[]
        )
        self.assertTrue(result['changed'])
        self.assertEqual(
            self.api.v3_writes()[0][2],
            {
                'assignedAlertContacts': [],
                'customHttpHeaders': {},
                'maintenanceWindowsIds': [],
                'tagNames': [],
            },
        )

    def test_threshold_change_is_a_change(self):
        self._have(assignedAlertContacts=[_contact(7068316, 1)])
        result = self._run(alert_contacts=['monitoring@example.com'], alert_threshold=5)
        self.assertTrue(result['changed'])
        self.assertEqual(
            self.api.v3_writes()[0][2],
            {'assignedAlertContacts': [_contact(7068316, 5)]},
        )

    def test_group_is_set_and_cleared_by_name(self):
        self._have()
        self._run(group='Websites')
        self.assertEqual(self.api.v3_writes()[0][2], {'groupId': 40405})
        self.assertFalse(self._run(group='Websites')['changed'])
        self._run(group='')
        self.assertEqual(self.api.v3_writes()[1][2], {'groupId': 0})

    def test_html_encoded_name_and_url_are_found(self):
        self._have(
            friendlyName='001 www.example.com/?a&#061;b',
            url='https://www.example.com/?a&#061;b',
        )
        result = self._run(
            friendly_name='001 www.example.com/?a=b',
            url='https://www.example.com/?a=b',
        )
        self.assertFalse(result['changed'])
        self.assertEqual(self.api.v3_writes(), [])

    def test_url_of_a_heartbeat_monitor_is_not_ours(self):
        self._have(type='HEARTBEAT', url='5df2ab13c3254e91db61095048cccd27df86be7b')
        self.assertFalse(self._run(type='beat', url='ignored')['changed'])
        self._run(type='beat', url='ignored', interval=300)
        self.assertEqual(self.api.v3_writes()[0][2], {'interval': 300})

    def test_provider_monitor_of_the_same_name_is_not_touched(self):
        self._have(type='THIRD_PARTY_SERVICE', friendlyName='GitHub')
        result = self._run(
            check_mode=True, friendly_name='GitHub', url=URL, type='http'
        )
        self.assertEqual(result['debug']['operation'], 'create (check_mode)')

    def test_check_mode_writes_nothing(self):
        self._have()
        result = self._run(check_mode=True, interval=300, status='paused')
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'update (check_mode)')
        self.assertEqual(result['monitor']['interval'], 300)
        self.assertEqual(self.api.v3_writes(), [])

    def test_api_error_is_reported(self):
        self._have()
        self.api.failures[('PATCH', 'monitors')] = 500
        msg = self._fail(interval=300)['msg']
        self.assertIn('Could not edit monitor', msg)

    def test_list_error_is_reported(self):
        self.api.failures[('GET', 'monitors')] = 500
        self.assertIn('Could not list monitors', self._fail(interval=300)['msg'])


class TestCache(_Base):
    def test_list_is_fetched_once_until_something_is_written(self):
        self._have()
        self._run(interval=60)
        self._run(interval=60)
        self.assertEqual(len(self.api.lists()), 1)
        self._run(interval=300)
        self._run(interval=300)
        self.assertEqual(len(self.api.lists()), 2)


class TestDelete(_Base):
    def test_present_monitor_is_deleted(self):
        self._have()
        result = self._run(state='absent')
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'delete')
        self.assertEqual(self.api.v3_writes(), [('DELETE', 'monitors/805000001', None)])
        self.assertEqual(result['monitor']['friendly_name'], NAME)
        self.assertEqual(result['diff']['after'], {})

    def test_missing_monitor_is_a_noop(self):
        result = self._run(state='absent')
        self.assertFalse(result['changed'])
        self.assertEqual(result['monitor'], {})
        self.assertEqual(self.api.v3_writes(), [])

    def test_monitor_that_vanished_meanwhile_counts_as_deleted(self):
        self._have()
        self._run()  # fills the cache
        self.api.monitors = []
        self.assertTrue(self._run(state='absent')['changed'])

    def test_check_mode_writes_nothing(self):
        self._have()
        result = self._run(check_mode=True, state='absent')
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'delete (check_mode)')
        self.assertEqual(self.api.v3_writes(), [])


class TestStatuscodes(unittest.TestCase):
    """UptimeRobot knows a fixed set of codes, and whole classes."""

    def test_code_range_and_class(self):
        self.assertEqual(mod._expand_statuscodes(['401']), {401})
        self.assertEqual(
            mod._expand_statuscodes(['200-204']), {200, 201, 202, 203, 204}
        )
        self.assertEqual(
            mod._expand_statuscodes(['3XX']),
            {code for code in ur.HTTP_STATUS_CODES if 300 <= code <= 399},
        )

    def test_unknown_code_or_empty_range_is_rejected(self):
        for item in ('299', '209-225', '600'):
            with self.assertRaises(ValueError):
                mod._expand_statuscodes([item])

    def test_malformed_item_is_rejected(self):
        for item in ('abc', '200-204-206', '2x', '-200', ''):
            with self.assertRaises(ValueError):
                mod._expand_statuscodes([item])
        with self.assertRaises(ValueError):
            mod._expand_statuscodes([])

    def test_what_the_api_reports_is_read_leniently(self):
        self.assertEqual(
            mod._expand_statuscodes(['401', 'abc', '299'], strict=False), {401}
        )
        self.assertEqual(mod._expand_statuscodes([], strict=False), set())

    def test_wire_uses_the_class_only_if_all_of_its_codes_are_covered(self):
        codes = mod._expand_statuscodes(['200-299', '401', '300-303'])
        self.assertEqual(
            mod._statuscodes_wire(codes), ['2xx', '300', '301', '302', '303', '401']
        )


class TestNormalizeCustomHttpHeaders(unittest.TestCase):
    def test_dict_and_json_string_give_the_same_dict(self):
        self.assertEqual(
            mod._normalize_custom_http_headers('{"b": "2", "a": 1}'),
            mod._normalize_custom_http_headers({'a': '1', 'b': '2'}),
        )

    def test_no_headers_are_an_empty_dict(self):
        for value in (None, '', {}, '{}'):
            self.assertEqual(mod._normalize_custom_http_headers(value), {})

    def test_anything_but_a_json_object_is_rejected(self):
        for value in ('[1]', '"a"', 'a: b', 5):
            with self.assertRaises(ValueError):
                mod._normalize_custom_http_headers(value)


class TestPostValue(unittest.TestCase):
    def test_json_object_is_sent_as_object_and_compared_sorted(self):
        self.assertEqual(mod._post_value_wire('{"b": 1, "a": 2}'), {'b': 1, 'a': 2})
        self.assertEqual(mod._post_value_key('{"b": 1, "a": 2}'), '{"a": 2, "b": 1}')

    def test_any_other_string_stays_as_it_is(self):
        for value in ('a=b&c=d', '5', '"text"', '{broken'):
            self.assertEqual(mod._post_value_wire(value), value)
            self.assertEqual(mod._post_value_key(value), value)


if __name__ == '__main__':
    unittest.main()
