import { describe, it, expect, beforeEach, afterEach } from "vitest";
import { mkdirSync, mkdtempSync, writeFileSync, readFileSync, rmSync, existsSync } from "fs";
import { join } from "path";
import { tmpdir } from "os";
import { PYTHON } from "../python-bin";

const SCRIPTS_DIR = join(__dirname, "..", "..", "scripts");
const SB_AGENTS = join(SCRIPTS_DIR, "sb-agents");
const SB_AGENTS_HELPER = join(SCRIPTS_DIR, "sb-agents-helper.py");
const SB_AGENTS_DASH = join(SCRIPTS_DIR, "sb-agents-dash.py");
const DASH_NAV_TESTS = join(__dirname, "test_dash_nav.py");
const DASH_TAB_FOCUS_TESTS = join(__dirname, "test_dash_tab_focus.py");
const DASH_MENU_NAV_TESTS = join(__dirname, "test_dash_menu_nav.py");
const DASH_GROUPS_TESTS = join(__dirname, "test_dash_groups.py");
const DASH_NESTED_CHAINS_TESTS = join(__dirname, "test_dash_nested_chains.py");
const DASH_QUEUE_TESTS = join(__dirname, "test_dash_queue.py");
const DASH_QUEUE_HOLD_TESTS = join(__dirname, "test_dash_queue_hold.py");
const DASH_PARKED_MODEL_TESTS = join(__dirname, "test_dash_parked_model.py");
const DASH_QUEUE_MOVE_TESTS = join(__dirname, "test_dash_queue_move.py");
const DASH_QUEUE_REORDER_TESTS = join(__dirname, "test_dash_queue_reorder.py");
const DASH_QUEUE_CHAIN_PARK_TESTS = join(__dirname, "test_dash_queue_chain_park.py");
const DASH_DEVIN_TESTS = join(__dirname, "test_dash_devin.py");
const CLI_DEVIN_TESTS = join(__dirname, "test_cli_devin.py");
const DASH_DEVIN_INPUT_TESTS = join(__dirname, "test_dash_devin_input.py");
const DEVIN_PROMPT_WRAP_TESTS = join(__dirname, "test_devin_prompt_wrap.py");
const DASH_RATE_TESTS = join(__dirname, "test_dash_rate_limits.py");
const DASH_EFFORT_TESTS = join(__dirname, "test_dash_effort.py");
const DASH_JOB_MODEL_OVERRIDE_TESTS = join(__dirname, "test_dash_job_model_override.py");
const DASH_JOB_MODE_TESTS = join(__dirname, "test_dash_job_mode.py");
const DASH_DEVIN_OFF_TESTS = join(__dirname, "test_dash_devin_off.py");
const TRUST_TESTS = join(__dirname, "test_trust.py");
const DASH_REFRESH_TESTS = join(__dirname, "test_dash_auto_refresh.py");
const DASH_ACTIVITY_TESTS = join(__dirname, "test_dash_activity.py");
const TURNS_TESTS = join(__dirname, "test_turns.py");
const BG_STUCK_TESTS = join(__dirname, "test_bg_stuck.py");
const STUCK_ANSWERS_TESTS = join(__dirname, "test_stuck_answers.py");
const SIDEKICK_INSTALL_TESTS = join(__dirname, "test_sidekick_install.py");
const DASH_PAUSE_TESTS = join(__dirname, "test_dash_pause.py");
const DASH_DONE_TESTS = join(__dirname, "test_dash_done.py");
const DASH_COLUMNS_TESTS = join(__dirname, "test_dash_columns.py");
const DASH_PRIORITIZE_TESTS = join(__dirname, "test_dash_prioritize.py");
const DASH_SORT_TIEBREAK_TESTS = join(__dirname, "test_dash_sort_tiebreak.py");
const DASH_SORT_OPENED_TESTS = join(__dirname, "test_dash_sort_opened.py");
const DASH_SCOPE_TESTS = join(__dirname, "test_dash_scope.py");
const DASH_EDITOR_COPY_TESTS = join(__dirname, "test_dash_editor_copy.py");
const DASH_EDITOR_HISTORY_TESTS = join(__dirname, "test_dash_editor_history.py");
const DASH_PROMPT_TEMPLATES_TESTS = join(__dirname, "test_dash_prompt_templates.py");
const DASH_EDITOR_VIM_TESTS = join(__dirname, "test_dash_editor_vim.py");
const DASH_EDITOR_KEYS_TESTS = join(__dirname, "test_dash_editor_keys.py");
const DASH_EDITOR_UNICODE_TESTS = join(__dirname, "test_dash_editor_unicode.py");
const DASH_EDITOR_FLICKER_TESTS = join(__dirname, "test_dash_editor_flicker.py");
const DASH_SETTINGS_TESTS = join(__dirname, "test_dash_settings.py");
const DASH_USERNAME_TESTS = join(__dirname, "test_dash_username.py");
const DASH_JIRA_CREDENTIALS_TESTS = join(__dirname, "test_dash_jira_credentials.py");
const DASH_GROUP_PICKER_TESTS = join(__dirname, "test_dash_group_picker.py");
const DASH_ACTIONS_MENU_TESTS = join(__dirname, "test_dash_actions_menu.py");
const DASH_MODAL_MENUS_TESTS = join(__dirname, "test_dash_modal_menus.py");
const DASH_RUN_CHAIN_TESTS = join(__dirname, "test_dash_run_chain.py");
const DASH_VIEW_MODE_TESTS = join(__dirname, "test_dash_view_mode.py");
const DASH_PRS_TESTS = join(__dirname, "test_dash_prs.py");
const DASH_DOCKER_TESTS = join(__dirname, "test_dash_docker.py");
const DOCKER_DATA_TESTS = join(__dirname, "test_docker_data.py");
const CHAINS_DATA_TESTS = join(__dirname, "test_chains.py");
const LAUNCHED_BY_TESTS = join(__dirname, "test_launched_by.py");
const VIEWS_DATA_TESTS = join(__dirname, "test_views.py");
const BRANCHES_DATA_TESTS = join(__dirname, "test_branches.py");
const DASH_BRANCH_MODAL_TESTS = join(__dirname, "test_dash_branch_modal.py");
const DASH_SAVED_VIEWS_TESTS = join(__dirname, "test_dash_saved_views.py");
const DASH_UNDO_TESTS = join(__dirname, "test_dash_undo.py");
const DASH_RESTART_TESTS = join(__dirname, "test_dash_restart.py");
const DASH_PARTS_TESTS = join(__dirname, "test_dash_parts.py");
const DASH_CHAIN_LAUNCHER_TESTS = join(__dirname, "test_dash_chain_launcher.py");
const DASH_MEMORY_MODAL_TESTS = join(__dirname, "test_dash_memory_modal.py");
const DASH_CHAIN_ENTRY_TESTS = join(__dirname, "test_dash_chain_entry.py");
const DASH_CHAIN_PENDING_TESTS = join(__dirname, "test_dash_chain_pending.py");
const CHAIN_QUEUE_TESTS = join(__dirname, "test_chain_queue.py");
const DASH_QUEUED_CHAIN_TESTS = join(__dirname, "test_dash_queued_chain.py");
const SB_AGENTS_AWAKE = join(SCRIPTS_DIR, "sb-agents-awake.py");
const AWAKE_TESTS = join(__dirname, "test_awake.py");
const DASH_AWAKE_TESTS = join(__dirname, "test_dash_awake.py");
const DASH_VIEW_CHIPS_TESTS = join(__dirname, "test_dash_view_chips.py");
const DASH_DEVIN_ROW_TESTS = join(__dirname, "test_dash_devin_row.py");
const DASH_SLACK_THREAD_TESTS = join(__dirname, "test_dash_slack_thread.py");
const DASH_PR_DIFF_TESTS = join(__dirname, "test_dash_pr_diff.py");
const JIRA_CLIENT_TESTS = join(__dirname, "test_jira_client.py");
const JIRA_BOARD_TESTS = join(__dirname, "test_jira_board.py");
const DASH_SGR_MOUSE_TESTS = join(__dirname, "test_dash_sgr_mouse.py");
const DASH_JIRA_TESTS = join(__dirname, "test_dash_jira.py");
const DASH_JIRA_EDIT_TESTS = join(__dirname, "test_dash_jira_edit.py");
const JIRA_CHANGE_TESTS = join(__dirname, "test_jira_change.py");
const DASH_JIRA_CHANGE_TESTS = join(__dirname, "test_dash_jira_change.py");
const DASH_JIRA_MODAL_TESTS = join(__dirname, "test_dash_jira_modal.py");
const DASH_JIRA_LINKS_TESTS = join(__dirname, "test_dash_jira_links.py");
const DASH_JIRA_BOARD_TESTS = join(__dirname, "test_dash_jira_board.py");
const DASH_JIRA_GROUPS_TESTS = join(__dirname, "test_dash_jira_groups.py");
const DASH_PR_LINKS_TESTS = join(__dirname, "test_dash_pr_links.py");
const DASH_JOB_PR_ACTIONS_TESTS = join(__dirname, "test_dash_job_pr_actions.py");
const DASH_PR_LINKS_SOURCES_TESTS = join(__dirname, "test_dash_pr_links_sources.py");
const CLI_DOCTOR_PRS_TESTS = join(__dirname, "test_cli_doctor_prs.py");
const CLI_DOCTOR_JIRA_TESTS = join(__dirname, "test_cli_doctor_jira.py");
const DASH_FULL_NAME_TESTS = join(__dirname, "test_dash_full_name.py");
const DASH_NAME_DISPLAY_TESTS = join(__dirname, "test_dash_name_display.py");
const DASH_SEARCH_TESTS = join(__dirname, "test_dash_search.py");
const DASH_HELP_SEARCH_TESTS = join(__dirname, "test_dash_help_search.py");
const DASH_PR_STATE_TESTS = join(__dirname, "test_dash_pr_state.py");
const DASH_PR_GROUPING_TESTS = join(__dirname, "test_dash_pr_grouping.py");
const DEVIN_STATUSLINE = join(SCRIPTS_DIR, "sb-agents-devin-statusline.py");
const DEVIN_STATUSLINE_TESTS = join(__dirname, "test_devin_statusline.py");
const SB_BG = join(SCRIPTS_DIR, "sb-bg");
const CLAUDE_CHAIN = join(SCRIPTS_DIR, "claude-chain");
const WORKSPACE_DIR = join(SCRIPTS_DIR, "..");

// Keep the dashboard from listing the developer's real Devin sessions.
process.env.SB_AGENTS_DEVIN_BIN = "sb-agents-test-no-devin";
// Force devin_available() to return True so tests that expect Devin UI
// entries pass even though the fake binary is not on PATH.
process.env.SB_DEVIN = "1";
// Same for the PR-link caches the dashboard writes on every recompute.
process.env.SB_AGENTS_PR_LINKS_CACHE = join(tmpdir(), "sb-agents-test-pr-links.json");
process.env.SB_AGENTS_LIVE_CACHE = join(tmpdir(), "sb-agents-test-live-cache.json");
process.env.SB_AGENTS_JIRA_CACHE = join(tmpdir(), "sb-agents-test-jira.json");
process.env.SB_AGENTS_JIRA_COLUMNS = join(tmpdir(), "sb-agents-test-jira-columns.json");
process.env.SB_AGENTS_ENV_FILE = join(tmpdir(), "sb-agents-test-no-such.env");
process.env.SB_AGENTS_PROMPT_HISTORY = join(tmpdir(), "sb-agents-test-prompt-history.json");
process.env.SB_AGENTS_REPO_ABBREVS = join(tmpdir(), "sb-agents-test-repo-abbrevs.json");
process.env.SB_AGENTS_DOCKER_BIN = "sb-agents-test-no-docker";
process.env.SB_AGENTS_DOCKER_PINS = join(tmpdir(), "sb-agents-test-docker-pins.json");
// Keep-awake state never touches the real ~/.claude file.
process.env.SB_AGENTS_AWAKE_STATE = join(tmpdir(), "sb-agents-test-awake.json");
// Same for the Anthropic usage endpoint behind the Jobs-tab rate limits.
process.env.SB_AGENTS_USAGE_POLL_SECS = "0";
// Same for sessions.db, which list_devin_sessions reads before shelling out.
process.env.SB_AGENTS_DEVIN_DATA_DIR = mkdtempSync(join(tmpdir(), "sb-agents-devin-"));

// ── Helpers ─────────────────────────────────────────────────────────────────

let fixtureDir: string;
let jobsDir: string;
let archiveDir: string;
let sidecarPath: string;
let archiveLogPath: string;

function makeJob(
  id: string,
  overrides: Record<string, unknown> = {},
): void {
  const dir = join(jobsDir, id);
  mkdirSync(dir, { recursive: true });
  const state = {
    state: "done",
    name: `Test job ${id.slice(0, 8)}`,
    nameSource: "auto",
    template: "claude",
    createdAt: "2026-06-15T10:00:00.000Z",
    updatedAt: "2026-06-15T10:05:00.000Z",
    sessionId: `${id}-session`,
    daemonShort: id.slice(0, 8),
    cwd: WORKSPACE_DIR,
    tokens: 100,
    ...overrides,
  };
  writeFileSync(join(dir, "state.json"), JSON.stringify(state, null, 2));
}

function writePins(ids: string[]): void {
  writeFileSync(join(jobsDir, "pins.json"), JSON.stringify(ids));
}

function writeGroups(groups: object[]): void {
  writeFileSync(join(jobsDir, "groups.json"), JSON.stringify(groups));
}

async function run(
  ...args: string[]
): Promise<{ stdout: string; stderr: string; exitCode: number }> {
  const { execaSync } = await import("execa");
  try {
    const result = execaSync(PYTHON, [SB_AGENTS_HELPER, ...args], {
      env: {
        ...process.env,
        SB_AGENTS_JOBS_DIR: jobsDir,
        SB_AGENTS_SIDECAR: sidecarPath,
        SB_AGENTS_ARCHIVE_DIR: archiveDir,
        SB_AGENTS_ARCHIVE_LOG: archiveLogPath,
      },
    });
    return { stdout: result.stdout, stderr: result.stderr, exitCode: 0 };
  } catch (err: any) {
    return {
      stdout: err.stdout || "",
      stderr: err.stderr || "",
      exitCode: err.exitCode ?? 1,
    };
  }
}

function readSidecar(): Record<string, any> {
  if (!existsSync(sidecarPath)) return {};
  return JSON.parse(readFileSync(sidecarPath, "utf8"));
}

// ── Setup / Teardown ────────────────────────────────────────────────────────

