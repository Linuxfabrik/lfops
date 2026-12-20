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
lookup: proton_pass_item

short_description: Fetch (or create) a Proton Pass login item

description:
    - Looks up a login item in a Proton Pass vault by title (and optional username), or directly by Proton Pass item ID.
    - If the lookup is by title and no matching item is found, a new login item is created on the fly. This makes the plugin idempotent for automation. The first run creates the secret, every subsequent run returns the same item.
    - If the lookup is by I(id) and the item is not in the local cache, the plugin asks Proton Pass once more. If the ID still does not resolve, the plugin fails - IDs are never auto-created.
    - If a title-based search returns more than one match, the plugin fails because it cannot decide which item to use. Proton Pass itself allows several items with the same title.
    - Items in the trash are ignored.
    - On success, the plugin returns the item as C(pass-cli) reports it. C(username) and C(password) are additionally lifted to the top level so they can be addressed without going through the nested C(content) dictionaries.
    - When I(name) is omitted, a title is generated automatically as C(hostname - purpose) (e.g. C(dbserver - MariaDB)) or just C(hostname) when no purpose is given.
    - Generated passwords use Python's C(secrets) module (cryptographically strong RNG), not the Proton Pass generator, so length and character set are freely selectable, including hex.
    - Every call of C(pass-cli) asks the Proton Pass API, which takes about a second. The plugin therefore lists the items of a vault, including their passwords, once per Ansible run and serves all further lookups from a local cache. Runs in parallel on the same controller share the cache, and each of them lists a vault once. Where the run cannot be identified (no C(/proc) on the controller), it lists them again at most every 60 seconds. An item missing from the cache is looked up again after a fresh listing before it is created, so an item created elsewhere during a long run is not created twice.
    - A failed listing is tried again after 10, 30 and 60 seconds before the lookup fails. A missing session, an unknown vault and missing permissions fail at once.
    - Whether there is a C(pass-cli) session is checked once per Ansible run, also with several runs in parallel. A personal access token session ends after two hours, so a longer run fails at the next lookup that has to ask Proton Pass, while lookups served from the cache keep working.
    - Lookups on the same controller run one at a time, so hosts that are processed in parallel and need the same missing item create it only once. Proton Pass does not prevent that by itself.
    - A lookup term with a key the plugin does not know, such as the C(collection_id) of the Bitwarden lookup, fails instead of being ignored.

notes:
    - Lookups are evaluated by the templating engine on the controller and have no notion of check mode, so a run with C(--check) creates a missing item for real. Set I(create) to C(false) to turn that into a failure.
    - Only login items are supported. Notes, cards, aliases and other item types are ignored.
    - TOTP secrets, passkeys and custom fields are not managed.
    - URLs and notes on existing items are not edited by this lookup; they are only set at item creation time.
    - Folders are not taken into account. An item is found by its title wherever it is in the vault.
    - The cache file lives in C($XDG_RUNTIME_DIR), or in a directory C(lfops-<uid>) below C(/tmp) that only the user can access, where C($XDG_RUNTIME_DIR) is not set (for example under cron or C(sudo)). It is readable by its owner only and holds the passwords of all login items in the vaults used. A cache file that belongs to another user or that others can read is not used.

