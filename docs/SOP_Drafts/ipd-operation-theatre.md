# IPD & Operation Theatre — SOP drafts

Owner label: `ipd-operation-theatre` · 9 screens · status: **draft, needs review**

## Bed Details (`/bed-details`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/bedDetails/index.tsx` · revision `922092a89522`_

### Purpose

Bed Details: See bed occupancy: totals, available and occupied beds, today's admissions and discharges, by doctor or corporate.
Used by: Ward and admission desk staff.

### Step by step

1. Open Bed Details from the menu.
2. Choose the filters (branch, dates, doctor or status) and search.
3. Review the figures; open a row for details where available.
4. Print or export if you need a copy. Numbers follow your branch and rights.
5. Other buttons: Bed Occupancy Report, All Beds, Doctor Wise, Corporate Wise, Bed Occupancy.

### Fields and rules

Fields on the screen: Total Beds, Available Beds, Occupied Beds, Today Admission, Today Discharge, Beds Occupancy.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the IPD admission to billing process (step 3 of 5). Before: IPDAdmission. Next: Ot Booking (Book the operation theatre when surgery is planned).

## Bed Info (`/bed-info`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/bedInfo/index.tsx` · revision `8bc3ec69dca0`_

### Purpose

Bed Info: See every bed's live status: occupied, available, reserved or cleaning.
Used by: Ward and admission desk staff.

### Step by step

1. Open Bed Info from the menu.
2. Choose the filters (branch, dates, doctor or status) and search.
3. Review the figures; open a row for details where available.
4. Print or export if you need a copy. Numbers follow your branch and rights.

### Fields and rules

