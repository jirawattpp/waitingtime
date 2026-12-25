import os, tempfile
from datetime import date, datetime, timedelta
from unittest.mock import patch
import pytest, httpx
from fastapi.testclient import TestClient

tmp = tempfile.TemporaryDirectory()
os.environ.update(
    DATA_MODE="demo",
    DB_PASSWORD="",
    LOCAL_DB=tmp.name + "/sample.db",
    NO_TIMER="1",
    ADMIN_PASSWORD="testing-only-long",
)
import main as m
from engine import aggregate, payload, Settings, today, GROUPS

day = today() - timedelta(days=1)


def test_groups():
    s = Settings()
    rows = [
        dict(
            dept="01",
            registered=datetime.combine(day, datetime.min.time()).replace(hour=h),
            appointed=a,
            investigated=i,
            admitted=False,
            delivery=False,
            screen=10,
            doctor=20,
            drug=30,
        )
        for a in [1, 0]
        for i in [0, 1]
        for h in [11, 12]
    ]
    rows[0]["admitted"] = True
    rows[1]["delivery"] = True
    rows[2]["drug"] = None
    rows[3]["screen"] = -1
    data = aggregate(day, s, rows, {"01": 7})
    p = payload(day, s, data)
    assert len(p) == 32 and all(len(r) == 9 for r in p)
    assert [r["patient_group"] for r in p[:8]] == GROUPS
    assert p[0]["patient_count"] == 0 and all(r["patient_count"] == 1 for r in p[1:8])
    assert p[0]["avg_wait_doctor"] is None and p[1]["avg_wait_drug"] == 0
    assert p[2]["avg_wait_drug"] is None and p[3]["avg_wait_screen"] is None
    assert p[8]["patient_count"] == 0 and p[8]["avg_wait_screen"] is None
    assert not data["issues"] and len(data["warnings"]) == 2


def test_timer():
    t = m.now().replace(hour=2, minute=0)
    assert m.due(Settings().send, None, t)
    assert not m.due(Settings().refresh, (t - timedelta(minutes=14)).isoformat(), t)
    assert m.due(Settings().refresh, (t - timedelta(minutes=15)).isoformat(), t)
    assert not m.due(Settings().send, t.isoformat(), t)


@pytest.fixture(scope="module")
def client():
    with TestClient(m.app) as c:
        yield c


headers = {"X-WT": "1"}


def test_auth(client):
    assert client.get("/health").json()["version"] == m.app.version == m.APP_VERSION
    assert client.get("/admin", follow_redirects=False).status_code == 307
    for k in ["admin", "preview"]:
        assert client.get("/api/" + k).status_code == 401
    for k in ["settings", "send", "rebuild"]:
        assert client.post("/api/" + k, headers=headers, json={}).status_code == 401
    assert client.post("/api/login", json={}).status_code == 403
    assert (
        client.post("/api/login", headers=headers, json={"password": "bad"}).status_code
        == 401
    )


def test_preview(client):
    assert client.post(
        "/api/login", headers=headers, json={"password": m.password}
    ).is_success
    assert client.get("/admin/settings").is_success
    q = f"?start={day}&end={day}"
    s = client.get("/api/admin" + q).json()["config"]
    assert (
        client.post(
            "/api/settings", json={**s, "test": False}, headers=headers
        ).status_code
        == 422
    )
    assert client.post("/api/settings", json=s, headers=headers).is_success
    with patch.object(m, "source", side_effect=RuntimeError):
        result = client.get("/api/dashboard" + q).json()
    p = client.post("/api/prepare?day=" + str(day), headers=headers).json()
    assert not p["issues"]
    assert [r["count"] for r in result["days"][0]["stats"]] == [
        r["patient_count"] for r in p["rows"]
    ]
    with patch.object(m.httpx, "post") as post:
        assert (
            client.post(
                f"/api/send?day={day}&token={p['token']}", headers=headers
            ).status_code
            == 403
        )
        post.assert_not_called()
    with m.exclusive():
        assert client.post("/api/rebuild" + q, headers=headers).status_code == 409
    with patch.object(m, "source", side_effect=TimeoutError):
        assert not m.calculate(day, m.config())
        assert (
            client.get("/api/dashboard" + q).json()["days"][0]["stats"]
            == result["days"][0]["stats"]
        )
        assert m.preview(day, m.config())["issues"]
    assert m.calculate(day, m.config())
    client.post("/api/logout", headers=headers)
    assert client.get("/api/admin" + q).status_code == 401


@pytest.mark.parametrize(
    "offset,response,status",
    [
        (2, None, "unknown"),
        (3, {"success": True}, "ok"),
        (4, {"success": False}, "unknown"),
    ],
)
def test_network(client, monkeypatch, offset, response, status):
    s = m.config()
    s.code = "11256"
    d = today() - timedelta(days=offset)
    assert m.calculate(d, s)
    monkeypatch.setenv("ALLOW_LIVE", "yes")
    monkeypatch.setattr(m, "DEMO", False)
    with patch.object(
        m.httpx,
        "post",
        side_effect=httpx.ReadTimeout("timeout") if response is None else None,
        return_value=httpx.Response(200, json=response),
    ) as post:
        assert m.send(d, s) == status
        with pytest.raises(m.HTTPException):
            m.send(d, s)
        assert post.call_count == 1


def teardown_module():
    m.db.dispose()
    tmp.cleanup()


def test_reconcile(client):
    d = today() - timedelta(days=10)
    ident = m.log("send", "unknown", d, rows=[])
    assert m.preview(d, m.config())["changed"]
    assert m.reconcile(ident, False)
    assert not m.preview(d, m.config())["previous"]
    with pytest.raises(m.HTTPException):
        m.reconcile(ident, True)


def test_catchup(client):
    m.put(m.settings, "clock", {"review": str(today() - timedelta(days=5))})
    with patch.object(m, "calculate", return_value=True) as calc:
        m.tick()
        assert calc.call_count == 6
        m.tick()
        assert calc.call_count == 6


def test_reference_and_rounding():
    s = Settings()
    r = dict(
        dept="01",
        registered=datetime.combine(day, datetime.min.time()),
        appointed=1,
        investigated=0,
        admitted=0,
        delivery=0,
        screen=1,
        doctor=10,
        drug=1,
    )
    data = aggregate(day, s, [r, {**r, "screen": 2, "drug": None}], {"01": 3})
    assert data["issues"]["ยอดไม่ตรง 01"] == 1
    assert data["stats"][0]["n"] == [2, 2, 1]
    assert payload(day, s, data)[0]["avg_wait_screen"] == 2


