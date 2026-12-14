#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the uptimerobot_alert_contact module.

main() is driven through the shared ansible module harness against an
in-memory fake of the UptimeRobot API v3. The fake replaces `fetch_url`
in the uptimerobot module_util, which is the only place that talks HTTP,
so request encoding, error handling and translation run for real. It
serves the personal alert contacts, the integrations and the contacts of
the team with the quirks seen on the real API (an e-mail address that
cannot be changed, a duplicate answered with HTTP 409, the settings of a
webhook packed into `customValue`, a PATCH with `postValue` that resets
the flags not sent along, a DELETE answered without a body) and records
every call. The on-disk read cache is pointed at a fresh temporary
directory per test. The collection import is wired up by
tests/conftest.py.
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
from ansible_collections.linuxfabrik.lfops.plugins.modules import (
    uptimerobot_alert_contact as mod,
)

API_KEY = 'linuxfabrik'
MAIL = 'oncall@example.com'
HOOK = 'https://chat.example.com/hooks/linuxfabrik'


def _mail(contact_id=7068316, **fields):
    """A personal e-mail contact the way v3 reports it."""
    contact = {
        'enableNotificationsFor': 'UpAndDown',
        'friendlyName': MAIL,
        'id': contact_id,
        'sslExpirationReminder': False,
        'status': 'Active',
        'type': 'Email',
        'value': MAIL,
    }
    contact.update(fields)
    return contact


def _hook(contact_id=7068162, post_value='{"text": "down"}', **fields):
    """A webhook the way v3 reports it."""
    contact = {
        'customHeaders': None,
        'customValue': json.dumps({'postValue': post_value, 'sendJSON': '1'}),
        'customValue3': '0',
        'customValue4': '0',
        'enableNotificationsFor': 'UpAndDown',
        'friendlyName': 'Chat',
        'id': contact_id,
        'sslExpirationReminder': False,
        'status': 'Active',
        'type': 'Webhook',
        'value': HOOK,
    }
    contact.update(fields)
    return contact


