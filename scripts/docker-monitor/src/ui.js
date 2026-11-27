import { writeSync } from 'fs';
import blessed from 'blessed';
import { Status, isDevContainer, getDependencies } from './status.js';
import { loadPins, savePins } from './pins.js';

const COLUMNS = ['name', 'state', 'phase', 'serving', 'uptime', 'cpu', 'mem', 'memPct'];

export class UI {
  constructor(dockerClient) {
    this.docker = dockerClient;
    this.rows = new Map();
    this.sorted = [];
    this.cursor = 0;
    this.sortCol = 'name';
    this.sortAsc = true;
    this.filter = '';
    this.filtering = false;
    this.pins = loadPins();
    this.statusMessage = '';
    this.statusTimer = null;
    this.confirming = null;
    this.logView = null;
    this.infoView = null;
    this._isHelpOpen = false;
    this._listToCursor = [];

    this._createScreen();
    this._bindKeys();
  }

  _createScreen() {
    this.screen = blessed.screen({
      // Skip extended terminfo caps: blessed can't compile ncurses 6.4+'s Setulc
      // and would dump the failure to stderr before falling back anyway.
      program: blessed.program({ extended: false }),
      smartCSR: true,
      title: 'Docker Monitor',
      fullUnicode: true,
    });

    this.titleBox = blessed.box({
      top: 0, left: 0, width: '100%', height: 1,
      tags: true,
      style: { fg: 'blue', bold: true },
    });

    this.headerBox = blessed.box({
      top: 1, left: 0, width: '100%', height: 1,
      tags: true,
      mouse: true,
      style: { fg: 'white', bold: true },
    });

    this.listBox = blessed.list({
      top: 2, left: 0, width: '100%', height: '100%-4',
      tags: true,
      mouse: false,
      scrollable: true,
      keys: false,
      style: {
        selected: { bg: '#3a3a5c', bold: true },
        item: { fg: 'white' },
      },
    });

    this.helpBar = blessed.box({
      bottom: 0, left: 0, width: '100%', height: 1,
      tags: true,
      style: { fg: '#666666' },
    });

    this.logBox = null;
    this.infoBox = null;

    this.screen.append(this.titleBox);
    this.screen.append(this.headerBox);
    this.screen.append(this.listBox);
    this.screen.append(this.helpBar);

    this.headerBox.on('click', (mouse) => {
      if (this.infoView || this.logView) return;
      const col = this._hitTestHeader(mouse.x);
      if (col) {
        if (this.sortCol === col) {
          this.sortAsc = !this.sortAsc;
        } else {
          this.sortCol = col;
          this.sortAsc = col === 'name' || col === 'state' || col === 'phase' || col === 'uptime';
        }
        this._sort();
        this.render();
      }
    });

    this.screen.on('mouse', (data) => {
      if (this.infoView) return;
      const box = this.listBox;
      const top = box.atop;
      const left = box.aleft;
      const height = box.height;
      const width = box.width;
      if (data.x < left || data.x >= left + width || data.y < top || data.y >= top + height) return;

      if (this.logView) {
        if (data.action === 'wheelup') {
          this.logView.scroll = Math.max(0, this.logView.scroll - 3);
          this.logView.follow = false;
          this.render();
        } else if (data.action === 'wheeldown') {
          const maxScroll = Math.max(0, this.logView.lines.length - this._logHeight());
          this.logView.scroll = Math.min(maxScroll, this.logView.scroll + 3);
          if (this.logView.scroll >= maxScroll) this.logView.follow = true;
          this.render();
        }
        return;
      }

      const visible = this._visible();
      if (data.action === 'mousedown') {
        const listIdx = (this.listBox.childBase || 0) + (data.y - top);
        const cursorIdx = this._listToCursor[listIdx];
        if (cursorIdx != null && cursorIdx >= 0 && cursorIdx < visible.length) {
          this.cursor = cursorIdx;
          this.render();
        }
      } else if (data.action === 'wheelup') {
        if (this.cursor > 0) { this.cursor--; this.render(); }
      } else if (data.action === 'wheeldown') {
        if (this.cursor < visible.length - 1) { this.cursor++; this.render(); }
      }
    });
  }

  _hitTestHeader(x) {
    const cols = getCols(this.screen.width);
    const positions = getColPositions(cols);
    for (let i = positions.length - 1; i >= 0; i--) {
      if (x >= positions[i].start) return positions[i].col;
    }
    return null;
  }

