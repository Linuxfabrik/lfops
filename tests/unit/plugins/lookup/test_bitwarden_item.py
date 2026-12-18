#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the bitwarden_item lookup plugin.

The lookup runs on the controller. All Bitwarden I/O goes through the
Bitwarden client, which is replaced with a fake here, so no server or
cache is touched. The collection import is wired up by tests/conftest.py.

The lookup is instantiated through the plugin loader rather than by
calling `LookupModule()` directly, because `self.set_options()` only
resolves the documented options (and therefore the environment variable
behind `create`) for a plugin the loader has registered.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import contextlib
import multiprocessing
import os
import unittest
from typing import ClassVar

from ansible.errors import AnsibleError
from ansible.plugins.loader import lookup_loader
from ansible_collections.linuxfabrik.lfops.plugins.lookup import (
    bitwarden_item as lookup_mod,
)

CREATE_ENV_VAR = 'LFOPS_BITWARDEN_LOOKUP_ITEM_CREATE'
UNIX_SOCKET_ENV_VAR = 'LFOPS_BITWARDEN_UNIX_SOCKET'


def _load_lookup():
    """Return a loader-registered instance of the lookup plugin."""
    return lookup_loader.get('linuxfabrik.lfops.bitwarden_item')


class _FakeBitwarden:
    """Minimal stand-in for the Bitwarden client used by the lookup."""

    items_by_search: ClassVar[list] = []
    # same name and username, but in another collection or folder
    items_elsewhere: ClassVar[list] = []
    # what a forced sync brings into the cache, None for no change
    items_after_forced_sync = None
    item_by_id = None
    created_items: ClassVar[list] = []
    sync_calls: ClassVar[list] = []
    status_calls: ClassVar[list] = []
    # what sync() reports, True for a sync that actually ran
    sync_result = False
    vault_status = 'unlocked'

    mutex_held = False
    # the keyword arguments of the last instantiation
    init_kwargs: ClassVar[dict] = {}

    def __init__(self, *_args, **kwargs):
        type(self).init_kwargs = kwargs

    @contextlib.contextmanager
    def mutex(self, *_args, **kwargs):
        type(self).mutex_held = True
        try:
            yield self
        finally:
            type(self).mutex_held = False

    @property
    def status(self):
        return type(self).vault_status

    def get_status(self, run_id=None):
        type(self).status_calls.append({'run_id': run_id})
        return type(self).vault_status

    def get_not_unlocked_message(self, status):
        return f'vault reports status "{status}"'

    def sync(self, force=False, run_id=None, **kwargs):
        type(self).sync_calls.append({'force': force, 'run_id': run_id})
        if force and type(self).items_after_forced_sync is not None:
            type(self).items_by_search = type(self).items_after_forced_sync
        return force or type(self).sync_result

    def get_items(
        self,
        name,
        username=None,
        folder_id=None,
        collection_id=None,
        organization_id=None,
    ):
        return list(type(self).items_by_search)

    def get_items_elsewhere(self, name, username=None, organization_id=None):
        return list(type(self).items_elsewhere)

    def get_elsewhere_message(self, *_args):
        return 'the organization has it elsewhere'

    def is_collection_missing(self, organization_id, collection_id):
        return bool(organization_id) and not collection_id

    def get_collection_missing_message(self, _name):
        return 'not creating it without a collection'

    def get_item_by_id(self, _item_id):
        return type(self).item_by_id

    def generate(self, password_length=60, password_choice=''):
        return 'linuxfabrik'

    def get_template_item_login_uri(self, uris):
        return list(uris)

    def get_template_item_login(self, username, password, login_uris):
        return {'password': password, 'uris': login_uris, 'username': username}

    def get_template_item(
        self, name, login, notes, organization_id, collection_id, folder_id
    ):
        return {'login': login, 'name': name, 'notes': notes}

    def create_item(self, item):
        type(self).created_items.append(
            {**item, 'created_under_mutex': self.mutex_held}
        )
        return item

    @staticmethod
    def get_pretty_name(name, hostname=None, purpose=None):
        return name or hostname


