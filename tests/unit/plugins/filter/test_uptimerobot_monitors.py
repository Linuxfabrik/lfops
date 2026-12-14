#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the `uptimerobot_monitors` filter plugin.

A filter plugin runs on the Ansible controller only, so this test runs on
the controller matrix, not on the Python 3.6 (RHEL 8) managed-node tier.
See `tests/README.md`.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import importlib.util
import os
import unittest

from ansible.errors import AnsibleFilterError

# The plugin lives outside any importable package, so load it by path
# (repo_root/plugins/filter/uptimerobot_monitors.py) relative to this test file.
_PLUGIN_PATH = os.path.join(
    os.path.dirname(__file__),
    '..',
    '..',
    '..',
    '..',
    'plugins',
    'filter',
    'uptimerobot_monitors.py',
)
_spec = importlib.util.spec_from_file_location('uptimerobot_monitors', _PLUGIN_PATH)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
uptimerobot_monitors = _module.uptimerobot_monitors


def _names(monitors, defaults=None):
    return [m['friendly_name'] for m in uptimerobot_monitors(monitors, defaults)]


class TestNames(unittest.TestCase):
    def test_prefix_and_url_without_protocol(self):
        self.assertEqual(
            _names(
                [
                    {'prefix': '001', 'url': 'https://www.example.com/login'},
                    {'prefix': '001', 'url': 'http://www.example.com'},
                    {'prefix': '001', 'url': 'www.example.com'},
                ]
            ),
            [
                '001 www.example.com/login',
                '001 www.example.com',
                '001 www.example.com',
            ],
        )

    def test_prefix_is_not_repeated(self):
        self.assertEqual(
            _names([{'prefix': '001', 'url': 'https://001-app.example.com/login'}]),
            ['001-app.example.com/login'],
        )

    def test_given_name_wins(self):
        self.assertEqual(
            _names(
                [{'prefix': '001', 'url': 'https://example.com', 'friendly_name': 'x'}]
            ),
            ['x'],
        )

    def test_without_prefix_the_url_is_the_name(self):
        self.assertEqual(
            _names([{'url': 'https://www.example.com'}, {'prefix': '', 'url': 'a'}]),
            ['www.example.com', 'a'],
        )

    def test_numeric_prefix(self):
        self.assertEqual(_names([{'prefix': 1, 'url': 'https://a'}]), ['1 a'])

    def test_name_only_is_enough(self):
        self.assertEqual(
            uptimerobot_monitors([{'friendly_name': 'x', 'state': 'absent'}]),
            [{'friendly_name': 'x', 'state': 'absent'}],
        )

    def test_neither_name_nor_url(self):
        with self.assertRaises(AnsibleFilterError) as ctx:
            uptimerobot_monitors([{'prefix': '001', 'interval': 60}])
        self.assertIn('needs `friendly_name` or `url`', str(ctx.exception))


class TestDefaults(unittest.TestCase):
    def test_monitor_wins_over_defaults(self):
        defaults = {'prefix': '001', 'interval': 60, 'mwindows': ['daily 03:00-05:00']}
        monitors = [
            {'url': 'https://a.example.com'},
            {'url': 'https://b.example.com', 'interval': 300, 'mwindows': []},
            {'url': 'https://c.example.com', 'prefix': '094'},
        ]
        self.assertEqual(
            uptimerobot_monitors(monitors, defaults),
            [
                {
                    'friendly_name': '001 a.example.com',
                    'interval': 60,
                    'mwindows': ['daily 03:00-05:00'],
                    'prefix': '001',
                    'url': 'https://a.example.com',
                },
                {
                    'friendly_name': '001 b.example.com',
                    'interval': 300,
                    'mwindows': [],
                    'prefix': '001',
                    'url': 'https://b.example.com',
                },
                {
                    'friendly_name': '094 c.example.com',
                    'interval': 60,
                    'mwindows': ['daily 03:00-05:00'],
                    'prefix': '094',
                    'url': 'https://c.example.com',
                },
            ],
        )

    def test_input_is_not_modified(self):
        defaults = {'interval': 60}
        monitors = [{'url': 'https://a.example.com'}]
        uptimerobot_monitors(monitors, defaults)
        self.assertEqual(defaults, {'interval': 60})
        self.assertEqual(monitors, [{'url': 'https://a.example.com'}])

    def test_name_cannot_be_a_default(self):
        with self.assertRaises(AnsibleFilterError) as ctx:
            uptimerobot_monitors([{'url': 'https://a'}], {'friendly_name': 'x'})
        self.assertIn('cannot be a default', str(ctx.exception))

    def test_no_defaults(self):
        self.assertEqual(uptimerobot_monitors([]), [])
        self.assertEqual(uptimerobot_monitors([], {}), [])


class TestArguments(unittest.TestCase):
    def test_wrong_types(self):
        for args, needle in (
            (({'url': 'a'},), 'input must be a list'),
            (([{'url': 'a'}], []), 'defaults must be a dictionary'),
            ((['a'],), 'every monitor must be a dictionary'),
        ):
            with self.assertRaises(AnsibleFilterError) as ctx:
                uptimerobot_monitors(*args)
            self.assertIn(needle, str(ctx.exception))


if __name__ == '__main__':
    unittest.main()
