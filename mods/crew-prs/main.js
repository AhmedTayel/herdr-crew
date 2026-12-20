// PR board: the pull requests the workers opened, with approvals, pipelines and a merge verdict.
// Read-only. The "PR watcher" tab (~/orchestrator/prs/prs.py watch) writes
// ~/orchestrator/prs/state.json; this view watches that folder and redraws when it changes.
// It runs two programs only on a click: curl (the refresh button pokes the watcher on 127.0.0.1)
// and the system's URL opener (a row opens its PR in the browser).

import { View, div, svg } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { agents, home, layout, readTextFile, watchFolder, exec, run, shared, setShared, theme, checking, window } from "herdr";

// Folding: the column shrinks to a rail and back (its width is remembered in localStorage).
const PANEL = "prs", RAIL = 40, OPEN_DEFAULT = 320;
function findNode(node, id) {
  if (node?.id === id) return node;
  for (const child of node?.children ?? []) { const f = findNode(child, id); if (f) return f; }
  return null;
}
const panelWidth = () => findNode(layout(), PANEL)?.size?.px ?? OPEN_DEFAULT;
function togglePanel() {
  const w = panelWidth();
  if (w > 80) { localStorage.setItem(`${PANEL}.width`, String(w)); run("layout.resize", { id: PANEL, px: RAIL }); }
  else run("layout.resize", { id: PANEL, px: Number(localStorage.getItem(`${PANEL}.width`)) || OPEN_DEFAULT });
}

const FILTER = "board.prFilter"; // set by right-clicking rows on the Board sidebar

const ORDER = ["Ready to merge", "Needs approval", "Changes requested", "Checks failing", "Conflicts",
  "Checks running", "Behind base", "Blocked", "Checking", "Draft", "Merged", "Closed"];
const FOLDED = new Set(["Merged", "Closed"]);
const WATCHER_STALE_MS = 5 * 60000;

// Opens a URL with the platform's own opener.
function openUrl(url) {
  const p = window()?.platform;
  const [cmd, args] = p === "windows" ? ["rundll32", ["url.dll,FileProtocolHandler", url]]
    : p === "linux" ? ["xdg-open", [url]] : ["open", [url]];
  exec(cmd, args).catch(() => {});
}

function age(ms) {
  if (!(ms >= 0)) return "";
  const m = Math.floor(ms / 60000);
  if (m < 1) return "<1m";
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  return h < 24 ? `${h}h` : `${Math.floor(h / 24)}d`;
}

function tone(t, verdict) {
  if (verdict === "Ready to merge" || verdict === "Merged") return t.done;
  if (["Checks failing", "Conflicts", "Changes requested", "Blocked"].includes(verdict)) return t.blocked;
  if (verdict === "Checks running" || verdict === "Checking") return t.working;
  return t.muted;
}

function mark(t, p) {
  const slot = h_flex().w(14).flex_none().items_center().justify_center();
  const c = tone(t, p.verdict);
  if (p.verdict === "Checks running" || p.verdict === "Checking")
    return slot.child(svg("mods/workspace-chrome/spinner.svg").size(11).text_color(c).spin(900));
  if (p.verdict === "Ready to merge" || p.verdict === "Merged") return slot.child(div().text_size(11).font_semibold().text_color(c).child("✓"));
  if (c === t.blocked) return slot.child(div().text_size(11).font_semibold().text_color(c).child("✗"));
  return slot.child(div().size(7).rounded_full().border(1.5).border_color(t.idle ?? t.dim));
}

function chip(t, text, color) {
  return div().flex_none().px(5).rounded(4).text_size(10.5).text_color(color).bg(t.hover).child(text);
}

export default class PrBoard extends View {
  init(_props, cx) {
    this.dir = `${home()}/orchestrator/prs`;
    this.state = null;
    this.error = null;
    this.boardDir = `${home()}/orchestrator/board`;
    this.port = 8787;
    this.active = "main";
    this.title = "Main";
    this.folded = new Set(FOLDED);
    this.view = localStorage.getItem("prs.view") === "status" ? "status" : "ticket";
    this.reload(cx);
    if (checking()) return;
    for (const dir of [this.dir, this.boardDir]) {
      cx.spawn(async (cx) => {
        for (;;) {
          await watchFolder(dir);
          this.reload(cx);
        }
      });
    }
    cx.timer.every(30000, (cx) => cx.notify());
  }