def test_db_and_manual_preview(client, monkeypatch):
    body = dict(
        host="localhost",
        database="hos",
        port=3306,
        user="reader",
        password="temporary-test-pw",
    )
    assert client.post("/api/database", headers=headers, json=body).status_code == 401
    client.post("/api/login", headers=headers, json={"password": m.password})
    with patch.object(m, "registry", return_value=Settings().departments):
        with monkeypatch.context() as ctx:
            ctx.setattr(m, "DEMO", False)
            assert client.post(
                "/api/database?save=true", headers=headers, json=body
            ).is_success
            assert m.connection().password == body["password"]
            assert body["password"] not in str(m.get(m.settings, "xe4"))
            form = client.get(f"/api/admin?start={day}&end={day}").json()["connection"]
            assert "host" not in form and form["has_host"]
            with patch.object(
                m, "registry", return_value=Settings().departments
            ) as lookup:
                assert client.post(
                    "/api/database", headers=headers, json={**body, "host": ""}
                ).is_success
                assert lookup.call_args.args[0].host == body["host"]
                assert form["has_password"] and "password" not in form
                reuse = {**body, "host": "", "password": ""}
                assert client.post(
                    "/api/database", headers=headers, json=reuse
                ).is_success
                assert lookup.call_args.args[0].password == body["password"]
                assert (
                    client.post(
                        "/api/database",
                        headers=headers,
                        json={**reuse, "host": "another-host"},
                    ).status_code
                    == 422
                )
    q = f"?day={day}"
    assert (
        client.post("/api/send" + q + "&token=no", headers=headers).status_code == 409
    )
    preview = client.post("/api/prepare" + q, headers=headers).json()
    assert len(preview["samples"]) == len(preview["rows"]) == 32
    assert (
        client.post(
            "/api/send" + q + "&token=" + preview["token"], headers=headers
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/send" + q + "&token=" + preview["token"], headers=headers
        ).status_code
        == 409
    )


def test_weighted():
    data = {
        "stats": [
            dict(
                code="01",
                name="test",
                group="A1",
                count=i,
                n=[i, 0, 0],
                total=[i * i, 0, 0],
            )
            for i in (1, 4)
        ]
    }
    assert payload(day, Settings(), data)[0]["avg_wait_screen"] == 3
    data["stats"][1]["submit"] = False
    assert payload(day, Settings(), data)[0]["patient_count"] == 1


def test_tick_refreshes_without_opd_auto_send(client):
    t = m.now().replace(hour=3)
    s = m.config()
    s.auto = True
    m.put(m.settings, "clock", {"refresh": None, "review": str(t.date())})
    with (
        patch.object(m, "now", return_value=t),
        patch.object(m, "config", return_value=s),
        patch.object(m, "calculate", return_value=True) as calc,
        patch.object(m, "send") as post,
    ):
        m.tick()
        calc.assert_called_once_with(t.date(), s)
        post.assert_not_called()


def test_login_hint_guards(client, monkeypatch):
    # Default off
    assert client.get("/api/login-hint").json() == {"password": ""}
    # Enabled with loopback host
    monkeypatch.setenv("DEV_PREFILL_PASSWORD", "yes")
    monkeypatch.setenv("ALLOW_LIVE", "no")
    monkeypatch.setenv("DB_PASSWORD", "")
    assert client.get("/api/login-hint", headers={"host": "127.0.0.1:8185"}).json() == {
        "password": m.password
    }
    assert client.get("/api/login-hint", headers={"host": "localhost:8185"}).json() == {
        "password": m.password
    }
    # Blocked when Host is non-local
    assert (
        client.get("/api/login-hint", headers={"host": "192.168.1.10:8185"}).json()
        == {"password": ""}
    )
    # Blocked when ALLOW_LIVE=yes (even in DEMO mode)
    monkeypatch.setenv("ALLOW_LIVE", "yes")
    assert client.get("/api/login-hint", headers={"host": "localhost:8185"}).json() == {
        "password": ""
    }
    monkeypatch.setattr(m, "DEMO", False)
    assert client.get("/api/login-hint", headers={"host": "localhost:8185"}).json() == {
        "password": ""
    }
    monkeypatch.setattr(m, "DEMO", True)
    monkeypatch.setenv("ALLOW_LIVE", "no")
    # Blocked when DB_PASSWORD is set
    monkeypatch.setenv("DB_PASSWORD", "secret")
    assert client.get("/api/login-hint", headers={"host": "localhost:8185"}).json() == {
        "password": ""
    }
    monkeypatch.setenv("DB_PASSWORD", "")
    # Blocked once password is rotated in DB
    prior = m.get(m.settings, "admin_password")
    try:
        m.put(m.settings, "admin_password", {"salt": "00", "hash": "00"})
        assert client.get(
            "/api/login-hint", headers={"host": "localhost:8185"}
        ).json() == {"password": ""}
    finally:
        with m.db.begin() as c:
            c.execute(m.settings.delete().where(m.settings.c.key == "admin_password"))
            if prior is not None:
                c.execute(
                    m.settings.insert().values(key="admin_password", data=prior)
                )


def test_elapsed_time_includes_idle_periods():
    row = dict(
        dept="01",
        registered=datetime.combine(day, datetime.min.time()).replace(
            hour=5, minute=30
        ),
        appointed=1,
        investigated=0,
        admitted=0,
        delivery=0,
        screen=None,
        doctor=None,
        drug=None,
    )
    data = aggregate(
        day,
        Settings(),
        [dict(row, elapsed_sec=v) for v in (270 * 60, 7200, 7201, -1, None)],
        {"01": 5},
    )
    a = m.public_stat(data["stats"][0], 120)
    assert (a["elapsed_n"], a["elapsed_pass"], a["elapsed_sum"]) == (3, 1, 30601)
    assert m.public_stat(data["stats"][0], 270)["elapsed_pass"] == 3
    assert len(payload(day, Settings(), data)[0]) == 9
    assert m.public_stat({}, 120)["elapsed_n"] == 0


def test_password_rotation(client):
    old = m.password
    new = "new-password-for-testing"

    def login(p):
        return client.post("/api/login", json={"password": p}, headers=headers)

    def change(p, n, c):
        return client.post(
            "/api/password",
            json={"current": p, "new": n, "confirm": c},
            headers=headers,
        )

    client.cookies.clear()
    assert change(old, new, new).status_code == 401
    assert login(old).is_success
    assert change("wrong", new, new).status_code == 403
    assert change(old, new, "wrong").status_code == 422
    assert change(old, "tiny", "tiny").status_code == 422
    assert change(old, new, new).is_success and not m.sessions
    m.db.dispose()
    assert login(old).status_code == 401
    assert login(new).is_success
    assert new not in str(m.get(m.settings, "admin_password"))
    assert new not in str(m.history())
    with m.db.begin() as c:
        c.execute(m.settings.delete().where(m.settings.c.key == "admin_password"))


@pytest.mark.parametrize(
    "reply,expected",
    [
        ('200 {"ok":true,"saved":72,"rejected":[]}', True),
        ('200 {"ok":true,"saved":71,"rejected":[]}', False),
        ('200 {"ok":true,"saved":72,"rejected":[{}]}', False),
        ('200 {"ok":false,"saved":72,"rejected":[]}', False),
        ('200 {"ok":true}', False),
        ('500 {"ok":true,"saved":72,"rejected":[]}', False),
        ("ReadTimeout", False),
        ("200 <!doctype html>", False),
    ],
)
def test_receipts(reply, expected):
    assert m.confirmed_receipt(reply, 72) is expected


