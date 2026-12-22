#!/usr/bin/env python3
# -*- coding: utf-8; py-indent-offset: 4 -*-
#
# Author:  Linuxfabrik GmbH, Zurich, Switzerland
# Contact: info (at) linuxfabrik (dot) ch
#          https://www.linuxfabrik.ch/
# License: The Unlicense, see LICENSE file.

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
lookup: bitwarden_item

short_description: Fetch (or create) a Bitwarden login item

description:
    - Looks up a password item in Bitwarden by name (and optional username, folder, collection and organization), or directly by Bitwarden item ID.
    - If the lookup is by name and no matching item is found, a new login item is created on the fly, unless the organization has an item with the same name and username in another collection or folder (see I(allow_duplicate)). This makes the plugin idempotent for automation. The first run creates the secret, every subsequent run returns the same item.
    - If the lookup is by I(id) and the item is not in the local cache, the plugin falls back to a single API call. If the ID still does not resolve, the plugin fails - IDs are never auto-created.
    - If a name-based search returns more than one match, the plugin fails because it cannot decide which item to use.
    - On success, the plugin returns the full Bitwarden item object. C(username) and C(password) are additionally lifted to the top level so they can be addressed without going through the C(login) sub-dictionary.
    - When I(name) is omitted, a title is generated automatically as C(hostname - purpose) (e.g. C(dbserver - MariaDB)) or just C(hostname) when no purpose is given.
    - Generated passwords use Python's C(secrets) module (cryptographically strong RNG), not the Bitwarden generator. This lifts the 128-character limit and allows arbitrary character sets, including hex.
    - Items are read from a local on-disk cache backed by C(bw serve). The cache is synced once per Ansible run, since listing all items takes C(bw serve) up to half a minute; where the run cannot be identified (no C(/proc) on the controller), at most every 60 seconds. Runs in parallel on the same controller share the cache, and each of them syncs it once. An item missing from the cache is looked up again after a fresh sync before it is created, so an item created elsewhere during a long run is not created twice.
    - A failed sync is tried again after 10, 30 and 60 seconds before the lookup fails.
    - Whether the vault is unlocked is asked once per Ansible run, also with several runs in parallel (on every lookup where the run cannot be identified), since C(bw serve) unlocks the vault anew on every status request, which takes it about 0.2 s. A vault locked later in the run fails the next request to C(bw serve) with the same advice, without further sync attempts.
    - Lookups on the same controller run one at a time, so hosts that are processed in parallel and need the same missing item create it only once.
    - Right after a sync, C(bw serve) can report an empty vault for a few seconds (U(https://github.com/bitwarden/clients/issues/23283)). The plugin then asks again for about ten seconds, counts a vault that stays empty as a failed sync, and fails after the last sync attempt rather than treat every item as missing. A vault that really is empty needs one item created by hand first.

notes:
    - Unknown keys in a lookup term fail the lookup, so a misspelled key is not silently ignored.
    - Lookups are evaluated by the templating engine on the controller and have no notion of check mode, so a run with C(--check) creates a missing item for real. Set I(create) to C(false) to turn that into a failure.
    - Only login items (Bitwarden type 1) are supported. Cards, secure notes and identities are ignored.
    - TOTP secrets are not managed; the C(totp) field is set to an empty string on creation.
    - URIs on existing items are not edited by this lookup; they are only set at item creation time.
    - Organization, collection and folder IDs can be copied from the URL in the Bitwarden web vault.
    - The cache file lives in C($XDG_RUNTIME_DIR) (falling back to C(/tmp)) and is shared across this plugin and the C(bitwarden_item) module within the same controller session.

requirements:
    - Bitwarden CLI C(bw) version v2022.9.0 or newer. See U(https://bitwarden.com/help/article/cli/) for installation instructions.
    - You must be logged in and unlocked (C(bw login) followed by C(bw unlock)), and have the local API running, e.g. C(bw serve --hostname 127.0.0.1 --port 8087). The plugin connects to C(127.0.0.1:8087) by default, or to a Unix socket with I(unix_socket).
    - C(bw serve) takes its session from the environment it is started in and keeps it for its lifetime. Export C(BW_SESSION) before starting it. Unlocking the vault afterwards only affects the C(bw) CLI in your shell, so C(bw status) can report C(unlocked) while the API the plugin talks to is still locked.

author:
    - Linuxfabrik GmbH, Zurich, Switzerland, https://www.linuxfabrik.ch

version_added: "1.0.0"

options:
    allow_duplicate:
        description:
            - Whether a missing item may be created although the organization already has an item with the same name and username in another collection or folder.
            - By default the lookup fails in that case, because the collection or folder ID is most likely wrong, and a second item would carry another password. This happens for example when several inventories in one run each set the collection ID in C(group_vars/all), where the last inventory wins.
        default: False
        required: False
        type: bool
        version_added: "11.0.0"
    collection_id:
        description: Bitwarden collection ID the item belongs to. Used both as a search filter and, if the item has to be created, as the target collection. Creating an item in an organization requires it, because Bitwarden does not list an item without a collection, so it would be created again on every run.
        required: False
        type: str
    create:
        description:
            - Whether an item that does not exist yet may be created.
            - Set this to C(false) for runs in which no new secrets must be minted, for example when re-running a playbook against a host whose credentials are known to exist already. A name-based lookup that finds no item then fails instead of creating one.
            - Can be set run-wide via its environment variable or in C(ansible.cfg), and per lookup term. Creation is allowed only if both allow it, so a term cannot override a run-wide C(false).
            - Set it to C(false) in the term for credentials issued elsewhere (a mail relay account, a repository subscription), where a missing item means a wrong name and a generated password would be deployed unnoticed.
        default: True
        required: False
        type: bool
        env:
            - name: LFOPS_BITWARDEN_LOOKUP_ITEM_CREATE
        ini:
            - section: bitwarden_item_lookup
              key: create
        version_added: "8.1.0"
    folder_id:
        description: Bitwarden folder ID the item belongs to. Used both as a search filter and, if the item has to be created, as the target folder.
        required: False
        type: str
    hostname:
        description: Hostname the password belongs to. Used to generate the item name when I(name) is not given.
        required: False
        type: str
    id:
        description: Look up an existing item by its Bitwarden item ID. When set, all other search filters are ignored. The plugin fails if the ID does not exist (no auto-creation).
        required: False
        type: str
    name:
        description: Explicit name/title of the item. When set, disables automatic name generation from I(hostname) and I(purpose).
        required: False
        type: str
    notes:
        description: Notes to set when the item is created. Bitwarden limits notes to 10000 characters. Existing items are not modified by this lookup.
        default: 'Generated by Ansible.'
        required: False
        type: str
    organization_id:
        description: Bitwarden organization ID the item belongs to. Used both as a search filter and, if the item has to be created, as the target organization.
        required: False
        type: str
    password_length:
        description: Length of the password generated when the item does not yet exist. Must be positive. When generating hex passwords (see I(password_choice)), it must also be even, otherwise the lookup fails.
        default: 60
        required: False
        type: int
    password_choice:
        description: Character set used for generating new passwords. To produce a hex password, set this to C('0123456789abcdef') and ensure I(password_length) is even. Existing passwords are never regenerated.
        default: '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'
        required: False
        type: str
    purpose:
        description: What the password is for (e.g. C(MariaDB), C(Rocky)). Combined with I(hostname) to build the item name when I(name) is not given.
        required: False
        type: str
    unix_socket:
        description:
            - Absolute path to the Unix socket C(bw serve) listens on, for example C(/run/user/1000/bw.sock) for C(bw serve --hostname unix:///run/user/1000/bw.sock). The plugin then talks to this socket instead of C(127.0.0.1:8087). Empty or unset means TCP.
            - A TCP port on loopback is open to every user and process on the controller, while the file permissions of the socket decide who reaches the vault. Start C(bw serve) with C(umask 077), so only its own user can.
            - Needs Bitwarden CLI 2025.9.0 or newer. Start C(bw serve) without C(--port), otherwise it answers every request of the plugin with 403.
            - C(bw serve) does not remove the socket when it stops, and does not start on a path that exists. Remove the file before starting it again.
            - This is a plugin-wide option and is therefore set via its environment variable or in C(ansible.cfg), not inside the lookup term.
        required: False
        type: str
        env:
            - name: LFOPS_BITWARDEN_UNIX_SOCKET
        ini:
            - section: bitwarden_item_lookup
              key: unix_socket
        version_added: "10.0.0"
    uris:
        description: List of URIs to attach when the item is created. Has no effect on already existing items.
        required: False
        type: list
    username:
        description: Username for the login item. Used both as a search filter and, if the item has to be created, as the C(login.username) value.
        required: False
        type: str
"""

EXAMPLES = r"""
- name: 'The normal way using this lookup plugin. Search for the Bitwarden item using hostname, purpose and username. If not found, creates a new item called `appsrv01 - MariaDB`. Returns the password item, including a `username` and a `password` subkey.'
  ansible.builtin.debug:
    msg: "{{ lookup('linuxfabrik.lfops.bitwarden_item',
        {
          'hostname': 'appsrv01',
          'purpose': 'MariaDB',
          'username': 'mariadb-monitoring',
        },
      ) }}"

- name: 'If only the password is required, use the following lookup.'
  ansible.builtin.debug:
    msg: "{{ lookup('linuxfabrik.lfops.bitwarden_item',
        {
          'hostname': 'appsrv01',
          'purpose': 'MariaDB',
          'username': 'mariadb-monitoring',
        },
      )['password'] }}"

