#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for the bitwarden module_util.

The util runs on the Ansible controller (it is imported by the
bitwarden_item lookup) and, via AnsiballZ, on the managed node for the
bitwarden_item module. All network access funnels through
ansible.module_utils.urls.open_url, which the tests mock; no real
Bitwarden server or cache file is touched.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import contextlib
import functools
import http.server
import importlib.util
import io
import json
import multiprocessing
import os
import queue
import shutil
import socketserver
import tempfile
import threading
import time
import unittest
import unittest.mock
from urllib.error import HTTPError

_MODULE_PATH = os.path.join(
    os.path.dirname(__file__),
    '..',
    '..',
    '..',
    '..',
    'plugins',
    'module_utils',
    'bitwarden.py',
)
_spec = importlib.util.spec_from_file_location('bitwarden', _MODULE_PATH)
bitwarden = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bitwarden)


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return json.dumps(self._payload).encode('utf-8')


def _make_bitwarden(tmp_path='/nonexistent/lfops_bw_test_cache.json'):
    """Instantiate Bitwarden without touching a real cache file.

    Pointing CACHE_FILE at a missing path makes _load_cache start fresh,
    and the constructor performs no network I/O.
    """
    bitwarden.CACHE_FILE = tmp_path
    return bitwarden.Bitwarden()


class TestDisplayFallback(unittest.TestCase):
    """The module falls back to a no-op display where Ansible's cannot be loaded."""

    def _load_with_failing_display_import(self, exception):
        real_import = __import__

        def _import(name, *args, **kwargs):
            if name == 'ansible.utils.display':
                raise exception
            return real_import(name, *args, **kwargs)

        spec = importlib.util.spec_from_file_location(
            'bitwarden_fallback', _MODULE_PATH
        )
        module = importlib.util.module_from_spec(spec)
        with unittest.mock.patch('builtins.__import__', _import):
            spec.loader.exec_module(module)
        return module

    def test_import_error_falls_back(self):
        # AnsiballZ on a managed node without the controller's ansible package
        module = self._load_with_failing_display_import(ImportError('no display'))
        self.assertEqual(type(module.display).__name__, '_NoopDisplay')

    def test_other_error_falls_back(self):
        # Mitogen: the import is served, but ansible.constants cannot find base.yml
        module = self._load_with_failing_display_import(
            RuntimeError('Missing base YAML definition file (bad install?)')
        )
        self.assertEqual(type(module.display).__name__, '_NoopDisplay')


class TestGenerate(unittest.TestCase):
    def test_length_and_charset(self):
        bw = _make_bitwarden()
        result = bw.generate(password_length=32, password_choice='abc')
        self.assertEqual(len(result), 32)
        self.assertTrue(set(result).issubset(set('abc')))

    def test_rejects_non_positive_length(self):
        bw = _make_bitwarden()
        with self.assertRaises(ValueError):
            bw.generate(password_length=0)

    def test_hex_requires_even_length(self):
        bw = _make_bitwarden()
        with self.assertRaises(ValueError):
            bw.generate(password_length=3, password_choice='0123456789abcdef')
        # even length is fine
        self.assertEqual(
            len(bw.generate(password_length=4, password_choice='0123456789abcdef')), 4
        )


class TestGetPrettyName(unittest.TestCase):
    def test_explicit_name_wins(self):
        self.assertEqual(
            bitwarden.Bitwarden.get_pretty_name('myname', 'host', 'purpose'), 'myname'
        )

    def test_hostname_only(self):
        self.assertEqual(
            bitwarden.Bitwarden.get_pretty_name('', hostname='app4711'), 'app4711'
        )

    def test_hostname_and_purpose(self):
        self.assertEqual(
            bitwarden.Bitwarden.get_pretty_name(
                '', hostname='app4711', purpose='MariaDB'
            ),
            'app4711 - MariaDB',
        )