  _bindKeys() {
    this.screen.key(['q', 'C-c'], () => this._shutdown());

    this.screen.on('keypress', (ch, key) => {
      // ? always opens/closes help, regardless of current view
      if (ch === '?') return this._toggleHelp();
      if (this.infoView) return this._handleInfoKey(ch, key);
      if (this.logView) return this._handleLogKey(ch, key);
      if (this.confirming) return this._handleConfirmKey(ch, key);
      if (this.filtering) return this._handleFilterKey(ch, key);
      this._handleNormalKey(ch, key);
    });
  }

  _shutdown() {
    this.docker.stopAllStatsStreams();

    // Reset terminal FIRST — before blessed has a chance to throw errors.
    // Write directly to fd to bypass any wrappers.
    const reset =
      '\x1b[?1000l' + // disable mouse click tracking
      '\x1b[?1002l' + // disable mouse drag tracking
      '\x1b[?1003l' + // disable mouse all-motion tracking
      '\x1b[?1006l' + // disable SGR mouse mode
      '\x1b[?25h'   + // show cursor
      '\x1b[?1049l' + // exit alt screen buffer
      '\x1b[0m'     + // reset all attributes
      '\x1bc';         // full terminal reset (RIS)
    try { writeSync(1, reset); } catch {}

    // Now try to destroy screen — suppress all output from blessed's teardown
    process.stderr.write = () => true;
    process.stdout.write = () => true;
    try { this.screen.destroy(); } catch {}

    process.exit(0);
  }

  _toggleHelp() {
    if (this._isHelpOpen) {
      // Close help
      this._isHelpOpen = false;
      this.infoView = null;
      if (this.infoBox) { this.screen.remove(this.infoBox); this.infoBox = null; }
      this.render();
    } else {
      // Close any open info overlay first, then open help
      if (this.infoView) {
        this.infoView = null;
        if (this.infoBox) { this.screen.remove(this.infoBox); this.infoBox = null; }
      }
      this._openHelp();
    }
  }

  _handleNormalKey(ch, key) {
    const visible = this._visible();
    const name = key.name;

    if (name === 'up' || ch === 'k') {
      if (this.cursor > 0) this.cursor--;
    } else if (name === 'down' || ch === 'j') {
      if (this.cursor < visible.length - 1) this.cursor++;
    } else if (ch === 'g') {
      this.cursor = 0;
    } else if (ch === 'G') {
      this.cursor = Math.max(0, visible.length - 1);
    } else if (ch === '/') {
      this.filtering = true;
      this.filter = '';
    } else if (ch >= '1' && ch <= '8') {
      const col = COLUMNS[parseInt(ch) - 1];
      if (this.sortCol === col) {
        this.sortAsc = !this.sortAsc;
      } else {
        this.sortCol = col;
        this.sortAsc = col === 'name' || col === 'state' || col === 'phase' || col === 'uptime';
      }
      this._sort();
    } else if (ch === 'p') {
      const row = this._selected();
      if (row) {
        row.pinned = !row.pinned;
        if (row.pinned) this.pins.add(row.name);
        else this.pins.delete(row.name);
        savePins(this.pins);
        const selectedId = row.id;
        this._sort();
        const vis = this._visible();
        const newIdx = vis.findIndex(r => r.id === selectedId);
        if (newIdx >= 0) this.cursor = newIdx;
      }
    } else if (ch === 'r') {
      const row = this._selected();
      if (row && row.state === 'running') {
        this.confirming = { action: 'restart', name: row.name, id: row.id };
      }
    } else if (ch === 's') {
      const row = this._selected();
      if (row) {
        const action = row.state === 'running' ? 'stop' : 'start';
        this.confirming = { action, name: row.name, id: row.id };
      }
    } else if (ch === 'l') {
      const row = this._selected();
      if (row) this._openLogs(row);
      return;
    } else if (ch === 'i') {
      if (this.infoView) {
        this.infoView = null;
        if (this.infoBox) { this.screen.remove(this.infoBox); this.infoBox = null; }
      } else {
        const row = this._selected();
        if (row) this._openInfo(row);
      }
      return;
    } else {
      return;
    }
    this.render();
  }

  _handleFilterKey(ch, key) {
    if (key.name === 'escape') {
      this.filtering = false;
      this.filter = '';
      this.cursor = 0;
    } else if (key.name === 'return') {
      this.filtering = false;
    } else if (key.name === 'backspace') {
      this.filter = this.filter.slice(0, -1);
      this.cursor = 0;
    } else if (ch && ch.length === 1) {
      this.filter += ch;
      this.cursor = 0;
    }
    this.render();
  }

