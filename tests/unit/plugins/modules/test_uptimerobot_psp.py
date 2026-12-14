#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the uptimerobot_psp module.

main() is driven through the shared ansible module harness against an
in-memory fake of the UptimeRobot API v3. The fake replaces `fetch_url`
in the uptimerobot module_util, which is the only place that talks HTTP,
so request encoding, error handling and translation run for real. It
serves the public status pages with the quirks seen on the real API
(`status` ignored on create, neither the password nor the sort order
reported, an empty password that removes the protection, an unknown
monitor ID answered with HTTP 403, a DELETE answered without a body) plus
the list of monitors, and records every call. The on-disk read cache is
pointed at a fresh temporary directory per test. The collection import is
wired up by tests/conftest.py.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import copy
import io
import json
import shutil
import tempfile
import unittest
import unittest.mock
from urllib.parse import urlsplit

import ansible_harness
from ansible_collections.linuxfabrik.lfops.plugins.module_utils import uptimerobot as ur
from ansible_collections.linuxfabrik.lfops.plugins.modules import uptimerobot_psp as mod

API_KEY = 'linuxfabrik'
NAME = 'Status - example.com'

_MONITORS = [
    {'id': 805000101, 'friendlyName': '001 www.example.com', 'type': 'HTTP'},
    {'id': 805000102, 'friendlyName': '001 mail.example.com', 'type': 'PORT'},
]
_WRITABLE = frozenset(
    (
        'customDomain',
        'friendlyName',
        'hideUrlLinks',
        'monitorIds',
        'password',
        'sort',
        'status',
    )
)


def _psp(psp_id=4321, **fields):
    """A public status page the way v3 reports it."""
    psp = {
        'customDomain': '',
        'friendlyName': NAME,
        'hideUrlLinks': False,
        'id': psp_id,
        'isPasswordSet': False,
        'monitorIds': [805000101, 805000102],
        'status': 'ENABLED',
        'urlKey': 'linuxfabrik' + str(psp_id),
    }
    psp.update(fields)
    return psp


class _FakeUptimeRobot:
    """In-memory UptimeRobot API v3 (status pages), plugged in as `fetch_url`."""

    def __init__(self):
        self.calls = []
        self.psps = []
        # what the API keeps but never reports
        self.sort = {}
        # (method, first path segment) -> HTTP status to answer with
        self.failures = {}
        self._next_id = 1312000

    def fetch_url(self, module, url, data=None, headers=None, method=None, **_kwargs):
        path = urlsplit(url).path.split('/v3/', 1)[1]
        body = json.loads(data.decode('utf-8')) if data else None
        self.calls.append((method, path, body))
        assert headers['Authorization'] == 'Bearer ' + API_KEY
        segments = path.split('/')
        failure = self.failures.get((method, segments[0]))
        if failure:
            return self._answer(failure, {'message': 'Internal Server Error'})
        handler = getattr(self, f'_{method.lower()}_{segments[0]}')
        return self._answer(*handler(segments[1:], body))

    @staticmethod
    def _answer(status, payload):
        # a successful DELETE comes without a body
        raw = b'' if payload is None else json.dumps(payload).encode('utf-8')
        if 200 <= status < 300:
            return io.BytesIO(raw), {'status': status, 'msg': 'OK'}
        return None, {'status': status, 'msg': f'HTTP Error {status}', 'body': raw}

    def writes(self):
        return [c for c in self.calls if c[0] != 'GET']

    def lists(self, path='psps'):
        return [c for c in self.calls if c[0] == 'GET' and c[1] == path]

    def _find(self, psp_id):
        for psp in self.psps:
            if str(psp['id']) == str(psp_id):
                return psp
        return None

    def _get_monitors(self, rest, body):
        return 200, {'data': copy.deepcopy(_MONITORS), 'nextLink': None}

    def _get_psps(self, rest, body):
        return 200, {'data': copy.deepcopy(self.psps), 'nextLink': None}

    def _apply(self, psp, body):
        assert set(body) <= _WRITABLE, body
        known = {m['id'] for m in _MONITORS} | {0}
        if not set(body.get('monitorIds', [])) <= known:
            return 403, {'message': 'Forbidden'}
        body = dict(body)
        if 'password' in body:
            psp['isPasswordSet'] = body.pop('password') != ''
        if 'sort' in body:
            self.sort[psp['id']] = body.pop('sort')
        psp.update(body)
        return None

    def _post_psps(self, rest, body):
        self._next_id += 1
        psp = _psp(self._next_id, monitorIds=[])
        # the API ignores `status` on create
        error = self._apply(psp, {k: v for k, v in body.items() if k != 'status'})
        if error:
            return error
        self.psps.append(psp)
        return 201, copy.deepcopy(psp)

    def _patch_psps(self, rest, body):
        psp = self._find(rest[0])
        if psp is None:
            return 404, {'message': 'Resource you were trying to access is not found.'}
        error = self._apply(psp, body)
        if error:
            return error
        return 200, copy.deepcopy(psp)

    def _delete_psps(self, rest, body):
        psp = self._find(rest[0])
        if psp is None:
            return 404, {'message': 'Resource you were trying to access is not found.'}
        self.psps.remove(psp)
        return 200, None


