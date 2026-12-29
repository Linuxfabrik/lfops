#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the uptimerobot module_util pure helpers.

These cover the wire-format builders, the secret-redaction helper, the
cache-key hashing, the friendly-name resolution and the read-direction
response translators (which encode the idempotency-critical mapping
between UptimeRobot integer IDs and the human-readable labels). All are
pure functions; no HTTP and no filesystem is touched. The collection
import is wired up by tests/conftest.py.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import io
import json
import shutil
import tempfile
import unittest
from unittest import mock

from ansible_collections.linuxfabrik.lfops.plugins.module_utils import uptimerobot as ur


class TestSharedValues(unittest.TestCase):
    def test_presets_stand_for_their_well_known_ports(self):
        self.assertEqual(
            ur.MONITOR_SUB_TYPE_PORT,
            {'ftp': 21, 'http': 80, 'https': 443, 'imap': 143, 'pop3': 110, 'smtp': 25},
        )


class _FakeModule:
    def log(self, msg):
        pass

    def warn(self, msg):
        pass


class _FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def read(self):
        return json.dumps(self.payload).encode('utf-8')


class TestSafeKeysAndCache(unittest.TestCase):
    def test_safe_keys_redacts_secrets(self):
        self.assertEqual(
            ur._safe_keys({'httpPassword': 'x', 'password': 'y', 'friendlyName': 'n'}),
            ['friendlyName', 'httpPassword=<redacted>', 'password=<redacted>'],
        )

    def test_cache_key_stable_and_param_sensitive(self):
        a = ur._cache_key('v3monitors', 'k', {'x': 1})
        b = ur._cache_key('v3monitors', 'k', {'x': 1})
        c = ur._cache_key('v3monitors', 'k', {'x': 2})
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)


class TestFriendlyNames(unittest.TestCase):
    def test_find_by_friendly_name(self):
        items = [{'friendly_name': 'a'}, {'friendly_name': 'b'}]
        self.assertEqual(ur.find_by_friendly_name(items, 'b'), {'friendly_name': 'b'})
        self.assertIsNone(ur.find_by_friendly_name(items, 'missing'))


class TestErrorFromInfo(unittest.TestCase):
    """The reason of a rejected request comes from the response body, not from
    the HTTP reason phrase that fetch_url() puts into `msg`."""

    def test_v3_message_list(self):
        info = {'status': 400, 'body': b'{"message":["time must match","x"]}'}
        self.assertEqual(ur._error_from_info(info), 'time must match; x')

    def test_raw_body_then_reason_phrase(self):
        self.assertEqual(
            ur._error_from_info({'body': b'gateway down\n'}), 'gateway down'
        )
        self.assertEqual(
            ur._error_from_info({'msg': 'HTTP Error 502: Bad Gateway'}),
            'HTTP Error 502: Bad Gateway',
        )


class TestListV3(unittest.TestCase):
    """v3 lists are paged with a `nextLink`, which is a complete URL."""

    def run_list(self, pages):
        calls = []

        def fake_fetch_url(
            module, url, data=None, headers=None, method=None, **_kwargs
        ):
            calls.append((method, url))
            return _FakeResponse(pages[len(calls) - 1]), {'status': 200}

        with mock.patch.object(ur, 'fetch_url', side_effect=fake_fetch_url):
            result = ur._list_v3(_FakeModule(), 'k', 'monitors?limit=200')
        return result, calls

    def test_follows_next_link_to_the_last_page(self):
        second = ur.API_BASE_V3 + 'monitors?limit=200&cursor=2'
        result, calls = self.run_list(
            [
                {'data': [{'id': 1}, {'id': 2}], 'nextLink': second},
                {'data': [{'id': 3}], 'nextLink': None},
            ]
        )
        self.assertEqual(result, (True, [{'id': 1}, {'id': 2}, {'id': 3}]))
        self.assertEqual(
            calls,
            [('GET', ur.API_BASE_V3 + 'monitors?limit=200'), ('GET', second)],
        )

    def test_single_page_without_next_link(self):
        result, calls = self.run_list([{'data': []}])
        self.assertEqual(result, (True, []))
        self.assertEqual(len(calls), 1)


