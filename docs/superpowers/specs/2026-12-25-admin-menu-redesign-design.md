# Admin Menu Redesign, Settings Consolidation & Local Dev Login Prefill

**Date:** 2026-12-25
**Scope:** Project 1 of 3 (followed by Project 2: User Hourly Heat Map, Project 3: HIS-Connect Type A submission)

## 1. Intent and Why

The current `/admin` interface renders 9 flat horizontal links inside a wrapping `<nav class="row">`. Three overlapping issues make navigation feel unstable and cluttered:

1. **Horizontal shift on click:** `body` lacks `scrollbar-gutter: stable` while `header section` and `main` are centered with `margin: auto`, so switching between short and tall admin pages shifts the entire header and menu horizontally.
2. **Vertical jump on click:** `go()` triggers `run(load)` on every route transition, injecting an inline `<p role="status" className="notice">กำลังดำเนินการ…</p>` directly below `<nav>` and pushing page content down and back up on every click.
3. **Cluttered, outdated menu:** Two dynamic items (`report_names.opd`, `report_names.instrument`) pop in after `/api/admin` loads, three legacy pages (`ภาพรวมและประมวลผล`, `ส่งข้อมูล สสจ.`, `ส่งข้อมูลเวลารอคอย`) are no longer used, and `จับคู่แผนก` (`/admin/flow`) jumps out to a separate page with no direct path back to settings.

Additionally, during local Windows development (`demo.ps1` / `local.ps1`), manually copying the temporary admin password on every login slows down iteration.

## 2. Goals, Non-Goals, and Anti-Goals

### Goals
- Replace the 9-item horizontal admin nav with a **stationary left sidebar (Variant 1 of A+C)** with **zero top sub-tabs** and **zero layout shift** on route changes.
- Restructure admin navigation into:
  - **Direct top-level links (3):**
    1. `ส่งอุปกรณ์ สสจ.` (`/admin/instrument`) — new default landing page for `/admin`
    2. `7 วันอันตราย` (`/admin/accident`)
    3. `ส่ง HIS-Connect` (`/admin/his-connect`) — placeholder page for Project 3
  - **Collapsible group (`ตั้งค่าระบบ`):** collapsed by default when on top-level sending pages; expands on click and auto-expands whenever the active route is one of its 4 sub-items:
    1. `ข้อมูลทั่วไปและแผนก` (`/admin/settings`)
    2. `ฐานข้อมูล HOSxP` (`/admin/database`)
    3. `แก้ไข SQL` (`/admin/sql`) — also houses Dashboard manual rebuild (`ประมวลผลย้อนหลัง`)
    4. `จับคู่แผนก` (`/admin/flow`) — opens full-screen flow editor (`flow.tsx`) with a clear back link to `/admin/settings`
- Retire `ภาพรวมและประมวลผล`, `ส่งข้อมูล สสจ.` (`/admin/reports`), and `ส่งข้อมูลเวลารอคอย` (`/admin/submissions`):
  - Redirect `/admin`, `/admin/reports`, `/admin/reports/*`, and `/admin/submissions` to `/admin/instrument`.
  - Stop background auto-sending for OPD waiting-time submissions and generic provincial reports (`report_tick`), while **preserving** Dashboard OPD stat pulling (`calculate`/backfill) and `/flow` snapshots.
  - Move `ส่งอุปกรณ์ สสจ.` SQL editing inline inside `/admin/instrument` (toggleable `SQL` editor like `7 วันอันตราย`) so it no longer navigates to `/admin/reports/instrument`.
- Provide **local-dev-only password prefill** on `/login` so developers don't re-type the password during local development.
- Update `smoke.mjs` and `test_waiting.py` to reflect the new admin navigation and retired OPD submission flow.

### Non-Goals
- Full implementation of `ส่ง HIS-Connect` (API auth, SQL queries, scheduler, 10-run color logs) — handled in Project 3.
- Public user Hourly Heat Map (`/heatmap`) — handled in Project 2.
- Redesigning the public Dashboard (`/`) or public Patient Flow (`/flow`) UI.