requirements:
    - Proton Pass CLI C(pass-cli). See U(https://protonpass.github.io/pass-cli/) for installation instructions.
    - An active C(pass-cli) session of a personal access token (PAT) that has the C(editor) role on the vault, or the C(viewer) role if I(create) is C(false). Run C(pass-cli login --pat) before running Ansible, or set C(PROTON_PASS_PERSONAL_ACCESS_TOKEN) to the token, and the plugin logs in by itself where there is no session, for example in an execution environment. A PAT session lasts two hours.
    - Agent tokens (C(pass-cli agent create)) are not supported. Proton Pass does not let them list items with their passwords, and refuses to let them create items even with the C(editor) role.

author:
    - Linuxfabrik GmbH, Zurich, Switzerland, https://www.linuxfabrik.ch

version_added: "11.0.0"

options:
    create:
        description:
            - Whether an item that does not exist yet may be created.
            - Set this to C(false) for runs in which no new secrets must be minted, for example when re-running a playbook against a host whose credentials are known to exist already. A title-based lookup that finds no item then fails instead of creating one.
            - Can be set run-wide via its environment variable or in C(ansible.cfg), and per lookup term. Creation is allowed only if both allow it, so a term cannot override a run-wide C(false).
            - Set it to C(false) in the term for credentials issued elsewhere (a mail relay account, a repository subscription), where a missing item means a wrong title and a generated password would be deployed unnoticed.
        default: True
        required: False
        type: bool
        env:
            - name: LFOPS_PROTON_PASS_LOOKUP_ITEM_CREATE
        ini:
            - section: proton_pass_item_lookup
              key: create
    hostname:
        description: Hostname the password belongs to. Used to generate the item title when I(name) is not given.
        required: False
        type: str
    id:
        description: Look up an existing item by its Proton Pass item ID. When set, I(name), I(hostname), I(purpose) and I(username) are ignored. The plugin fails if the ID does not exist (no auto-creation).
        required: False
        type: str
    name:
        description: Explicit title of the item. When set, disables automatic title generation from I(hostname) and I(purpose).
        required: False
        type: str
    notes:
        description: Note to set when the item is created. Existing items are not modified by this lookup.
        default: 'Generated by Ansible.'
        required: False
        type: str
    password_choice:
        description: Character set used for generating new passwords. To produce a hex password, set this to C('0123456789abcdef') and ensure I(password_length) is even. Existing passwords are never regenerated.
        default: '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'
        required: False
        type: str
    password_length:
        description: Length of the password generated when the item does not yet exist. Must be positive. When generating hex passwords (see I(password_choice)), it must also be even, otherwise the lookup fails.
        default: 60
        required: False
        type: int
    purpose:
        description: What the password is for (e.g. C(MariaDB), C(Rocky)). Combined with I(hostname) to build the item title when I(name) is not given.
        required: False
        type: str
    uris:
        description: List of URLs to attach when the item is created. Has no effect on already existing items.
        required: False
        type: list
    username:
        description: Username of the login item. Used both as a search filter and, if the item has to be created, as its username.
        required: False
        type: str
    vault:
        description:
            - Name of the Proton Pass vault the item is in, or is created in.
            - Mandatory in every lookup term. Declared as not required here, because Ansible would otherwise demand it as a plugin-wide option.
        required: False
        type: str
"""

EXAMPLES = r"""
- name: 'The normal way using this lookup plugin. Search the vault for the item using hostname, purpose and username. If not found, creates a new item called `appsrv01 - MariaDB`. Returns the item, including a `username` and a `password` subkey.'
  ansible.builtin.debug:
    msg: "{{ lookup('linuxfabrik.lfops.proton_pass_item',
        {
          'hostname': 'appsrv01',
          'purpose': 'MariaDB',
          'username': 'mariadb-monitoring',
          'vault': 'Infrastructure',
        },
      ) }}"

- name: 'If only the password is required, use the following lookup.'
  ansible.builtin.debug:
    msg: "{{ lookup('linuxfabrik.lfops.proton_pass_item',
        {
          'hostname': 'appsrv01',
          'purpose': 'MariaDB',
          'username': 'mariadb-monitoring',
          'vault': 'Infrastructure',
        },
      )['password'] }}"

- name: 'Lookup of a credential issued elsewhere. Fails instead of creating the item if it does not exist.'
  ansible.builtin.debug:
    msg: "{{ lookup('linuxfabrik.lfops.proton_pass_item',
        {
          'name': 'Mail Relay',
          'vault': 'Infrastructure',
          'create': false,
        },
      ) }}"

- name: 'Lookup by ID'
  ansible.builtin.debug:
    msg: "{{ lookup('linuxfabrik.lfops.proton_pass_item',
        {
          'id': 'pS1sMIFiAXKOUmH67-c9gRub3JgnwteNdfJ0ZuGxKijKATuE98l9CqtcgB9djbL3rAbQs-5i0nOZXJwNllrhHw==',
          'vault': 'Infrastructure',
        },
      ) }}"

- name: 'Lookup (all parameters), and - if needed - create a hex-based password (256 chars length = 128 bit hex)'
  ansible.builtin.debug:
    msg: "{{ lookup('linuxfabrik.lfops.proton_pass_item',
        {
          'hostname': 'appsrv74',
          'purpose': 'MariaDB',
          'username': 'mariadb-admin',
          'vault': 'Infrastructure',
          'password_length': 256,
          'password_choice': hex_digits,
          'notes': 'Please be careful.',
          'uris': [
            'https://www.example.com',
            'https://packages.example.com',
          ],
        },
      ) }}"
  vars:
    hex_digits: '0123456789abcdef'
