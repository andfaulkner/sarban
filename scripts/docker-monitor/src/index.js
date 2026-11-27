import { DockerClient } from './docker.js';
import { UI } from './ui.js';
import { detectStatus, isDevContainer } from './status.js';

// Cache of DEV_SERVER_PORT per container ID
const portCache = new Map();

async function main() {
  const docker = new DockerClient();
  await docker.assertReachable();
  const ui = new UI(docker);

  const containers = await docker.listContainers();
  for (const c of containers) {
    ui.updateContainer(c);
  }

  for (const c of containers) {
    if (c.state === 'running') {
      docker.startStatsStream(c.fullId, () => ui.render());
    }
  }

  await detectAllStatuses(docker, ui, containers);
  await checkAllServing(docker, ui, containers);

  ui.render();

  docker.watchEvents(async (event) => {
    const action = event.Action;
    const id = event.Actor?.ID;
    if (!id) return;

    if (action === 'start' || action === 'die' || action === 'stop' ||
        action === 'destroy' || action === 'create' || action === 'restart') {
      try {
        const fresh = await docker.listContainers();
        const freshIds = new Set(fresh.map(c => c.id));

        for (const [existingId] of ui.rows) {
          if (!freshIds.has(existingId)) {
            ui.removeContainer(existingId);
          }
        }

        for (const c of fresh) {
          ui.updateContainer(c);
          if (c.state === 'running') {
            docker.startStatsStream(c.fullId, () => ui.render());
          } else {
            docker.stopStatsStream(c.fullId);
          }
        }

        await detectAllStatuses(docker, ui, fresh);
        await checkAllServing(docker, ui, fresh);
        ui.render();
      } catch {}
    }
  });

  // Status detection every 5s
  setInterval(async () => {
    const containers = [...ui.rows.values()];
    await detectAllStatuses(docker, ui, containers);
    ui.render();
  }, 5000);

  // Serving health check every 10s
  setInterval(async () => {
    const containers = [...ui.rows.values()];
    await checkAllServing(docker, ui, containers);
    ui.render();
  }, 10000);

  // Full refresh safety net every 15s
  setInterval(async () => {
    try {
      const fresh = await docker.listContainers();
      for (const c of fresh) {
        ui.updateContainer(c);
        if (c.state === 'running') {
          docker.startStatsStream(c.fullId, () => ui.render());
        }
      }
      ui.render();
    } catch {}
  }, 15000);
}

async function detectAllStatuses(docker, ui, containers) {
  const promises = containers
    .filter(c => c.state === 'running' && isDevContainer(c.name))
    .map(async (c) => {
      try {
        const id = c.fullId || c.id;
        const logs = await docker.getLogs(id, 150);
        const stats = docker.getLatestStats(id);
        const uptimeSeconds = parseUptimeSecondsFromStatus(c.status || c.dockerStatus);
        const row = ui.rows.get(c.id);
        const serving = row?.serving ?? null;
        const status = detectStatus(c.state, c.name, logs, stats, uptimeSeconds, serving);
        ui.updateInternalStatus(c.id, status);
      } catch {}
    });
  await Promise.all(promises);
}

async function checkAllServing(docker, ui, containers) {
  const promises = containers
    .filter(c => c.state === 'running' && isDevContainer(c.name))
    .map(async (c) => {
      try {
        const id = c.fullId || c.id;
        let port = portCache.get(id);
        if (!port) {
          port = await docker.getContainerDevPort(id);
          if (port) portCache.set(id, port);
        }
        if (!port) return;

        const serving = await docker.checkServing(id, port);
        ui.updateServing(c.id, serving);
      } catch {}
    });
  await Promise.all(promises);
}

function parseUptimeSecondsFromStatus(dockerStatus) {
  const s = (dockerStatus || '').toLowerCase();
  if (!s.startsWith('up ')) return 0;
  let up = s.slice(3);
  const paren = up.indexOf(' (');
  if (paren >= 0) up = up.slice(0, paren);
  const m = up.match(/(\d+)\s*(second|minute|hour|day|week|month|year)/);
  if (m) {
    const n = parseInt(m[1]);
    const multipliers = { second: 1, minute: 60, hour: 3600, day: 86400, week: 604800, month: 2592000, year: 31536000 };
    return n * (multipliers[m[2]] || 0);
  }
  if (up.includes('minute')) return 60;
  return 0;
}

main().catch(err => {
  console.error('Failed to start Docker Monitor:', err.message);
  process.exit(1);
});