class _Base(unittest.TestCase):
    def setUp(self):
        self.api = _FakeUptimeRobot()
        self.cache_dir = tempfile.mkdtemp(prefix='lfops_uptimerobot_psp_')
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
        args = {'api_key': API_KEY, 'friendly_name': NAME}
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
        args = {'api_key': API_KEY, 'friendly_name': NAME}
        args.update(kwargs)
        ansible_harness.set_module_args(args)
        with self.assertRaises(ansible_harness.AnsibleFailJson) as ctx:
            mod.main()
        return ctx.exception.args[0]


class TestCreate(_Base):
    def test_page_with_monitors_by_name_dict_and_id(self):
        result = self._run(
            monitors=[
                '001 www.example.com',
                {'friendly_name': '001 mail.example.com'},
                {'id': 805000101},
            ],
            custom_domain='status.example.com',
            sort='a-z',
            hide_url_links=True,
        )
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'create')
        self.assertEqual(
            self.api.writes(),
            [
                (
                    'POST',
                    'psps',
                    {
                        'customDomain': 'status.example.com',
                        'friendlyName': NAME,
                        'hideUrlLinks': True,
                        'monitorIds': [805000101, 805000102],
                        'sort': 'FriendlyNameAsc',
                    },
                )
            ],
        )
        self.assertEqual(result['psp']['monitors'], [805000101, 805000102])
        self.assertEqual(result['psp']['status'], 'active')

    def test_without_monitors_the_field_is_left_out(self):
        self._run()
        self.assertEqual(self.api.writes(), [('POST', 'psps', {'friendlyName': NAME})])

    def test_all_monitors(self):
        result = self._run(all_monitors=True)
        self.assertEqual(self.api.writes()[0][2]['monitorIds'], [0])
        self.assertEqual(result['psp']['monitors'], [0])

    def test_paused_page_is_created_and_then_paused(self):
        result = self._run(status='paused')
        writes = self.api.writes()
        self.assertEqual([w[0] for w in writes], ['POST', 'PATCH'])
        self.assertNotIn('status', writes[0][2])
        self.assertEqual(writes[1][2], {'status': 'PAUSED'})
        self.assertEqual(result['psp']['status'], 'paused')

    def test_password_is_sent_and_masked(self):
        result = self._run(password='linuxfabrik-psp')
        self.assertEqual(self.api.writes()[0][2]['password'], 'linuxfabrik-psp')
        self.assertTrue(result['psp']['password_set'])
        self.assertNotIn('linuxfabrik-psp', json.dumps(result))

    def test_empty_password_and_domain_are_not_sent(self):
        self._run(password='', custom_domain='')
        self.assertEqual(self.api.writes()[0][2], {'friendlyName': NAME})

    def test_custom_url_is_an_alias(self):
        self._run(custom_url='status.example.com')
        self.assertEqual(self.api.writes()[0][2]['customDomain'], 'status.example.com')

    def test_second_run_is_a_noop(self):
        kwargs = dict(monitors=['001 www.example.com'], sort='a-z', status='paused')
        self._run(**kwargs)
        result = self._run(**kwargs)
        self.assertFalse(result['changed'])
        self.assertEqual(len(self.api.writes()), 2)

    def test_check_mode_writes_nothing(self):
        result = self._run(check_mode=True, monitors=['001 www.example.com'])
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'create (check_mode)')
        self.assertEqual(self.api.writes(), [])

    def test_unknown_monitor_fails_before_any_write(self):
        msg = self._fail(monitors=['no such monitor'])['msg']
        self.assertIn("Monitor 'no such monitor' not found", msg)
        self.assertIn('must be a friendly name', self._fail(monitors=[{}])['msg'])
        self.assertEqual(self.api.writes(), [])

    def test_monitors_and_all_monitors_exclude_each_other(self):
        msg = self._fail(monitors=['001 www.example.com'], all_monitors=True)['msg']
        self.assertIn('mutually exclusive', msg)

    def test_api_error_is_reported(self):
        self.api.failures[('POST', 'psps')] = 500
        self.assertIn('Could not create PSP', self._fail()['msg'])

    def test_list_errors_are_reported(self):
        self.api.failures[('GET', 'monitors')] = 500
        msg = self._fail(monitors=['001 www.example.com'])['msg']
        self.assertIn('Could not list monitors', msg)
        # the list of pages is cached by now
        shutil.rmtree(self.cache_dir, ignore_errors=True)
        self.api.failures[('GET', 'psps')] = 500
        self.assertIn('Could not list PSPs', self._fail()['msg'])