"""

RETURN = r"""
_raw:
    description:
        - One item per lookup term, as C(pass-cli item list --show-secrets) returns it, plus C(username) and C(password) at the top level. The keys below are the ones of interest; the item carries a few more, such as C(flags), C(last_use_time) and C(content.extra_fields).
    type: list
    elements: dict
content:
    description: The content of the item.
    type: dict
    returned: always
    contains:
      content:
          description: The type-specific content. For a login item, a dictionary with the single key C(Login).
          type: dict
          returned: always
          sample: {'Login': {'email': '', 'password': 'linuxfabrik', 'urls': ['https://www.example.com'], 'username': 'root'}}
      note:
          description: The note of the item.
          type: str
          returned: always
          sample: 'Generated by Ansible.'
      title:
          description: Title of the item.
          type: str
          returned: always
          sample: 'appsrv01 - MariaDB'
create_time:
    description: Date/Time the item was created, in UTC.
    type: str
    returned: always
    sample: '2026-12-03T11:17:51'
id:
    description: Unique Proton Pass item ID.
    type: str
    returned: always
    sample: 'pS1sMIFiAXKOUmH67-c9gRub3JgnwteNdfJ0ZuGxKijKATuE98l9CqtcgB9djbL3rAbQs-5i0nOZXJwNllrhHw=='
modify_time:
    description: Date/Time the item was last modified, in UTC.
    type: str
    returned: always
    sample: '2026-12-03T11:17:51'
password:
    description: The password. Same as under C(content.content.Login), but at a higher level for easier access.
    type: str
    returned: always
    sample: '6VuIkoKQmCl9Yyv3xpgjU6SF2ecs6k'
share_id:
    description: ID of the share through which the session sees the vault. Differs between sessions of different tokens.
    type: str
    returned: always
state:
    description: State of the item. Always C(Active), as items in the trash are ignored.
    type: str
    returned: always
    sample: 'Active'
username:
    description: Username of the login. Same as under C(content.content.Login), but at a higher level for easier access. An empty string if the item has no username.
    type: str
    returned: always
    sample: 'root'
vault_id:
    description: ID of the vault the item is in.
    type: str
    returned: always
