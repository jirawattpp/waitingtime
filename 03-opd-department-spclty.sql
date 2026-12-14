-- MariaDB 10.10 | ทุก main_dep และทุก spclty รวมค่าว่างและรายการที่มี AN
SET @date_start = '2026-09-01';
SET @date_end   = '2026-09-30';

SELECT
    o.main_dep AS dep_code,
    k.department AS dep_name,
    o.spclty AS spclty_code,
    sp.name AS spclty_name,
    COUNT(DISTINCT o.vn) AS total_visit,
    COUNT(DISTINCT CASE WHEN COALESCE(o.an,'') = '' THEN o.vn END) AS no_an,
    COUNT(DISTINCT CASE WHEN COALESCE(o.an,'') <> '' THEN o.vn END) AS has_an,
    COUNT(DISTINCT CASE WHEN o.vsttime = '06:00:00' THEN o.vn END) AS visit_0600,
    COUNT(DISTINCT CASE WHEN o.ovstist = '02' THEN o.vn END) AS appointment_02,
    COUNT(DISTINCT CASE WHEN o.ovstist <> '02' AND TRIM(o.ovstist) <> '' THEN o.vn END) AS other_ovstist,
    COUNT(DISTINCT CASE WHEN COALESCE(TRIM(o.ovstist),'') = '' THEN o.vn END) AS unknown_ovstist
FROM ovst o
LEFT JOIN kskdepartment k ON k.depcode = o.main_dep
LEFT JOIN spclty sp ON sp.spclty = o.spclty
WHERE o.vstdate BETWEEN @date_start AND @date_end
GROUP BY o.main_dep, k.department, o.spclty, sp.name
ORDER BY o.main_dep, total_visit DESC, o.spclty;

-- สรุปตามรหัสที่จังหวัดระบุ จำนวนจุดบริการ และยอดรวมทุกแผนก
SELECT
    o.spclty AS spclty_code,
    sp.name AS spclty_name,
    COUNT(DISTINCT o.vn) AS total_visit,
    COUNT(DISTINCT o.main_dep) AS main_dep_count,
    GROUP_CONCAT(DISTINCT o.main_dep ORDER BY o.main_dep SEPARATOR ', ') AS main_dep_list
FROM ovst o
LEFT JOIN spclty sp ON sp.spclty = o.spclty
WHERE o.vstdate BETWEEN @date_start AND @date_end
GROUP BY o.spclty, sp.name
ORDER BY total_visit DESC, o.spclty;

SELECT COUNT(DISTINCT vn) AS all_visits
FROM ovst WHERE vstdate BETWEEN @date_start AND @date_end;
