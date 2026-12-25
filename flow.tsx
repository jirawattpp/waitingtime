import { version as appVersion } from "./version.json";
import React, { useState, useEffect, useRef } from "react";
import {
  ArrowLeft,
  Ambulance,
  ClipboardList,
  HeartPulse,
  FilePenLine,
  Stethoscope,
  FlaskConical,
  ScanLine,
  BedDouble,
  Pill,
  Truck,
  Wallet,
  House,
  Activity,
  Maximize,
  Move,
  Minus,
  Plus,
  Hourglass,
  ArrowRight,
  RotateCcw,
  Check,
  Users,
} from "lucide-react";

const builtins: [string, string, number, number, string, any, string][] = [
  [
    "registration",
    "เวชระเบียน",
    90,
    320,
    "#475569",
    ClipboardList,
    "เปิด Visit แล้ว ยังไม่พบเวลาสิ้นสุดลงทะเบียนหรือเหตุการณ์ถัดไป",
  ],
  [
    "er",
    "ฉุกเฉิน ER",
    294,
    152,
    "#c62832",
    Ambulance,
    "รหัส 011 ที่ยังไม่พบสถานะปลายทาง การเงิน หรือคิวยา",
  ],
  [
    "screening",
    "จุดคัดกรอง",
    294,
    365,
    "#7042bc",
    HeartPulse,
    "ลงทะเบียนเสร็จ รอคัดกรอง หรือมีเวลาเริ่ม OPD-SCREEN",
  ],
  [
    "history",
    "ซักประวัติ",
    498,
    320,
    "#18834b",
    FilePenLine,
    "บันทึกความดันแล้ว ยังไม่พบเวลาเริ่มนับรอพบแพทย์ (service1) หรือเหตุการณ์ถัดไป",
  ],
  [
    "special",
    "คลินิกเฉพาะทาง",
    498,
    495,
    "#087b71",
    Activity,
    "ยังไม่ได้กำหนดรหัสคลินิกและจุดเริ่มบริการ",
  ],
  [
    "lab",
    "ห้องแลบ",
    702,
    152,
    "#a55c02",
    FlaskConical,
    "จำนวน Visit ที่มีรายการใน lab_head ในวันที่เลือก นับแยกจากสถานะหลัก",
  ],
  [
    "doctor",
    "ห้องตรวจแพทย์",
    702,
    320,
    "#20639a",
    Stethoscope,
    "เริ่มนับรอพบแพทย์จากเวลาใน service1 จนแพทย์เริ่มตรวจ จากนั้นใช้เวลาเริ่มและสิ้นสุด OPD-DOCTOR แยกสถานะการตรวจ",
  ],
  [
    "xray",
    "เอกซเรย์",
    702,
    495,
    "#a55c02",
    ScanLine,
    "จำนวน Visit ที่มีรายการใน xray_report นับแยกจากสถานะหลัก",
  ],
  ["admit", "Admit (IPD)", 906, 152, "#5142c8", BedDouble, "มีเลข AN ใน ovst"],
  [
    "pharmacy",
    "ห้องยา",
    1110,
    320,
    "#087591",
    Pill,
    "คิวยาล่าสุดกลุ่ม 2–4 ยังไม่พบเวลาจ่ายยา",
  ],
  [
    "refer",
    "ส่งต่อ Refer",
    906,
    495,
    "#ad430e",
    Truck,
    "พบ VN ใน referout และไม่มี AN",
  ],
  [
    "finance",
    "การเงิน",
    906,
    320,
    "#956308",
    Wallet,
    "พบรายการ rcpt_print แต่ยังไม่พบการเข้าคิวยาหรือสถานะสิ้นสุด",
  ],
  [
    "home",
    "สิ้นสุด",
    1314,
    320,
    "#197344",
    House,
    "พบเวลาจ่ายยา หรือสถานะกลับบ้าน เป็นหลักฐานจบขั้นตอน ไม่ยืนยันว่าออกจากโรงพยาบาลแล้ว",
  ],
];
const tabs = {
  all: "ทั้งหมด",
  outpatient: "ผู้ป่วยนอก",
  er: "ฉุกเฉิน",
  admit: "Admit",
  refer: "ส่งต่อ",
};
const original = builtins.map((s) => [s[2], s[3]]);
const admin = location.pathname === "/admin/flow";
function layout(key: string, fallback: number[][]) {
  try {
    const p = JSON.parse(localStorage.getItem(key) || "null");
    if (
      p?.length === fallback.length &&
      p.every(
        (x) => Array.isArray(x) && x.length === 2 && x.every(Number.isFinite),
      )
    )
      return p;
  } catch {}
  return fallback;
}
const initialEdges: [number, number, string, number?][] = [
  [0, 1, "ฉุกเฉิน"],
  [0, 2, "ทั่วไป"],
  [1, 8, "เส้นทาง Admit", -114],
  [1, 6, "ส่งตรวจ"],
  [2, 3, "ซักประวัติ"],
  [2, 4, "เฉพาะทาง"],
  [3, 6, "รอตรวจ"],
  [4, 6, "พบแพทย์"],
  [6, 5, "ตรวจแลบ"],
  [6, 7, "เอกซเรย์"],
  [6, 8, "Admit"],
  [6, 10, "ส่งต่อ"],
  [6, 11, "ชำระเงิน"],
  [11, 9, "คิวยา"],
  [9, 12, "จ่ายยา"],
  [4, 11, "ไม่พบแพทย์", 210],
  [11, 12, "ไม่มียา", -106],
];
function line(a: number[], b: number[], bend: number) {
  const dx = b[0] - a[0],
    dy = b[1] - a[1],
    h = Math.abs(dx) >= Math.abs(dy);
  const x1 = a[0] + (h && !bend ? Math.sign(dx) * 68 : 0),
    x2 = b[0] - (h && !bend ? Math.sign(dx) * 70 : 0);
  const y1 = a[1] + (bend ? Math.sign(bend) * 48 : h ? 0 : Math.sign(dy) * 48),
    y2 = b[1] + (bend ? Math.sign(bend) * 51 : h ? 0 : -Math.sign(dy) * 51);
  const mx = (x1 + x2) / 2,
    my = (y1 + y2) / 2;
  const cy = Math.max(22, Math.min(605, my + bend));
  if (bend === 210 && dx > 250) {
    const turn = b[0] - 102;
    return {
      d: `M${x1} ${y1} Q${x1} 588 ${x1 + 36} 588 H${turn - 22} Q${turn} 588 ${turn} 566 V${y2 + 22} Q${turn} ${y2} ${turn + 22} ${y2} H${x2 - 24} Q${x2} ${y2} ${x2} ${y2 - 3}`,
      x: (x1 + turn) / 2,
      y: 588,
    };
  }
  return {
    d: bend
      ? `M${x1} ${y1} C${x1} ${cy} ${x2} ${cy} ${x2} ${y2}`
      : h
        ? `M${x1} ${y1} C${mx} ${y1} ${mx} ${y2} ${x2} ${y2}`
        : `M${x1} ${y1} C${x1} ${my} ${x2} ${my} ${x2} ${y2}`,
    x: mx,
    y: bend ? (my + 3 * cy) / 4 : my,
  };
}
export function Flow() {
  const [calendar, setCalendar] = useState("");
  const [hour, selectHour] = useState("");
  const [data, D] = useState<any>(),
    [error, E] = useState(false),
    [filter, F] = useState("all"),
    [zoom, Z] = useState(1),
    [edit, A] = useState(admin),
    [pos, P] = useState<number[][]>(original),
    [detail, T] = useState<number | null>(null),
    [clock, C] = useState(Date.now());
  const [doc, B] = useState<any>({}),
    [info, I] = useState<any>(),
    [wire, W] = useState(false),
    [preview, V] = useState<any>(),
    [from, H] = useState<number | null>(null),
    [edge, J] = useState<number | null>(null),
    [msg, M] = useState(""),
    [name, N] = useState(""),
    [color, K] = useState("#167986"),
    [search, Q] = useState(""),
    [only, U] = useState(false),
    [saving, L] = useState(false);
  const revision = useRef<string | null>(null);
  const stations: typeof builtins = [
    ...builtins,
    ...(doc.boxes || []).map((b) => [
      b.id,
      b.name,
      700,
      100,
      b.color,
      Activity,
      "จุดบริการที่เพิ่มโดยแอดมิน",
    ]),
  ];
  const edges: typeof initialEdges = doc.edges || initialEdges;
  const key = "wt-layout-v2" + (doc.revision || "");
  const defaults = doc.positions || original;
  const pairs = doc.pairs || { "999": "home" };
  const drag = useRef<any>(null),
    svg = useRef<SVGSVGElement>(null);
  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const r = await fetch(
          "/api/flow" +
            (hour
              ? "?hour=" +
                encodeURIComponent(hour) +
                (calendar ? "&calendar_day=" + calendar.slice(0, 10) : "")
              : ""),
        );
        if (!r.ok) throw Error();
        const x = await r.json();
        let d = x.diagram;
        if (admin) {
          const res = await fetch("/api/diagram");
          if (res.status === 401) {
            location.replace("/login?flow");
            return;
          }
          if (!res.ok) throw Error();
          const info = await res.json();
          if (!active) return;
          I(info);
          d = info.diagram;
        }
        if (active) {
          if (hour && !x.hours.includes(hour)) {
            selectHour("");
            return;
          }
          if (
            revision.current === null ||
            (!admin && revision.current !== (d.revision || ""))
          ) {
            revision.current = d.revision || "";
            const base = d.positions || original;
            B(d);
            P(admin ? base : layout("wt-layout-v2" + revision.current, base));
            T(null);
          }
          D(x);
          E(false);
        }
      } catch {
        if (active) E(true);
      }
    }
    const delay = setTimeout(load, hour ? 90 : 0);
    const t = setInterval(() => {
      C(Date.now());
      load();
    }, 30000);
    return () => {
      active = false;
      clearTimeout(delay);
      clearInterval(t);
    };
  }, [hour, calendar]);
  const hours: string[] = data?.hours || [];
  const last = hours.length - 1;
  const index = hour ? Math.max(0, hours.indexOf(hour)) : last;
  const loading = data?.hour !== hour;
  const [hover, setHover] = useState<number | null>(null);
  const dateLabel = (h: string) =>
    new Date(h.slice(0, 10) + "T00:00:00+07:00").toLocaleDateString("th-TH", {
      day: "numeric",
      month: "short",
      year: "numeric",
      timeZone: "Asia/Bangkok",
    });
  const historicLabel = (h: string) =>
    dateLabel(h) + " · " + h.slice(11) + ":00 น.";
  function seek(i: number) {
    E(false);
    T(null);
    selectHour(hours[Math.min(last, Math.max(i, 0))]);
  }
  function link(a: number, b: number) {
    V(null);
    H(null);
    if (a === b) return;
    const found = edges.findIndex((e) => e[0] === a && e[1] === b);
    if (found >= 0) {
      J(found);
      M("มีเส้นนี้แล้ว แก้ไขหรือลบเส้นได้");
      return;
    }
    if (edges.length >= 120) {
      M("จำนวนเส้นเต็มแล้ว");
      return;
    }
    J(edges.length);
    M("เชื่อมแล้ว ตั้งชื่อเส้นหรือกดบันทึกผังได้เลย");
    B({
      ...doc,
      edges: [
        ...edges,
        [a, b, "", edges.some((e) => e[0] === b && e[1] === a) ? -95 : 0],
      ],
    });
  }
  function add() {
    if (!name.trim() || stations.length >= 38) return;
    const id =
      "box_" +
      Array.from(crypto.getRandomValues(new Uint8Array(6)), (n) =>
        n.toString(16).padStart(2, "0"),
      ).join("");
    const free = Array.from({ length: 40 }, (_, i) => [
      80 + (i % 8) * 175,
      102 + Math.floor(i / 8) * 112,
    ]).find(([x, y]) =>
      pos.every(([a, b]) => Math.abs(a - x) > 139 || Math.abs(b - y) > 99),
    );
    P([...pos, free || [700, 100]]);
    B({
      ...doc,
      boxes: [...(doc.boxes || []), { id, name: name.trim(), color }],
    });
    N("");
    W(false);
    H(null);
    T(stations.length);
    J(null);
    M("เพิ่มกล่องแล้ว ลากเพื่อจัดตำแหน่ง");
  }
  function removeBox(i: number) {
    if (i < builtins.length || !confirm("ลบกล่อง เส้น และการจับคู่ของกล่องนี้?"))
      return;
    const shift = (x) => (x > i ? x - 1 : x);
    B({
      ...doc,
      boxes: doc.boxes.filter((_, j) => j + builtins.length !== i),
      pairs: Object.fromEntries(
        Object.entries(pairs).filter(([k, v]) => v !== stations[i][0]),
      ),
      edges: edges
        .filter(([a, b]) => a !== i && b !== i)
        .map(([a, b, l, c]) => [shift(a), shift(b), l, c]),
    });
    P(pos.filter((_, j) => j !== i));
    T(null);
    J(null);
    H(null);
  }
  async function save() {
    L(true);
    try {
      const r = await fetch("/api/diagram", {
        method: "POST",
        headers: { "X-WT": "1", "Content-Type": "application/json" },
        body: JSON.stringify({
          ...doc,
          positions: pos,
          edges: edges.map(([a, b, l, c]) => [a, b, l, c || 0]),
          pairs,
          enabled: !!doc.enabled,
        }),
      });
      if (!r.ok) {
        M((await r.json()).detail || "บันทึกไม่สำเร็จ ตรวจสอบการเข้าสู่ระบบ");
        return;
      }
      location.assign("/flow");
    } catch {
      M("บันทึกไม่สำเร็จ ตรวจการเชื่อมต่อ");
    } finally {
      L(false);
    }
  }
  const codes = Array.from(
    new Set([
      ...Object.keys(info?.rooms || {}),
      ...Object.keys(info?.counts || {}),
      ...Object.keys(pairs),
    ]),
  ).sort(
    (a, b) =>
      (info?.counts[b] || 0) - (info?.counts[a] || 0) || a.localeCompare(b),
  );
  const mapped = !!data?.diagram?.enabled;
  function description(i) {
    const id = stations[i][0];
    if (!mapped) return stations[i][6];
    return id === "admit"
      ? "มี AN หรือจับคู่กับ Admit"
      : id === "home"
        ? "กลับบ้าน (999) หรือรหัสที่จับคู่กับสิ้นสุด"
        : "ตำแหน่งตาม ovst.cur_dep ที่จับคู่ไว้ ไม่แยกรอกับกำลังรับบริการ";
  }
  const g = loading ? null : data?.groups?.[filter],
    missing = data?.missing || [];
  const point = (e) =>
    new DOMPoint(e.clientX, e.clientY).matrixTransform(
      svg.current!.getScreenCTM()!.inverse(),
    );
  const stale =
    !hour && data?.time && clock - Date.parse(data.time) > 7 * 60000;
  const total = (n) =>
    n ? (n.wait || 0) + (n.active || 0) + (n.record || 0) : 0;
  function disabled(i: number) {
    const id = stations[i][0];
    return (
      !edit &&
      filter === "er" &&
      id !== "er" &&
      (missing.includes(id) || total(g?.nodes[id]) === 0)
    );
  }
  const move = (i, x, y) =>
    P((p) =>
      p.map((v, j) =>
        i === j
          ? [Math.min(1330, Math.max(74, x)), Math.min(556, Math.max(100, y))]
          : v,
      ),
    );
  if (admin && !info)
    return <main>{error ? "โหลดผังไม่สำเร็จ" : "กำลังโหลดผัง…"}</main>;
  return (
    <div className="flowPage">
      <header>
        <section>
          <a href={admin ? "/flow" : "/"}>
            <ArrowLeft size={17} />
            ย้อนกลับ
          </a>
          <div className="brand">
            ผังการไหลของผู้ป่วยนอก (OPD Workflow)<small>{data?.hospital} · v{appVersion}</small>
          </div>
          {data?.demo && <strong>ข้อมูลจำลอง</strong>}
          <span className="space" />
          <a href="/">หน้าหลัก</a>
          <a href="/heatmap">Heat Map</a>
          <a href={admin ? "/admin/settings" : "/admin"}>
            {admin ? "ตั้งค่าระบบ" : "ผู้ดูแลระบบ"}
          </a>
        </section>
      </header>
      <main>
        <article className="flowTools">
          <div className="row">
            {Object.entries(tabs).map(([k, v]) => (
              <button
                key={k}
                disabled={k === "refer" && missing.includes(k)}
                aria-pressed={filter === k}
                onClick={() => {
                  F(k);
                  T(null);
                }}
              >
                {v}
              </button>
            ))}
            <span className="space" />
            {admin ? (
              <>
                <button
                  aria-pressed={!wire}
                  onClick={() => {
                    W(false);
                    H(null);
                    M("");
                  }}
                >
                  ย้ายกล่อง
                </button>
                <button
                  aria-pressed={wire}
                  onClick={() => {
                    W(true);
                    H(null);
                    J(null);
                    T(null);
                    M("");
                  }}
                >
                  ลากเส้น
                </button>
                <button onClick={() => location.assign("/flow")}>ยกเลิก</button>
                <button className="primary" disabled={saving} onClick={save}>
                  บันทึกผังทุกเครื่อง
                </button>
              </>
            ) : edit ? (
              <>
                <button onClick={() => P(defaults)}>
                  <RotateCcw size={15} />
                  คืนตำแหน่ง
                </button>
                <button
                  onClick={() => {
                    P(layout(key, defaults));
                    A(false);
                  }}
                >
                  ยกเลิก
                </button>
                <button
                  className="primary"
                  onClick={() => {
                    try {
                      localStorage.setItem(key, JSON.stringify(pos));
                      A(false);
                    } catch {
                      alert("บันทึกไม่ได้ โปรดตรวจพื้นที่จัดเก็บเบราว์เซอร์");
                    }
                  }}
                >
                  <Check size={16} />
                  บันทึกผัง
                </button>
              </>
            ) : (
              <>
                <a className="mapButton" href="/admin/flow">
                  จับคู่แผนก
                </a>
                <button
                  className="primary"
                  disabled={!!hour}
                  onClick={() => {
                    A(true);
                    T(null);
                  }}
                >
                  <Move size={16} />
                  จัดผัง
                </button>
                <button title="ย่อ" onClick={() => Z(Math.max(0.6, zoom - 0.2))}>
                  <Minus size={16} />
                </button>
                <button onClick={() => Z(1)}>{Math.round(zoom * 100)}%</button>
                <button
                  title="ขยาย"
                  onClick={() => Z(Math.min(2.6, zoom + 0.2))}
                >
                  <Plus size={16} />
                </button>
                <button
                  onClick={() =>
                    document.fullscreenElement
                      ? document.exitFullscreen()
                      : document.documentElement.requestFullscreen()
                  }
                >
                  <Maximize size={16} />
                  เต็มหน้าจอ
                </button>
              </>
            )}
          </div>
          <div className="row">
            {!admin && !edit && data?.dates && (
              <select
                aria-label="เลือกวันที่ผัง"
                value={calendar}
                onChange={(e) => {
                  setCalendar(e.target.value);
                  selectHour(e.target.value);
                  T(null);
                  setHover(null);
                  E(false);
                }}
              >
                <option value="">ย้อนหลัง 24 ชั่วโมง</option>
                {data.dates.map((h) => (
                  <option key={h} value={h}>
                    {dateLabel(h)}
                  </option>
                ))}
              </select>
            )}
            <b>
              {hour
                ? historicLabel(hour)
                : hours.length
                  ? "วันนี้ " + dateLabel(data.day || hours[last])
                  : "วันนี้"}{" "}
              · {tabs[filter]} {g?.total?.toLocaleString() ?? "—"} ครั้ง
            </b>{" "}
            <span>
              {hour ? "บันทึกเมื่อ" : "อัปเดต"}{" "}
              {!loading && data?.time
                ? new Date(data.time).toLocaleTimeString("th-TH", {
                    timeZone: "Asia/Bangkok",
                  })
                : "—"}{" "}
              {hour ? "· รอบแรกที่สำเร็จในชั่วโมงนี้" : "· ดึงทุก 5 นาที"}
            </span>
            <span className="space" />
            {mapped ? (
              <span>ตาม cur_dep · ยังไม่จับคู่ {g?.unmapped ?? "—"} ครั้ง</span>
            ) : (
              <>
                <span>
                  <Hourglass color="#ad6907" size={15} />
                  คาดว่ารอ
                </span>
                <span>
                  <i />
                  กำลังบริการโดยประมาณ
                </span>
                <span>
                  <ArrowRight size={15} color="#216392" />
                  บันทึกแล้ว
                </span>
              </>
            )}
          </div>
          {(error || (!hour && (stale || data?.failed || !g)) || edit) && (
            <p className="notice">
              {admin
                ? wire
                  ? "ลากจากกล่องต้นทางไปปล่อยบนกล่องปลายทาง หรือคลิกทีละกล่อง · คลิกเส้นเพื่อแก้ไข"
                  : "ลากกล่องเพื่อจัดตำแหน่ง · เลือกลากเส้นเพื่อเชื่อมกล่อง · ตัวเลขอิงผังที่บันทึกล่าสุด"
                : edit
                  ? "ลากกล่องหรือใช้ปุ่มลูกศร แล้วบันทึกในเบราว์เซอร์นี้"
                  : error
                    ? "โหลดข้อมูลไม่สำเร็จ"
                    : loading
                      ? "กำลังโหลดผัง…"
                      : hour && !g
                        ? "ไม่มีข้อมูลที่บันทึกไว้ในชั่วโมงนี้"
                        : stale || data?.failed
                          ? "ข้อมูลอาจค้าง · ตรวจสอบการเชื่อมต่อและเวลาอัปเดต"
                          : data
                            ? "รอข้อมูลวันนี้จาก HOSxP"
                            : "กำลังโหลดผัง…"}
            </p>
          )}
        </article>
        {admin && (
          <article className="flowTools">
            <div className="row">
              <input
                placeholder="ชื่อกล่องใหม่"
                value={name}
                maxLength={16}
                onChange={(e) => N(e.target.value)}
              />
              <input
                type="color"
                aria-label="สีกล่อง"
                value={color}
                onChange={(e) => K(e.target.value)}
              />
              <button
                onClick={add}
                disabled={!name.trim() || stations.length >= 38}
              >
                เพิ่มกล่อง
              </button>
              <select
                aria-label="เลือกเส้น"
                value={edge ?? ""}
                onChange={(e) =>
                  J(e.target.value === "" ? null : Number(e.target.value))
                }
              >
                <option value="">เลือกเส้นเพื่อแก้ไข ({edges.length})</option>
                {edges.map(([a, b], i) => (
                  <option key={i} value={i}>
                    {stations[a][1]} → {stations[b][1]}
                  </option>
                ))}
              </select>
              {edge !== null && edges[edge] && (
                <>
                  <input
                    placeholder="ชื่อเส้น"
                    value={edges[edge][2]}
                    maxLength={24}
                    onChange={(e) =>
                      B({
                        ...doc,
                        edges: edges.map((v, i) =>
                          i === edge ? [v[0], v[1], e.target.value, v[3]] : v,
                        ),
                      })
                    }
                  />
                  <button
                    onClick={() => {
                      B({ ...doc, edges: edges.filter((_, j) => j !== edge) });
                      J(null);
                      M("ลบเส้นแล้ว");
                    }}
                  >
                    ลบเส้น
                  </button>
                </>
              )}
              <a className="mapButton" href="#pairs">
                จับคู่แผนก ↓
              </a>
            </div>
            {msg && <p role="status">{msg}</p>}
          </article>
        )}
        <article className="flowChart">
          <div className="flowTools timelineWrap">
            {!admin && !edit && hours.length >= 24 && (
              <section className="timeline" aria-label="ผังย้อนหลัง 24 ชั่วโมง">
                <div className="row">
                  <b>
                    {hour
                      ? "ย้อนหลัง · " + historicLabel(hour)
                      : "ย้อนหลัง 24 ชั่วโมง"}
                  </b>
                  <button
                    disabled={index <= 0}
                    aria-label="ก่อนหน้า 1 ชั่วโมง"
                    onClick={() => seek(index - 1)}
                  >
                    ‹
                  </button>
                  <button
                    disabled={index === last}
                    aria-label="ถัดไป 1 ชั่วโมง"
                    onClick={() => seek(index + 1)}
                  >
                    ›
                  </button>
                  <button
                    aria-pressed={!hour}
                    onClick={() => {
                      setCalendar("");
                      selectHour("");
                      T(null);
                      E(false);
                    }}
                  >
                    ล่าสุด
                  </button>
                  <span className="space" />
                  <small>
                    {hour && !loading && !g
                      ? "ไม่มีข้อมูลที่บันทึกไว้ในชั่วโมงนี้"
                      : "เวลาประเทศไทย · จุดสีเทาไม่มีข้อมูล"}
                  </small>
                </div>
                <div
                  className="timeTrack"
                  onPointerLeave={() => setHover(null)}
                >
                  <input
                    type="range"
                    min={0}
                    max={last}
                    step={1}
                    value={index}
                    aria-label="เลือกชั่วโมง"
                    aria-valuetext={hour ? historicLabel(hour) : "ล่าสุด"}
                    onPointerMove={(e) => {
                      const r = e.currentTarget.getBoundingClientRect();
                      setHover(
                        Math.max(
                          0,
                          Math.min(
                            last,
                            Math.round(
                              (last * (e.clientX - r.left - 8)) /
                                (r.width - 16),
                            ),
                          ),
                        ),
                      );
                    }}
                    onPointerUp={(e) => {
                      if (e.pointerType === "touch") setHover(null);
                    }}
                    onPointerDown={(e) => {
                      const r = e.currentTarget.getBoundingClientRect();
                      if (!hour && e.clientX >= r.right - 10) seek(last);
                    }}
                    onChange={(e) => seek(Number(e.target.value))}
                  />
                  <div>
                    {hours.map((h, i) => (
                      <button
                        key={h}
                        title={historicLabel(h)}
                        aria-label={historicLabel(h)}
                        aria-current={i === index}
                        className={data.available.includes(h) ? "hasData" : ""}
                        onMouseEnter={() => setHover(i)}
                        onClick={() => seek(i)}
                      >
                        <span>{h.slice(11)}</span>
                      </button>
                    ))}
                  </div>
                  {hover !== null && hours[hover] && (
                    <output
                      className="hourTip"
                      style={{
                        left: (hover / last) * 100 + "%",
                        transform: "translateX(-" + (hover / last) * 100 + "%)",
                      }}
                    >
                      {historicLabel(hours[hover])}
                    </output>
                  )}
                </div>
                <div className="dateEnds">
                  <span>{dateLabel(hours[0])}</span>
                  <span>{dateLabel(hours[last])}</span>
                </div>
              </section>
            )}
          </div>
          <svg
            viewBox="0 12 1404 608"
            ref={svg}
            style={{ width: zoom * 100 + "%", minWidth: 1050 * zoom }}
            aria-label="ผังการไหลของผู้ป่วย"
            onPointerMove={(e) => {
              const z = drag.current;
              if (z) {
                const p = point(e);
                if (z.wire) {
                  V([z.i, p.x, p.y]);
                  return;
                }
                move(z.i, p.x - z.x, p.y - z.y);
              }
            }}
            onPointerUp={(e) => {
              const z = drag.current;
              drag.current = null;
              V(null);
              if (!z?.wire) return;
              const el = document
                .elementFromPoint(e.clientX, e.clientY)
                ?.closest("[data-station]");
              if (!el) {
                H(null);
                return;
              }
              const target = Number(el.getAttribute("data-station"));
              if (target !== z.i) link(z.i, target);
              else if (from !== null && from !== target) link(from, target);
              else H(from === target ? null : target);
            }}
            onPointerCancel={() => {
              drag.current = null;
              V(null);
              H(null);
            }}
          >
            <defs>
              {stations.map(([id, , , , color]) => (
                <marker
                  key={id}
                  id={"arr" + id}
                  viewBox="0 0 8 8"
                  refX="8"
                  refY="4"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto"
                >
                  <path d="M0 0L8 4L0 8Z" fill={color} />
                </marker>
              ))}
            </defs>
            {edges.map(([a, b, label, bend], i) => {
              const { d, x, y } = line(pos[a], pos[b], bend || 0),
                color = stations[a][4],
                w = label.length * 5 + 10;
              return (
                <g
                  key={i}
                  onClick={() => {
                    if (admin) {
                      J(i);
                      H(null);
                      T(null);
                      M("");
                    }
                  }}
                  style={{ cursor: admin ? "pointer" : "default" }}
                  className={disabled(a) || disabled(b) ? "flowMuted" : ""}
                >
                  {admin && (
                    <path
                      d={d}
                      fill="none"
                      stroke={i === edge ? "#96d3f2" : "transparent"}
                      strokeWidth="15"
                      opacity=".65"
                    />
                  )}
                  <path
                    className="route"
                    d={d}
                    fill="none"
                    stroke={color}
                    strokeWidth="2.2"
                    opacity=".76"
                    markerEnd={"url(#arr" + stations[a][0] + ")"}
                  />
                  {label && (
                    <>
                      <rect
                        x={x - w / 2}
                        y={
                          y -
                          11 -
                          (Math.abs(pos[a][1] - pos[b][1]) < 60 && !bend
                            ? 17
                            : 0)
                        }
                        width={w}
                        height="21"
                        rx="4"
                        fill="white"
                        stroke={color}
                        strokeOpacity=".5"
                      />
                      <text
                        x={x}
                        y={
                          y +
                          4 -
                          (Math.abs(pos[a][1] - pos[b][1]) < 60 && !bend
                            ? 17
                            : 0)
                        }
                        textAnchor="middle"
                        fontSize="12"
                        fill={color}
                      >
                        {label}
                      </text>
                    </>
                  )}
                </g>
              );
            })}
            {preview && (
              <path
                pointerEvents="none"
                stroke="#1472b1"
                strokeWidth="4"
                fill="none"
                strokeDasharray="7 4"
                d={
                  "M" +
                  pos[preview[0]].join(" ") +
                  " L" +
                  preview[1] +
                  " " +
                  preview[2]
                }
              />
            )}
            {stations.map(([id, name, , , color, Icon, desc], i) => {
              const [x, y] = pos[i],
                n = g?.nodes[id],
                ok = n && !missing.includes(id);
              return (
                <g
                  data-station={i}
                  role="button"
                  tabIndex={disabled(i) ? -1 : 0}
                  aria-disabled={disabled(i)}
                  className={disabled(i) ? "flowMuted" : ""}
                  aria-label={name}
                  key={id}
                  style={{
                    cursor: disabled(i)
                      ? "not-allowed"
                      : edit
                        ? "move"
                        : "pointer",
                    touchAction: edit ? "none" : "auto",
                  }}
                  transform={`translate(${x - 68} ${y - 48})`}
                  onPointerDown={(e) => {
                    if (edit) {
                      e.currentTarget.setPointerCapture(e.pointerId);
                      const p = point(e);
                      drag.current = { i, wire, x: p.x - x, y: p.y - y };
                    }
                  }}
                  onKeyDown={(e) => {
                    if (edit && e.key.startsWith("Arrow")) {
                      e.preventDefault();
                      move(
                        i,
                        x +
                          (e.key === "ArrowLeft"
                            ? -8
                            : e.key === "ArrowRight"
                              ? 8
                              : 0),
                        y +
                          (e.key === "ArrowUp"
                            ? -8
                            : e.key === "ArrowDown"
                              ? 8
                              : 0),
                      );
                    } else if (!disabled(i) && e.key === "Enter") T(i);
                  }}
                  onClick={() =>
                    !disabled(i) &&
                    (!edit || (admin && !wire)) &&
                    T(detail === i ? null : i)
                  }
                >
                  <title>{description(i)}</title>
                  <rect
                    width="136"
                    height="96"
                    rx="8"
                    fill="white"
                    stroke={color}
                    strokeWidth={detail === i || from === i ? 5 : 1.6}
                  />
                  <path fill={color} d="M0 30V8Q0 0 8 0H128Q136 0 136 8V30Z" />
                  <Icon x={8} y={6} size={17} color="white" />
                  <text
                    x="30"
                    y="20"
                    fill="white"
                    fontWeight="600"
                    fontSize="14"
                  >
                    {name}
                  </text>
                  <text
                    x="10"
                    y="63"
                    fontSize="29"
                    fontWeight="600"
                    fill="#253449"
                  >
                    {ok ? total(n) : "—"}
                  </text>
                  <text
                    x="124"
                    y="59"
                    textAnchor="end"
                    fill="#64748b"
                    fontSize="13"
                  >
                    {!mapped && (id === "lab" || id === "xray")
                      ? "ครั้งสะสม"
                      : "ครั้ง"}
                  </text>
                  {ok && mapped ? (
                    <text x="10" y="84" fill={color} fontSize="12">
                      {id === "home"
                        ? "กลับบ้าน"
                        : id === "admit"
                          ? "รับไว้รักษา"
                          : "ตามจุดบริการ"}
                    </text>
                  ) : ok ? (
                    <>
                      <Hourglass x="10" y="73" size={13} color="#ad6907" />
                      <text x="26" y="85" fontSize="13">
                        {n.wait || 0}
                      </text>
                      <circle cx="56" cy="80" r="5" fill="#198650" />
                      <text x="66" y="85" fontSize="13">
                        {n.active || 0}
                      </text>
                      <ArrowRight x="90" y="73" size={14} color="#216392" />
                      <text x="106" y="85" fontSize="13">
                        {n.record || 0}
                      </text>
                    </>
                  ) : (
                    <text x="10" y="84" fill="#64748b" fontSize="12">
                      ยังไม่มีข้อมูล
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
        </article>
        {detail !== null && !disabled(detail) && (
          <article className="row">
            <Users size={20} />
            <b>{stations[detail][1]}</b>
            {description(detail)}
            {admin && detail >= builtins.length && (
              <button onClick={() => removeBox(detail)}>ลบกล่อง</button>
            )}
            <span className="space" />
            <button onClick={() => T(null)}>ปิด</button>
          </article>
        )}
        <p>
          {mapped ? (
            "นับ Visit จากตำแหน่งที่บันทึกใน cur_dep · AN เข้า Admit ก่อน · 999 กลับบ้าน · รวม ER และแผนกที่เลือก"
          ) : (
            <>
              นับตามเหตุการณ์ที่บันทึกในวันที่เลือก รวม ER 011 และแผนกที่เลือก · LAB
              และเอกซเรย์นับสะสม อาจซ้ำกับสถานะหลัก · เส้นแสดงเส้นทางบริการตัวอย่าง
              กดกล่องเพื่อดูเกณฑ์
            </>
          )}
        </p>
        {admin && (
          <article id="pairs">
            <h2>จับคู่แผนกกับกล่องในผัง</h2>
            <label className="row">
              <input
                type="checkbox"
                checked={!!doc.enabled}
                onChange={(e) => B({ ...doc, enabled: e.target.checked })}
              />
              ใช้ ovst.cur_dep แสดงตำแหน่งแทนการประมาณจากเวลา
            </label>
            <p>
              Visit ที่มี AN เข้า Admit ก่อนเสมอ · 999 กลับบ้าน · ไม่รวม Admit ในตารางนี้
              · เมื่อเปิดใช้ รหัสที่ยังไม่จับคู่จะแยกยอดไว้ ไม่เดาตำแหน่ง
            </p>
            <div className="row">
              <input
                placeholder="ค้นหารหัสหรือชื่อแผนก"
                value={search}
                onChange={(e) => Q(e.target.value)}
              />
              <label className="row">
                <input
                  type="checkbox"
                  checked={only}
                  onChange={(e) => U(e.target.checked)}
                />
                เฉพาะที่ยังไม่จับคู่
              </label>
              <b>
                ยังไม่จับคู่{" "}
                {codes.reduce(
                  (n, k) => n + (pairs[k] ? 0 : info.counts[k] || 0),
                  0,
                )}{" "}
                ครั้ง
              </b>
              <button className="primary" onClick={save} disabled={saving}>
                บันทึกผังทุกเครื่อง
              </button>
            </div>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>cur_dep</th>
                    <th>แผนก</th>
                    <th>วันนี้ (ครั้ง)</th>
                    <th>กล่องปลายทาง</th>
                  </tr>
                </thead>
                <tbody>
                  {codes
                    .filter(
                      (k) =>
                        (!only || !pairs[k]) &&
                        (k + " " + (info.rooms[k] || ""))
                          .toLowerCase()
                          .includes(search.trim().toLowerCase()),
                    )
                    .map((k) => (
                      <tr key={k}>
                        <td>{k || "ว่าง"}</td>
                        <td>{info.rooms[k] || "ไม่พบในทะเบียน"}</td>
                        <td>{info.counts[k] || 0}</td>
                        <td>
                          <select
                            aria-label={"จับคู่ " + k}
                            disabled={k === "999" || !k}
                            value={pairs[k] || ""}
                            onChange={(e) => {
                              const updated = { ...pairs };
                              if (e.target.value) updated[k] = e.target.value;
                              else delete updated[k];
                              B({ ...doc, pairs: updated });
                            }}
                          >
                            <option value="">ยังไม่จับคู่</option>
                            {stations.map(([id, n]) => (
                              <option key={id} value={id}>
                                {n}
                              </option>
                            ))}
                          </select>
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          </article>
        )}
      </main>
    </div>
  );
}
