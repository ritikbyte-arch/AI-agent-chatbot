SET NOCOUNT ON;

IF DB_NAME() <> N'GWT_HIS_API'
    THROW 50000, 'Use the locally authorized HIS catalog target.', 1;

WITH ExpectedObjects AS (
    SELECT ObjectName
    FROM (VALUES
        (N'S_UserTabAndSubMenuMapping'), (N'S_GetUSerAccessRights'), (N'S_GetUserLoginSessionStatus'),
        (N'S_GetStockReceivingStores'), (N'S_GetStockReceivingList'), (N'S_GetStockReceivingDetails'),
        (N'IU_StockReceiving'), (N'U_PostStockReceiving'), (N'U_UnPostStockReceiving'), (N'U_CancelStockReceiving'),
        (N'S_ChatResolveScope'), (N'S_ChatConversationAccess'), (N'S_GetChatConversations'),
        (N'S_GetChatMessages'), (N'fn_ChatScopeAccess'), (N'fn_ChatGrantedRoles'), (N'fn_ChatPeerAccess'),
        (N'fn_ChatAuthorizationScope'), (N'I_ChatSocketTicket'), (N'D_ConsumeChatSocketTicket'),
        (N'S_GetPatientMaster'), (N'S_SearchPatientMaster'), (N'IU_PatientMaster'),
        (N'S_PatientDocumentMapping'), (N'IU_PatientDocumentMapping')
    ) AS Selected(ObjectName)
)
SELECT DB_NAME() AS database_name,
       N'Local SQL Server catalog metadata' AS evidence_scope,
       JSON_QUERY((
           SELECT expected.ObjectName AS name,
                  CAST(CASE WHEN deployed.object_id IS NULL THEN 0 ELSE 1 END AS bit) AS present,
                  deployed.type_desc AS object_type,
                  CONVERT(varchar(64), HASHBYTES('SHA2_256', source.definition), 2) AS definition_sha256,
                  JSON_QUERY((
                      SELECT p.name, TYPE_NAME(p.user_type_id) AS data_type,
                             p.max_length, p.precision, p.scale, p.is_output
                      FROM sys.parameters AS p
                      WHERE p.object_id = deployed.object_id AND p.parameter_id > 0
                      ORDER BY p.parameter_id
                      FOR JSON PATH
                  )) AS parameters
           FROM ExpectedObjects AS expected
           LEFT JOIN sys.objects AS deployed
               ON deployed.name = expected.ObjectName AND deployed.schema_id = SCHEMA_ID(N'dbo')
           LEFT JOIN sys.sql_modules AS source ON source.object_id = deployed.object_id
           ORDER BY expected.ObjectName
           FOR JSON PATH, INCLUDE_NULL_VALUES
       )) AS objects
FOR JSON PATH, WITHOUT_ARRAY_WRAPPER;
