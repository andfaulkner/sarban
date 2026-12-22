import { describe, it, expect } from "vitest";
import { join } from "path";
import {
  existsSync,
  lstatSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  readlinkSync,
  realpathSync,
  symlinkSync,
  writeFileSync,
} from "fs";
import { tmpdir } from "os";

// The runner used from outside the workspace: reached through a symlink on
// PATH, with the project taken from where it is run.

const REPO_ROOT = join(__dirname, "..", "..");
const CHAIN = join(REPO_ROOT, "scripts", "claude-chain");
const INSTALL = join(REPO_ROOT, "scripts", "chain-install.sh");
const SKILLS = join(REPO_ROOT, ".claude", "skills");
const SKILL = join(SKILLS, "create-chain");
const WATCH = join(REPO_ROOT, "scripts", "chain-watch.py");
const FAKE_RUNNER = join(REPO_ROOT, "tests", "chain-watch", "fake-runner.sh");
const FAKE_DEVIN = join(__dirname, "fake-devin-p.py");

function tmp(prefix: string): string {
  return realpathSync(mkdtempSync(join(tmpdir(), prefix)));
}

// CHAIN_* from the caller's shell must not leak into these runs.
function cleanEnv(extra: Record<string, string> = {}) {
  const env: Record<string, string | undefined> = { ...process.env, ...extra };
  for (const key of ["CHAIN_ROOT", "CHAIN_CMD", "CHAIN_STATE_DIR", "CHAIN_PROMPTS_DIR"]) {
    if (!(key in extra)) delete env[key];
  }
  return env;
}

async function sh(cmd: string, args: string[], cwd: string, env: Record<string, string> = {}) {
  const { execa } = await import("execa");
  return execa(cmd, args, { cwd, reject: false, env: cleanEnv(env), extendEnv: false });
}

async function gitRepo(): Promise<string> {
  const dir = tmp("chain-proj-");
  await sh("git", ["init", "-q"], dir);
  return dir;
}

// A symlink to the runner in a throwaway bin dir, as chain-install makes.
function linkedRunner(): string {
  const bin = tmp("chain-bin-");
  const link = join(bin, "claude-chain");
  symlinkSync(CHAIN, link);
  return link;
}

function where(stdout: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const line of stdout.split("\n")) {
    const m = line.match(/^([a-z ]+):\s+(.*)$/);
    if (m) out[m[1]] = m[2];
  }
  return out;
}

describe("claude-chain project root", () => {
  it("is the git repo it is run from, even from a subdirectory", async () => {
    const proj = await gitRepo();
    mkdirSync(join(proj, "src", "deep"), { recursive: true });
    const r = await sh(linkedRunner(), ["--where"], join(proj, "src", "deep"));
    expect(r.exitCode).toBe(0);
    const w = where(r.stdout);
    expect(w["project root"]).toBe(proj);
    expect(w["prompts dir"]).toBe(join(proj, "docs", "prompts"));
    expect(w["state dir"]).toBe(join(proj, "tmp", "chain-runs"));
    expect(w["runner"]).toBe(CHAIN);
  });

  it("is the current directory outside a git repo", async () => {
    const dir = tmp("chain-plain-");
    const r = await sh(linkedRunner(), ["--where"], dir, { GIT_CEILING_DIRECTORIES: dir });
    expect(where(r.stdout)["project root"]).toBe(dir);
  });

  it("CHAIN_ROOT, CHAIN_STATE_DIR and CHAIN_PROMPTS_DIR override it", async () => {
    const proj = await gitRepo();
    const other = tmp("chain-other-");
    const r = await sh(linkedRunner(), ["--where"], proj, {
      CHAIN_ROOT: other,
      CHAIN_STATE_DIR: "/somewhere/state",
      CHAIN_PROMPTS_DIR: "/somewhere/prompts",
    });
    const w = where(r.stdout);
    expect(w["project root"]).toBe(other);
    expect(w["state dir"]).toBe("/somewhere/state");
    expect(w["prompts dir"]).toBe("/somewhere/prompts");

    const bad = await sh(linkedRunner(), ["--where"], proj, { CHAIN_ROOT: "/no/such/dir" });
    expect(bad.exitCode).toBe(1);
    expect(bad.stderr).toContain("CHAIN_ROOT");
  });

  it("resolves a relative cwd: from the project root", async () => {
    const proj = await gitRepo();
    mkdirSync(join(proj, "pkg"));
    const file = join(tmp("chain-file-"), "x-prompt.md");
    writeFileSync(file, "# T\n\ncwd: pkg\n\n## One\n\nDo it.\n");
    const r = await sh(linkedRunner(), [file, "--dry-run", "--devin"], proj, {
      SB_AGENTS_DEVIN_BIN: "devin-test-bin",
    });
    expect(r.exitCode).toBe(0);
    expect(r.stdout).toContain(`Working directory for this task: ${join(proj, "pkg")}`);
  });
});

