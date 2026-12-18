#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the uptimerobot_provider module.

main() is driven through the shared ansible module harness against an
in-memory fake of the UptimeRobot API. The fake replaces `fetch_url` in
the uptimerobot module_util, which is the only place that talks HTTP, so
request encoding, error handling and pagination run for real. It serves
the v3 provider catalog and the v3 monitor endpoints with the quirks
seen on the real API (one monitor per provider, `providerId` only on
create, `maintenanceNotificationsEnabled` only on update, `notify` only
complete, an empty component list stored as null, a DELETE answered
without a body, a monitor list that still shows a deleted monitor) plus
the v3 alert contacts, and records every call. The on-disk read cache is pointed at a fresh temporary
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
from urllib.parse import parse_qs, urlsplit

import ansible_harness
from ansible_collections.linuxfabrik.lfops.plugins.module_utils import uptimerobot as ur
from ansible_collections.linuxfabrik.lfops.plugins.modules import (
    uptimerobot_provider as mod,
)

API_KEY = 'linuxfabrik'

# one personal contact, and one of the team that only the list of all users has
_CONTACTS = [
    {'id': 7068316, 'friendlyName': 'monitoring@example.com', 'type': 'Email'},
]
_TEAM_CONTACTS = [
    {
        'alertContacts': [
            {'id': 7068316, 'name': 'monitoring@example.com', 'type': 'Email'},
            {'id': 7068317, 'name': 'ops@example.com', 'type': 'Email'},
        ],
    },
]

# two zones with services of the same name, plus services without a zone
_EXOSCALE_TREE = [
    {
        'id': 100,
        'name': 'Global',
        'children': [
            {'id': 101, 'name': 'DNS', 'children': []},
            {'id': 102, 'name': 'Portal', 'children': []},
        ],
    },
    {
        'id': 200,
        'name': 'CH-DK-2',
        'children': [
            {'id': 201, 'name': 'Compute', 'children': []},
            {'id': 202, 'name': 'Object Storage SOS', 'children': []},
        ],
    },
    {
        'id': 300,
        'name': 'DE-FRA-1',
        'children': [
            {'id': 301, 'name': 'Compute', 'children': []},
        ],
    },
]

_PROVIDERS = [
    {
        'id': 4508,
        'name': 'Exoscale',
        'statusPageUrl': 'https://exoscalestatus.com/',
        'components': _EXOSCALE_TREE,
    },
    {
        'id': 2,
        'name': 'GitHub',
        'statusPageUrl': 'https://www.githubstatus.com/',
        'components': [{'id': 21, 'name': 'Git Operations', 'children': []}],
    },
    {
        'id': 4256,
        'name': 'GitHub Enterprise Cloud - EU',
        'statusPageUrl': 'https://eu.githubstatus.com/',
        'components': [],
    },
]


