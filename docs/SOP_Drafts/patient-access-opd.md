# Patient Access & OPD — SOP drafts

Owner label: `patient-access-opd` · 5 screens · status: **draft, needs review**

## Opd Appointment (`/opd-appointment`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

_Source: `HIS_Frontend/src/screens/opdAppointment/index.tsx` · revision `e97115af5364`_

### Purpose

Opd Appointment: Book an OPD appointment for a patient with a doctor and slot.
Used by: Front desk.
Before you start: Doctor Master (with timings) must be set up.
Tip: Search the old patient first to avoid duplicates.

### Step by step

1. Open Opd Appointment from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: Title, First name, DOB, Gender, ID proof number, Contact, Valid email address, Corporate.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.
6. Other buttons: Search Old Patient.

### Fields and rules

Fields on the screen: Appointment Slots, Appointment Date, Title, First Name, Middle Name, Last Name, Age (Yrs), Years, Months, Days, DOB, Gender, Contact, Address, Pin Code, Country.
Rules HIS checks before saving:
- Title is required
- First name is required
- Age (years) cannot be negative
- Age (years) seems invalid
- Months must be between 0 and 11
- Days must be between 0 and 31
- DOB is required
- Gender is required
- ID proof number is required
- Contact is required
- Contact number must be 10 digits
- Emergency contact number must be 10 digits
- Please enter a valid email address
- Corporate is required
- Pincode must be 6 digits

### Common errors and fixes

- "Title is required": fill in or select Title (marked with a star).
- "First name is required": fill in or select First name (marked with a star).
- "Age (years) cannot be negative": correct the value as the message says.
- "Age (years) seems invalid": correct the value as the message says.
- "Months must be between 0 and 11": correct the value as the message says.
- "Days must be between 0 and 31": correct the value as the message says.
- "DOB is required": fill in or select DOB (marked with a star).
- "Gender is required": fill in or select Gender (marked with a star).
- "ID proof number is required": fill in or select ID proof number (marked with a star).
- "Contact is required": fill in or select Contact (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the OPD patient journey process (step 2 of 6). Before: Patient Registration. Next: Opd Appointment Confirmation (Confirm the patient has arrived for the booked visit).

## Patient Advance (`/patient-advance`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/patientAdvance/index.tsx` · revision `ff619988d162`_

### Purpose

Patient Advance: Collect or adjust an advance deposit on a patient's account.
Used by: Cashiers.
Before you start: Patient Registration must be set up.

### Step by step

1. Open Patient Advance from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: the fields marked with a star.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.
6. Other buttons: Search Old Patient.

### Fields and rules

Fields on the screen: Total Credit Amount, Total Debit Amount, Total Refund Amount, Total Net Amount, Advance Type.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Patient Document Master (`/patient-document`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/documentMaster/index.tsx` · revision `96ee0edf315c`_

### Purpose

Patient Document Master: Define the patient document types (category, name, code) that can be uploaded.
Used by: Administrators.

### Step by step

1. Open Patient Document Master from the menu.
2. Fill the required fields: Document Name, Document Code, Status, Document category.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Document Category, Document Name, Document Code, Is Mandatory.
Rules HIS checks before saving:
- Document Name is required
- Document Code is required
- Status is required
- Document category is required

### Common errors and fixes

- "Document Name is required": fill in or select Document Name (marked with a star).
- "Document Code is required": fill in or select Document Code (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- "Document category is required": fill in or select Document category (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Patient Form Master (`/patient-form-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/patientFormMaster/index.tsx` · revision `5bad37633c50`_

### Purpose

Patient Form Master: Maintain the patient forms (consent and others) available in HIS.
Used by: Administrators.

### Step by step

1. Open Patient Form Master from the menu.
2. Fill the required fields: Form name, Status.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Form Name, Refresh, View PDF, Download PDF, Edit form.
Rules HIS checks before saving:
- Form name is required
- Form name cannot exceed 200 characters
- Status is required

### Common errors and fixes

- "Form name is required": fill in or select Form name (marked with a star).
- "Form name cannot exceed 200 characters": shorten it to 200 characters or fewer.
- "Status is required": fill in or select Status (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Patient Registration (`/patient-registration`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

_Source: `HIS_Frontend/src/screens/patientRegistration/components/Address.tsx` · revision `00376bc6ea9c`_

### Purpose

Patient Registration: Register a new patient and get a UHID.
Used by: Front desk.
Records here are used in: IPDAdmission, Opd Billing, Patient Advance.

### Step by step

1. Open Patient Registration from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: Title, First name, DOB, Gender, ID proof number, Contact, Valid email address, Corporate.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.
6. Other buttons: Capture, Upload Photo, Documents, Search Old Patient.

### Fields and rules

Fields on the screen: Address, Pincode, Country, State, District, City, Patient Documents, Other Details, Emergency Contact No., Landline Number, Birth Place, Religion, Relation Phone, Relation Age.
Rules HIS checks before saving:
- Title is required
- First name is required
- Age (years) cannot be negative
- Age (years) seems invalid
- Months must be between 0 and 11
- Days must be between 0 and 31
- DOB is required
- Gender is required
- ID proof number is required
- Contact is required
- Contact number must be 10 digits
- Emergency contact number must be 10 digits
- Please enter a valid email address
- Corporate is required
- Pincode must be 6 digits

### Common errors and fixes

- "Title is required": fill in or select Title (marked with a star).
- "First name is required": fill in or select First name (marked with a star).
- "Age (years) cannot be negative": correct the value as the message says.
- "Age (years) seems invalid": correct the value as the message says.
- "Months must be between 0 and 11": correct the value as the message says.
- "Days must be between 0 and 31": correct the value as the message says.
- "DOB is required": fill in or select DOB (marked with a star).
- "Gender is required": fill in or select Gender (marked with a star).
- "ID proof number is required": fill in or select ID proof number (marked with a star).
- "Contact is required": fill in or select Contact (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the OPD patient journey process (step 1 of 6). Next: Opd Appointment (Book the doctor, date and slot for the registered patient).
Part of the IPD admission to billing process (step 1 of 5). Next: IPDAdmission (Admit the patient with the treating doctor, ward and payer details).