  _handleConfirmKey(ch, key) {
    if (ch === 'y' || ch === 'Y') {
      const { action, name, id } = this.confirming;
      this.confirming = null;

      // Set transitional status on the row
      for (const row of this.rows.values()) {
        if (row.id === id.slice(0, 12) || row.fullId === id) {
          row.actionStatus = action === 'stop' ? 'stopping' : action === 'start' ? 'starting' : 'restarting';
          break;
        }
      }
      this.render();

      this.docker.containerAction(action, id)
        .then(() => {
          this._clearActionStatus(id);
          this._setStatus(`${name}: ${action} OK`);
        })
        .catch(e => {
          this._clearActionStatus(id);
          this._setStatus(`Failed: ${e.message}`);
        });
    } else if (ch === 'n' || ch === 'N' || key?.name === 'escape') {
      this.confirming = null;
      this.render();
    }
    // Any other key is ignored — prompt stays open
  }

  _clearActionStatus(id) {
    const shortId = id.slice(0, 12);
    for (const row of this.rows.values()) {
      if (row.id === shortId || row.fullId === id) {
        row.actionStatus = null;
        break;
      }
    }
  }

  _handleLogKey(ch, key) {
    if (key.name === 'escape' || ch === 'l') {
      this._closeLogs();
      return;
    }
    const lv = this.logView;
    const maxScroll = Math.max(0, lv.lines.length - this._logHeight());
    const pageSize = Math.max(1, this._logHeight() - 2);

    if (key.name === 'up' || ch === 'k') {
      lv.scroll = Math.max(0, lv.scroll - 1);
      lv.follow = false;
    } else if (key.name === 'down' || ch === 'j') {
      lv.scroll = Math.min(maxScroll, lv.scroll + 1);
      if (lv.scroll >= maxScroll) lv.follow = true;
    } else if (key.name === 'pageup') {
      lv.scroll = Math.max(0, lv.scroll - pageSize);
      lv.follow = false;
    } else if (key.name === 'pagedown') {
      lv.scroll = Math.min(maxScroll, lv.scroll + pageSize);
      if (lv.scroll >= maxScroll) lv.follow = true;
    } else if (ch === 'f') {
      lv.follow = !lv.follow;
      if (lv.follow) lv.scroll = maxScroll;
    } else if (ch === 'g') {
      lv.scroll = 0;
      lv.follow = false;
    } else if (ch === 'G') {
      lv.scroll = maxScroll;
      lv.follow = true;
    } else if (ch === 't') {
      lv.showMeta = !lv.showMeta;
    }
    this.render();
  }

  _handleInfoKey(ch, key) {
    if (key.name === 'escape' || ch === 'i') {
      this.infoView = null;
      if (this.infoBox) {
        this.screen.remove(this.infoBox);
        this.infoBox = null;
      }
      this.render();
    }
  }

  _logHeight() {
    return Math.max(5, Math.floor((this.screen.height - 6) * 0.4));
  }

  async _openLogs(row) {
    try {
      const logs = await this.docker.getLogsWithTimestamps(row.fullId, 200);
      this.logView = {
        id: row.fullId,
        name: row.name,
        lines: logs,
        scroll: 0,
        follow: true,
        showMeta: true,
      };
      this.logView.scroll = Math.max(0, this.logView.lines.length - this._logHeight());
      this._startLogPolling();
      this.render();
    } catch (e) {
      this._setStatus(`Log error: ${e.message}`);
    }
  }

  _startLogPolling() {
    this._stopLogPolling();
    this._logTimer = setInterval(async () => {
      if (!this.logView) return;
      try {
        const lines = await this.docker.getLogsWithTimestamps(this.logView.id, 200);
        const maxScroll = Math.max(0, lines.length - this._logHeight());
        this.logView.lines = lines;
        if (this.logView.follow) this.logView.scroll = maxScroll;
        this.render();
      } catch {}
    }, 2000);
  }

  _stopLogPolling() {
    if (this._logTimer) {
      clearInterval(this._logTimer);
      this._logTimer = null;
    }
  }

  _closeLogs() {
    this._stopLogPolling();
    this.logView = null;
    this.render();
  }

