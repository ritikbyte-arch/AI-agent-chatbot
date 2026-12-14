"""Schema-driven forms for write operations handled by the tool-calling agent.

The write tool's input schema defines the fields. The model collects them conversationally and calls the
write tool. The code then validates the arguments, requires any fresh pre-checks (for example a duplicate
search), creates an approval preview and prepares the HIS screen. No per-workflow state machine is involved.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .workflow_engine import sanitize_ui_actions


@dataclass(frozen=True)
class FormSpec:
    tool: str
    route: str
    screen_title: str
    open_button: str | None = None
    # Tool argument -> screen field id, for arguments whose names differ on the screen.
    screen_fields: tuple[tuple[str, str], ...] = ()
    # Read tools that must succeed in the same request before a preview (fresh duplicate or existence checks).
    prechecks: tuple[str, ...] = ()
    guidance: str = ""
    # False when the screen's form only adds records: filling it for an edit would let Save create a duplicate.
    fill_screen: bool = True

    def screen_actions(self, arguments: dict[str, Any], authorized_routes: set[str]) -> list[dict[str, Any]]:
        renamed = dict(self.screen_fields)
        fields = {renamed.get(key, key): str(value) for key, value in arguments.items()
                  if value not in (None, "") and "password" not in key.casefold()}
        actions: list[dict[str, Any]] = [{"type": "navigate", "route": self.route, "title": self.screen_title}]
        if not self.fill_screen:
            return sanitize_ui_actions(actions, authorized_routes)
        if self.open_button:
            actions.append({"type": "click_button", "label": self.open_button})
        actions.append({"type": "fill_fields", "fields": fields})
        return sanitize_ui_actions(actions, authorized_routes)


FORMS: dict[str, FormSpec] = {spec.tool: spec for spec in (
    FormSpec(
        tool="register_his_patient", route="patient-registration", screen_title="Patient Registration",
        prechecks=("search_patients",),
        guidance="Before proposing, search existing patients by mobile number (search_patients) and "
                 "tell the user about any likely duplicate. Pass State, District and City exactly as the user "
                 "says them (or 'default' for the branch default); if they are missing or not found, the reply "
                 "lists valid options to ask about.",
    ),
    FormSpec(
        tool="create_his_user", route="user-master", screen_title="User Master", open_button="Add New User",
        prechecks=("list_roles_and_users",),
        guidance="Check existing users and roles first (list_roles_and_users) so the user name is not "
                 "taken and the role exists. Ask the user to type the password on screen rather than in chat when "
                 "possible.",
    ),
    FormSpec(
        tool="create_his_role", route="role-master", screen_title="Role Master", open_button="Add Role",
        prechecks=("list_roles_and_users",),
        guidance="Check existing roles first (list_roles_and_users); do not create a duplicate role.",
    ),
    FormSpec(
        tool="update_his_user", route="user-master", screen_title="User Master",
        prechecks=("list_roles_and_users",),
        guidance="Find the user first (list_roles_and_users) and change only what the user asked for.",
    ),
    FormSpec(
        tool="update_user_status", route="user-master", screen_title="User Master",
        prechecks=("list_roles_and_users",),
        guidance="Find the user first (list_roles_and_users) and confirm which user to activate or deactivate.",
    ),
    FormSpec(
        tool="assign_user_role_and_access", route="user-authorization", screen_title="User Authorization",
        prechecks=("list_roles_and_users",),
        guidance="Resolve the exact user and role IDs with list_roles_and_users before proposing.",
    ),
    FormSpec(
        tool="create_update_vendor", route="vendor-master", screen_title="Medical Vendor Master",
        prechecks=("get_vendors",), fill_screen=False,
        guidance="Call get_vendors first.",
    ),
    FormSpec(
        tool="set_vendor_status", route="vendor-master", screen_title="Medical Vendor Master",
        prechecks=("get_vendors",), fill_screen=False,
        guidance="Call get_vendors first.",
    ),
)}


def tool_description(name: str, description: str) -> str:
    form = FORMS.get(name)
    return f"{description} {form.guidance}".strip() if form and form.guidance else description


def missing_prechecks(name: str, tool_results: list[dict[str, Any]]) -> list[str]:
    form = FORMS.get(name)
    if form is None:
        return []
    done = {item["tool"] for item in tool_results if (item.get("result") or {}).get("ok")}
    return [tool for tool in form.prechecks if tool not in done]