- name: 'Lookup by name. If not found, creates the item `appsrv01 - MariaDB`.'
  ansible.builtin.debug:
    msg: "{{ lookup('linuxfabrik.lfops.bitwarden_item',
        {
          'hostname': 'appsrv01',
          'purpose': 'MariaDB',
        },
      ) }}"

- name: 'Lookup of a credential issued elsewhere. Fails instead of creating the item if it does not exist.'
  ansible.builtin.debug:
    msg: "{{ lookup('linuxfabrik.lfops.bitwarden_item',
        {
          'name': 'Mail Relay',
          'create': false,
        },
      ) }}"

- name: 'Lookup by ID'
  ansible.builtin.debug:
    msg: "{{ lookup('linuxfabrik.lfops.bitwarden_item',
        {
          'id': '9b527543-8335-41fb-b83f-8c35f4bd86e7',
        },
      ) }}"

- name: 'Lookup (all parameters), and - if needed - create a hex-based password (256 chars length = 128 bit hex)'
  ansible.builtin.debug:
    msg: "{{ lookup('linuxfabrik.lfops.bitwarden_item',
        {
          'hostname': 'appsrv74',
          'purpose': 'MariaDB',
          'username': 'mariadb-admin',
          'organization_id': '3334651d-8dd8-4221-bdb6-e4f8d695e7f1',
          'collection_id': '5d1d231a-4264-4b16-a0d3-324d168f210d',
          'password_length': 256,
          'password_choice': '01234567890abcdef',
          'notes': 'Please be careful.',
          'uris': [
            'https://www.example.com',
            'https://packages.example.com',
          ],
        },
      ) }}"

