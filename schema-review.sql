-- Run with a SELECT-only XE4 account. Metadata only. No patient rows.
SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_KEY
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
AND (TABLE_NAME IN ('ovst','spclty','opdscreen','oapp','ipt','lab_head','xray_head','opitemrece','rx_operator','ovst_seq','service_time','ovst_queue_server')
OR TABLE_NAME REGEXP 'queue|service_time|pharm|rider|delivery|appointment|drug_pay|screen_time')
ORDER BY TABLE_NAME,ORDINAL_POSITION;
