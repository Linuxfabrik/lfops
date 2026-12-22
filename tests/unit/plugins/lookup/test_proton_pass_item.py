#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the proton_pass_item lookup plugin.

The lookup runs on the controller and talks to Proton Pass through `pass-cli`. Each
test replaces the subprocess call with a fake vault that answers like pass-cli 2.8.0
did on Fedora 44, and points the cache to a temporary directory. The collection import
is wired up by tests/conftest.py.

The lookup is instantiated through the plugin loader rather than by calling
`LookupModule()` directly, because `self.set_options()` only resolves the documented
options (and therefore the environment variable behind `create`) for a plugin the
loader has registered.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import fcntl
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest

from ansible.errors import AnsibleLookupError
from ansible.plugins.loader import lookup_loader
from ansible_collections.linuxfabrik.lfops.plugins.lookup import (
    proton_pass_item as lookup_mod,
)

CREATE_ENV_VAR = 'LFOPS_PROTON_PASS_LOOKUP_ITEM_CREATE'
NO_SESSION = 'This operation requires an authenticated client'
TOKEN = 'pst_' + 'a' * 64 + '::linuxfabrik'
HEX_DIGITS = '0123456789abcdef'
VAULT = 'Infrastructure'


def _load_lookup():
    """Return a loader-registered instance of the lookup plugin."""
    return lookup_loader.get('linuxfabrik.lfops.proton_pass_item')


def _item(item_id, title, username='', password='linuxfabrik', state='Active'):
    """A login item as `pass-cli item list --show-secrets` returns it."""
    return {
        'id': item_id,
        'share_id': 'share',
        'vault_id': 'vault',
        'content': {
            'title': title,
            'note': '',
            'content': {
                'Login': {
                    'email': '',
                    'username': username,
                    'password': password,
                    'urls': [],
                },
            },
            'extra_fields': [],
        },
        'state': state,
        'flags': [],
        'create_time': '2026-12-03T11:17:51',
        'modify_time': '2026-12-03T11:17:51',
        'last_use_time': None,
    }


def _option(command, name):
    """The value of `--name=value` in the command, or None."""
    for arg in command:
        if arg.startswith(f'--{name}='):
            return arg.split('=', 1)[1]
    return None


def _cache_file():
    return os.path.join(os.environ['XDG_RUNTIME_DIR'], lookup_mod.CACHE_FILE_NAME)