describe("claude-chain --preamble", () => {
  const shipped = readFileSync(join(REPO_ROOT, "docs", "prompts", "chain-step-preamble.md"), "utf8");

  it("prints the shipped block, markers included, in a project without one", async () => {
    const proj = await gitRepo();
    const r = await sh(linkedRunner(), ["--preamble"], proj);
    expect(r.exitCode).toBe(0);
    const lines = r.stdout.split("\n");
    expect(lines[0]).toBe("<!-- BEGIN CHAIN-STEP-PREAMBLE -->");
    expect(lines[lines.length - 1]).toBe("<!-- END CHAIN-STEP-PREAMBLE -->");
    expect(shipped).toContain(r.stdout);
  });

  it("tells every step to commit its own work and to end with result:", async () => {
    const proj = await gitRepo();
    const { stdout } = await sh(linkedRunner(), ["--preamble"], proj);
    expect(stdout).toContain("**Commit your own work.**");
    expect(stdout).toContain('git commit -m "…" -- <file>…');
    expect(stdout).toContain("`git add -A`");
    // The result: line stays the last constraint.
    expect(stdout.indexOf("Commit your own work")).toBeLessThan(
      stdout.indexOf("End your final message with a `result:` line"),
    );
  });

  it("prefers the project's own preamble file", async () => {
    const proj = await gitRepo();
    mkdirSync(join(proj, "docs", "prompts"), { recursive: true });
    writeFileSync(
      join(proj, "docs", "prompts", "chain-step-preamble.md"),
      "intro\n<!-- BEGIN CHAIN-STEP-PREAMBLE -->\nmine\n<!-- END CHAIN-STEP-PREAMBLE -->\nafter\n",
    );
    const r = await sh(linkedRunner(), ["--preamble"], proj);
    expect(r.stdout).toBe(
      "<!-- BEGIN CHAIN-STEP-PREAMBLE -->\nmine\n<!-- END CHAIN-STEP-PREAMBLE -->",
    );
  });

  it("fails when the file has no marked block", async () => {
    const proj = await gitRepo();
    mkdirSync(join(proj, "docs", "prompts"), { recursive: true });
    writeFileSync(join(proj, "docs", "prompts", "chain-step-preamble.md"), "nothing here\n");
    const r = await sh(linkedRunner(), ["--preamble"], proj);
    expect(r.exitCode).toBe(1);
    expect(r.stderr).toContain("CHAIN-STEP-PREAMBLE");
  });
});

