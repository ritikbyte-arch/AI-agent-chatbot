# Billing & Financial Approvals — SOP drafts

Owner label: `billing-financial-approvals` · 24 screens · status: **draft, needs review**

## Approval Authority Master (`/approval-authority-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/approvalAuthorityMaster/index.tsx` · revision `42be12460712`_

### Purpose

Approval Authority Master: Define who approves what: approval type, branch, department and the amount limit for each approver (refunds, credit notes, write-offs, discounts).
Used by: Finance managers, administrators.
Before you start: User Master must be set up.
Records here are used in: Credit Note Approval, Op Refund Approval, Write Off Approval.

### Step by step

1. Open Approval Authority Master from the menu.
2. Fill the required fields: Branch, Approval flow, Approval required, Approval type, Department, Approval level, Amount up to, Status.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.
6. Other buttons: Add rule here.

### Fields and rules

Fields on the screen: Applies to, Branch, Approval Type, Department, Amount up to, Approval setup, Approval Flow, All Approvals Required, Approval Level, Approvers, Default (All Branches), Authority Approval Master.
Rules HIS checks before saving:
- Branch is required
- Approval flow is required
- Approval required is required
- Approval type is required
- Department is required
- Approval level is required
- Amount up to is required
- Amount up to must be a valid number
- Amount up to must be greater than 0
- Status is required

### Common errors and fixes

