// Status boards: the Orchestrator's view of every agent's state, grouped by stage.
// Read-only. The Orchestrator writes ~/orchestrator/board/boards/<name>.json with board.py.
// The menu at the top picks which board is shown; the choice goes to ~/orchestrator/board/active,
// which the PR sidebar reads too. This view watches both folders and redraws on change. It never runs a
// program and never asks a model: it only reads files the crew scripts write.

import { View, div, svg, image } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { agents, exec, hc, home, layout, readTextFile, writeTextFile, watchFolder, run, shared, setShared, theme, checking, window } from "herdr";

// Folding: the column shrinks to a rail and back (its width is remembered in localStorage).
const PANEL = "board", RAIL = 40, OPEN_DEFAULT = 320;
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
function openUrl(url) {
  const p = window()?.platform;
  const [cmd, args] = p === "windows" ? ["rundll32", ["url.dll,FileProtocolHandler", url]]
    : p === "linux" ? ["xdg-open", [url]] : ["open", [url]];
  exec(cmd, args).catch(() => {});
}
function prTone(t, verdict) {
  if (verdict === "Ready to merge" || verdict === "Merged") return t.done;
  if (["Checks failing", "Conflicts", "Changes requested", "Blocked"].includes(verdict)) return t.blocked;
  if (verdict === "Checks running" || verdict === "Checking") return t.working;
  return t.muted;
}
// The question a needs-you row is waiting on: the text after "NEEDS YOU:", else the note.
const question = note => { const m = /NEEDS YOU:\s*(.*)$/is.exec(note ?? ""); return (m ? m[1] : note ?? "").trim(); };

// Right-clicked rows filter the PR sidebar: shared "board.prFilter" = { board, ids }.
const FILTER = "board.prFilter";

// Ticket links: "ticket_url" in ~/orchestrator/config.json. Either one template for every ticket,
// "https://linear.app/acme/issue/{id}", or one per key prefix with "*" as the fallback:
// {"ENG": "https://linear.app/acme/issue/{id}", "OPS": "https://acme.atlassian.net/browse/{id}"}.
const TICKET_RE = /\b[A-Z][A-Z0-9]+-\d+\b/g;
const ticketKeys = text => [...new Set(String(text ?? "").match(TICKET_RE) ?? [])];
function ticketHref(conf, id) {
  const tpl = typeof conf === "string" ? conf : conf && typeof conf === "object" ? (conf[id.split("-")[0]] ?? conf["*"]) : null;
  return typeof tpl === "string" && tpl.includes("{id}") ? tpl.replaceAll("{id}", id) : null;
}
async function loadTicketUrl() {
  try { return JSON.parse((await readTextFile(`${home()}/orchestrator/config.json`)) ?? "{}").ticket_url ?? null; } catch { return null; }
}


// Stages in order, as board.py writes them into each board (from ~/orchestrator/config.json); the last
// one is "done". Unknown stage names show after these, before done.
const DEFAULT_STAGES = ["Working", "In review", "Waiting for approval", "On staging", "Testing",
  "Ready for release", "Blocked", "Standing by", "Done"];
const stagesOf = board => (Array.isArray(board?.stages) && board.stages.length ? board.stages : DEFAULT_STAGES);
const doneOf = board => { const s = stagesOf(board); return s[s.length - 1]; };

function age(ms) {
  if (!(ms >= 0)) return "";
  const m = Math.floor(ms / 60000);
  if (m < 1) return "<1m";
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  return h < 24 ? `${h}h` : `${Math.floor(h / 24)}d`;
}

function appIcon(program, size, t) {
  if (!program?.icon) return null;
  return program.tint ? svg(program.icon).size(size).flex_none().text_color(t.foreground)
    : image(program.icon).size(size).flex_none();
}

