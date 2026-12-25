"""HIS-Connect Type A (/service-time/save-service-time) query, assembly, and delivery."""

from collections import defaultdict
from datetime import date, datetime, timedelta
import gzip
import hashlib
import ipaddress
import json
import os
import re
import secrets
import socket
import time
from urllib.parse import urlparse
import httpx
from engine import TZ, connect, env

DEFAULT_URL = "https://nrefer.moph.go.th/api/his"
PARAM = re.compile(r":(visit_date)\b")

VISITS_SQL = """SELECT
  o.vn,
  DATE_FORMAT(o.vstdate, '%Y-%m-%d') AS date_serv,
  TIME_FORMAT(o.vsttime, '%H:%i:%s') AS time_serv,
  CASE o.pt_subtype WHEN '7' THEN '2' WHEN '9' THEN '3' WHEN '10' THEN '4' ELSE '1' END AS typein,
  er_regist.er_emergency_level_id AS triage_level,
  spclty.provis_code AS clinic_code,
  spclty.name AS clinic_name,
  o.cur_dep AS clinic_local_code,
  ksk.department AS clinic_local_name,
  ovstost.export_code AS type_out,
  CASE
    WHEN (o.ovstost >= '01' AND o.ovstost <= '14') THEN '2'
    WHEN o.ovstost IN ('98', '99', '61', '62', '63', '00') THEN '1'
    WHEN o.ovstost = '54' THEN '3'
    WHEN o.ovstost = '52' THEN '4'
    WHEN o.ovstost IN ('57', '58') THEN '7'
    ELSE 'N'
  END AS typeout,
  o.ovstost AS result_code_local,
  er_regist.leave_datetime AS er_leave_datetime,
  er_regist.finish_time AS disc_date_er
FROM ovst o
LEFT JOIN spclty ON o.spclty = spclty.spclty
LEFT JOIN kskdepartment ksk ON o.cur_dep = ksk.depcode
LEFT JOIN er_regist ON er_regist.vn = o.vn
LEFT JOIN ovstost ON ovstost.ovstost = o.ovstost
WHERE o.vstdate = :visit_date
ORDER BY o.vsttime ASC, o.vn ASC"""

