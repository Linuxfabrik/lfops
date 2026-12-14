#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the uptimerobot_mwindow module.

main() is driven through the shared ansible module harness against an
in-memory fake of the UptimeRobot API v3. The fake replaces `fetch_url`
in the uptimerobot module_util, which is the only place that talks HTTP,
so request encoding, error handling and translation run for real. It
serves the maintenance window endpoints with the quirks seen on the real
API (`time` only as HH:mm:ss, a `once` window needs a `date`, `status`
ignored on create, days returned sorted, a DELETE answered without a
body) and records every call. The on-disk read cache is pointed at a
fresh temporary directory per test. The collection import is wired up by
tests/conftest.py.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import copy
import io
import json
import re
import shutil
import tempfile
import unittest
import unittest.mock
from urllib.parse import urlsplit

import ansible_harness
from ansible_collections.linuxfabrik.lfops.plugins.module_utils import uptimerobot as ur
from ansible_collections.linuxfabrik.lfops.plugins.modules import (
    uptimerobot_mwindow as mod,
)

API_KEY = 'linuxfabrik'
NAME = 'weekly mon 03:30-05:30'

_WRITABLE = frozenset(
    ('date', 'days', 'duration', 'interval', 'name', 'status', 'time')
)


def _window(window_id=254626, **fields):
    """A weekly window the way v3 reports it."""
    window = {
        'date': None,
        'days': [1],
        'duration': 120,
        'id': window_id,
        'interval': 'weekly',
        'monitorIds': [],
        'name': NAME,
        'status': 'active',
        'time': '03:30:00',
    }
    window.update(fields)
    return window


class _FakeUptimeRobot:
    """In-memory UptimeRobot API v3 (maintenance windows), plugged in as
    `fetch_url`.
    """

    def __init__(self):
        self.calls = []
        self.windows = []
        # (method, first path segment) -> HTTP status to answer with
        self.failures = {}
        self._next_id = 408000

    def fetch_url(self, module, url, data=None, headers=None, method=None, **_kwargs):
        path = urlsplit(url).path.split('/v3/', 1)[1]
        body = json.loads(data.decode('utf-8')) if data else None
        self.calls.append((method, path, body))
        assert headers['Authorization'] == 'Bearer ' + API_KEY
        segments = path.split('/')
        assert segments[0] == 'maintenance-windows', path
        failure = self.failures.get((method, segments[0]))
        if failure:
            return self._answer(failure, {'message': 'Internal Server Error'})
        handler = getattr(self, f'_{method.lower()}')
        return self._answer(*handler(segments[1:], body))

    @staticmethod
    def _answer(status, payload):
        # a successful DELETE comes without a body
        raw = b'' if payload is None else json.dumps(payload).encode('utf-8')
        if 200 <= status < 300:
            return io.BytesIO(raw), {'status': status, 'msg': 'OK', 'x-cache': 'MISS'}
        return None, {'status': status, 'msg': f'HTTP Error {status}', 'body': raw}

    def writes(self):
        return [c for c in self.calls if c[0] != 'GET']

    def lists(self):
        return [c for c in self.calls if c[0] == 'GET']

    def _find(self, window_id):
        for window in self.windows:
            if str(window['id']) == str(window_id):
                return window
        return None

    @staticmethod
    def _check(body):
        unknown = set(body) - _WRITABLE
        if unknown:
            return 400, {'message': [f'property {k} should not exist' for k in unknown]}
        if 'time' in body and not re.match(r'^\d\d:\d\d:\d\d$', body['time']):
            return 400, {'message': ['time must match HH:mm:ss']}
        return None

    def _get(self, rest, body):
        return 200, {'data': copy.deepcopy(self.windows), 'nextLink': None}

    def _post(self, rest, body):
        error = self._check(body)
        if error:
            return error
        if body['interval'] == 'once' and 'date' not in body:
            return 400, {'message': ['date field is required for "once" interval']}
        window = _window(self._next_id, days=[], date=None)
        window.update({k: v for k, v in body.items() if k != 'status'})
        window['days'] = sorted(window['days'])
        self._next_id += 1
        self.windows.append(window)
        return 201, copy.deepcopy(window)

    def _patch(self, rest, body):
        window = self._find(rest[0])
        if window is None:
            return 404, {'message': 'Maintenance window not found'}
        error = self._check(body)
        if error:
            return error
        window.update(body)
        window['days'] = sorted(window['days'])
        return 200, copy.deepcopy(window)

    def _delete(self, rest, body):
        window = self._find(rest[0])
        if window is None:
            return 404, {'message': 'Maintenance window not found'}
        self.windows.remove(window)
        return 204, None