class _BitwardenLookupTestCase(unittest.TestCase):
    def setUp(self):
        self._orig = lookup_mod.Bitwarden
        lookup_mod.Bitwarden = _FakeBitwarden
        _FakeBitwarden.items_by_search = []
        _FakeBitwarden.items_elsewhere = []
        _FakeBitwarden.items_after_forced_sync = None
        _FakeBitwarden.item_by_id = None
        _FakeBitwarden.created_items = []
        _FakeBitwarden.sync_calls = []
        _FakeBitwarden.status_calls = []
        _FakeBitwarden.sync_result = False
        _FakeBitwarden.mutex_held = False
        _FakeBitwarden.vault_status = 'unlocked'
        # a value leaking in from the caller's environment would flip the
        # default of the `create` option under the tests' feet
        self._orig_create_env = os.environ.pop(CREATE_ENV_VAR, None)
        self._orig_unix_socket_env = os.environ.pop(UNIX_SOCKET_ENV_VAR, None)
        _FakeBitwarden.init_kwargs = {}
        self.lookup = _load_lookup()

    def tearDown(self):
        lookup_mod.Bitwarden = self._orig
        os.environ.pop(CREATE_ENV_VAR, None)
        if self._orig_create_env is not None:
            os.environ[CREATE_ENV_VAR] = self._orig_create_env
        os.environ.pop(UNIX_SOCKET_ENV_VAR, None)
        if self._orig_unix_socket_env is not None:
            os.environ[UNIX_SOCKET_ENV_VAR] = self._orig_unix_socket_env


class TestUnixSocket(_BitwardenLookupTestCase):
    _TERMS: ClassVar[list] = [{'id': 'some-id'}]

    def setUp(self):
        super().setUp()
        _FakeBitwarden.item_by_id = {
            'name': 'host - db',
            'login': {'username': 'dba', 'password': 'linuxfabrik'},
        }

    def test_default_is_tcp(self):
        self.lookup.run(self._TERMS)
        self.assertIsNone(_FakeBitwarden.init_kwargs['unix_socket'])

    def test_empty_environment_variable_is_tcp(self):
        # must reach the client as it is, where empty means TCP, and not be
        # resolved to the current directory as an option of type `path` would be
        os.environ[UNIX_SOCKET_ENV_VAR] = ''
        self.lookup.run(self._TERMS)
        self.assertFalse(_FakeBitwarden.init_kwargs['unix_socket'])

    def test_environment_variable_selects_the_socket(self):
        os.environ[UNIX_SOCKET_ENV_VAR] = '/run/user/1000/bw.sock'
        self.lookup.run(self._TERMS)
        self.assertEqual(
            _FakeBitwarden.init_kwargs['unix_socket'], '/run/user/1000/bw.sock'
        )


