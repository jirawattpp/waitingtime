"""Current-day workflow. Keep visit identifiers inside the XE4 query only."""

from collections import Counter
from typing import Annotated
from pydantic import BaseModel, Field, model_validator
from engine import DEMO, connect, stamp

NODES = "registration er screening history special lab doctor xray admit pharmacy refer finance home".split()
FILTERS = "all outpatient er admit refer".split()


def classify(r):
    if r["admitted"]:
        return "admit", "record"
    if r.get("location") == "999":
        return "home", "record"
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


class Box(BaseModel):
    id: str = Field(pattern=r"^box_[0-9a-f]{12}$")
    name: str = Field(min_length=1, max_length=16)
    color: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")


class Diagram(BaseModel):
    revision: str = Field(default="", max_length=40)
    boxes: list[Box] = Field(default_factory=list, max_length=25)
    positions: list[
        tuple[
            Annotated[float, Field(ge=74, le=1330)],
            Annotated[float, Field(ge=100, le=556)],
        ]
    ] = Field(max_length=38)
    edges: list[
        tuple[
            int,
            int,
            Annotated[str, Field(max_length=24)],
            Annotated[int, Field(ge=-300, le=300)],
        ]
    ] = Field(max_length=120)
    pairs: dict[Annotated[str, Field(pattern=r"^[a-zA-Z0-9]{1,3}$")], str] = Field(
        max_length=1000
    )
    enabled: bool

    @model_validator(mode="after")
    def check(self):
        ids = NODES + [b.id for b in self.boxes]
        if (
            len(set(ids)) != len(ids)
            or len(self.positions) != len(ids)
            or any(not b.name.strip() for b in self.boxes)
        ):
            raise ValueError("boxes")
        if self.pairs.get("999") != "home" or not set(self.pairs.values()) <= set(ids):
            raise ValueError("pairs")
        seen = set()
        for a, b, _, _ in self.edges:
            if (
                a == b
                or not (0 <= a < len(ids) and 0 <= b < len(ids))
                or (a, b) in seen
            ):
                raise ValueError("edges")
            seen.add((a, b))
        return self


def capture(rows, missing, rooms):
    counts = Counter(
        (
            str(r.get("location") or "").strip(),
            bool(r["er"]),
            bool(r["admitted"]),
            bool(r["referred"]),
        )
        for r in rows
    )
    return dict(
        **summarize(rows, missing),
        rooms=rooms,
        locations=[[*k, n] for k, n in counts.items()],
    )