def test_repair_without_post(client):
    d = today() - timedelta(days=12)
    receipt = '200 {"ok":true,"saved":72,"rejected":[]}'
    idx = m.log("send", "unknown", d, rows=[{}] * 72, response=receipt)
    partial = m.log("send", "unknown", d, rows=[{}] * 73, response=receipt)
    with patch.object(m.httpx, "post") as post:
        m.repair_receipts()
        m.repair_receipts()
        post.assert_not_called()
    fixed = m.history(m.logs.c.id == idx)[0]
    assert fixed["status"] == "ok" and fixed["data"]["response"] == receipt
    assert m.history(m.logs.c.id == partial)[0]["status"] == "unknown"


def test_legacy_schedule(client, monkeypatch):
    initial = m.config().model_dump()
    monkeypatch.setattr(m, "sending_enabled", lambda: True)
    with patch.object(m, "get", return_value={**initial, "test": True, "auto": True}):
        assert not m.config().auto
    with patch.object(m, "get", return_value={**initial, "test": False, "auto": True}):
        assert m.config().auto
    assert "test" not in initial


@pytest.mark.parametrize("method,offset", [("manual", 15), ("auto", 16)])
def test_history_methods(client, monkeypatch, method, offset):
    d = today() - timedelta(days=offset)
    s = m.config()
    s.code = "11256"
    assert m.calculate(d, s)
    monkeypatch.setattr(m, "sending_enabled", lambda: True)
    with patch.object(
        m.httpx,
        "post",
        return_value=httpx.Response(
            200, json={"ok": True, "saved": 32, "rejected": []}
        ),
    ) as post:
        assert m.send(d, s, method=method) == "ok"
        with pytest.raises(m.HTTPException):
            m.send(d, s, method="auto" if method == "manual" else "manual")
        post.assert_called_once()
    summary = m.overview(d, d)
    assert summary["records"][0]["data"]["method"] == method
    assert not summary["missing"]


def test_sql_editor(client, monkeypatch):
    with TestClient(m.app) as anon:
        assert anon.get("/api/sql").status_code == 401
        assert anon.post("/api/sql", headers=headers).status_code == 401
    client.post("/api/login", headers=headers, json={"password": m.password})
    doc = client.get("/api/sql").json()
    parts = doc["parts"]
    assert len(parts) == 14
    url = f"/api/sql?day={day}&base={doc['base']}"

    def send(p, token=""):
        return client.post(url + "&token=" + token, headers=headers, json=p)

    assert send(parts).status_code == 409
    monkeypatch.setattr(m, "DEMO", False)
    monkeypatch.setattr(m, "connection", lambda: None)
    for bad in ["; DELETE FROM x", " INTO OUTFILE 'a'", "/* hidden */", " SLEEP(10)"]:
        assert send({**parts, "output": parts["output"] + bad}).status_code == 422
    assert send({**parts, "admission": "WHERE TRUE"}).status_code == 422
    original = m.get(m.daily, day)
    edited = {**parts, "screening": parts["screening"].replace("MIN(", "MAX(")}
    checked = send(edited).json()
    assert checked["count"] > 0 and checked["token"]
    assert m.get(m.daily, day) == original
    assert send(parts, checked["token"]).status_code == 409
    checked = send(edited).json()
    assert send(edited, checked["token"]).is_success
    assert not m.config().auto
    assert m.config()._parts == edited
    assert send(parts).status_code == 409
    newer = client.get("/api/sql").json()
    assert newer["history"][0]["parts"] == parts
    url = f"/api/sql?day={day}&base={newer['base']}"
    assert send(parts, send(parts).json()["token"]).is_success
    assert m.config()._parts is None


def test_workflow_counts():
    from collections import Counter
    from flow import summarize

    rows = [
        Counter(registered=1, lab=1),
        Counter(doctor_start=1, xray=1),
        Counter(er=1, admitted=1),
        Counter(er=1, referred=1),
        Counter(queued=1, receipt=1, home=1),
        Counter(queued=1, dispensed=1),
    ]
    groups = summarize(rows, [])["groups"]
    all_nodes = groups["all"]["nodes"]
    assert groups["all"]["total"] == 6
    assert groups["er"]["total"] == 2
    assert groups["outpatient"]["total"] == 4
    assert groups["admit"]["total"] == groups["refer"]["total"] == 1
    assert all_nodes["screening"]["wait"] == all_nodes["doctor"]["active"] == 1
    assert all_nodes["pharmacy"]["wait"] == all_nodes["home"]["record"] == 1
    for g in groups.values():
        assert (
            sum(
                sum(v.values())
                for k, v in g["nodes"].items()
                if k not in ("lab", "xray")
            )
            == g["total"]
        )


def test_workflow_cache(client, monkeypatch):
    assert client.get("/flow").status_code == 200
    m.refresh_flow()
    with patch.object(m, "snapshot", side_effect=OSError("offline")) as stub:
        old = client.get("/api/flow").json()
        assert old["groups"]["all"]["total"] == 459
        assert stub.call_count == 0
        m.refresh_flow()
        result = client.get("/api/flow").json()
        assert result["failed"] and result["groups"] == old["groups"]
        monkeypatch.setattr(m, "today", lambda: day)
        assert "groups" not in client.get("/api/flow").json()


def test_diagram_mapping(client):
    from flow import mapped, NODES

    with TestClient(m.app) as anon:
        assert anon.get("/api/diagram").status_code == 401
        assert anon.post("/api/diagram", headers=headers, json={}).status_code == 401
        assert (
            anon.get("/admin/flow", follow_redirects=False).headers["location"]
            == "/login?flow"
        )
    client.post("/api/login", headers=headers, json={"password": m.password})
    item = {
        "boxes": [{"id": "box_000000000abc", "name": "Clinic", "color": "#123456"}],
        "positions": [[200, 200]] * (len(NODES) + 1),
        "edges": [[0, 13, "link", 0]],
        "pairs": {"999": "home", "062": "box_000000000abc"},
        "enabled": True,
    }
    for bad in (
        {"pairs": {"999": "er"}},
        {"edges": [[0, 14, "", 0]]},
        {"edges": [[2, 2, "", 0]]},
    ):
        assert (
            client.post(
                "/api/diagram", headers=headers, json={**item, **bad}
            ).status_code
            == 422
        )
    assert client.post("/api/diagram", headers=headers, json=item).is_success
    assert client.post("/api/diagram", headers=headers, json=item).status_code == 409
    public = client.get("/api/flow").json()
    assert (
        not ({"locations", "rooms"} & public.keys())
        and "pairs" not in public["diagram"]
    )
    g = mapped(
        [
            ["999", 0, 1, 0, 2],
            ["999", 0, 0, 0, 4],
            ["062", 1, 0, 0, 3],
            ["", 0, 0, 0, 5],
        ],
        item,
    )["groups"]["all"]
    assert g["total"] == 14 and g["unmapped"] == 5
    assert g["nodes"]["admit"]["record"] == 2 and g["nodes"]["home"]["record"] == 4
    assert g["nodes"]["box_000000000abc"]["record"] == 3


