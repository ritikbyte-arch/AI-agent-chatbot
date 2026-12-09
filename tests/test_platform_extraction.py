"""Platform knowledge extraction: form rules come from the yup schemas each screen imports (owner request 2026-12-08)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "extract_platform_knowledge.py"


def _extractor():
    spec = importlib.util.spec_from_file_location("extract_platform_knowledge", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


SCHEMA = '''import * as yup from "yup";
const vendorMasterSchema = yup.object({
  vendorId: yup.number(),
  vendorName: yup.string().required("Vendor name is required"),
  contactNo: yup
    .string()
    .required("Contact number is required")
    .matches(/^\\d{10}$/, "Contact number must be 10 digits"),
  creditDays: yup.string().nullable()
    .test("max", "Credit days cannot exceed 365", v => !v || Number(v) <= 365),
  countryId: yup.number().typeError("Country is required").moreThan(0, "Country is required"),
  idProofNo: yup.string().when("idProofType", {
    is: (v: number) => v > 0,
    then: s => s.required("ID proof number is required"),
  }),
});
export default vendorMasterSchema;
'''


def test_schema_rules_are_read_per_field_with_every_message(tmp_path: Path):
    ex = _extractor()
    schema = tmp_path / "vendorMasterSchema.ts"
    schema.write_text(SCHEMA, encoding="utf-8")
    rules = ex.parse_schema_rules(schema.read_text(encoding="utf-8"))
    assert rules == [
        {"field": "Vendor Name", "messages": ["Vendor name is required"]},
        {"field": "Contact No", "messages": ["Contact number is required", "Contact number must be 10 digits"]},
        {"field": "Credit Days", "messages": ["Credit days cannot exceed 365"]},
        {"field": "Country", "messages": ["Country is required"]},
        {"field": "Id Proof No", "messages": ["ID proof number is required"]},
    ]


def test_screen_files_lead_to_the_schemas_they_import(tmp_path: Path):
    ex = _extractor()
    root = tmp_path / "src"
    (root / "validation").mkdir(parents=True)
    (root / "validation" / "vendorMasterSchema.ts").write_text(SCHEMA, encoding="utf-8")
    screen = root / "screens" / "vendorMaster" / "components" / "Form.tsx"
    screen.parent.mkdir(parents=True)
    screen.write_text('import vendorMasterSchema from "@/validation/vendorMasterSchema";\n'
                      'import x from "../../../validation/vendorMasterSchema";\n', encoding="utf-8")
    assert ex.imported_schemas([screen], root) == [root / "validation" / "vendorMasterSchema.ts"]


def test_the_generated_catalog_covers_form_rules_for_most_entry_screens():
    import json

    catalog = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "native"
                          / "full_platform_knowledge.json").read_text(encoding="utf-8"))
    screens = {s["route"]: s for s in catalog["screens"]}
    vendor = screens["vendor-master"]
    assert "Contact number must be 10 digits" in vendor["validations"]
    assert {"field": "Contact No", "messages": ["Contact number is required",
                                                 "Contact number must be 10 digits"]} in vendor["rules"]
    with_rules = sum(1 for s in catalog["screens"] if s["rules"])
    assert with_rules >= 40, with_rules
    # The error catalogue maps a message on screen back to its screen and field.
    assert {"route": "vendor-master", "field": "Contact No"} in catalog["validation_messages"][
        "Contact number must be 10 digits"]
