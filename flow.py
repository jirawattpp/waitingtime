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