  async _openInfo(row) {
    const lines = [];
    lines.push(`Name:      ${row.name}`);
    lines.push(`ID:        ${row.id}`);
    lines.push(`Image:     ${row.image}`);
    lines.push(`State:     ${row.state}`);
    lines.push(`Status:    ${row.dockerStatus}`);
    lines.push(`Uptime:    ${shortUptime(row.dockerStatus)}`);
    lines.push('');

    if (row.ports.length) {
      lines.push('Ports:');
      for (const p of row.ports) {
        lines.push(p.public ? `  ${p.public} -> ${p.private}/${p.type}` : `  ${p.private}/${p.type}`);
      }
      lines.push('');
    }

    const stats = this.docker.getLatestStats(row.fullId);
    if (stats) {
      lines.push('Resources:');
      lines.push(`  CPU:     ${stats.cpuPercent.toFixed(1)}%`);
      lines.push(`  Memory:  ${fmtBytesLong(stats.memUsage)} / ${fmtBytesLong(stats.memLimit)} (${stats.memPercent.toFixed(1)}%)`);
      lines.push(`  Net I/O: ${fmtBytesLong(stats.netRx)} / ${fmtBytesLong(stats.netTx)}`);
      lines.push(`  PIDs:    ${stats.pids}`);
      lines.push('');
    }

    if (isDevContainer(row.name)) {
      lines.push(`Internal Status: ${row.internalStatus}`);
      const deps = getDependencies(row.name);
      if (deps.dependsOn.length) lines.push(`Depends on:  ${deps.dependsOn.join(', ')}`);
      if (deps.dependedBy.length) lines.push(`Depended by: ${deps.dependedBy.join(', ')}`);
    }

    this.infoView = { text: lines.join('\n') };
    this.infoBox = blessed.box({
      top: 'center', left: 'center',
      width: '70%', height: '70%',
      border: { type: 'line' },
      tags: true,
      style: { border: { fg: '#666666' }, fg: 'white' },
      label: ` ${row.name} `,
      content: this.infoView.text + '\n\n{#666666-fg}Press Esc to close{/}',
      scrollable: true, mouse: true,
    });
    this.screen.append(this.infoBox);
    this.screen.render();
  }

  _openHelp() {
    this._isHelpOpen = true;
    const text = [
      '{bold}Docker Monitor — Keyboard Shortcuts{/bold}',
      '',
      '{bold}Navigation{/bold}',
      '  ↑ / k       Move cursor up',
      '  ↓ / j       Move cursor down',
      '  g / G       Jump to top / bottom',
      '  /           Filter by name',
      '  Esc         Clear filter / close overlay',
      '',
      '{bold}Sort{/bold}',
      '  1-8         Sort by column (repeat toggles direction)',
      '              Click column header to sort',
      '',
      '{bold}Actions{/bold}',
      '  r           Restart selected container',
      '  s           Start/stop (context-aware)',
      '  l           Open log viewer',
      '  i           Show container info',
      '  p           Pin / unpin container',
      '',
      '{bold}Log Viewer{/bold}',
      '  ↑↓          Scroll line by line',
      '  PgUp/PgDn   Scroll by page',
      '  f           Toggle follow mode',
      '  t           Toggle line numbers & timestamps',
      '  g / G       Jump to top / bottom',
      '  Esc         Close log viewer',
      '',
      '{bold}Other{/bold}',
      '  ?           Toggle help (works from any view)',
      '  q           Quit',
    ].join('\n');

    this.infoView = { text };
    this.infoBox = blessed.box({
      top: 'center', left: 'center',
      width: '60%', height: '80%',
      border: { type: 'line' },
      tags: true,
      style: { border: { fg: '#666666' }, fg: 'white' },
      label: ' Help ',
      content: text + '\n\n{#666666-fg}Press Esc to close{/}',
      scrollable: true, mouse: true,
    });
    this.screen.append(this.infoBox);
    this.screen.render();
  }

  _setStatus(msg) {
    this.statusMessage = msg;
    if (this.statusTimer) clearTimeout(this.statusTimer);
    this.statusTimer = setTimeout(() => {
      this.statusMessage = '';
      this.render();
    }, 5000);
    this.render();
  }

  // --- data management ---

  updateContainer(container) {
    const existing = this.rows.get(container.id);
    this.rows.set(container.id, {
      ...container,
      pinned: this.pins.has(container.name),
      internalStatus: existing?.internalStatus || Status.UNKNOWN,
      actionStatus: existing?.actionStatus || null,
      serving: existing?.serving ?? null,
      flashTTL: existing?.flashTTL || 0,
      dockerStatus: container.status,
    });
    this._sort();
  }

  removeContainer(id) {
    const shortId = id.slice(0, 12);
    this.docker.stopStatsStream(id);
    this.rows.delete(shortId);
    this._sort();
    this.render();
  }

  updateInternalStatus(id, newStatus) {
    const row = this.rows.get(id);
    if (!row) return;
    if (row.internalStatus !== newStatus && row.internalStatus !== Status.UNKNOWN) {
      row.flashTTL = 3;
    }
    row.internalStatus = newStatus;
  }

  updateServing(id, serving) {
    const row = this.rows.get(id);
    if (row) row.serving = serving;
  }