class TestUpdate(_Base):
    def setUp(self):
        super().setUp()
        self.api.psps.append(_psp())

    def test_matching_page_is_left_alone(self):
        result = self._run(
            monitors=['001 mail.example.com', '001 www.example.com'],
            custom_domain='',
            hide_url_links=False,
            status='active',
            sort='a-z',
        )
        self.assertFalse(result['changed'])
        self.assertEqual(result['debug']['operation'], 'noop')
        self.assertEqual(self.api.writes(), [])

    def test_only_the_name_given_changes_nothing(self):
        self.assertFalse(self._run()['changed'])
        # no monitor is referenced, so their list is not read
        self.assertEqual(self.api.lists('monitors'), [])

    def test_only_what_differs_is_sent(self):
        result = self._run(
            monitors=['001 www.example.com'], hide_url_links=False, status='paused'
        )
        self.assertEqual(result['debug']['diff_fields'], ['monitors', 'status'])
        self.assertEqual(
            result['diff'],
            {
                'before': {'monitors': [805000101, 805000102], 'status': 'active'},
                'after': {'monitors': [805000101], 'status': 'paused'},
            },
        )
        self.assertEqual(
            self.api.writes(),
            [('PATCH', 'psps/4321', {'monitorIds': [805000101], 'status': 'PAUSED'})],
        )

    def test_empty_list_removes_all_monitors(self):
        result = self._run(monitors=[])
        self.assertEqual(self.api.writes()[0][2], {'monitorIds': []})
        self.assertEqual(result['psp']['monitors'], [])

    def test_all_monitors(self):
        self._run(all_monitors=True)
        self.assertEqual(self.api.writes()[0][2], {'monitorIds': [0]})
        self.assertFalse(self._run(all_monitors=True)['changed'])

    def test_sort_alone_is_not_detected_but_rides_along(self):
        self.assertFalse(self._run(sort='z-a')['changed'])
        self._run(sort='z-a', hide_url_links=True)
        self.assertEqual(
            self.api.writes()[0][2], {'hideUrlLinks': True, 'sort': 'FriendlyNameDesc'}
        )
        self.assertEqual(self.api.sort[4321], 'FriendlyNameDesc')

    def test_password_always_updates_and_is_masked(self):
        for _run in range(2):
            result = self._run(password='linuxfabrik-psp')
            self.assertTrue(result['changed'])
            self.assertEqual(result['diff']['after'], {'password': '<masked>'})
            self.assertNotIn('linuxfabrik-psp', json.dumps(result))
        self.assertEqual(len(self.api.writes()), 2)

    def test_empty_password_removes_the_protection_once(self):
        self.assertFalse(self._run(password='')['changed'])
        self.api.psps[0]['isPasswordSet'] = True
        shutil.rmtree(self.cache_dir, ignore_errors=True)
        result = self._run(password='')
        self.assertTrue(result['changed'])
        self.assertFalse(result['psp']['password_set'])
        self.assertFalse(self._run(password='')['changed'])

    def test_custom_domain_is_set_and_removed(self):
        self._run(custom_domain='status.example.com')
        self._run(custom_domain='')
        self.assertEqual(
            [w[2] for w in self.api.writes()],
            [{'customDomain': 'status.example.com'}, {'customDomain': ''}],
        )

    def test_check_mode_writes_nothing(self):
        result = self._run(check_mode=True, status='paused')
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'update (check_mode)')
        self.assertEqual(result['psp']['status'], 'paused')
        self.assertEqual(self.api.writes(), [])

    def test_api_error_is_reported(self):
        self.api.failures[('PATCH', 'psps')] = 500
        self.assertIn('Could not edit PSP', self._fail(status='paused')['msg'])

    def test_monitor_id_the_api_does_not_know_is_reported(self):
        msg = self._fail(monitors=[{'id': 1}])['msg']
        self.assertIn('Could not edit PSP', msg)
        self.assertIn('HTTP 403', msg)


class TestDelete(_Base):
    def test_present_page_is_deleted(self):
        self.api.psps.append(_psp())
        result = self._run(state='absent')
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'delete')
        self.assertEqual(self.api.writes(), [('DELETE', 'psps/4321', None)])
        self.assertEqual(result['diff']['after'], {})
        self.assertFalse(self._run(state='absent')['changed'])

    def test_missing_page_is_a_noop(self):
        result = self._run(state='absent')
        self.assertFalse(result['changed'])
        self.assertEqual(result['psp'], {})
        self.assertEqual(self.api.writes(), [])

    def test_page_that_vanished_meanwhile_counts_as_deleted(self):
        self.api.psps.append(_psp())
        self._run()  # fills the cache
        self.api.psps = []
        self.assertTrue(self._run(state='absent')['changed'])

    def test_check_mode_writes_nothing(self):
        self.api.psps.append(_psp())
        result = self._run(check_mode=True, state='absent')
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'delete (check_mode)')
        self.assertEqual(self.api.writes(), [])

    def test_api_error_is_reported(self):
        self.api.psps.append(_psp())
        self.api.failures[('DELETE', 'psps')] = 500
        self.assertIn('Could not delete PSP', self._fail(state='absent')['msg'])


class TestCache(_Base):
    def test_list_is_fetched_once_until_something_is_written(self):
        self.api.psps.append(_psp())
        self._run()
        self._run()
        self.assertEqual(len(self.api.lists()), 1)
        self._run(status='paused')
        self._run(status='paused')
        self.assertEqual(len(self.api.lists()), 2)


if __name__ == '__main__':
    unittest.main()