- name: 'Lookup multiple items at once'
  ansible.builtin.debug:
    msg: "{{ lookup('linuxfabrik.lfops.bitwarden_item',
        {
          'hostname': 'appsrv03',
          'purpose': 'MariaDB',
          'username': 'mariadb-admin',
          'organization_id': 'e4f526c4-b39d-4fa8-8645-d10373ee1f2d',
          'collection_id': '706793bc-4123-481d-a550-669f0b079ad6',
        },
        {
          'hostname': 'appsrv04',
          'purpose': 'MariaDB',
          'username': 'mariadb-admin',
          'organization_id': '832f727b-e666-4ae4-8c34-308dbbba7c99',
          'collection_id': '16ea112a-dd5f-4f68-9dfb-95a9f302a8a5',
        },
      ) }}"
"""

RETURN = r"""
collectionIds:
    description: List of collection IDs in which the item is.
    type: list
    returned: always
    sample: [ '9f665810-549f-4b27-829c-93dab1e806e3' ]
favorite:
    description: Whether the item is favorited or not.
    type: bool
    returned: always
    sample: False
folderId:
    description: Bitwarden folder ID in which the item is.
    type: str
    returned: always
    sample: 'd27186d7-665a-4dde-bc4c-c0c824ca1207'
id:
    description: Unique Bitwarden password item ID.
    type: str
    returned: always
    sample: '220c250a-302c-40d4-a5e1-fbb63a78b8d1'
login:
    description: A Bitwarden login object (dictionary).
    returned: always
    type: dict
    contains:
      password:
          description: The password.
          type: str
          returned: always
          sample: '69hFM533bJre2cIO9vXkVnvF1RK5Br'
      passwordRevisionDate:
          description: The last time the password was changed.
          type: str
          returned: always
          sample: '2022-02-23T08:49:21.437Z'
      totp:
          description: TOTP.
          type: str
          returned: always
          sample: 634990
      uris:
          description: A list of Bitwarden URI objects (dictionaries).
          type: complex
          returned: always
          contains:
            match:
                description: Match algorithm.
                type: int
                returned: always
                sample: None
            uri:
                description: The URL.
                type: str
                returned: always
                sample: 'https://www.example.com'
      username:
            description: Username to which the password belongs.
            type: str
            returned: always
            sample: 'root'
