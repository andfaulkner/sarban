import { describe, it, expect, beforeEach, afterEach, afterAll } from "vitest";
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

const REPO_ROOT = path.resolve(__dirname, "..", "..");
const STATUSLINE = path.join(REPO_ROOT, ".claude", "statusline.sh");

/**
 * The status line's stdin JSON, shaped like Claude Code's. `project_dir`
 * points at a temp project so the test controls .claude/agents/sidekick.md.
 */
function payload(projectDir: string, over: Record<string, unknown> = {}) {
  return JSON.stringify({
    model: { id: "claude-fable-5-1", display_name: "Fable 5.1" },
    workspace: { current_dir: projectDir, project_dir: projectDir },
    effort: { level: "high" },
    context_window: { used_percentage: 12 },
    cost: { total_duration_ms: 65000, total_cost_usd: 0.5 },
    ...over,
  });
}

/**
 * A HOME with no ~/.claude/agents/sidekick.md, so the user's own installed
 * sidekick never shows up in a test. The script also writes its rate-limit
 * cache below HOME.
 */
const TEST_HOME = mkdtempSync(path.join(tmpdir(), "statusline-home-"));
afterAll(() => rmSync(TEST_HOME, { recursive: true, force: true }));

const BASE_ENV: Record<string, string> = {
  PATH: process.env.PATH ?? "",
  HOME: TEST_HOME,
  LANG: "en_US.UTF-8",
};

/** Run the script and return line 1 with colours and OSC links stripped. */
function line1(
  projectDir: string,
  env: Record<string, string> = {},
  over: Record<string, unknown> = {},
): string {
  const out = execFileSync("bash", [STATUSLINE], {
    input: payload(projectDir, over),
    encoding: "utf-8",
    cwd: projectDir,
    env: { ...BASE_ENV, ...env },
  });
  return out
    .split("\n")[0]
    .replace(/\x1b\[[0-9;]*m/g, "")
    .replace(/\x1b\]8;;[^\x07]*\x07/g, "");
}

/** What follows "🤝 Sidekick: " on line 1, or "" when the bar has no segment. */
function sidekick(line: string): string {
  const m = line.match(/🤝 Sidekick: ([^|]*)\|/);
  return m ? m[1].trim() : "";
}

function writeAgent(projectDir: string, front: string[]): void {
  mkdirSync(path.join(projectDir, ".claude", "agents"), { recursive: true });
  writeFileSync(
    path.join(projectDir, ".claude", "agents", "sidekick.md"),
    ["---", "name: sidekick", ...front, "---", "", "Body.", ""].join("\n"),
  );
}

