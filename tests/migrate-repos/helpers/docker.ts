import { execaSync, execa } from 'execa';
import { join } from 'path';

const DOCKER_DIR = join(__dirname, '..', 'docker');
const IMAGE_NAME = 'cb-migrate-test';

/** Build the Docker test image (cached) */
export function buildImage(): void {
  execaSync('docker', ['build', '-t', IMAGE_NAME, '.'], {
    cwd: DOCKER_DIR,
    stdio: 'pipe',
  });
}

/** Check if Docker is available */
export function dockerAvailable(): boolean {
  try {
    execaSync('docker', ['info'], { stdio: 'pipe' });
    return true;
  } catch {
    return false;
  }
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
/home/testuser/projects/cloudbeds/.claude/migrate-repos.sh --source "${sourceInput}" --yes 2>&1 || true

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
