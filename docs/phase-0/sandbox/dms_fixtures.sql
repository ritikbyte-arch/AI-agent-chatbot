IF DB_NAME() NOT LIKE N'HIS[_]AI[_]P0[_]%' THROW 50004, 'Synthetic rows require a disposable catalog.', 1;

INSERT dbo.ChatImageAttachment
    (AttachmentId, ChatConversationId, UploaderUserId, UploadSessionId, ContentType, IsCommitted, FileName,
     DmsFileName, FileSizeBytes)
VALUES (67001, 65001, 7101, 8101, 'application/pdf', 1, 'synthetic-attachment.pdf', '10000000000040008000000000000002.pdf', 37),
       (67002, 65001, 7101, 8101, 'application/pdf', 1, 'missing-attachment.pdf', '10000000000040008000000000000003.pdf', 37);

UPDATE dbo.ChatMessageDetails SET AttachmentId = 67001 WHERE ChatMessageId = 66001;
INSERT dbo.ChatMessageDetails
    (ChatMessageId, ChatConversationId, MessageSequence, SenderUserId, ClientMessageId, SentOnUtc, IsActive, AttachmentId)
VALUES (66002, 65001, 2, 7101, '10000000-0000-4000-8000-000000000004', '20260101', 1, 67002);
