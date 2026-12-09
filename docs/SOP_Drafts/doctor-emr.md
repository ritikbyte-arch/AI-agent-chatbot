# Doctor & EMR — SOP drafts

Owner label: `doctor-emr` · 10 screens · status: **draft, needs review**

## Allergy Master (`/allergy-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/allergyMaster/index.tsx` · revision `1cbabc1cba6d`_

### Purpose

Allergy Master: Maintain allergy types and sub-types offered when recording a patient's allergies.
Used by: EMR administrators.

### Step by step

1. Open Allergy Master from the menu.
2. Fill the required fields: Allergy Type, Allergy Sub Type, Text only, Normal range, Numbers only, Border Range, High range, Unit, Document, Status.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Allergy Type, Allergy Sub Type Name, Normal Range, Border Range, High Range, Default Reading, Unit, Upload Document, Description, write description here.
Rules HIS checks before saving:
- Please select Allergy Type
- Allergy Type is required
- Allergy Sub Type is required
- Please enter text only
- Normal range is required
- Please enter numbers only
- Border Range is required
- Please enter numbers only
- Border Range must be greater than Normal Range
- High range is required
- Please enter numbers only
- High Range must be greater than Border Range
- Please enter numbers only
- Unit is required
- Please enter numbers only
- Document is required

### Common errors and fixes

