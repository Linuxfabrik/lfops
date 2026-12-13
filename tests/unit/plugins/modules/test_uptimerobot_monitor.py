#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the uptimerobot_monitor pure normalizers.

These reduce the API form and the user/wire form of alert_contacts and
mwindows to the same canonical, order-independent string, which is what
keeps the module idempotent. The collection import is wired up by
tests/conftest.py.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import unittest

from ansible_collections.linuxfabrik.lfops.plugins.modules import (
    uptimerobot_monitor as mod,
)


class TestNormalizeAlertContacts(unittest.TestCase):
    def test_current_is_sorted_by_id(self):
        current = [
            {'id': 2, 'threshold': 5, 'recurrence': 0, 'friendly_name': 'b'},
            {'id': 1, 'threshold': 0, 'recurrence': 0, 'friendly_name': 'a'},
        ]
        self.assertEqual(mod._normalize_current_alert_contacts(current), '1_0_0-2_5_0')

    def test_empty_current(self):
        self.assertEqual(mod._normalize_current_alert_contacts([]), '')

    def test_desired_wire_is_sorted(self):
        self.assertEqual(
            mod._normalize_desired_alert_contacts('2_5_0-1_0_0'), '1_0_0-2_5_0'
        )

    def test_current_and_desired_match_when_equivalent(self):
        current = [
            {'id': 1, 'threshold': 0, 'recurrence': 0},
            {'id': 2, 'threshold': 5, 'recurrence': 0},
        ]
        self.assertEqual(
            mod._normalize_current_alert_contacts(current),
            mod._normalize_desired_alert_contacts('2_5_0-1_0_0'),
        )


class TestNormalizeMwindows(unittest.TestCase):
    def test_current_sorted(self):
        self.assertEqual(mod._normalize_current_mwindows([{'id': 3}, {'id': 1}]), '1-3')

    def test_desired_sorted(self):
        self.assertEqual(mod._normalize_desired_mwindows('3-1-2'), '1-2-3')

    def test_empty(self):
        self.assertEqual(mod._normalize_current_mwindows([]), '')
        self.assertEqual(mod._normalize_desired_mwindows(''), '')


class _FailJson(Exception):
    pass


class _Module:
    """Minimal stand-in for AnsibleModule: params plus a raising fail_json."""

    def __init__(self, **params):
        self.params = params

    def fail_json(self, msg):
        raise _FailJson(msg)


class TestBuildAlertContacts(unittest.TestCase):
    # Contacts with an id need no lookup, so no API call is made.

    def test_dict_items_keep_their_own_threshold_and_recurrence(self):
        module = _Module(alert_threshold=5, alert_recurrence=30)
        items = [{'id': 2, 'threshold': 1, 'recurrence': 0}, {'id': 1}]
        self.assertEqual(
            mod._build_alert_contacts(module, 'linuxfabrik', items), '2_1_0-1_5_30'
        )

    def test_monitor_level_values_default_to_zero(self):
        module = _Module(alert_threshold=None, alert_recurrence=None)
        self.assertEqual(
            mod._build_alert_contacts(module, 'linuxfabrik', [{'id': 1}]), '1_0_0'
        )

    def test_name_and_dict_form_give_the_same_wire_string(self):
        contacts = [{'friendly_name': 'monitoring@example.com', 'id': '7'}]
        original = mod.ur.get_alert_contacts
        mod.ur.get_alert_contacts = lambda module, api_key: (True, contacts)
        try:
            module = _Module(alert_threshold=1, alert_recurrence=0)
            by_name = mod._build_alert_contacts(
                module, 'linuxfabrik', ['monitoring@example.com']
            )
            by_dict = mod._build_alert_contacts(
                module,
                'linuxfabrik',
                [
                    {
                        'friendly_name': 'monitoring@example.com',
                        'threshold': 1,
                        'recurrence': 0,
                    }
                ],
            )
        finally:
            mod.ur.get_alert_contacts = original
        self.assertEqual(by_name, '7_1_0')
        self.assertEqual(by_dict, by_name)

    def test_item_without_name_or_id_fails(self):
        module = _Module(alert_threshold=None, alert_recurrence=None)
        for item in ({'threshold': 1}, 42, ''):
            with self.assertRaises(_FailJson):
                mod._build_alert_contacts(module, 'linuxfabrik', [item])


class TestAcceptedStatuscodes(unittest.TestCase):
    # The codes sent with `:1` are the complete list of up codes, and
    # UptimeRobot silently drops codes it does not know.

    def test_single_code(self):
        self.assertEqual(mod._accepted_statuscodes_wire(['401']), '401:1')

    def test_range_expands_to_the_known_codes_only(self):
        self.assertEqual(
            mod._accepted_statuscodes_wire(['200-299']),
            '200:1_201:1_202:1_203:1_204:1_205:1_206:1_207:1_208:1_226:1',
        )

    def test_codes_and_ranges_are_merged_and_sorted(self):
        self.assertEqual(
            mod._accepted_statuscodes_wire(['401', '200-201', '200']),
            '200:1_201:1_401:1',
        )

    def test_unknown_code_or_empty_range_is_rejected(self):
        for accepted in (['425'], ['209-225'], ['299-200'], []):
            with self.assertRaises(ValueError):
                mod._accepted_statuscodes_wire(accepted)

    def test_malformed_item_is_rejected(self):
        for accepted in (['2xx'], ['200-299-300'], ['200:1'], ['']):
            with self.assertRaises(ValueError):
                mod._accepted_statuscodes_wire(accepted)

    def test_matches_the_up_list_the_api_reports(self):
        self.assertEqual(
            mod._up_codes_wire(API_STATUS_TABLE['up']),
            mod._accepted_statuscodes_wire(['401']),
        )