class TestListV3Fresh(unittest.TestCase):
    """GET /monitors and /maintenance-windows are answered from a cache that
    is keyed by `limit`; a cached answer says so in `x-cache`."""

    def run_list(self, answers, query=''):
        """`answers` is a list of (x-cache value, payload) per request."""
        urls = []

        def fake_fetch_url(module, url, **_kwargs):
            urls.append(url)
            cache, payload = answers[len(urls) - 1]
            info = {'status': 200}
            if cache:
                info['x-cache'] = cache
            return _FakeResponse(payload), info

        with mock.patch.object(ur, 'fetch_url', side_effect=fake_fetch_url):
            result = ur._list_v3_fresh(_FakeModule(), 'k', 'monitors', query)
        return result, urls

    @staticmethod
    def limit(url):
        return int(url.split('limit=')[1].split('&')[0])

    def test_fresh_answer_is_taken(self):
        result, urls = self.run_list([('MISS', {'data': [{'id': 1}]})])
        self.assertEqual(result, (True, [{'id': 1}]))
        self.assertEqual(len(urls), 1)
        self.assertTrue(101 <= self.limit(urls[0]) <= 200, urls[0])

    def test_answer_without_the_header_counts_as_fresh(self):
        result, urls = self.run_list([(None, {'data': [{'id': 1}]})])
        self.assertEqual(result, (True, [{'id': 1}]))
        self.assertEqual(len(urls), 1)

    def test_cached_answer_is_asked_for_again_with_another_limit(self):
        result, urls = self.run_list(
            [
                ('HIT', {'data': [{'id': 'stale'}]}),
                ('hit', {'data': [{'id': 'stale'}]}),
                ('MISS', {'data': [{'id': 'fresh'}]}),
            ]
        )
        self.assertEqual(result, (True, [{'id': 'fresh'}]))
        self.assertEqual(len({self.limit(url) for url in urls}), 3)

    def test_gives_up_after_too_many_cached_answers(self):
        answers = [('HIT', {'data': []})] * ur._FRESH_LIST_ATTEMPTS
        result, urls = self.run_list(answers)
        self.assertFalse(result[0])
        self.assertIn('from its cache', result[1])
        self.assertEqual(len(urls), ur._FRESH_LIST_ATTEMPTS)

    def test_following_pages_and_the_query_are_kept(self):
        second = ur.API_BASE_V3 + 'monitors?limit=150&cursor=2'
        result, urls = self.run_list(
            [
                ('MISS', {'data': [{'id': 1}], 'nextLink': second}),
                ('MISS', {'data': [{'id': 2}], 'nextLink': None}),
            ],
            query='&name=Let%27s%20Encrypt',
        )
        self.assertEqual(result, (True, [{'id': 1}, {'id': 2}]))
        self.assertTrue(urls[0].endswith('&name=Let%27s%20Encrypt'), urls[0])
        self.assertEqual(urls[1], second)

    def test_error_is_passed_on(self):
        def fake_fetch_url(module, url, **_kwargs):
            return None, {'status': 500, 'msg': 'HTTP Error 500', 'body': b'{}'}

        with mock.patch.object(ur, 'fetch_url', side_effect=fake_fetch_url):
            success, msg = ur._list_v3_fresh(_FakeModule(), 'k', 'monitors')
        self.assertFalse(success)
        self.assertIn('HTTP 500', msg)


class TestGetProviderMonitor(unittest.TestCase):
    def test_name_is_quoted(self):
        urls = []

        def fake_fetch_url(module, url, **_kwargs):
            urls.append(url)
            return _FakeResponse({'data': [], 'nextLink': None}), {'status': 200}

        with mock.patch.object(ur, 'fetch_url', side_effect=fake_fetch_url):
            result = ur.get_provider_monitor(
                _FakeModule(), 'k', {'id': 1617, 'name': "Let's Encrypt"}
            )
        self.assertEqual(result, (True, None))
        self.assertTrue(urls[0].endswith('&name=Let%27s%20Encrypt'), urls[0])