def test_hourly_history(client, monkeypatch):
    base = datetime(2026, 1, 1, 0, 0, tzinfo=m.TZ)
    monkeypatch.setattr(m, "now", lambda: base)
    monkeypatch.setattr(m, "today", lambda: base.date())
    m.put(m.settings, "diagram", {"revision": "before", "pairs": {"999": "home"}})

    def store(offset, n):
        t = base + timedelta(minutes=offset)
        m.save_flow(
            t.date(),
            dict(
                time=t.isoformat(),
                groups={"all": {"total": n}},
                rooms={"private": "x"},
                locations=[],
            ),
        )

    store(-1500, 9)
    store(-1440, 10)
    store(-60, 11)
    m.put(m.settings, "diagram", {"revision": "after"})
    store(-55, 12)
    store(0, 13)
    store(5, 14)
    latest = client.get("/api/flow").json()
    assert latest["groups"]["all"]["total"] == 14
    assert len(latest["hours"]) == 25
    assert latest["hours"][0] == "2025-12-31T00"
    assert "2025-12-30T23" in latest["dates"]
    archive = client.get("/api/flow?calendar_day=2025-12-30&hour=2025-12-30T23").json()
    assert archive["groups"]["all"]["total"] == 9
    assert len(archive["hours"]) == 24 and archive["hours"][0] == "2025-12-30T00"
    assert m.flow_data("2025-12-31T00")["groups"]["all"]["total"] == 10
    saved = client.get("/api/flow?hour=2025-12-31T23").json()
    assert saved["diagram"] == {"revision": "before"}
    assert saved["groups"]["all"]["total"] == 11
    assert not {"locations", "rooms"} & saved.keys()
    assert "groups" not in m.flow_data("2025-12-31T22")
    assert m.flow_data("2026-01-01T00")["groups"]["all"]["total"] == 13


def test_provincial_instrument_sql():
    import sqlite3
    from instrument import query, validate

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.create_function("if", 3, lambda test, a, b: a if test else b)
    db.create_function("year", 1, lambda x: int(x[:4]))
    db.create_function("month", 1, lambda x: int(x[5:7]))
    db.create_function("concat", 2, lambda a, b: a + b if b is not None else None)
    db.executescript("""
        create table opdconfig(hospitalcode text);
        insert into opdconfig values ('11256');
        create table opitemrece(rxdate text,hn text,qty int,sum_price real,vn text,an text,pttype text,icode text);
        create table pttype(pttype text,hipdata_code text);
        create table nondrugitems(icode text,nhso_adp_code text);
        insert into pttype values('74','WEL'),('1','OFC'),('2','LGO'),('3','SSS');
        insert into nondrugitems values('a','8307'),('b','8706'),('c','9999');
        insert into opitemrece values
        ('2025-09-30','z',1,100,'1',null,'1','a'),
        ('2025-10-01','x',1,100,'1',null,'74','a'),
        ('2025-10-01','x',2,200,'1',null,'74','b'),
        ('2026-09-30','x',1,120,'2','1','1','a'),
        ('2026-09-30','x',1,125,'3','1','1','a'),
        ('2026-09-30','y',1,130,'4',null,'2','a'),
        ('2026-09-30','y',1,135,'5',null,'3','a'),
        ('2026-09-30','y',1,140,'6',null,'99','a'),
        ('2026-09-30','z',1,100,'7',null,'3','c'),
        ('2026-10-01','z',1,100,'8',null,'1','a');
    """)
    sql = query(2569, datetime(2026, 12, 17).date())
    assert "n.billcode" not in sql and sql.count("n.nhso_adp_code") == 5
    # SQLite lacks MariaDB WITH ROLLUP. Expand its two per-year levels for this fixture.
    prefix, rest = sql.split("  select b.fy, b.billcode, b.fund,")
    block, suffix = rest.split("  group by b.fy, b.billcode, b.fund with rollup")
    expanded = (
        prefix
        + "  union all ".join(
            "select b.fy, " + head + "," + block + " group by b.fy" + tail
            for head, tail in [
                ("b.billcode,b.fund", ",b.billcode,b.fund"),
                ("b.billcode,null", ",b.billcode"),
                ("null,null", ""),
            ]
        )
        + suffix
    )
    rows, issues = validate(db.execute(expanded).fetchall(), 2569, "11256")
    db.close()
    assert not issues
    result = {(r["billcode"], r["fund"]): r for r in rows}
    assert set(f for b, f in result) == {
        "ALL",
        "OFC",
        "SSS",
        "LGO",
        "OTHER",
        "UCS",
        "DIS",
    }
    assert result["8706", "DIS"]["qty"] == 2 and result["8307", "UCS"]["qty"] == 1
    total = result["ALL", "ALL"]
    assert (
        total["person_count"],
        total["visit_count"],
        total["qty"],
        total["amount"],
    ) == (2, 5, 8, "950.00")


def test_instrument_delivery(client, monkeypatch):
    from instrument import FIELDS, URL

    with TestClient(m.app) as anon:
        assert anon.get("/api/instrument").status_code == 401
        assert (
            anon.post(
                "/api/instrument/send?year=2569", json={}, headers=headers
            ).status_code
            == 401
        )
    client.post("/api/login", headers=headers, json={"password": m.password})
    url = "/api/instrument/"

    def post(action, **body):
        return client.post(url + action + "?year=2569", headers=headers, json=body)

    assert post("preview").status_code == 409
    s = Settings()
    s.code = "11256"
    monkeypatch.setattr(m, "config", lambda: s)
    monkeypatch.setattr(m, "DEMO", False)
    monkeypatch.setenv("ALLOW_LIVE", "yes")
    monkeypatch.setattr(m, "connection", lambda: None)
    rows = [
        dict(zip(FIELDS, ["11256", 2569, b, f, 1, 1, 2, 105.75]))
        for b in ("8307", "ALL")
        for f in ("LGO", "ALL")
    ]
    monkeypatch.setattr(m.instrument, "read", lambda *_: rows)
    with patch.object(
        m.httpx,
        "post",
        return_value=httpx.Response(200, json={"ok": True, "saved": 4, "rejected": []}),
    ) as send:
        p = post("preview").json()
        assert not p["errors"] and not send.called
        assert post("send", token=p["token"], confirm="2570").status_code == 409
        p = post("preview").json()
        assert post("send", token=p["token"], confirm="2569").json()["status"] == "ok"
        assert post("send", token=p["token"], confirm="2569").status_code == 409
        assert not post("preview").json()["token"]
        assert send.call_count == 1 and send.call_args.args == (URL,)
        assert send.call_args.kwargs["content"].decode().splitlines()[0] == ",".join(
            FIELDS
        )


