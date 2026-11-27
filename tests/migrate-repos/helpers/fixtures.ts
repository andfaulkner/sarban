import { mkdirSync, writeFileSync, existsSync } from 'fs';
import { join } from 'path';
import { v4 as uuidv4 } from 'uuid';
import { execSync } from 'child_process';
import { pathToClaudeDir } from './paths.js';

export function generateTestId(): string {
  const date = new Date().toISOString().slice(0, 10);
  return `mock-repo-${date}-${uuidv4().slice(0, 8)}`;
}

/** Create a minimal git repo at the given path */
export function createMockGitRepo(repoPath: string, options?: {
  withClaudeSettings?: boolean;
  settingsContent?: string;
}): void {
  mkdirSync(repoPath, { recursive: true });
  execSync('git init', { cwd: repoPath, stdio: 'pipe' });
  writeFileSync(join(repoPath, 'README.md'), `# Mock repo at ${repoPath}\n`);
  execSync('git add -A && git commit -m "init"', { cwd: repoPath, stdio: 'pipe' });

  if (options?.withClaudeSettings) {
    const claudeDir = join(repoPath, '.claude');
    mkdirSync(claudeDir, { recursive: true });
    writeFileSync(
      join(claudeDir, 'settings.local.json'),
      options.settingsContent ?? JSON.stringify({
        permissions: {
          allow: [`Bash(find ${repoPath}/src -type f)`],
        },
      }, null, 2),
    );
  }
}

/** Create a plain directory (not a git repo) */
export function createPlainDir(dirPath: string): void {
  mkdirSync(dirPath, { recursive: true });
  writeFileSync(join(dirPath, 'not-a-repo.txt'), 'just a folder\n');
}

/** Create a mock ~/.claude/ directory structure */
export function createMockClaudeDir(
  claudeDir: string,
  repos: { oldPath: string; sessionId?: string }[],
): void {
  const projectsDir = join(claudeDir, 'projects');
  mkdirSync(projectsDir, { recursive: true });

  // history.jsonl
  const historyLines = repos.map((r, i) => JSON.stringify({
    display: `test prompt ${i}`,
    timestamp: 1700000000 + i,
    project: r.oldPath,
    sessionId: r.sessionId ?? uuidv4(),
  }));
  // Add an unrelated project entry
  historyLines.push(JSON.stringify({
    display: 'unrelated',
    timestamp: 1700000099,
    project: '/home/testuser/other-project',
    sessionId: uuidv4(),
  }));
  writeFileSync(join(claudeDir, 'history.jsonl'), historyLines.join('\n') + '\n');

  // Project directories with session files
  for (const repo of repos) {
    const dirName = pathToClaudeDir(repo.oldPath);
    const projDir = join(projectsDir, dirName);
    mkdirSync(projDir, { recursive: true });

    const sessionId = repo.sessionId ?? uuidv4();
    const sessionContent = [
      JSON.stringify({ type: 'tool_use', name: 'Read', input: { file_path: `${repo.oldPath}/src/index.ts` } }),
      JSON.stringify({ type: 'tool_result', content: 'export const main = () => {}' }),
      JSON.stringify({ type: 'tool_use', name: 'Bash', input: { command: `cd ${repo.oldPath} && npm test` } }),
    ].join('\n') + '\n';

    writeFileSync(join(projDir, `${sessionId}.jsonl`), sessionContent);

    // sessions-index.json
    writeFileSync(join(projDir, 'sessions-index.json'), JSON.stringify({
      sessions: [{ id: sessionId, timestamp: 1700000000 }],
    }));
  }
}

/** Create mock shell config files */
export function createMockShellConfigs(
  homeDir: string,
  oldReposDir: string,
  repoNames: string[],
): void {
  const bashProfile = [
    '#!/bin/bash',
    `export PROJECTS_DIR="$HOME/projects"`,
    `export MY_ORG_DIR="${oldReposDir}"`,
    `alias mytool="${oldReposDir}/my-tool/mytool"`,
    '',
  ].join('\n');

  const bashrc = [
    '#!/bin/bash',
    `export OLD_REPOS_DIR="${oldReposDir}"`,
    ...repoNames.map(r => `alias go${r.replace(/-/g, '')}="cd ${oldReposDir}/${r}"`),
    `alias goother="cd /some/other/path"`,
    '',
  ].join('\n');

  writeFileSync(join(homeDir, '.bash_profile'), bashProfile);
  writeFileSync(join(homeDir, '.bashrc'), bashrc);
  writeFileSync(join(homeDir, '.zshrc'), `# zsh\nexport ZSH_REPO="${oldReposDir}/my-backend"\n`);
  writeFileSync(join(homeDir, '.zprofile'), '# empty\n');
}

/** Create a mock workspace (the my-org meta-repo) */
export function createMockWorkspace(workspacePath: string): void {
  const reposDir = join(workspacePath, 'repos');
  const claudeDir = join(workspacePath, '.claude');

  mkdirSync(reposDir, { recursive: true });
  mkdirSync(claudeDir, { recursive: true });

  // Copy the real migrate-repos.sh
  const realScript = join(__dirname, '..', '..', '..', 'scripts', 'migrate-repos.sh');
  if (existsSync(realScript)) {
    const scriptsDir = join(workspacePath, 'scripts');
    mkdirSync(scriptsDir, { recursive: true });
    const content = require('fs').readFileSync(realScript, 'utf-8');
    writeFileSync(join(scriptsDir, 'migrate-repos.sh'), content, { mode: 0o755 });
  }

  // Minimal CLAUDE.md
  writeFileSync(join(workspacePath, 'CLAUDE.md'), '# Test Workspace\n');

  // Minimal .gitignore
  writeFileSync(join(workspacePath, '.gitignore'), '*\n!CLAUDE.md\n');

  // settings.local.json
  writeFileSync(join(claudeDir, 'settings.local.json'), JSON.stringify({
    permissions: { allow: [] },
  }, null, 2));
}
