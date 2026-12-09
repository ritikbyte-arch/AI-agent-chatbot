# Laboratory & Diagnostics — SOP drafts

Owner label: `laboratory-diagnostics` · 18 screens · status: **draft, needs review**

## Allergy Result Entry (`/allergy-result-entry`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/allergyResultEntry/index.tsx` · revision `bf10daa2d0ee`_

### Purpose

Allergy Result Entry: Enter allergy test results for a sample found by UHID or barcode.
Used by: Lab technicians.
Before you start: Department Receive must be set up.

### Step by step

1. Open Allergy Result Entry from the menu.
2. Find the sample by UHID or by scanning the barcode (press Enter), or filter by date.
3. Open the test and enter or check the results and remarks.
4. Click Save, then print the report when it is approved.

### Fields and rules

Fields on the screen: UHID, Bar Code, Patient Name, Type, Lab No, Client/Panel, Department, Investigation, From Date, To Date.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Formula Master (`/formula-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/formulaMaster/components/ExpressionBuilder.tsx` · revision `61ccb660fca6`_

### Purpose

Formula Master: Build calculated-result formulas and result validations for investigations.
Used by: Lab administrators.
Before you start: Lab Investigation Master must be set up.
Tip: Test a formula on sample values before using it on reports.

### Step by step

1. Open Formula Master from the menu.
2. Choose the branch, department or doctor the setting is for.
3. Set the options (the fields marked with a star where marked required).
4. Click Save. The change affects other screens, so tell the users who depend on it.

### Fields and rules

Fields on the screen: Power, Backspace, Both (default), Male, Female, Calculated Observation, Gender, Decimal Places, Other, Validation Name, Check, When it fails, Condition, To Value, Allowed Difference (±), Message shown to the user, Block the save, Warn only.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Histo Report Master (`/histo-report-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/histoReportMaster/index.tsx` · revision `e51d918fa27c`_

### Purpose

Histo Report Master: Maintain histopathology report options such as antibiotic names.
Used by: Lab administrators.

### Step by step

1. Open Histo Report Master from the menu.
2. Fill the required fields: Type, Name, Status, Specimen Name, Pending Reason, Antibiotic Name.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Update. HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Antibiotic Name, Pending Reason, Template Type, Template Name, Specimen Name, Gross Template, Microscopic Template, Impression Template.
Rules HIS checks before saving:
- Type is required
- Name is required
- Status is required
- Specimen Name is required
- Pending Reason is required
- Antibiotic Name is required

### Common errors and fixes

- "Type is required": fill in or select Type (marked with a star).
- "Name is required": fill in or select Name (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- "Specimen Name is required": fill in or select Specimen Name (marked with a star).
- "Pending Reason is required": fill in or select Pending Reason (marked with a star).
- "Antibiotic Name is required": fill in or select Antibiotic Name (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Histo Result Entry (`/histo-result-entry`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/histoResultEntry/index.tsx` · revision `3f5b9042607a`_

### Purpose

Histo Result Entry: Enter and print histopathology results.
Used by: Pathologists.
Before you start: Department Receive must be set up.

### Step by step

1. Open Histo Result Entry from the menu.
2. Find the sample by UHID or by scanning the barcode (press Enter), or filter by date.
3. Open the test and enter or check the results and remarks.
4. Click Save, then print the report when it is approved.
5. Other buttons: Print.

### Fields and rules

Fields on the screen: UHID, Bar Code, Patient Name, Lab No, Client/Panel, Department, From Date, To Date, Investigation.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Investigation Observation Mapping (`/investigation-observation-mapping`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/investigationObservationMapping/index.tsx` · revision `3d47a1be234b`_

### Purpose

Investigation Observation Mapping: Add observations (with gender-specific settings) to a test.
Used by: Lab administrators.
Before you start: Lab Investigation Master must be set up.

### Step by step

1. Open Investigation Observation Mapping from the menu.
2. Choose the record to map (role, group, process or test).
3. Select or order the items to link, as the screen shows.
4. Click Save. Users may need to sign in again to see access or menu changes.
5. Other buttons: Back Page, Add To Test.

### Fields and rules

Fields on the screen: Observation Name, Gender, Prefix, Suffix, Method, Is Searchable, Round Off, Field Type, Observation Mapping.
Rules HIS checks before saving:
- Observation name is required

### Common errors and fixes

- "Observation name is required": fill in or select Observation name (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Lab Approval Authority Master (`/lab-approval-authority-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/labApprovalAuthorityMaster/index.tsx` · revision `0ba79295484d`_

### Purpose

Lab Approval Authority Master: Define who approves lab results by branch, category and sub-department.
Used by: Lab managers.
Before you start: User Master must be set up.

### Step by step

1. Open Lab Approval Authority Master from the menu.
2. Fill the required fields: Branch, Category, Approval flow, Approval required, Approval level, Status.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.
6. Other buttons: Add rule here.

### Fields and rules

Fields on the screen: Applies to, Branch, Category, Sub Department, Approval setup, Approval Flow, All Approvals Required, Approval Level, Approvers, Provisional approval and status, Provisional Approval, Default (All Branches), Lab Approval Authority Master, Overwrite Mapping, Yes, Overwrite, No.
Rules HIS checks before saving:
- Branch is required
- Category is required
- Select at least one sub department
- Approval flow is required
- Approval required is required
- Approval level is required
- Status is required

### Common errors and fixes

- "Branch is required": fill in or select Branch (marked with a star).
- "Category is required": fill in or select Category (marked with a star).
- "Select at least one sub department": enter a larger value, as the message says.
- "Approval flow is required": fill in or select Approval flow (marked with a star).
- "Approval required is required": fill in or select Approval required (marked with a star).
- "Approval level is required": fill in or select Approval level (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Lab Investigation Master (`/lab-investigation-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/labInvestigationMaster/index.tsx` · revision `ab42479f4994`_

### Purpose

Lab Investigation Master: Create lab investigations with category, sample and settings.
Used by: Lab administrators.
Records here are used in: Formula Master, Investigation Interpretation Template, Investigation Observation Mapping.

### Step by step

1. Open Lab Investigation Master from the menu.
2. Fill the required fields: Sub category name, Lab type, Sub sub category name, Sub category, Sub sub category, Investigation name, Report type, At least one sample type, TAT, At least one doctor department.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Save. HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.
6. Other buttons: Add New Lab Investigation.

### Fields and rules

Fields on the screen: Category, Sub Category, Sub Sub Category, Investigation Name, Snomed Code, Investigation Code, Short Name, Required Performing Doctor, Doctor Department, Report Type, Test Method, Sample Type, Default Sample Type, Gender.
Rules HIS checks before saving:
- Sub category name is required
- Lab type is required
- Sub sub category name is required
- Please select sub category
- Please select sub sub category
- Investigation name is required
- Report type is required
- At least one sample type is required
- At least one sample type is required
- TAT is required
- At least one doctor department is required

### Common errors and fixes

- "Sub category name is required": fill in or select Sub category name (marked with a star).
- "Lab type is required": fill in or select Lab type (marked with a star).
- "Sub sub category name is required": fill in or select Sub sub category name (marked with a star).
- "Please select sub category": fill in or select Sub category (marked with a star).
- "Please select sub sub category": fill in or select Sub sub category (marked with a star).
- "Investigation name is required": fill in or select Investigation name (marked with a star).
- "Report type is required": fill in or select Report type (marked with a star).
- "At least one sample type is required": fill in or select At least one sample type (marked with a star).
- "At least one sample type is required": fill in or select At least one sample type (marked with a star).
- "TAT is required": fill in or select TAT (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet. Its records are used in: Formula Master, Investigation Interpretation Template, Investigation Observation Mapping.

## Lab Master (`/lab-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/labMaster/components/FieldBoy.tsx` · revision `d6cba1a51274`_

### Purpose

Lab Master: Maintain lab lists: field boys, result comments, methods and sample rejection reasons.
Used by: Lab administrators.

### Step by step

1. Open Lab Master from the menu.
2. Fill the required fields: Sample type name, Sample color, Status, Test method, Field boy, Sample rejection remark, Sample remarks, Investigation Name, Comment Name, Comment Value.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Field Boy Name, Investigation, Comment Name, Comment Value, Sample Rejection Remarks Name, Sample Remarks Name, Sample Type Name, Sample Container Color, Test Method Name.
Rules HIS checks before saving:
- Sample type name is required
- Sample color is required
- Status is required
- Test method is required
- Field boy is required
- Sample rejection remark is required
- Sample remarks is required
- Investigation Name is required
- Investigation Name is required
- Comment Name is required
- Comment Value is required

### Common errors and fixes

- "Sample type name is required": fill in or select Sample type name (marked with a star).
- "Sample color is required": fill in or select Sample color (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- "Test method is required": fill in or select Test method (marked with a star).
- "Field boy is required": fill in or select Field boy (marked with a star).
- "Sample rejection remark is required": fill in or select Sample rejection remark (marked with a star).
- "Sample remarks is required": fill in or select Sample remarks (marked with a star).
- "Investigation Name is required": fill in or select Investigation Name (marked with a star).
- "Investigation Name is required": fill in or select Investigation Name (marked with a star).
- "Comment Name is required": fill in or select Comment Name (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Lab Work Sheet (`/lab-work-sheet`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/labWorkSheet/index.tsx` · revision `14a38424861e`_

### Purpose

Lab Work Sheet: Print work sheets for samples, singly or in bulk.
Used by: Lab technicians.

### Step by step

1. Open Lab Work Sheet from the menu.
2. Find the sample by UHID or by scanning the barcode (press Enter), or filter by date.
3. Open the test and enter or check the results and remarks.
4. Click Save, then print the report when it is approved.
5. Other buttons: Bulk Print.

### Fields and rules

Fields on the screen: UHID, Bar Code, Patient Name, Lab No, Department, Sub Department, Client/Panel, Investigation Name, From Date, To Date.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Laboratory Help (`/laboratory-help`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/laboratoryHelp/components/AddRemarkPopup.tsx` · revision `ea30cf8b6a70`_

### Purpose

Laboratory Help: Help desk view of samples: collect samples, add remarks and upload documents.
Used by: Lab front desk.
Before you start: OPD Billing must be set up.

### Step by step

1. Open Laboratory Help from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: Remark, One remark, Document name, File.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.
6. Other buttons: Collect Sample, Upload.

### Fields and rules

Fields on the screen: Add Remarks, Sample Remark, Is Internal, Document Name, CollectionPending, Sample Collected, Sample Rejected, Dept. Receiving Pending, Department Received, Result Pending, Report Approval Pending, Hold, Approved, Dispatched, Printed, Urgent, Abnormal, Patient Type.
Rules HIS checks before saving:
- Remark is required
- Select atleast one remark
- Please select one remark
- Document name is required
- Please select a document name
- File is required
- Unsupported file format (only JPEG, PNG, or PDF)
- File size too large (max 5MB)

### Common errors and fixes

- "Remark is required": fill in or select Remark (marked with a star).
- "Select atleast one remark": correct the value as the message says.
- "Please select one remark": fill in or select One remark (marked with a star).
- "Document name is required": fill in or select Document name (marked with a star).
- "Please select a document name": fill in or select Document name (marked with a star).
- "File is required": fill in or select File (marked with a star).
- "Unsupported file format (only JPEG, PNG, or PDF)": correct the value as the message says.
- "File size too large (max 5MB)": correct the value as the message says.
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Micro Report Master (`/micro-report-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/microReportMaster/components/AntibioticGroupPopup.tsx` · revision `e9577f52a344`_

### Purpose

Micro Report Master: Maintain microbiology report options: organisms, antibiotics and antibiotic groups.
Used by: Lab administrators.

### Step by step

1. Open Micro Report Master from the menu.
2. Fill the required fields: Organism name, Organism group, Status, Organism group name, Antibiotic name, Antibiotic group, Antibiotic group name, Template type, Template name.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Update. HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.
6. Other buttons: Map.

### Fields and rules

Fields on the screen: Antibiotic Group Name, Antibiotic Name, Antibiotic Group, Template Type, Template Name, Organism, Antibiotic, Antibiotic Class, BreakPoint, SDD, Ref Range I, Ref Range S, Ref Range R, Organism Group Name, Organism Name, Organism Group.
Rules HIS checks before saving:
- Organism name is required
- Organism group is required
- Status is required
- Organism group name is required
- Antibiotic name is required
- Antibiotic group is required
- Antibiotic group name is required
- Template type is required
- Template name is required

### Common errors and fixes

- "Organism name is required": fill in or select Organism name (marked with a star).
- "Organism group is required": fill in or select Organism group (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- "Organism group name is required": fill in or select Organism group name (marked with a star).
- "Antibiotic name is required": fill in or select Antibiotic name (marked with a star).
- "Antibiotic group is required": fill in or select Antibiotic group (marked with a star).
- "Antibiotic group name is required": fill in or select Antibiotic group name (marked with a star).
- "Template type is required": fill in or select Template type (marked with a star).
- "Template name is required": fill in or select Template name (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Micro Result Entry (`/micro-result-entry`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/microResultEntry/index.tsx` · revision `979ae3b07824`_

### Purpose

Micro Result Entry: Enter and print microbiology results.
Used by: Microbiologists.
Before you start: Department Receive must be set up.

### Step by step

1. Open Micro Result Entry from the menu.
2. Find the sample by UHID or by scanning the barcode (press Enter), or filter by date.
3. Open the test and enter or check the results and remarks.
4. Click Save, then print the report when it is approved.
5. Other buttons: Print.

### Fields and rules

Fields on the screen: UHID, Bar Code, Patient Name, Lab No, Client/Panel, Department, From Date, To Date, Investigation.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Pathology Result Entry (`/pathology-result-entry`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/labResultEntry/index.tsx` · revision `a847bca034e1`_

### Purpose

Pathology Result Entry: Enter, verify and save pathology results.
Used by: Lab technicians.
Before you start: Department Receive must be set up.

### Step by step

1. Open Pathology Result Entry from the menu.
2. Find the sample by UHID or by scanning the barcode (press Enter), or filter by date.
3. Open the test and enter or check the results and remarks.
4. Click Save, then print the report when it is approved.
5. Other buttons: Print, Reprint Barcode Sticker.

### Fields and rules

Fields on the screen: Sample Remark, Is Internal, from Date, To Date, Patient Name, Type, IPD Number, Lab Number, UHID, Barcode, Department, Investigation Name, Quick Search.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the Lab sample to report process (step 4 of 5). Before: Department Receive. Next: Lab Tat Monitor (Watch turnaround time and follow up late samples).

## Refer Lab Master (`/refer-lab-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/referLabMaster/index.tsx` · revision `172d32578681`_

### Purpose

Refer Lab Master: Keep external labs used for referrals and outsourcing.
Used by: Lab administrators.
Records here are used in: Send Outsource.

### Step by step

1. Open Refer Lab Master from the menu.
2. Fill the required fields: Refer lab name, Status, Branch.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Refer Lab Name, Contact Person, Contact No, Address, Branch.
Rules HIS checks before saving:
- Refer lab name is required
- Status is required
- Branch is required

### Common errors and fixes

- "Refer lab name is required": fill in or select Refer lab name (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- "Branch is required": fill in or select Branch (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet. Its records are used in: Send Outsource.

## Result Entry Pathology (`/result-entry-pathology`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/resultEntryPathology/components/AddRemarkPopup.tsx` · revision `ea30cf8b6a70`_

### Purpose

Result Entry Pathology: Enter pathology results, add remarks and upload documents.
Used by: Lab technicians.
Before you start: Department Receive must be set up.

### Step by step

1. Open Result Entry Pathology from the menu.
2. Find the sample by UHID or by scanning the barcode (press Enter), or filter by date.
3. Open the test and enter or check the results and remarks.
4. Click Save, then print the report when it is approved.
5. Other buttons: Upload.

### Fields and rules

Fields on the screen: Add Remarks, Sample Remark, Is Internal, Document Name, Reject Sample, Cancellation Reason, Collect Sample, Rejected, On Hold, Approved, Dispatched, Report Generated, Received, Collected, Pending, View Details, Print Sample, Upload Document.
Rules HIS checks before saving:
- Remark is required
- Select atleast one remark
- Please select one remark
- Document name is required
- Please select a document name
- File is required
- Unsupported file format (only JPEG, PNG, or PDF)
- File size too large (max 5MB)

### Common errors and fixes

- "Remark is required": fill in or select Remark (marked with a star).
- "Select atleast one remark": correct the value as the message says.
- "Please select one remark": fill in or select One remark (marked with a star).
- "Document name is required": fill in or select Document name (marked with a star).
- "Please select a document name": fill in or select Document name (marked with a star).
- "File is required": fill in or select File (marked with a star).
- "Unsupported file format (only JPEG, PNG, or PDF)": correct the value as the message says.
- "File size too large (max 5MB)": correct the value as the message says.
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Result Entry Radiology (`/result-entry-radiology`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/resultEntryRadiology/components/AddRemarkPopup.tsx` · revision `ea30cf8b6a70`_

### Purpose

Result Entry Radiology: Enter radiology reports, add remarks and upload documents.
Used by: Radiologists.
Before you start: OPD Billing must be set up.

### Step by step

1. Open Result Entry Radiology from the menu.
2. Find the sample by UHID or by scanning the barcode (press Enter), or filter by date.
3. Open the test and enter or check the results and remarks.
4. Click Save, then print the report when it is approved.
5. Other buttons: Upload.

### Fields and rules

Fields on the screen: Add Remarks, Sample Remark, Is Internal, Document Name, Reject Sample, Cancellation Reason, Collect Sample, Rejected, On Hold, Approved, Dispatched, Report Generated, Received, Collected, Pending, View Details, Print Sample, Upload Document.
Rules HIS checks before saving:
- Remark is required
- Select atleast one remark
- Please select one remark
- Document name is required
- Please select a document name
- File is required
- Unsupported file format (only JPEG, PNG, or PDF)
- File size too large (max 5MB)

### Common errors and fixes

- "Remark is required": fill in or select Remark (marked with a star).
- "Select atleast one remark": correct the value as the message says.
- "Please select one remark": fill in or select One remark (marked with a star).
- "Document name is required": fill in or select Document name (marked with a star).
- "Please select a document name": fill in or select Document name (marked with a star).
- "File is required": fill in or select File (marked with a star).
- "Unsupported file format (only JPEG, PNG, or PDF)": correct the value as the message says.
- "File size too large (max 5MB)": correct the value as the message says.
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Send Outsource (`/send-outsource`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/sendOutSource/index.tsx` · revision `bd95bea11e14`_

### Purpose

Send Outsource: Send tests to an external lab with the requisition form and sample list.
Used by: Lab staff.
Before you start: Refer Lab Master must be set up.

### Step by step

1. Open Send Outsource from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: the fields marked with a star.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.

### Fields and rules

Fields on the screen: Remove Test, Attach Requisition Form, Attach Sample List (Optional), Outsource Laboratory, Expected TAT (Days), Courier / Transport Mode, Tracking Number, Dispatch Date, Expected Report Date, Remarks, From Date, To Date, Sample Type, Department, Physician, Outsource Lab, Patient ID / Name, Sample ID / Barcode.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Investigation Interpretation Template (`/template-investigation-interpretation`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/investigationInterpretationTemplate/index.tsx` · revision `52e145e28e3e`_

### Purpose

Investigation Interpretation Template: Write interpretation templates that print with an investigation's results.
Used by: Lab administrators.
Before you start: Lab Investigation Master must be set up.

### Step by step

1. Open Investigation Interpretation Template from the menu.
2. Fill the required fields: Mapping type, Template name, Comment, Status, Observation, List of values, Investigation name.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Save. HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Mapping Type, Investigation Name, Template Name, Interpretation Name, List of Values, Observation, Comments.
Rules HIS checks before saving:
- Mapping type is required
- Template name is required
- Comment is required
- Status is required
- Observation is required
- List of values is required
- Investigation name is required

### Common errors and fixes

- "Mapping type is required": fill in or select Mapping type (marked with a star).
- "Template name is required": fill in or select Template name (marked with a star).
- "Comment is required": fill in or select Comment (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- "Observation is required": fill in or select Observation (marked with a star).
- "List of values is required": fill in or select List of values (marked with a star).
- "Investigation name is required": fill in or select Investigation name (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.
