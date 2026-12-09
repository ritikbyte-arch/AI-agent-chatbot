"""Per-screen SOP profiles: the human part of each draft (purpose, users, prerequisites, a tip).

Everything else in a draft (fields, rules, buttons, process position) comes from code facts. These lines were written
from the screen names, menus, API calls and form code on 2026-12-08 and are DRAFTS: each module owner must confirm
them before the release is published (see draft_sops.py and docs/SOP_Drafts/).

kind decides the step template:
  master      reference data that other screens use (create, find, edit, activate / deactivate)
  transaction day-to-day entry for a patient, bill or stock (search first, fill, save, print / next)
  approval    review pending requests (filter, open, approve with a remark or cancel with a reason)
  results     lab result work (find the sample by UHID or barcode, enter or print results)
  report      dashboards, monitors and reprints (filters, review, export or print)
  settings    configuration that changes how other screens behave
  mapping     link records together (rights, sequences, mappings)
"""

from __future__ import annotations

from typing import NamedTuple


class Profile(NamedTuple):
    kind: str
    purpose: str
    users: str
    prerequisites: tuple[str, ...] = ()
    tip: str = ""


# Screens that are placeholders or not part of normal use; no SOP is drafted until an owner decides.
NOT_DRAFTED: dict[str, str] = {
    "no-page": "The page shown when a user opens a screen they are not authorised for. Not a working screen.",
    "ivf-admission": "The IVF screen has no fields or API calls yet. Draft an SOP once it is built.",
    "control-test": "Shows demo property and agency fields and calls no HIS API. Looks like a test page; confirm "
                    "whether it should be in the menu.",
    "gravity-master": "Uses dummy form data (dummyFormData.ts). Confirm its purpose before an SOP is written.",
    "temperature-room": "Calls no HIS API, so entries are not saved. Confirm whether it is finished.",
}

