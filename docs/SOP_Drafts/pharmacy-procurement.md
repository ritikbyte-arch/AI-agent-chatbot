# Pharmacy & Procurement — SOP drafts

Owner label: `pharmacy-procurement` · 6 screens · status: **draft, needs review**

## Medical Store Master (`/medical-store-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/medicalStoreMaster/index.tsx` · revision `cf3b2a7635a2`_

### Purpose

Medical Store Master: Maintain pharmacy reference lists: drug categories, manufacturers, salts, GST slabs, dosage forms and more.
Used by: Pharmacy managers.
Records here are used in: Store Item Master.

### Step by step

1. Open Medical Store Master from the menu.
2. Fill the required fields: Dosage form name, Status, Drug name, Is narcotic drug, Slab name, Rate, Manufacturer name, Purchase unit name, Rack code, Location.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Drug Category, Manufacturer, Salt / Generic, GST Slab, Dosage Form, Purchase Unit, Rack, Dosage Form Name, Description, Drug Name, Is Narcotic Drug, Color Code, Slab Name, Rate %, Manufacturer Name.
Rules HIS checks before saving:
- Dosage form name is required
- Dosage form name cannot exceed 100 characters
- Description cannot exceed 256 characters
- Status is required
- Drug name is required
- Drug name cannot exceed 200 characters
- Is narcotic drug is required
- Color must be a hex code like #1A73E8
- Slab name is required
- Slab name cannot exceed 50 characters
- Rate is required
- Rate must be between 0 and 100
- Rate can have at most 2 decimal places
- Manufacturer name is required
- Manufacturer name cannot exceed 256 characters
- Short code cannot exceed 20 characters

### Common errors and fixes

- "Dosage form name is required": fill in or select Dosage form name (marked with a star).
- "Dosage form name cannot exceed 100 characters": shorten it to 100 characters or fewer.
- "Description cannot exceed 256 characters": shorten it to 256 characters or fewer.
- "Status is required": fill in or select Status (marked with a star).
- "Drug name is required": fill in or select Drug name (marked with a star).
- "Drug name cannot exceed 200 characters": shorten it to 200 characters or fewer.
- "Is narcotic drug is required": fill in or select Is narcotic drug (marked with a star).
- "Color must be a hex code like #1A73E8": correct the value as the message says.
- "Slab name is required": fill in or select Slab name (marked with a star).
- "Slab name cannot exceed 50 characters": shorten it to 50 characters or fewer.
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet. Its records are used in: Store Item Master.

## Purchase Order Approval (`/purchase-order-approval`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/purchaseOrderApproval/index.tsx` · revision `c17981af9036`_

### Purpose

Purchase Order Approval: Approve or cancel purchase orders before they go to the vendor.
Used by: Purchase approvers.
Before you start: Purchase Order must be set up.

### Step by step

1. Open Purchase Order Approval from the menu.
2. Set the filters (branch, dates, status) and click Search to list pending requests.
3. Open a request and check the amount, reason and patient or document details.
4. Click Approve and add an approval remark, or Cancel and give the reason.
5. Approved requests move to the next step of the process; you can approve only within your limit.
6. Other buttons: Approve.

### Fields and rules

Fields on the screen: Branch, From Date, To Date, Vendor, Store Type, Approving As, Approval Flow, Approval Remark, Cancel Reason, Purchase Order Approval.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the Purchase request to stock process (step 6 of 8). Before: Purchase Order. Next: Stock Receiving (Receive the goods against the PO or invoice (GRN); save a draft, then post).

## Purchase Request Approval (`/purchase-request-approval`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/purchaseRequestApproval/index.tsx` · revision `7d00cdd9fd5f`_

### Purpose

Purchase Request Approval: Approve or cancel purchase requests raised by stores.
Used by: Purchase approvers.
Before you start: Purchase Request must be set up.

### Step by step

1. Open Purchase Request Approval from the menu.
2. Set the filters (branch, dates, status) and click Search to list pending requests.
3. Open a request and check the amount, reason and patient or document details.
4. Click Approve and add an approval remark, or Cancel and give the reason.
5. Approved requests move to the next step of the process; you can approve only within your limit.
6. Other buttons: Approve.

### Fields and rules

Fields on the screen: Branch, From Date, To Date, From Department, Store Type, Approving As, Approval Flow, Slab Up To, Current stock in every department, Approval Remark, Cancel Reason, Approve Purchase Request.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the Purchase request to stock process (step 4 of 8). Before: Purchase Request. Next: Purchase Order (Create the purchase order for the vendor from approved requests).

## Stock Receiving (`/stock-receiving`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/stockReceiving/components/BillSummary.tsx` · revision `0b70aff93b46`_

### Purpose

Stock Receiving: Receive goods from a vendor (GRN) with batch, expiry and rates; save as draft, then post to add stock.
Used by: Store keepers.
Before you start: Vendor Master; Store Item Master must be set up.
Tip: Posting is final: check quantities, batch and expiry first.

### Step by step

1. Open Stock Receiving from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: the fields marked with a star.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.

### Fields and rules