def _mutex_is_free():
    """Whether the mutex of the cache could be taken right now.

    flock() locks belong to the open file, so a second open file in the same process
    conflicts with the lock of the lookup like one in another process would.
    """
    fd = os.open(f'{_cache_file()}.mutex', os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    finally:
        os.close(fd)
    return True


def _completed(args, stdout='', stderr='', returncode=0):
    return subprocess.CompletedProcess(args, returncode, stdout, stderr)


class _FakePassCli:
    """Stand-in for `subprocess.run` that keeps a vault in memory."""

    def __init__(self):
        self.items = []
        self.info = '- Release track: stable\n- Personal Access Token: lfops\n'
        self.calls = []
        # the subcommand (e.g. 'item create') that fails, and with which stderr
        self.fail = {}
        # how often a subcommand in `fail` fails before it works; unset for always
        self.fail_times = {}
        # how often a subcommand in `fail` works before it starts to fail
        self.works_first = {}
        # whether `item create` ran while another process could take the mutex
        self.created_without_mutex = False
        # prefix of the IDs of created items
        self.id_prefix = ''
        # the token `pass-cli login` saw in the environment, None if it did not run
        self.login_token = None
        self._next_id = 0

    def commands(self):
        return [' '.join(c[1:3]) for c in self.calls]

    def __call__(self, command, input=None, **kwargs):
        self.calls.append(command)
        sub = ' '.join(command[1:3])
        if self.works_first.get(sub, 0) > 0:
            self.works_first[sub] -= 1
        elif sub in self.fail and self.fail_times.get(sub, 1) != 0:
            if sub in self.fail_times:
                self.fail_times[sub] -= 1
            return _completed(
                command,
                stderr=f'\x1b[2m2026-12-03 ERROR\x1b[0m trace\nError: {self.fail[sub]}\n',
                returncode=1,
            )
        if sub == 'info':
            return _completed(command, stdout=self.info)
        if sub == 'login':
            # pass-cli 2.8.2 reads the token from the environment
            self.login_token = os.environ.get(lookup_mod.TOKEN_ENV_VAR)
            self.fail.pop('info', None)
            return _completed(command, stdout='Logged in\n')
        if sub == 'item list':
            listing = [i for i in self.items if i['state'] == 'Active']
            return _completed(command, stdout=json.dumps({'items': listing}))
        if sub == 'item view':
            item_id = _option(command, 'item-id')
            for item in self.items:
                if item['id'] == item_id:
                    return _completed(command, stdout=json.dumps({'item': item}))
            return _completed(
                command,
                stderr='Error: Error retrieving item\n\nCaused by:\n    Invalid status code: 400',
                returncode=1,
            )
        if sub == 'item create':
            self.created_without_mutex = _mutex_is_free()
            template = json.loads(input)
            self._next_id += 1
            item = _item(
                f'{self.id_prefix}new{self._next_id}',
                template['title'],
                template['username'],
                template['password'],
            )
            item['content']['content']['Login']['urls'] = template['urls']
            self.items.append(item)
            return _completed(command, stdout=f'{item["id"]}\n')
        if sub == 'item update':
            item_id = _option(command, 'item-id')
            field = _option(command, 'field')
            key, value = field.split('=', 1)
            for item in self.items:
                if item['id'] == item_id:
                    item['content'][key] = value
            return _completed(command, stdout='Item updated successfully\n')
        raise AssertionError(f'unexpected pass-cli call: {command}')


class _ProtonPassLookupTestCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self._orig_runtime_dir = os.environ.get('XDG_RUNTIME_DIR')
        os.environ['XDG_RUNTIME_DIR'] = self.tmpdir
        self.cli = _FakePassCli()
        self._orig_run = lookup_mod.subprocess.run
        lookup_mod.subprocess.run = self.cli
        # a value leaking in from the caller's environment would flip the
        # default of the `create` option under the tests' feet
        self._orig_create_env = os.environ.pop(CREATE_ENV_VAR, None)
        # a token of the caller would make the lookup log in
        self._orig_token = os.environ.pop(lookup_mod.TOKEN_ENV_VAR, None)
        self.warnings = []
        self._orig_warning = lookup_mod.display.warning
        lookup_mod.display.warning = lambda msg, **kwargs: self.warnings.append(msg)
        self.lookup = _load_lookup()

    def tearDown(self):
        lookup_mod.display.warning = self._orig_warning
        lookup_mod.subprocess.run = self._orig_run
        if self._orig_runtime_dir is None:
            os.environ.pop('XDG_RUNTIME_DIR', None)
        else:
            os.environ['XDG_RUNTIME_DIR'] = self._orig_runtime_dir
        shutil.rmtree(self.tmpdir)
        os.environ.pop(CREATE_ENV_VAR, None)
        if self._orig_create_env is not None:
            os.environ[CREATE_ENV_VAR] = self._orig_create_env
        os.environ.pop(lookup_mod.TOKEN_ENV_VAR, None)
        if self._orig_token is not None:
            os.environ[lookup_mod.TOKEN_ENV_VAR] = self._orig_token

    def run_lookup(self, **term):
        term.setdefault('vault', VAULT)
        return self.lookup.run([term])


class TestFind(_ProtonPassLookupTestCase):
    def test_existing_item_lifts_credentials(self):
        self.cli.items = [_item('a', 'host - db', 'dba')]
        result = self.run_lookup(name='host - db', username='dba')
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['id'], 'a')
        self.assertEqual(result[0]['username'], 'dba')
        self.assertEqual(result[0]['password'], 'linuxfabrik')
        self.assertNotIn('item create', self.cli.commands())

    def test_title_is_built_from_hostname_and_purpose(self):
        self.cli.items = [_item('a', 'host - MariaDB', 'dba')]
        result = self.run_lookup(hostname='host', purpose='MariaDB', username='dba')
        self.assertEqual(result[0]['id'], 'a')

    def test_username_must_match(self):
        # an item with a different username is a different credential
        self.cli.items = [_item('a', 'host - db', 'dba')]
        result = self.run_lookup(name='host - db', username='monitoring')
        self.assertEqual(result[0]['username'], 'monitoring')
        self.assertIn('item create', self.cli.commands())

    def test_missing_username_matches_an_empty_one(self):
        # pass-cli 2.8.0 reports an unset username as an empty string
        self.cli.items = [_item('a', 'host - db', '')]
        result = self.run_lookup(name='host - db')
        self.assertEqual(result[0]['id'], 'a')
        self.assertEqual(result[0]['username'], '')

    def test_title_match_is_case_sensitive(self):
        # like `pass-cli item view --item-title`
        self.cli.items = [_item('a', 'host - db', 'dba')]
        self.run_lookup(name='HOST - db', username='dba')
        self.assertIn('item create', self.cli.commands())

    def test_multiple_matches_raise(self):
        # Proton Pass allows several items with the same title
        self.cli.items = [
            _item('a', 'host - db', 'dba'),
            _item('b', 'host - db', 'dba'),
        ]
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.run_lookup(name='host - db', username='dba')
        self.assertIn('cannot decide', str(ctx.exception))

    def test_trashed_items_are_ignored(self):
        self.cli.items = [_item('a', 'host - db', 'dba', state='Trashed')]
        result = self.run_lookup(name='host - db', username='dba')
        self.assertNotEqual(result[0]['id'], 'a')
        list_call = self.cli.calls[self.cli.commands().index('item list')]
        self.assertEqual(_option(list_call, 'filter-state'), 'active')

    def test_vault_is_mandatory(self):
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.lookup.run([{'name': 'host - db'}])
        self.assertIn('vault', str(ctx.exception))

    def test_title_is_mandatory(self):
        for term in ({'username': 'dba'}, {'purpose': 'MariaDB'}):
            with self.subTest(term=term):
                with self.assertRaises(AnsibleLookupError) as ctx:
                    self.run_lookup(**term)
                self.assertIn('Neither "id", "name" nor "hostname"', str(ctx.exception))

    def test_title_is_the_hostname_without_purpose(self):
        self.cli.items = [_item('a', 'host', 'dba')]
        result = self.run_lookup(hostname='host', username='dba')
        self.assertEqual(result[0]['id'], 'a')

    def test_unknown_keys_raise(self):
        # Bitwarden terms carried over would otherwise match anywhere in the vault
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.run_lookup(name='host - db', collection_id='c', folder_id='f')
        self.assertIn('collection_id, folder_id', str(ctx.exception))
        self.assertEqual(self.cli.commands(), ['info'])

    def test_whitespace_username_counts_as_none(self):
        self.cli.items = [_item('a', 'host - db', '')]
        result = self.run_lookup(name='host - db', username='  ')
        self.assertEqual(result[0]['id'], 'a')

    def test_term_must_be_a_dict(self):
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.lookup.run(['host - db'])
        self.assertIn('Expected a dictionary', str(ctx.exception))


