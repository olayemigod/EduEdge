from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cint, nowdate

from eduedge.education.custom_fields import BRANCH_FIELD
from eduedge.services.branch_context import get_active_branch_context
from eduedge.services.institution_context import get_effective_institution_context
from eduedge.services.setup_readiness import get_setup_readiness


def _require_login() -> None:
	if frappe.session.user == "Guest":
		frappe.throw(_("Authentication required."), frappe.PermissionError)


def _permission_aware_count(doctype: str, filters: dict) -> int:
	"""Count only records visible through the current user's Frappe permissions."""
	if not frappe.has_permission(doctype, "read", user=frappe.session.user):
		return 0
	try:
		rows = frappe.get_list(
			doctype,
			filters=filters,
			fields=[{"COUNT": "*", "as": "count"}],
			limit_page_length=1,
		)
	except (frappe.PermissionError, frappe.DoesNotExistError):
		return 0
	return cint((rows[0] if rows else {}).get("count"))


def _count_for_branches(
	doctype: str,
	branches: list[str],
	extra_filters: dict | None = None,
	*,
	fieldname: str | None = None,
) -> int:
	if not branches or not frappe.db.exists("DocType", doctype):
		return 0
	meta = frappe.get_meta(doctype)
	resolved_fieldname = fieldname
	if not resolved_fieldname:
		if meta.has_field(BRANCH_FIELD):
			resolved_fieldname = BRANCH_FIELD
		elif meta.has_field("school_branch"):
			resolved_fieldname = "school_branch"
	if not resolved_fieldname or not meta.has_field(resolved_fieldname):
		return 0
	branch_filter: str | list = branches[0] if len(branches) == 1 else ["in", branches]
	filters = {resolved_fieldname: branch_filter, **(extra_filters or {})}
	return _permission_aware_count(doctype, filters)


def _shared_home_directory():
	providers = frappe.get_hooks("processedge_branch_reporting_providers", default=[])
	if not providers:
		return None
	if len(providers) != 1:
		frappe.throw(_("Shared branch configuration is ambiguous."), frappe.PermissionError)
	return frappe.get_attr(providers[0])("eduedge", user=frappe.session.user)


def _resolve_home_scope(context, directory, reporting_scope="", reporting_target=""):
	"""Resolve one explicit read scope without changing campus or user defaults."""
	allowed = context["allowed_branches"]
	if directory is not None:
		mapped = {row["source_name"] for row in directory.get("choices") or []}
		allowed = [row for row in allowed if row["name"] in mapped]
		active_source = (directory.get("active") or {}).get("source_name")
		working = next((row for row in allowed if row["name"] == active_source), None)
	else:
		working = context.get("current_branch")
		if working and not working.get("name"):
			working = None
	options = []
	if context.get("can_view_all_branches"):
		for company in context.get("all_branch_companies") or []:
			if any(row.get("company") == company for row in allowed):
				options.append({"type": "company", "target": company, "label": _("All permitted branches · {0}").format(company)})
		institutions = {row["name"]: row for row in context.get("allowed_institutions") or []}
		for name in context.get("all_branch_institutions") or []:
			if name in institutions and any(row.get("institution") == name for row in allowed):
				options.append({"type": "institution", "target": name, "label": _("All permitted campuses · {0}").format(institutions[name].get("institution_name") or name)})
	if reporting_scope or reporting_target:
		if not any(row["type"] == reporting_scope and row["target"] == reporting_target for row in options):
			frappe.throw(_("You do not have access to the selected reporting scope."), frappe.PermissionError)
		if reporting_scope == "institution":
			institution = reporting_target
			company = institutions[institution].get("company")
		else:
			institution = None
			company = reporting_target
		rows = [row for row in allowed if row.get("company") == company and (not institution or row.get("institution") == institution)]
		return allowed, working, None, company, institution, rows, options, True
	if directory is None and context.get("active_scope") == "all" and context.get("can_view_all_branches"):
		company = context.get("active_company")
		institution = context.get("active_institution") if context.get("active_access_scope") == "institution_all" else None
		# An institution view must never fall back to all branches in its Company.
		kind = "institution" if context.get("active_access_scope") == "institution_all" else "company"
		target = institution if kind == "institution" else company
		if any(row["type"] == kind and row["target"] == target for row in options):
			rows = [row for row in allowed if row.get("company") == company and (not institution or row.get("institution") == institution)]
			return allowed, working, context.get("current_branch"), company, institution, rows, options, True
	return allowed, working, working, (working or {}).get("company"), (working or {}).get("institution"), [working] if working else [], options, False


