IF DB_NAME() NOT LIKE N'HIS[_]AI[_]P0[_]%' THROW 50004, 'Synthetic rows require a disposable catalog.', 1;

-- Native navigation runs with one hospital's rights catalog. The legacy
-- S_GetUSerAccessRights pivot requires globally unique right names.
DELETE FROM dbo.ChatStaffRightMapping WHERE HospId = 9102 AND UserRightId = 6201;
DELETE FROM dbo.UserRightsMaster WHERE HospId = 9102 AND Id = 6201 AND Name = N'CanUseStaffChat';

INSERT dbo.UserRightMapping (HospId, BranchId, TypeId, UserId, RoleId, UserRightId, IsActive)
VALUES (9101, 1101, 1, 7101, 5101, 6101, 1);

INSERT dbo.BranchRightsMaster (Id, Name, IsActive)
VALUES (6401, N'IsPerformingDoctorEnabled', 1);

INSERT dbo.NavigationTabMaster (TabId, HospId, TabName, IsActive, SequenceNo)
VALUES (6402, 9101, N'Synthetic Staff Tools', 1, 1);

INSERT dbo.NavigationSubMenuMaster (SubMenuId, TabId, HospId, SubMenuName, URL, IsActive, SequenceNo)
VALUES (6403, 6402, 9101, N'Staff Chat', N'staff-chat', 1, 1),
       (6404, 6402, 9101, N'Patient Registration', N'patient-registration', 1, 2),
       (6405, 6402, 9101, N'Medical Stock Receiving', N'stock-receiving', 1, 3),
       (6406, 6402, 9101, N'OPD Appointment', N'opd-appointment', 1, 4),
       (6407, 6402, 9101, N'Purchase Order', N'purchase-order', 1, 5),
       (6408, 6402, 9101, N'OPD Billing', N'opd-billing', 1, 6),
       (6409, 6402, 9101, N'IPD Billing', N'ipd-billing', 1, 7),
       (6410, 6402, 9101, N'IPD Admission', N'ipd-admission', 1, 8),
       (6411, 6402, 9101, N'Purchase Request', N'purchase-request', 1, 9),
       (6412, 6402, 9101, N'Sample Management', N'sample-management', 1, 10),
       (6413, 6402, 9101, N'Department Receiving', N'department-receive', 1, 11),
       (6414, 6402, 9101, N'Lab TAT Monitor', N'lab-tat-monitor', 1, 12),
       (6415, 6402, 9101, N'Laboratory Help Desk', N'laboratory-help-desk', 1, 13),
       (6416, 6402, 9101, N'OPD Appointment Confirmation', N'opd-appointment-confirmation', 1, 14),
       (6417, 6402, 9101, N'OT Booking Details', N'ot-booking-details', 1, 15),
       (6418, 6402, 9101, N'Medicine Sale / Issue', N'medicine-sales', 1, 16),
       (6419, 6402, 9101, N'Corporate Master', N'corporate-master', 1, 17),
       (6420, 6402, 9101, N'Discharge Process Master', N'discharge-process-master', 1, 18);

INSERT dbo.UserMenuMaster (TypeId, UserId, RoleId, BranchId, SubMenuId, HospId, IsActive)
VALUES (1, 7101, 5101, 1101, 6403, 9101, 1),
       (1, 7101, 5101, 1101, 6404, 9101, 1),
       (1, 7101, 5101, 1101, 6405, 9101, 1),
       (1, 7101, 5101, 1101, 6406, 9101, 1),
       (1, 7101, 5101, 1101, 6407, 9101, 1),
       (1, 7101, 5101, 1101, 6408, 9101, 1),
       (1, 7101, 5101, 1101, 6409, 9101, 1),
       (1, 7101, 5101, 1101, 6410, 9101, 1),
       (1, 7101, 5101, 1101, 6411, 9101, 1),
       (1, 7101, 5101, 1101, 6412, 9101, 1),
       (1, 7101, 5101, 1101, 6413, 9101, 1),
       (1, 7101, 5101, 1101, 6414, 9101, 1),
       (1, 7101, 5101, 1101, 6415, 9101, 1),
       (1, 7101, 5101, 1101, 6416, 9101, 1),
       (1, 7101, 5101, 1101, 6417, 9101, 1),
       (1, 7101, 5101, 1101, 6418, 9101, 1),
       (1, 7101, 5101, 1101, 6419, 9101, 1),
       (1, 7101, 5101, 1101, 6420, 9101, 1);