beforeEach(() => {
  fixtureDir = join(tmpdir(), `sb-agents-test-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
  jobsDir = join(fixtureDir, "jobs");
  archiveDir = join(fixtureDir, "jobs-archive");
  sidecarPath = join(fixtureDir, "aiw-agents-meta.json");
  archiveLogPath = join(fixtureDir, "aiw-agents-archive.log");
  mkdirSync(jobsDir, { recursive: true });
});

afterEach(() => {
  rmSync(fixtureDir, { recursive: true, force: true });
});

// ── Syntax ──────────────────────────────────────────────────────────────────

describe("script syntax", () => {
  it("sb-agents passes bash -n", async () => {
    const { execaSync } = await import("execa");
    execaSync("bash", ["-n", SB_AGENTS]);
  });

  it("sb-agents-helper.py passes py_compile", async () => {
    const { execaSync } = await import("execa");
    execaSync(PYTHON, ["-m", "py_compile", SB_AGENTS_HELPER]);
  });

  it("sb-agents-awake.py passes py_compile", async () => {
    const { execaSync } = await import("execa");
    execaSync(PYTHON, ["-m", "py_compile", SB_AGENTS_AWAKE]);
  });
});

// ── List ────────────────────────────────────────────────────────────────────

describe("list", () => {
  it("lists jobs sorted by date (newest first)", async () => {
    makeJob("aaaa1111", {
      name: "Old job",
      createdAt: "2026-06-01T10:00:00.000Z",
    });
    makeJob("bbbb2222", {
      name: "New job",
      createdAt: "2026-06-20T10:00:00.000Z",
    });

    const { stdout } = await run("list");
    const lines = stdout.split("\n").filter((l) => l.trim());
    expect(lines.length).toBe(2);
    expect(lines[0]).toContain("New job");
    expect(lines[1]).toContain("Old job");
  });

  it("filters by state", async () => {
    makeJob("aaaa1111", { name: "Done job", state: "done" });
    makeJob("bbbb2222", { name: "Failed job", state: "failed" });

    const { stdout } = await run("list", "--state", "failed");
    expect(stdout).toContain("Failed job");
    expect(stdout).not.toContain("Done job");
  });

  it("outputs JSON with --json", async () => {
    makeJob("aaaa1111", { name: "JSON test", state: "done" });

    const { stdout } = await run("list", "--json");
    const data = JSON.parse(stdout);
    expect(data).toHaveLength(1);
    expect(data[0].name).toBe("JSON test");
    expect(data[0].state).toBe("done");
    expect(data[0].id).toBe("aaaa1111");
  });

  it("shows chain clustering with --chain", async () => {
    makeJob("step1111", {
      name: "PROJ-123 Chain [1/3] 1 — First step",
      template: "bg",
      state: "done",
    });
    makeJob("step2222", {
      name: "PROJ-123 Chain [2/3] 2 — Second step",
      template: "bg",
      state: "done",
    });
    makeJob("step3333", {
      name: "PROJ-123 Chain [3/3] 3 — Third step",
      template: "bg",
      state: "blocked",
    });

    const { stdout } = await run("list", "--chain");
    expect(stdout).toContain("PROJ-123");
    expect(stdout).toContain("3/3 steps");
    expect(stdout).toContain("2 done");
    expect(stdout).toContain("1 blocked");
  });

  it("reports empty when no jobs exist", async () => {
    const { stdout } = await run("list");
    expect(stdout).toContain("No live jobs found");
  });

  it("filters by tag matching sidecar tags", async () => {
    makeJob("aaaa1111", { name: "Tagged job", state: "done" });
    makeJob("bbbb2222", { name: "Untagged job", state: "done" });
    writeFileSync(
      sidecarPath,
      JSON.stringify({ aaaa1111: { tags: ["keep"], category: "" } }),
    );

    const { stdout } = await run("list", "--tag", "keep");
    expect(stdout).toContain("Tagged job");
    expect(stdout).not.toContain("Untagged job");
  });

  it("filters by tag matching sidecar category", async () => {
    makeJob("aaaa1111", { name: "WCAG job", state: "done" });
    makeJob("bbbb2222", { name: "Other job", state: "done" });
    writeFileSync(
      sidecarPath,
      JSON.stringify({ aaaa1111: { tags: [], category: "WCAG" } }),
    );

    const { stdout } = await run("list", "--tag", "WCAG");
    expect(stdout).toContain("WCAG job");
    expect(stdout).not.toContain("Other job");
  });

  it("filters by tag matching auto-detected category from name", async () => {
    makeJob("aaaa1111", { name: "[WCAG] Fix something", state: "done" });
    makeJob("bbbb2222", { name: "Unrelated task", state: "done" });

    const { stdout } = await run("list", "--tag", "WCAG");
    expect(stdout).toContain("Fix something");
    expect(stdout).not.toContain("Unrelated task");
  });
});

// ── Tag ─────────────────────────────────────────────────────────────────────

describe("tag", () => {
  it("sets category on a job", async () => {
    makeJob("aaaa1111", { name: "Some job" });

    await run("tag", "aaaa1111", "--category", "WCAG");
    const sidecar = readSidecar();
    expect(sidecar["aaaa1111"].category).toBe("WCAG");
  });

  it("adds tags to a job", async () => {
    makeJob("aaaa1111", { name: "Some job" });

    await run("tag", "aaaa1111", "keep", "important");
    const sidecar = readSidecar();
    expect(sidecar["aaaa1111"].tags).toContain("keep");
    expect(sidecar["aaaa1111"].tags).toContain("important");
  });

  it("auto-categorizes based on name patterns", async () => {
    makeJob("wcag1111", { name: "[WCAG] Fix accessibility" });
    makeJob("pr111111", { name: "Review PR my-core#100" });
    makeJob("chain111", { name: "Some Chain [1/3] step" });
    makeJob("jira1111", { name: "PROJ-16872 Fix deploy" });
    makeJob("slack111", { name: "Slack catchup analysis" });
    makeJob("plain111", { name: "random task with no pattern" });

    const { stdout } = await run("tag", "--auto");
    const sidecar = readSidecar();

    expect(sidecar["wcag1111"].category).toBe("WCAG");
    expect(sidecar["chain111"].category).toBe("C");
    expect(sidecar["jira1111"].category).toBe("PROJ");
    expect(sidecar["slack111"].category).toBe("SLACK");
    // PR detection
    expect(sidecar["pr111111"].category).toBe("PR");
    // No match — should not be in sidecar
    expect(sidecar["plain111"]).toBeUndefined();
  });

  it("skips already-categorized jobs on --auto", async () => {
    makeJob("aaaa1111", { name: "[WCAG] Fix something" });
    // Pre-populate sidecar with a different category
    writeFileSync(
      sidecarPath,
      JSON.stringify({ aaaa1111: { category: "CUSTOM" } }),
    );

    await run("tag", "--auto");
    const sidecar = readSidecar();
    expect(sidecar["aaaa1111"].category).toBe("CUSTOM");
  });
});

// ── Archive ─────────────────────────────────────────────────────────────────

describe("archive", () => {
  it("dry-runs by default (does not move)", async () => {
    makeJob("aaaa1111", {
      name: "Old done job",
      state: "done",
      createdAt: "2026-05-01T10:00:00.000Z",
      updatedAt: "2026-05-01T10:05:00.000Z",
    });

    const { stdout } = await run("archive", "--older-than", "30d");
    expect(stdout).toContain("Dry run");
    expect(stdout).toContain("Would archive 1 job(s)");
    // Job should still be in place
    expect(existsSync(join(jobsDir, "aaaa1111", "state.json"))).toBe(true);
  });

  it("archives a specific job with --yes", async () => {
    makeJob("aaaa1111", {
      name: "Archive me",
      state: "done",
      createdAt: "2026-05-01T10:00:00.000Z",
    });

    const { stdout } = await run("archive", "aaaa1111", "--yes");
    expect(stdout).toContain("Archived");
    // Moved to archive
    expect(existsSync(join(jobsDir, "aaaa1111"))).toBe(false);
    expect(existsSync(join(archiveDir, "aaaa1111", "state.json"))).toBe(true);

    // Name should be updated with date prefix
    const archived = JSON.parse(
      readFileSync(join(archiveDir, "aaaa1111", "state.json"), "utf8"),
    );
    expect(archived.name).toMatch(/^26-05-01\b/);

    // Sidecar should record originalName
    const sidecar = readSidecar();
    expect(sidecar["aaaa1111"].originalName).toBe("Archive me");
    expect(sidecar["aaaa1111"].archivedAt).toBeTruthy();

    // Archive log should exist
    expect(existsSync(archiveLogPath)).toBe(true);
    const log = readFileSync(archiveLogPath, "utf8");
    expect(log).toContain("ARCHIVE aaaa1111");
  });

  it("skips pinned jobs in bulk archive", async () => {
    makeJob("pinned11", {
      name: "Pinned job",
      state: "done",
      updatedAt: "2026-05-01T10:00:00.000Z",
    });
    writePins(["pinned11"]);

    const { stdout } = await run("archive", "--older-than", "1d", "--yes");
    expect(stdout).toContain("No jobs eligible");
    expect(existsSync(join(jobsDir, "pinned11"))).toBe(true);
  });

  it("skips jobs tagged 'keep'", async () => {
    makeJob("keep1111", {
      name: "Keep this",
      state: "done",
      updatedAt: "2026-05-01T10:00:00.000Z",
    });
    writeFileSync(
      sidecarPath,
      JSON.stringify({ keep1111: { tags: ["keep"] } }),
    );

    const { stdout } = await run("archive", "--older-than", "1d", "--yes");
    expect(stdout).toContain("No jobs eligible");
  });

  it("skips non-terminal jobs in bulk archive", async () => {
    makeJob("working1", {
      name: "Still working",
      state: "working",
      updatedAt: "2026-05-01T10:00:00.000Z",
    });

    const { stdout } = await run("archive", "--older-than", "1d", "--yes");
    expect(stdout).toContain("No jobs eligible");
  });

  it("skips external-project jobs in bulk archive", async () => {
    makeJob("ext11111", {
      name: "Other research",
      state: "done",
      updatedAt: "2026-05-01T10:00:00.000Z",
      cwd: "/Users/someone/projects/other/other-project",
    });

    const { stdout } = await run("archive", "--older-than", "1d", "--yes");
    expect(stdout).toContain("No jobs eligible");
    expect(stdout).toContain("external-project");
    expect(existsSync(join(jobsDir, "ext11111"))).toBe(true);
  });

  it("archives external-project jobs when targeted by ID", async () => {
    makeJob("ext22222", {
      name: "Other research",
      state: "done",
      cwd: "/Users/someone/projects/other/other-project",
    });

    const { stdout } = await run("archive", "ext22222", "--yes");
    expect(stdout).toContain("Archived");
    expect(existsSync(join(jobsDir, "ext22222"))).toBe(false);
    expect(existsSync(join(archiveDir, "ext22222", "state.json"))).toBe(true);
  });
});

// ── Restore ─────────────────────────────────────────────────────────────────

describe("restore", () => {
  it("restores an archived job with original name", async () => {
    // Set up an archived job
    const archiveJobDir = join(archiveDir, "aaaa1111");
    mkdirSync(archiveJobDir, { recursive: true });
    writeFileSync(
      join(archiveJobDir, "state.json"),
      JSON.stringify({
        state: "done",
        name: "26-05-01 [WCAG] Fix something",
        createdAt: "2026-05-01T10:00:00.000Z",
        sessionId: "aaaa1111-session",
      }),
    );
    writeFileSync(
      sidecarPath,
      JSON.stringify({
        aaaa1111: {
          originalName: "Fix something",
          archivedAt: "2026-06-01T00:00:00Z",
          category: "WCAG",
        },
      }),
    );

    const { stdout } = await run("restore", "aaaa1111");
    expect(stdout).toContain("Restored");
    expect(stdout).toContain("Fix something");

    // Job should be back in live dir
    expect(existsSync(join(jobsDir, "aaaa1111", "state.json"))).toBe(true);
    expect(existsSync(join(archiveDir, "aaaa1111"))).toBe(false);

    // Name should be restored
    const restored = JSON.parse(
      readFileSync(join(jobsDir, "aaaa1111", "state.json"), "utf8"),
    );
    expect(restored.name).toBe("Fix something");

    // Sidecar should be cleaned up
    const sidecar = readSidecar();
    expect(sidecar["aaaa1111"]?.archivedAt).toBeUndefined();
    expect(sidecar["aaaa1111"]?.originalName).toBeUndefined();
  });
});

// ── Prompts ─────────────────────────────────────────────────────────────────

describe("prompts", () => {
  function writeTranscript(entries: unknown[]): string {
    const tPath = join(fixtureDir, "session.jsonl");
    writeFileSync(
      tPath,
      entries.map((e) => JSON.stringify(e)).join("\n") + "\n",
    );
    return tPath;
  }

  function standardTranscript(): string {
    return writeTranscript([
      {
        type: "user",
        isMeta: true,
        message: { role: "user", content: "<system-reminder> session named" },
      },
      { type: "user", message: { role: "user", content: "First real prompt" } },
      {
        type: "assistant",
        message: {
          role: "assistant",
          content: [{ type: "text", text: "assistant reply" }],
        },
      },
      {
        type: "user",
        message: {
          role: "user",
          content: [
            { type: "tool_result", tool_use_id: "t1", content: "tool output" },
          ],
        },
      },
      {
        type: "user",
        message: {
          role: "user",
          content:
            "<task-notification>\n<task-id>abc</task-id>\n</task-notification>",
        },
      },
      {
        type: "user",
        isSidechain: true,
        message: { role: "user", content: "subagent-only prompt" },
      },
      {
        type: "user",
        message: {
          role: "user",
          content: [
            {
              type: "text",
              text: "[Request interrupted by user]\nSecond real prompt <system-reminder>injected noise</system-reminder>",
            },
          ],
        },
      },
      {
        type: "user",
        message: {
          role: "user",
          content: "<local-command-stdout>stdout echo</local-command-stdout>",
        },
      },
    ]);
  }

  it("extracts only user-typed prompts, in order", async () => {
    const tPath = standardTranscript();
    makeJob("prompt11", { linkScanPath: tPath });
    const { stdout, exitCode } = await run("prompts", "prompt11", "--json");
    expect(exitCode).toBe(0);
    const data = JSON.parse(stdout);
    expect(data.prompts).toEqual(["First real prompt", "Second real prompt"]);
    expect(data.id).toBe("prompt11");
  });

  it("truncates long prompts via --max-chars", async () => {
    const tPath = writeTranscript([
      { type: "user", message: { role: "user", content: "x".repeat(50) } },
    ]);
    makeJob("prompt22", { linkScanPath: tPath });
    const { stdout } = await run(
      "prompts", "prompt22", "--json", "--max-chars", "10",
    );
    const data = JSON.parse(stdout);
    expect(data.prompts[0]).toBe("x".repeat(10) + " …[truncated]");
  });

  it("errors when no transcript exists", async () => {
    makeJob("prompt33", { linkScanPath: join(fixtureDir, "missing.jsonl") });
    const { stderr, exitCode } = await run("prompts", "prompt33");
    expect(exitCode).toBe(1);
    expect(stderr).toContain("no transcript");
  });

  it("reads prompts for archived jobs too", async () => {
    const tPath = standardTranscript();
    const dir = join(archiveDir, "prompt44");
    mkdirSync(dir, { recursive: true });
    writeFileSync(
      join(dir, "state.json"),
      JSON.stringify({ state: "done", name: "Archived", linkScanPath: tPath }),
    );
    const { stdout, exitCode } = await run("prompts", "prompt44", "--json");
    expect(exitCode).toBe(0);
    expect(JSON.parse(stdout).prompts).toHaveLength(2);
  });
});

// ── Rename ──────────────────────────────────────────────────────────────────

describe("rename", () => {
  it("renames a terminal job and records sidecar + log", async () => {
    makeJob("rename11", { name: "old name", state: "done" });
    const { stdout, exitCode } = await run(
      "rename", "rename11", "[AIW]", "new", "name",
    );
    expect(exitCode).toBe(0);
    expect(stdout).toContain("Renamed");
    const state = JSON.parse(
      readFileSync(join(jobsDir, "rename11", "state.json"), "utf8"),
    );
    expect(state.name).toBe("[AIW] new name");
    expect(state.nameSource).toBe("user");
    expect(readSidecar()["rename11"].originalName).toBe("old name");
    expect(readFileSync(archiveLogPath, "utf8")).toContain("RENAME rename11");
  });

  it("refuses a non-terminal job without --force", async () => {
    makeJob("rename22", { name: "busy job", state: "working" });
    const { stderr, exitCode } = await run("rename", "rename22", "renamed");
    expect(exitCode).toBe(1);
    expect(stderr).toContain("non-terminal");
    const state = JSON.parse(
      readFileSync(join(jobsDir, "rename22", "state.json"), "utf8"),
    );
    expect(state.name).toBe("busy job");
  });

  it("renames a non-terminal job with --force", async () => {
    makeJob("rename33", { name: "busy job", state: "working" });
    const { exitCode } = await run("rename", "rename33", "--force", "renamed");
    expect(exitCode).toBe(0);
    const state = JSON.parse(
      readFileSync(join(jobsDir, "rename33", "state.json"), "utf8"),
    );
    expect(state.name).toBe("renamed");
  });

  it("syncs sidecar category from a [CAT] name prefix", async () => {
    makeJob("rename66", { name: "old", state: "done" });
    await run("rename", "rename66", "[AIW] tooling job");
    expect(readSidecar()["rename66"].category).toBe("AIW");
  });

  it("leaves sidecar category untouched without a [CAT] prefix", async () => {
    makeJob("rename77", { name: "old", state: "done" });
    writeFileSync(
      sidecarPath,
      JSON.stringify({ rename77: { category: "PROJ" } }),
    );
    await run("rename", "rename77", "untagged new name");
    expect(readSidecar()["rename77"].category).toBe("PROJ");
  });

  it("keeps the earliest originalName across repeated renames", async () => {
    makeJob("rename44", { name: "first", state: "done" });
    await run("rename", "rename44", "second");
    await run("rename", "rename44", "third");
    expect(readSidecar()["rename44"].originalName).toBe("first");
  });

  it("renames an archived job", async () => {
    const dir = join(archiveDir, "rename55");
    mkdirSync(dir, { recursive: true });
    writeFileSync(
      join(dir, "state.json"),
      JSON.stringify({ state: "done", name: "archived old" }),
    );
    const { exitCode } = await run("rename", "rename55", "archived new");
    expect(exitCode).toBe(0);
    const state = JSON.parse(readFileSync(join(dir, "state.json"), "utf8"));
    expect(state.name).toBe("archived new");
  });
});

// ── Zombies ─────────────────────────────────────────────────────────────────

describe("zombies", () => {
  it("lists blocked and working jobs", async () => {
    makeJob("zombie11", { name: "Stuck job", state: "blocked" });
    makeJob("zombie22", { name: "Hanging job", state: "working" });
    makeJob("healthy1", { name: "Done job", state: "done" });

    const { stdout } = await run("zombies");
    expect(stdout).toContain("2 zombie job(s)");
    expect(stdout).toContain("Stuck job");
    expect(stdout).toContain("Hanging job");
    expect(stdout).not.toContain("Done job");
  });

  it("reports no zombies when none exist", async () => {
    makeJob("healthy1", { name: "Done job", state: "done" });

    const { stdout } = await run("zombies");
    expect(stdout).toContain("No zombie jobs found");
  });
});

// ── Pins ────────────────────────────────────────────────────────────────────

describe("pins", () => {
  it("shows pinned jobs and detects orphans", async () => {
    makeJob("real1111", { name: "Real pinned job", state: "done" });
    writePins(["real1111", "gone1111"]);

    const { stdout } = await run("pins");
    expect(stdout).toContain("Real pinned job");
    expect(stdout).toContain("ORPHANED");
    expect(stdout).toContain("1 orphaned pin(s)");
  });

  it("handles empty pins", async () => {
    const { stdout } = await run("pins");
    expect(stdout).toContain("No pinned jobs");
  });
});

// ── Doctor ──────────────────────────────────────────────────────────────────

describe("doctor", () => {
  it("passes with healthy data", async () => {
    makeJob("aaaa1111", { name: "Good job", state: "done" });
    writePins([]);

    const { stdout } = await run("doctor");
    // Category registry warning is expected (test env won't have it at the
    // workspace path) — but no other issues
    expect(stdout).toContain("Scanned 1 live job(s)");
  });

  it("detects missing required fields", async () => {
    const dir = join(jobsDir, "bad11111");
    mkdirSync(dir, { recursive: true });
    writeFileSync(
      join(dir, "state.json"),
      JSON.stringify({ state: "done" }),
    );

    const { stdout } = await run("doctor");
    expect(stdout).toContain("missing required fields");
  });

  it("detects orphaned pins", async () => {
    makeJob("real1111", { name: "Real job", state: "done" });
    writePins(["real1111", "ghost111"]);

    const { stdout } = await run("doctor");
    expect(stdout).toContain("orphaned");
  });
});

// ── Archive round-trip ──────────────────────────────────────────────────────

describe("archive → restore round-trip", () => {
  it("preserves state.json content through archive and restore", async () => {
    makeJob("round111", {
      name: "Round trip test",
      state: "done",
      createdAt: "2026-05-01T10:00:00.000Z",
      tokens: 5000,
    });

    // Read original
    const original = JSON.parse(
      readFileSync(join(jobsDir, "round111", "state.json"), "utf8"),
    );

    // Archive
    await run("archive", "round111", "--yes");
    expect(existsSync(join(jobsDir, "round111"))).toBe(false);
    expect(existsSync(join(archiveDir, "round111"))).toBe(true);

    // Restore
    await run("restore", "round111");
    expect(existsSync(join(jobsDir, "round111"))).toBe(true);
    expect(existsSync(join(archiveDir, "round111"))).toBe(false);

    // Verify restored content matches original
    const restored = JSON.parse(
      readFileSync(join(jobsDir, "round111", "state.json"), "utf8"),
    );
    expect(restored.name).toBe(original.name);
    expect(restored.state).toBe(original.state);
    expect(restored.tokens).toBe(original.tokens);
    expect(restored.createdAt).toBe(original.createdAt);
  });
});

// ── Auto-categorize patterns ────────────────────────────────────────────────

describe("auto-categorize regex patterns", () => {
  const cases: Array<[string, string]> = [
    ["[WCAG] Fix release on ACME", "WCAG"],
    ["[API] unblocked greptile issues", "API"],
    ["[AIW] [CLAUDE] Clean up agents", "AIW"],
    ["PROJ-16872 Moradainn audit", "PROJ"],
    ["CORE-1234 Fix something", "CORE"],
    ["Review PR my-core#100", "PR"],
    ["code review for auth module", "REVIEW"],
    ["standup generation", "INSIGHTS"],
    ["Slack catchup analysis", "SLACK"],
    ["Some Chain [1/3] step", "C"],
    ["pr #12 errors", "PR"],
    ["random task no pattern", ""],
  ];

  for (const [input, expected] of cases) {
    it(`"${input}" → ${expected || "(none)"}`, async () => {
      makeJob("test1111", { name: input });

      const { stdout } = await run("list", "--json");
      const data = JSON.parse(stdout);
      expect(data[0].category).toBe(expected);
    });
  }
});

// ── sb bg ──────────────────────────────────────────────────────────────────

describe("sb bg", () => {
  it("passes bash -n syntax check", async () => {
    const { execaSync } = await import("execa");
    execaSync("bash", ["-n", SB_BG]);
  });

  it("dry-run formats name as [CAT] name", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync("bash", [SB_BG, "--dry-run", "WCAG", "Fix accessibility", "prompt text"]);
    expect(result.stdout).toContain("agent name: [WCAG] Fix accessibility");
    expect(result.stdout).toContain("category: WCAG");
  });

  it("dry-run accepts Jira keys as categories", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync("bash", [SB_BG, "--dry-run", "PROJ-16872", "Fix deploy", "prompt"]);
    expect(result.stdout).toContain("agent name: [PROJ-16872] Fix deploy");
  });

  it("--devin dry-run shows the devin command without launching", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync("bash", [SB_BG, "--devin", "--dry-run", "WCAG", "Audit", "prompt text"]);
    expect(result.stdout).toContain("backend: devin");
    expect(result.stdout).toContain("--permission-mode dangerous --respect-workspace-trust false -p \"## Task");
    expect(result.stdout).toContain("agent name: [WCAG] Audit");
  });

  it("--devin dry-run omits the permission mode when SB_AGENTS_DEVIN_ARGS is empty", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync("bash", [SB_BG, "--devin", "--dry-run", "WCAG", "Audit", "prompt text"], {
      env: { ...process.env, SB_AGENTS_DEVIN_ARGS: "" },
    });
    expect(result.stdout).toContain("-p \"## Task");
    expect(result.stdout).not.toContain("--permission-mode");
  });

  it("rejects --dry-run placed after the positionals without launching", async () => {
    const { execaSync } = await import("execa");
    try {
      execaSync("bash", [SB_BG, "WCAG", "name", "prompt", "--dry-run"]);
      expect.fail("should have thrown");
    } catch (err: any) {
      expect(err.exitCode).toBe(1);
      expect(err.stderr).toContain("must come before CATEGORY");
      expect(err.stdout).not.toContain("Launching");
    }
  });

  it("rejects --devin placed after the positionals without launching", async () => {
    const { execaSync } = await import("execa");
    try {
      execaSync("bash", [SB_BG, "WCAG", "name", "prompt", "--devin"]);
      expect.fail("should have thrown");
    } catch (err: any) {
      expect(err.exitCode).toBe(1);
      expect(err.stderr).toContain("'--devin' must come before CATEGORY");
      expect(err.stdout).not.toContain("Launching");
    }
  });

  it("allows a flag name mentioned mid-prompt", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync("bash", [SB_BG, "--dry-run", "WCAG", "name", "explain the --devin flag"]);
    expect(result.stdout).toContain("prompt: explain the --devin flag");
  });

  it("--devin still validates the category", async () => {
    const { execaSync } = await import("execa");
    try {
      execaSync("bash", [SB_BG, "--devin", "--dry-run", "BOGUS", "name", "prompt"]);
      expect.fail("should have thrown");
    } catch (err: any) {
      expect(err.exitCode).toBe(1);
      expect(err.stderr).toContain("unknown category");
    }
  });

  it("rejects invalid categories", async () => {
    const { execaSync } = await import("execa");
    try {
      execaSync("bash", [SB_BG, "--dry-run", "BOGUS", "name", "prompt"]);
      expect.fail("should have thrown");
    } catch (err: any) {
      expect(err.exitCode).toBe(1);
      expect(err.stderr).toContain("unknown category");
    }
  });

  it("rejects too few arguments", async () => {
    const { execaSync } = await import("execa");
    try {
      execaSync("bash", [SB_BG, "WCAG", "name-only"]);
      expect.fail("should have thrown");
    } catch (err: any) {
      expect(err.exitCode).toBe(1);
      expect(err.stderr).toContain("requires CATEGORY, NAME, and PROMPT");
    }
  });

  it("launches nothing in a folder Claude Code does not trust, with no terminal to ask on", async () => {
    const { execaSync } = await import("execa");
    const tmp = mkdtempSync(join(tmpdir(), "sb-bg-trust-"));
    const bin = join(tmp, "bin");
    const log = join(tmp, "calls.log");
    mkdirSync(bin);
    writeFileSync(join(bin, "claude"), `#!/bin/sh\necho "claude $*" >> "${log}"\n`, { mode: 0o755 });
    try {
      execaSync("bash", [SB_BG, "WCAG", "name", "prompt"], {
        cwd: tmp,
        env: {
          PATH: `${bin}:${process.env.PATH}`,
          SB_AGENTS_CLAUDE_CONFIG: join(tmp, "claude.json"),
        },
      });
      expect.fail("should have thrown");
    } catch (err: any) {
      expect(err.exitCode).toBe(1);
      expect(err.stderr).toContain("Not launched: Claude Code does not trust this folder");
      // Neither the trust prompt (it needs a terminal) nor the job was started.
      expect(existsSync(log)).toBe(false);
    } finally {
      rmSync(tmp, { recursive: true, force: true });
    }
  });
});

// ── Dash ───────────────────────────────────────────────────────────────────