class _FakeUptimeRobot:
    """In-memory UptimeRobot API, plugged in as `fetch_url`."""

    def __init__(self):
        self.calls = []
        self.monitors = []
        # monitors that are gone but still show up in GET /monitors
        self.stale = []
        # (method, first path segment) -> HTTP status to answer with
        self.failures = {}
        self._next_id = 805000001

    # --- plumbing ----------------------------------------------------------

    def fetch_url(self, module, url, data=None, headers=None, method=None, **_kwargs):
        parts = urlsplit(url)
        path = parts.path.split('/v3/', 1)[1]
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        body = json.loads(data.decode('utf-8')) if data else None
        self.calls.append((method, path, body))
        assert headers['Authorization'] == 'Bearer ' + API_KEY
        failure = self.failures.get((method, path.split('/')[0]))
        if failure:
            return self._answer(failure, {'message': 'Internal Server Error'})
        segments = path.split('/')
        handler = getattr(self, f'_{method.lower()}_{segments[0].replace("-", "_")}')
        return self._answer(*handler(segments[1:], query, body))

    @staticmethod
    def _answer(status, payload):
        # a successful DELETE comes without a body
        raw = b'' if payload is None else json.dumps(payload).encode('utf-8')
        if 200 <= status < 300:
            return io.BytesIO(raw), {'status': status, 'msg': 'OK'}
        return None, {'status': status, 'msg': f'HTTP Error {status}', 'body': raw}

    def v3_writes(self):
        return [c for c in self.calls if c[0] in ('DELETE', 'PATCH', 'POST')]

    # --- alert contacts ---------------------------------------------------

    def _get_alert_contacts(self, rest, query, body):
        return 200, {'data': copy.deepcopy(_CONTACTS), 'nextLink': None}

    def _get_integrations(self, rest, query, body):
        return 200, {'data': [], 'nextLink': None}

    def _get_user(self, rest, query, body):
        assert rest == ['all-alert-contacts'], rest
        return 200, copy.deepcopy(_TEAM_CONTACTS)

    # --- catalog -----------------------------------------------------------

    def _get_third_party_providers(self, rest, query, body):
        if rest:
            for provider in _PROVIDERS:
                if str(provider['id']) == rest[0]:
                    return 200, copy.deepcopy(provider)
            return 404, {'message': 'The requested dependency provider does not exist.'}
        term = query['search'].lower()
        found = [
            {k: v for k, v in p.items() if k != 'components'}
            for p in _PROVIDERS
            if term in p['name'].lower()
        ]
        return 200, {'data': found}

    # --- monitors ----------------------------------------------------------

    def _find(self, monitor_id):
        for monitor in self.monitors:
            if str(monitor['id']) == str(monitor_id):
                return monitor
        return None

    def _get_monitors(self, rest, query, body):
        if rest:
            monitor = self._find(rest[0])
            if monitor is None:
                return 404, {'message': 'Monitor not found'}
            return 200, copy.deepcopy(monitor)
        term = query.get('name', '').lower()
        listed = [
            m for m in self.monitors + self.stale if term in m['friendlyName'].lower()
        ]
        return 200, {'data': copy.deepcopy(listed), 'nextLink': None}

    def _component_ids(self, provider_id):
        def walk(components):
            for component in components:
                yield component['id']
                yield from walk(component.get('children') or [])

        provider = next(p for p in _PROVIDERS if p['id'] == provider_id)
        return set(walk(provider['components']))

    def _check_config(self, provider_id, tracked, allowed):
        """Return an error tuple like the real API, or None."""
        for key in tracked:
            if key not in allowed:
                return 400, {
                    'message': [
                        f'config.thirdPartyService.property {key} should not exist'
                    ]
                }
        notify = tracked.get('notify')
        if notify is not None and set(notify) != {'incrementalUpdates', 'severity'}:
            return 400, {'message': ['notify must be complete']}
        for component_id in tracked.get('trackedComponentIds') or []:
            if component_id not in self._component_ids(provider_id):
                return 400, {
                    'message': f'Unknown component id for this provider: {component_id}'
                }
        return None

    def _post_monitors(self, rest, query, body):
        if set(body) - {'assignedAlertContacts', 'config', 'type'}:
            return 400, {'message': ['THIRD_PARTY_SERVICE does not accept more']}
        tracked = body['config']['thirdPartyService']
        provider_id = tracked['providerId']
        error = self._check_config(
            provider_id, tracked, ('notify', 'providerId', 'trackedComponentIds')
        )
        if error:
            return error
        for monitor in self.monitors:
            config = monitor['config']['thirdPartyService']
            if config['providerId'] == provider_id:
                return 201, copy.deepcopy(monitor)
        provider = next(p for p in _PROVIDERS if p['id'] == provider_id)
        monitor = {
            'assignedAlertContacts': body.get('assignedAlertContacts', []),
            'config': {
                'thirdPartyService': {
                    'currentState': 'operational',
                    'maintenanceNotificationsEnabled': True,
                    'notify': tracked.get(
                        'notify', {'incrementalUpdates': False, 'severity': 'all'}
                    ),
                    'providerId': provider_id,
                    'trackedComponentIds': tracked.get('trackedComponentIds') or None,
                }
            },
            'friendlyName': provider['name'],
            'id': self._next_id,
            'status': 'UP',
            'type': 'THIRD_PARTY_SERVICE',
            'url': provider['statusPageUrl'],
        }
        self._next_id += 1
        self.monitors.append(monitor)
        return 201, copy.deepcopy(monitor)

    def _patch_monitors(self, rest, query, body):
        monitor = self._find(rest[0])
        if monitor is None:
            return 404, {'message': 'Monitor not found'}
        if set(body) - {'assignedAlertContacts', 'config'}:
            return 400, {'message': ['THIRD_PARTY_SERVICE does not accept more']}
        config = monitor['config']['thirdPartyService']
        tracked = (body.get('config') or {}).get('thirdPartyService') or {}
        error = self._check_config(
            config['providerId'],
            tracked,
            ('maintenanceNotificationsEnabled', 'notify', 'trackedComponentIds'),
        )
        if error:
            return error
        if 'trackedComponentIds' in tracked:
            config['trackedComponentIds'] = tracked['trackedComponentIds'] or None
        for key in ('maintenanceNotificationsEnabled', 'notify'):
            if key in tracked:
                config[key] = tracked[key]
        if 'assignedAlertContacts' in body:
            monitor['assignedAlertContacts'] = body['assignedAlertContacts']
        return 200, copy.deepcopy(monitor)

    def _delete_monitors(self, rest, query, body):
        monitor = self._find(rest[0])
        if monitor is None:
            return 404, {'message': 'Monitor not found'}
        self.monitors.remove(monitor)
        return 200, None