class TestApiCall(unittest.TestCase):
    def setUp(self):
        self.bw = _make_bitwarden()
        self._orig_open_url = bitwarden.open_url

    def tearDown(self):
        bitwarden.open_url = self._orig_open_url

    def test_success_returns_result(self):
        bitwarden.open_url = lambda *_a, **_k: _FakeResponse(
            {'success': True, 'data': {'x': 1}}
        )
        result = self.bw._api_call('status')
        self.assertEqual(result, {'success': True, 'data': {'x': 1}})

    def test_unsuccessful_payload_raises(self):
        bitwarden.open_url = lambda *_a, **_k: _FakeResponse(
            {'success': False, 'data': 'nope'}
        )
        with self.assertRaises(bitwarden.BitwardenException):
            self.bw._api_call('status')

    def test_http_error_raises_bitwarden_exception(self):
        def _raise(*_a, **_k):
            raise HTTPError(
                'http://127.0.0.1:8087/status', 500, 'err', {}, io.BytesIO(b'')
            )

        bitwarden.open_url = _raise
        with self.assertRaises(bitwarden.BitwardenException):
            self.bw._api_call('status')

    def test_invalid_json_raises_bitwarden_exception(self):
        class _BadResponse:
            def read(self):
                return b'not json'

        bitwarden.open_url = lambda *_a, **_k: _BadResponse()
        with self.assertRaises(bitwarden.BitwardenException):
            self.bw._api_call('status')


class TestUnixSocket(unittest.TestCase):
    """With `unix_socket`, the client reaches `bw serve` through that socket."""

    def setUp(self):
        # short path: a socket path is limited to about 108 characters
        self._tmp_dir = tempfile.mkdtemp(prefix='lfbw')
        self.addCleanup(shutil.rmtree, self._tmp_dir)
        self.socket_path = os.path.join(self._tmp_dir, 'bw.sock')
        self.host_headers = host_headers = []

        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                host_headers.append(self.headers.get('Host'))
                if self.path == '/forbidden':
                    # what `bw serve` answers to a Host header it does not accept
                    self.send_response(403)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                body = json.dumps(
                    {'success': True, 'data': {'template': {'status': 'unlocked'}}}
                ).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self._server = socketserver.UnixStreamServer(self.socket_path, _Handler)
        thread = threading.Thread(target=self._server.serve_forever)
        thread.daemon = True
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self._server.server_close)
        self.addCleanup(self._server.shutdown)

    def _make(self, unix_socket):
        bitwarden.CACHE_FILE = '/nonexistent/lfops_bw_test_cache.json'
        return bitwarden.Bitwarden(unix_socket=unix_socket)

    def test_status_is_read_through_the_socket(self):
        self.assertEqual(self._make(self.socket_path).status, 'unlocked')

    def test_host_header_is_one_bw_serve_accepts(self):
        # `bw serve` answers 403 to any other Host header
        _ = self._make(self.socket_path).status
        self.assertEqual(self.host_headers, ['127.0.0.1:8087'])

    def test_missing_socket_raises_and_names_the_socket(self):
        missing = os.path.join(self._tmp_dir, 'missing.sock')
        with self.assertRaises(bitwarden.BitwardenException) as ctx:
            _ = self._make(missing).status
        self.assertIn(missing, str(ctx.exception))

    def test_http_error_names_the_socket(self):
        # the URL in the message is not where the request went
        with self.assertRaises(bitwarden.BitwardenException) as ctx:
            self._make(self.socket_path)._api_call('forbidden')
        self.assertIn(f'via unix://{self.socket_path}', str(ctx.exception))

    def test_not_unlocked_message_names_the_socket(self):
        message = self._make(self.socket_path).get_not_unlocked_message('locked')
        self.assertIn(f'unix://{self.socket_path}', message)
        self.assertNotIn('127.0.0.1', message)

    def test_empty_socket_means_tcp(self):
        # an environment variable set to nothing must not select a socket
        message = self._make('').get_not_unlocked_message('locked')
        self.assertIn('http://127.0.0.1:8087', message)


