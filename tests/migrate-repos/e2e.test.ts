import { describe, it, expect, afterAll } from 'vitest';
import { execaSync, execa } from 'execa';
import {
  mkdtempSync, mkdirSync, rmSync, existsSync,
  readdirSync, readFileSync, writeFileSync,
} from 'fs';
import { join } from 'path';
import { tmpdir, homedir } from 'os';

// ── Prerequisites ────────────────────────────────────────────────────────────

const HAS_CLAUDE_CLI = (() => {
  try {
    const result = execaSync('claude', ['auth', 'status'], { stdio: 'pipe' });
    return result.stdout.includes('"loggedIn": true');
  } catch {
    return false;
  }
})();

// Inside a Claude Code session a spawned `claude -p` cannot authenticate
// (keychain credentials aren't available to the child) even though
// `claude auth status` reports logged in — run this e2e from a real terminal.
const IS_NESTED_CLAUDE_SESSION = Boolean(process.env.CLAUDECODE);

// ── Paths ────────────────────────────────────────────────────────────────────
//
// Everything lives under a UUID-tagged temp dir except Claude session data,
// which must live in the real ~/.claude/ for the CLI to find it.
//
// MIGRATE_HOME → temp dir     (shell configs, backups — fully isolated)
// MIGRATE_CLAUDE_DIR → real   (session data — only UUID-tagged entries touched)
// MIGRATE_WORKSPACE → temp dir (workspace with repos/)
// MIGRATE_BACKUP_DIR → temp dir

const TEST_UUID = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
const REPO_NAME = `e2e-test-${TEST_UUID}`;

const TEMP_ROOT = mkdtempSync(join(tmpdir(), 'cb-e2e-'));
const OLD_REPOS = join(TEMP_ROOT, 'old-repos');
const WORKSPACE = join(TEMP_ROOT, 'workspace');
const REPOS_DIR = join(WORKSPACE, 'repos');
const FAKE_HOME = join(TEMP_ROOT, 'fake-home');
const BACKUP_DIR = join(TEMP_ROOT, 'backups');

const REAL_CLAUDE_DIR = join(homedir(), '.claude');
const REAL_PROJECTS_DIR = join(REAL_CLAUDE_DIR, 'projects');

const SCRIPTS_DIR = join(__dirname, '..', '..', 'scripts');
const MIGRATE_SCRIPT = join(SCRIPTS_DIR, 'migrate-repos.sh');

// ── Cleanup ──────────────────────────────────────────────────────────────────
//
// Removes all temp files AND any Claude session entries created by this test.
// Every entry we touch contains REPO_NAME (which embeds the UUID), so there
// is zero chance of colliding with real user data.

function cleanup(): void {
  // 1. Remove the temp directory tree
  try {
    rmSync(TEMP_ROOT, { recursive: true, force: true });
  } catch { /* best effort */ }

  // 2. Remove Claude project dirs that contain our UUID-tagged repo name
  try {
    if (existsSync(REAL_PROJECTS_DIR)) {
      for (const entry of readdirSync(REAL_PROJECTS_DIR)) {
        if (entry.includes(REPO_NAME)) {
          rmSync(join(REAL_PROJECTS_DIR, entry), { recursive: true, force: true });
        }
      }
    }
  } catch { /* best effort */ }

  // 3. Remove our test's line from history.jsonl (if present)
  try {
    const historyPath = join(REAL_CLAUDE_DIR, 'history.jsonl');
    if (existsSync(historyPath)) {
      const content = readFileSync(historyPath, 'utf-8');
      if (content.includes(REPO_NAME)) {
        const filtered = content
          .split('\n')
          .filter(line => !line.includes(REPO_NAME))
          .join('\n');
        writeFileSync(historyPath, filtered);
      }
    }
  } catch { /* best effort */ }
}

// ── Test ─────────────────────────────────────────────────────────────────────

