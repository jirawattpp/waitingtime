import React, { useEffect, useRef, useState } from "react";
import * as echarts from "echarts/core";
import { HeatmapChart, BarChart } from "echarts/charts";
import {
  GridComponent,
  TooltipComponent,
  VisualMapComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { ArrowLeft, Flame, Lock, Clock3, TrendingUp, Calendar } from "lucide-react";
import { version as appVersion } from "./version.json";

echarts.use([
  HeatmapChart,
  BarChart,
  GridComponent,
  TooltipComponent,
  VisualMapComponent,
  CanvasRenderer,
]);

const GROUPS: Record<string, string> = {
  all: "ทั้งหมด",
  outpatient: "ผู้ป่วยนอก",
  er: "ฉุกเฉิน",
  admit: "Admit",
  refer: "Refer",
};

const METRICS: Record<string, { label: string; desc: string; unit: string }> = {
  arrivals: {
    label: "ผู้รับบริการใหม่รายชั่วโมง",
    desc: "คำนวณจากผลต่างยอดสะสมของ flow_hours ระหว่างชั่วโมงถัดไปกับชั่วโมงนั้น (ชั่วโมงที่ขาด snapshot จะเว้นว่าง)",
    unit: "ราย/ชม.",
  },
  active: {
    label: "คนอยู่ในระบบ ณ ชั่วโมงนั้น",
    desc: "จำนวนผู้รับบริการที่ยังอยู่ในจุดบริการ (ยังไม่กลับบ้าน/Admit/Refer) ณ ต้นชั่วโมงจาก flow_hours",
    unit: "รายในระบบ",
  },
};

function shortThaiDay(isoDay: string) {
  const dt = new Date(isoDay + "T00:00:00+07:00");
  return dt.toLocaleDateString("th-TH", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "Asia/Bangkok",
  });
}

function hourLabel(h: number | null | undefined) {
  if (h == null) return "—";
  const a = String(h).padStart(2, "0");
  const b = String((h + 1) % 24).padStart(2, "0");
  return `${a}:00–${b}:00`;
}