class TestDeleteProviderMonitor(unittest.TestCase):
    def delete(self, status, body):
        def fake_fetch_url(module, url, **_kwargs):
            if status == 200:
                # the API answers a DELETE without a body
                return io.BytesIO(b''), {'status': 200}
            return None, {'status': status, 'body': json.dumps(body).encode('utf-8')}

        with mock.patch.object(
            ur, 'fetch_url', side_effect=fake_fetch_url
        ), mock.patch.object(ur, '_cache_invalidate'):
            return ur.delete_provider_monitor(_FakeModule(), 'k', 805013240)

    def test_deleted(self):
        self.assertEqual(self.delete(200, None), (True, None))

    def test_already_gone_counts_as_deleted(self):
        self.assertEqual(self.delete(404, {'message': 'not found'}), (True, None))

    def test_other_errors_are_reported(self):
        success, result = self.delete(500, {'message': 'Internal Server Error'})
        self.assertFalse(success)
        self.assertIn('HTTP 500', result)
        self.assertIn('Internal Server Error', result)


_ALERT_CONTACTS = (
    {'id': '7068316', 'friendly_name': 'monitoring@example.com'},
    {'id': '7068317', 'friendly_name': 'ops@example.com'},
)


class TestResolveAlertContacts(unittest.TestCase):
    def resolve(self, items, **kwargs):
        with mock.patch.object(
            ur, 'get_alert_contacts', return_value=(True, list(_ALERT_CONTACTS))
        ) as listing:
            result = ur.resolve_alert_contacts(_FakeModule(), 'k', items, **kwargs)
        return result, listing

    def test_names_take_the_defaults(self):
        result, _listing = self.resolve(
            ['ops@example.com'], default_threshold=1, default_recurrence=30
        )
        self.assertEqual(result, [{'id': 7068317, 'threshold': 1, 'recurrence': 30}])

    def test_own_values_win_over_the_defaults(self):
        result, _listing = self.resolve(
            [{'friendly_name': 'monitoring@example.com', 'threshold': 5}],
            default_threshold=1,
        )
        self.assertEqual(result, [{'id': 7068316, 'threshold': 5, 'recurrence': 0}])

    def test_ids_need_no_listing(self):
        result, listing = self.resolve([{'id': '42'}])
        self.assertEqual(result, [{'id': 42, 'threshold': 0, 'recurrence': 0}])
        listing.assert_not_called()

    def test_nothing_to_resolve(self):
        result, listing = self.resolve([])
        self.assertEqual(result, [])
        listing.assert_not_called()


