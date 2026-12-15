-- section: departments
WITH selected_ksk AS (
SELECT k.depcode,k.department,k.spclty,sp.name AS spclty_name
FROM kskdepartment k JOIN spclty sp ON sp.spclty=k.spclty
WHERE k.depcode IN %(deps)s
),
-- section: visits
visits AS (
    SELECT o.vn, o.vstdate, o.vsttime, o.ovstist,
           k.depcode AS main_dep, k.department AS main_dep_name,
           k.spclty AS spclty_code, k.spclty_name,
           TIMESTAMP(o.vstdate, o.vsttime) AS regis_at,
-- section: appointments
           CASE WHEN o.ovstist IN ('02','07') THEN 'A'
                WHEN o.main_dep='073' AND o.ovstist='08' THEN 'T' WHEN o.ovstist IN ('01','03','04','05','06') THEN 'W'
           END AS visit_type,
-- section: investigation
           CASE WHEN EXISTS (SELECT 1 FROM lab_head l WHERE l.vn = o.vn)
                  OR EXISTS (SELECT 1 FROM xray_report x WHERE x.vn = o.vn)
                THEN 1 ELSE 0 END AS has_investigation
-- section: admission
    FROM ovst o
    JOIN selected_ksk k ON k.depcode = o.main_dep
    WHERE o.vstdate = %(day)s
      AND COALESCE(TRIM(o.an),'') = ''
      AND (COALESCE(o.ovstist,'') <> '08' OR o.main_dep='073')
),
-- section: last_service
events AS (
    -- ผูกด้วย VN เพื่อรองรับการจ่ายยาข้ามวัน และไม่เพิ่มจำนวน Visit จากรายการซ้ำ
    SELECT v.*,
           (SELECT MAX(TIMESTAMP(s.vstdate,COALESCE(s.service7,s.service6,s.service5,s.service2)))
              FROM service_time s WHERE s.vn = v.vn) AS last_service_at,
-- section: screening
           (SELECT MIN(TIMESTAMP(b.screen_date,b.screen_time))
              FROM opdscreen_bp b WHERE b.vn = v.vn) AS scr_at,
           (SELECT MIN(TIMESTAMP(s.vstdate,s.service1))
              FROM service_time s WHERE s.vn = v.vn) AS service1_at,
-- section: doctor
           (SELECT MIN(t.service_begin_datetime)
              FROM ovst_service_time t
             WHERE t.vn = v.vn AND t.ovst_service_time_type_code = 'OPD-DOCTOR') AS dr_start,
           (SELECT MAX(t.service_end_datetime)
              FROM ovst_service_time t
             WHERE t.vn = v.vn AND t.ovst_service_time_type_code = 'OPD-DOCTOR') AS dr_end,
-- section: pharmacy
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
-- section: groups
measured AS (
    SELECT e.*,
           CASE WHEN visit_type IS NOT NULL AND vsttime IS NOT NULL
                THEN CONCAT(visit_type, 1 + (HOUR(vsttime) >= 12) + 2 * has_investigation)
           END AS patient_group,
-- section: screen_wait
           CASE WHEN scr_at >= regis_at
                THEN TIMESTAMPDIFF(SECOND,regis_at,scr_at) END AS screen_sec,
-- section: doctor_wait
           CASE WHEN dr_start >= service1_at
                THEN TIMESTAMPDIFF(SECOND,service1_at,dr_start) END AS doctor_sec,
-- section: drug_wait
           CASE WHEN rx_queue_group_id IN (2,3,4) AND rx_at >= rx_queue_at
                THEN TIMESTAMPDIFF(SECOND,rx_queue_at,rx_at) END AS drug_sec
    FROM events e
)
-- section: output
SELECT main_dep AS dept, spclty_code, regis_at AS registered,
       TIMESTAMPDIFF(SECOND,regis_at,last_service_at) AS elapsed_sec,
       CASE visit_type WHEN 'A' THEN 1 WHEN 'W' THEN 0 WHEN 'T' THEN 0 END AS appointed,
       has_investigation AS investigated, 0 AS admitted,
       CASE WHEN main_dep='051' THEN 1 ELSE 0 END AS delivery,
       screen_sec / 60.0 AS screen, doctor_sec / 60.0 AS doctor, drug_sec / 60.0 AS drug
FROM measured
