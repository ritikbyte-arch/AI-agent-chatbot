# Dashboard & Reporting — SOP drafts

Owner label: `dashboard-reporting` · 2 screens · status: **draft, needs review**

## Dashboard (`/dashboard`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/dashboard/index.tsx` · revision `0380e3002ea1`_

### Purpose

Dashboard: See today's key numbers for your branch: visits, admissions, discharges, collections and lab sample status.
Used by: All staff (numbers follow your rights).

### Step by step

1. Open Dashboard from the menu.
2. Choose the filters (branch, dates, doctor or status) and search.
3. Review the figures; open a row for details where available.
4. Print or export if you need a copy. Numbers follow your branch and rights.

### Fields and rules

Fields on the screen: Visited Patients, Admission, Discharge, Your Collection, Total Collection, Hospital Collection, Store Collection, Pending Sample, Sample Collected, Pending Results, Result Done.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Mis Dashboard (`/mis-dashboard`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/misDashboard/components/corporateManagement/ApprovalStatus.tsx` · revision `b309242f7523`_

### Purpose

Mis Dashboard: Review management figures such as corporate case status, cashless approvals and approval turnaround.
Used by: Management, TPA desk.
Tip: Confirm with the module owner which data source these charts use.

### Step by step

1. Open Mis Dashboard from the menu.
2. Choose the filters (branch, dates, doctor or status) and search.
3. Review the figures; open a row for details where available.
4. Print or export if you need a copy. Numbers follow your branch and rights.

### Fields and rules

Fields on the screen: Approved, Pending, Rejected, Query Raised, Cashless Approval, Reimbursement, Pre-Authorization, Final Settlement, Total Cases, Available, Low Stock, Out of Stock, Near Expiry, Expired.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.