def _contact(contact_id, threshold=0, recurrence=0):
    return {
        'alertContactId': contact_id,
        'recurrence': recurrence,
        'threshold': threshold,
    }


class _Base(unittest.TestCase):
    def setUp(self):
        self.api = _FakeUptimeRobot()
        self.cache_dir = tempfile.mkdtemp(prefix='lfops_uptimerobot_provider_')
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

    def _args(self, **kwargs):
        args = {'api_key': API_KEY}
        args.update(kwargs)
        return args

    def _run(self, check_mode=False, **kwargs):
        args = self._args(**kwargs)
        if check_mode:
            args['_ansible_check_mode'] = True
        ansible_harness.set_module_args(args)
        try:
            mod.main()
        except ansible_harness.AnsibleExitJson as exc:
            return exc.args[0]
        raise AssertionError('module did not call exit_json')

    def _fail(self, **kwargs):
        ansible_harness.set_module_args(self._args(**kwargs))
        with self.assertRaises(ansible_harness.AnsibleFailJson) as ctx:
            mod.main()
        return ctx.exception.args[0]

    def _tracked(self, name='Exoscale'):
        for monitor in self.api.monitors:
            if monitor['friendlyName'] == name:
                return monitor['config']['thirdPartyService']
        raise AssertionError(f'{name} is not tracked')


class TestCreate(_Base):
    def test_whole_provider_with_contacts(self):
        result = self._run(
            name='GitHub',
            severity='major',
            alert_contacts=['monitoring@example.com'],
            alert_threshold=1,
        )
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'create')
        writes = self.api.v3_writes()
        self.assertEqual(len(writes), 1)
        self.assertEqual(
            writes[0],
            (
                'POST',
                'monitors',
                {
                    'assignedAlertContacts': [_contact(7068316, threshold=1)],
                    'config': {
                        'thirdPartyService': {
                            'notify': {
                                'incrementalUpdates': False,
                                'severity': 'major',
                            },
                            'providerId': 2,
                        }
                    },
                    'type': 'THIRD_PARTY_SERVICE',
                },
            ),
        )
        self.assertEqual(result['provider']['name'], 'GitHub')
        self.assertEqual(result['provider']['severity'], 'major')
        self.assertEqual(result['provider']['components'], [])

    def test_without_contacts_does_not_inherit_the_account_default(self):
        self._run(name='GitHub')
        body = self.api.v3_writes()[0][2]
        self.assertEqual(body['assignedAlertContacts'], [])
        self.assertNotIn('notify', body['config']['thirdPartyService'])

    def test_name_is_matched_case_insensitively_and_exactly(self):
        result = self._run(name='github')
        self.assertEqual(result['provider']['name'], 'GitHub')
        self.assertEqual(self._tracked('GitHub')['providerId'], 2)

    def test_components_by_name_path_and_id(self):
        self._run(
            name='Exoscale',
            components=['CH-DK-2 > Compute', 'DNS', 202, '102'],
        )
        self.assertEqual(self._tracked()['trackedComponentIds'], [101, 102, 201, 202])

    def test_parent_stands_for_itself_and_its_children(self):
        self._run(name='Exoscale', components=['Global', 'DE-FRA-1'])
        self.assertEqual(
            self._tracked()['trackedComponentIds'], [100, 101, 102, 300, 301]
        )

    def test_maintenance_notifications_follow_as_an_update(self):
        result = self._run(name='GitHub', maintenance_notifications=False)
        self.assertEqual([w[0] for w in self.api.v3_writes()], ['POST', 'PATCH'])
        self.assertEqual(
            self.api.v3_writes()[1][2],
            {
                'config': {
                    'thirdPartyService': {'maintenanceNotificationsEnabled': False}
                }
            },
        )
        self.assertEqual(result['debug']['operation'], 'create')
        self.assertFalse(result['provider']['maintenance_notifications'])

    def test_check_mode_writes_nothing(self):
        result = self._run(
            check_mode=True, name='Exoscale', components=['CH-DK-2'], severity='major'
        )
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'create (check_mode)')
        self.assertEqual(self.api.v3_writes(), [])
        self.assertEqual(
            result['diff']['after']['components'],
            ['CH-DK-2', 'CH-DK-2 > Compute', 'CH-DK-2 > Object Storage SOS'],
        )
        self.assertEqual(result['provider']['severity'], 'major')
        self.assertTrue(result['provider']['maintenance_notifications'])