def mapped(locations, diagram):
    pairs = diagram["pairs"]
    ids = NODES + [b["id"] for b in diagram["boxes"]]
    groups = {
        k: dict(total=0, unmapped=0, nodes={n: Counter() for n in ids}) for k in FILTERS
    }
    for code, er, admit, refer, count in locations:
        node = "admit" if admit else pairs.get(code)
        filters = ["all", "er" if er else "outpatient"]
        if node == "admit":
            filters.append("admit")
        if refer or node == "refer":
            filters.append("refer")
        for k in filters:
            g = groups[k]
            g["total"] += count
            if node:
                g["nodes"][node]["record"] += count
            else:
                g["unmapped"] += count
    return dict(
        groups=groups, missing=sorted(set(ids) - set(pairs.values()) - {"admit"})
    )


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
            r["location"] = {
                "home": "999",
                "pharmacy": "008",
                "doctor": "062",
                "er": "011",
                "finance": "009",
                "screening": "063",
            }.get(classify(r)[0], "")
            rows.append(r)
        return capture(
            rows,
            ["special"],
            {
                "008": "ห้องยา",
                "011": "ฉุกเฉิน",
                "009": "การเงิน",
                "062": "ตรวจโรคทั่วไป",
                "063": "คัดกรอง",
            },
        )
    deps = tuple(
        sorted({"011"} | {d.source for d in s.departments if d.show or d.submit})
    )
    with connect(cfg) as db, db.cursor() as c:
        c.execute("SET SESSION max_statement_time=45")
        c.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        c.execute("SELECT depcode,department FROM kskdepartment")
        rooms = {str(x["depcode"]).strip(): x["department"] or "" for x in c.fetchall()}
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
            f"""SELECT o.cur_dep AS location,o.main_dep='011' AS er, COALESCE(TRIM(o.an),'')<>'' AS admitted,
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
        return capture(c.fetchall(), missing, rooms)


HEATMAP_MODES = ("spclty", "kskdepartment")


_THAI_LEAD_VOWELS = frozenset("เแโใไ")
_THAI_TONES = frozenset("\u0e47\u0e48\u0e49\u0e4a\u0e4b\u0e4c\u0e4d\u0e4e")


def _thai_sort_key(text: str) -> tuple[str, str]:
    s = text.strip().casefold()
    chars = list(s)
    i = 0
    n = len(chars)
    while i + 1 < n:
        if chars[i] in _THAI_LEAD_VOWELS and "\u0e01" <= chars[i + 1] <= "\u0e2e":
            chars[i], chars[i + 1] = chars[i + 1], chars[i]
            i += 2
        else:
            i += 1
    primary = "".join(c for c in chars if c not in _THAI_TONES)
    return (primary, s)


def build_dept_heatmap(raw_rows, day_count: int, by: str = "spclty"):
    if by not in HEATMAP_MODES:
        raise ValueError("invalid mode")
    days_n = max(1, int(day_count))
    buckets = {}
    for row in raw_rows:
        hr = row.get("hr")
        if hr is None:
            continue
        hr = int(hr)
        if not 0 <= hr <= 23:
            continue
        cnt = int(row.get("cnt") or 0)
        if cnt <= 0:
            continue
        code = str(row.get("code") or "-").strip() or "-"
        name = str(row.get("name") or code).strip() or code
        entry = buckets.get(code)
        if entry is None:
            entry = {"code": code, "name": name, "counts": [0] * 24}
            buckets[code] = entry
        entry["counts"][hr] += cnt

    departments = []
    hour_totals = [0] * 24
    peak_val = 0
    peak_dept = None
    peak_hour = None
    total_visits = 0

    for entry in buckets.values():
        counts = entry["counts"]
        total = sum(counts)
        if total <= 0:
            continue
        total_visits += total
        avg = [round(c / days_n, 1) for c in counts]
        for h, c in enumerate(counts):
            hour_totals[h] += c
            if c > peak_val:
                peak_val = c
                peak_dept = entry["name"]
                peak_hour = h
        departments.append(
            dict(
                code=entry["code"],
                name=entry["name"],
                total=total,
                avg_total=round(total / days_n, 1),
                counts=counts,
                avg=avg,
            )
        )

    departments.sort(key=lambda d: (_thai_sort_key(d["name"]), d["code"]))
    busiest_hour = (
        max(range(24), key=lambda h: hour_totals[h]) if total_visits else None
    )
    return dict(
        by=by,
        day_count=days_n,
        hours=list(range(24)),
        departments=departments,
        summary=dict(
            total_visits=total_visits,
            dept_count=len(departments),
            peak_value=peak_val,
            peak_avg=round(peak_val / days_n, 1) if peak_val else 0,
            peak_dept=peak_dept,
            peak_hour=peak_hour,
            hour_totals=hour_totals,
            hour_avg=[round(v / days_n, 1) for v in hour_totals],
            busiest_hour=busiest_hour,
            busiest_hour_total=hour_totals[busiest_hour] if busiest_hour is not None else 0,
            busiest_hour_avg=round(hour_totals[busiest_hour] / days_n, 1)
            if busiest_hour is not None
            else 0,
        ),
    )


def department_heatmap_query(cfg, start_day, end_day, by: str = "spclty"):
    if by not in HEATMAP_MODES:
        raise ValueError("invalid mode")
    if by == "kskdepartment":
        sql = """SELECT
          COALESCE(NULLIF(TRIM(o.main_dep), ''), '-') AS code,
          COALESCE(NULLIF(TRIM(k.department), ''), NULLIF(TRIM(o.main_dep), ''), 'ไม่ระบุ') AS name,
          HOUR(o.vsttime) AS hr,
          COUNT(*) AS cnt
        FROM ovst o
        LEFT JOIN kskdepartment k ON k.depcode = o.main_dep
        WHERE o.vstdate BETWEEN %(start)s AND %(end)s AND o.vsttime IS NOT NULL
        GROUP BY code, name, hr"""
    else:
        sql = """SELECT
          COALESCE(NULLIF(TRIM(o.spclty), ''), '-') AS code,
          COALESCE(NULLIF(TRIM(sp.name), ''), NULLIF(TRIM(o.spclty), ''), 'ไม่ระบุ') AS name,
          HOUR(o.vsttime) AS hr,
          COUNT(*) AS cnt
        FROM ovst o
        LEFT JOIN spclty sp ON sp.spclty = o.spclty
        WHERE o.vstdate BETWEEN %(start)s AND %(end)s AND o.vsttime IS NOT NULL
        GROUP BY code, name, hr"""
    with connect(cfg) as db, db.cursor() as c:
        c.execute("SET SESSION max_statement_time=45")
        c.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        c.execute(sql, {"start": start_day, "end": end_day})
        return c.fetchall()


def demo_dept_heatmap(start_day, end_day, by: str = "spclty"):
    import random
    from datetime import timedelta

    spclty_specs = [
        ("01", "ตรวจโรคทั่วไป", 1.0, "opd"),
        ("02", "อายุรกรรม", 0.78, "opd"),
        ("12", "อุบัติเหตุและฉุกเฉิน", 0.42, "er"),
        ("03", "ศัลยกรรม", 0.45, "opd"),
        ("04", "กุมารเวชกรรม", 0.48, "opd"),
        ("09", "ทันตกรรม", 0.36, "clinic"),
        ("05", "สูติ-นรีเวชกรรม", 0.34, "clinic"),
        ("08", "กระดูกและข้อ", 0.30, "clinic"),
        ("06", "จักษุ", 0.24, "clinic"),
        ("07", "หู คอ จมูก", 0.20, "clinic"),
    ]
    ksk_specs = [
        ("062", "ห้องตรวจโรคทั่วไป", 0.85, "opd"),
        ("018", "คลินิกเบาหวาน/ความดัน", 0.72, "morning"),
        ("063", "จุดคัดกรอง OPD", 0.65, "opd"),
        ("011", "ห้องฉุกเฉิน ER", 0.44, "er"),
        ("017", "คลินิกอายุรกรรม", 0.46, "opd"),
        ("022", "คลินิกกุมารเวชกรรม", 0.40, "opd"),
        ("019", "คลินิกศัลยกรรม", 0.36, "opd"),
        ("030", "คลินิกทันตกรรม", 0.34, "clinic"),
        ("023", "คลินิกฝากครรภ์/สูติ", 0.30, "morning"),
        ("043", "คลินิกกระดูกและข้อ", 0.28, "clinic"),
        ("051", "ส่งเสริมสุขภาพ", 0.26, "morning"),
        ("055", "คลินิกจักษุ", 0.22, "clinic"),
    ]
    curves = {
        "opd": [0, 0, 0, 0, 0, 0, 4, 18, 38, 46, 40, 26, 12, 24, 21, 14, 6, 3, 2, 1, 0, 0, 0, 0],
        "morning": [0, 0, 0, 0, 0, 0, 6, 26, 48, 52, 34, 16, 4, 6, 4, 2, 0, 0, 0, 0, 0, 0, 0, 0],
        "clinic": [0, 0, 0, 0, 0, 0, 1, 10, 26, 34, 30, 18, 5, 20, 18, 12, 2, 0, 0, 0, 0, 0, 0, 0],
        "er": [3, 2, 2, 2, 3, 4, 6, 8, 10, 11, 10, 9, 8, 9, 10, 11, 12, 11, 10, 9, 7, 6, 5, 4],
    }
    specs = ksk_specs if by == "kskdepartment" else spclty_specs
    n_days = (end_day - start_day).days + 1
    out = []
    for i in range(n_days):
        d = start_day + timedelta(days=i)
        rng = random.Random(int(d.strftime("%Y%m%d")) + (31 if by == "kskdepartment" else 17))
        wknd = 0.35 if d.weekday() >= 5 else (1.15 if d.weekday() == 0 else 1.0)
        for code, name, weight, kind in specs:
            day_scale = 0.9 if (kind == "er" and d.weekday() >= 5) else wknd
            for h, base in enumerate(curves[kind]):
                if base == 0:
                    continue
                cnt = int(round(base * weight * day_scale * rng.uniform(0.75, 1.25)))
                if cnt > 0:
                    out.append({"code": code, "name": name, "hr": h, "cnt": cnt})
    return out