class TestStatus(unittest.TestCase):
    def setUp(self):
        self.bw = _make_bitwarden()
        self._orig_open_url = bitwarden.open_url

    def tearDown(self):
        bitwarden.open_url = self._orig_open_url

    def _serve_status(self, status):
        bitwarden.open_url = lambda *_a, **_k: _FakeResponse(
            {
                'success': True,
                'data': {'object': 'template', 'template': {'status': status}},
            }
        )

    def test_status_is_passed_through(self):
        # the complete set of values bw reports, see the status property
        for status in ('unauthenticated', 'locked', 'unlocked'):
            with self.subTest(status=status):
                self._serve_status(status)
                self.assertEqual(self.bw.status, status)

    def test_not_unlocked_message_names_endpoint_and_status(self):
        message = self.bw.get_not_unlocked_message('locked')
        self.assertIn('http://127.0.0.1:8087', message)
        self.assertIn('"locked"', message)
        self.assertIn('bw serve', message)

    def test_not_unlocked_message_has_no_trailing_period(self):
        # AnsibleError appends ". <original message>" when it wraps an exception,
        # so a trailing period would show up doubled in the playbook output
        self.assertFalse(self.bw.get_not_unlocked_message('locked').endswith('.'))


class TestGetItems(unittest.TestCase):
    def setUp(self):
        self.bw = _make_bitwarden()
        # seed the in-memory cache directly; get_items only reads it
        self.bw._cache = {
            'items': [
                {
                    'type': 1,
                    'name': 'host - db',
                    'login': {'username': 'dba'},
                    'folderId': None,
                    'collectionIds': [],
                    'organizationId': None,
                },
                {
                    'type': 2,
                    'name': 'host - db',
                    'login': {'username': 'dba'},
                },  # non-login, skipped
                {
                    'type': 1,
                    'name': 'other',
                    'login': {'username': 'dba'},
                    'folderId': None,
                    'collectionIds': [],
                    'organizationId': None,
                },
                {
                    # bw 2026.10.0 omits an unset username instead of returning null
                    'type': 1,
                    'name': 'host - web',
                    'login': {'password': 'linuxfabrik'},
                    'folderId': None,
                    'collectionIds': [],
                    'organizationId': None,
                },
            ],
        }

    def test_matches_login_item_by_name_and_username(self):
        matches = self.bw.get_items('host - db', username='dba')
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]['name'], 'host - db')

    def test_skips_non_login_items(self):
        # the type=2 entry shares name+username but must not match
        matches = self.bw.get_items('host - db', username='dba')
        self.assertTrue(all(item.get('type') == 1 for item in matches))

    def test_no_match_returns_empty(self):
        self.assertEqual(self.bw.get_items('does-not-exist', username='dba'), [])

    def test_omitted_username_matches_no_username(self):
        matches = self.bw.get_items('host - web')
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]['name'], 'host - web')

    def test_omitted_username_does_not_match_a_username(self):
        self.assertEqual(self.bw.get_items('host - web', username='dba'), [])


class TestGetItemsElsewhere(unittest.TestCase):
    def setUp(self):
        self.bw = _make_bitwarden()
        self.item = {
            'id': 'abc',
            'type': 1,
            'name': 'host - db',
            'login': {'username': 'dba', 'password': 'linuxfabrik'},
            'folderId': None,
            'collectionIds': ['c1'],
            'organizationId': 'o1',
        }
        self.bw._cache = {'items': [self.item]}

    def test_finds_the_item_in_another_collection(self):
        self.assertEqual(self.bw.get_items('host - db', 'dba', None, 'c2', 'o1'), [])
        self.assertEqual(
            self.bw.get_items_elsewhere('host - db', 'dba', 'o1'), [self.item]
        )

    def test_other_name_username_or_organization_does_not_match(self):
        for args in (
            ('host - web', 'dba', 'o1'),
            ('host - db', 'root', 'o1'),
            ('host - db', None, 'o1'),
            ('host - db', 'dba', 'o2'),
            ('host - db', 'dba', None),
        ):
            with self.subTest(args=args):
                self.assertEqual(self.bw.get_items_elsewhere(*args), [])

    def test_empty_and_omitted_username_match(self):
        del self.item['login']['username']
        for username in (None, '', ' '):
            with self.subTest(username=username):
                self.assertEqual(
                    self.bw.get_items_elsewhere('host - db', username, 'o1'),
                    [self.item],
                )

    def test_message_names_both_places_but_no_password(self):
        message = self.bw.get_elsewhere_message(
            'host - db', 'dba', None, 'c2', [self.item]
        )
        for expected in ('host - db', 'dba', 'c2', 'c1', 'abc'):
            self.assertIn(expected, message)
        self.assertNotIn('linuxfabrik', message)


