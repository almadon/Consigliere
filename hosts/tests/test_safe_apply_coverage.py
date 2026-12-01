"""Safe apply is the rule (decision 34): a role that writes configuration and manages a service goes through safe_apply,
or is listed in safe_apply_coverage.yml with the reason. The list of roles still to convert can only get shorter.

This is a role-level check of the task files. It does not prove that every file of a covered role goes through
safe_apply, and it cannot see a service that is started only through another role (the platform's schedule or boot_task).
"""
import glob
import os
import unittest

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ROLES = os.path.join(HERE, "..", "roles")
LIST = os.path.join(HERE, "safe_apply_coverage.yml")
WRITES = {"template", "copy", "lineinfile", "blockinfile", "replace", "ini_file", "assemble"}
SERVICES = {"service", "systemd", "systemd_service", "docker_compose_v2", "docker_container"}


def walk(tasks):
    for task in tasks or []:
        if isinstance(task, dict):
            yield task
            for key in ("block", "rescue", "always"):
                yield from walk(task.get(key))


def role_facts(role):
    writes = service = safe = False
    files = glob.glob(os.path.join(ROLES, role, "tasks", "**", "*.yml"), recursive=True)
    files += glob.glob(os.path.join(ROLES, role, "handlers", "*.yml"))
    for path in files:
        with open(path) as fh:
            for task in walk(yaml.safe_load(fh)):
                modules = {key.split(".")[-1] for key in task}
                writes = writes or bool(modules & WRITES)
                service = service or bool(modules & SERVICES)
                for verb in ("include_role", "import_role"):
                    call = task.get(f"ansible.builtin.{verb}") or task.get(verb)
                    if isinstance(call, dict):
                        safe = safe or call.get("name") == "safe_apply"
                        service = service or (call.get("name") == "platform" and call.get("tasks_from") == "service")
    return writes, service, safe


class SafeApplyCoverage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(LIST) as fh:
            data = yaml.safe_load(fh)
        cls.exempt, cls.pending, cls.limit = data["exempt"], data["pending"], data["pending_limit"]
        cls.facts = {role: role_facts(role) for role in sorted(os.listdir(ROLES)) if os.path.isdir(os.path.join(ROLES, role))}
        cls.needs = {role for role, (writes, service, safe) in cls.facts.items() if writes and service and not safe}

    def test_every_service_role_is_covered_or_listed(self):
        unlisted = sorted(self.needs - set(self.pending) - set(self.exempt))
        self.assertEqual(unlisted, [], "these roles write configuration and manage a service without safe_apply. Use safe_apply "
                                       "(hosts/roles/safe_apply/README.md); if it truly cannot, list the role as exempt with why")

    def test_the_lists_hold_no_stale_entries(self):
        stale = sorted((set(self.pending) | set(self.exempt)) - self.needs)
        self.assertEqual(stale, [], "these roles now use safe_apply, or no longer need it, or do not exist: remove them from "
                                    "safe_apply_coverage.yml (and lower pending_limit)")

    def test_the_pending_list_only_shrinks(self):
        self.assertEqual(len(self.pending), self.limit,
                         "pending_limit must equal the number of pending roles. Lower it when you convert one. Raising it "
                         "means adding a role without safe_apply, which decision 34 does not allow")

    def test_every_entry_says_why(self):
        for role, why in list(self.exempt.items()) + list(self.pending.items()):
            self.assertTrue(isinstance(why, str) and len(why) > 10, role)

    def test_a_role_is_not_in_both_lists(self):
        self.assertEqual(sorted(set(self.exempt) & set(self.pending)), [])


if __name__ == "__main__":
    unittest.main()
