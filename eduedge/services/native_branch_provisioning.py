"""EduEdge client of the optional merchant-local branch provisioning contract."""

from __future__ import annotations

import frappe
from frappe import _


def _provider(hook: str):
	providers = frappe.get_hooks(hook, default=[])
	if len(providers) > 1:
		frappe.throw(_("Shared branch configuration is ambiguous."), frappe.PermissionError)
	return frappe.get_attr(providers[0]) if providers else None


def provisioning_enabled():
	provider = _provider("processedge_branch_provisioning_enabled_providers")
	return bool(provider and provider("eduedge"))


def provision_new_school_branch(doc):
	if not provisioning_enabled():
		return None
	provider = _provider("processedge_school_branch_provisioning_providers")
	if not provider:
		frappe.throw(_("Shared branch setup is unavailable."), frappe.ValidationError)
	return provider(doc)


def school_branch_is_bound(source_record: str) -> bool:
	provider = _provider("processedge_school_branch_bound_providers")
	return bool(provider and provider(source_record))


def reusable_options(company: str | None, txt: str = ""):
	if frappe.session.user == "Guest":
		frappe.throw(_("Authentication required."), frappe.PermissionError)
	if not provisioning_enabled() or not company:
		return []
	if not frappe.has_permission("EduEdge School Branch", "create"):
		return []
	provider = _provider("processedge_school_branch_reuse_providers")
	if not provider:
		return []
	return provider(company, txt)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def reusable_branch_query(doctype, txt, searchfield, start, page_len, filters):
	if doctype != "Branch":
		return []
	filters = frappe.parse_json(filters) or {}
	choices = reusable_options(filters.get("company"), txt)
	return [(row["value"],) for row in choices[int(start) : int(start) + int(page_len)]]