- "Branch is required": fill in or select Branch (marked with a star).
- "Approval flow is required": fill in or select Approval flow (marked with a star).
- "Approval required is required": fill in or select Approval required (marked with a star).
- "Approval type is required": fill in or select Approval type (marked with a star).
- "Department is required": fill in or select Department (marked with a star).
- "Approval level is required": fill in or select Approval level (marked with a star).
- "Amount up to is required": fill in or select Amount up to (marked with a star).
- "Amount up to must be a valid number": enter numbers only.
- "Amount up to must be greater than 0": enter a larger value, as the message says.
- "Status is required": fill in or select Status (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet. Its records are used in: Credit Note Approval, Op Refund Approval, Write Off Approval.

## Bill Receipt Reprint (`/bill-receipt-reprint`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/billReceiptReprint/index.tsx` · revision `336e7bd74261`_

### Purpose

Bill Receipt Reprint: Find a patient's earlier bill or receipt by UHID, name or bill number and print it again.
Used by: Billing and front-desk staff.

### Step by step

1. Open Bill Receipt Reprint from the menu.
2. Choose the filters (branch, dates, doctor or status) and search.
3. Review the figures; open a row for details where available.
4. Print or export if you need a copy. Numbers follow your branch and rights.

### Fields and rules

Fields on the screen: UHID, Patient Name, Type, Bill Number, Receipt Number, From Date, To Date.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Corporate Transfer Approval (`/corporate-transfer-approval`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/corporateTransferApproval/index.tsx` · revision `abbf436ded6c`_

### Purpose

Corporate Transfer Approval: Approve or cancel requests to move a patient's bill to a corporate or insurance payer.
Used by: Billing managers, TPA desk.
Before you start: Corporate Master must be set up.

### Step by step

1. Open Corporate Transfer Approval from the menu.
2. Set the filters (branch, dates, status) and click Search to list pending requests.
3. Open a request and check the amount, reason and patient or document details.
4. Click Approve and add an approval remark, or Cancel and give the reason.
5. Approved requests move to the next step of the process; you can approve only within your limit.

### Fields and rules

Fields on the screen: Patient Name, Token No, UHID, Age / Gender, Insurance, Corporate, Card No, Change From Date, Change To Date, Transfer Date, Relation, Relative Name, Is Change Tariff, Authorization Number, Remarks, Cancel Reason, Approval Remarks, Corporate Transfer Details.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Credit Note (`/credit-note`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/creditNoteWriteOff/index.tsx` · revision `4c28ab884056`_

### Purpose

Credit Note: Raise a credit note request against a bill (for example an overcharge) with the amount and reason.
Used by: Billing staff.
Tip: The note becomes effective only after approval and generation.

### Step by step

1. Open Credit Note from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: the fields marked with a star.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.

### Fields and rules

Fields on the screen: From Date, To Date, Bill No., UHID, Patient Name, Type, Bill Number, Press Enter to search bills, Credit Note Approved By, Credit Note Reason, Credit Note Remark, Credit Note Amount.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the Credit note process (step 1 of 3). Next: Credit Note Approval (An approver accepts or rejects it).

## Credit Note Approval (`/credit-note-approval`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/creditNoteApproval/index.tsx` · revision `cba6a2dfc3df`_

### Purpose

Credit Note Approval: Approve or cancel pending credit note requests within your approval limit.
Used by: Approvers set in Approval Authority Master.
Before you start: Approval Authority Master must be set up.

### Step by step

1. Open Credit Note Approval from the menu.
2. Set the filters (branch, dates, status) and click Search to list pending requests.
3. Open a request and check the amount, reason and patient or document details.
4. Click Approve and add an approval remark, or Cancel and give the reason.
5. Approved requests move to the next step of the process; you can approve only within your limit.
6. Other buttons: Approve.

### Fields and rules

Fields on the screen: Approval Remark, Cancel Reason, Branch, From Date, To Date, Patient Name, Token No, UHID, Visit Id, Age/Gender, Bill Id, Total Bill Amount, Total Discount Amount on Bill, Total Discount (%) on Bill, Total Paid Amount, Total Balance Amount, Total Credit Note Amount, Credit Note Approved Name.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the Credit note process (step 2 of 3). Before: Credit Note. Next: Credit Note Generation (Generate the approved credit note document).

## Credit Note Generation (`/credit-note-generation`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/creditNoteGeneration/index.tsx` · revision `b328345f1c13`_

### Purpose

Credit Note Generation: Generate the credit note document for approved requests.
Used by: Billing and accounts staff.

### Step by step

1. Open Credit Note Generation from the menu.
2. Set the filters (branch, dates, status) and click Search to list pending requests.
3. Open a request and check the amount, reason and patient or document details.
4. Click Approve and add an approval remark, or Cancel and give the reason.
5. Approved requests move to the next step of the process; you can approve only within your limit.
6. Other buttons: Approve.

### Fields and rules

Fields on the screen: Approval Remark, Cancel Reason, Branch, From Date, To Date, Credit Note Generation.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the Credit note process (step 3 of 3). Before: Credit Note Approval.

## Discount Approval Master (`/discount-approval-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/discountApprovalMaster/index.tsx` · revision `863461907bdc`_

### Purpose

Discount Approval Master: Set which HIS users can approve discounts and of which type.
Used by: Finance managers.
Before you start: User Master must be set up.
Records here are used in: OPDiscount Approval.

### Step by step

1. Open Discount Approval Master from the menu.
2. Fill the required fields: Discount approval name, Status, At least one branch, At least one discount type.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Name, HMS User, Discount Type, Map in Branches.
Rules HIS checks before saving:
- Discount approval name is required
- Status is required
- Please select at least one branch
- Please select at least one discount type

### Common errors and fixes

- "Discount approval name is required": fill in or select Discount approval name (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- "Please select at least one branch": fill in or select At least one branch (marked with a star).
- "Please select at least one discount type": fill in or select At least one discount type (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet. Its records are used in: OPDiscount Approval.

## Import Tariffs (`/import-tariffs`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/importTariffs/index.tsx` · revision `9fc73714fbe2`_

### Purpose

Import Tariffs: Bulk-load service rates into a rate list: download the template, fill it, upload and save.
Used by: Billing managers.
Before you start: Rate List Master; Service Master must be set up.
Tip: Check the preview row counts before saving; rates apply from the rate list date.

### Step by step

1. Open Import Tariffs from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: the fields marked with a star.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.
6. Other buttons: DownLoad Tariffs, Upload.

### Fields and rules

Fields on the screen: Rate List, Type, Category, Sub Category, Sub Sub Category, Upload Document.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Ipd Billing (`/ipd-billing`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

_Source: `HIS_Frontend/src/screens/ipdBilling/components/AbscondedDischargeDetails.tsx` · revision `8cce3833e9e3`_

### Purpose

Ipd Billing: Manage an admitted patient's running bill: services, advances, discounts, transfers, and the final settlement and discharge.
Used by: IPD billing staff.
Before you start: IPD Admission must be set up.
Tip: Clear pending dues and approvals before Submit Final Discharge.

### Step by step

1. Open Ipd Billing from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: Condition at discharge, Follow up department, Follow up doctor, Reason, Risk explained, Declaration text, Relative name, Relationship, Transfer hospital name, Transfer reason.
4. Check the values and totals, then click Submit Final Discharge.
5. Print or note the number HIS gives, and continue with the next step of the process.
6. Other buttons: Transfer, Download, Print, Upload Scanned Form.

### Fields and rules

Fields on the screen: Last Seen Date, Last Seen Time, Circumstances, Staff Informed, Police Informed, Remarks, FIR (if any), Add Remark, Billing Type, Room Type, Ward / Bed, Transfer, Bill No, Bill Date, Is File Closed, Net Payable Amount, Total Paid Amount, Total Balance Amount.
Rules HIS checks before saving:
- Condition at discharge is required
- Follow up department is required
- Follow up doctor is required
- Reason is required
- Risk explained is required
- Declaration text is required
- Relative name is required
- Relationship is required
- Transfer hospital name is required
- Transfer reason is required
- Condition at transfer is required
- Ambulance required is required
- Date of death is required
- Death of time is required
- Relative name is requierd
- Contact number must be exactly 10 digits

### Common errors and fixes

- "Condition at discharge is required": fill in or select Condition at discharge (marked with a star).
- "Follow up department is required": fill in or select Follow up department (marked with a star).
- "Follow up doctor is required": fill in or select Follow up doctor (marked with a star).
- "Reason is required": fill in or select Reason (marked with a star).
- "Risk explained is required": fill in or select Risk explained (marked with a star).
- "Declaration text is required": fill in or select Declaration text (marked with a star).
- "Relative name is required": fill in or select Relative name (marked with a star).
- "Relationship is required": fill in or select Relationship (marked with a star).
- "Transfer hospital name is required": fill in or select Transfer hospital name (marked with a star).
- "Transfer reason is required": fill in or select Transfer reason (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the IPD admission to billing process (step 5 of 5). Before: Ot Booking.

## Ipd Package Master (`/ipd-package-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/ipdPackageMaster/index.tsx` · revision `b355fee3d21b`_

### Purpose

Ipd Package Master: Define IPD packages: the services included, category and package price.
Used by: Billing managers.
Before you start: Service Master must be set up.

### Step by step

1. Open Ipd Package Master from the menu.
2. Fill the required fields: Category, Sub Category, Sub Sub Category, Package Name, Package Code, Start date, End date, Package duration, Category name, Category type.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Category, Sub Category, Sub Sub Category, Package Name, Package Code, Start From, Expires On, Package Duration Days, Service Name, Limit Type, Limit, Service Quantity, Add Item, Category Name.
Rules HIS checks before saving:
- Category is required
- Sub Category is required
- Sub Sub Category is required
- Package Name is required
- Package Code is required
- Start date is required
- End date is required
- Package duration is required
- Category name is required
- Category type is required
- Category type name is required
- Sub category name is required
- Sub sub category name is required
- Print group is required
- Department is required
- Print group name is required

### Common errors and fixes

- "Category is required": fill in or select Category (marked with a star).
- "Sub Category is required": fill in or select Sub Category (marked with a star).
- "Sub Sub Category is required": fill in or select Sub Sub Category (marked with a star).
- "Package Name is required": fill in or select Package Name (marked with a star).
- "Package Code is required": fill in or select Package Code (marked with a star).
- "Start date is required": fill in or select Start date (marked with a star).
- "End date is required": fill in or select End date (marked with a star).
- "Package duration is required": fill in or select Package duration (marked with a star).
- "Category name is required": fill in or select Category name (marked with a star).
- "Category type is required": fill in or select Category type (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## OPDiscount Approval (`/op-discount-approval`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/opDiscountApproval/index.tsx` · revision `7fd22a5b4170`_

### Purpose

OPDiscount Approval: Approve or cancel discounts requested on OPD bills.
Used by: Approvers set in Discount Approval Master.
Before you start: Discount Approval Master must be set up.

### Step by step

1. Open OPDiscount Approval from the menu.
2. Set the filters (branch, dates, status) and click Search to list pending requests.
3. Open a request and check the amount, reason and patient or document details.
4. Click Approve and add an approval remark, or Cancel and give the reason.
5. Approved requests move to the next step of the process; you can approve only within your limit.
6. Other buttons: Approve.

### Fields and rules

Fields on the screen: Requested Discount Percentage, Approve Percentage, Approval Remark, Cancel Reason, Branch, From Date, To Date, Token No, UHID, Patient Name, Age/Gender, Corporate, Total Bill Amount, Bill Discount (%), Total Discount Amount, Total Payable Amount, Discount Approved Name, Discount Reason.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## OPPayment Collection (`/op-payment-collection`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Few field labels were found; check the field list against the screen.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/opPaymentCollection/index.tsx` · revision `1e16d4d9bb4e`_

### Purpose

OPPayment Collection: Collect payment for OPD bookings that are waiting for payment at a separate collection counter.
Used by: Cashiers.

### Step by step

1. Open OPPayment Collection from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: the fields marked with a star.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.

### Fields and rules

Fields on the screen: OP Payment Collection.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Op Refund Approval (`/op-refund-approval`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/opRefundApproval/index.tsx` · revision `431a2a76e9ad`_

### Purpose

Op Refund Approval: Approve or cancel OPD refund requests within your limit.
Used by: Approvers set in Approval Authority Master.
Before you start: Approval Authority Master must be set up.

### Step by step

1. Open Op Refund Approval from the menu.
2. Set the filters (branch, dates, status) and click Search to list pending requests.
3. Open a request and check the amount, reason and patient or document details.
4. Click Approve and add an approval remark, or Cancel and give the reason.
5. Approved requests move to the next step of the process; you can approve only within your limit.

### Fields and rules

Fields on the screen: Total Refund Amount, Approval Remark, Cancel Reason, Branch, From Date, To Date, Token No, UHID, Patient Name, Age/Gender, Total Bill Amount, Bill Discount (%), Total Discount Amount, Refund Approved Name, Refund Reason, Remark, OP Refund Request Details, OP Refund Approval.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the OPD refund process (step 2 of 3). Before: Opd Refund. Next: OPRefund Payment (Pay the approved refund to the patient).

## OPRefund Payment (`/op-refund-payment`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Few field labels were found; check the field list against the screen.

_Source: `HIS_Frontend/src/screens/opRefundPayment/index.tsx` · revision `80066aa2bb0d`_

### Purpose

OPRefund Payment: Pay out approved OPD refunds to patients and record the payment.
Used by: Cashiers.

### Step by step

1. Open OPRefund Payment from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: the fields marked with a star.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.

### Fields and rules

Fields on the screen: OP Refund Payment.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the OPD refund process (step 3 of 3). Before: Op Refund Approval.

## Opd Billing (`/opd-billing`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

_Source: `HIS_Frontend/src/screens/opdBilling/components/Buttons.tsx` · revision `2cf13b1b1f39`_

### Purpose

Opd Billing: Bill OPD services (consultation, investigations, packages) for a patient and collect payment.
Used by: Billing and front-desk staff.
Before you start: Patient Registration must be set up.
Records here are used in: Laboratory Help, Opd Refund, Result Entry Radiology.
Tip: Search the patient by UHID first so the bill goes on the right record.

### Step by step

1. Open Opd Billing from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: Title, Doctor Name, Contact, Insurance company, Corporate, Doctor.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.
6. Other buttons: Collect On Device, Investigation, Consultation, Map PRO, Order Set.

### Fields and rules

Fields on the screen: Device Name, Payment Mode, Net Amount, Insurance Company, Corporate, Doctor, Policy Number, Policy Card Number, Expiry Date, Card Holder Name, Referral Number, Referal Date, Referred By, Patient Advance Net Amount.
Rules HIS checks before saving:
- Title is required
- Doctor Name is required
- Contact is required
- Insurance company is required
- Corporate is required
- Doctor is required
- Please add at least one service

### Common errors and fixes

- "Title is required": fill in or select Title (marked with a star).
- "Doctor Name is required": fill in or select Doctor Name (marked with a star).
- "Contact is required": fill in or select Contact (marked with a star).
- "Insurance company is required": fill in or select Insurance company (marked with a star).
- "Corporate is required": fill in or select Corporate (marked with a star).
- "Doctor is required": fill in or select Doctor (marked with a star).
- "Please add at least one service": enter a larger value, as the message says.
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the OPD patient journey process (step 5 of 6). Before: Doctor Consultation New. Next: Pharmacy Sale (Dispense the prescribed medicines from the pharmacy).
Part of the Lab sample to report process (step 1 of 5). Next: Sample Management (Collect and label the samples for billed tests).
Part of the Service and price setup process (step 4 of 4). Before: Tariff Manager.

## Opd Package Master (`/opd-package-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/opdPackageMaster/index.tsx` · revision `e5931efc2aae`_

### Purpose

Opd Package Master: Define OPD packages: included services, category and price.
Used by: Billing managers.
Before you start: Service Master must be set up.

### Step by step

1. Open Opd Package Master from the menu.
2. Fill the required fields: Category, Sub Category, Sub Sub Category, Package Name, Package Code, Start date, End date, Package duration, Category name, Category type.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Category, Sub Category, Sub Sub Category, Package Name, Package Code, Start From, Expires On, Multiple Visit Allow, Visit duration, Visit Duration Type, Service Name, Qty, Add Item, Rate List, Category Name.
Rules HIS checks before saving:
- Category is required
- Sub Category is required
- Sub Sub Category is required
- Package Name is required
- Package Code is required
- Start date is required
- End date is required
- Package duration is required
- Category name is required
- Category type is required
- Category type name is required
- Sub category name is required
- Sub sub category name is required
- Print group is required
- Department is required
- Print group name is required

### Common errors and fixes

- "Category is required": fill in or select Category (marked with a star).
- "Sub Category is required": fill in or select Sub Category (marked with a star).
- "Sub Sub Category is required": fill in or select Sub Sub Category (marked with a star).
- "Package Name is required": fill in or select Package Name (marked with a star).
- "Package Code is required": fill in or select Package Code (marked with a star).
- "Start date is required": fill in or select Start date (marked with a star).
- "End date is required": fill in or select End date (marked with a star).
- "Package duration is required": fill in or select Package duration (marked with a star).
- "Category name is required": fill in or select Category name (marked with a star).
- "Category type is required": fill in or select Category type (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Opd Refund (`/opd-refund`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/opdRefund/index.tsx` · revision `45fc8f494ccc`_

### Purpose

Opd Refund: Raise a refund request against an OPD bill or receipt.
Used by: Billing staff.
Before you start: OPD Billing must be set up.
Tip: The refund is paid only after approval.

### Step by step

1. Open Opd Refund from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: the fields marked with a star.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.

### Fields and rules

Fields on the screen: Receipt Number, Bill Number, UHID, Patient Name.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the OPD refund process (step 1 of 3). Next: Op Refund Approval (An approver accepts or rejects the refund).

## Rate List Master (`/rate-list-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

_Source: `HIS_Frontend/src/screens/rateListMaster/index.tsx` · revision `515b8789d79f`_

### Purpose

Rate List Master: Create rate lists with their applicable and expiry dates. Services get their prices per rate list.
Used by: Billing managers.
Records here are used in: Branch Settings, Corporate Master, Import Tariffs, Tariff Manager.

### Step by step

1. Open Rate List Master from the menu.
2. Fill the required fields: Rate list name, Status.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Rate List Name, Applicable Date, Expiry Date, Import From Rate List.
Rules HIS checks before saving:
- Rate list name is required
- Status is required

### Common errors and fixes

- "Rate list name is required": fill in or select Rate list name (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the Service and price setup process (step 2 of 4). Before: Service Master. Next: Tariff Manager (Set the price of each service in each rate list).

## Service Master (`/service-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

_Source: `HIS_Frontend/src/screens/serviceMaster/index.tsx` · revision `6cdde9e7584e`_

### Purpose

Service Master: Create the services the hospital bills (category, sub-category, codes and settings).
Used by: Billing managers.
Records here are used in: Import Tariffs, Ipd Package Master, Opd Package Master, Tariff Manager.
Tip: Set the service's rate in Tariff Manager after creating it.

### Step by step

1. Open Service Master from the menu.
2. Fill the required fields: Category name, Category type, Category type name, Sub category name, Sub sub category name, Print group, Department, Print group name, Category, Sub category.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Category, Sub Category, Sub Sub Category, Service Name, Service Code, Snomed Code, Required Performing Doctor, Doctor Department, OPD Consultation Type, Allow Online Consultation, Tele Consultation Service, ICU Type, Room Type, GST %, Registration Chargable, Registration Validity (days), Category Name.
Rules HIS checks before saving:
- Category name is required
- Category type is required
- Category type name is required
- Sub category name is required
- Sub sub category name is required
- Print group is required
- Department is required
- Print group name is required
- Print order must be greater than 0
- Category is required
- Sub category is required
- Sub sub category is required
- Service name is required
- Registration charge validity days is required
- Registration validity must be greater than 0
- At least one doctor department is required

### Common errors and fixes

- "Category name is required": fill in or select Category name (marked with a star).
- "Category type is required": fill in or select Category type (marked with a star).
- "Category type name is required": fill in or select Category type name (marked with a star).
- "Sub category name is required": fill in or select Sub category name (marked with a star).
- "Sub sub category name is required": fill in or select Sub sub category name (marked with a star).
- "Print group is required": fill in or select Print group (marked with a star).
- "Department is required": fill in or select Department (marked with a star).
- "Print group name is required": fill in or select Print group name (marked with a star).
- "Print order must be greater than 0": enter a larger value, as the message says.
- "Category is required": fill in or select Category (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the Service and price setup process (step 1 of 4). Next: Rate List Master (Create the rate lists (price lists)).

## Tariff Manager (`/tariff-manager`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/tariffManager/index.tsx` · revision `eb9e9c2b6d40`_

### Purpose

Tariff Manager: Set or update service prices in a rate list, filtered by type and category.
Used by: Billing managers.
Before you start: Rate List Master; Service Master must be set up.

### Step by step

1. Open Tariff Manager from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: the fields marked with a star.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.

### Fields and rules

Fields on the screen: Rate List, Type, Category, Sub Category, Sub sub category, Service Name Like, Bed Type, Visit, Doctor List.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the Service and price setup process (step 3 of 4). Before: Rate List Master. Next: Opd Billing (Billing now picks up the services and prices).

## User Wise Discount Master (`/user-wise-discount-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Few field labels were found; check the field list against the screen.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/userWiseDiscountMaster/index.tsx` · revision `8ac84666b43a`_

### Purpose

User Wise Discount Master: Set the maximum discount each user may give without approval.
Used by: Finance managers.
Before you start: User Master must be set up.

### Step by step

1. Open User Wise Discount Master from the menu.
2. Fill the required fields: the fields marked with a star.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Follow the labels on the screen; fields marked with a star are required.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Write Off (`/write-off`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/writeOff/index.tsx` · revision `1ba3b9b3c282`_

### Purpose

Write Off: Raise a write-off request for an unrecoverable bill balance with the reason.
Used by: Billing staff.
Tip: The write-off is effective only after approval and generation.

### Step by step

1. Open Write Off from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: the fields marked with a star.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.

### Fields and rules

Fields on the screen: From Date, To Date, Bill No., UHID, Patient Name, Type, Bill Number, Press Enter to search bills, Write Off Approved By, Write Off Reason, Write Off Remark, WriteOff Amount.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the Write-off process (step 1 of 3). Next: Write Off Approval (An approver accepts or rejects it).

## Write Off Approval (`/write-off-approval`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/writeOffApproval/index.tsx` · revision `474756399734`_

### Purpose

Write Off Approval: Approve or cancel pending write-off requests within your limit.
Used by: Approvers set in Approval Authority Master.
Before you start: Approval Authority Master must be set up.

### Step by step

1. Open Write Off Approval from the menu.
2. Set the filters (branch, dates, status) and click Search to list pending requests.
3. Open a request and check the amount, reason and patient or document details.
4. Click Approve and add an approval remark, or Cancel and give the reason.
5. Approved requests move to the next step of the process; you can approve only within your limit.
6. Other buttons: Approve.

### Fields and rules

Fields on the screen: Approval Remark, Cancel Reason, Branch, From Date, To Date, Patient Name, Token No, UHID, Visit Id, Age/Gender, Bill Id, Bill No, Total Bill Amount, Total Discount Amount on Bill, Total Discount (%) on Bill, Total Paid Amount, Total Balance Amount, Total Write Off Amount.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the Write-off process (step 2 of 3). Before: Write Off. Next: Write Off Generation (Generate the approved write-off).

## Write Off Generation (`/write-off-generation`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/writeOffGeneration/index.tsx` · revision `697e75a31e0a`_

### Purpose

Write Off Generation: Generate the write-off for approved requests, or cancel with a reason.
Used by: Accounts staff.

### Step by step

1. Open Write Off Generation from the menu.
2. Set the filters (branch, dates, status) and click Search to list pending requests.
3. Open a request and check the amount, reason and patient or document details.
4. Click Approve and add an approval remark, or Cancel and give the reason.
5. Approved requests move to the next step of the process; you can approve only within your limit.

### Fields and rules

Fields on the screen: Cancel Reason, Branch, From Date, To Date, Write Off Generation.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the Write-off process (step 3 of 3). Before: Write Off Approval.