@frappe.whitelist()
def get_home_context(reporting_scope="", reporting_target="") -> dict:
	"""Return permission-safe context for the EdgeSuite UI EduEdge home page."""
	_require_login()

	branch_context = get_active_branch_context()
	directory = _shared_home_directory()
	allowed_branches, working_branch, current_branch, active_company, active_institution, scoped_branches, report_options, consolidated = _resolve_home_scope(
		branch_context, directory, reporting_scope, reporting_target
	)
	branch_names = [row["name"] for row in scoped_branches]
	institution_context = get_effective_institution_context(
		company=active_company,
		institution=active_institution,
		branch=(current_branch or {}).get("name"),
		use_active_branch=directory is None and not consolidated,
	)
	readiness = get_setup_readiness()
	full_name = frappe.db.get_value("User", frappe.session.user, "full_name") or frappe.session.user
	all_branch_options = [
		{
			"value": f'{branch_context["all_branches_key"]}::{company}',
			"company": company,
			"label": _("All Branches · {0}").format(company),
		}
		for company in branch_context.get("all_branch_companies") or []
	]

	return {
		"product": "EduEdge",
		"user": {"name": frappe.session.user, "full_name": full_name},
		"tenant_name": institution_context.get("institution_name")
		or active_company
		or readiness.get("school", {}).get("default_company"),
		"current_institution": {
			"name": institution_context.get("institution") or "",
			"institution_name": institution_context.get("institution_name") or "",
			"institution_type": institution_context.get("institution_type") or "",
			"institution_type_name": institution_context.get("institution_type_name") or "",
		},
		"current_branch": current_branch,
		"allowed_branches": allowed_branches,
		"active_scope": "all" if consolidated else "branch",
		"working_branch": working_branch,
		"report_options": report_options,
		"reporting_scope": reporting_scope,
		"reporting_target": reporting_target,
		"managed_working_branch": directory is not None,
		"no_branch_access": not bool(allowed_branches),
		"active_company": active_company,
		"active_label": (working_branch or {}).get("branch_name") or _("Select Branch"),
		"institution_context": institution_context,
		"all_branches_key": branch_context["all_branches_key"],
		"all_branch_options": all_branch_options,
		"can_switch_branch": branch_context["can_switch_branch"],
		"can_view_all_branches": branch_context["can_view_all_branches"],
		"branch_access_enforced": branch_context["enforcement_enabled"],
		"can_manage_branch_access": bool({"System Manager", "EduEdge Super Administrator", "EduEdge Administrator"}.intersection(frappe.get_roles(frappe.session.user))),
		"requires_branch_selection": not consolidated and not bool(working_branch),
		"readiness": {
			"ready": bool(readiness.get("ready")),
			"blocker_count": len(readiness.get("blockers") or []),
			"warning_count": len(readiness.get("warnings") or []),
		},
		"counts": {
			"students": _count_for_branches("Student", branch_names, {"enabled": 1}),
			"applicants": _count_for_branches(
				"Student Applicant",
				branch_names,
				{"application_status": ["in", ["Applied", "Approved"]]},
			),
			"admissions": _count_for_branches(
				"Student Admission", branch_names, {"published": 1}
			),
			"program_offerings": _count_for_branches(
				"EduEdge Program Offering", branch_names, {"is_active": 1}
			),
			"student_groups": _count_for_branches(
				"Student Group", branch_names, {"disabled": 0}
			),
			"today_schedules": _count_for_branches(
				"Course Schedule", branch_names, {"schedule_date": nowdate()}
			),
			"assessment_plans": _count_for_branches(
				"Assessment Plan", branch_names, {"docstatus": ["!=", 2]}
			),
			"pending_result_approvals": _count_for_branches(
				"EduEdge Result Publication", branch_names, {"status": "Pending Approval"}
			),
			"pending_progression_reviews": _count_for_branches(
				"EduEdge Report Card Review", branch_names, {"progression_status": "Recommended"}
			),
		},
	}