class _Base(unittest.TestCase):
    def setUp(self):
        self.api = _FakeUptimeRobot()
        self.cache_dir = tempfile.mkdtemp(prefix='lfops_uptimerobot_mwindow_')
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

    def _run(self, check_mode=False, **kwargs):
        args = {'api_key': API_KEY}
        args.update(kwargs)
        if check_mode:
            args['_ansible_check_mode'] = True
        ansible_harness.set_module_args(args)
        try:
            mod.main()
        except ansible_harness.AnsibleExitJson as exc:
            return exc.args[0]
        raise AssertionError('module did not call exit_json')

    def _fail(self, **kwargs):
        args = {'api_key': API_KEY}
        args.update(kwargs)
        ansible_harness.set_module_args(args)
        with self.assertRaises(ansible_harness.AnsibleFailJson) as ctx:
            mod.main()
        return ctx.exception.args[0]

    def _have(self, **fields):
        window = _window(**fields)
        self.api.windows.append(window)
        return window


class TestCreate(_Base):
    def test_weekly_window_with_synthesised_name(self):
        result = self._run(
            type='weekly', value='wed-mon', start_time='03:30', end_time='05:30'
        )
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'create')
        self.assertEqual(
            self.api.writes(),
            [
                (
                    'POST',
                    'maintenance-windows',
                    {
                        'days': [1, 3],
                        'duration': 120,
                        'interval': 'weekly',
                        'name': 'weekly wed-mon 03:30-05:30',
                        'time': '03:30:00',
                    },
                )
            ],
        )
        self.assertEqual(result['mwindow']['value'], 'mon-wed')
        self.assertEqual(result['mwindow']['start_time'], '03:30')

    def test_daily_window_has_no_days(self):
        self._run(type='daily', start_time='23:00', end_time='01:00')
        self.assertEqual(
            self.api.writes()[0][2],
            {
                'duration': 120,
                'interval': 'daily',
                'name': 'daily 23:00-01:00',
                'time': '23:00:00',
            },
        )

    def test_monthly_window_takes_the_last_day(self):
        self._run(
            friendly_name='billing',
            type='monthly',
            value='15--1',
            start_time='02:00',
            duration=30,
        )
        self.assertEqual(self.api.writes()[0][2]['days'], [-1, 15])

    def test_once_window_sends_date_and_time(self):
        result = self._run(
            friendly_name='migration',
            type='once',
            start_time='2027-06-01T04:00',
            duration=90,
        )
        self.assertEqual(
            self.api.writes()[0][2],
            {
                'date': '2027-06-01',
                'duration': 90,
                'interval': 'once',
                'name': 'migration',
                'time': '04:00:00',
            },
        )
        self.assertEqual(result['mwindow']['start_time'], '2027-06-01 04:00')

    def test_paused_window_is_created_and_then_paused(self):
        result = self._run(
            type='daily', start_time='02:00', end_time='02:30', status='paused'
        )
        writes = self.api.writes()
        self.assertEqual([w[0] for w in writes], ['POST', 'PATCH'])
        self.assertNotIn('status', writes[0][2])
        self.assertEqual(writes[1][2], {'status': 'paused'})
        self.assertEqual(result['mwindow']['status'], 'paused')

    def test_check_mode_writes_nothing(self):
        result = self._run(
            check_mode=True, type='daily', start_time='02:00', end_time='02:30'
        )
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'create (check_mode)')
        self.assertEqual(self.api.writes(), [])

    def test_missing_or_malformed_options_fail_before_any_write(self):
        for kwargs, needle in (
            ({'type': 'daily'}, 'Either pass `friendly_name`'),
            ({'friendly_name': 'x', 'start_time': '02:00'}, '`type` is required'),
            ({'friendly_name': 'x', 'type': 'daily'}, '`start_time` is required'),
            (
                {'friendly_name': 'x', 'type': 'daily', 'start_time': '02:00'},
                'Either `end_time` or `duration`',
            ),
            (
                {'type': 'weekly', 'start_time': '02:00', 'end_time': '03:00'},
                '`value` is required',
            ),
            (
                {'type': 'daily', 'start_time': '2am', 'end_time': '03:00'},
                'not a time of the form HH:MM',
            ),
            (
                {
                    'type': 'weekly',
                    'value': 'someday',
                    'start_time': '02:00',
                    'end_time': '03:00',
                },
                'Invalid `value`',
            ),
            (
                {
                    'friendly_name': 'x',
                    'type': 'once',
                    'start_time': '04:00',
                    'duration': 30,
                },
                'YYYY-MM-DD HH:MM',
            ),
        ):
            self.assertIn(needle, self._fail(**kwargs)['msg'])
        self.assertEqual(self.api.writes(), [])

    def test_api_error_is_reported(self):
        self.api.failures[('POST', 'maintenance-windows')] = 500
        msg = self._fail(type='daily', start_time='02:00', end_time='02:30')['msg']
        self.assertIn('Could not create maintenance window', msg)
        self.assertIn('HTTP 500', msg)


