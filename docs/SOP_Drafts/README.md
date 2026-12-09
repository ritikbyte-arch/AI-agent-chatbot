# HIS screen SOP drafts — for module owner review

Release `platform-sop-draft-1` in `HIS_AI_Agent/fixtures/native/sop-drafts.json`. **Not published.** The AI agent uses these only after a reviewer approves the release (see `HIS_AI_Agent/scripts/draft_sops.py`).

Facts (fields, rules, buttons, process steps) come from the code. The purpose, users, prerequisites and tip lines are drafts written from screen names and code; please check them first.

**How to review:** read your module's file, tick each screen, and send corrections (or edit `HIS_AI_Agent/scripts/sop_profiles.py`). Then regenerate, stage and publish with a review record.

| Module | Screens | File |
| --- | --- | --- |
| Administration & Security | 14 | [administration-security.md](administration-security.md) |
| Billing & Financial Approvals | 24 | [billing-financial-approvals.md](billing-financial-approvals.md) |
| Dashboard & Reporting | 2 | [dashboard-reporting.md](dashboard-reporting.md) |
| Doctor & EMR | 10 | [doctor-emr.md](doctor-emr.md) |
| IPD & Operation Theatre | 9 | [ipd-operation-theatre.md](ipd-operation-theatre.md) |
| Laboratory & Diagnostics | 18 | [laboratory-diagnostics.md](laboratory-diagnostics.md) |
| Patient Access & OPD | 5 | [patient-access-opd.md](patient-access-opd.md) |
| Pharmacy & Procurement | 6 | [pharmacy-procurement.md](pharmacy-procurement.md) |
| Staff Chat | 2 | [staff-chat.md](staff-chat.md) |

## Screens with an existing reviewed guide (not redrafted)

`corporate-master`, `department-receive`, `discharge-process-master`, `lab-tat-monitor`, `laboratory-help-desk`, `medicine-sales`, `opd-appointment-confirmation`, `ot-booking-details`, `purchase-order`, `purchase-request`, `sample-management`

## Screens with no SOP drafted (owner decision needed)

- `control-test`: Shows demo property and agency fields and calls no HIS API. Looks like a test page; confirm whether it should be in the menu.
- `gravity-master`: Uses dummy form data (dummyFormData.ts). Confirm its purpose before an SOP is written.
- `ivf-admission`: The IVF screen has no fields or API calls yet. Draft an SOP once it is built.
- `no-page`: The page shown when a user opens a screen they are not authorised for. Not a working screen.
- `temperature-room`: Calls no HIS API, so entries are not saved. Confirm whether it is finished.
