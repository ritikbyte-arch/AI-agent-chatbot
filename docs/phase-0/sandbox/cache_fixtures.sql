IF DB_NAME() NOT LIKE N'HIS[_]AI[_]P0[_]%' THROW 50004, 'Synthetic rows require a disposable catalog.', 1;

INSERT dbo.UserRefreshTokens (TokenId, UserId, SessionId, RefreshToken, ExpiryDate, IsRevoked, CreatedDate)
VALUES (1, 7101, 8101, N'SYNTHETIC-LOGOUT-TOKEN', DATEADD(day, 1, GETDATE()), 0, GETDATE()),
       (2, 7105, 8106, N'SYNTHETIC-CONTROL-TOKEN', DATEADD(day, 1, GETDATE()), 0, GETDATE());
