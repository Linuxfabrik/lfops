#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Identify the Ansible run a controller plugin is evaluated in.

Used by the lookup plugins that keep a cache across the worker processes of one run,
such as linuxfabrik.lfops.bitwarden_item and linuxfabrik.lfops.proton_pass_item.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import os


def _read_proc(pid, name):
    with open(f'/proc/{pid}/{name}', 'rb') as f:
        return f.read()


def get_run_id():
    """Identify the Ansible run this code is evaluated in, or return None.

    Ansible forks its workers from the process of `ansible-playbook` without exec, so
    they carry the same command line. Walking up the parents while the command line
    stays the same ends at that process; its PID and start time identify the run, the
    start time guards against a reused PID. Verified with ansible-core 2.16 on Fedora
    44, with the linear and the mitogen_linear (Mitogen 0.3.44) strategies: all workers
    of a run got the same ID, and every run a different one. Without /proc, for example
    on a macOS controller, there is no ID, and the caller falls back to a sync interval.
    """
    try:
        pid = os.getpid()
        cmdline = _read_proc(pid, 'cmdline')
        while True:
            # the fields after the command name, which itself may contain ") "
            fields = _read_proc(pid, 'stat').rsplit(b')', 1)[1].split()
            ppid = int(fields[1])
            if ppid <= 1 or _read_proc(ppid, 'cmdline') != cmdline:
                return f'{pid}:{int(fields[19])}'
            pid = ppid
    except (OSError, ValueError, IndexError):
        return None
