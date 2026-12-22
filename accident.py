import reports

"""Road accident campaign. Only aggregate counters leave this module for logging."""
from datetime import date, datetime, timedelta
from pathlib import Path
from collections import Counter
from decimal import Decimal
import hashlib, json, re
import httpx
from pydantic import BaseModel, Field, SecretStr
from engine import connect

BASE = "https://accident.plkhealth.go.th/api/"
SQL = (
    Path(__file__)
    .with_name("sql")
    .joinpath("accident.sql")
    .read_text(encoding="utf-8-sig")
    .strip()
)
START = date(2026, 12, 22)
FIELDS = "hoscode hosname hn cid patient_name vn visit_date visit_time sex age house_no moo road tumbon amphoe changwat cc triage status pdx ext_dx dx_list source alcohol".split()
REQUIRED = "hoscode cid patient_name visit_date visit_time source".split()


class Plan(BaseModel):
    start: date = START
    end: date | None = None
    minute: int = Field(default=0, ge=0, le=59)
    auto: bool = False
    token: SecretStr = SecretStr("")
    clear: bool = False

    def following(self, t):
        slot = t.replace(minute=self.minute, second=0, microsecond=0)
        if slot <= t:
            slot += timedelta(hours=1)
        if slot.date() < self.start:
            slot = slot.replace(
                year=self.start.year, month=self.start.month, day=self.start.day, hour=0
            )
        if self.end and slot.date() > self.end:
            return None
        return slot.isoformat()


class SourceError(Exception):
    pass


def statement(sql):
    cmd = reports.statement(sql, aggregate=False)
    if not all("%(" + p + ")s" in cmd for p in ("start_date", "end_date")):
        raise ValueError()
    return cmd


def read(cfg, code, start, end, sql=SQL):
    cmd = statement(sql)
    with connect(cfg) as db, db.cursor() as cur:
        cur.execute("SET SESSION max_statement_time=75")
        cur.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        cur.execute("SELECT hospitalcode AS code FROM opdconfig LIMIT 1")
        if str((cur.fetchone() or {}).get("code", "")).strip() != code:
            raise SourceError()
        cur.execute(cmd, dict(start_date=start, end_date=end, hospcode=code))
        names = [col[0] for col in cur.description]
        if sorted(names) != sorted(FIELDS):
            raise SourceError()
        result = prepare(cur.fetchall(), code)
        if any(
            not start <= date.fromisoformat(r["visit_date"]) <= end for r in result[0]
        ):
            raise SourceError()
        return result


def prepare(records, code):
    rows = []
    missing = Counter()
    counts = Counter()
    unique = set()
    for raw in records:
        if set(raw) != set(FIELDS) or str(raw["hoscode"]).strip() != code:
            raise SourceError()
        row = {}
        for k in FIELDS:
            v = raw[k]
            if isinstance(v, str):
                v = v.strip() or None
            if v is not None and k in ("hoscode", "cid", "hn", "vn"):
                v = str(v).strip()
            if isinstance(v, Decimal):
                v = int(v)
            row[k] = v
        invalid = [k for k in REQUIRED if not row[k]]
        if invalid:
            missing.update(invalid)
            continue
        if row["source"] != "auto":
            raise SourceError()
        date.fromisoformat(row["visit_date"])
        datetime.strptime(row["visit_time"], "%H:%M:%S")
        rows.append(row)
        unique.add((code, row["cid"], row["visit_date"]))
        counts[row["visit_date"]] += 1
    rows.sort(
        key=lambda row: (
            row["visit_date"],
            row["visit_time"],
            row["vn"] or "",
            json.dumps(row, sort_keys=True),
        )
    )
    summary = dict(
        total=len(records),
        ready=len(rows),
        invalid=len(records) - len(rows),
        missing=dict(missing),
        overlap=len(rows) - len(unique),
        dates=dict(sorted(counts.items())),
    )
    digest = hashlib.sha256(
        json.dumps([summary, rows], sort_keys=True).encode()
    ).hexdigest()
    return rows, summary, digest


def transmit(rows, summary, code, name, token):
    if not token or not re.fullmatch(r"[0-9]{5}", code) or code == "00000":
        raise SourceError()
    errors = Counter()
    count = 0
    unknown = 0
    denied = False
    sync = None
    with httpx.Client(timeout=20, follow_redirects=False) as client:
        headers = {"Content-Type": "application/json; charset=utf-8"}
        for row in rows:
            try:
                status = client.post(
                    BASE + "patient",
                    json=row,
                    headers={**headers, "Authorization": "Bearer " + token},
                ).status_code
            except httpx.HTTPError:
                unknown += 1
                continue
            if status == 201:
                count += 1
            else:
                errors[str(status)] += 1
                if status == 401:
                    denied = True
                    break
        if not denied:
            try:
                sync = client.post(
                    BASE + "sync-log",
                    json={"hoscode": code, "hosname": name, "num_pt_case": count},
                    headers=headers,
                ).status_code
            except httpx.HTTPError:
                sync = 0
    status = (
        "unauthorized"
        if denied
        else "unknown"
        if unknown or not sync or not 200 <= sync < 300
        else "partial"
        if errors or summary["invalid"]
        else "ok"
    )
    return status, dict(
        saved=count,
        errors=dict(errors),
        unknown=unknown,
        not_attempted=len(rows) - count - unknown - sum(errors.values()),
        sync=sync,
    )
