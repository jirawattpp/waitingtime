import Accident from "./accident";
import { Heatmap } from "./heatmap";
import { version as appVersion } from "./version.json";
import React, { useEffect, useRef, useState } from "react";
import { Flow } from "./flow";
import { createRoot } from "react-dom/client";
import * as echarts from "echarts/core";
import { LineChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
echarts.use([LineChart, GridComponent, TooltipComponent, CanvasRenderer]);
import {
  Hourglass,
  Users,
  ClipboardList,
  Stethoscope,
  Pill,
  Maximize,
  Lock,
  RefreshCw,
  ArrowLeft,
  LogOut,
  Clock3,
  Menu,
} from "lucide-react";
import "@fontsource/sarabun/400.css";
import "@fontsource/sarabun/600.css";
import "./style.css";
const path = location.pathname;
const iso = (offset = 0) =>
  new Date(Date.now() + 7 * 3600000 + offset * 86400000)
    .toISOString()
    .slice(0, 10);
const dateText = (s: string) =>
  new Date(s).toLocaleDateString("th-TH", {
    day: "numeric",
    month: "short",
    timeZone: "Asia/Bangkok",
  });
const when = (s) =>
  s
    ? new Date(s).toLocaleString("th-TH", {
        timeZone: "Asia/Bangkok",
        dateStyle: "short",
        timeStyle: "short",
      })
    : "—";
async function api(url, body?: any) {
  const r = await fetch(
    "/api/" + url,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-WT": "1" },
          body: JSON.stringify(body),
        },
  );
  if (r.status === 401 && path.startsWith("/admin")) location.replace("/login");
  if (!r.ok)
    throw Error((await r.json().catch(() => ({}))).detail || "ติดต่อระบบไม่ได้");
  return r.json();
}
function Header({ hospital = "โรงพยาบาลวังทอง", demo = false }) {
  return (
    <header>
      <section>
        <a className="brand" href="/">
          <Hourglass size={36} />
          <div>
            {hospital}
            <small>OPD Waiting Time · v{appVersion}</small>
          </div>
        </a>
        {demo && <strong>ข้อมูลจำลอง</strong>}
        <span className="space" />
        {path === "/" ? (
          <>
            <a href="/flow">ผังผู้ป่วย</a>
            <a href="/heatmap">Heat Map</a>
            <button
              title="เต็มหน้าจอ"
              onClick={() =>
                document.fullscreenElement
                  ? document.exitFullscreen()
                  : document.documentElement.requestFullscreen()
              }
            >
              <Maximize size={18} />
            </button>
            <a href="/admin">
              <Lock size={16} /> ผู้ดูแลระบบ
            </a>
          </>
        ) : (
          <>
            <a href="/">
              <ArrowLeft size={18} />
              Dashboard
            </a>
            {path.startsWith("/admin") && (
              <button
                onClick={async () => {
                  await api("logout", {});
                  location.assign("/");
                }}
              >
                <LogOut size={17} />
                ออกจากระบบ
              </button>
            )}
          </>
        )}
      </section>
    </header>
  );
}
function Login() {
  const [error, E] = useState("");
  const [pwd, setPwd] = useState("");
  const [hinted, setHinted] = useState(false);
  useEffect(() => {
    if (location.search === "?changed") return;
    api("login-hint")
      .then((r) => {
        if (r?.password) {
          setPwd(r.password);
          setHinted(true);
        }
      })
      .catch(() => {});
  }, []);
  return (
    <>
      <Header />
      <form
        className="login"
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            await api("login", { password: pwd });
            location.replace(
              location.search === "?flow" ? "/admin/flow" : "/admin/instrument",
            );
          } catch (e) {
            E(e.message);
          }
        }}
      >
        <Lock />
        <h1>ผู้ดูแลระบบ</h1>
        {location.search === "?changed" && (
          <p role="status">เปลี่ยนรหัสผ่านแล้ว กรุณาเข้าสู่ระบบด้วยรหัสใหม่</p>
        )}
        <label>
          รหัสผ่าน
          <input
            autoFocus
            required
            name="password"
            type="password"
            autoComplete="current-password"
            value={pwd}
            onChange={(e) => setPwd(e.target.value)}
          />
        </label>
        {hinted && <small>กรอกรหัสผ่านอัตโนมัติ (โหมดพัฒนา Local)</small>}
        <p>{error}</p>
        <button className="primary">เข้าสู่ระบบ</button>
      </form>
    </>
  );
}
type Row = {
  elapsed_sum?: number;
  elapsed_n?: number;
  elapsed_pass?: number;
  code: string;
  name: string;
  group: string;
  count: number;
  total: number[];
  n: number[];
};
function summary(rows: Row[]) {
  const sum = (fn) => rows.reduce((v, r) => v + fn(r), 0);
  return [
    sum((r) => r.count),
    ...[0, 1, 2].map((i) => {
      const n = sum((r) => r.n[i]);
      return n ? Math.round(sum((r) => r.total[i]) / n) : null;
    }),
  ];
}
const titles = ["ผู้รับบริการ", "รอคัดกรอง", "รอพบแพทย์", "รอรับยา"];
const colors = ["#008576", "#3b62bd", "#d78224"];
function Trend({ days }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const chart = echarts.init(el.current);
    chart.setOption({
      animation: false,
      color: colors,
      textStyle: { fontFamily: "Sarabun" },
      tooltip: { trigger: "axis", renderMode: "richText" },
      grid: { left: 38, right: 24, top: 25, bottom: 36 },
      xAxis: {
        type: "category",
        data: days.map((d) => dateText(d.day)),
        axisTick: { show: false },
        axisLine: { show: false },
      },
      yAxis: {
        type: "value",
        min: 0,
        splitLine: { lineStyle: { color: "#e6eeef" } },
      },
      series: colors.map((c, i) => ({
        type: "line",
        name: titles[i + 1],
        data: days.map((d) => summary(d.stats)[i + 1]),
        symbol: "circle",
        symbolSize: 7,
        lineStyle: { width: 3 },
        smooth: 0.2,
      })),
    });
    const ro = new ResizeObserver(() => chart.resize());
    ro.observe(el.current);
    return () => {
      ro.disconnect();
      chart.dispose();
    };
  }, [days]);
  return <div ref={el} style={{ height: 248 }} />;
}
function Dates({ a, b, A, B }) {
  return (
    <div className="row">
      <input
        aria-label="ตั้งแต่"
        type="date"
        max={iso()}
        value={a}
        onChange={(e) => A(e.target.value)}
      />{" "}
      ถึง{" "}
      <input
        aria-label="ถึง"
        type="date"
        value={b}
        max={iso()}
        onChange={(e) => B(e.target.value)}
      />
    </div>
  );
}
function Dashboard() {
  const [a, A] = useState(iso()),
    [b, B] = useState(iso()),
    [preset, P] = useState("วันนี้"),
    [dept, D] = useState(""),
    [group, G] = useState(""),
    [data, S] = useState<any>(),
    [error, E] = useState(""),
    [reload, R] = useState(0);
  useEffect(() => {
    let active = true,
      t;
    async function load() {
      try {
        if (!a || !b || a > b) throw Error("กรุณาเลือกช่วงวันที่ให้ถูกต้อง");
        const result = await api("dashboard?start=" + a + "&end=" + b);
        if (active) {
          S(result);
          E("");
        }
      } catch (e) {
        if (active) E(e.message);
      } finally {
        if (active)
          t = setTimeout(() => {
            if (
              preset !== "กำหนดเอง" &&
              b !== iso(preset === "เมื่อวาน" ? -1 : 0)
            )
              choose(preset);
            else load();
          }, 60000);
      }
    }
    load();
    return () => {
      active = false;
      clearTimeout(t);
    };
  }, [a, b, reload, preset]);
  function choose(v) {
    P(v);
    if (v === "กำหนดเอง") return;
    if (v === "เมื่อวาน") {
      const yesterday = iso(-1);
      A(yesterday);
      B(yesterday);
      return;
    }
    B(iso());
    A(
      v === "เดือนนี้"
        ? iso().slice(0, 8) + "01"
        : v === "ปีนี้"
          ? iso().slice(0, 4) + "-01-01"
          : v === "7 วัน"
            ? iso(-6)
            : iso(),
    );
  }
  const [view, V] = useState("spc"),
    [scope, F] = useState("send");
  function visible(d) {
    return d.stats
      .filter(
        (r) =>
          scope === "all" ||
          (scope === "send"
            ? r.submit !== false
            : scope === "local"
              ? r.submit === false
              : scope === "OPD"
                ? ["01", "02", "04", "05", "08"].includes(r.code) &&
                  r.submit !== false
                : scope === "health"
                  ? ["057", "042", "016", "021", "079", "025", "020"].includes(
                      r.source,
                    )
                  : r.source === scope),
      )
      .map((r) =>
        view === "ksk" && r.source ? { ...r, code: r.source, name: r.room } : r,
      );
  }
  const all: Row[] = data?.days.flatMap(visible) || [];
  const depts = [...new Map(all.map((r) => [r.code, r.name])).entries()];
  const days = (data?.days || []).map((d) => ({
    ...d,
    stats: visible(d).filter(
      (r) => (!dept || dept === r.code) && r.group.startsWith(group),
    ),
  }));
  const rows: Row[] = days.flatMap((d) => d.stats),
    values = summary(rows),
    last = days.at(-1)?.time;
  const grade = (n, i) =>
    n == null
      ? ""
      : n <= data.goals[i - 1]
        ? "good"
        : n <= data.goals[i - 1] * 1.2
          ? "warn"
          : "bad";
  const split = summary(rows.filter((r) => r.group[0] === "A"))[0];
  const timed = rows.reduce((v, r) => v + (r.elapsed_n ?? 0), 0);
  const passed = rows.reduce((v, r) => v + (r.elapsed_pass ?? 0), 0);
  const avg = timed
    ? rows.reduce((v, r) => v + (r.elapsed_sum ?? 0), 0) / 60 / timed
    : null;
  const pct = values[0] ? Math.round((100 * split) / values[0]) : 0;
  function table(list) {
    return (
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {list[0] &&
                [
                  "รายการ",
                  "ผู้รับบริการ (ครั้ง)",
                  ...titles.slice(1).map((t) => t + "เฉลี่ย (นาที)"),
                ].map((t) => <th key={t}>{t}</th>)}
            </tr>
          </thead>
          <tbody>
            {list.map(([name, match]) => (
              <tr key={name}>
                <td>{name}</td>
                {summary(rows.filter(match)).map((x, i) => (
                  <td key={i} className={i ? grade(x, i) : ""}>
                    {x ?? "—"}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  return (
    <>
      <Header hospital={data?.hospital} demo={data?.demo} />
      <main>
        <div className="row">
          <h1>ระยะเวลารอคอยผู้ป่วยนอก</h1>
          <span className="space" />
          <small>
            <Clock3 size={16} /> อัปเดต {when(last)}
          </small>
          <button title="โหลดใหม่" onClick={() => R(reload + 1)}>
            <RefreshCw size={16} />
          </button>
        </div>
        <div className="row filters">
          {["วันนี้", "เมื่อวาน", "7 วัน", "เดือนนี้", "ปีนี้", "กำหนดเอง"].map((v) => (
            <button
              key={v}
              className={preset === v ? "primary" : ""}
              onClick={() => choose(v)}
            >
              {v}
            </button>
          ))}
          <span className="space" />
          <select
            aria-label="ขอบเขต"
            value={scope}
            onChange={(e) => {
              F(e.target.value);
              D("");
            }}
          >
            <option value="send">ชุดส่ง สสจ. ที่แสดง</option>
            <option value="all">ทุกบริการ</option>
            <option value="OPD">OPD ปกติ</option>
            <option value="health">ส่งเสริมสุขภาพ</option>
            <option value="local">เฉพาะภายใน</option>
            <option value="073">Telemed</option>
            <option value="051">ส่งยาที่บ้าน</option>
            <option value="011">ER 011</option>
          </select>
          <select
            aria-label="มุมมอง"
            value={view}
            onChange={(e) => {
              V(e.target.value);
              D("");
            }}
          >
            <option value="spc">แผนก SPC</option>
            <option value="ksk">ห้องตรวจ KSK</option>
          </select>
          <select
            aria-label="แผนก"
            value={dept}
            onChange={(e) => D(e.target.value)}
          >
            <option value="">ทุกแผนก</option>
            {depts.map(([k, n]) => (
              <option key={k} value={k}>
                {n}
              </option>
            ))}
          </select>
          <select
            aria-label="กลุ่ม"
            value={group}
            onChange={(e) => G(e.target.value)}
          >
            <option value="">ทุกกลุ่ม</option>
            <option value="A">ผู้ป่วยนัด</option>
            <option value="W">Walk-in</option>
            {"A1 A2 A3 A4 W1 W2 W3 W4".split(" ").map((g) => (
              <option key={g}>{g}</option>
            ))}
          </select>
        </div>
        {preset === "กำหนดเอง" && <Dates {...{ a, b, A, B }} />}
        {error ? (
          <p className="bad">{error}</p>
        ) : !data ? (
          <p>กำลังโหลด…</p>
        ) : (
          <>
            {(data.failed || days.some((d) => d.warning) || !rows.length) && (
              <p className="notice">
                {data.failed ? "ดึงข้อมูลล่าสุดไม่สำเร็จ • " : ""}
                {!rows.length
                  ? "ยังไม่มีข้อมูลในช่วงนี้"
                  : "โปรดตรวจสอบข้อมูลที่ยังไม่ครบหรือค้างอยู่"}
              </p>
            )}
            <article className="journey">
              <div>
                <h2>เวลารวมเฉลี่ยตั้งแต่ลงทะเบียน</h2>
                <small>ถึงจุดบริการสุดท้าย รวมช่วงรอก่อนเปิดบริการและระหว่างจุด</small>
              </div>
              <div>
                <b
                  className={
                    avg == null ? "" : avg <= data.total_goal ? "good" : "bad"
                  }
                >
                  {avg == null ? "—" : avg.toFixed(1)}
                </b>{" "}
                นาที
                <small>เป้าหมายรวม ≤ {data.total_goal} นาที</small>
              </div>
              <div>
                <b>{timed ? ((100 * passed) / timed).toFixed(1) + "%" : "—"}</b>{" "}
                ผ่านเป้า
                <small>
                  {passed} จาก {timed} ครั้งที่มีเวลาครบ
                </small>
              </div>
              {values[0] > timed && (
                <small>ไม่มีเวลารวมที่ใช้ได้ {values[0] - timed} ครั้ง</small>
              )}
            </article>
            <section className="metrics">
              {[Users, ClipboardList, Stethoscope, Pill].map((Icon, i) => (
                <div key={i}>
                  <small>
                    <Icon
                      size={20}
                      color={i ? colors[i - 1] : "currentColor"}
                    />
                    {titles[i]}
                  </small>
                  <b>
                    {rows.length ? (values[i]?.toLocaleString() ?? "—") : "—"}
                  </b>{" "}
                  {i ? "นาที" : "ครั้ง"}
                  {i ? (
                    <small className={grade(values[i], i)}>
                      {values[i] == null
                        ? "ไม่มีเวลาบันทึก"
                        : { good: "ตามเกณฑ์", warn: "เฝ้าระวัง", bad: "เกินเกณฑ์" }[
                            grade(values[i], i)
                          ]}{" "}
                      · เป้า ≤ {data.goals[i - 1]}
                    </small>
                  ) : (
                    <small>
                      {dateText(a)}
                      {b !== a ? " – " + dateText(b) : ""}
                    </small>
                  )}
                </div>
              ))}
            </section>
            <div className="grid">
              <article>
                <h2>
                  {days.length > 1 ? "แนวโน้มรายวัน" : "เวลารอเฉลี่ยแต่ละจุด"}{" "}
                  <small>นาที</small>
                </h2>
                {days.length > 1 ? (
                  <>
                    <div className="row">
                      {colors.map((c, i) => (
                        <small key={c} style={{ color: c }}>
                          ● {titles[i + 1]}
                        </small>
                      ))}
                    </div>
                    <Trend days={days} />
                  </>
                ) : (
                  colors.map((c, i) => (
                    <div className="bar" key={c}>
                      <span>{titles[i + 1]}</span>
                      <div>
                        <div
                          style={{
                            background: c,
                            width:
                              (100 * (values[i + 1] || 0)) /
                                Math.max(60, ...values.slice(1)) +
                              "%",
                          }}
                        />
                      </div>
                      <b>{values[i + 1] ?? "—"}</b>
                    </div>
                  ))
                )}
              </article>
              <article>
                <h2>สัดส่วนผู้รับบริการ</h2>
                <div
                  className="donut"
                  style={{
                    background: values[0]
                      ? "conic-gradient(#008576 " + pct + "%, #94b6eb 0)"
                      : "#edf1f4",
                  }}
                >
                  <div>
                    <b>{values[0] ? pct + "%" : "—"}</b>ผู้ป่วยนัด
                  </div>
                </div>
                <div className="row spread">
                  <span>
                    <span style={{ color: "#008576" }}>●</span> ผู้ป่วยนัด{" "}
                    <b>{split}</b>
                  </span>
                  <span>
                    <span style={{ color: "#94b6eb" }}>●</span> Walk-in{" "}
                    <b>{values[0] - split}</b>
                  </span>
                </div>
              </article>
            </div>
            <article>
              <h2>
                เปรียบเทียบรายแผนก <small>ครั้ง / นาที</small>
              </h2>
              {table(
                depts
                  .filter(([c]) => !dept || c === dept)
                  .map(([c, n]) => [n, (r) => r.code === c]),
              )}
            </article>
            <article>
              <h2>
                กลุ่มผู้ป่วยตามเวลาลงทะเบียน <small>ครั้ง / นาที</small>
              </h2>
              {table(
                "A1 A2 A3 A4 W1 W2 W3 W4"
                  .split(" ")
                  .filter((g) => g.startsWith(group))
                  .map((g) => [
                    g +
                      " · " +
                      (g[0] === "A" ? "นัด" : "Walk-in") +
                      " " +
                      (+g[1] % 2 ? "เช้า" : "บ่าย") +
                      (+g[1] > 2 ? " · ตรวจเพิ่ม" : " · ไม่ตรวจเพิ่ม"),
                    (r) => r.group === g,
                  ]),
              )}
            </article>
          </>
        )}
      </main>
    </>
  );
}

const status = {
  skipped: "ข้ามรอบ",
  unknown: "ยังยืนยันไม่ได้",
  pending: "รอตรวจสอบ",
  ok: "สำเร็จ",
  failed: "ผิดพลาด",
  review: "ตรวจสอบข้อมูล",
  blocked: "ระงับ",
  updated: "แก้ไขแล้ว",
};
function History({ items }) {
  return items.map((x) => (
    <details key={x.id}>
      <summary>
        {when(x.at)} ·{" "}
        {x.data.method === "auto"
          ? "อัตโนมัติ"
          : x.data.method === "manual"
            ? "ด้วยมือ"
            : x.kind}{" "}
        · {x.day} · {status[x.status] || x.status}
        {["send", "instrument"].includes(x.kind) &&
          /^\d{3} /.test(x.data.response || "") &&
          " · HTTP " + x.data.response.slice(0, 3)}
      </summary>
      {["send", "instrument"].includes(x.kind) && (
        <>
          <b>ผลตอบกลับ สสจ.</b>
          <pre>{x.data.response || "ยังไม่มีผลตอบกลับ"}</pre>
          {["pending", "unknown"].includes(x.status) && (
            <p className="notice">ตรวจสอบกับจังหวัดก่อนส่งซ้ำ</p>
          )}
        </>
      )}
      <pre>{JSON.stringify(x.data, null, 2)}</pre>
    </details>
  ));
}
const labels = {
  departments: "ทะเบียนแผนก",
  visits: "ลงทะเบียน",
  appointments: "นัด / มาเอง",
  investigation: "LAB / X-RAY",
  admission: "เงื่อนไข Visit / Admit",
  last_service: "จุดบริการสุดท้าย",
  screening: "เวลาคัดกรองและเริ่มนับรอพบแพทย์",
  doctor: "เวลาพบแพทย์",
  pharmacy: "คิวและจ่ายยา",
  groups: "กลุ่มผู้ป่วยใน SQL",
  screen_wait: "สูตรรอคัดกรอง",
  doctor_wait: "สูตรรอพบแพทย์",
  drug_wait: "สูตรรอรับยา",
  output: "ผลลัพธ์และเวลารวม",
};
function SqlEditor({ run, M, demo }) {
  const [doc, D] = useState<any>(),
    [parts, P] = useState<any>(),
    section = "sql",
    [day, Y] = useState(iso(-1)),
    [result, R] = useState<any>();
  function change(p) {
    P(p);
    R(null);
    M("");
  }
  async function loadSql() {
    const x = await api("sql");
    D(x);
    x.parts = { sql: x.whole };
    x.defaults = { sql: x.original };
    P(x.parts);
    R(null);
  }
  useEffect(() => {
    run(loadSql);
  }, []);
  if (!doc) return null;
  const endpoint = "sql?day=" + day + "&base=" + doc.base;
  return (
    <article className="sqlEditor">
      <h2>SQL สำหรับ HOSxP XE4</h2>
      <p>เวอร์ชัน {doc.base} · ใช้ร่วมกันทั้ง Dashboard และ สสจ. ตรวจทั้งชุดก่อนบันทึก</p>
      <p>
        <b>ผล SQL ตามลำดับ</b> dept, spclty_code, registered, elapsed_sec,
        appointed, investigated, admitted, delivery, screen, doctor, drug
        <br />
        <b>ฟิลด์ส่งจังหวัด</b> hospcode, opd_code, opd_name, record_date,
        patient_group, patient_count, avg_wait_screen, avg_wait_doctor,
        avg_wait_drug
        <br />
        คงตัวแปร %(day)s และ %(deps)s รวมถึงชื่อคอลัมน์ผลลัพธ์ ระบบจัดกลุ่ม A1–W4 จาก
        registered, appointed และ investigated ใน Python
      </p>
      <div className="row">
        <button onClick={() => change(doc.parts)}>ยกเลิกการแก้ไข</button>
        <button
          onClick={() =>
            run(async () => {
              await navigator.clipboard.writeText(
                "ปรับ SQL MariaDB 10.10 คง %(day)s และ %(deps)s อย่างละหนึ่งจุด ใช้ WITH ชุดเดียว คงทุก alias ไม่เพิ่มข้อมูลส่วนบุคคล",
              );
              M("คัดลอกแล้ว");
            })
          }
        >
          คัดลอกคำแนะนำสำหรับ AI
        </button>
      </div>
      <textarea
        key={section}
        aria-label="SQL"
        spellCheck={false}
        value={parts[section]}
        onChange={(e) => change({ ...parts, [section]: e.target.value })}
      />
      <details>
        <summary>ดู SQL ทั้งชุด</summary>
        <pre>
          {Object.keys(doc.defaults)
            .map((k) => parts[k].trimEnd())
            .join("\n")}
        </pre>
      </details>
      <details>
        <summary>คืนค่าทั้งชุดและเวอร์ชันย้อนหลัง</summary>
        <p>เลือกเพื่อโหลดลงช่องแก้ไข จากนั้นตรวจและบันทึกเพื่อใช้งาน</p>
        <div className="row">
          <button onClick={() => change(doc.defaults)}>ต้นฉบับทั้งหมด</button>
          {doc.history.map((h, i) => (
            <button key={i} onClick={() => change({ sql: h.whole })}>
              {h.version} · {new Date(h.time).toLocaleString("th-TH")}
            </button>
          ))}
        </div>
      </details>
      {demo ? (
        <p>การตรวจและบันทึกต้องใช้ฐาน XE4</p>
      ) : (
        <div className="row">
          <label>
            วันที่ตรวจ
            <input
              type="date"
              value={day}
              max={iso()}
              onChange={(e) => {
                Y(e.target.value);
                R(null);
              }}
            />
          </label>
          <button
            disabled={!day}
            onClick={() =>
              run(async () => {
                R(null);
                R(await api(endpoint, parts));
              })
            }
          >
            ตรวจ SQL และดูยอด
          </button>
          <button
            className="primary"
            disabled={
              !result?.token ||
              Object.keys(doc.defaults).every(
                (k) => parts[k].trimEnd() === doc.parts[k].trimEnd(),
              )
            }
            onClick={() =>
              run(async () => {
                if (!confirm("ใช้ SQL ทั้งชุดและพักการส่งอัตโนมัติ?")) return;
                M(await api(endpoint + "&token=" + result.token, parts));
                await loadSql();
              })
            }
          >
            บันทึก SQL ทั้งชุด
          </button>
        </div>
      )}
      {result && (
        <div className="notice">
          <b>
            ผู้รับบริการ {result.count} ครั้ง ·{" "}
            {result.token ? "ตรวจผ่าน ผลใช้ได้ 10 นาที" : "ยังบันทึกไม่ได้"}
          </b>
          {result.avg.map((v, i) => (
            <div key={i}>
              {titles[i + 1]}เฉลี่ย {v ?? "—"} นาที จาก {result.n[i]} ครั้ง
            </div>
          ))}
          {Object.entries({ ...result.issues, ...result.warnings }).map(
            ([k, v]) => (
              <div key={k}>
                {k} · {String(v)}
              </div>
            ),
          )}
        </div>
      )}
    </article>
  );
}
function WorkTime({ k, cfg, set }) {
  return (
    <div className="row">
      <b>{k === "send" ? "ส่งข้อมูลเมื่อวาน" : "ดึงข้อมูลวันนี้"}</b>
      <select
        value={cfg[k].minutes ? "interval" : "time"}
        onChange={(e) =>
          set({
            [k]: {
              ...cfg[k],
              minutes: e.target.value === "time" ? 0 : 15,
            },
          })
        }
      >
        <option value="interval">ทุกระยะ (นาที)</option>
        <option value="time">ทุกวันเวลา</option>
      </select>
      {cfg[k].minutes !== 0 ? (
        <input
          type="number"
          required
          min={1}
          max={1440}
          value={cfg[k].minutes || ""}
          onChange={(e) =>
            set({
              [k]: {
                ...cfg[k],
                minutes: e.target.value ? +e.target.value : null,
              },
            })
          }
        />
      ) : (
        <input
          required
          type="time"
          value={cfg[k].at}
          onChange={(e) => set({ [k]: { ...cfg[k], at: e.target.value } })}
        />
      )}
    </div>
  );
}

function nextSchedule(plan) {
  const d = new Date(Date.now() + 7 * 3600000);
  const [hours, minutes] = plan.at.split(":").map(Number);
  if (!plan.at) return "—";
  for (let i = 0; i < 33; i++) {
    const dt = new Date(
      Date.UTC(
        d.getUTCFullYear(),
        d.getUTCMonth(),
        d.getUTCDate() + i,
        hours,
        minutes,
      ),
    );
    const last = new Date(
      Date.UTC(dt.getUTCFullYear(), dt.getUTCMonth() + 1, 0),
    ).getUTCDate();
    if (
      dt > d &&
      (plan.frequency === "weekly"
        ? (dt.getUTCDay() + 6) % 7 === plan.weekday
        : dt.getUTCDate() === Math.min(last, plan.monthday))
    )
      return when(new Date(dt.getTime() - 7 * 3600000));
  }
  return "—";
}

function InstrumentSchedule({ d, run, load, live, M }) {
  const [plan, change] = useState(d.schedule);
  const update = (patch) => change({ ...plan, ...patch });
  const dirty = JSON.stringify(plan) !== JSON.stringify(d.schedule);
  return (
    <article>
      <h2>ตั้งเวลาส่งอุปกรณ์ · ปีงบ {d.year}</h2>
      <p>
        ปีงบที่เปิดส่งอยู่ {d.enabled_years.join(", ") || "ไม่มี"} ·
        ส่งยอดสะสมทั้งปีเฉพาะเมื่อข้อมูลเปลี่ยน
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          run(async () => {
            if (
              plan.enabled &&
              !confirm(
                "เปิดส่งข้อมูลอุปกรณ์แทนที่ทั้งปีงบ " +
                  d.year +
                  " อัตโนมัติ เริ่ม " +
                  nextSchedule(plan) +
                  "?",
              )
            )
              return;
            const message = await api(
              "instrument/schedule?year=" + d.year,
              plan,
            );
            await load(d.year);
            M(message);
          });
        }}
      >
        <div className="row">
          <label>
            <input
              type="checkbox"
              checked={plan.enabled}
              disabled={!live && !plan.enabled}
              onChange={(e) => update({ enabled: e.target.checked })}
            />{" "}
            เปิดส่งอัตโนมัติ
          </label>
          <select
            aria-label="ความถี่ส่งอุปกรณ์"
            value={plan.frequency}
            onChange={(e) => update({ frequency: e.target.value })}
          >
            <option value="weekly">รายสัปดาห์</option>
            <option value="monthly">รายเดือน</option>
          </select>
          {plan.frequency === "weekly" ? (
            <select
              aria-label="วันส่งอุปกรณ์"
              value={plan.weekday}
              onChange={(e) => update({ weekday: +e.target.value })}
            >
              {["จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์"].map(
                (n, i) => (
                  <option key={n} value={i}>
                    ทุกวัน{n}
                  </option>
                ),
              )}
            </select>
          ) : (
            <select
              aria-label="วันที่ส่งอุปกรณ์"
              value={plan.monthday}
              onChange={(e) => update({ monthday: +e.target.value })}
            >
              {Array.from({ length: 31 }, (_, i) => (
                <option key={i} value={i + 1}>
                  ทุกวันที่ {i + 1}
                </option>
              ))}
            </select>
          )}
          <label>
            เวลาไทย{" "}
            <input
              required
              type="time"
              value={plan.at}
              onChange={(e) => update({ at: e.target.value })}
            />
          </label>
          <button className="primary" disabled={!dirty}>
            บันทึกเวลาส่งอุปกรณ์
          </button>
        </div>
        {plan.frequency === "monthly" && plan.monthday > 28 && (
          <p>เดือนที่ไม่มีวันที่เลือก จะส่งวันสุดท้ายของเดือน</p>
        )}
        <small>
          {dirty ? "ยังไม่ได้บันทึก · " : ""}
          {plan.enabled
            ? live
              ? "รอบถัดไป " + (dirty ? nextSchedule(plan) : when(plan.next_run))
              : "เซิร์ฟเวอร์ปิดส่งจริง"
            : "ปิดส่งอัตโนมัติ"}
        </small>
      </form>
      {d.runs.length > 0 && (
        <details>
          <summary>
            ประวัติส่งอัตโนมัติ · ล่าสุด {when(d.runs[0].at)} ·{" "}
            {status[d.runs[0].status]}
          </summary>
          {d.runs.map((x) => (
            <p key={x.id}>
              {when(x.at)} · {status[x.status]} · {x.data.reason}
            </p>
          ))}
        </details>
      )}
    </article>
  );
}

function Instruments({ run, live, demo, M }) {
  const [d, D] = useState<any>();
  const [editSql, setEditSql] = useState(false);
  const [sqlText, setSqlText] = useState("");
  const load = async (year = 0) => {
    const x = await api("instrument?year=" + year);
    D(x);
    setSqlText(x.raw_sql ?? "");
  };
  useEffect(() => {
    run(() => load());
  }, []);
  if (!d) return null;
  const total = d.rows?.find((r) => r.billcode === "ALL" && r.fund === "ALL");
  return (
    <>
      <div className="row">
        <label>
          ปีงบประมาณ พ.ศ.{" "}
          <select
            aria-label="ปีงบอุปกรณ์"
            value={d.year}
            onChange={(e) => run(() => load(Number(e.target.value)))}
          >
            {Array.from({ length: d.current - 2568 }, (_, i) => (
              <option key={i}>{d.current - i}</option>
            ))}
          </select>
        </label>
        <span>
          {dateText(d.start)} – {dateText(d.end)}
        </span>
        <span className="space" />
        <button type="button" onClick={() => setEditSql((v) => !v)}>
          {editSql ? "ปิด SQL" : "SQL"}
        </button>
      </div>
      {editSql && (
        <article className="sqlEditor">
          <h2>SQL สำหรับอุปกรณ์ สสจ.</h2>
          <p>
            ใช้คำสั่ง SELECT/WITH ชุดเดียว คงตัวแปร :start_date และ :end_date ไว้
            การบันทึกจะปิดส่งอัตโนมัติทุกปีงบ
          </p>
          <textarea
            aria-label="SQL อุปกรณ์"
            value={sqlText}
            onChange={(e) => setSqlText(e.target.value)}
          />
          <div className="row">
            <button
              type="button"
              className="primary"
              onClick={() =>
                run(async () => {
                  const res = await api("instrument/sql", {
                    sql: sqlText,
                    base: d.raw_sql,
                  });
                  await load(d.year);
                  M(res);
                })
              }
            >
              บันทึก SQL
            </button>
            <button
              type="button"
              onClick={() => setSqlText(d.default_sql ?? "")}
            >
              คืนค่าต้นฉบับ
            </button>
          </div>
        </article>
      )}
      <InstrumentSchedule
        key={d.year + JSON.stringify(d.schedule)}
        {...{ d, run, load, live, M }}
      />
      <article className="instrument">
        <h2>ส่งข้อมูลอุปกรณ์ผู้สูงอายุและผู้พิการเข้า สสจ.</h2>
        <p className="notice">จังหวัดจะแทนที่ข้อมูลทั้งปีงบที่เลือก ตรวจยอดก่อนส่งทุกครั้ง</p>
        <div className="row">
          <button
            className="primary"
            disabled={demo}
            onClick={() =>
              run(async () => {
                D({ ...d, rows: null, token: null, errors: [] });
                D(await api("instrument/preview?year=" + d.year, {}));
              })
            }
          >
            ดึงข้อมูลอุปกรณ์
          </button>
          <button
            disabled={!live || !d.token}
            onClick={() =>
              run(async () => {
                const year = prompt(
                  "ข้อมูลปีงบ " +
                    d.year +
                    " ที่จังหวัดจะถูกแทนที่ทั้งปีด้วยข้อมูล " +
                    d.rows.length +
                    " แถว พิมพ์ปีงบเพื่อยืนยัน",
                );
                if (year === null) return;
                if (year !== String(d.year))
                  throw Error("ปีงบไม่ตรง ยกเลิกการส่งแล้ว");
                D({ ...d, token: null });
                const r = await api("instrument/send?year=" + d.year, {
                  token: d.token,
                  confirm: year,
                });
                await load(d.year);
                M(
                  r.status === "ok"
                    ? `✅ ส่งสำเร็จ ${d.rows.length} รายการ ไม่มีรายการถูกปฏิเสธ`
                    : status[r.status] + " · ดูรายละเอียดในประวัติส่งอุปกรณ์",
                );
              })
            }
          >
            ส่งอุปกรณ์เข้า สสจ.
          </button>
        </div>
        {!live && (
          <p>ยังไม่เปิดส่งจริง{demo ? " · ข้อมูลจำลองดูได้เฉพาะเงื่อนไขและ SQL" : ""}</p>
        )}
        <p>
          ใช้ nhso_adp_code เป็น billcode · สิทธิจาก hipdata_code · WEL รวม UCS ·
          สิทธิ 74 เฉพาะ 7 รหัสเข้า DIS
        </p>
        <details>
          <summary>ดู SQL สำหรับปีงบ {d.year}</summary>
          <pre>{d.sql}</pre>
        </details>
        {d.errors?.map((x) => (
          <p key={x} className="notice">
            {x}
          </p>
        ))}
        {total && (
          <h3>
            รพ. {total.hospcode} · {total.person_count} คน · {total.visit_count}{" "}
            ครั้ง · {total.qty} ชิ้น ·{" "}
            {Number(total.amount).toLocaleString("th-TH", {
              minimumFractionDigits: 2,
            })}{" "}
            บาท
          </h3>
        )}
        {d.rows?.length > 0 && (
          <>
            <p>
              {d.rows.length} แถว รวมยอด ALL ที่นับคนและครั้งไม่ซ้ำ · ผลตรวจใช้ได้ 10 นาที
            </p>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    {["รหัสอุปกรณ์", "สิทธิ", "คน", "ครั้ง", "ชิ้น", "บาท"].map((k) => (
                      <th key={k}>{k}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {d.rows.map((r, i) => (
                    <tr
                      key={i}
                      style={{
                        fontWeight:
                          r.billcode === "ALL" || r.fund === "ALL" ? 600 : 400,
                      }}
                    >
                      {[
                        "billcode",
                        "fund",
                        "person_count",
                        "visit_count",
                        "qty",
                        "amount",
                      ].map((k) => (
                        <td key={k}>{r[k]}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </article>
      <article>
        <h2>ประวัติส่งอุปกรณ์ ปีงบ {d.year}</h2>
        {!d.records.length && <p>ยังไม่มีประวัติการส่ง</p>}
        {d.records.map((x) => (
          <div key={x.id}>
            <History items={[x]} />
            {["unknown", "pending"].includes(x.status) && (
              <div className="row">
                หลังตรวจสอบกับจังหวัดแล้ว
                {[true, false].map((accepted) => (
                  <button
                    key={String(accepted)}
                    onClick={() =>
                      run(async () => {
                        if (
                          !confirm(
                            "ยืนยันผลจากจังหวัดสำหรับปี " +
                              d.year +
                              " ว่า" +
                              (accepted ? "รับครบแล้ว" : "ไม่ได้รับข้อมูล") +
                              "?",
                          )
                        )
                          return;
                        M(
                          await api(
                            "reconcile?record=" +
                              x.id +
                              "&accepted=" +
                              accepted,
                            {},
                          ),
                        );
                        await load(d.year);
                      })
                    }
                  >
                    {accepted ? "รับครบแล้ว" : "ยังไม่ได้รับ"}
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}
      </article>
    </>
  );
}
const SETTINGS_PATHS = [
  "/admin/settings",
  "/admin/database",
  "/admin/sql",
];
function normalizeAdminPath(p: string) {
  if (
    p === "/admin" ||
    p === "/admin/" ||
    p === "/admin/submissions" ||
    p === "/admin/reports" ||
    p.startsWith("/admin/reports/")
  )
    return "/admin/instrument";
  return p;
}
function Admin() {
  const initialPath = normalizeAdminPath(location.pathname);
  const [path, route] = useState(initialPath);
  const [settingsOpen, setSettingsOpen] = useState(() =>
    SETTINGS_PATHS.includes(initialPath),
  );
  const [drawerOpen, setDrawerOpen] = useState(false);
  function go(url, push = true) {
    const target = normalizeAdminPath(url);
    if (push && target !== path) window.history.pushState({}, "", target);
    route(target);
    M("");
    setDrawerOpen(false);
  }
  useEffect(() => {
    if (location.pathname !== initialPath)
      window.history.replaceState({}, "", initialPath);
    const back = () => go(location.pathname, false);
    window.addEventListener("popstate", back);
    return () => window.removeEventListener("popstate", back);
  }, []);
  useEffect(() => {
    if (SETTINGS_PATHS.includes(path)) setSettingsOpen(true);
  }, [path]);

  const [a, A] = useState(iso(-7)),
    [b, B] = useState(iso(-1)),
    [d, D] = useState<any>(),
    [msg, M] = useState(""),
    [busy, W] = useState(false);
  const cfg = d?.config;
  const set = (x) => D({ ...d, config: { ...cfg, ...x } });
  const load = async () => D(await api("admin?start=" + a + "&end=" + b));
  async function run(fn) {
    W(true);
    M("");
    try {
      await fn();
    } catch (e) {
      M(e.message);
    } finally {
      W(false);
    }
  }
  useEffect(() => {
    run(load);
  }, []);
  const navLink = (href: string, label: string, full = false) => (
    <a
      key={href}
      className={path === href ? "primary" : ""}
      aria-disabled={busy || !d}
      href={href}
      onClick={(e) => {
        if (!full && !e.ctrlKey && !e.metaKey) {
          e.preventDefault();
          if (!busy && d) go(href);
        } else {
          setDrawerOpen(false);
        }
      }}
    >
      {label}
    </a>
  );
  return (
    <>
      <Header hospital={cfg?.hospital} demo={d?.demo} />
      {(busy || msg) && (
        <div role="status" className="notice adminToast">
          <span>{busy ? "กำลังดำเนินการ…" : msg}</span>
          {!busy && (
            <button
              type="button"
              className="adminToastClose"
              aria-label="ปิดการแจ้งเตือน"
              onClick={() => M("")}
            >
              ×
            </button>
          )}
        </div>
      )}
      <main className="adminMain">
        <div className="adminBar">
          <button
            type="button"
            className="adminDrawerToggle"
            aria-expanded={drawerOpen}
            onClick={() => setDrawerOpen((v) => !v)}
          >
            <Menu size={18} /> เมนู
          </button>
        </div>
        {drawerOpen && (
          <div className="adminBackdrop" onClick={() => setDrawerOpen(false)} />
        )}
        <div className="adminShell">
          <nav
            className={"adminSide" + (drawerOpen ? " open" : "")}
            aria-label="เมนูผู้ดูแลระบบ"
          >
            {navLink("/admin/instrument", "ส่งอุปกรณ์ สสจ.")}
            {navLink("/admin/accident", "7 วันอันตราย")}
            {navLink("/admin/his-connect", "ส่ง HIS-Connect")}
            <div className="adminSep" />
            <button
              type="button"
              className="adminGroupBtn"
              aria-expanded={settingsOpen}
              onClick={() => setSettingsOpen((v) => !v)}
            >
              <span>ตั้งค่าระบบ</span>
              <span>{settingsOpen ? "▾" : "▸"}</span>
            </button>
            {settingsOpen && (
              <div className="adminSub">
                {navLink("/admin/settings", "ข้อมูลทั่วไปและแผนก")}
                {navLink("/admin/database", "ฐานข้อมูล HOSxP")}
                {navLink("/admin/sql", "แก้ไข SQL")}
              </div>
            )}
          </nav>
          <div className="adminContent">
            {d && (
              <fieldset disabled={busy} key={path}>
                {path === "/admin/accident" ? (
                  <Accident
                    {...{ api, run, M, iso, live: d.live, demo: d.demo }}
                  />
                ) : path === "/admin/his-connect" ? (
                  <article>
                    <h2>ส่ง HIS-Connect</h2>
                    <p>
                      เตรียมพื้นที่สำหรับเชื่อมต่อ HIS-Connect
                      (/service-time/save-service-time) ตั้งค่า SQL, URL, API
                      Key, Secret Key, ตารางส่งรายวัน และประวัติการส่ง 10
                      ครั้งล่าสุดในเฟสถัดไป
                    </p>
                  </article>
                ) : path === "/admin/sql" ? (
                  <>
                    <SqlEditor run={run} M={M} demo={d.demo} />
                    <article>
                      <h2>ประมวลผลย้อนหลังและสถานะซิงค์ (Dashboard)</h2>
                      <p>
                        {d.busy ? "กำลังทำงาน" : "พร้อมทำงาน"} · ดึงข้อมูลล่าสุด{" "}
                        {when(d.clock?.refresh)}
                      </p>
                      <Dates {...{ a, b, A, B }} />
                      <div className="row">
                        <button
                          type="button"
                          className="primary"
                          onClick={() =>
                            run(async () => {
                              M(
                                await api(
                                  "rebuild?start=" + a + "&end=" + b,
                                  {},
                                ),
                              );
                              await load();
                            })
                          }
                        >
                          คำนวณใหม่
                        </button>
                      </div>
                      <details>
                        <summary>
                          ประวัติการทำงานและผลซิงค์ล่าสุด ({d.logs.length})
                        </summary>
                        <History items={d.logs} />
                      </details>
                    </article>
                  </>
                ) : path === "/admin/database" ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const f = e.currentTarget;
                  const data = Object.fromEntries(new FormData(f));
                  const save =
                    (e.nativeEvent as SubmitEvent).submitter?.getAttribute(
                      "value",
                    ) === "save";
                  if (
                    save &&
                    !confirm("ตรวจสอบและบันทึกฐานข้อมูลนี้? ระบบจะปิดส่งอัตโนมัติ")
                  )
                    return;
                  run(async () => {
                    M(await api("database?save=" + save, data));
                    if (save) {
                      f.querySelectorAll<HTMLInputElement>(
                        "input[type=password]",
                      ).forEach((el) => (el.value = ""));
                      await load();
                    }
                  });
                }}
              >
                <article>
                  <h2>เชื่อมต่อ HOSxP XE4</h2>
                  <p>
                    ใช้บัญชีที่มีสิทธิ์ SELECT เท่านั้น ·
                    ทดสอบด้วยการอ่านทะเบียนแผนกและตรวจแผนการรัน SQL
                  </p>
                  {d.connection.has_host && (
                    <small>
                      **** หมายถึงบันทึกแล้ว เว้นช่อง Host และ Password ว่างเพื่อใช้ค่าเดิม
                      หากเปลี่ยนการเชื่อมต่อ ให้กรอกรหัสผ่านอีกครั้ง
                    </small>
                  )}
                  {d.demo && (
                    <p className="notice">
                      โหมดจำลอง • ต้องใช้ DATA_MODE=xe4 เพื่อบันทึกและดึงข้อมูลจริง
                    </p>
                  )}
                  <div className="row">
                    {Object.entries({
                      host: "Host / IP",
                      port: "Port",
                      database: "Database",
                      user: "Username",
                      password: "Password",
                    }).map(([k, v]) => (
                      <label key={k}>
                        {v}
                        <input
                          required={!d.connection["has_" + k]}
                          placeholder={
                            d.connection["has_" + k] ? "****" : undefined
                          }
                          type={
                            k === "port"
                              ? "number"
                              : k === "password" || k === "host"
                                ? "password"
                                : "text"
                          }
                          name={k}
                          defaultValue={d.connection[k] ?? ""}
                          autoComplete={
                            k === "host" || k === "password"
                              ? "new-password"
                              : "off"
                          }
                        />
                      </label>
                    ))}
                  </div>
                  <div className="row">
                    <button value="test">ทดสอบการเชื่อมต่อ</button>
                    <button className="primary" value="save" disabled={d.demo}>
                      ทดสอบและบันทึก
                    </button>
                  </div>
                  <small>บันทึกแล้วตรวจรายการห้องที่ตั้งค่าระบบก่อนส่ง สสจ.</small>
                </article>
              </form>
            ) : path === "/admin/settings" ? (
              <>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    run(async () => {
                      M(await api("settings", cfg));
                      await load();
                    });
                  }}
                >
                  <article>
                    <h2>ข้อมูลโรงพยาบาล</h2>
                    <div className="row">
                      <label>
                        ชื่อโรงพยาบาล
                        <input
                          required
                          value={cfg.hospital}
                          onChange={(e) => set({ hospital: e.target.value })}
                        />
                      </label>
                      <label>
                        รหัส 5 หลัก
                        <input
                          required
                          pattern="[0-9]{5}"
                          value={cfg.code}
                          onChange={(e) => set({ code: e.target.value })}
                        />
                      </label>
                    </div>
                    <h2>ทะเบียน KSK และ SPC</h2>
                    {!cfg.departments.length && (
                      <a href="/admin/database">
                        ไปตั้งค่าฐานข้อมูลเพื่อโหลดทะเบียนห้องตรวจ →
                      </a>
                    )}
                    <div className="scroll" style={{ maxHeight: 450 }}>
                      <table>
                        <thead>
                          <tr>
                            <th>ห้องตรวจ KSK</th>
                            <th>SPC</th>
                            <th>Dashboard</th>
                            <th>ส่ง สสจ.</th>
                          </tr>
                        </thead>
                        <tbody>
                          {cfg.departments.map((dep, i) => (
                            <tr key={dep.source}>
                              <td>
                                {dep.source} · {dep.room || dep.name}
                              </td>
                              <td>
                                {dep.code} · {dep.name}
                              </td>
                              {["show", "submit"].map((k) => (
                                <td key={k}>
                                  <input
                                    type="checkbox"
                                    aria-label={k + dep.source}
                                    disabled={
                                      k === "submit" &&
                                      (dep.code === "12" ||
                                        [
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
                                        ].includes(dep.source) ||
                                        (+dep.source >= 87 &&
                                          +dep.source <= 113))
                                    }
                                    checked={dep[k]}
                                    onChange={(e) =>
                                      set({
                                        departments: cfg.departments.map(
                                          (r, j) =>
                                            i === j
                                              ? { ...r, [k]: e.target.checked }
                                              : r,
                                        ),
                                      })
                                    }
                                  />
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </article>
                  <article>
                    <h2>เป้าหมาย (นาที)</h2>
                    <div className="row">
                      <label>
                        เป้าหมายรวม · เวลารวมตั้งแต่ลงทะเบียน
                        <input
                          required
                          type="number"
                          min={1}
                          max={1440}
                          value={cfg.total_goal || ""}
                          onChange={(e) => set({ total_goal: +e.target.value })}
                        />
                      </label>
                      {cfg.goals.map((v, i) => (
                        <label key={i}>
                          {titles[i + 1]}
                          <input
                            required
                            type="number"
                            min="1"
                            max="1440"
                            value={v || ""}
                            onChange={(e) =>
                              set({
                                goals: cfg.goals.map((x, j) =>
                                  j === i ? +e.target.value : x,
                                ),
                              })
                            }
                          />
                        </label>
                      ))}
                    </div>
                    <small>สีเหลืองเมื่อเกินเป้าไม่เกิน 20% สีแดงเมื่อเกินกว่านั้น</small>
                  </article>
                  <article>
                    <h2>ตารางทำงาน · เวลาไทย</h2>
                    <WorkTime k="refresh" cfg={cfg} set={set} />
                  </article>
                  <button className="primary">บันทึกการตั้งค่า</button>
                </form>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const body = Object.fromEntries(
                      new FormData(e.currentTarget),
                    );
                    run(async () => {
                      await api("password", body);
                      location.replace("/login?changed");
                    });
                  }}
                >
                  <article>
                    <h2>เปลี่ยนรหัสผ่านผู้ดูแลระบบ</h2>
                    <small>
                      ใช้รหัสใหม่ 12–256 ตัวอักษร เมื่อเปลี่ยนแล้วทุกเครื่องต้องเข้าสู่ระบบใหม่
                    </small>
                    <div className="row">
                      <label>
                        รหัสผ่านปัจจุบัน
                        <input
                          type="password"
                          required
                          name="current"
                          autoComplete="current-password"
                        />
                      </label>
                      <label>
                        รหัสผ่านใหม่
                        <input
                          type="password"
                          required
                          name="new"
                          autoComplete="new-password"
                          minLength={12}
                          maxLength={256}
                        />
                      </label>
                      <label>
                        ยืนยันรหัสผ่านใหม่
                        <input
                          type="password"
                          required
                          name="confirm"
                          autoComplete="new-password"
                          minLength={12}
                          maxLength={256}
                        />
                      </label>
                    </div>
                    <button className="primary">เปลี่ยนรหัสผ่าน</button>
                  </article>
                </form>
              </>
            ) : (
              <Instruments {...{ run, live: d.live, demo: d.demo, M }} />
            )}
              </fieldset>
            )}
          </div>
        </div>
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(
  path === "/" ? (
    <Dashboard />
  ) : path === "/heatmap" ? (
    <Heatmap />
  ) : path === "/flow" || path === "/admin/flow" ? (
    <Flow />
  ) : path === "/login" ? (
    <Login />
  ) : (
    <Admin />
  ),
);