  _sort() {
    this.sorted = [...this.rows.values()];
    const dir = this.sortAsc ? 1 : -1;
    const col = this.sortCol;
    const docker = this.docker;

    this.sorted.sort((a, b) => {
      if (a.pinned !== b.pinned) return a.pinned ? -1 : 1;
      const aRun = a.state === 'running' ? 0 : 1;
      const bRun = b.state === 'running' ? 0 : 1;
      if (aRun !== bRun) return aRun - bRun;

      let cmp = 0;
      switch (col) {
        case 'name':
          cmp = a.name.toLowerCase().localeCompare(b.name.toLowerCase());
          break;
        case 'state':
          cmp = a.state.localeCompare(b.state);
          break;
        case 'phase': {
          const pri = { ready: 0, compiling: 1, installing: 2, starting: 3, error: 4, running: 5, stopped: 6, unknown: 7 };
          cmp = (pri[a.internalStatus] ?? 9) - (pri[b.internalStatus] ?? 9);
          break;
        }
        case 'serving': {
          const as = a.serving === true ? 0 : a.serving === false ? 2 : 1;
          const bs = b.serving === true ? 0 : b.serving === false ? 2 : 1;
          cmp = as - bs;
          break;
        }
        case 'uptime':
          cmp = parseUptimeSeconds(a.dockerStatus) - parseUptimeSeconds(b.dockerStatus);
          break;
        case 'cpu': {
          const ac = docker.getLatestStats(a.fullId)?.cpuPercent || 0;
          const bc = docker.getLatestStats(b.fullId)?.cpuPercent || 0;
          cmp = ac - bc;
          break;
        }
        case 'mem': {
          const am = docker.getLatestStats(a.fullId)?.memUsage || 0;
          const bm = docker.getLatestStats(b.fullId)?.memUsage || 0;
          cmp = am - bm;
          break;
        }
        case 'memPct': {
          const ap = docker.getLatestStats(a.fullId)?.memPercent || 0;
          const bp = docker.getLatestStats(b.fullId)?.memPercent || 0;
          cmp = ap - bp;
          break;
        }
      }
      if (cmp !== 0) return cmp * dir;
      return a.name.toLowerCase().localeCompare(b.name.toLowerCase());
    });
  }

  _visible() {
    if (!this.filter) return this.sorted;
    const f = this.filter.toLowerCase();
    return this.sorted.filter(r => r.name.toLowerCase().includes(f));
  }

  _selected() {
    const visible = this._visible();
    return visible[this.cursor] || null;
  }

  // --- rendering ---

