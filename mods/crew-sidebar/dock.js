// The Leads dock: the standing crew at the bottom of the sidebar, one mascot per Lead with its name under it.
// Working Leads bob slightly (native .loop, no timer); a Lead that needs you, or has a worker that does, gets a
// red ring and "!"; idle ones are dimmed; registered Leads whose tab is closed are faded with a × and start
// again on click. Hover: its workers first, then its own status and board row. Hover/click also highlight its
// group in the Agents list (shared "crew.leadHover" / "crew.leadFocus").
// Data: ~/orchestrator/leads.json (lead.py register), herdr's terminals/agents, the boards, tabs-snapshot.json.

import { div, image } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { agents, home, layout, readTextFile, run, setShared, shared, terminals, watchFolder } from "herdr";
import { LEADS, leadIcon, leadInfo, parentOf } from "./agents.js";
import { findNode } from "./sidebar.js";

const TILE = 58, ROW = 66;
const order = role => { const i = LEADS.findIndex(l => l.key === role); return i < 0 ? 99 : i; };
const word = { blocked: "Needs you", working: "Working", done: "Done", idle: "Idle", offline: "Not running" };
const rank = { blocked: 4, working: 2, done: 1, idle: 1 };

function age(ms) {
  if (!(ms >= 0)) return "";
  const m = Math.floor(ms / 60000);
  if (m < 1) return "<1m";
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  return h < 24 ? `${h}h` : `${Math.floor(h / 24)}d`;
}

export class LeadDock {
  constructor(cx, persist) {
    this.registered = {};
    this.rows = [];
    this.snapshot = [];
    this.since = {};
    this.load(cx);
    if (!persist) return;
    const dirs = [`${home()}/orchestrator`, `${home()}/orchestrator/board/boards`];
    for (const dir of dirs) cx.spawn(async () => { try { for (;;) { await watchFolder(dir); this.load(cx); } } catch {} });
    cx.timer.every(60000, cx => cx.notify());
  }

  load(cx) {
    cx.spawn(async cx => {
      const root = `${home()}/orchestrator`;
      const json = async (p, d) => { try { return JSON.parse(await readTextFile(p)) ?? d; } catch { return d; } };
      this.registered = await json(`${root}/leads.json`, {});
      this.snapshot = (await json(`${root}/tabs-snapshot.json`, {})).tabs ?? [];
      const names = (await json(`${root}/board/index.json`, {})).boards ?? [];
      const rows = [];
      for (const n of names) for (const r of (await json(`${root}/board/boards/${n}.json`, {})).items ?? []) rows.push({ ...r, board: n });
      this.rows = rows;
      cx.notify();
    });
  }

  crew() {
    const all = terminals();
    const live = all.filter(k => k.state === "live");
    const liveSet = new Set(live.map(k => k.address));
    const status = new Map(agents().map(a => [a.address, a]));
    const byRole = new Map(live.filter(k => k.labels?.lead).map(k => [k.labels.lead, k]));
    const roles = new Set([...Object.keys(this.registered), ...byRole.keys()]);
    if (!byRole.has("onboarder")) roles.delete("onboarder"); // it only shows while it runs
    const kids = new Map();
    for (const k of live) {
      if (k.labels?.lead) continue;
      const p = parentOf(k, liveSet);
      if (p) { if (!kids.has(p)) kids.set(p, []); kids.get(p).push(k); }
    }
    const workersOf = (addr, seen = new Set([addr])) => (kids.get(addr) ?? []).filter(k => !seen.has(k.address))
      .flatMap(k => [k, ...workersOf(k.address, new Set([...seen, k.address]))]);
    const now = Date.now();
    return [...roles].sort((a, b) => order(a) - order(b) || a.localeCompare(b)).map(role => {
      const term = byRole.get(role);
      const agent = term && status.get(term.address);
      const own = term ? (agent?.status ?? "idle") : "offline";
      const workers = term ? workersOf(term.address).map(k => ({
        name: status.get(k.address)?.tab_name || k.name || k.address,
        status: status.get(k.address)?.status ?? (k.status === "error" ? "blocked" : k.status ?? "idle"),
      })) : [];
      const prev = this.since[role];
      if (!prev || prev.s !== own) this.since[role] = { s: own, at: now };
      return { role, info: leadInfo(role), term, agent, own, workers, since: this.since[role].at,
        needs: own === "blocked" || workers.some(w => w.status === "blocked") };
    });
  }