class TestRun(_BitwardenLookupTestCase):
    def test_existing_single_item_lifts_credentials(self):
        _FakeBitwarden.items_by_search = [
            {
                'name': 'host - db',
                'login': {'username': 'dba', 'password': 'linuxfabrik'},
            },
        ]
        result = self.lookup.run([{'name': 'host - db', 'username': 'dba'}])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['username'], 'dba')
        self.assertEqual(result[0]['password'], 'linuxfabrik')

    def test_vault_not_unlocked_aborts(self):
        for status in ('unauthenticated', 'locked'):
            with self.subTest(status=status):
                _FakeBitwarden.vault_status = status
                with self.assertRaises(AnsibleError) as ctx:
                    self.lookup.run([{'name': 'host - db', 'username': 'dba'}])
                self.assertIn(status, str(ctx.exception))
                self.assertEqual(_FakeBitwarden.created_items, [])

    def test_multiple_matches_raise(self):
        _FakeBitwarden.items_by_search = [
            {
                'name': 'host - db',
                'login': {'username': 'dba', 'password': 'linuxfabrik'},
            },
            {
                'name': 'host - db',
                'login': {'username': 'dba', 'password': 'linuxfabrik'},
            },
        ]
        with self.assertRaises(AnsibleError):
            self.lookup.run([{'name': 'host - db', 'username': 'dba'}])

    def test_missing_item_is_created_by_default(self):
        result = self.lookup.run([{'name': 'host - db', 'username': 'dba'}])
        self.assertEqual(len(_FakeBitwarden.created_items), 1)
        self.assertEqual(_FakeBitwarden.created_items[0]['name'], 'host - db')
        self.assertEqual(result[0]['username'], 'dba')
        self.assertEqual(result[0]['password'], 'linuxfabrik')

    def test_item_is_created_under_the_mutex_and_mutex_is_released(self):
        self.lookup.run([{'name': 'host - db', 'username': 'dba'}])
        self.assertTrue(_FakeBitwarden.created_items[0]['created_under_mutex'])
        self.assertFalse(_FakeBitwarden.mutex_held)

    def test_missing_item_raises_when_creation_disabled(self):
        os.environ[CREATE_ENV_VAR] = 'false'
        lookup = _load_lookup()
        with self.assertRaises(AnsibleError) as ctx:
            lookup.run([{'name': 'host - db', 'username': 'dba'}])
        self.assertIn('item creation is disabled', str(ctx.exception))
        self.assertEqual(_FakeBitwarden.created_items, [])

    def test_missing_item_raises_when_the_term_disables_creation(self):
        with self.assertRaises(AnsibleError) as ctx:
            self.lookup.run([{'name': 'host - db', 'create': False}])
        self.assertIn('"create": false in the lookup term', str(ctx.exception))
        self.assertEqual(_FakeBitwarden.created_items, [])

    def test_term_disables_creation_with_a_string(self):
        with self.assertRaises(AnsibleError):
            self.lookup.run([{'name': 'host - db', 'create': 'false'}])
        self.assertEqual(_FakeBitwarden.created_items, [])

    def test_term_cannot_override_a_run_wide_false(self):
        os.environ[CREATE_ENV_VAR] = 'false'
        lookup = _load_lookup()
        with self.assertRaises(AnsibleError) as ctx:
            lookup.run([{'name': 'host - db', 'create': True}])
        self.assertIn('LFOPS_BITWARDEN_LOOKUP_ITEM_CREATE', str(ctx.exception))
        self.assertEqual(_FakeBitwarden.created_items, [])

    def test_term_disabling_creation_applies_only_to_that_term(self):
        with self.assertRaises(AnsibleError):
            self.lookup.run(
                [
                    {'name': 'host - web'},
                    {'name': 'host - db', 'create': False},
                ]
            )
        self.assertEqual(len(_FakeBitwarden.created_items), 1)
        self.assertEqual(_FakeBitwarden.created_items[0]['name'], 'host - web')

    def test_invalid_create_value_raises(self):
        with self.assertRaises(AnsibleError) as ctx:
            self.lookup.run([{'name': 'host - db', 'create': 'maybe'}])
        self.assertIn('Invalid value for "create"', str(ctx.exception))
        self.assertEqual(_FakeBitwarden.created_items, [])

    def test_item_in_another_collection_is_not_duplicated(self):
        _FakeBitwarden.items_elsewhere = [{'id': 'abc'}]
        with self.assertRaises(AnsibleError) as ctx:
            self.lookup.run([{'name': 'host - db', 'username': 'dba'}])
        self.assertIn('elsewhere', str(ctx.exception))
        self.assertEqual(_FakeBitwarden.created_items, [])

    def test_allow_duplicate_creates_the_item(self):
        _FakeBitwarden.items_elsewhere = [{'id': 'abc'}]
        self.lookup.run([{'name': 'host - db', 'allow_duplicate': True}])
        self.assertEqual(len(_FakeBitwarden.created_items), 1)

    def test_allow_duplicate_does_not_override_disabled_creation(self):
        _FakeBitwarden.items_elsewhere = [{'id': 'abc'}]
        with self.assertRaises(AnsibleError):
            self.lookup.run(
                [{'name': 'host - db', 'allow_duplicate': True, 'create': False}]
            )
        self.assertEqual(_FakeBitwarden.created_items, [])

    def test_item_of_an_organization_is_not_created_without_collection(self):
        for allow_duplicate in (False, True):
            with self.subTest(allow_duplicate=allow_duplicate):
                with self.assertRaises(AnsibleError) as ctx:
                    self.lookup.run(
                        [
                            {
                                'name': 'host - db',
                                'organization_id': 'o1',
                                'allow_duplicate': allow_duplicate,
                            }
                        ]
                    )
                self.assertIn('without a collection', str(ctx.exception))
                self.assertEqual(_FakeBitwarden.created_items, [])

    def test_item_of_an_organization_is_created_in_its_collection(self):
        self.lookup.run(
            [{'name': 'host - db', 'organization_id': 'o1', 'collection_id': 'c1'}]
        )
        self.assertEqual(len(_FakeBitwarden.created_items), 1)

    def test_invalid_allow_duplicate_value_raises(self):
        with self.assertRaises(AnsibleError) as ctx:
            self.lookup.run([{'name': 'host - db', 'allow_duplicate': 'maybe'}])
        self.assertIn('Invalid value for "allow_duplicate"', str(ctx.exception))

    def test_unknown_term_key_raises(self):
        with self.assertRaises(AnsibleError) as ctx:
            self.lookup.run([{'name': 'host - db', 'purpse': 'db'}])
        self.assertIn('purpse', str(ctx.exception))
        self.assertIn('purpose', str(ctx.exception))
        self.assertEqual(_FakeBitwarden.created_items, [])

    def test_non_dict_term_raises(self):
        with self.assertRaises(AnsibleError) as ctx:
            self.lookup.run(['host - db'])
        self.assertIn('must be a dictionary', str(ctx.exception))

    def test_existing_item_is_returned_when_creation_disabled(self):
        os.environ[CREATE_ENV_VAR] = 'false'
        _FakeBitwarden.items_by_search = [
            {
                'name': 'host - db',
                'login': {'username': 'dba', 'password': 'linuxfabrik'},
            },
        ]
        lookup = _load_lookup()
        result = lookup.run([{'name': 'host - db', 'username': 'dba'}])
        self.assertEqual(result[0]['password'], 'linuxfabrik')

    def test_lookup_by_id_lifts_credentials(self):
        _FakeBitwarden.item_by_id = {
            'id': 'abc',
            'login': {'username': 'dba', 'password': 'linuxfabrik'},
        }
        result = self.lookup.run([{'id': 'abc'}])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['username'], 'dba')
        self.assertEqual(result[0]['password'], 'linuxfabrik')

    def test_omitted_username_is_lifted_as_none(self):
        # bw 2026.10.0 omits an unset username instead of returning null
        item = {'id': 'abc', 'name': 'host - db', 'login': {'password': 'linuxfabrik'}}
        for term in ({'name': 'host - db'}, {'id': 'abc'}):
            with self.subTest(term=term):
                _FakeBitwarden.items_by_search = [dict(item)]
                _FakeBitwarden.item_by_id = dict(item)
                result = self.lookup.run([term])
                self.assertIsNone(result[0]['username'])
                self.assertEqual(result[0]['password'], 'linuxfabrik')

    def test_missing_item_is_searched_again_after_a_sync_before_it_is_created(self):
        # the cache predates an item created elsewhere during this run
        _FakeBitwarden.items_after_forced_sync = [
            {
                'name': 'host - db',
                'login': {'username': 'dba', 'password': 'linuxfabrik'},
            },
        ]
        result = self.lookup.run([{'name': 'host - db', 'username': 'dba'}])
        self.assertEqual(_FakeBitwarden.created_items, [])
        self.assertEqual(result[0]['password'], 'linuxfabrik')
        self.assertEqual([c['force'] for c in _FakeBitwarden.sync_calls], [False, True])

    def test_no_second_sync_if_the_lookup_has_just_synced(self):
        _FakeBitwarden.sync_result = True
        self.lookup.run([{'name': 'host - db', 'username': 'dba'}])
        self.assertEqual(len(_FakeBitwarden.created_items), 1)
        self.assertEqual(len(_FakeBitwarden.sync_calls), 1)

    def test_status_check_gets_the_run_id(self):
        # the run ID lets the client ask `bw serve` once per run, see get_status()
        self.lookup.run([{'name': 'host - db', 'username': 'dba'}])
        self.assertEqual(
            _FakeBitwarden.status_calls, [{'run_id': lookup_mod.get_run_id()}]
        )

    def test_sync_gets_the_run_id(self):
        self.lookup.run([{'name': 'host - db', 'username': 'dba'}])
        self.assertEqual(
            _FakeBitwarden.sync_calls[0]['run_id'], lookup_mod.get_run_id()
        )


def _put_run_id(queue):
    queue.put(lookup_mod.get_run_id())


class TestGetRunId(unittest.TestCase):
    def test_forked_worker_gets_the_run_id_of_its_parent(self):
        # Ansible forks its workers without exec, like multiprocessing's fork context
        run_id = lookup_mod.get_run_id()
        self.assertIsNotNone(run_id)
        ctx = multiprocessing.get_context('fork')
        queue = ctx.Queue()
        worker = ctx.Process(target=_put_run_id, args=(queue,))
        worker.start()
        worker.join()
        self.assertEqual(queue.get(timeout=5), run_id)

    def test_no_proc_gives_no_run_id(self):
        def _missing(pid, name):
            raise FileNotFoundError(name)

        orig = lookup_mod._read_proc
        lookup_mod._read_proc = _missing
        try:
            self.assertIsNone(lookup_mod.get_run_id())
        finally:
            lookup_mod._read_proc = orig


if __name__ == '__main__':
    unittest.main()
