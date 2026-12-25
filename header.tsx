import React from "react";
import { Hourglass, Maximize, Lock, LogOut } from "lucide-react";
import { version as appVersion } from "./version.json";

const TOP_LINKS = [
  { href: "/", label: "Dashboard", match: (p: string) => p === "/" },
  {
    href: "/flow",
    label: "ผังผู้ป่วย",
    match: (p: string) => p === "/flow" || p === "/admin/flow",
  },
  {
    href: "/heatmap",
    label: "Heat Map",
    match: (p: string) => p === "/heatmap",
  },
  {
    href: "/admin",
    label: "ผู้ดูแลระบบ",
    match: (p: string) =>
      p === "/login" || (p.startsWith("/admin") && p !== "/admin/flow"),
    icon: true,
  },
];

export function TopHeader({
  hospital = "โรงพยาบาลวังทอง",
  demo = false,
  onLogout,
}: {
  hospital?: string;
  demo?: boolean;
  onLogout?: () => void;
}) {
  const path = location.pathname;
  return (
    <header>
      <section>
        <a className="brand" href="/">
          <Hourglass size={34} />
          <div>
            {hospital}
            <small>OPD Waiting Time · v{appVersion}</small>
          </div>
        </a>
        {demo && <strong>ข้อมูลจำลอง</strong>}
        <span className="space" />
        <nav className="topNav" aria-label="เมนูหลัก">
          {TOP_LINKS.map((item) => (
            <a
              key={item.href}
              href={item.href}
              className={item.match(path) ? "active" : ""}
              aria-current={item.match(path) ? "page" : undefined}
            >
              {item.icon && <Lock size={15} />}
              {item.label}
            </a>
          ))}
          {path === "/" && (
            <button
              type="button"
              title="เต็มหน้าจอ"
              onClick={() =>
                document.fullscreenElement
                  ? document.exitFullscreen()
                  : document.documentElement.requestFullscreen()
              }
            >
              <Maximize size={17} />
            </button>
          )}
          {onLogout && (
            <button type="button" onClick={onLogout}>
              <LogOut size={16} />
              ออกจากระบบ
            </button>
          )}
        </nav>
      </section>
    </header>
  );
}
