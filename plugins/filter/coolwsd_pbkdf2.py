#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import hashlib

from ansible.errors import AnsibleFilterError

DOCUMENTATION = r"""
  name: coolwsd_pbkdf2
  version_added: "10.0.0"
  short_description: Hash a password for the admin console of Collabora Online
  description:
    - Returns the value that Collabora Online expects in C(admin_console.secure_password) of C(coolwsd.xml), which is C(pbkdf2.sha512.<iterations>.<hex salt>.<hex hash>), the format C(coolconfig set-admin-password) writes.
    - The hash is derived with PBKDF2-HMAC-SHA512 from the UTF-8 encoded password. coolwsd reads the iteration count, the salt and the hash length from the stored value.
    - The salt is taken as given, so the result is deterministic and the template that uses it stays idempotent. Pass a salt that differs per host and user.
  positional: _input, salt
  options:
    _input:
      description: The password in clear text.
      type: str
      required: true
    salt:
      description: The salt as a hexadecimal string, for example 32 hex digits for 16 bytes.
      type: str
      required: true
    iterations:
      description: The number of PBKDF2 iterations. coolwsd hashes the password of every request to the admin console and the metrics endpoint with it.
      type: int
      default: 10000
    hash_length:
      description: The length of the derived hash in bytes.
      type: int
      default: 128
"""

EXAMPLES = r"""
- name: 'Hash the password of the Collabora admin console'
  ansible.builtin.debug:
    # a salt of 16 bytes (32 hex digits) that is stable per host and user, so re-runs render the same file
    msg: '{{ "linuxfabrik" | linuxfabrik.lfops.coolwsd_pbkdf2(salt=((inventory_hostname ~ ":admin") | hash("sha256"))[:32]) }}'
"""

RETURN = r"""
  _value:
    description: The stored credential, C(pbkdf2.sha512.<iterations>.<hex salt>.<hex hash>).
    type: str
"""


def coolwsd_pbkdf2(password, salt, iterations=10000, hash_length=128):
    """Return `pbkdf2.sha512.<iterations>.<hex salt>.<hex hash>` as coolwsd stores it.

    coolconfig derives the hash with `PKCS5_PBKDF2_HMAC(password, -1, ...)` over the bytes
    of the password string, which coolconfig reads as UTF-8 from the terminal or the
    command line, and coolwsd re-derives it the same way for each login
    (`isConfigAuthOk()` in wsd/FileServer.cpp). The defaults are those of
    `coolconfig set-admin-password`. Verified against coolconfig of coolwsd 26.04.6.2 on
    Debian 13, including a non-ASCII password.
    """
    if not isinstance(password, str):
        raise AnsibleFilterError(
            f'coolwsd_pbkdf2: the password must be a string, got {type(password).__name__}'
        )
    try:
        salt_bytes = bytes.fromhex(salt)
    except (TypeError, ValueError) as e:
        raise AnsibleFilterError(
            f'coolwsd_pbkdf2: the salt must be a hexadecimal string, got {salt!r}'
        ) from e
    if not salt_bytes:
        raise AnsibleFilterError('coolwsd_pbkdf2: the salt must not be empty')
    if (
        isinstance(iterations, bool)
        or not isinstance(iterations, int)
        or iterations < 1
    ):
        raise AnsibleFilterError(
            f'coolwsd_pbkdf2: iterations must be a positive integer, got {iterations!r}'
        )
    if (
        isinstance(hash_length, bool)
        or not isinstance(hash_length, int)
        or hash_length < 1
    ):
        raise AnsibleFilterError(
            f'coolwsd_pbkdf2: hash_length must be a positive integer, got {hash_length!r}'
        )

    key = hashlib.pbkdf2_hmac(
        'sha512',
        password.encode('utf-8'),
        salt_bytes,
        iterations,
        dklen=hash_length,
    )
    # coolconfig writes lowercase hex digits, and coolwsd compares the hash as a string,
    # so the salt is normalised to lowercase as well.
    return f'pbkdf2.sha512.{iterations}.{salt_bytes.hex()}.{key.hex()}'


class FilterModule:
    """Register custom filter plugins in Ansible"""

    def filters(self):
        return {
            'coolwsd_pbkdf2': coolwsd_pbkdf2,
        }
