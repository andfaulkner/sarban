#!/usr/bin/env node

// Auto-export Claude Code session JSONL to readable markdown.
// Called by the Stop hook after each assistant turn so the export stays current.
// Usage: node auto-export-session.js <session-id> [project-dir]

const fs = require('fs');
const path = require('path');
const os = require('os');

const sessionId = process.argv[2];
const projectDir = process.argv[3] || process.cwd();

if (!sessionId) {
  process.exit(0);
}

const claudeDir = path.join(os.homedir(), '.claude', 'projects');
const projectSlug = projectDir.replace(/[^a-zA-Z0-9]/g, '-');

const jsonlPath = path.join(claudeDir, projectSlug, `${sessionId}.jsonl`);
if (!fs.existsSync(jsonlPath)) {
  process.exit(0);
}

const outputDir = path.join(projectDir, 'docs', 'claude-sessions');
if (!fs.existsSync(outputDir)) {
  fs.mkdirSync(outputDir, { recursive: true });
}

const lines = fs.readFileSync(jsonlPath, 'utf8').split('\n').filter(Boolean);
const records = [];
for (const line of lines) {
  try {
    records.push(JSON.parse(line));
  } catch {
    // skip malformed lines
  }
}

// Extract session metadata
let title = '';
let startTime = '';
let gitBranch = '';

for (const r of records) {
  if (r.type === 'ai-title' && r.aiTitle) {
    title = r.aiTitle;
  }
  if (r.type === 'user' && r.timestamp && !startTime) {
    startTime = r.timestamp;
    if (r.gitBranch) gitBranch = r.gitBranch;
  }
}

let hasRealTitle = !!title;
if (!title) title = sessionId;

function slugify(text) {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
    .slice(0, 80);
}

function getDatePrefix(ts) {
  if (!ts) return new Date().toISOString().slice(0, 10);
  return new Date(ts).toISOString().slice(0, 10);
}

// Strip system-reminder XML tags and other injected context from user messages
function stripSystemTags(text) {
  if (!text) return '';
  return text
    .replace(/<system-reminder>[\s\S]*?<\/system-reminder>/g, '')
    .replace(/<local-command-caveat>[\s\S]*?<\/local-command-caveat>/g, '')
    .replace(/<command-name>[\s\S]*?<\/command-name>/g, '')
    .replace(/<command-message>[\s\S]*?<\/command-message>/g, '')
    .replace(/<command-args>[\s\S]*?<\/command-args>/g, '')
    .replace(/<local-command-stdout>[\s\S]*?<\/local-command-stdout>/g, '')
    .replace(/<bash-input>[\s\S]*?<\/bash-input>/g, '')
    .replace(/<bash-stdout>[\s\S]*?<\/bash-stdout>/g, '')
    .replace(/<bash-stderr>[\s\S]*?<\/bash-stderr>/g, '')
    .trim();
}

function extractUserText(record) {
  const content = record.message?.content;
  if (!content) return '';

  if (typeof content === 'string') {
    return stripSystemTags(content);
  }

  if (Array.isArray(content)) {
    // tool_result blocks are responses to tool calls — skip them
    const textBlocks = content.filter(b => b.type === 'text');
    if (textBlocks.length === 0) return '';
    return textBlocks.map(b => stripSystemTags(b.text || '')).filter(Boolean).join('\n');
  }

  return '';
}

function extractAssistantContent(record) {
  const content = record.message?.content;
  if (!content || !Array.isArray(content)) return [];

  const parts = [];

  for (const block of content) {
    if (block.type === 'text' && block.text) {
      parts.push({ type: 'text', value: block.text });
    } else if (block.type === 'tool_use') {
      parts.push({
        type: 'tool',
        name: block.name,
        input: summarizeToolInput(block.name, block.input),
      });
    }
    // skip thinking blocks
  }

  return parts;
}

function summarizeToolInput(name, input) {
  if (!input) return '';

  switch (name) {
    case 'Read':
      return input.file_path || '';
    case 'Write':
      return input.file_path || '';
    case 'Edit':
      return input.file_path || '';
    case 'Bash':
      return input.command ? `\`${truncate(input.command, 200)}\`` : '';
    case 'Agent':
      return input.description || input.prompt?.slice(0, 100) || '';
    case 'Skill':
      return input.skill || '';
    case 'WebFetch':
      return input.url || '';
    case 'WebSearch':
      return input.query || '';
    default:
      if (input.file_path) return input.file_path;
      if (input.command) return `\`${truncate(input.command, 150)}\``;
      if (input.query) return input.query;
      return '';
  }
}

function truncate(text, max) {
  if (!text) return '';
  if (text.length <= max) return text;
  return text.slice(0, max) + '...';
}

// Build the conversation flow
const output = [];
const datePrefix = getDatePrefix(startTime);
const slug = slugify(title);

output.push(`# ${title}`);
output.push('');
if (startTime) output.push(`**Date:** ${new Date(startTime).toLocaleString()}`);
if (gitBranch) output.push(`**Branch:** ${gitBranch}`);
output.push(`**Session:** ${sessionId}`);
output.push('');
output.push('---');
output.push('');

let turnCount = 0;
let lastSpeaker = '';

for (const record of records) {
  if (record.type === 'user' && record.message) {
    const text = extractUserText(record);
    if (!text) continue;

    if (lastSpeaker === 'assistant') {
      output.push('---');
      output.push('');
    }

    turnCount++;
    output.push(`## User`);
    output.push('');
    output.push(text);
    output.push('');
    lastSpeaker = 'user';
  } else if (record.type === 'assistant' && record.message) {
    const parts = extractAssistantContent(record);
    if (parts.length === 0) continue;

    if (lastSpeaker !== 'assistant') {
      output.push(`## Assistant`);
      output.push('');
    }

    for (const part of parts) {
      if (part.type === 'text') {
        output.push(part.value);
        output.push('');
      } else if (part.type === 'tool') {
        const detail = part.input ? ` — ${part.input}` : '';
        output.push(`> **${part.name}**${detail}`);
        output.push('');
      }
    }

    lastSpeaker = 'assistant';
  }
}

if (lastSpeaker) {
  output.push('---');
  output.push('');
}

// Don't export empty or trivial sessions (less than 1 full exchange)
if (turnCount < 1) {
  process.exit(0);
}

const filename = `${datePrefix}-${slug}.md`;
const outputPath = path.join(outputDir, filename);

fs.writeFileSync(outputPath, output.join('\n'));

// Exit code 2 signals "no real title" to the hook wrapper
if (!hasRealTitle) {
  process.exit(2);
}