// The agent's live state from herdr: spinner while working, ring when idle, "!" when blocked.
function liveMark(t, agent) {
  const slot = h_flex().w(14).flex_none().items_center().justify_center();
  if (!agent) return slot.child(div().text_size(10).text_color(t.dim).child("×"));
  if (agent.status === "working") return slot.child(svg("mods/workspace-chrome/spinner.svg").size(11).text_color(t.working).spin(900));
  if (agent.status === "blocked") return slot.child(div().text_size(11).font_semibold().text_color(t.blocked).child("!"));
  const dot = div().size(7).rounded_full();
  return slot.child(agent.status === "done" ? dot.bg(t.done) : dot.border(1.5).border_color(t.idle ?? t.dim));
}

export default class StatusBoard extends View {
  init(_props, cx) {
    this.dir = `${home()}/orchestrator/board`;
    this.board = null;
    this.boards = [];
    this.active = "main";
    this.menu = false;
    this.error = null;
    this.folded = new Set();
    this.inbox = 0;
    this.prs = [];
    this.synced = 0;
    this.reload(cx);
    this.loadInbox(cx);
    this.loadPrs(cx);
    if (checking()) return;
    // The Orchestrator's inbox: messages the router queued until the Orchestrator pulls them with /inbox.
    cx.spawn(async (cx) => {
      try { for (;;) { await watchFolder(`${home()}/orchestrator/inbox`); this.loadInbox(cx); } } catch {}
    });
    cx.spawn(async (cx) => {
      try { for (;;) { await watchFolder(`${home()}/orchestrator/prs`); this.loadPrs(cx); } } catch {}
    });
    for (const dir of [this.dir, `${this.dir}/boards`]) {
      cx.spawn(async (cx) => {
        for (;;) {
          await watchFolder(dir);
          this.reload(cx);
        }
      });
    }
    // Ages only; the data itself comes from the watch.
    cx.timer.every(60000, (cx) => cx.notify());
  }

  loadInbox(cx) {
    cx.spawn(async (cx) => {
      const q = await readTextFile(`${home()}/orchestrator/inbox/queue.jsonl`).catch(() => "");
      const lines = String(q ?? "").split("\n").filter(l => l.trim()); // a missing file reads as null, not ""
      let urgent = false;
      for (const l of lines) { try { if (JSON.parse(l).urgent) urgent = true; } catch {} }
      if (lines.length !== this.inbox || urgent !== this.inboxUrgent) {
        this.inbox = lines.length; this.inboxUrgent = urgent; cx.notify();
      }
    });
  }

  loadPrs(cx) {
    cx.spawn(async (cx) => {
      try { this.prs = JSON.parse(await readTextFile(`${home()}/orchestrator/prs/state.json`)).prs ?? []; } catch { this.prs = []; }
      cx.notify();
    });
  }

  // Types /inbox into the Orchestrator's tab (board/owner, first word): it pulls the digest and acts on it.
  sync(cx) {
    cx.spawn(async (cx) => {
      const owner = String(await readTextFile(`${this.dir}/owner`).catch(() => "") ?? "").split(/\s+/)[0];
      if (!owner) { this.syncNote = "No Orchestrator registered (lead.py register orchestrator)"; cx.notify(); return; }
      const r = await hc(["send", owner, "/inbox"]).catch(e => ({ code: 1, stderr: String(e) }));
      this.synced = r.code === 0 ? Date.now() : 0;
      this.syncNote = r.code === 0 ? null : `Couldn't reach the Orchestrator (${owner})`;
      cx.notify();
      cx.timer.after(5000, cx => cx.notify());
    });
  }

