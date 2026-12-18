import hashlib
import os
import random
import re
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pymysql
from pydantic import BaseModel, Field, model_validator

env = os.getenv
TZ = ZoneInfo("Asia/Bangkok")


def now():
    return datetime.now(TZ)


def today():
    return now().date()


def stamp():
    return now().isoformat(timespec="seconds")


def days(a, b):
    for n in range((b - a).days + 1):
        yield a + timedelta(days=n)


DEMO = env("DATA_MODE", "demo") == "demo"
GROUPS = [k + str(i) for k in "AW" for i in range(1, 5)]
KEYS = ["screen", "doctor", "drug"]
SQL = Path("sql")


def sql_parts():
    chunks = re.split(
        r"^-- section: (\w+)\n", (SQL / "xe4.sql").read_text("utf8"), flags=re.MULTILINE
    )
    return dict(zip(chunks[1::2], chunks[2::2]))


def query(parts):
    if set(parts) == {"sql"}:
        return parts["sql"].rstrip() + "\n"
    return "".join(parts[k].rstrip() + "\n" for k in sql_parts())


def version(parts):
    return hashlib.sha256(query(parts).encode()).hexdigest()[:12]


def check_query(parts):
    if set(parts) not in (set(sql_parts()), {"sql"}) or any(
        not v.strip() for v in parts.values()
    ):
        raise ValueError
    sql = query(parts)
    text = re.sub(r"-- [^\n]*", "", sql)
    if len(sql.encode()) > 48000 or not re.match(r"\s*WITH\s", text, re.IGNORECASE):
        raise ValueError
    if re.search(
        r"[;@#\\\x00]|/\*|--|\b(insert|update|delete|replace|drop|alter|create|call|execute|into|outfile|dumpfile|load_file|sleep|benchmark|get_lock|release_lock|set|grant|revoke|truncate|lock|procedure|union|information_schema|performance_schema|mysql|sys)\b",
        sql.replace("-- ", ""),
        re.IGNORECASE,
    ):
        raise ValueError
    for key in ("day", "deps"):
        marker = "%(" + key + ")s"
        if text.count(marker) != 1:
            raise ValueError
        text = text.replace(marker, "?")
    if "%" in text:
        raise ValueError


SEND_KSK = set(
    "004 017 019 023 043 048 049 055 059 062 063 075 085 086 060 030 058 034 018 002 022 074 080 081 036 014".split()
)
LOCAL_KSK = set("051 073 057 042 016 021 079 025 020 024 011 047".split())


class Department(BaseModel):
    room: str = ""
    show: bool = True
    submit: bool = True
    source: str = Field(pattern=r"^[0-9A-Za-z_-]{1,12}$")
    code: str = Field(pattern=r"^[0-9]{2}$")
    name: str = Field(min_length=1, max_length=150)


class Schedule(BaseModel):
    minutes: int = Field(ge=0, le=1440)
    at: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class Settings(BaseModel):
    _parts: dict | None = None
    hospital: str = Field(
        default=env("HOSP_NAME", "โรงพยาบาลวังทอง"), min_length=1, max_length=100
    )
    code: str = Field(
        default="00000" if DEMO else env("HOSP_CODE", ""), pattern=r"^([0-9]{5})?$"
    )
    departments: list[Department] = (
        [
            Department(source=c, code=c, name=n)
            for c, n in zip(
                ["01", "02", "03", "04"],
                ["ตรวจโรคทั่วไป", "อายุรกรรม", "กุมารเวชกรรม", "ศัลยกรรม"],
            )
        ]
        if DEMO
        else []
    )
    goals: tuple[int, int, int] = (15, 45, 20)
    total_goal: int = Field(default=120, ge=1, le=1440)
    refresh: Schedule = Schedule(minutes=15, at="00:30")
    send: Schedule = Schedule(minutes=0, at="02:00")
    auto: bool = False
    model_config = {"extra": "forbid"}

    @model_validator(mode="after")
    def check(self):
        for k in ["source"]:
            if len({getattr(x, k) for x in self.departments}) != len(self.departments):
                raise ValueError("duplicate")
        if any(
            x.submit
            and (
                x.code == "12"
                or x.source
                in {
                    "051",
                    "073",
                    "011",
                    "047",
                    "024",
                    "046",
                    "029",
                    "076",
                    "006",
                    "027",
                    "031",
                    "044",
                }
                or "087" <= x.source <= "113"
            )
            for x in self.departments
        ):
            raise ValueError("excluded")
        if not all(0 < x <= 1440 for x in self.goals):
            raise ValueError("goals")
        return self


