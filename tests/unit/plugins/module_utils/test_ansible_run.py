#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Unit tests for module_utils/ansible_run.py."""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import multiprocessing
import unittest

from ansible_collections.linuxfabrik.lfops.plugins.module_utils import (
    ansible_run,
)


def _put_run_id(queue):
    queue.put(ansible_run.get_run_id())


class TestGetRunId(unittest.TestCase):
    def test_forked_worker_gets_the_run_id_of_its_parent(self):
        # Ansible forks its workers without exec, like multiprocessing's fork context
        run_id = ansible_run.get_run_id()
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

        orig = ansible_run._read_proc
        ansible_run._read_proc = _missing
        try:
            self.assertIsNone(ansible_run.get_run_id())
        finally:
            ansible_run._read_proc = orig


if __name__ == '__main__':
    unittest.main()
