const ANSI_RE = /\x1b\[[0-9;]*[a-zA-Z]/g;

export const Status = {
  UNKNOWN: 'unknown',
  STOPPED: 'stopped',
  RUNNING: 'running',    // non-dev container, running normally
  STARTING: 'starting',  // container just started, not yet installing/building
  INSTALLING: 'installing',
  COMPILING: 'compiling',
  READY: 'ready',        // build done AND serving confirmed (or non-MFE)
  ERROR: 'error',
};

// Dev-server containers are the ones whose names start with a prefix listed in
// SB_DOCKER_DEV_PREFIXES (comma-separated, e.g. "web-,ui-"). Empty: none.
function devPrefixes() {
  return (process.env.SB_DOCKER_DEV_PREFIXES || '')
    .split(',').map((p) => p.trim()).filter(Boolean);
}

export function isMFE(name) {
  return devPrefixes().some((p) => name.startsWith(p)) &&
    !name.endsWith('-1');
}

// Detect the lifecycle phase of a container.
// For MFE containers, uses log patterns as the primary signal with serving
// status as ground truth for "ready" — you're not ready unless you're serving.
export function detectStatus(containerState, containerName, logs, stats, uptimeSeconds, serving) {
  if (containerState !== 'running') return Status.STOPPED;
  if (!isMFE(containerName)) return Status.RUNNING;

  // If the HTTP probe confirms the dev server is responding, it's ready — period.
  if (serving === true) return Status.READY;

  // Log-based detection for in-progress states
  if (logs) {
    const logStatus = detectFromLogs(logs);

    // If logs say "ready" but serving says no (or unknown), the server isn't
    // actually usable yet — call it "starting" (compiled but not yet serving)
    if (logStatus === Status.READY) {
      if (serving === false) return Status.STARTING;
      // serving === null means check hasn't run yet — trust logs cautiously
      return Status.READY;
    }

    if (logStatus !== Status.RUNNING) return logStatus;
  }

  // Heuristic based on how long the container has been running
  if (uptimeSeconds != null) {
    if (uptimeSeconds < 15) return Status.STARTING;
    if (uptimeSeconds < 90) return Status.INSTALLING;
    if (uptimeSeconds < 300) return Status.COMPILING;
  }

  return Status.STARTING;
}

function detectFromLogs(logs) {
  const lines = logs.split('\n');

  for (let i = lines.length - 1; i >= 0; i--) {
    const line = lines[i].replace(ANSI_RE, '').toLowerCase();

    // Ready signals
    if (line.includes('compiled successfully') ||
        line.includes('rspack compiled successfully') ||
        line.includes('rspack compiled with') ||
        line.includes('webpack compiled') ||
        (line.trimStart().startsWith('ready') && line.includes('built in')) ||
        line.includes('listening at ') ||
        line.includes('listening on ') ||
        (line.includes('modulefederationtypesplugin') && line.includes('types compiled'))) {
      return Status.READY;
    }

    // Error signals
    if ((line.includes('error:') ||
         line.includes('cannot find module') ||
         line.includes('module not found') ||
         line.includes('failed to compile') ||
         line.includes('module build failed')) &&
        !line.includes('[browser]') &&
        !line.includes('script error') &&
        !line.includes('console.error')) {
      if (!hasSuccessAfter(lines, i)) return Status.ERROR;
    }

    // Compiling signals
    if (line.includes('compiling...') ||
        line.includes('wait until bundle finished') ||
        line.includes('building...') ||
        (line.trimStart().startsWith('start') && line.includes('build started'))) {
      return Status.COMPILING;
    }

    // Installing signals
    if ((line.includes('npm warn') && !line.includes('deprecated')) ||
        (line.includes('added') && line.includes('packages')) ||
        line.includes('npm install') ||
        line.includes('installing dependencies')) {
      return Status.INSTALLING;
    }
  }

  return Status.RUNNING;
}

function hasSuccessAfter(lines, fromIndex) {
  for (let i = fromIndex + 1; i < lines.length; i++) {
    const line = lines[i].replace(ANSI_RE, '').toLowerCase();
    if (line.includes('compiled successfully') ||
        line.includes('rspack compiled') ||
        line.includes('webpack compiled') ||
        line.includes('listening at') ||
        line.includes('listening on')) {
      return true;
    }
  }
  return false;
}

// Optional dependency graph: { "<container>": ["<container that depends on it>", ...] }.
// Set SB_DOCKER_DEP_GRAPH to a JSON object to enable it; default is empty.
function loadDepGraph() {
  try {
    const parsed = JSON.parse(process.env.SB_DOCKER_DEP_GRAPH || '{}');
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
  } catch {
    return {};
  }
}

export const depGraph = loadDepGraph();

export function getDependencies(name) {
  const dependsOn = [];
  const dependedBy = [];
  for (const [parent, children] of Object.entries(depGraph)) {
    if (parent === name) dependedBy.push(...children);
    if (children.includes(name)) dependsOn.push(parent);
  }
  return { dependsOn, dependedBy };
}
