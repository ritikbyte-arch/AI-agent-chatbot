# Staff Chat — SOP drafts

Owner label: `staff-chat` · 2 screens · status: **draft, needs review**

## Chat Authorization (`/chat-authorization`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.

_Source: `HIS_Frontend/src/screens/chatAuthorization/index.tsx` · revision `d0dfd9c45053`_

### Purpose

Chat Authorization: Set staff chat contact policies and each user's chat rights.
Used by: System administrators.
Records here are used in: Staff Chat Page.

### Step by step

1. Open Chat Authorization from the menu.
2. Choose the branch, department or doctor the setting is for.
3. Set the options (the fields marked with a star where marked required).
4. Click Save policy. The change affects other screens, so tell the users who depend on it.

### Fields and rules

Fields on the screen: Contact policies, Branch-wide chat, User rights, Role.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

Part of the New staff user access process (step 4 of 4). Before: User Authorization.

## Staff Chat Page (`/staff-chat`)

- [ ] Purpose, users and prerequisites are correct
- [ ] Steps match how staff really use the screen
- [ ] Rules and error fixes are correct
- [ ] Process position (before / next) is correct

> Check: No form rules were found in code; confirm the required fields.
> Check: Not in any process pipeline; tell us which process it belongs to, if any.

_Source: `HIS_Frontend/src/screens/staffChat/index.tsx` · revision `5c7fca8e8ba2`_

### Purpose

Staff Chat Page: Message colleagues inside HIS and view conversation history.
Used by: All staff.
Before you start: Chat Authorization must be set up.

### Step by step

1. Open Staff Chat Page from the menu.
2. Search first (patient by UHID or mobile, or the existing document) so you work on the right record and avoid duplicates.
3. Fill the required fields: the fields marked with a star.
4. Check the values and totals, then click Save.
5. Print or note the number HIS gives, and continue with the next step of the process.
6. Other buttons: Ask guide.

### Fields and rules

Fields on the screen: View conversation history, Conversation, Guide sources.

### Common errors and fixes

- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant it in User Authorization.
- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT with the time and screen name.

### Where it fits

This screen is not part of a mapped end-to-end process yet.