class _FakeUptimeRobot:
    """In-memory UptimeRobot API v3 (alert contacts), plugged in as `fetch_url`."""

    def __init__(self):
        self.calls = []
        self.personal = []
        self.integrations = []
        self.team = [{'id': 7068318, 'name': 'team@example.com', 'type': 'Email'}]
        # (method, first path segment) -> HTTP status to answer with
        self.failures = {}
        self._next_id = 9151000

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

    def writes(self):
        return [c for c in self.calls if c[0] != 'GET']

    def lists(self):
        return [c for c in self.calls if c[0] == 'GET']

    @staticmethod
    def _find(items, contact_id):
        for item in items:
            if str(item['id']) == str(contact_id):
                return item
        return None

    def _new_id(self):
        self._next_id += 1
        return self._next_id

    # --- personal contacts -------------------------------------------------

    def _get_alert_contacts(self, rest, body):
        return 200, {'data': copy.deepcopy(self.personal), 'nextLink': None}

    def _post_alert_contacts(self, rest, body):
        assert set(body) <= {'enableNotificationsFor', 'friendlyName', 'type', 'value'}
        if any(c['value'] == body['value'] for c in self.personal):
            return 409, {'message': 'This integration already exists.'}
        contact = _mail(self._new_id(), friendlyName=None)
        contact.update(body)
        self.personal.append(contact)
        return 201, copy.deepcopy(contact)

    def _patch_alert_contacts(self, rest, body):
        contact = self._find(self.personal, rest[0])
        if contact is None:
            return 404, {'message': 'Alert contact not found'}
        body = dict(body)
        if 'isActive' in body:
            contact['status'] = 'Active' if body.pop('isActive') else 'Paused'
        # the address cannot be changed
        body.pop('value', None)
        contact.update(body)
        return 200, copy.deepcopy(contact)

    def _delete_alert_contacts(self, rest, body):
        contact = self._find(self.personal, rest[0])
        if contact is None:
            return 404, {'message': 'Alert contact not found'}
        self.personal.remove(contact)
        return 200, None

    # --- integrations ------------------------------------------------------

    def _get_integrations(self, rest, body):
        return 200, {'data': copy.deepcopy(self.integrations), 'nextLink': None}

    @staticmethod
    def _apply(contact, data):
        for field in (
            'enableNotificationsFor',
            'friendlyName',
            'sslExpirationReminder',
        ):
            if field in data:
                contact[field] = data[field]
        if 'customHeaders' in data:
            contact['customHeaders'] = data['customHeaders'] or None
        if 'urlToNotify' in data:
            contact['value'] = data['urlToNotify']
        if 'postValue' in data:
            # the flags that do not come along are reset
            contact['customValue'] = json.dumps(
                {
                    'postValue': data['postValue'],
                    'sendJSON': '1' if data.get('sendAsJSON') else '0',
                }
            )
        if 'sendAsPostParameters' in data:
            contact['customValue3'] = '1' if data['sendAsPostParameters'] else '0'
        if 'sendAsQueryString' in data:
            contact['customValue4'] = '1' if data['sendAsQueryString'] else '0'

    def _post_integrations(self, rest, body):
        assert body['type'] == 'Webhook', body
        data = body['data']
        if 'postValue' not in data:
            return 400, {'message': ['data.postValue must be a string']}
        if any(c['value'] == data['urlToNotify'] for c in self.integrations):
            return 409, {'message': 'This integration already exists.'}
        contact = _hook(self._new_id(), customValue=None)
        self._apply(contact, data)
        self.integrations.append(contact)
        return 201, copy.deepcopy(contact)

    def _patch_integrations(self, rest, body):
        contact = self._find(self.integrations, rest[0])
        if contact is None:
            return 404, {'message': 'Integration not found'}
        if 'type' not in body:
            return 400, {'message': ['type must be one of the following values']}
        self._apply(contact, body['data'])
        return 200, copy.deepcopy(contact)

    def _delete_integrations(self, rest, body):
        contact = self._find(self.integrations, rest[0])
        if contact is None:
            return 404, {'message': 'Integration not found'}
        self.integrations.remove(contact)
        return 200, None

    # --- team --------------------------------------------------------------

    def _get_user(self, rest, body):
        assert rest == ['all-alert-contacts'], rest
        mine = [
            {'id': c['id'], 'name': c['friendlyName'] or '', 'type': c['type']}
            for c in self.personal
        ]
        return 200, [{'alertContacts': mine}, {'alertContacts': self.team}]


class _Base(unittest.TestCase):
    def setUp(self):
        self.api = _FakeUptimeRobot()
        self.cache_dir = tempfile.mkdtemp(prefix='lfops_uptimerobot_contact_')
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


class TestCreateMail(_Base):
    def test_plain_contact(self):
        result = self._run(friendly_name=MAIL, type='email', value=MAIL)
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'create')
        self.assertEqual(
            self.api.writes(),
            [
                (
                    'POST',
                    'alert-contacts',
                    {'friendlyName': MAIL, 'type': 'Email', 'value': MAIL},
                )
            ],
        )
        self.assertEqual(result['alert_contact']['kind'], 'personal')
        self.assertEqual(result['alert_contact']['notify_on'], 'up_and_down')

    def test_what_create_does_not_take_is_set_afterwards(self):
        result = self._run(
            friendly_name=MAIL,
            type='email',
            value=MAIL,
            notify_on='down',
            ssl_expiration_reminder=True,
            status='paused',
        )
        writes = self.api.writes()
        self.assertEqual([w[0] for w in writes], ['POST', 'PATCH'])
        self.assertEqual(writes[0][2]['enableNotificationsFor'], 'Down')
        self.assertEqual(
            writes[1][2], {'isActive': False, 'sslExpirationReminder': True}
        )
        self.assertEqual(result['alert_contact']['status'], 'paused')
        self.assertTrue(result['alert_contact']['ssl_expiration_reminder'])

    def test_second_run_is_a_noop(self):
        kwargs = dict(friendly_name=MAIL, type='email', value=MAIL, notify_on='down')
        self._run(**kwargs)
        result = self._run(**kwargs)
        self.assertFalse(result['changed'])
        self.assertEqual(len(self.api.writes()), 1)

    def test_check_mode_writes_nothing(self):
        result = self._run(
            check_mode=True, friendly_name=MAIL, type='email', value=MAIL
        )
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'create (check_mode)')
        self.assertEqual(self.api.writes(), [])

    def test_missing_or_wrong_options_fail_before_any_write(self):
        for kwargs, needle in (
            ({'friendly_name': MAIL, 'value': MAIL}, '`type` is required'),
            ({'friendly_name': MAIL, 'type': 'email'}, '`value` is required'),
            ({'id': 1, 'type': 'email', 'value': MAIL}, 'no alert contact with the ID'),
            (
                {
                    'friendly_name': MAIL,
                    'type': 'email',
                    'value': MAIL,
                    'send_as_json': True,
                },
                'needs a contact of the type webhook',
            ),
        ):
            self.assertIn(needle, self._fail(**kwargs)['msg'])
        self.assertEqual(self.api.writes(), [])

    def test_duplicate_address_is_reported(self):
        self.api.personal.append(_mail(friendlyName='someone else'))
        msg = self._fail(friendly_name=MAIL, type='email', value=MAIL)['msg']
        self.assertIn('Could not create alert contact', msg)
        self.assertIn('already exists', msg)


