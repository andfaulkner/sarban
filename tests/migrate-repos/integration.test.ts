import { describe, it, expect, beforeAll } from 'vitest';
import { buildImage, dockerAvailable, runMigrationAndAssert } from './helpers/docker.js';

const DOCKER_AVAILABLE = dockerAvailable();
const HOME = '/home/testuser';
const OLD_REPOS = `${HOME}/projects/old-repos`;
const WORKSPACE = `${HOME}/projects/cloudbeds`;
const REPOS_DIR = `${WORKSPACE}/repos`;
const CLAUDE_DIR = `${HOME}/.claude`;

describe.skipIf(!DOCKER_AVAILABLE)('migrate-repos integration tests', () => {
  beforeAll(() => {
    buildImage();
  }, 300_000);

  // ── Repo Moving ──────────────────────────────────────────────────────────

  describe('repo moving', () => {
    it('moves git repos from source to repos/', async () => {
      const { stdout } = await runMigrationAndAssert(
        OLD_REPOS,
        `ls ${REPOS_DIR}`,
      );
      expect(stdout).toContain('mfd');
      expect(stdout).toContain('mfd-common');
      expect(stdout).toContain('mfd-folio');
    });

    it('skips non-git directories', async () => {
      const { stdout } = await runMigrationAndAssert(
        OLD_REPOS,
        `echo "SOURCE:" && ls ${OLD_REPOS} && echo "TARGET:" && ls ${REPOS_DIR}`,
      );
      expect(stdout).toContain('not-a-repo'); // still in source
      const targetSection = stdout.split('TARGET:')[1] ?? '';
      expect(targetSection).not.toContain('not-a-repo');
    });

    it('removes repos from source after moving', async () => {
      const { stdout } = await runMigrationAndAssert(
        OLD_REPOS,
        `ls ${OLD_REPOS}`,
      );
      const dirs = stdout.split('\n').map(s => s.trim()).filter(Boolean);
      expect(dirs).not.toContain('mfd');
      expect(dirs).not.toContain('mfd-common');
      expect(dirs).not.toContain('mfd-folio');
      expect(dirs).toContain('not-a-repo');
    });
  });

  // ── Backup ───────────────────────────────────────────────────────────────

  describe('backup creation', () => {
    it('creates backup directory with correct structure', async () => {
      const today = new Date().toISOString().slice(0, 10);
      const { stdout } = await runMigrationAndAssert(
        OLD_REPOS,
        `ls -a ${HOME}/backups/${today}`,
      );
      expect(stdout).toContain('dot-claude');
      expect(stdout).toContain('.bash_profile');
      expect(stdout).toContain('.bashrc');
    });

    it('backup contains original (pre-migration) history', async () => {
      const today = new Date().toISOString().slice(0, 10);
      const { stdout } = await runMigrationAndAssert(
        OLD_REPOS,
        `cat ${HOME}/backups/${today}/dot-claude/history.jsonl`,
      );
      expect(stdout).toContain(OLD_REPOS);
    });
  });

  // ── Path Replacement: ~/.claude/ ─────────────────────────────────────────

  describe('~/.claude/ path replacement', () => {
    it('updates history.jsonl project paths', async () => {
      const { stdout } = await runMigrationAndAssert(
        OLD_REPOS,
        `cat ${CLAUDE_DIR}/history.jsonl`,
      );
      expect(stdout).not.toContain(`"project":"${OLD_REPOS}/mfd"`);
      expect(stdout).not.toContain(`"project":"${OLD_REPOS}/mfd-common"`);
      expect(stdout).toContain(`${REPOS_DIR}/mfd`);
      expect(stdout).toContain(`${REPOS_DIR}/mfd-common`);
    });

    it('preserves unrelated history entries', async () => {
      const { stdout } = await runMigrationAndAssert(
        OLD_REPOS,
        `cat ${CLAUDE_DIR}/history.jsonl`,
      );
      expect(stdout).toContain('/home/testuser/projects/other-thing');
    });

    it('renames project directories', async () => {
      const { stdout } = await runMigrationAndAssert(
        OLD_REPOS,
        `ls ${CLAUDE_DIR}/projects/`,
      );
      expect(stdout).not.toContain('-home-testuser-projects-old-repos-mfd\n');
      expect(stdout).toContain('-home-testuser-projects-cloudbeds-repos-mfd');
      expect(stdout).toContain('-home-testuser-projects-cloudbeds-repos-mfd-common');
      expect(stdout).toContain('-home-testuser-projects-cloudbeds-repos-mfd-folio');
    });

    it('updates paths inside session .jsonl files', async () => {
      const { stdout } = await runMigrationAndAssert(
        OLD_REPOS,
        `cat ${CLAUDE_DIR}/projects/-home-testuser-projects-cloudbeds-repos-mfd/aaaa-1111-mfd-session.jsonl`,
      );
      expect(stdout).not.toContain(OLD_REPOS);
      expect(stdout).toContain(`${REPOS_DIR}/mfd/src/index.ts`);
      expect(stdout).toContain(`cd ${REPOS_DIR}/mfd`);
    });
  });

  // ── Path Replacement: Shell Configs ──────────────────────────────────────

  describe('shell config path replacement', () => {
    it('updates absolute paths in .bash_profile', async () => {
      const { stdout } = await runMigrationAndAssert(
        OLD_REPOS,
        `cat ${HOME}/.bash_profile`,
      );
      expect(stdout).not.toContain(`MFD_DIR="${OLD_REPOS}/mfd"`);
      expect(stdout).toContain(`MFD_DIR="${REPOS_DIR}/mfd"`);
    });

    it('updates tilde paths in .bash_profile', async () => {
      const { stdout } = await runMigrationAndAssert(
        OLD_REPOS,
        `cat ${HOME}/.bash_profile`,
      );
      expect(stdout).not.toContain('~/projects/old-repos/mfd');
      expect(stdout).toContain('~/projects/cloudbeds/repos/mfd');
    });

    it('updates absolute paths in .bashrc', async () => {
      const { stdout } = await runMigrationAndAssert(
        OLD_REPOS,
        `cat ${HOME}/.bashrc`,
      );
      expect(stdout).not.toContain(`"cd ${OLD_REPOS}/mfd-folio"`);
      expect(stdout).toContain(`"cd ${REPOS_DIR}/mfd-folio"`);
    });

    it('updates .zshrc paths', async () => {
      const { stdout } = await runMigrationAndAssert(
        OLD_REPOS,
        `cat ${HOME}/.zshrc`,
      );
      expect(stdout).not.toContain(`ZSH_REPO="${OLD_REPOS}/mfd"`);
      expect(stdout).toContain(`ZSH_REPO="${REPOS_DIR}/mfd"`);
    });

    it('preserves unrelated aliases', async () => {
      const { stdout } = await runMigrationAndAssert(
        OLD_REPOS,
        `cat ${HOME}/.bashrc`,
      );
      expect(stdout).toContain('alias goother="cd /some/other/unrelated/path"');
    });
  });

  // ── Per-Repo Settings ────────────────────────────────────────────────────

  describe('per-repo .claude/settings.local.json', () => {
    it('updates absolute paths in moved repos settings', async () => {
      const { stdout } = await runMigrationAndAssert(
        OLD_REPOS,
        `cat ${REPOS_DIR}/mfd/.claude/settings.local.json`,
      );
      expect(stdout).not.toContain(OLD_REPOS);
      expect(stdout).toContain(`${REPOS_DIR}/mfd/src`);
    });
  });

  // ── Workspace Settings ───────────────────────────────────────────────────

  describe('workspace .claude/settings.local.json', () => {
    it('updates paths in workspace settings', async () => {
      const { stdout } = await runMigrationAndAssert(
        OLD_REPOS,
        `cat ${WORKSPACE}/.claude/settings.local.json`,
      );
      expect(stdout).not.toContain(OLD_REPOS);
      expect(stdout).toContain(`${REPOS_DIR}/mfd/src`);
    });
  });

  // ── Verification ─────────────────────────────────────────────────────────

  describe('verification sweep', () => {
    it('finds no stale references after migration', async () => {
      const { stdout } = await runMigrationAndAssert(
        OLD_REPOS,
        // Search for specific repo paths (not parent dir) across all updated locations
        `grep -c "${OLD_REPOS}/mfd" ${CLAUDE_DIR}/history.jsonl || echo "0"
         grep -c "${OLD_REPOS}/mfd" ${HOME}/.bashrc || echo "0"
         grep -c "${OLD_REPOS}/mfd" ${HOME}/.bash_profile || echo "0"
         grep -c "${OLD_REPOS}/mfd" ${HOME}/.zshrc || echo "0"`,
      );
      const counts = stdout.split('\n').map(s => s.trim()).filter(s => s.match(/^\d+$/));
      for (const count of counts) {
        expect(parseInt(count)).toBe(0);
      }
    });
  });
});
