-- The HIS controllers load these synthetic settings during construction.
-- Both providers point to loopback and the rehearsal sends no notifications.
IF DB_NAME() NOT LIKE N'HIS[_]AI[_]P0[_]%' THROW 50004, 'Synthetic rows require a disposable catalog.', 1;

INSERT dbo.MailServerConfiguration (
    Id, Host, Port, UserName, Password, EnableSSL, FromEmail, FromName,
    IsBodyHtml, Timeout, IsActive, CreatedDate
)
VALUES (1, N'127.0.0.1', 1, N'fixture', N'fixture', 0, N'synthetic@example.invalid',
        N'Synthetic fixture', 0, 1000, 1, '2026-01-01');

INSERT dbo.SMSAPIConfiguration (
    Id, BaseUrl, ApiKey, SenderId, NumberPlaceholder, MessagePlaceholder, Format,
    Timeout, IsActive, CreatedDate, IsUnicode
)
VALUES (1, N'http://127.0.0.1:1/', N'fixture', N'TEST', N'{number}', N'{message}',
        N'json', 1000, 1, '2026-01-01', 0);
