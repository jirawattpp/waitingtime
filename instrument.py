"""Fiscal-year instrument submissions. Only aggregate rows leave the HIS."""

import calendar
import csv
import io
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, Field

from engine import connect

URL = "https://datacenter.plkhealth.go.th/instrument/api/data"
FIELDS = (
    "hospcode",
    "fiscal_year",
    "billcode",
    "fund",
    "person_count",
    "visit_count",
    "qty",
    "amount",
)
SQL = Path("sql/instrument.sql").read_text(encoding="utf-8-sig")
CODES = set(
    "8307 8607 8608 8701 8703 8704 8705 8706 8707 8708 8709 8710 8711 8901 8902".split()
)
FUNDS = {"OFC", "LGO", "UCS", "DIS", "SSS", "OTHER"}


def fiscal(d):
    return d.year + 543 + (d.month >= 10)


def params(year, d):
    if not 2569 <= year <= fiscal(d):
        raise ValueError("year")
    return dict(
        year=year,
        start=date(year - 544, 10, 1),
        stop=min(date(year - 543, 10, 1), d + timedelta(days=1)),
    )


def query(year, d):
    args = params(year, d)
    period = "between '2025-10-01' and curdate()"
    if SQL.count(period) != 2:
        raise ValueError("unexpected fiscal filter")
    return SQL.replace(
        period, f"between '{args['start']}' and '{args['stop'] - timedelta(days=1)}'"
    )


def read(cfg, year, d):
    with connect(cfg) as db, db.cursor() as c:
        c.execute("SET SESSION max_statement_time=75")
        c.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        c.execute(query(year, d))
        return c.fetchall()


def validate(records, year, code):
    errors = set()
    rows = []
    keys = set()
    details = set()
    for record in records:
        r = {k: record[k] for k in FIELDS}
        r["fiscal_year"] = int(r["fiscal_year"])
        if (
            str(r["hospcode"]).strip() != code
            or len(code) != 5
            or not code.isdigit()
            or code == "00000"
            or r["fiscal_year"] != year
        ):
            errors.add("ตรวจรหัสโรงพยาบาลใน opdconfig และปีงบประมาณ")
        r["hospcode"] = code
        b, f = r["billcode"], r["fund"]
        if b not in CODES | {"ALL"} or f not in FUNDS | {"ALL"} or (b, f) in keys:
            errors.add("รหัสอุปกรณ์หรือสิทธิไม่ถูกต้อง หรือพบแถวซ้ำ")
        if b != "ALL" and f != "ALL":
            details.add((b, f))
        keys.add((b, f))
        qty = Decimal(str(r["qty"] or 0))
        amount = Decimal(str(r["amount"] or 0))
        if (
            qty <= 0
            or qty != int(qty)
            or amount < 0
            or min(r["person_count"], r["visit_count"]) <= 0
        ):
            errors.add("ตรวจแถวที่จำนวนเป็นศูนย์ ติดลบ หรือจำนวนชิ้นไม่เต็มหน่วย")
        r["qty"] = int(qty) if qty == int(qty) else str(qty)
        r["amount"] = format(amount, ".2f")
        rows.append(r)
    required = (
        {("ALL", "ALL")}
        | {(b, "ALL") for b, _ in details}
        | {("ALL", f) for _, f in details}
    )
    if not details or keys != required | details:
        errors.add("ไม่มีรายการ หรือแถวรวม ALL ไม่ครบ")
    return rows, sorted(errors)


def encode(rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("utf8")


class DeliverySchedule(BaseModel):
    enabled: bool = False
    frequency: Literal["weekly", "monthly"] = "weekly"
    weekday: int = Field(default=0, ge=0, le=6)
    monthday: int = Field(default=1, ge=1, le=31)
    at: str = Field(default="02:30", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")

    def following(self, t):
        hour, minute = map(int, self.at.split(":"))
        target = t.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if self.frequency == "weekly":
            target += timedelta(days=(self.weekday - t.weekday()) % 7)
            return target if target > t else target + timedelta(days=7)

        def in_month(d):
            return d.replace(
                day=min(self.monthday, calendar.monthrange(d.year, d.month)[1])
            )

        first = in_month(target)
        if first > t:
            return first
        return in_month(target.replace(day=1) + timedelta(days=32))