name:
    description: Name/Title of the password item.
    type: str
    returned: always
    sample: 'appsrv01 - MariaDB'
notes:
    description: Some notes about the cipher.
    type: str
    returned: always
    sample: 'Automatically generated by Ansible.'
object:
    description: Type of the Bitwarden object. Always returns C(item).
    type: str
    returned: always
    sample: 'item'
organizationId:
    description: The ID of the organization.
    type: str
    returned: always
    sample: 'e7d88250-5d1f-411c-b2f0-692c38da7b6f'
password:
    description: The password. Same as under the C(login) dict, but at a higher level for easier access.
    type: str
    returned: always
    sample: '6VuIkoKQmCl9Yyv3xpgjU6SF2ecs6k'
reprompt:
    description: If Bitwarden should re-prompt for the master password when accessing this item.
    type: int
    returned: always
    sample: 0
revisionDate:
    description: Date/Time the item was created or last modified.
    type: str
    returned: always
    sample: '2019-01-28T15:31:34.300Z'
type:
    description: Bitwarden item type. Always C(1) (login) for items handled by this plugin. Other Bitwarden types (C(2) secure note, C(3) card, C(4) identity) are filtered out and never returned.
    type: int
    returned: always
    sample: 1
username:
    description: Username to which the password belongs. Same as under the C(login) dict, but at a higher level for easier access.
    type: str
    returned: always
    sample: 'root'
"""

import os

from ansible.errors import AnsibleError
from ansible.module_utils.parsing.convert_bool import boolean
from ansible.plugins.lookup import LookupBase
from ansible.utils.display import Display
from ansible_collections.linuxfabrik.lfops.plugins.module_utils.bitwarden import (
    Bitwarden,
)

display = Display()  # log prefix "lfbwlp" = Linuxfabrik Bitwarden Lookup Plugin

# keys a lookup term may carry; anything else is a typo or a misplaced option and
# fails the lookup instead of being ignored
TERM_KEYS = frozenset(
    {
        'allow_duplicate',
        'collection_id',
        'create',
        'folder_id',
        'hostname',
        'id',
        'name',
        'notes',
        'organization_id',
        'password_choice',
        'password_length',
        'purpose',
        'uris',
        'username',
    }
)

# https://docs.ansible.com/ansible/latest/dev_guide/developing_plugins.html#developing-lookup-plugins
# inspired by the lookup plugins lastpass (same topic) and redis (more modern)


def _read_proc(pid, name):
    with open(f'/proc/{pid}/{name}', 'rb') as f:
        return f.read()


def get_run_id():
    """Identify the Ansible run this lookup is evaluated in, or return None.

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


