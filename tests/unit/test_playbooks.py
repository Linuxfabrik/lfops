#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Guard the play-level conventions of the playbooks.

Every play sets `force_handlers: true`. Without it, a failing task drops the
handlers notified so far, and since every later run reports the deployed file
unchanged, the running service never picks up the new config (see
"Playbooks" in docs/developer-guide/playbooks.md).

Files that only import other playbooks contain no play and are skipped.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import glob
import os
import unittest

import yaml

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)


def _plays():
    """Yield (relative path, play) for every play in playbooks/*.yml."""
    for path in sorted(glob.glob(os.path.join(_REPO_ROOT, 'playbooks', '*.yml'))):
        with open(path, 'r') as f:
            entries = yaml.safe_load(f) or []
        for entry in entries:
            if 'hosts' in entry:
                yield os.path.relpath(path, _REPO_ROOT), entry


class TestPlaybooks(unittest.TestCase):
    def test_every_play_forces_handlers(self):
        plays = list(_plays())
        self.assertTrue(plays, 'no plays found')
        missing = [
            f'{path}: {play.get("name", "<unnamed>")}'
            for path, play in plays
            if play.get('force_handlers') is not True
        ]
        self.assertEqual(
            missing,
            [],
            'set `force_handlers: true` on these plays:\n  ' + '\n  '.join(missing),
        )

    def test_every_logged_play_checks_and_updates_aide(self):
        # Every play that changes a managed host, which are those that log to it, stops
        # on a pending AIDE finding before anything changes the host, and has the AIDE
        # database updated after the run.
        def imported(task):
            return (
                task.get('ansible.builtin.import_role', {}).get('tasks_from'),
                task.get('tags'),
            )

        frame = [('log-start.yml', ['always']), ('global-variables.yml', ['always'])]
        checked = 0
        for path, play in _plays():
            pre_tasks = [imported(task) for task in play.get('pre_tasks') or []]
            if frame[0] not in pre_tasks:
                continue
            checked += 1
            post_tasks = [imported(task) for task in play.get('post_tasks') or []]
            with self.subTest(playbook=path):
                # the first task after the frame, which does not touch monitored files
                self.assertEqual(
                    [task for task in pre_tasks if task not in frame][:1],
                    [('aide-check-before-run.yml', ['always'])],
                )
                self.assertEqual(
                    post_tasks[:1],
                    [('aide-update-db-after-run.yml', ['always'])],
                )
        self.assertTrue(checked, 'no play that imports log-start.yml found')

    def test_roles_internal_var_lists_the_roles_of_the_play(self):
        # A play that validates the variables of its roles in pre_tasks lists them in
        # `<playbook>__roles__internal_var`. A role missing from that list would be
        # validated only when the play reaches it, so the list has to follow the play.
        checked = 0
        for path, play in _plays():
            for key, value in (play.get('vars') or {}).items():
                if not key.endswith('__roles__internal_var'):
                    continue
                checked += 1
                listed = [item['name'] for item in value]
                # a role that has to run ahead of a preflight check is imported in pre_tasks
                imported = [
                    task['ansible.builtin.import_role']
                    for task in play.get('pre_tasks', [])
                    if 'ansible.builtin.import_role' in task
                ]
                in_play = [
                    role['name'].split('.')[-1]
                    for role in imported
                    if 'tasks_from' not in role
                ] + [
                    entry['role'].split('.')[-1]
                    for entry in play.get('roles', [])
                    if isinstance(entry, dict) and 'role' in entry
                ]
                with self.subTest(playbook=path):
                    self.assertEqual(listed, in_play)
        self.assertTrue(checked, 'no play with a __roles__internal_var found')


if __name__ == '__main__':
    unittest.main()