PROFILES: dict[str, Profile] = {
    # ---- Administration & Security --------------------------------------------------------------------------------
    "bank-master": Profile("master", "Keep the list of banks and payee accounts used for payments, refunds and "
                           "vendor settlements.", "Accounts and administration staff",
                           tip="Check PAN and account details against the cancelled cheque or bank letter."),
    "branch-master": Profile("master", "Create and maintain hospital branches with their code and contact "
                             "details. Every user, store and bill belongs to a branch.", "System administrators",
                             tip="A branch code is used on documents; agree on it before creating the branch."),
    "branch-settings": Profile("settings", "Set branch-level options such as the rate list and corporates a branch "
                               "follows.", "System administrators", ("Branch Master", "Rate List Master",
                               "Corporate Master")),
    "company-setting": Profile("settings", "Set company-wide details: name, contact and email (SMTP) settings, and "
                               "the application colour presets.", "System administrators",
                               tip="Test the email settings after saving so notifications keep working."),
    "location-master": Profile("master", "Maintain states, districts and cities used in addresses (patients, "
                               "vendors, branches).", "System administrators"),
    "mrd-location": Profile("master", "Define Medical Records Department (MRD) rooms, racks and shelves where files "
                            "are stored; shelves can be created automatically.", "MRD staff, administrators"),
    "navigation-pane": Profile("mapping", "Arrange the HIS menu: tabs, their icons, sub-menu order and which pages "
                               "sit under each tab.", "System administrators", ("Tab Master",),
                               "Menu changes show for users after they sign in again."),
    "print-settings": Profile("settings", "Set the print layout for documents per branch and doctor, such as "
                              "signature position and header details.", "System administrators",
                              ("Branch Master", "Doctor Master")),
    "role-master": Profile("master", "Create roles (for example Pharmacist, Billing Executive) with their icon. A "
                           "role's screens and rights are given in User Authorization.", "System administrators",
                           tip="Create the role first, then assign its screens in User Authorization."),
    "tab-master": Profile("master", "Create menu tabs and pages (type, group, room type) and map them, so they can "
                          "be placed in the menu and given to roles.", "System administrators"),
    "user-authorization": Profile("mapping", "Give a role its screens, rights, corporate mappings and chat rights "
                                  "for a branch. This decides what each user can see and do.",
                                  "System administrators", ("Role Master", "User Master"),
                                  "Grant only what the role needs; users see changes after signing in again."),
    "user-department": Profile("master", "Maintain the departments users belong to.", "System administrators"),
    "user-group": Profile("mapping", "Create user groups and add users to them, for group-based rights and "
                          "messaging.", "System administrators", ("User Master",)),
    "user-master": Profile("master", "View all users and activate or deactivate their accounts.",
                           "System administrators", ("Role Master", "User Department"),
                           "Deactivate a user who leaves instead of deleting, so their history stays."),
    # ---- Billing & Financial Approvals ----------------------------------------------------------------------------
    "approval-authority-master": Profile("master", "Define who approves what: approval type, branch, department "
                                         "and the amount limit for each approver (refunds, credit notes, write-offs, "
                                         "discounts).", "Finance managers, administrators", ("User Master",)),
    "bill-receipt-reprint": Profile("report", "Find a patient's earlier bill or receipt by UHID, name or bill number "
                                    "and print it again.", "Billing and front-desk staff"),
    "corporate-master": Profile("master", "Create corporate and insurance clients with the rate list they follow for "
                                "OPD and IPD.", "Billing managers, TPA desk", ("Rate List Master",)),
    "corporate-transfer-approval": Profile("approval", "Approve or cancel requests to move a patient's bill to a "
                                           "corporate or insurance payer.", "Billing managers, TPA desk",
                                           ("Corporate Master",)),
    "credit-note": Profile("transaction", "Raise a credit note request against a bill (for example an overcharge) "
                           "with the amount and reason.", "Billing staff", (),
                           "The note becomes effective only after approval and generation."),
    "credit-note-approval": Profile("approval", "Approve or cancel pending credit note requests within your approval "
                                    "limit.", "Approvers set in Approval Authority Master",
                                    ("Approval Authority Master",)),
    "credit-note-generation": Profile("approval", "Generate the credit note document for approved requests.",
                                      "Billing and accounts staff"),
    "discount-approval-master": Profile("master", "Set which HIS users can approve discounts and of which type.",
                                        "Finance managers", ("User Master",)),
    "import-tariffs": Profile("transaction", "Bulk-load service rates into a rate list: download the template, fill "
                              "it, upload and save.", "Billing managers", ("Rate List Master", "Service Master"),
                              "Check the preview row counts before saving; rates apply from the rate list date."),
    "ipd-billing": Profile("transaction", "Manage an admitted patient's running bill: services, advances, discounts, "
                           "transfers, and the final settlement and discharge.", "IPD billing staff",
                           ("IPD Admission",), "Clear pending dues and approvals before Submit Final Discharge."),
    "ipd-package-master": Profile("master", "Define IPD packages: the services included, category and package "
                                  "price.", "Billing managers", ("Service Master",)),
    "op-discount-approval": Profile("approval", "Approve or cancel discounts requested on OPD bills.",
                                    "Approvers set in Discount Approval Master", ("Discount Approval Master",)),
    "op-payment-collection": Profile("transaction", "Collect payment for OPD bookings that are waiting for payment "
                                     "at a separate collection counter.", "Cashiers"),
    "op-refund-approval": Profile("approval", "Approve or cancel OPD refund requests within your limit.",
                                  "Approvers set in Approval Authority Master", ("Approval Authority Master",)),
    "op-refund-payment": Profile("transaction", "Pay out approved OPD refunds to patients and record the payment.",
                                 "Cashiers"),
    "opd-billing": Profile("transaction", "Bill OPD services (consultation, investigations, packages) for a patient "
                           "and collect payment.", "Billing and front-desk staff", ("Patient Registration",),
                           "Search the patient by UHID first so the bill goes on the right record."),
    "opd-package-master": Profile("master", "Define OPD packages: included services, category and price.",
                                  "Billing managers", ("Service Master",)),
    "opd-refund": Profile("transaction", "Raise a refund request against an OPD bill or receipt.",
                          "Billing staff", ("OPD Billing",), "The refund is paid only after approval."),
    "rate-list-master": Profile("master", "Create rate lists with their applicable and expiry dates. Services get "
                                "their prices per rate list.", "Billing managers"),
    "service-master": Profile("master", "Create the services the hospital bills (category, sub-category, codes and "
                              "settings).", "Billing managers", tip="Set the service's rate in Tariff Manager "
                              "after creating it."),
    "tariff-manager": Profile("transaction", "Set or update service prices in a rate list, filtered by type and "
                              "category.", "Billing managers", ("Rate List Master", "Service Master")),
    "user-wise-discount-master": Profile("master", "Set the maximum discount each user may give without approval.",
                                         "Finance managers", ("User Master",)),
    "write-off": Profile("transaction", "Raise a write-off request for an unrecoverable bill balance with the reason.",
                         "Billing staff", (), "The write-off is effective only after approval and generation."),
    "write-off-approval": Profile("approval", "Approve or cancel pending write-off requests within your limit.",
                                  "Approvers set in Approval Authority Master", ("Approval Authority Master",)),
    "write-off-generation": Profile("approval", "Generate the write-off for approved requests, or cancel with a "
                                    "reason.", "Accounts staff"),
    # ---- Dashboard & Reporting ------------------------------------------------------------------------------------
    "dashboard": Profile("report", "See today's key numbers for your branch: visits, admissions, discharges, "
                         "collections and lab sample status.", "All staff (numbers follow your rights)"),
    "mis-dashboard": Profile("report", "Review management figures such as corporate case status, cashless approvals "
                             "and approval turnaround.", "Management, TPA desk",
                             tip="Confirm with the module owner which data source these charts use."),
    # ---- Doctor & EMR ---------------------------------------------------------------------------------------------
    "allergy-master": Profile("master", "Maintain allergy types and sub-types offered when recording a patient's "
                              "allergies.", "EMR administrators"),
    "consultation-header-master": Profile("settings", "Set what appears at the top of a doctor's consultation "
                                          "(header sections) by department and doctor.", "EMR administrators",
                                          ("Doctor Master",)),
    "diagnosis-master": Profile("master", "Maintain the diagnosis list doctors pick from, with an optional SNOMED "
                                "code found by search.", "EMR administrators",
                                tip="Pick the SNOMED match from search; the code can still be edited."),
    "doctor-consultation-new": Profile("transaction", "Record the consultation: complaints, allergies, vitals, "
                                       "diagnosis, investigations and prescription.", "Doctors",
                                       ("OPD Appointment or OPD Billing",),
                                       "No clinical advice comes from the assistant; it only explains the screen."),
    "doctor-master": Profile("master", "Create doctors with department, type, fees and status, and map their OPD "
                             "timings.", "Administrators, OPD managers", ("User Department",),
                             "Use Map Timing so appointment slots appear."),
    "emr-controls": Profile("settings", "Configure EMR sections per department and doctor, conditional controls and "
                            "score formulas.", "EMR administrators", ("Doctor Master",)),
    "emr-templates": Profile("settings", "Build EMR templates: categories and parameters doctors fill during "
                             "consultation.", "EMR administrators", ("Doctor Master",)),
    "procedure-master": Profile("master", "Maintain the procedure list with an optional SNOMED code.",
                                "EMR administrators"),
    "refer-doctor-master": Profile("master", "Keep external referring doctors and their PRO contacts.",
                                   "Front desk, marketing"),
    "vital-master": Profile("settings", "Choose which vitals are recorded, by department and doctor.",
                            "EMR administrators", ("Doctor Master",)),
    # ---- IPD & Operation Theatre ----------------------------------------------------------------------------------
    "bed-details": Profile("report", "See bed occupancy: totals, available and occupied beds, today's admissions and "
                           "discharges, by doctor or corporate.", "Ward and admission desk staff"),
    "bed-info": Profile("report", "See every bed's live status: occupied, available, reserved or cleaning.",
                        "Ward and admission desk staff"),
    "bed-master": Profile("master", "Create beds with branch, type, block, floor and ward.", "Administrators"),
    "discharge-process-master": Profile("mapping", "Define the discharge steps and their order, per corporate or "
                                        "insurance if needed.", "IPD managers", ("Corporate Master",)),
    "ipd-admission": Profile("transaction", "Admit a patient: insurance or corporate, doctors, bed and admission "
                             "details.", "Admission desk", ("Patient Registration", "Bed Master"),
                             "Search the old patient first to avoid a duplicate registration."),
    "ot-booking": Profile("transaction", "Book an operation for an admitted patient: surgery, team, blood "
                          "requirement and slot.", "OT coordinators", ("IPD Admission", "OT Master")),
    "ot-booking-details": Profile("report", "Review OT bookings by branch and date, and cancel with a reason when "
                                  "needed.", "OT coordinators"),
    "ot-master": Profile("master", "Create operation theatres with their working hours.", "OT managers"),
    "ot-process-master": Profile("mapping", "Define OT process steps and their sequence.", "OT managers"),
    "ot-schedular": Profile("transaction", "Plan the OT calendar: book slots and add breaks per theatre and date.",
                            "OT coordinators", ("OT Master",)),
    "surgery-master": Profile("master", "Define surgery components and whether each needs a doctor or is a base "
                              "component.", "OT managers, billing"),
    # ---- Laboratory & Diagnostics ---------------------------------------------------------------------------------
    "allergy-result-entry": Profile("results", "Enter allergy test results for a sample found by UHID or barcode.",
                                    "Lab technicians", ("Department Receive",)),
    "formula-master": Profile("settings", "Build calculated-result formulas and result validations for "
                              "investigations.", "Lab administrators", ("Lab Investigation Master",),
                              "Test a formula on sample values before using it on reports."),
    "histo-report-master": Profile("master", "Maintain histopathology report options such as antibiotic names.",
                                   "Lab administrators"),
    "histo-result-entry": Profile("results", "Enter and print histopathology results.", "Pathologists",
                                  ("Department Receive",)),
    "investigation-observation-mapping": Profile("mapping", "Add observations (with gender-specific settings) to a "
                                                 "test.", "Lab administrators", ("Lab Investigation Master",)),
    "lab-approval-authority-master": Profile("master", "Define who approves lab results by branch, category and "
                                             "sub-department.", "Lab managers", ("User Master",)),
    "lab-investigation-master": Profile("master", "Create lab investigations with category, sample and settings.",
                                        "Lab administrators"),
    "lab-master": Profile("master", "Maintain lab lists: field boys, result comments, methods and sample rejection "
                          "reasons.", "Lab administrators"),
    "lab-work-sheet": Profile("results", "Print work sheets for samples, singly or in bulk.", "Lab technicians"),
    "laboratory-help": Profile("transaction", "Help desk view of samples: collect samples, add remarks and upload "
                               "documents.", "Lab front desk", ("OPD Billing",)),
    "micro-report-master": Profile("master", "Maintain microbiology report options: organisms, antibiotics and "
                                   "antibiotic groups.", "Lab administrators"),
    "micro-result-entry": Profile("results", "Enter and print microbiology results.", "Microbiologists",
                                  ("Department Receive",)),
    "refer-lab-master": Profile("master", "Keep external labs used for referrals and outsourcing.",
                                "Lab administrators"),
    "result-entry-pathology": Profile("results", "Enter pathology results, add remarks and upload documents.",
                                      "Lab technicians", ("Department Receive",)),
    "result-entry-radiology": Profile("results", "Enter radiology reports, add remarks and upload documents.",
                                      "Radiologists", ("OPD Billing",)),
    "send-outsource": Profile("transaction", "Send tests to an external lab with the requisition form and sample "
                              "list.", "Lab staff", ("Refer Lab Master",)),
    "template-investigation-interpretation": Profile("master", "Write interpretation templates that print with an "
                                                     "investigation's results.", "Lab administrators",
                                                     ("Lab Investigation Master",)),
    "pathology-result-entry": Profile("results", "Enter, verify and save pathology results.", "Lab technicians",
                                      ("Department Receive",)),
    # ---- Patient Access & OPD -------------------------------------------------------------------------------------
    "opd-appointment": Profile("transaction", "Book an OPD appointment for a patient with a doctor and slot.",
                               "Front desk", ("Doctor Master (with timings)",),
                               "Search the old patient first to avoid duplicates."),
    "patient-advance": Profile("transaction", "Collect or adjust an advance deposit on a patient's account.",
                               "Cashiers", ("Patient Registration",)),
    "patient-document": Profile("master", "Define the patient document types (category, name, code) that can be "
                                "uploaded.", "Administrators"),
    "patient-form-master": Profile("master", "Maintain the patient forms (consent and others) available in HIS.",
                                   "Administrators"),
    "patient-registration": Profile("transaction", "Register a new patient and get a UHID.", "Front desk"),
    # ---- Pharmacy & Procurement -----------------------------------------------------------------------------------
    "medical-store-master": Profile("master", "Maintain pharmacy reference lists: drug categories, manufacturers, "
                                    "salts, GST slabs, dosage forms and more.", "Pharmacy managers"),
    "purchase-order-approval": Profile("approval", "Approve or cancel purchase orders before they go to the "
                                       "vendor.", "Purchase approvers", ("Purchase Order",)),
    "purchase-request-approval": Profile("approval", "Approve or cancel purchase requests raised by stores.",
                                         "Purchase approvers", ("Purchase Request",)),
    "stock-receiving": Profile("transaction", "Receive goods from a vendor (GRN) with batch, expiry and rates; save "
                               "as draft, then post to add stock.", "Store keepers",
                               ("Vendor Master", "Store Item Master"),
                               "Posting is final: check quantities, batch and expiry first."),
    "store-item-master": Profile("master", "Create store items with category, unit, tax and reorder settings.",
                                 "Pharmacy and store managers", ("Medical Store Master",)),
    "vendor-master": Profile("master", "Add and maintain suppliers with GSTIN, drug licence and contact details.",
                             "Purchase and store managers", (),
                             "Verify the contact number and email with OTP where the screen offers it."),
    # ---- Staff Chat -----------------------------------------------------------------------------------------------
    "chat-authorization": Profile("settings", "Set staff chat contact policies and each user's chat rights.",
                                  "System administrators"),
    "staff-chat": Profile("transaction", "Message colleagues inside HIS and view conversation history.", "All staff",
                          ("Chat Authorization",)),
}