  // The row's ticket: each key (ENG-12) is a pill that opens it in the browser; other text stays plain.
  ticketPills(t, it) {
    const text = String(it.ticket ?? "");
    const keys = ticketKeys(text);
    if (!keys.length) return div().min_w(0).flex_shrink(1).truncate().text_color(t.dim).child(text);
    const shown = keys.slice(0, 2);
    return h_flex().gap(3).min_w(0).flex_shrink(1).overflow_hidden().items_center()
      .children(shown.map(id => {
        const href = ticketHref(this.ticketUrl, id);
        return h_flex().id(`ticket-${it.id}-${id}`).h(16).px(5).flex_none().items_center().rounded(4)
          .border(1).border_color(t.border ?? t.hover).text_size(10.5).text_color(t.muted)
          .when(Boolean(href), el => el.cursor_pointer().hover(s => s.bg(t.hover).text_color(t.foreground))
            .on_click((_e, cx) => { cx.stop_propagation(); openUrl(href); }))
          .tooltip(href ? `Open ${id}\n${href}` : `${id}\nSet "ticket_url" in ~/orchestrator/config.json to open tickets from here`)
          .child(id);
      }))
      .when(keys.length > shown.length, el => el.child(div().flex_none().text_size(10.5).text_color(t.dim).child(`+${keys.length - shown.length}`)));
  }

  prChips(t, it) {
    const mine = this.prs.filter(p => p.board === this.board?.name && p.board_id === it.id);
    if (!mine.length) return null;
    return h_flex().pl(20).gap(4).flex_wrap().children(mine.map(p => {
      const c = prTone(t, p.verdict);
      const glyph = p.verdict === "Merged" || p.verdict === "Ready to merge" ? "✓" : c === t.blocked ? "✗" : c === t.working ? "●" : "○";
      return h_flex().id(`row-pr-${it.id}-${p.url}`).h(18).px(5).gap(3).rounded(4).items_center().flex_none()
        .bg(t.hover).border(1).border_color(c === t.muted ? (t.border ?? t.hover) : c).cursor_pointer()
        .tooltip(`${p.title}\n${p.verdict}: ${p.detail}\n${p.head} → ${p.base} · ✓ ${p.approvals}/${p.required}\nclick: open on GitHub`)
        .on_click((_e, cx) => { cx.stop_propagation(); openUrl(p.url); })
        .child(div().text_size(9.5).text_color(c).child(glyph))
        .child(div().text_size(10.5).text_color(t.foreground).child(`${p.repo_name}#${p.number}`));
    }));
  }

  rail(t) {
    const items = this.board?.items ?? [];
    const done = doneOf(this.board);
    const open = items.filter(it => it.stage !== done).length;
    const needs = this.boards.reduce((n, b) => n + b.items.filter(it => it.needs_you).length, 0);
    return v_flex().id("board-rail").size_full().pt(10).gap(10).items_center().bg(t.chrome ?? t.surface).cursor_pointer()
      .hover(s => s.bg(t.hover)).tooltip(`${this.board?.title || "Board"}: ${open} open${needs ? `, ${needs} need you` : ""}${this.inbox ? `, inbox ${this.inbox}` : ""}\nClick: open the board`)
      .on_click(() => togglePanel())
      .child(svg("mods/workspace-chrome/chevron-left.svg").size(13).text_color(t.dim))
      .child(svg("mods/workspace-chrome/layers.svg").size(14).text_color(t.muted))
      .child(div().text_size(11).text_color(t.muted).child(String(open)))
      .when(needs > 0, el => el.child(div().size(18).rounded_full().bg(t.blocked).flex().items_center().justify_center()
        .text_size(10).font_semibold().text_color(t.background ?? "#fff").child(String(needs))))
      .when(this.inbox > 0, el => el.child(div().px(4).rounded(4).border(1).border_color(this.inboxUrgent ? t.blocked : (t.border ?? t.hover))
        .text_size(10).text_color(this.inboxUrgent ? t.blocked : t.muted).child(`✉${this.inbox}`)));
  }

