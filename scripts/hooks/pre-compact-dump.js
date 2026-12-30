#!/usr/bin/env node
// pre-compact-dump.js — Dump the current session to a readable markdown file
// before compaction, so Claude can recover details afterwards.
// Usage: node pre-compact-dump.js <session-id> [project-dir] [output-file]

const fs = require('fs');
const path = require('path');
const os = require('os');

const sessionId = process.argv[2];
const projectDir = process.argv[3] || process.env.CLAUDE_PROJECT_DIR || process.cwd();
const outputFile = process.argv[4]; // optional override

if (!sessionId) process.exit(0);

const claudeDir = path.join(os.homedir(), '.claude', 'projects');
const projectSlug = projectDir.replace(/[^a-zA-Z0-9]/g, '-');
const jsonlPath = path.join(claudeDir, projectSlug, `${sessionId}.jsonl`);

if (!fs.existsSync(jsonlPath)) process.exit(0);

const dumpDir = path.join(projectDir, 'tmp', 'compact-dumps');
fs.mkdirSync(dumpDir, { recursive: true });

const ts = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
const dumpPath = outputFile || path.join(dumpDir, `pre-compact-${ts}.md`);

const lines = fs.readFileSync(jsonlPath, 'utf8').split('\n').filter(Boolean);
const records = [];
for (const line of lines) {
  try { records.push(JSON.parse(line)); } catch { /* skip */ }
}

let title = '', startTime = '', gitBranch = '';
for (const r of records) {
  if (r.type === 'ai-title' && r.aiTitle) title = r.aiTitle;
  if (r.type === 'user' && r.timestamp && !startTime) {
    startTime = r.timestamp;
    if (r.gitBranch) gitBranch = r.gitBranch;
  }
}

function trunc(text, max) {
  if (!text || text.length <= max) return text || '';
  return text.slice(0, max) + `\n[...truncated, ${text.length} chars total]`;
}

// Strip system-reminder noise but mark that it was there
function cleanSystemTags(text) {
  if (!text) return '';
  return text.replace(/<system-reminder>[\s\S]*?<\/system-reminder>/g, '[system]').trim();
}

function userParts(record) {
  const c = record.message?.content;
  if (!c) return [];
  const parts = [];
  if (typeof c === 'string') {
    const t = cleanSystemTags(c);
    if (t) parts.push({ type: 'text', value: t });
    return parts;
  }
  if (!Array.isArray(c)) return parts;
  for (const b of c) {
    if (b.type === 'text') {
      const t = cleanSystemTags(b.text || '');
      if (t) parts.push({ type: 'text', value: t });
    } else if (b.type === 'tool_result') {
      const v = typeof b.content === 'string'
        ? b.content
        : Array.isArray(b.content)
          ? b.content.filter(x => x.type === 'text').map(x => x.text).join('\n')
          : '';
      if (v) parts.push({ type: 'result', id: b.tool_use_id, value: trunc(v, 3000) });
    }
  }
  return parts;
}

function assistantParts(record) {
  const c = record.message?.content;
  if (!c || !Array.isArray(c)) return [];
  const parts = [];
  for (const b of c) {
    if (b.type === 'text' && b.text) {
      parts.push({ type: 'text', value: b.text });
    } else if (b.type === 'tool_use') {
      const inp = b.input || {};
      let summary = inp.file_path || inp.command || inp.query || inp.skill || inp.prompt || '';
      if (!summary && Object.keys(inp).length) summary = JSON.stringify(inp);
      parts.push({ type: 'tool', name: b.name, id: b.id, input: trunc(summary, 500) });
    }
  }
  return parts;
}

const out = [];
out.push('# Pre-Compact Context Dump');
out.push('');
out.push(`**Dumped:** ${new Date().toISOString()}`);
if (title) out.push(`**Session:** ${title}`);
if (startTime) out.push(`**Started:** ${new Date(startTime).toISOString()}`);
if (gitBranch) out.push(`**Branch:** ${gitBranch}`);
out.push(`**ID:** ${sessionId}`);
out.push('');

// Collect files touched for summary
const filesTouched = new Set();
const recentUserMsgs = [];

let turnNum = 0;
for (const record of records) {
  if (record.type === 'user' && record.message) {
    const parts = userParts(record);
    if (!parts.length) continue;
    turnNum++;
    out.push(`---`);
    out.push(`## Turn ${turnNum} — User`);
    out.push('');
    for (const p of parts) {
      if (p.type === 'text') {
        out.push(p.value);
        out.push('');
        recentUserMsgs.push(trunc(p.value, 500));
      } else if (p.type === 'result') {
        out.push('<details><summary>Tool result</summary>');
        out.push('');
        out.push('```');
        out.push(p.value);
        out.push('```');
        out.push('</details>');
        out.push('');
      }
    }
  } else if (record.type === 'assistant' && record.message) {
    const parts = assistantParts(record);
    if (!parts.length) continue;
    out.push(`## Turn ${turnNum} — Assistant`);
    out.push('');
    for (const p of parts) {
      if (p.type === 'text') {
        out.push(p.value);
        out.push('');
      } else if (p.type === 'tool') {
        out.push(`> **${p.name}** — ${p.input}`);
        out.push('');
        if (['Read', 'Write', 'Edit', 'MultiEdit'].includes(p.name) && p.input) {
          filesTouched.add(p.input.split('\n')[0]);
        }
      }
    }
  }
}

// Summary section
out.push('---');
out.push('## Quick Reference');
out.push('');
if (filesTouched.size) {
  out.push('### Files Touched');
  for (const f of [...filesTouched].slice(-50)) out.push(`- ${f}`);
  out.push('');
}

// Last user message (likely the current task)
if (recentUserMsgs.length) {
  out.push('### Most Recent User Request');
  out.push(recentUserMsgs[recentUserMsgs.length - 1]);
  out.push('');
}

fs.writeFileSync(dumpPath, out.join('\n'));
process.stdout.write(dumpPath);