class TestMonitorFromV3(unittest.TestCase):
    """A v3 monitor is read into the names and values of the module options."""

    ITEM = {  # noqa: RUF012
        'assignedAlertContacts': [
            {'alertContactId': '7848371', 'threshold': 1, 'recurrence': 0},
            {'alertContactId': 7068318, 'threshold': 0, 'recurrence': 30},
        ],
        'authType': 'HTTP_BASIC',
        'checkSSLErrors': True,
        'config': {
            'applicationErrorRetries': 1,
            'ipVersion': 'ipv6Only',
            'sslExpirationPeriodDays': [30, 7],
        },
        'customFields': {'team': 'ops'},
        'customHttpHeaders': [],
        'domainExpirationReminder': True,
        'followRedirections': False,
        'friendlyName': '001 www.example.com/?a&#061;b',
        'gracePeriod': 30,
        'groupId': 0,
        'heartbeatUrl': None,
        'httpMethodType': 'GET',
        'httpPassword': 'linuxfabrik',
        'httpPasswordDigest': 'd1g35t',
        'httpUsername': 'user',
        'id': 805000001,
        'interval': 60,
        'keywordCaseType': 1,
        'keywordType': 'ALERT_NOT_EXISTS',
        'keywordValue': 'OK',
        'maintenanceWindows': [{'id': 254626}, {'id': 254625}],
        'port': None,
        'postValueData': {'b': 1, 'a': 2},
        'postValueType': 'RAW_JSON',
        'regionalData': {
            'INFRASTRUCTURE': 'New',
            'MANUAL_SELECTED': True,
            'REGION': ['na', 'eu'],
            'THRESHOLD': {'eu': 5000, 'na': 5000},
        },
        'responseTimeThreshold': 0,
        'responseTimeThresholdMode': 'manual',
        'sslExpirationReminder': False,
        'status': 'LOOKS_DOWN',
        'successHttpResponseCodes': ['2xx', '401'],
        'tags': [{'id': 2, 'name': 'web'}, {'id': 1, 'name': 'prod'}],
        'timeout': 30,
        'type': 'KEYWORD',
        'url': 'https://www.example.com/?a&#061;b',
    }

    def test_all_fields(self):
        self.assertEqual(
            ur.monitor_from_v3(dict(self.ITEM)),
            {
                'accepted_statuscodes': ['2xx', '401'],
                'alert_contacts': [
                    {'id': 7068318, 'threshold': 0, 'recurrence': 30},
                    {'id': 7848371, 'threshold': 1, 'recurrence': 0},
                ],
                'application_error_retries': 1,
                'custom_fields': {'team': 'ops'},
                'custom_http_headers': {},
                'domain_expiration_reminder': True,
                'follow_redirects': False,
                'friendly_name': '001 www.example.com/?a=b',
                'grace_period': 30,
                'group_id': 0,
                'heartbeat_url': None,
                'http_auth_type': 'basic',
                'http_method': 'get',
                'http_password_digest': 'd1g35t',
                'http_username': 'user',
                'id': 805000001,
                'ignore_ssl_errors': False,
                'interval': 60,
                'ip_version': 'ipv6',
                'keyword_case_type': 'ci',
                'keyword_type': 'notex',
                'keyword_value': 'OK',
                'mwindows': [254625, 254626],
                'port': None,
                'port_alert_condition': None,
                'post_type': 'raw data',
                'post_value': '{"a": 2, "b": 1}',
                'regions': ['eu', 'na'],
                'response_time_threshold': '5000',
                'ssl_expiration_period_days': [7, 30],
                'ssl_expiration_reminder': False,
                'status': 'seems_down',
                'tags': ['prod', 'web'],
                'timeout': 30,
                'type': 'keyw',
                'url': 'https://www.example.com/?a=b',
            },
        )

    def test_values_without_a_label_are_passed_on_in_lower_case(self):
        monitor = ur.monitor_from_v3(
            {'type': 'DNS', 'status': 'NEW_STATE', 'authType': None}
        )
        self.assertEqual(monitor['type'], 'dns')
        self.assertEqual(monitor['status'], 'NEW_STATE')
        self.assertIsNone(monitor['http_auth_type'])
        self.assertIsNone(monitor['keyword_case_type'])
        self.assertIsNone(monitor['ignore_ssl_errors'])

    def test_monitor_without_the_optional_settings(self):
        for unset in (None, {}):
            monitor = ur.monitor_from_v3(
                {'type': 'PORT', 'config': unset, 'customFields': unset}
            )
            self.assertIsNone(monitor['application_error_retries'])
            self.assertEqual(monitor['custom_fields'], {})
            self.assertEqual(monitor['ip_version'], 'any')
            self.assertEqual(monitor['regions'], [])
            self.assertEqual(monitor['response_time_threshold'], 'off')
            self.assertEqual(monitor['ssl_expiration_period_days'], [])

    def test_port_alert_condition(self):
        monitor = ur.monitor_from_v3({'type': 'PORT', 'portAlertCondition': 'OPEN'})
        self.assertEqual(monitor['port_alert_condition'], 'open')

    def test_response_time_threshold(self):
        def threshold(mode, regional):
            return ur.monitor_from_v3(
                {'responseTimeThresholdMode': mode, 'regionalData': regional}
            )['response_time_threshold']

        self.assertEqual(threshold('off', {'REGION': ['na']}), 'off')
        self.assertEqual(threshold('auto', {'REGION': ['na']}), 'auto')
        # `manual` without a value is what v3 reports as `off` on the next read
        self.assertEqual(threshold('manual', {'REGION': ['na']}), 'off')
        self.assertEqual(
            threshold('manual', {'REGION': ['na'], 'THRESHOLD': {'na': 3000}}), '3000'
        )
        self.assertEqual(
            threshold('manual', {'REGION': ['eu', 'na'], 'THRESHOLD': {'eu': 3000}}),
            'eu=3000, na=None',
        )

    def test_no_password_has_no_digest(self):
        self.assertEqual(ur.password_digest('', 'k'), '')
        self.assertEqual(ur.password_digest(None, 'k'), '')
        self.assertEqual(len(ur.password_digest('linuxfabrik', 'k')), 64)

    def test_digest_is_keyed_with_the_api_key(self):
        self.assertNotEqual(
            ur.password_digest('linuxfabrik', 'k'),
            ur.password_digest('linuxfabrik', 'other'),
        )


