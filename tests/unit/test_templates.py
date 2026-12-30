#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

"""Guard the Jinja2 syntax of the role templates.

A template copied from a packaged file can contain text that Jinja2 reads as
its own syntax, for example a Go template such as `{{ .ExternalURL }}` in a
comment of grafana.ini. Ansible only notices when the task renders the file,
so the playbook aborts on the host. Parsing every template catches it here.

Parsing checks the syntax only. Filters, tests and variables are resolved when
Ansible renders the template and are not covered.

Also guard the path below which the repo_* roles expect an RPM repository on a
mirror, so that a role does not come with a layout of its own.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import glob
import os
import re
import unittest

import jinja2

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)

# The header Ansible reads from the first line of a template to override the
# delimiters, e.g. `#jinja2:variable_start_string:'[%', variable_end_string:'%]'`
# (ansible/template/__init__.py, JINJA2_OVERRIDE).
_OVERRIDE_PREFIX = '#jinja2:'

# Where a repo_* role expects a third-party RPM repository on a mirror, see
# `lfops__repo_mirror_url` in the README: el/<major version>/$basearch/<repository>/
_MIRROR_PATH = re.compile(
    r"""__mirror_url( \}\}| ~ ')/el/"""
    r"""(\d+|\{\{ ansible_facts\["distribution_major_version"\] \}\}"""
    r"""|' ~ ansible_facts\["distribution_major_version"\] ~ ')"""
    r"""/\$basearch/[^/]+/('| |$)"""
)
# These keep the layout of their upstream, or are not RHEL compatible.
_MIRROR_PATH_EXCEPTIONS = (
    os.path.join('roles', 'repo_baseos', ''),
    'PowerTools.repo.j2',
    'almalinux-powertools.repo.j2',
    os.path.join('templates', 'Fedora'),
    "__mirror_url ~ '/icinga/fedora'",
)


def _templates():
    """Return the paths of all *.j2 files below roles/*/templates."""
    pattern = os.path.join(_REPO_ROOT, 'roles', '*', 'templates', '**', '*.j2')
    return sorted(glob.glob(pattern, recursive=True))


def _split_overrides(source):
    """Return (environment options, source without the override header)."""
    if not source.startswith(_OVERRIDE_PREFIX):
        return {}, source
    header, _, rest = source.partition('\n')
    options = {}
    for pair in header[len(_OVERRIDE_PREFIX) :].split(','):
        key, _, value = pair.partition(':')
        options[key.strip()] = value.strip().strip('\'"')
    return options, rest


class TestTemplates(unittest.TestCase):
    def test_templates_found(self):
        self.assertTrue(_templates(), 'no templates found below roles/')

    def test_templates_parse(self):
        errors = []
        for path in _templates():
            with open(path, 'r', encoding='utf-8') as f:
                options, source = _split_overrides(f.read())
            try:
                jinja2.Environment(**options).parse(source)  # nosec B701
            except jinja2.TemplateSyntaxError as e:
                errors.append(
                    f'{os.path.relpath(path, _REPO_ROOT)}:{e.lineno}: {e.message}'
                )
        self.assertEqual(errors, [], '\n' + '\n'.join(errors))

    def test_repo_mirror_paths(self):
        pattern = os.path.join(
            _REPO_ROOT, 'roles', 'repo_*', 'templates', '**', 'yum.repos.d', '*.j2'
        )
        errors = []
        for path in sorted(glob.glob(pattern, recursive=True)):
            relpath = os.path.relpath(path, _REPO_ROOT)
            with open(path, 'r', encoding='utf-8') as f:
                lines = f.read().split('\n')
            for lineno, line in enumerate(lines, start=1):
                if not re.search(r"__mirror_url( \}\}/| ~ ')", line):
                    continue
                if any(e in relpath or e in line for e in _MIRROR_PATH_EXCEPTIONS):
                    continue
                if not _MIRROR_PATH.search(line):
                    errors.append(f'{relpath}:{lineno}: {line.strip()}')
        self.assertEqual(errors, [], '\n' + '\n'.join(errors))


if __name__ == '__main__':
    unittest.main()