class TestIsCollectionMissing(unittest.TestCase):
    def test_only_an_organization_needs_a_collection(self):
        for organization_id, collection_id, missing in (
            ('o1', None, True),
            ('o1', '', True),
            ('o1', ' ', True),
            ('o1', 'c1', False),
            (None, None, False),
            ('', None, False),
        ):
            with self.subTest(organization=organization_id, collection=collection_id):
                self.assertIs(
                    bitwarden.Bitwarden.is_collection_missing(
                        organization_id, collection_id
                    ),
                    missing,
                )


class TestGetTemplateItem(unittest.TestCase):
    def setUp(self):
        self.bw = _make_bitwarden()
        # seed the template so no API call is made
        self.bw._cache['templates']['item'] = {'type': 1, 'name': 'Item name'}

    def test_collection_id_becomes_a_list(self):
        # `bw` returns collectionIds as a list; a plain string would make the
        # module see a change on every run
        item = self.bw.get_template_item('host - db', collection_id='c1')
        self.assertEqual(item['collectionIds'], ['c1'])

    def test_no_collection_id_gives_an_empty_list(self):
        item = self.bw.get_template_item('host - db')
        self.assertEqual(item['collectionIds'], [])


_LOGIN_ITEM = {
    'id': 'abc',
    'type': 1,
    'name': 'host - db',
    'login': {'username': 'dba', 'password': 'linuxfabrik'},
    'folderId': None,
    'collectionIds': [],
    'organizationId': None,
}


def _serve_in_order(*payloads):
    """Fake open_url that answers each call with the next payload.

    A payload that is an exception instance is raised instead.
    """
    remaining = list(payloads)
    calls = []

    def _open_url(url, *args, **kwargs):
        calls.append(url)
        payload = remaining.pop(0)
        if isinstance(payload, Exception):
            raise payload
        return _FakeResponse(payload)

    return _open_url, calls


def _items(*items):
    return {'success': True, 'data': {'object': 'list', 'data': list(items)}}


_SYNCED = {'success': True, 'data': {'object': 'message', 'title': 'Syncing complete.'}}