STAGES_SQL = """SELECT
  b.vn,
  'SCR' AS stage_code,
  NULL AS service_type,
  NULL AS clinic_code,
  NULL AS clinic_name,
  TIMESTAMP(b.screen_date, b.screen_time) AS time_start,
  NULL AS time_end,
  NULL AS order_time,
  NULL AS reference_type,
  NULL AS reference_code,
  NULL AS source_id
FROM opdscreen_bp b
JOIN ovst o ON o.vn = b.vn
WHERE o.vstdate = :visit_date AND b.screen_date IS NOT NULL AND b.screen_time IS NOT NULL

UNION ALL

SELECT
  s.vn,
  'PE' AS stage_code,
  NULL AS service_type,
  s.depcode AS clinic_code,
  NULL AS clinic_name,
  s.service_begin_datetime AS time_start,
  s.service_end_datetime AS time_end,
  NULL AS order_time,
  CASE
    WHEN d.provider_type_code LIKE '01%' THEN 'DR'
    WHEN d.provider_type_code LIKE '02%' THEN 'DENT'
    WHEN d.provider_type_code LIKE '03%' THEN 'NURSE'
    ELSE 'LIC'
  END AS reference_type,
  d.licenseno AS reference_code,
  CAST(s.ovst_service_time_id AS CHAR) AS source_id
FROM ovst_service_time s
JOIN ovst o ON o.vn = s.vn
LEFT JOIN doctor d ON s.doctor = d.code
WHERE o.vstdate = :visit_date AND s.ovst_service_time_type_code = 'OPD-DOCTOR'

UNION ALL

SELECT
  v.vn,
  'SERVICE' AS stage_code,
  NULL AS service_type,
  v.depcode AS clinic_code,
  dep.department AS clinic_name,
  v.service_begin_datetime AS time_start,
  v.service_end_datetime AS time_end,
  NULL AS order_time,
  NULL AS reference_type,
  NULL AS reference_code,
  CAST(v.ovst_service_time_id AS CHAR) AS source_id
FROM ovst_service_time v
JOIN ovst o ON o.vn = v.vn
LEFT JOIN kskdepartment dep ON v.depcode = dep.depcode
WHERE o.vstdate = :visit_date

UNION ALL

SELECT
  o.vn,
  'DRUG' AS stage_code,
  NULL AS service_type,
  NULL AS clinic_code,
  NULL AS clinic_name,
  COALESCE(r.review_start_at, q.rx_entry_at) AS time_start,
  r.dispense_at AS time_end,
  q.rx_entry_at AS order_time,
  NULL AS reference_type,
  NULL AS reference_code,
  NULL AS source_id
FROM ovst o
LEFT JOIN (
  SELECT vn, MAX(review_start_datetime) AS review_start_at, MAX(dispense_datetime) AS dispense_at
  FROM rx_stat
  GROUP BY vn
) r ON r.vn = o.vn
LEFT JOIN (
  SELECT vn, CASE WHEN COUNT(*) = 1 THEN MIN(service_begin_datetime) ELSE NULL END AS rx_entry_at
  FROM ovst_service_time
  WHERE ovst_service_time_type_code = 'OPD-RX-ENTRY'
  GROUP BY vn
) q ON q.vn = o.vn
WHERE o.vstdate = :visit_date AND (r.dispense_at IS NOT NULL OR r.review_start_at IS NOT NULL OR q.rx_entry_at IS NOT NULL)

UNION ALL

SELECT
  l.vn,
  'LAB' AS stage_code,
  'LAB' AS service_type,
  NULL AS clinic_code,
  NULL AS clinic_name,
  TIMESTAMP(l.order_date, l.order_time) AS time_start,
  TIMESTAMP(l.report_date, l.report_time) AS time_end,
  NULL AS order_time,
  NULL AS reference_type,
  NULL AS reference_code,
  CAST(l.lab_order_number AS CHAR) AS source_id
FROM lab_head l
JOIN ovst o ON o.vn = l.vn
WHERE o.vstdate = :visit_date

UNION ALL

SELECT
  x.vn,
  'XRAY' AS stage_code,
  'XRAY' AS service_type,
  NULL AS clinic_code,
  NULL AS clinic_name,
  COALESCE(TIMESTAMP(x.request_date, x.request_time), TIMESTAMP(x.examined_date, x.examined_time)) AS time_start,
  TIMESTAMP(x.report_date, x.report_time) AS time_end,
  NULL AS order_time,
  NULL AS reference_type,
  NULL AS reference_code,
  CAST(x.xn AS CHAR) AS source_id
FROM xray_report x
JOIN ovst o ON o.vn = x.vn
WHERE o.vstdate = :visit_date

UNION ALL

SELECT
  r.vn,
  'CASH' AS stage_code,
  'CASH' AS service_type,
  NULL AS clinic_code,
  NULL AS clinic_name,
  r.bill_date_time AS time_start,
  r.bill_date_time AS time_end,
  NULL AS order_time,
  NULL AS reference_type,
  NULL AS reference_code,
  CAST(r.finance_number AS CHAR) AS source_id
FROM rcpt_print r
JOIN ovst o ON o.vn = r.vn
LEFT JOIN rcpt_abort a ON a.rcpno = r.rcpno
WHERE o.vstdate = :visit_date AND r.bill_date_time IS NOT NULL AND a.rcpno IS NULL"""

DIAG_SQL = """SELECT
  pt.cid AS cid,
  o.hn AS pid,
  o.hn AS hn,
  q.seq_id AS seq_id,
  COALESCE(q.vn, o.vn) AS seq,
  o.vn AS vn,
  DATE_FORMAT(o.vstdate, '%Y-%m-%d') AS date_serv,
  COALESCE(odx.diagtype, '') AS diagtype,
  odx.icd10 AS diagcode,
  COALESCE(s.provis_code, '') AS clinic,
  d.code AS provider,
  q.update_datetime AS d_update
FROM ovst o
LEFT JOIN ovst_seq q ON q.vn = o.vn
JOIN ovstdiag odx ON odx.vn = o.vn
LEFT JOIN patient pt ON pt.hn = o.hn
LEFT JOIN spclty s ON s.spclty = o.spclty
LEFT JOIN doctor d ON d.code = o.doctor
WHERE o.vstdate = :visit_date AND odx.icd10 REGEXP '[A-Z]'"""

DEFAULT_SQLS = {"visits": VISITS_SQL, "stages": STAGES_SQL, "diag": DIAG_SQL}


def validate_url(url: str) -> str:
    clean = (url or "").strip().rstrip("/")
    parsed = urlparse(clean)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.params
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("URL ต้องเป็น https:// ที่ถูกต้อง ไม่มี userinfo หรือ query string")
    host = parsed.hostname.lower().rstrip(".")
    try:
        ipaddress.ip_address(host)
        raise ValueError("ไม่อนุญาตให้ใช้ IP address โดยตรง")
    except ValueError as exc:
        if "ไม่อนุญาต" in str(exc):
            raise
    extra_hosts = {
        h.strip().lower()
        for h in env("HIS_CONNECT_ALLOWED_HOSTS", "").split(",")
        if h.strip()
    }
    allowed = host == "moph.go.th" or host.endswith(".moph.go.th") or host in extra_hosts
    if not allowed:
        raise ValueError("URL ต้องอยู่ใต้โดเมน *.moph.go.th (หรือกำหนดใน HIS_CONNECT_ALLOWED_HOSTS)")
    return clean