  reload(cx) {
    cx.spawn(async (cx) => {
      try {
        this.active = ((await readTextFile(`${this.dir}/active`).catch(() => "")) || "main").trim() || "main";
        let names = [];
        try { names = JSON.parse(await readTextFile(`${this.dir}/index.json`)).boards ?? []; } catch {}
        if (!names.includes(this.active)) names.push(this.active);
        const boards = [];
        for (const name of names) {
          try {
            const b = JSON.parse(await readTextFile(`${this.dir}/boards/${name}.json`));
            boards.push({ name, ...b });
          } catch (e) {
            if (name !== "main" || names.length > 1) boards.push({ name, title: name, items: [], error: String(e) });
          }
        }
        boards.sort((a, b) => (a.name === "main" ? -1 : b.name === "main" ? 1 : a.name.localeCompare(b.name)));
        this.boards = boards;
        this.board = boards.find(b => b.name === this.active) ?? boards[0] ?? { items: [] };
        this.ticketUrl = await loadTicketUrl();
        this.error = this.board?.error ? `${this.board.name}.json unreadable: ${this.board.error}` : null;
      } catch (e) {
        this.error = `boards unreadable: ${e}`;
      }
      cx.notify();
    });
  }

  selected() {
    const f = shared(FILTER);
    return f && f.board === this.board?.name && Array.isArray(f.ids) ? f.ids : [];
  }

  toggle(id) {
    const ids = this.selected();
    const next = ids.includes(id) ? ids.filter(x => x !== id) : [...ids, id];
    setShared(FILTER, { board: this.board?.name, ids: next });
  }

  pick(name, cx) {
    this.menu = false;
    this.active = name;
    this.board = this.boards.find(b => b.name === name) ?? this.board;
    cx.notify();
    const file = `${this.dir}/active`;
    readTextFile(file).catch(() => null).then(old => writeTextFile(file, name, old ?? null)).catch(() => {});
  }

  menuView(t, cx) {
    return v_flex().mx(8).mb(4).p(4).gap(1).rounded(8).flex_none().border(1).border_color(t.border ?? t.hover)
      .children(this.boards.map(b => {
        const open = b.items.filter(it => it.stage !== doneOf(b)).length;
        const needs = b.items.filter(it => it.needs_you).length;
        const on = b.name === this.board?.name;
        return h_flex().id(`board-pick-${b.name}`).px(8).h(26).gap(6).rounded(6).items_center().cursor_pointer()
          .hover(s => s.bg(t.hover)).when(on, el => el.bg(t.hover))
          .on_click((_e, cx) => this.pick(b.name, cx))
          .child(div().w(12).text_size(11).text_color(t.foreground).child(on ? "✓" : ""))
          .child(div().flex_1().min_w(0).truncate().text_color(t.foreground).child(b.title || b.name))
          .when(needs > 0, el => el.child(div().text_size(11).text_color(t.blocked).child(`${needs} need you`)))
          .child(div().text_size(11).text_color(t.dim).child(String(open)));
      }));
  }

  groups(items) {
    const stages = stagesOf(this.board), done = doneOf(this.board), order = stages.slice(0, -1);
    const byStage = new Map();
    const add = (key, it) => { if (!byStage.has(key)) byStage.set(key, []); byStage.get(key).push(it); };
    for (const it of items) add(it.needs_you ? "Needs you" : (it.stage || stages[0]), it);
    const extra = [...byStage.keys()].filter(k => k !== "Needs you" && k !== done && !order.includes(k));
    return ["Needs you", ...order, ...extra, done].filter(k => byStage.has(k)).map(k => [k, byStage.get(k)]);
  }