def test_instrument_calendar():
    from instrument import DeliverySchedule

    t = datetime(2028, 2, 1, 10, tzinfo=m.TZ)
    monthly = DeliverySchedule(frequency="monthly", monthday=31, at="05:15")
    assert monthly.following(t) == datetime(2028, 2, 29, 5, 15, tzinfo=m.TZ)
    assert monthly.following(t.replace(year=2027)).day == 28
    assert monthly.following(monthly.following(t)).day == 31
    weekly = DeliverySchedule(weekday=t.weekday(), at="10:00")
    assert weekly.following(t) == t + timedelta(days=7)


def test_instrument_timer(client, monkeypatch):
    from instrument import FIELDS

    url = "/api/instrument/schedule?year=2570"
    plan = dict(enabled=True, frequency="monthly", monthday=31, at="04:30")
    with TestClient(m.app) as anon:
        assert anon.post(url, json=plan, headers=headers).status_code == 401
    client.post("/api/login", headers=headers, json={"password": m.password})
    t = datetime(2027, 2, 1, 3, tzinfo=m.TZ)
    monkeypatch.setattr(m, "now", lambda: t)
    monkeypatch.setattr(m, "today", lambda: t.date())
    assert client.post(url, json=plan, headers=headers).status_code == 409
    s = Settings()
    s.code = "11256"
    monkeypatch.setattr(m, "config", lambda: s)
    monkeypatch.setattr(m, "DEMO", False)
    monkeypatch.setenv("ALLOW_LIVE", "yes")
    monkeypatch.setattr(m, "connection", lambda: None)
    rows = [
        dict(zip(FIELDS, ["11256", 2570, b, f, 1, 1, 1, 200]))
        for b in ("8307", "ALL")
        for f in ("OFC", "ALL")
    ]
    monkeypatch.setattr(m.instrument, "read", lambda *_: rows)
    assert client.post(url, json=plan, headers=headers).is_success
    assert not m.instrument_info(2569)["schedule"]["enabled"]
    with patch.object(
        m.httpx,
        "post",
        return_value=httpx.Response(200, json={"ok": True, "saved": 4, "rejected": []}),
    ) as send:
        m.instrument_tick()
        assert not send.called
        t = t.replace(day=28, hour=5)
        m.instrument_tick()
        m.instrument_tick()
        assert send.call_count == 1
        assert m.instrument_logs(2570)[0]["data"]["method"] == "auto"
        t = t.replace(month=3, day=31)
        m.instrument_tick()
        assert send.call_count == 1
        assert m.instrument_info(2570)["runs"][0]["status"] == "skipped"
        t = t.replace(month=4, day=30)
        send.side_effect = httpx.ReadTimeout("timeout")
        for r in rows:
            r["amount"] = 201
        m.instrument_tick()
        assert m.instrument_logs(2570)[0]["status"] == "unknown"
        t = t.replace(month=5, day=31)
        m.instrument_tick()
        assert m.instrument_info(2570)["runs"][0]["status"] == "blocked"
        assert send.call_count == 2
        assert client.post(
            url, json={**plan, "enabled": False}, headers=headers
        ).is_success


def test_report_contract():
    import reports as r
    from engine import sql_parts, query, version, check_query

    old = sql_parts()
    whole = {"sql": query(old)}
    check_query(whole)
    assert version(whole) == version(old)
    for url in (
        "http://datacenter.plkhealth.go.th/a",
        r.ROOT + "../a",
        r.ROOT + "a?key=x",
        "https://datacenter.plkhealth.go.th.example.com/a",
    ):
        with pytest.raises(ValueError):
            r.Report(name="x", url=url)
    for sql in (
        "select hn from ovst",
        "SELECT count(*) FROM ovst; DELETE FROM ovst",
        "SELECT count(*) INTO OUTFILE 'x' FROM ovst",
        "SELECT count(*) FROM ovst WHERE vstdate=':start_date'",
    ):
        with pytest.raises(ValueError):
            r.statement(sql)
    assert r.statement(r.GEAR).count("%(start_date)s") == 2
    with pytest.raises(ValueError):
        r.validate([dict(hn="1", total=1)], [], "11256")
    report = r.Report(
        name="x",
        url=r.OPD,
        frequency="monthly",
        monthday=31,
        clock="09:00",
        period="previous",
    )
    assert report.following(datetime(2026, 2, 2)) == datetime(2026, 2, 28, 9)
    assert report.bounds(datetime(2026, 3, 10).date(), "11256")["end_date"].day == 28
    report.frequency = "weekly"
    assert report.following(datetime(2026, 2, 2, 10)) == datetime(2026, 2, 9, 9)
    report.delete_url = r.instrument.URL
    with pytest.raises(ValueError):
        report.deletion(report.bounds(day, "11256"), "")
    with patch.object(httpx, "post") as post:
        report.wire = "wrapped"
        r.post(report, [dict(total=2)], {})
        assert post.call_args.kwargs["json"] == {"rows": [{"total": 2}]}
        assert not post.call_args.kwargs["follow_redirects"]


def test_custom_report(client, monkeypatch):
    import reports

    with TestClient(m.app) as anon:
        assert anon.get("/api/reports").status_code == 401
    client.post("/api/login", headers=headers, json={"password": m.password})
    monkeypatch.setattr(m, "DEMO", False)
    monkeypatch.setenv("ALLOW_LIVE", "yes")
    monkeypatch.setattr(m, "config", lambda: Settings(code="11256"))
    monkeypatch.setattr(m, "connection", lambda: None)
    monkeypatch.setattr(reports, "read", lambda *args: [dict(total=12)])

    def post(path="", **data):
        return client.post("/api/reports" + path, headers=headers, json=data)

    base = client.get("/api/reports").json()
    assert {"opd", "instrument"} <= {x["id"] for x in base}
    spec = dict(
        name="demo",
        url=reports.ROOT + "example/data",
        delete_url=reports.instrument.URL,
        sql="select count(*) as total from ovst",
        auth="key",
        auto=True,
        scope="fiscal",
    )
    copy = post("?imported=true", spec=spec, secret="fake").json()
    assert not m.definition(copy).enabled and not m.get(m.catalog, copy)["secret"]
    k = post(spec=spec, secret="fake").json()
    assert not m.definition(k).auto and "fake" not in client.get("/api/reports").text

    def action(a, **data):
        return post("/" + k + "/" + a, **data)

    assert action("send").status_code == 409
    preview = action("preview").json()
    assert preview["columns"][0]["name"] == "total"
    spec["columns"] = preview["columns"]
    post("?key=" + k, spec=spec)
    assert action("send", token=preview["token"]).status_code == 409
    assert post("?key=" + k, spec=spec).status_code == 409
    preview = action("preview").json()
    with patch.object(
        httpx,
        "post",
        return_value=httpx.Response(200, json={"ok": True, "saved": 1, "rejected": []}),
    ) as send:
        assert action("send", token=preview["token"]).json() == "ok"
        assert send.call_args.kwargs["headers"]["X-API-Key"] == "fake"
        assert (
            action("send", token=action("preview").json()["token"]).json() == "skipped"
        )
        assert post("?key=" + k, spec=spec).json() == k
        entry = m.get(m.catalog, k)
        assert entry["spec"]["auto"]
        entry["next"] = (m.now() - timedelta(hours=1)).isoformat()
        m.put(m.catalog, k, entry)
        m.report_tick()
        assert send.call_count == 1
        assert m.report_history(k)[0]["data"]["method"] == "auto"
        send.side_effect = httpx.ReadTimeout("timeout")
        monkeypatch.setattr(reports, "read", lambda *args: [dict(total=14)])
        assert (
            action("send", token=action("preview").json()["token"]).json() == "unknown"
        )
        assert (
            action("send", token=action("preview").json()["token"]).json() == "skipped"
        )
        assert send.call_count == 2
    with patch.object(
        httpx, "delete", return_value=httpx.Response(200, json={"ok": True})
    ) as delete:
        assert action("scope").status_code == 422
        token = action("scope", year=2569).json()["token"]
        assert (
            action("delete", token=token, year=2569, confirm="wrong").status_code == 409
        )
        assert not delete.called
        token = action("scope", year=2569).json()["token"]
        assert action("delete", token=token, year=2569, confirm="demo").json() == "ok"
        assert delete.call_args.kwargs["params"] == dict(
            hospcode="11256", fiscal_year=2569
        )