describe.skipIf(!HAS_CLAUDE_CLI || IS_NESTED_CLAUDE_SESSION)(
  'migrate-repos E2E test (host Claude CLI)',
  () => {
    afterAll(cleanup);

    it('preserves Claude session context through migration', async () => {
      // ── Step 1: Create directory structure ────────────────────────────
      mkdirSync(OLD_REPOS, { recursive: true });
      mkdirSync(REPOS_DIR, { recursive: true });
      mkdirSync(FAKE_HOME, { recursive: true });
      mkdirSync(BACKUP_DIR, { recursive: true });

      // ── Step 2: Create a test repo at the old location ────────────────
      const oldRepoPath = join(OLD_REPOS, REPO_NAME);
      execaSync('git', ['init', oldRepoPath], { stdio: 'pipe' });
      execaSync('git', ['-C', oldRepoPath, 'commit', '--allow-empty', '-m', 'init'], {
        stdio: 'pipe',
      });

      // ── Step 3: Create a Claude session with a unique marker ──────────
      const sessionResult = await execa('claude', [
        '-p',
        `Remember this exact test marker string: ${TEST_UUID}. Repeat it back to me exactly.`,
        '--output-format', 'json',
        '--model', 'haiku',
        '--bare',
        '--dangerously-skip-permissions',
      ], {
        cwd: oldRepoPath,
        timeout: 120_000,
      });

      // Extract session_id from JSON output
      let sessionId: string;
      try {
        sessionId = JSON.parse(sessionResult.stdout).session_id;
      } catch {
        // JSON might be on the last non-empty line
        const lines = sessionResult.stdout.trim().split('\n');
        sessionId = JSON.parse(lines[lines.length - 1]).session_id;
      }
      expect(sessionId).toBeTruthy();

      // Verify session files were created in ~/.claude/projects/
      const dirsBefore = readdirSync(REAL_PROJECTS_DIR).filter(d => d.includes(REPO_NAME));
      expect(dirsBefore.length).toBeGreaterThan(0);

      // ── Step 4: Run migration ─────────────────────────────────────────
      //
      // MIGRATE_HOME → temp dir so shell configs aren't touched
      // MIGRATE_CLAUDE_DIR → real ~/.claude/ so session data gets renamed
      // MIGRATE_WORKSPACE → temp workspace
      // MIGRATE_BACKUP_DIR → temp dir
      await execa('bash', [MIGRATE_SCRIPT, '--source', OLD_REPOS, '--yes'], {
        env: {
          ...process.env,
          MIGRATE_WORKSPACE: WORKSPACE,
          MIGRATE_HOME: FAKE_HOME,
          MIGRATE_CLAUDE_DIR: REAL_CLAUDE_DIR,
          MIGRATE_BACKUP_DIR: BACKUP_DIR,
        },
        timeout: 120_000,
      });

      // ── Step 5: Verify repo moved ─────────────────────────────────────
      expect(existsSync(join(REPOS_DIR, REPO_NAME))).toBe(true);
      expect(existsSync(oldRepoPath)).toBe(false);

      // ── Step 6: Verify Claude project dir was renamed ─────────────────
      const dirsAfter = readdirSync(REAL_PROJECTS_DIR).filter(d => d.includes(REPO_NAME));
      expect(dirsAfter.length).toBeGreaterThan(0);
      // The renamed dir should reference the new workspace path
      expect(dirsAfter.some(d => d.includes('workspace'))).toBe(true);

      // ── Step 7: Resume session from new location ──────────────────────
      const resumeResult = await execa('claude', [
        '-p',
        'What was the test marker string I asked you to remember? Reply with just the marker.',
        '--resume', sessionId,
        '--output-format', 'json',
        '--model', 'haiku',
        '--bare',
        '--dangerously-skip-permissions',
      ], {
        cwd: join(REPOS_DIR, REPO_NAME),
        timeout: 120_000,
      });

      // The resumed session should recall our UUID
      expect(resumeResult.stdout).toContain(TEST_UUID);
    }, 600_000);
  },
);