  row(t, it, live, now, needsYou, picked) {
    const agent = it.address ? live.get(it.address) : null;
    const on = picked.includes(it.id);
    const since = it.since ? now - Date.parse(it.since) : NaN;
    const canFocus = Boolean(agent?.pane);
    const head = h_flex().gap(6).items_center().min_w(0)
      .child(liveMark(t, it.address ? agent : undefined))
      .when(Boolean(agent && appIcon(agent.program, 13, t)), el => el.child(appIcon(agent.program, 13, t)))
      .child(div().min_w(0).truncate().font_medium().text_color(t.foreground).child(it.agent || it.id))
      .when(Boolean(it.ticket) && it.ticket !== it.agent, el => el.child(this.ticketPills(t, it)))
      .child(div().flex_1())
      .when(Boolean(it.gone), el => el.child(div().flex_none().h(16).px(6).flex().items_center().rounded_full().border(1).border_color(t.blocked).text_size(10).text_color(t.blocked).child("agent gone")))
      .when((it.address ?? "").includes("/"), el => el.child(div().flex_none().h(16).px(6).flex().items_center().rounded_full().bg(t.hover).border(1).border_color(t.border ?? t.hover).text_size(10).text_color(t.muted).child(it.address.split("/")[0])))
      .child(div().flex_none().text_size(11).text_color(t.dim).child(age(since)));
    return v_flex().id(`board-${it.id}`).px(8).py(5).gap(2).rounded(7).flex_none().relative()
      .when(canFocus, el => el.cursor_pointer().hover(s => s.bg(t.hover)).on_click(() => run("pane.focus", { pane: agent.pane })))
      .on_mouse_down("right", (_e, cx) => { cx.stop_propagation(); this.toggle(it.id); })
      .when(on, el => el.bg(t.selected ?? t.hover).child(div().absolute().left(0).top(6).bottom(6).w(3).rounded_full().bg(t.accent ?? t.working)))
      .tooltip([it.agent, it.ticket, it.stage, it.address, it.note].filter(Boolean).join(" · ")
        + (it.auto ? `\nFrom PRs: ${it.auto}` : "")
        + (it.auto_needs ? "\nNeeds you: its tab is waiting for you (set automatically)" : "")
        + (it.gone ? "\nIts tab is no longer running" : "")
        + (on ? "\nRight-click: stop showing its PRs" : "\nRight-click: show only its PRs (add more with right-click)"))
      .child(on ? head.child(div().flex_none().px(5).rounded(4).text_size(10).text_color(t.accent ?? t.working).bg(t.hover).child("PRs")) : head)
      // One line of text at most: the question when it needs you, else the note. Full text in the tooltip.
      .when(Boolean(needsYou ? question(it.note) : it.note), el => el.child(div().pl(20).min_w(0).truncate().text_size(11.5)
        .text_color(needsYou ? t.blocked : t.muted).child(needsYou ? question(it.note) : it.note)))
      .when(Boolean(this.prChips(t, it)), el => el.child(this.prChips(t, it)));
  }