Fields on the screen: Bill Summary, Gross Amount, Line Discount (Disc + Spcl), Taxable Value, IGST, CGST, SGST, GST Amount, Net Amount, From, To, Vendor, GRN / Invoice No. / Vendor, Double-click to open, Last Purchase History, Close history, Previous Unsaved Data, New GRN.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the Purchase request to stock process (step 7 of 8). Before: Purchase Order Approval. Next: Pharmacy Sale (Sell or issue items from the received stock).

## Store Item Master (`/store-item-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

_Source: `HIS_Frontend/src/screens/StoreItemMaster/index.tsx` · revision `29baada6371c`_

### Purpose

Store Item Master: Create store items with category, unit, tax and reorder settings.
Used by: Pharmacy and store managers.
Before you start: Medical Store Master must be set up.
Records here are used in: Stock Receiving.

### Step by step

1. Open Store Item Master from the menu.
2. Fill the required fields: Item name, Packing / conversion factor, GST slab is required for Medical items.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: — Select —, Medical, General, Blood Bank Inventory, A - Critical, B - Important, C - Routine, Track Batch No., Barcode Applicable, Stockable Item, Capital Item, High Risk Item, Kit Type Item, Item Details, Optional, unique, Concept ID, Packing, Tax and Control.
Rules HIS checks before saving:
- Item name is required
- Item name cannot exceed 256 characters
- Item code cannot exceed 20 characters
- Strength cannot exceed 100 characters
- SNOMED-CT code cannot exceed 20 characters
- SNOMED-CT code must contain digits only
- Barcode cannot exceed 50 characters
- Packing / conversion factor must be a number
- Packing / conversion factor is required
- Packing / conversion factor must be a whole number
- Packing / conversion factor must be at least 1
- Packing / conversion factor cannot exceed 99999
- Commodity code cannot exceed 20 characters
- GST slab is required for Medical items
- Expiry alert must be a whole number of days
- Expiry alert cannot exceed 3650 days

### Common errors and fixes

- "Item name is required": fill in or select Item name (marked with a star).
- "Item name cannot exceed 256 characters": shorten it to 256 characters or fewer.
- "Item code cannot exceed 20 characters": shorten it to 20 characters or fewer.
- "Strength cannot exceed 100 characters": shorten it to 100 characters or fewer.
- "SNOMED-CT code cannot exceed 20 characters": shorten it to 20 characters or fewer.
- "SNOMED-CT code must contain digits only": correct the value as the message says.
- "Barcode cannot exceed 50 characters": shorten it to 50 characters or fewer.
- "Packing / conversion factor must be a number": enter numbers only.
- "Packing / conversion factor is required": fill in or select Packing / conversion factor (marked with a star).
- "Packing / conversion factor must be a whole number": enter numbers only.
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the Purchase request to stock process (step 2 of 8). Before: Vendor Master. Next: Purchase Request (Raise a request for the items the store needs).

## Vendor Master (`/vendor-master`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

_Source: `HIS_Frontend/src/screens/vendorMaster/index.tsx` · revision `b9edaf7ebfff`_

### Purpose

Vendor Master: Add and maintain suppliers with GSTIN, drug licence and contact details.
Used by: Purchase and store managers.
Records here are used in: Stock Receiving.
Tip: Verify the contact number and email with OTP where the screen offers it.

### Step by step

1. Open Vendor Master from the menu.
2. Fill the required fields: Vendor name, Contact number, Drug Licence No., GSTIN, Country, State, District, City, Type, At least one branch.
3. Set Status to Active so other screens can use the record (Inactive hides it without deleting).
4. Click Create (Update when editing). HIS checks the rules and your rights; read the message it shows.
5. To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click Update. Cancel clears the form without saving.

### Fields and rules

Fields on the screen: Verified, Upload Medical Vendors (Excel), Remove this row from the upload, Verified by OTP, Optional: verify by OTP, Upload many vendors from one Excel file, Vendor Details, Branches, Vendor Name, Contact Number, Email, Drug Licence No., GSTIN Number, Credit Days.
Rules HIS checks before saving:
- Vendor name is required
- Contact number is required
- Contact number must be 10 digits
- Invalid email
- Drug Licence No. is required
- Drug Licence No. cannot exceed 100 characters
- GSTIN is required
- Credit days must be a whole number
- Credit days cannot exceed 365
- Pincode must be 6 digits
- Country is required
- State is required
- District is required
- City is required
- Type is required
- Please select at least one branch

### Common errors and fixes

- "Vendor name is required": fill in or select Vendor name (marked with a star).
- "Contact number is required": fill in or select Contact number (marked with a star).
- "Contact number must be 10 digits": enter exactly 10 digits, numbers only, no spaces or country code.
- "Invalid email": use the format name@domain.com.
- "Drug Licence No. is required": fill in or select Drug Licence No. (marked with a star).
- "Drug Licence No. cannot exceed 100 characters": shorten it to 100 characters or fewer.
- "GSTIN is required": fill in or select GSTIN (marked with a star).
- "Credit days must be a whole number": enter numbers only.
- "Credit days cannot exceed 365": enter a smaller value, as the message says.
- "Pincode must be 6 digits": enter exactly 6 digits, numbers only, no spaces or country code.
- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the Purchase request to stock process (step 1 of 8). Next: Store Item Master (Add each item with its unit, tax and reorder details).
