#!/usr/bin/python
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
---
module: keycloak_object
short_description: Manage a realm, a client or a realm role in Keycloak
version_added: '11.0.0'
description:
    - Creates, updates or deletes a realm, a client or a realm role through the Admin REST API of Keycloak.
    - Only compares and changes the settings that are given. Everything else keeps the value it has in Keycloak.
    - Writes only if a setting differs, and fails if Keycloak accepts a setting without storing it.
    - The requests never go through a proxy, since the Admin REST API is meant to be used on the host itself.
author:
    - Linuxfabrik GmbH, Zurich, Switzerland (info (at) linuxfabrik (dot) ch)
options:
    auth_client_id:
        description: Client ID of a service account in the C(master) realm to log in with. Mutually exclusive with I(auth_username).
        type: str
    auth_client_secret:
        description: Secret of I(auth_client_id).
        type: str
    auth_password:
        description: Password of I(auth_username).
        type: str
    auth_username:
        description: User in the C(master) realm to log in with. Mutually exclusive with I(auth_client_id).
        type: str
    base_url:
        description: URL of the Keycloak server, for example C(http://127.0.0.1:8080).
        type: str
        required: true
    client_scopes:
        description: Client scopes to assign to the client as default scopes. Only for clients. Other client scopes are kept.
        type: list
        elements: str
        default: []
    name:
        description: Name of the realm or of the realm role, or the client ID of the client.
        type: str
        required: true
    realm:
        description: The realm the client or the role belongs to. Mandatory for these two types.
        type: str
    secret:
        description: The client secret. Only for clients. Keycloak generates one if a confidential client is created without it.
        type: str
    service_account_roles:
        description:
            - Realm roles to assign to the service account of the client. Only for clients. Other roles of the service account are kept.
            - If C(fullScopeAllowed) is off, the roles are added to the scope of the client as well. Otherwise they would be missing in its tokens.
        type: list
        elements: str
        default: []
    settings:
        description:
            - The settings, named and nested as in the RealmRepresentation, ClientRepresentation or RoleRepresentation of the Admin REST API.
            - The order of a list does not matter. A list is replaced as a whole, a dictionary such as C(attributes) is merged.
            - Must not contain passwords or secrets, since the settings are logged.
        type: dict
        default: {}
    state:
        description: Whether the object should exist.
        type: str
        choices:
            - absent
            - present
        default: present
    type:
        description: What to manage.
        type: str
        choices:
            - client
            - realm
            - role
        required: true
    validate_certs:
        description: Whether to validate the certificate of the Keycloak server.
        type: bool
        default: true
"""


EXAMPLES = r"""
- name: 'Create a realm'
  linuxfabrik.lfops.keycloak_object:
    auth_client_id: 'lfops'
    auth_client_secret: 'linuxfabrik'
    base_url: 'http://127.0.0.1:8080'
    type: 'realm'
    name: 'example'
    settings:
      enabled: true
      registrationAllowed: false

- name: 'Create a public client that requires PKCE'
  linuxfabrik.lfops.keycloak_object:
    auth_client_id: 'lfops'
    auth_client_secret: 'linuxfabrik'
    base_url: 'http://127.0.0.1:8080'
    type: 'client'
    realm: 'example'
    name: 'example-web'
    settings:
      attributes:
        pkce.code.challenge.method: 'S256'
      publicClient: true
      redirectUris:
        - 'https://www.example.com/*'
"""


RETURN = r"""
id:
    description: The internal ID of the object in Keycloak. Not returned if the object does not exist.
    returned: success
    type: str
"""

import json
from urllib.parse import quote, urlencode

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.urls import fetch_url

TIMEOUT = 30
# The key that holds the name of the object in its representation.
NAME_KEYS = {
    'client': 'clientId',
    'realm': 'realm',
    'role': 'name',
}
SMTP_SECRETS = ('authTokenClientSecret', 'password')


def as_text(value):
    """Keycloak stores many values as strings, so `true` and `'true'` are the same,
    and it leaves out what is empty.
    """
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'true' if value else 'false'
    return str(value)


def is_included(desired, current):
    """Whether `current` has every value of `desired`.

    Lists are compared regardless of their order, as Keycloak returns them in another
    order after each write (verified with Keycloak 26.8.3).
    """
    if isinstance(desired, dict):
        current = current or {}
        return isinstance(current, dict) and all(
            is_included(value, current.get(key)) for key, value in desired.items()
        )
    if isinstance(desired, list):
        remaining = list(current or [])
        if len(desired) != len(remaining):
            return False
        for item in desired:
            for candidate in remaining:
                if is_included(item, candidate):
                    remaining.remove(candidate)
                    break
            else:
                return False
        return True
    if isinstance(current, (dict, list)):
        return not current and as_text(desired) == ''
    return as_text(desired) == as_text(current)


def merge(current, desired):
    """`current` with the values of `desired`. Dictionaries are merged, lists replaced."""
    if not isinstance(current, dict) or not isinstance(desired, dict):
        return desired
    result = dict(current)
    for key, value in desired.items():
        result[key] = merge(current.get(key), value)
    return result


def differing(desired, current):
    """The top-level keys of `desired` that `current` does not have."""
    return sorted(
        key for key in desired if not is_included(desired[key], current.get(key))
    )


def pick(representation, desired):
    """The part of `representation` that `desired` talks about, for the diff."""
    result = {}
    for key, value in desired.items():
        current = representation.get(key)
        if key == 'secret':
            continue
        if isinstance(value, dict) and isinstance(current, dict):
            result[key] = pick(current, value)
        elif isinstance(current, list) and all(isinstance(i, str) for i in current):
            result[key] = sorted(current)
        else:
            result[key] = current
    return result


class Keycloak:
    """Minimal client for the Admin REST API."""

    def __init__(self, module):
        self.module = module
        self.base_url = module.params['base_url'].rstrip('/')
        self.token = None
        self.login()

    def fetch(self, method, path, data, headers):
        response, info = fetch_url(
            self.module,
            self.base_url + path,
            data=data,
            headers=headers,
            method=method,
            timeout=TIMEOUT,
            use_proxy=False,
        )
        # fetch_url() has already read the answer to a failed request into the info
        body = (
            info.get('body') if info['status'] >= 400 else response and response.read()
        )
        if isinstance(body, bytes):
            body = body.decode('utf-8', 'replace')
        return info['status'], body or '', info.get('msg', '')

    def login(self):
        params = self.module.params
        if params['auth_client_id']:
            form = {
                'client_id': params['auth_client_id'],
                'client_secret': params['auth_client_secret'],
                'grant_type': 'client_credentials',
            }
        else:
            form = {
                'client_id': 'admin-cli',
                'grant_type': 'password',
                'password': params['auth_password'],
                'username': params['auth_username'],
            }
        status, body, msg = self.fetch(
            'POST',
            '/realms/master/protocol/openid-connect/token',
            urlencode(form),
            {'Content-Type': 'application/x-www-form-urlencoded'},
        )
        if status != 200:
            self.module.fail_json(
                msg=f'Keycloak refused the login with HTTP status {status}: {body or msg}'
            )
        self.token = json.loads(body)['access_token']
        self.module.no_log_values.add(self.token)

    def request(self, method, path, body=None, allow_404=False):
        status, text, msg = self.fetch(
            method,
            '/admin/realms' + path,
            None if body is None else json.dumps(body),
            {
                'Authorization': 'Bearer ' + self.token,
                'Content-Type': 'application/json',
            },
        )
        if status == 404 and allow_404:
            return None
        if status == 401:
            text += (
                ' Since Keycloak 26.8.2, a client needs the client scope kc-admin-api '
                'to use the Admin REST API.'
            )
        if not 200 <= status < 300:
            self.module.fail_json(
                msg=f'{method} /admin/realms{path} failed with HTTP status {status}: {text or msg}'
            )
        return json.loads(text) if text else None

    def write(self, method, path, body=None):
        if not self.module.check_mode:
            self.request(method, path, body)


class KeycloakObject:
    """A realm, a client or a realm role, addressed by its name."""

    def __init__(self, api, kind, name, realm):
        self.api = api
        self.kind = kind
        self.name = name
        self.realm_path = '' if kind == 'realm' else '/' + quote(realm, safe='')
        self.collection = {
            'client': self.realm_path + '/clients',
            'realm': '',
            'role': self.realm_path + '/roles',
        }[kind]

    def path(self, current):
        key = current['id'] if self.kind == 'client' else self.name
        return self.collection + '/' + quote(key, safe='')

    def get(self):
        if self.kind != 'client':
            return self.api.request('GET', self.path(None), allow_404=True)
        found = self.api.request(
            'GET',
            self.collection + '?' + urlencode({'clientId': self.name}),
            allow_404=True,
        )
        for client in found or []:
            if client['clientId'] == self.name:
                return client
        return None

    def create(self, desired):
        self.api.write('POST', self.collection, desired)
        # A token from before the realm existed has no access to it, so that Keycloak only
        # returns its name (verified with Keycloak 24.0.5, 25.0.6 and 26.7.0).
        if self.kind == 'realm' and not self.api.module.check_mode:
            self.api.login()

    def update(self, current, desired):
        self.api.write('PUT', self.path(current), merge(current, desired))

    def delete(self, current):
        self.api.write('DELETE', self.path(current))

    def assign_client_scopes(self, current, names):
        """Add the client scopes out of `names` the client lacks, and return their names."""
        assigned = current.get('defaultClientScopes', []) + current.get(
            'optionalClientScopes', []
        )
        missing = [name for name in names if name not in assigned]
        if missing:
            scopes = self.api.request('GET', self.realm_path + '/client-scopes')
            ids = {scope['name']: scope['id'] for scope in scopes}
            for name in missing:
                if name not in ids:
                    self.api.module.fail_json(
                        msg=f'The client scope {name} does not exist.'
                    )
                path = f'{self.path(current)}/default-client-scopes/{ids[name]}'
                self.api.write('PUT', path)
        return missing

    def assign_realm_roles(self, path, names):
        """Add the realm roles out of `names` the mapping at `path` lacks, and return
        their names.
        """
        mapped = [role['name'] for role in self.api.request('GET', path) or []]
        missing = [name for name in names if name not in mapped]
        if missing:
            roles = [
                self.api.request(
                    'GET', self.realm_path + '/roles/' + quote(name, safe='')
                )
                for name in missing
            ]
            self.api.write('POST', path, roles)
        return missing

    def assign_service_account_roles(self, current, names):
        user = self.api.request('GET', self.path(current) + '/service-account-user')
        missing = self.assign_realm_roles(
            f'{self.realm_path}/users/{user["id"]}/role-mappings/realm', names
        )
        if not current.get('fullScopeAllowed'):
            missing += self.assign_realm_roles(
                self.path(current) + '/scope-mappings/realm', names
            )
        return sorted(set(missing))


def check_params(module):
    params = module.params
    kind = params['type']
    if kind != 'realm' and not params['realm']:
        module.fail_json(msg=f'realm is required for the type {kind}.')
    for key in ('client_scopes', 'secret', 'service_account_roles'):
        if kind != 'client' and params[key]:
            module.fail_json(msg=f'{key} is only supported for clients.')
    settings = params['settings']
    if 'secret' in settings or set(SMTP_SECRETS) & set(
        settings.get('smtpServer') or {}
    ):
        module.fail_json(
            msg='settings must not contain the client secret or the SMTP password, '
            'since they would end up in the log. Use the option secret for the client '
            'secret, and set the SMTP password in the admin console.'
        )


def main():
    module = AnsibleModule(
        argument_spec={
            'auth_client_id': {'type': 'str'},
            'auth_client_secret': {'type': 'str', 'no_log': True},
            'auth_password': {'type': 'str', 'no_log': True},
            'auth_username': {'type': 'str'},
            'base_url': {'type': 'str', 'required': True},
            'client_scopes': {'type': 'list', 'elements': 'str', 'default': []},
            'name': {'type': 'str', 'required': True},
            'realm': {'type': 'str'},
            'secret': {'type': 'str', 'no_log': True},
            'service_account_roles': {'type': 'list', 'elements': 'str', 'default': []},
            'settings': {'type': 'dict', 'default': {}},
            'state': {
                'type': 'str',
                'choices': ['absent', 'present'],
                'default': 'present',
            },
            'type': {
                'type': 'str',
                'choices': ['client', 'realm', 'role'],
                'required': True,
            },
            'validate_certs': {'type': 'bool', 'default': True},
        },
        mutually_exclusive=[('auth_client_id', 'auth_username')],
        required_one_of=[('auth_client_id', 'auth_username')],
        required_together=[
            ('auth_client_id', 'auth_client_secret'),
            ('auth_username', 'auth_password'),
        ],
        supports_check_mode=True,
    )
    check_params(module)

    params = module.params
    kind = params['type']
    label = f'{kind} {params["name"]}'
    desired = dict(params['settings'])
    desired[NAME_KEYS[kind]] = params['name']
    if params['secret']:
        desired['secret'] = params['secret']

    obj = KeycloakObject(Keycloak(module), kind, params['name'], params['realm'])
    current = obj.get()

    if params['state'] == 'absent':
        if current is None:
            module.exit_json(changed=False)
        obj.delete(current)
        module.exit_json(changed=True, diff={'before': label + '\n', 'after': ''})

    before = pick(current or {}, desired) if current else {}
    changes = differing(desired, current or {})
    changed = current is None or bool(changes)

    if changed and not module.check_mode:
        if current is None:
            obj.create(desired)
        else:
            obj.update(current, desired)
        previous, current = current or {}, obj.get()
        if current is None:
            module.fail_json(msg=f'Keycloak did not create the {label}.')
        # Keycloak answers with success even if it ignores a setting, for example
        # defaultClientScopes on an existing client (verified with Keycloak 26.8.3).
        ignored = differing(desired, current)
        if ignored:
            module.fail_json(
                msg=f'Keycloak accepted these settings of the {label}, but did not store '
                f'them as given: {", ".join(ignored)}.'
            )

        # Verified with Keycloak 26.8.3, which drops the password if the host changes.
        for key in SMTP_SECRETS:
            if (previous.get('smtpServer') or {}).get(key) and not (
                current.get('smtpServer') or {}
            ).get(key):
                module.warn(
                    f'Keycloak has deleted the {key} of the SMTP server of the {label}, since '
                    'the SMTP server changed. Set it again in the admin console.'
                )

    after = pick(merge(current or {}, desired), desired)
    # Only says that the secret changes, since the old one is unknown to no_log.
    if 'secret' in changes:
        before['secret'] = '(previous secret)' if before else None
        after['secret'] = '(new secret)'  # nosec B105 - text for the diff

    roles = params['service_account_roles']
    has_service_account = (current or {}).get('serviceAccountsEnabled')
    if roles and not has_service_account and not module.check_mode:
        module.fail_json(
            msg=f'The {label} has service_account_roles, but no service account. '
            'Set serviceAccountsEnabled.'
        )
    # In check mode, the client or its service account may not exist yet.
    added = {
        'client_scopes': obj.assign_client_scopes(current, params['client_scopes'])
        if current
        else params['client_scopes'],
        'service_account_roles': obj.assign_service_account_roles(current, roles)
        if roles and has_service_account
        else roles,
    }
    for key, names in added.items():
        if names:
            changed = True
            before[key] = sorted(set(params[key]) - set(names))
            after[key] = sorted(params[key])

    result = {'changed': changed, 'diff': {'before': before, 'after': after}}
    if current is not None:
        result['id'] = current['id']
    module.exit_json(**result)


if __name__ == '__main__':
    main()
