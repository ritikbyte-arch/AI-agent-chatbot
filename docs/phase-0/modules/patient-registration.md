# Patient Registration

**Feature ID** `patient.registration` · **Route key** `patient-registration` · **Status** Source-verified candidate · **Owner and release** Pending

The registration screen supports searching for a patient, loading the selected record, submitting registration details, and patient document handling. It consumes branch, address, corporate/insurance and document lookups. The route is generated through authorized menu data. [Registered screen](../../../HIS_Frontend/src/screens/routes/index.tsx#L155) · [Registration UI](../../../HIS_Frontend/src/screens/patientRegistration/components/PatientData.tsx)

| HIS operation under `/api/Patient` | Contract evidence | Repository and persistence |
| --- | --- | --- |
| `GET searchPatientMaster` | Optional identity/demographic and branch filters → `IEnumerable<Dictionary<string, object>>` | `SearchPatientMaster` → `S_SearchPatientMaster`. Returned field set needs runtime verification. |
| `GET getPatientMaster` | Optional patient ID, UHID, contact number and branch → `IEnumerable<PatientMasterModel>` | `GetPatientMaster` → `S_GetPatientMaster`. |
| `POST createUpdatePatientMaster` | Multipart `CreateUpdatePatientMasterRequest` → `CreateUpdatePatientMasterResponse` | `CreateUpdatePatientMaster` → `IU_PatientMaster`. Server context supplies caller provenance for the write. |
| `GET getPatientDocumentMapping`, `POST uploadPatientDocument` | Patient ID lookup and multipart `UploadPatientDocumentRequest` | `S_PatientDocumentMapping`, `IU_PatientDocumentMapping` and HIS file storage. The UI can also call shared Home file endpoints. |

[Patient controller](../../../HisWebApi/Controllers/Patientcontroller.cs) · [DTOs](../../../HisWebApi/DTO/PatientDTO.cs) · [Repository](../../../HisWebApi/Repositories/Implementations/PatientRepository.cs) · [Registration form schema](../../../HIS_Frontend/src/validation/patientRegistrationSchema.ts)

**Business rules.** Form creation/update checks model validation, a supplied DOB and positive branch. The repository parses the DOB, reacts to the procedure's duplicate result, and invalidates its search cache on changes. Document upload validates its patient and document identifiers. The JSON operations use the HIS result envelope and operation-specific validation errors. The baseline SQL definitions for these core registration operations were not found among checked-in procedure definitions. [Controller validation](../../../HisWebApi/Controllers/Patientcontroller.cs#L30) · [Repository save](../../../HisWebApi/Repositories/Implementations/PatientRepository.cs#L45)

**Permission mapping.** The source declares `[Authorize]` on the actions above. Search, detail and document mapping pass caller-supplied filters or a record ID to the repository without an explicit hospital or actor argument in the traced controller-to-procedure path. Source does not establish effective cross-hospital, branch or record scope. The Admin/User menu mapping controls availability of the screen. Patient values appear in some legacy registration logs, so neither those logs nor real registration results may enter AI evaluation, retrieval or telemetry. [Read actions](../../../HisWebApi/Controllers/Patientcontroller.cs#L147) · [Repository read and logging](../../../HisWebApi/Repositories/Implementations/PatientRepository.cs#L408)

**Local catalog finding.** `GWT_HIS_API` contains the five selected registration and document procedures. The deployed Get and Search signatures have `@BranchId` and no explicit hospital or actor parameter. That verifies the call surface while record-level enforcement remains unresolved. [Catalog report](../sandbox/catalog-report.json)

**Proposed pilot.** Use an owner-approved walkthrough with entirely synthetic registration records. Keep all patient and document endpoints excluded from AI tools. Reconsider live reads only after authoritative record-level access and a privacy-approved minimum projection are proven with negative tests. Registration and document writes need a separate business and security release decision.

**Evidence required.** Obtain registration SOP and role mapping, deployed procedure definitions and grants, retention and DMS policy, approved UI anchors and release version. Build synthetic unique, duplicate and ambiguous matches, with cross-hospital/branch denial, unauthorized file denial and validation evidence. Measure that training cannot create a real registration or upload a real document.
