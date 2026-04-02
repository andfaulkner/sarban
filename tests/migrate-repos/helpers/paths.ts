/**
 * Path conversion utilities — mirrors the bash logic in migrate-repos.sh
 */

/** Convert an absolute path to the ~/.claude/projects/ directory name format */
export function pathToClaudeDir(absolutePath: string): string {
  return '-' + absolutePath.replace(/^\//, '').replace(/\//g, '-');
}

/** Convert a ~/.claude/projects/ directory name back to an absolute path */
export function claudeDirToPath(dirName: string): string {
  return '/' + dirName.replace(/^-/, '').replace(/-/g, '/');
}

/** Derive all path forms that might appear in config files */
export function derivePathForms(absolutePath: string, homeDir: string) {
  const tilde = absolutePath.startsWith(homeDir)
    ? '~' + absolutePath.slice(homeDir.length)
    : null;
  const dollarHome = absolutePath.startsWith(homeDir)
    ? '$HOME' + absolutePath.slice(homeDir.length)
    : null;

  return {
    absolute: absolutePath,
    tilde,
    dollarHome,
    claudeDir: pathToClaudeDir(absolutePath),
  };
}

/**
 * Parse a comma-separated path string, respecting double-quoted entries.
 * "path/one,path/two" → ["path/one", "path/two"]
 * '"path/with,comma",other' → ["path/with,comma", "other"]
 */
export function parsePaths(input: string): string[] {
  const results: string[] = [];
  let current = '';
  let inQuotes = false;

  for (let i = 0; i < input.length; i++) {
    const char = input[i];
    if (char === '"') {
      inQuotes = !inQuotes;
    } else if (char === ',' && !inQuotes) {
      const trimmed = current.trim();
      if (trimmed) results.push(trimmed);
      current = '';
    } else {
      current += char;
    }
  }

  const trimmed = current.trim();
  if (trimmed) results.push(trimmed);

  return results;
}
