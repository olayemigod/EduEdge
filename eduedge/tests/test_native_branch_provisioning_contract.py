"""Source and isolated controller checks for the native Branch identity contract."""

import ast
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

BASE = Path(__file__).resolve().parents[1]
BRANCH = BASE / "eduedge/doctype/eduedge_school_branch"


class NativeBranchProvisioningTests(unittest.TestCase):
	def setUp(self):
		fake = ModuleType("frappe")
		fake._ = lambda msg: msg
		fake.ValidationError = ValueError
		fake.throw = lambda msg, err: (_ for _ in ()).throw(err(msg))
		model = ModuleType("frappe.model")
		document = ModuleType("frappe.model.document")
		document.Document = object
		utils = ModuleType("frappe.utils")
		utils.validate_email_address = Mock()
		custom = ModuleType("eduedge.education.custom_fields")
		custom.BRANCH_FIELD = "custom_school_branch"
		service = ModuleType("eduedge.services.native_branch_provisioning")
		service.provision_new_school_branch = Mock()
		service.provisioning_enabled = Mock(return_value=True)
		service.school_branch_is_bound = Mock(return_value=False)
		spec = importlib.util.spec_from_file_location(
			"school_branch_under_test", BRANCH / "eduedge_school_branch.py"
		)
		self.module = importlib.util.module_from_spec(spec)
		with patch.dict(
			sys.modules,
			{
				"frappe": fake,
				"frappe.model": model,
				"frappe.model.document": document,
				"frappe.utils": utils,
				"eduedge.education.custom_fields": custom,
				"eduedge.services.native_branch_provisioning": service,
			},
		):
			spec.loader.exec_module(self.module)
		self.cls = self.module.EduEdgeSchoolBranch
		self.service = service

	def doc(self, new=False, branch="HQ", company="Company A", institution="School A", before_branch="HQ"):
		doc = self.cls()
		doc.name = "CAMPUS"
		doc.native_branch = branch
		doc.company = company
		doc.institution = institution
		doc.is_new = lambda: new
		doc.get_doc_before_save = lambda: SimpleNamespace(
			native_branch=before_branch, company="Company A", institution="School A"
		)
		return doc

	def test_native_branch_link_field(self):
		meta = json.loads((BRANCH / "eduedge_school_branch.json").read_text())
		field = next(f for f in meta["fields"] if f["fieldname"] == "native_branch")
		self.assertEqual((field["fieldtype"], field["options"]), ("Link", "Branch"))

	def test_native_identity_immutable(self):
		for values in ({"branch": "East"}, {"company": "Company B"}, {"institution": "School B"}):
			with self.assertRaisesRegex(ValueError, "cannot be reassigned"):
				self.doc(**values)._validate_native_branch_identity()

	def test_legacy_binding_without_new_field_also_locks_institution(self):
		self.service.school_branch_is_bound.return_value = True
		with self.assertRaises(ValueError):
			self.doc(branch="", before_branch="", institution="School B")._validate_native_branch_identity()

	def test_unchanged_identity_and_new_campus(self):
		self.doc()._validate_native_branch_identity()
		doc = self.doc(new=True, branch="")
		doc._validate_native_branch_identity()
		doc.after_insert()
		self.service.provision_new_school_branch.assert_called_once_with(doc)

	def test_legacy_mode_rejects_unbound_explicit_native_branch(self):
		self.service.provisioning_enabled.return_value = False
		with self.assertRaises(ValueError):
			self.doc(new=True)._validate_native_branch_identity()

	def test_quick_editor_and_native_form_use_governed_reuse_search(self):
		api = (BASE / "api/resource_center_safe.py").read_text()
		ast.parse(api)
		self.assertIn('return reusable_options(parsed_values.get("company"), txt)', api)
		self.assertIn('"native_branch"', api)
		self.assertIn("reusable_branch_query", (BRANCH / "eduedge_school_branch.js").read_text())