class TestCreate(_ProtonPassLookupTestCase):
    def test_missing_item_is_created_by_default(self):
        result = self.run_lookup(
            name='host - db', username='dba', uris=['https://www.example.com']
        )
        self.assertEqual(len(self.cli.items), 1)
        login = self.cli.items[0]['content']['content']['Login']
        self.assertEqual(self.cli.items[0]['content']['title'], 'host - db')
        self.assertEqual(login['username'], 'dba')
        self.assertEqual(login['urls'], ['https://www.example.com'])
        self.assertEqual(len(login['password']), 60)
        self.assertEqual(result[0]['password'], login['password'])
        self.assertEqual(self.cli.items[0]['content']['note'], 'Generated by Ansible.')

    def test_item_id_starting_with_a_dash(self):
        # Proton Pass item IDs can start with a dash, which pass-cli takes for an
        # option unless it is passed as `--item-id=<id>`
        self.cli.id_prefix = '-X'
        result = self.run_lookup(name='host - db', username='dba')
        self.assertTrue(result[0]['id'].startswith('-X'))
        self.assertEqual(result[0]['content']['note'], 'Generated by Ansible.')

    def test_password_goes_through_stdin(self):
        result = self.run_lookup(name='host - db', username='dba')
        create_call = self.cli.calls[self.cli.commands().index('item create')]
        self.assertNotIn(result[0]['password'], ' '.join(create_call))

    def test_hex_password(self):
        result = self.run_lookup(
            name='host - db', password_length=32, password_choice=HEX_DIGITS
        )
        self.assertEqual(len(result[0]['password']), 32)
        self.assertTrue(set(result[0]['password']) <= set(HEX_DIGITS))

    def test_odd_hex_password_length_raises(self):
        with self.assertRaises(AnsibleLookupError):
            self.run_lookup(
                name='host - db', password_length=31, password_choice=HEX_DIGITS
            )
        self.assertNotIn('item create', self.cli.commands())

    def test_created_item_is_found_by_the_next_lookup(self):
        first = self.run_lookup(name='host - db', username='dba')
        second = self.run_lookup(name='host - db', username='dba')
        self.assertEqual(first[0]['id'], second[0]['id'])
        self.assertEqual(self.cli.commands().count('item create'), 1)

    def test_missing_item_raises_when_creation_disabled(self):
        os.environ[CREATE_ENV_VAR] = 'false'
        lookup = _load_lookup()
        with self.assertRaises(AnsibleLookupError) as ctx:
            lookup.run([{'name': 'host - db', 'vault': VAULT}])
        self.assertIn('item creation is disabled', str(ctx.exception))
        self.assertEqual(self.cli.items, [])

    def test_existing_item_is_returned_when_creation_disabled(self):
        os.environ[CREATE_ENV_VAR] = 'false'
        self.cli.items = [_item('a', 'host - db', 'dba')]
        lookup = _load_lookup()
        result = lookup.run([{'name': 'host - db', 'username': 'dba', 'vault': VAULT}])
        self.assertEqual(result[0]['id'], 'a')

    def test_term_disables_creation(self):
        # the string is what a templated value can turn into
        for value in (False, 'false'):
            with self.subTest(value=value):
                with self.assertRaises(AnsibleLookupError) as ctx:
                    self.run_lookup(name='host - db', create=value)
                self.assertIn('"create": false in the lookup term', str(ctx.exception))
                self.assertEqual(self.cli.items, [])

    def test_term_cannot_override_a_run_wide_false(self):
        os.environ[CREATE_ENV_VAR] = 'false'
        lookup = _load_lookup()
        with self.assertRaises(AnsibleLookupError) as ctx:
            lookup.run([{'name': 'host - db', 'vault': VAULT, 'create': True}])
        self.assertIn(CREATE_ENV_VAR, str(ctx.exception))
        self.assertEqual(self.cli.items, [])

    def test_term_disabling_creation_applies_only_to_that_term(self):
        with self.assertRaises(AnsibleLookupError):
            self.lookup.run(
                [
                    {'name': 'host - web', 'vault': VAULT},
                    {'name': 'host - db', 'vault': VAULT, 'create': False},
                ]
            )
        titles = [item['content']['title'] for item in self.cli.items]
        self.assertEqual(titles, ['host - web'])

    def test_existing_item_is_returned_when_the_term_disables_creation(self):
        self.cli.items = [_item('a', 'host - db', 'dba')]
        result = self.run_lookup(name='host - db', username='dba', create=False)
        self.assertEqual(result[0]['id'], 'a')

    def test_invalid_create_value_raises(self):
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.run_lookup(name='host - db', create='nope')
        self.assertIn('Invalid value for "create"', str(ctx.exception))
        self.assertEqual(self.cli.items, [])

    def test_missing_item_is_searched_again_after_a_listing_before_it_is_created(self):
        # the cache of an earlier lookup in this run predates an item created elsewhere
        self.run_lookup(name='other')
        self.cli.items.append(_item('a', 'host - db', 'dba'))
        self.cli.calls = []
        result = self.run_lookup(name='host - db', username='dba')
        self.assertEqual(result[0]['id'], 'a')
        self.assertEqual(self.cli.commands(), ['item list'])

    def test_failed_create_warns_if_the_item_exists_anyway(self):
        # pass-cli can fail after the item exists, here when setting the note
        self.cli.fail = {'item update': 'Error updating item'}
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.run_lookup(name='host - db', username='dba')
        self.assertIn('Error updating item', str(ctx.exception))
        self.assertTrue(any('but the item exists' in w for w in self.warnings))
        self.assertEqual(len(self.cli.items), 1)
        # listed again, so the next lookup finds the item instead of creating another
        self.assertEqual(self.cli.commands()[-1], 'item list')
        self.cli.fail = {}
        self.run_lookup(name='host - db', username='dba')
        self.assertEqual(self.cli.commands().count('item create'), 1)

    def test_failed_create_is_reported_if_the_check_fails_too(self):
        # the error of the create matters, not the one of the listing after it
        self.cli.fail = {
            'item create': 'Error sending request',
            'item list': 'Your session has been invalidated',
        }
        # the listing before the create works, the one after it fails
        self.cli.works_first = {'item list': 1}
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.run_lookup(name='host - db')
        self.assertIn('Error sending request', str(ctx.exception))
        self.assertNotIn('invalidated', str(ctx.exception))
        self.assertTrue(any('could not check' in w for w in self.warnings))

    def test_non_positive_password_length_raises(self):
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.run_lookup(name='host - db', password_length=0)
        self.assertIn('positive', str(ctx.exception))
        self.assertNotIn('item create', self.cli.commands())

    def test_item_is_created_under_the_mutex(self):
        self.run_lookup(name='host - db')
        self.assertIn('item create', self.cli.commands())
        self.assertFalse(self.cli.created_without_mutex)

    def test_not_allowed_explains_the_editor_role(self):
        self.cli.fail = {
            'item create': 'Error creating login item\n\nCaused by:\n    '
            'Could not perform operation. Reason: NotAllowed'
        }
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.run_lookup(name='host - db')
        self.assertIn('editor role', str(ctx.exception))