class TestEmptyListIsNotTrusted(unittest.TestCase):
    """bw serve briefly reports an empty vault right after a sync (#23283)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.bw = _make_bitwarden(os.path.join(self._tmp.name, 'cache.json'))
        self._orig_open_url = bitwarden.open_url

    def tearDown(self):
        bitwarden.open_url = self._orig_open_url
        self._tmp.cleanup()

    def test_empty_list_is_asked_again(self):
        bitwarden.open_url, calls = _serve_in_order(
            _items(), _items(), _items(_LOGIN_ITEM)
        )
        self.assertEqual(self.bw._list_items(delay=0), [_LOGIN_ITEM])
        self.assertEqual(len(calls), 3)

    def test_non_empty_list_is_not_asked_again(self):
        bitwarden.open_url, calls = _serve_in_order(_items(_LOGIN_ITEM))
        self.assertEqual(self.bw._list_items(delay=0), [_LOGIN_ITEM])
        self.assertEqual(len(calls), 1)

    def test_persistently_empty_list_raises(self):
        bitwarden.open_url, calls = _serve_in_order(*[_items()] * 3)
        with self.assertRaises(bitwarden.BitwardenException) as ctx:
            self.bw._list_items(retries=2, delay=0)
        self.assertEqual(len(calls), 3)
        self.assertIn('23283', str(ctx.exception))
        # AnsibleError appends ". <original message>", see TestStatus
        self.assertFalse(str(ctx.exception).endswith('.'))

    def test_sync_does_not_cache_an_empty_list(self):
        bitwarden.open_url, _calls = _serve_in_order(
            _SYNCED, _items(), _items(_LOGIN_ITEM)
        )
        # no real delay between the attempts
        self.bw._list_items = functools.partial(
            bitwarden.Bitwarden._list_items, self.bw, delay=0
        )
        self.bw.sync(force=True)
        self.assertEqual(self.bw.get_items('host - db', username='dba'), [_LOGIN_ITEM])

    def test_item_by_id_is_asked_again(self):
        self.bw._cache['items'] = []
        bitwarden.open_url, calls = _serve_in_order(
            HTTPError('http://127.0.0.1:8087/object/item/abc', 400, 'Bad', {}, None),
            {'success': True, 'data': _LOGIN_ITEM},
        )
        self.assertEqual(self.bw.get_item_by_id('abc', delay=0), _LOGIN_ITEM)
        self.assertEqual(len(calls), 2)

    def test_unknown_item_by_id_still_raises(self):
        self.bw._cache['items'] = []
        bitwarden.open_url, calls = _serve_in_order(
            *[{'success': False, 'data': 'Not found.'}] * 3
        )
        with self.assertRaises(bitwarden.BitwardenException):
            self.bw.get_item_by_id('abc', retries=2, delay=0)
        self.assertEqual(len(calls), 3)


_SYNC_BAD_REQUEST = HTTPError(
    'http://127.0.0.1:8087/sync', 400, 'Bad Request', {}, None
)


class TestSyncIsRetried(unittest.TestCase):
    """bw serve occasionally fails a sync with HTTP 400 or a timeout, then recovers."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.bw = _make_bitwarden(os.path.join(self._tmp.name, 'cache.json'))
        self._orig_open_url = bitwarden.open_url
        self._sleep = unittest.mock.patch.object(bitwarden.time, 'sleep')
        self.sleep = self._sleep.start()

    def tearDown(self):
        self._sleep.stop()
        bitwarden.open_url = self._orig_open_url
        self._tmp.cleanup()

    def test_bad_request_is_retried(self):
        bitwarden.open_url, calls = _serve_in_order(
            _SYNC_BAD_REQUEST, _SYNCED, _items(_LOGIN_ITEM)
        )
        self.bw.sync(force=True)
        self.assertEqual(len(calls), 3)
        self.assertEqual(self.sleep.call_args_list, [unittest.mock.call(10)])
        self.assertEqual(self.bw.get_items('host - db', username='dba'), [_LOGIN_ITEM])

    def test_timeout_is_retried(self):
        bitwarden.open_url, calls = _serve_in_order(
            _SYNCED, TimeoutError('timed out'), _SYNCED, _items(_LOGIN_ITEM)
        )
        self.bw.sync(force=True)
        self.assertEqual(len(calls), 4)
        self.assertEqual(self.sleep.call_args_list, [unittest.mock.call(10)])

    def test_last_error_aborts(self):
        bitwarden.open_url, calls = _serve_in_order(*[_SYNC_BAD_REQUEST] * 4)
        with self.assertRaises(bitwarden.BitwardenException) as ctx:
            self.bw.sync(force=True)
        self.assertEqual(len(calls), 4)
        self.assertEqual([c[0][0] for c in self.sleep.call_args_list], [10, 30, 60])
        self.assertIn('400', str(ctx.exception))
        # a failed sync leaves the cache as it was
        self.assertEqual(self.bw._cache['sync_timestamp'], 0)


