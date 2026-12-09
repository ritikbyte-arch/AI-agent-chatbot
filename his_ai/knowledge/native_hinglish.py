"""Hinglish text for the source-checked native HIS guide sections."""

PASSAGES: dict[tuple[str, str], tuple[str, tuple[str, ...]]] = {
    ("opd-billing", "overview"): (
        "Patient OPD Billing mein lookup ya Search Old Patient se patient verify karein. Corporate, Insurance Company aur services ke liye OPD Billing tab review karein. Workflow ke documents ke liye OPD Document tab dekhein.",
        ("opd billing kaise karein", "outpatient bill ka workflow"),
    ),
    ("ipd-billing", "overview"): (
        "IPD Billing mein Search By, Status aur Search Value se list filter karein. Billing area review karne se pehle sahi admission confirm karein. Search filters bill change nahi karte hain.",
        ("ipd billing kaise karein", "inpatient bill ke liye admission dhundhein"),
    ),
    ("ipd-admission", "overview"): (
        "Patient Details check karein. Primary Doctor, Billing Type, room aur bed, Admission Date aur Time ke liye IPD Admission tab kholein. Required documents IPD Document tab par review karein. Save workflow mein HIS details validate karta hai aur bed check karta hai.",
        ("ipd admission kaise karein", "inpatient admission ka workflow"),
    ),
    ("dashboard", "overview"): (
        "Dashboard HIS ka pehla screen hai. Yeh visits, admission, discharge, collections aur lab ka kaam activity cards mein dikhata hai. Kisi module mein record dekhne ke liye apna HIS menu use karein.",
        ("dashboard activity cards kya dikhate hain", "dashboard par kya dikhta hai"),
    ),
    ("patient-registration", "form"): (
        "Registration form mein Title, First Name, DOB, Gender, 10-digit self contact number, Country, State, District, City aur Corporate zaroori hain. ID proof type chunne par uska number bhi zaroori hai. HIS mein Create ya Update chunne se pehle form check karein.",
        ("patient registration kaun se fields zaroori hain", "registration form kya bharna hai"),
    ),
    ("patient-registration", "lookup"): (
        "Purani registration ke liye UHID field ya Search Old Patient use karein. Nayi registration ke liye pehle demographics, contact, location aur Corporate fields bharein. Phir form check karein.",
        ("purani registration uhid se kaise dhundhein", "nayi patient registration kahan se shuru karein"),
    ),
    ("patient-registration", "uhid"): (
        "UHID se HIS mein purani patient registration milti hai. Patient Registration ke search field mein UHID daalein aur aage badhne se pehle sahi match check karein.",
        ("uhid kya hota hai", "patient registration ka uhid"),
    ),
    ("patient-registration", "duplicate"): (
        "Agar UHID pata hai to search field mein daal kar Enter dabayein. Search form ke liye Search Old Patient chunein. Nayi registration banane se pehle HIS mein match check karein.",
        ("duplicate registration kaise check karein", "patient registration duplicate kaise rokein"),
    ),
    ("patient-registration", "sample-practice"): (
        "HIS AI walkthrough mein Practice now aur Fill sample values chunein. Practice First Name Practice hai. Practice exercise ke liye UHID chahiye nahi. Exercise mein sample validate karne ke liye Check practice chunein.",
        ("fictional registration example practice", "sample values bharein"),
    ),
    ("staff-chat", "new-chat"): (
        "Staff Chat khol kar New chat chunein. Staff directory mein Search staff se colleague dhundhein aur available naam chunein. Message likhne se pehle recipient check karein.",
        ("staff chat nayi baat kaise shuru karein", "staff directory mein colleague kaise dhundhein"),
    ),
    ("staff-chat", "search"): (
        "Conversations tab par Search conversations use karke purani baat dhundhein. Milti hui conversation khol kar woh messages dekhein jo aapki HIS access mein hain.",
        ("staff chat purani baat kaise dhundhein", "purani conversation kahan milegi"),
    ),
    ("staff-chat", "overview"): (
        "Staff Chat mein aapki HIS access wali conversations dikhti hain. Purani baat ke liye Search conversations use karein. Staff directory kholne ke liye New chat chunein.",
        ("staff chat screen par kya dikhta hai", "conversation list aur staff directory"),
    ),
    ("stock-receiving", "header"): (
        "Apni access wala receiving store aur Vendor chunein. Receiving Against mein supporting document chunein. Draft save karne se pehle received item lines check karein.",
        ("stock receiving kaise shuru karein", "receiving store vendor kaise chunein"),
    ),
    ("stock-receiving", "invoice"): (
        "Vendor chunein aur Receiving Against mein Invoice select karein. Invoice No aur Invoice Date dono zaroori hain. Supporting document aur item lines check karein.",
        ("stock receiving invoice ke liye kya zaroori hai", "invoice number aur date kya bharna hai"),
    ),
    ("stock-receiving", "items"): (
        "Item Name, QTY, Packing, MRP aur Rate ko supporting document se milayein. Medical items ke liye Batch No zaroori hai. Expirable item ke liye Exp. Date zaroori hai. Check karne ke baad HIS mein Add Line ya Update Line chunein.",
        ("stock receiving item line quantity batch kaise bharein", "item packing aur expiry kaise check karein"),
    ),
    ("stock-receiving", "draft"): (
        "Save Draft receipt ko review ke liye rakhta hai. Post ek alag HIS action hai jo stock ko active karta hai. Post karne se pehle document aur item details check karein.",
        ("stock receiving draft kya hota hai", "save draft aur post mein kya farak hai"),
    ),
    ("opd-appointment", "slot"): (
        "OPD Appointment mein branch aur Doctor chunein. Get Available Appointment slots kholein, date chunein aur Appointment Slots dialog mein slot select karein. Aage badhne se pehle Slots field mein date aur samay check karein.",
        ("opd appointment slot kaise chunein", "doctor ka appointment samay kaise chunein"),
    ),
    ("opd-appointment", "review"): (
        "OPD appointment save karne se pehle patient details, branch, doctor, slot, Source Type aur Visit Type check karein. Dikhayi gayi amount aur aapke HIS session mein available save ya payment controls check karein.",
        ("opd appointment save karne se pehle kya check karein", "visit type aur source type kaise review karein"),
    ),
}