  render() {
    const visible = this._visible();
    const w = this.screen.width;
    const running = [...this.rows.values()].filter(r => r.state === 'running').length;

    if (this.cursor >= visible.length && visible.length > 0) {
      this.cursor = visible.length - 1;
    }

    this.titleBox.setContent(
      `{bold}{blue-fg} Docker Monitor ─── ${this.rows.size} containers (${running} running){/}`
    );

    const cols = getCols(w);
    this.headerBox.setContent(this._formatHeader(cols));

    let tableHeight = this.screen.height - 4;
    if (this.logView) {
      tableHeight = this.screen.height - this._logHeight() - 5;
      if (tableHeight < 3) tableHeight = 3;
    }
    this.listBox.height = tableHeight;

    const items = [];
    const listToCursor = [];
    let prevPinned = false;
    let hasPinned = false;
    for (let i = 0; i < visible.length; i++) {
      if (i === 0 && visible[i].pinned) hasPinned = true;
      if (hasPinned && prevPinned && !visible[i].pinned) {
        listToCursor.push(null);
        items.push(`{#666666-fg}${'─'.repeat(w)}{/}`);
      }
      prevPinned = visible[i].pinned;
      listToCursor.push(i);
      items.push(this._formatRow(visible[i], cols, i === this.cursor));
    }
    // Totals row
    listToCursor.push(null);
    items.push(`{#666666-fg}${'─'.repeat(w)}{/}`);
    listToCursor.push(null);
    items.push(this._formatTotals(cols));

    this._listToCursor = listToCursor;
    this.listBox.setItems(items);

    let listIdx = this.cursor;
    for (let li = 0; li < listToCursor.length; li++) {
      if (listToCursor[li] === this.cursor) { listIdx = li; break; }
    }
    this.listBox.select(listIdx);

    if (this.confirming) {
      this.helpBar.setContent(
        `{yellow-fg}{bold} ${this.confirming.action} ${this.confirming.name}? [y/n]{/}`
      );
    } else if (this.filtering) {
      this.helpBar.setContent(`{yellow-fg}{bold} Filter: ${this.filter}█{/}`);
    } else if (this.statusMessage) {
      this.helpBar.setContent(`{yellow-fg} ${this.statusMessage}{/}`);
    } else {
      this.helpBar.setContent(
        `{#666666-fg} ↑↓ navigate  r restart  s start/stop  l logs  i info  p pin  1-8 sort  / filter  ? help  q quit{/}`
      );
    }

    if (this.logView) {
      if (!this.logBox) {
        this.logBox = blessed.box({
          bottom: 1, left: 0, width: '100%',
          height: this._logHeight() + 2,
          tags: true,
          style: { fg: 'white' },
          scrollable: true,
        });
        this.screen.append(this.logBox);
      }
      this.logBox.height = this._logHeight() + 2;
      const follow = this.logView.follow ? 'follow' : 'paused';
      const meta = this.logView.showMeta ? 'meta:on' : 'meta:off';
      const logH = this._logHeight();
      const start = this.logView.scroll;
      const end = Math.min(start + logH, this.logView.lines.length);
      const logLines = [];
      logLines.push(`{#666666-fg}─── Logs: ${this.logView.name} ─── ${follow} ─── ${meta} ${'─'.repeat(Math.max(0, w - 38 - this.logView.name.length))}{/}`);
      for (let i = start; i < end; i++) {
        const entry = this.logView.lines[i];
        if (!entry) { logLines.push(''); continue; }
        let prefix = '';
        if (this.logView.showMeta) {
          const lineNo = String(i + 1).padStart(4);
          const ts = entry.timestamp ? `{#666666-fg}${lineNo} ${entry.timestamp}{/} ` : `{#666666-fg}${lineNo}{/} `;
          prefix = ts;
        }
        logLines.push(prefix + colorLogLine(entry.text || ''));
      }
      logLines.push(`{#666666-fg} ↑↓ scroll  PgUp/PgDn page  f follow  t timestamps  g/G top/bottom  Esc close{/}`);
      this.logBox.setContent(logLines.join('\n'));
    } else if (this.logBox) {
      this.screen.remove(this.logBox);
      this.logBox = null;
    }

    for (const row of this.rows.values()) {
      if (row.flashTTL > 0) row.flashTTL--;
    }

    this.screen.render();
  }

  _formatHeader(cols) {
    const arrow = (col) => {
      if (this.sortCol !== col) return ' ';
      return this.sortAsc ? '▲' : '▼';
    };

    const cells = [
      ('NAME' + arrow('name')).padEnd(cols.name),
      ('STATE' + arrow('state')).padEnd(cols.state),
      ('PHASE' + arrow('phase')).padEnd(cols.phase),
      ('SERVING' + arrow('serving')).padEnd(cols.serving),
      ('UPTIME' + arrow('uptime')).padEnd(cols.uptime),
      ('CPU%' + arrow('cpu')).padStart(cols.cpu),
      ('MEM' + arrow('mem')).padStart(cols.mem),
      ('MEM%' + arrow('memPct')).padStart(cols.memPct),
    ];
    let h = '  ' + cells.join('  ');
    if (cols.net) h += '    ' + 'NET I/O'.padEnd(cols.net);

    return `{bold}{white-fg}${h}{/}`;
  }