export function Heatmap() {
  const [days, setDays] = useState(14);
  const [group, setGroup] = useState("all");
  const [metric, setMetric] = useState<"arrivals" | "active">("arrivals");
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const mapRef = useRef<HTMLDivElement>(null);
  const avgRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    setError("");
    fetch(`/api/heatmap?days=${days}&group=${group}`)
      .then((r) => {
        if (!r.ok) throw new Error("โหลดข้อมูล Heat Map ไม่สำเร็จ");
        return r.json();
      })
      .then((d) => {
        if (active) setData(d);
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [days, group]);

  useEffect(() => {
    if (!data || !mapRef.current) return;
    const chart = echarts.init(mapRef.current);
    const matrix: (number | null)[][] = data[metric] || [];
    const sum = data.summary?.[metric] || { max: 0 };
    const maxVal = Math.max(1, sum.max || 0);
    const yLabels = (data.days as string[]).map(shortThaiDay);
    const xLabels = Array.from({ length: 24 }, (_, h) =>
      String(h).padStart(2, "0"),
    );
    const points: [number, number, number | string][] = [];
    matrix.forEach((row, yi) => {
      row.forEach((v, xi) => {
        points.push([xi, yi, v === null ? "-" : v]);
      });
    });
    const narrow = window.innerWidth < 760;
    const showLabel = !narrow && data.days.length <= 14;

    chart.setOption({
      animation: false,
      tooltip: {
        position: "top",
        formatter: (p: any) => {
          const [xi, yi, val] = p.value;
          const dayIso = data.days[yi];
          const dayStr = shortThaiDay(dayIso);
          const slot = hourLabel(xi);
          if (val === "-" || val === undefined || val === null) {
            return `<b>${dayStr}</b> · ${slot}<br/>ไม่มีข้อมูล snapshot`;
          }
          return `<b>${dayStr}</b> · ${slot}<br/>${METRICS[metric].label}: <b>${Number(val).toLocaleString()}</b> ${METRICS[metric].unit}`;
        },
      },
      grid: {
        top: 14,
        left: narrow ? 78 : 108,
        right: narrow ? 14 : 24,
        bottom: 62,
      },
      xAxis: {
        type: "category",
        data: xLabels,
        splitArea: { show: true },
        axisLabel: {
          color: "#365661",
          fontSize: narrow ? 10 : 12,
          interval: narrow ? 2 : 0,
        },
      },
      yAxis: {
        type: "category",
        data: yLabels,
        inverse: true,
        splitArea: { show: true },
        axisLabel: {
          color: "#22434e",
          fontSize: narrow ? 11 : 12,
        },
      },
      visualMap: {
        min: 0,
        max: maxVal,
        calculable: true,
        orient: "horizontal",
        left: "center",
        bottom: 4,
        inRange: {
          color: ["#edf6f6", "#a8e3d6", "#2ea591", "#f4b740", "#d9483b"],
        },
        text: ["หนาแน่นมาก", "น้อย"],
        textStyle: { color: "#43616b", fontSize: 12 },
      },
      series: [
        {
          name: METRICS[metric].label,
          type: "heatmap",
          data: points,
          label: {
            show: showLabel,
            fontSize: 11,
            color: "#15303a",
            formatter: (p: any) => (p.value[2] === "-" ? "" : p.value[2]),
          },
          itemStyle: {
            borderColor: "#ffffff",
            borderWidth: 1.5,
            borderRadius: 3,
          },
          emphasis: {
            itemStyle: {
              shadowBlur: 8,
              shadowColor: "rgba(7, 60, 67, 0.35)",
            },
          },
        },
      ],
    });
    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.dispose();
    };
  }, [data, metric]);

  useEffect(() => {
    if (!data || !avgRef.current) return;
    const chart = echarts.init(avgRef.current);
    const avg: (number | null)[] = data.summary?.[metric]?.avg_by_hour || [];
    const xLabels = Array.from({ length: 24 }, (_, h) =>
      String(h).padStart(2, "0") + ":00",
    );
    const narrow = window.innerWidth < 760;
    chart.setOption({
      animation: false,
      tooltip: {
        trigger: "axis",
        formatter: (items: any[]) => {
          const item = items[0];
          if (!item || item.value == null) return `${item?.name ?? ""}: ไม่มีข้อมูล`;
          return `<b>${hourLabel(item.dataIndex)}</b><br/>เฉลี่ย ${item.value} ${METRICS[metric].unit}`;
        },
      },
      grid: { top: 14, left: 42, right: 16, bottom: 32 },
      xAxis: {
        type: "category",
        data: xLabels,
        axisLabel: {
          color: "#45646f",
          fontSize: 11,
          interval: narrow ? 3 : 1,
        },
      },
      yAxis: {
        type: "value",
        splitLine: { lineStyle: { color: "#e5eff0" } },
        axisLabel: { color: "#45646f", fontSize: 11 },
      },
      series: [
        {
          type: "bar",
          data: avg,
          itemStyle: {
            color: metric === "arrivals" ? "#0f8c7a" : "#256d96",
            borderRadius: [4, 4, 0, 0],
          },
        },
      ],
    });
    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.dispose();
    };
  }, [data, metric]);

  const sum = data?.summary?.[metric];
  const chartHeight = Math.max(340, (data?.days?.length || 14) * 28 + 96);

  return (
    <div className="heatmapPage">
      <header>
        <section>
          <a className="brand" href="/">
            <Flame size={32} />
            <div>
              {data?.hospital || "โรงพยาบาลวังทอง"}
              <small>Heat Map ผู้รับบริการรายชั่วโมง · v{appVersion}</small>
            </div>
          </a>
          {data?.demo && <strong>ข้อมูลจำลอง</strong>}
          <span className="space" />
          <a href="/">
            <ArrowLeft size={17} /> Dashboard
          </a>
          <a href="/flow">ผังผู้ป่วย</a>
          <a href="/admin">
            <Lock size={15} /> ผู้ดูแลระบบ
          </a>
        </section>
      </header>
      <main>
        <h1>Heat Map จำนวนผู้รับบริการรายชั่วโมง</h1>
        <article className="heatmapControls">
          <div className="row">
            {(["arrivals", "active"] as const).map((k) => (
              <button
                key={k}
                type="button"
                aria-pressed={metric === k}
                className={metric === k ? "primary" : ""}
                onClick={() => setMetric(k)}
              >
                {METRICS[k].label}
              </button>
            ))}
            <span className="space" />
            {[7, 14, 30].map((n) => (
              <button
                key={n}
                type="button"
                aria-pressed={days === n}
                className={days === n ? "primary" : ""}
                onClick={() => setDays(n)}
              >
                {n} วัน
              </button>
            ))}
          </div>
          <div className="row">
            {Object.entries(GROUPS).map(([k, label]) => (
              <button
                key={k}
                type="button"
                aria-pressed={group === k}
                className={group === k ? "primary" : ""}
                onClick={() => setGroup(k)}
              >
                {label}
              </button>
            ))}
          </div>
          <small>{METRICS[metric].desc}</small>
        </article>

        {error && <p className="notice">{error}</p>}

        {data && sum && (
          <>
            <section className="heatmapCards">
              <div>
                <small>
                  <TrendingUp size={16} /> ชั่วโมงพีคสูงสุด
                </small>
                <b>{sum.max.toLocaleString()}</b>
                <small>
                  {sum.peak_day
                    ? `${shortThaiDay(sum.peak_day)} · ${hourLabel(sum.peak_hour)}`
                    : "ยังไม่มีข้อมูล"}
                </small>
              </div>
              <div>
                <small>
                  <Clock3 size={16} /> ช่วงเวลาหนาแน่นเฉลี่ยสูงสุด
                </small>
                <b>{hourLabel(sum.busiest_avg_hour)}</b>
                <small>
                  เฉลี่ย {sum.busiest_avg.toLocaleString()} {METRICS[metric].unit}
                </small>
              </div>
              <div>
                <small>
                  <Calendar size={16} /> ชั่วโมงที่มีข้อมูล
                </small>
                <b>{sum.filled_cells.toLocaleString()}</b>
                <small>
                  จาก {(data.days.length * 24).toLocaleString()} ช่อง ({data.days.length} วัน)
                </small>
              </div>
            </section>

            <article className="heatmapBox">
              <h2>
                ตารางความหนาแน่นรายชั่วโมง · {GROUPS[data.group] ?? GROUPS[group]} ({data.days.length} วันล่าสุด)
              </h2>
              <div
                ref={mapRef}
                className="heatmapCanvas"
                style={{ height: chartHeight }}
              />
            </article>

            <article className="heatmapAvg">
              <h2>ค่าเฉลี่ยรายชั่วโมง (00:00–23:00)</h2>
              <div ref={avgRef} style={{ height: 220, width: "100%" }} />
            </article>
          </>
        )}
      </main>
    </div>
  );
}
