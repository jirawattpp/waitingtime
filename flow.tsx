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

const stations: [string, string, number, number, string, any, string][] = [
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
    "จำนวน Visit ที่มีรายการใน lab_head วันนี้ นับแยกจากสถานะหลัก",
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
const original = stations.map((s) => [s[2], s[3]]);
const key = "wt-layout-v2";
function layout() {
  try {
    const p = JSON.parse(localStorage.getItem(key) || "null");
    if (
      p?.length === stations.length &&
      p.every(
        (x) => Array.isArray(x) && x.length === 2 && x.every(Number.isFinite),
      )
    )
      return p;
  } catch {}
  return original;
}
const edges: [number, number, string, number?][] = [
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
  const [data, D] = useState<any>(),
    [error, E] = useState(false),
    [filter, F] = useState("all"),
    [zoom, Z] = useState(1),
    [edit, A] = useState(false),
    [pos, P] = useState<number[][]>(layout),
    [detail, T] = useState<number | null>(null),
    [clock, C] = useState(Date.now());
  const drag = useRef<any>(null),
    svg = useRef<SVGSVGElement>(null);
  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const r = await fetch("/api/flow");
        if (!r.ok) throw Error();
        const x = await r.json();
        if (active) {
          D(x);
          E(false);
        }
      } catch {
        if (active) E(true);
      }
    }
    load();
    const t = setInterval(() => {
      C(Date.now());
      load();
    }, 30000);
    return () => {
      active = false;
      clearInterval(t);
    };
  }, []);
  const g = data?.groups?.[filter],
    missing = data?.missing || [];
  const point = (e) =>
    new DOMPoint(e.clientX, e.clientY).matrixTransform(
      svg.current!.getScreenCTM()!.inverse(),
    );
  const stale = data?.time && clock - Date.parse(data.time) > 7 * 60000;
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
  return (
    <div className="flowPage">
      <header>
        <section>
          <a href="/">
            <ArrowLeft size={17} />
            ย้อนกลับ
          </a>
          <div className="brand">
            ผังการไหลของผู้ป่วยนอก (OPD Workflow)<small>{data?.hospital}</small>
          </div>
          {data?.demo && <strong>ข้อมูลจำลอง</strong>}
          <span className="space" />
          <a href="/">หน้าหลัก</a>
          <a href="/admin">ผู้ดูแลระบบ</a>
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
            {edit ? (
              <>
                <button onClick={() => P(original)}>
                  <RotateCcw size={15} />
                  คืนตำแหน่ง
                </button>
                <button
                  onClick={() => {
                    P(layout());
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
                <button
                  className="primary"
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
            <b>
              วันนี้ · {tabs[filter]} {g?.total?.toLocaleString() ?? "—"} ครั้ง
            </b>{" "}
            <span>
              อัปเดต{" "}
              {data?.time
                ? new Date(data.time).toLocaleTimeString("th-TH", {
                    timeZone: "Asia/Bangkok",
                  })
                : "—"}{" "}
              · ดึงทุก 5 นาที
            </span>
            <span className="space" />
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
          </div>
          {(error || stale || data?.failed || !g || edit) && (
            <p className="notice">
              {edit
                ? "ลากกล่องหรือใช้ปุ่มลูกศร แล้วบันทึกในเบราว์เซอร์นี้"
                : error || stale || data?.failed
                  ? "ข้อมูลอาจค้าง · ตรวจสอบการเชื่อมต่อและเวลาอัปเดต"
                  : data
                    ? "รอข้อมูลวันนี้จาก HOSxP"
                    : "กำลังโหลดผัง…"}
            </p>
          )}
        </article>
        <article className="flowChart">
          <svg
            viewBox="0 0 1404 620"
            ref={svg}
            style={{ width: zoom * 100 + "%", minWidth: 1050 * zoom }}
            aria-label="ผังการไหลของผู้ป่วย"
            onPointerMove={(e) => {
              const z = drag.current;
              if (z) {
                const p = point(e);
                move(z.i, p.x - z.x, p.y - z.y);
              }
            }}
            onPointerUp={() => (drag.current = null)}
            onPointerCancel={() => (drag.current = null)}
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
            {[
              "ลงทะเบียน",
              "คัดกรอง",
              "ซักประวัติ",
              "ตรวจรักษา",
              "ชำระเงิน",
              "รับยา",
              "สิ้นสุด",
            ].map((v, i) => (
              <text
                key={v}
                x={90 + i * 204}
                y="32"
                textAnchor="middle"
                fontWeight="600"
                fill="#44566b"
              >
                {i + 1}. {v}
              </text>
            ))}
            {edges.map(([a, b, label, bend], i) => {
              const { d, x, y } = line(pos[a], pos[b], bend || 0),
                color = stations[a][4],
                w = label.length * 5 + 10;
              return (
                <g
                  key={i}
                  className={disabled(a) || disabled(b) ? "flowMuted" : ""}
                >
                  <path
                    className="route"
                    d={d}
                    fill="none"
                    stroke={color}
                    strokeWidth="2.2"
                    opacity=".76"
                    markerEnd={"url(#arr" + stations[a][0] + ")"}
                  />
                  <rect
                    x={x - w / 2}
                    y={
                      y -
                      11 -
                      (Math.abs(pos[a][1] - pos[b][1]) < 60 && !bend ? 17 : 0)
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
                      (Math.abs(pos[a][1] - pos[b][1]) < 60 && !bend ? 17 : 0)
                    }
                    textAnchor="middle"
                    fontSize="12"
                    fill={color}
                  >
                    {label}
                  </text>
                </g>
              );
            })}
            {stations.map(([id, name, , , color, Icon, desc], i) => {
              const [x, y] = pos[i],
                n = g?.nodes[id],
                ok = n && !missing.includes(id);
              return (
                <g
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
                      drag.current = { i, x: p.x - x, y: p.y - y };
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
                    !disabled(i) && !edit && T(detail === i ? null : i)
                  }
                >
                  <title>{desc}</title>
                  <rect
                    width="136"
                    height="96"
                    rx="8"
                    fill="white"
                    stroke={color}
                    strokeWidth={detail === i ? 4 : 1.6}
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
                    {id === "lab" || id === "xray" ? "ครั้งสะสม" : "ครั้ง"}
                  </text>
                  {ok ? (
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
            {stations[detail][6]}
            <span className="space" />
            <button onClick={() => T(null)}>ปิด</button>
          </article>
        )}
        <p>
          นับตามเหตุการณ์ที่บันทึกในวันนี้ รวม ER 011 และแผนกที่เลือก · LAB และเอกซเรย์นับสะสม
          อาจซ้ำกับสถานะหลัก · เส้นแสดงเส้นทางบริการตัวอย่าง กดกล่องเพื่อดูเกณฑ์
        </p>
      </main>
    </div>
  );
}