class TestListMonitors(unittest.TestCase):
    """The list leaves out provider monitors and gets around the API cache."""

    def setUp(self):
        self.cache_dir = tempfile.mkdtemp(prefix='lfops_uptimerobot_list_')
        self.urls = []

    def tearDown(self):
        shutil.rmtree(self.cache_dir, ignore_errors=True)

    def list(self, now=1797175000):
        def fake_fetch_url(module, url, **_kwargs):
            self.urls.append(url)
            data = [
                {'id': 1, 'type': 'HTTP', 'friendlyName': 'a', 'httpPassword': 'x'},
                {'id': 2, 'type': 'THIRD_PARTY_SERVICE', 'friendlyName': 'GitHub'},
            ]
            return _FakeResponse({'data': data, 'nextLink': None}), {'status': 200}

        with mock.patch.object(
            ur, 'fetch_url', side_effect=fake_fetch_url
        ), mock.patch.object(ur, 'CACHE_DIR', self.cache_dir), mock.patch.object(
            ur.time, 'time', return_value=now
        ):
            return ur.list_monitors(_FakeModule(), 'k')

    def test_provider_monitors_are_left_out(self):
        success, monitors = self.list()
        self.assertTrue(success)
        self.assertEqual([m['friendly_name'] for m in monitors], ['a'])
        self.assertEqual(
            monitors[0]['http_password_digest'], ur.password_digest('x', 'k')
        )

    def test_second_call_is_answered_from_disk(self):
        self.assertEqual(self.list(), self.list())
        self.assertEqual(len(self.urls), 1)


class TestMwindowTranslation(unittest.TestCase):
    def test_days_from_labels_and_numbers(self):
        self.assertEqual(ur.mwindow_days('weekly', 'wed-mon-fri'), [1, 3, 5])
        self.assertEqual(ur.mwindow_days('weekly', 'SUN'), [7])
        self.assertEqual(ur.mwindow_days('weekly', '2-4'), [2, 4])
        self.assertEqual(ur.mwindow_days('monthly', '10-17-26'), [10, 17, 26])
        self.assertEqual(ur.mwindow_days('monthly', 15), [15])

    def test_last_day_of_the_month(self):
        self.assertEqual(ur.mwindow_days('monthly', '-1'), [-1])
        self.assertEqual(ur.mwindow_days('monthly', '-1-15'), [-1, 15])
        self.assertEqual(ur.mwindow_days('monthly', '1--1'), [-1, 1])

    def test_types_without_days(self):
        self.assertEqual(ur.mwindow_days('daily', 'mon'), [])
        self.assertEqual(ur.mwindow_days('once', None), [])
        self.assertEqual(ur.mwindow_days('weekly', ''), [])

    def test_unknown_day_is_rejected(self):
        for window_type, value in (('weekly', 'someday'), ('monthly', 'mon')):
            with self.assertRaises(ValueError):
                ur.mwindow_days(window_type, value)

    def test_window_from_v3(self):
        self.assertEqual(
            ur.mwindow_from_v3(
                {
                    'date': None,
                    'days': [5, 1],
                    'duration': 120,
                    'id': 254626,
                    'interval': 'weekly',
                    'monitorIds': [9, 4],
                    'name': 'weekly mon-fri 03:30-05:30',
                    'status': 'active',
                    'time': '03:30:00',
                }
            ),
            {
                'days': [1, 5],
                'duration': 120,
                'friendly_name': 'weekly mon-fri 03:30-05:30',
                'id': 254626,
                'monitor_ids': [4, 9],
                'start_time': '03:30',
                'status': 'active',
                'type': 'weekly',
                'value': 'mon-fri',
            },
        )

    def test_days_of_a_daily_window_are_dropped(self):
        window = ur.mwindow_from_v3({'interval': 'daily', 'days': [0], 'time': 'x'})
        self.assertEqual(window['days'], [])
        self.assertNotIn('value', window)

    def test_once_window_carries_its_date_and_odd_seconds_stay(self):
        window = ur.mwindow_from_v3(
            {'interval': 'once', 'date': '2027-06-01', 'time': '04:00:30'}
        )
        self.assertEqual(window['start_time'], '2027-06-01 04:00:30')


