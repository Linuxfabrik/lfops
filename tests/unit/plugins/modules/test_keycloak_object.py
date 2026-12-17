#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the keycloak_object module.

main() is driven through the shared ansible module harness. `fetch_url()` is
replaced by a small in-memory Keycloak that shows the behaviour the module has
to cope with: lists come back in another order after each write, and
defaultClientScopes of an existing client is accepted but not stored.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import io
import json
import unittest
import unittest.mock
from urllib.parse import parse_qs, unquote, urlsplit

import ansible_harness
from ansible.module_utils import basic
from ansible_collections.linuxfabrik.lfops.plugins.modules import (
    keycloak_object as mod,
)

_AUTH = {
    'auth_client_id': 'lfops',
    'auth_client_secret': 'api-secret',
    'base_url': 'http://127.0.0.1:8080',
}


class _FakeKeycloak:
    """Stand-in for fetch_url()."""

    def __init__(self):
        self.realms = {}
        # the realms that exist when the token is issued
        self.accessible = []
        self.writes = []
        self.logins = []

    def add_realm(self, name, **settings):
        self.realms[name] = {
            'clients': {},
            'representation': dict({'id': 'uuid-' + name, 'realm': name}, **settings),
            'roles': {},
            'scope_mappings': [],
            'service_account_roles': [],
        }

    def __call__(self, module, url, data=None, headers=None, method=None, **kwargs):
        assert kwargs['use_proxy'] is False
        parts = urlsplit(url)
        if parts.path.endswith('/token'):
            form = {key: value[0] for key, value in parse_qs(data).items()}
            self.logins.append(form)
            if form.get('client_secret', form.get('password')) != 'api-secret':
                return self.answer(401, {'error': 'invalid_client'})
            self.accessible = list(self.realms)
            return self.answer(200, {'access_token': 'the-token'})
        assert headers['Authorization'] == 'Bearer the-token'
        body = json.loads(data) if data else None
        if method != 'GET':
            self.writes.append((method, parts.path, body))
        path = [unquote(i) for i in parts.path.split('/')[3:]]
        return self.route(method, path, parse_qs(parts.query), body)

    @staticmethod
    def answer(status, payload=None):
        raw = b'' if payload is None else json.dumps(payload).encode('utf-8')
        if status >= 400:
            # like fetch_url(), which returns the response already read
            return io.BytesIO(), {'status': status, 'body': raw, 'msg': 'HTTP Error'}
        return io.BytesIO(raw), {'status': status}

    def route(self, method, path, query, body):
        if not path:
            self.add_realm(body['realm'], **body)
            return self.answer(201)
        if path[0] not in self.realms:
            return self.answer(404, {'error': 'Realm not found.'})
        realm = self.realms[path[0]]
        if len(path) == 1:
            if method == 'GET' and path[0] not in self.accessible:
                return self.answer(200, {'realm': path[0]})
            if method == 'GET':
                return self.answer(200, realm['representation'])
            if method == 'DELETE':
                del self.realms[path[0]]
            else:
                old = realm['representation'].get('smtpServer', {})
                realm['representation'].update(body)
                new = realm['representation'].get('smtpServer', {})
                if old.get('host') != new.get('host'):
                    new.pop('password', None)
            return self.answer(204)
        if path[1] == 'client-scopes':
            return self.answer(200, [{'id': 'scope-1', 'name': 'kc-admin-api'}])
        if path[1] == 'users' or 'scope-mappings' in path:
            store = realm[
                'service_account_roles' if path[1] == 'users' else 'scope_mappings'
            ]
            if method == 'POST':
                store += body
                return self.answer(204)
            return self.answer(200, store)
        if 'default-client-scopes' in path:
            assert path[4] == 'scope-1'
            realm['clients'][path[2]]['defaultClientScopes'] = ['kc-admin-api']
            return self.answer(204)
        store = realm[path[1]]
        if len(path) == 2:
            if method == 'GET':
                return self.answer(
                    200,
                    [i for i in store.values() if i['clientId'] in query['clientId']],
                )
            key = body.get('clientId', body.get('name'))
            store[key] = dict({'id': key}, **body)
            return self.answer(201)
        if len(path) == 4:
            return self.answer(200, {'id': 'user-1'})
        if path[2] not in store:
            return self.answer(404, {'error': 'not found'})
        if method == 'GET':
            return self.answer(200, store[path[2]])
        if method == 'DELETE':
            del store[path[2]]
            return self.answer(204)
        item = store[path[2]]
        body.pop('defaultClientScopes', None)
        item.update(body)
        for key, value in item.items():
            if isinstance(value, list):
                item[key] = value[1:] + value[:1]
        return self.answer(204)