class TestSyncOncePerRun(unittest.TestCase):
    """Listing all items is slow, so the lookup syncs once per Ansible run."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.bw = _make_bitwarden(os.path.join(self._tmp.name, 'cache.json'))
        self._orig_open_url = bitwarden.open_url

    def tearDown(self):
        bitwarden.open_url = self._orig_open_url
        self._tmp.cleanup()

    def test_second_sync_of_a_run_is_skipped(self):
        bitwarden.open_url, calls = _serve_in_order(_SYNCED, _items(_LOGIN_ITEM))
        self.assertTrue(self.bw.sync(run_id='4242:1'))
        # well past the interval, which does not apply with a run ID
        self.bw._cache['sync_timestamp'] -= 3600
        self.assertFalse(self.bw.sync(run_id='4242:1'))
        self.assertEqual(len(calls), 2)

    def test_next_run_syncs_again(self):
        bitwarden.open_url, calls = _serve_in_order(
            _SYNCED, _items(_LOGIN_ITEM), _SYNCED, _items(_LOGIN_ITEM)
        )
        self.bw.sync(run_id='4242:1')
        self.assertTrue(self.bw.sync(run_id='4343:2'))
        self.assertEqual(len(calls), 4)

    def test_runs_in_parallel_sync_once_each(self):
        # two playbooks at once on one controller: their lookups take turns
        bitwarden.open_url, calls = _serve_in_order(
            _SYNCED, _items(_LOGIN_ITEM), _SYNCED, _items(_LOGIN_ITEM)
        )
        synced = [self.bw.sync(run_id=run_id) for run_id in ('4242:1', '4343:2') * 5]
        self.assertEqual(synced, [True, True] + [False] * 8)
        self.assertEqual(len(calls), 4)

    def test_the_next_process_of_a_parallel_run_does_not_sync_again(self):
        # each lookup is a Bitwarden() of its own, so the runs have to be in the file
        bitwarden.open_url, calls = _serve_in_order(
            _SYNCED, _items(_LOGIN_ITEM), _SYNCED, _items(_LOGIN_ITEM)
        )
        self.bw.sync(run_id='4242:1')
        self.bw.sync(run_id='4343:2')
        other = _make_bitwarden(bitwarden.CACHE_FILE)
        self.assertFalse(other.sync(run_id='4242:1'))
        self.assertFalse(other.sync(run_id='4343:2'))
        self.assertEqual(len(calls), 4)

    def test_sync_without_run_id_leaves_the_runs_synced(self):
        # the module syncs without a run ID, for example in a play of its own
        bitwarden.open_url, calls = _serve_in_order(
            _SYNCED, _items(_LOGIN_ITEM), _SYNCED, _items(_LOGIN_ITEM)
        )
        self.bw.sync(run_id='4242:1')
        self.bw._cache['sync_timestamp'] -= 3600
        self.assertTrue(self.bw.sync())
        self.assertFalse(self.bw.sync(run_id='4242:1'))
        self.assertEqual(len(calls), 4)

    def test_forced_sync_leaves_the_other_runs_synced(self):
        bitwarden.open_url, calls = _serve_in_order(*[_SYNCED, _items(_LOGIN_ITEM)] * 3)
        self.bw.sync(run_id='4242:1')
        self.bw.sync(run_id='4343:2')
        self.assertTrue(self.bw.sync(force=True, run_id='4343:2'))
        self.assertFalse(self.bw.sync(run_id='4242:1'))
        self.assertEqual(len(calls), 6)

    def test_remembered_runs_are_capped(self):
        runs = bitwarden.MAX_RUN_IDS + 1
        bitwarden.open_url, calls = _serve_in_order(
            *[_SYNCED, _items(_LOGIN_ITEM)] * (runs + 1)
        )
        for number in range(runs):
            self.bw.sync(run_id=f'{number}:1')
        self.assertEqual(len(self.bw._cache['sync_run_ids']), bitwarden.MAX_RUN_IDS)
        # the newest run is still known, the oldest one syncs once more
        self.assertFalse(self.bw.sync(run_id=f'{runs - 1}:1'))
        self.assertTrue(self.bw.sync(run_id='0:1'))
        self.assertFalse(self.bw.sync(run_id='0:1'))
        self.assertEqual(len(calls), 2 * (runs + 1))

    def test_cache_of_the_single_run_format_is_read(self):
        # written by the code that remembered one run only
        with open(bitwarden.CACHE_FILE, 'w') as f:
            json.dump(
                {
                    'version': bitwarden.CACHE_VERSION,
                    'sync_timestamp': time.time(),
                    'sync_run_id': '4242:1',
                    'unlocked_run_id': '4242:1',
                    'items': [_LOGIN_ITEM],
                    'templates': {},
                },
                f,
            )
        bw = _make_bitwarden(bitwarden.CACHE_FILE)
        bitwarden.open_url, calls = _serve_in_order(_SYNCED, _items(_LOGIN_ITEM))
        self.assertTrue(bw.sync(run_id='4242:1'))
        self.assertFalse(bw.sync(run_id='4242:1'))
        self.assertEqual(len(calls), 2)

    def test_run_ids_that_are_no_list_are_ignored(self):
        self.bw._cache['items'] = [_LOGIN_ITEM]
        self.bw._cache['sync_run_ids'] = '4242:1'
        bitwarden.open_url, calls = _serve_in_order(_SYNCED, _items(_LOGIN_ITEM))
        self.assertTrue(self.bw.sync(run_id='4242:1'))
        self.assertFalse(self.bw.sync(run_id='4242:1'))
        self.assertEqual(len(calls), 2)

    def test_without_run_id_the_interval_applies(self):
        bitwarden.open_url, calls = _serve_in_order(_SYNCED, _items(_LOGIN_ITEM))
        self.bw.sync()
        self.assertFalse(self.bw.sync())
        self.assertEqual(len(calls), 2)

    def test_force_syncs_within_a_run(self):
        bitwarden.open_url, calls = _serve_in_order(
            _SYNCED, _items(_LOGIN_ITEM), _SYNCED, _items(_LOGIN_ITEM)
        )
        self.bw.sync(run_id='4242:1')
        self.assertTrue(self.bw.sync(force=True, run_id='4242:1'))
        self.assertEqual(len(calls), 4)


def _create_if_missing(cache_file, created):
    """Worker for TestMutex: the lookup's search-then-create, run in its own process."""
    bitwarden.CACHE_FILE = cache_file
    bw = bitwarden.Bitwarden()
    with bw.mutex():
        if bw._cache['items'] is None:
            bw._cache['items'] = []
        if not bw.get_items('host - db', username='dba'):
            time.sleep(0.2)  # the time a create takes, the window of the race
            bw._cache['items'].append(_LOGIN_ITEM)
            bw._save_cache()
            created.put(os.getpid())


