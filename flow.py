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


def _group_total(snap, group):
    g = (snap or {}).get("groups", {}).get(group)
    return int(g["total"]) if g and "total" in g else None


def _group_active(snap, group):
    g = (snap or {}).get("groups", {}).get(group)
    if not g or "total" not in g:
        return None
    total = int(g["total"])
    if group in ("admit", "refer"):
        return total
    nodes = g.get("nodes") or {}
    exited = sum(
        sum(int(v) for v in (nodes.get(n) or {}).values())
        for n in ("home", "admit", "refer")
    )
    return max(0, total - exited)


def build_heatmap(rows_by_key, days_list, group="all", live=None, today_day=None):
    if group not in FILTERS:
        raise ValueError("invalid group")
    live_hour = None
    live_total = None
    if live and today_day and live.get("day") == str(today_day) and live.get("time"):
        try:
            live_hour = int(str(live["time"])[11:13])
            live_total = _group_total(live, group)
        except (ValueError, IndexError):
            live_hour = None
    day_keys = [str(d) for d in days_list]
    arrivals = []
    active = []
    for d in days_list:
        ds = str(d)
        row_arr = []
        row_act = []
        for h in range(24):
            snap = rows_by_key.get(f"{ds}T{h:02}")
            row_act.append(_group_active(snap, group))
            t_cur = _group_total(snap, group)
            val = None
            if t_cur is not None:
                if h < 23:
                    t_next = _group_total(rows_by_key.get(f"{ds}T{h + 1:02}"), group)
                    if t_next is not None and t_next >= t_cur:
                        val = t_next - t_cur
                if val is None and d == today_day and live_hour == h and live_total is not None and live_total >= t_cur:
                    val = live_total - t_cur
            row_arr.append(val)
        arrivals.append(row_arr)
        active.append(row_act)

    def summarize_matrix(matrix):
        best = (-1, None, None)
        filled = 0
        col_sum = [0] * 24
        col_cnt = [0] * 24
        for di, row in enumerate(matrix):
            for h, v in enumerate(row):
                if v is None:
                    continue
                filled += 1
                col_sum[h] += v
                col_cnt[h] += 1
                if v > best[0]:
                    best = (v, day_keys[di], h)
        avg_by_hour = [
            round(col_sum[h] / col_cnt[h], 1) if col_cnt[h] else None
            for h in range(24)
        ]
        busiest = max(
            ((v, h) for h, v in enumerate(avg_by_hour) if v is not None),
            default=(0, None),
        )
        return dict(
            max=max(0, best[0]),
            peak_day=best[1],
            peak_hour=best[2],
            filled_cells=filled,
            avg_by_hour=avg_by_hour,
            busiest_avg=busiest[0],
            busiest_avg_hour=busiest[1],
        )

    return dict(
        days=day_keys,
        hours=list(range(24)),
        group=group,
        arrivals=arrivals,
        active=active,
        summary=dict(
            arrivals=summarize_matrix(arrivals),
            active=summarize_matrix(active),
        ),
    )


def demo_hourly_history(days_list, today_day, current_hour):
    """Deterministic hospital OPD circadian curve for DEMO heatmap fallback."""
    import random

    curve = [
        2, 1, 1, 1, 2, 4, 12, 34, 68, 86, 79, 54,
        28, 49, 44, 31, 18, 12, 9, 7, 5, 4, 3, 2,
    ]
    out = {}
    for d in days_list:
        rng = random.Random(int(d.strftime("%Y%m%d")) + 71)
        wknd = 0.42 if d.weekday() >= 5 else (1.15 if d.weekday() == 0 else 1.0)
        cum_all = 0
        cum_er = 0
        cum_admit = 0
        cum_refer = 0
        max_h = current_hour if d == today_day else 23
        for h in range(max_h + 1):
            add_all = max(0, int(round(curve[h] * wknd * rng.uniform(0.82, 1.18))))
            add_er = max(0, int(round(add_all * (0.35 if h < 7 or h >= 17 else 0.08))))
            add_admit = max(0, int(round(add_all * 0.03)))
            add_refer = max(0, int(round(add_all * 0.008)))
            in_flight = max(1, int(round(add_all * (1.35 if 8 <= h <= 11 else 0.9))))
            cum_all += add_all
            cum_er += add_er
            cum_admit += add_admit
            cum_refer += add_refer
            active_all = min(cum_all, in_flight)
            exited_all = max(0, cum_all - active_all)
            home_all = max(0, exited_all - cum_admit - cum_refer)
            cum_opd = max(0, cum_all - cum_er)
            active_opd = min(cum_opd, max(0, int(round(active_all * 0.9))))
            home_opd = max(0, cum_opd - active_opd)
            active_er = min(cum_er, max(0, active_all - active_opd))
            home_er = max(0, cum_er - active_er)
            out[f"{d}T{h:02}"] = {
                "groups": {
                    "all": {
                        "total": cum_all,
                        "nodes": {
                            "home": {"record": home_all},
                            "admit": {"record": cum_admit},
                            "refer": {"record": cum_refer},
                        },
                    },
                    "outpatient": {
                        "total": cum_opd,
                        "nodes": {"home": {"record": home_opd}},
                    },
                    "er": {
                        "total": cum_er,
                        "nodes": {"home": {"record": home_er}},
                    },
                    "admit": {"total": cum_admit, "nodes": {}},
                    "refer": {"total": cum_refer, "nodes": {}},
                }
            }
    return out
