import { DockerClient } from './docker.js';
import { detectStatus, isDevContainer } from './status.js';

export async function snapshot() {
  const docker = new DockerClient();
  await docker.assertReachable();
  const containers = await docker.listContainers();

  let running = 0, stopped = 0;
  for (const c of containers) {
    if (c.state === 'running') running++;
    else stopped++;
  }

  // Gather stats for running containers
  const statsMap = new Map();
  await Promise.all(containers.filter(c => c.state === 'running').map(async c => {
    try {
      const container = docker.docker.getContainer(c.fullId);
      const stream = await container.stats({ stream: false });
      statsMap.set(c.id, docker._parseStats(stream));
    } catch {}
  }));

  // Detect internal status for dev-server containers
  const statusMap = new Map();
  await Promise.all(containers.filter(c => c.state === 'running' && isDevContainer(c.name)).map(async c => {
    try {
      const logs = await docker.getLogs(c.fullId, 150);
      const stats = statsMap.get(c.id);
      const uptimeSeconds = parseUptimeSeconds(c.status);
      statusMap.set(c.id, detectStatus(c.state, c.name, logs, stats, uptimeSeconds));
    } catch {}
  }));

  console.log(`Docker Monitor — ${containers.length} containers (${running} running, ${stopped} stopped)\n`);
  console.log(
    'NAME'.padEnd(30) +
    'STATE'.padEnd(10) +
    'PHASE'.padEnd(12) +
    'UPTIME'.padEnd(12) +
    'CPU%'.padStart(6) +
    'MEM'.padStart(8) +
    'MEM%'.padStart(6) +
    '    NET I/O'
  );
  console.log('─'.repeat(96));

  // Sort: running first, then by name
  containers.sort((a, b) => {
    const ar = a.state === 'running' ? 0 : 1;
    const br = b.state === 'running' ? 0 : 1;
    if (ar !== br) return ar - br;
    return a.name.localeCompare(b.name);
  });

  for (const c of containers) {
    const status = statusMap.get(c.id) || (c.state === 'running' ? 'running' : 'stopped');
    const stats = statsMap.get(c.id);
    const uptime = shortUptime(c.status);

    let cpu = '-', mem = '-', memPct = '-', net = '-';
    if (stats) {
      cpu = stats.cpuPercent.toFixed(1) + '%';
      mem = Math.round(stats.memUsage / (1 << 20)) + 'M';
      memPct = stats.memPercent.toFixed(1) + '%';
      net = fmtBytes(stats.netRx) + '/' + fmtBytes(stats.netTx);
    }

    console.log(
      c.name.padEnd(30) +
      c.state.padEnd(10) +
      status.padEnd(12) +
      uptime.padEnd(12) +
      cpu.padStart(6) +
      mem.padStart(8) +
      memPct.padStart(6) +
      '    ' + net
    );
  }

  process.exit(0);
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
    const mult = { second: 1, minute: 60, hour: 3600, day: 86400, week: 604800, month: 2592000, year: 31536000 };
    return n * (mult[m[2]] || 0);
  }
  if (up.includes('minute')) return 60;
  return 0;
}

function shortUptime(s) {
  s = (s || '').toLowerCase();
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