class TestMwindowWrites(unittest.TestCase):
    def call(self, function, status, payload, *args):
        calls = []

        def fake_fetch_url(module, url, data=None, method=None, **_kwargs):
            calls.append((method, url.split('/v3/')[1], data))
            if status >= 300:
                return None, {'status': status, 'msg': 'HTTP Error', 'body': b'{}'}
            return _FakeResponse(payload), {'status': status}

        with mock.patch.object(
            ur, 'fetch_url', side_effect=fake_fetch_url
        ), mock.patch.object(ur, '_cache_invalidate') as invalidate:
            result = function(_FakeModule(), 'k', *args)
        return result, calls, [c[0][0] for c in invalidate.call_args_list]

    def test_update_returns_the_translated_window_and_drops_the_caches(self):
        result, calls, invalidated = self.call(
            ur.update_mwindow,
            200,
            {'id': 7, 'name': 'a', 'interval': 'daily', 'time': '03:30:00'},
            7,
            {'duration': 60},
        )
        self.assertEqual(
            calls, [('PATCH', 'maintenance-windows/7', b'{"duration": 60}')]
        )
        self.assertEqual(result[1]['friendly_name'], 'a')
        # monitors list their windows, so their caches go as well
        self.assertEqual(invalidated, ['v3mwindows', 'v3monitors'])

    def test_deleting_a_window_that_is_gone_is_not_an_error(self):
        result, _, _ = self.call(ur.delete_mwindow, 404, None, 7)
        self.assertEqual(result, (True, None))

    def test_other_errors_are_passed_on(self):
        result, _, _ = self.call(ur.delete_mwindow, 500, None, 7)
        self.assertFalse(result[0])
        self.assertIn('HTTP 500', result[1])


class TestMonitorWrites(unittest.TestCase):
    def call(self, function, status, payload, *args):
        calls = []

        def fake_fetch_url(module, url, data=None, method=None, **_kwargs):
            calls.append((method, url.split('/v3/')[1], data))
            if status >= 300:
                return None, {'status': status, 'msg': 'HTTP Error', 'body': b'{}'}
            return _FakeResponse(payload), {'status': status}

        with mock.patch.object(
            ur, 'fetch_url', side_effect=fake_fetch_url
        ), mock.patch.object(ur, '_cache_invalidate') as invalidate:
            result = function(_FakeModule(), 'k', *args)
        return result, calls, [c[0][0] for c in invalidate.call_args_list]

    def test_update_returns_the_translated_monitor_and_drops_the_cache(self):
        result, calls, invalidated = self.call(
            ur.update_monitor,
            200,
            {'id': 7, 'type': 'HTTP', 'friendlyName': 'a', 'httpPassword': 'x'},
            7,
            {'interval': 60},
        )
        self.assertEqual(calls, [('PATCH', 'monitors/7', b'{"interval": 60}')])
        self.assertTrue(result[0])
        self.assertEqual(result[1]['friendly_name'], 'a')
        self.assertNotIn('httpPassword', result[1])
        self.assertEqual(invalidated, ['v3monitors'])

    def test_pause_and_start(self):
        for paused, action in ((True, 'pause'), (False, 'start')):
            _, calls, _ = self.call(ur.pause_monitor, 201, {'id': 7}, 7, paused)
            self.assertEqual(calls, [('POST', f'monitors/7/{action}', None)])

    def test_deleting_a_monitor_that_is_gone_is_not_an_error(self):
        result, _, invalidated = self.call(ur.delete_monitor, 404, None, 7)
        self.assertEqual(result, (True, None))
        self.assertEqual(invalidated, ['v3monitors'])

    def test_other_errors_are_passed_on(self):
        result, _, _ = self.call(ur.delete_monitor, 500, None, 7)
        self.assertFalse(result[0])
        self.assertIn('HTTP 500', result[1])


if __name__ == '__main__':
    unittest.main()