  reload(cx) {
    cx.spawn(async (cx) => {
      try {
        try {
          const cfg = JSON.parse((await readTextFile(`${home()}/orchestrator/config.json`)) ?? "{}");
          this.port = cfg.pr_port ?? 8787;
          this.ticketUrl = cfg.ticket_url ?? null;
        } catch {}
        this.active = ((await readTextFile(`${this.boardDir}/active`).catch(() => "")) || "main").trim() || "main";
        const b = await readTextFile(`${this.boardDir}/boards/${this.active}.json`).catch(() => null);
        this.title = (b && JSON.parse(b).title) || this.active;
        const text = await readTextFile(`${this.dir}/state.json`);
        this.state = text ? JSON.parse(text) : { prs: [] };
        this.error = null;
      } catch (e) {
        this.error = `state.json unreadable: ${e}`;
      }
      cx.notify();
    });
  }

  refresh() {
    exec("curl", ["-s", "-m", "3", "-X", "POST", `http://127.0.0.1:${this.port}/`]).catch(() => {});
  }

  row(t, p, live, now) {
    const agent = p.address ? live.get(p.address) : null;
    const checks = p.checks === "passing" ? chip(t, "checks green", t.done)
      : p.checks === "failing" ? chip(t, "checks red", t.blocked)
      : p.checks === "running" ? chip(t, "checks running", t.working)
      : chip(t, "no checks", t.dim);
    const approvals = chip(t, `✓ ${p.approvals}/${p.required}`, p.approvals >= p.required ? t.done : t.dim);
    const head = h_flex().gap(6).items_center().min_w(0)
      .child(mark(t, p))
      .child(div().min_w(0).truncate().font_medium().text_color(t.foreground).child(`${p.repo_name}#${p.number}`))
      .when(Boolean(p.ticket), el => el.child(div().flex_none().text_color(t.dim).child(String(p.ticket).split(",")[0])))
      .child(div().flex_1())
      .child(div().flex_none().text_size(11).text_color(t.dim).child(age(now - Date.parse(p.verdict_since || p.updated_at))));
    const chips = h_flex().pl(20).gap(4).items_center().min_w(0).overflow_hidden()
      .child(approvals).child(checks)
      .child(div().min_w(0).truncate().text_size(10.5).text_color(t.dim).child(`→ ${p.base}`));
    const who = p.agent ? `${p.agent}${agent ? "" : " (closed)"}` : null;
    return v_flex().id(`pr-${p.url}`).px(8).py(5).gap(2).rounded(7).flex_none()
      .cursor_pointer().hover(s => s.bg(t.hover))
      .on_click(() => openUrl(p.url))
      .tooltip([p.title, p.detail, who && `by ${who}`, `${p.head} → ${p.base}`, "click: open on GitHub"].filter(Boolean).join("\n"))
      .child(head)
      .child(div().pl(20).min_w(0).truncate().text_size(11.5).text_color(t.muted).child(p.title))
      .child(div().pl(20).min_w(0).truncate().text_size(11).text_color(tone(t, p.verdict)).child(p.detail))
      .child(chips)
      .when(Boolean(who), el => el.child(h_flex().pl(20).gap(4).items_center()
        .child(div().text_size(10.5).text_color(t.dim).child(who))
        .when(Boolean(agent?.pane), el => el.child(div().id(`pr-agent-${p.url}`).text_size(10.5).text_color(t.accent ?? t.muted)
          .cursor_pointer().on_click((_e, cx) => { cx.stop_propagation?.(); run("pane.focus", { pane: agent.pane }); }).child("open tab")))));
  }

  rail(t, open, ready, bad) {
    return v_flex().id("prs-rail").size_full().pt(10).gap(10).items_center().bg(t.chrome ?? t.surface).cursor_pointer()
      .hover(s => s.bg(t.hover)).tooltip(`PRs: ${open} open${ready ? `, ${ready} ready to merge` : ""}${bad ? `, ${bad} need a fix` : ""}\nClick: open the PR panel`)
      .on_click(() => togglePanel())
      .child(svg("mods/workspace-chrome/chevron-left.svg").size(13).text_color(t.dim))
      .child(svg("mods/workspace-chrome/git-compare.svg").size(14).text_color(t.muted))
      .child(div().text_size(11).text_color(t.muted).child(String(open)))
      .when(ready > 0, el => el.child(div().text_size(10.5).text_color(t.done).child(`✓${ready}`)))
      .when(bad > 0, el => el.child(div().text_size(10.5).text_color(t.blocked).child(`✗${bad}`)));
  }

