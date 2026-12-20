// Crew's own version, updates and token use: shared by the footer (main.js) and the Crew menu popup.
import { div, svg } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { appHome, closeOverlay, exec, home, props, readTextFile, run, settings, setShared, shared, window } from "herdr";
import { icon as chromeIcon } from "./menus.js";
// Our own icons (icons/), else herdr's shipped ones.
const OWN = new Set(["download", "refresh-cw", "external-link"]);
const icon = (name, size) => OWN.has(name) ? svg(`mods/crew-sidebar/icons/${name}.svg`).size(size).flex_none() : chromeIcon(name, size);

const KEY = "crew.update";      // { at, latest, notes, error } in localStorage and shared state
const DAY = 86400000;

const ver = s => (String(s ?? "0").match(/\d+/g) ?? []).slice(0, 3).map(Number);
export function newer(a, b) {
  const x = ver(a), y = ver(b);
  for (let i = 0; i < 3; i++) if ((x[i] ?? 0) !== (y[i] ?? 0)) return (x[i] ?? 0) > (y[i] ?? 0);
  return false;
}

export function openUrl(url) {
  const p = window()?.platform;
  const [cmd, args] = p === "windows" ? ["rundll32", ["url.dll,FileProtocolHandler", url]]
    : p === "linux" ? ["xdg-open", [url]] : ["open", [url]];
  exec(cmd, args).catch(() => {});
}

export const tokens = n => n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1000 ? `${Math.round(n / 1000)}k` : String(n ?? 0);

export async function installed() {
  try { return JSON.parse(await readTextFile(`${appHome()}/mods/crew-sidebar/mod.json`)); } catch { return {}; }
}

async function checksOff() {
  try { return JSON.parse((await readTextFile(`${home()}/orchestrator/config.json`)) ?? "{}").update_check === false; } catch { return false; }
}

export function saved() {
  const s = shared(KEY);
  if (s) return s;
  try { return JSON.parse(localStorage.getItem(KEY) ?? "null"); } catch { return null; }
}

