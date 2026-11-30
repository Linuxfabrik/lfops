#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the `coolwsd_pbkdf2` filter plugin.

`coolwsd_pbkdf2` is a filter plugin and therefore runs on the Ansible
controller only, so this test runs on the controller matrix, not on the
Python 3.6 (RHEL 8) managed-node tier. See `tests/README.md`.

The reference values were produced by Collabora Online itself, with
`coolconfig set-admin-password --user=admin --password=...` of coolwsd
26.04.6.2 on Debian 13, which picks a random salt. Re-deriving them from the
salt coolconfig chose proves that the filter writes what coolwsd accepts.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import importlib.util
import os
import unittest

from ansible.errors import AnsibleFilterError

# The plugin lives outside any importable package, so load it by path
# (repo_root/plugins/filter/coolwsd_pbkdf2.py) relative to this test file.
_PLUGIN_PATH = os.path.join(
    os.path.dirname(__file__),
    '..',
    '..',
    '..',
    '..',
    'plugins',
    'filter',
    'coolwsd_pbkdf2.py',
)
_spec = importlib.util.spec_from_file_location('coolwsd_pbkdf2', _PLUGIN_PATH)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
coolwsd_pbkdf2 = _module.coolwsd_pbkdf2


# (password, admin_console.secure_password) as written by coolconfig, with its defaults
_COOLCONFIG_26_04_6_2_DEFAULTS = (
    'linuxfabrik',
    'pbkdf2.sha512.10000.'
    '706d7fca5f6340b8139845d77743a52631ec6497d0b9a993fc298725c6d5c7ac'
    '1fa3b3b4ae4e3d5c7d96eb5a5424050d1db2b426af344dad886f13986ec2b53a'
    '4359ca14da6c9fb5c6e8f5d7394d63d6a5c82ce4835600b65115ddb1bcd41136'
    '0bae21b2d2927a5168afa87288e1010c15749001902fe4fdd4e8ac718818d296.'
    'f2c4c47d4faafcc78d166ea7efaf7dd32149f872c7a1a73466f4a5e78b250db8'
    '0b554bb486fed090812e104da8bd44ac54502e5234ecad9b306421e50ec5daec'
    'ebd1978cac5625d3613c370a4693b029bcbea4d082d458746609f79f7f454bb4'
    '71f8ac47ef37c682783e63f41a4c29ec0cf1584880b0598d1bb39d3acc44f544',
)
# with `--pwd-iterations=1000 --pwd-hash-length=64`
_COOLCONFIG_26_04_6_2_NON_ASCII = (
    'pässwörd€',
    'pbkdf2.sha512.1000.10c3ec43e818cf7c05cc194db87b9bbad27b8f6a.'
    '4a4cf694e2798efa724ab15f2633fc0eb5decf61abb7ceef85eeef7a558b201c'
    '99fac7c669534906c88223ac19dce3dcb01e2daa40729354221ce6bcbb1d0c45',
)


def _rederive(vector):
    password, stored = vector
    _, _, iterations, salt, key = stored.split('.')
    return coolwsd_pbkdf2(
        password, salt, iterations=int(iterations), hash_length=len(key) // 2
    )


class TestCoolconfigCompatibility(unittest.TestCase):
    def test_coolconfig_defaults(self):
        self.assertEqual(
            _rederive(_COOLCONFIG_26_04_6_2_DEFAULTS),
            _COOLCONFIG_26_04_6_2_DEFAULTS[1],
        )

    def test_non_ascii_password_is_utf8_encoded(self):
        self.assertEqual(
            _rederive(_COOLCONFIG_26_04_6_2_NON_ASCII),
            _COOLCONFIG_26_04_6_2_NON_ASCII[1],
        )


class TestOutput(unittest.TestCase):
    _SALT = '00112233445566778899aabbccddeeff'

    def test_format_and_defaults(self):
        parts = coolwsd_pbkdf2('linuxfabrik', self._SALT).split('.')
        self.assertEqual(parts[:3], ['pbkdf2', 'sha512', '10000'])
        self.assertEqual(parts[3], self._SALT)
        self.assertEqual(len(parts[4]), 256)  # 128 bytes

    def test_deterministic(self):
        self.assertEqual(
            coolwsd_pbkdf2('linuxfabrik', self._SALT, iterations=10),
            coolwsd_pbkdf2('linuxfabrik', self._SALT, iterations=10),
        )

    def test_salt_changes_result(self):
        self.assertNotEqual(
            coolwsd_pbkdf2('linuxfabrik', self._SALT, iterations=10).split('.')[4],
            coolwsd_pbkdf2('linuxfabrik', 'ff' * 16, iterations=10).split('.')[4],
        )

    def test_uppercase_salt_is_normalized(self):
        self.assertEqual(
            coolwsd_pbkdf2('linuxfabrik', self._SALT.upper(), iterations=10),
            coolwsd_pbkdf2('linuxfabrik', self._SALT, iterations=10),
        )

    def test_hash_length(self):
        stored = coolwsd_pbkdf2(
            'linuxfabrik', self._SALT, iterations=10, hash_length=20
        )
        self.assertEqual(len(stored.split('.')[4]), 40)


class TestInvalidInput(unittest.TestCase):
    _SALT = '00112233445566778899aabbccddeeff'

    def test_password_not_a_string(self):
        with self.assertRaises(AnsibleFilterError):
            coolwsd_pbkdf2(None, self._SALT)

    def test_salt_not_hex(self):
        with self.assertRaises(AnsibleFilterError):
            coolwsd_pbkdf2('linuxfabrik', 'not-hex')

    def test_salt_odd_length(self):
        with self.assertRaises(AnsibleFilterError):
            coolwsd_pbkdf2('linuxfabrik', 'abc')

    def test_salt_empty(self):
        with self.assertRaises(AnsibleFilterError):
            coolwsd_pbkdf2('linuxfabrik', '')

    def test_salt_not_a_string(self):
        with self.assertRaises(AnsibleFilterError):
            coolwsd_pbkdf2('linuxfabrik', None)

    def test_iterations_zero(self):
        with self.assertRaises(AnsibleFilterError):
            coolwsd_pbkdf2('linuxfabrik', self._SALT, iterations=0)

    def test_iterations_bool(self):
        with self.assertRaises(AnsibleFilterError):
            coolwsd_pbkdf2('linuxfabrik', self._SALT, iterations=True)

    def test_hash_length_zero(self):
        with self.assertRaises(AnsibleFilterError):
            coolwsd_pbkdf2('linuxfabrik', self._SALT, hash_length=0)


if __name__ == '__main__':
    unittest.main()
