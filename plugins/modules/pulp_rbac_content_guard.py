#!/usr/bin/python

# copyright (c) 2026, Linuxfabrik GmbH
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)


# Vendored from the pull request that adds `rbac_content_guard` to pulp.squeezer, until a
# squeezer release ships it. Local patches, keep on re-sync: the module name in DOCUMENTATION
# and EXAMPLES. See docs/developer-guide/upstream.md.

DOCUMENTATION = r"""
---
module: pulp_rbac_content_guard
short_description: Manage RBAC content guards of a pulp api server instance
description:
  - "This performs CRUD operations on RBAC content guards in a pulp api server instance."
  - "It also manages which users and groups hold the download role on the guard."
options:
  name:
    description:
      - Name of the content guard to query or manipulate
    type: str
  description:
    description:
      - Description of the content guard
    type: str
  users:
    description:
      - Exact list of users that hold the download role on the content guard.
      - Users missing from the list lose the download role on the content guard.
      - Roles assigned for the whole domain or instance are neither counted nor removed.
      - With the default access policy, Pulp gives the user that creates the content guard the
        download role and the owner role on it.
      - If omitted, the download role assignments of users are left untouched.
    type: list
    elements: str
  groups:
    description:
      - Exact list of groups that hold the download role on the content guard.
      - Groups missing from the list lose the download role on the content guard.
      - Roles assigned for the whole domain or instance are neither counted nor removed.
      - If omitted, the download role assignments of groups are left untouched.
    type: list
    elements: str
extends_documentation_fragment:
  - pulp.squeezer.pulp.entity_state
  - pulp.squeezer.pulp
author:
  - Linuxfabrik GmbH (@Linuxfabrik)
"""

EXAMPLES = r"""
- name: Read list of RBAC content guards from pulp api server
  linuxfabrik.lfops.pulp_rbac_content_guard:
    pulp_url: https://pulp.example.org
    username: admin
    password: password
  register: guard_status
- name: Report pulp RBAC content guards
  debug:
    var: guard_status

- name: Create an RBAC content guard and let exactly one group download through it
  linuxfabrik.lfops.pulp_rbac_content_guard:
    pulp_url: https://pulp.example.org
    username: admin
    password: password
    name: new_rbac_guard
    description: A brand new RBAC content guard
    groups:
      - customers
    state: present

- name: Delete an RBAC content guard
  linuxfabrik.lfops.pulp_rbac_content_guard:
    pulp_url: https://pulp.example.org
    username: admin
    password: password
    name: new_rbac_guard
    state: absent
"""

RETURN = r"""
  content_guards:
    description: List of RBAC content guards
    type: list
    returned: when no name is given
  content_guard:
    description:
      - RBAC content guard details
      - C(users) and C(groups) list everyone with the download permission, including holders of
        a role for the whole domain or instance.
    type: dict
    returned: when name is given
"""


import traceback

from ansible_collections.pulp.squeezer.plugins.module_utils.pulp_glue import PulpEntityAnsibleModule

try:
    from pulp_glue.core.context import (
        PulpGroupContext,
        PulpRbacContentGuardContext,
        PulpUserContext,
    )

    PULP_GLUE_IMPORT_ERR = None
except ImportError:
    PULP_GLUE_IMPORT_ERR = traceback.format_exc()
    PulpGroupContext = None
    PulpRbacContentGuardContext = None
    PulpUserContext = None


class PulpRbacContentGuardAnsibleModule(PulpEntityAnsibleModule):
    def process_converge(self, desired_entity, defaults=None):
        # Who may download is not an attribute of the guard, but a role assignment on it.
        desired = {}
        if desired_entity is not None:
            for key in ["users", "groups"]:
                value = desired_entity.pop(key, None)
                if value is not None:
                    desired[key] = set(value)
        changed, before, after = super().process_converge(desired_entity, defaults=defaults)
        if after is None:
            return changed, before, after

        creator = None
        if self.check_mode:
            # Fake the read-only fields of a guard that is about to be created, including the
            # roles that the default access policy gives its creator. Holders of a role for the
            # whole domain or instance are not faked.
            after.setdefault("users", [])
            after.setdefault("groups", [])
            if before is None and self.params["username"]:
                creator = self.params["username"]
                after["users"] = [{"username": creator}]
        if not desired:
            return changed, before, after

        # The fields "users" and "groups" of the guard also list holders of a role for the whole
        # domain or instance, which remove_role cannot take away. Compare against the download
        # role on this guard only.
        actual = {"users": set(), "groups": set()}
        if before is not None or not self.check_mode:
            for assignment in self.context.list_roles()["roles"]:
                if assignment["role"] == self.context.DOWNLOAD_ROLE:
                    actual["users"].update(assignment["users"])
                    actual["groups"].update(assignment["groups"])
        elif creator:
            actual["users"].add(creator)
        missing = {key: sorted(desired[key] - actual[key]) for key in desired}
        superfluous = {key: sorted(actual[key] - desired[key]) for key in desired}
        if not any(missing.values()) and not any(superfluous.values()):
            return changed, before, after

        # Fail on unknown names in check mode too, instead of only on the real run.
        new_users = [
            PulpUserContext(self.pulp_ctx, entity={"username": user}).entity
            for user in missing.get("users", [])
        ]
        new_groups = [
            PulpGroupContext(self.pulp_ctx, entity={"name": group}).entity
            for group in missing.get("groups", [])
        ]

        if self.check_mode:
            after = dict(after)
            after["users"] = [
                user
                for user in after["users"]
                if user["username"] not in superfluous.get("users", [])
            ] + new_users
            after["groups"] = [
                group
                for group in after["groups"]
                if group["name"] not in superfluous.get("groups", [])
            ] + new_groups
        else:
            if any(missing.values()):
                self.context.assign(
                    users=missing.get("users", []), groups=missing.get("groups", [])
                )
            if any(superfluous.values()):
                self.context.remove(
                    users=superfluous.get("users", []), groups=superfluous.get("groups", [])
                )
            # Re-read the guard to report its real state.
            self.context.pulp_href = after["pulp_href"]
            after = self.context.entity
        return True, before, after


def main():
    with PulpRbacContentGuardAnsibleModule(
        context_class=PulpRbacContentGuardContext,
        entity_singular="content_guard",
        entity_plural="content_guards",
        import_errors=[("pulp-glue", PULP_GLUE_IMPORT_ERR)],
        argument_spec={
            "name": {},
            "description": {},
            "users": {"type": "list", "elements": "str"},
            "groups": {"type": "list", "elements": "str"},
        },
        required_if=[("state", "present", ["name"]), ("state", "absent", ["name"])],
    ) as module:
        natural_key = {"name": module.params["name"]}
        desired_attributes = {}
        if module.params["description"] is not None:
            # In case of an empty string we nullify the description
            desired_attributes["description"] = module.params["description"]
        for key in ["users", "groups"]:
            if module.params[key] is not None:
                desired_attributes[key] = module.params[key]

        module.process(natural_key, desired_attributes)


if __name__ == "__main__":
    main()