### Anti-Goals
- Never break Dashboard (`/`) OPD stat refresh or `/flow` hourly snapshot capture when removing OPD provincial submission.
- Never expose or prefill the admin password in Docker/production, when `ALLOW_LIVE=yes`, when using MariaDB (`DB_PASSWORD` set), or for non-loopback requests.
- Never introduce horizontal overflow on mobile viewports (`390×844`).

## 3. Approaches Considered

| Approach | Description | Tradeoffs |
| :--- | :--- | :--- |
| **Option A** | Fixed left sidebar (4 items) + top horizontal sub-tabs inside `ตั้งค่าระบบ` | Clean 4-item sidebar, but adds a second top menu bar on settings pages. |
| **Option B** | Sticky full-width top tab bar (4 tabs) + second sub-bar under `ตั้งค่าระบบ` | Full-width content area, but top height changes on settings pages and doesn't scale well if more reports are added. |
| **Option C** | Fixed left sidebar with two always-expanded groups (`ส่งข้อมูล` 3 items + `ตั้งค่าระบบ` 4 items) | One-click access to everything, but always shows 7 rows in the sidebar. |
| **Chosen: A+C Hybrid (Variant 1)** | Fixed left sidebar with 3 direct sending links (`ส่งอุปกรณ์ สสจ.`, `7 วันอันตราย`, `ส่ง HIS-Connect`) + collapsible `ตั้งค่าระบบ` group containing the 4 settings sub-items, with **no top sub-menu**. | Keeps frequent sending tasks one click away, tucks infrequent setup pages cleanly inside an expandable sidebar group, guarantees identical content top alignment across all pages, and eliminates all layout shift. |

**User Decision:** Approved **A+C Hybrid (Variant 1)** via visual mockup selection.

## 4. Detailed Design

### 4.1 Admin Layout & Anti-Shift Guarantees
- **Global stability:** Add `html { scrollbar-gutter: stable; }` in `style.css` so scrollbar appearance never shifts centered containers (`header section`, `main`, or the admin shell).
- **Admin shell layout:**
  - Desktop (`>= 860px`): Two-column grid (`grid-template-columns: 230px minmax(0, 1fr)`) inside `main` (or full admin container `width: min(1320px, 96%)`). Sidebar is `position: sticky; top: 16px; align-self: start;` with fixed `230px` width so menu items never wrap or jump horizontally.
  - Mobile (`< 860px`): Sidebar collapses into a toggle button (`☰ เมนู`) above admin content that opens a slide-over drawer / overlay panel (no page push, no horizontal overflow on `390×844`). Selecting any item closes the drawer automatically.
- **No-jump navigation & status notifications:**
  - Replace the inline `<p role="status" className="notice">` above page content with a **fixed floating toast/banner** (e.g., `position: fixed; top: 88px; right: 20px; z-index: 30;`, preserving `role="status"` for accessibility and tests) so loading states and save messages never shift page height.
  - In `Admin()`, do **not** call `run(load)` on every `go(url)` tab switch once initial `d` is loaded. Keep `d` cached across tab switches and only refresh `/api/admin` after mutations (`settings`, `database`, `sql`, `rebuild`) or initial mount.
- **Sidebar items and accordion behavior:**
  - Top-level links (always visible, static labels — no waiting for API before rendering):
    1. `ส่งอุปกรณ์ สสจ.` → `/admin/instrument`
    2. `7 วันอันตราย` → `/admin/accident`
    3. `ส่ง HIS-Connect` → `/admin/his-connect`
  - Visual separator, then collapsible button `ตั้งค่าระบบ` (`aria-expanded`):
    - Starts collapsed when landing on `/admin/instrument`, `/admin/accident`, or `/admin/his-connect`.
    - Starts expanded (and auto-expands) when the active route is `/admin/settings`, `/admin/database`, `/admin/sql`, or `/admin/flow`.
    - Clicking `ตั้งค่าระบบ` toggles expansion without navigating away from the current page.
    - Sub-items inside `ตั้งค่าระบบ`:
      - `ข้อมูลทั่วไปและแผนก` → `/admin/settings`
      - `ฐานข้อมูล HOSxP` → `/admin/database`
      - `แก้ไข SQL` → `/admin/sql`
      - `จับคู่แผนก` → `/admin/flow` (normal anchor navigation to full-screen `Flow` editor)