class TestUpdateMail(_Base):
    def setUp(self):
        super().setUp()
        self.api.personal.append(_mail())

    def test_only_what_differs_is_sent(self):
        result = self._run(
            friendly_name=MAIL,
            type='email',
            value=MAIL,
            notify_on='down',
            status='active',
        )
        self.assertEqual(result['debug']['diff_fields'], ['notify_on'])
        self.assertEqual(
            result['diff'],
            {'before': {'notify_on': 'up_and_down'}, 'after': {'notify_on': 'down'}},
        )
        self.assertEqual(
            self.api.writes(),
            [('PATCH', 'alert-contacts/7068316', {'enableNotificationsFor': 'Down'})],
        )

    def test_pause_and_resume(self):
        self._run(friendly_name=MAIL, status='paused')
        self._run(friendly_name=MAIL, status='active')
        self.assertEqual(
            [w[2] for w in self.api.writes()], [{'isActive': False}, {'isActive': True}]
        )

    def test_rename_by_id(self):
        result = self._run(id=7068316, friendly_name='On-call')
        self.assertEqual(self.api.writes()[0][2], {'friendlyName': 'On-call'})
        self.assertEqual(result['alert_contact']['friendly_name'], 'On-call')

    def test_address_and_type_cannot_be_changed(self):
        self.assertIn(
            'cannot be changed',
            self._fail(friendly_name=MAIL, value='other@example.com')['msg'],
        )
        self.assertIn(
            "is of the type 'email'",
            self._fail(friendly_name=MAIL, type='webhook')['msg'],
        )
        self.assertEqual(self.api.writes(), [])

    def test_check_mode_writes_nothing(self):
        result = self._run(check_mode=True, friendly_name=MAIL, notify_on='none')
        self.assertTrue(result['changed'])
        self.assertEqual(result['alert_contact']['notify_on'], 'none')
        self.assertEqual(self.api.writes(), [])

    def test_api_error_is_reported(self):
        self.api.failures[('PATCH', 'alert-contacts')] = 500
        msg = self._fail(friendly_name=MAIL, notify_on='none')['msg']
        self.assertIn('Could not edit alert contact', msg)

    def test_list_error_is_reported(self):
        self.api.failures[('GET', 'integrations')] = 500
        msg = self._fail(friendly_name=MAIL, notify_on='none')['msg']
        self.assertIn('Could not list alert contacts', msg)


