import Docker from 'dockerode';
import { existsSync } from 'fs';
import { homedir } from 'os';
import { join } from 'path';
import { execSync } from 'child_process';

function findSocket() {
  if (process.env.DOCKER_HOST) {
    return undefined; // let dockerode use DOCKER_HOST
  }

  try {
    const out = execSync('docker context inspect --format {{.Endpoints.docker.Host}}', {
      encoding: 'utf8', timeout: 3000,
    }).trim();
    if (out.startsWith('unix://')) return out.slice(7);
  } catch {}

  const candidates = [
    join(homedir(), '.colima/default/docker.sock'),
    join(homedir(), '.docker/run/docker.sock'),
    '/var/run/docker.sock',
  ];
  for (const s of candidates) {
    if (existsSync(s)) return s;
  }
  return '/var/run/docker.sock';
}

export class DockerClient {
  constructor() {
    const socketPath = findSocket();
    this.endpoint = socketPath || process.env.DOCKER_HOST;
    this.docker = socketPath
      ? new Docker({ socketPath })
      : new Docker();

    this.statsStreams = new Map();
    this.latestStats = new Map();
  }

  // Fail before the TUI takes over the terminal so the user sees why, not a blessed teardown.
  async assertReachable() {
    try {
      await this.docker.ping();
    } catch (err) {
      const cause = err.code ? `${err.code} ${this.endpoint}` : err.message;
      const hint = existsSync('/Applications/Docker.app')
        ? 'Start Docker Desktop (`open -a Docker`)'
        : 'Start your Docker runtime (Docker Desktop, Colima, OrbStack) or set DOCKER_HOST';
      throw new Error(`Docker daemon is not reachable (${cause}).\n${hint}, wait for it to come up, then re-run.`);
    }
  }