class _ModuleTestCase(unittest.TestCase):
    def setUp(self):
        self.keycloak = _FakeKeycloak()
        self.log_lines = []
        log_lines = self.log_lines

        def _log(module, msg, log_args=None):
            log_lines.append(msg)

        patchers = [
            unittest.mock.patch.object(mod, 'fetch_url', self.keycloak),
            unittest.mock.patch.object(basic.AnsibleModule, 'log', _log),
            ansible_harness.patch_module(),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def _run(self, **args):
        ansible_harness.set_module_args(dict(_AUTH, **args))
        with self.assertRaises(ansible_harness.AnsibleExitJson) as ctx:
            mod.main()
        return ctx.exception.args[0]

    def _fail(self, **args):
        ansible_harness.set_module_args(dict(_AUTH, **args))
        with self.assertRaises(ansible_harness.AnsibleFailJson) as ctx:
            mod.main()
        return ctx.exception.args[0]['msg']


class TestCompare(unittest.TestCase):
    def test_included(self):
        for desired, current in (
            ({'a': 1}, {'a': 1, 'b': 2}),
            ({'a': ['x', 'y']}, {'a': ['y', 'x']}),
            ({'a': [{'n': 1}]}, {'a': [{'n': 1, 'id': 'generated'}]}),
            ({'attributes': {'flag': True}}, {'attributes': {'flag': 'true'}}),
            ({'attributes': {'ttl': 300}}, {'attributes': {'ttl': '300'}}),
            ({'a': ''}, {}),
            ({'a': []}, {}),
            ({'a': {}}, {}),
        ):
            with self.subTest(desired=desired):
                self.assertTrue(mod.is_included(desired, current))

    def test_not_included(self):
        for desired, current in (
            ({'a': 1}, {'a': 2}),
            ({'a': False}, {}),
            ({'a': ['x']}, {'a': ['x', 'y']}),
            ({'a': ['x', 'x']}, {'a': ['x', 'y']}),
            ({'a': []}, {'a': ['x']}),
            ({'a': 'x'}, {'a': ['x']}),
            ({'attributes': {'k': 'S256'}}, {'attributes': {'k': 'plain'}}),
        ):
            with self.subTest(desired=desired):
                self.assertFalse(mod.is_included(desired, current))


class TestRealm(_ModuleTestCase):
    def test_create_then_unchanged(self):
        args = {'type': 'realm', 'name': 'app', 'settings': {'enabled': True}}
        self.assertTrue(self._run(**args)['changed'])
        self.assertEqual(
            self.keycloak.writes,
            [('POST', '/admin/realms', {'enabled': True, 'realm': 'app'})],
        )
        self.assertFalse(self._run(**args)['changed'])
        self.assertEqual(len(self.keycloak.writes), 1)

    def test_update_keeps_other_settings(self):
        self.keycloak.add_realm(
            'app', displayName='by hand', attributes={'a': '1'}, enabled=False
        )
        result = self._run(
            type='realm',
            name='app',
            settings={'enabled': True, 'attributes': {'b': '2'}},
        )
        self.assertTrue(result['changed'])
        stored = self.keycloak.realms['app']['representation']
        self.assertEqual(stored['displayName'], 'by hand')
        self.assertEqual(stored['attributes'], {'a': '1', 'b': '2'})
        self.assertEqual(
            result['diff']['before'],
            {'attributes': {'b': None}, 'enabled': False, 'realm': 'app'},
        )

    def test_absent(self):
        self.keycloak.add_realm('app')
        args = {'type': 'realm', 'name': 'app', 'state': 'absent'}
        self.assertTrue(self._run(_ansible_check_mode=True, **args)['changed'])
        self.assertIn('app', self.keycloak.realms)
        self.assertTrue(self._run(**args)['changed'])
        self.assertNotIn('app', self.keycloak.realms)
        self.assertFalse(self._run(**args)['changed'])

    def test_warns_about_a_dropped_smtp_password(self):
        self.keycloak.add_realm('app', smtpServer={'host': 'a', 'password': '****'})
        args = {'type': 'realm', 'name': 'app'}
        with unittest.mock.patch.object(basic.AnsibleModule, 'warn') as warn:
            self._run(settings={'displayName': 'x'}, **args)
            warn.assert_not_called()
            self._run(settings={'smtpServer': {'host': 'b'}}, **args)
            warn.assert_called_once()

    def test_smtp_password_is_refused(self):
        msg = self._fail(
            type='realm', name='app', settings={'smtpServer': {'password': 'x'}}
        )
        self.assertIn('SMTP password', msg)
        self.assertEqual(self.keycloak.logins, [])


class TestRole(_ModuleTestCase):
    def test_create_with_special_characters_then_unchanged(self):
        self.keycloak.add_realm('app')
        args = {'type': 'role', 'realm': 'app', 'name': 'read/write all'}
        self.assertTrue(self._run(**args)['changed'])
        self.assertFalse(self._run(**args)['changed'])

    def test_realm_is_mandatory(self):
        self.assertIn('realm is required', self._fail(type='role', name='reader'))

    def test_secret_is_refused(self):
        msg = self._fail(type='role', realm='app', name='reader', secret='x')
        self.assertIn('only supported for clients', msg)


class TestClient(_ModuleTestCase):
    def setUp(self):
        super().setUp()
        self.keycloak.add_realm('app')
        self.clients = self.keycloak.realms['app']['clients']
        self.args = {
            'type': 'client',
            'realm': 'app',
            'name': 'web',
            'settings': {
                'attributes': {'pkce.code.challenge.method': 'S256'},
                'redirectUris': ['https://a.example/', 'https://b.example/'],
            },
        }

    def test_list_order_is_no_change(self):
        self._run(**self.args)
        self.clients['web']['redirectUris'].reverse()
        for _ in range(3):
            self.assertFalse(self._run(**self.args)['changed'])
        self.assertEqual(len(self.keycloak.writes), 1)

    def test_check_mode_sees_a_changed_attribute_and_writes_nothing(self):
        self._run(**self.args)
        self.args['settings']['attributes'] = {'pkce.code.challenge.method': 'plain'}
        result = self._run(_ansible_check_mode=True, **self.args)
        self.assertTrue(result['changed'])
        self.assertEqual(
            (
                result['diff']['before']['attributes'],
                result['diff']['after']['attributes'],
            ),
            (
                {'pkce.code.challenge.method': 'S256'},
                {'pkce.code.challenge.method': 'plain'},
            ),
        )
        self.assertEqual(len(self.keycloak.writes), 1)

    def test_ignored_setting_fails(self):
        self._run(**self.args)
        self.args['settings'] = {'defaultClientScopes': ['email']}
        self.assertIn('did not store them as given', self._fail(**self.args))

    def test_similar_client_id_is_another_client(self):
        self.clients['WEB'] = {'id': 'other', 'clientId': 'WEB'}
        with unittest.mock.patch.object(
            self.keycloak,
            'route',
            return_value=self.keycloak.answer(200, [self.clients['WEB']]),
        ):
            result = self._run(_ansible_check_mode=True, **self.args)
        self.assertEqual(result['diff']['before'], {})

    def test_absent_in_a_missing_realm(self):
        self.args['realm'] = 'missing'
        self.assertFalse(self._run(state='absent', **self.args)['changed'])
        # the reason Keycloak gives, not only the status
        self.assertIn('Realm not found', self._fail(**self.args))

    def test_secret_is_rotated_but_never_shown(self):
        self._run(secret='old-value', **self.args)
        self.assertFalse(self._run(secret='old-value', **self.args)['changed'])
        result = self._run(secret='new-value', **self.args)
        self.assertTrue(result['changed'])
        self.assertEqual(self.clients['web']['secret'], 'new-value')
        output = json.dumps(result) + ''.join(self.log_lines)
        for value in ('old-value', 'new-value', 'api-secret', 'the-token'):
            self.assertNotIn(value, output)
        self.assertIn('previous secret', output)

    def test_secret_in_settings_is_refused(self):
        self.args['settings'] = {'secret': 'x'}
        self.assertIn('must not contain', self._fail(**self.args))

    def test_service_account_roles(self):
        realm = self.keycloak.realms['app']
        realm['roles'] = {
            'reader': {'id': '1', 'name': 'reader'},
            'writer': {'id': '2', 'name': 'writer'},
        }
        realm['service_account_roles'] = [{'id': '3', 'name': 'by-hand'}]
        self.args['service_account_roles'] = ['reader', 'writer']
        self.assertIn('no service account', self._fail(**self.args))
        self.args['settings']['serviceAccountsEnabled'] = True
        self.assertTrue(self._run(**self.args)['changed'])
        self.assertEqual(
            [role['name'] for role in realm['service_account_roles']],
            ['by-hand', 'reader', 'writer'],
        )
        self.assertFalse(self._run(**self.args)['changed'])

    def test_service_account_roles_reach_the_token_without_full_scope(self):
        realm = self.keycloak.realms['app']
        realm['roles'] = {'reader': {'id': '1', 'name': 'reader'}}
        self.args['service_account_roles'] = ['reader']
        self.args['settings'].update(
            {'fullScopeAllowed': True, 'serviceAccountsEnabled': True}
        )
        self._run(**self.args)
        self.assertEqual(realm['scope_mappings'], [])
        self.args['settings']['fullScopeAllowed'] = False
        self.assertTrue(self._run(**self.args)['changed'])
        self.assertEqual([i['name'] for i in realm['scope_mappings']], ['reader'])
        self.assertFalse(self._run(**self.args)['changed'])

    def test_client_scopes(self):
        self._run(**self.args)
        self.args['client_scopes'] = ['kc-admin-api']
        result = self._run(_ansible_check_mode=True, **self.args)
        self.assertTrue(result['changed'])
        self.assertNotIn('defaultClientScopes', self.clients['web'])
        self.assertTrue(self._run(**self.args)['changed'])
        self.assertFalse(self._run(**self.args)['changed'])
        self.args['client_scopes'] = ['missing']
        self.assertIn('does not exist', self._fail(**self.args))

    def test_service_account_roles_in_check_mode(self):
        self.args['service_account_roles'] = ['reader']
        self.args['settings']['serviceAccountsEnabled'] = True
        self.assertTrue(self._run(_ansible_check_mode=True, **self.args)['changed'])
        self.assertEqual(self.keycloak.writes, [])


class TestLogin(_ModuleTestCase):
    def test_service_account(self):
        self._run(type='realm', name='app')
        self.assertEqual(self.keycloak.logins[0]['grant_type'], 'client_credentials')

    def test_user(self):
        ansible_harness.set_module_args(
            {
                'auth_password': 'api-secret',
                'auth_username': 'admin',
                'base_url': 'http://127.0.0.1:8080/',
                'name': 'app',
                'type': 'realm',
            }
        )
        with self.assertRaises(ansible_harness.AnsibleExitJson):
            mod.main()
        self.assertEqual(self.keycloak.logins[0]['grant_type'], 'password')

    def test_refused(self):
        msg = self._fail(type='realm', name='app', auth_client_secret='wrong')
        self.assertIn('HTTP status 401', msg)
        self.assertNotIn('wrong', msg)


if __name__ == '__main__':
    unittest.main()