class TestWebhook(_Base):
    def test_create_sends_everything_at_once(self):
        result = self._run(
            friendly_name='Chat',
            type='webhook',
            value=HOOK,
            post_value={'text': '*monitorFriendlyName*'},
            send_as_json=True,
            notify_on='down',
            custom_http_headers={'X-Token': 'linuxfabrik'},
        )
        self.assertEqual(
            self.api.writes(),
            [
                (
                    'POST',
                    'integrations',
                    {
                        'type': 'Webhook',
                        'data': {
                            'customHeaders': {'X-Token': 'linuxfabrik'},
                            'enableNotificationsFor': 'Down',
                            'friendlyName': 'Chat',
                            'postValue': '{"text": "*monitorFriendlyName*"}',
                            'sendAsJSON': True,
                            'urlToNotify': HOOK,
                        },
                    },
                )
            ],
        )
        self.assertEqual(result['alert_contact']['kind'], 'integration')
        self.assertTrue(result['alert_contact']['send_as_json'])
        # the URL and the POST value can carry a token
        self.assertEqual(result['diff']['after']['value'], '<masked>')
        self.assertEqual(result['diff']['after']['post_value'], '<masked>')

    def test_create_without_post_value_sends_an_empty_one(self):
        self._run(friendly_name='Chat', type='webhook', value=HOOK)
        self.assertEqual(self.api.writes()[0][2]['data']['postValue'], '')

    def test_post_value_is_compared_as_json(self):
        self.api.integrations.append(_hook(post_value='{"a": 1,  "b": 2}'))
        for post_value in ({'b': 2, 'a': 1}, '{"b":2,"a":1}'):
            result = self._run(friendly_name='Chat', post_value=post_value)
            self.assertFalse(result['changed'], post_value)
            shutil.rmtree(self.cache_dir, ignore_errors=True)

    def test_new_post_value_takes_the_flags_along(self):
        self.api.integrations.append(_hook())
        result = self._run(friendly_name='Chat', post_value={'text': 'changed'})
        self.assertEqual(
            self.api.writes()[0][2],
            {
                'type': 'Webhook',
                'data': {
                    'postValue': '{"text": "changed"}',
                    'sendAsJSON': True,
                    'sendAsPostParameters': False,
                    'sendAsQueryString': False,
                },
            },
        )
        self.assertTrue(result['alert_contact']['send_as_json'])

    def test_url_and_headers_change_on_their_own(self):
        self.api.integrations.append(_hook(customHeaders={'X-Token': 'linuxfabrik'}))
        self._run(friendly_name='Chat', value=HOOK + '2', custom_http_headers={})
        self.assertEqual(
            self.api.writes()[0][2],
            {
                'type': 'Webhook',
                'data': {'customHeaders': {}, 'urlToNotify': HOOK + '2'},
            },
        )

    def test_matching_webhook_is_left_alone(self):
        self.api.integrations.append(_hook())
        result = self._run(
            friendly_name='Chat',
            type='webhook',
            value=HOOK,
            post_value='{"text": "down"}',
            send_as_json=True,
            send_as_post_parameters=False,
            custom_http_headers={},
        )
        self.assertFalse(result['changed'])
        self.assertEqual(self.api.writes(), [])

    def test_webhook_cannot_be_paused(self):
        self.api.integrations.append(_hook())
        self.assertIn(
            'cannot be paused', self._fail(friendly_name='Chat', status='paused')['msg']
        )
        self.assertIn(
            'cannot be paused',
            self._fail(
                friendly_name='New', type='webhook', value=HOOK + '2', status='paused'
            )['msg'],
        )
        self.assertEqual(self.api.writes(), [])

    def test_post_value_must_be_json(self):
        msg = self._fail(
            friendly_name='Chat', type='webhook', value=HOOK, post_value='a=b'
        )['msg']
        self.assertIn('must be a JSON object', msg)

    def test_other_integrations_can_only_be_deleted(self):
        self.api.integrations.append(_hook(type='Slack', friendlyName='Ops'))
        self.assertIn(
            'can only delete', self._fail(friendly_name='Ops', notify_on='down')['msg']
        )
        self.assertFalse(self._run(friendly_name='Ops')['changed'])
        self.assertTrue(self._run(friendly_name='Ops', state='absent')['changed'])
        self.assertEqual(self.api.integrations, [])


