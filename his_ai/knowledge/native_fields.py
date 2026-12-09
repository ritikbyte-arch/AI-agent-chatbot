"""Field definitions checked against the native HIS forms and validation code."""

import re
from dataclasses import dataclass

from .catalog import Language, Section

REVISION = "his-field-guide-v1"
REGISTRATION = "HIS_Frontend/src/screens/patientRegistration/components/"
VALIDATION = "HIS_Frontend/src/validation/patientRegistrationSchema.ts"
APPOINTMENT = "HIS_Frontend/src/screens/opdAppointment/index.tsx"
STOCK = "HIS_Frontend/src/screens/stockReceiving/index.tsx"
OPD_BILLING = "HIS_Frontend/src/screens/opdBilling/components/OpdBillingSection.tsx"
IPD_BILLING = "HIS_Frontend/src/screens/ipdBilling/"
IPD_ADMISSION = "HIS_Frontend/src/screens/ipdAdmission/components/IpdAdmissionDetails.tsx"
SCREEN_TITLES = {"patient-registration": "Patient Registration", "opd-appointment": "OPD Appointment",
                 "stock-receiving": "Stock Receiving", "opd-billing": "OPD Billing", "ipd-billing": "IPD Billing",
                 "ipd-admission": "IPD Admission"}


@dataclass(frozen=True)
class FieldGuide:
    key: str
    label: str
    aliases: tuple[str, ...]
    source: str
    english: str
    hinglish: str

    def section(self, route: str, language: Language) -> Section:
        return Section(id=f"field-{self.key}", title=f"{SCREEN_TITLES[route]} · {self.label}", keywords=self.aliases,
                       text=self.hinglish if language == "hinglish" else self.english)


