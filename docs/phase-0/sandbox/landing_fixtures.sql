IF DB_NAME() NOT LIKE N'HIS[_]AI[_]P0[_]%' THROW 50004, 'Synthetic rows require a disposable catalog.', 1;

UPDATE dbo.BranchMaster SET BranchName = N'Synthetic Central Branch', BranchCode = N'SYN-A' WHERE BranchId = 1101;
UPDATE dbo.BranchMaster SET BranchName = N'Synthetic North Branch', BranchCode = N'SYN-B' WHERE BranchId = 1102;
UPDATE dbo.BranchMaster SET BranchName = N'Synthetic East Branch', BranchCode = N'SYN-C' WHERE BranchId = 2201;

INSERT dbo.CompanySettings (Id, AppName, TabTitle, HospitalName)
VALUES (1, N'Synthetic HIS', N'Synthetic HIS Workspace', N'Synthetic Hospital');