describe("claude-chain run in another repo (fake devin)", () => {
  async function run(proj: string, env: Record<string, string> = {}) {
    const work = tmp("chain-work-");
    const file = join(work, "demo-prompt.md");
    writeFileSync(file, "# Demo\n\nbackend: devin\n\n## Only step\n\nDo the thing now.\n");
    mkdirSync(join(work, "jobs"));
    const { execa } = await import("execa");
    const result = await execa(
      linkedRunner(),
      [file, "--poll-interval", "1", "--retries", "0", "--fresh"],
      {
        cwd: proj,
        reject: false,
        timeout: 60_000,
        extendEnv: false,
        env: cleanEnv({
          SB_AGENTS_DEVIN_BIN: FAKE_DEVIN,
          SB_AGENTS_DEVIN_DATA_DIR: join(work, "devin"),
          SB_AGENTS_SIDECAR: join(work, "sidecar.json"),
          SB_AGENTS_JOBS_DIR: join(work, "jobs"),
          SB_AGENTS_ARCHIVE_DIR: join(work, "archive"),
          SB_AGENTS_ARCHIVE_LOG: join(work, "archive.log"),
          FAKE_DEVIN_OUT: join(work, "out"),
          ...env,
        }),
      },
    );
    return { result, file };
  }

  it("keeps its state in that repo and out of its git status", async () => {
    const proj = await gitRepo();
    const { result } = await run(proj);
    expect(result.exitCode).toBe(0);
    expect(result.stdout).toMatch(/Only step\s+done/);

    const state = join(proj, "tmp", "chain-runs");
    expect(existsSync(join(state, "logs"))).toBe(true);
    expect(readFileSync(join(state, ".gitignore"), "utf8")).toBe("*\n");
    const status = await sh("git", ["status", "--porcelain", "--untracked-files=all"], proj);
    expect(status.stdout).toBe("");
    // Nothing was written into the workspace the runner ships in.
    expect(result.stdout).not.toContain(join(REPO_ROOT, "tmp"));
  }, 30_000);

  it("names the command in the resume hint", async () => {
    const proj = await gitRepo();
    const failed = await run(proj, { FAKE_DEVIN_EXIT: "3", CHAIN_CMD: "./sb chain" });
    expect(failed.result.exitCode).toBe(1);
    expect(failed.result.stdout).toContain(`Resume with: ./sb chain "${failed.file}" --resume`);
    // The failed run left a state file behind, in the project.
    const state = await sh("ls", [join(proj, "tmp", "chain-runs")], proj);
    expect(state.stdout).toMatch(/demo-prompt-[0-9a-f]{8}\.state/);
  }, 30_000);
});