async function runDash(
  ...args: string[]
): Promise<{ stdout: string; stderr: string; exitCode: number }> {
  const { execaSync } = await import("execa");
  try {
    const result = execaSync(
      PYTHON,
      [SB_AGENTS_DASH, ...args],
      {
        env: {
          ...process.env,
          // Keep the developer's ~/.claude dash prefs (hidden columns) out.
          HOME: mkdtempSync(join(tmpdir(), "sb-agents-test-home-")),
          SB_AGENTS_JOBS_DIR: jobsDir,
          SB_AGENTS_SIDECAR: sidecarPath,
          SB_AGENTS_ARCHIVE_DIR: archiveDir,
          SB_AGENTS_ARCHIVE_LOG: archiveLogPath,
        },
      },
    );
    return {
      stdout: result.stdout,
      stderr: result.stderr,
      exitCode: 0,
    };
  } catch (err: any) {
    return {
      stdout: err.stdout || "",
      stderr: err.stderr || "",
      exitCode: err.exitCode ?? 1,
    };
  }
}

describe("dash", () => {
  it("sb-agents-dash.py passes py_compile", async () => {
    const { execaSync } = await import("execa");
    execaSync(PYTHON, ["-m", "py_compile", SB_AGENTS_DASH]);
  });

  it("cursor navigation unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_NAV_TESTS]);
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  });

  it("tab strip focus unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_TAB_FOCUS_TESTS]);
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  });

  it("menu navigation unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_MENU_NAV_TESTS]);
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  });

  it("job group unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_GROUPS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("nested chain rows unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_NESTED_CHAINS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("queued-after-job unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_QUEUE_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("held-job queue row unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_QUEUE_HOLD_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("parked-job model change unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_PARKED_MODEL_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("move-to-a-queue action unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_QUEUE_MOVE_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("straight-line queue and reorder unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_QUEUE_REORDER_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("park-chain-in-queue unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_QUEUE_CHAIN_PARK_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("devin session unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_DEVIN_TESTS]);
    expect(result.stderr).toContain("OK");
  }, 30_000);

  it("devin CLI subcommand unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [CLI_DEVIN_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("devin needs-input detection unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_DEVIN_INPUT_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("devin prompt wrapping unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DEVIN_PROMPT_WRAP_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("rate-limit segment unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_RATE_TESTS]);
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  });

  it("effort segment unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_EFFORT_TESTS]);
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  });

  it("job model override unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_JOB_MODEL_OVERRIDE_TESTS]);
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  });

  it("job mode unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_JOB_MODE_TESTS]);
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  });

  it("Devin off setting unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_DEVIN_OFF_TESTS]);
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  });

  it("Claude Code trust unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [TRUST_TESTS]);
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  });

  it("auto-refresh unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_REFRESH_TESTS]);
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  });

  it("activity tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_ACTIVITY_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("turn hook and job state tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [TURNS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("stuck job state tests pass (hung background shell)", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [BG_STUCK_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("stuck job answer tests pass (W dialog, marks, sb agents-cli stuck)", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [STUCK_ANSWERS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("sidekick installer tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [SIDEKICK_INSTALL_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("pause / resume unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_PAUSE_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("done mark unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_DONE_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("job table column layout unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_COLUMNS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("prioritize toggle unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_PRIORITIZE_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("sort tiebreak (newest opened first) unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_SORT_TIEBREAK_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("opened sort (opened time only, queues by their newest job) unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_SORT_OPENED_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("job scope (this project / all projects) unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_SCOPE_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("editor copy unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_EDITOR_COPY_TESTS]);
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  });

  it("editor prompt history unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_EDITOR_HISTORY_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("prompt template unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_PROMPT_TEMPLATES_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("editor vim mode unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_EDITOR_VIM_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("editor key-encoding unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_EDITOR_KEYS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("editor unicode (emoji paste) unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_EDITOR_UNICODE_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("editor flicker (single refresh per keystroke) unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_EDITOR_FLICKER_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("settings menu unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_SETTINGS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("username setting unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_USERNAME_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("jira credentials setting unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_JIRA_CREDENTIALS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("group-by picker unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_GROUP_PICKER_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("actions menu unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_ACTIONS_MENU_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("modal submenu unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_MODAL_MENUS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("run-chain unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_RUN_CHAIN_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("view-mode (sort/group) persistence unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_VIEW_MODE_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("PRs tab unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_PRS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("Docker tab unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_DOCKER_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("Docker data layer unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DOCKER_DATA_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("chain launcher data layer unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [CHAINS_DATA_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("launched-by links (chain step → launching job) unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [LAUNCHED_BY_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("saved views data layer unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [VIEWS_DATA_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("branch data layer (git branches, tags, switch, merge) unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [BRANCHES_DATA_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("branch name focus stop and branch modal unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_BRANCH_MODAL_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("saved views save / load boxes unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_SAVED_VIEWS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("new code: restart notice unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_RESTART_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("dashboard part layout (sb-agents-dash/, at most 1000 lines a file) tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_PARTS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("Jobs-tab undo / redo (u, Ctrl-Y) unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_UNDO_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("memory modal (m) and its Apps list unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_MEMORY_MODAL_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("chain launcher modal (H) unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_CHAIN_LAUNCHER_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("chain launcher entry points (H, menus, Chains button) unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_CHAIN_ENTRY_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("pending chain steps (queued rows) unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_CHAIN_PENDING_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("chain as a queue step: start, follow and settle (helper) unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [CHAIN_QUEUE_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("chain as a queue step: header row, steps and actions (dash) unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_QUEUED_CHAIN_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("keep-awake backend (awake button) unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [AWAKE_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("keep-awake button and menu unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_AWAKE_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("view chips (emoji, folded form, chain emoji overlay) unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_VIEW_CHIPS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("Jobs tab Devin row unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_DEVIN_ROW_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("PRs tab Slack thread modal unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_SLACK_THREAD_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("PRs tab PR diff review modal unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_PR_DIFF_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("Jira client unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [JIRA_CLIENT_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("Jira board unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [JIRA_BOARD_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("SGR mouse decoding unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_SGR_MOUSE_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("Jira tab unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_JIRA_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("Jira tab edit/comments unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_JIRA_EDIT_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("Jira transitions/assignee helper unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [JIRA_CHANGE_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("Jira tab transitions/assignee unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_JIRA_CHANGE_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("Jira tab modal unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_JIRA_MODAL_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("Jira tab jobs/PRs bridge unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_JIRA_LINKS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("Jira tab prioritise/board ergonomics unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_JIRA_BOARD_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("Jira tab ticket group unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_JIRA_GROUPS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("PR links unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_PR_LINKS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("Jobs-tab PR review/fix action unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_JOB_PR_ACTIONS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("PR link sources and Jira bridge unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_PR_LINKS_SOURCES_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("full-name wrap (w) and group-picker name block unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_FULL_NAME_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("original-prompt view (i) and name-column setting unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_NAME_DISPLAY_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("search -term exclusion unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_SEARCH_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("help overlay / search unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_HELP_SEARCH_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("doctor PR-link checks, cache pruning and pr-for tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [CLI_DOCTOR_PRS_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("CLI doctor Jira checks and link/unlink/jira-for unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [CLI_DOCTOR_JIRA_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("PR state (checks column, fix job) unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_PR_STATE_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("PR grouping, pr: filter and prs sort unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DASH_PR_GROUPING_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("sb-agents-devin-statusline.py passes py_compile", async () => {
    const { execaSync } = await import("execa");
    execaSync(PYTHON, ["-m", "py_compile", DEVIN_STATUSLINE]);
  });

  it("devin statusline unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [DEVIN_STATUSLINE_TESTS]);
    expect(result.stderr).toContain("OK");
  });

  it("--render-json produces valid JSON rows", async () => {
    makeJob("aaaa1111", { name: "Alpha", state: "done" });
    makeJob("bbbb2222", { name: "Beta", state: "failed" });

    const { stdout } = await runDash("--render-json");
    const rows = JSON.parse(stdout);
    expect(rows).toHaveLength(2);
    expect(rows.every((r: any) => r.kind === "job")).toBe(true);
    expect(rows.every((r: any) => r.selectable)).toBe(true);
  });

  it("sorts by date (newest first) by default", async () => {
    makeJob("old11111", {
      name: "Old",
      createdAt: "2026-06-01T10:00:00.000Z",
    });
    makeJob("new11111", {
      name: "New",
      createdAt: "2026-07-20T10:00:00.000Z",
    });

    const { stdout } = await runDash("--render-json");
    const rows = JSON.parse(stdout);
    expect(rows[0].name).toBe("New");
    expect(rows[1].name).toBe("Old");
  });

  it("sorts by name alphabetically", async () => {
    makeJob("aaaa1111", { name: "Zebra" });
    makeJob("bbbb2222", { name: "Apple" });

    const { stdout } = await runDash(
      "--render-json", "--sort", "name",
    );
    const rows = JSON.parse(stdout);
    expect(rows[0].name).toBe("Apple");
    expect(rows[1].name).toBe("Zebra");
  });

  it("--sort manual follows order.json", async () => {
    makeJob("aaaa1111", { name: "Alpha" });
    makeJob("bbbb2222", { name: "Beta" });
    makeJob("cccc3333", { name: "Gamma" });
    writeFileSync(
      join(jobsDir, "order.json"),
      JSON.stringify(["cccc3333", "aaaa1111", "bbbb2222"]),
    );

    const { stdout } = await runDash("--render-json", "--sort", "manual");
    const rows = JSON.parse(stdout);
    expect(rows.map((r: any) => r.name)).toEqual(["Gamma", "Alpha", "Beta"]);
  });

  it("filters with fuzzy match", async () => {
    makeJob("aaaa1111", { name: "Fix deploy bug" });
    makeJob("bbbb2222", { name: "Slack catchup" });

    const { stdout } = await runDash(
      "--render-json", "--filter", "dep",
    );
    const rows = JSON.parse(stdout);
    expect(rows).toHaveLength(1);
    expect(rows[0].name).toBe("Fix deploy bug");
  });

  it("filter excludes -terms", async () => {
    makeJob("aaaa1111", { name: "Fix deploy bug" });
    makeJob("bbbb2222", { name: "Deploy slack sync" });

    const { stdout } = await runDash(
      "--render-json", "--filter", "dep -slack",
    );
    const rows = JSON.parse(stdout);
    expect(rows).toHaveLength(1);
    expect(rows[0].name).toBe("Fix deploy bug");
  });

  it("chain grouping collapses steps", async () => {
    makeJob("step1111", {
      name: "PROJ Chain [1/3] First",
      template: "bg",
      state: "done",
    });
    makeJob("step2222", {
      name: "PROJ Chain [2/3] Second",
      template: "bg",
      state: "done",
    });
    makeJob("step3333", {
      name: "PROJ Chain [3/3] Third",
      template: "bg",
      state: "blocked",
    });
    makeJob("solo1111", { name: "Solo job", state: "done" });

    const { stdout } = await runDash(
      "--render-json", "--group", "chain",
    );
    const rows = JSON.parse(stdout);
    const header = rows.find(
      (r: any) => r.kind === "chain_header",
    );
    expect(header).toBeDefined();
    expect(header.name).toBe("PROJ");
    expect(header.step_count).toBe(3);
    expect(header.total).toBe(3);
    expect(header.summary).toContain("1 blocked");
    expect(header.summary).toContain("2 done");
    expect(header.step_ids).toHaveLength(3);
    // Steps not shown (collapsed)
    const steps = rows.filter(
      (r: any) => r.kind === "chain_step",
    );
    expect(steps).toHaveLength(0);
    // Solo job still present
    const solo = rows.find(
      (r: any) => r.name === "Solo job",
    );
    expect(solo).toBeDefined();
  });

  it("chain grouping detects bare [n/m] format", async () => {
    makeJob("bare1111", {
      name: "My Task [1/2] First step",
      template: "bg",
      state: "done",
    });
    makeJob("bare2222", {
      name: "My Task [2/2] Second step",
      template: "bg",
      state: "done",
    });

    const { stdout } = await runDash(
      "--render-json", "--group", "chain",
    );
    const rows = JSON.parse(stdout);
    const header = rows.find(
      (r: any) => r.kind === "chain_header",
    );
    expect(header).toBeDefined();
    expect(header.name).toBe("My Task");
    expect(header.step_count).toBe(2);
  });

  it("chain grouping expands when requested", async () => {
    makeJob("step1111", {
      name: "PROJ Chain [1/2] First",
      template: "bg",
      state: "done",
    });
    makeJob("step2222", {
      name: "PROJ Chain [2/2] Second",
      template: "bg",
      state: "done",
    });

    const { stdout } = await runDash(
      "--render-json", "--group", "chain", "--expand-chains",
    );
    const rows = JSON.parse(stdout);
    const header = rows.find(
      (r: any) => r.kind === "chain_header",
    );
    expect(header).toBeDefined();
    expect(header.expanded).toBe(true);
    const steps = rows.filter(
      (r: any) => r.kind === "chain_step",
    );
    expect(steps).toHaveLength(2);
    expect(steps[0].indent).toBe(1);
  });

  it("job groups fold their members under a header", async () => {
    makeJob("grpa1111", {
      name: "Group member A", createdAt: "2026-06-15T10:00:00.000Z",
    });
    makeJob("grpb2222", {
      name: "Group member B", createdAt: "2026-06-15T11:00:00.000Z",
    });
    makeJob("lone3333", {
      name: "Standalone", createdAt: "2026-06-15T12:00:00.000Z",
    });
    writeGroups([{
      id: "g1234567", name: "My group",
      created: "2026-06-15T09:00:00.000Z",
      jobs: ["grpa1111", "grpb2222", "missing99"],
    }]);

    const { stdout } = await runDash(
      "--render-json", "--expand-groups",
    );
    const rows = JSON.parse(stdout);
    expect(rows.map((r: any) => r.kind)).toEqual([
      "job", "jobgroup_header", "jobgroup_member", "jobgroup_member",
    ]);
    const header = rows[1];
    expect(header.id).toBe("jobgroup:g1234567");
    expect(header.name).toBe("My group");
    expect(header.expanded).toBe(true);
    expect(header.member_count).toBe(2);
    expect(header.member_rows).toBeUndefined();
    expect(rows[2].id).toBe("grpb2222");
    expect(rows[2].indent).toBe(1);

    const collapsed = JSON.parse(
      (await runDash("--render-json")).stdout,
    );
    expect(collapsed.map((r: any) => r.kind)).toEqual([
      "job", "jobgroup_header",
    ]);
    expect(collapsed[1].expanded).toBe(false);
  });

  it("category grouping adds section headers", async () => {
    makeJob("wcag1111", {
      name: "[WCAG] Fix a11y",
      state: "done",
    });
    makeJob("slack111", {
      name: "Slack catchup",
      state: "done",
    });

    const { stdout } = await runDash(
      "--render-json", "--group", "category",
    );
    const rows = JSON.parse(stdout);
    const headers = rows.filter(
      (r: any) => r.kind === "group_header",
    );
    expect(headers.length).toBeGreaterThanOrEqual(2);
    expect(
      headers.some((h: any) => h.name.includes("WCAG")),
    ).toBe(true);
    expect(
      headers.every((h: any) => h.selectable && h.collapsible),
    ).toBe(true);
  });

  it("pinned flag is set from pins.json", async () => {
    makeJob("pin11111", { name: "Pinned job" });
    makeJob("free1111", { name: "Free job" });
    writePins(["pin11111"]);

    const { stdout } = await runDash("--render-json");
    const rows = JSON.parse(stdout);
    const pinned = rows.find(
      (r: any) => r.id === "pin11111",
    );
    const free = rows.find(
      (r: any) => r.id === "free1111",
    );
    expect(pinned.pinned).toBe(true);
    expect(free.pinned).toBe(false);
  });

  it("pinned jobs sort to the top under date sort", async () => {
    makeJob("newer111", {
      name: "Newer unpinned",
      createdAt: "2026-07-20T10:00:00.000Z",
    });
    makeJob("older111", {
      name: "Older pinned",
      createdAt: "2026-06-01T10:00:00.000Z",
    });
    writePins(["older111"]);

    const { stdout } = await runDash("--render-json");
    const rows = JSON.parse(stdout);
    expect(rows[0].id).toBe("older111");
    expect(rows[1].id).toBe("newer111");
  });

  it("pinned jobs sort to the top under name sort", async () => {
    makeJob("aaaa1111", { name: "Apple" });
    makeJob("bbbb2222", { name: "Zebra" });
    writePins(["bbbb2222"]);

    const { stdout } = await runDash(
      "--render-json", "--sort", "name",
    );
    const rows = JSON.parse(stdout);
    expect(rows[0].name).toBe("Zebra");
    expect(rows[1].name).toBe("Apple");
  });

  it("--render produces readable text output", async () => {
    makeJob("aaaa1111", {
      name: "Some task",
      state: "done",
    });

    const { stdout } = await runDash("--render");
    expect(stdout).toContain("aaaa1111");
    expect(stdout).toContain("done");
    expect(stdout).toContain("Some task");
  });

  it("empty jobs dir produces empty JSON array", async () => {
    const { stdout } = await runDash("--render-json");
    const rows = JSON.parse(stdout);
    expect(rows).toHaveLength(0);
  });
});

// ── Dash navigation and hand-off ──────────────────────────────────────────

describe("dash navigation", () => {
  it("Enter/→ dispatches to _enter_job", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, inspect
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
src = inspect.getsource(mod.Dashboard._handle_key)
lines = src.split('\\n')
for i, line in enumerate(lines):
    if 'ch == 10' in line and 'KEY_ENTER' in line:
        print(lines[i].strip())
        if i + 1 < len(lines):
            print(lines[i + 1].strip())
        break
`]);
    expect(stdout).toContain("KEY_RIGHT");
    expect(stdout).toContain("_enter_job");
  });

  it("_enter_job opens jobs in Claude (attach hand-off), not the peek viewer", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, inspect
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
src = inspect.getsource(mod.Dashboard._enter_job)
print(src)
`]);
    expect(stdout).toContain("_open_in_claude");
    expect(stdout).not.toContain("_view_thread");
  });

  it("v key opens the transcript peek viewer", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, inspect
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
src = inspect.getsource(mod.Dashboard._handle_key)
lines = src.split('\\n')
for i, line in enumerate(lines):
    if 'ord("v")' in line:
        print('\\n'.join(lines[i:i+2]).strip())
        break
`]);
    expect(stdout).toContain("_peek_job");
  });

  it("viewer handles ← as back-to-list (KEY_LEFT returns from _view_thread)", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, inspect
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
src = inspect.getsource(mod.Dashboard._view_thread)
has_left_return = 'KEY_LEFT' in src and 'return' in src
print("LEFT_ARROW_RETURNS=" + str(has_left_return))
`]);
    expect(stdout).toContain("LEFT_ARROW_RETURNS=True");
  });

  it("viewer i/Enter opens Claude via _open_in_claude hand-off", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, inspect
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
src = inspect.getsource(mod.Dashboard._view_thread)
lines = src.split('\\n')
for i, line in enumerate(lines):
    if 'ord("i")' in line:
        context = '\\n'.join(lines[i:i+3])
        print(context.strip())
        break
`]);
    expect(stdout).toContain("_open_in_claude");
    expect(stdout).toContain("handoff_exit");
  });
});

// ── Dash mouse support, pinning, and new-job launch ───────────────────────

describe("dash mouse and new actions", () => {
  it("n and p keys dispatch to new-job and pin actions; KEY_MOUSE is handled", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, inspect
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
src = inspect.getsource(mod.Dashboard._handle_key)
print("NEW_JOB=" + str('ord("n")' in src and '_action_new_job' in src))
print("PIN=" + str('ord("p")' in src and '_action_pin' in src))
print("MOUSE=" + str('KEY_MOUSE' in src and '_handle_mouse' in src))
`]);
    expect(stdout).toContain("NEW_JOB=True");
    expect(stdout).toContain("PIN=True");
    expect(stdout).toContain("MOUSE=True");
  });

  it("hotkey map: Ctrl-R renames, plain r refreshes, t pins (tag removed)", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, inspect, re
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
src = inspect.getsource(mod.Dashboard._handle_key)
draw = inspect.getsource(mod.Dashboard.draw) + inspect.getsource(mod.Dashboard._footer_text)
print("CTRL_R_RENAME=" + str("ch == 18" in src and "_action_rename" in src))
print("PLAIN_R_REFRESH=" + str('ord("r")' in src and "_action_refresh" in src))
print("FOOTER=" + str("r=refresh" in draw and " r=rename" not in draw))
print("T_PINS=" + str('ord("t")' in src and "_action_tag" not in src
                      and not hasattr(mod.Dashboard, "_action_tag")))
print("FOOTER_T=" + str("t=pin" in draw and "t=tag" not in draw))
focus_free = src.replace('curses.KEY_DOWN, ord("j")', '')
print("NO_JK=" + str('ord("j")' not in focus_free and 'ord("k")' not in src
                     and "j/k=nav" not in draw))
print("NO_CTRL_A=" + str(re.search(r"ch == 1\\b", src) is None and "Ctrl-A=all" not in draw
                         and not hasattr(mod.Dashboard, "_select_all_toggle")))
`]);
    expect(stdout).toContain("CTRL_R_RENAME=True");
    expect(stdout).toContain("PLAIN_R_REFRESH=True");
    expect(stdout).toContain("FOOTER=True");
    expect(stdout).toContain("T_PINS=True");
    expect(stdout).toContain("FOOTER_T=True");
    expect(stdout).toContain("NO_JK=True");
    expect(stdout).toContain("NO_CTRL_A=True");
  });

  it("Ctrl-C: raw ETX raises KeyboardInterrupt; main reinstalls SIGINT and exits 130", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, inspect, types
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class FakeScr:
    def __init__(self, keys): self.keys = list(keys)
    def getch(self): return self.keys.pop(0)
def bind_sgr_input(d):
    d._sgr_pending = ()
    d._esc_pending = None
    d._sgr_last_click = (0.0, -1, -1)
    d.parse_sgr_mouse = mod.Dashboard.parse_sgr_mouse
    for n in ("_burst_codes", "_deliver_sgr_mouse", "_sgr_bstate"):
        setattr(d, n, types.MethodType(getattr(mod.Dashboard, n), d))

fake = types.SimpleNamespace(scr=FakeScr([ord("q"), 3]))
fake._getch = types.MethodType(mod.Dashboard._getch, fake)
bind_sgr_input(fake)
print("PASSTHRU=" + str(fake._getch() == ord("q")))
try:
    fake._getch(); print("ETX=no-raise")
except KeyboardInterrupt:
    print("ETX=KeyboardInterrupt")

main_src = inspect.getsource(mod.main)
print("SIGINT_RESET=" + str("signal.signal(signal.SIGINT, signal.default_int_handler)" in main_src))
print("EXIT_130=" + str("sys.exit(130)" in main_src))
# every interactive key loop reads through _getch (raw-ETX safe)
cls_src = "".join(open(p).read() for p in ('${SB_AGENTS_DASH}', *mod.PART_FILES))
loops = cls_src.count("ch = self._getch()")
direct = cls_src.count("ch = self.scr.getch()")
print("LOOPS_USE_GETCH=" + str(loops >= 4 and direct == 1))  # the 1 is inside _getch itself
`]);
    expect(stdout).toContain("PASSTHRU=True");
    expect(stdout).toContain("ETX=KeyboardInterrupt");
    expect(stdout).toContain("SIGINT_RESET=True");
    expect(stdout).toContain("EXIT_130=True");
    expect(stdout).toContain("LOOPS_USE_GETCH=True");
  });

  it("Ctrl-C on a real pty asks before quitting even when SIGINT was inherited ignored", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import os, pty, select, signal, subprocess, sys, time, threading
try:
    m, s = pty.openpty()
except OSError:
    print("PTY_UNAVAILABLE"); sys.exit(0)
jobs = '${jobsDir}'
env = dict(os.environ, TERM="xterm-256color", LINES="30", COLUMNS="100",
           SB_AGENTS_JOBS_DIR=jobs, SB_AGENTS_SIDECAR=jobs + "/sidecar.json",
           SB_AGENTS_ARCHIVE_DIR=jobs + "/archive", SB_AGENTS_ARCHIVE_LOG=jobs + "/archive.log")
def pre():
    if hasattr(os, "login_tty"):
        os.login_tty(s)
    else:
        import fcntl, termios
        os.setsid()
        fcntl.ioctl(s, termios.TIOCSCTTY, 0)
        for fd in (0, 1, 2):
            os.dup2(s, fd)
        if s > 2:
            os.close(s)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
p = subprocess.Popen([sys.executable, '${SB_AGENTS_DASH}'], env=env, preexec_fn=pre,
                     close_fds=True, pass_fds=(s,))
os.close(s)
got = [b""]
def drain():
    while True:
        try:
            r, _, _ = select.select([m], [], [], 0.2)
            if r: got[0] += os.read(m, 4096)
            elif p.poll() is not None: return
        except OSError: return
threading.Thread(target=drain, daemon=True).start()
t = time.time()
while time.time() < t + 5 and b"1:Jobs" not in got[0]: time.sleep(0.1)
time.sleep(0.5)
os.write(m, b"\x03")
t = time.time()
while time.time() < t + 3 and b"Quit the dashboard?" not in got[0]: time.sleep(0.1)
print("PAINTED=" + str(b"1:Jobs" in got[0]))
print("PROMPTED=" + str(b"Quit the dashboard?" in got[0]))
print("STILL_RUNNING=" + str(p.poll() is None))
os.write(m, b"y")
try:
    rc = p.wait(timeout=4)
except subprocess.TimeoutExpired:
    p.kill(); p.wait(); rc = "TIMEOUT"
print("RC=" + str(rc))
`]);
    if (stdout.includes("PTY_UNAVAILABLE")) {
      console.warn("pty allocation unavailable in this environment; Ctrl-C pty test skipped");
      return;
    }
    expect(stdout).toContain("PAINTED=True");
    expect(stdout).toContain("PROMPTED=True");
    expect(stdout).toContain("STILL_RUNNING=True");
    expect(stdout).toContain("RC=0");
  });

  it("decode_csi_key: Ctrl+letter from CSI-u / modifyOtherKeys → control byte", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
D = mod.Dashboard.decode_csi_key
print("CSI_U_R=" + str(D("[114;5u")))          # Ctrl-R lower
print("CSI_U_R_UPPER=" + str(D("[82;5u")))      # Ctrl-R as 'R'
print("MODOTHER_R=" + str(D("[27;5;114~")))     # modifyOtherKeys Ctrl-R
print("CTRL_N=" + str(D("[110;5u")))            # Ctrl-N
print("ALT_R=" + repr(D("[114;3u")))            # alt (not ctrl) → None
print("PLAIN_ARROW=" + repr(D("[1;3D")))        # not a u/~ combo → None
print("CTRL_SHIFT_R=" + str(D("[114;6u")))      # ctrl+shift still has ctrl bit
`]);
    expect(stdout).toContain("CSI_U_R=18");
    expect(stdout).toContain("CSI_U_R_UPPER=18");
    expect(stdout).toContain("MODOTHER_R=18");
    expect(stdout).toContain("CTRL_N=14");
    expect(stdout).toContain("ALT_R=None");
    expect(stdout).toContain("PLAIN_ARROW=None");
    expect(stdout).toContain("CTRL_SHIFT_R=18");
  });

  it("decode_ctrl_alt_key: Ctrl+Alt+letter from ESC-prefixed byte / CSI-u / modifyOtherKeys → control byte", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
D = mod.Dashboard.decode_ctrl_alt_key
print("ESC_BYTE=" + str(D("\\x0e")))
print("CSI_U=" + str(D("[110;7u")))
print("CSI_U_UPPER=" + str(D("[78;7u")))
print("MODOTHER=" + str(D("[27;7;110~")))
print("SHIFT_ALT_CTRL=" + str(D("[110;8u")))
print("CTRL_ONLY=" + repr(D("[110;5u")))
print("ALT_ONLY=" + repr(D("[110;3u")))
print("ALT_B=" + repr(D("b")))
print("EMPTY=" + repr(D("")))
`]);
    expect(stdout).toContain("ESC_BYTE=14");
    expect(stdout).toContain("CSI_U=14");
    expect(stdout).toContain("CSI_U_UPPER=14");
    expect(stdout).toContain("MODOTHER=14");
    expect(stdout).toContain("SHIFT_ALT_CTRL=14");
    expect(stdout).toContain("CTRL_ONLY=None");
    expect(stdout).toContain("ALT_ONLY=None");
    expect(stdout).toContain("ALT_B=None");
    expect(stdout).toContain("EMPTY=None");
  });

  it("_handle_key: Shift-N as CSI-u / modifyOtherKeys opens the new-job editor", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import curses, importlib.util, types
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod._devin_available_cache = True

def make(escape_seq=""):
    calls = []
    d = types.SimpleNamespace(rows=[{"kind": "job", "id": "j"}], cursor=0,
                              scr=None, flash_msg="", _tab_focus=None, _topbar_focus=None,
                              _topbar_items=[], _view_focus=None, _view_items=())
    d._cursor_row_id = types.MethodType(mod.Dashboard._cursor_row_id, d)
    d._read_escape_seq = lambda: escape_seq
    d._action_new_job = lambda: calls.append("new_job")
    d._action_new_devin = lambda: calls.append("new_devin")
    d.decode_csi_key = mod.Dashboard.decode_csi_key
    d.decode_shifted_key = mod.Dashboard.decode_shifted_key
    d.decode_ctrl_alt_key = mod.Dashboard.decode_ctrl_alt_key
    d.decode_csi_arrow = mod.Dashboard.decode_csi_arrow
    d.decode_bare_key = mod.Dashboard.decode_bare_key
    d.decode_escape_key = mod.Dashboard.decode_escape_key
    d.decode_tooltip_key = mod.Dashboard.decode_tooltip_key
    d._confirm_quit = types.MethodType(mod.Dashboard._confirm_quit, d)
    d._handle_key = types.MethodType(mod.Dashboard._handle_key, d)
    return d, calls

for name, seq in (("CSIU_UPPER", "[78;2u"), ("CSIU_LOWER", "[110;2u"), ("MODOTHER", "[27;2;78~")):
    d, calls = make(seq)
    d._handle_key(27)
    print(name + "=" + str(calls == ["new_devin"] and not d.flash_msg.startswith("Unrecognised")))

d, calls = make()
d._handle_key(ord("N"))
print("RAW=" + str(calls == ["new_devin"]))
`]);
    expect(stdout).toContain("CSIU_UPPER=True");
    expect(stdout).toContain("CSIU_LOWER=True");
    expect(stdout).toContain("MODOTHER=True");
    expect(stdout).toContain("RAW=True");
  });

  it("_handle_key: Ctrl-R triggers rename as raw byte 18 AND via CSI-u escape", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import curses, importlib.util, types
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

def make(escape_seq=""):
    calls = []
    d = types.SimpleNamespace(rows=[{"kind": "job", "id": "j"}], cursor=0,
                              scr=None, flash_msg="", _tab_focus=None, _topbar_focus=None,
                              _topbar_items=[], _view_focus=None, _view_items=())
    d._cursor_row_id = types.MethodType(mod.Dashboard._cursor_row_id, d)
    d._read_escape_seq = lambda: escape_seq
    d._action_rename = lambda: calls.append("rename")
    d._jump_cursor = lambda n: calls.append(("jump", n))
    d.decode_csi_key = mod.Dashboard.decode_csi_key
    d.decode_shifted_key = mod.Dashboard.decode_shifted_key
    d.decode_ctrl_alt_key = mod.Dashboard.decode_ctrl_alt_key
    d.decode_csi_arrow = mod.Dashboard.decode_csi_arrow
    d.decode_bare_key = mod.Dashboard.decode_bare_key
    d.decode_escape_key = mod.Dashboard.decode_escape_key
    d.decode_tooltip_key = mod.Dashboard.decode_tooltip_key
    d._confirm_quit = types.MethodType(mod.Dashboard._confirm_quit, d)
    d._handle_key = types.MethodType(mod.Dashboard._handle_key, d)
    return d, calls

# raw byte 18
d, calls = make()
d._handle_key(18)
print("RAW18=" + str(calls == ["rename"]))

# ESC then CSI-u Ctrl-R  (ch=27, seq='[114;5u')
d, calls = make("[114;5u")
r = d._handle_key(27)
print("CSIU=" + str(calls == ["rename"] and r is True))

# bare ESC asks before quitting: confirmed → quit
d, calls = make("")
asked = []
d._confirm = lambda title, items: (asked.append(title), True)[1]
r = d._handle_key(27)
print("BARE_ESC_CONFIRM_QUITS=" + str(r is False and calls == [] and asked == ["Quit the dashboard?"]))

# bare ESC asks before quitting: declined → stays open
d, calls = make("")
d._confirm = lambda title, items: False
r = d._handle_key(27)
print("BARE_ESC_DECLINE_STAYS=" + str(r is True and calls == []))

# unknown numeric CSI → flash, no action, stays open
d, calls = make("[9;9z")
r = d._handle_key(27)
print("UNKNOWN=" + str(r is True and calls == [] and "Unrecognised" in d.flash_msg))

# focus-event style seq (no numeric params) → silently ignored, no flash
d, calls = make("[O")
r = d._handle_key(27)
print("FOCUS_SILENT=" + str(r is True and calls == [] and d.flash_msg == ""))

# Ctrl-D / Ctrl-U jump by JUMP_ROWS jobs
d, calls = make()
d._handle_key(4)
d._handle_key(21)
print("CTRL_DU=" + str(calls == [("jump", mod.JUMP_ROWS), ("jump", -mod.JUMP_ROWS)]))

# Shift+\u2193 / Shift+\u2191 as ncurses reports them, and as raw escape sequences
d, calls = make()
d._handle_key(curses.KEY_SF)
d._handle_key(curses.KEY_SR)
print("SHIFT_ARROW_KEYS=" + str(calls == [("jump", mod.JUMP_ROWS), ("jump", -mod.JUMP_ROWS)]))

d, calls = make("[1;2B")
r = d._handle_key(27)
print("SHIFT_ARROW_CSI=" + str(r is True and calls == [("jump", mod.JUMP_ROWS)]
                               and d.flash_msg == ""))
`]);
    expect(stdout).toContain("RAW18=True");
    expect(stdout).toContain("CSIU=True");
    expect(stdout).toContain("BARE_ESC_CONFIRM_QUITS=True");
    expect(stdout).toContain("BARE_ESC_DECLINE_STAYS=True");
    expect(stdout).toContain("UNKNOWN=True");
    expect(stdout).toContain("FOCUS_SILENT=True");
    expect(stdout).toContain("CTRL_DU=True");
    expect(stdout).toContain("SHIFT_ARROW_KEYS=True");
    expect(stdout).toContain("SHIFT_ARROW_CSI=True");
  });

  it("sort_key_at_x maps header columns to sort modes", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
hdr = "".join(l for l, _, _ in mod.HEADER_SEGMENTS)
print("HEADER=" + hdr)
checks = [
    (0, None), (4, None), (9, None), (15, None),  # Done / Icon / Sel / ID: not sortable
    (25, None),                    # Pin (left of State) not sortable
    (29, "state"), (39, "date"),
    (55, "age"), (61, "run"), (67, "mem"),  # Age, Run and Mem sortable
    (74, "prs"),                   # PRs sorts by first PR
    (84, "opened"),                # Opened sorts by last opened time
    (100, None), (112, None),      # Model and Effort: not sortable
    (120, "category"), (134, "name"),
    (250, "name"),                 # far right falls into Name
]
ok = all(mod.sort_key_at_x(x) == want for x, want in checks)
print("HIT_TEST=" + str(ok))
# Every x in a column's label, its padding and its gap maps to that column.
at = {col.id: mod.column_x(col.id) for col in mod.JOB_COLUMNS if col.id != "group"}
print("HIT_TABLE=" + str(all(
    mod.sort_key_at_x(at[col.id] + dx) == col.sort
    for col in mod.JOB_COLUMNS if col.id not in ("group", "name")
    for dx in range(col.cells + mod.COL_GAP)
)))
`]);
    expect(stdout).toContain(
      "HEADER=✓  I  Sel   ID        Pin  State     Date/Time        Age   Run    Mem  PRs       Opened          Model       Effort  Category      Name",
    );
    expect(stdout).toContain("HIT_TEST=True");
    expect(stdout).toContain("HIT_TABLE=True");
  });

  it("job rows align every field under its column header", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
offs = {}
pos = 0
for label, key, _ in mod.HEADER_SEGMENTS:
    offs[label.strip() or "margin"] = pos
    pos += len(label)
row = {"id": "job-aaaa1111", "state": "done", "date_display": "26-07-30 14:32",
       "age": "<1d", "run": "1h05", "mem": "42M", "category": "PROJ",
       "pinned": False, "name": "Some job", "indent": 0,
       "opened_display": "26-11-29 15:00"}
prefix, state_text, mid, cat_text, group_text, name_text = mod.job_row_parts(row, 200)
full = prefix + state_text + mid + cat_text + name_text
ok = (
    len(prefix) == offs["State"]
    and full.index("done") == offs["State"]
    and full.index("26-07-30 14:32") == offs["Date/Time"]
    and full.index("<1d") == offs["Age"] + 1   # 3-char age right-aligned in 4
    and full.index("1h05") == offs["Run"]      # 4-char run fills its 4-wide field
    and full.index("42M") == offs["Mem"] + 2   # 3-char mem right-aligned in 5
    and full.index("[PROJ]") == offs["Category"]
    and full.index("Some job") == offs["Name"]
)
print("ROW_ALIGN=" + str(ok))
print("ROW=" + full)
PIN = "\\U0001F4CC"
for hidden in (set(), {"id"}, {"done", "icon", "id"}):
    hoffs, hpos = {}, 0
    for label, _key, _col in mod.visible_segments(hidden):
        hoffs[label.strip() or "margin"] = hpos
        hpos += len(label)
    pre, st, mid, *_ = mod.job_row_parts(dict(row, pinned=True), 200, hidden)
    ok = (
        hoffs["Pin"] < hoffs["State"]
        and mod.display_width(pre[:pre.index(PIN)]) == hoffs["Pin"]
        and mod.display_width(pre) == hoffs["State"]
        and PIN not in st + mid
    )
    print("PIN_LEFT_OF_STATE=" + str(ok))
plain = [cell.strip() for cell in mod._plain_job_parts(dict(row, pinned=True), set(), False)]
print("PLAIN_PIN_LEFT=" + str(plain.index("P") < plain.index("done")))
`]);
    expect(stdout).toContain("ROW_ALIGN=True");
    expect(stdout.match(/PIN_LEFT_OF_STATE=True/g)).toHaveLength(3);
    expect(stdout).not.toContain("PIN_LEFT_OF_STATE=False");
    expect(stdout).toContain("PLAIN_PIN_LEFT=True");
  });

  it("devin rows put the cloud glyph in the left margin without shifting columns", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
G = mod.DEVIN_GLYPH
base = {"kind": mod.ROW_JOB, "id": "job-aaaa1111", "state": "done",
        "date_display": "26-07-30 14:32", "age": "<1d", "mem": "42M",
        "category": "ZZZZ", "pinned": False, "name": "Some job", "indent": 0}
dev = dict(base, backend="devin")
cla = dict(base, backend="claude")
dp = mod.job_row_parts(dev, 120)
cp = mod.job_row_parts(cla, 120)
dind = mod.job_row_parts(dict(dev, indent=1), 120)[0]
dplain = mod.format_row_plain(dev)
cplain = mod.format_row_plain(cla)
# The done and icon columns, then the blank Sel mark and its blank: the glyph.
LEAD = " " * (mod.column_x("sel") + mod.SEL_GLYPH_OFFSET)
print("A=" + str(dp[0].startswith(LEAD + G)))
print("B=" + str(mod.display_width(dp[0]) == mod.display_width(cp[0])))
print("C=" + str(dp[1:] == cp[1:]))
print("D=" + str(dplain.startswith(LEAD + G) and cplain.startswith(LEAD + "  ") and mod.display_width(dplain) == mod.display_width(cplain)))
print("E=" + str(dind.startswith(LEAD + "    " + G)))
print("H=" + str(mod.job_row_parts(dev, 120, {"icon", "done"})[0].startswith("  " + G)
                 and mod.format_row_plain(dev, hidden={"icon", "done"}).startswith("  " + G)))
print("F=" + str(mod.display_width("📌") == 2 and mod.display_width(G) == 2 and mod.display_width("  ") == 2))
`]);
    for (const k of ["A", "B", "C", "D", "E", "F", "H"]) expect(stdout).toContain(k + "=True");
  });

  it("icon column: icon_cell normalises every palette emoji and default to 2 chars / 2 cells", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
VS = "\\ufe0f"
emojis = [e for _, items in mod.EMOJI_PALETTE for e, _ in items]
bad = []
for e in emojis + list(mod._DEFAULT_TAG_ICONS.values()):
    c = mod.icon_cell(e)
    if not (len(c) == 2 and c[1] == VS and c != "  " and mod.display_width(c[0]) in (1, 2)):
        bad.append(e)
print("BAD=" + repr(bad))
print("NODUP=" + str(len(emojis) == len(set(emojis))))
print("DEFAULTS_IN_PALETTE=" + str(all(v in emojis for v in mod._DEFAULT_TAG_ICONS.values())))
print("BIG=" + str(len(emojis) >= 200))
import unicodedata
print("WIDE=" + str(all(unicodedata.east_asian_width(e[0]) in ("W", "F")
                        for e in emojis + list(mod._DEFAULT_TAG_ICONS.values()))))
print("NARROW=" + str(mod.icon_cell("\u26a0" + VS) == "  "))
print("EMPTY=" + str(mod.icon_cell("") == "  "))
print("ZWJ=" + str(mod.icon_cell("\\U0001F468\u200d\\U0001F4BB") == "  "))
print("FIRE=" + str(mod.icon_cell("\\U0001F525") == "\\U0001F525" + VS))
print("CLOUD=" + str(mod.icon_cell("\u2601" + VS) == "  "))
`]);
    expect(stdout).toContain("BAD=[]");
    for (const k of ["NODUP", "DEFAULTS_IN_PALETTE", "BIG", "WIDE", "NARROW", "EMPTY", "ZWJ", "FIRE", "CLOUD"]) {
      expect(stdout).toContain(k + "=True");
    }
  });

  it("tag icons persist as overrides and load back", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, json, tempfile
from pathlib import Path
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
tmp = Path(tempfile.mkdtemp()) / "sub" / "aiw-tag-icons.json"
mod.TAG_ICONS_FILE = tmp
print("MISSING=" + str(mod._load_tag_icons() == {}))
saved = {"PROJ": "", "FOO": "\\U0001F680"}
mod._save_tag_icons(saved)
print("FILE=" + str(json.loads(tmp.read_text()) == saved))
print("LOAD=" + str(mod._load_tag_icons() == saved))
tmp.write_text(json.dumps({"A": "\\U0001F468\u200d\\U0001F4BB", "B": 5, "C": "abc", "D": "\\U0001F680", "E": "", "X": "\u2601" + "\ufe0f"}))
print("FILTER=" + str(mod._load_tag_icons() == {"D": "\\U0001F680", "E": ""}))
tmp.write_text("{not json")
print("CORRUPT=" + str(mod._load_tag_icons() == {}))
tmp.write_text("[1, 2]")
print("NOTDICT=" + str(mod._load_tag_icons() == {}))
`]);
    for (const k of ["MISSING", "FILE", "LOAD", "FILTER", "CORRUPT", "NOTDICT"]) {
      expect(stdout).toContain(k + "=True");
    }
  });

  it("icon column renders the tag icon and hides with the icon column", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
VS = "\\ufe0f"
mod.TAG_ICONS["FOO"] = "\\U0001F680"
row = {"kind": mod.ROW_JOB, "id": "job-aaaa1111", "state": "done",
       "date_display": "26-07-30 14:32", "age": "<1d", "mem": "42M",
       "category": "FOO", "pinned": False, "name": "Some job", "indent": 0}
rocket = "\\U0001F680" + VS + " "
print("PARTS=" + str(mod.job_row_parts(row, 120, {"done"})[0].startswith(rocket)))
print("PARTS_HIDDEN=" + str(mod.job_row_parts(row, 120, {"icon"})[0].startswith("  ")
                            and "\\U0001F680" not in mod.job_row_parts(row, 120, {"icon"})[0]))
print("PLAIN=" + str(mod.format_row_plain(row, hidden={"done"}).startswith(rocket)))
print("PLAIN_HIDDEN=" + str(mod.format_row_plain(row, hidden={"icon"}).startswith("  ")))
chain = {"kind": mod.ROW_CHAIN_HEADER, "category": "FOO", "name": "x", "expanded": True,
         "step_count": 2, "total": 2, "summary": "done"}
print("CHAIN=" + str(mod.format_row_plain(chain, hidden={"done"}).startswith(rocket)))
group = {"kind": mod.ROW_GROUP_HEADER, "name": "Today"}
print("GROUP=" + str(mod.format_row_plain(group, hidden={"done"}) == " " * (2 + 1) + "Today"
                     and mod.format_row_plain(group, hidden={"icon", "done"}) == "Today"))
`]);
    for (const k of ["PARTS", "PARTS_HIDDEN", "PLAIN", "PLAIN_HIDDEN", "CHAIN", "GROUP"]) {
      expect(stdout).toContain(k + "=True");
    }
  });

  it("icon column and tag-icon settings are wired into the dash", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, inspect
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
print("MENU=" + str("Customize tag icons" in inspect.getsource(mod.Dashboard._settings_sections)))
print("HIDEABLE=" + str(mod.HIDEABLE_COLUMNS[1][0] == "icon"))
print("SEGMENT=" + str(mod.HEADER_SEGMENTS[1] == ("I " + " ", None, "icon")))
`]);
    for (const k of ["MENU", "HIDEABLE", "SEGMENT"]) expect(stdout).toContain(k + "=True");
  });

  it("AIW (blue), PR (magenta) and C (black on white) categories have dedicated colours in dash and CLI list", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util
for name, path in (("dash", "${SB_AGENTS_DASH}"), ("helper", "${SB_AGENTS_HELPER}")):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    print(name.upper() + "_AIW=" + str("AIW" in mod.CATEGORY_COLORS))
    print(name.upper() + "_PR=" + str("PR" in mod.CATEGORY_COLORS))
    if name == "dash":
        print("DASH_AIW_BLUE=" + str(mod.CATEGORY_COLORS["AIW"] == mod.C_BLUE))
        print("DASH_PR_MAGENTA=" + str(mod.CATEGORY_COLORS["PR"] == mod.C_MAGENTA))
        print("DASH_C_BW=" + str(mod.CATEGORY_COLORS["C"] == mod.C_BLACK_ON_WHITE))
    else:
        print("HELPER_AIW_BLUE=" + str(mod.cat_color("AIW") == mod.BOLD + mod.BLUE))
        print("HELPER_PR_MAGENTA=" + str(mod.cat_color("PR") == mod.BOLD + mod.MAGENTA))
        print("HELPER_C_BW=" + str(mod.cat_color("C") == mod.BLACK_ON_WHITE))
`]);
    expect(stdout).toContain("DASH_AIW=True");
    expect(stdout).toContain("HELPER_AIW=True");
    expect(stdout).toContain("DASH_PR=True");
    expect(stdout).toContain("HELPER_PR=True");
    expect(stdout).toContain("DASH_AIW_BLUE=True");
    expect(stdout).toContain("DASH_PR_MAGENTA=True");
    expect(stdout).toContain("HELPER_AIW_BLUE=True");
    expect(stdout).toContain("HELPER_PR_MAGENTA=True");
    expect(stdout).toContain("DASH_C_BW=True");
    expect(stdout).toContain("HELPER_C_BW=True");
  });

  it("Mem column: rows carry worker RSS from a mem map, '-' when no worker", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
jobs = [
    {"_id": "live0001", "name": "Live job", "state": "working",
     "createdAt": "2026-07-30T10:00:00Z", "updatedAt": "2026-07-30T10:00:00Z"},
    {"_id": "done0002", "name": "Done job", "state": "done",
     "createdAt": "2026-07-29T10:00:00Z", "updatedAt": "2026-07-29T10:00:00Z"},
    {"_id": "big00003", "name": "Big job", "state": "working",
     "createdAt": "2026-07-28T10:00:00Z", "updatedAt": "2026-07-28T10:00:00Z"},
]
rows = mod.prepare_rows(jobs, {}, set(), mem_map={"live0001": 43008, "big00003": 1258291})
by_id = {r["id"]: r for r in rows if r["kind"] == "job"}
print("LIVE=" + by_id["live0001"]["mem"])
print("DONE=" + by_id["done0002"]["mem"])
print("BIG=" + by_id["big00003"]["mem"])
print("PLAIN=" + mod.format_row_plain(by_id["live0001"]))
print("FMT_NONE=" + mod.format_mem_short(None))
`]);
    expect(stdout).toContain("LIVE=42M");
    expect(stdout).toContain("DONE=-");
    expect(stdout).toContain("BIG=1.2G");
    expect(stdout).toMatch(/PLAIN=.*\s42M\s+/);
    expect(stdout).toContain("FMT_NONE=-");
  });

  it("_on_mouse: header click changes sort, row click opens the job", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, types, curses
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

row = {"id": "cccc3333", "kind": "job", "selectable": True}

class FakeDash:
    sort_idx = 0
    scroll = 0
    cursor = 0
    flash_msg = ""
    rows = [row]
    entered = False
    rebuilt = False
    zombie_mode = False
    hidden_columns = set()
    def _rebuild_rows(self): self.rebuilt = True
    def _persist_view_mode(self): pass
    def _clamp_scroll(self): pass
    def _move_cursor(self, d): pass
    scr = types.SimpleNamespace(getmaxyx=lambda: (40, 140))
    def _row_height(self, ri, w): return 1
    def _name_overflows(self, row, w): return False
    def _enter_job(self): self.entered = True
    def _keylog(self, msg): pass
    _is_wheel_down = mod.Dashboard._is_wheel_down
    _BUTTON_BITS = mod.Dashboard._BUTTON_BITS
    _show_group_column = mod.Dashboard._show_group_column
    _layout = mod.Dashboard._layout
    _set_sort_mode = mod.Dashboard._set_sort_mode

fake = FakeDash()
fake._on_mouse = types.MethodType(mod.Dashboard._on_mouse, fake)

# Click x=125 (Name column) on the header row
fake._on_mouse(mod.column_x("name") + 2, mod.HEADER_Y, curses.BUTTON1_CLICKED)
print("SORT_IDX=" + mod.SORT_MODES[fake.sort_idx])
print("REBUILT=" + str(fake.rebuilt))
print("ENTERED_AFTER_HEADER=" + str(fake.entered))

# Click the first job row
fake._on_mouse(30, mod.ROWS_Y, curses.BUTTON1_CLICKED)
print("ENTERED_AFTER_ROW=" + str(fake.entered))
print("CURSOR=" + str(fake.cursor))
`]);
    expect(stdout).toContain("SORT_IDX=name");
    expect(stdout).toContain("REBUILT=True");
    expect(stdout).toContain("ENTERED_AFTER_HEADER=False");
    expect(stdout).toContain("ENTERED_AFTER_ROW=True");
    expect(stdout).toContain("CURSOR=0");
  });

  it("_action_pin toggles pins.json and reports the change", async () => {
    const { execaSync } = await import("execa");
    makeJob("pinme111", { name: "Pin me" });
    writePins([]);

    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, types, json
from pathlib import Path
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

row = {"id": "pinme111", "kind": "job", "selectable": True}

class FakeDash(mod.Dashboard):
    jobs_dir = Path('${jobsDir}')
    jobs = []
    pins = []
    pin_set = set()
    current = []
    current_set = set()
    active = []
    active_set = set()
    groups = []
    selected = set()
    rows = [row]
    cursor = 0
    flash_msg = ""
    def _get_action_ids(self): return ["pinme111"]
    def _resolve_ids(self, ids): return ids
    def _clamp_scroll(self): pass
    def _apply_state(self, pins=None, current=None, active=None, groups=None):
        self.pins, self.pin_set = list(pins), set(pins)

fake = FakeDash.__new__(FakeDash)
fake._action_pin()
print("PINS=" + json.dumps(json.load(open('${jobsDir}/pins.json'))))
print("FLASH=" + fake.flash_msg)

# Toggle off
fake.pins = ["pinme111"]
fake.pin_set = {"pinme111"}
fake._action_pin()
print("PINS_AFTER=" + json.dumps(json.load(open('${jobsDir}/pins.json'))))
`]);
    expect(stdout).toContain('PINS=["pinme111"]');
    expect(stdout).toContain("FLASH=Pinned 1 job(s) — moved to top");
    expect(stdout).toContain("PINS_AFTER=[]");
  });

  it("_action_tier: +/- walk standard → pinned → current and back", async () => {
    const { execaSync } = await import("execa");
    makeJob("tier0001", { name: "Tier me" });
    writePins([]);

    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, types, json, inspect
from pathlib import Path
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

keys = inspect.getsource(mod.Dashboard._handle_key)
print("KEYS=" + str('ord("+")' in keys and '_action_tier(1)' in keys
                    and 'ord("_")' in keys and '_action_tier(-1)' in keys))

row = {"id": "tier0001", "kind": "job", "selectable": True}
jd = Path('${jobsDir}')

class FakeDash(mod.Dashboard):
    def __init__(self):
        self.jobs_dir = jd
        self.selected = set()
        self.rows = [row]
        self.cursor = 0
        self.flash_msg = ""
        self.jobs = []
        self.groups = []
        self.reload()
    def _get_action_ids(self): return ["tier0001"]
    def _resolve_ids(self, ids): return ids
    def _clamp_scroll(self): pass
    def _rebuild_rows(self): pass
    def reload(self):
        self.pins = json.load(open(jd / "pins.json")) if (jd / "pins.json").exists() else []
        self.pin_set = set(self.pins)
        self.current = self._read_current()
        self.current_set = set(self.current)
        self.active = self._read_active()
        self.active_set = set(self.active)

fake = FakeDash()
def state():
    return (
        f"pins={sorted(fake.pins)} current={sorted(fake.current)} "
        f"active={sorted(fake.active)}"
    )

fake._action_tier(1); print("UP1 " + state() + " | " + fake.flash_msg)
fake._action_tier(1); print("UP2 " + state() + " | " + fake.flash_msg)
fake._action_tier(1); print("UP3 " + state() + " | " + fake.flash_msg)
fake._action_tier(1); print("UP4 " + state() + " | " + fake.flash_msg)
fake._action_tier(-1); print("DN1 " + state() + " | " + fake.flash_msg)
fake._action_tier(-1); print("DN2 " + state() + " | " + fake.flash_msg)
fake._action_tier(-1); print("DN3 " + state() + " | " + fake.flash_msg)
fake._action_tier(-1); print("DN4 " + state() + " | " + fake.flash_msg)
`]);
    expect(stdout).toContain("KEYS=True");
    expect(stdout).toContain(
      "UP1 pins=['tier0001'] current=[] active=[] | Promoted 1 to pinned"
    );
    expect(stdout).toContain(
      "UP2 pins=[] current=['tier0001'] active=[] | Promoted 1 to current"
    );
    expect(stdout).toContain(
      "UP3 pins=[] current=[] active=['tier0001'] | Promoted 1 to active"
    );
    expect(stdout).toContain(
      "UP4 pins=[] current=[] active=['tier0001'] | Already active"
    );
    expect(stdout).toContain(
      "DN1 pins=[] current=['tier0001'] active=[] | Demoted 1 to current"
    );
    expect(stdout).toContain(
      "DN2 pins=['tier0001'] current=[] active=[] | Demoted 1 to pinned"
    );
    expect(stdout).toContain(
      "DN3 pins=[] current=[] active=[] | Demoted 1 to standard"
    );
    expect(stdout).toContain(
      "DN4 pins=[] current=[] active=[] | Already standard"
    );
  });

  it("z opens a navigable zombie sub-view: oldest-first rows, K/x act, Esc/z/q leave", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, types, inspect, curses
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class FakeScr:
    def getmaxyx(self): return (30, 100)

class FakeDash(mod.Dashboard):
    def __init__(self, keys):
        self.scr = FakeScr()
        self.jobs = [
            {"_id": "zomb0001", "name": "Newer zombie", "state": "working",
             "createdAt": "2026-01-03T00:00:00Z", "updatedAt": "2026-01-03T00:00:00Z"},
            {"_id": "done0002", "name": "Finished", "state": "done",
             "createdAt": "2026-01-02T00:00:00Z", "updatedAt": "2026-01-02T00:00:00Z"},
            {"_id": "zomb0003", "name": "Older zombie", "state": "blocked",
             "createdAt": "2026-01-01T00:00:00Z", "updatedAt": "2026-01-01T00:00:00Z"},
        ]
        self.sidecar = {}; self.pins = []; self.pin_set = set()
        self.current = []; self.current_set = set()
        self.mem_map = {"zomb0001": 43008}
        self.sort_idx = 0; self.group_idx = 0; self.search = ""
        self.expanded_chains = set(); self.selected = set()
        self.cursor = 1; self.scroll = 0; self.flash_msg = ""
        self.handoff_exit = False; self.zombie_mode = False
        self.total_jobs = len(self.jobs)
        self.keys = list(keys); self.calls = []
        self._rebuild_rows()
    def draw(self): self.calls.append("draw")
    def _getch(self): return self.keys.pop(0)
    def _read_escape_seq(self): return ""
    def _action_stop(self): self.calls.append("stop")
    def _action_kill(self): self.calls.append("kill")
    def _enter_job(self): self.calls.append("enter")

# Rows while in zombie mode: only blocked/working, oldest first, with mem
d = FakeDash([])
d.zombie_mode = True; d._rebuild_rows()
print("ZROWS=" + ",".join(r["id"] for r in d.rows))
print("ZMEM=" + d.rows[1]["mem"])
d.zombie_mode = False; d._rebuild_rows()
print("MAIN_ROWS=" + str(len([r for r in d.rows if r["kind"] == "job"])))

# Key handling inside the view
d = FakeDash([])
d.zombie_mode = True; d._rebuild_rows()
print("LEAVE_Z=" + str(d._handle_zombie_key(ord("z")) is False))
print("LEAVE_Q=" + str(d._handle_zombie_key(ord("q")) is False))
print("LEAVE_ESC=" + str(d._handle_zombie_key(27) is False))
d._handle_zombie_key(ord("K")); d._handle_zombie_key(ord("x")); d._handle_zombie_key(10)
print("ACTIONS=" + ",".join(c for c in d.calls if c != "draw"))
d._handle_zombie_key(curses.KEY_DOWN); print("CURSOR_DOWN=" + str(d.cursor))
d._handle_zombie_key(ord(" ")); print("SELECTED=" + ",".join(sorted(d.selected)))

# Full flow: enter with z, press down, leave with Esc; main state restored
d = FakeDash([curses.KEY_DOWN, 27])
d._action_zombie()
print("DRAWS=" + str(d.calls.count("draw")))
print("MODE_AFTER=" + str(d.zombie_mode))
print("CURSOR_RESTORED=" + str(d.cursor))
print("ROWS_AFTER=" + str(len([r for r in d.rows if r["kind"] == "job"])))

# No zombies: just flash
d = FakeDash([])
d.jobs = [d.jobs[1]]
d._action_zombie()
print("FLASH=" + d.flash_msg)

src = inspect.getsource(mod.Dashboard._action_zombie)
print("NO_RM=" + str('"rm"' not in src and "subprocess" not in src))
`]);
    expect(stdout).toContain("ZROWS=zomb0003,zomb0001");
    expect(stdout).toContain("ZMEM=42M");
    expect(stdout).toContain("MAIN_ROWS=3");
    expect(stdout).toContain("LEAVE_Z=True");
    expect(stdout).toContain("LEAVE_Q=True");
    expect(stdout).toContain("LEAVE_ESC=True");
    expect(stdout).toContain("ACTIONS=stop,kill,enter");
    expect(stdout).toContain("CURSOR_DOWN=1");
    expect(stdout).toContain("SELECTED=zomb0001");
    expect(stdout).toContain("DRAWS=2");
    expect(stdout).toContain("MODE_AFTER=False");
    expect(stdout).toContain("CURSOR_RESTORED=1");
    expect(stdout).toContain("ROWS_AFTER=3");
    expect(stdout).toContain("FLASH=No zombie jobs");
    expect(stdout).toContain("NO_RM=True");
  });

  it("? help overlay scrolls when the terminal is too short", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, curses
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
curses.color_pair = lambda n: 0

class FakeScr:
    def __init__(self, h, w): self.hw = (h, w)
    def getmaxyx(self): return self.hw
    def erase(self): pass
    def refresh(self): pass

class FakeDash(mod.Dashboard):
    def __init__(self, h, keys):
        self.scr = FakeScr(h, 100)
        self.keys = list(keys)
        self.frames = []
    def _disable_mouse(self): pass
    def _enable_mouse(self): pass
    def _safe_addstr(self, y, x, text, attr=0):
        if y == 0 and x == 0: self.frames.append([])
        self.frames[-1].append((y, x, text))
    def _getch(self): return self.keys.pop(0)

def run(h, keys):
    d = FakeDash(h, keys)
    d._show_help()
    return d

def rows(frame, lo=3, hi=10):
    return [t for (y, x, t) in frame if lo <= y <= hi]

hv, bv = FakeDash(12, [])._help_views()
total = len(mod.help_lines(hv, width=100))

d = run(12, [ord("q")])
f = d.frames[0]
print("F1_TABS=" + str(any("Tabs" in t for t in rows(f))))
print("F1_NO_ELSEWHERE=" + str(not any("Dashboard" in t for t in rows(f))))
print("F1_FOOTER=" + str(any(y == 11 and "scroll" in t for (y, x, t) in f)))
print("F1_IND=" + str(any(y == 0 and "/" in t and str(total) in t for (y, x, t) in f)))

d = run(13, [curses.KEY_END, ord("q")])
f = d.frames[-1]
print("END_ELSEWHERE=" + str(any("Ctrl-C" in t for t in rows(f, 3, 11))))
print("END_QESC=" + str(any("q / Esc" in t for t in rows(f, 3, 11))))
print("END_NO_TABS=" + str(not any("Tabs" in t for t in rows(f, 3, 11))))

d = run(12, [curses.KEY_END, curses.KEY_HOME, ord("q")])
print("HOME_TABS=" + str(any("Tabs" in t for t in rows(d.frames[-1]))))

d = run(12, [curses.KEY_DOWN, curses.KEY_DOWN, ord("q")])
print("DOWN_ROW3=" + str(any(y == 3 and "[ / ]" in t for (y, x, t) in d.frames[-1])))

d = run(400, [ord("q")])
f = d.frames[0]
print("FIT_FOOTER=" + str(any(y == 399 and "/ search" in t and "close" in t for (y, x, t) in f)))
hv400, _ = FakeDash(400, [])._help_views()
total400 = len(mod.help_lines(hv400, width=100))
print("FIT_NO_IND=" + str(not any(y == 0 and "/" in t and str(total400) in t for (y, x, t) in f)))

scroll_keys = [curses.KEY_DOWN, curses.KEY_UP, curses.KEY_NPAGE, curses.KEY_PPAGE,
               ord("j"), ord("k"), ord(" "), ord("b"), ord("g"), ord("G"),
               curses.KEY_RESIZE, ord("x"), ord("q")]
d = run(12, scroll_keys)
print("SCROLL_KEYS_LEFT=" + str(len(d.keys)))
d = run(12, [ord("q"), ord("z")])
print("Q_KEYS_LEFT=" + str(len(d.keys)))
`]);
    for (const m of [
      "F1_TABS=True", "F1_NO_ELSEWHERE=True", "F1_FOOTER=True", "F1_IND=True",
      "END_ELSEWHERE=True", "END_QESC=True", "END_NO_TABS=True", "HOME_TABS=True",
      "DOWN_ROW3=True", "FIT_FOOTER=True", "FIT_NO_IND=True",
      "SCROLL_KEYS_LEFT=0", "Q_KEYS_LEFT=1",
    ]) {
      expect(stdout).toContain(m);
    }
  });

  it("_action_new_job: single prompt step; [CAT] prefix sets category; direct claude --bg launch", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, inspect
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
# n delegates to _edit_and_launch (shared with d/duplicate); inspect all three
src = inspect.getsource(mod.Dashboard._action_new_job) + inspect.getsource(mod.Dashboard._edit_and_launch) + inspect.getsource(mod.Dashboard._edit_job_prompt)
launch = inspect.getsource(mod.Dashboard._launch_job)
print("ONE_STEP=" + str(src.count("_edit_text(") == 1 and "category (blank" not in src))
print("PROMPT_MULTILINE=" + str("multiline=True" in src and "required=True" in src and "confirm_cancel=True" in src))
print("SPLITS_CAT=" + str("split_category(name_from_prompt(" in src))
print("NO_SB_BG=" + str("sb-bg" not in launch))
print("USES_CLAUDE_BG=" + str('"--bg"' in launch and '"--name"' in launch))
print("TAGS_SIDECAR=" + str('["category"] = cat' in launch and "save_sidecar" in launch))
print("RELOADS=" + str('self.reload()' in launch))
f = mod.split_category
print("SPLIT_CAT=" + repr(f("[proj] fix the login bug")))
print("SPLIT_JIRA=" + repr(f("[PROJ-17456] scaffold package")))
print("SPLIT_NONE=" + repr(f("Fix the login bug")))
print("SPLIT_EMPTY=" + repr(f("[AIW]")))
print("SPLIT_NOT_CAT=" + repr(f("[1/3] chain step")))
`]);
    expect(stdout).toContain("ONE_STEP=True");
    expect(stdout).toContain("PROMPT_MULTILINE=True");
    expect(stdout).toContain("SPLITS_CAT=True");
    expect(stdout).toContain("NO_SB_BG=True");
    expect(stdout).toContain("USES_CLAUDE_BG=True");
    expect(stdout).toContain("TAGS_SIDECAR=True");
    expect(stdout).toContain("RELOADS=True");
    expect(stdout).toContain("SPLIT_CAT=('PROJ', 'Fix the login bug')");
    expect(stdout).toContain("SPLIT_JIRA=('PROJ-17456', 'Scaffold package')");
    expect(stdout).toContain("SPLIT_NONE=('', 'Fix the login bug')");
    expect(stdout).toContain("SPLIT_EMPTY=('AIW', 'Untitled job')");
    expect(stdout).toContain("SPLIT_NOT_CAT=('', '[1/3] chain step')");
  });

  it("_launch_job selects the newly created job and records its category", async () => {
    const { execaSync } = await import("execa");
    makeJob("older001", { name: "Older job", createdAt: "2026-01-01T00:00:00Z" });
    writePins([]);
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, json, os, types
from pathlib import Path
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
jd = Path('${jobsDir}')
sidecar_path = jd / "sidecar.json"

class FakeScr:
    def getmaxyx(self): return (30, 100)
    def erase(self): pass

class FakeDash(mod.Dashboard):
    def __init__(self):
        self.scr = FakeScr()
        self.jobs_dir = jd; self.sidecar_path = sidecar_path
        self.sort_idx = 0; self.group_idx = 0; self.search = "older"
        self.expanded_chains = set(); self.selected = {"older001"}
        self.cursor = 0; self.scroll = 0; self.flash_msg = ""
        self.zombie_mode = False
        self.reload()
    def draw(self, flush=False): pass

# Fake claude --bg: create the job dir the way the daemon would.
_real_run = mod.subprocess.run
def fake_run(cmd, **kw):
    if cmd[0] != "claude":
        return _real_run(cmd, **kw)
    name = cmd[cmd.index("--name") + 1]
    d = jd / "newjob01"; d.mkdir()
    (d / "state.json").write_text(json.dumps({
        "name": name, "state": "working",
        "createdAt": "2026-02-01T00:00:00Z", "updatedAt": "2026-02-01T00:00:00Z"}))
    return types.SimpleNamespace(returncode=0, stdout="backgrounded newjob01", stderr="")
mod.subprocess.run = fake_run

mod._helper.dir_trusted = lambda cwd: True
d = FakeDash()
print("ROWS_BEFORE=" + str(len(d.rows)))
d._launch_job("PROJ", "Fix thing", "[PROJ] fix thing" + chr(10) + "more")
print("CURSOR_ID=" + d.rows[d.cursor]["id"])
print("CURSOR_NAME=" + d.rows[d.cursor]["name"])
print("SEARCH_CLEARED=" + str(d.search == ""))
print("SELECTED_CLEARED=" + str(d.selected == set()))
print("FLASH=" + d.flash_msg)
sc = json.load(open(sidecar_path))
print("SIDECAR_CAT=" + sc.get("newjob01", {}).get("category", ""))
`]);
    expect(stdout).toContain("ROWS_BEFORE=1");
    expect(stdout).toContain("CURSOR_ID=newjob01");
    expect(stdout).toContain("CURSOR_NAME=[PROJ] Fix thing");
    expect(stdout).toContain("SEARCH_CLEARED=True");
    expect(stdout).toContain("SELECTED_CLEARED=True");
    expect(stdout).toContain("FLASH=Launched: [PROJ] Fix thing");
    expect(stdout).toContain("SIDECAR_CAT=PROJ");
  });

  it("name_from_prompt: first line, collapsed whitespace, word-boundary truncation", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
f = mod.name_from_prompt
print("SIMPLE=" + repr(f("fix the login bug.")))
print("FIRST_LINE=" + repr(f("  \\n\\n- Review   PR #123\\nmore details here")))
print("SLASH_CMD=" + repr(f("/review-pr https://github.com/x/y/pull/9")))
long = "Investigate why the settings page crashes when switching accounts quickly on staging"
n = f(long)
print("TRUNC_LEN=" + str(len(n) <= 60))
print("TRUNC_WORD=" + str(not n.rstrip("…").endswith(" ") and n.endswith("…")))
print("TRUNC_PREFIX=" + str(long.startswith(n.rstrip("…").rstrip())))
print("EMPTY=" + repr(f("   \\n  ")))
`]);
    expect(stdout).toContain("SIMPLE='Fix the login bug'");
    expect(stdout).toContain("FIRST_LINE='Review PR #123'");
    expect(stdout).toContain("SLASH_CMD='/review-pr https://github.com/x/y/pull/9'");
    expect(stdout).toContain("TRUNC_LEN=True");
    expect(stdout).toContain("TRUNC_WORD=True");
    expect(stdout).toContain("TRUNC_PREFIX=True");
    expect(stdout).toContain("EMPTY='Untitled job'");
  });

  it("editor cursor movement: chars, words, and line start/end", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
b = "hello world  foo\\nbar baz"
ok = (
    mod.word_left(b, 11) == 6        # alt-left: start of "world"
    and mod.word_left(b, 6) == 0     # alt-left again: start of "hello"
    and mod.word_right(b, 0) == 5    # alt-right: end of "hello"
    and mod.word_right(b, 16) == 20  # alt-right crosses the newline
    and mod.line_start(b, 5) == 0    # shift-left on line 1
    and mod.line_end(b, 5) == 16     # shift-right on line 1
    and mod.line_start(b, 20) == 17  # shift-left on line 2
    and mod.line_end(b, 20) == len(b)
    and mod.line_up(b, 20) == 3      # up keeps the column
    and mod.line_down(b, 3) == 20    # down keeps the column
)
print("CURSOR_FNS=" + str(ok))
`]);
    expect(stdout).toContain("CURSOR_FNS=True");
  });

  // Drives Dashboard._edit_text with a scripted key list. ESC sequences are
  // written as 27, <bytes...>, -1 (the -1 ends the nodelay read).
  const EDITOR_DRIVER = `
import importlib.util, types
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod.curses.curs_set = lambda *_: None
mod.curses.nonl = lambda *_: None
mod.curses.nl = lambda *_: None

class FakeScr:
    def __init__(self, keys): self.keys = list(keys)
    def getch(self):
        if not self.keys: raise RuntimeError("editor asked for more keys than scripted")
        return self.keys.pop(0)
    def nodelay(self, *_): pass
    def timeout(self, *_): pass
    def getmaxyx(self): return (30, 100)

def bind_sgr_input(d):
    d._sgr_pending = ()
    d._esc_pending = None
    d._sgr_last_click = (0.0, -1, -1)
    d.parse_sgr_mouse = mod.Dashboard.parse_sgr_mouse
    for n in ("_burst_codes", "_deliver_sgr_mouse", "_sgr_bstate"):
        setattr(d, n, types.MethodType(getattr(mod.Dashboard, n), d))

def run_editor(keys, multiline=True, initial=""):
    """Returns (result, flashes) - flashes is every flash_msg seen at draw time."""
    d = types.SimpleNamespace(scr=FakeScr(keys), flash_msg="")
    flashes = []
    d._getch = types.MethodType(mod.Dashboard._getch, d)
    bind_sgr_input(d)
    d._read_escape_seq = types.MethodType(mod.Dashboard._read_escape_seq, d)
    d._draw_editor = lambda *a, **k: flashes.append(d.flash_msg)
    d._keylog = lambda *a, **k: None
    d.decode_csi_key = mod.Dashboard.decode_csi_key
    d.decode_shifted_key = mod.Dashboard.decode_shifted_key
    d.decode_alt_key = mod.Dashboard.decode_alt_key
    d.decode_bare_key = mod.Dashboard.decode_bare_key
    d._push_kitty_keys = lambda: None
    d._pop_kitty_keys = lambda: None
    d._confirm = lambda *a, **k: True
    d._disable_mouse = lambda: None
    d._enable_mouse = lambda: None
    d._edit_text = types.MethodType(mod.Dashboard._edit_text, d)
    out = d._edit_text("t", multiline=multiline, initial=initial, allow_empty=True, editor_mode="normal")
    return out, [f for f in flashes if f]

def typed(text): return [ord(c) for c in text]
ESC = 27
def esc(*bytes_): return [ESC, *bytes_, -1]
`;

  it("editor: alt-backspace (ESC DEL / ESC ^H / translated backspace) and Ctrl-W delete a word", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", EDITOR_DRIVER + `
import curses
print("ESC_DEL=" + repr(run_editor(typed("hello big world") + esc(0x7f) + [13])[0]))
print("ESC_BS=" + repr(run_editor(typed("hello big world") + esc(0x08) + [13])[0]))
print("ESC_KEYBS=" + repr(run_editor(typed("hello big world") + esc(curses.KEY_BACKSPACE) + [13])[0]))
print("CTRL_W=" + repr(run_editor(typed("hello big world") + [23, 23, 13])[0]))
# alt-backspace must NOT be taken as a lone Esc (which would cancel → None)
print("NOT_CANCELLED=" + str(run_editor(typed("abc") + esc(curses.KEY_BACKSPACE) + [13])[0] is not None))
# an unknown sequence is reported, not swallowed silently
out, flashes = run_editor(typed("abc") + esc(*b"[1;7Z") + [13])
print("UNKNOWN_FLASH=" + (flashes[-1] if flashes else ""))
print("UNKNOWN_KEEPS_TEXT=" + repr(out))
print("DELETE_WORD_FN=" + repr(mod.delete_word_left("one two  ", 9)))
`]);
    expect(stdout).toContain("ESC_DEL='hello big'");
    expect(stdout).toContain("ESC_BS='hello big'");
    expect(stdout).toContain("ESC_KEYBS='hello big'");
    expect(stdout).toContain("CTRL_W='hello'");
    expect(stdout).toContain("NOT_CANCELLED=True");
    expect(stdout).toContain("UNKNOWN_FLASH=Unrecognised key: ESC'[1;7Z'");
    expect(stdout).toContain("UNKNOWN_KEEPS_TEXT='abc'");
    expect(stdout).toContain("DELETE_WORD_FN=('one ', 4)");
  });

  it("editor: cmd-←/→ (CSI 1;9D/C) and raw Home/End go to line start/end; alt keeps word moves", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", EDITOR_DRIVER + `
# Type "abc def", jump to line start, insert "X", jump to end, insert "Y".
def probe(start_seq, end_seq):
    keys = typed("abc def") + esc(*start_seq) + typed("X") + esc(*end_seq) + typed("Y") + [13]
    return run_editor(keys)[0]
print("CMD=" + repr(probe(b"[1;9D", b"[1;9C")))
print("SHIFT=" + repr(probe(b"[1;2D", b"[1;2C")))
print("RAW_HOME_END=" + repr(probe(b"[H", b"[F")))
print("SS3_HOME_END=" + repr(probe(b"OH", b"OF")))
print("VT_HOME_END=" + repr(probe(b"[1~", b"[4~")))
# alt-left is still a word move: from the end, alt-left lands before "def"
print("ALT_WORD=" + repr(run_editor(typed("abc def") + esc(*b"[1;3D") + typed("X") + [13])[0]))
print("META_B=" + repr(run_editor(typed("abc def") + esc(ord("b")) + typed("X") + [13])[0]))
`]);
    expect(stdout).toContain("CMD='Xabc defY'");
    expect(stdout).toContain("SHIFT='Xabc defY'");
    expect(stdout).toContain("RAW_HOME_END='Xabc defY'");
    expect(stdout).toContain("SS3_HOME_END='Xabc defY'");
    expect(stdout).toContain("VT_HOME_END='Xabc defY'");
    expect(stdout).toContain("ALT_WORD='abc Xdef'");
    expect(stdout).toContain("META_B='abc Xdef'");
  });

  it("editor: Shift-Enter (CSI u / xterm / ESC CR), Alt-Enter and Ctrl-N insert newlines; Enter submits", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", EDITOR_DRIVER + `
def nl(seq_keys):
    return run_editor(typed("one") + seq_keys + typed("two") + [13])[0]
print("CSI_U=" + repr(nl(esc(*b"[13;2u"))))
print("XTERM=" + repr(nl(esc(*b"[27;2;13~"))))
print("ESC_CR=" + repr(nl(esc(13))))
print("CTRL_N=" + repr(nl([14])))
print("ENTER_SUBMITS=" + repr(run_editor(typed("one") + [13] + typed("ignored"))[0]))
# single-line editors never take a newline
print("SINGLE_LINE=" + repr(run_editor(typed("one") + esc(*b"[13;2u") + typed("two") + [13], multiline=False)[0]))
`]);
    expect(stdout).toContain("CSI_U='one\\ntwo'");
    expect(stdout).toContain("XTERM='one\\ntwo'");
    expect(stdout).toContain("ESC_CR='one\\ntwo'");
    expect(stdout).toContain("CTRL_N='one\\ntwo'");
    expect(stdout).toContain("ENTER_SUBMITS='one'");
    expect(stdout).toContain("SINGLE_LINE='onetwo'");
  });

  it("editor: long lines soft-wrap at the box width and ↑/↓ move by visual row", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", EDITOR_DRIVER + `
import curses
buf = "the quick brown fox jumps" + chr(10) + "x" * 12 + chr(10) + "end"
segs = mod.wrap_segments(buf, 10)
rows = [buf[a:b] for a, b, _ in segs]
print("ROWS=" + repr(rows))
print("FINALS=" + repr([f for _, _, f in segs]))
print("EMPTY=" + repr(mod.wrap_segments("", 10)))
# cursor at the wrap point belongs to the next visual row, col 0
print("CUR_AT_BREAK=" + repr(mod.cursor_rowcol(buf, segs, 10)))
print("CUR_END=" + repr(mod.cursor_rowcol(buf, segs, len(buf))))
# visual up/down keep the column and clamp to the row length
print("DOWN_FROM_0=" + str(mod.visual_down(buf, 2, 10)))       # "the quick " -> "brown fox " col 2
print("UP_FROM_ROW1=" + str(mod.visual_up(buf, 12, 10)))       # back to row 0 col 2
print("DOWN_CLAMPS=" + str(mod.visual_down(buf, 18, 10)))      # row1 col 8 -> "jumps" (len 5): col clamped to 5
# through the editor: ↓ from the first wrapped row lands on the second visual row of the same logical line
class WideScr(FakeScr):
    def getmaxyx(self): return (30, 14)   # editor width = 10
def run_wide(keys):
    d = types.SimpleNamespace(scr=WideScr(keys), flash_msg="")
    d._getch = types.MethodType(mod.Dashboard._getch, d)
    bind_sgr_input(d)
    d._read_escape_seq = types.MethodType(mod.Dashboard._read_escape_seq, d)
    d._editor_width = types.MethodType(mod.Dashboard._editor_width, d)
    d._draw_editor = lambda *a, **k: None
    d._keylog = lambda *a, **k: None
    d.decode_csi_key = mod.Dashboard.decode_csi_key
    d.decode_shifted_key = mod.Dashboard.decode_shifted_key
    d.decode_alt_key = mod.Dashboard.decode_alt_key
    d.decode_bare_key = mod.Dashboard.decode_bare_key
    d._push_kitty_keys = lambda: None
    d._pop_kitty_keys = lambda: None
    d._confirm = lambda *a, **k: True
    d._disable_mouse = lambda: None
    d._enable_mouse = lambda: None
    d._edit_text = types.MethodType(mod.Dashboard._edit_text, d)
    return d._edit_text("t", multiline=True, allow_empty=True)
# type 25 chars, Home (line start), ↓ (to visual row 2), insert "|"
out = run_wide(typed("the quick brown fox jumps") + [curses.KEY_HOME, curses.KEY_DOWN] + typed("|") + [13])
print("EDIT_DOWN=" + repr(out))
`]);
    expect(stdout).toContain("ROWS=['the quick ', 'brown fox ', 'jumps', 'xxxxxxxxxx', 'xx', 'end']");
    expect(stdout).toContain("FINALS=[False, False, True, False, True, True]");
    expect(stdout).toContain("EMPTY=[(0, 0, True)]");
    expect(stdout).toContain("CUR_AT_BREAK=(1, 0)");
    expect(stdout).toContain("CUR_END=(5, 3)");
    expect(stdout).toContain("DOWN_FROM_0=12");
    expect(stdout).toContain("UP_FROM_ROW1=2");
    expect(stdout).toContain("DOWN_CLAMPS=25");
    expect(stdout).toContain("EDIT_DOWN='the quick |brown fox jumps'");
  });

  it("editor: /slash autocompletion — discovery, matching, Tab/Enter accept, Esc hides", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", EDITOR_DRIVER + `
import curses, json, os, tempfile
from pathlib import Path

# --- discovery over a synthetic project + home ---
root = Path(tempfile.mkdtemp())
proj, home = root / "proj", root / "home"
(proj / ".claude/skills/review-pr").mkdir(parents=True)
(proj / ".claude/skills/review-pr/SKILL.md").write_text("---" + chr(10) + "name: review-pr" + chr(10) + "---" + chr(10) + "body")
(proj / ".claude/skills/dirname-only").mkdir(parents=True)
(proj / ".claude/skills/dirname-only/SKILL.md").write_text("no frontmatter")
(proj / ".claude/commands").mkdir(parents=True)
(proj / ".claude/commands/qc.md").write_text("quick commit")
(home / ".claude/skills/user-skill").mkdir(parents=True)
(home / ".claude/skills/user-skill/SKILL.md").write_text("---" + chr(10) + "name: user-skill" + chr(10) + "---")
plug = home / ".claude/plugins/cache/mkt/acme/1.0"
(plug / "skills/review").mkdir(parents=True)
(plug / "skills/review/SKILL.md").write_text("x")
(plug / "commands").mkdir(parents=True)
(plug / "commands/ship.md").write_text("x")
(home / ".claude/plugins").mkdir(parents=True, exist_ok=True)
(home / ".claude/plugins/installed_plugins.json").write_text(json.dumps(
    {"version": 2, "plugins": {"acme@mkt": [{"installPath": str(plug)}],
                               "gone@mkt": [{"installPath": str(root / "missing")}]}}))
print("DISCOVER=" + repr(mod.discover_skills(proj, home)))

# --- token + matching ---
print("TOK_START=" + repr(mod.slash_token("/rev", 4)))
print("TOK_MID=" + repr(mod.slash_token("/review-pr https://x", 3)))
print("TOK_AFTER_SPACE=" + repr(mod.slash_token("/review-pr https://x", 12)))
print("TOK_NOT_SLASH=" + repr(mod.slash_token("fix /rev", 8)))
print("TOK_EMPTY=" + repr(mod.slash_token("/", 1)))
skills = ["acme:review", "commit", "review-pr", "rename-job", "qc"]
print("MATCH_PREFIX_FIRST=" + repr(mod.match_skills(skills, "re")))
print("MATCH_SUBSTR=" + repr(mod.match_skills(skills, "view")))
print("MATCH_ALL=" + repr(mod.match_skills(skills, "")))

# --- editor flow with a stubbed skill list ---
def run_ac(keys):
    d = types.SimpleNamespace(scr=FakeScr(keys), flash_msg="")
    popups = []
    d._skills = lambda: skills
    d._getch = types.MethodType(mod.Dashboard._getch, d)
    bind_sgr_input(d)
    d._read_escape_seq = types.MethodType(mod.Dashboard._read_escape_seq, d)
    d._editor_width = types.MethodType(mod.Dashboard._editor_width, d)
    d._draw_editor = lambda *a, **k: popups.append(d._ac)
    d._keylog = lambda *a, **k: None
    d.decode_csi_key = mod.Dashboard.decode_csi_key
    d.decode_shifted_key = mod.Dashboard.decode_shifted_key
    d.decode_alt_key = mod.Dashboard.decode_alt_key
    d.decode_bare_key = mod.Dashboard.decode_bare_key
    d._push_kitty_keys = lambda: None
    d._pop_kitty_keys = lambda: None
    d._confirm = lambda *a, **k: True
    d._disable_mouse = lambda: None
    d._enable_mouse = lambda: None
    d._edit_text = types.MethodType(mod.Dashboard._edit_text, d)
    out = d._edit_text("t", multiline=True, allow_empty=True, complete_slash=True)
    return out, popups
out, popups = run_ac(typed("/rev") + [9] + typed("https://x") + [13])
print("TAB_ACCEPT=" + repr(out))
print("POPUP_SHOWN=" + repr(popups[4]))                # after typing "/rev"
print("POPUP_GONE_AFTER=" + str(popups[5] is None))    # cursor now past the word
out, _ = run_ac(typed("/re") + [curses.KEY_DOWN, 13] + typed("x") + [13])
print("ENTER_PICKS_SECOND=" + repr(out))
out, _ = run_ac(typed("/review-pr") + [13])
print("ENTER_EXACT_SUBMITS=" + repr(out))
out, popups = run_ac(typed("/re") + esc() + typed("x") + [13])
print("ESC_HIDES_NOT_CANCELS=" + repr(out))
print("HIDDEN_POPUP=" + str(popups[4] is None))
out, popups = run_ac(typed("fix /re") + [13])
print("NO_POPUP_MID_TEXT=" + str(all(p_ is None for p_ in popups)) + " " + repr(out))
`]);
    expect(stdout).toContain("DISCOVER=['acme:review', 'acme:ship', 'dirname-only', 'qc', 'review-pr', 'user-skill']");
    expect(stdout).toContain("TOK_START='rev'");
    expect(stdout).toContain("TOK_MID='review-pr'");
    expect(stdout).toContain("TOK_AFTER_SPACE=None");
    expect(stdout).toContain("TOK_NOT_SLASH=None");
    expect(stdout).toContain("TOK_EMPTY=''");
    expect(stdout).toContain("MATCH_PREFIX_FIRST=['review-pr', 'rename-job', 'acme:review']");
    expect(stdout).toContain("MATCH_SUBSTR=['acme:review', 'review-pr']");
    expect(stdout).toContain("MATCH_ALL=['acme:review', 'commit', 'review-pr', 'rename-job', 'qc']");
    expect(stdout).toContain("TAB_ACCEPT='/review-pr https://x'");
    expect(stdout).toContain("POPUP_SHOWN=(['review-pr', 'acme:review'], 0)");
    expect(stdout).toContain("POPUP_GONE_AFTER=True");
    expect(stdout).toContain("ENTER_PICKS_SECOND='/rename-job x'");
    expect(stdout).toContain("ENTER_EXACT_SUBMITS='/review-pr'");
    expect(stdout).toContain("ESC_HIDES_NOT_CANCELS='/rex'");
    expect(stdout).toContain("HIDDEN_POPUP=True");
    expect(stdout).toContain("NO_POPUP_MID_TEXT=True 'fix /re'");
  });

  it("sorts by age (most recently updated first, pinned on top)", async () => {
    makeJob("stale111", {
      name: "Stale",
      createdAt: "2026-07-25T10:00:00.000Z",
      updatedAt: "2026-06-01T10:00:00.000Z",
    });
    makeJob("fresh111", {
      name: "Fresh",
      createdAt: "2026-06-01T10:00:00.000Z",
      updatedAt: "2026-07-25T10:00:00.000Z",
    });
    makeJob("pinstale", {
      name: "Pinned stale",
      createdAt: "2026-05-01T10:00:00.000Z",
      updatedAt: "2026-05-01T10:00:00.000Z",
    });
    writePins(["pinstale"]);

    const { stdout } = await runDash(
      "--render-json", "--sort", "age",
    );
    const rows = JSON.parse(stdout);
    expect(rows.map((r: any) => r.name)).toEqual([
      "Pinned stale", "Fresh", "Stale",
    ]);
  });
});

describe("dash hand-off to claude", () => {
  it("_open_in_claude writes a supervised attach command and sets handoff flag", async () => {
    const { execaSync } = await import("execa");
    const resumeFile = join(fixtureDir, "resume.sh");
    writeFileSync(resumeFile, "");
    const testCwd = fixtureDir;

    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, types
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

row = {
    "id": "aaaa1111", "name": "Test job", "state": "done",
    "session_id": "sess-1234", "cwd": "${testCwd}",
    "kind": "job", "selectable": True,
}

class FakeDash:
    resume_file = "${resumeFile}"
    handoff_exit = False
    scr = None
    def _keylog(self, msg): pass
fake = FakeDash()
fake._open_in_claude = types.MethodType(mod.Dashboard._open_in_claude, fake)
fake._open_in_claude(row)

with open("${resumeFile}") as f:
    cmd = f.read().strip()
print("RESUME_CMD=" + cmd)
print("HANDOFF=" + str(fake.handoff_exit))
`]);
    expect(stdout).toContain("HANDOFF=True");
    expect(stdout).toContain("sb-agents-attach.py");
    expect(stdout).toContain("aaaa1111");
    expect(stdout).toContain("--cwd");
  });

  it("_enter_job on a job row routes through the attach hand-off", async () => {
    const { execaSync } = await import("execa");
    const resumeFile = join(fixtureDir, "resume2.sh");
    writeFileSync(resumeFile, "");

    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, types
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

row = {
    "id": "bbbb2222", "name": "Job two", "state": "working",
    "session_id": "sess-5678", "cwd": "/nonexistent-dir",
    "kind": "job", "selectable": True,
}

class FakeDash:
    resume_file = "${resumeFile}"
    handoff_exit = False
    scr = None
    rows = [row]
    cursor = 0
    def _keylog(self, msg): pass
fake = FakeDash()
fake._open_in_claude = types.MethodType(mod.Dashboard._open_in_claude, fake)
fake._enter_job = types.MethodType(mod.Dashboard._enter_job, fake)
fake._enter_job()

with open("${resumeFile}") as f:
    cmd = f.read().strip()
print("RESUME_CMD=" + cmd)
print("HANDOFF=" + str(fake.handoff_exit))
`]);
    expect(stdout).toContain("HANDOFF=True");
    expect(stdout).toContain("sb-agents-attach.py");
    expect(stdout).toContain("bbbb2222");
  });

  it("bash wrapper loops on exit 42 and re-launches dashboard", async () => {
    const { execaSync } = await import("execa");
    const markerFile = join(fixtureDir, "marker.txt");

    const fakeDash = join(fixtureDir, "fake-dash.py");
    writeFileSync(fakeDash, [
      "import sys, os",
      `resume_file = ""`,
      `for i, arg in enumerate(sys.argv):`,
      `    if arg == "--resume-file" and i + 1 < len(sys.argv):`,
      `        resume_file = sys.argv[i + 1]`,
      `marker = "${markerFile}"`,
      `if not os.path.exists(marker):`,
      `    with open(resume_file, "w") as f:`,
      `        f.write("touch " + marker + "\\n")`,
      `    sys.exit(42)`,
      `else:`,
      `    print("DASHBOARD_RESTORED")`,
      `    sys.exit(0)`,
    ].join("\n"));

    const wrapperScript = join(fixtureDir, "test-wrapper.sh");
    writeFileSync(wrapperScript, [
      "#!/bin/bash",
      "set -euo pipefail",
      `DASH="${fakeDash}"`,
      `RESUME_FILE="$(mktemp)"`,
      `trap 'rm -f "$RESUME_FILE"' EXIT`,
      "while true; do",
      `  python3 "$DASH" --resume-file "$RESUME_FILE" || rc=$?`,
      `  rc=\${rc:-0}`,
      `  if [[ $rc -ne 42 ]] || [[ ! -s "$RESUME_FILE" ]]; then`,
      "    break",
      "  fi",
      `  eval "$(cat "$RESUME_FILE")" || true`,
      `  : > "$RESUME_FILE"`,
      `  rc=0`,
      "done",
    ].join("\n"));

    const result = execaSync("bash", [wrapperScript]);
    expect(result.stdout).toContain("DASHBOARD_RESTORED");
    expect(existsSync(markerFile)).toBe(true);
  });
  it("real wrapper loop evals a $'…' hand-off command and re-selects the token", async () => {
    // Hand-off commands carry the wrapped Devin prompt, which is
    // multi-line; the dash quotes it as $'…' so line 1 of the resume
    // file stays one line. The real scripts/sb-agents loop must eval
    // that form intact and pass line 2 back as --select.
    const { execaSync } = await import("execa");
    const markerFile = join(fixtureDir, "marker-ansi-c.txt");
    const fakeDash = join(fixtureDir, "fake-dash-ansi-c.py");
    writeFileSync(fakeDash, [
      "import sys, os",
      `resume_file = ""`,
      `for i, arg in enumerate(sys.argv):`,
      `    if arg == "--resume-file" and i + 1 < len(sys.argv):`,
      `        resume_file = sys.argv[i + 1]`,
      `marker = "${markerFile}"`,
      `if not os.path.exists(marker):`,
      `    with open(resume_file, "w") as f:`,
      `        f.write("printf '%s' $'## Task\\\\n\\\\nfix it\\\\n' > " + marker + "\\n")`,
      `        f.write("devin:latest:AIW\\n")`,
      `    sys.exit(42)`,
      `print("DASHBOARD_RESTORED argv=" + " ".join(sys.argv[1:]))`,
      `sys.exit(0)`,
    ].join("\n"));

    const result = execaSync("bash", [SB_AGENTS, "dash"], {
      env: { ...process.env, SB_AGENTS_DASH_BIN: fakeDash },
    });
    expect(result.stdout).toContain("DASHBOARD_RESTORED");
    expect(result.stdout).toContain("--select devin:latest:AIW");
    expect(readFileSync(markerFile, "utf8")).toBe("## Task\n\nfix it\n");
  });
});

// ── claude-chain category ──────────────────────────────────────────────────

describe("claude-chain category", () => {
  it("passes bash -n syntax check", async () => {
    const { execaSync } = await import("execa");
    execaSync("bash", ["-n", CLAUDE_CHAIN]);
  });

  it("dry-run without category preserves existing name format", async () => {
    const chainFile = join(fixtureDir, "no-cat-chain.md");
    writeFileSync(chainFile, [
      "# Test Chain",
      "",
      "effort: low",
      "",
      "## Step One",
      "",
      "Do something.",
    ].join("\n"));

    const { execaSync } = await import("execa");
    const result = execaSync("bash", [CLAUDE_CHAIN, chainFile, "--dry-run"]);
    expect(result.stdout).toContain("agent name: Test Chain [1/1] Step One");
    const nameLine = result.stdout.split("\n").find((l: string) => l.includes("agent name:"));
    expect(nameLine).not.toMatch(/agent name: \[/);
  });

  it("dry-run with category prepends [CAT] to agent names", async () => {
    const chainFile = join(fixtureDir, "cat-chain.md");
    writeFileSync(chainFile, [
      "# My Chain",
      "",
      "category: WCAG",
      "effort: low",
      "",
      "## First Step",
      "",
      "Do the first thing.",
      "",
      "-----[NEXT_PROMPT]-----",
      "",
      "## Second Step",
      "",
      "Do the second thing.",
    ].join("\n"));

    const { execaSync } = await import("execa");
    const result = execaSync("bash", [CLAUDE_CHAIN, chainFile, "--dry-run"]);
    expect(result.stdout).toContain("agent name: [WCAG] My Chain [1/2] First Step");
    expect(result.stdout).toContain("agent name: [WCAG] My Chain [2/2] Second Step");
  });
});

// ── Dash image attachments in the new-job editor ─────────────────────────

describe("dash image attachments", () => {
  const pyDash = async (body: string): Promise<string> => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, inspect, json, os
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
${body}
`]);
    return stdout;
  };

  it("prompt_with_attachments numbers markers and appends a path footer", async () => {
    const out = await pyDash(`
body, paths = mod.prompt_with_attachments("Look at [image: /a.png] and\\n[image: /b c.png]\\nfix it")
print(json.dumps({"body": body, "paths": paths}))
print(json.dumps(mod.prompt_with_attachments("plain prompt")))
`);
    const [first, second] = out.trim().split("\n").map((l) => JSON.parse(l));
    expect(first.paths).toEqual(["/a.png", "/b c.png"]);
    expect(first.body).toContain("Look at [Image #1] and\n[Image #2]\nfix it");
    expect(first.body).toContain("view each with the Read tool");
    expect(first.body).toContain("[Image #1]: /a.png");
    expect(first.body).toContain("[Image #2]: /b c.png");
    expect(second).toEqual(["plain prompt", []]);
  });

  it("name_from_prompt ignores image markers and names image-only prompts", async () => {
    const out = await pyDash(`
print(mod.name_from_prompt("[image: /tmp/x.png] what is wrong here?"))
print(mod.name_from_prompt("[image: /tmp/shot.png]"))
print(mod.name_from_prompt("- fix the bug."))
`);
    expect(out.trim().split("\n")).toEqual([
      "What is wrong here?",
      "Image: shot.png",
      "Fix the bug",
    ]);
  });

  it("insert_image_marker keeps a space between the marker and text", async () => {
    const out = await pyDash(`
print(json.dumps(mod.insert_image_marker("abc", 3, "/p.png")))
print(json.dumps(mod.insert_image_marker("ab cd", 3, "/p.png")))
`);
    const [a, b] = out.trim().split("\n").map((l) => JSON.parse(l));
    expect(a).toEqual(["abc [image: /p.png] ", 20]);
    expect(b).toEqual(["ab [image: /p.png] cd", 19]);
  });

  it("pasted_image_path resolves plain, shell-escaped, quoted and file:// paths", async () => {
    const dir = join(fixtureDir, "dir with space");
    mkdirSync(dir, { recursive: true });
    const img = join(dir, "My Shot.png");
    writeFileSync(img, "not really a png");
    writeFileSync(join(dir, "notes.txt"), "text");
    const out = await pyDash(`
p = ${JSON.stringify(img)}
print(json.dumps([
    mod.pasted_image_path(p),
    mod.pasted_image_path(p.replace(" ", "\\\\ ") + "\\n"),
    mod.pasted_image_path("'" + p + "'"),
    mod.pasted_image_path("file://" + p.replace(" ", "%20")),
    mod.pasted_image_path("hello world"),
    mod.pasted_image_path("a\\nb"),
    mod.pasted_image_path("/nonexistent.png"),
    mod.pasted_image_path(os.path.join(os.path.dirname(p), "notes.txt")),
]))
`);
    const res = JSON.parse(out.trim());
    expect(res.slice(0, 4)).toEqual([img, img, img, img]);
    expect(res.slice(4)).toEqual([null, null, null, null]);
  });

  it("the job editor handles Ctrl-V and _launch_job expands markers", async () => {
    const out = await pyDash(`
print("CTRL_V_RAW" if "ch == 22 and allow_images" in inspect.getsource(mod.Dashboard._edit_text) else "no")
print("CTRL_V_CSI" if "ch = decoded" in inspect.getsource(mod.Dashboard._edit_text) else "no")
print("LAUNCH" if "prompt_with_attachments(prompt)" in inspect.getsource(mod.Dashboard._launch_job) else "no")
print("EDITOR" if "allow_images=True" in inspect.getsource(mod.Dashboard._edit_job_prompt) else "no")
print("HELP" if any(k.startswith("Ctrl-V") for _, keys in mod.Dashboard.HELP_SECTIONS for k, _ in keys) else "no")
`);
    expect(out.trim().split("\n")).toEqual(["CTRL_V_RAW", "CTRL_V_CSI", "LAUNCH", "EDITOR", "HELP"]);
  });
});

