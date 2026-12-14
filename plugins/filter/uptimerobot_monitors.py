#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import re

from ansible.errors import AnsibleFilterError

DOCUMENTATION = r"""
  name: uptimerobot_monitors
  version_added: "11.0.0"
  short_description: Apply defaults and names to a list of UptimeRobot monitors
  description:
    - Prepares the monitors of the C(uptimerobot) role for the M(linuxfabrik.lfops.uptimerobot_monitor) module.
    - Every monitor gets the keys of I(defaults) it does not set itself. Values are replaced as a whole, lists and dictionaries are not merged.
    - A monitor without C(friendly_name) gets one made of its C(prefix) and its C(url) without the protocol, separated by a space. If the URL already starts with the prefix, the prefix is not repeated. Without C(prefix), the name is the URL without the protocol.
    - A monitor needs C(friendly_name) or C(url), otherwise the filter raises an error. C(friendly_name) is not accepted in I(defaults).
  positional: _input, defaults
  options:
    _input:
      description: The monitors, as given in C(uptimerobot__monitors).
      type: list
      elements: dictionary
      required: true
    defaults:
      description: Options that apply to every monitor that does not set them itself.
      type: dictionary
      default: {}
"""

EXAMPLES = r"""
# [{'prefix': '001', 'interval': 60, 'url': 'https://www.example.com/login',
#   'friendly_name': '001 www.example.com/login'},
#  {'prefix': '001', 'interval': 300, 'url': 'https://001-app.example.com',
#   'friendly_name': '001-app.example.com'}]
- ansible.builtin.debug:
    msg: '{{ monitors | linuxfabrik.lfops.uptimerobot_monitors(defaults) }}'
  vars:
    defaults:
      prefix: '001'
      interval: 60
    monitors:
      - url: 'https://www.example.com/login'
      - url: 'https://001-app.example.com'
        interval: 300
"""

RETURN = r"""
  _value:
    description: The monitors with the defaults applied and C(friendly_name) set.
    type: list
    elements: dictionary
"""


def monitor_name(monitor):
    """The friendly name of a monitor, either given or made of prefix and URL."""
    if monitor.get('friendly_name'):
        return monitor['friendly_name']
    if not monitor.get('url'):
        raise AnsibleFilterError(
            'uptimerobot_monitors: a monitor needs `friendly_name` or `url`, '
            f'got the keys {sorted(monitor)}'
        )
    name = re.sub(r'^https?://', '', str(monitor['url']))
    if monitor.get('prefix') is None or monitor['prefix'] == '':
        return name
    prefix = str(monitor['prefix'])
    # '001' and 'https://001-app.example.com' give '001-app.example.com'
    return f'{prefix} {name}'.replace(f'{prefix} {prefix}', prefix)


def uptimerobot_monitors(monitors, defaults=None):
    """Return the monitors with `defaults` applied and `friendly_name` set."""
    if not isinstance(monitors, list):
        raise AnsibleFilterError(
            f'uptimerobot_monitors: input must be a list, got {type(monitors).__name__}'
        )
    if defaults is None:
        defaults = {}
    if not isinstance(defaults, dict):
        raise AnsibleFilterError(
            'uptimerobot_monitors: defaults must be a dictionary, '
            f'got {type(defaults).__name__}'
        )

    if 'friendly_name' in defaults:
        raise AnsibleFilterError(
            'uptimerobot_monitors: `friendly_name` cannot be a default, '
            'every monitor would get the same name'
        )

    result = []
    for monitor in monitors:
        if not isinstance(monitor, dict):
            raise AnsibleFilterError(
                'uptimerobot_monitors: every monitor must be a dictionary, '
                f'got {type(monitor).__name__}'
            )
        merged = dict(defaults)
        merged.update(monitor)
        merged['friendly_name'] = monitor_name(merged)
        result.append(merged)
    return result


class FilterModule:
    """Register custom filter plugins in Ansible"""

    def filters(self):
        return {
            'uptimerobot_monitors': uptimerobot_monitors,
        }