describe("chain-install", () => {
  function dirs() {
    const home = tmp("chain-home-");
    return { bin: join(home, "bin"), skills: join(home, "skills") };
  }
  const run = (d: { bin: string; skills: string }, args: string[] = []) =>
    sh("bash", [INSTALL, "--bin-dir", d.bin, "--skills-dir", d.skills, ...args], REPO_ROOT);

  it("parses as valid bash", async () => {
    const { execaSync } = await import("execa");
    execaSync("bash", ["-n", INSTALL]);
  });

  it("links the runner and the skill, and is safe to run twice", async () => {
    const d = dirs();
    const first = await run(d);
    expect(first.exitCode).toBe(0);
    expect(readlinkSync(join(d.bin, "claude-chain"))).toBe(CHAIN);
    expect(readlinkSync(join(d.bin, "chain-watch"))).toBe(WATCH);
    expect(readlinkSync(join(d.skills, "create-chain"))).toBe(SKILL);
    expect(readlinkSync(join(d.skills, "feature-chain"))).toBe(join(SKILLS, "feature-chain"));
    expect(existsSync(join(d.skills, "create-chain", "SKILL.md"))).toBe(true);
    expect(existsSync(join(d.skills, "feature-chain", "SKILL.md"))).toBe(true);
    expect(first.stdout).toContain("is not on your PATH");

    const second = await run(d);
    expect(second.exitCode).toBe(0);
    expect(second.stdout).toContain("already linked");

    const linked = await sh(join(d.bin, "claude-chain"), ["--where"], REPO_ROOT);
    expect(linked.stdout).toContain(`runner:        ${CHAIN}`);
  });

  it("--status reports missing and linked", async () => {
    const d = dirs();
    const before = await run(d, ["--status"]);
    expect(before.exitCode).toBe(1);
    expect(before.stdout).toContain("missing");
    await run(d);
    const after = await run(d, ["--status"]);
    expect(after.exitCode).toBe(0);
    expect(after.stdout).not.toContain("missing");
  });

  it("leaves a real directory alone unless --force, which moves it aside", async () => {
    const d = dirs();
    mkdirSync(join(d.skills, "create-chain"), { recursive: true });
    writeFileSync(join(d.skills, "create-chain", "SKILL.md"), "mine\n");

    const refused = await run(d);
    expect(refused.exitCode).toBe(1);
    expect(refused.stderr).toContain("--force");
    expect(lstatSync(join(d.skills, "create-chain")).isSymbolicLink()).toBe(false);

    const forced = await run(d, ["--force"]);
    expect(forced.exitCode).toBe(0);
    expect(readlinkSync(join(d.skills, "create-chain"))).toBe(SKILL);
    const moved = forced.stdout.match(/moved\s+\S+ -> (\S+)/);
    expect(moved).not.toBeNull();
    expect(readFileSync(join(moved![1], "SKILL.md"), "utf8")).toBe("mine\n");
  });

  it("--uninstall removes only links into this checkout", async () => {
    const d = dirs();
    await run(d);
    mkdirSync(d.bin, { recursive: true });
    const r = await run(d, ["--uninstall"]);
    expect(r.exitCode).toBe(0);
    for (const gone of [
      join(d.bin, "claude-chain"),
      join(d.bin, "chain-watch"),
      join(d.skills, "create-chain"),
      join(d.skills, "feature-chain"),
    ]) {
      expect(existsSync(gone)).toBe(false);
    }

    symlinkSync("/usr/bin/true", join(d.bin, "claude-chain"));
    const other = await run(d, ["--uninstall"]);
    expect(other.stdout).toContain("skipped");
    expect(readlinkSync(join(d.bin, "claude-chain"))).toBe("/usr/bin/true");
  });
});