  _formatRow(row, cols, selected) {
    const cursor = selected ? '>' : ' ';
    const stopped = row.state !== 'running';

    // Determine displayed status — transitional action status takes priority
    const displayStatus = row.actionStatus || statusPlainText(row.internalStatus);

    const servStr = servingDisplay(row, isDevContainer(row.name));

    if (stopped && !row.actionStatus) {
      const pinPlain = row.pinned ? '★' : ' ';
      const nameStr = trunc(row.name, cols.name).padEnd(cols.name);
      const stateStr = row.state.padEnd(cols.state);
      const statusStr = displayStatus.padEnd(cols.phase);
      const servPadded = servStr.plain.padEnd(cols.serving);
      const uptimeStr = shortUptime(row.dockerStatus).padEnd(cols.uptime);
      const cpuStr = '-'.padStart(cols.cpu);
      const memStr = '-'.padStart(cols.mem);
      const memPctStr = '-'.padStart(cols.memPct);
      let line = `${cursor}${pinPlain}${nameStr}  ${stateStr}  ${statusStr}  ${servPadded}  ${uptimeStr}  ${cpuStr}  ${memStr}  ${memPctStr}`;
      if (cols.net) line += `    -`;
      return `{#666666-fg}${line}{/}`;
    }

    const pin = row.pinned ? '{yellow-fg}★{/}' : ' ';
    const nameStr = trunc(row.name, cols.name).padEnd(cols.name);
    const stateStr = stateColorize(row.state, row.state.padEnd(cols.state));
    const statusPadded = displayStatus.padEnd(cols.phase);
    const servColored = servStr.colored(cols.serving);
    const uptimeStr = shortUptime(row.dockerStatus).padEnd(cols.uptime);

    let statusColored;
    if (row.actionStatus) {
      statusColored = `{cyan-fg}{bold}${statusPadded}{/}`;
    } else {
      statusColored = statusColorize(row.internalStatus, statusPadded);
    }

    const stats = this.docker.getLatestStats(row.fullId);
    let cpuStr, memStr, memPctStr, netStr;
    if (stats) {
      cpuStr = (stats.cpuPercent.toFixed(1) + '%').padStart(cols.cpu);
      memStr = fmtBytes(stats.memUsage).padStart(cols.mem);
      memPctStr = (stats.memPercent.toFixed(1) + '%').padStart(cols.memPct);
      netStr = `${fmtBytes(stats.netRx)} / ${fmtBytes(stats.netTx)}`;
    } else {
      cpuStr = '-'.padStart(cols.cpu);
      memStr = '-'.padStart(cols.mem);
      memPctStr = '-'.padStart(cols.memPct);
      netStr = '-';
    }

    let line = `${cursor}${pin}${nameStr}  ${stateStr}  ${statusColored}  ${servColored}  ${uptimeStr}  ${cpuStr}  ${memStr}  ${memPctStr}`;
    if (cols.net) line += `    ${netStr}`;

    if (row.flashTTL > 0) line = `{inverse}${line}{/inverse}`;

    return line;
  }

  _formatTotals(cols) {
    let totalCpu = 0;
    let totalMem = 0;
    let hostMemLimit = 0;

    for (const row of this.rows.values()) {
      if (row.state !== 'running') continue;
      const stats = this.docker.getLatestStats(row.fullId);
      if (!stats) continue;
      totalCpu += stats.cpuPercent;
      totalMem += stats.memUsage;
      // All containers share the same host memory limit — use the first one
      if (!hostMemLimit && stats.memLimit > 0) hostMemLimit = stats.memLimit;
    }

    const totalMemPct = hostMemLimit > 0 ? (totalMem / hostMemLimit) * 100 : 0;

    const label = 'TOTAL'.padEnd(cols.name);
    const stateStr = ''.padEnd(cols.state);
    const statusStr = ''.padEnd(cols.phase);
    const servStr = ''.padEnd(cols.serving);
    const uptimeStr = ''.padEnd(cols.uptime);
    const cpuStr = (totalCpu.toFixed(1) + '%').padStart(cols.cpu);
    const memStr = fmtBytes(totalMem).padStart(cols.mem);
    const memPctStr = (totalMemPct.toFixed(1) + '%').padStart(cols.memPct);

    let line = `  ${label}  ${stateStr}  ${statusStr}  ${servStr}  ${uptimeStr}  ${cpuStr}  ${memStr}  ${memPctStr}`;
    if (cols.net) line += `    `;
    return `{bold}{white-fg}${line}{/}`;
  }
}

// --- formatting helpers ---

function getCols(w) {
  if (w >= 130) return { name: 28, state: 9, phase: 12, serving: 9, uptime: 10, cpu: 6, mem: 8, memPct: 6, net: 16 };
  if (w >= 110) return { name: 24, state: 9, phase: 12, serving: 9, uptime: 10, cpu: 6, mem: 8, memPct: 5, net: 15 };
  if (w >= 95)  return { name: 22, state: 8, phase: 11, serving: 9, uptime: 9, cpu: 6, mem: 7, memPct: 5, net: 0 };
  if (w >= 80)  return { name: 20, state: 8, phase: 10, serving: 9, uptime: 8, cpu: 6, mem: 7, memPct: 5, net: 0 };
  return { name: 16, state: 8, phase: 10, serving: 9, uptime: 8, cpu: 6, mem: 7, memPct: 5, net: 0 };
}

function getColPositions(cols) {
  let x = 2;
  const positions = [];
  for (const key of ['name', 'state', 'phase', 'serving', 'uptime', 'cpu', 'mem', 'memPct', 'net']) {
    if (key === 'net' && !cols.net) continue;
    positions.push({ col: key, start: x });
    x += (cols[key] || 0) + 2;
  }
  return positions;
}

function statusPlainText(s) {
  switch (s) {
    case Status.READY:      return 'ready';
    case Status.COMPILING:  return 'compiling';
    case Status.INSTALLING: return 'installing';
    case Status.STARTING:   return 'starting';
    case Status.ERROR:      return 'error';
    case Status.RUNNING:    return 'running';
    case Status.STOPPED:    return 'stopped';
    default:                return '···';
  }
}