def url_origin(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}".lower()


def check_sql(sql: str) -> str:
    clean = re.sub(r"-- [^\r\n]*", "", sql or "").strip()
    literals = list(re.finditer(r"'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"", clean))
    for lit in literals:
        if re.search(r":visit_date\b", lit.group(0), re.I):
            raise ValueError("ห้ามใส่เครื่องหมายคำพูดครอบ :visit_date")
    stripped = re.sub(r"'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"", "''", clean)
    if (
        not re.match(r"(select|with)\s", stripped, re.I)
        or re.search(
            r"[;@#\\\x00]|/\*|--|\b(insert|update|delete|drop|alter|create|call|execute|into|outfile|dumpfile|load_file|sleep|benchmark|get_lock|release_lock|is_free_lock|is_used_lock|release_all_locks|master_pos_wait|repeat|set|grant|revoke|truncate|lock|procedure|information_schema|performance_schema|mysql|sys)\b",
            stripped,
            re.I,
        )
        or re.search(r":[a-z_]", PARAM.sub("?", stripped), re.I)
    ):
        raise ValueError("ต้องเป็นคำสั่ง SELECT/WITH อ่านอย่างเดียวชุดเดียว")
    if not PARAM.search(stripped):
        raise ValueError("ต้องระบุตัวแปร :visit_date")
    return PARAM.sub(r"%(\1)s", clean.replace("%", "%%"))


def _fmt_dt(v, fallback_date: str = ""):
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, timedelta):
        total_sec = int(v.total_seconds()) % 86400
        hh, rem = divmod(total_sec, 3600)
        mm, ss = divmod(rem, 60)
        t_str = f"{hh:02d}:{mm:02d}:{ss:02d}"
        return f"{fallback_date} {t_str}".strip() if fallback_date else t_str
    if isinstance(v, date):
        return v.strftime("%Y-%m-%d")
    s = str(v).strip()
    if not s:
        return None
    if fallback_date and re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", s):
        parts = s.split(":")
        t_str = f"{int(parts[0]):02d}:{int(parts[1]):02d}:{int(parts[2]) if len(parts) > 2 else 0:02d}"
        return f"{fallback_date} {t_str}"
    return s


def _fmt_date(v):
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, date):
        return v.strftime("%Y-%m-%d")
    return str(v).strip()[:10]


def _lower_keys(row: dict) -> dict:
    return {str(k).lower(): v for k, v in row.items()}


def assemble(visits: list[dict], stages: list[dict], diags: list[dict], hospcode: str) -> list[dict]:
    v_rows = [_lower_keys(r) for r in visits]
    v_rows.sort(key=lambda r: str(r.get("time_serv") or ""))

    stages_by_vn: dict[str, list[dict]] = defaultdict(list)
    for raw in stages:
        item = _lower_keys(raw)
        vn = str(item.get("vn") or "").strip()
        if not vn:
            continue
        item["time_start"] = _fmt_dt(item.get("time_start"))
        item["time_end"] = _fmt_dt(item.get("time_end"))
        if "order_time" in item:
            item["order_time"] = _fmt_dt(item.get("order_time"))
        raw_check = item["time_end"] or item["time_start"]
        if not raw_check:
            continue
        item["time_check"] = raw_check
        stages_by_vn[vn].append(item)

    for vn_list in stages_by_vn.values():
        vn_list.sort(key=lambda x: x["time_check"])

    diags_by_vn: dict[str, list[dict]] = defaultdict(list)
    for raw in diags:
        item = _lower_keys(raw)
        vn = str(item.get("vn") or "").strip()
        if not vn:
            continue
        item.setdefault("hospcode", hospcode)
        if item.get("date_serv") is not None:
            item["date_serv"] = _fmt_date(item["date_serv"])
        if item.get("d_update") is not None:
            item["d_update"] = _fmt_dt(item["d_update"])
        diags_by_vn[vn].append(item)

    assembled = []
    for row in v_rows:
        vn = str(row.get("vn") or row.get("seq") or "").strip()
        if not vn:
            continue
        hcode = str(row.get("hospcode") or hospcode).strip()
        vn_stages = stages_by_vn.get(vn, [])
        opd_ts = [s for s in vn_stages if s.get("stage_code") != "SERVICE"]
        date_serv = _fmt_date(row.get("date_serv"))
        er_fin = _fmt_dt(row.get("er_leave_datetime") or row.get("disc_date_er"), date_serv)
        opd_clinic_type = "E" if er_fin else "G"

        time_finished = _fmt_dt(row.get("time_finished"), date_serv)
        if not time_finished:
            svc = [
                s
                for s in vn_stages
                if s.get("stage_code") == "SERVICE" and s.get("time_end")
            ]
            if svc:
                svc.sort(key=lambda s: s["time_check"], reverse=True)
                time_finished = svc[0].get("time_end")
        if not time_finished:
            time_finished = er_fin

        time_serv = str(row.get("time_serv") or "00:00:00").strip()
        if len(time_serv) == 5:
            time_serv += ":00"
        time_regis = f"{date_serv} {time_serv}".strip() if date_serv else None

        visit = {
            "visit_id": f"{hcode}-{vn}",
            "hospcode": hcode,
            "vn": vn,
            "visit_date": date_serv,
            "time_regis": time_regis,
            "time_finished": time_finished,
            "service_type": row.get("typein"),
            "triage_level": row.get("triage_level") or row.get("emergency") or row.get("triage"),
            "clinic": row.get("clinic_code") or row.get("clinic"),
            "clinic_code": row.get("clinic_local_code"),
            "clinic_name": row.get("clinic_local_name") or row.get("clinic_name"),
            "clinic_code_standard": row.get("clinic_code"),
            "clinic_type": row.get("clinic_type") or opd_clinic_type,
            "result_code": row.get("type_out") or row.get("typeout"),
            "result_code_local": row.get("result_code_local"),
            "opd_visit_timestamp": opd_ts,
            "diagnosis_opd": diags_by_vn.get(vn, []),
            "data_source": "HIS Connect",
        }
        visit["rowBytes"] = len(json.dumps(visit, ensure_ascii=False, default=str).encode("utf-8"))
        assembled.append(visit)
    return assembled


def read(cfg, hospcode: str, visit_date: date, sqls: dict[str, str]):
    v_stmt = check_sql(sqls["visits"])
    s_stmt = check_sql(sqls["stages"])
    d_stmt = check_sql(sqls["diag"])
    args = {"visit_date": visit_date}
    with connect(cfg) as db, db.cursor() as c:
        c.execute("SET SESSION max_statement_time=90")
        c.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        c.execute(v_stmt, args)
        visits = c.fetchmany(50001)
        if len(visits) > 50000:
            raise ValueError("จำนวน Visit เกิน 50,000 แถว ตรวจสอบเงื่อนไข SQL")
        c.execute(s_stmt, args)
        stages = c.fetchmany(250001)
        if len(stages) > 250000:
            raise ValueError("จำนวน Timestamp เกิน 250,000 แถว ตรวจสอบเงื่อนไข SQL")
        c.execute(d_stmt, args)
        diags = c.fetchmany(250001)
        if len(diags) > 250000:
            raise ValueError("จำนวน Diagnosis เกิน 250,000 แถว ตรวจสอบเงื่อนไข SQL")
    rows = assemble(visits, stages, diags, hospcode)
    summary = {
        "visits": len(rows),
        "stages": sum(len(r["opd_visit_timestamp"]) for r in rows),
        "diags": sum(len(r["diagnosis_opd"]) for r in rows),
    }
    digest = hashlib.sha256(
        json.dumps(rows, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    return rows, summary, digest


def _local_ip() -> str:
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return "127.0.0.1"


def _source_agent(hospcode: str, version: str) -> str:
    return (
        f"HISConnect-{version}-waitingtime-{hospcode or 'hosp'}-"
        f"{int(time.time() * 1000)}-{secrets.token_hex(4)}"
    )


def _is_rejected_body(body) -> tuple[bool, str]:
    if not isinstance(body, dict):
        return False, ""
    if body.get("ok") is False or body.get("success") is False:
        return True, str(body.get("message") or body.get("error") or "ปลายทางปฏิเสธข้อมูล")
    code = body.get("statusCode") or body.get("status")
    if isinstance(code, int) and code >= 400:
        return True, str(body.get("message") or body.get("error") or f"HTTP {code}")
    rejected = body.get("rejected")
    if isinstance(rejected, list) and len(rejected) > 0:
        return True, f"ปฏิเสธ {len(rejected)} รายการ"
    if isinstance(rejected, int) and rejected > 0:
        return True, f"ปฏิเสธ {rejected} รายการ"
    if body.get("error"):
        return True, str(body["error"])
    return False, ""


def _clip(text: str, limit: int = 240) -> str:
    return " ".join(str(text or "").split())[:limit]


def transmit(
    base_url: str,
    api_key: str,
    secret_key: str,
    hospcode: str,
    rows: list[dict],
    version: str = "1.2.0",
) -> tuple[str, dict]:
    base = validate_url(base_url)
    if not rows:
        return "ok", {"rows": 0, "chunks": 0, "http_status": None, "reason": "ไม่มีข้อมูล Visit ในวันที่เลือก"}
    chunk_size = 200
    total_chunks = (len(rows) + chunk_size - 1) // chunk_size
    now_str = datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")
    login_payload = {
        "ip": _local_ip(),
        "apiKey": api_key,
        "secretKey": secret_key,
        "hospcode": hospcode,
        "processPid": os.getpid(),
        "dateTime": now_str,
        "sourceApiName": "HIS-connect",
        "apiVersion": version,
        "subVersion": "waitingtime",
        "hisProvider": "HOSxPv4",
    }
    chunks_ok = 0
    try:
        with httpx.Client(timeout=45, follow_redirects=False) as client:
            auth_res = client.post(
                f"{base}/login/api-key",
                json=login_payload,
                headers={
                    "Content-Type": "application/json",
                    "Source-Agent": _source_agent(hospcode, version),
                },
            )
            if auth_res.status_code in (400, 401, 403, 422):
                msg = ""
                try:
                    msg = _clip(auth_res.json().get("message") or "")
                except Exception:
                    pass
                return "rejected", {
                    "rows": len(rows),
                    "chunks": 0,
                    "chunks_total": total_chunks,
                    "http_status": auth_res.status_code,
                    "reason": msg or "API Key / Secret Key ไม่ผ่านการยืนยันตัวตน",
                }
            if not (200 <= auth_res.status_code < 300):
                return "failed", {
                    "rows": len(rows),
                    "chunks": 0,
                    "chunks_total": total_chunks,
                    "http_status": auth_res.status_code,
                    "reason": f"เซิร์ฟเวอร์ login ตอบกลับ HTTP {auth_res.status_code}",
                }
            token = ""
            try:
                token = str(auth_res.json().get("token") or "").strip()
            except Exception:
                token = ""
            if not token:
                return "rejected", {
                    "rows": len(rows),
                    "chunks": 0,
                    "chunks_total": total_chunks,
                    "http_status": auth_res.status_code,
                    "reason": "ไม่ได้รับ JWT Token จากปลายทาง",
                }

            last_status = 200
            for i in range(0, len(rows), chunk_size):
                chunk = rows[i : i + chunk_size]
                compressed = gzip.compress(
                    json.dumps({"data": chunk}, ensure_ascii=False, default=str).encode("utf-8")
                )
                res = client.post(
                    f"{base}/service-time/save-service-time",
                    content=compressed,
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {token}",
                        "Content-Encoding": "gzip",
                        "Source-Agent": _source_agent(hospcode, version),
                    },
                )
                last_status = res.status_code
                body = None
                try:
                    body = res.json()
                except Exception:
                    body = None
                if res.status_code in (400, 401, 403, 422):
                    reason = (
                        _clip(body.get("message") or body.get("error") or "")
                        if isinstance(body, dict)
                        else ""
                    )
                    return "rejected", {
                        "rows": len(rows),
                        "chunks": chunks_ok,
                        "chunks_total": total_chunks,
                        "http_status": res.status_code,
                        "reason": reason or f"ปลายทางปฏิเสธข้อมูล (HTTP {res.status_code})",
                    }
                if not (200 <= res.status_code < 300):
                    return "failed", {
                        "rows": len(rows),
                        "chunks": chunks_ok,
                        "chunks_total": total_chunks,
                        "http_status": res.status_code,
                        "reason": f"ปลายทางตอบกลับ HTTP {res.status_code}",
                    }
                rejected, rej_msg = _is_rejected_body(body)
                if rejected:
                    return "rejected", {
                        "rows": len(rows),
                        "chunks": chunks_ok,
                        "chunks_total": total_chunks,
                        "http_status": res.status_code,
                        "reason": _clip(rej_msg),
                    }
                chunks_ok += 1
            return "ok", {
                "rows": len(rows),
                "chunks": chunks_ok,
                "chunks_total": total_chunks,
                "http_status": last_status,
            }
    except httpx.HTTPError as exc:
        return "failed", {
            "rows": len(rows),
            "chunks": chunks_ok,
            "chunks_total": total_chunks,
            "reason": f"เชื่อมต่อปลายทางไม่ได้ ({type(exc).__name__})",
        }
