import accident
import his_connect
from fastapi import BackgroundTasks
from pathlib import Path
import reports
import base64
import instrument
from flow import snapshot, Diagram, mapped, build_heatmap, demo_hourly_history, FILTERS as FLOW_FILTERS
from cryptography.fernet import Fernet
from pymysql import MySQLError
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from datetime import date, datetime, timedelta

import httpx
from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import (
    JSON,
    URL,
    Column,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    func,
    select,
)

from engine import (
    DEMO,
    Connection,
    registry,
    TZ,
    Settings,
    Schedule,
    aggregate,
    days,
    env,
    mapping,
    sql_parts,
    check_query,
    query,
    version,
    merged_stats,
    now,
    payload,
    source,
    stamp,
    today,
)

password = os.environ["ADMIN_PASSWORD"]
if len(password) < 12:
    raise RuntimeError("ADMIN_PASSWORD minimum 12 chars")
db = create_engine(
    URL.create(
        "mysql+pymysql",
        username="waiting",
        password=env("DB_PASSWORD"),
        host="db",
        database="waiting",
        query={"charset": "utf8mb4"},
    )
    if env("DB_PASSWORD")
    else "sqlite:///" + env("LOCAL_DB", "waiting.db"),
    pool_pre_ping=True,
)
meta = MetaData()


def table(name):
    return Table(
        name,
        meta,
        Column("key", String(40), primary_key=True),
        Column("data", JSON, nullable=False),
    )


settings = table("system_settings")
daily = table("daily_statistics")
flow_hours = table("flow_hours")
logs = Table(
    "audit_logs",
    meta,
    Column("id", Integer, primary_key=True),
    Column("at", String(32)),
    Column("kind", String(30), index=True),
    Column("day", String(10), index=True),
    Column("status", String(30)),
    Column("data", JSON),
)
lock = threading.Lock()
sessions = {}
credential_lock = threading.Lock()


def get(t, key, default=None):
    with db.connect() as c:
        x = c.scalar(select(t.c.data).where(t.c.key == str(key)))
        return default if x is None else x


def put(t, key, data):
    with db.begin() as c:
        c.execute(t.delete().where(t.c.key == str(key)))
        c.execute(t.insert().values(key=str(key), data=data))


def log(kind, status, day="", **data):
    with db.begin() as c:
        return c.execute(
            logs.insert().values(
                at=stamp(), day=str(day), kind=kind, status=status, data=data
            )
        ).inserted_primary_key[0]


def history(*filters, limit=100):
    with db.connect() as c:
        return [
            dict(r)
            for r in c.execute(
                select(logs).where(*filters).order_by(logs.c.id.desc()).limit(limit)
            ).mappings()
        ]


def sending_enabled():
    return not DEMO and env("ALLOW_LIVE") == "yes"


def config():
    saved = get(settings, "config", {})
    if saved.pop("test", False) or not sending_enabled():
        saved["auto"] = False
    s = Settings(**saved)
    s._parts = get(settings, "sql_active")
    return s


@contextmanager
def exclusive():
    if not lock.acquire(False):
        raise HTTPException(409, "มีงานกำลังทำอยู่ โปรดลองใหม่")
    try:
        yield
    finally:
        lock.release()


def cipher():
    key = env("CONFIG_KEY") or password
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest()))


def db_info():
    entry = get(settings, "xe4")
    if entry:
        return {k: v for k, v in entry.items() if k != "secret"}
    return dict(
        host=env("HOSXP_DB_HOST", ""),
        port=int(env("HOSXP_DB_PORT", "3306")),
        database=env("HOSXP_DB_NAME", ""),
        user=env("HOSXP_DB_USER", ""),
    )


def connection():
    entry = get(settings, "xe4")
    if entry:
        return Connection(
            **{k: v for k, v in entry.items() if k != "secret"},
            password=cipher().decrypt(entry["secret"].encode()).decode(),
        )
    return Connection(**db_info(), password=env("HOSXP_DB_PASSWORD", ""))


def connection_form():
    info = db_info()
    return dict(
        port=info["port"],
        database=info["database"],
        user=info["user"],
        has_host=bool(info["host"]),
        has_password=bool(get(settings, "xe4") or env("HOSXP_DB_PASSWORD")),
    )


def calculate(day, s):
    try:
        data = aggregate(day, s, *source(day, s, None if DEMO else connection()))
        put(daily, day, data)
        log(
            "sync",
            "review" if data["issues"] else "ok",
            day,
            issues=data["issues"],
            warnings=data.get("warnings", {}),
            version=data["mapping"][2],
        )
        return True
    except Exception as e:
        log(
            "sync",
            "failed",
            day,
            error=type(e).__name__
            + (
                " " + str(e.args[0])
                if isinstance(e, MySQLError) and e.args and isinstance(e.args[0], int)
                else ""
            ),
        )
        return False


def preview(day, s):
    d = get(daily, day)
    prev = history(
        logs.c.kind == "send",
        logs.c.day == str(day),
        logs.c.status.in_(["ok", "unknown", "pending"]),
        limit=1,
    )
    issues = dict(d["issues"]) if d else {"ไม่มีข้อมูล": 1}
    if d and d["mapping"] != mapping(s):
        issues["ต้องคำนวณใหม่หลังปรับการตั้งค่าหรือ SQL"] = 1
    if not s.code:
        issues["ขาดรหัสโรงพยาบาล"] = 1
    if day >= today():
        issues["ยังไม่ปิดวัน"] = 1
    last = history(logs.c.kind == "sync", logs.c.day == str(day), limit=1)
    if last and last[0]["status"] == "failed":
        issues["ดึงข้อมูลล่าสุดไม่สำเร็จ"] = 1
    rows = payload(day, s, d) if d else []
    if not sum(r["patient_count"] for r in rows):
        issues["ไม่มีผู้รับบริการในกลุ่มส่งจังหวัด"] = 1
    samples = [x["n"] for x in merged_stats(d)] if d else []
    token = hashlib.sha256(
        json.dumps([rows, samples, str(day)], sort_keys=True).encode()
    ).hexdigest()
    return dict(
        rows=rows,
        issues=issues,
        previous=prev,
        samples=samples,
        updated=d.get("time") if d else None,
        warnings=d.get("warnings", {}) if d else {},
        token=token,
        changed=bool(prev and prev[0]["data"]["rows"] != rows),
    )


def confirmed_receipt(response, expected):
    code, _, raw = response.partition(" ")
    if code not in ("200", "201") or expected <= 0:
        return False
    try:
        body = json.loads(raw)
    except ValueError:
        return False
    if not isinstance(body, dict):
        return False
    if set(body) == {"success"}:
        return body["success"] is True
    return (
        body.get("ok") is True
        and type(body.get("saved")) is int
        and body["saved"] == expected
        and body.get("rejected") == []
        and not body.get("error")
        and body.get("success", True) is True
    )


def repair_receipts():
    # Reclassify stored confirmations only. Never post or override manual decisions.
    with db.begin() as c:
        records = c.execute(
            select(logs.c.id, logs.c.data).where(
                logs.c.kind == "send", logs.c.status == "unknown"
            )
        ).all()
        for ident, data in records:
            if not data.get("confirmed_by_admin") and confirmed_receipt(
                data.get("response") or "", len(data.get("rows") or [])
            ):
                c.execute(
                    logs.update()
                    .where(logs.c.id == ident, logs.c.status == "unknown")
                    .values(
                        status="ok",
                        data={**data, "original": "unknown", "verified_at": stamp()},
                    )
                )


def send(day, s, token=None, *, method="manual"):
    p = preview(day, s)
    if token and token != p["token"]:
        raise HTTPException(409, "ข้อมูลเปลี่ยน กรุณาตรวจใหม่")
    if p["issues"] or p["previous"]:
        raise HTTPException(409, "ข้อมูลไม่พร้อม หรือเคยส่งแล้ว")
    r = definition("opd")
    headers = headers_for("opd", r)
    if (
        not r.enabled
        or env("PROVINCE_API_URL", reports.OPD) != reports.OPD
        or not sending_enabled()
        or s.code == "00000"
    ):
        raise HTTPException(403, "live locked")
    idx = log("send", "pending", day, method=method, rows=p["rows"])
    status = "unknown"
    try:
        res = reports.post(r, p["rows"], headers)
        response = (
            str(res.status_code) + " " + res.text[:1500]
            if r.auth == "none"
            else str(res.status_code)
        )
        if 400 <= res.status_code < 500 and res.status_code not in (408, 409):
            status = "failed"
        if receipt(res, r, len(p["rows"])):
            status = "ok"
    except httpx.HTTPError as e:
        response = type(e).__name__
    with db.begin() as c:
        c.execute(
            logs.update()
            .where(logs.c.id == idx)
            .values(
                status=status,
                data=dict(method=method, rows=p["rows"], response=response),
            )
        )
    return status


def due(schedule, last, t):
    if schedule.minutes:
        return not last or t - datetime.fromisoformat(last) >= timedelta(
            minutes=schedule.minutes
        )
    return t.strftime("%H:%M") >= schedule.at and (
        not last or last[:10] != str(t.date())
    )