def test_road_protocol():
    a = m.accident
    cmd = a.statement(a.SQL) % dict(start_date="a", end_date="b")
    assert "LIKE 'V%'" in cmd and "%H:%i:%s" in cmd
    with pytest.raises(ValueError):
        a.statement(a.SQL + "; DELETE FROM ovst")
    r = dict.fromkeys(a.FIELDS)
    r.update(
        hoscode="11256",
        cid="001",
        patient_name="example",
        visit_date="2026-12-22",
        visit_time="10:00:00",
        source="auto",
    )
    rows, summary, _ = a.prepare([r, r, dict(r, cid=None)], "11256")
    assert summary["overlap"] == summary["invalid"] == 1
    with patch.object(
        httpx.Client, "post", side_effect=[httpx.Response(n) for n in [201, 400, 200]]
    ) as send:
        state, data = a.transmit(rows, summary, "11256", "demo", "mock")
        assert state == "partial" and data["saved"] == 1
        assert send.call_args.kwargs["json"]["num_pt_case"] == 1
        assert "Authorization" not in send.call_args.kwargs["headers"]
    with patch.object(httpx.Client, "post", return_value=httpx.Response(401)) as send:
        assert a.transmit(rows, summary, "11256", "demo", "mock")[0] == "unauthorized"
        assert send.call_count == 1


def test_road_admin(client, monkeypatch):
    url = "/api/accident"
    client.cookies.clear()
    assert client.get(url).status_code == 401
    assert client.post(
        "/api/login", headers=headers, json={"password": m.password}
    ).is_success

    def post(path, **data):
        return client.post(url + "/" + path, headers=headers, json=data)

    assert post("settings", token="fake-test-only").is_success
    assert post("settings", token="").json()["has_token"]
    assert "fake-test-only" not in client.get(url).text + str(m.campaign())
    assert post("send").status_code == 409
    monkeypatch.setattr(m, "sending_enabled", lambda: True)
    monkeypatch.setattr(
        m, "road_fetch", lambda *a: ([], dict(total=0, invalid=0), "same")
    )
    with patch.object(
        m.accident, "transmit", return_value=("ok", dict(saved=0))
    ) as send:
        proof = post(f"preview?start={day}&end={day}").json()["token"]
        assert post("send", token=proof).is_success
        assert post("send", token=proof).status_code == 409
        assert send.call_count == 1
        assert client.get(url).json()["logs"][0]["status"] == "ok"
    assert not post("settings", clear=True).json()["has_token"]


def test_instrument_sql_endpoint(client):
    client.cookies.clear()
    assert client.post(
        "/api/login", headers=headers, json={"password": m.password}
    ).is_success
    info = client.get("/api/instrument").json()
    default_sql = m.reports.GEAR.strip()
    assert info["raw_sql"] == default_sql
    assert info["default_sql"] == default_sql

    # Reject non-SELECT, multi-statement, and missing :start_date/:end_date SQL without mutating state
    m.put(
        m.settings,
        "instrument_schedules",
        {"2569": dict(m.instrument.DeliverySchedule(enabled=True).model_dump(), next="2026-12-26T02:00:00+07:00")},
    )
    try:
        for bad in (
            "DELETE FROM ovst",
            "SELECT COUNT(*) FROM ovst; SELECT 1",
            "SELECT COUNT(*) AS qty FROM ovst",
        ):
            r = client.post(
                "/api/instrument/sql",
                headers=headers,
                json={"sql": bad, "base": default_sql},
            )
            assert r.status_code == 422
            assert client.get("/api/instrument").json()["raw_sql"] == default_sql
            assert m.get(m.settings, "instrument_schedules")["2569"]["enabled"]

        custom = "SELECT :hospcode AS hospcode, :fiscal_year AS fiscal_year, COUNT(*) AS qty FROM ovst WHERE vstdate BETWEEN :start_date AND :end_date"
        ok = client.post(
            "/api/instrument/sql",
            headers=headers,
            json={"sql": custom, "base": default_sql},
        )
        assert ok.status_code == 200
        updated = client.get("/api/instrument").json()
        assert updated["raw_sql"] == custom
        assert not m.get(m.settings, "instrument_schedules")["2569"]["enabled"]

        # Stale base -> 409 conflict without mutating SQL
        stale = client.post(
            "/api/instrument/sql",
            headers=headers,
            json={"sql": default_sql, "base": default_sql},
        )
        assert stale.status_code == 409
        assert client.get("/api/instrument").json()["raw_sql"] == custom

        # Restore default with current base
        restored = client.post(
            "/api/instrument/sql",
            headers=headers,
            json={"sql": default_sql, "base": custom},
        )
        assert restored.status_code == 200
        assert client.get("/api/instrument").json()["raw_sql"] == default_sql
    finally:
        m.put(m.settings, "instrument_schedules", {})


def test_settings_save_not_deadlocked_by_legacy_opd_auto(client, monkeypatch):
    client.cookies.clear()
    assert client.post(
        "/api/login", headers=headers, json={"password": m.password}
    ).is_success
    prior = m.config().model_dump()
    try:
        monkeypatch.setattr(m, "DEMO", False)
        monkeypatch.setenv("ALLOW_LIVE", "yes")
        m.put(m.settings, "config", dict(prior, auto=True))
        updated = dict(prior, code="00000")
        r = client.post("/api/settings", headers=headers, json=updated)
        assert r.status_code == 200
        assert not m.config().auto
    finally:
        m.put(m.settings, "config", prior)