function statusColorize(s, paddedText) {
  switch (s) {
    case Status.READY:      return `{green-fg}{bold}${paddedText}{/}`;
    case Status.COMPILING:  return `{yellow-fg}{bold}${paddedText}{/}`;
    case Status.INSTALLING: return `{yellow-fg}${paddedText}{/}`;
    case Status.STARTING:   return `{cyan-fg}${paddedText}{/}`;
    case Status.ERROR:      return `{red-fg}{bold}${paddedText}{/}`;
    case Status.RUNNING:    return `{#5faf5f-fg}${paddedText}{/}`;
    case Status.STOPPED:    return `{red-fg}${paddedText}{/}`;
    default:                return `{#666666-fg}${paddedText}{/}`;
  }
}

function stateColorize(state, paddedText) {
  switch (state) {
    case 'running':  return `{green-fg}${paddedText}{/}`;
    case 'exited':   return `{red-fg}${paddedText}{/}`;
    case 'created':  return `{yellow-fg}${paddedText}{/}`;
    case 'paused':   return `{yellow-fg}${paddedText}{/}`;
    default:         return `{#666666-fg}${paddedText}{/}`;
  }
}

// Returns { plain, colored(width) } for the BUILT column.
// Answers: "can the browser fetch the built bundle from this container?"
function servingDisplay(row, isDevContainer) {
  if (!isDevContainer) return { plain: '-', colored: (w) => '-'.padEnd(w) };
  if (row.state !== 'running') return { plain: '-', colored: (w) => '-'.padEnd(w) };
  if (row.serving === true) return { plain: 'yes', colored: (w) => `{green-fg}{bold}${'yes'.padEnd(w)}{/}` };
  if (row.serving === false) return { plain: 'no', colored: (w) => `{red-fg}${'no'.padEnd(w)}{/}` };
  return { plain: '···', colored: (w) => `{#666666-fg}${'···'.padEnd(w)}{/}` };
}

function colorLogLine(line) {
  const lower = line.toLowerCase();
  if (lower.includes('error') || lower.includes('failed')) return `{red-fg}${esc(line)}{/}`;
  if (lower.includes('warn')) return `{yellow-fg}${esc(line)}{/}`;
  if (lower.includes('compiled successfully') || lower.includes('rspack compiled')) return `{green-fg}${esc(line)}{/}`;
  return esc(line);
}

function esc(s) {
  return s.replace(/\{/g, '\\{').replace(/\}/g, '\\}');
}

function parseUptimeSeconds(dockerStatus) {
  const s = (dockerStatus || '').toLowerCase();
  if (!s.startsWith('up ')) return 0;
  let up = s.slice(3);
  const paren = up.indexOf(' (');
  if (paren >= 0) up = up.slice(0, paren);
  const m = up.match(/(\d+)\s*(second|minute|hour|day|week|month|year)/);
  if (m) {
    const n = parseInt(m[1]);
    const unit = m[2];
    const multipliers = { second: 1, minute: 60, hour: 3600, day: 86400, week: 604800, month: 2592000, year: 31536000 };
    return n * (multipliers[unit] || 0);
  }
  if (up.includes('minute')) return 60;
  return 0;
}

function shortUptime(dockerStatus) {
  const s = (dockerStatus || '').toLowerCase();
  if (s.startsWith('up ')) {
    let up = s.slice(3);
    const paren = up.indexOf(' (');
    if (paren >= 0) up = up.slice(0, paren);
    if (up.startsWith('about a minute') || up.startsWith('about an minute')) return '~1 min';
    up = up.replace(/\bminutes?\b/g, 'min');
    return up;
  }
  return '-';
}

function fmtBytes(b) {
  if (b >= 1 << 30) return (b / (1 << 30)).toFixed(1) + 'G';
  if (b >= 1 << 20) return Math.round(b / (1 << 20)) + 'M';
  if (b >= 1 << 10) return Math.round(b / (1 << 10)) + 'K';
  return b + 'B';
}

function fmtBytesLong(b) {
  if (b >= 1 << 30) return (b / (1 << 30)).toFixed(1) + ' GB';
  if (b >= 1 << 20) return (b / (1 << 20)).toFixed(1) + ' MB';
  if (b >= 1 << 10) return (b / (1 << 10)).toFixed(1) + ' KB';
  return b + ' B';
}

function trunc(s, n) {
  return s.length > n ? s.slice(0, n - 1) + '…' : s;
}
