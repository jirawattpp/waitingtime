import { useState, useEffect } from "react";
const blank = {
  name: "",
  icon: "📊",
  enabled: true,
  source: "sql",
  url: "",
  delete_url: "",
  scope: "range",
  wire: "json",
  wrapper: "rows",
  auth: "none",
  success: "",
  sql: "",
  columns: [],
  frequency: "daily",
  weekday: 0,
  monthday: 1,
  clock: "02:00",
  period: "yesterday",
  year: new Date().getFullYear() + 543 + (new Date().getMonth() >= 9 ? 1 : 0),
  skip: true,
  auto: false,
};
const labels = {
  ok: "สำเร็จ",
  unknown: "ยังยืนยันไม่ได้",
  skipped: "ข้ามรายการซ้ำ",
  pending: "รอยืนยัน",
  failed: "ไม่สำเร็จ",
  blocked: "ตรวจสอบการตั้งค่า",
};
export function Reports({ api, run, go, M, live, initial = "" }) {
  const [items, L] = useState<any[]>([]),
    [s, S] = useState<any>(),
    [id, I] = useState(""),
    [key, K] = useState(""),
    [p, P] = useState<any>(),
    [logs, H] = useState([]),
    [scope, D] = useState<any>({}),
    [imported, U] = useState(false),
    [dirty, B] = useState(false);
  const builtin = ["opd", "instrument"].includes(id);
  const current = items.find((x) => x.id === id);
  async function load() {
    const list = await api("reports");
    L(list);
    return list;
  }
  useEffect(() => {
    run(async () => {
      const list = await load();
      if (initial) await open(list.find((x) => x.id === initial));
    });
  }, []);
  async function open(x?, imp = false) {
    I(x?.id || "");
    S(x ? { ...blank, ...x.spec, order: x.spec.order ?? items.length } : null);
    B(!x?.id);
    K("");
    P(null);
    D({});
    U(imp);
    H(x?.id ? await api("reports/" + x.id) : []);
  }
  function set(obj) {
    S({ ...s, ...obj });
    B(true);
    P(null);
  }
  function field(k, title, type = "text", opts?) {
    return (
      <label>
        {title}
        {opts ? (
          <select
            value={s[k]}
            onChange={(e) =>
              set({
                [k]:
                  typeof s[k] === "number" ? +e.target.value : e.target.value,
              })
            }
          >
            {Object.entries(opts).map(([v, t]) => (
              <option key={v} value={v}>
                {String(t)}
              </option>
            ))}
          </select>
        ) : (
          <input
            type={type}
            value={type === "checkbox" ? undefined : (s[k] ?? "")}
            checked={type === "checkbox" ? s[k] : undefined}
            onChange={(e) =>
              set({
                [k]:
                  type === "checkbox"
                    ? e.target.checked
                    : type === "number"
                      ? +e.target.value
                      : e.target.value,
              })
            }
          />
        )}
      </label>
    );
  }
  function save() {
    run(async () => {
      const k = await api("reports?key=" + id + "&imported=" + imported, {
        spec: s,
        secret: key,
      });
      const x = (await load()).find((x) => x.id === k);
      await open(x);
      M(
        builtin
          ? "บันทึกแล้ว · ตรวจตารางอัตโนมัติในหน้าส่ง"
          : "บันทึกแล้ว · ส่งอัตโนมัติ" +
              (x.spec.auto ? "เปิด" : "ปิด") +
              " สำหรับตารางในหน้านี้",
      );
    });
  }
  function action(a) {
    run(async () => {
      const confirmName =
        a === "delete"
          ? prompt("พิมพ์ชื่อรายงานเพื่อยืนยันการลบที่จังหวัดตามขอบเขตนี้")
          : undefined;
      if (a === "delete" && !confirmName) return;
      P(null);
      const result = await api("reports/" + id + "/" + a, {
        ...scope,
        token: p?.token,
        confirm: confirmName,
      });
      if (result.token) {
        P({ ...result, deleting: a === "scope" });
        if (result.columns.length && !s.columns.length) {
          S({ ...s, columns: result.columns });
          B(true);
          M("ตรวจฟิลด์ที่พบ บันทึก แล้วดึงตัวอย่างอีกครั้ง");
        }
      } else {
        M(labels[result] || result);
        H(await api("reports/" + id));
      }
    });
  }
  const template = (x) => ({
    ...x.spec,
    enabled: false,
    auto: false,
    sql: x.spec.sql.replace(/['"]\d{5}['"]|\b\d{5}\b/g, ":hospcode"),
  });
  if (!s)
    return (
      <article>
        <div className="row">
          <h2>ส่งข้อมูล สสจ.</h2>
          <button className="primary" onClick={() => open({ spec: blank })}>
            ＋ เพิ่มรายงาน
          </button>
          <label>
            นำเข้า JSON
            <input
              type="file"
              accept=".json"
              onChange={(e) => {
                const file = e.target.files[0];
                if (file)
                  run(async () => {
                    const x = JSON.parse(await file.text());
                    if (
                      !x.name ||
                      typeof x.sql !== "string" ||
                      !Array.isArray(x.columns)
                    )
                      throw Error("ตรวจรูปแบบไฟล์");
                    await open(
                      { spec: { ...x, enabled: false, auto: false } },
                      true,
                    );
                  });
              }}
            />
          </label>
        </div>
        {items.map((x) => (
          <article key={x.id}>
            <div className="row">
              <strong>
                {x.spec.icon} {x.spec.name}
              </strong>
              <small>
                {!x.spec.enabled
                  ? "ปิดใช้งาน"
                  : x.next
                    ? "ส่งถัดไป " +
                      new Date(x.next).toLocaleString("th-TH", {
                        timeZone: "Asia/Bangkok",
                      })
                    : x.id === "opd" || x.id === "instrument"
                      ? "ตั้งเวลาในหน้าส่ง"
                      : "ส่งด้วยตนเอง"}
              </small>
              {["opd", "instrument"].includes(x.id) && (
                <button
                  disabled={!x.spec.enabled}
                  className="primary"
                  onClick={() =>
                    go(
                      "/admin/" +
                        (x.id === "opd" ? "submissions" : "instrument"),
                    )
                  }
                >
                  เปิดหน้าส่ง
                </button>
              )}
              <button
                onClick={() =>
                  x.id === "opd" ? go("/admin/sql") : run(() => open(x))
                }
              >
                SQL
              </button>
              <button onClick={() => run(() => open(x))}>จัดการรายงาน</button>
              <button
                onClick={() =>
                  open({
                    spec: {
                      ...x.spec,
                      order: items.length,
                      name: x.spec.name + " สำเนา",
                      auto: false,
                      enabled: false,
                    },
                  })
                }
              >
                ทำสำเนา
              </button>
              <a
                download={x.id + ".json"}
                href={
                  "data:application/json;charset=utf-8," +
                  encodeURIComponent(JSON.stringify(template(x), null, 2))
                }
              >
                ส่งออก JSON
              </a>
            </div>
          </article>
        ))}
      </article>
    );
  return (
    <article className="sqlEditor">
      <div className="row">
        <button onClick={() => open()}>‹ รายงานทั้งหมด</button>
        <h2>{s.name || "เพิ่มรายงาน"}</h2>
        <button className="primary" onClick={save}>
          บันทึกรายงาน
        </button>
      </div>
      <div className="row">
        {field("name", "ชื่อรายงาน")}
        {field("icon", "ไอคอน")}
        {field("order", "ลำดับ", "number")}
        {field("enabled", "เปิดใช้งาน", "checkbox")}
      </div>
      {field("url", "URL ส่งข้อมูล · https://datacenter.plkhealth.go.th/…", "url")}
      {field("delete_url", "URL ลบข้อมูล (เว้นว่างเพื่อปิด)", "url")}
      <div className="row">
        {s.delete_url &&
          !builtin &&
          field("scope", "ขอบเขตลบ", "", {
            range: "ช่วงวันที่",
            opd: "แผนกและช่วงวันที่",
            fiscal: "ทั้งปีงบ",
          })}
        {field("wire", "รูปแบบ", "", {
          json: "JSON array",
          wrapped: "JSON object",
          csv: "CSV",
        })}
        {s.wire === "wrapped" && field("wrapper", "ชื่อคีย์รายการ")}
        {field("success", "ฟิลด์ที่ตอบ true (ว่างใช้เกณฑ์เดิม)")}
        {field("auth", "การยืนยันตัวตน", "", {
          none: "ไม่มี",
          bearer: "Bearer",
          key: "X-API-Key",
        })}
        {s.auth !== "none" && (
          <label>
            กุญแจ API
            <input
              type="password"
              placeholder={current?.has_key ? "****" : ""}
              value={key}
              onChange={(e) => {
                K(e.target.value);
                B(true);
                P(null);
              }}
            />
          </label>
        )}
      </div>
      <p>การแก้ SQL หรือปลายทางจะพักการส่งอัตโนมัติ เมื่อเปลี่ยน URL ให้ใส่กุญแจใหม่</p>
      {s.source === "opd" ? (
        <button onClick={() => go("/admin/sql")}>แก้ SQL ร่วมกับ Dashboard</button>
      ) : (
        <>
          <h3>SQL สรุปผล</h3>
          {s.source === "instrument" ? (
            <p>
              ฟิลด์สำคัญ · hospcode, fiscal_year, billcode, fund, person_count,
              visit_count, qty, amount
            </p>
          ) : (
            <p>
              ฟิลด์บังคับ ·{" "}
              {s.columns
                .filter((c) => c.required)
                .map((c) => c.name + (c.nullable ? " (ว่างได้)" : ""))
                .join(", ") || "ดึงตัวอย่างเพื่อตรวจชื่อคอลัมน์"}
            </p>
          )}
          <p>
            :hospcode · :record_date · :start_date · :end_date · :fiscal_year
          </p>
          <button
            onClick={() =>
              run(async () => {
                await navigator.clipboard.writeText(
                  "เขียน MariaDB SELECT หรือ WITH ชุดเดียวสรุปสถิติ ไม่มี ; ไม่มีข้อมูลระบุตัวบุคคล ใช้ :hospcode :record_date (วันสุดท้าย) :start_date :end_date (รวมวันสุดท้าย) :fiscal_year (พ.ศ.) โดยไม่ใส่เครื่องหมายคำพูด ตั้ง alias ตาม API " +
                    JSON.stringify(s.columns),
                );
                M("คัดลอกแล้ว");
              })
            }
          >
            คัดลอกคำแนะนำสำหรับ AI
          </button>
          <textarea
            aria-label="SQL รายงาน"
            value={s.sql}
            onChange={(e) => set({ sql: e.target.value })}
          />
          {s.columns.length > 0 && (
            <details open>
              <summary>ฟิลด์ผลลัพธ์</summary>
              {s.columns.map((c, i) => {
                const update = (obj) =>
                  set({
                    columns: s.columns.map((a, j) =>
                      i === j ? { ...c, ...obj } : a,
                    ),
                  });
                return (
                  <div className="row" key={i}>
                    <strong>{c.name}</strong>
                    <select
                      value={c.kind}
                      onChange={(e) => update({ kind: e.target.value })}
                    >
                      {["number", "integer", "text", "date"].map((t) => (
                        <option key={t}>{t}</option>
                      ))}
                    </select>
                    {["required", "nullable"].map((k) => (
                      <label key={k}>
                        {k}
                        <input
                          type="checkbox"
                          checked={c[k]}
                          onChange={(e) => update({ [k]: e.target.checked })}
                        />
                      </label>
                    ))}
                  </div>
                );
              })}
            </details>
          )}
        </>
      )}
      {builtin ? (
        <button
          onClick={() =>
            go("/admin/" + (id === "opd" ? "submissions" : "instrument"))
          }
        >
          เปิดหน้าส่งและตั้งเวลา
        </button>
      ) : (
        <>
          <h3>ช่วงข้อมูลและการส่งอัตโนมัติ</h3>
          <div className="row">
            {field("period", "ช่วงข้อมูล", "", {
              today: "วันนี้",
              yesterday: "เมื่อวาน",
              month: "เดือนนี้",
              previous: "เดือนก่อน",
              fiscal: "ปีงบปัจจุบัน",
              fixed: "เลือกปีงบ",
              range: "กำหนดเอง",
            })}
            {s.period === "fixed" && field("year", "ปีงบ พ.ศ.", "number")}
            {s.period === "range" && (
              <>
                {field("start", "เริ่ม", "date")}
                {field("end", "สิ้นสุด", "date")}
              </>
            )}
            {field("frequency", "รอบส่ง", "", {
              daily: "ทุกวัน",
              weekly: "รายสัปดาห์",
              monthly: "รายเดือน",
            })}
            {s.frequency === "weekly" &&
              field("weekday", "วัน", "", [
                "จันทร์",
                "อังคาร",
                "พุธ",
                "พฤหัสบดี",
                "ศุกร์",
                "เสาร์",
                "อาทิตย์",
              ])}
            {s.frequency === "monthly" &&
              field("monthday", "วันที่ 1–31", "number")}
            {field("clock", "เวลาไทย", "time")}
            {field("skip", "ข้ามข้อมูลเดิม", "checkbox")}
            {field("auto", "เปิดส่งอัตโนมัติ", "checkbox")}
          </div>
          <p>
            บันทึกและตรวจตัวอย่างก่อนเปิดส่งอัตโนมัติ{" "}
            {current?.next &&
              " · รอบถัดไป " +
                new Date(current.next).toLocaleString("th-TH", {
                  timeZone: "Asia/Bangkok",
                })}
          </p>
          <div className="row">
            <button onClick={save}>บันทึก</button>
            <button disabled={dirty} onClick={() => action("preview")}>
              ดึงตัวอย่าง
            </button>
            <button
              className="primary"
              disabled={!live || dirty || !s.enabled || !p || p.deleting}
              onClick={() => action("send")}
            >
              ส่งข้อมูล
            </button>
          </div>
        </>
      )}
      {s.delete_url && (
        <details>
          <summary>ลบข้อมูลที่จังหวัด</summary>
          <div className="row">
            {(s.scope === "fiscal"
              ? ["year"]
              : s.scope === "opd"
                ? ["start", "end", "opd"]
                : ["start", "end"]
            ).map((k) => (
              <label key={k}>
                {k}
                <input
                  type={k === "year" ? "number" : k === "opd" ? "text" : "date"}
                  value={scope[k] || ""}
                  onChange={(e) => {
                    D({ ...scope, [k]: e.target.value });
                    P(null);
                  }}
                />
              </label>
            ))}
            <button disabled={dirty} onClick={() => action("scope")}>
              ตรวจขอบเขต
            </button>
          </div>
        </details>
      )}
      {p && (
        <>
          <pre>{JSON.stringify(p.scope, null, 2)}</pre>
          {p.deleting ? (
            <button
              disabled={!live || !s.enabled || dirty}
              onClick={() => action("delete")}
            >
              ยืนยันลบที่จังหวัด
            </button>
          ) : (
            <>
              <b>{p.rows.length} รายการ</b>
              <pre>{JSON.stringify(p.rows, null, 2)}</pre>
            </>
          )}
        </>
      )}
      {["manual", "auto"].map((method) => (
        <details key={method}>
          <summary>
            {method === "auto" ? "ประวัติอัตโนมัติ" : "ประวัติส่งเองและลบ"}
          </summary>
          {logs
            .filter((x) => (x.data.method || "manual") === method)
            .map((x) => (
              <details key={x.id}>
                <summary>
                  {x.at} · {x.kind.startsWith("del-") ? "ลบ" : "ส่ง"} · {x.day} ·{" "}
                  {labels[x.status] || x.status}
                </summary>
                <pre>{JSON.stringify(x.data, null, 2)}</pre>
                {["pending", "unknown"].includes(x.status) &&
                  [true, false].map((accepted) => (
                    <button
                      key={String(accepted)}
                      onClick={() =>
                        run(async () => {
                          if (
                            !confirm(
                              "ตรวจผลกับจังหวัดแล้ว และต้องการบันทึกว่า" +
                                (accepted ? "สำเร็จ" : "ไม่สำเร็จ") +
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
                          H(await api("reports/" + id));
                        })
                      }
                    >
                      {accepted ? "ยืนยันสำเร็จ" : "ยืนยันไม่สำเร็จ"}
                    </button>
                  ))}
              </details>
            ))}
        </details>
      ))}
    </article>
  );
}