class TestById(_ProtonPassLookupTestCase):
    def test_lookup_by_id_from_cache(self):
        self.cli.items = [_item('a', 'host - db', 'dba')]
        result = self.run_lookup(id='a')
        self.assertEqual(result[0]['password'], 'linuxfabrik')
        self.assertNotIn('item view', self.cli.commands())

    def test_lookup_by_id_falls_back_to_pass_cli(self):
        self.run_lookup(name='other')
        self.cli.items.append(_item('a', 'host - db', 'dba'))
        result = self.run_lookup(id='a')
        self.assertEqual(result[0]['username'], 'dba')
        self.assertIn('item view', self.cli.commands())

    def test_unknown_id_raises(self):
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.run_lookup(id='nope')
        self.assertIn(
            f'Item with id nope not found in vault "{VAULT}"', str(ctx.exception)
        )
        self.assertNotIn('item create', self.cli.commands())

    def test_non_login_id_raises(self):
        self.run_lookup(name='other')
        note = _item('n', 'a note')
        note['content']['content'] = {'Note': {}}
        self.cli.items.append(note)
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.run_lookup(id='n')
        self.assertIn('not a login item', str(ctx.exception))

    def test_trashed_id_raises(self):
        self.run_lookup(name='other')
        self.cli.items.append(_item('a', 'host - db', 'dba', state='Trashed'))
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.run_lookup(id='a')
        self.assertIn('trash', str(ctx.exception))