  render(cx) {
    const t = theme();
    if (panelWidth() <= 80) return this.rail(t);
    const now = Date.now();
    const live = new Map(agents().map(a => [a.address, a]));
    const items = this.board?.items ?? [];
    const picked = this.selected().filter(id => items.some(it => it.id === id));
    const updated = this.board?.updated ? now - Date.parse(this.board.updated) : NaN;
    // No "stale" warning: the reconciler re-checks every minute, so an unchanged board is just quiet.
    // A stopped reconciler shows as a red health light in the Agents sidebar footer.

    const header = v_flex().px(12).pt(12).pb(6).gap(2).flex_none()
      .child(h_flex().items_center().gap(6)
        .child(h_flex().id("board-switch").gap(4).px(4).ml(-4).rounded(6).items_center().cursor_pointer()
          .hover(s => s.bg(t.hover)).tooltip("Switch board")
          .on_click((_e, cx) => { this.menu = !this.menu; cx.notify(); })
          .child(div().font_semibold().text_color(t.foreground).child(this.board?.title || "Board"))
          .child(svg(`mods/workspace-chrome/chevron-down.svg`).size(11).text_color(t.dim)))
        .child(div().text_color(t.dim).child(String(items.filter(it => it.stage !== doneOf(this.board)).length)))
        .when(this.boards.some(b => b.name !== this.board?.name && b.items.some(it => it.needs_you)), el =>
          el.child(div().size(6).rounded_full().bg(t.blocked)))
        .child(div().flex_1())
        .child(div().text_size(11).text_color(t.dim)
          .child(this.board?.updated ? `updated ${age(updated)} ago` : ""))
        .child(div().id("board-fold").px(3).rounded(4).cursor_pointer().hover(s => s.bg(t.hover)).tooltip("Fold the board")
          .on_click(() => togglePanel()).child(svg("mods/workspace-chrome/chevron-right.svg").size(12).text_color(t.dim))))
      .child(h_flex().gap(6).items_center()
        .child(div().text_size(11).text_color(t.dim).child("Kept by the Orchestrator"))
        .when(this.inbox > 0, el => el.child(h_flex().id("board-inbox").flex_none().h(18).pl(6).pr(2).gap(5).items_center().rounded_full()
          .border(1).border_color(this.inboxUrgent ? t.blocked : (t.border ?? t.hover)).bg(t.hover)
          .text_size(10).text_color(this.inboxUrgent ? t.blocked : t.muted)
          .tooltip(`${this.inbox} message${this.inbox === 1 ? "" : "s"} for the Orchestrator${this.inboxUrgent ? ", one URGENT" : ""}.\nSync: types /inbox into the Orchestrator's tab, which reads, acts on and clears them.`)
          .child(`Inbox ${this.inbox}`)
          .child(div().id("board-sync").px(5).h(14).flex().items_center().rounded_full().cursor_pointer()
            .bg(Date.now() - this.synced < 5000 ? t.done : (t.accent ?? t.working)).text_color(t.background ?? "#fff")
            .hover(s => s.opacity(0.85)).on_click((_e, cx) => this.sync(cx))
            .child(Date.now() - this.synced < 5000 ? "Sent" : "Sync"))))
        .when(Boolean(this.syncNote), el => el.child(div().text_size(10.5).text_color(t.blocked).child(this.syncNote)))
        .when(picked.length > 0, el => el.child(div().flex_1())
          .child(div().id("board-clear-filter").text_size(11).text_color(t.accent ?? t.working).cursor_pointer()
            .tooltip("Show every PR of this board again")
            .on_click(() => setShared(FILTER, { board: this.board?.name, ids: [] }))
            .child(`${picked.length} selected · clear`))))
      .when(Boolean(this.error), el => el.child(div().text_size(11).text_color(t.blocked).child(this.error)));

    const body = items.length === 0
      ? [div().px(12).py(8).text_size(12).text_color(t.dim).child("Nothing on the board yet. The Orchestrator adds a row for each agent it starts (board.py set), and agents move their row with report.py.")]
      : this.groups(items).flatMap(([stage, rows]) => {
          const open = !this.folded.has(stage);
          const needsYou = stage === "Needs you";
          const color = needsYou ? t.blocked : stage === doneOf(this.board) ? t.dim : t.muted;
          const header = h_flex().id(`stage-${stage}`).mt(6).h(24).px(8).gap(6).rounded(7).flex_none().items_center()
            .cursor_pointer().hover(s => s.bg(t.hover))
            .on_click((_e, cx) => { open ? this.folded.add(stage) : this.folded.delete(stage); cx.notify(); })
            .child(svg(`mods/workspace-chrome/chevron-${open ? "down" : "right"}.svg`).size(11).text_color(t.dim))
            .child(div().text_size(11.5).font_medium().text_color(color).child(stage))
            .child(div().text_size(11.5).text_color(t.dim).child(String(rows.length)));
          return [header, ...(open ? rows.map(it => this.row(t, it, live, now, needsYou, picked)) : [])];
        });

    return v_flex().id("status-board").size_full().bg(t.chrome ?? t.surface).text_size(12.5)
      .child(header)
      .when(this.menu, el => el.child(this.menuView(t, cx)))
      .child(v_flex().id("board-scroll").flex_1().min_h(0).px(4).pb(8).overflow_y_scrollbar().children(body));
  }
}
