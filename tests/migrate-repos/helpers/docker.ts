import { execaSync, execa } from 'execa';
import { existsSync } from 'fs';
import { join } from 'path';
import { homedir } from 'os';

const DOCKER_DIR = join(__dirname, '..', 'docker');
const IMAGE_NAME = 'cb-migrate-test';

/** Build the Docker test image (cached) */
export function buildImage(): void {
  execaSync('docker', ['build', '-t', IMAGE_NAME, '.'], {
    cwd: DOCKER_DIR,
    stdio: 'pipe',
  });
}

/** Check if Docker is available, attempting to start the runtime if needed */
export function dockerAvailable(): boolean {
  ensureDockerHost();
  try {
    execaSync('docker', ['info'], { stdio: 'pipe' });
    return true;
  } catch {
    // Docker daemon isn't responding — try to start it
    return tryStartDocker();
  }
}

/**
 * Set DOCKER_HOST if not already set and a Colima socket exists.
 * Colima doesn't use the default /var/run/docker.sock path.
 */
function ensureDockerHost(): void {
  if (process.env.DOCKER_HOST) return;
  const colimaSocket = join(homedir(), '.colima', 'default', 'docker.sock');
  if (existsSync(colimaSocket)) {
    process.env.DOCKER_HOST = `unix://${colimaSocket}`;
  }
}

/** Attempt to start a Docker runtime (Colima, Docker Desktop, or Podman) */
function tryStartDocker(): boolean {
  const runtimes: Array<{
    name: string;
    check: () => boolean;
    start: () => void;
    postStart?: () => void;
    async?: boolean;
  }> = [
    {
      name: 'colima',
      check: () => commandExists('colima'),
      start: () => execaSync('colima', ['start'], { stdio: 'pipe', timeout: 120_000 }),
      postStart: () => ensureDockerHost(),
    },
    {
      name: 'Docker Desktop',
      check: () => existsSync('/Applications/Docker.app'),
      start: () => execaSync('open', ['-a', 'Docker'], { stdio: 'pipe' }),
      async: true,
    },
    {
      name: 'podman',
      check: () => commandExists('podman'),
      start: () => execaSync('podman', ['machine', 'start'], { stdio: 'pipe', timeout: 120_000 }),
    },
  ];

  for (const rt of runtimes) {
    if (!rt.check()) continue;

    console.log(`Docker not running. Starting ${rt.name}...`);
    try {
      rt.start();
    } catch {
      continue;
    }

    rt.postStart?.();

    // Async runtimes (Docker Desktop) need polling
    if (rt.async) {
      if (!waitForDocker(60_000)) continue;
    }

    try {
      execaSync('docker', ['info'], { stdio: 'pipe' });
      console.log('Docker is now available.');
      return true;
    } catch {
      continue;
    }
  }

  return false;
}

function commandExists(name: string): boolean {
  try {
    execaSync('which', [name], { stdio: 'pipe' });
    return true;
  } catch {
    return false;
  }
}

/** Poll until `docker info` succeeds or timeout is reached */
function waitForDocker(timeoutMs: number): boolean {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      execaSync('docker', ['info'], { stdio: 'pipe' });
      return true;
    } catch {
      execaSync('sleep', ['2']);
    }
  }
  return false;
}

/**
 * Run a complete test inside a single Docker container:
 * 1. Pipe source input to the migration script
 * 2. Run assertion commands
 * 3. Return combined output
 *
 * The `assertionScript` runs AFTER the migration completes, in the same container.
 */
export async function runMigrationAndAssert(
  sourceInput: string,
  assertionScript: string,
  options?: {
    env?: Record<string, string>;
    setupScript?: string;
  },
): Promise<{ stdout: string; stderr: string; exitCode: number }> {
  // Build a single script that:
  // 1. Optionally runs extra setup
  // 2. Runs migration with piped input
  // 3. Runs assertions and captures output
  const script = `
set -e
${options?.setupScript ?? ''}

# Run migration with --source and --yes flags (non-interactive)
/home/testuser/projects/cloudbeds/scripts/migrate-repos.sh --source "${sourceInput}" --yes 2>&1 || true

# Separator
echo "===ASSERTIONS==="

# Run assertion commands
${assertionScript}
`;

  const args = [
    'run', '--rm',
    '-w', '/home/testuser/projects/cloudbeds',
  ];

  if (options?.env) {
    for (const [key, value] of Object.entries(options.env)) {
      args.push('-e', `${key}=${value}`);
    }
  }

  args.push(IMAGE_NAME, 'bash', '-c', script);

  try {
    const result = await execa('docker', args, { timeout: 120_000 });
    // Extract only the assertion output (after the separator)
    const parts = result.stdout.split('===ASSERTIONS===');
    const assertionOutput = parts.length > 1 ? parts[1].trim() : result.stdout;
    return { stdout: assertionOutput, stderr: result.stderr, exitCode: 0 };
  } catch (error: any) {
    const stdout = error.stdout ?? '';
    const parts = stdout.split('===ASSERTIONS===');
    const assertionOutput = parts.length > 1 ? parts[1].trim() : stdout;
    return {
      stdout: assertionOutput,
      stderr: error.stderr ?? '',
      exitCode: error.exitCode ?? 1,
    };
  }
}

/**
 * Run a command in a fresh (unmigrated) container. Useful for setup verification.
 */
export async function dockerExec(
  script: string,
  options?: {
    env?: Record<string, string>;
  },
): Promise<{ stdout: string; stderr: string; exitCode: number }> {
  const args = [
    'run', '--rm',
    '-w', '/home/testuser/projects/cloudbeds',
  ];

  if (options?.env) {
    for (const [key, value] of Object.entries(options.env)) {
      args.push('-e', `${key}=${value}`);
    }
  }

  args.push(IMAGE_NAME, 'bash', '-c', script);

  try {
    const result = await execa('docker', args, { timeout: 120_000 });
    return { stdout: result.stdout, stderr: result.stderr, exitCode: 0 };
  } catch (error: any) {
    return {
      stdout: error.stdout ?? '',
      stderr: error.stderr ?? '',
      exitCode: error.exitCode ?? 1,
    };
  }
}