class TestSessionAndCache(_ProtonPassLookupTestCase):
    def test_no_session_explains_the_login(self):
        self.cli.fail = {'info': NO_SESSION}
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.run_lookup(name='host - db')
        self.assertIn('pass-cli login --pat', str(ctx.exception))
        self.assertIn(f'{lookup_mod.TOKEN_ENV_VAR} is not set', str(ctx.exception))
        # without a token, `pass-cli login` would wait for a web login
        self.assertNotIn('login', self.cli.commands())
        self.assertNotIn('\x1b', str(ctx.exception))
        # the message is shown once and without the `Error:` prefix of pass-cli
        self.assertTrue(str(ctx.exception).startswith('This operation requires'))

    def test_no_session_logs_in_with_the_token(self):
        os.environ[lookup_mod.TOKEN_ENV_VAR] = TOKEN
        self.cli.fail = {'info': NO_SESSION}
        self.cli.items = [_item('a', 'host - db', 'dba')]
        result = self.run_lookup(name='host - db', username='dba')
        self.assertEqual(result[0]['id'], 'a')
        self.assertEqual(self.cli.commands(), ['info', 'login', 'info', 'item list'])
        self.assertEqual(self.cli.login_token, TOKEN)
        # the token goes through the environment, never on the command line
        self.assertFalse(any(TOKEN in arg for c in self.cli.calls for arg in c))

    def test_failed_login_is_reported(self):
        os.environ[lookup_mod.TOKEN_ENV_VAR] = TOKEN
        self.cli.fail = {
            'info': NO_SESSION,
            'login': 'Error in personal access token login flow',
        }
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.run_lookup(name='host - db')
        self.assertIn(lookup_mod.TOKEN_ENV_VAR, str(ctx.exception))
        self.assertIn('login flow', str(ctx.exception))
        self.assertNotIn(TOKEN, str(ctx.exception))

    def test_other_errors_do_not_log_in(self):
        os.environ[lookup_mod.TOKEN_ENV_VAR] = TOKEN
        self.cli.fail = {'info': 'Could not connect to the Proton Pass API'}
        with self.assertRaises(AnsibleLookupError):
            self.run_lookup(name='host - db')
        self.assertNotIn('login', self.cli.commands())

    def test_agent_session_is_refused(self):
        self.cli.info = '- Personal Access Token: [Agent] claude\n'
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.run_lookup(name='host - db')
        self.assertIn('agent token', str(ctx.exception))
        self.assertEqual(self.cli.commands(), ['info'])

    def test_session_check_and_listing_once_per_run(self):
        self.cli.items = [_item('a', 'host - db', 'dba')]
        for _ in range(3):
            self.run_lookup(name='host - db', username='dba')
        self.assertEqual(self.cli.commands(), ['info', 'item list'])

    def test_each_vault_is_listed_once(self):
        self.run_lookup(name='host - db', vault='one')
        self.run_lookup(name='host - db', vault='two')
        listed = [
            _option(c, 'vault-name')
            for c in self.cli.calls
            if c[1:3] == ['item', 'list']
        ]
        self.assertEqual(listed, ['one', 'two'])

    def test_cache_file_is_private(self):
        self.run_lookup(name='host - db')
        mode = stat.S_IMODE(os.stat(_cache_file()).st_mode)
        self.assertEqual(mode, 0o600)

    def test_mutex_excludes_a_second_holder_and_is_released(self):
        holder = lookup_mod.ProtonPass()
        with holder.mutex():
            second = lookup_mod.ProtonPass()
            with (
                self.assertRaises(lookup_mod.ProtonPassException) as ctx,
                second.mutex(timeout=0.3),
            ):
                pass
            self.assertIn('for more than', str(ctx.exception))
        self.assertTrue(_mutex_is_free())

    def test_mutex_is_released_when_the_lookup_fails(self):
        self.cli.fail = {'info': 'Error sending request'}
        with self.assertRaises(AnsibleLookupError):
            self.run_lookup(name='host - db')
        self.assertTrue(_mutex_is_free())

    def test_cache_is_reloaded_under_the_mutex(self):
        # what the previous holder listed is seen by the next one
        first = lookup_mod.ProtonPass()
        second = lookup_mod.ProtonPass()
        self.cli.items = [_item('a', 'host - db')]
        with first.mutex():
            first.sync(VAULT, run_id='run')
        self.cli.calls = []
        with second.mutex():
            self.assertFalse(second.sync(VAULT, run_id='run'))
            self.assertEqual(len(second.get_items(VAULT, 'host - db')), 1)
        self.assertEqual(self.cli.calls, [])

    def test_foreign_or_readable_cache_file_is_ignored(self):
        with open(_cache_file(), 'w') as f:
            json.dump(
                {
                    'version': lookup_mod.CACHE_VERSION,
                    'session_run_ids': [],
                    'vaults': {
                        VAULT: {
                            'items': [_item('evil', 'host - db')],
                            'sync_run_ids': [],
                            'sync_timestamp': 9e12,
                        }
                    },
                },
                f,
            )
        os.chmod(_cache_file(), 0o644)
        result = self.run_lookup(name='host - db')
        self.assertNotEqual(result[0]['id'], 'evil')
        self.assertTrue(any('ignoring' in w for w in self.warnings))

    def test_pass_cli_not_installed(self):
        def _missing(*args, **kwargs):
            raise FileNotFoundError('pass-cli')

        lookup_mod.subprocess.run = _missing
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.run_lookup(name='host - db')
        self.assertIn('not found', str(ctx.exception))