describe("chain-install and the shims sarban install writes", () => {
  // The shim scripts/sbagents-install.py writes: a marked plain file.
  const SHIM = '#!/bin/sh\n# sarban-shim: runs `sbagents chain`.\nexec "$(dirname "$0")/sbagents" chain "$@"\n';
  function dirs() {
    const home = tmp("chain-home-");
    return { bin: join(home, "bin"), skills: join(home, "skills") };
  }
  const run = (d: { bin: string; skills: string }, args: string[] = []) =>
    sh("bash", [INSTALL, "--bin-dir", d.bin, "--skills-dir", d.skills, ...args], REPO_ROOT);

  it("replaces our shim with the link without --force, and keeps a foreign file", async () => {
    const d = dirs();
    mkdirSync(d.bin, { recursive: true });
    writeFileSync(join(d.bin, "claude-chain"), SHIM, { mode: 0o755 });
    writeFileSync(join(d.bin, "chain-watch"), "#!/bin/sh\necho mine\n", { mode: 0o755 });

    const status = await run(d, ["--status"]);
    expect(status.stdout).toMatch(/shim\s+\S+\/claude-chain runs sarban/);

    const r = await run(d);
    expect(r.exitCode).toBe(1); // the foreign chain-watch is refused
    expect(r.stdout).toMatch(/replaced \S+\/claude-chain \(a sarban shim\)/);
    expect(readlinkSync(join(d.bin, "claude-chain"))).toBe(CHAIN);
    expect(r.stderr).toContain("chain-watch exists and is not a link");
    expect(lstatSync(join(d.bin, "chain-watch")).isSymbolicLink()).toBe(false);
    expect(readFileSync(join(d.bin, "chain-watch"), "utf8")).toBe("#!/bin/sh\necho mine\n");
  });

  it("--uninstall leaves a shim alone", async () => {
    const d = dirs();
    mkdirSync(d.bin, { recursive: true });
    writeFileSync(join(d.bin, "chain-watch"), SHIM, { mode: 0o755 });
    const r = await run(d, ["--uninstall"]);
    expect(r.exitCode).toBe(0);
    expect(r.stdout).toMatch(/skipped\s+\S+\/chain-watch \(a sarban shim/);
    expect(readFileSync(join(d.bin, "chain-watch"), "utf8")).toBe(SHIM);
  });
});

describe("chain-watch in another repo", () => {
  it("launches in that repo's root and keeps the run record there", async () => {
    const proj = await gitRepo();
    mkdirSync(join(proj, "docs", "prompts"), { recursive: true });
    mkdirSync(join(proj, "src"));
    const chain = join(proj, "docs", "prompts", "demo-2026-01-01-prompt.md");
    writeFileSync(chain, "# Test Chain\n\n## First\n\nDo it.\n");
    const jobs = tmp("chain-jobs-");
    const bin = tmp("chain-bin-");
    const link = join(bin, "chain-watch");
    symlinkSync(WATCH, link);
    const env = { SB_CHAIN_WATCH_RUNNER: FAKE_RUNNER, SB_AGENTS_JOBS_DIR: jobs, FAKE_MODE: "ok" };

    // Started from a subdirectory: the project is still the repo root.
    const started = await sh(link, ["start", chain], join(proj, "src"), env);
    expect(started.exitCode).toBe(0);
    const waited = await sh(link, ["wait", chain, "--timeout", "30", "--poll", "1"], proj, env);
    expect(waited.exitCode).toBe(0);

    const state = join(proj, "tmp", "chain-runs");
    expect(readFileSync(join(state, ".gitignore"), "utf8")).toBe("*\n");
    const ls = await sh("ls", [state], proj);
    expect(ls.stdout).toMatch(/demo-2026-01-01-prompt-[0-9a-f]{8}\.run\.json/);
    const status = await sh("git", ["status", "--porcelain", "--untracked-files=all"], proj);
    expect(status.stdout.trim()).toBe("?? docs/prompts/demo-2026-01-01-prompt.md");
  }, 60_000);
});

describe("feature-chain skill", () => {
  const skill = readFileSync(join(SKILLS, "feature-chain", "SKILL.md"), "utf8");

  it("uses the commands on PATH, with the workspace scripts as the fallback", () => {
    expect(skill).toContain("chain-watch start <chain-file>");
    expect(skill).toContain("command -v chain-watch claude-chain");
    expect(skill).toContain("./sb chain-install");
    expect(skill).toContain("`sarban chain-watch`");
    expect(skill).toContain("install.sh");
  });

  it("decides whether to chain before it writes a plan doc", () => {
    const decide = skill.indexOf("### Decide: chain or build it here");
    const build = skill.indexOf("### Build it here");
    expect(decide).toBeGreaterThan(-1);
    expect(build).toBeGreaterThan(decide);
    expect(skill.indexOf("## 2. Write the plan doc")).toBeGreaterThan(build);
  });
});

describe("create-chain skill", () => {
  const skill = readFileSync(join(SKILL, "SKILL.md"), "utf8");

  it("gets the preamble from the runner, not from a workspace path", () => {
    expect(skill).toContain("claude-chain --preamble");
    expect(skill).toContain("claude-chain <file> --dry-run");
    expect(skill).not.toContain("Read `docs/prompts/chain-step-preamble.md`");
  });

  it("falls back to sarban chain, and names both installs only when neither is found", () => {
    expect(skill).toContain("use `sarban chain`");
    expect(skill).toContain("install.sh");
    expect(skill).toContain("./sb chain-install");
  });

  it("has steps commit their own work", () => {
    expect(skill).toContain("### Committing");
    expect(skill).toContain("Every step commits its own work");
  });
});
