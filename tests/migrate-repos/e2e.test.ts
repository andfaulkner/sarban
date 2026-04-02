import { describe, it, expect, beforeAll } from 'vitest';
import { buildImage, dockerExec, dockerAvailable, runMigration } from './helpers/docker.js';

const DOCKER_AVAILABLE = dockerAvailable();
const HAS_API_KEY = !!process.env.ANTHROPIC_API_KEY;

const HOME = '/home/testuser';
const OLD_REPOS = `${HOME}/projects/old-repos`;
const WORKSPACE = `${HOME}/projects/cloudbeds`;
const REPOS_DIR = `${WORKSPACE}/repos`;
const CLAUDE_DIR = `${HOME}/.claude`;

describe.skipIf(!DOCKER_AVAILABLE || !HAS_API_KEY)(
  'migrate-repos E2E test (real Claude CLI)',
  () => {
    beforeAll(() => {
      buildImage();
    }, 300_000);

    it('preserves Claude session context through migration', async () => {
      const TEST_UUID = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
      const REPO_NAME = `e2e-test-${TEST_UUID}`;

      // ── Step 1: Create a test repo at the old location ───────────────
      await dockerExec(`
        mkdir -p ${OLD_REPOS}/${REPO_NAME}
        cd ${OLD_REPOS}/${REPO_NAME}
        git init
        echo "test file" > file.txt
        git add -A
        git commit -m "init"
      `, { env: { ANTHROPIC_API_KEY: process.env.ANTHROPIC_API_KEY! } });

      // ── Step 2: Create a Claude session with a unique marker ─────────
      const sessionResult = await dockerExec(`
        cd ${OLD_REPOS}/${REPO_NAME}
        claude -p "Remember this exact test marker string: ${TEST_UUID}. Repeat it back to me exactly." \
          --output-format json --model haiku --bare \
          --dangerously-skip-permissions 2>/dev/null
      `, { env: { ANTHROPIC_API_KEY: process.env.ANTHROPIC_API_KEY! } });

      // Extract session_id from JSON output
      let sessionId: string;
      try {
        const parsed = JSON.parse(sessionResult.stdout);
        sessionId = parsed.session_id;
      } catch {
        // JSON might be on the last non-empty line
        const lines = sessionResult.stdout.trim().split('\n');
        const lastLine = lines[lines.length - 1];
        const parsed = JSON.parse(lastLine);
        sessionId = parsed.session_id;
      }

      expect(sessionId).toBeTruthy();

      // Verify session files were created at old path
      const oldClaudeDir = `-home-testuser-projects-old-repos-${REPO_NAME}`
        .replace(/\//g, '-');
      const sessionCheck = await dockerExec(
        `ls ${CLAUDE_DIR}/projects/ | grep "${REPO_NAME}" || echo "NOT_FOUND"`,
        { env: { ANTHROPIC_API_KEY: process.env.ANTHROPIC_API_KEY! } },
      );
      expect(sessionCheck.stdout).not.toContain('NOT_FOUND');

      // ── Step 3: Run migration ────────────────────────────────────────
      const migration = await runMigration(`${OLD_REPOS}`, {
        env: { ANTHROPIC_API_KEY: process.env.ANTHROPIC_API_KEY! },
      });

      // ── Step 4: Verify repo moved ────────────────────────────────────
      const repoExists = await dockerExec(
        `test -d ${REPOS_DIR}/${REPO_NAME} && echo "EXISTS" || echo "MISSING"`,
        { env: { ANTHROPIC_API_KEY: process.env.ANTHROPIC_API_KEY! } },
      );
      expect(repoExists.stdout.trim()).toBe('EXISTS');

      // Verify removed from source
      const sourceGone = await dockerExec(
        `test -d ${OLD_REPOS}/${REPO_NAME} && echo "EXISTS" || echo "GONE"`,
        { env: { ANTHROPIC_API_KEY: process.env.ANTHROPIC_API_KEY! } },
      );
      expect(sourceGone.stdout.trim()).toBe('GONE');

      // ── Step 5: Verify Claude project dir was renamed ────────────────
      const projectDirs = await dockerExec(
        `ls ${CLAUDE_DIR}/projects/ | grep "${REPO_NAME}"`,
        { env: { ANTHROPIC_API_KEY: process.env.ANTHROPIC_API_KEY! } },
      );
      expect(projectDirs.stdout).toContain('cloudbeds-repos');

      // ── Step 6: Resume session from new location ─────────────────────
      const resumeResult = await dockerExec(`
        cd ${REPOS_DIR}/${REPO_NAME}
        claude -p "What was the test marker string I asked you to remember? Reply with just the marker." \
          --resume ${sessionId} --output-format json --model haiku --bare \
          --dangerously-skip-permissions 2>/dev/null
      `, { env: { ANTHROPIC_API_KEY: process.env.ANTHROPIC_API_KEY! } });

      // The response should contain our UUID
      expect(resumeResult.stdout).toContain(TEST_UUID);

      // ── Step 7: Cleanup ──────────────────────────────────────────────
      // Remove the test repo
      await dockerExec(`rm -rf ${REPOS_DIR}/${REPO_NAME}`);

      // Remove Claude project entries
      await dockerExec(`
        rm -rf ${CLAUDE_DIR}/projects/*${REPO_NAME}*
        grep -v "${REPO_NAME}" ${CLAUDE_DIR}/history.jsonl > ${CLAUDE_DIR}/history.jsonl.tmp || true
        mv ${CLAUDE_DIR}/history.jsonl.tmp ${CLAUDE_DIR}/history.jsonl
      `);
    }, 600_000); // 10 minute timeout for E2E
  },
);