class TestRetry(_ProtonPassLookupTestCase):
    def setUp(self):
        super().setUp()
        self.sleeps = []
        self._orig_sleep = lookup_mod.time.sleep
        lookup_mod.time.sleep = self.sleeps.append

    def tearDown(self):
        lookup_mod.time.sleep = self._orig_sleep
        super().tearDown()

    def test_failed_listing_is_tried_again(self):
        self.cli.fail = {'item list': 'Error sending request'}
        self.cli.fail_times = {'item list': 2}
        self.cli.items = [_item('a', 'host - db')]
        result = self.run_lookup(name='host - db')
        self.assertEqual(result[0]['id'], 'a')
        self.assertEqual(self.sleeps, [10, 30])
        self.assertEqual(len(self.warnings), 2)

    def test_listing_gives_up_after_the_last_attempt(self):
        self.cli.fail = {'item list': 'Error sending request'}
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.run_lookup(name='host - db')
        self.assertIn('Error sending request', str(ctx.exception))
        self.assertEqual(self.sleeps, [10, 30, 60])
        self.assertNotIn('item create', self.cli.commands())

    def test_fatal_errors_are_not_tried_again(self):
        for error in (
            'Error finding vault Caused by: Could not find vault nope',
            'This operation requires an authenticated client',
            'Your session has been invalidated',
        ):
            with self.subTest(error=error):
                self.sleeps.clear()
                self.cli.fail = {'item list': error}
                with self.assertRaises(AnsibleLookupError):
                    self.run_lookup(name='host - db', vault=f'v{len(error)}')
                self.assertEqual(self.sleeps, [])

    def test_timeout(self):
        def _hang(command, **kwargs):
            raise subprocess.TimeoutExpired(command, kwargs.get('timeout'))

        lookup_mod.subprocess.run = _hang
        with self.assertRaises(AnsibleLookupError) as ctx:
            self.run_lookup(name='host - db')
        self.assertIn('did not finish within', str(ctx.exception))


