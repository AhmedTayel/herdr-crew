import { View, div, image } from "gpui-kit";
import { h_flex, v_flex, ScrollHandle } from "gpui-base";
import { agents, appHome, checking, settings, home, keys, layout, openOverlay, props, readTextFile, run, spaces, terminals, theme, updates, watchFolder, window } from "herdr";
import { AgentList, groupedBySpace } from "./agents.js";
import { SidebarMenu, formatShortcut, icon } from "./menus.js";
import { SpaceList } from "./spaces.js";
import { LeadDock } from "./dock.js";
import { SIDEBAR, DEFAULT_SIDEBAR_WIDTH, expanded, findNode, sidebarMode, rememberWidth, toggleSidebar } from "./sidebar.js";

export default class SheetSide extends View {
  init(_props, cx) {
    const options = props();
    if (options?.menu) { this.menu = new SidebarMenu(options, cx); return; }
    this.part = options?.part ?? "spaces";
    const persist = !checking();
    if (this.part === "spaces") {
      this.spaces = new SpaceList(cx, persist);
      this.scroll = ScrollHandle.new();
    } else if (this.part === "agents") {
      this.agents = new AgentList(cx, persist);
    } else if (this.part === "dock") {
      this.dock = new LeadDock(cx, persist);
    } else if (this.part === "foot") {
      this.watchUsage(cx, persist);
      this.watchHealth(cx, persist);
      this.watchSetup(cx, persist);
      this.watchUpdate(cx, persist);
    }
  }

  // Claude plan usage, saved from Claude Code's status line input by ~/.claude/usage/statusline_usage.py (kit/claude).
  watchUsage(cx, persist) {
    const dir = `${home()}/.claude/usage`;
    const load = () => cx.spawn(async (cx) => {
      try { this.usage = JSON.parse(await readTextFile(`${dir}/usage.json`)); } catch { this.usage = null; }
      cx.notify();
    });
    load();
    if (!persist) return;
    cx.spawn(async () => { for (;;) { await watchFolder(dir); load(); } });
    cx.timer.every(60000, (cx) => cx.notify());
  }

  // Heartbeats of the orchestrator's scripts (relay + router, PR watcher, reconciler) in ~/orchestrator/health.
  watchHealth(cx, persist) {
    const dir = `${home()}/orchestrator/health`;
    const names = ["relay", "prs", "reconcile"];
    const load = () => cx.spawn(async (cx) => {
      const out = [];
      for (const n of names) {
        try { out.push(JSON.parse(await readTextFile(`${dir}/${n}.json`))); } catch { out.push({ name: n, missing: true }); }
      }
      this.health = out;
      try { this.crewUsage = JSON.parse(await readTextFile(`${dir}/crew-usage.json`)); } catch { this.crewUsage = null; }
      cx.notify();
    });
    load();
    if (!persist) return;
    cx.spawn(async () => { try { for (;;) { await watchFolder(dir); load(); } } catch {} });
    cx.timer.every(30000, () => load());
  }

  // First run: until ~/orchestrator/crew-setup.json says done, the footer offers "Set up Crew", and the first
  // time this layout is shown it opens the onboarding Lead by itself (once per window home; localStorage).
  watchSetup(cx, persist) {
    const load = () => cx.spawn(async (cx) => {
      let done = false;
      try { done = JSON.parse(await readTextFile(`${home()}/orchestrator/crew-setup.json`)).done === true; } catch {}
      this.setupDone = done;
      if (!done && persist && !localStorage.getItem("crew.onboard.launched")) {
        localStorage.setItem("crew.onboard.launched", String(Date.now()));
        this.startOnboarding();
      }
      cx.notify();
    });
    load();
    if (!persist) return;
    cx.spawn(async () => { try { for (;;) { await watchFolder(`${home()}/orchestrator`); load(); } } catch {} });
    cx.timer.every(60000, () => load());
  }