def test_heatmap_logic_and_api(client):
    from flow import build_heatmap

    d1 = date(2026, 12, 24)
    d2 = date(2026, 12, 25)

    def snap(total, home=0, admit=0, refer=0):
        return {
            "groups": {
                "all": {
                    "total": total,
                    "nodes": {
                        "home": {"record": home},
                        "admit": {"record": admit},
                        "refer": {"record": refer},
                    },
                },
                "outpatient": {"total": total, "nodes": {"home": {"record": home}}},
                "er": {"total": 0, "nodes": {}},
                "admit": {"total": admit, "nodes": {}},
                "refer": {"total": refer, "nodes": {}},
            }
        }

    rows = {
        "2026-12-24T08": snap(10, home=2),
        "2026-12-24T09": snap(45, home=10, admit=2, refer=1),
        "2026-12-24T10": snap(70, home=30),
        # gap at 11:00 -> hour 10 arrival must be None, hour 11 arrival must be None
        "2026-12-24T12": snap(120, home=80),
        "2026-12-25T08": snap(5, home=1),
    }
    live = dict(day="2026-12-25", time="2026-12-25T08:35:00+07:00", **snap(23, home=4))
    hm = build_heatmap(rows, [d1, d2], "all", live=live, today_day=d2)
    assert hm["days"] == ["2026-12-24", "2026-12-25"]
    # Day 1 arrivals: hour 8 -> 45-10=35, hour 9 -> 70-45=25, hour 10 -> None (missing 11)
    assert hm["arrivals"][0][8] == 35
    assert hm["arrivals"][0][9] == 25
    assert hm["arrivals"][0][10] is None
    assert hm["arrivals"][0][11] is None
    # Day 2 current hour 8 uses live snapshot: 23-5=18
    assert hm["arrivals"][1][8] == 18
    # Active density: 2026-12-24T09 has 45 - (10+2+1) = 32
    assert hm["active"][0][9] == 32
    assert hm["summary"]["arrivals"]["max"] == 35
    assert hm["summary"]["arrivals"]["peak_day"] == "2026-12-24"
    assert hm["summary"]["arrivals"]["peak_hour"] == 8

    # Public routes & API
    assert client.get("/heatmap").status_code == 200
    res = client.get("/api/heatmap?days=7&group=all")
    assert res.status_code == 200
    body = res.json()
    assert len(body["days"]) == 7
    assert len(body["arrivals"]) == 7 and len(body["arrivals"][0]) == 24
    assert len(body["active"]) == 7 and len(body["active"][0]) == 24
    assert body["summary"]["arrivals"]["max"] > 0
    assert client.get("/api/heatmap?days=7&group=invalid").status_code == 422


def test_his_connect_protocol():
    import gzip, json
    import his_connect as hc

    # SQL validation + verify all 3 default SQLs pass check_sql
    for bad in (
        "DELETE FROM ovst WHERE vstdate = :visit_date",
        "SELECT * FROM ovst WHERE vstdate = :visit_date; SELECT 1",
        "SELECT * FROM ovst",
        "SELECT REPEAT('a', 1000000) FROM ovst WHERE vstdate = :visit_date",
    ):
        with pytest.raises(ValueError):
            hc.check_sql(bad)
    for default_q in (hc.VISITS_SQL, hc.STAGES_SQL, hc.DIAG_SQL):
        assert "%(visit_date)s" in hc.check_sql(default_q)

    # URL validation: reject http, userinfo, private IPs, untrusted hosts
    for bad_url in (
        "http://nrefer.moph.go.th/api/his",
        "https://user:pass@nrefer.moph.go.th/api/his",
        "https://127.0.0.1/api/his",
        "https://169.254.169.254/latest/meta-data",
        "https://evil.example.com/api/his",
    ):
        with pytest.raises(ValueError):
            hc.validate_url(bad_url)
    assert hc.validate_url("https://nrefer.moph.go.th/api/his/") == "https://nrefer.moph.go.th/api/his"

    # Payload assembly matching superpck/his-connect service-time.ts
    visits = [
        {
            "HOSPCODE": "11256",
            "vn": "6901010002",
            "DATE_SERV": "2026-12-24",
            "TIME_SERV": "09:15:00",
            "TYPEIN": "1",
            "triage_level": None,
            "clinic_code": "01",
            "clinic_local_code": "062",
            "clinic_local_name": "OPD",
            "clinic_name": "ตรวจโรคทั่วไป",
            "type_out": "1",
            "result_code_local": "00",
            "er_leave_datetime": None,
            "disc_date_er": None,
        },
        {
            "HOSPCODE": "11256",
            "vn": "6901010001",
            "DATE_SERV": "2026-12-24",
            "TIME_SERV": "08:00:00",
            "TYPEIN": "1",
            "triage_level": 2,
            "clinic_code": "12",
            "clinic_local_code": "011",
            "clinic_local_name": "ER",
            "clinic_name": "ฉุกเฉิน",
            "type_out": "1",
            "result_code_local": "00",
            "er_leave_datetime": None,
            "disc_date_er": timedelta(hours=8, minutes=45),
        },
    ]
    stages = [
        {"vn": "6901010002", "stage_code": "SCR", "time_start": "2026-12-24 09:20:00", "time_end": None},
        {"vn": "6901010002", "stage_code": "SERVICE", "time_start": "2026-12-24 09:15:00", "time_end": "2026-12-24 10:10:00"},
        # Later open SERVICE row must not shadow earlier completed time_end
        {"vn": "6901010002", "stage_code": "SERVICE", "time_start": "2026-12-24 10:15:00", "time_end": None},
    ]
    diags = [
        {"vn": "6901010002", "DIAGCODE": "J00", "DIAGTYPE": "1"},
    ]
    rows = hc.assemble(visits, stages, diags, "11256")
    assert [r["vn"] for r in rows] == ["6901010001", "6901010002"]
    assert rows[0]["clinic_type"] == "E" and rows[0]["time_finished"] == "2026-12-24 08:45:00"
    assert rows[1]["visit_id"] == "11256-6901010002"
    assert rows[1]["time_finished"] == "2026-12-24 10:10:00"
    assert len(rows[1]["opd_visit_timestamp"]) == 1
    assert rows[1]["opd_visit_timestamp"][0]["stage_code"] == "SCR"
    assert len(rows[1]["diagnosis_opd"]) == 1
    assert rows[1]["data_source"] == "HIS Connect" and rows[1]["rowBytes"] > 0

    # Transmit: login + gzipped chunked POST -> ok
    posted = []

    def fake_post(self, url, **kwargs):
        posted.append((url, kwargs))
        if url.endswith("/login/api-key"):
            return httpx.Response(200, json={"token": "jwt.fake.token"})
        return httpx.Response(200, json={"ok": True, "statusCode": 200})

    with patch.object(httpx.Client, "post", fake_post):
        state, info = hc.transmit(
            "https://nrefer.moph.go.th/api/his", "my-key", "my-sec", "11256", rows, "1.1.0"
        )
    assert state == "ok" and info["rows"] == 2 and info["chunks"] == 1
    assert posted[0][0] == "https://nrefer.moph.go.th/api/his/login/api-key"
    assert posted[1][0] == "https://nrefer.moph.go.th/api/his/service-time/save-service-time"
    assert posted[1][1]["headers"]["Authorization"] == "Bearer jwt.fake.token"
    assert posted[1][1]["headers"]["Content-Encoding"] == "gzip"
    unpacked = json.loads(gzip.decompress(posted[1][1]["content"]).decode("utf-8"))
    assert len(unpacked["data"]) == 2

    # Auth rejected -> rejected
    with patch.object(httpx.Client, "post", return_value=httpx.Response(401, json={"message": "Unauthorized"})):
        state, info = hc.transmit(
            "https://nrefer.moph.go.th/api/his", "bad", "bad", "11256", rows, "1.1.0"
        )
    assert state == "rejected" and info["http_status"] == 401

    # Server payload reject -> rejected
    with patch.object(
        httpx.Client,
        "post",
        side_effect=[
            httpx.Response(200, json={"token": "jwt.fake.token"}),
            httpx.Response(422, json={"message": "invalid schema"}),
        ],
    ):
        state, info = hc.transmit(
            "https://nrefer.moph.go.th/api/his", "k", "s", "11256", rows, "1.1.0"
        )
    assert state == "rejected" and info["http_status"] == 422

    # Non-2xx (302/404/429) must NEVER be classified as ok
    for code in (302, 404, 429):
        with patch.object(
            httpx.Client,
            "post",
            side_effect=[
                httpx.Response(200, json={"token": "jwt.fake.token"}),
                httpx.Response(code, text="<html>error</html>"),
            ],
        ):
            state, info = hc.transmit(
                "https://nrefer.moph.go.th/api/his", "k", "s", "11256", rows, "1.1.0"
            )
        assert state == "failed" and info["http_status"] == code

    # Empty rows -> ok with no fake http_status
    state, info = hc.transmit(
        "https://nrefer.moph.go.th/api/his", "k", "s", "11256", [], "1.1.0"
    )
    assert state == "ok" and info.get("http_status") is None