describe("statusline.sh sidekick segment", () => {
  let proj: string;

  beforeEach(() => {
    proj = mkdtempSync(path.join(tmpdir(), "statusline-"));
  });
  afterEach(() => rmSync(proj, { recursive: true, force: true }));

  it("shows the agent file's model and effort for an Opus/Fable session", () => {
    writeAgent(proj, ["model: sonnet", "effort: medium"]);
    const l = line1(proj);
    expect(l).toContain("[Fable 5.1] | ⚡ high | 🤝 Sidekick: Sonnet medium |");
    expect(sidekick(l)).toBe("Sonnet medium");
  });

  it("renders a full model id as a short name with version", () => {
    writeAgent(proj, ["model: claude-sonnet-5-5", "effort: medium"]);
    expect(sidekick(line1(proj))).toBe("Sonnet 5.5 medium");
  });

  it("keeps a [1m] context suffix on the name", () => {
    writeAgent(proj, ["model: claude-opus-4-6[1m]", "effort: low"]);
    expect(sidekick(line1(proj))).toBe("Opus 4.6 [1m] low");
  });

  it("'inherit' shows the parent session's model", () => {
    writeAgent(proj, ["model: inherit", "effort: medium"]);
    expect(sidekick(line1(proj))).toBe("Fable 5.1 medium");
  });

  it("with no model line the subagent runs on the parent's model", () => {
    writeAgent(proj, ["effort: medium"]);
    expect(sidekick(line1(proj))).toBe("Fable 5.1 medium");
  });

  it("with no model line CLAUDE_CODE_SUBAGENT_MODEL is the default", () => {
    writeAgent(proj, ["effort: medium"]);
    const l = line1(proj, { CLAUDE_CODE_SUBAGENT_MODEL: "claude-haiku-5-5" });
    expect(sidekick(l)).toBe("Haiku 5.5 medium");
  });

  it("the agent file's model beats CLAUDE_CODE_SUBAGENT_MODEL", () => {
    writeAgent(proj, ["model: sonnet", "effort: medium"]);
    const l = line1(proj, { CLAUDE_CODE_SUBAGENT_MODEL: "haiku" });
    expect(sidekick(l)).toBe("Sonnet medium");
  });

  it("CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1 overrides the agent file's model", () => {
    writeAgent(proj, ["model: sonnet", "effort: medium"]);
    const l = line1(proj, {
      CLAUDE_CODE_SUBAGENT_MODEL: "haiku",
      CLAUDE_CODE_SUBAGENT_MODEL_FORCE: "1",
    });
    expect(sidekick(l)).toBe("Haiku medium");
  });

  it("with no effort line the subagent runs at the session effort", () => {
    writeAgent(proj, ["model: sonnet"]);
    expect(sidekick(line1(proj))).toBe("Sonnet high");
  });

  it("with no effort line CLAUDE_CODE_SUBAGENT_EFFORT beats the session effort", () => {
    writeAgent(proj, ["model: sonnet"]);
    const l = line1(proj, { CLAUDE_CODE_SUBAGENT_EFFORT: "low" });
    expect(sidekick(l)).toBe("Sonnet low");
  });

  it("the agent file's effort beats CLAUDE_CODE_SUBAGENT_EFFORT and the session effort", () => {
    writeAgent(proj, ["model: sonnet", "effort: medium"]);
    const l = line1(proj, { CLAUDE_CODE_SUBAGENT_EFFORT: "low" });
    expect(sidekick(l)).toBe("Sonnet medium");
  });

  it("CLAUDE_CODE_EFFORT_LEVEL beats the agent file's effort", () => {
    writeAgent(proj, ["model: sonnet", "effort: medium"]);
    const l = line1(proj, { CLAUDE_CODE_EFFORT_LEVEL: "xhigh" });
    expect(sidekick(l)).toBe("Sonnet xhigh");
  });

  it("shows no effort when neither the file nor the session has one", () => {
    writeAgent(proj, ["model: sonnet"]);
    expect(sidekick(line1(proj, {}, { effort: {} }))).toBe("Sonnet");
  });

  it("is hidden when the main model is not Opus or Fable", () => {
    writeAgent(proj, ["model: haiku", "effort: low"]);
    const l = line1(proj, {}, {
      model: { id: "claude-sonnet-5-5", display_name: "Sonnet 5.5" },
    });
    expect(l).toContain("[Sonnet 5.5]");
    expect(l).not.toContain("🤝");
  });

  it("is hidden when SB_SIDEKICK=0", () => {
    writeAgent(proj, ["model: sonnet", "effort: medium"]);
    expect(line1(proj, { SB_SIDEKICK: "0" })).not.toContain("🤝");
  });

  it("is hidden when neither the project nor the user has a sidekick agent file", () => {
    expect(line1(proj)).not.toContain("🤝");
  });

  it("falls back to the user's own agent file (~/.claude/agents/sidekick.md)", () => {
    const home = mkdtempSync(path.join(tmpdir(), "statusline-userhome-"));
    try {
      writeAgent(home, ["model: haiku", "effort: low"]);
      expect(sidekick(line1(proj, { HOME: home }))).toBe("Haiku low");
      // The project's file wins when both are there.
      writeAgent(proj, ["model: sonnet", "effort: medium"]);
      expect(sidekick(line1(proj, { HOME: home }))).toBe("Sonnet medium");
    } finally {
      rmSync(home, { recursive: true, force: true });
    }
  });

  it("reads the agent file from CLAUDE_PROJECT_DIR when that is set", () => {
    const other = mkdtempSync(path.join(tmpdir(), "statusline-other-"));
    try {
      writeAgent(other, ["model: haiku", "effort: low"]);
      writeAgent(proj, ["model: sonnet", "effort: medium"]);
      const l = line1(proj, { CLAUDE_PROJECT_DIR: other });
      expect(sidekick(l)).toBe("Haiku low");
    } finally {
      rmSync(other, { recursive: true, force: true });
    }
  });
});
