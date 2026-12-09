IF DB_NAME() NOT LIKE N'HIS[_]AI[_]P0[_]%' THROW 50004, 'Synthetic rows require a disposable catalog.', 1;

DECLARE @today date = CONVERT(date, GETDATE());
DECLARE @yesterday date = DATEADD(day, -1, @today);

INSERT dbo.DoctorAppointments (BranchId, IsCancel, [DateTime])
VALUES (1101, 0, @today), (1101, 0, @today), (1101, 1, @today), (1101, 0, @yesterday),
       (1102, 0, @today), (2201, 0, @today);

INSERT dbo.PatientVisitDetails (BranchId, IsCancel, AdmissionDate, DischargeDate)
VALUES (1101, 0, @today, NULL), (1101, 0, @yesterday, @today), (1101, 1, @today, @today),
       (1102, 0, @today, NULL), (2201, 0, @yesterday, @today);

INSERT dbo.Receipts (BranchId, IsCancel, Amount, CreatedBy, CreatedOn, IsExpenseReceipt)
VALUES (1101, 0, 73, 7101, @today, 0);