class TestMutex(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.cache_file = os.path.join(self._tmp.name, 'cache.json')

    def tearDown(self):
        self._tmp.cleanup()

    def test_parallel_processes_create_a_missing_item_once(self):
        # fork, so the children inherit the module loaded by file path above
        ctx = multiprocessing.get_context('fork')
        created = ctx.Queue()
        workers = [
            ctx.Process(target=_create_if_missing, args=(self.cache_file, created))
            for _ in range(8)
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=60)
            self.assertEqual(worker.exitcode, 0)
        creators = []
        with contextlib.suppress(queue.Empty):
            while True:
                creators.append(created.get(timeout=1))
        self.assertEqual(len(creators), 1)

    def test_mutex_times_out_while_another_holder_has_it(self):
        holder = _make_bitwarden(self.cache_file)
        waiter = bitwarden.Bitwarden()

        def _wait_for_the_mutex():
            with waiter.mutex(timeout=0.5):
                pass

        with holder.mutex():
            self.assertRaises(bitwarden.BitwardenException, _wait_for_the_mutex)
        # released, so the next one gets it
        _wait_for_the_mutex()

    def test_mutex_is_released_when_the_body_raises(self):
        # fail_json() in the module leaves the with block through SystemExit
        first = _make_bitwarden(self.cache_file)
        second = bitwarden.Bitwarden()
        with self.assertRaises(SystemExit), first.mutex():
            raise SystemExit(1)
        with second.mutex(timeout=0.5):
            pass

    def test_mutex_reloads_the_cache(self):
        first = _make_bitwarden(self.cache_file)
        second = bitwarden.Bitwarden()
        with first.mutex():
            first._cache['items'] = [_LOGIN_ITEM]
            first._save_cache()
        # `second` loaded the cache before `first` wrote it
        self.assertIsNone(second._cache['items'])
        with second.mutex():
            self.assertEqual(second._cache['items'], [_LOGIN_ITEM])


def _status(status):
    return {
        'success': True,
        'data': {'object': 'template', 'template': {'status': status}},
    }


def _not_unlocked_error(url, message):
    """The HTTP 400 that `bw serve` answers with while it cannot read the vault."""
    return HTTPError(
        url,
        400,
        'Bad Request',
        {},
        io.BytesIO(json.dumps({'success': False, 'message': message}).encode()),
    )


class TestStatusOncePerRun(unittest.TestCase):
    """Each status request makes `bw serve` unlock the vault anew, so ask once per run."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.bw = _make_bitwarden(os.path.join(self._tmp.name, 'cache.json'))
        self._orig_open_url = bitwarden.open_url

    def tearDown(self):
        bitwarden.open_url = self._orig_open_url
        self._tmp.cleanup()

    def test_unlocked_vault_is_asked_once_per_run(self):
        bitwarden.open_url, calls = _serve_in_order(_status('unlocked'))
        self.assertEqual(self.bw.get_status(run_id='1:1'), 'unlocked')
        self.assertEqual(self.bw.get_status(run_id='1:1'), 'unlocked')
        self.assertEqual(len(calls), 1)

    def test_the_next_process_of_the_run_does_not_ask_again(self):
        # Ansible evaluates a lookup in one worker process per host, each with a
        # Bitwarden() of its own, so the answer has to come from the cache file
        bitwarden.open_url, calls = _serve_in_order(_status('unlocked'))
        self.bw.get_status(run_id='1:1')
        other = _make_bitwarden(bitwarden.CACHE_FILE)
        self.assertEqual(other.get_status(run_id='1:1'), 'unlocked')
        self.assertEqual(len(calls), 1)

    def test_another_run_asks_again(self):
        bitwarden.open_url, calls = _serve_in_order(
            _status('unlocked'), _status('locked')
        )
        self.bw.get_status(run_id='1:1')
        self.assertEqual(self.bw.get_status(run_id='2:2'), 'locked')
        self.assertEqual(len(calls), 2)

    def test_runs_in_parallel_ask_once_each(self):
        bitwarden.open_url, calls = _serve_in_order(
            _status('unlocked'), _status('unlocked')
        )
        for run_id in ('1:1', '2:2') * 5:
            self.assertEqual(self.bw.get_status(run_id=run_id), 'unlocked')
        self.assertEqual(len(calls), 2)

    def test_a_vault_that_is_not_unlocked_is_asked_again(self):
        # the operator unlocks it and runs again, which must not need a new run ID
        bitwarden.open_url, calls = _serve_in_order(
            _status('locked'), _status('unlocked')
        )
        self.assertEqual(self.bw.get_status(run_id='1:1'), 'locked')
        self.assertEqual(self.bw.get_status(run_id='1:1'), 'unlocked')
        self.assertEqual(len(calls), 2)

    def test_without_a_run_id_every_call_asks(self):
        bitwarden.open_url, calls = _serve_in_order(
            _status('unlocked'), _status('unlocked')
        )
        self.bw.get_status()
        self.bw.get_status()
        self.assertEqual(len(calls), 2)


class TestVaultLockedDuringTheRun(unittest.TestCase):
    """A vault locked after the status check fails with the advice of the status check."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.bw = _make_bitwarden(os.path.join(self._tmp.name, 'cache.json'))
        self._orig_open_url = bitwarden.open_url
        self._sleep = unittest.mock.patch.object(bitwarden.time, 'sleep')
        self.sleep = self._sleep.start()

    def tearDown(self):
        self._sleep.stop()
        bitwarden.open_url = self._orig_open_url
        self._tmp.cleanup()

    def test_messages_map_to_the_status(self):
        for message, status in (
            ('Vault is locked.', 'locked'),
            ('You are not logged in.', 'unauthenticated'),
        ):
            with self.subTest(message=message):
                bitwarden.open_url, _ = _serve_in_order(
                    _not_unlocked_error(
                        'http://127.0.0.1:8087/list/object/items', message
                    )
                )
                with self.assertRaises(bitwarden.BitwardenNotUnlockedException) as ctx:
                    self.bw._api_call('list/object/items')
                self.assertIn(f'"{status}"', str(ctx.exception))
                self.assertIn('restart', str(ctx.exception))

    def test_other_bad_requests_stay_generic(self):
        bitwarden.open_url, _ = _serve_in_order(
            _not_unlocked_error('http://127.0.0.1:8087/sync', 'Something else.')
        )
        with self.assertRaises(bitwarden.BitwardenException) as ctx:
            self.bw._api_call('sync', method='POST')
        self.assertNotIsInstance(ctx.exception, bitwarden.BitwardenNotUnlockedException)

    def test_sync_is_not_retried_on_a_locked_vault(self):
        bitwarden.open_url, calls = _serve_in_order(
            _SYNCED,
            _not_unlocked_error(
                'http://127.0.0.1:8087/list/object/items', 'Vault is locked.'
            ),
        )
        with self.assertRaises(bitwarden.BitwardenNotUnlockedException):
            self.bw.sync(force=True)
        self.assertEqual(len(calls), 2)
        self.sleep.assert_not_called()


if __name__ == '__main__':
    unittest.main()