describe("dash chain expansion persistence", () => {
  const pyDash = async (body: string): Promise<string> => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, json, os, tempfile, pathlib
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

tmp = pathlib.Path(tempfile.mkdtemp()) / "prefs.json"
mod.DASH_PREFS_FILE = tmp

class FakeScr:
    def getmaxyx(self): return (30, 100)

class FakeDash(mod.Dashboard):
    def __init__(self, jobs):
        self.scr = FakeScr()
        self.jobs = jobs
        self.sidecar = {}; self.pins = []; self.pin_set = set()
        self.current = []; self.current_set = set()
        self.mem_map = {}
        self.sort_idx = 0; self.group_idx = 0; self.search = ""
        self.expanded_chains = mod._load_expanded_chains()
        self.selected = set()
        self.cursor = 0; self.scroll = 0; self.flash_msg = ""
        self.handoff_exit = False; self.zombie_mode = False
        self.total_jobs = len(self.jobs)
        self._rebuild_rows()
    def _clamp_scroll(self): pass

def job(jid, name):
    return {"_id": jid, "name": name, "state": "done",
            "createdAt": "2026-01-01T00:00:00Z",
            "updatedAt": "2026-01-01T00:00:00Z"}

JOBS = [job("a0000001", "Alpha [1/2] one"), job("a0000002", "Alpha [2/2] two"),
        job("b0000001", "Beta [1/1] only")]
${body}
`]);
    return stdout;
  };

  it("an expanded chain is written to the prefs file and restored next open", async () => {
    const out = await pyDash(`
d = FakeDash(JOBS)
print("START=" + json.dumps(sorted(d.expanded_chains)))
d.cursor = [i for i, r in enumerate(d.rows) if r["kind"] == mod.ROW_CHAIN_HEADER and r["name"] == "Alpha"][0]
d._toggle_expand()
print("AFTER_EXPAND=" + json.dumps(sorted(d.expanded_chains)))
print("FILE=" + json.dumps(json.load(open(tmp))["expanded_chains"]))

# a fresh dashboard picks the state back up
d2 = FakeDash(JOBS)
print("REOPEN=" + json.dumps(sorted(d2.expanded_chains)))
hdr = [r for r in d2.rows if r["kind"] == mod.ROW_CHAIN_HEADER and r["name"] == "Alpha"][0]
print("REOPEN_EXPANDED=" + str(hdr["expanded"]))
print("REOPEN_STEPS=" + str(len([r for r in d2.rows if r["kind"] == mod.ROW_CHAIN_STEP])))

# collapsing it again clears the stored entry
d2.cursor = d2.rows.index(hdr)
d2._toggle_expand()
print("AFTER_COLLAPSE=" + json.dumps(json.load(open(tmp))["expanded_chains"]))
print("REOPEN2=" + json.dumps(sorted(FakeDash(JOBS).expanded_chains)))
`);
    const res = Object.fromEntries(
      out.trim().split("\n").map((l) => {
        const i = l.indexOf("=");
        return [l.slice(0, i), l.slice(i + 1)];
      }),
    );
    expect(JSON.parse(res.START)).toEqual([]);
    expect(JSON.parse(res.AFTER_EXPAND)).toEqual(["Alpha"]);
    expect(JSON.parse(res.FILE)).toEqual(["Alpha"]);
    expect(JSON.parse(res.REOPEN)).toEqual(["Alpha"]);
    expect(res.REOPEN_EXPANDED).toBe("True");
    expect(res.REOPEN_STEPS).toBe("2");
    expect(JSON.parse(res.AFTER_COLLAPSE)).toEqual([]);
    expect(JSON.parse(res.REOPEN2)).toEqual([]);
  });

  it("E expand-all persists, and names of vanished chains are pruned", async () => {
    const out = await pyDash(`
d = FakeDash(JOBS)
d._action_expand_all()
print("ALL=" + json.dumps(json.load(open(tmp))["expanded_chains"]))

# Beta disappears; the next write drops it, Alpha survives
d2 = FakeDash([j for j in JOBS if not j["name"].startswith("Beta")])
print("LOADED=" + json.dumps(sorted(d2.expanded_chains)))
d2._persist_expanded()
print("PRUNED=" + json.dumps(json.load(open(tmp))["expanded_chains"]))

# left-arrow collapse persists too
d3 = FakeDash(JOBS)
d3._action_expand_all()
d3.cursor = [i for i, r in enumerate(d3.rows)
             if r["kind"] == mod.ROW_CHAIN_STEP and r["name"].startswith("Alpha")][0]
d3._collapse_chain_at_cursor()
print("LEFT=" + json.dumps(json.load(open(tmp))["expanded_chains"]))
`);
    const res = Object.fromEntries(
      out.trim().split("\n").map((l) => {
        const i = l.indexOf("=");
        return [l.slice(0, i), l.slice(i + 1)];
      }),
    );
    expect(JSON.parse(res.ALL)).toEqual(["Alpha", "Beta"]);
    expect(JSON.parse(res.LOADED)).toEqual(["Alpha", "Beta"]);
    expect(JSON.parse(res.PRUNED)).toEqual(["Alpha"]);
    expect(JSON.parse(res.LEFT)).toEqual(["Beta"]);
  });

  it("a corrupt or missing prefs entry falls back to no expanded chains", async () => {
    const out = await pyDash(`
tmp.write_text('{"expanded_chains": "nope", "hidden_columns": ["mem"]}')
print("BAD=" + json.dumps(sorted(mod._load_expanded_chains())))
tmp.write_text('{"expanded_chains": ["Alpha", 3, null]}')
print("MIXED=" + json.dumps(sorted(mod._load_expanded_chains())))
tmp.unlink()
print("MISSING=" + json.dumps(sorted(mod._load_expanded_chains())))

# saving keeps other prefs intact
tmp.write_text('{"hidden_columns": ["mem"]}')
mod._save_expanded_chains({"Beta", "Alpha"})
print("MERGED=" + json.dumps(json.load(open(tmp)), sort_keys=True))
`);
    const res = Object.fromEntries(
      out.trim().split("\n").map((l) => {
        const i = l.indexOf("=");
        return [l.slice(0, i), l.slice(i + 1)];
      }),
    );
    expect(JSON.parse(res.BAD)).toEqual([]);
    expect(JSON.parse(res.MIXED)).toEqual(["Alpha"]);
    expect(JSON.parse(res.MISSING)).toEqual([]);
    expect(JSON.parse(res.MERGED)).toEqual({
      expanded_chains: ["Alpha", "Beta"],
      hidden_columns: ["mem"],
    });
  });
});

describe("dash chain tier inheritance", () => {
  const pyDash = async (body: string): Promise<Record<string, string>> => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, json, pathlib, tempfile
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

mod.build_mem_map = lambda jobs: {}
JOBS_DIR = pathlib.Path(tempfile.mkdtemp())

def add_job(jid, name, created):
    d = JOBS_DIR / jid
    d.mkdir(parents=True, exist_ok=True)
    (d / "state.json").write_text(json.dumps({
        "name": name, "state": "done",
        "createdAt": created, "updatedAt": created,
    }))

def write(fname, ids):
    (JOBS_DIR / fname).write_text(json.dumps(ids))

def read(fname):
    f = JOBS_DIR / fname
    return json.loads(f.read_text()) if f.exists() else []

class FakeScr:
    def getmaxyx(self): return (40, 120)

class FakeDash(mod.Dashboard):
    def __init__(self):
        self.scr = FakeScr()
        self.jobs_dir = JOBS_DIR
        self.sidecar_path = JOBS_DIR / "sidecar.json"
        self.sort_idx = 0; self.group_idx = 0; self.search = ""
        self.expanded_chains = {"Alpha"}
        self.selected = set(); self.cursor = 0; self.scroll = 0
        self.flash_msg = ""; self.handoff_exit = False; self.zombie_mode = False
        self.reload()
    def _clamp_scroll(self): pass
    def _persist_expanded(self): pass

def header(d, name="Alpha"):
    return [i for i, r in enumerate(d.rows)
            if r["kind"] == mod.ROW_CHAIN_HEADER and r["name"] == name][0]

add_job("a0000001", "Alpha [1/3] one", "2026-01-01T00:00:00Z")
add_job("a0000002", "Alpha [2/3] two", "2026-01-02T00:00:00Z")
add_job("z0000001", "Zeta standalone", "2026-01-04T00:00:00Z")
${body}
`]);
    return Object.fromEntries(
      stdout.trim().split("\n").map((l) => {
        const i = l.indexOf("=");
        return [l.slice(0, i), l.slice(i + 1)];
      }),
    );
  };

  it("prepare_rows puts a new chain step on its chain's tier", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, json
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

def job(jid, name, created):
    return {"_id": jid, "name": name, "state": "done",
            "createdAt": created, "updatedAt": created}

jobs = [
    job("a0000001", "Alpha [1/3] one", "2026-01-01T00:00:00Z"),
    job("a0000002", "Alpha [2/3] two", "2026-01-02T00:00:00Z"),
    job("a0000003", "Alpha [3/3] three", "2026-01-05T00:00:00Z"),
    job("z0000001", "Zeta standalone", "2026-01-04T00:00:00Z"),
]
rows = mod.prepare_rows(
    jobs, {}, {"a0000001"}, current_set={"a0000002"},
    expanded_chains={"Alpha"},
)
print("KINDS=" + json.dumps([r["kind"] for r in rows]))
print("NEW_PINNED=" + str([r for r in rows if r["id"] == "a0000003"][0]["pinned"]))
print("NEW_CURRENT=" + str([r for r in rows if r["id"] == "a0000003"][0]["current"]))
print("STANDALONE=" + str([r for r in rows if r["id"] == "z0000001"][0]["pinned"]))

# an untouched chain stays on the regular tier
rows2 = mod.prepare_rows(jobs, {}, set(), expanded_chains={"Alpha"})
print("UNPINNED=" + json.dumps(
    sorted({r.get("pinned") for r in rows2 if r["kind"] != "separator"})))
`]);
    const res = Object.fromEntries(
      stdout.trim().split("\n").map((l) => {
        const i = l.indexOf("=");
        return [l.slice(0, i), l.slice(i + 1)];
      }),
    );
    // header + 3 steps together and the line that closes the chain's block,
    // then the separator, then the standalone job
    expect(JSON.parse(res.KINDS)).toEqual([
      "chain_header", "chain_step", "chain_step", "chain_step", "block_end",
      "separator", "job",
    ]);
    expect(res.NEW_PINNED).toBe("True");
    expect(res.NEW_CURRENT).toBe("True");
    expect(res.STANDALONE).toBe("False");
    expect(JSON.parse(res.UNPINNED)).toEqual([false]);
  });

  it("a job that starts into a pinned chain is pinned on the next reload", async () => {
    const res = await pyDash(`
write("pins.json", ["a0000001", "a0000002"])
d = FakeDash()
add_job("a0000003", "Alpha [3/3] three", "2026-01-05T00:00:00Z")
d.reload()
print("PINS=" + json.dumps(sorted(read("pins.json"))))
print("ROWS=" + json.dumps([r["id"] for r in d.rows]))

# and the chain still pins/unpins as one unit afterwards
d.cursor = header(d)
d._action_pin()
print("FLASH=" + d.flash_msg)
print("AFTER_UNPIN=" + json.dumps(read("pins.json")))
`);
    expect(JSON.parse(res.PINS)).toEqual(["a0000001", "a0000002", "a0000003"]);
    expect(JSON.parse(res.ROWS)).toEqual([
      "chain:Alpha", "a0000001", "a0000002", "a0000003", "end:chain:Alpha",
      "", "z0000001",
    ]);
    expect(res.FLASH).toBe("Unpinned chain (3 steps)");
    expect(JSON.parse(res.AFTER_UNPIN)).toEqual([]);
  });

  it("a job that starts into a chain hoisted with c is hoisted too", async () => {
    const res = await pyDash(`
write("pins.json", ["z0000001"])
write("current.json", ["a0000001", "a0000002"])
d = FakeDash()
add_job("a0000003", "Alpha [3/3] three", "2026-01-05T00:00:00Z")
d.reload()
print("CURRENT=" + json.dumps(sorted(read("current.json"))))
print("PINS=" + json.dumps(read("pins.json")))
print("TIERS=" + json.dumps([
    [r["id"], r.get("current"), r.get("pinned")] for r in d.rows]))

d.cursor = header(d)
d._action_current()
print("FLASH=" + d.flash_msg)
print("AFTER=" + json.dumps(read("current.json")))
`);
    expect(JSON.parse(res.CURRENT)).toEqual([
      "a0000001", "a0000002", "a0000003",
    ]);
    // the standalone pinned job is left alone
    expect(JSON.parse(res.PINS)).toEqual(["z0000001"]);
    expect(JSON.parse(res.TIERS)).toEqual([
      ["chain:Alpha", true, false],
      ["a0000001", true, false],
      ["a0000002", true, false],
      ["a0000003", true, false],
      // the chain's closing line is on no tier
      ["end:chain:Alpha", false, false],
      ["", false, false],
      ["z0000001", false, true],
    ]);
    expect(res.FLASH).toBe("Unmarked chain (3 steps) current task");
    expect(JSON.parse(res.AFTER)).toEqual([]);
  });

  it("chains nobody pinned are left alone and nothing is rewritten", async () => {
    const res = await pyDash(`
write("pins.json", ["z0000001"])
d = FakeDash()
add_job("a0000003", "Alpha [3/3] three", "2026-01-05T00:00:00Z")
d.reload()
print("PINS=" + json.dumps(read("pins.json")))
print("CURRENT_FILE=" + str((JOBS_DIR / "current.json").exists()))
print("CHAIN_PINNED=" + str(d.rows[[i for i, r in enumerate(d.rows)
    if r["kind"] == mod.ROW_CHAIN_HEADER][0]]["pinned"]))
`);
    expect(JSON.parse(res.PINS)).toEqual(["z0000001"]);
    expect(res.CURRENT_FILE).toBe("False");
    expect(res.CHAIN_PINNED).toBe("False");
  });
});

describe("dash refresh hotkey", () => {
  const pyDash = async (body: string): Promise<string> => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, inspect, types
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
${body}
`]);
    return stdout;
  };

  it("r calls _action_refresh in the main list and the zombie view", async () => {
    const out = await pyDash(`
def make(handler):
    calls = []
    d = types.SimpleNamespace(rows=[{"kind": "job", "id": "j"}], cursor=0,
                              scr=None, flash_msg="", _tab_focus=None, _topbar_focus=None,
                              _topbar_items=[], _view_focus=None, _view_items=())
    d._cursor_row_id = types.MethodType(mod.Dashboard._cursor_row_id, d)
    d._action_refresh = lambda: calls.append("refresh")
    d._handle = types.MethodType(handler, d)
    return d, calls

d, calls = make(mod.Dashboard._handle_key)
print("MAIN=" + str(d._handle(ord("r")) is True and calls == ["refresh"]))

d, calls = make(mod.Dashboard._handle_zombie_key)
print("ZOMBIE=" + str(d._handle(ord("r")) is True and calls == ["refresh"]))
`);
    expect(out.trim().split("\n")).toEqual(["MAIN=True", "ZOMBIE=True"]);
  });

  it("_action_refresh reloads and keeps the cursor on the same job", async () => {
    const out = await pyDash(`
class FakeDash(mod.Dashboard):
    def __init__(self):
        self.rows = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
        self.cursor = 2          # on "c"
        self.flash_msg = ""
        self.total_jobs = 3
        self.reloaded = 0
    def reload(self):
        self.reloaded += 1
        # a new job appeared at the top, so "c" shifts down a row
        self.rows = [{"id": "new"}, {"id": "a"}, {"id": "b"}, {"id": "c"}]
        self.total_jobs = 4
    def _clamp_scroll(self):
        pass

d = FakeDash()
d._action_refresh()
print("RELOADED=" + str(d.reloaded))
print("CURSOR=" + str(d.cursor))
print("FLASH=" + d.flash_msg)

# empty list: no cursor to keep, still reloads without blowing up
e = FakeDash()
e.rows = []
e.cursor = 0
e._action_refresh()
print("EMPTY_RELOADED=" + str(e.reloaded))
`);
    const res = Object.fromEntries(
      out.trim().split("\n").map((l) => l.split("=") as [string, string]),
    );
    expect(res.RELOADED).toBe("1");
    expect(res.CURSOR).toBe("3");
    expect(res.FLASH).toBe("Refreshed — 4 job(s)");
    expect(res.EMPTY_RELOADED).toBe("1");
  });

  it("r is documented in the help screen and both footers", async () => {
    const out = await pyDash(`
print("HELP" if any(k == "r" for _, keys in mod.Dashboard.HELP_SECTIONS
                    for k, _ in keys) else "no")
src = inspect.getsource(mod.Dashboard._footer_text)
print("FOOTERS" if src.count("r=refresh") == 3 else "no")
`);
    expect(out.trim().split("\n")).toEqual(["HELP", "FOOTERS"]);
  });
});