- "Please select Allergy Type": fill in or select Allergy Type (marked with a star).
- "Allergy Type is required": fill in or select Allergy Type (marked with a star).
- "Allergy Sub Type is required": fill in or select Allergy Sub Type (marked with a star).
- "Please enter text only": fill in or select Text only (marked with a star).
- "Normal range is required": fill in or select Normal range (marked with a star).
- "Please enter numbers only": fill in or select Numbers only (marked with a star).
- "Border Range is required": fill in or select Border Range (marked with a star).
- "Please enter numbers only": fill in or select Numbers only (marked with a star).
- "Border Range must be greater than Normal Range": enter a larger value, as the message says.
- "High range is required": fill in or select High range (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Consultation Header Master (`/consultation-header-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/consultationHeaderMaster/index.tsx` · revision `628d71c4a29c`_

### Purpose

Consultation Header Master: Set what appears at the top of a doctor's consultation (header sections) by department and doctor.
Used by: EMR administrators.
Before you start: Doctor Master must be set up.

### Step by step

1. Open Consultation Header Master from the menu.
2. Choose the branch, department or doctor the setting is for.
3. Set the options (Header Name, Display Name, Control Type, Show On Print, Used For, Status where marked required).
4. Click Save. The change affects other screens, so tell the users who depend on it.

### Fields and rules

Fields on the screen: Type, Department, Doctor, Header, Display Name, Control Type, Show on Print, Show in Temperature Room, Used for, Type option and press Enter, Type an option and press Enter, Score, Value, Description, Add Record.
Rules HIS checks before saving:
- Header Name is required
- Display Name is required
- Control Type is required
- Show On Print is required
- Used For is required
- Status is required

### Common errors and fixes

- "Header Name is required": fill in or select Header Name (marked with a star).
- "Display Name is required": fill in or select Display Name (marked with a star).
- "Control Type is required": fill in or select Control Type (marked with a star).
- "Show On Print is required": fill in or select Show On Print (marked with a star).
- "Used For is required": fill in or select Used For (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Diagnosis Master (`/diagnosis-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Few field labels were found; check the field list against the screen.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/diagnosisMaster/index.tsx` · revision `8b7160514c9a`_

### Purpose

Diagnosis Master: Maintain the diagnosis list doctors pick from, with an optional SNOMED code found by search.
Used by: EMR administrators.
Tip: Pick the SNOMED match from search; the code can still be edited.

### Step by step

1. Open Diagnosis Master from the menu.
2. Fill the required fields: the fields marked with a star.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Diagnosis Name, SNOMED Code (optional).

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Doctor Consultation New (`/doctor-consultation-new`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/doctorConsultationNew/components/AllergyMasterPopup.tsx` · revision `0143d96bc506`_

### Purpose

Doctor Consultation New: Record the consultation: complaints, allergies, vitals, diagnosis, investigations and prescription.
Used by: Doctors.
Before you start: OPD Appointment or OPD Billing must be set up.
Tip: No clinical advice comes from the assistant; it only explains the screen.

### Step by step

1. Open Doctor Consultation New from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: the fields marked with a star.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.
6. Other buttons: New, Confirm Delete, Add Column, Add.

### Fields and rules

Fields on the screen: Allergy Type, Allergy Name, SNOMED Code (optional), Type Of Allergy, Allergen Name, Reaction / Any Adverse Drug Event, Remarks, Optional remarks, Interaction Severity, Clinical Status, Verification Status, De-Activation Remarks, Section complete, Section incomplete, Switch to a Template, Save or apply a Care Plan, Copy a whole past visit, View & annotate patient reports.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the OPD patient journey process (step 4 of 6). Before: Opd Appointment Confirmation. Next: Opd Billing (Bill the consultation, services and ordered tests, and collect payment).

## Doctor Master (`/doctor-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/doctorMaster/components/CardRightButtonPopup.tsx` · revision `7e94f87a4ff4`_

### Purpose

Doctor Master: Create doctors with department, type, fees and status, and map their OPD timings.
Used by: Administrators, OPD managers.
Before you start: User Department must be set up.
Records here are used in: Consultation Header Master, EMRTemplates, Emr Controls Page, Print Settings, Vital Master.
Tip: Use Map Timing so appointment slots appear.

### Step by step

1. Open Doctor Master from the menu.
2. Fill the required fields: Specialization, Status, Department, Department type, Title, Doctor Name, Gender, DOB, Contact, Doctor Role.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Save. HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.
6. Other buttons: Map Timing.

### Fields and rules

Fields on the screen: Department, Department Type, Title, Doctor Name, Gender, Contact No., Email, Address, DOB, Specialization, Profile Summary, Doctor Role, Registration No., OPD Room.
Rules HIS checks before saving:
- Specialization is required
- Status is required
- Department is required
- Department type is required
- Title is required
- Doctor Name is required
- Gender is required
- DOB is required
- Contact is required
- Contact number must be exactly 10 digits
- Invalid email
- Doctor Role is required
- Profile Summary is required
- Please select at least one branch
- User name is required
- Password is required

### Common errors and fixes

- "Specialization is required": fill in or select Specialization (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- "Department is required": fill in or select Department (marked with a star).
- "Department type is required": fill in or select Department type (marked with a star).
- "Title is required": fill in or select Title (marked with a star).
- "Doctor Name is required": fill in or select Doctor Name (marked with a star).
- "Gender is required": fill in or select Gender (marked with a star).
- "DOB is required": fill in or select DOB (marked with a star).
- "Contact is required": fill in or select Contact (marked with a star).
- "Contact number must be exactly 10 digits": enter exactly 10 digits, numbers only, no spaces or country code.
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet. Its records are used in: Consultation Header Master, EMRTemplates, Emr Controls Page, Print Settings, Vital Master.

## Emr Controls Page (`/emr-controls`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/emrControls/index.tsx` · revision `3a1d75aeba39`_

### Purpose

Emr Controls Page: Configure EMR sections per department and doctor, conditional controls and score formulas.
Used by: EMR administrators.
Before you start: Doctor Master must be set up.

### Step by step

1. Open Emr Controls Page from the menu.
2. Choose the branch, department or doctor the setting is for.
3. Set the options (Section Name, Display Name, Status where marked required).
4. Click Save. The change affects other screens, so tell the users who depend on it.
5. Other buttons: Add condition.

### Fields and rules

Fields on the screen: Type, Department, Doctor, Drag to reorder, Section Name, Display Name, View, Edit, Score Formula, Conditional Controls, Remove, Total.
Rules HIS checks before saving:
- Section Name is required
- Display Name is required
- Status is required

### Common errors and fixes

- "Section Name is required": fill in or select Section Name (marked with a star).
- "Display Name is required": fill in or select Display Name (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## EMRTemplates (`/emr-templates`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/emrTemplates/index.tsx` · revision `f2bcf928e9ba`_

### Purpose

EMRTemplates: Build EMR templates: categories and parameters doctors fill during consultation.
Used by: EMR administrators.
Before you start: Doctor Master must be set up.

### Step by step

1. Open EMRTemplates from the menu.
2. Choose the branch, department or doctor the setting is for.
3. Set the options (Category Name, Template Name, Display Name, Template Category, Status, This field, Applicable To, Form Name where marked required).
4. Click Create. The change affects other screens, so tell the users who depend on it.
5. Other buttons: Add Parameters, Add Category, Direct Parameter, Add Option.

### Fields and rules

Fields on the screen: Type, Department, Doctor, Comments, Drag to reorder, Parameter label, Edit parameter, Remove parameter, Category name, Remove category, Form Name, Display Name, View, Edit, Label Text, Field Type, Remove option, Add Template Category.
Rules HIS checks before saving:
- Category Name is required
- Template Name is required
- Display Name is required
- Template Category is required
- Status is required
- This field is required
- Applicable To is required
- Form Name is required

### Common errors and fixes

- "Category Name is required": fill in or select Category Name (marked with a star).
- "Template Name is required": fill in or select Template Name (marked with a star).
- "Display Name is required": fill in or select Display Name (marked with a star).
- "Template Category is required": fill in or select Template Category (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- "This field is required": fill in or select This field (marked with a star).
- "Applicable To is required": fill in or select Applicable To (marked with a star).
- "Form Name is required": fill in or select Form Name (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Procedure Master (`/procedure-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Few field labels were found; check the field list against the screen.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/procedureMaster/index.tsx` · revision `7ade66c5eab4`_

### Purpose

Procedure Master: Maintain the procedure list with an optional SNOMED code.
Used by: EMR administrators.

### Step by step

1. Open Procedure Master from the menu.
2. Fill the required fields: the fields marked with a star.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Procedure, SNOMED Code (optional).

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Refer Doctor Master (`/refer-doctor-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/referDoctorMaster/index.tsx` · revision `0875738e98ac`_

### Purpose

Refer Doctor Master: Keep external referring doctors and their PRO contacts.
Used by: Front desk, marketing.

### Step by step

1. Open Refer Doctor Master from the menu.
2. Fill the required fields: Title, Doctor Name, Contact, Pro Name, Status.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: PRO Name, Contact No, Title, Doctor Name, Clinic Name, Address, Pro Name, Refer Doctor Master.
Rules HIS checks before saving:
- Title is required
- Doctor Name is required
- Contact is required
- Pro Name is required
- Status is required
- Pro Name is required
- Contact is required
- Status is required

### Common errors and fixes

- "Title is required": fill in or select Title (marked with a star).
- "Doctor Name is required": fill in or select Doctor Name (marked with a star).
- "Contact is required": fill in or select Contact (marked with a star).
- "Pro Name is required": fill in or select Pro Name (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- "Pro Name is required": fill in or select Pro Name (marked with a star).
- "Contact is required": fill in or select Contact (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Vital Master (`/vital-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/vitalmaster/index.tsx` · revision `d6371c82be7d`_

### Purpose

Vital Master: Choose which vitals are recorded, by department and doctor.
Used by: EMR administrators.
Before you start: Doctor Master must be set up.

### Step by step

1. Open Vital Master from the menu.
2. Choose the branch, department or doctor the setting is for.
3. Set the options (the fields marked with a star where marked required).
4. Click Save. The change affects other screens, so tell the users who depend on it.

### Fields and rules

Fields on the screen: Type, Department, Doctor, Unit Name, Vital Name, SNOMED Code (optional), Unit, Add new unit, Min Range, Max Range.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.