def mapping(s):
    return [
        s.code,
        [x.model_dump() for x in s.departments],
        version(s._parts or sql_parts()),
    ]


def sample(day, s):
    rng = random.Random(day.toordinal())
    for j, d in enumerate(s.departments):
        for i in range(rng.randint(50, 175)):
            yield dict(
                dept=d.source,
                registered=datetime.combine(day, datetime.min.time()).replace(
                    hour=rng.choice([8, 9, 10, 11, 12, 13, 14])
                ),
                appointed=rng.randrange(2),
                investigated=rng.randrange(2),
                admitted=i % 45 == 0,
                delivery=i % 18 == 0,
                screen=rng.randint(4, 18) + j,
                doctor=rng.randint(10, 60) + j * 6 + day.day % 8,
                drug=rng.randint(3, 25) + j,
                elapsed_sec=60 * (45 + (i * 7 + j * 9 + day.day) % 130),
            )


class Connection(BaseModel):
    host: str = Field(min_length=1, max_length=253, pattern=r"^[A-Za-z0-9.:_-]+$")
    port: int = Field(ge=1, le=65535)
    database: str = Field(min_length=1, max_length=128)
    user: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=512)


def connect(cfg):
    return pymysql.connect(
        **cfg.model_dump(),
        charset="utf8mb4",
        connect_timeout=6,
        read_timeout=90,
        cursorclass=pymysql.cursors.DictCursor,
    )


def registry(cfg, parts=None):
    with connect(cfg) as db, db.cursor() as c:
        c.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        c.execute(
            "SELECT k.depcode AS source, k.department AS room,k.spclty AS code,sp.name FROM kskdepartment k JOIN spclty sp ON sp.spclty=k.spclty WHERE k.spclty REGEXP '^[0-9]{2}$' ORDER BY k.depcode"
        )
        result = [
            Department(
                **r,
                show=r["source"] in SEND_KSK | LOCAL_KSK,
                submit=r["source"] in SEND_KSK
                and r["code"] in {"01", "02", "04", "05", "08", "09", "11", "13", "22"},
            )
            for r in c.fetchall()
            if r["name"] and r["room"]
        ]
        c.execute(
            "EXPLAIN " + query(parts or sql_parts()),
            dict(day=today(), deps=("062",)),
        )
        if not result:
            raise ValueError("empty registry")
        return result


def source(day, s, cfg=None):
    if DEMO:
        rows = list(sample(day, s))
        return rows, dict(Counter(r["dept"] for r in rows if not r["admitted"]))
    deps = tuple(d.source for d in s.departments if d.show or d.submit)
    if not deps or not cfg:
        raise ValueError("unconfigured")
    with connect(cfg) as db, db.cursor() as c:
        c.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        args = dict(day=day, deps=deps)
        c.execute("SET SESSION max_statement_time=75")
        c.execute(query(s._parts or sql_parts()), args)
        if [col[0] for col in c.description] != [
            "dept",
            "spclty_code",
            "registered",
            "elapsed_sec",
            "appointed",
            "investigated",
            "admitted",
            "delivery",
            "screen",
            "doctor",
            "drug",
        ]:
            raise ValueError("output columns")
        rows = c.fetchall()
        c.execute(
            """SELECT main_dep AS dept,COUNT(DISTINCT vn) AS total FROM ovst
        WHERE vstdate=%(day)s AND main_dep IN %(deps)s AND COALESCE(TRIM(an),'')=''
        AND (COALESCE(ovstist,'') <> '08' OR main_dep='073') GROUP BY main_dep""",
            args,
        )
        return rows, {str(x["dept"]): int(x["total"]) for x in c.fetchall()}