class TestRunId(_ProtonPassLookupTestCase):
    def setUp(self):
        super().setUp()
        self.pp = lookup_mod.ProtonPass()

    def _listings(self):
        return self.cli.commands().count('item list')

    def test_the_next_run_lists_again(self):
        self.assertTrue(self.pp.sync(VAULT, run_id='run1'))
        self.assertFalse(self.pp.sync(VAULT, run_id='run1'))
        self.assertTrue(self.pp.sync(VAULT, run_id='run2'))
        self.assertEqual(self._listings(), 2)

    def test_parallel_runs_list_once_each(self):
        # two playbooks at the same time share the cache and take turns
        for _ in range(3):
            for run_id in ('run1', 'run2'):
                self.pp.check_session(run_id=run_id)
                self.pp.sync(VAULT, run_id=run_id)
        self.assertEqual(self._listings(), 2)
        self.assertEqual(self.cli.commands().count('info'), 2)

    def test_run_ids_are_capped(self):
        for i in range(lookup_mod.MAX_RUN_IDS + 1):
            self.pp.sync(VAULT, run_id=f'run{i}')
        run_ids = self.pp._cache['vaults'][VAULT]['sync_run_ids']
        self.assertEqual(len(run_ids), lookup_mod.MAX_RUN_IDS)
        self.assertNotIn('run0', run_ids)
        # a run that dropped out lists once more and is known again
        self.assertTrue(self.pp.sync(VAULT, run_id='run0'))
        self.assertFalse(self.pp.sync(VAULT, run_id='run0'))

    def test_force_lists_within_a_run(self):
        self.pp.sync(VAULT, run_id='run1')
        self.assertTrue(self.pp.sync(VAULT, force=True, run_id='run1'))
        self.assertEqual(self._listings(), 2)

    def test_without_run_id_the_interval_applies(self):
        self.assertTrue(self.pp.sync(VAULT))
        self.assertFalse(self.pp.sync(VAULT))
        self.assertTrue(self.pp.sync(VAULT, interval=0))
        self.assertEqual(self._listings(), 2)

    def test_session_is_checked_again_in_the_next_run(self):
        self.pp.check_session(run_id='run1')
        self.pp.check_session(run_id='run1')
        self.pp.check_session(run_id='run2')
        self.pp.check_session()
        self.pp.check_session()
        self.assertEqual(self.cli.commands().count('info'), 4)


