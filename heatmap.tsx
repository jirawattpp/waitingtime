import React, { useEffect, useRef, useState } from "react";
import * as echarts from "echarts/core";
import { HeatmapChart, BarChart } from "echarts/charts";
import {
  GridComponent,
  TooltipComponent,
  VisualMapComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { Clock3, TrendingUp, Building2 } from "lucide-react";
import { TopHeader } from "./header";

echarts.use([
  HeatmapChart,
  BarChart,
  GridComponent,
  TooltipComponent,
  VisualMapComponent,
  CanvasRenderer,
]);

const MODES: Record<string, { label: string; short: string; desc: string }> = {
  spclty: {
    label: "spclty (แผนกเฉพาะทาง)",
    short: "spclty",
    desc: "แยกตามรหัสแผนกเฉพาะทาง (ovst.spclty → spclty.name) เรียงตามชื่อแผนก",
  },
  kskdepartment: {
    label: "kskdepartment (ห้องตรวจ/จุดบริการ)",
    short: "kskdepartment",
    desc: "แยกตามห้องตรวจหลัก (ovst.main_dep → kskdepartment.department) เรียงตามชื่อแผนก",
  },
};

const RANGES: { id: string; label: string; days: number; offset: number }[] = [
  { id: "today", label: "วันนี้", days: 1, offset: 0 },
  { id: "yesterday", label: "เมื่อวาน", days: 1, offset: 1 },
  { id: "7d", label: "7 วัน", days: 7, offset: 0 },
  { id: "14d", label: "14 วัน", days: 14, offset: 0 },
  { id: "30d", label: "30 วัน", days: 30, offset: 0 },
];

function shortThaiDate(isoDay: string) {
  const dt = new Date(isoDay + "T00:00:00+07:00");
  return dt.toLocaleDateString("th-TH", {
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

const THAI_COLLATOR = new Intl.Collator("th", {
  numeric: true,
  sensitivity: "base",
});

function clipName(s: string, maxLen: number) {
  return s.length > maxLen ? s.slice(0, maxLen - 1) + "…" : s;
}

export function Heatmap() {
  const [by, setBy] = useState<"spclty" | "kskdepartment">("spclty");
  const [rangeId, setRangeId] = useState("7d");
  const [metric, setMetric] = useState<"counts" | "avg">("counts");
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const mapRef = useRef<HTMLDivElement>(null);
  const avgRef = useRef<HTMLDivElement>(null);

  const range = RANGES.find((r) => r.id === rangeId) || RANGES[2];
  const effectiveMetric = range.days === 1 ? "counts" : metric;

  useEffect(() => {
    let active = true;
    setError("");
    fetch(`/api/heatmap?by=${by}&days=${range.days}&offset=${range.offset}`)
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
  }, [by, range.days, range.offset]);

  useEffect(() => {
    if (!data || !mapRef.current) return;
    const chart = echarts.init(mapRef.current);
    const depts: any[] = [...(data.departments || [])].sort(
      (a, b) =>
        THAI_COLLATOR.compare(String(a.name || ""), String(b.name || "")) ||
        String(a.code || "").localeCompare(String(b.code || "")),
    );
    const nameCounts = new Map<string, number>();
    depts.forEach((d) =>
      nameCounts.set(d.name, (nameCounts.get(d.name) || 0) + 1),
    );
    const narrow = window.innerWidth < 760;
    const yLabels = depts.map((d) =>
      clipName(
        (nameCounts.get(d.name) || 0) > 1 ? `${d.name} (${d.code})` : d.name,
        narrow ? 16 : 24,
      ),
    );
    const xLabels = Array.from({ length: 24 }, (_, h) =>
      String(h).padStart(2, "0"),
    );
    const points: any[] = [];
    let maxVal = 0;
    depts.forEach((dept) => {
      const series: number[] = dept[effectiveMetric] || [];
      series.forEach((v) => {
        if (v > maxVal) maxVal = v;
      });
    });
    const darkThreshold = maxVal * 0.58;
    depts.forEach((dept, yi) => {
      const series: number[] = dept[effectiveMetric] || [];
      series.forEach((v, xi) => {
        points.push(
          v > 0
            ? {
                value: [xi, yi, v],
                label: { color: v >= darkThreshold ? "#ffffff" : "#12382f" },
              }
            : [xi, yi, "-"],
        );
      });
    });

    chart.setOption({
      animation: false,
      tooltip: {
        position: "top",
        formatter: (p: any) => {
          const [xi, yi] = p.value;
          const dept = depts[yi];
          if (!dept) return "";
          const total = dept.counts[xi] ?? 0;
          const avg = dept.avg[xi] ?? 0;
          const pct = dept.total ? ((total / dept.total) * 100).toFixed(1) : "0.0";
          return (
            `<b>${dept.code} · ${dept.name}</b><br/>` +
            `ช่วงเวลา ${hourLabel(xi)}<br/>` +
            `ยอดรวม: <b>${total.toLocaleString()}</b> Visit (${pct}% ของแผนก)` +
            (data.day_count > 1 ? `<br/>เฉลี่ย: <b>${avg}</b> ราย/วัน` : "")
          );
        },
      },
      grid: {
        top: 34,
        left: narrow ? 118 : 196,
        right: narrow ? 14 : 24,
        bottom: 48,
      },
      xAxis: {
        type: "category",
        position: "top",
        data: xLabels,
        splitArea: { show: true },
        axisLabel: {
          margin: 10,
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
        max: Math.max(1, maxVal),
        calculable: false,
        orient: "horizontal",
        left: "center",
        bottom: 4,
        inRange: {
          color: ["#eef7f4", "#c2e7db", "#78ccb4", "#2da588", "#0b6e59", "#05473a"],
        },
        text: ["หนาแน่นมาก", "น้อย"],
        textStyle: { color: "#43616b", fontSize: 12 },
      },
      series: [
        {
          name: MODES[data.by]?.short || by,
          type: "heatmap",
          data: points,
          label: {
            show: !narrow,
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
  }, [data, effectiveMetric]);

  useEffect(() => {
    if (!data || !avgRef.current) return;
    const chart = echarts.init(avgRef.current);
    const barValues: number[] =
      effectiveMetric === "avg"
        ? data.summary?.hour_avg || []
        : data.summary?.hour_totals || [];
    const xLabels = Array.from({ length: 24 }, (_, h) =>
      String(h).padStart(2, "0") + ":00",
    );
    const narrow = window.innerWidth < 760;
    const unit = effectiveMetric === "avg" ? "ราย/วัน" : "Visit";
    chart.setOption({
      animation: false,
      tooltip: {
        trigger: "axis",
        formatter: (items: any[]) => {
          const item = items[0];
          if (!item) return "";
          return `<b>${hourLabel(item.dataIndex)}</b><br/>รวมทุกแผนก: <b>${Number(item.value).toLocaleString()}</b> ${unit}`;
        },
      },
      grid: { top: 14, left: 48, right: 16, bottom: 32 },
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
          data: barValues,
          itemStyle: {
            color: "#0f8c7a",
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
  }, [data, effectiveMetric]);

  const sum = data?.summary;
  const deptCount = data?.departments?.length || 10;
  const chartHeight = Math.max(320, deptCount * 30 + 102);

  return (
    <div className="heatmapPage">
      <TopHeader hospital={data?.hospital} demo={data?.demo} />
      <main>
        <h1>Heat Map จำนวนผู้รับบริการรายชั่วโมงแยกตามแผนก</h1>
        <article className="heatmapControls">
          <div className="row">
            {(["spclty", "kskdepartment"] as const).map((k) => (
              <button
                key={k}
                type="button"
                aria-pressed={by === k}
                className={by === k ? "primary" : ""}
                onClick={() => setBy(k)}
              >
                {MODES[k].label}
              </button>
            ))}
            <span className="space" />
            {RANGES.map((r) => (
              <button
                key={r.id}
                type="button"
                aria-pressed={rangeId === r.id}
                className={rangeId === r.id ? "primary" : ""}
                onClick={() => setRangeId(r.id)}
              >
                {r.label}
              </button>
            ))}
          </div>
          <div className="row spread">
            <small>{MODES[by].desc}</small>
            {range.days > 1 && (
              <div className="row" style={{ margin: 0 }}>
                <button
                  type="button"
                  aria-pressed={metric === "counts"}
                  className={metric === "counts" ? "primary" : ""}
                  onClick={() => setMetric("counts")}
                >
                  ยอดรวม
                </button>
                <button
                  type="button"
                  aria-pressed={metric === "avg"}
                  className={metric === "avg" ? "primary" : ""}
                  onClick={() => setMetric("avg")}
                >
                  เฉลี่ย/วัน
                </button>
              </div>
            )}
          </div>
        </article>

        {error && <p className="notice">{error}</p>}

        {data && sum && (
          <>
            <section className="heatmapCards">
              <div>
                <small>
                  <TrendingUp size={16} /> แผนก/ชั่วโมงพีคสูงสุด
                </small>
                <b>
                  {(effectiveMetric === "avg"
                    ? sum.peak_avg
                    : sum.peak_value
                  ).toLocaleString()}
                </b>
                <small>
                  {sum.peak_dept
                    ? `${sum.peak_dept} · ${hourLabel(sum.peak_hour)}`
                    : "ยังไม่มีข้อมูล"}
                </small>
              </div>
              <div>
                <small>
                  <Clock3 size={16} /> ชั่วโมงรวมทุกแผนกสูงสุด
                </small>
                <b>{hourLabel(sum.busiest_hour)}</b>
                <small>
                  {(effectiveMetric === "avg"
                    ? sum.busiest_hour_avg
                    : sum.busiest_hour_total
                  ).toLocaleString()}{" "}
                  {effectiveMetric === "avg" ? "ราย/วัน" : "Visit"}
                </small>
              </div>
              <div>
                <small>
                  <Building2 size={16} /> จำนวนแผนกและยอดรวม
                </small>
                <b>{sum.total_visits.toLocaleString()}</b>
                <small>
                  {sum.dept_count} แผนก ·{" "}
                  {data.start === data.end
                    ? shortThaiDate(data.start)
                    : `${shortThaiDate(data.start)} – ${shortThaiDate(data.end)}`}
                </small>
              </div>
            </section>

            <article className="heatmapBox">
              <h2>
                ความหนาแน่นรายชั่วโมง · {MODES[data.by]?.label}
              </h2>
              {data.departments.length === 0 ? (
                <small>ยังไม่มีข้อมูลผู้รับบริการในช่วงวันที่เลือก</small>
              ) : (
                <div
                  ref={mapRef}
                  className="heatmapCanvas"
                  style={{ height: chartHeight }}
                />
              )}
            </article>

            <article className="heatmapAvg">
              <h2>
                รวมทุกแผนกรายชั่วโมง (00:00–23:00 ·{" "}
                {effectiveMetric === "avg" ? "เฉลี่ยต่อวัน" : "ยอดรวม"})
              </h2>
              <div ref={avgRef} style={{ height: 220, width: "100%" }} />
            </article>
          </>
        )}
      </main>
    </div>
  );
}