def aggregate(day, s, rows, reference):
    stats = {
        (d.source, g): dict(
            source=d.source,
            room=d.room or d.name,
            show=d.show,
            submit=d.submit,
            code=d.code,
            name=d.name,
            group=g,
            count=0,
            elapsed_sum=0,
            elapsed_bins={},
            total=[0] * 3,
            n=[0] * 3,
        )
        for d in s.departments
        if d.show or d.submit
        for g in GROUPS
    }
    issues = Counter()
    counts = Counter()
    warnings = Counter()
    rooms = {d.source: d for d in s.departments if d.show or d.submit}
    for r in rows:
        dept = str(r["dept"])
        if dept not in rooms or r["admitted"] == 1:
            continue
        if r.get("spclty_code", rooms[dept].code) != rooms[dept].code:
            raise ValueError("registry changed")
        t = r["registered"]
        if (
            not isinstance(t, datetime)
            or t.date() != day
            or any(
                r[k] not in (0, 1)
                for k in ["appointed", "investigated", "admitted", "delivery"]
            )
        ):
            issues["ข้อมูลจัดกลุ่มไม่ครบ"] += 1
            continue
        g = ("A" if r["appointed"] else "W") + str(
            1 + (t.hour >= 12) + 2 * int(r["investigated"])
        )
        a = stats[dept, g]
        a["count"] += 1
        counts[dept] += 1
        elapsed = r.get("elapsed_sec")
        if elapsed is not None and elapsed >= 0:
            # Whole-minute targets: 120m01s must not pass a 120-minute target.
            bucket = str((int(elapsed) + 59) // 60)
            a["elapsed_bins"][bucket] = a["elapsed_bins"].get(bucket, 0) + 1
            a["elapsed_sum"] += int(elapsed)
        for i, k in enumerate(KEYS):
            value = 0 if i == 2 and r["delivery"] else r[k]
            if value is None or value < 0:
                warnings[k + (" ไม่มีเวลา" if value is None else " เวลาผิดปกติ")] += 1
                continue
            a["total"][i] += float(value)
            a["n"][i] += 1
    for d in s.departments:
        if (d.show or d.submit) and counts[d.source] != reference.get(d.source, 0):
            issues["ยอดไม่ตรง " + d.code] += 1
    if not sum(counts.values()):
        issues["ไม่พบผู้รับบริการ"] += 1
    return dict(
        warnings=dict(warnings),
        stats=list(stats.values()),
        issues=dict(issues),
        mapping=mapping(s),
        time=stamp(),
    )


def merged_stats(data):
    merged = {}
    for r in data["stats"]:
        if not r.get("submit", True) or r["code"] == "12":
            continue
        key = (r["code"], r["group"])
        dest = merged.setdefault(
            key,
            dict(
                code=r["code"],
                name=r["name"],
                group=r["group"],
                count=0,
                total=[0] * 3,
                n=[0] * 3,
            ),
        )
        dest["count"] += r["count"]
        for i in range(3):
            dest["total"][i] += r["total"][i]
            dest["n"][i] += r["n"][i]
    return [merged[k] for k in sorted(merged)]


def payload(day, s, data):
    return [
        dict(
            hospcode=s.code,
            opd_code=a["code"],
            opd_name=a["name"],
            record_date=str(day),
            patient_group=a["group"],
            patient_count=a["count"],
            **{
                "avg_wait_" + k: int(a["total"][i] / a["n"][i] + 0.5)
                if a["n"][i]
                else None
                for i, k in enumerate(KEYS)
            },
        )
        for a in merged_stats(data)
    ]