class TestTeamContact(_Base):
    def test_is_found_and_left_alone(self):
        result = self._run(friendly_name='team@example.com')
        self.assertFalse(result['changed'])
        self.assertEqual(result['alert_contact']['kind'], 'team')

    def test_cannot_be_changed_or_deleted(self):
        for kwargs in ({'notify_on': 'down'}, {'state': 'absent'}):
            msg = self._fail(friendly_name='team@example.com', **kwargs)['msg']
            self.assertIn('belongs to the team', msg)
        self.assertEqual(self.api.writes(), [])


class TestDelete(_Base):
    def setUp(self):
        super().setUp()
        self.api.personal.append(_mail())
        self.api.integrations.append(_hook())

    def test_by_friendly_name(self):
        result = self._run(friendly_name=MAIL, state='absent')
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'delete')
        self.assertEqual(
            self.api.writes(), [('DELETE', 'alert-contacts/7068316', None)]
        )
        self.assertEqual(result['alert_contact']['friendly_name'], MAIL)

    def test_by_id_goes_to_the_endpoint_of_its_kind(self):
        self._run(id=7068162, state='absent')
        self.assertEqual(self.api.writes(), [('DELETE', 'integrations/7068162', None)])

    def test_id_takes_precedence_over_friendly_name(self):
        self._run(id=7068162, friendly_name=MAIL, state='absent')
        self.assertEqual(self.api.writes(), [('DELETE', 'integrations/7068162', None)])

    def test_missing_contact_is_a_noop(self):
        for kwargs in ({'friendly_name': 'oncall'}, {'id': 1}):
            result = self._run(state='absent', **kwargs)
            self.assertFalse(result['changed'])
            self.assertEqual(result['alert_contact'], {})
        self.assertEqual(self.api.writes(), [])

    def test_second_run_is_a_noop(self):
        self._run(friendly_name=MAIL, state='absent')
        self.assertFalse(self._run(friendly_name=MAIL, state='absent')['changed'])

    def test_contact_that_vanished_meanwhile_counts_as_deleted(self):
        self._run(friendly_name=MAIL)  # fills the cache
        self.api.personal = []
        self.assertTrue(self._run(friendly_name=MAIL, state='absent')['changed'])

    def test_check_mode_writes_nothing(self):
        result = self._run(check_mode=True, friendly_name=MAIL, state='absent')
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'delete (check_mode)')
        self.assertEqual(self.api.writes(), [])

    def test_api_error_is_reported(self):
        self.api.failures[('DELETE', 'alert-contacts')] = 500
        msg = self._fail(friendly_name=MAIL, state='absent')['msg']
        self.assertIn('Could not delete alert contact', msg)


class TestCacheAndArguments(_Base):
    def test_lists_are_fetched_once_until_something_is_written(self):
        self.api.personal.append(_mail())
        self._run(friendly_name=MAIL)
        self._run(friendly_name=MAIL)
        self.assertEqual(len(self.api.lists()), 3)
        self._run(friendly_name=MAIL, notify_on='down')
        self._run(friendly_name=MAIL, notify_on='down')
        self.assertEqual(len(self.api.lists()), 6)

    def test_friendly_name_or_id_is_required(self):
        self.assertIn('one of the following is required', self._fail()['msg'])
        self.assertEqual(self.api.calls, [])

    def test_api_key_is_not_returned(self):
        self.api.personal.append(_mail())
        key = 'linuxfabrik-ur-api-key'
        ansible_harness.set_module_args({'api_key': key, 'friendly_name': MAIL})
        with unittest.mock.patch.object(
            self.api, 'fetch_url', side_effect=AssertionError('no call expected')
        ), self.assertRaises(ansible_harness.AnsibleExitJson) as ctx:
            # the fake insists on the key of the other tests: serve from the cache
            ur._cache_write(
                ur._CONTACTS_V3_CACHE,
                key,
                {},
                [ur.contact_from_v3(_mail(), 'personal')],
            )
            mod.main()
        self.assertNotIn(key, json.dumps(ctx.exception.args[0]))


if __name__ == '__main__':
    unittest.main()