  // A ticket group's name opens the ticket (ticket_url in config.json); a click elsewhere folds the group.
  groupLabel(t, label, color) {
    const id = this.view === "ticket" ? (String(label).match(/\b[A-Z][A-Z0-9]+-\d+\b/) ?? [])[0] : null;
    const conf = this.ticketUrl;
    const tpl = id && (typeof conf === "string" ? conf : conf && typeof conf === "object" ? (conf[id.split("-")[0]] ?? conf["*"]) : null);
    const href = typeof tpl === "string" && tpl.includes("{id}") ? tpl.replaceAll("{id}", id) : null;
    const el = div().id(`prs-ticket-${label}`).flex_none().text_size(11.5).font_medium().text_color(color).child(label);
    return href ? el.px(4).rounded(4).border(1).border_color(t.border ?? t.hover).cursor_pointer()
      .hover(s => s.bg(t.selected ?? t.hover)).tooltip(`Open ${id}\n${href}`)
      .on_click((_e, cx) => { cx.stop_propagation(); openUrl(href); }) : el;
  }

  // Groups: by ticket (the board row it belongs to), or by verdict.
  groupsOf(prs, t) {
    if (this.view === "status") {
      const by = new Map();
      for (const p of prs) { if (!by.has(p.verdict)) by.set(p.verdict, []); by.get(p.verdict).push(p); }
      return [...ORDER, ...[...by.keys()].filter(k => !ORDER.includes(k))].filter(k => by.has(k))
        .map(k => ({ key: k, label: k, color: k === "Merged" || k === "Closed" ? t.dim : tone(t, k), rows: by.get(k), sub: null }));
    }
    const by = new Map();
    for (const p of prs) {
      const key = p.ticket ? String(p.ticket).split(",")[0] : p.board_id || "No ticket";
      if (!by.has(key)) by.set(key, []);
      by.get(key).push(p);
    }
    const worst = rows => rows.reduce((w, p) => (ORDER.indexOf(p.verdict) < ORDER.indexOf(w) ? p.verdict : w), "Closed");
    return [...by.entries()].map(([key, rows]) => ({ key: `t-${key}`, label: key, rows, sub: rows.find(p => p.agent)?.agent ?? null,
      color: rows.every(p => p.state !== "OPEN") ? t.dim : tone(t, worst(rows.filter(p => p.state === "OPEN")) ) }))
      .sort((a, b) => (a.color === t.dim) - (b.color === t.dim) || a.label.localeCompare(b.label));
  }

