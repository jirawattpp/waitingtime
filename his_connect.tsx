import React, { useEffect, useState } from "react";

const STATUS_META: Record<string, { label: string; cls: string }> = {
  ok: { label: "สำเร็จ", cls: "hcBadge hcOk" },
  rejected: { label: "Reject", cls: "hcBadge hcRejected" },
  failed: { label: "ผิดพลาด", cls: "hcBadge hcFailed" },
  pending: { label: "กำลังส่ง", cls: "hcBadge hcPending" },
};

const SQL_TABS: [string, string][] = [
  ["visits", "1. Visits"],
  ["stages", "2. Timestamps"],
  ["diag", "3. Diagnosis"],
];

function fmtTime(s?: string) {
  return s
    ? new Date(s).toLocaleString("th-TH", {
        timeZone: "Asia/Bangkok",
        dateStyle: "short",
        timeStyle: "short",
      })
    : "—";
}

export default function HisConnect({ api, run, M, iso, live, demo, go }) {
  const [d, setD] = useState<any>(null);
  const [url, setUrl] = useState("");
  const [at, setAt] = useState("03:00");
  const [auto, setAuto] = useState(false);
  const [apiKey, setApiKey] = useState("");
  const [secretKey, setSecretKey] = useState("");
  const [editSql, setEditSql] = useState(false);
  const [sqlTab, setSqlTab] = useState("visits");
  const [sqls, setSqls] = useState<Record<string, string>>({
    visits: "",
    stages: "",
    diag: "",
  });
  const [day, setDay] = useState(iso(-1));
  const [preview, setPreview] = useState<any>(null);

  async function load() {
    const x = await api("his-connect");
    setD(x);
    setUrl(x.url);
    setAt(x.at);
    setAuto(x.auto);
    setSqls(x.sql);
    setApiKey("");
    setSecretKey("");
  }

  useEffect(() => {
    run(load);
  }, []);

  useEffect(() => {
    if (!d?.busy) return;
    const timer = setInterval(() => {
      api("his-connect")
        .then((x) => {
          setD(x);
          setAuto(x.auto);
        })
        .catch(() => clearInterval(timer));
    }, 3000);
    return () => clearInterval(timer);
  }, [d?.busy]);

  if (!d) return null;

  const canAuto =
    live &&
    !demo &&
    d.hospcode &&
    d.hospcode !== "00000" &&
    (d.has_api_key || apiKey.trim()) &&
    (d.has_secret_key || secretKey.trim());

  function saveSettings(clear = false) {
    run(async () => {
      if (clear && !confirm("ล้าง API Key และ Secret Key และปิดส่งอัตโนมัติ?"))
        return;
      const x = await api("his-connect/settings", {
        url,
        at,
        auto: clear ? false : auto,
        api_key: clear ? "" : apiKey,
        secret_key: clear ? "" : secretKey,
        clear,
      });
      setD(x);
      setUrl(x.url);
      setAt(x.at);
      setAuto(x.auto);
      setApiKey("");
      setSecretKey("");
      setPreview(null);
      M(clear ? "ล้างคีย์ HIS-Connect แล้ว" : "บันทึกการตั้งค่า HIS-Connect แล้ว");
    });
  }

  return (
    <fieldset disabled={d.busy}>
      <article className="sqlEditor">
        <div className="row spread">
          <h2>ส่ง HIS-Connect · เวลารอคอยราย Visit (แบบ A)</h2>
          <button type="button" onClick={() => setEditSql((v) => !v)}>
            {editSql ? "ปิด SQL" : "SQL"}
          </button>
        </div>
        <p>
          รหัสโรงพยาบาลจากตั้งค่าระบบ: <b>{d.hospcode || "ยังไม่กำหนด"}</b> ·{" "}
          {d.hospital}{" "}
          {(!d.hospcode || d.hospcode === "00000") && (
            <button type="button" onClick={() => go("/admin/settings")}>
              ไปตั้งค่ารหัสโรงพยาบาล
            </button>
          )}
        </p>
        <small>
          ยืนยันตัวตนผ่าน <code>/login/api-key</code> และส่งข้อมูล gzip ทีละ 200 Visit ไปยัง{" "}
          <code>/service-time/save-service-time</code>
        </small>

        {editSql && (
          <div className="hcSqlBox">
            <div className="row">
              {SQL_TABS.map(([k, label]) => (
                <button
                  key={k}
                  type="button"
                  aria-pressed={sqlTab === k}
                  className={sqlTab === k ? "primary" : ""}
                  onClick={() => setSqlTab(k)}
                >
                  {label}
                </button>
              ))}
            </div>
            <small>
              ใช้คำสั่ง SELECT/WITH อ่านอย่างเดียว คงตัวแปร <code>:visit_date</code>{" "}
              ไว้ทุกชุด การบันทึกจะพักส่งอัตโนมัติ
            </small>
            <textarea
              aria-label="SQL HIS-Connect"
              value={sqls[sqlTab] ?? ""}
              onChange={(e) =>
                setSqls({ ...sqls, [sqlTab]: e.target.value })
              }
            />
            <div className="row">
              <button
                type="button"
                className="primary"
                onClick={() =>
                  run(async () => {
                    const res = await api("his-connect/sql", sqls);
                    const fresh = await api("his-connect");
                    setD(fresh);
                    setSqls(fresh.sql);
                    setAuto(fresh.auto);
                    setPreview(null);
                    M(res);
                  })
                }
              >
                บันทึก SQL ทั้ง 3 ชุด
              </button>
              <button
                type="button"
                onClick={() =>
                  setSqls({ ...sqls, [sqlTab]: d.default_sql[sqlTab] })
                }
              >
                คืนค่าต้นฉบับแท็บนี้
              </button>
            </div>
          </div>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveSettings(false);
          }}
        >
          <label>
            URL ปลายทาง HIS-Connect (Base URL)
            <input
              type="url"
              required
              aria-label="URL HIS-Connect"
              placeholder="https://nrefer.moph.go.th/api/his"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
            />
          </label>
          <div className="row">
            <label style={{ flex: 1, minWidth: 220 }}>
              API Key {d.has_api_key ? "(บันทึกแล้ว · เว้นว่างเพื่อใช้ค่าเดิม)" : ""}
              <input
                type="password"
                aria-label="API Key"
                placeholder={d.has_api_key ? "****" : "กรอก API Key"}
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                autoComplete="new-password"
              />
            </label>
            <label style={{ flex: 1, minWidth: 220 }}>
              Secret Key{" "}
              {d.has_secret_key ? "(บันทึกแล้ว · เว้นว่างเพื่อใช้ค่าเดิม)" : ""}
              <input
                type="password"
                aria-label="Secret Key"
                placeholder={d.has_secret_key ? "****" : "กรอก Secret Key"}
                value={secretKey}
                onChange={(e) => setSecretKey(e.target.value)}
                autoComplete="new-password"
              />
            </label>
          </div>
          <div className="row">
            <label>
              เวลาส่งอัตโนมัติรายวัน (เวลาไทย)
              <input
                type="time"
                aria-label="เวลาส่ง HIS-Connect"
                value={at}
                onChange={(e) => setAt(e.target.value)}
              />
            </label>
            <label style={{ alignSelf: "flex-end", paddingBottom: 8 }}>
              <input
                type="checkbox"
                checked={auto}
                disabled={!canAuto && !auto}
                onChange={(e) => setAuto(e.target.checked)}
              />{" "}
              เปิดส่งอัตโนมัติรายวัน (ข้อมูลเมื่อวาน)
            </label>
          </div>
          {!live && (
            <small>
              ยังไม่เปิดส่งจริง{demo ? " (โหมดจำลอง)" : " (ตั้ง ALLOW_LIVE=yes ก่อนเปิดส่ง)"}
            </small>
          )}
          <div className="row">
            <button type="submit" className="primary">
              บันทึกการตั้งค่า
            </button>
            {(d.has_api_key || d.has_secret_key) && (
              <button type="button" onClick={() => saveSettings(true)}>
                ล้างคีย์
              </button>
            )}
          </div>
        </form>
      </article>

      <article>
        <h2>ดึงข้อมูลตรวจสอบและส่งด้วยมือ</h2>
        <div className="row">
          <input
            type="date"
            aria-label="วันที่ส่ง HIS-Connect"
            value={day}
            max={iso()}
            onChange={(e) => {
              setDay(e.target.value);
              setPreview(null);
            }}
          />
          <button
            type="button"
            className="primary"
            disabled={demo}
            onClick={() =>
              run(async () => {
                setPreview(null);
                setPreview(await api("his-connect/preview?day=" + day, {}));
              })
            }
          >
            ดึงข้อมูลและตรวจสอบ
          </button>
          <button
            type="button"
            disabled={!live || demo || !preview?.token}
            onClick={() =>
              run(async () => {
                if (
                  !confirm(
                    `ยืนยันส่งข้อมูล HIS-Connect วันที่ ${preview.day} (${preview.visits} Visit)?`,
                  )
                )
                  return;
                await api("his-connect/send", { token: preview.token });
                setPreview(null);
                await load();
                M("เริ่มส่งข้อมูล HIS-Connect แล้ว");
              })
            }
          >
            ส่งเข้า HIS-Connect
          </button>
        </div>
        {preview && (
          <p>
            วันที่ <b>{preview.day}</b> · พบ <b>{preview.visits}</b> Visit ·{" "}
            <b>{preview.stages}</b> Timestamp · <b>{preview.diags}</b> Diagnosis
            (ผลตรวจมีอายุ 15 นาที)
          </p>
        )}
      </article>

      <article>
        <h2>ประวัติการส่ง 10 ครั้งล่าสุด</h2>
        {d.logs.length === 0 ? (
          <small>ยังไม่มีประวัติการส่ง HIS-Connect</small>
        ) : (
          <div className="scroll">
            <table className="hcLogTable">
              <thead>
                <tr>
                  <th>สถานะ</th>
                  <th>เวลาที่ส่ง</th>
                  <th>วันที่ข้อมูล</th>
                  <th>วิธีส่ง</th>
                  <th>จำนวน Visit</th>
                  <th>HTTP / รายละเอียด</th>
                </tr>
              </thead>
              <tbody>
                {d.logs.map((x: any) => {
                  const meta = STATUS_META[x.status] || {
                    label: x.status,
                    cls: "hcBadge",
                  };
                  return (
                    <tr key={x.id}>
                      <td>
                        <span className={meta.cls}>{meta.label}</span>
                      </td>
                      <td>{fmtTime(x.at)}</td>
                      <td>{x.day || x.data?.visit_date || "—"}</td>
                      <td>
                        {x.data?.method === "auto" ? "อัตโนมัติ" : "ส่งด้วยมือ"}
                      </td>
                      <td>{x.data?.rows ?? x.data?.visits ?? "—"}</td>
                      <td className="hcDetail">
                        {x.data?.http_status ? `HTTP ${x.data.http_status}` : ""}
                        {x.data?.chunks != null
                          ? ` (${x.data.chunks}/${x.data.chunks_total ?? x.data.chunks} ชุด)`
                          : ""}
                        {x.data?.reason ? ` · ${x.data.reason}` : ""}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </article>
    </fieldset>
  );
}