class TestUpdate(_Base):
    def test_matching_window_is_left_alone(self):
        self._have()
        result = self._run(
            type='weekly',
            value='mon',
            start_time='03:30',
            end_time='05:30',
            status='active',
        )
        self.assertFalse(result['changed'])
        self.assertEqual(result['debug']['operation'], 'noop')
        self.assertEqual(self.api.writes(), [])

    def test_start_time_stored_wrongly_is_corrected(self):
        # windows created long ago were stored two hours off their name
        self._have(time='01:30:00')
        result = self._run(
            type='weekly', value='mon', start_time='03:30', end_time='05:30'
        )
        self.assertTrue(result['changed'])
        self.assertEqual(
            result['diff'],
            {'before': {'start_time': '01:30'}, 'after': {'start_time': '03:30'}},
        )
        self.assertEqual(
            self.api.writes(),
            [('PATCH', 'maintenance-windows/254626', {'time': '03:30:00'})],
        )

    def test_only_what_differs_is_sent(self):
        self._have()
        result = self._run(
            friendly_name=NAME,
            type='weekly',
            value='mon-fri',
            start_time='03:30',
            duration=60,
            status='paused',
        )
        self.assertEqual(result['debug']['diff_fields'], ['days', 'duration', 'status'])
        self.assertEqual(
            self.api.writes()[0][2],
            {'days': [1, 5], 'duration': 60, 'status': 'paused'},
        )

    def test_days_of_an_old_daily_window_do_not_count(self):
        self._have(name='daily 03:30-05:30', interval='daily', days=[0])
        result = self._run(type='daily', start_time='03:30', end_time='05:30')
        self.assertFalse(result['changed'])

    def test_type_change_takes_its_days_along(self):
        self._have()
        self._run(friendly_name=NAME, type='monthly', value='1')
        self.assertEqual(self.api.writes()[0][2], {'days': [1], 'interval': 'monthly'})
        self._run(friendly_name=NAME, type='daily')
        self.assertEqual(self.api.writes()[1][2], {'days': [], 'interval': 'daily'})

    def test_once_window_is_moved_with_date_and_time(self):
        self._have(
            name='migration',
            interval='once',
            days=[],
            date='2027-06-01',
            time='04:00:00',
        )
        self.assertFalse(
            self._run(
                friendly_name='migration', type='once', start_time='2027-06-01 04:00'
            )['changed']
        )
        self._run(friendly_name='migration', type='once', start_time='2027-06-02 04:00')
        self.assertEqual(
            self.api.writes()[0][2], {'date': '2027-06-02', 'time': '04:00:00'}
        )

    def test_status_alone_needs_only_the_name(self):
        self._have()
        self._run(friendly_name=NAME, status='paused')
        self.assertEqual(self.api.writes()[0][2], {'status': 'paused'})
        self.assertFalse(self._run(friendly_name=NAME, status='paused')['changed'])

    def test_check_mode_writes_nothing(self):
        self._have()
        result = self._run(check_mode=True, friendly_name=NAME, duration=60)
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'update (check_mode)')
        self.assertEqual(result['mwindow']['duration'], 60)
        self.assertEqual(self.api.writes(), [])

    def test_api_error_is_reported(self):
        self._have()
        self.api.failures[('PATCH', 'maintenance-windows')] = 500
        msg = self._fail(friendly_name=NAME, duration=60)['msg']
        self.assertIn('Could not edit maintenance window', msg)

    def test_list_error_is_reported(self):
        self.api.failures[('GET', 'maintenance-windows')] = 500
        msg = self._fail(friendly_name=NAME, duration=60)['msg']
        self.assertIn('Could not list maintenance windows', msg)


