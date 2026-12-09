IF DB_NAME() NOT LIKE N'HIS[_]AI[_]P0[_]%' THROW 50004, 'Synthetic rows require a disposable catalog.', 1;

INSERT dbo.BranchMaster (BranchId, HospId, IsActive)
VALUES (1101, 9101, 1), (1102, 9101, 1), (2201, 9102, 1);

INSERT dbo.RoleMaster (RoleId, HospId, RoleName, IsActive)
VALUES (5101, 9101, N'Synthetic store A', 1), (5102, 9101, N'Synthetic store B', 1),
       (5104, 9101, N'Synthetic store C', 1), (5201, 9102, N'Synthetic store D', 1);

INSERT dbo.UserMaster (Id, HospId, Name, IsActive)
VALUES (7101, 9101, N'Synthetic operator A', 1), (7102, 9101, N'Synthetic operator B', 1),
       (7103, 9101, N'Synthetic operator without chat', 1), (7104, 9101, N'Synthetic operator C', 1),
       (7105, 9101, N'Synthetic chat peer', 1), (7201, 9102, N'Synthetic operator D', 1);

INSERT dbo.UserRoleMapping (UserId, HospId, BranchId, RoleId, TypeId, IsActive)
VALUES (7101, 9101, 1101, 5101, 1, 1), (7102, 9101, 1102, 5102, 1, 1),
       (7103, 9101, 1101, 5101, 1, 1), (7104, 9101, 1101, 5104, 1, 1),
       (7105, 9101, 1101, 5101, 1, 1), (7201, 9102, 2201, 5201, 1, 1);

INSERT dbo.UserLoginSessions (SessionId, UserId, BranchId, Status)
VALUES (8101, 7101, 1101, 'Active'), (8102, 7102, 1102, 'Active'),
       (8103, 7103, 1101, 'Active'), (8104, 7104, 1101, 'Active'),
       (8106, 7105, 1101, 'Active'), (8201, 7201, 2201, 'Active'), (8105, 7101, 1101, 'Logged Out');

INSERT dbo.UserRightsMaster (Id, HospId, Name, IsActive)
VALUES (6101, 9101, N'CanUseStaffChat', 1), (6201, 9102, N'CanUseStaffChat', 1);

INSERT dbo.ChatStaffRightMapping (HospId, BranchId, UserId, RoleId, UserRightId, IsActive)
VALUES (9101, 1101, 7101, 5101, 6101, 1), (9101, 1102, 7102, 5102, 6101, 1),
       (9101, 1101, 7104, 5104, 6101, 1), (9101, 1101, 7105, 5101, 6101, 1),
       (9102, 2201, 7201, 5201, 6201, 1);

INSERT dbo.ChatBranchAuthorizationMaster (HospId, BranchId, AllowAllEnabledStaff)
VALUES (9101, 1101, 1);

INSERT dbo.ChatConversationMaster (ChatConversationId, HospId, BranchId, UserLowId, UserHighId, LastActivityOnUtc, IsActive)
VALUES (65001, 9101, 1101, 7101, 7105, '20260101', 1);

INSERT dbo.ChatConversationMemberMapping (ChatConversationMemberId, ChatConversationId, UserId, LastReadSequence, IsActive)
VALUES (64001, 65001, 7101, 0, 1), (64002, 65001, 7105, 0, 1);

INSERT dbo.ChatMessageDetails
    (ChatMessageId, ChatConversationId, MessageSequence, SenderUserId, ClientMessageId, MessageText, SentOnUtc, IsActive)
VALUES
    (66001, 65001, 1, 7101, '10000000-0000-4000-8000-000000000001', N'Synthetic membership check only.', '20260101', 1);

INSERT dbo.ResponseMessageMaster (Id, TypeId, [Type], AlertCode, [Message], IsActive)
VALUES (1, 1, 'Info', 'DATA_NOT_FOUND', 'Synthetic record not found.', 1),
       (2, 2, 'Error', 'INVALID_PARAMETER', 'Synthetic scope denied.', 1),
       (3, 2, 'Error', 'SERVER_ERROR_FOUND', 'Synthetic test error.', 1);

INSERT dbo.StockReceiving
    (Id, HospId, BranchId, RoleId, ReceivingNo, VendorId, TypeId, ReceivingAgainstId, GrnDate,
     GrossAmount, DiscountPercentage, DiscountAmount, TaxableAmount, GstAmount, NetAmount, RoundOff, StatusId)
VALUES
    (96001, 9101, 1101, 5101, N'SYN-A', 0, 1, 1, '20260101', 10, 0, 0, 10, 0, 10, 0, 1),
    (96002, 9101, 1102, 5102, N'SYN-B', 0, 1, 1, '20260101', 10, 0, 0, 10, 0, 10, 0, 1),
    (96004, 9101, 1101, 5104, N'SYN-C', 0, 1, 1, '20260101', 10, 0, 0, 10, 0, 10, 0, 1),
    (97001, 9102, 2201, 5201, N'SYN-D', 0, 1, 1, '20260101', 10, 0, 0, 10, 0, 10, 0, 1);
