import { describe, it, expect } from 'vitest';
import {
  pathToClaudeDir,
  claudeDirToPath,
  derivePathForms,
  parsePaths,
} from './helpers/paths.js';

describe('pathToClaudeDir', () => {
  it('converts absolute path to Claude dir format', () => {
    expect(pathToClaudeDir('/Users/dev/projects/foo')).toBe('-Users-dev-projects-foo');
  });

  it('handles nested paths', () => {
    expect(pathToClaudeDir('/home/testuser/projects/myorg/repos/backend'))
      .toBe('-home-testuser-projects-myorg-repos-backend');
  });

  it('handles single-level path', () => {
    expect(pathToClaudeDir('/tmp')).toBe('-tmp');
  });

  it('handles path with .claude suffix', () => {
    expect(pathToClaudeDir('/Users/dev/projects/foo/.claude'))
      .toBe('-Users-dev-projects-foo-.claude');
  });
});

describe('claudeDirToPath', () => {
  it('converts Claude dir format back to absolute path', () => {
    expect(claudeDirToPath('-Users-dev-projects-foo')).toBe('/Users/dev/projects/foo');
  });

  it('roundtrips with pathToClaudeDir', () => {
    const original = '/home/testuser/projects/myorg/repos/backend';
    expect(claudeDirToPath(pathToClaudeDir(original))).toBe(original);
  });
});

describe('derivePathForms', () => {
  const homeDir = '/home/testuser';

  it('derives all path forms for a path under home', () => {
    const forms = derivePathForms('/home/testuser/projects/foo', homeDir);
    expect(forms.absolute).toBe('/home/testuser/projects/foo');
    expect(forms.tilde).toBe('~/projects/foo');
    expect(forms.dollarHome).toBe('$HOME/projects/foo');
    expect(forms.claudeDir).toBe('-home-testuser-projects-foo');
  });

  it('returns null for tilde/dollarHome when path is not under home', () => {
    const forms = derivePathForms('/opt/repos/foo', homeDir);
    expect(forms.absolute).toBe('/opt/repos/foo');
    expect(forms.tilde).toBeNull();
    expect(forms.dollarHome).toBeNull();
  });
});

describe('parsePaths', () => {
  it('parses single path', () => {
    expect(parsePaths('path/one')).toEqual(['path/one']);
  });

  it('parses comma-separated paths', () => {
    expect(parsePaths('path/one,path/two')).toEqual(['path/one', 'path/two']);
  });

  it('trims whitespace', () => {
    expect(parsePaths('  path/one , path/two  ')).toEqual(['path/one', 'path/two']);
  });

  it('handles double-quoted paths with commas', () => {
    expect(parsePaths('"path/with,comma",other')).toEqual(['path/with,comma', 'other']);
  });

  it('handles empty input', () => {
    expect(parsePaths('')).toEqual([]);
  });

  it('handles whitespace-only input', () => {
    expect(parsePaths('   ')).toEqual([]);
  });

  it('handles multiple quoted paths', () => {
    expect(parsePaths('"a,b","c,d"')).toEqual(['a,b', 'c,d']);
  });

  it('handles mixed quoted and unquoted', () => {
    expect(parsePaths('normal,"has,comma",also-normal'))
      .toEqual(['normal', 'has,comma', 'also-normal']);
  });
});