class TestCache(_Base):
    def test_list_is_fetched_once_until_something_is_written(self):
        self._have()
        self._run(friendly_name=NAME, duration=120)
        self._run(friendly_name=NAME, duration=120)
        self.assertEqual(len(self.api.lists()), 1)
        self._run(friendly_name=NAME, duration=60)
        self._run(friendly_name=NAME, duration=60)
        self.assertEqual(len(self.api.lists()), 2)


class TestDelete(_Base):
    def test_present_window_is_deleted(self):
        self._have()
        result = self._run(friendly_name=NAME, state='absent')
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'delete')
        self.assertEqual(
            self.api.writes(), [('DELETE', 'maintenance-windows/254626', None)]
        )
        self.assertEqual(result['diff']['after'], {})

    def test_window_is_found_by_its_synthesised_name(self):
        self._have()
        result = self._run(
            type='weekly',
            value='mon',
            start_time='03:30',
            end_time='05:30',
            state='absent',
        )
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'delete')

    def test_nothing_to_identify_the_window_fails(self):
        msg = self._fail(state='absent')['msg']
        self.assertIn('Either pass `friendly_name`', msg)
        self.assertEqual(self.api.writes(), [])

    def test_missing_window_is_a_noop(self):
        result = self._run(friendly_name=NAME, state='absent')
        self.assertFalse(result['changed'])
        self.assertEqual(result['mwindow'], {})
        self.assertEqual(self.api.writes(), [])

    def test_window_that_vanished_meanwhile_counts_as_deleted(self):
        self._have()
        self._run(friendly_name=NAME)  # fills the cache
        self.api.windows = []
        self.assertTrue(self._run(friendly_name=NAME, state='absent')['changed'])

    def test_check_mode_writes_nothing(self):
        self._have()
        result = self._run(check_mode=True, friendly_name=NAME, state='absent')
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'delete (check_mode)')
        self.assertEqual(self.api.writes(), [])


class TestHhmmToMinutes(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(mod._hhmm_to_minutes('00:00'), 0)
        self.assertEqual(mod._hhmm_to_minutes('01:30'), 90)
        self.assertEqual(mod._hhmm_to_minutes('23:59:00'), 1439)


class TestComputeDuration(unittest.TestCase):
    def test_same_day(self):
        self.assertEqual(mod._compute_duration('09:00', '17:00'), 480)

    def test_wraps_over_midnight(self):
        self.assertEqual(mod._compute_duration('22:00', '02:00'), 240)

    def test_equal_start_end_is_full_day(self):
        # duration <= 0 wraps to a full 24h window
        self.assertEqual(mod._compute_duration('03:00', '03:00'), 1440)


class TestSynthesiseName(unittest.TestCase):
    def test_with_value(self):
        params = {
            'type': 'weekly',
            'value': 'mon-wed',
            'start_time': '03:30',
            'end_time': '05:30',
        }
        self.assertEqual(mod._synthesise_name(params), 'weekly mon-wed 03:30-05:30')

    def test_without_value(self):
        params = {'type': 'daily', 'start_time': '01:00', 'end_time': '02:00'}
        self.assertEqual(mod._synthesise_name(params), 'daily 01:00-02:00')


class TestStartTime(unittest.TestCase):
    def test_recurring_window_takes_a_time(self):
        self.assertEqual(mod._split_start_time('daily', '03:30'), (None, '03:30:00'))
        self.assertEqual(
            mod._split_start_time('weekly', ' 03:30:15 '), (None, '03:30:15')
        )
        self.assertEqual(mod._comparable_start('daily', '03:30:00'), '03:30')
        self.assertEqual(mod._comparable_start('daily', '03:30:15'), '03:30:15')

    def test_once_window_takes_a_date_and_time(self):
        for text in ('2027-06-01 04:00', '2027-06-01T04:00:00'):
            self.assertEqual(
                mod._split_start_time('once', text), ('2027-06-01', '04:00:00')
            )
            self.assertEqual(mod._comparable_start('once', text), '2027-06-01 04:00')

    def test_anything_else_is_rejected(self):
        for window_type, text in (
            ('daily', '3:30'),
            ('daily', '24:00'),
            ('daily', '2027-06-01 04:00'),
            ('once', '04:00'),
            ('once', '2027-06-01'),
            ('once', '2027-06-01T04:00:00Z'),
        ):
            with self.assertRaises(ValueError):
                mod._split_start_time(window_type, text)


if __name__ == '__main__':
    unittest.main()