class TestContactFromV3(unittest.TestCase):
    def test_personal_contact_without_a_name(self):
        self.assertEqual(
            ur.contact_from_v3(
                {
                    'enableNotificationsFor': 'Down',
                    'friendlyName': None,
                    'id': '7068317',
                    'sslExpirationReminder': True,
                    'status': 'Paused',
                    'type': 'ProSms',
                    'value': '+41000000000',
                },
                'personal',
            ),
            {
                'friendly_name': '',
                'id': 7068317,
                'kind': 'personal',
                'notify_on': 'down',
                'ssl_expiration_reminder': True,
                'status': 'paused',
                'type': 'prosms',
                'value': '+41000000000',
            },
        )

    def test_webhook_without_settings(self):
        contact = ur.contact_from_v3(
            {'id': 1, 'type': 'Webhook', 'customValue': None, 'customHeaders': None},
            'integration',
        )
        self.assertEqual(contact['custom_http_headers'], {})
        self.assertEqual(contact['post_value'], '')
        self.assertFalse(contact['send_as_json'])
        self.assertFalse(contact['send_as_post_parameters'])
        self.assertFalse(contact['send_as_query_string'])

    def test_webhook_with_unreadable_settings(self):
        for custom_value in ('not json', '[1]'):
            contact = ur.contact_from_v3(
                {'id': 1, 'type': 'Webhook', 'customValue': custom_value}, 'integration'
            )
            self.assertEqual(contact['post_value'], '')

    def test_team_contact_takes_its_name_from_name(self):
        contact = ur.contact_from_v3(
            {'id': 7068318, 'name': 'team@example.com', 'type': 'Email'}, 'team'
        )
        self.assertEqual(contact['friendly_name'], 'team@example.com')
        self.assertNotIn('notify_on', contact)


class TestContactWrites(unittest.TestCase):
    def call(self, function, status, payload, *args):
        calls = []

        def fake_fetch_url(module, url, data=None, method=None, **_kwargs):
            calls.append((method, url.split('/v3/')[1]))
            if status >= 300:
                return None, {'status': status, 'msg': 'HTTP Error', 'body': b'{}'}
            return _FakeResponse(payload), {'status': status}

        with mock.patch.object(
            ur, 'fetch_url', side_effect=fake_fetch_url
        ), mock.patch.object(ur, '_cache_invalidate') as invalidate:
            result = function(_FakeModule(), 'k', *args)
        return result, calls, [c[0][0] for c in invalidate.call_args_list]

    def test_each_kind_has_its_endpoint(self):
        for kind, path in (
            ('personal', 'alert-contacts'),
            ('integration', 'integrations'),
        ):
            _, calls, _ = self.call(ur.create_alert_contact, 201, {'id': 7}, kind, {})
            self.assertEqual(calls, [('POST', path)])
            _, calls, _ = self.call(
                ur.update_alert_contact, 200, {'id': 7}, kind, 7, {}
            )
            self.assertEqual(calls, [('PATCH', f'{path}/7')])
            _, calls, _ = self.call(ur.delete_alert_contact, 200, None, kind, 7)
            self.assertEqual(calls, [('DELETE', f'{path}/7')])

    def test_write_returns_the_translated_contact_and_drops_the_cache(self):
        result, _, invalidated = self.call(
            ur.update_alert_contact,
            200,
            {'id': 7, 'type': 'Email', 'friendlyName': 'a'},
            'personal',
            7,
            {},
        )
        self.assertEqual(result[1]['friendly_name'], 'a')
        self.assertEqual(result[1]['kind'], 'personal')
        self.assertEqual(invalidated, ['v3contacts'])

    def test_deleting_a_contact_that_is_gone_is_not_an_error(self):
        result, _, _ = self.call(ur.delete_alert_contact, 404, None, 'personal', 7)
        self.assertEqual(result, (True, None))

    def test_other_errors_are_passed_on(self):
        result, _, _ = self.call(ur.delete_alert_contact, 500, None, 'personal', 7)
        self.assertFalse(result[0])
        self.assertIn('HTTP 500', result[1])


class TestPspFromV3(unittest.TestCase):
    def test_missing_values_get_their_empty_form(self):
        self.assertEqual(
            ur.psp_from_v3(
                {
                    'customDomain': None,
                    'friendlyName': 'Status',
                    'id': 4321,
                    'monitorIds': ['805000102', 805000101],
                    'status': 'ENABLED',
                    'urlKey': 'linuxfabrik',
                }
            ),
            {
                'custom_domain': '',
                'friendly_name': 'Status',
                'hide_url_links': False,
                'id': 4321,
                'monitors': [805000101, 805000102],
                'password_set': False,
                'standard_url': 'https://stats.uptimerobot.com/linuxfabrik',
                'status': 'active',
            },
        )


class TestSnakeCase(unittest.TestCase):
    def test_keys_at_every_level(self):
        self.assertEqual(
            ur._snake_case_keys(
                {'monitorsCount': 1, 'activeSubscription': {'expirationDate': 'x'}}
            ),
            {'monitors_count': 1, 'active_subscription': {'expiration_date': 'x'}},
        )