class LookupModule(LookupBase):
    def run(self, terms, variables=None, **kwargs):
        self.set_options(var_options=variables, direct=kwargs)

        bw = Bitwarden(unix_socket=self.get_option('unix_socket'))

        # one lookup at a time on this controller, so parallel workers do not all
        # create the same missing item
        with bw.mutex():
            return self._run_under_mutex(bw, terms)

    def _run_under_mutex(self, bw, terms):
        run_id = get_run_id()
        # once per run, see Bitwarden.get_status()
        status = bw.get_status(run_id=run_id)
        if status != 'unlocked':
            raise AnsibleError(bw.get_not_unlocked_message(status))
        display.vvv('lfbwlp - run - bitwarden vault is unlocked')

        synced = bw.sync(run_id=run_id)

        ret = []
        for term in terms:
            display.vvv(f'lfbwlp - run - lookup term: {term}')
            if not isinstance(term, dict):
                raise AnsibleError(
                    f'Lookup term must be a dictionary, got {type(term).__name__}: '
                    f'{term}'
                )
            unknown_keys = sorted(set(term) - TERM_KEYS)
            if unknown_keys:
                raise AnsibleError(
                    f'Unknown key(s) {", ".join(unknown_keys)} in lookup term '
                    f'{term}. Allowed keys: {", ".join(sorted(TERM_KEYS))}'
                )
            try:
                # a run-wide `false` cannot be overridden by a term, so the guard
                # holds whatever the inventory says
                create_term = boolean(term.get('create', True), strict=True)
            except TypeError as e:
                raise AnsibleError(
                    f'Invalid value for "create" in lookup term {term}: {e}'
                ) from e
            create = create_term and self.get_option('create')
            try:
                allow_duplicate = boolean(
                    term.get('allow_duplicate', False), strict=True
                )
            except TypeError as e:
                raise AnsibleError(
                    f'Invalid value for "allow_duplicate" in lookup term {term}: {e}'
                ) from e
            collection_id = term.get('collection_id', None)
            folder_id = term.get('folder_id', None)
            hostname = term.get('hostname', None)
            id_ = term.get('id', None)
            name = term.get('name', None)
            notes = term.get('notes', 'Generated by Ansible.')
            organization_id = term.get('organization_id', None)
            password_length = term.get('password_length', 60)
            password_choice = term.get(
                'password_choice',
                '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ',
            )
            purpose = term.get('purpose', None)
            uris = term.get('uris', [])
            username = term.get('username', None)

            if id_:
                result = bw.get_item_by_id(id_)
                display.vvv(f'lfbwlp - run - get item by id: {id_}')
                if result:
                    # move username and password higher for easier access
                    result['username'] = result['login'].get('username')
                    result['password'] = result['login'].get('password')
                    ret.append(result)
                    continue  # done here, go to next term
                else:
                    # item not found by ID. if there is an ID given we expect it to exist
                    raise AnsibleError(f'Item with id {id_} not found')

            name = Bitwarden.get_pretty_name(name, hostname, purpose)
            display.vvv(f'lfbwlp - run - get item: {name}')
            result = bw.get_items(
                name, username, folder_id, collection_id, organization_id
            )
            if not result and not synced:
                # the cache is only synced once per run, so an item created since then
                # outside of this run would be missing from it and created a second time
                display.vvv(
                    'lfbwlp - run - not in the cache, syncing before creating it'
                )
                synced = bw.sync(force=True, run_id=run_id)
                result = bw.get_items(
                    name, username, folder_id, collection_id, organization_id
                )

            if len(result) > 1:
                raise AnsibleError(
                    'Found multiple Bitwarden items with the same name/title and username, cannot decide which one to use. Aborting'
                )

            if not result and not allow_duplicate:
                elsewhere = bw.get_items_elsewhere(name, username, organization_id)
                if elsewhere:
                    raise AnsibleError(
                        bw.get_elsewhere_message(
                            name, username, folder_id, collection_id, elsewhere
                        )
                    )

            if len(result) == 1:
                display.vvv('lfbwlp - run - found existing item')
                # move username and password higher for easier access
                result[0]['username'] = result[0]['login'].get('username')
                result[0]['password'] = result[0]['login'].get('password')
                ret.append(result[0])
            elif not create:
                # the user declared that this item or run must not mint new secrets
                disabled_by = (
                    '"create": false in the lookup term'
                    if not create_term
                    else 'LFOPS_BITWARDEN_LOOKUP_ITEM_CREATE or [bitwarden_item_lookup]'
                    ' create in ansible.cfg'
                )
                raise AnsibleError(
                    f'Bitwarden item "{name}" not found, and item creation is disabled '
                    f'({disabled_by}). Aborting'
                )
            elif bw.is_collection_missing(organization_id, collection_id):
                raise AnsibleError(bw.get_collection_missing_message(name))
            else:
                display.vvv('lfbwlp - run - no item found. generating new one')
                # generate a new one
                display.vvv(f'{password_length=}, {password_choice=}')
                password = bw.generate(
                    password_length,
                    password_choice,
                )
                display.vvv('lfbwlp - run - password generated')

                login_uris = bw.get_template_item_login_uri(uris)
                display.vvv('lfbwlp - run - item_login_uris template created')

                login = bw.get_template_item_login(username, password, login_uris)
                display.vvv('lfbwlp - run - item_login template created')

                item = bw.get_template_item(
                    name,
                    login,
                    notes,
                    organization_id,
                    collection_id,
                    folder_id,
                )
                display.vvv('lfbwlp - run - item template created')

                out = bw.create_item(item)

                display.vvv('lfbwlp - run - item created')

                # move username and password higher for easier access
                out['username'] = out['login'].get('username')
                out['password'] = out['login'].get('password')
                ret.append(out)

        # always returns a list of dicts; see the RETURN block above for the shape
        return ret