def tick():
    if lock.locked():
        return
    with exclusive():
        s = config()
        if not DEMO and not s.departments:
            return
        t = now()
        day = t.date()
        clock = get(settings, "clock", {})
        if due(s.refresh, clock.get("refresh"), t):
            calculate(day, s)
            clock["refresh"] = t.isoformat()
        if clock.get("review") != str(day):
            start = min(
                day - timedelta(days=3),
                date.fromisoformat(clock.get("review", str(day))),
            )
            for d in days(
                max(start, day - timedelta(days=31)), day - timedelta(days=1)
            ):
                calculate(d, s)
            clock["review"] = str(day)
        put(settings, "clock", clock)


def public_flow(cached, diagram):
    cached = cached.copy()
    cached.pop("rooms", None)
    locations = cached.pop("locations", None)
    if diagram.get("enabled"):
        if locations is not None:
            cached.update(mapped(locations, diagram))
        else:
            cached.pop("groups", None)
    return dict(diagram={k: v for k, v in diagram.items() if k != "pairs"}, **cached)


def save_flow(day, result):
    captured = datetime.fromisoformat(result["time"]).astimezone(TZ)
    if day != captured.date():
        return
    key = captured.isoformat(timespec="hours")[:13]
    live = dict(day=str(day), failed=False, **result)
    with db.begin() as c:
        c.execute(settings.delete().where(settings.c.key == "flow"))
        c.execute(settings.insert().values(key="flow", data=live))
        if c.scalar(select(flow_hours.c.key).where(flow_hours.c.key == key)) is None:
            diagram = (
                c.scalar(select(settings.c.data).where(settings.c.key == "diagram"))
                or {}
            )
            c.execute(
                flow_hours.insert().values(key=key, data=public_flow(live, diagram))
            )


def refresh_flow():
    day = today()
    s = config()
    if not DEMO and not s.departments:
        return
    try:
        result = snapshot(day, s, None if DEMO else connection())
        save_flow(day, result)
    except Exception as exc:
        old = get(settings, "flow", {})
        put(settings, "flow", {**old, "failed": True})
        log("flow", "failed", day, error=type(exc).__name__)


scheduler = BackgroundScheduler(timezone=TZ)


@asynccontextmanager
async def lifespan(app):
    meta.create_all(db)
    mode = "demo" if DEMO else "xe4"
    if env("DATA_MODE", "demo") != mode or get(settings, "mode", mode) != mode:
        raise RuntimeError("Use a separate volume per mode")
    put(settings, "mode", mode)
    with db.begin() as c:
        c.execute(
            logs.update()
            .where(logs.c.kind == "accident", logs.c.status == "pending")
            .values(status="unknown")
        )
        c.execute(
            logs.update()
            .where(logs.c.kind == "his_connect", logs.c.status == "pending")
            .values(status="failed")
        )
    repair_receipts()
    saved = get(settings, "config", {})
    if "test" in saved or saved.get("auto"):
        cfg = config()
        cfg.auto = False
        put(settings, "config", cfg.model_dump())
    if DEMO and not get(daily, today()):
        for d in days(today() - timedelta(days=29), today()):
            calculate(d, config())
    if DEMO:
        refresh_flow()
    if env("NO_TIMER") != "1":
        scheduler.add_job(
            refresh_flow,
            "cron",
            minute="*/5",
            timezone=TZ,
            max_instances=1,
            coalesce=True,
            next_run_time=now(),
        )
        scheduler.add_job(
            tick,
            "interval",
            seconds=30,
            max_instances=1,
            coalesce=True,
            next_run_time=now(),
        )
        scheduler.add_job(
            instrument_tick,
            "interval",
            seconds=30,
            max_instances=1,
            coalesce=True,
            next_run_time=now(),
        )
        scheduler.add_job(
            accident_tick, "interval", seconds=30, max_instances=1, coalesce=True
        )
        scheduler.add_job(
            his_connect_tick, "interval", seconds=30, max_instances=1, coalesce=True
        )
        scheduler.start()
    yield
    if scheduler.running:
        scheduler.shutdown()