def test_his_connect_admin_and_logs(client, monkeypatch):
    url = "/api/his-connect"
    client.cookies.clear()
    assert client.get(url).status_code == 401
    assert client.post(
        "/api/login", headers=headers, json={"password": m.password}
    ).is_success

    init = client.get(url).json()
    assert init["hospcode"] == m.config().code
    assert not init["has_api_key"] and not init["has_secret_key"]
    assert ":visit_date" in init["sql"]["visits"]

    # Save encrypted keys & schedule
    r = client.post(
        url + "/settings",
        headers=headers,
        json={
            "url": "https://nrefer.moph.go.th/api/his",
            "api_key": "secret-api-key-val",
            "secret_key": "secret-sec-key-val",
            "at": "03:30",
            "auto": False,
        },
    )
    assert r.is_success
    state = r.json()
    assert state["has_api_key"] and state["has_secret_key"] and state["at"] == "03:30"
    raw_dump = client.get(url).text + str(m.get(m.settings, "his_connect"))
    assert "secret-api-key-val" not in raw_dump
    assert "secret-sec-key-val" not in raw_dump

    # Reject non-string / masked placeholder keys
    assert (
        client.post(
            url + "/settings",
            headers=headers,
            json={"url": "https://nrefer.moph.go.th/api/his", "api_key": "****"},
        ).status_code
        == 422
    )
    # Changing URL host must clear saved keys and prevent key exfiltration
    r_host = client.post(
        url + "/settings",
        headers=headers,
        json={"url": "https://referlink.moph.go.th/api/his", "at": "03:30", "auto": False},
    )
    assert r_host.is_success
    assert not r_host.json()["has_api_key"] and not r_host.json()["has_secret_key"]
    # Restore keys for remaining assertions
    assert client.post(
        url + "/settings",
        headers=headers,
        json={
            "url": "https://nrefer.moph.go.th/api/his",
            "api_key": "secret-api-key-val",
            "secret_key": "secret-sec-key-val",
            "at": "03:30",
            "auto": False,
        },
    ).is_success

    # Save custom SQL & reject bad SQL
    assert (
        client.post(
            url + "/sql",
            headers=headers,
            json={
                "visits": "DELETE FROM ovst",
                "stages": init["sql"]["stages"],
                "diag": init["sql"]["diag"],
            },
        ).status_code
        == 422
    )
    assert client.post(
        url + "/sql",
        headers=headers,
        json={
            "visits": init["sql"]["visits"],
            "stages": init["sql"]["stages"],
            "diag": init["sql"]["diag"],
        },
    ).is_success

    # Simulate 12 sends (alternating ok & rejected) -> strictly 10 latest logs kept
    monkeypatch.setattr(m, "sending_enabled", lambda: True)
    prior_cfg = m.config().model_dump()
    m.put(m.settings, "config", dict(prior_cfg, code="11256"))
    try:
        sample_rows = [
            {
                "visit_id": "11256-1",
                "hospcode": "11256",
                "vn": "1",
                "visit_date": str(day),
                "opd_visit_timestamp": [],
                "diagnosis_opd": [],
            }
        ]
        monkeypatch.setattr(
            m,
            "hc_fetch",
            lambda d, sqls=None: (sample_rows, {"visits": 1, "stages": 0, "diags": 0}, "sig1"),
        )
        for i in range(12):
            outcome = ("ok", {"rows": 1, "chunks": 1, "http_status": 200}) if i % 2 == 0 else (
                "rejected",
                {"rows": 1, "chunks": 1, "http_status": 422, "reason": "bad field"},
            )
            with patch.object(m.his_connect, "transmit", return_value=outcome):
                tok = client.post(
                    f"{url}/preview?day={day}", headers=headers, json={}
                ).json()["token"]
                assert client.post(
                    url + "/send", headers=headers, json={"token": tok}
                ).is_success
        logs_now = client.get(url).json()["logs"]
        assert len(logs_now) == 10
        assert {x["status"] for x in logs_now} == {"ok", "rejected"}

        # Daily auto-send scheduler runs once per day for yesterday
        assert client.post(
            url + "/settings",
            headers=headers,
            json={
                "url": "https://nrefer.moph.go.th/api/his",
                "api_key": "",
                "secret_key": "",
                "at": "03:00",
                "auto": True,
            },
        ).is_success
        t = m.now().replace(hour=3, minute=15)
        with (
            patch.object(m, "now", return_value=t),
            patch.object(
                m.his_connect,
                "transmit",
                return_value=("ok", {"rows": 1, "chunks": 1, "http_status": 200}),
            ) as tx,
        ):
            m.his_connect_tick()
            m.his_connect_tick()
            assert tx.call_count == 1
    finally:
        m.put(m.settings, "config", prior_cfg)
        client.post(url + "/settings", headers=headers, json={"clear": True})
