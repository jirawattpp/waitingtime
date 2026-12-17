-- 1. Compare sets of distinct icodes, including target codes missing from both fields.
WITH codes AS (
    SELECT '8307' AS code UNION ALL SELECT '8607' UNION ALL SELECT '8608'
    UNION ALL SELECT '8701' UNION ALL SELECT '8703' UNION ALL SELECT '8704'
    UNION ALL SELECT '8705' UNION ALL SELECT '8706' UNION ALL SELECT '8707'
    UNION ALL SELECT '8708' UNION ALL SELECT '8709' UNION ALL SELECT '8710'
    UNION ALL SELECT '8711' UNION ALL SELECT '8901' UNION ALL SELECT '8902'
), items AS (
    SELECT icode, TRIM(nhso_adp_code) AS adp, TRIM(billcode) AS bill
    FROM nondrugitems
), totals AS (
    SELECT c.code,
           COUNT(DISTINCT CASE WHEN n.adp=c.code THEN n.icode END) AS adp_count,
           COUNT(DISTINCT CASE WHEN n.bill=c.code THEN n.icode END) AS bill_count,
           COUNT(DISTINCT CASE WHEN n.adp=c.code AND n.bill=c.code THEN n.icode END) AS matched
    FROM codes c
    LEFT JOIN items n ON n.adp=c.code OR n.bill=c.code
    GROUP BY c.code
)
SELECT code, adp_count, bill_count, matched,
       adp_count-matched AS adp_only, bill_count-matched AS bill_only,
       CASE WHEN adp_count+bill_count=0 THEN 'ไม่พบทั้งคู่'
            WHEN matched=adp_count AND matched=bill_count THEN 'ตรงกัน'
            WHEN adp_count=bill_count THEN 'จำนวนเท่ากัน แต่คนละรายการ'
            ELSE 'จำนวนต่างกัน' END AS result
FROM totals
ORDER BY code;

-- 2. Detail for mismatches in either direction, including blank codes.
SELECT n.icode, n.name, n.nhso_adp_code, n.billcode
FROM nondrugitems n
WHERE (TRIM(n.nhso_adp_code) IN
       ('8307','8607','8608','8701','8703','8704','8705','8706','8707','8708','8709','8710','8711','8901','8902')
    OR TRIM(n.billcode) IN
       ('8307','8607','8608','8701','8703','8704','8705','8706','8707','8708','8709','8710','8711','8901','8902'))
  AND COALESCE(TRIM(n.nhso_adp_code),'') <> COALESCE(TRIM(n.billcode),'')
ORDER BY n.nhso_adp_code,n.billcode,n.icode;
