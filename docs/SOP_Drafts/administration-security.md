# Administration & Security — SOP drafts

Owner label: `administration-security` · 14 screens · status: **draft, needs review**

## Bank Master (`/bank-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/bankMaster/index.tsx` · revision `edfcdcc39032`_

### Purpose

Bank Master: Keep the list of banks and payee accounts used for payments, refunds and vendor settlements.
Used by: Accounts and administration staff.
Tip: Check PAN and account details against the cancelled cheque or bank letter.

### Step by step

1. Open Bank Master from the menu.
2. Fill the required fields: Bank name, Status, Payee name, Pan number, Bank account, Bank address, IFSC, PIN, TIN.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Payee Name, PAN Number, Bank Name, Bank Account Number, Bank Address, IFSC Code, PIN Code, TIN Number.
Rules HIS checks before saving:
- Bank name is required
- Status is required
- Payee name is required
- Pan number is required
- PAN must be of 10 digits
- Bank account is required
- Bank address is required
- IFSC is required
- PIN is required
- Only numbers allowed
- PIN must be of 6 digits
- TIN is required

### Common errors and fixes

- "Bank name is required": fill in or select Bank name (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- "Payee name is required": fill in or select Payee name (marked with a star).
- "Pan number is required": fill in or select Pan number (marked with a star).
- "PAN must be of 10 digits": enter exactly 10 digits, numbers only, no spaces or country code.
- "Bank account is required": fill in or select Bank account (marked with a star).
- "Bank address is required": fill in or select Bank address (marked with a star).
- "IFSC is required": fill in or select IFSC (marked with a star).
- "PIN is required": fill in or select PIN (marked with a star).
- "Only numbers allowed": correct the value as the message says.
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Branch Master (`/branch-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/branchMaster/index.tsx` · revision `76ce872af46b`_

### Purpose

Branch Master: Create and maintain hospital branches with their code and contact details. Every user, store and bill belongs to a branch.
Used by: System administrators.
Records here are used in: Branch Settings, Print Settings.
Tip: A branch code is used on documents; agree on it before creating the branch.

### Step by step

1. Open Branch Master from the menu.
2. Fill the required fields: Branch Name, Branch Code, Email, Contact, Status, Financial year start from.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Branch Name, Branch Code, Email, Contact Number-1, Contact Number-2, Address, Financial Year Start From, Branch Master.
Rules HIS checks before saving:
- Branch Name is required
- Branch Code is required
- Email is required
- Contact is required
- Status is required
- Financial year start from is required

### Common errors and fixes

- "Branch Name is required": fill in or select Branch Name (marked with a star).
- "Branch Code is required": fill in or select Branch Code (marked with a star).
- "Email is required": use the format name@domain.com.
- "Contact is required": fill in or select Contact (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- "Financial year start from is required": fill in or select Financial year start from (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet. Its records are used in: Branch Settings, Print Settings.

## Branch Settings (`/branch-settings`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/branchSettings/index.tsx` · revision `458c0a0796a4`_

### Purpose

Branch Settings: Set branch-level options such as the rate list and corporates a branch follows.
Used by: System administrators.
Before you start: Branch Master; Rate List Master; Corporate Master must be set up.

### Step by step

1. Open Branch Settings from the menu.
2. Choose the branch, department or doctor the setting is for.
3. Set the options (Branch, Country, State, District, City, Insurance company, Corporate where marked required).
4. Click Save. The change affects other screens, so tell the users who depend on it.

### Fields and rules

Fields on the screen: Branch, Corporate, Follow Rate List (IPD & OPD), Default Country, Default State, Default District, Default City, Default Insurance Company, Default Corporate, Branch Name, Category, Sub Category, Sub Sub Category, Investigation.
Rules HIS checks before saving:
- Branch is required
- Country is required
- State is required
- District is required
- City is required
- Insurance company is required
- Corporate is required

### Common errors and fixes

- "Branch is required": fill in or select Branch (marked with a star).
- "Country is required": fill in or select Country (marked with a star).
- "State is required": fill in or select State (marked with a star).
- "District is required": fill in or select District (marked with a star).
- "City is required": fill in or select City (marked with a star).
- "Insurance company is required": fill in or select Insurance company (marked with a star).
- "Corporate is required": fill in or select Corporate (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Company Setting (`/company-setting`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/companySetting/index.tsx` · revision `2046d4d2d08d`_

### Purpose

Company Setting: Set company-wide details: name, contact and email (SMTP) settings, and the application colour presets.
Used by: System administrators.
Tip: Test the email settings after saving so notifications keep working.

### Step by step

1. Open Company Setting from the menu.
2. Choose the branch, department or doctor the setting is for.
3. Set the options (Preset name, Hospital name, Hospital code, Email, Contact number 1, SMTP host, Port, User name, From email, From name where marked required).
4. Click Save as preset. The change affects other screens, so tell the users who depend on it.

### Fields and rules

Fields on the screen: Name for the current colours, Delete preset, Email (SMTP), SMTP host, Port, User name, Password, From email, From name, Use TLS (StartTLS), Timeout (seconds), Send a test email to, SMS gateway, API URL, Sender id, DLT entity id, DLT content id, Unicode (Hindi etc.).
Rules HIS checks before saving:
- Preset name cannot exceed 30 characters
- Preset name is required
- Preset name cannot exceed 30 characters
- This name is used by a built-in preset
- Name beside sidebar logo cannot exceed 20 characters
- Browser tab title cannot exceed 40 characters
- Hospital name is required
- Hospital name cannot exceed 200 characters
- Hospital code is required
- Hospital code must be up to 4 digits
- Website cannot exceed 200 characters
- Email is required
- Enter a valid email
- Email cannot exceed 100 characters
- Contact number 1 is required
- Contact number must be 10 digits

### Common errors and fixes

- "Preset name cannot exceed 30 characters": shorten it to 30 characters or fewer.
- "Preset name is required": fill in or select Preset name (marked with a star).
- "Preset name cannot exceed 30 characters": shorten it to 30 characters or fewer.
- "This name is used by a built-in preset": correct the value as the message says.
- "Name beside sidebar logo cannot exceed 20 characters": shorten it to 20 characters or fewer.
- "Browser tab title cannot exceed 40 characters": shorten it to 40 characters or fewer.
- "Hospital name is required": fill in or select Hospital name (marked with a star).
- "Hospital name cannot exceed 200 characters": shorten it to 200 characters or fewer.
- "Hospital code is required": fill in or select Hospital code (marked with a star).
- "Hospital code must be up to 4 digits": enter exactly 4 digits, numbers only, no spaces or country code.
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Location Master (`/location-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/loactionMaster/index.tsx` · revision `95a04bee1142`_

### Purpose

Location Master: Maintain states, districts and cities used in addresses (patients, vendors, branches).
Used by: System administrators.

### Step by step

1. Open Location Master from the menu.
2. Fill the required fields: the fields marked with a star.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: State Name, District Name, City, City Name, PinCode, Country, State, District.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Mrd Location Master (`/mrd-location`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/mrdLocation/index.tsx` · revision `9632d9389f8b`_

### Purpose

Mrd Location Master: Define Medical Records Department (MRD) rooms, racks and shelves where files are stored; shelves can be created automatically.
Used by: MRD staff, administrators.

### Step by step

1. Open Mrd Location Master from the menu.
2. Fill the required fields: the fields marked with a star.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Auto Create Shelfs, Room, Rack, Shelf.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Navigation Panel (`/navigation-pane`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/navigationPanel/index.tsx` · revision `6cbfd4e1327a`_

### Purpose

Navigation Panel: Arrange the HIS menu: tabs, their icons, sub-menu order and which pages sit under each tab.
Used by: System administrators.
Before you start: Tab Master must be set up.
Tip: Menu changes show for users after they sign in again.

### Step by step

1. Open Navigation Panel from the menu.
2. Choose the record to map (role, group, process or test).
3. Select or order the items to link, as the screen shows.
4. Click Save. Users may need to sign in again to see access or menu changes.
5. Other buttons: Tab Ordering, SubMenu Ordering, Page Mapping, Add New Pane.

### Fields and rules

Fields on the screen: Tab Name, Selected Icon Name, Icon Preview, Add tab, Sub Menu Name, Sub Menu Url, Sub Menu Ordering, Tab Ordering.
Rules HIS checks before saving:
- Tab Name is required
- Icon is required
- Tab Name is required
- Sub Menu Name is required
- Url is required
- Status is required

### Common errors and fixes

- "Tab Name is required": fill in or select Tab Name (marked with a star).
- "Icon is required": fill in or select Icon (marked with a star).
- "Tab Name is required": fill in or select Tab Name (marked with a star).
- "Sub Menu Name is required": fill in or select Sub Menu Name (marked with a star).
- "Url is required": fill in or select Url (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Print Settings (`/print-settings`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/printSettings/components/DoctorSignature.tsx` · revision `50ded1dbce26`_

### Purpose

Print Settings: Set the print layout for documents per branch and doctor, such as signature position and header details.
Used by: System administrators.
Before you start: Branch Master; Doctor Master must be set up.

### Step by step

1. Open Print Settings from the menu.
2. Choose the branch, department or doctor the setting is for.
3. Set the options (Branch, Type, Header body, Status, Sequence, Name, Prefix, Length, Preview, Doctor name where marked required).
4. Click Save. The change affects other screens, so tell the users who depend on it.
5. Other buttons: Default Settings.

### Fields and rules

Fields on the screen: Branch Name, Doctor Name, X-Axis Signature, Y-Axis Signature, Signature Upload, Default, Branch, Header Type, Role, Type, Header Variable, Variable Place Holder, Page & Body, Header, Footer, Footer Content, Digital Signature, QR Code.
Rules HIS checks before saving:
- Branch is required
- Type is required
- Header body is required
- Status is required
- Sequence is required
- Name is required
- Prefix is required
- Length is required
- Preview is required
- Doctor name is required
- X-Axis must be a number
- X-Axis must be between 0 and 1000
- X-Axis is required
- Y-Axis must be a number
- Y-Axis must be between 0 and 1000
- Y-Axis is required

### Common errors and fixes

- "Branch is required": fill in or select Branch (marked with a star).
- "Type is required": fill in or select Type (marked with a star).
- "Header body is required": fill in or select Header body (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- "Sequence is required": fill in or select Sequence (marked with a star).
- "Name is required": fill in or select Name (marked with a star).
- "Prefix is required": fill in or select Prefix (marked with a star).
- "Length is required": fill in or select Length (marked with a star).
- "Preview is required": fill in or select Preview (marked with a star).
- "Doctor name is required": fill in or select Doctor name (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## Role Master (`/role-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

_Source: `HIS_Frontend/src/screens/roleMaster/index.tsx` · revision `f534afbc90e5`_

### Purpose

Role Master: Create roles (for example Pharmacist, Billing Executive) with their icon. A role's screens and rights are given in User Authorization.
Used by: System administrators.
Records here are used in: User Authorization, User Master.
Tip: Create the role first, then assign its screens in User Authorization.

### Step by step

1. Open Role Master from the menu.
2. Fill the required fields: Role icon name, Role icon file, Role name, Status, Role Icon.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Role Icon Name, Role Name, Role Icon, Role Master.
Rules HIS checks before saving:
- Role icon name is required
- Role icon name cannot exceed 100 characters
- Role icon file is required
- Role icon must be a PNG image
- Role icon must be smaller than 5 KB
- Role name is required
- Status is required
- Role Icon is required

### Common errors and fixes

- "Role icon name is required": fill in or select Role icon name (marked with a star).
- "Role icon name cannot exceed 100 characters": shorten it to 100 characters or fewer.
- "Role icon file is required": fill in or select Role icon file (marked with a star).
- "Role icon must be a PNG image": correct the value as the message says.
- "Role icon must be smaller than 5 KB": correct the value as the message says.
- "Role name is required": fill in or select Role name (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- "Role Icon is required": fill in or select Role Icon (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the New staff user access process (step 2 of 4). Before: User Master. Next: User Authorization (Assign the role, branch and screens to the user).

## Tab Master (`/tab-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/tabMaster/index.tsx` · revision `394f75996e2a`_

### Purpose

Tab Master: Create menu tabs and pages (type, group, room type) and map them, so they can be placed in the menu and given to roles.
Used by: System administrators.
Records here are used in: Navigation Panel.

### Step by step

1. Open Tab Master from the menu.
2. Fill the required fields: Group type, Tab name, Tab view URL, Sequence no, Tab type, Room type, Icon, Status, Group type name.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Save. HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.
6. Other buttons: Tab Mapping.

### Fields and rules

Fields on the screen: Tab Type, Group Type, Room Type, Tab Name, Tab View URL, Sequence No, Icon, Group Type Name.
Rules HIS checks before saving:
- Group type is required
- Tab name is required
- Tab view URL is required
- Sequence no is required
- Tab type is required
- Room type is required
- Icon is required
- Status is required
- Group type name is required

### Common errors and fixes

- "Group type is required": fill in or select Group type (marked with a star).
- "Tab name is required": fill in or select Tab name (marked with a star).
- "Tab view URL is required": fill in or select Tab view URL (marked with a star).
- "Sequence no is required": fill in or select Sequence no (marked with a star).
- "Tab type is required": fill in or select Tab type (marked with a star).
- "Room type is required": fill in or select Room type (marked with a star).
- "Icon is required": fill in or select Icon (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- "Group type name is required": fill in or select Group type name (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet. Its records are used in: Navigation Panel.

## User Authorization (`/user-authorization`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/userAuthorization/components/AccessPanel.tsx` · revision `694fc0b6defe`_

### Purpose

User Authorization: Give a role its screens, rights, corporate mappings and chat rights for a branch. This decides what each user can see and do.
Used by: System administrators.
Before you start: Role Master; User Master must be set up.
Tip: Grant only what the role needs; users see changes after signing in again.

### Step by step

1. Open User Authorization from the menu.
2. Choose the record to map (role, group, process or test).
3. Select or order the items to link, as the screen shows.
4. Click Save chat rights. Users may need to sign in again to see access or menu changes.
5. Other buttons: Reset.

### Fields and rules

Fields on the screen: Corporate Mapping, Discharge Process, OT Process, Page Access, Room Mapping, Staff Chat rights, All Tabs, User Dashboard, User rights, User Rights, Roles, Branch Name, Authorization Type, Role, Authorization sections.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the New staff user access process (step 3 of 4). Before: Role Master. Next: Chat Authorization (Allow staff chat for the user where needed).

## User Department (`/user-department`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Few field labels were found; check the field list against the screen.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/userDepartment/index.tsx` · revision `4d4281412f7b`_

### Purpose

User Department: Maintain the departments users belong to.
Used by: System administrators.
Records here are used in: Doctor Master, User Master.

### Step by step

1. Open User Department from the menu.
2. Fill the required fields: User Department is required!, Status.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Department Name, User Department.
Rules HIS checks before saving:
- User Department is required!
- Status is required

### Common errors and fixes

- "User Department is required!": fill in or select User Department is required! (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet. Its records are used in: Doctor Master, User Master.

## User Group Master (`/user-group`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Few field labels were found; check the field list against the screen.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/userGroupMaster/index.tsx` · revision `1b26546763f4`_

### Purpose

User Group Master: Create user groups and add users to them, for group-based rights and messaging.
Used by: System administrators.
Before you start: User Master must be set up.

### Step by step

1. Open User Group Master from the menu.
2. Choose the record to map (role, group, process or test).
3. Select or order the items to link, as the screen shows.
4. Click Save. Users may need to sign in again to see access or menu changes.

### Fields and rules

Fields on the screen: Group Name, User Group.
Rules HIS checks before saving:
- Group Name is required
- Status is required

### Common errors and fixes

- "Group Name is required": fill in or select Group Name (marked with a star).
- "Status is required": fill in or select Status (marked with a star).
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.

## User Master (`/user-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Few field labels were found; check the field list against the screen.

_Source: `HIS_Frontend/src/screens/userMaster/index.tsx` · revision `3e9786d9659f`_

### Purpose

User Master: View all users and activate or deactivate their accounts.
Used by: System administrators.
Before you start: Role Master; User Department must be set up.
Records here are used in: Approval Authority Master, Discount Approval Master, Lab Approval Authority Master, User Authorization, User Group Master, User Wise Discount Master.
Tip: Deactivate a user who leaves instead of deleting, so their history stays.

### Step by step

1. Open User Master from the menu.
2. Fill the required fields: the fields marked with a star.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: User Master.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the New staff user access process (step 1 of 4). Next: Role Master (Make sure the right role exists).