Fields on the screen: Total Beds, Occupied, Available, Reserved, Cleaning, Blocked, Occupancy Rate, Toggle Recent Bed Activities, General, Semi Private, Private, ICU / HDU, Hospital, Floor, Ward.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Bed Master (`/bed-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/bedMaster/index.tsx` · revision `07c9b8de0f39`_

### Purpose

Bed Master: Create beds with branch, type, block, floor and ward.
Used by: Administrators.
Records here are used in: IPDAdmission.

### Step by step

1. Open Bed Master from the menu.
2. Fill the required fields: Branch, Type, Block, Floor, Ward name, Room name, Bed number, Floor name, Block name.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Branch Name, Type, Block, Floor, Ward Name / No, Room Name, Applicable for, Block Name, Floor Name, Ward Name/Number.
Rules HIS checks before saving:
- Branch is required
- Type is required
- Block is required
- Floor is required
- Ward name is required
- Room name is required
- Bed number is required
- Bed number must be between 1 and 25
- Floor name is required
- Block name is required

### Common errors and fixes

- "Branch is required": fill in or select Branch (marked with a star).
- "Type is required": fill in or select Type (marked with a star).
- "Block is required": fill in or select Block (marked with a star).
- "Floor is required": fill in or select Floor (marked with a star).
- "Ward name is required": fill in or select Ward name (marked with a star).
- "Room name is required": fill in or select Room name (marked with a star).
- "Bed number is required": fill in or select Bed number (marked with a star).
- "Bed number must be between 1 and 25": enter numbers only.
- "Floor name is required": fill in or select Floor name (marked with a star).
- "Block name is required": fill in or select Block name (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet. Its records are used in: IPDAdmission.

## IPDAdmission (`/ipd-admission`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

_Source: `HIS_Frontend/src/screens/ipdAdmission/index.tsx` · revision `9f10c298ade0`_

### Purpose

IPDAdmission: Admit a patient: insurance or corporate, doctors, bed and admission details.
Used by: Admission desk.
Before you start: Patient Registration; Bed Master must be set up.
Tip: Search the old patient first to avoid a duplicate registration.

### Step by step

1. Open IPDAdmission from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: Primary doctor, Billing type, Room type, Bed, Admission date, Admission time, MLC number, MLC type, Injury type, Officer phone.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.
6. Other buttons: Search Old Patient.

### Fields and rules

Fields on the screen: Insurance Company, Corporate, Doctor Specialization, Primary Doctor, Secondary Doctor, Refer Doctor, PRO Name, Billing Type, Room Type, Room/Bed, Attender Title, Attender Name, Attender Contact Number, Admission Type, Admission Date, Admission Time, Handle With Care, Name Masking.
Rules HIS checks before saving:
- Primary doctor is required
- Billing type is required
- Room type is required
- Bed is required
- Admission date is required
- Admission time is required
- Attendant contact number must be 10 digits
- MLC number is required
- MLC type is required
- Injury type is required
- Officer phone is required
- Officer phone must be 10 digits

### Common errors and fixes

- "Primary doctor is required": fill in or select Primary doctor (marked with a star).
- "Billing type is required": fill in or select Billing type (marked with a star).
- "Room type is required": fill in or select Room type (marked with a star).
- "Bed is required": fill in or select Bed (marked with a star).
- "Admission date is required": fill in or select Admission date (marked with a star).
- "Admission time is required": fill in or select Admission time (marked with a star).
- "Attendant contact number must be 10 digits": enter exactly 10 digits, numbers only, no spaces or country code.
- "MLC number is required": fill in or select MLC number (marked with a star).
- "MLC type is required": fill in or select MLC type (marked with a star).
- "Injury type is required": fill in or select Injury type (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the IPD admission to billing process (step 2 of 5). Before: Patient Registration. Next: Bed Details (Allocate, transfer or release beds for admitted patients).

## Ot Booking (`/ot-booking`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/otBooking/index.tsx` · revision `7111f74b48e1`_

### Purpose

Ot Booking: Book an operation for an admitted patient: surgery, team, blood requirement and slot.
Used by: OT coordinators.
Before you start: IPD Admission; OT Master must be set up.

### Step by step

1. Open Ot Booking from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: the fields marked with a star.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.
6. Other buttons: Search Old Patient.

### Fields and rules

Fields on the screen: IPD Number, IPD Visit ID, Blood Required, No of blood Unit, Blood Group, Infectious Case, Infectious Remarks, Diagnosis, Surgeon, Anesthetist, Asst Surgeon 1, Asst Surgeon 2, Asst Anesthetist, Anesthesia Type, Perfusionist, Scrub Nurse(s).

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the IPD admission to billing process (step 4 of 5). Before: Bed Details. Next: Ipd Billing (Review the running IPD bill, collect advances and settle on discharge).

## Ot Master (`/ot-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/otMaster/index.tsx` · revision `eca6f3e3ad4b`_

### Purpose

Ot Master: Create operation theatres with their working hours.
Used by: OT managers.
Records here are used in: Ot Booking, Ot Schedular.

### Step by step

1. Open Ot Master from the menu.
2. Fill the required fields: Branch Name, OT Name, OT Start Time, OT End Time, OT Slot In Mins, Status.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Save. HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Branch Name, OT Name, OT Start Time, OT End Time, OT Slot(Mins).
Rules HIS checks before saving:
- Branch Name is required
- OT Name is required
- OT Start Time is required
- OT End Time is required
- OT End Time must be greater than OT Start Time
- OT Slot In Mins is required
- Status is required

### Common errors and fixes

- "Branch Name is required": fill in or select Branch Name (marked with a star).
- "OT Name is required": fill in or select OT Name (marked with a star).
- "OT Start Time is required": fill in or select OT Start Time (marked with a star).
- "OT End Time is required": fill in or select OT End Time (marked with a star).
- "OT End Time must be greater than OT Start Time": enter a larger value, as the message says.
- "OT Slot In Mins is required": fill in or select OT Slot In Mins (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet. Its records are used in: Ot Booking, Ot Schedular.

## Ot Process Master (`/ot-process-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/otProcessMaster/index.tsx` · revision `a345988df58d`_

### Purpose

Ot Process Master: Define OT process steps and their sequence.
Used by: OT managers.

### Step by step

1. Open Ot Process Master from the menu.
2. Choose the record to map (role, group, process or test).
3. Select or order the items to link, as the screen shows.
4. Click Save. Users may need to sign in again to see access or menu changes.
5. Other buttons: Sequence Mapping.

### Fields and rules

Fields on the screen: OT Process Sequence Mapping, Process Key, Process Name, Is System Process, Icon.
Rules HIS checks before saving:
- Process Name is required
- Process key is required
- Please select an icon
- Active is required

### Common errors and fixes

- "Process Name is required": fill in or select Process Name (marked with a star).
- "Process key is required": fill in or select Process key (marked with a star).
- "Please select an icon": fill in or select Icon (marked with a star).
- "Active is required": fill in or select Active (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Ot Schedular (`/ot-schedular`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/otSchedular/index.tsx` · revision `86946c0014f9`_

### Purpose

Ot Schedular: Plan the OT calendar: book slots and add breaks per theatre and date.
Used by: OT coordinators.
Before you start: OT Master must be set up.

### Step by step

1. Open Ot Schedular from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: the fields marked with a star.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.
6. Other buttons: Clear, Book OT, Take Break.

### Fields and rules

Fields on the screen: Remove break, OT Name, Time Slot, Date, Clear selection, Cancel OT Booking, Reason for Cancellation (Optional).

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Surgery Master (`/surgery-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/surgeryMaster/index.tsx` · revision `c269a100ee07`_

### Purpose

Surgery Master: Define surgery components and whether each needs a doctor or is a base component.
Used by: OT managers, billing.

### Step by step

1. Open Surgery Master from the menu.
2. Fill the required fields: Name, Has Doctor, Share percentage, Active.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Name, Has Doctor, Is Base Component, Share Precentage (%).
Rules HIS checks before saving:
- Name is required
- Has Doctor is required
- Share percentage is required
- Share percentage cannot be less than 0
- Share percentage cannot be greater than 100
- Active is required

### Common errors and fixes

- "Name is required": fill in or select Name (marked with a star).
- "Has Doctor is required": fill in or select Has Doctor (marked with a star).
- "Share percentage is required": fill in or select Share percentage (marked with a star).
- "Share percentage cannot be less than 0": enter a smaller value, as the message says.
- "Share percentage cannot be greater than 100": enter a larger value, as the message says.
- "Active is required": fill in or select Active (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.