  // Updates: once a day, read mod.json on GitHub (one small request, no tokens). A newer version shows a footer
  // chip with the CHANGELOG notes; clicking runs kit/update.py in a tab (plain Python, no agent).
  // "update_check": false in ~/orchestrator/config.json turns this off.
  watchUpdate(cx, persist) {
    if (!persist) return;
    const ver = s => (String(s ?? "0").match(/\d+/g) ?? []).slice(0, 3).map(Number);
    const newer = (a, b) => { const x = ver(a), y = ver(b); for (let i = 0; i < 3; i++) { if ((x[i] ?? 0) !== (y[i] ?? 0)) return (x[i] ?? 0) > (y[i] ?? 0); } return false; };
    const check = () => cx.spawn(async (cx) => {
      try {
        const cfg = JSON.parse((await readTextFile(`${home()}/orchestrator/config.json`).catch(() => null)) ?? "{}");
        if (cfg.update_check === false) { this.update = null; cx.notify(); return; }
      } catch {}
      let mine = {};
      try { mine = JSON.parse(await readTextFile(`${appHome()}/mods/crew-sidebar/mod.json`)); } catch {}
      if (!mine.repo || !mine.version) return;
      let saved = null;
      try { saved = JSON.parse(localStorage.getItem("crew.update") ?? "null"); } catch {}
      if (!saved || Date.now() - saved.at > 86400000) {
        try {
          const raw = `https://raw.githubusercontent.com/${mine.repo}/main`;
          const r = await fetch(`${raw}/mods/crew-sidebar/mod.json`);
          const latest = r.ok ? (await r.json()).version : null;
          let notes = "";
          if (latest && newer(latest, mine.version)) {
            const c = await fetch(`${raw}/CHANGELOG.md`);
            const text = c.ok ? await c.text() : "";
            let keep = false;
            notes = text.split("\n").filter(l => {
              const m = l.match(/^##\s*\[?v?(\d+\.\d+\.\d+)/);
              if (m) keep = newer(m[1], mine.version);
              return keep;
            }).join("\n").trim();
          }
          saved = { at: Date.now(), latest, notes };
          localStorage.setItem("crew.update", JSON.stringify(saved));
        } catch { saved = saved ?? null; }
      }
      this.update = saved?.latest && newer(saved.latest, mine.version) ? { have: mine.version, ...saved } : null;
      cx.notify();
    });
    check();
    cx.timer.every(3600000, () => check());
  }

  startUpdate() {
    const wsl = window()?.platform === "windows" && Boolean(settings()?.wsl);
    const toLinux = p => p.replace(/^([A-Za-z]):[\\/]/, (_m, d) => `/mnt/${d.toLowerCase()}/`).replace(/\\/g, "/");
    const script = `${wsl ? toLinux(appHome()) : appHome()}/mods/crew-sidebar/kit/update.py`;
    const windows = window()?.platform === "windows" && !wsl;
    const argv = windows ? ["python", script]
      : ["sh", "-c", '"$(command -v python3 || command -v python)" "$1"; echo; echo "(press Enter to close)"; read _', "crew-update", script];
    localStorage.removeItem("crew.update"); // look again after the update
    this.update = null;
    run("tab.new", { name: "Crew update", folder: home(), argv, focus: true });
  }

  updateChip(t) {
    const u = this.update;
    const tip = `Crew ${u.latest} is available (you have ${u.have}).\n\n${u.notes || ""}\n\nClick: update in a tab (no agent, no tokens; it shows what changes and asks first).`;
    return h_flex().id("crew-update").h(22).px(7).flex_none().items_center().rounded(6).cursor_pointer()
      .bg(t.hover).text_size(11).text_color(t.accent ?? t.working).hover(s => s.bg(t.selected))
      .tooltip(tip.trim()).on_click(() => this.startUpdate())
      .child("Update");
  }

  startOnboarding() {
    const live = terminals().find(k => k.state === "live" && k.labels?.lead === "onboarder");
    const pane = live && agents().find(a => a.address === live.address)?.pane;
    if (live) { if (pane) run("pane.focus", { pane }); return; }
    // On Windows with WSL, agents run in Linux but appHome() stays on Windows: give them the /mnt/<drive> path.
    const wsl = window()?.platform === "windows" && Boolean(settings()?.wsl);
    const toLinux = p => p.replace(/^([A-Za-z]):[\\/]/, (_m, d) => `/mnt/${d.toLowerCase()}/`).replace(/\\/g, "/");
    const kit = `${wsl ? toLinux(appHome()) : appHome()}/mods/crew-sidebar/kit`;
    const task = `You are the Crew onboarder. Read ${kit}/ONBOARD.md (KIT is its folder) and follow it.`;
    const windows = window()?.platform === "windows" && !wsl; // native Windows: no sh
    // Without Claude Code the tab says what is missing instead of failing silently.
    const argv = windows ? ["claude", "--model", "sonnet"]
      : ["sh", "-c", 'command -v claude >/dev/null 2>&1 && exec claude --model sonnet "$1"; ' +
          'echo "Crew setup needs Claude Code (claude) on PATH. Install it, then click Set up Crew in the sidebar footer."; exec "${SHELL:-sh}"',
         "crew-onboard", task];
    run("tab.new", { name: "Crew onboarding", folder: home(), argv, ...(windows ? { task } : {}), focus: true });
  }

  setupChip(t) {
    return h_flex().id("crew-setup").h(22).px(7).flex_none().items_center().rounded(6).cursor_pointer()
      .bg(t.hover).text_size(11).text_color(t.accent ?? t.working).hover(s => s.bg(t.selected))
      .tooltip("Crew isn't set up yet: open the onboarding Lead").on_click(() => this.startOnboarding())
      .child("Set up Crew");
  }

  healthLight(t) {
    const nowS = Date.now() / 1000;
    const rows = (this.health ?? []).map(h => {
      if (h.missing) return { bad: true, text: `${h.name}: never reported` };
      const ago = Math.round(nowS - h.at);
      const stale = ago > Math.max(h.every * 3, 120);
      const agoText = ago < 60 ? `${ago}s ago` : `${Math.round(ago / 60)}m ago`;
      return { bad: stale || Boolean(h.error), text: `${h.name}: ${stale ? "STOPPED, last beat " : ""}${agoText}${h.error ? `, error: ${h.error}` : ""}` };
    });
    const bad = rows.filter(r => r.bad).length;
    const color = !rows.length ? t.dim : bad ? t.blocked : t.done;
    const tip = (rows.length ? (bad ? `${bad} of ${rows.length} orchestrator scripts need attention` : "Orchestrator scripts running")
      + "\n" + rows.map(r => `${r.bad ? "✕" : "✓"} ${r.text}`).join("\n") : "No heartbeats yet");
    return h_flex().id("sheet-health").h(28).w(20).flex_none().items_center().justify_center().rounded(7)
      .hover(s => s.bg(t.hover)).tooltip(tip)
      .child(div().size(7).rounded_full().bg(color));
  }

  usageMeter(t, narrow) {
    const rl = this.usage?.rate_limits;
    const nowS = Date.now() / 1000;
    const live = w => (w && !(w.resets_at && w.resets_at < nowS)) ? w : null;
    const week = live(rl?.seven_day), five = live(rl?.five_hour);
    const pct = week ? Math.round(week.used_percentage) : null;
    const color = pct === null ? t.dim : pct >= 90 ? t.blocked : pct >= 70 ? t.working : t.done;
    const when = s => {
      const d = new Date(s * 1000);
      return d.toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" });
    };
    const ago = this.usage?.at ? Math.max(0, Math.round((Date.now() / 1000 - this.usage.at) / 60)) : null;
    const tip = rl
      ? [week ? `Weekly: ${week.used_percentage.toFixed(0)}% used, resets ${when(week.resets_at)}` : "Weekly: reset since last reading",
         five ? `5-hour: ${five.used_percentage.toFixed(0)}% used, resets ${when(five.resets_at)}` : null,
         ago !== null ? `As of ${ago < 1 ? "just now" : `${ago}m ago`} (updates when a Claude session gets a reply)` : null]
          .filter(Boolean).join("\n")
      : "Claude usage: no reading yet. It appears after any Claude Code session here gets a reply.";
    const bar = div().w(narrow ? 16 : 26).h(5).rounded_full().bg(t.hover).overflow_hidden()
      .child(div().h_full().rounded_full().bg(color).w(`${Math.min(100, Math.max(pct ?? 0, 2))}%`));
    return h_flex().id("sheet-usage").h(28).px(6).gap(6).flex_none().items_center().rounded(7)
      .hover(s => s.bg(t.hover)).tooltip(tip)
      .child(bar)
      .when(!narrow, el => el.child(div().text_size(11.5).text_color(pct === null ? t.dim : color === t.done ? t.muted : color)
        .child(pct === null ? "–" : `${pct}%`)));
  }

  // What running the crew itself cost in tokens (inbox pulls, reports, board updates, onboarding...), apart from
  // the work. Counted by board/usage.py in the relay from Claude Code's transcripts.
  crewMeter(t) {
    const u = this.crewUsage;
    if (!u) return null;
    const k = n => n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1000 ? `${Math.round(n / 1000)}k` : String(n);
    const labels = u.labels ?? {};
    const line = (name, x) => {
      const by = Object.entries(x.by ?? {}).sort((a, b) => b[1] - a[1]).slice(0, 4)
        .map(([key, n]) => `  ${labels[key] ?? key} ${k(n)}`);
      return [`${name}: ${k(x.total)} tokens${x.cached ? ` (+${k(x.cached)} cache reads)` : ""}`, ...by];
    };
    const tip = ["Tokens spent running Crew itself, apart from the work:",
      ...line("Today", u.today), ...line("7 days", u.week), `30 days: ${k(u.month.total)}`,
      `The rules add ~${k(u.rules_tokens ?? 0)} to each herdr session's context.`,
      u.catching_up ? "Still reading older transcripts." : null].filter(Boolean).join("\n");
    return h_flex().id("sheet-crew-usage").h(28).px(6).gap(4).flex_none().items_center().rounded(7)
      .text_size(11.5).text_color(t.dim).hover(s => s.bg(t.hover).text_color(t.foreground)).tooltip(tip)
      .child(div().child("Crew")).child(div().text_color(t.muted).child(k(u.today.total)));
  }

  button(t, id, glyph, label, action) {
    return h_flex().id(id).size(26).flex_none().items_center().justify_center().rounded(7)
      .text_color(t.dim).hover(s => s.bg(t.hover).text_color(t.foreground)).cursor_pointer().tooltip(label)
      .on_mouse_down("left", (_e, cx) => cx.stop_propagation()).on_click(action).child(icon(glyph, 15));
  }

  search(t, mac, width) {
    const hint = formatShortcut(keys().find(k => k.section === "global" && k.action === "app.palette")?.keys, mac);
    return h_flex().id("sheet-search").h(28).flex_1().min_w(0).items_center().px(9).gap(8).rounded(7)
      .bg(t.hover).text_color(t.dim).hover(s => s.bg(t.selected).text_color(t.foreground)).cursor_pointer()
      .on_mouse_down("left", (_e, cx) => cx.stop_propagation()).on_click(() => run("app.palette"))
      .child(image("frame/welcome/herdr.png").size(16).rounded(4).flex_none())
      .child(div().flex_1().min_w(0).truncate().text_size(12.5).child("Search or run"))
      .when(Boolean(hint) && width >= 210, el => el.child(div().flex_none().text_size(11).child(hint)));
  }

  top(t, narrow, mac, width) {
    const label = narrow ? "Expand sidebar" : sidebarMode() === "hide" ? "Hide sidebar" : "Fold sidebar";
    const toggle = this.button(t, "sheet-sidebar-toggle", "sidebar", label,
      toggleSidebar);
    const hasLights = mac && !window()?.fullscreen;
    if (narrow) {
      // The bottom expand button stays clear of the native title bar at any zoom.
      const rail = h_flex().size_full().justify_center();
      return hasLights && window()?.titlebar === "none" ? rail : rail.pt(11).items_center().child(toggle);
    }

    // The window buttons take this row's left side, so the search field sits under them.
    // pt(11): the row's middle meets the tab labels' (46 - 35/2), one line across the top.
    if (hasLights) return h_flex().size_full().pt(11).pr(8).items_center().justify_end().child(toggle);
    return h_flex().size_full().pt(11).pl(10).pr(8).gap(3).items_center().child(this.search(t, mac, width)).child(toggle);
  }

  // "Agents 12": the window has no status row to count them. Grouped by space, no
  // "Needs you" group says how many need you, so the heading does.
  agentsTitle(t) {
    const list = agents();
    const needs = groupedBySpace() ? list.filter(a => a.status === "blocked").length : 0;
    return h_flex().gap(6).items_center().child("Agents")
      .when(list.length > 0, el => el.child(div().text_color(t.dim).opacity(0.8).child(String(list.length))))
      .when(needs > 0, el => el.child(div().text_color(t.blocked).child(`${needs} ${needs === 1 ? "needs" : "need"} you`)));
  }

  heading(t, title) {
    return h_flex().h(30).flex_none().px(8).items_center().justify_between()
      .text_size(11.5).font_medium().text_color(t.dim).child(title);
  }

  footer(t, narrow) {
    const machine = spaces().find(s => s.active)?.machine ?? null;
    const label = machine ?? "This computer";
    const openMachines = () => openOverlay({ mod: "crew-sidebar", kind: "popup", width: 220, height: 320,
      props: { menu: "machines" } });
    const settings = this.button(t, "sheet-settings", "settings", "Settings", () => run("app.settings"))
      .relative().when(Boolean(updates().app.ready), el => el.child(div().absolute().top(3).right(3).size(5).rounded_full().bg(t.accent)));
    if (narrow) return h_flex().size_full().items_center().justify_center()
      .child(this.button(t, "sheet-machines", machine ? "server" : "monitor", label, openMachines).w(22))
      .child(settings.w(22));
    const right = h_flex().gap(2).items_center().flex_none()
      .when(this.setupDone === false, el => el.child(this.setupChip(t)))
      .when(this.setupDone !== false && Boolean(this.update), el => el.child(this.updateChip(t)))
      .child(this.healthLight(t)).when(Boolean(this.crewUsage), el => el.child(this.crewMeter(t)))
      .child(this.usageMeter(t, false)).child(settings);

    // A hairline like the one over Agents: a long list ends here instead of running into the footer.
    return h_flex().size_full().px(8).items_center().justify_between().border_t(1).border_color(t.border)
      .child(h_flex().id("sheet-machines").h(28).min_w(0).px(8).gap(9).items_center().rounded(7)
        .text_size(12.5).text_color(t.muted).hover(s => s.bg(t.hover).text_color(t.foreground)).cursor_pointer().on_click(openMachines)
        .child(icon(machine ? "server" : "monitor", 15))
        .child(div().min_w(0).truncate().child(label)).child(icon("chevron-down", 13)))
      .child(right);
  }

  revealSpace() {
    if (this.spaces.activeAt >= 0) this.scroll.scroll_to_item(this.spaces.activeAt);
  }

  cancelSpaceDrag(cx) {
    if (this.spaces.pressed === null) return;
    this.spaces.pressed = this.spaces.over = null;
    cx.notify();
  }

  spaceList(t, narrow, mac, width) {
    const searchRow = mac && !narrow && !window()?.fullscreen;
    const allSpaces = spaces();
    const spaceRows = this.spaces.rows(t, narrow, allSpaces);
    const active = allSpaces.find(s => s.active)?.id;
    if (active !== this.revealed || this.spaces.activeAt !== this.revealedAt || this.narrow !== narrow) {
      this.revealed = active;
      this.revealedAt = this.spaces.activeAt;
      this.narrow = narrow;
      this.revealSpace();
    }
    return v_flex().size_full().min_h(0).text_size(13)
      .on_window_mouse_move((e, cx) => {
        if (e.pressed_button !== "left") this.cancelSpaceDrag(cx);
      })
      .when(searchRow, el => el.child(h_flex().flex_none().px(8).child(this.search(t, mac, width))))
      .child(this.heading(t, narrow ? "" : "Spaces").mt(1).mx(narrow ? 0 : 8)
        .when(narrow, el => el.justify_center().px(0))
        .child(this.button(t, "sheet-new-space", "plus", "New space", () => run("space.new"))))
      .child(v_flex().id("sheet-spaces").flex_1().min_h(0).px(narrow ? 0 : 8)
        .overflow_y_scrollbar().mode("hover").track_scroll(this.scroll)
        .on_size_change((_size, cx) => {
          if (this.spaces.activeAt < 0) return;
          this.revealSpace();
          cx.notify();
        })
        .on_mouse_up("left", (_e, cx) => this.cancelSpaceDrag(cx))
        .children(spaceRows));
  }

  agentList(t, narrow) {
    const grouped = groupedBySpace();
    const sort = this.button(t, "sheet-agent-sort", grouped ? "layers" : "clock",
      `Sort agents: ${grouped ? "Grouped by space" : "Priority"}`,
      () => openOverlay({ mod: "agents", kind: "popup", width: 200, height: 140, props: { sortMenu: true } }));
    return v_flex().size_full().min_h(0).text_size(13)
      .when(!narrow, el => el.child(this.heading(t, this.agentsTitle(t)).mx(8).mt(6).child(sort)))
      .when(!narrow && agents().length === 0, el => el.child(div().px(16).text_size(12).line_height("18px").text_color(t.dim)
        .tooltip("Older versions and agents inside tmux may not report it.")
        .child("Agents show up here once they report their status.")))
      .child(v_flex().id("sheet-agents").flex_1().min_h(0).px(narrow ? 0 : 8)
        .overflow_y_scrollbar().mode("hover").children(this.agents.rows(t, narrow)))
      .when(narrow, el => el.child(h_flex().h(28).flex_none().items_center().justify_center()
        .child(div().id("sheet-agents-expand").text_color(t.dim).hover(s => s.text_color(t.foreground)).tooltip("Expand sidebar")
          .on_click(toggleSidebar).child("»"))));
  }

  render() {
    const t = theme();
    if (this.menu) return this.menu.render(t);
    const root = layout();
    const node = findNode(root, SIDEBAR.id);
    const width = node?.size?.px ?? DEFAULT_SIDEBAR_WIDTH;
    const narrow = !expanded(width);
    if (this.part === "top") rememberWidth(root, node);
    switch (this.part) {
      case "top": return this.top(t, narrow, window()?.platform === "macos", width);
      case "foot": return this.footer(t, narrow);
      case "dock": return this.dock ? this.dock.render(t, narrow, width) : div().size_full();
      case "agents": return this.agents ? this.agentList(t, narrow) : div().size_full();
      default: return this.spaces ? this.spaceList(t, narrow, window()?.platform === "macos", width) : div().size_full();
    }
  }
}