class TestUpdate(_Base):
    def setUp(self):
        super().setUp()
        self._run(
            name='Exoscale',
            components=['CH-DK-2 > Compute', 'Global'],
            severity='major',
            alert_contacts=['monitoring@example.com', 'ops@example.com'],
        )
        self.api.calls = []

    def test_rerun_is_idempotent(self):
        result = self._run(
            name='Exoscale',
            components=['Global', 'CH-DK-2 > Compute'],
            severity='major',
            incremental_updates=False,
            maintenance_notifications=True,
            alert_contacts=['ops@example.com', 'monitoring@example.com'],
        )
        self.assertFalse(result['changed'])
        self.assertEqual(result['debug']['reason'], 'no diff')
        self.assertEqual(self.api.v3_writes(), [])

    def test_stored_component_order_and_duplicates_do_not_count(self):
        self._tracked()['trackedComponentIds'] = [201, 102, 100, 101, 201]
        result = self._run(name='Exoscale', components=['CH-DK-2 > Compute', 'Global'])
        self.assertFalse(result['changed'])

    def test_omitted_settings_are_left_untouched(self):
        result = self._run(name='Exoscale')
        self.assertFalse(result['changed'])
        self.assertEqual(self.api.v3_writes(), [])
        self.assertEqual(len(result['provider']['alert_contacts']), 2)

    def test_severity_change_sends_notify_complete(self):
        self._tracked()['notify']['incrementalUpdates'] = True
        result = self._run(name='Exoscale', severity='all')
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['diff_fields'], ['severity'])
        self.assertEqual(
            self.api.v3_writes(),
            [
                (
                    'PATCH',
                    f'monitors/{result["provider"]["id"]}',
                    {
                        'config': {
                            'thirdPartyService': {
                                'notify': {
                                    'incrementalUpdates': True,
                                    'severity': 'all',
                                }
                            }
                        }
                    },
                )
            ],
        )
        self.assertEqual(result['diff']['before'], {'severity': 'major'})
        self.assertEqual(result['diff']['after'], {'severity': 'all'})

    def test_components_change_shows_names_in_the_diff(self):
        result = self._run(name='Exoscale', components=['DNS'])
        self.assertEqual(self._tracked()['trackedComponentIds'], [101])
        self.assertEqual(
            result['diff']['before']['components'],
            ['CH-DK-2 > Compute', 'Global', 'Global > DNS', 'Global > Portal'],
        )
        self.assertEqual(result['diff']['after']['components'], ['Global > DNS'])

    def test_empty_component_list_tracks_the_whole_provider(self):
        result = self._run(name='Exoscale', components=[])
        self.assertTrue(result['changed'])
        self.assertIsNone(self._tracked()['trackedComponentIds'])
        self.assertEqual(result['diff']['after']['components'], 'all')
        self.api.calls = []
        self.assertFalse(self._run(name='Exoscale', components=[])['changed'])
        self.assertEqual(self.api.v3_writes(), [])

    def test_alert_contacts_change(self):
        result = self._run(
            name='Exoscale', alert_contacts=['ops@example.com'], alert_threshold=5
        )
        self.assertEqual(result['debug']['diff_fields'], ['alert_contacts'])
        self.assertEqual(
            self.api.v3_writes()[0][2],
            {'assignedAlertContacts': [_contact(7068317, threshold=5)]},
        )

    def test_empty_alert_contact_list_removes_all(self):
        result = self._run(name='Exoscale', alert_contacts=[])
        self.assertTrue(result['changed'])
        self.assertEqual(result['provider']['alert_contacts'], [])

    def test_check_mode_writes_nothing(self):
        result = self._run(check_mode=True, name='Exoscale', severity='none')
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'update (check_mode)')
        self.assertEqual(self.api.v3_writes(), [])
        self.assertEqual(result['provider']['severity'], 'none')
        self.assertEqual(self._tracked()['notify']['severity'], 'major')