// Reads mod.json (and, for a newer version, CHANGELOG.md) from the repo on GitHub. One small request, no tokens.
// force: check now; otherwise only when the last check is a day old. Every view sees the answer (shared state).
export async function checkForUpdate(force = false) {
  const mine = await installed();
  if (!mine.repo || !mine.version) return null;
  let s = saved();
  if (!force && (await checksOff())) return s;
  if (force || !s || Date.now() - s.at > DAY) {
    const raw = `https://raw.githubusercontent.com/${mine.repo}/main`;
    try {
      const r = await fetch(`${raw}/mods/crew-sidebar/mod.json`);
      if (!r.ok) throw new Error(`GitHub answered ${r.status}`);
      const latest = (await r.json()).version ?? null;
      let notes = "";
      if (latest && newer(latest, mine.version)) {
        const c = await fetch(`${raw}/CHANGELOG.md`);
        let keep = false;
        notes = (c.ok ? await c.text() : "").split("\n").filter(l => {
          const m = l.match(/^##\s*\[?v?(\d+\.\d+\.\d+)/);
          if (m) keep = newer(m[1], mine.version);
          return keep;
        }).join("\n").trim();
      }
      s = { at: Date.now(), latest, notes };
    } catch (e) {
      s = { ...(s ?? {}), at: Date.now(), error: String(e?.message ?? e) };
    }
    localStorage.setItem(KEY, JSON.stringify(s));
    setShared(KEY, s);
  }
  return s;
}

// The update available now, or null.
export function pending(have) {
  const s = saved();
  return have && s?.latest && newer(s.latest, have) ? s : null;
}

// Runs kit/update.py in a tab: plain Python, no agent. It shows what changes and asks first.
export function startUpdate() {
  const wsl = window()?.platform === "windows" && Boolean(settings()?.wsl);
  const toLinux = p => p.replace(/^([A-Za-z]):[\\/]/, (_m, d) => `/mnt/${d.toLowerCase()}/`).replace(/\\/g, "/");
  const script = `${wsl ? toLinux(appHome()) : appHome()}/mods/crew-sidebar/kit/update.py`;
  const windows = window()?.platform === "windows" && !wsl;
  const argv = windows ? ["python", script]
    : ["sh", "-c", '"$(command -v python3 || command -v python)" "$1"; echo; echo "(press Enter to close)"; read _', "crew-update", script];
  localStorage.removeItem(KEY); // look again after the update
  setShared(KEY, null);
  run("tab.new", { name: "Crew update", folder: home(), argv, focus: true });
}

const ago = at => {
  const m = Math.round((Date.now() - at) / 60000);
  return m < 1 ? "just now" : m < 60 ? `${m}m ago` : m < 1440 ? `${Math.round(m / 60)}h ago` : `${Math.round(m / 1440)}d ago`;
};

// The popup the footer's Crew chip opens: version and update state, check now, update, token use, links.
export class CrewMenu {
  constructor(cx) {
    this.at = 0;
    this.focus = cx.focus_handle();
    this.focus.focus();
    cx.spawn(async cx => {
      this.mine = await installed();
      try { this.usage = JSON.parse(await readTextFile(`${home()}/orchestrator/health/crew-usage.json`)); } catch { this.usage = null; }
      cx.notify();
    });
  }

  check(cx) {
    this.checking = true;
    cx.notify();
    cx.spawn(async cx => {
      await checkForUpdate(true);
      this.checking = false;
      cx.notify();
    });
  }

  items() {
    const close = () => closeOverlay(props().overlay);
    const repo = this.mine?.repo;
    const up = pending(this.mine?.version);
    return [
      up ? { label: `Update to ${up.latest}`, icon: "download", accent: true, action: () => { close(); startUpdate(); } } : null,
      { label: this.checking ? "Checking…" : "Check for updates", icon: "refresh-cw", action: cx => this.checking || this.check(cx) },
      repo ? { label: "What's new", icon: "file-text", action: () => { close(); openUrl(`https://github.com/${repo}/blob/main/CHANGELOG.md`); } } : null,
      repo ? { label: "Open on GitHub", icon: "external-link", action: () => { close(); openUrl(`https://github.com/${repo}`); } } : null,
    ].filter(Boolean);
  }

  status(t) {
    const have = this.mine?.version;
    const s = saved();
    const up = pending(have);
    if (this.checking) return ["Checking GitHub…", t.dim];
    if (up) return [`${up.latest} is available`, t.accent ?? t.working];
    if (s?.error) return [`Couldn't check: ${s.error}`, t.blocked];
    if (s?.at) return [`Up to date · checked ${ago(s.at)}`, t.dim];
    return ["Not checked yet", t.dim];
  }

  usageBlock(t) {
    const u = this.usage;
    if (!u) return null;
    const labels = u.labels ?? {};
    const top = Object.entries(u.today?.by ?? {}).sort((a, b) => b[1] - a[1]).slice(0, 3)
      .map(([k, n]) => `${labels[k] ?? k} ${tokens(n)}`).join(" · ");
    return v_flex().px(8).py(6).gap(2).flex_none().text_size(11.5)
      .child(div().text_color(t.muted).child("Tokens spent running Crew"))
      .child(div().text_color(t.foreground).child(`Today ${tokens(u.today?.total)} · 7 days ${tokens(u.week?.total)} · 30 days ${tokens(u.month?.total)}`))
      .when(Boolean(top), el => el.child(div().truncate().text_color(t.dim).child(top)));
  }

  render(t) {
    const menu = this.items();
    const [line, color] = this.status(t);
    const up = pending(this.mine?.version);
    const head = v_flex().px(8).pt(6).pb(4).gap(1).flex_none()
      .child(div().text_size(13).font_medium().text_color(t.foreground).child(`Crew ${this.mine?.version ?? ""}`.trim()))
      .child(div().text_size(11.5).truncate().text_color(color).child(line))
      .when(Boolean(up?.notes), el => el.child(div().pt(3).text_size(11).text_color(t.muted)
        .child(up.notes.split("\n").filter(l => l.startsWith("- ")).slice(0, 3).map(l => l.replace(/\*\*/g, "")).join("\n"))));
    const sep = () => div().mx(7).my(4).h(1).bg(t.border).flex_none();
    const usage = this.usageBlock(t);
    return v_flex().id("crew-menu").track_focus(this.focus).w_full().min_h(0).p(5).bg(t.popover).text_size(12.8)
      .on_key_down((e, cx) => {
        if (e.key === "escape") closeOverlay(props().overlay);
        else if (e.key === "up" || e.key === "down") this.at = (this.at + (e.key === "down" ? 1 : menu.length - 1)) % menu.length;
        else if (e.key === "enter") menu[this.at]?.action(cx);
        else return;
        cx.stop_propagation();
        cx.notify();
      })
      .child(head).child(sep())
      .children(menu.map((item, i) => h_flex().id(`crew-menu-${i}`).h(31).px(8).gap(9).rounded(7).items_center().flex_none()
        .text_color(item.accent ? (t.accent ?? t.working) : t.foreground)
        .when(i === this.at, el => el.bg(t.selected)).hover(s => s.bg(t.hover)).cursor_pointer()
        .on_click((_e, cx) => { this.at = i; item.action(cx); cx.notify(); })
        .child(icon(item.icon, 14).text_color(item.accent ? (t.accent ?? t.working) : t.muted))
        .child(div().flex_1().truncate().child(item.label))))
      .when(Boolean(usage), el => el.child(sep()).child(usage));
  }
}