  async listContainers() {
    const raw = await this.docker.listContainers({ all: true });
    return raw.map(c => {
      const env = c.Labels || {};
      let devPort = null;
      // DEV_SERVER_PORT is in the image's env, not labels — we'll resolve it lazily
      return {
        id: c.Id.slice(0, 12),
        fullId: c.Id,
        name: (c.Names[0] || '').replace(/^\//, ''),
        image: c.Image,
        state: c.State,
        status: c.Status,
        created: c.Created,
        ports: (c.Ports || []).map(p => ({
          private: p.PrivatePort,
          public: p.PublicPort,
          type: p.Type,
        })),
      };
    });
  }

  async getContainerDevPort(containerId) {
    try {
      const container = this.docker.getContainer(containerId);
      const info = await container.inspect();
      const env = info.Config.Env || [];
      for (const e of env) {
        if (e.startsWith('DEV_SERVER_PORT=')) return parseInt(e.split('=')[1]);
      }
    } catch {}
    return null;
  }

  async checkServing(containerId, port) {
    try {
      const container = this.docker.getContainer(containerId);
      const exec = await container.exec({
        Cmd: ['node', '-e',
          `require('http').get('http://localhost:${port}/',{timeout:2000},r=>{process.exit(r.statusCode<500?0:1)}).on('error',()=>process.exit(1))`
        ],
        AttachStdout: true,
        AttachStderr: true,
      });
      const stream = await exec.start({});
      return new Promise((resolve) => {
        const timer = setTimeout(() => resolve(false), 4000);
        stream.on('end', async () => {
          clearTimeout(timer);
          try {
            const result = await exec.inspect();
            resolve(result.ExitCode === 0);
          } catch { resolve(false); }
        });
        stream.on('error', () => { clearTimeout(timer); resolve(false); });
        stream.resume();
      });
    } catch {
      return false;
    }
  }

  startStatsStream(containerId, onStats) {
    if (this.statsStreams.has(containerId)) return;

    const container = this.docker.getContainer(containerId);
    container.stats({ stream: true }, (err, stream) => {
      if (err || !stream) return;

      this.statsStreams.set(containerId, stream);
      let buffer = '';

      stream.on('data', chunk => {
        buffer += chunk.toString();
        const lines = buffer.split('\n');
        buffer = lines.pop();

        for (const line of lines) {
          if (!line.trim()) continue;
          try {
            const data = JSON.parse(line);
            const stats = this._parseStats(data);
            this.latestStats.set(containerId, stats);
            onStats(containerId, stats);
          } catch {}
        }
      });

      stream.on('error', () => this.stopStatsStream(containerId));
      stream.on('end', () => this.statsStreams.delete(containerId));
    });
  }

  stopStatsStream(containerId) {
    const stream = this.statsStreams.get(containerId);
    if (stream) {
      try { stream.destroy(); } catch {}
      this.statsStreams.delete(containerId);
    }
  }

  stopAllStatsStreams() {
    for (const [id] of this.statsStreams) {
      this.stopStatsStream(id);
    }
  }

  getLatestStats(containerId) {
    return this.latestStats.get(containerId) || null;
  }

  _parseStats(data) {
    const cpuDelta = data.cpu_stats.cpu_usage.total_usage - (data.precpu_stats.cpu_usage?.total_usage || 0);
    const sysDelta = data.cpu_stats.system_cpu_usage - (data.precpu_stats.system_cpu_usage || 0);
    const cpus = data.cpu_stats.online_cpus || 1;
    const cpuPercent = sysDelta > 0 && cpuDelta > 0
      ? (cpuDelta / sysDelta) * cpus * 100
      : 0;

    const memUsage = data.memory_stats.usage || 0;
    const memLimit = data.memory_stats.limit || 1;
    const memPercent = (memUsage / memLimit) * 100;

    let netRx = 0, netTx = 0;
    if (data.networks) {
      for (const iface of Object.values(data.networks)) {
        netRx += iface.rx_bytes || 0;
        netTx += iface.tx_bytes || 0;
      }
    }

    return {
      cpuPercent,
      memUsage,
      memLimit,
      memPercent,
      netRx,
      netTx,
      pids: data.pids_stats?.current || 0,
    };
  }

  async getLogs(containerId, tail = 30) {
    const container = this.docker.getContainer(containerId);
    const stream = await container.logs({
      stdout: true, stderr: true, tail, timestamps: false,
    });

    const buf = Buffer.isBuffer(stream) ? stream : Buffer.from(stream);
    return stripDockerHeaders(buf);
  }

  async getLogsWithTimestamps(containerId, tail = 200) {
    const container = this.docker.getContainer(containerId);
    const stream = await container.logs({
      stdout: true, stderr: true, tail, timestamps: true,
    });

    const buf = Buffer.isBuffer(stream) ? stream : Buffer.from(stream);
    const raw = stripDockerHeaders(buf);
    return raw.split('\n').map(line => {
      // Docker timestamp format: 2024-01-15T12:34:56.789012345Z <log text>
      const match = line.match(/^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})\.\d+Z\s?(.*)/);
      if (match) {
        const ts = match[1].replace('T', ' ');
        return { timestamp: ts, text: match[2] };
      }
      return { timestamp: null, text: line };
    });
  }

  async watchEvents(onEvent) {
    const stream = await this.docker.getEvents({
      filters: { type: ['container'] },
    });

    stream.on('data', chunk => {
      try {
        const event = JSON.parse(chunk.toString());
        onEvent(event);
      } catch {}
    });

    stream.on('error', () => {
      setTimeout(() => this.watchEvents(onEvent), 5000);
    });

    return stream;
  }

  async containerAction(action, containerId) {
    const container = this.docker.getContainer(containerId);
    switch (action) {
      case 'start': await container.start(); break;
      case 'stop': await container.stop({ t: 10 }); break;
      case 'restart': await container.restart({ t: 10 }); break;
    }
  }
}

function stripDockerHeaders(buf) {
  const lines = [];
  let i = 0;
  while (i + 8 <= buf.length) {
    const size = buf.readUInt32BE(i + 4);
    i += 8;
    if (i + size > buf.length) break;
    lines.push(buf.subarray(i, i + size).toString('utf8'));
    i += size;
  }
  if (lines.length === 0) return buf.toString('utf8');
  return lines.join('');
}
