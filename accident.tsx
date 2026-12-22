import { useState, useEffect } from "react";
const states = {
  ok: "สำเร็จ",
  failed: "ไม่สำเร็จ",
  partial: "ไม่ครบ",
  pending: "กำลังส่ง",
  unknown: "ยังยืนยันไม่ได้",
  unauthorized: "Token ไม่ผ่าน · พักส่งอัตโนมัติ",
};
export default function Accident({ api, run, M, iso, live, demo }) {
  const [d, D] = useState<any>(),
    [form, F] = useState<any>(),
    [key, K] = useState(""),
    [sql, S] = useState(""),
    [edit, E] = useState(false),
    [p, P] = useState<any>(),
    [start, A] = useState(""),
    [end, B] = useState(iso()),
    [limit, L] = useState(10);
  async function load(init = false) {
    const x = await api("accident");
    D(x);
    F({ start: x.start, end: x.end, auto: x.auto, minute: x.minute });
    S(x.sql);
    K("");
    P(null);
    if (init) {
      A(x.start);
      B(x.end && x.end < iso() ? x.end : iso());
    }
  }
  useEffect(() => {
    run(() => load(true));
  }, []);
  useEffect(() => {
    if (!d?.busy) return;
    const timer = setInterval(
      () =>
        api("accident")
          .then(D)
          .catch(() => clearInterval(timer)),
      3500,
    );
    return () => clearInterval(timer);
  }, [d?.busy]);
  if (!form) return null;
  function set(obj) {
    F({ ...form, ...obj });
    P(null);
  }
  function save(clear = false) {
    run(async () => {
      await api("accident/settings", {
        ...form,
        auto: clear ? false : form.auto,
        token: clear ? "" : key,
        clear,
      });
      await load();
      M(clear ? "ล้าง Token แล้ว" : "บันทึกการตั้งค่าแล้ว");
    });
  }
  return (
    <fieldset disabled={d.busy}>
      <article className="sqlEditor">
        <div className="row">
          <h2>7 วันอันตราย</h2>
          <button onClick={() => E(!edit)}>{edit ? "ปิด SQL" : "SQL"}</button>
          <a
            href="https://accident.plkhealth.go.th/manual"
            target="_blank"
            rel="noreferrer"
          >
            คู่มือจังหวัด
          </a>
        </div>
        <p>
          ส่งข้อมูลผู้ประสบอุบัติเหตุรายบุคคลไปยัง accident.plkhealth.go.th เท่านั้น
          หน้านี้แสดงเฉพาะยอดสรุป
        </p>
        {edit && (
          <>
            <p>
              <b>ห้ามว่าง</b> {d.required.join(", ")}
            </p>
            <p>
              คีย์อัปเดตรายเดิม hoscode + cid + visit_date · source = auto · วันที่
              ค.ศ. · hoscode, hn, cid, vn เป็นข้อความ
            </p>
            <p>
              คอลัมน์อื่นที่ต้องมีใน SQL ส่งค่า null ได้ ·{" "}
              {d.fields.filter((k) => !d.required.includes(k)).join(", ")}
            </p>
            <p>
              คง :start_date และ :end_date ไว้
              ระบบตรวจด้วยข้อมูลวันนี้และพักส่งอัตโนมัติเมื่อบันทึก
            </p>
            <textarea
              aria-label="SQL อุบัติเหตุ"
              value={sql}
              spellCheck={false}
              onChange={(e) => {
                S(e.target.value);
                P(null);
              }}
            />
            <button
              disabled={demo || sql === d.sql}
              onClick={() =>
                run(async () => {
                  const msg = await api("accident/sql", { sql, base: d.sql });
                  await load();
                  M(msg);
                })
              }
            >
              ตรวจและบันทึก SQL
            </button>
            <button onClick={() => S(d.sql)}>ยกเลิกการแก้ไข</button>
          </>
        )}
      </article>
      <article>
        <h2>ตั้งค่าส่งรายชั่วโมง</h2>
        <label>
          Token จังหวัด {d.has_token ? "· บันทึกแล้ว" : "· ยังไม่ได้บันทึก"}
          <input
            type="password"
            autoComplete="new-password"
            placeholder={d.has_token ? "****" : "กรอก Token"}
            value={key}
            onChange={(e) => {
              K(e.target.value);
              P(null);
            }}
          />
        </label>
        <p>
          เว้นว่างเพื่อใช้ค่าเดิม · ทุกชั่วโมงจะส่งซ้ำตั้งแต่วันเริ่มถึงวันปัจจุบัน
          เว้นวันสิ้นสุดไว้เพื่อส่งต่อเนื่อง
        </p>
        <div className="row">
          <label>
            เริ่ม
            <input
              type="date"
              value={form.start}
              onChange={(e) => set({ start: e.target.value })}
            />
          </label>
          <label>
            สิ้นสุด
            <input
              type="date"
              value={form.end || ""}
              onChange={(e) => set({ end: e.target.value || null })}
            />
          </label>
          <label>
            นาทีที่ส่งทุกชั่วโมง
            <input
              type="number"
              min="0"
              max="59"
              value={form.minute}
              onChange={(e) => set({ minute: +e.target.value })}
            />
          </label>
          <label>
            <input
              type="checkbox"
              disabled={!live}
              checked={form.auto}
              onChange={(e) => set({ auto: e.target.checked })}
            />{" "}
            ส่งอัตโนมัติ
          </label>
          <button className="primary" onClick={() => save()}>
            บันทึกการตั้งค่า
          </button>
          {d.has_token && (
            <button
              onClick={() => confirm("ล้าง Token และปิดส่งอัตโนมัติ?") && save(true)}
            >
              ล้าง Token
            </button>
          )}
        </div>
        {d.next && (
          <p>
            ส่งครั้งถัดไป{" "}
            {new Date(d.next).toLocaleString("th-TH", {
              timeZone: "Asia/Bangkok",
            })}{" "}
            น. เวลาไทย
          </p>
        )}
        {!live && (
          <p className="notice">
            ปิดส่งจริง · ต้องใช้ DATA_MODE=xe4 และ ALLOW_LIVE=yes
          </p>
        )}
      </article>
      <article>
        <h2>ส่งด้วยตนเอง</h2>
        <div className="row">
          <label>
            ตั้งแต่
            <input
              type="date"
              value={start}
              max={end}
              onChange={(e) => {
                A(e.target.value);
                P(null);
              }}
            />
          </label>
          <label>
            ถึง
            <input
              type="date"
              value={end}
              max={iso()}
              onChange={(e) => {
                B(e.target.value);
                P(null);
              }}
            />
          </label>
          <button
            disabled={
              demo ||
              !start ||
              !end ||
              start > end ||
              end > iso() ||
              sql !== d.sql
            }
            onClick={() =>
              run(async () => {
                P(null);
                P(
                  await api(
                    "accident/preview?start=" + start + "&end=" + end,
                    {},
                  ),
                );
              })
            }
          >
            ดึงข้อมูล
          </button>
          <button
            className="primary"
            disabled={!live || !p || !d.has_token || !!key || sql !== d.sql}
            onClick={() =>
              run(async () => {
                const token = p.token;
                P(null);
                M(await api("accident/send", { token }));
                await load();
              })
            }
          >
            ส่งข้อมูลจริง
          </button>
        </div>
        {p && (
          <>
            <p>
              พบ {p.total} · พร้อมส่ง {p.ready} · ข้าม {p.invalid} · คีย์ซ้ำ{" "}
              {p.overlap} รายการ
            </p>
            {Object.entries(p.missing).map(([k, n]) => (
              <span key={k}>
                {k} ว่าง {String(n)} รายการ{" "}
              </span>
            ))}
            {Object.entries(p.dates).map(([k, n]) => (
              <p key={k}>
                {k} · {String(n)} รายการ
              </p>
            ))}
            {!p.ready && <p>ส่งเฉพาะยอด 0 ให้จังหวัด</p>}
          </>
        )}
      </article>
      <article>
        <h2>ประวัติการส่ง {d.busy && "· กำลังทำงาน"}</h2>
        {!d.logs.length && <p>ยังไม่มีรายการ</p>}
        {d.logs.slice(0, limit).map(({ id, at, status, data: x }) => (
          <details key={id}>
            <summary>
              {at} · {x.method === "auto" ? "อัตโนมัติ" : "ส่งเอง"} ·{" "}
              {states[status]} · รับแล้ว {x.saved ?? "–"} / {x.total ?? "–"}
            </summary>
            <p>
              {x.start} ถึง {x.end} · {x.reason} · ข้าม {x.invalid ?? 0} ·
              ไม่ทราบผล {x.unknown ?? 0} · ยังไม่ส่ง {x.not_attempted ?? 0} · Sync
              log {x.sync ?? "–"}
            </p>
            {Object.entries(x.errors || {}).map(([k, n]) => (
              <p key={k}>
                HTTP {k} · {String(n)} รายการ
              </p>
            ))}
          </details>
        ))}
        {d.logs.length > limit && (
          <button onClick={() => L(limit + 10)}>ดูเพิ่มเติม</button>
        )}
      </article>
    </fieldset>
  );
}