- **Active state:** Highlight the active link with `.primary` styling. All links remain clickable without shifting siblings.

### 4.2 Page & Route Behavior
- **Default `/admin` route & retired routes:**
  - Navigating to `/admin`, `/admin/reports`, `/admin/reports/*`, or `/admin/submissions` redirects (via client `history.replaceState` to `/admin/instrument`) so `/admin/instrument` is always the default landing view.
  - `Login()` redirects to `/admin/flow` when `?flow`, otherwise `/admin/instrument` (or `/admin`, which immediately renders `/admin/instrument`).
- **`ส่งอุปกรณ์ สสจ.` (`/admin/instrument`):**
  - Embeds an inline `SQL` toggle button (matching `accident.tsx`'s UX) directly inside `Instruments` rather than navigating to `/admin/reports/instrument`.
  - Backend adds `POST /api/instrument/sql` (or uses existing instrument definition update) to validate (`SELECT`/`WITH`, single statement, required placeholders/columns, read-only check), save custom instrument SQL, and reset to default `reports.GEAR`, while clearing active `instrument_schedules` auto-send or requiring re-check just like `7 วันอันตราย`.
- **`ส่ง HIS-Connect` (`/admin/his-connect`):**
  - Renders a clean placeholder card explaining that HIS-Connect (`/service-time/save-service-time`) settings, SQL editor, daily schedule, and 10-run log will be added in the next milestone (Project 3).
- **`ตั้งค่าระบบ → แก้ไข SQL` (`/admin/sql`):**
  - Keeps existing `SqlEditor` for HOSxP XE4 Dashboard SQL.
  - *(Our call)* Includes a compact **"ประมวลผลย้อนหลังและสถานะซิงค์ (Dashboard)"** card at the bottom of `/admin/sql` (using existing `POST /api/rebuild`, max 31 days), showing the last sync timestamp (`d.clock.refresh`) and a collapsed `<details>` list of recent system/sync/verification logs (`d.logs`) so Dashboard/`/flow` errors and `POST /api/rebuild`'s `"ดูผลตรวจสอบในประวัติ"` message remain inspectable without keeping the retired overview menu.
- **`ตั้งค่าระบบ → จับคู่แผนก` (`/admin/flow`):**
  - Continues opening the full-screen `Flow` diagram editor (`flow.tsx`).
  - In `flow.tsx` when `admin === true`, update the header `ผู้ดูแลระบบ` link (or back link) so returning to `/admin/settings` is one click away (while keeping `← ย้อนกลับ` → `/flow` for viewing the live flow).
- **`ตั้งค่าระบบ → ข้อมูลทั่วไปและแผนก` (`/admin/settings`):**
  - Preserves `HOSP_NAME`, `HOSP_CODE`, the full KSK/SPC department table (including both `แสดงบน Dashboard` and `submit` checkboxes), waiting-time targets (`เป้าหมาย (นาที)`), Dashboard pull interval (`รอบดึงข้อมูล`), and password change (`เปลี่ยนรหัสผ่านผู้ดูแลระบบ`).
  - *(Our call)* Keep the `submit` checkbox column intact in `/admin/settings` because the public Dashboard (`/`) defaults to `scope = "send"` (`r.submit !== false`), `POST /api/database?save=true` initializes new rooms with `submit = False`, and `engine.py`/`flow.py` query rooms where `d.show or d.submit`. Keeping the column guarantees zero unintended breakage to `/` and `/flow`.

### 4.3 Retiring OPD Waiting-Time & Generic Report Auto-Send
- In `main.py`:
  - Inside `tick()`: keep Dashboard data refresh (`calculate` for today + 3-day backfill) running as before, and **remove/disable** the OPD provincial `send(d, s, method="auto")` call so no OPD waiting-time data is ever auto-sent.
  - Inside `lifespan()`: stop registering `report_tick` (generic provincial reports scheduler). Keep `refresh_flow`, `tick` (Dashboard pull only), `instrument_tick`, and `accident_tick`.
  - Keep existing `daily_statistics` and `audit_logs` tables intact so historical data is never lost or migrated destructively.

### 4.4 Local-Dev-Only Admin Password Prefill
- **Backend (`main.py`):**
  - Add `GET /api/login-hint` (unauthenticated, returns `{"password": ""}` by default).
  - Returns `{"password": password}` **only when ALL of these conditions hold**:
    1. `env("DEV_PREFILL_PASSWORD") == "yes"`
    2. `not sending_enabled()` (`ALLOW_LIVE != "yes"`)
    3. `not env("DB_PASSWORD")` (local SQLite only, never MariaDB/Docker)
    4. `request.client` host is in `("127.0.0.1", "::1")` AND request `Host` header hostname is in `("127.0.0.1", "localhost")`
    5. Password has not been changed in DB away from env password (or returns current active local dev password? *Builder note:* return `env("ADMIN_PASSWORD")` only when no custom DB password hash overrides it, so once password is changed via UI, prefill stops automatically).
- **Local scripts:**
  - Set `$env:DEV_PREFILL_PASSWORD = 'yes'` in `demo.ps1` and `local.ps1` only.
  - Never set `DEV_PREFILL_PASSWORD` in `.env.example`, `setup.sh`, `compose.yaml`, `Dockerfile`, or `smoke.mjs`.
- **Frontend (`Login` in `web.tsx`):**
  - On mount, if `location.search !== "?changed"`, fetch `GET /api/login-hint`; if non-empty `password` is returned, populate the password input (`value` state) and display a subtle muted caption `กรอกรหัสผ่านอัตโนมัติ (โหมดพัฒนา Local)`.

## 5. Testing & Verification Scope

- **`test_waiting.py`:**
  - Verify `GET /api/login-hint` returns `""` by default, returns `""` when `ALLOW_LIVE=yes` or `DB_PASSWORD` is set or host is non-loopback, and returns the password only when all local-dev guards pass.
  - Verify `tick()` refreshes Dashboard stats without triggering OPD `send()`.
  - Verify `POST /api/instrument/sql` validates, saves, and resets instrument SQL cleanly.
- **`smoke.mjs`:**
  - Update navigation checks to use the new sidebar (`ส่งอุปกรณ์ สสจ.`, `7 วันอันตราย`, `ส่ง HIS-Connect`, expand `ตั้งค่าระบบ` → `ข้อมูลทั่วไปและแผนก`, `ฐานข้อมูล HOSxP`, `แก้ไข SQL`, `จับคู่แผนก`) on both desktop (`1440×960`) and mobile (`390×844` drawer).
  - Assert zero horizontal overflow (`scrollWidth <= innerWidth`) and assert sidebar `getBoundingClientRect().x` does not shift when switching between pages.
  - Remove assertions for retired `/admin/reports` and `/admin/submissions` pages.

## 6. Left to the Builder

- Exact icon selection (using existing `lucide-react` icons) and subtle visual polish (padding, borders, chevron rotation, drawer backdrop) matching the existing `#073c43` / `#006c63` / `#f1f6f7` hospital palette.
- Exact internal state structure for the collapsible sidebar and toast dismissal timing (e.g., keep toast visible until next action or add a close button while keeping `role="status"` readable by Playwright tests).
- Whether retired `/api/reports*` and `/api/send` backend routes are kept inert or removed — builder should ensure no unused code paths cause test regressions while keeping `test_waiting.py` clean and passing.
