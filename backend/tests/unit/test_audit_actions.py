"""The audit log's Action menu offers every action the API records, and only those (D-153).

The menu is a list in the frontend (AuditPage.tsx); the actions are the names passed to
audit.record across the backend. If they drift apart, the admin either cannot filter on an action
that happens or is offered one that never can. It does not check that a screen calls each
endpoint: that was the D-153 problem, found by reading the code."""

import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
AUDIT_PAGE = BACKEND.parent / "frontend" / "src" / "pages" / "admin" / "AuditPage.tsx"


def recorded_actions() -> set[str]:
    actions: set[str] = set()
    for path in (BACKEND / "app").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        # Over the whole file, so a call wrapped over several lines is still found (R69-01).
        actions |= set(re.findall(r'audit\.record\(\s*\w+,\s*\w+,\s*"([a-z_]+)"', text))
        # Range changes pass their action through one helper (api/admin.py).
        for line in text.splitlines():
            if "_change_ranges(" in line and not line.lstrip().startswith("def "):
                actions |= set(re.findall(r'"([a-z_]+)"', line))
    return actions


def menu_actions() -> set[str]:
    page = AUDIT_PAGE.read_text(encoding="utf-8")
    start = page.index("const ACTIONS")
    return set(re.findall(r'"([a-z_]+)"', page[start:page.index("];", start)]))


def test_the_action_menu_matches_the_actions_the_api_records():
    recorded, menu = recorded_actions(), menu_actions()
    assert recorded, "no audit.record calls found: the search pattern is broken"
    assert menu - recorded == set(), "in the menu but never recorded"
    assert recorded - menu == set(), "recorded but missing from the menu"
