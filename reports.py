"""Provincial aggregate report definitions and wire formats."""

import calendar, csv, io, re, math
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal
import httpx
from pydantic import BaseModel, Field, field_validator, ConfigDict
import instrument
from engine import connect

ROOT = "https://datacenter.plkhealth.go.th/"
OPD = ROOT + "opd-wait/api/data"
GEAR = instrument.SQL.replace(
    "between '2025-10-01' and curdate()", "between :start_date and :end_date"
)
PARAM = re.compile(r":(hospcode|record_date|start_date|end_date|fiscal_year)\b")
NAME = r"^[a-zA-Z_][a-zA-Z_0-9]{0,63}$"


class Column(BaseModel):
    name: str = Field(pattern=NAME)
    kind: Literal["number", "text", "date", "integer"] = "number"
    nullable: bool = False
    required: bool = True

    @field_validator("name")
    @classmethod
    def anonymous(cls, v):
        if re.search(
            r"(^|_)(hn|vn|an|pid|cid|idcard|person_id|dob|birth|phone|address|email|ptname|fullname|firstname|lastname|fname|lname|patient_name|passport|national_id|mobile|staff|password|token|secret)(_|$)",
            v,
            re.I,
        ):
            raise ValueError("identifier")
        return v


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=90)
    icon: str = Field(default="📊", max_length=8)
    order: int = Field(0, ge=0, le=9999)
    enabled: bool = True
    url: str
    delete_url: str = ""
    scope: Literal["opd", "fiscal", "range"] = "range"
    source: Literal["sql", "opd", "instrument"] = "sql"
    sql: str = Field("", max_length=64000)
    columns: list[Column] = Field(default_factory=list, max_length=100)
    wire: Literal["json", "wrapped", "csv"] = "json"
    wrapper: str = Field("rows", pattern=NAME)
    success: str = Field("", pattern=r"^[a-zA-Z0-9_]{0,64}$")
    auth: Literal["none", "bearer", "key"] = "none"
    period: Literal[
        "today", "yesterday", "month", "previous", "fiscal", "fixed", "range"
    ] = "yesterday"
    year: int = Field(2570, ge=2500, le=2700)
    start: date | None = None
    end: date | None = None
    auto: bool = False
    frequency: Literal["daily", "weekly", "monthly"] = "daily"
    clock: str = Field("02:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    weekday: int = Field(0, ge=0, le=6)
    monthday: int = Field(1, ge=1, le=31)
    skip: bool = True

    @field_validator("url", "delete_url")
    @classmethod
    def destination(cls, v, info):
        if not v and info.field_name == "delete_url":
            return ""
        if not v.startswith(ROOT) or not re.fullmatch(
            r"[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*/?", v[len(ROOT) :]
        ):
            raise ValueError("invalid provincial endpoint")
        return v

    def following(self, t):
        h, m = map(int, self.clock.split(":"))
        for i in range(63):
            x = t.replace(hour=h, minute=m, second=0, microsecond=0) + timedelta(days=i)
            if x > t and (
                self.frequency == "daily"
                or self.frequency == "weekly"
                and x.weekday() == self.weekday
                or self.frequency == "monthly"
                and x.day == min(self.monthday, calendar.monthrange(x.year, x.month)[1])
            ):
                return x

    def bounds(self, d, code):
        a = b = d
        if self.period == "yesterday":
            a = b = d - timedelta(days=1)
        if self.period == "month":
            a = d.replace(day=1)
        if self.period == "previous":
            b = d.replace(day=1) - timedelta(days=1)
            a = b.replace(day=1)
        if self.period in ("fixed", "fiscal"):
            year = self.year if self.period == "fixed" else instrument.fiscal(d)
            a = date(year - 544, 10, 1)
            b = min(date(year - 543, 9, 30), d)
        if self.period == "range":
            a, b = self.start, self.end
        if not a or not b or not a <= b <= d:
            raise ValueError("period")
        return dict(
            hospcode=code,
            start_date=a,
            end_date=b,
            record_date=b,
            fiscal_year=instrument.fiscal(b),
        )

    def deletion(self, args, opd):
        p = {"hospcode": args["hospcode"]}
        if (
            not self.delete_url
            or not re.fullmatch(r"\d{5}", p["hospcode"] or "")
            or p["hospcode"] == "00000"
        ):
            raise ValueError
        if self.scope == "fiscal":
            if self.period not in ("fixed", "fiscal"):
                raise ValueError
            p["fiscal_year"] = args["fiscal_year"]
        else:
            p.update(date_from=str(args["start_date"]), date_to=str(args["end_date"]))
            if self.scope == "opd":
                if not re.fullmatch(r"\d{2}", opd):
                    raise ValueError
                p["opd_code"] = opd
        for url, scope in [(OPD, "opd"), (instrument.URL, "fiscal")]:
            if self.delete_url.rstrip("/").lower() == url and self.scope != scope:
                raise ValueError
        return p


def statement(sql, *, aggregate=True):
    clean = re.sub(r"-- [^\r\n]*", "", sql).strip()
    if (
        not re.match(r"(select|with)\s", clean, re.I)
        or re.search(
            r"[;@#\\\x00]|/\*|--|\b(insert|update|delete|drop|alter|create|call|execute|into|outfile|dumpfile|load_file|sleep|benchmark|get_lock|release_lock|set|grant|revoke|truncate|lock|procedure|information_schema|performance_schema|mysql|sys)\b",
            clean,
            re.I,
        )
        or re.search(r":[a-z_]", PARAM.sub("?", clean), re.I)
    ):
        raise ValueError("SELECT")
    if aggregate and not re.search(r"\b(count|sum|avg|min|max)\s*\(", clean, re.I):
        raise ValueError("aggregate")
    if re.search(
        r"['\"]\s*:(hospcode|record_date|start_date|end_date|fiscal_year)\b",
        clean,
        re.I,
    ):
        raise ValueError("unquoted variables only")
    return PARAM.sub(r"%(\1)s", clean.replace("%", "%%"))


def read(cfg, sql, args):
    with connect(cfg) as db, db.cursor() as c:
        c.execute("SET SESSION max_statement_time=75")
        c.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        c.execute(statement(sql), args)
        data = c.fetchmany(5001)
        if not data or len(data) > 5000:
            raise ValueError("rows")
        return data


def validate(data, columns, code):
    if not data:
        raise ValueError
    if not columns:
        columns = [
            Column(
                name=k,
                kind="number"
                if isinstance(v, (int, float, Decimal))
                else "date"
                if isinstance(v, date)
                else "text",
                nullable=any(r[k] is None for r in data),
            )
            for k in data[0]
            for v in [next((r[k] for r in data if r[k] is not None), None)]
        ]
    fields = {c.name: c for c in columns}
    if len(fields) != len(columns) or not any(
        c.kind in ("number", "integer") for c in columns
    ):
        raise ValueError
    rows = []
    for row in data:
        if set(row) - fields.keys() or any(
            c.required and c.name not in row for c in columns
        ):
            raise ValueError
        item = {}
        for k, v in row.items():
            f = fields[k]
            if k.lower() == "hospcode" and str(v) != code:
                raise ValueError
            if v is None:
                if not f.nullable:
                    raise ValueError
            elif f.kind == "date":
                v = date.fromisoformat(str(v)).isoformat()
            elif f.kind == "text":
                if (
                    not isinstance(v, str)
                    or len(v) > 120
                    or re.search(r"\d{9}|@|^[=+]", v)
                ):
                    raise ValueError
            elif (
                not isinstance(v, (float, int, Decimal))
                or not math.isfinite(v)
                or f.kind == "integer"
                and int(v) != v
            ):
                raise ValueError
            elif isinstance(v, Decimal):
                v = float(v)
            item[k] = v
        rows.append(item)
    return rows, columns


def post(r, rows, headers):
    kwargs = {}
    if r.wire == "csv":
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        kwargs["content"] = buf.getvalue().encode()
        headers["Content-Type"] = "text/csv"
    else:
        kwargs["json"] = rows if r.wire == "json" else {r.wrapper: rows}
    return httpx.post(
        r.url, headers=headers, timeout=30, follow_redirects=False, **kwargs
    )


def accepted(res, key, n):
    try:
        x = res.json()
        return (
            200 <= res.status_code < 300
            and isinstance(x, dict)
            and x.get(key) is True
            and (n is None or x.get("saved", n) == n)
            and not x.get("error")
            and x.get("success") is not False
            and not x.get("rejected")
            and not x.get("errors")
            and x.get("ok") is not False
        )
    except ValueError:
        return False