FIELDS = {
    "opd-billing": (
        FieldGuide("coverage", "Corporate and insurance", ("corporate", "insurance company"), f"{OPD_BILLING}#L205",
                   "Corporate is required. Select it before adding services. Insurance Company and Corporate are separate controls. Both become disabled after a service is selected, so confirm them first.",
                   "Corporate zaroori hai. Services add karne se pehle chunein. Insurance Company aur Corporate alag controls hain. Service select karne ke baad dono disable ho jate hain, isliye pehle verify karein."),
        FieldGuide("insurance", "Policy and referral details", ("policy number", "policy card number", "expiry date", "card holder name", "referral number", "referral date"),
                   f"{OPD_BILLING}#L257",
                   "Selecting an Insurance Company opens the policy, card, expiry, cardholder, and referral fields. Use the documents applicable to the bill and review the details before continuing.",
                   "Insurance Company chunne par policy, card, expiry, cardholder aur referral fields khulte hain. Bill ke applicable documents se details bharein aur aage badhne se pehle verify karein."),
        FieldGuide("services", "Service search", ("service search", "search service", "service category", "sub category", "sub sub category"),
                   f"{OPD_BILLING}#L333",
                   "Use the category, sub category and sub sub category controls to narrow services. The box labelled Type to search services looks up matching items. Check the service before selecting it for the bill.",
                   "Services ko narrow karne ke liye category, sub category aur sub sub category use karein. Type to search services mein item dhundhein. Bill ke liye select karne se pehle service verify karein."),
    ),
    "ipd-billing": (
        FieldGuide("search", "Search By, Status and Search Value", ("search by", "status", "search value", "admission date", "discharge date"),
                   f"{IPD_BILLING}index.tsx#L490",
                   "Search By chooses what to look up and Status filters the billing list. Search Value is a date picker for Admission Date or Discharge Date. Other search types use a text box.",
                   "Search By se lookup type chunein aur Status se billing list filter karein. Admission Date ya Discharge Date ke liye Search Value date picker hai. Baaki search types ke liye text box hai."),
        FieldGuide("services", "Service hierarchy and date filters", ("service category", "service sub category", "service sub sub category", "search service", "from date", "to date"),
                   f"{IPD_BILLING}components/IpdBillingComponent.tsx#L1330",
                   "The billing service area has Service Category, Service Sub Category and Service Sub Sub Category controls. It also provides From Date, To Date and Search Service. Use the filters for the selected billing context.",
                   "Billing service area mein Service Category, Service Sub Category aur Service Sub Sub Category hain. From Date, To Date aur Search Service bhi hain. Selected billing context ke liye filters use karein."),
    ),
    "ipd-admission": (
        FieldGuide("doctor", "Primary Doctor and specialization", ("primary doctor", "secondary doctor", "doctor specialization", "refer doctor"),
                   f"{IPD_ADMISSION}#L590",
                   "Primary Doctor is required. Doctor Specialization is a separate control. Secondary Doctor and Refer Doctor can be selected when applicable.",
                   "Primary Doctor zaroori hai. Doctor Specialization alag control hai. Applicable ho to Secondary Doctor aur Refer Doctor chunein."),
        FieldGuide("room", "Billing Type, Room Type and Room/Bed", ("billing type", "room type", "room bed", "bed selection"),
                   f"{IPD_ADMISSION}#L670",
                   "Select Billing Type and Room Type, then select Room/Bed. All three are required. HIS checks the selected bed before continuing the save workflow.",
                   "Billing Type aur Room Type chunein, phir Room/Bed chunein. Teeno zaroori hain. Save workflow mein HIS selected bed ko check karta hai."),
        FieldGuide("timing", "Admission Date and Admission Time", ("admission date", "admission time", "admission type"),
                   f"{IPD_ADMISSION}#L769",
                   "Admission Type, Admission Date and Admission Time are separate controls. Admission Date and Admission Time are required. Review the values on the admission form before saving.",
                   "Admission Type, Admission Date aur Admission Time alag controls hain. Admission Date aur Admission Time zaroori hain. Save se pehle admission form par values check karein."),
    ),
    "patient-registration": (
        FieldGuide("name", "Title and name", ("title", "first name", "middle name", "last name"),
                   f"{VALIDATION}#L39",
                   "Select Title and enter First Name. Both are required. Middle Name and Last Name are optional. Enter the name as provided and review it before saving.",
                   "Title chunein aur First Name bharein. Dono zaroori hain. Middle Name aur Last Name optional hain. Save se pehle naam check karein."),
        FieldGuide("dob", "DOB and age", ("dob", "date of birth", "age", "age years", "age months", "age days"),
                   f"{REGISTRATION}PatientData.tsx#L521",
                   "Date of Birth is required. Entering DOB calculates age in years, months, and days. If you edit the age values, HIS derives DOB from them. Confirm the resulting date before saving. The form validates years up to 130, months up to 11, and days up to 31.",
                   "DOB zaroori hai. DOB bharne par HIS age ke years, months aur days calculate karta hai. Age values badalne par HIS DOB nikalta hai. Save se pehle date check karein. Years 130 tak, months 11 tak aur days 31 tak valid hain."),
        FieldGuide("demographics", "Gender and relationship", ("gender", "marital status", "relation", "relative name"),
                   f"{REGISTRATION}PatientData.tsx#L1393",
                   "Gender is required. Review the selection when you change Title. Marital Status, Relation and Relative Name are optional. Use Relation and Relative Name for the relative’s relationship and name when applicable.",
                   "Gender zaroori hai. Title badalne ke baad selection check karein. Marital Status, Relation aur Relative Name optional hain. Zaroorat par relative ka rishta aur naam bharein."),
        FieldGuide("id-proof", "ID Proof Type and Number", ("id proof type", "id proof number", "id proof"),
                   f"{VALIDATION}#L68",
                   "ID Proof Type is optional. Selecting a type makes ID Proof Number visible and required. Use the matching document to enter the number in the HIS form.",
                   "ID Proof Type optional hai. Type select karne par ID Proof Number dikhta hai aur zaroori ho jata hai. Usi document ka number HIS form mein bharein."),
        FieldGuide("contact", "Contact and email", ("contact no self", "self contact number", "contact number", "email", "email address"),
                   f"{VALIDATION}#L76",
                   "Contact No. (Self) is required and takes exactly 10 digits. If HIS offers existing matches, verify the match before selecting it. Email is optional and must be a valid email address if entered.",
                   "Contact No. (Self) zaroori hai aur exactly 10 digits chahiye. HIS match dikhaye to select karne se pehle verify karein. Email optional hai aur bharein to format valid hona chahiye."),
        FieldGuide("pincode", "Pincode and location", ("pincode", "pin code", "country", "state", "district", "city"),
                   f"{REGISTRATION}Address.tsx#L586",
                   "Pincode is optional. When used, enter six digits and press Enter to look up location options. Confirm Country, State, District and City before saving. All four location selections are required, even when the lookup does not fill them.",
                   "Pincode optional hai. Use karte waqt chhe digits daal kar Enter dabayein. Save se pehle Country, State, District aur City confirm karein. Lookup se na bhare jaane par bhi ye chaar selections zaroori hain."),
        FieldGuide("address", "Address", ("address",), f"{REGISTRATION}Address.tsx#L578",
                   "Address is an optional text field for the street or premises details. Confirm the separate Country, State, District and City selections even when Address is blank.",
                   "Address street ya premises ki details ke liye optional text field hai. Address khaali ho tab bhi Country, State, District aur City confirm karein."),
        FieldGuide("corporate", "Corporate", ("corporate",), f"{REGISTRATION}PatientData.tsx#L1521",
                   "Corporate is a required selection on Patient Registration. Search the dropdown and choose the applicable entry. Insurance Company is a separate field.",
                   "Patient Registration mein Corporate select karna zaroori hai. Dropdown mein applicable entry search karke chunein. Insurance Company alag field hai."),
        FieldGuide("insurance", "Insurance and policy fields", ("insurance company", "policy no", "policy number",
                   "card no", "policy card no", "expiry date", "card holder name", "referral no", "referal no", "referral date", "referal date"),
                   f"{REGISTRATION}PatientData.tsx#L1507",
                   "Insurance Company is optional. Selecting it reveals Card No./Policy No., Policy No., Policy Card No., Expiry Date, Card Holder Name, and referral number and date. Fill these from the applicable documents. The registration schema does not require these fields.",
                   "Insurance Company optional hai. Use chunne par card aur policy numbers, Expiry Date, Card Holder Name, aur referral number aur date dikhte hain. Applicable document se details bharein. Registration schema mein ye fields mandatory nahi hain."),
        FieldGuide("emergency", "Emergency contact", ("emergency contact", "emergency contact no", "emergency contact number"),
                   f"{REGISTRATION}OtherDetails.tsx#L45",
                   "Open Other Details to find Emergency Contact No. This field is optional. If entered, it must contain exactly 10 digits. Contact No. (Self) is a separate required field.",
                   "Emergency Contact No. Other Details mein hai. Yeh optional hai, lekin bharein to exactly 10 digits hone chahiye. Contact No. (Self) alag required field hai."),
        FieldGuide("relative-details", "Relative details", ("relation phone", "relation age", "relation gender"),
                   f"{REGISTRATION}OtherDetails.tsx#L83",
                   "Relation Phone, Relation Age and Relation Gender are optional fields in Other Details. Use them for the relative’s information when applicable.",
                   "Relation Phone, Relation Age aur Relation Gender Other Details ke optional fields hain. Applicable ho to relative ki information bharein."),
        FieldGuide("emergency-person", "Emergency contact person", ("emg firstname", "emg lastname", "emg relation",
                   "emg mobileno", "emg residentno", "emg address"), f"{REGISTRATION}OtherDetails.tsx#L114",
                   "The optional EMG fields in Other Details hold the emergency contact person’s name, relationship, mobile number, residence number and address. They are separate from the patient’s Contact No. (Self).",
                   "Other Details ke optional EMG fields emergency contact ka naam, rishta, mobile number, residence number aur address rakhte hain. Ye patient ke Contact No. (Self) se alag hain."),
        FieldGuide("international", "International details", ("is international", "passport number", "international number"),
                   f"{REGISTRATION}OtherDetails.tsx#L173",
                   "Other Details includes the Is International flag, Passport Number and International Number. These fields are optional in the registration form schema. Fill them only when they apply to the registration.",
                   "Other Details mein Is International, Passport Number aur International Number hain. Registration form schema mein ye optional hain. Registration par lagu ho tabhi bharein."),
        FieldGuide("additional-details", "Additional Other Details", ("other details", "landline number", "birth place", "birthplace",
                   "religion", "locality", "patient type", "patienttype", "identity mark", "membership number", "reference type", "remarks"),
                   f"{REGISTRATION}OtherDetails.tsx#L56",
                   "Other Details contains optional entries for additional contact, birthplace, religion, locality, membership, PatientType, identity marks, Reference Type and Remarks. Use the corresponding field for information applicable to the registration.",
                   "Other Details mein extra contact, Birth Place, Religion, Locality, Membership Number, PatientType, identity marks, Reference Type aur Remarks optional hain. Registration ke liye applicable field bharein."),
    ),
    "opd-appointment": (
        FieldGuide("branch", "Branches", ("branches", "appointment branch"), f"{APPOINTMENT}#L1542",
                   "Check Branches for the location where the appointment will take place. Confirm the branch before choosing the Doctor and Slots.",
                   "Branches mein appointment ki location check karein. Doctor aur Slots chunne se pehle branch confirm karein."),
        FieldGuide("doctor", "Doctor and Slots", ("doctor", "slot", "slots", "appointment time"), f"{APPOINTMENT}#L1551",
                   "Select the Doctor, then open Get Available Appointment slots. Choose the date and time there. Slots is a read-only field that displays the chosen slot.",
                   "Doctor chunein, phir Get Available Appointment slots kholein. Dialog mein date aur time chunein. Slots read-only field mein selected slot dikhta hai."),
        FieldGuide("source-type", "Source Type", ("source type", "booking source"), f"{APPOINTMENT}#L1581",
                   "Source Type records how the booking came in. Select the applicable option from the HIS dropdown. HIS requires a value before saving the appointment.",
                   "Source Type batata hai booking kaise aayi. HIS dropdown mein applicable option chunein. Appointment save karne se pehle selection zaroori hai."),
        FieldGuide("visit-type", "Visit Type and Amount", ("visit type", "amount", "displayed rate"), f"{APPOINTMENT}#L1629",
                   "Select the applicable Visit Type before saving. HIS displays the rate in Amount. Amount is read-only on this screen. Review the displayed value before using a save or payment action.",
                   "Save se pehle applicable Visit Type chunein. HIS rate ko Amount mein dikhata hai. Amount read-only hai. Save ya payment se pehle displayed value check karein."),
        FieldGuide("coverage", "Insurance Company and Corporate", ("insurance company", "corporate"), f"{APPOINTMENT}#L1601",
                   "Insurance Company and Corporate are separate selections on OPD Appointment. Use the entries applicable to the appointment and check the resulting information before continuing.",
                   "OPD Appointment mein Insurance Company aur Corporate alag selections hain. Appointment ke liye applicable entries chunein aur aage badhne se pehle details check karein."),
    ),
    "stock-receiving": (
        FieldGuide("store-vendor", "Store Type, Store and Vendor", ("store type", "store", "vendor"), f"{STOCK}#L1288",
                   "Choose the required Store Type, Store and Vendor for the receipt. Use a permitted store and the vendor on the supporting document. Verify the store type before adding lines because changing it can clear them.",
                   "Receipt ke liye Store Type, Store aur Vendor chunein. Apni access ka store aur document ka vendor use karein. Lines add karne se pehle Store Type check karein, kyunki badalne se lines clear ho sakti hain."),
        FieldGuide("receiving-against", "Receiving Against and invoice", ("receiving against", "invoice no", "invoice number", "invoice date"),
                   f"{STOCK}#L1324",
                   "Receiving Against identifies the supporting document. When you choose Invoice, Invoice No and Invoice Date are required. Enter the vendor document’s number and date before reviewing the received items.",
                   "Receiving Against mein supporting document choose karein. Invoice select karne par Invoice No aur Invoice Date zaroori hain. Received items check karne se pehle vendor document ka number aur date bharein."),
        FieldGuide("batch-expiry", "Batch No and Exp. Date", ("batch no", "batch number", "exp date", "expiry date"),
                   f"{STOCK}#L1560",
                   "Enter Batch No for medical items and Exp. Date for items marked as expirable. Check both against the delivered stock before choosing Add Line or Update Line.",
                   "Medical items ke liye Batch No aur expirable items ke liye Exp. Date bharein. Add Line ya Update Line se pehle dono delivered stock se mila kar check karein."),
        FieldGuide("item-entry", "Item, quantity and price", ("item name", "barcode", "qty", "quantity", "packing", "mrp", "rate"),
                   f"{STOCK}#L1507",
                   "Find the Item Name by search or barcode. Check QTY, Packing, MRP and Rate against the supporting document. Review the line before adding it to Received Items.",
                   "Item Name search ya barcode se dhundhein. QTY, Packing, MRP aur Rate supporting document se mila kar check karein. Received Items mein add karne se pehle line review karein."),
    ),
}

FIELD_REQUEST = re.compile(
    r"\b(?:fields?|format|what (?:is|does)|meaning|kya (?:hai|matlab)|kaise bhar|kab zaroori)\b", re.IGNORECASE,
)
SPECIFIC_FIELD = re.compile(r"\bfield\b", re.IGNORECASE)


def matching_fields(route: str, query: str) -> list[FieldGuide]:
    words = " ".join(re.findall(r"[a-z0-9]+", query.casefold()))
    matches = [(start.start(), start.end(), field) for field in FIELDS.get(route, ()) for alias in field.aliases
               for start in re.finditer(rf"\b{re.escape(alias)}\b", words)]
    return list(dict.fromkeys(field for start, end, field in matches if not any(
        other_start <= start and end <= other_end and other_end - other_start > end - start
        for other_start, other_end, _ in matches
    )))


def field_by_id(route: str, section: str) -> FieldGuide | None:
    return next((field for field in FIELDS.get(route, ()) if section == f"field-{field.key}"), None)