APP_VERSION = json.loads(
    Path(__file__).with_name("version.json").read_text(encoding="utf8")
)["version"]
app = FastAPI(
    version=APP_VERSION,
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


@app.exception_handler(RequestValidationError)
async def invalid(req, exc):
    return JSONResponse({"detail": "ตรวจสอบรูปแบบข้อมูล รหัสแผนก และสิทธิ์ส่งจริง"}, 422)


@app.middleware("http")
async def guard(req, call):
    if req.method == "POST" and req.headers.get("x-wt") != "1":
        return JSONResponse({}, 403)
    r = await call(req)
    r.headers["Cache-Control"] = "no-store"
    r.headers["X-Frame-Options"] = "DENY"
    return r


def signed(req):
    return sessions.get(req.cookies.get("wt"), 0) > time.time()


def admin(request: Request):
    if not signed(request):
        raise HTTPException(401, "กรุณาเข้าสู่ระบบ")


auth = [Depends(admin)]
# Single worker in Compose. Network I/O never holds the dashboard refresh lock.
road_lock = threading.Lock()
road_checks = {}
road_key = "road_campaign"


@contextmanager
def road_exclusive():
    if not road_lock.acquire(False):
        raise HTTPException(409, "กำลังทำงานอุบัติเหตุอยู่")
    try:
        yield
    finally:
        road_lock.release()


def campaign():
    return get(
        settings,
        road_key,
        {
            "start": accident.START.isoformat(),
            "end": None,
            "auto": False,
            "minute": 0,
            "next": None,
        },
    )


def campaign_context():
    c = config()
    return hashlib.sha256(
        json.dumps(
            [c.code, c.hospital, get(settings, "xe4") or db_info()], sort_keys=True
        ).encode()
    ).hexdigest()


def campaign_status():
    x = campaign()
    return dict(
        start=x["start"],
        end=x["end"],
        minute=x["minute"],
        auto=x["auto"],
        next=x.get("next"),
        has_token=bool(x.get("secret")),
        busy=road_lock.locked(),
    )


hc_lock = threading.Lock()
hc_checks = {}
hc_key = "his_connect"
hc_sql_key = "his_connect_sql"


@contextmanager
def hc_exclusive():
    if not hc_lock.acquire(False):
        raise HTTPException(409, "กำลังส่งข้อมูล HIS-Connect")
    try:
        yield
    finally:
        hc_lock.release()


def hc_config():
    saved = get(settings, hc_key, {})
    return dict(
        url=saved.get("url") or his_connect.DEFAULT_URL,
        at=saved.get("at") or "03:00",
        auto=bool(saved.get("auto")),
        api_secret=saved.get("api_secret"),
        secret_secret=saved.get("secret_secret"),
        last_auto_day=saved.get("last_auto_day"),
    )


def hc_sqls():
    saved = get(settings, hc_sql_key, {})
    return {
        k: saved.get(k) or his_connect.DEFAULT_SQLS[k]
        for k in ("visits", "stages", "diag")
    }


def hc_logs():
    return history(logs.c.kind == "his_connect", limit=10)


def hc_prune_logs():
    with db.begin() as c:
        keep = list(
            c.scalars(
                select(logs.c.id)
                .where(logs.c.kind == "his_connect")
                .order_by(logs.c.id.desc())
                .limit(10)
            )
        )
        if keep:
            c.execute(
                logs.delete().where(
                    logs.c.kind == "his_connect", logs.c.id.notin_(keep)
                )
            )


def hc_status():
    plan = hc_config()
    return dict(
        url=plan["url"],
        at=plan["at"],
        auto=plan["auto"],
        has_api_key=bool(plan["api_secret"]),
        has_secret_key=bool(plan["secret_secret"]),
        hospcode=config().code,
        hospital=config().hospital,
        sql=hc_sqls(),
        default_sql=his_connect.DEFAULT_SQLS,
        logs=hc_logs(),
        busy=hc_lock.locked(),
        live=sending_enabled(),
        demo=DEMO,
    )


def hc_fetch(day: date, sqls=None):
    if DEMO:
        raise HTTPException(409, "ต้องเชื่อมต่อฐาน XE4 ก่อนดึงข้อมูล HIS-Connect")
    if day > today():
        raise HTTPException(422, "เลือกวันที่ไม่เกินวันนี้")
    code = config().code
    if code in ("", "00000"):
        raise HTTPException(409, "กรุณาตั้งค่ารหัสโรงพยาบาลในตั้งค่าระบบก่อน")
    try:
        return his_connect.read(connection(), code, day, sqls or hc_sqls())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except Exception:
        raise HTTPException(
            422, "อ่านข้อมูลจาก XE4 ไม่สำเร็จ ตรวจการเชื่อมต่อและ SQL"
        ) from None


def hc_run(plan, day: date, method: str, digest=None):
    meta_info = dict(method=method, visit_date=str(day), url=plan["url"])
    idx = log("his_connect", "pending", day, **meta_info)
    state = "failed"
    try:
        code = config().code
        if (
            not sending_enabled()
            or not plan.get("api_secret")
            or not plan.get("secret_secret")
            or code in ("", "00000")
        ):
            meta_info["reason"] = "ตรวจสิทธิ์ส่งจริง รหัสโรงพยาบาล API Key และ Secret Key"
            return
        api_key = cipher().decrypt(plan["api_secret"].encode()).decode()
        secret_key = cipher().decrypt(plan["secret_secret"].encode()).decode()
        rows, summary, current = hc_fetch(day)
        meta_info.update(summary)
        if digest is not None and digest != current:
            meta_info["reason"] = "ข้อมูลเปลี่ยน กรุณาดึงตรวจสอบใหม่ก่อนส่ง"
            return
        state, result = his_connect.transmit(
            plan["url"], api_key, secret_key, code, rows, APP_VERSION
        )
        meta_info.update(result)
        if state == "rejected" and result.get("http_status") in (401, 403):
            plan = dict(hc_config(), auto=False)
            put(settings, hc_key, plan)
    except HTTPException as exc:
        meta_info["reason"] = exc.detail
    except Exception as exc:
        meta_info["reason"] = f"เกิดข้อผิดพลาด ({type(exc).__name__})"
    finally:
        with db.begin() as c:
            c.execute(
                logs.update()
                .where(logs.c.id == idx)
                .values(status=state, data=meta_info)
            )
        hc_prune_logs()


def hc_manual(plan, day: date, digest: str):
    try:
        hc_run(plan, day, "manual", digest)
    finally:
        hc_lock.release()


def his_connect_tick():
    if not sending_enabled() or hc_lock.locked():
        return
    if not hc_lock.acquire(False):
        return
    try:
        plan = hc_config()
        if not plan["auto"]:
            return
        t = now()
        today_str = str(t.date())
        if t.strftime("%H:%M") < plan["at"] or plan.get("last_auto_day") == today_str:
            return
        updated = dict(plan, last_auto_day=today_str)
        put(settings, hc_key, updated)
        hc_run(updated, t.date() - timedelta(days=1), "auto")
    finally:
        hc_lock.release()


@app.get("/api/his-connect", dependencies=auth)
def his_connect_info():
    return hc_status()


@app.post("/api/his-connect/settings", dependencies=auth)
def his_connect_settings(body: dict):
    with hc_exclusive():
        plan = hc_config()
        if body.get("clear"):
            cleared = dict(
                plan,
                auto=False,
                api_secret=None,
                secret_secret=None,
                last_auto_day=None,
            )
            put(settings, hc_key, cleared)
            hc_checks.clear()
            log("his_connect_cfg", "updated", clear=True)
            return hc_status()
        try:
            url = his_connect.validate_url(str(body.get("url") or plan["url"]))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        at = str(body.get("at") or plan["at"]).strip()
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
            raise HTTPException(422, "กรอกเวลาในรูปแบบ HH:MM (00:00–23:59)")
        origin_changed = his_connect.url_origin(url) != his_connect.url_origin(plan["url"])
        api_secret = None if origin_changed else plan["api_secret"]
        secret_secret = None if origin_changed else plan["secret_secret"]
        for field, label in (("api_key", "API Key"), ("secret_key", "Secret Key")):
            raw_val = body.get(field, "")
            if raw_val is None:
                raw_val = ""
            if not isinstance(raw_val, str):
                raise HTTPException(422, f"รูปแบบ {label} ไม่ถูกต้อง")
            val = raw_val.strip()
            if not val:
                continue
            if (
                val == "****"
                or any(ch.isspace() for ch in val)
                or not val.isascii()
                or not val.isprintable()
                or len(val) > 512
            ):
                raise HTTPException(422, f"รูปแบบ {label} ไม่ถูกต้อง")
            enc = cipher().encrypt(val.encode()).decode()
            if field == "api_key":
                api_secret = enc
            else:
                secret_secret = enc
        auto = False if (origin_changed and not (api_secret and secret_secret)) else bool(body.get("auto"))
        if auto:
            code = config().code
            if (
                not sending_enabled()
                or not api_secret
                or not secret_secret
                or code in ("", "00000")
            ):
                raise HTTPException(
                    409,
                    "ตรวจสิทธิ์ส่งจริง รหัสโรงพยาบาล และบันทึก API Key / Secret Key ก่อนเปิดส่งอัตโนมัติ",
                )
        updated = dict(
            url=url,
            at=at,
            auto=auto,
            api_secret=api_secret,
            secret_secret=secret_secret,
            last_auto_day=plan.get("last_auto_day"),
        )
        put(settings, hc_key, updated)
        hc_checks.clear()
        log("his_connect_cfg", "updated", url=url, at=at, auto=auto)
        return hc_status()


@app.post("/api/his-connect/sql", dependencies=auth)
def his_connect_sql(body: dict):
    with hc_exclusive():
        cleaned = {}
        for k in ("visits", "stages", "diag"):
            val = str(body.get(k) or "").strip()
            if len(val) > 64000:
                raise HTTPException(422, f"SQL {k} ยาวเกินกำหนด")
            try:
                his_connect.check_sql(val)
            except ValueError as exc:
                raise HTTPException(422, f"SQL ({k}): {exc}") from None
            cleaned[k] = val
        plan = dict(hc_config(), auto=False)
        with db.begin() as c:
            c.execute(settings.delete().where(settings.c.key == hc_sql_key))
            c.execute(settings.insert().values(key=hc_sql_key, data=cleaned))
            c.execute(settings.delete().where(settings.c.key == hc_key))
            c.execute(settings.insert().values(key=hc_key, data=plan))
        hc_checks.clear()
        log("his_connect_sql", "updated")
        return "บันทึก SQL HIS-Connect ทั้ง 3 ชุดแล้ว · พักส่งอัตโนมัติ"


@app.post("/api/his-connect/preview", dependencies=auth)
def his_connect_preview(request: Request, day: date):
    with hc_exclusive():
        key = request.cookies["wt"]
        hc_checks.pop(key, None)
        rows, summary, digest = hc_fetch(day)
        token = secrets.token_hex(24)
        hc_checks[key] = (token, day, digest, time.time() + 900)
        return dict(**summary, day=str(day), token=token)


@app.post("/api/his-connect/send", dependencies=auth)
def his_connect_send(request: Request, body: dict, tasks: BackgroundTasks):
    if not hc_lock.acquire(False):
        raise HTTPException(409, "กำลังส่งข้อมูล HIS-Connect")
    try:
        plan = hc_config()
        code = config().code
        if (
            not sending_enabled()
            or not plan.get("api_secret")
            or not plan.get("secret_secret")
            or code in ("", "00000")
        ):
            raise HTTPException(
                409, "บันทึก API Key / Secret Key และตรวจสิทธิ์ส่งจริงก่อน"
            )
        checked = hc_checks.pop(request.cookies["wt"], None)
        if not checked or checked[0] != body.get("token") or checked[3] < time.time():
            raise HTTPException(409, "กรุณาดึงข้อมูลตรวจสอบใหม่ก่อนส่ง")
        tasks.add_task(hc_manual, plan, checked[1], checked[2])
        return {"started": True}
    except Exception:
        hc_lock.release()
        raise


@app.get("/api/accident", dependencies=auth)
def accident_info():
    return dict(
        **campaign_status(),
        sql=get(settings, "road_sql", accident.SQL),
        fields=accident.FIELDS,
        required=accident.REQUIRED,
        logs=history(logs.c.kind == "accident", limit=100),
    )


@app.post("/api/accident/settings", dependencies=auth)
def accident_settings(plan: accident.Plan):
    with exclusive(), road_exclusive():
        if plan.end and plan.end < plan.start:
            raise HTTPException(422, "วันสิ้นสุดต้องไม่ก่อนวันเริ่ม")
        old = campaign()
        token = plan.token.get_secret_value().strip()
        if token.lower().startswith("bearer "):
            token = token[7:].strip()
        if token and (
            not token.isascii()
            or not token.isprintable()
            or " " in token
            or len(token) > 8192
            or token == "****"
        ):
            raise HTTPException(422, "ตรวจรูปแบบ Token")
        secret = old.get("secret")
        if plan.clear:
            secret = None
        elif token:
            secret = cipher().encrypt(token.encode()).decode()
        schedule = plan.model_dump(mode="json", exclude={"token", "clear"})
        next_run = plan.following(now()) if plan.auto else None
        if plan.auto and (
            not sending_enabled()
            or not secret
            or config().code in ("", "00000")
            or not next_run
        ):
            raise HTTPException(409, "ตรวจ Token รหัส รพ. ช่วงวันที่ และสิทธิ์ส่งจริง")
        put(
            settings,
            road_key,
            dict(**schedule, secret=secret, next=next_run, context=campaign_context()),
        )
        road_checks.clear()
        log("accident_settings", "updated", **schedule)
        return {**campaign_status(), "busy": False}


@app.post("/api/accident/sql", dependencies=auth)
def road_sql(
    sql: str = Body(embed=True, max_length=64000), base: str = Body(embed=True)
):
    with exclusive(), road_exclusive():
        if base != get(settings, "road_sql", accident.SQL):
            raise HTTPException(409, "SQL เปลี่ยนแล้ว โหลดใหม่")
        road_fetch(today(), today(), sql)
        put(settings, road_key, dict(campaign(), auto=False, next=None))
        put(settings, "road_sql", sql)
        road_checks.clear()
        log("road_sql", "updated")
        return "ตรวจครบ 24 คอลัมน์และบันทึกแล้ว · พักส่งอัตโนมัติ"


def road_fetch(start, end, sql=None):
    if DEMO:
        raise HTTPException(409, "ต้องเชื่อมต่อ XE4 ก่อน")
    if start > end or end > today():
        raise HTTPException(422, "ตรวจช่วงวันที่ ต้องไม่เกินวันนี้")
    cfg = config()
    if cfg.code in ("", "00000"):
        raise HTTPException(409, "ตรวจรหัสโรงพยาบาล")
    try:
        return accident.read(
            connection(),
            cfg.code,
            start,
            end,
            sql if sql is not None else get(settings, "road_sql", accident.SQL),
        )
    except accident.SourceError:
        raise HTTPException(409, "ตรวจรหัส รพ. ใน opdconfig และฟิลด์จาก SQL") from None
    except Exception:
        raise HTTPException(422, "อ่านข้อมูลอุบัติเหตุไม่ได้ ตรวจการเชื่อมต่อและสิทธิ์ XE4") from None


@app.post("/api/accident/preview", dependencies=auth)
def accident_preview(request: Request, start: date, end: date):
    with road_exclusive():
        key = request.cookies["wt"]
        road_checks.pop(key, None)
        _, summary, digest = road_fetch(start, end)
        token = secrets.token_hex(24)
        road_checks[key] = (
            token,
            start,
            end,
            campaign_context(),
            digest,
            time.time() + 900,
        )
        return dict(**summary, token=token)


def road_run(plan, start, end, method, digest=None):
    meta_info = dict(method=method, start=str(start), end=str(end))
    idx = log("accident", "pending", end, **meta_info)
    state = "failed"
    try:
        cfg = config()
        if (
            not sending_enabled()
            or not plan.get("secret")
            or plan.get("context") != campaign_context()
        ):
            meta_info["reason"] = "ตรวจ Token และการตั้งค่าโรงพยาบาล"
            return
        token = cipher().decrypt(plan["secret"].encode()).decode()
        rows, summary, current = road_fetch(start, end)
        meta_info.update(summary)
        if digest is not None and digest != current:
            meta_info["reason"] = "ข้อมูลเปลี่ยน กรุณาดึงใหม่ก่อนส่ง"
            return
        state = "unknown"
        state, result = accident.transmit(rows, summary, cfg.code, cfg.hospital, token)
        meta_info.update(result)
        if state == "unauthorized":
            plan.update(auto=False, next=None)
            put(settings, road_key, plan)
    except Exception:
        meta_info["reason"] = (
            "ตรวจการเชื่อมต่อ XE4 และ Token"
            if state == "failed"
            else "ตรวจผลกับจังหวัดก่อนส่งซ้ำ"
        )
    finally:
        with db.begin() as c:
            c.execute(
                logs.update()
                .where(logs.c.id == idx)
                .values(status=state, data=meta_info)
            )


def road_manual(plan, start, end, digest):
    try:
        road_run(plan, start, end, "manual", digest)
    finally:
        road_lock.release()


@app.post("/api/accident/send", dependencies=auth)
def accident_send(request: Request, body: dict, tasks: BackgroundTasks):
    if not road_lock.acquire(False):
        raise HTTPException(409, "กำลังส่งข้อมูล")
    try:
        plan = campaign()
        if (
            not sending_enabled()
            or not plan.get("secret")
            or plan.get("context") != campaign_context()
        ):
            raise HTTPException(409, "บันทึก Token และตรวจสิทธิ์ส่งจริง")
        checked = road_checks.pop(request.cookies["wt"], None)
        if (
            not checked
            or checked[0] != body.get("token")
            or checked[3] != campaign_context()
            or checked[5] < time.time()
        ):
            raise HTTPException(409, "กรุณาดึงข้อมูลใหม่")
        tasks.add_task(road_manual, plan, checked[1], checked[2], checked[4])
        return "เริ่มงานส่งแล้ว ตรวจผลได้ในประวัติ"
    except Exception:
        road_lock.release()
        raise


def accident_tick():
    if not sending_enabled() or not road_lock.acquire(False):
        return
    try:
        x = campaign()
        t = now()
        if not x["auto"] or not x.get("next") or t < datetime.fromisoformat(x["next"]):
            return
        plan = accident.Plan(**x)
        x["next"] = plan.following(t)
        if not x["next"]:
            x["auto"] = False
        if x.get("context") != campaign_context():
            x.update(auto=False, next=None)
        put(settings, road_key, x)
        if plan.end and t.date() > plan.end:
            return
        road_run(x, plan.start, t.date(), "auto")
    finally:
        road_lock.release()


catalog = table("report_catalog")
checks = {}


def definitions():
    entries = {
        "opd": reports.Report(
            name="ส่งข้อมูลเวลารอคอย",
            icon="⏳",
            source="opd",
            scope="opd",
            url=reports.OPD,
        ),
        "instrument": reports.Report(
            name="ส่งอุปกรณ์ สสจ.",
            icon="🩺",
            order=1,
            source="instrument",
            scope="fiscal",
            period="fiscal",
            wire="csv",
            sql=reports.GEAR,
            url=instrument.URL,
        ),
    }
    with db.connect() as c:
        for k, v in c.execute(select(catalog)):
            entries[k] = reports.Report(**v["spec"])
    return entries


def definition(key):
    r = definitions().get(key)
    if not r:
        raise HTTPException(404)
    return r


def headers_for(key, r):
    if r.auth == "none":
        return {}
    secret = get(catalog, key, {}).get("secret")
    if not secret:
        raise HTTPException(409, "กรอกกุญแจ API ก่อน")
    value = cipher().decrypt(secret.encode()).decode()
    return (
        {"Authorization": "Bearer " + value}
        if r.auth == "bearer"
        else {"X-API-Key": value}
    )


def read_gear(cfg, year, d):
    r = definition("instrument")
    if r.sql == reports.GEAR.strip():
        return instrument.read(cfg, year, d)
    return reports.read(
        cfg,
        r.sql,
        reports.Report(name="gear", url=r.url, period="fixed", year=year).bounds(
            d, config().code
        ),
    )


def receipt(res, r, n):
    if r.success:
        return reports.accepted(res, r.success, n)
    return confirmed_receipt(str(res.status_code) + " " + res.text, n)


@app.get("/api/reports", dependencies=auth)
def report_list():
    items = []
    for k, r in definitions().items():
        saved = get(catalog, k, {})
        items.append(
            dict(
                id=k,
                spec=r.model_dump(),
                has_key=bool(saved.get("secret")),
                next=saved.get("next"),
                verified=bool(saved.get("verified")),
            )
        )
    return sorted(items, key=lambda x: x["spec"]["order"])


@app.post("/api/reports", dependencies=auth)
def save_report(
    spec: reports.Report, key: str = "", secret: str = Body(""), imported: bool = False
):
    with exclusive():
        old = definition(key) if key else None
        if imported and old:
            raise HTTPException(409)
        key = key or secrets.token_hex(8)
        saved = get(catalog, key, {})
        if old and old.source != spec.source:
            raise HTTPException(409)
        if spec.source == "instrument" and spec.period not in ("fixed", "fiscal"):
            raise HTTPException(422, "เลือกข้อมูลทั้งปีงบประมาณ")
        if spec.source == "opd" and spec.period not in ("today", "yesterday", "range"):
            raise HTTPException(422, "เลือกวันเดียวสำหรับ OPD")
        if spec.source == "opd":
            spec.sql = ""
        else:
            try:
                reports.statement(spec.sql)
            except ValueError:
                raise HTTPException(
                    422, "ใช้ SELECT หรือ WITH สรุปผลชุดเดียว ตรวจตัวแปรและตัด ; ออก"
                )
        if old and old.sql != spec.sql and not DEMO and spec.source != "opd":
            try:
                extract(spec, spec.bounds(today(), config().code))
            except Exception:
                raise HTTPException(
                    422, "ตรวจ SQL ไม่ผ่าน ตรวจช่วงวันที่ คอลัมน์ และข้อมูลจาก XE4"
                ) from None
        if key in ("opd", "instrument"):
            spec.auto = False
            if spec.scope != old.scope:
                raise HTTPException(422)
        if imported:
            spec.enabled = False
        if imported or not spec.enabled or not old:
            spec.auto = False
        changed = (
            not old
            or old.model_dump(
                exclude={
                    "auto",
                    "order",
                    "name",
                    "icon",
                    "frequency",
                    "clock",
                    "weekday",
                    "monthday",
                    "skip",
                }
            )
            != spec.model_dump(
                exclude={
                    "auto",
                    "order",
                    "name",
                    "icon",
                    "frequency",
                    "clock",
                    "weekday",
                    "monthday",
                    "skip",
                }
            )
            or bool(secret)
        )
        token = (
            saved.get("secret")
            if old
            and old.auth == spec.auth
            and old.url == spec.url
            and old.delete_url == spec.delete_url
            else None
        )
        if secret and not imported and spec.auth != "none":
            if not secret.isascii() or not secret.isprintable() or len(secret) > 512:
                raise HTTPException(422)
            token = cipher().encrypt(secret.encode()).decode()
        verified = not changed and saved.get("verified") == report_context()
        if changed:
            spec.auto = False
        if spec.auto and (
            not verified or not sending_enabled() or spec.auth != "none" and not token
        ):
            raise HTTPException(409, "ตรวจตัวอย่างและสิทธิ์ส่งก่อนเปิดอัตโนมัติ")
        if changed and key in ("opd", "instrument"):
            reviews.clear()
            instrument_previews.clear()
            if key == "opd":
                s = config()
                s.auto = False
                put(settings, "config", s.model_dump())
            else:
                plans = get(settings, "instrument_schedules", {})
                for p in plans.values():
                    p.update(enabled=False, next_run=None)
                put(settings, "instrument_schedules", plans)
        put(
            catalog,
            key,
            dict(
                spec=spec.model_dump(mode="json"),
                secret=token,
                verified=report_context() if verified else None,
                next=spec.following(now()).isoformat() if spec.auto else None,
            ),
        )
        checks.clear()
        log("report", "updated", report=key, auto=spec.auto)
        return key


def report_context():
    return hashlib.sha256(
        json.dumps(
            [config().code, get(settings, "xe4"), get(settings, "sql_active")],
            sort_keys=True,
        ).encode()
    ).hexdigest()


def extract(r, args):
    if DEMO:
        raise HTTPException(409, "ต้องเชื่อมต่อ XE4 ก่อน")
    if r.source == "opd":
        day = args["record_date"]
        s = config()
        if day != args["start_date"] or not calculate(day, s):
            raise ValueError
        p = preview(day, s)
        if p["issues"]:
            raise ValueError
        return p["rows"], []
    data = reports.read(connection(), r.sql, args)
    if r.source == "instrument":
        rows, errors = instrument.validate(data, args["fiscal_year"], args["hospcode"])
        if errors:
            raise ValueError
        return rows, []
    return reports.validate(data, r.columns, args["hospcode"])


def deliver(key, r, args, rows, method):
    headers = headers_for(key, r)
    day = str(args["end_date"])
    if (
        not r.enabled
        or not sending_enabled()
        or not args["hospcode"]
        or args["hospcode"] == "00000"
        or not rows
        or r.source == "sql"
        and not r.columns
    ):
        raise HTTPException(409, "ตรวจการตั้งค่าและบันทึกฟิลด์ก่อนส่ง")
    kind = "r-" + key
    fingerprint = hashlib.sha256(
        json.dumps([args, rows], sort_keys=True, default=str).encode()
    ).hexdigest()
    for x in history(
        logs.c.kind == kind,
        logs.c.day == day,
        logs.c.status.in_(["unknown", "pending", "ok"]),
        limit=None,
    ):
        if (
            x["status"] != "ok"
            or x["data"].get("digest") == fingerprint
            and (method == "manual" or r.skip)
        ):
            return "skipped"
    data = dict(
        method=method, rows=rows, digest=fingerprint, start=str(args["start_date"])
    )
    idx = log(kind, "pending", day, **data)
    status = "unknown"
    try:
        res = reports.post(r, rows, headers)
        if receipt(res, r, len(rows)):
            status = "ok"
        elif 400 <= res.status_code < 500 and res.status_code not in (408, 409):
            status = "failed"
        data["response"] = str(res.status_code)
        try:
            obj = res.json()
            if isinstance(obj, dict):
                data["receipt"] = {
                    k: v
                    for k, v in obj.items()
                    if k in ("saved", "ok", "success", r.success)
                    and type(v) in (bool, int)
                }
        except ValueError:
            pass
    except httpx.HTTPError as e:
        data["response"] = type(e).__name__
    with db.begin() as c:
        c.execute(
            logs.update().where(logs.c.id == idx).values(status=status, data=data)
        )
    return status


@app.get("/api/reports/{key}", dependencies=auth)
def report_history(key: str):
    definition(key)
    return history(
        logs.c.kind.in_(
            [
                "r-" + key,
                "del-" + key,
                {"opd": "send", "instrument": "instrument"}.get(key, "r-" + key),
            ]
        ),
        limit=40,
    )


@app.post("/api/reports/{key}/{action}", dependencies=auth)
def report_action(request: Request, key: str, action: str, body: dict):
    with exclusive():
        r = definition(key)
        session = request.cookies["wt"]
        entry = checks.pop(session, None)
        try:
            deleting = action in ("scope", "delete")
            if deleting:
                if r.scope == "fiscal":
                    r.period = "fixed"
                    r.year = int(body.get("year") or 0)
                else:
                    r.period = "range"
                    r.start = date.fromisoformat(body.get("start", ""))
                    r.end = date.fromisoformat(body.get("end", ""))
                args = r.bounds(today(), config().code)
                params = r.deletion(args, body.get("opd", ""))
            else:
                args = r.bounds(today(), config().code)
            if not deleting and key in ("opd", "instrument"):
                raise HTTPException(409, "ใช้หน้าส่งของรายงานนี้")
            ctx = (key, deleting, args, report_context(), params if deleting else None)
            if action in ("scope", "preview"):
                rows, cols = ([], []) if deleting else extract(r, args)
                token = secrets.token_hex(20)
                checks[session] = (ctx, token, time.time() + 900, rows)
                if not deleting and (r.columns or r.source != "sql"):
                    saved = get(catalog, key)
                    saved["verified"] = report_context()
                    put(catalog, key, saved)
                return dict(
                    token=token,
                    rows=rows,
                    columns=cols,
                    scope=params if deleting else args,
                )
            if (
                not entry
                or entry[0] != ctx
                or entry[1] != body.get("token")
                or entry[2] < time.time()
            ):
                raise HTTPException(409, "ตรวจตัวอย่างใหม่")
            if action == "send":
                return deliver(key, r, args, entry[3], "manual")
            if (
                action != "delete"
                or body.get("confirm") != r.name
                or not sending_enabled()
                or not r.enabled
            ):
                raise HTTPException(409, "ตรวจสอบการยืนยัน")
            if history(
                logs.c.kind == "del-" + key,
                logs.c.day == str(args["end_date"]),
                logs.c.status.in_(["unknown", "pending"]),
                limit=1,
            ):
                raise HTTPException(409, "ตรวจผลลบครั้งก่อนกับจังหวัดก่อนดำเนินการ")
            headers = headers_for(key, r)
            idx = log(
                "del-" + key, "pending", args["end_date"], scope=params, method="manual"
            )
            status = "unknown"
            try:
                res = httpx.delete(
                    r.delete_url,
                    params=params,
                    headers=headers,
                    timeout=30,
                    follow_redirects=False,
                )
                if reports.accepted(res, r.success or "ok", None):
                    status = "ok"
            except (ValueError, AttributeError, httpx.HTTPError):
                pass
            with db.begin() as c:
                c.execute(logs.update().where(logs.c.id == idx).values(status=status))
            return status
        except (ValueError, TypeError, KeyError, MySQLError, ArithmeticError, OSError):
            raise HTTPException(422, "ตรวจช่วงเวลา SQL ฟิลด์สรุป และสิทธิ์อ่าน XE4") from None


def report_tick():
    if not sending_enabled() or lock.locked():
        return
    with exclusive():
        for key, r in definitions().items():
            if not r.auto or not r.enabled:
                continue
            saved = get(catalog, key)
            t = now()
            if datetime.fromisoformat(saved["next"]) > t:
                continue
            if saved.get("verified") != report_context():
                saved["spec"]["auto"] = False
                saved["next"] = None
                put(catalog, key, saved)
                log(
                    "r-" + key,
                    "blocked",
                    t.date(),
                    method="auto",
                    reason="configuration changed",
                )
                continue
            saved["next"] = r.following(t).isoformat()
            put(catalog, key, saved)
            try:
                args = r.bounds(t.date(), config().code)
                rows, _ = extract(r, args)
                status = deliver(key, r, args, rows, "auto")
                if status == "skipped":
                    log("r-" + key, status, args["end_date"], method="auto")
            except Exception as e:
                log(
                    "r-" + key,
                    "blocked",
                    t.date(),
                    method="auto",
                    reason=type(e).__name__,
                )


def derive_password(value, salt):
    return hashlib.scrypt(
        value.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=256 * 1024 * 1024
    ).hex()


def matches_password(value):
    saved = get(settings, "admin_password")
    if saved is None:
        return hmac.compare_digest(value.encode(), password.encode())
    return hmac.compare_digest(
        derive_password(value, bytes.fromhex(saved["salt"])), saved["hash"]
    )


@app.post("/api/password", dependencies=auth)
def change_password(request: Request, body: dict):
    old, new, confirm = (body.get(k) for k in ("current", "new", "confirm"))
    if (
        not all(isinstance(v, str) for v in (old, new, confirm))
        or not 12 <= len(new) <= 256
        or not new.strip()
    ):
        raise HTTPException(422, "ใช้รหัสผ่านใหม่ 12–256 ตัวอักษร")
    if new != confirm or new == old:
        raise HTTPException(422, "รหัสใหม่ต้องต่างจากรหัสเดิม และกรอกให้ตรงกันทั้งสองช่อง")
    with credential_lock:
        admin(request)
        if not matches_password(old):
            log("password", "failed")
            raise HTTPException(403, "รหัสผ่านปัจจุบันไม่ถูกต้อง")
        salt = secrets.token_bytes(16)
        put(
            settings,
            "admin_password",
            dict(salt=salt.hex(), hash=derive_password(new, salt)),
        )
        sessions.clear()
        reviews.clear()
        log("password", "updated")
    r = JSONResponse({"ok": True})
    r.delete_cookie("wt")
    return r


@app.get("/api/login-hint")
def login_hint(request: Request):
    client_host = request.client.host if request.client else ""
    host_header = request.headers.get("host", "").split(":")[0].strip().lower()
    if (
        env("DEV_PREFILL_PASSWORD") == "yes"
        and env("ALLOW_LIVE") != "yes"
        and not env("DB_PASSWORD")
        and client_host in ("127.0.0.1", "::1", "testclient")
        and host_header in ("127.0.0.1", "localhost")
        and get(settings, "admin_password") is None
    ):
        return {"password": password}
    return {"password": ""}


@app.post("/api/login")
def login(body: dict):
    with credential_lock:
        if not matches_password(str(body.get("password", ""))):
            log("login", "failed")
            raise HTTPException(401, "รหัสผ่านไม่ถูกต้อง")
        token = secrets.token_urlsafe(32)
        sessions[token] = time.time() + 28800
    log("login", "ok")
    r = JSONResponse({})
    r.set_cookie(
        "wt",
        token,
        httponly=True,
        samesite="strict",
        secure=env("SECURE_COOKIE") == "yes",
        max_age=28800,
    )
    return r


@app.post("/api/logout", dependencies=auth)
def logout(request: Request):
    sessions.pop(request.cookies.get("wt"), None)
    log("logout", "ok")
    r = JSONResponse({})
    r.delete_cookie("wt")
    return r


def interval(a, b, maxdays=366):
    if not 0 <= (b - a).days < maxdays or b > today():
        raise HTTPException(400, "ช่วงวันที่ไม่ถูกต้อง")
    return days(a, b)


def public_stat(row, goal):
    public = row.copy()
    bins = public.pop("elapsed_bins", {})
    public["elapsed_n"] = sum(bins.values())
    public["elapsed_pass"] = sum(v for k, v in bins.items() if int(k) <= goal)
    return public


@app.get("/api/heatmap")
def heatmap_data(days_count: int = 14, group: str = "all", days: int | None = None):
    n = days if days is not None else days_count
    if not 1 <= n <= 31:
        raise HTTPException(422, "เลือกช่วงได้ 1–31 วัน")
    if group not in FLOW_FILTERS:
        raise HTTPException(422, "กลุ่มผู้รับบริการไม่ถูกต้อง")
    current = now()
    end_day = current.date()
    start_day = end_day - timedelta(days=n - 1)
    day_list = [start_day + timedelta(days=i) for i in range(n)]
    lo, hi = f"{start_day}T00", f"{end_day}T23"
    with db.connect() as c:
        stored = {
            k: data
            for k, data in c.execute(
                select(flow_hours.c.key, flow_hours.c.data).where(
                    flow_hours.c.key.between(lo, hi)
                )
            )
        }
    has_real = len(stored) >= 24 if DEMO else len(stored) > 0
    if DEMO and len(stored) < 24:
        stored = demo_hourly_history(day_list, end_day, current.hour)
        live = None
    else:
        cached = get(settings, "flow", {})
        live = (
            public_flow(cached, get(settings, "diagram", {}))
            if cached.get("day") == str(end_day)
            else None
        )
    return dict(
        hospital=config().hospital,
        demo=DEMO,
        has_real_data=has_real,
        **build_heatmap(stored, day_list, group, live=live, today_day=end_day),
    )


@app.get("/api/flow")
def flow_data(hour: str = "", calendar_day: date | None = None):
    current = now()
    hours = [
        (current - timedelta(hours=i)).strftime("%Y-%m-%dT%H")
        for i in range(24, -1, -1)
    ]
    if calendar_day:
        hours = [f"{calendar_day}T{h:02}" for h in range(24)]
    with db.connect() as c:
        first = func.min(flow_hours.c.key)
        dates = list(
            c.scalars(
                select(first)
                .group_by(func.substr(flow_hours.c.key, 1, 10))
                .order_by(first.desc())
            )
        )
        available = list(
            c.scalars(
                select(flow_hours.c.key).where(
                    flow_hours.c.key.between(hours[0], hours[-1])
                )
            )
        )
    if hour:
        result = get(flow_hours, hour) if hour in hours else None
        if result is None:
            result = public_flow({}, get(settings, "diagram", {}))
    else:
        cached = get(settings, "flow", {})
        if cached.get("day") != str(today()):
            cached = {"failed": cached.get("failed", False)}
        result = public_flow(cached, get(settings, "diagram", {}))
    return dict(
        hospital=config().hospital,
        demo=DEMO,
        hours=hours,
        dates=dates,
        available=available,
        hour=hour,
        **result,
    )


@app.get("/api/diagram", dependencies=auth)
def diagram_editor():
    saved = get(settings, "diagram", {"pairs": {"999": "home"}})
    cached = get(settings, "flow", {})
    rooms = {d.source: d.room or d.name for d in config().departments}
    rooms.update(cached.get("rooms", {}))
    rooms["999"] = "กลับบ้าน"
    counts = {}
    if cached.get("day") == str(today()):
        for code, _, admit, _, n in cached.get("locations", []):
            if not admit:
                counts[code] = counts.get(code, 0) + n
    return dict(diagram=saved, rooms=rooms, counts=counts)


@app.post("/api/diagram", dependencies=auth)
def save_diagram(body: Diagram):
    with exclusive():
        if get(settings, "diagram", {}).get("revision", "") != body.revision:
            raise HTTPException(409, "ผังถูกเปลี่ยนแล้ว กรุณาโหลดหน้าใหม่")
        body.revision = secrets.token_hex(12)
        put(settings, "diagram", body.model_dump(mode="json"))
        log("diagram", "updated", today(), revision=body.revision, enabled=body.enabled)
    return {"ok": True}


@app.get("/api/dashboard")
def dashboard(start: date, end: date):
    dates = list(interval(start, end))
    s = config()
    with db.connect() as c:
        rows = dict(
            c.execute(
                select(daily).where(daily.c.key.between(str(start), str(end)))
            ).all()
        )
    latest = history(logs.c.kind == "sync", logs.c.day == str(today()), limit=1)
    current = mapping(s)
    return dict(
        hospital=s.hospital,
        demo=DEMO,
        goals=s.goals,
        total_goal=s.total_goal,
        refresh=s.refresh.minutes,
        failed=bool(latest and latest[0]["status"] == "failed"),
        days=[
            dict(
                day=str(d),
                time=r.get("time"),
                warning=bool(r.get("issues") or r.get("mapping") != current),
                stats=[
                    public_stat(a, s.total_goal)
                    for a in r.get("stats", [])
                    if a.get("show", True)
                ],
            )
            for d in dates
            for r in [rows.get(str(d), {})]
        ],
    )


@app.get("/api/admin", dependencies=auth)
def overview(start: date, end: date):
    ds = list(interval(start, end))
    with db.connect() as c:
        sent = set(
            c.scalars(
                select(logs.c.day).where(
                    logs.c.day.between(str(start), str(end)),
                    logs.c.kind == "send",
                    logs.c.status == "ok",
                )
            )
        )
    records = history(
        logs.c.day.between(str(start), str(end)),
        logs.c.kind.in_(["send", "schedule"]),
        limit=500,
    )
    return dict(
        config=config(),
        report_names={
            k: v.name
            for k, v in definitions().items()
            if k in ("opd", "instrument") and v.enabled
        },
        demo=DEMO,
        live=sending_enabled(),
        logs=history(
            logs.c.kind.notin_(["send", "schedule", "test", "instrument"]), limit=60
        ),
        records=records,
        missing=[d for d in ds if d < today() and str(d) not in sent],
        clock=get(settings, "clock"),
        connection=connection_form(),
        busy=lock.locked(),
    )


instrument_previews = {}


def instrument_logs(year):
    return history(logs.c.kind == "instrument", logs.c.day == str(year), limit=30)


@app.get("/api/instrument", dependencies=auth)
def instrument_info(year: int = 0):
    day = today()
    current = instrument.fiscal(day)
    year = year or current
    if not 2569 <= year <= current:
        raise HTTPException(422, "ปีงบประมาณไม่ถูกต้อง")
    bounds = instrument.params(year, day)
    raw = definition("instrument").sql
    default_sql = reports.GEAR.strip()
    return dict(
        year=year,
        current=current,
        start=bounds["start"],
        end=bounds["stop"] - timedelta(days=1),
        sql=instrument.query(year, day) if raw == default_sql else raw,
        raw_sql=raw,
        default_sql=default_sql,
        records=instrument_logs(year),
        schedule=get(settings, "instrument_schedules", {}).get(
            str(year), instrument.DeliverySchedule().model_dump()
        ),
        runs=history(
            logs.c.kind == "instrument_run", logs.c.day == str(year), limit=12
        ),
        enabled_years=[
            k
            for k, v in get(settings, "instrument_schedules", {}).items()
            if v["enabled"]
        ],
    )


@app.post("/api/instrument/sql", dependencies=auth)
def instrument_sql(
    sql: str = Body(embed=True, max_length=64000), base: str = Body(embed=True)
):
    with exclusive():
        r = definition("instrument")
        if base != r.sql:
            raise HTTPException(409, "SQL เปลี่ยนแล้ว โหลดใหม่")
        cleaned = sql.strip()
        try:
            reports.statement(cleaned)
        except ValueError as exc:
            raise HTTPException(422, f"SQL ไม่ถูกต้อง ({exc})") from None
        if ":start_date" not in cleaned or ":end_date" not in cleaned:
            raise HTTPException(422, "ต้องระบุตัวแปร :start_date และ :end_date")
        if not DEMO:
            try:
                day = today()
                yr = instrument.fiscal(day)
                rows = reports.read(
                    connection(),
                    cleaned,
                    reports.Report(
                        name="gear", url=r.url, period="fixed", year=yr
                    ).bounds(day, config().code),
                )
                _, errors = instrument.validate(rows, yr, config().code)
                if errors:
                    raise HTTPException(422, f"ตรวจคอลัมน์ไม่ผ่าน ({errors[0]})")
            except HTTPException:
                raise
            except Exception:
                raise HTTPException(
                    422, "ตรวจ SQL กับฐาน XE4 ไม่ผ่าน ตรวจคอลัมน์และสิทธิ์การอ่าน"
                ) from None
        saved = get(catalog, "instrument", {})
        updated = r.model_copy(update={"sql": cleaned, "auto": False})
        entry = dict(
            spec=updated.model_dump(mode="json"),
            secret=saved.get("secret"),
            verified=None,
            next=None,
        )
        plans = get(settings, "instrument_schedules", {})
        for p in plans.values():
            p.update(enabled=False, next_run=None)
        with db.begin() as c:
            c.execute(catalog.delete().where(catalog.c.key == "instrument"))
            c.execute(catalog.insert().values(key="instrument", data=entry))
            c.execute(settings.delete().where(settings.c.key == "instrument_schedules"))
            c.execute(
                settings.insert().values(key="instrument_schedules", data=plans)
            )
        instrument_previews.clear()
        log("instrument_sql", "updated")
        return "บันทึก SQL อุปกรณ์แล้ว · ปิดส่งอัตโนมัติทุกปีงบ"


@app.post("/api/instrument/preview", dependencies=auth)
def instrument_preview(request: Request, year: int):
    if DEMO:
        raise HTTPException(409, "ต้องเชื่อมต่อฐาน XE4 ก่อนดึงข้อมูลอุปกรณ์")
    with exclusive():
        info = instrument_info(year)
        code = config().code
        session = request.cookies.get("wt")
        instrument_previews.pop(session, None)
        day = today()
        try:
            rows, errors = instrument.validate(
                read_gear(connection(), year, day), year, code
            )
        except (
            MySQLError,
            ValueError,
            TypeError,
            KeyError,
            OSError,
            ArithmeticError,
        ) as exc:
            num = (
                exc.args[0]
                if isinstance(exc, MySQLError)
                and exc.args
                and isinstance(exc.args[0], int)
                else "-"
            )
            raise HTTPException(
                422,
                f"ดึงข้อมูลไม่สำเร็จ ({num}) ตรวจสิทธิ SELECT และฟิลด์ nhso_adp_code, hipdata_code, rxdate, sum_price",
            ) from None
        last = info["records"][0] if info["records"] else None
        if last and last["status"] in ("pending", "unknown"):
            errors.append("รายการก่อนหน้ายังไม่ยืนยัน โปรดตรวจสอบกับจังหวัดก่อนส่งซ้ำ")
        if last and last["status"] == "ok" and last["data"]["rows"] == rows:
            errors.append("ส่งยอดชุดเดียวกันสำเร็จแล้ว")
        token = secrets.token_hex(24)
        if not errors:
            instrument_previews[session] = (
                token,
                year,
                day,
                code,
                get(settings, "xe4"),
                rows,
                time.time() + 600,
                last and last["id"],
            )
        return dict(
            **info, rows=rows, errors=errors, token=token if not errors else None
        )


@app.post("/api/instrument/send", dependencies=auth)
def instrument_send(request: Request, year: int, body: dict):
    with exclusive():
        if not sending_enabled():
            raise HTTPException(403, "ยังไม่เปิดส่งจริง")
        session = request.cookies.get("wt")
        entry = instrument_previews.pop(session, None)
        recent = instrument_logs(year)
        if (
            not entry
            or entry[:5]
            != (body.get("token"), year, today(), config().code, get(settings, "xe4"))
            or body.get("confirm") != str(year)
            or time.time() > entry[6]
            or entry[7] != (recent[0]["id"] if recent else None)
        ):
            raise HTTPException(409, "ดึงข้อมูลใหม่และยืนยันปีงบอีกครั้ง")
        rows = entry[5]
        return post_instrument(year, rows, "manual")


def post_instrument(year, rows, method):
    r = definition("instrument")
    if not r.enabled:
        raise HTTPException(409, "ปิดรายงานแล้ว")
    headers = headers_for("instrument", r)
    idx = log("instrument", "pending", year, rows=rows, method=method)
    status = "unknown"
    try:
        res = reports.post(r, rows, headers)
        response = (
            str(res.status_code) + " " + res.text[:1500]
            if r.auth == "none"
            else str(res.status_code)
        )
        if receipt(res, r, len(rows)):
            status = "ok"
        elif 400 <= res.status_code < 500 and res.status_code not in (408, 409):
            status = "failed"
    except httpx.HTTPError as exc:
        response = type(exc).__name__
    with db.begin() as c:
        c.execute(
            logs.update()
            .where(logs.c.id == idx)
            .values(
                status=status, data=dict(rows=rows, response=response, method=method)
            )
        )
    return dict(status=status, response=response)


@app.post("/api/instrument/schedule", dependencies=auth)
def save_instrument_schedule(year: int, plan: instrument.DeliverySchedule):
    with exclusive():
        t = now()
        if not 2569 <= year <= instrument.fiscal(t.date()):
            raise HTTPException(422, "ปีงบประมาณไม่ถูกต้อง")
        code = config().code
        if plan.enabled and (
            not definition("instrument").enabled
            or not sending_enabled()
            or not code
            or code == "00000"
        ):
            raise HTTPException(409, "ตรวจรหัสโรงพยาบาลและสิทธิ์ส่งก่อนเปิดอัตโนมัติ")
        schedules = get(settings, "instrument_schedules", {})
        item = dict(
            **plan.model_dump(),
            code=code,
            next_run=plan.following(t).isoformat() if plan.enabled else None,
        )
        schedules[str(year)] = item
        put(settings, "instrument_schedules", schedules)
        log("instrument_schedule", "updated", year, **item)
        return "บันทึกตารางส่งอุปกรณ์ปีงบ " + str(year) + " แล้ว"


def instrument_tick():
    if not sending_enabled() or lock.locked():
        return
    with exclusive():
        plans = get(settings, "instrument_schedules", {})
        for key, entry in plans.items():
            t = now()
            if not entry["enabled"] or datetime.fromisoformat(entry["next_run"]) > t:
                continue
            year = int(key)
            plan = instrument.DeliverySchedule.model_validate(entry)
            entry["next_run"] = plan.following(t).isoformat()
            put(settings, "instrument_schedules", plans)
            try:
                code = config().code
                if code != entry["code"]:
                    log(
                        "instrument_run",
                        "blocked",
                        year,
                        reason="รหัสโรงพยาบาลเปลี่ยน กรุณาตั้งเวลาใหม่",
                    )
                    continue
                previous = instrument_logs(year)
                if previous and previous[0]["status"] in ("pending", "unknown"):
                    log("instrument_run", "blocked", year, reason="รอยืนยันผลส่งครั้งก่อน")
                    continue
                rows, errors = instrument.validate(
                    read_gear(connection(), year, t.date()), year, code
                )
                if errors:
                    log("instrument_run", "blocked", year, reason=" · ".join(errors))
                    continue
                if (
                    previous
                    and previous[0]["status"] == "ok"
                    and previous[0]["data"]["rows"] == rows
                ):
                    log("instrument_run", "skipped", year, reason="ยอดไม่เปลี่ยนแปลง")
                    continue
                result = post_instrument(year, rows, "auto")
                log(
                    "instrument_run",
                    result["status"],
                    year,
                    reason=f"{len(rows)} รายการ",
                )
            except Exception as exc:
                log(
                    "instrument_run",
                    "failed",
                    year,
                    reason="ตรวจสอบการเชื่อมต่อและการดึงข้อมูล " + type(exc).__name__,
                )


@app.post("/api/database", dependencies=auth)
def database(body: dict, save: bool = False):
    with exclusive(), road_exclusive(), hc_exclusive():
        if save and DEMO:
            raise HTTPException(409, "โหมดจำลองทดสอบได้เท่านั้น เลือก DATA_MODE=xe4 เพื่อบันทึก")
        if not body.get("host"):
            body["host"] = db_info()["host"]
        if not body.get("password"):
            previous = db_info()
            if any(
                str(body.get(k)) != str(previous[k])
                for k in ("host", "port", "database", "user")
            ):
                raise HTTPException(422, "กรุณากรอกรหัสผ่านใหม่เมื่อเปลี่ยนการเชื่อมต่อ")
            if not connection_form()["has_password"]:
                raise HTTPException(422, "กรุณากรอกรหัสผ่านฐานข้อมูล")
            body["password"] = connection().password
        try:
            cfg = Connection.model_validate(body)
        except ValueError:
            raise HTTPException(
                422, "ตรวจสอบ Host พอร์ต ชื่อฐานข้อมูล ผู้ใช้ และรหัสผ่าน"
            ) from None
        try:
            rooms = registry(cfg, config()._parts)
        except (MySQLError, ValueError, OSError) as exc:
            code = exc.args[0] if exc.args and isinstance(exc.args[0], int) else "-"
            raise HTTPException(
                400, f"ตรวจสอบการเชื่อมต่อ สิทธิ์ SELECT และโครงสร้าง XE4 (รหัส {code})"
            ) from None
        if save:
            s = config()
            old = {d.source: d for d in s.departments}
            for r in rooms:
                if r.source in old:
                    prior = old[r.source]
                    r.show = prior.show
                    r.submit = prior.submit and r.code == prior.code
                elif old:
                    r.show = r.submit = False
            s.departments = rooms
            s.auto = False
            entry = cfg.model_dump(exclude={"password"})
            reset_plan = dict(campaign(), auto=False, next=None, secret=None)
            reset_hc = dict(
                hc_config(),
                auto=False,
                api_secret=None,
                secret_secret=None,
                last_auto_day=None,
            )
            entry["secret"] = cipher().encrypt(cfg.password.encode()).decode()
            with db.begin() as c:
                for key, val in [
                    ("xe4", entry),
                    (road_key, reset_plan),
                    (hc_key, reset_hc),
                    ("instrument_schedules", {}),
                    ("config", s.model_dump()),
                    ("clock", {}),
                ]:
                    c.execute(settings.delete().where(settings.c.key == key))
                    c.execute(settings.insert().values(key=key, data=val))
            log("database", "updated")
            hc_checks.clear()
        return (
            "บันทึกแล้ว • ปิดส่งอัตโนมัติแล้ว" if save else "เชื่อมต่อและตรวจ SQL ผ่าน"
        ) + f" • พบ {len(rooms)} ห้อง"


@app.get("/api/sql", dependencies=auth)
def sql_editor():
    defaults = sql_parts()
    parts = get(settings, "sql_active") or defaults
    return {
        "parts": parts,
        "whole": query(parts),
        "original": query(defaults),
        "defaults": defaults,
        "base": version(parts),
        "history": [
            dict(h, whole=query(h["parts"])) for h in get(settings, "sql_history", [])
        ],
    }


sql_checks = {}


@app.post("/api/sql", dependencies=auth)
def edit_sql(
    request: Request, day: date, base: str, parts: dict[str, str], token: str = ""
):
    with exclusive():
        if DEMO or day > today():
            raise HTTPException(409, "เลือกวันที่ไม่เกินวันนี้และใช้ฐาน XE4 ที่ตั้งค่าไว้")
        s = config()
        previous = s._parts or sql_parts()
        if base != version(previous):
            raise HTTPException(409, "SQL เปลี่ยนแล้ว กรุณาโหลดหน้าใหม่")
        try:
            check_query(parts)
        except ValueError:
            raise HTTPException(
                422,
                "ใช้ WITH ... SELECT ชุดเดียว คง %(day)s และ %(deps)s อย่างละหนึ่งจุด ห้ามใช้ ; หรือคำสั่งเขียนข้อมูล",
            ) from None
        key = request.cookies.get("wt")
        fingerprint = hashlib.sha256(
            json.dumps(
                [base, query(parts), str(day), s.model_dump(), get(settings, "xe4")],
                sort_keys=True,
            ).encode()
        ).digest()
        if token:
            if sql_checks.pop(key, None) != (fingerprint, token) or time.time() > float(
                token.split(".")[0]
            ):
                raise HTTPException(409, "กรุณาตรวจ SQL อีกครั้งก่อนบันทึก")
            old = get(settings, "sql_history", [])
            old.insert(0, {"parts": previous, "version": base, "time": stamp()})
            s.auto = False
            with db.begin() as c:
                for k, v in [
                    (
                        "sql_active",
                        None if query(parts) == query(sql_parts()) else parts,
                    ),
                    ("sql_history", old[:5]),
                    ("config", s.model_dump()),
                    ("clock", {}),
                ]:
                    c.execute(settings.delete().where(settings.c.key == k))
                    c.execute(settings.insert().values(key=k, data=v))
            log("sql", "updated", today(), before=base, after=version(parts))
            return "บันทึก SQL แล้ว • พักส่งอัตโนมัติ กรุณาประมวลผลและตรวจยอดก่อนเปิดอีกครั้ง"
        s._parts = parts
        try:
            data = aggregate(day, s, *source(day, s, connection()))
        except (
            MySQLError,
            OSError,
            ValueError,
            TypeError,
            KeyError,
            ArithmeticError,
        ) as exc:
            code = (
                exc.args[0]
                if isinstance(exc, MySQLError)
                and exc.args
                and isinstance(exc.args[0], int)
                else "-"
            )
            raise HTTPException(
                422, f"ตรวจ SQL ไม่ผ่าน (รหัส {code}) ตรวจการเชื่อมต่อ ชื่อคอลัมน์ และชนิดข้อมูล"
            ) from None
        rows = data["stats"]
        count = sum(r["count"] for r in rows)
        n = [sum(r["n"][i] for r in rows) for i in range(3)]
        avg = [
            round(sum(r["total"][i] for r in rows) / num, 1) if num else None
            for i, num in enumerate(n)
        ]
        if not data["issues"]:
            token = str(int(time.time() + 600)) + "." + secrets.token_hex(16)
            sql_checks.clear()
            sql_checks[key] = (fingerprint, token)
        return {
            "count": count,
            "n": n,
            "avg": avg,
            "issues": data["issues"],
            "warnings": data["warnings"],
            "token": token,
        }


@app.post("/api/submissions/schedule", dependencies=auth)
def save_opd_schedule(auto: bool, send: Schedule):
    with exclusive():
        s = config()
        if auto and (
            not definition("opd").enabled
            or not sending_enabled()
            or not s.code
            or s.code == "00000"
            or not any(d.submit for d in s.departments)
        ):
            raise HTTPException(409, "ตรวจรหัสโรงพยาบาล แผนก และสิทธิ์ส่งก่อนเปิดอัตโนมัติ")
        s.auto = auto
        s.send = send
        put(settings, "config", s.model_dump())
        log("opd_schedule", "updated", auto=auto, send=send.model_dump())
        return "บันทึกตารางส่งเวลารอคอยแล้ว"


@app.post("/api/settings", dependencies=auth)
def save(s: Settings):
    with exclusive(), road_exclusive(), hc_exclusive():
        existing = config()
        s.auto = False
        s.send = existing.send
        if not DEMO:

            def identity(items):
                return [(r.source, r.code, r.name, r.room) for r in items]

            if identity(s.departments) != identity(config().departments):
                raise HTTPException(409, "ทะเบียนเปลี่ยน กรุณาโหลดใหม่")
        if (s.code, s.hospital) != (existing.code, existing.hospital):
            put(
                settings, road_key, dict(campaign(), auto=False, next=None, secret=None)
            )
            put(
                settings,
                hc_key,
                dict(
                    hc_config(),
                    auto=False,
                    api_secret=None,
                    secret_secret=None,
                    last_auto_day=None,
                ),
            )
            hc_checks.clear()
        log("settings", "updated", before=config().model_dump(), after=s.model_dump())
        put(settings, "config", s.model_dump())
    return "บันทึกแล้ว"


@app.get("/api/preview", dependencies=auth)
def inspect(day: date):
    result = preview(day, config())
    result.pop("token")
    return result


reviews = {}


@app.post("/api/prepare", dependencies=auth)
def prepare(day: date, request: Request):
    with exclusive():
        key = request.cookies["wt"]
        reviews.pop(key, None)
        s = config()
        if day > today():
            raise HTTPException(400, "เลือกวันที่ไม่เกินวันนี้")
        if not s.departments:
            raise HTTPException(409, "ตั้งค่าและบันทึกฐานข้อมูล XE4 ก่อน")
        if not calculate(day, s):
            raise HTTPException(502, "ดึงข้อมูลไม่สำเร็จ ตรวจการเชื่อมต่อและประวัติการทำงาน")
        result = preview(day, s)
        reviews[key] = (day, result["token"], time.time() + 900)
        return result


@app.post("/api/send", dependencies=auth)
def submit(day: date, token: str, request: Request):
    if not token:
        raise HTTPException(400)
    with exclusive():
        checked = reviews.pop(request.cookies["wt"], None)
        if not checked or checked[:2] != (day, token) or checked[2] < time.time():
            raise HTTPException(409, "กรุณาดึงข้อมูลและตรวจสอบอีกครั้งก่อนส่ง")
        return send(day, config(), token)


@app.post("/api/reconcile", dependencies=auth)
def reconcile(record: int, accepted: bool):
    with exclusive():
        entry = history(
            logs.c.id == record,
            logs.c.kind.in_(["send", "instrument"])
            | logs.c.kind.startswith("r-")
            | logs.c.kind.startswith("del-"),
            logs.c.status.in_(["pending", "unknown"]),
            limit=1,
        )
        if not entry:
            raise HTTPException(409, "สถานะเปลี่ยนแล้ว")
        old = entry[0]
        state = "ok" if accepted else "failed"
        with db.begin() as c:
            c.execute(
                logs.update()
                .where(logs.c.id == record)
                .values(
                    status=state,
                    data={
                        **old["data"],
                        "confirmed_by_admin": stamp(),
                        "original": old["status"],
                    },
                )
            )
            c.execute(
                logs.insert().values(
                    at=stamp(),
                    day=old["day"],
                    kind="reconcile",
                    status=state,
                    data={"record": record},
                )
            )
        return "บันทึกผลตรวจสอบแล้ว"


@app.post("/api/rebuild", dependencies=auth)
def rebuild(start: date, end: date):
    with exclusive():
        s = config()
        result = [calculate(d, s) for d in interval(start, end, 31)]
        return f"ประมวลผล {sum(result)}/{len(result)} วัน ดูผลตรวจสอบในประวัติ"


@app.get("/health")
def health():
    get(settings, "mode")
    return {"ok": True, "version": APP_VERSION}


@app.get("/")
@app.get("/flow")
@app.get("/heatmap")
@app.get("/login")
@app.get("/admin")
@app.get("/admin/{page:path}")
def page(request: Request):
    if request.url.path.startswith("/admin") and not signed(request):
        return RedirectResponse(
            "/login?flow" if request.url.path == "/admin/flow" else "/login"
        )
    return FileResponse(env("WEB_DIR", "dist") + "/index.html")


app.mount(
    "/assets",
    StaticFiles(directory=env("WEB_DIR", "dist") + "/assets", check_dir=False),
)
