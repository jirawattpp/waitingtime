"""Current-day workflow. Keep visit identifiers inside the XE4 query only."""

from collections import Counter
from engine import DEMO, connect, stamp

NODES = "registration er screening history special lab doctor xray admit pharmacy refer finance home".split()
FILTERS = "all outpatient er admit refer".split()


def classify(r):
    if r["admitted"]:
        return "admit", "record"
    if r["referred"]:
        return "refer", "record"
    if r["dispensed"]:
        return "home", "record"
    if r["queued"]:
        return "pharmacy", "wait"
    if r["home"]:
        return "home", "record"
    if r["receipt"]:
        return "finance", "record"
    if r["er"]:
        return "er", "record"
    if r["doctor_start"] or r["doctor_end"]:
        return "doctor", "record" if r["doctor_end"] else "active"
    if r["doctor_wait_started"]:
        return "doctor", "wait"
    if r["screened"]:
        return "history", "active" if r["screen_start"] else "record"
    if r["screen_start"]:
        return "screening", "active"
    if r["registered"]:
        return "screening", "wait"
    return "registration", "record"


def summarize(rows, missing):
    groups = {k: dict(total=0, nodes={n: Counter() for n in NODES}) for k in FILTERS}
    for r in rows:
        node, status = classify(r)
        for k in ["all", "er" if r["er"] else "outpatient"] + [
            x for x, f in (("admit", "admitted"), ("refer", "referred")) if r[f]
        ]:
            g = groups[k]
            g["total"] += 1
            g["nodes"][node][status] += 1
            for extra in ("lab", "xray"):
                if r[extra]:
                    g["nodes"][extra]["record"] += 1
    return dict(groups=groups, missing=missing, time=stamp())


def snapshot(day, s, cfg):
    if DEMO:
        import random

        rng = random.Random(133)
        rows = []
        for _ in range(459):
            r = {
                k: False
                for k in "admitted referred home dispensed queued receipt er doctor_start doctor_end doctor_wait_started screened screen_start registered lab xray".split()
            }
            r[
                rng.choices(
                    list(r)[:13], weights=[10, 2, 120, 218, 35, 25, 2, 4, 3, 5, 7, 2, 2]
                )[0]
            ] = True
            r.update(
                er=r["er"] or rng.random() < 0.06,
                lab=rng.random() < 0.25,
                xray=rng.random() < 0.08,
            )
            rows.append(r)
        return summarize(rows, ["special"])
    deps = tuple(
        sorted({"011"} | {d.source for d in s.departments if d.show or d.submit})
    )
    with connect(cfg) as db, db.cursor() as c:
        c.execute("SET SESSION max_statement_time=45")
        c.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        c.execute("""SELECT TABLE_NAME AS tbl,COLUMN_NAME AS col FROM information_schema.COLUMNS
          WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('referout','rcpt_print','ovstost','ovst')""")
        cols = {(x["tbl"], x["col"]) for x in c.fetchall()}
        missing = ["special"]

        def optional(node, table):
            if (table, "vn") not in cols:
                missing.append(node)
                return "0"
            return f"EXISTS(SELECT 1 FROM {table} t WHERE t.vn=o.vn)"

        refer = optional("refer", "referout")
        receipt = optional("finance", "rcpt_print")
        home = "0"
        if {("ovst", "ovstost"), ("ovstost", "ovstost"), ("ovstost", "name")} <= cols:
            home = "EXISTS(SELECT 1 FROM ovstost t WHERE t.ovstost=o.ovstost AND t.name LIKE '%%กลับบ้าน%%')"
        else:
            missing.append("discharge")
        c.execute(
            f"""SELECT o.main_dep='011' AS er, COALESCE(TRIM(o.an),'')<>'' AS admitted,
          {refer} AS referred, {receipt} AS receipt, {home} AS home,
          EXISTS(SELECT 1 FROM lab_head l WHERE l.vn=o.vn) AS lab,
          EXISTS(SELECT 1 FROM xray_report x WHERE x.vn=o.vn) AS xray,
          EXISTS(SELECT 1 FROM opdscreen_bp b WHERE b.vn=o.vn AND b.screen_time IS NOT NULL) AS screened,
          EXISTS(SELECT 1 FROM service_time s WHERE s.vn=o.vn AND s.service1 IS NOT NULL) AS doctor_wait_started,
          EXISTS(SELECT 1 FROM rx_stat r WHERE r.vn=o.vn AND r.dispense_datetime IS NOT NULL) AS dispensed,
          COALESCE((SELECT q.rx_queue_group_id FROM ovst_rx_queue q WHERE q.vn=o.vn
             ORDER BY q.rx_queue_date DESC,q.rx_queue_time DESC,q.ovst_rx_queue_id DESC LIMIT 1),0) IN (2,3,4) AS queued,
          EXISTS(SELECT 1 FROM ovst_service_time t WHERE t.vn=o.vn AND t.ovst_service_time_type_code='OPD-NEW-VISIT' AND t.service_end_datetime IS NOT NULL) AS registered,
          EXISTS(SELECT 1 FROM ovst_service_time t WHERE t.vn=o.vn AND t.ovst_service_time_type_code='OPD-SCREEN' AND t.service_begin_datetime IS NOT NULL) AS screen_start,
          EXISTS(SELECT 1 FROM ovst_service_time t WHERE t.vn=o.vn AND t.ovst_service_time_type_code='OPD-DOCTOR' AND t.service_begin_datetime IS NOT NULL) AS doctor_start,
          EXISTS(SELECT 1 FROM ovst_service_time t WHERE t.vn=o.vn AND t.ovst_service_time_type_code='OPD-DOCTOR' AND t.service_end_datetime IS NOT NULL) AS doctor_end
          FROM ovst o WHERE o.vstdate=%(day)s AND o.main_dep IN %(deps)s""",
            dict(day=day, deps=deps),
        )
        return summarize(c.fetchall(), missing)