// ── Chain header glyph, chain rename, --open launch ─────────────────────────

describe("dash chain header glyph", () => {
  it("header rows get one link, step rows get five", async () => {
    const { execaSync } = await import("execa");
    makeJob("c0000001", { name: "Alpha [1/2] one" });
    makeJob("c0000002", { name: "Alpha [2/2] two" });
    makeJob("d0000001", { name: "Plain job" });
    const { stdout } = execaSync(PYTHON, [SB_AGENTS_DASH, "--render", "--expand-chains"], {
      env: { ...process.env, HOME: jobsDir, SB_AGENTS_JOBS_DIR: jobsDir, SB_AGENTS_SIDECAR: sidecarPath },
    });
    const lines = stdout.split("\n");
    const header = lines.find((l) => l.includes("Alpha (2/2 steps"));
    expect(header).toBeDefined();
    expect(header).toContain("▾ ⛓ ");
    expect(header).not.toContain("⛓⛓");
    const steps = lines.filter((l) => /Alpha \[\d\/2\]/.test(l));
    expect(steps).toHaveLength(2);
    for (const s of steps) expect(s).toContain("⛓⛓⛓⛓⛓");
    const plain = lines.find((l) => l.includes("Plain job"));
    expect(plain).not.toContain("⛓");
  });

  it("chain glyphs use text presentation (no VS16) so wcwidth matches the terminal", async () => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
gs = (mod.CHAIN_HEADER_GLYPH, mod.CHAIN_CATEGORY_GLYPH)
print("OK=" + str(all("\\ufe0f" not in g for g in gs) and mod.display_width(mod.CHAIN_CATEGORY_GLYPH) == 5 and mod.display_width(mod.CHAIN_HEADER_GLYPH) == 1))
`]);
    expect(stdout).toContain("OK=True");
  });
});

describe("dash chain rename", () => {
  const pyDash = async (body: string): Promise<Record<string, string>> => {
    const { execaSync } = await import("execa");
    const { stdout } = execaSync(PYTHON, ["-c", `
import importlib.util, json, os, tempfile, pathlib
spec = importlib.util.spec_from_file_location('dash', '${SB_AGENTS_DASH}')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod.DASH_PREFS_FILE = pathlib.Path(tempfile.mkdtemp()) / "prefs.json"

class FakeScr:
    def getmaxyx(self): return (30, 100)

class FakeDash(mod.Dashboard):
    def __init__(self, answer):
        self.scr = FakeScr()
        self.jobs_dir = pathlib.Path('${"__JOBS__"}')
        self.sidecar_path = pathlib.Path('${"__SIDECAR__"}')
        self.answer = answer
        self.sort_idx = 0; self.group_idx = 0; self.search = ""
        self.expanded_chains = set()
        self.selected = set()
        self.cursor = 0; self.scroll = 0; self.flash_msg = ""
        self.handoff_exit = False; self.zombie_mode = False
        self.reload()
    def _clamp_scroll(self): pass
    def _read_current(self): return []
    def _input_prompt(self, prompt_text, allow_empty=False, initial=""):
        self.prompt_seen = (prompt_text, initial)
        return self.answer

def names():
    out = {}
    for d in sorted(os.listdir('${"__JOBS__"}')):
        sf = os.path.join('${"__JOBS__"}', d, "state.json")
        if os.path.isfile(sf):
            out[d] = json.load(open(sf))["name"]
    return out

def header_index(d, name):
    return [i for i, r in enumerate(d.rows)
            if r["kind"] == mod.ROW_CHAIN_HEADER and r["name"] == name][0]
${body}
`.replace(/__JOBS__/g, jobsDir).replace(/__SIDECAR__/g, sidecarPath)]);
    return Object.fromEntries(
      stdout.trim().split("\n").map((l) => {
        const i = l.indexOf("=");
        return [l.slice(0, i), l.slice(i + 1)];
      }),
    );
  };

  it("rename_chain_step swaps the title and keeps the step marker", async () => {
    const res = await pyDash(`
print("A=" + mod.rename_chain_step("[C] Old title [2/5] Step 2: do x", "[C] New"))
print("B=" + mod.rename_chain_step("Old Chain [1/3] first", "New"))
print("C=" + mod.rename_chain_step("Not a chain", "New"))
`);
    expect(res.A).toBe("[C] New [2/5] Step 2: do x");
    expect(res.B).toBe("New Chain [1/3] first");
    expect(res.C).toBe("Not a chain");
  });

  it("Ctrl-R on a chain header renames every step and keeps them clustered", async () => {
    makeJob("a0000001", { name: "[C] Alpha [1/2] Step 1: one" });
    makeJob("a0000002", { name: "[C] Alpha [2/2] Step 2: two" });
    makeJob("b0000001", { name: "[C] Beta [1/1] only" });
    makeJob("d0000001", { name: "Plain job" });
    const res = await pyDash(`
d = FakeDash("[C] Alpha renamed")
d.expanded_chains = {"[C] Alpha"}
d._rebuild_rows()
d.cursor = header_index(d, "[C] Alpha")
d._action_rename()
print("PROMPT=" + json.dumps(d.prompt_seen))
print("NAMES=" + json.dumps(names(), sort_keys=True))
print("FLASH=" + d.flash_msg)
print("EXPANDED=" + json.dumps(sorted(d.expanded_chains)))
print("CURSOR=" + d.rows[d.cursor]["id"])
print("HEADERS=" + json.dumps([r["name"] for r in d.rows if r["kind"] == mod.ROW_CHAIN_HEADER]))
sc = json.load(open('${"__SIDECAR__"}'))
print("SIDECAR=" + json.dumps({k: v.get("originalName") for k, v in sc.items()}, sort_keys=True))
`);
    expect(JSON.parse(res.PROMPT)).toEqual(["Rename chain", "[C] Alpha"]);
    expect(JSON.parse(res.NAMES)).toEqual({
      a0000001: "[C] Alpha renamed [1/2] Step 1: one",
      a0000002: "[C] Alpha renamed [2/2] Step 2: two",
      b0000001: "[C] Beta [1/1] only",
      d0000001: "Plain job",
    });
    expect(res.FLASH).toContain("Renamed chain (2 steps)");
    expect(JSON.parse(res.EXPANDED)).toEqual(["[C] Alpha renamed"]);
    expect(res.CURSOR).toBe("chain:[C] Alpha renamed");
    expect(JSON.parse(res.HEADERS)).toContain("[C] Alpha renamed");
    expect(JSON.parse(res.HEADERS)).not.toContain("[C] Alpha");
    expect(JSON.parse(res.SIDECAR)).toEqual({
      a0000001: "[C] Alpha [1/2] Step 1: one",
      a0000002: "[C] Alpha [2/2] Step 2: two",
    });
  });

  it("Esc, blank and unchanged answers leave the chain alone", async () => {
    makeJob("a0000001", { name: "Alpha [1/2] one" });
    makeJob("a0000002", { name: "Alpha [2/2] two" });
    const res = await pyDash(`
for label, answer in (("ESC", None), ("SAME", "Alpha"), ("BLANK", "   ")):
    d = FakeDash(answer)
    d.cursor = header_index(d, "Alpha")
    d._action_rename()
    print(label + "=" + json.dumps([sorted(names().values()), d.flash_msg]))
`);
    for (const key of ["ESC", "SAME", "BLANK"]) {
      const [names, flash] = JSON.parse(res[key]);
      expect(names).toEqual(["Alpha [1/2] one", "Alpha [2/2] two"]);
      if (key === "ESC") expect(flash).toBe("");
      else expect(flash).toBe("Name unchanged");
    }
  });

  it("a single step still renames on its own", async () => {
    makeJob("a0000001", { name: "Alpha [1/2] one" });
    makeJob("a0000002", { name: "Alpha [2/2] two" });
    const res = await pyDash(`
d = FakeDash("Alpha [2/2] two (edited)")
d.expanded_chains = {"Alpha"}
d._rebuild_rows()
d.cursor = [i for i, r in enumerate(d.rows) if r["id"] == "a0000002"][0]
d._action_rename()
print("NAMES=" + json.dumps(names(), sort_keys=True))
print("FLASH=" + d.flash_msg)
`);
    expect(JSON.parse(res.NAMES)).toEqual({
      a0000001: "Alpha [1/2] one",
      a0000002: "Alpha [2/2] two (edited)",
    });
    expect(res.FLASH).toContain("Renamed →");
  });
});

describe("dash --open launch (notification click path)", () => {
  it("writes the supervised attach hand-off and exits 42 without a terminal", async () => {
    const { execaSync } = await import("execa");
    makeJob("e0000001", { name: "Open me", cwd: fixtureDir });
    const resumeFile = join(fixtureDir, "resume.txt");
    writeFileSync(resumeFile, "");
    let exitCode = 0;
    try {
      execaSync(PYTHON, [
        SB_AGENTS_DASH, "--open", "e0000001", "--resume-file", resumeFile,
        "--jobs-dir", jobsDir, "--sidecar", sidecarPath,
      ], { stdin: "ignore" });
    } catch (err: any) {
      exitCode = err.exitCode;
    }
    expect(exitCode).toBe(42);
    const [cmd, selectId] = readFileSync(resumeFile, "utf8").trim().split("\n");
    expect(cmd).toContain("sb-agents-attach.py");
    expect(cmd).toContain("e0000001");
    expect(cmd).toContain(`--cwd ${fixtureDir}`);
    expect(selectId).toBe("e0000001");
  });

  it("an unknown job id falls back to the normal launch path", async () => {
    const { execaSync } = await import("execa");
    const resumeFile = join(fixtureDir, "resume.txt");
    writeFileSync(resumeFile, "");
    let exitCode = 0;
    let stderr = "";
    try {
      execaSync(PYTHON, [
        SB_AGENTS_DASH, "--open", "nope0000", "--resume-file", resumeFile,
        "--jobs-dir", jobsDir, "--sidecar", sidecarPath,
      ], { stdin: "ignore" });
    } catch (err: any) {
      exitCode = err.exitCode;
      stderr = err.stderr;
    }
    expect(exitCode).toBe(1);
    expect(stderr).toContain("Not a terminal");
    expect(readFileSync(resumeFile, "utf8")).toBe("");
  });

  it("the real sb-agents loop passes --open once, then re-launches with --select", async () => {
    const { execaSync } = await import("execa");
    const argLog = join(fixtureDir, "args.log");
    const fakeDash = join(fixtureDir, "fake-dash.py");
    writeFileSync(fakeDash, [
      "import sys",
      "args = sys.argv[1:]",
      `with open("${argLog}", "a") as f: f.write(" ".join(args) + "\\n")`,
      "resume = args[args.index('--resume-file') + 1]",
      "if '--open' in args:",
      "    with open(resume, 'w') as f: f.write('true\\n' + args[args.index('--open') + 1] + '\\n')",
      "    sys.exit(42)",
      "print('TABLE_SHOWN')",
    ].join("\n"));
    const result = execaSync("bash", [SB_AGENTS, "dash", "--open", "job1234", "--sort", "name"], {
      env: { ...process.env, SB_AGENTS_DASH_BIN: fakeDash },
    });
    expect(result.stdout).toContain("TABLE_SHOWN");
    const launches = readFileSync(argLog, "utf8").trim().split("\n");
    expect(launches).toHaveLength(2);
    expect(launches[0]).toContain("--open job1234");
    expect(launches[0]).toContain("--sort name");
    expect(launches[1]).not.toContain("--open");
    expect(launches[1]).toContain("--select job1234");
    expect(launches[1]).toContain("--sort name");
  });
});