"""

import contextlib
import fcntl
import json
import os
import secrets
import stat
import subprocess  # nosec B404 - runs pass-cli with an argument list, never a shell
import tempfile
import time

from ansible.errors import AnsibleLookupError
from ansible.module_utils.common.text.converters import to_native
from ansible.module_utils.parsing.convert_bool import boolean
from ansible.plugins.lookup import LookupBase
from ansible.utils.display import Display
from ansible_collections.linuxfabrik.lfops.plugins.module_utils.ansible_run import (
    get_run_id,
)

display = Display()  # log prefix "lfpplp" = Linuxfabrik Proton Pass Lookup Plugin

CACHE_FILE_NAME = 'lfops_proton_pass_cache.json'
CACHE_VERSION = 2026120301

# how long a process waits for another one to finish its listing, search and create.
# covers a few calls of pass-cli, each of which can run into CLI_TIMEOUT.
MUTEX_TIMEOUT = 600

# seconds a single call of pass-cli may take. A call takes about a second, see
# DOCUMENTATION; the margin covers a slow connection to the Proton Pass API.
CLI_TIMEOUT = 60

# How many Ansible runs the cache remembers as having checked the session
# (`session_run_ids`) and, per vault, as having listed it (`sync_run_ids`). It has to be
# more than one, because playbooks run in parallel on one controller share the cache:
# with a single ID, each run takes the ID of the other one for a sign that it has not
# listed yet, so two runs call pass-cli on every lookup in turn. Capped instead of
# pruned by looking up in /proc which runs are still alive, since a run in another PID
# namespace would look dead. Same scheme as in module_utils/bitwarden.py.
MAX_RUN_IDS = 32

# without a run ID, the items of a vault are listed again after this many seconds
SYNC_INTERVAL = 60

# a failed listing is tried again after each of these delays, in seconds, against a
# hiccup of the connection to the Proton Pass API
SYNC_RETRY_DELAYS = (10, 30, 60)

# the keys a lookup term may have
TERM_KEYS = frozenset(
    (
        'create',
        'hostname',
        'id',
        'name',
        'notes',
        'password_choice',
        'password_length',
        'purpose',
        'uris',
        'username',
        'vault',
    )
)

# pass-cli errors that trying again does not cure, verified against pass-cli 2.8.0
FATAL_ERRORS = (
    'Could not find vault',
    'NotAllowed',
    'invalidated',
    'requires an authenticated client',
)
# what pass-cli reports when there is no session, verified against pass-cli 2.8.2
NO_SESSION_ERROR = 'requires an authenticated client'

# a personal access token in this variable lets the plugin log in by itself where
# there is no session, e.g. in an execution environment. `pass-cli login` reads it
# from the environment, so it never shows up in the process list. Verified against
# pass-cli 2.8.2.
TOKEN_ENV_VAR = 'PROTON_PASS_PERSONAL_ACCESS_TOKEN'  # nosec B105 - a variable name


class ProtonPassException(Exception):
    pass


class ProtonPassFatalException(ProtonPassException):
    """An error of pass-cli that trying again does not cure."""


def get_cache_dir():
    """Return a directory for the cache that only the current user can access.

    Without $XDG_RUNTIME_DIR, for example under cron or `sudo`, a fixed file name in
    /tmp would let another local user plant a cache with passwords of their choice, or
    hold the mutex. So use a directory of our own below /tmp, and refuse one that
    someone else could have prepared.
    """
    runtime_dir = os.environ.get('XDG_RUNTIME_DIR')
    if runtime_dir:
        return runtime_dir
    path = os.path.join(tempfile.gettempdir(), f'lfops-{os.getuid()}')
    try:
        os.mkdir(path, 0o700)
    except FileExistsError:
        pass
    except OSError as e:
        raise ProtonPassException(
            f'Unable to create the cache directory {path}: {to_native(e)}'
        ) from e
    st = os.lstat(path)
    if (
        not stat.S_ISDIR(st.st_mode)
        or st.st_uid != os.getuid()
        or stat.S_IMODE(st.st_mode) & 0o077
    ):
        raise ProtonPassException(
            f'{path} is not a directory that only you can access, so the Proton Pass '
            'cache is not kept there. Remove it, or set XDG_RUNTIME_DIR'
        )
    return path


def generate_password(
    password_length=60,
    password_choice='0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ',
):  # nosec B107 - this is the character set to draw from, not a password
    """Generate a random password of a given length.

    For a hex password, `password_choice` is '0123456789abcdef' and `password_length`
    is even, so the password represents full bytes.
    """
    if password_length <= 0:
        raise ValueError('Password length must be a positive integer')
    if password_choice.lower() == '0123456789abcdef' and password_length % 2 != 0:
        raise ValueError(
            'Password length must be an even number to represent full hex bytes'
        )
    return ''.join(secrets.choice(password_choice) for _ in range(password_length))


def is_run_known(run_ids, run_id):
    """Whether the Ansible run is in the list of run IDs from the cache."""
    return run_id is not None and isinstance(run_ids, list) and run_id in run_ids


def remember_run(run_ids, run_id):
    """Return the list of run IDs with the Ansible run added, see MAX_RUN_IDS."""
    if not isinstance(run_ids, list):
        run_ids = []
    if run_id is None or run_id in run_ids:
        return run_ids
    return [*run_ids, run_id][-MAX_RUN_IDS:]


def get_pretty_name(name, hostname=None, purpose=None):
    """Build the item title if none is given.

    Schemes:
    * hostname - purpose (for example "app4711 - MariaDB")
    * hostname (for example "app4711")

    Returns None if there is neither a name nor a hostname.
    """
    if name:
        return name
    if not hostname:
        return None
    return f'{hostname} - {purpose}' if purpose else hostname


def lift_credentials(item):
    """Copy username and password of a login item to the top level of the item."""
    login = item.get('content', {}).get('content', {}).get('Login', {})
    item['username'] = login.get('username', '')
    item['password'] = login.get('password', '')
    return item


class ProtonPass:
    """Client for `pass-cli`, with a cache of the login items of the vaults used.

    The cache holds the items as `pass-cli item list --show-secrets` returns them,
    grouped by vault name. Verified against pass-cli 2.8.0 on Fedora 44.
    """

    def __init__(self, cli='pass-cli'):
        self._cli = cli
        self._cache_file = os.path.join(get_cache_dir(), CACHE_FILE_NAME)
        self._cache = None
        self._mutex_fd = None
        self._load_cache()

    # --- mutex and cache ---------------------------------------------------------

    def _acquire_mutex(self, timeout=MUTEX_TIMEOUT):
        """Take the mutex, waiting at most `timeout` seconds. Use mutex() instead."""
        if self._mutex_fd is not None:
            return
        mutex_file = f'{self._cache_file}.mutex'
        try:
            fd = os.open(mutex_file, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        except OSError as e:
            raise ProtonPassException(
                f'Unable to open the mutex file {mutex_file}: {to_native(e)}'
            ) from e
        deadline = time.time() + timeout
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.time() >= deadline:
                    os.close(fd)
                    raise ProtonPassException(
                        f'Another process has held {mutex_file} for more than '
                        f'{timeout}s. Check for a hanging Ansible run using the '
                        'Proton Pass lookup'
                    ) from None
                time.sleep(0.2)
        self._mutex_fd = fd
        display.vvv(f'lfpplp - acquired mutex {mutex_file}')
        self._load_cache()

    def _release_mutex(self):
        if self._mutex_fd is None:
            return
        fcntl.flock(self._mutex_fd, fcntl.LOCK_UN)
        os.close(self._mutex_fd)
        self._mutex_fd = None
        display.vvv('lfpplp - released mutex')

    @contextlib.contextmanager
    def mutex(self, timeout=MUTEX_TIMEOUT):
        """Let only one process at a time list, search and create.

        Ansible evaluates a lookup in one worker process per host. Without the mutex,
        workers that all miss an item create it once each (verified against pass-cli
        2.8.0: five parallel creates of the same title gave five items), and each one
        overwrites the cache file with its own view of the vault. `pass-cli` itself
        does not coordinate parallel calls either. The cache is re-read once the mutex
        is held, so a process sees what the previous holder listed or created.
        """
        self._acquire_mutex(timeout)
        try:
            yield self
        finally:
            self._release_mutex()

    def _load_cache(self):
        """Load the cache from disk. If missing, unreadable, invalid, or not private to
        the current user, start empty.
        """
        try:
            with open(self._cache_file, 'r') as f:
                st = os.fstat(f.fileno())
                if st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) & 0o077:
                    display.warning(
                        f'lfpplp - ignoring {self._cache_file}, as it belongs to '
                        'another user or others can read it'
                    )
                    raise ValueError('cache file not private')
                data = json.load(f)
            if data.get('version') == CACHE_VERSION:
                self._cache = data
                display.vvv(f'lfpplp - cache loaded from {self._cache_file}')
                return
        except (OSError, ValueError):
            pass
        self._cache = {
            'version': CACHE_VERSION,
            'session_run_ids': [],
            'vaults': {},
        }
        display.vvv('lfpplp - no valid cache found, starting fresh')

    def _save_cache(self):
        """Write the cache to disk atomically, readable by its owner only."""
        try:
            fd, tmp_path = tempfile.mkstemp(
                dir=os.path.dirname(self._cache_file),
                prefix='.lfops_proton_pass_cache_',
            )
            try:
                with os.fdopen(fd, 'w') as f:
                    json.dump(self._cache, f)
                os.replace(tmp_path, self._cache_file)
                display.vvv(f'lfpplp - cache saved to {self._cache_file}')
            except Exception:
                os.unlink(tmp_path)
                raise
        except OSError:
            display.vvv(f'lfpplp - failed to save cache to {self._cache_file}')

    # --- pass-cli ----------------------------------------------------------------

    def _run(self, args, stdin=None):
        """Run pass-cli and return its stdout. Raise ProtonPassException on failure.

        Values are always passed as `--option=value`: item IDs can start with a dash,
        and `--item-id -6XyB...` makes pass-cli take the ID for an unknown option.

        pass-cli exits with 1 on every error and prints `Error: ...` to stderr, after
        tracing lines of its own, so only the text after `Error:` is reported.
        Verified against pass-cli 2.8.0 on Fedora 44.
        """
        command = [self._cli, *args]
        display.vvv(f'lfpplp - running {command[:3]}')
        try:
            result = subprocess.run(  # nosec B603 - fixed argument list, no shell
                command,
                input=stdin,
                capture_output=True,
                text=True,
                timeout=CLI_TIMEOUT,
                check=False,
            )
        except FileNotFoundError as e:
            raise ProtonPassException(
                f'`{self._cli}` not found. Install the Proton Pass CLI, see '
                'https://protonpass.github.io/pass-cli/'
            ) from e
        except subprocess.TimeoutExpired as e:
            raise ProtonPassException(
                f'`{" ".join(command[:3])}` did not finish within {CLI_TIMEOUT}s'
            ) from e
        if result.returncode != 0:
            stderr = result.stderr
            pos = stderr.find('Error:')
            if pos >= 0:
                stderr = stderr[pos + len('Error:') :]
            message = ' '.join(stderr.split())
            if any(error in message for error in FATAL_ERRORS):
                raise ProtonPassFatalException(self._explain(message))
            raise ProtonPassException(self._explain(message))
        return result.stdout

    @staticmethod
    def _explain(message):
        """Add advice to the error messages of pass-cli that need some."""
        if NO_SESSION_ERROR in message or 'invalidated' in message:
            return (
                f'{message}. There is no active pass-cli session. Run '
                '`pass-cli login --pat <token>` before running Ansible, or set '
                f'{TOKEN_ENV_VAR} to let the lookup log in; a session of a personal '
                'access token lasts two hours'
            )
        if 'NotAllowed' in message:
            return (
                f'{message}. The personal access token needs the editor role on the '
                'vault to create items: `pass-cli pat access grant '
                '--personal-access-token-name <name> --vault-name <vault> --role editor`'
            )
        return message

    def check_session(self, run_id=None):
        """Fail unless there is a pass-cli session this plugin can work with.

        Asks pass-cli only once per Ansible run, see get_run_id(), whatever other
        runs asked in the meantime. Without a session, logs in with the personal
        access token in TOKEN_ENV_VAR, if it is set. Agent sessions are refused, as
        pass-cli does not let them use `item list --show-secrets`.
        """
        if is_run_known(self._cache.get('session_run_ids'), run_id):
            display.vvv('lfpplp - session check skipped, checked in this run')
            return
        try:
            info = self._run(['info'])
        except ProtonPassException as e:
            if NO_SESSION_ERROR not in str(e):
                raise
            # without the token, `pass-cli login` would wait for a web login
            if not os.environ.get(TOKEN_ENV_VAR):
                # say so, as a token exported on the host does not reach an
                # execution environment unless ansible-navigator passes it on
                raise type(e)(
                    f'{e}. {TOKEN_ENV_VAR} is not set where the lookup runs; with '
                    'ansible-navigator, export it and list it under '
                    '`execution-environment.environment-variables.pass`'
                ) from e
            display.vvv(f'lfpplp - no session, logging in with {TOKEN_ENV_VAR}')
            try:
                self._run(['login'])
            except ProtonPassException as login_error:
                raise ProtonPassException(
                    f'Logging in to Proton Pass with the token in {TOKEN_ENV_VAR} '
                    f'failed: {login_error}'
                ) from login_error
            info = self._run(['info'])
        # `pass-cli info` reports an agent session as
        # "- Personal Access Token: [Agent] <name>", verified against pass-cli 2.8.0
        if '[Agent]' in info:
            raise ProtonPassException(
                'The pass-cli session belongs to an agent token, which this lookup '
                'does not support: Proton Pass does not let agents list items with '
                'their passwords or create items. Log in with a personal access token '
                'instead: `pass-cli logout`, then `pass-cli login --pat <token>`'
            )
        if run_id is not None:
            self._cache['session_run_ids'] = remember_run(
                self._cache.get('session_run_ids'), run_id
            )
            self._save_cache()

    def _list_items(self, vault):
        """Return the active login items of the vault, including their passwords."""
        out = self._run(
            [
                'item',
                'list',
                f'--vault-name={vault}',
                '--filter-type=login',
                '--filter-state=active',
                '--output=json',
                '--show-secrets',
            ]
        )
        try:
            return json.loads(out)['items']
        except (ValueError, KeyError, TypeError) as e:
            raise ProtonPassException(
                f'Unable to parse the item list of vault "{vault}": {to_native(e)}'
            ) from e

    def sync(
        self, vault, force=False, run_id=None, interval=SYNC_INTERVAL, retry_delays=None
    ):
        """List the items of the vault into the cache, unless it is fresh enough.

        With a `run_id`, lists a vault once per run; a listing of another run does
        not make this run list again. Without one, lists it only if the last listing
        was more than `interval` seconds ago. `force` lists it in any case. A failed
        listing is tried again after each of the `retry_delays` seconds (default
        SYNC_RETRY_DELAYS), unless trying again cannot help. Returns whether it listed.
        """
        if retry_delays is None:
            retry_delays = SYNC_RETRY_DELAYS
        cached = self._cache['vaults'].get(vault)
        if not force and cached is not None:
            if is_run_known(cached.get('sync_run_ids'), run_id):
                display.vvv(f'lfpplp - vault "{vault}" already listed in this run')
                return False
            if run_id is None and time.time() - cached['sync_timestamp'] < interval:
                display.vvv(f'lfpplp - vault "{vault}" listed recently enough')
                return False
        display.vvv(f'lfpplp - listing vault "{vault}" (force={force})')
        for delay in (*retry_delays, None):
            try:
                items = self._list_items(vault)
                break
            except ProtonPassFatalException:
                raise
            except ProtonPassException as e:
                if delay is None:
                    raise
                display.warning(
                    f'lfpplp - listing the Proton Pass vault "{vault}" failed '
                    f'({to_native(e)}), trying again in {delay}s'
                )
                time.sleep(delay)
        self._cache['vaults'][vault] = {
            'items': items,
            # keeps the other runs: the cache they share is as fresh for them
            'sync_run_ids': remember_run((cached or {}).get('sync_run_ids'), run_id),
            'sync_timestamp': time.time(),
        }
        self._save_cache()
        return True

    def get_items(self, vault, name, username=None):
        """Return the cached items of the vault whose title and username match exactly.

        pass-cli reports an unset username as an empty string, so None and '' are the
        same here.
        """
        username = username or ''
        matching_items = []
        for item in self._cache['vaults'][vault]['items']:
            content = item.get('content', {})
            login = content.get('content', {}).get('Login')
            if login is None:
                continue
            if content.get('title') == name and login.get('username', '') == username:
                matching_items.append(item)
        display.vvv(f'lfpplp - found {len(matching_items)} matching item(s)')
        return matching_items

    def get_item_by_id(self, vault, item_id):
        """Return the item with this ID. Looks in the cache first, then asks pass-cli,
        as the item may have been created elsewhere since the last listing.
        """
        for item in self._cache['vaults'][vault]['items']:
            if item.get('id') == item_id:
                display.vvv('lfpplp - found item in cache')
                return item
        display.vvv('lfpplp - item not in cache, asking pass-cli')
        try:
            item = self._view_item(vault, item_id)
        except ProtonPassFatalException:
            raise
        except ProtonPassException as e:
            raise ProtonPassException(
                f'Item with id {item_id} not found in vault "{vault}": {e}'
            ) from e
        if item.get('state') != 'Active':
            raise ProtonPassException(f'Item with id {item_id} is in the trash')
        if 'Login' not in item.get('content', {}).get('content', {}):
            raise ProtonPassException(f'Item with id {item_id} is not a login item')
        return item

    def _view_item(self, vault, item_id):
        out = self._run(
            [
                'item',
                'view',
                f'--vault-name={vault}',
                f'--item-id={item_id}',
                '--output=json',
            ]
        )
        try:
            return json.loads(out)['item']
        except (ValueError, KeyError, TypeError) as e:
            raise ProtonPassException(
                f'Unable to parse item {item_id}: {to_native(e)}'
            ) from e

    def create_item(self, vault, name, username, password, uris=None, notes=None):
        """Create a login item and return it as `pass-cli item view` reports it.

        The template goes through stdin, so the password does not show up in the
        process list. `item create login` prints the ID of the new item and ignores a
        note in the template, so the note is set by a second call. Verified against
        pass-cli 2.8.0 on Fedora 44.
        """
        display.vvv(f'lfpplp - creating item "{name}"')
        template = {
            'password': password,
            'title': name,
            'urls': uris or [],
            'username': username or '',
        }
        item_id = self._run(
            ['item', 'create', 'login', f'--vault-name={vault}', '--from-template=-'],
            stdin=json.dumps(template),
        ).strip()
        if notes:
            self._run(
                [
                    'item',
                    'update',
                    f'--vault-name={vault}',
                    f'--item-id={item_id}',
                    f'--field=note={notes}',
                ]
            )
        item = self._view_item(vault, item_id)
        self._cache['vaults'][vault]['items'].append(item)
        self._save_cache()
        return item


class LookupModule(LookupBase):
    def run(self, terms, variables=None, **kwargs):
        self.set_options(var_options=variables, direct=kwargs)

        # one lookup at a time on this controller, so parallel workers do not all
        # create the same missing item
        try:
            pp = ProtonPass()
            with pp.mutex():
                return self._run_under_mutex(pp, terms)
        except ProtonPassException as e:
            raise AnsibleLookupError(to_native(e)) from e

    def _run_under_mutex(self, pp, terms):
        run_id = get_run_id()
        pp.check_session(run_id=run_id)

        ret = []
        for term in terms:
            display.vvv(f'lfpplp - run - lookup term: {term}')
            if not isinstance(term, dict):
                raise AnsibleLookupError(
                    f'Expected a dictionary as lookup term, got: {term}'
                )
            unknown_keys = sorted(set(term) - TERM_KEYS)
            if unknown_keys:
                raise AnsibleLookupError(
                    f'Unknown key(s) {", ".join(unknown_keys)} in the lookup term '
                    f'{term}. Proton Pass items are found by "vault", title and '
                    '"username"; see `ansible-doc -t lookup '
                    'linuxfabrik.lfops.proton_pass_item`'
                )
            try:
                create_term = boolean(term.get('create', True), strict=True)
            except TypeError as e:
                raise AnsibleLookupError(
                    f'Invalid value for "create" in the lookup term {term}: '
                    f'{to_native(e)}'
                ) from e
            create = create_term and self.get_option('create')
            hostname = term.get('hostname', None)
            id_ = term.get('id', None)
            name = term.get('name', None)
            notes = term.get('notes', 'Generated by Ansible.')
            password_length = term.get('password_length', 60)
            password_choice = term.get(
                'password_choice',
                '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ',
            )
            purpose = term.get('purpose', None)
            uris = term.get('uris', [])
            username = term.get('username', None)
            vault = term.get('vault', None)

            # a username of only whitespace counts as none, as in the Bitwarden lookup
            if isinstance(username, str) and not username.strip():
                username = None

            if not vault:
                raise AnsibleLookupError(
                    f'"vault" is missing in the lookup term {term}'
                )

            synced = pp.sync(vault, run_id=run_id)

            if id_:
                display.vvv(f'lfpplp - run - get item by id: {id_}')
                ret.append(lift_credentials(pp.get_item_by_id(vault, id_)))
                continue

            name = get_pretty_name(name, hostname, purpose)
            if not name:
                raise AnsibleLookupError(
                    f'Neither "id", "name" nor "hostname" is set in the lookup term {term}'
                )
            display.vvv(f'lfpplp - run - get item: {name}')
            result = pp.get_items(vault, name, username)
            if not result and not synced:
                # the vault is only listed once per run, so an item created since then
                # outside of this run would be missing from the cache and created a
                # second time
                display.vvv('lfpplp - run - not in the cache, listing before creating')
                synced = pp.sync(vault, force=True, run_id=run_id)
                result = pp.get_items(vault, name, username)

            if len(result) > 1:
                raise AnsibleLookupError(
                    f'Found {len(result)} Proton Pass items titled "{name}" with '
                    f'username "{username or ""}" in vault "{vault}", cannot decide '
                    'which one to use. Aborting'
                )

            if len(result) == 1:
                display.vvv('lfpplp - run - found existing item')
                ret.append(lift_credentials(result[0]))
                continue

            if not create:
                # the user declared that this run or this term must not mint new secrets
                reason = (
                    '"create": false in the lookup term'
                    if not create_term
                    else 'LFOPS_PROTON_PASS_LOOKUP_ITEM_CREATE=false or create in '
                    'ansible.cfg'
                )
                raise AnsibleLookupError(
                    f'Proton Pass item "{name}" not found in vault "{vault}", and item '
                    f'creation is disabled ({reason}). Aborting'
                )

            display.vvv('lfpplp - run - no item found, generating a new one')
            try:
                password = generate_password(password_length, password_choice)
            except ValueError as e:
                raise AnsibleLookupError(to_native(e)) from e
            try:
                item = pp.create_item(vault, name, username, password, uris, notes)
            except ProtonPassException as create_error:
                # pass-cli can fail after the item exists, for example when setting the
                # note, so look again, which also keeps the next lookup from creating a
                # second one. The error of the create is the one to report.
                try:
                    pp.sync(vault, force=True, run_id=run_id, retry_delays=())
                    exists = bool(pp.get_items(vault, name, username))
                except ProtonPassException as e:
                    display.warning(
                        f'lfpplp - could not check whether Proton Pass item "{name}" '
                        f'exists after creating it failed ({to_native(e)}). Check '
                        f'vault "{vault}" for it'
                    )
                    exists = False
                if exists:
                    display.warning(
                        f'lfpplp - creating Proton Pass item "{name}" in vault '
                        f'"{vault}" reported an error, but the item exists. Check it'
                    )
                raise create_error
            display.vvv('lfpplp - run - item created')
            ret.append(lift_credentials(item))

        # always returns a list of dicts; see the RETURN block above for the shape
        return ret