  tooltip(m) {
    const now = Date.now();
    const lines = [`${m.info.name} · ${word[m.own]} ${age(now - m.since)}`];
    if (m.workers.length) {
      const waiting = m.workers.filter(w => w.status === "blocked").length;
      lines.push(`Workers (${m.workers.length}${waiting ? `, ${waiting} need you` : ""}):`);
      for (const w of m.workers.slice(0, 8)) lines.push(`  ${w.status === "blocked" ? "!" : w.status === "working" ? "●" : "○"} ${w.name} · ${word[w.status] ?? w.status}`);
      if (m.workers.length > 8) lines.push(`  … ${m.workers.length - 8} more`);
    } else if (m.term) lines.push("No workers");
    const row = m.term && this.rows.find(r => r.address === m.term.address && r.stage !== "Done");
    if (row) lines.push(`${[row.ticket, row.stage].filter(Boolean).join(" · ")}${row.note ? ` · ${row.note}` : ""}`);
    else lines.push(m.info.tagline);
    lines.push(m.term ? "Click: open its tab" : "Click: start it again");
    return lines.join("\n");
  }

  restart(m) {
    const prev = this.snapshot.find(e => e.lead === m.role);
    const task = `You are the ${m.info.name} Lead of this Crew, started again in a new tab. First run: ` +
      `python3 ~/orchestrator/scripts/lead.py register ${m.role} ` + (prev ? "then carry on." : "then read ~/orchestrator/CREW.md and wait for the user.");
    const argv = prev ? ["claude", "--resume", prev.session, ...(prev.argv ?? [])] : ["claude"];
    run("tab.new", { name: m.info.name, folder: prev?.folder ?? home(), argv, task, focus: true });
  }

  tile(t, m, narrow) {
    const ring = m.needs ? t.blocked : m.own === "working" ? t.working : null;
    const dim = m.own === "offline" ? 0.35 : m.own === "idle" || m.own === "done" ? 0.6 : 1;
    const focus = shared("crew.leadFocus") === m.role;
    const pic = div().relative().size(30).flex_none()
      .when(m.own === "working", el => el.loop("top", { from: 0, to: -2, period: 1400 }))
      .child(image(leadIcon(m.role)).size(30).opacity(dim));
    const icon = h_flex().relative().size(38).flex_none().items_center().justify_center().rounded(10)
      .bg(focus ? t.selected : t.hover).when(Boolean(ring), el => el.border(1.5).border_color(ring))
      .child(pic)
      .when(m.needs, el => el.child(div().absolute().top(-4).right(-4).size(14).rounded_full().bg(t.blocked)
        .flex().items_center().justify_center().text_size(9.5).font_semibold().text_color(t.background ?? "#fff").child("!")))
      .when(!m.needs && m.workers.length > 0, el => el.child(div().absolute().bottom(-3).right(-4).h(13).min_w(13).px(3).rounded_full()
        .bg(t.chrome ?? t.surface).border(1).border_color(t.border ?? t.hover).flex().items_center().justify_center()
        .text_size(8.5).text_color(t.muted).child(String(m.workers.length))))
      .when(m.own === "offline", el => el.child(div().absolute().bottom(-3).right(-3).text_size(10).text_color(t.dim).child("×")));
    return v_flex().id(`dock-${m.role}`).w(narrow ? 40 : TILE).flex_none().items_center().gap(3).py(3).rounded(8)
      .cursor_pointer().hover(s => s.bg(t.hover))
      .tooltip(this.tooltip(m))
      .on_hover((over, cx) => { setShared("crew.leadHover", over ? m.role : null); cx.notify(); })
      .on_click(() => {
        setShared("crew.leadFocus", shared("crew.leadFocus") === m.role ? null : m.role);
        if (m.agent?.pane) run("pane.focus", { pane: m.agent.pane });
        else if (!m.term) this.restart(m);
      })
      .child(icon)
      .when(!narrow, el => el.child(div().w_full().text_center().truncate().text_size(10.5)
        .text_color(m.needs ? t.blocked : m.own === "offline" ? t.dim : t.muted).child(m.info.name)));
  }

  // The dock block sizes itself to its rows (one resize per change, never in a loop).
  fit(count, narrow, width) {
    const perRow = narrow ? 1 : Math.max(1, Math.floor((width - 12) / TILE));
    const want = count === 0 ? 30 : Math.ceil(count / perRow) * (narrow ? 50 : ROW) + 10;
    const node = findNode(layout(), "sidebar-dock");
    if (node && node.size?.px !== want && this.asked !== want) { this.asked = want; run("layout.resize", { id: "sidebar-dock", px: want }); }
  }

  render(t, narrow, width) {
    const crew = this.crew();
    this.fit(crew.length, narrow, width);
    if (!crew.length) return h_flex().size_full().px(12).items_center().text_size(11).text_color(t.dim)
      .tooltip("Leads are standing agents (Orchestrator, Reviewer, …). Make one: python3 ~/orchestrator/scripts/lead.py register <role>")
      .child(narrow ? "" : "No Leads yet");
    if (narrow) return v_flex().size_full().py(5).gap(6).items_center().children(crew.map(m => this.tile(t, m, true)));
    return h_flex().size_full().px(6).py(5).flex_wrap().justify_center().border_t(1).border_color(t.border)
      .children(crew.map(m => this.tile(t, m, false)));
  }
}