class TestAbsent(_Base):
    def test_delete(self):
        self._run(name='GitHub')
        self.api.calls = []
        result = self._run(name='GitHub', state='absent')
        self.assertTrue(result['changed'])
        self.assertEqual(result['debug']['operation'], 'delete')
        self.assertEqual(self.api.monitors, [])
        self.assertEqual(result['provider']['name'], 'GitHub')

    def test_delete_in_check_mode_writes_nothing(self):
        self._run(name='GitHub')
        self.api.calls = []
        result = self._run(check_mode=True, name='GitHub', state='absent')
        self.assertTrue(result['changed'])
        self.assertEqual(self.api.v3_writes(), [])
        self.assertEqual(len(self.api.monitors), 1)

    def test_not_tracked_is_noop(self):
        result = self._run(name='GitHub', state='absent')
        self.assertFalse(result['changed'])
        self.assertEqual(result['debug']['reason'], 'provider not tracked')
        self.assertEqual(result['provider'], {})

    def test_monitor_that_is_only_still_listed_is_noop(self):
        self._run(name='GitHub')
        self.api.stale = [self.api.monitors.pop()]
        self.api.calls = []
        result = self._run(name='GitHub', state='absent')
        self.assertFalse(result['changed'])
        self.assertEqual(self.api.v3_writes(), [])

    def test_other_provider_of_a_similar_name_is_not_touched(self):
        self._run(name='GitHub Enterprise Cloud - EU')
        result = self._run(name='GitHub', state='absent')
        self.assertFalse(result['changed'])
        self.assertEqual(len(self.api.monitors), 1)


class TestErrors(_Base):
    def test_unknown_provider_lists_close_matches(self):
        result = self._fail(name='GitHu')
        self.assertIn("no provider named 'GitHu'", result['msg'])
        self.assertIn('GitHub, GitHub Enterprise Cloud - EU', result['msg'])
        self.assertEqual(self.api.v3_writes(), [])

    def test_unknown_component_lists_the_top_level(self):
        result = self._fail(name='Exoscale', components=['CH-GVA-2'])
        self.assertIn("has no component 'CH-GVA-2'", result['msg'])
        self.assertIn('CH-DK-2, DE-FRA-1, Global', result['msg'])
        self.assertEqual(self.api.v3_writes(), [])

    def test_ambiguous_component_asks_for_the_parent(self):
        result = self._fail(name='Exoscale', components=['Compute'])
        self.assertIn("more than one component 'Compute'", result['msg'])
        self.assertIn("'CH-DK-2 > Compute', 'DE-FRA-1 > Compute'", result['msg'])

    def test_unknown_component_id(self):
        result = self._fail(name='Exoscale', components=[999])
        self.assertIn('no component with the ID 999', result['msg'])

    def test_unknown_alert_contact(self):
        result = self._fail(name='GitHub', alert_contacts=['nobody@example.com'])
        self.assertIn("'nobody@example.com' not found", result['msg'])
        self.assertEqual(self.api.v3_writes(), [])

    def test_api_error_on_create_is_reported(self):
        self.api.failures[('POST', 'monitors')] = 500
        result = self._fail(name='GitHub')
        self.assertIn("Could not start tracking 'GitHub'", result['msg'])
        self.assertIn('Internal Server Error', result['msg'])

    def test_api_error_on_search_is_reported(self):
        self.api.failures[('GET', 'third-party-providers')] = 500
        result = self._fail(name='GitHub')
        self.assertIn('Could not search the provider catalog', result['msg'])


class TestResolveComponents(unittest.TestCase):
    def test_full_path_and_partial_path(self):
        tree = [
            {
                'id': 1,
                'name': 'Europe',
                'children': [
                    {
                        'id': 2,
                        'name': 'Switzerland',
                        'children': [{'id': 3, 'name': 'Zurich', 'children': []}],
                    }
                ],
            }
        ]
        self.assertEqual(mod._resolve_components(tree, ['Switzerland > Zurich']), [3])
        self.assertEqual(
            mod._resolve_components(tree, ['Europe > Switzerland > Zurich']), [3]
        )
        self.assertEqual(mod._resolve_components(tree, ['Europe']), [1, 2, 3])

    def test_a_name_that_contains_the_separator_wins_over_the_path(self):
        tree = [
            {'id': 1, 'name': 'A > B', 'children': []},
            {'id': 2, 'name': 'A', 'children': [{'id': 3, 'name': 'B'}]},
        ]
        self.assertEqual(mod._resolve_components(tree, ['A > B']), [1])

    def test_rejects_other_types(self):
        with self.assertRaises(ValueError):
            mod._resolve_components(_EXOSCALE_TREE, [{'name': 'Global'}])
        with self.assertRaises(ValueError):
            mod._resolve_components(_EXOSCALE_TREE, [True])


if __name__ == '__main__':
    unittest.main()
