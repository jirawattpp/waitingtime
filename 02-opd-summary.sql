-- HOSxP XE4 / MariaDB 10.10 | รันทั้งไฟล์ใน session เดียว
SET @report_date = '2026-09-30';

SET @hospcode = 'XXXXX'; -- เปลี่ยนเป็นรหัสโรงพยาบาล 5 หลัก

WITH selected_ksk AS (
    -- เลือกตาม KSK แล้วอ่าน SPC จากทะเบียนห้องตรวจเท่านั้น
    SELECT k.depcode, k.department, k.spclty, sp.name AS spclty_name
    FROM kskdepartment k
    JOIN spclty sp ON sp.spclty = k.spclty
    WHERE k.depcode IN (
        '004','017','019','023','043','048','049','055','059','062','063','075','085','086',
        '060','030','058','034','018',
        '002','022','074','080','081','036','014'
    )
      AND k.spclty IN ('01','02','04','05','08','09','11','13','22')
),
visits AS (
    SELECT o.vn, o.vstdate, o.vsttime, o.ovstist,
           k.depcode AS main_dep, k.department AS main_dep_name,
           k.spclty AS spclty_code, k.spclty_name,
           TIMESTAMP(o.vstdate, o.vsttime) AS regis_at,
           CASE WHEN o.ovstist IN ('02','07') THEN 'A'
                WHEN o.ovstist IN ('01','03','04','05','06') THEN 'W'
           END AS visit_type,
           CASE WHEN EXISTS (SELECT 1 FROM lab_head l WHERE l.vn = o.vn)
                  OR EXISTS (SELECT 1 FROM xray_report x WHERE x.vn = o.vn)
                THEN 1 ELSE 0 END AS has_investigation
    FROM ovst o
    JOIN selected_ksk k ON k.depcode = o.main_dep
    WHERE o.vstdate = @report_date
      AND COALESCE(TRIM(o.an),'') = ''
      AND COALESCE(o.ovstist,'') <> '08'
),
events AS (
    -- ผูกด้วย VN เพื่อรองรับการจ่ายยาข้ามวัน และไม่เพิ่มจำนวน Visit จากรายการซ้ำ
    SELECT v.*,
           (SELECT MIN(TIMESTAMP(b.screen_date,b.screen_time))
              FROM opdscreen_bp b WHERE b.vn = v.vn) AS scr_at,
           (SELECT MIN(TIMESTAMP(s.vstdate,s.service1))
              FROM service_time s WHERE s.vn = v.vn) AS service1_at,
           (SELECT MIN(t.service_begin_datetime)
              FROM ovst_service_time t
             WHERE t.vn = v.vn AND t.ovst_service_time_type_code = 'OPD-DOCTOR') AS dr_start,
           (SELECT MAX(t.service_end_datetime)
              FROM ovst_service_time t
             WHERE t.vn = v.vn AND t.ovst_service_time_type_code = 'OPD-DOCTOR') AS dr_end,
           q.rx_queue_group_id,
           TIMESTAMP(q.rx_queue_date,q.rx_queue_time) AS rx_queue_at,
           (SELECT MAX(r.dispense_datetime) FROM rx_stat r WHERE r.vn = v.vn) AS rx_at
    FROM visits v
    LEFT JOIN ovst_rx_queue q
      ON q.vn = v.vn AND q.ovst_rx_queue_id = (
          SELECT z.ovst_rx_queue_id FROM ovst_rx_queue z
          WHERE z.vn = v.vn
          ORDER BY z.rx_queue_date DESC, z.rx_queue_time DESC, z.ovst_rx_queue_id DESC
          LIMIT 1
      )
),
measured AS (
    SELECT e.*,
           CASE WHEN visit_type IS NOT NULL AND vsttime IS NOT NULL
                THEN CONCAT(visit_type, 1 + (HOUR(vsttime) >= 12) + 2 * has_investigation)
           END AS patient_group,
           CASE WHEN scr_at >= regis_at
                THEN TIMESTAMPDIFF(SECOND,regis_at,scr_at) END AS screen_sec,
           CASE WHEN dr_start >= service1_at
                THEN TIMESTAMPDIFF(SECOND,service1_at,dr_start) END AS doctor_sec,
           CASE WHEN rx_queue_group_id IN (2,3,4) AND rx_at >= rx_queue_at
                THEN TIMESTAMPDIFF(SECOND,rx_queue_at,rx_at) END AS drug_sec
    FROM events e
),
patient_groups AS (
    SELECT 'A1' AS grp UNION ALL SELECT 'A2' UNION ALL SELECT 'A3' UNION ALL SELECT 'A4'
    UNION ALL SELECT 'W1' UNION ALL SELECT 'W2' UNION ALL SELECT 'W3' UNION ALL SELECT 'W4'
),
departments AS (
    SELECT DISTINCT spclty, spclty_name FROM selected_ksk
),
totals AS (
    SELECT spclty_code, patient_group, COUNT(*) AS cnt,
           ROUND(AVG(screen_sec) / 60.0,0) AS screen_avg,
           ROUND(AVG(doctor_sec) / 60.0,0) AS doctor_avg,
           ROUND(AVG(drug_sec) / 60.0,0) AS drug_avg
    FROM measured
    GROUP BY spclty_code, patient_group
)
-- ถ้าพบกลุ่ม NULL ให้ตรวจ ovstist และ vsttime ในไฟล์ 01 ก่อนใช้ผลสรุป
SELECT @hospcode AS hospcode, d.spclty AS opd_code, d.spclty_name AS opd_name,
       @report_date AS record_date, g.grp AS patient_group, COALESCE(t.cnt,0) AS patient_count,
       t.screen_avg AS avg_wait_screen, t.doctor_avg AS avg_wait_doctor, t.drug_avg AS avg_wait_drug
FROM departments d CROSS JOIN patient_groups g
LEFT JOIN totals t ON t.spclty_code = d.spclty AND t.patient_group = g.grp
UNION ALL
SELECT @hospcode, d.spclty, d.spclty_name, @report_date, NULL, t.cnt,
       t.screen_avg, t.doctor_avg, t.drug_avg
FROM totals t JOIN departments d ON d.spclty = t.spclty_code
WHERE t.patient_group IS NULL
ORDER BY opd_code, patient_group;