class TestNormalizeCustomHttpHeaders(unittest.TestCase):
    # The API only accepts a JSON object and returns the headers as a dict, so
    # the user's dict, the user's JSON string and the API form have to end up as
    # the same string.

    def test_dict_json_string_and_api_form_compare_equal(self):
        expected = '{"Accept-Language": "de", "X-Test": "linuxfabrik"}'
        self.assertEqual(
            mod._normalize_custom_http_headers(
                {'X-Test': 'linuxfabrik', 'Accept-Language': 'de'}
            ),
            expected,
        )
        self.assertEqual(
            mod._normalize_custom_http_headers(
                '{"X-Test": "linuxfabrik", "Accept-Language": "de"}'
            ),
            expected,
        )

    def test_result_is_a_json_object_and_not_a_python_repr(self):
        self.assertEqual(
            mod._normalize_custom_http_headers({'X-Test': 'linuxfabrik'}),
            '{"X-Test": "linuxfabrik"}',
        )

    def test_no_headers_compare_equal_to_an_empty_dict(self):
        self.assertEqual(mod._normalize_custom_http_headers(None), '{}')
        self.assertEqual(mod._normalize_custom_http_headers({}), '{}')
        self.assertEqual(mod._normalize_custom_http_headers('{}'), '{}')

    def test_changed_value_differs(self):
        self.assertNotEqual(
            mod._normalize_custom_http_headers({'X-Test': 'linuxfabrik'}),
            mod._normalize_custom_http_headers({'X-Test': 'changed'}),
        )

    def test_anything_but_a_json_object_is_rejected(self):
        for value in ('X-Test: linuxfabrik', '["X-Test"]', '"X-Test"', 42):
            with self.assertRaises(ValueError):
                mod._normalize_custom_http_headers(value)


# getMonitors returns the complete up/down table, including codes nobody sent,
# so only the codes listed in the desired wire string are compared. Table taken
# (shortened) from a monitor configured with `200:0_401:1`.
API_STATUS_TABLE = {
    'up': [401],
    'down': [200, 201, 204, 301, 302, 400, 403, 404, 500, 503],
}


class TestNormalizeCustomHttpStatuses(unittest.TestCase):
    def test_matching_listed_codes_compare_equal(self):
        current, desired = mod._normalize_custom_http_statuses(
            API_STATUS_TABLE, '200:0_401:1'
        )
        self.assertEqual(current, desired)
        self.assertEqual(desired, '200:0_401:1')

    def test_changed_code_is_a_diff(self):
        current, desired = mod._normalize_custom_http_statuses(
            API_STATUS_TABLE, '200:0_401:0'
        )
        self.assertEqual(current, '200:0_401:1')
        self.assertNotEqual(current, desired)

    def test_unknown_code_is_a_diff(self):
        current, desired = mod._normalize_custom_http_statuses(
            API_STATUS_TABLE, '999:1'
        )
        self.assertEqual(current, '999:?')
        self.assertNotEqual(current, desired)

    def test_missing_table_is_a_diff(self):
        current, desired = mod._normalize_custom_http_statuses(None, '200:0')
        self.assertEqual(current, '200:?')
        self.assertNotEqual(current, desired)

    def test_no_diff_through_diff_for_update(self):
        current, desired = mod._normalize_custom_http_statuses(
            API_STATUS_TABLE, '200:0_401:1'
        )
        self.assertEqual(
            mod.ur.diff_for_update(
                {'custom_http_statuses': current},
                {'custom_http_statuses': desired},
                ['custom_http_statuses'],
            ),
            {},
        )


class TestApplySubTypePort(unittest.TestCase):
    # UptimeRobot ignores sub_type on edit and reports 1 for it on every port
    # monitor, so a preset has to travel, and compare, as its port.

    def test_preset_adds_its_port(self):
        self.assertEqual(
            mod._apply_sub_type_port({'sub_type': 'https'}),
            {'sub_type': 'https', 'port': 443},
        )

    def test_explicit_port_wins(self):
        self.assertEqual(
            mod._apply_sub_type_port({'sub_type': 'https', 'port': 8443}),
            {'sub_type': 'https', 'port': 8443},
        )

    def test_custom_and_missing_sub_type_add_nothing(self):
        self.assertEqual(
            mod._apply_sub_type_port({'sub_type': 'custom', 'port': 2222}),
            {'sub_type': 'custom', 'port': 2222},
        )
        self.assertEqual(mod._apply_sub_type_port({'url': 'x'}), {'url': 'x'})

    def test_preset_matches_the_port_the_api_reports(self):
        # getMonitors returns sub_type 1 and port 443 for an https preset, which
        # must not count as a change.
        current = {'sub_type': 1, 'port': 443}
        desired = mod._apply_sub_type_port({'sub_type': 'https'})
        self.assertEqual(
            mod.ur.diff_for_update(current, desired, ['port']),
            {},
        )


if __name__ == '__main__':
    unittest.main()