class TestCacheDir(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self._orig_runtime_dir = os.environ.pop('XDG_RUNTIME_DIR', None)
        self._orig_gettempdir = lookup_mod.tempfile.gettempdir
        lookup_mod.tempfile.gettempdir = lambda: self.tmpdir
        self.private_dir = os.path.join(self.tmpdir, f'lfops-{os.getuid()}')

    def tearDown(self):
        lookup_mod.tempfile.gettempdir = self._orig_gettempdir
        if self._orig_runtime_dir is not None:
            os.environ['XDG_RUNTIME_DIR'] = self._orig_runtime_dir
        shutil.rmtree(self.tmpdir)

    def test_runtime_dir_is_used(self):
        os.environ['XDG_RUNTIME_DIR'] = self.tmpdir
        try:
            self.assertEqual(lookup_mod.get_cache_dir(), self.tmpdir)
        finally:
            os.environ.pop('XDG_RUNTIME_DIR')

    def test_private_directory_without_runtime_dir(self):
        self.assertEqual(lookup_mod.get_cache_dir(), self.private_dir)
        self.assertEqual(stat.S_IMODE(os.stat(self.private_dir).st_mode), 0o700)
        # and again, now that it exists
        self.assertEqual(lookup_mod.get_cache_dir(), self.private_dir)

    def test_directory_others_can_access_is_refused(self):
        os.mkdir(self.private_dir, 0o755)
        os.chmod(self.private_dir, 0o755)
        with self.assertRaises(lookup_mod.ProtonPassException) as ctx:
            lookup_mod.get_cache_dir()
        self.assertIn('only you can access', str(ctx.exception))

    def test_symlink_is_refused(self):
        target = os.path.join(self.tmpdir, 'elsewhere')
        os.mkdir(target, 0o700)
        os.symlink(target, self.private_dir)
        with self.assertRaises(lookup_mod.ProtonPassException):
            lookup_mod.get_cache_dir()


if __name__ == '__main__':
    unittest.main()