  render(cx) {
    const t = theme();
    if (panelWidth() <= 80) {
      const open = (this.state?.prs ?? []).filter(p => p.state === "OPEN" && p.board === this.active);
      return this.rail(t, open.length, open.filter(p => p.verdict === "Ready to merge").length,
        open.filter(p => tone(t, p.verdict) === t.blocked).length);
    }
    const now = Date.now();
    const live = new Map(agents().map(a => [a.address, a]));
    const f = shared(FILTER);
    const picked = f && f.board === this.active && Array.isArray(f.ids) ? f.ids : [];
    const boardPrs = (this.state?.prs ?? []).filter(p => p.board === this.active);
    const prs = picked.length ? boardPrs.filter(p => picked.includes(p.board_id)) : boardPrs;
    const pickedNames = picked.map(id => boardPrs.find(p => p.board_id === id)?.agent || id);
    const hidden = (this.state?.prs ?? []).filter(p => p.board !== this.active && p.state === "OPEN").length;
    const open = prs.filter(p => p.state === "OPEN");
    const updated = this.state?.updated ? now - Date.parse(this.state.updated) : NaN;
    const stale = !(updated < WATCHER_STALE_MS);
    const ready = open.filter(p => p.verdict === "Ready to merge").length;

    const header = v_flex().px(12).pt(12).pb(6).gap(2).flex_none()
      .child(h_flex().items_center().gap(6)
        .child(div().font_semibold().text_color(t.foreground).child("PRs"))
        .child(div().min_w(0).truncate().text_size(11).text_color(t.dim).child(`· ${this.title}`))
        .child(div().text_color(t.dim).child(String(open.length)))
        .when(ready > 0, el => el.child(div().text_size(11).text_color(t.done).child(`${ready} ready`)))
        .child(div().flex_1())
        .child(div().text_size(11).text_color(stale ? t.blocked : t.dim).child(this.state?.updated ? `checked ${age(updated)} ago` : ""))
        .child(div().id("pr-refresh").px(4).rounded(4).text_color(t.dim).cursor_pointer().hover(s => s.bg(t.hover))
          .tooltip("Check GitHub now").on_click(() => this.refresh()).child("↻"))
        .child(div().id("prs-fold").px(3).rounded(4).cursor_pointer().hover(s => s.bg(t.hover)).tooltip("Fold the PR panel")
          .on_click(() => togglePanel()).child(svg("mods/workspace-chrome/chevron-right.svg").size(12).text_color(t.dim))))
      .child(h_flex().gap(2).mt(2).p(2).rounded(6).bg(t.hover).flex_none().w(150)
        .children([["ticket", "By ticket"], ["status", "By status"]].map(([v, label]) =>
          div().id(`prs-view-${v}`).flex_1().h(18).flex().items_center().justify_center().rounded(4).text_size(10.5).cursor_pointer()
            .when(this.view === v, el => el.bg(t.chrome ?? t.surface).text_color(t.foreground))
            .when(this.view !== v, el => el.text_color(t.dim))
            .on_click((_e, cx) => { this.view = v; localStorage.setItem("prs.view", v); cx.notify(); })
            .child(label))))
      .child(div().text_size(11).text_color(t.dim).child((this.state?.push ? "Live: GitHub pushes changes" : "Checks GitHub every minute")
        + (hidden ? ` · ${hidden} on other boards` : "")))
      .when(picked.length > 0, el => el.child(h_flex().gap(6).items_center().min_w(0)
        .child(div().min_w(0).truncate().text_size(11).text_color(t.accent ?? t.working).child(`Only: ${pickedNames.join(", ")}`))
        .child(div().id("pr-clear-filter").flex_none().text_size(11).text_color(t.dim).cursor_pointer().hover(s => s.text_color(t.foreground))
          .tooltip("Show every PR of this board").on_click(() => setShared(FILTER, { board: this.active, ids: [] })).child("clear"))))
      .when(stale, el => el.child(div().text_size(11).text_color(t.blocked).child("The PR watcher tab isn't running: open it with  python3 ~/orchestrator/prs/prs.py watch")))
      .when(Boolean(this.state?.error), el => el.child(div().text_size(11).text_color(t.blocked).max_h(45).overflow_hidden().child(`GitHub: ${this.state.error}`)))
      .when(Boolean(this.error), el => el.child(div().text_size(11).text_color(t.blocked).child(this.error)));

    const groups = this.groupsOf(prs, t);
    const body = prs.length === 0
      ? [div().px(12).py(8).text_size(12).text_color(t.dim).child(picked.length ? "The selected conversations have no PRs yet." : `No PRs for the ${this.title} board. PRs show up when they are added to a row (board.py set --pr, or report.py "pr: <url> | <ticket>"), or when your open PR names a ticket on the board.`)]
      : groups.flatMap(({ key, label, color, rows, sub }) => {
          const isOpen = !this.folded.has(key);
          const head = h_flex().id(`prs-${key}`).mt(6).h(24).px(8).gap(6).rounded(7).flex_none().items_center()
            .cursor_pointer().hover(s => s.bg(t.hover))
            .on_click((_e, cx) => { isOpen ? this.folded.add(key) : this.folded.delete(key); cx.notify(); })
            .child(svg(`mods/workspace-chrome/chevron-${isOpen ? "down" : "right"}.svg`).size(11).text_color(t.dim))
            .child(this.groupLabel(t, label, color))
            .when(Boolean(sub), el => el.child(div().min_w(0).truncate().text_size(11).text_color(t.dim).child(sub)))
            .child(div().text_size(11.5).text_color(t.dim).child(String(rows.length)));
          return [head, ...(isOpen ? rows.map(p => this.row(t, p, live, now)) : [])];
        });

    return v_flex().id("pr-board").size_full().bg(t.chrome ?? t.surface).text_size(12.5)
      .child(header)
      .child(v_flex().id("prs-scroll").flex_1().min_h(0).px(4).pb(8).overflow_y_scrollbar().children(body));
  }
}
