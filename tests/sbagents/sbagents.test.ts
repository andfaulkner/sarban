import { describe, it, expect } from "vitest";
import { join } from "path";
import {
  chmodSync,
  copyFileSync,
  existsSync,
  lstatSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  readlinkSync,
  realpathSync,
  rmSync,
  statSync,
  symlinkSync,
  utimesSync,
  writeFileSync,
} from "fs";
import { execFileSync } from "child_process";
import { tmpdir } from "os";
import { PYTHON } from "../python-bin";

// sbagents: the launcher (scripts/sbagents.py) and the single-file bundle that
// scripts/sbagents-install.py builds. Every build packs a temp "fake checkout",
// and every run points HOME, the cache, the config dir, the dash prefs and the
// bin dir at temp folders. Plan: docs/todos/todo-sbagents-global-executable.md.

const REPO_ROOT = realpathSync(join(__dirname, "..", ".."));
const SCRIPTS = join(REPO_ROOT, "scripts");
const LAUNCHER = join(SCRIPTS, "sbagents.py");
const INSTALL = join(SCRIPTS, "sbagents-install.py");
const MARKER = ".sbagents-bundle.json";
// The dashboard's code, one folder below scripts/.
const PARTS_DIR = "sb-agents-dash";

// The bundle's input files, as the installer's PAYLOAD_GLOBS lists them.
const PAYLOAD_RE = /^(sb-agents|sb-agents-.*\.(py|conf|sh)|claude-chain|chain-watch\.py)$/;
const PAYLOAD_EXTRA = [
  "docs/prompts/chain-step-preamble.md",
  ".claude/agent-categories.txt",
  ".claude/agents/sidekick.md",
  ".claude/rules/sidekick.md",
];

const PYTHON_PATH = execFileSync(PYTHON, ["-c", "import sys; print(sys.executable)"], {
  encoding: "utf8",
}).trim();

function tmp(prefix: string): string {
  return realpathSync(mkdtempSync(join(tmpdir(), prefix)));
}

function copyKeepingMode(src: string, dest: string) {
  mkdirSync(join(dest, ".."), { recursive: true });
  copyFileSync(src, dest);
  chmodSync(dest, statSync(src).mode & 0o777);
}

/** A copy of the bundle's inputs plus scripts/sbagents.py and an empty sb. */
function fakeCheckout(): string {
  const root = join(tmp("sba-src-"), "sarban");
  mkdirSync(join(root, "scripts"), { recursive: true });
  for (const name of readdirSync(SCRIPTS)) {
    if (PAYLOAD_RE.test(name) || name === "sbagents.py") {
      copyKeepingMode(join(SCRIPTS, name), join(root, "scripts", name));
    }
  }
  for (const name of readdirSync(join(SCRIPTS, PARTS_DIR))) {
    if (name.endsWith(".py")) {
      copyKeepingMode(join(SCRIPTS, PARTS_DIR, name), join(root, "scripts", PARTS_DIR, name));
    }
  }
  for (const rel of PAYLOAD_EXTRA) copyKeepingMode(join(REPO_ROOT, rel), join(root, rel));
  writeFileSync(join(root, "sb"), "");
  return root;
}

interface Box {
  base: string;
  home: string;
  cache: string;
  config: string;
  bin: string;
  env: Record<string, string>;
}

/** Temp HOME / cache / config / bin, and a PATH whose python3 is PYTHON. */
function box(): Box {
  const base = tmp("sba-box-");
  const home = join(base, "home");
  const pybin = join(base, "pybin");
  mkdirSync(home);
  mkdirSync(pybin);
  symlinkSync(PYTHON_PATH, join(pybin, "python3"));
  const env: Record<string, string> = {};
  for (const [k, v] of Object.entries(process.env)) {
    if (v === undefined) continue;
    if (k.startsWith("SBAGENTS_") || k.startsWith("SB_AGENTS_") || k.startsWith("XDG_")) continue;
    if (k === "CHAIN_ROOT" || k === "CLAUDE_CONFIG_DIR") continue;
    env[k] = v;
  }
  const b: Box = {
    base,
    home,
    cache: join(base, "cache"),
    config: join(base, "config"),
    bin: join(base, "bin"),
    env: {
      ...env,
      HOME: home,
      PATH: `${pybin}:${process.env.PATH}`,
      SBAGENTS_CACHE_DIR: join(base, "cache"),
      SBAGENTS_CONFIG_DIR: join(base, "config"),
      SB_AGENTS_DASH_PREFS: join(base, "prefs.json"),
      SB_AGENTS_DEVIN_BIN: "sbagents-test-no-devin",
      SB_AGENTS_DEVIN_DATA_DIR: join(base, "devin"),
      SB_AGENTS_USAGE_POLL_SECS: "0",
    },
  };
  return b;
}

async function run(
  cmd: string,
  args: string[],
  cwd: string,
  env: Record<string, string>,
) {
  const { execa } = await import("execa");
  return execa(cmd, args, { cwd, env, extendEnv: false, reject: false, timeout: 60_000 });
}

async function build(b: Box, src: string, out = join(b.base, "out", "sbagents")) {
  const r = await run(PYTHON, [INSTALL, "--build-only", "--source-root", src, "--output", out], b.base, b.env);
  expect(r.exitCode, r.stderr).toBe(0);
  return out;
}

function manifest(bundle: string): any {
  const out = execFileSync(
    PYTHON,
    ["-c", "import json,sys,zipfile; print(zipfile.ZipFile(sys.argv[1]).read('manifest.json').decode())", bundle],
    { encoding: "utf8" },
  );
  return JSON.parse(out);
}

function zipNames(bundle: string): string[] {
  const out = execFileSync(
    PYTHON,
    ["-c", "import json,sys,zipfile; print(json.dumps(zipfile.ZipFile(sys.argv[1]).namelist()))", bundle],
    { encoding: "utf8" },
  );
  return JSON.parse(out);
}

async function where(bundle: string, cwd: string, env: Record<string, string>) {
  const r = await run(bundle, ["cli", "where", "--json"], cwd, env);
  expect(r.exitCode, r.stderr).toBe(0);
  return JSON.parse(r.stdout);
}

function isLink(path: string): boolean {
  try {
    return lstatSync(path).isSymbolicLink();
  } catch {
    return false;
  }
}

function versions(cache: string): string[] {
  return existsSync(cache) ? readdirSync(cache).filter((n) => n.startsWith("v-")).sort() : [];
}

describe("build", () => {
  it("writes an executable zipapp with the launcher, the manifest and every payload file", async () => {
    const b = box();
    const src = fakeCheckout();
    const out = await build(b, src);
    expect(statSync(out).mode & 0o777).toBe(0o755);
    expect(readFileSync(out).subarray(0, 23).toString()).toBe("#!/usr/bin/env python3\n");

    const names = zipNames(out);
    expect(names).toContain("__main__.py");
    expect(names).toContain("manifest.json");
    const m = manifest(out);
    expect(m.name).toBe("sbagents");
    expect(m.format).toBe(1);
    expect(m.version).toMatch(/^[0-9a-f]{16}$/);
    expect(m.source_root).toBe(src);
    expect(m.commit).toBe("");
    expect(m.dirty).toBe(false);
    const paths = m.files.map((f: any) => f.path);
    for (const rel of [
      "scripts/sb-agents",
      "scripts/sb-agents-helper.py",
      "scripts/sb-agents-dash.py",
      `scripts/${PARTS_DIR}/constants.py`,
      `scripts/${PARTS_DIR}/cli.py`,
      "scripts/sb-agents-jira.py",
      "scripts/sb-agents-tmux.conf",
      "scripts/sb-agents-panel.conf",
      "scripts/sb-agents-stash-editor.sh",
      "scripts/claude-chain",
      "scripts/chain-watch.py",
      ...PAYLOAD_EXTRA,
    ]) {
      expect(paths).toContain(rel);
      expect(names).toContain(`payload/${rel}`);
    }
    expect(m.files.find((f: any) => f.path === "scripts/sb-agents").mode).toBe(0o755);
    expect(paths).not.toContain("scripts/sbagents.py");
    expect(readFileSync(join(src, "sb"), "utf8")).toBe("");
  });

  it("gives the same version for the same tree and a new one when a file changes", async () => {
    const b = box();
    const src = fakeCheckout();
    const one = manifest(await build(b, src, join(b.base, "one")));
    const two = manifest(await build(b, src, join(b.base, "two")));
    expect(two.version).toBe(one.version);

    writeFileSync(join(src, "docs/prompts/chain-step-preamble.md"), "changed\n");
    const three = manifest(await build(b, src, join(b.base, "three")));
    expect(three.version).not.toBe(one.version);
  });

  it("defaults the output to <source root>/tmp/sbagents/sbagents", async () => {
    const b = box();
    const src = fakeCheckout();
    const r = await run(PYTHON, [INSTALL, "--build-only", "--source-root", src], b.base, b.env);
    expect(r.exitCode, r.stderr).toBe(0);
    expect(existsSync(join(src, "tmp", "sbagents", "sbagents"))).toBe(true);
  });
});

describe("launcher commands", () => {
  it("--version and --help work on the bundle without unpacking", async () => {
    const b = box();
    const src = fakeCheckout();
    const out = await build(b, src);
    const m = manifest(out);
    const env = { ...b.env, SBAGENTS_SOURCE: "bundle" };

    const v = await run(out, ["--version"], b.base, env);
    expect(v.exitCode, v.stderr).toBe(0);
    expect(v.stdout).toContain(`sbagents ${m.version}`);
    expect(v.stdout).toContain(`source: ${src}`);
    expect(v.stdout).toMatch(/^built:\s+\d{4}-\d\d-\d\dT/m);

    for (const flag of ["--help", "-h"]) {
      const h = await run(out, [flag], b.base, env);
      expect(h.exitCode).toBe(0);
      expect(h.stdout).toContain("sbagents cli <subcommand>");
    }
    expect(existsSync(b.cache)).toBe(false);
  });

  it("an unknown first word exits non-zero with the usage text", async () => {
    const b = box();
    const out = await build(b, fakeCheckout());
    const r = await run(out, ["nonsense"], b.base, b.env);
    expect(r.exitCode).not.toBe(0);
    expect(r.stderr).toContain("unknown command: nonsense");
    expect(r.stderr).toContain("Usage:");
    expect(existsSync(b.cache)).toBe(false);
  });

  it("refuses to start when python3 on PATH is too old", async () => {
    const b = box();
    const out = await build(b, fakeCheckout());
    const old = join(b.base, "oldpy");
    mkdirSync(old);
    writeFileSync(join(old, "python3"), "#!/bin/sh\necho 3.9\n");
    chmodSync(join(old, "python3"), 0o755);
    const r = await run(PYTHON_PATH, [out, "cli", "where"], b.base, {
      ...b.env,
      PATH: `${old}:${b.env.PATH}`,
    });
    expect(r.exitCode).toBe(1);
    expect(r.stderr).toContain("sbagents needs python3 3.10 or newer on PATH (found 3.9)");
  });

  it("--where names the launcher and the code it runs", async () => {
    const b = box();
    const src = fakeCheckout();
    const out = await build(b, src);
    const r = await run(out, ["--where"], b.base, b.env);
    expect(r.exitCode, r.stderr).toBe(0);
    expect(r.stdout).toContain(`launcher:  ${out}`);
    expect(r.stdout).toContain("kind:      bundle");
    expect(r.stdout).toContain(`runs:      ${src}`);
    expect(r.stdout).toMatch(/^mode:\s+checkout$/m);
  });

  it("scripts/sbagents.py run from this checkout reports this checkout", async () => {
    const b = box();
    const dir = tmp("sba-elsewhere-");
    const r = await run(PYTHON, [LAUNCHER, "cli", "where", "--json"], dir, {
      ...b.env,
      SB_AGENTS_ENV_FILE: join(b.base, "empty.env"),
    });
    expect(r.exitCode, r.stderr).toBe(0);
    const w = JSON.parse(r.stdout);
    expect(w.mode).toBe("checkout");
    expect(w.code_root).toBe(REPO_ROOT);
    expect(realpathSync(w.project)).toBe(dir);
    expect(readdirSync(dir)).toEqual([]);

    const bad = await run(PYTHON, [LAUNCHER, "cli", "where"], dir, { ...b.env, SBAGENTS_SOURCE: "bundle" });
    expect(bad.exitCode).toBe(1);
    expect(bad.stderr).toContain("SBAGENTS_SOURCE=bundle needs the built sbagents file");
  });
});

describe("unpacking (SBAGENTS_SOURCE=bundle)", () => {
  it("unpacks once per version, with the marker and the execute bits", async () => {
    const b = box();
    const out = await build(b, fakeCheckout());
    const m = manifest(out);
    const env = { ...b.env, SBAGENTS_SOURCE: "bundle" };
    const dir = join(b.cache, `v-${m.version}`);

    const w = await where(out, b.base, env);
    expect(w.mode).toBe("bundle");
    expect(w.code_root).toBe(dir);
    expect(w.bundle_version).toBe(m.version);
    expect(JSON.parse(readFileSync(join(dir, MARKER), "utf8")).version).toBe(m.version);
    for (const rel of ["scripts/sb-agents", "scripts/claude-chain", "scripts/sb-agents-stash-editor.sh"]) {
      expect(statSync(join(dir, rel)).mode & 0o111, rel).not.toBe(0);
    }
    expect(statSync(join(dir, "scripts/sb-agents-dash.py")).mode & 0o777).toBe(0o644);
    expect(statSync(b.cache).mode & 0o777).toBe(0o700);
    expect(readdirSync(b.cache)).toEqual([`v-${m.version}`]);

    // Second run: the folder is reused as is.
    writeFileSync(join(dir, "sentinel"), "x");
    await where(out, b.base, env);
    expect(existsSync(join(dir, "sentinel"))).toBe(true);

    // No marker: a broken leftover, replaced by a fresh unpack.
    rmSync(join(dir, MARKER));
    expect((await where(out, b.base, env)).code_root).toBe(dir);
    expect(existsSync(join(dir, "sentinel"))).toBe(false);
    expect(existsSync(join(dir, MARKER))).toBe(true);
  });

  it("keeps the three newest v-* folders after a fresh unpack and leaves the rest alone", async () => {
    const b = box();
    const out = await build(b, fakeCheckout());
    const m = manifest(out);
    mkdirSync(b.cache, { recursive: true });
    const now = Date.now() / 1000;
    ["v-old1", "v-old2", "v-old3", "v-old4"].forEach((name, i) => {
      mkdirSync(join(b.cache, name));
      writeFileSync(join(b.cache, name, MARKER), "{}");
      const t = now - 1000 * (i + 1); // old1 is the newest of them
      utimesSync(join(b.cache, name), t, t);
    });
    mkdirSync(join(b.cache, "attach-debug"));
    writeFileSync(join(b.cache, "notes.txt"), "keep me");
    utimesSync(join(b.cache, "attach-debug"), now - 99999, now - 99999);

    await where(out, b.base, { ...b.env, SBAGENTS_SOURCE: "bundle" });
    expect(versions(b.cache)).toEqual([`v-${m.version}`, "v-old1", "v-old2"].sort());
    expect(existsSync(join(b.cache, "attach-debug"))).toBe(true);
    expect(existsSync(join(b.cache, "notes.txt"))).toBe(true);
  });
});

describe("in a git repo that is not a Sarban workspace", () => {
  async function repoWithJob(b: Box) {
    const repo = tmp("sba-repo-");
    execFileSync("git", ["init", "-q"], { cwd: repo });
    const jobs = join(b.base, "jobs");
    mkdirSync(join(jobs, "cafe0001"), { recursive: true });
    writeFileSync(
      join(jobs, "cafe0001", "state.json"),
      JSON.stringify({
        name: "Repo job for sbagents",
        state: "done",
        cwd: repo,
        createdAt: "2026-11-30T10:00:00Z",
        updatedAt: "2026-11-30T10:00:00Z",
      }),
    );
    const store = [
      "--jobs-dir", jobs,
      "--sidecar", join(b.base, "sidecar.json"),
      "--archive-dir", join(b.base, "archive"),
    ];
    return { repo, store };
  }

  it("renders and lists the repo's job from the bundle copy and leaves the repo clean", async () => {
    const b = box();
    const out = await build(b, fakeCheckout());
    const env = { ...b.env, SBAGENTS_SOURCE: "bundle" };
    const { repo, store } = await repoWithJob(b);

    const render = await run(out, ["--render", "--color", "never", ...store], repo, env);
    expect(render.exitCode, render.stderr).toBe(0);
    expect(render.stdout).toContain("Repo job for sbagents");

    const list = await run(out, ["cli", ...store, "list", "--json"], repo, env);
    expect(list.exitCode, list.stderr).toBe(0);
    expect(list.stdout).toContain("cafe0001");
    expect(list.stdout).toContain("Repo job for sbagents");

    const status = execFileSync("git", ["status", "--porcelain", "--untracked-files=all"], {
      cwd: repo,
      encoding: "utf8",
    });
    expect(status).toBe("");
  });

  it("cli where reports bundle mode and the env file it would read", async () => {
    const b = box();
    const src = fakeCheckout();
    const out = await build(b, src);
    const env = { ...b.env, SBAGENTS_SOURCE: "bundle" };
    const { repo } = await repoWithJob(b);

    const noEnv = await where(out, repo, env);
    expect(noEnv.mode).toBe("bundle");
    expect(noEnv.code_root.startsWith(b.cache + "/")).toBe(true);
    expect(noEnv.env_file).toBe(join(b.config, ".env"));
    expect(noEnv.source_root).toBe(src);
    expect(realpathSync(noEnv.project)).toBe(repo);
    expect(noEnv.project_tmp_dir).toBe(join(noEnv.project, ".sarban"));

    writeFileSync(join(src, ".env"), "JIRA_DOMAIN=example.invalid\n");
    expect((await where(out, repo, env)).env_file).toBe(join(src, ".env"));
    expect(existsSync(join(repo, ".sarban"))).toBe(false);
  });
});

describe("live checkout", () => {
  it("runs the source checkout while it exists, else its own copy", async () => {
    const b = box();
    const src = fakeCheckout();
    const out = await build(b, src);
    const dir = tmp("sba-cwd-");

    const live = await where(out, dir, b.env);
    expect(live.mode).toBe("checkout");
    expect(live.code_root).toBe(src);
    expect(existsSync(b.cache)).toBe(false);

    // Without scripts/sbagents.py it is not a checkout the bundle trusts.
    rmSync(join(src, "scripts", "sbagents.py"));
    const own = await where(out, dir, b.env);
    expect(own.mode).toBe("bundle");
    expect(own.code_root.startsWith(b.cache + "/")).toBe(true);

    const forced = await run(out, ["cli", "where"], dir, { ...b.env, SBAGENTS_SOURCE: "checkout" });
    expect(forced.exitCode).toBe(1);
    expect(forced.stderr).toContain("SBAGENTS_SOURCE=checkout");
    expect(forced.stderr).toContain(src);

    // Another checkout by path.
    const other = fakeCheckout();
    const picked = await where(out, dir, { ...b.env, SBAGENTS_SOURCE: other });
    expect(picked.mode).toBe("checkout");
    expect(picked.code_root).toBe(other);

    const bad = await run(out, ["cli", "where"], dir, { ...b.env, SBAGENTS_SOURCE: dir });
    expect(bad.exitCode).toBe(1);
    expect(bad.stderr).toContain("is not a Sarban checkout");
  });

  it("falls back to its own copy when the whole checkout is gone", async () => {
    const b = box();
    const src = fakeCheckout();
    const out = await build(b, src);
    rmSync(src, { recursive: true, force: true });
    const w = await where(out, b.base, b.env);
    expect(w.mode).toBe("bundle");
    expect(w.source_root).toBe(src);
    expect(w.env_file).toBe(join(b.config, ".env"));
    expect(w.categories_file).toBe(join(w.code_root, ".claude", "agent-categories.txt"));

    const forced = await run(out, ["cli", "where"], b.base, { ...b.env, SBAGENTS_SOURCE: "checkout" });
    expect(forced.exitCode).toBe(1);
    expect(forced.stderr).toContain("is gone");
  });
});

describe("started through a symlink or PATH", () => {
  it("finds its own archive either way", async () => {
    const b = box();
    const src = fakeCheckout();
    const out = await build(b, src);
    const m = manifest(out);
    mkdirSync(b.bin);
    const link = join(b.bin, "sbagents");
    symlinkSync(out, link);
    const env = { ...b.env, SBAGENTS_SOURCE: "bundle", PATH: `${b.bin}:${b.env.PATH}` };
    const dir = tmp("sba-cwd-");

    const viaLink = await run(link, ["--version"], dir, env);
    expect(viaLink.exitCode, viaLink.stderr).toBe(0);
    expect(viaLink.stdout).toContain(m.version);
    expect((await where(link, dir, env)).mode).toBe("bundle");

    const viaPath = await run("sbagents", ["cli", "where", "--json"], dir, env);
    expect(viaPath.exitCode, viaPath.stderr).toBe(0);
    expect(JSON.parse(viaPath.stdout).bundle_version).toBe(m.version);

    const live = await run("sbagents", ["cli", "where", "--json"], dir, { ...env, SBAGENTS_SOURCE: "" });
    expect(JSON.parse(live.stdout).code_root).toBe(src);
  });
});

describe("installer", () => {
  const install = (b: Box, src: string, args: string[] = []) =>
    run(PYTHON, [INSTALL, "--source-root", src, "--bin-dir", b.bin, ...args], b.base, b.env);

  it("installs, reports status, notices a change and uninstalls", async () => {
    const b = box();
    const src = fakeCheckout();
    const before = await install(b, src, ["--status"]);
    expect(before.exitCode).toBe(1);
    expect(before.stdout).toContain("missing");

    const first = await install(b, src);
    expect(first.exitCode, first.stderr).toBe(0);
    const target = join(b.bin, "sbagents");
    expect(statSync(target).mode & 0o777).toBe(0o755);
    expect(first.stdout).toContain("is not on your PATH");
    expect(readdirSync(b.bin).sort()).toEqual(["sarban", "sbagents"]);
    const v = await run(target, ["--version"], b.base, b.env);
    expect(v.stdout).toContain(`source: ${src}`);

    const ok = await install(b, src, ["--status"]);
    expect(ok.exitCode, ok.stdout).toBe(0);
    expect(ok.stdout).toContain("up to date");

    writeFileSync(join(src, ".claude", "agent-categories.txt"), "changed\n");
    const stale = await install(b, src, ["--status"]);
    expect(stale.exitCode).toBe(1);
    expect(stale.stdout).toContain("out of date");

    const again = await install(b, src);
    expect(again.exitCode).toBe(0);
    expect((await install(b, src, ["--status"])).exitCode).toBe(0);

    const gone = await install(b, src, ["--uninstall"]);
    expect(gone.exitCode).toBe(0);
    expect(gone.stdout).toContain("removed");
    expect(existsSync(target)).toBe(false);
    expect(readdirSync(b.bin)).toEqual([]);
  });

  it("links sarban to sbagents, and sarban runs the same command from another folder", async () => {
    const b = box();
    const src = fakeCheckout();
    const first = await install(b, src);
    expect(first.exitCode, first.stderr).toBe(0);
    const alias = join(b.bin, "sarban");
    expect(isLink(alias)).toBe(true);
    expect(readlinkSync(alias)).toBe("sbagents");
    expect(first.stdout).toContain("sbagents (or sarban)");
    const m = manifest(join(b.bin, "sbagents"));

    const env = { ...b.env, PATH: `${b.bin}:${b.env.PATH}` };
    const dir = tmp("sba-cwd-");
    const v = await run("sarban", ["--version"], dir, env);
    expect(v.exitCode, v.stderr).toBe(0);
    expect(v.stdout).toContain(`sbagents ${m.version}`);
    const h = await run("sarban", ["--help"], dir, env);
    expect(h.stdout).toContain("`sarban` is the same command");

    // Same code, same project (the folder it starts in) as sbagents.
    const viaAlias = await run("sarban", ["cli", "where", "--json"], dir, env);
    const viaName = await run("sbagents", ["cli", "where", "--json"], dir, env);
    expect(viaAlias.exitCode, viaAlias.stderr).toBe(0);
    const w = JSON.parse(viaAlias.stdout);
    expect(w).toEqual(JSON.parse(viaName.stdout));
    expect(w.code_root).toBe(src);
    expect(w.project).toBe(dir);

    const bundled = await run("sarban", ["cli", "where", "--json"], dir, {
      ...env,
      SBAGENTS_SOURCE: "bundle",
    });
    expect(bundled.exitCode, bundled.stderr).toBe(0);
    expect(JSON.parse(bundled.stdout).bundle_version).toBe(m.version);

    const status = await install(b, src, ["--status"]);
    expect(status.exitCode, status.stdout).toBe(0);
    expect(status.stdout).toMatch(/alias\s+\S+\/sarban -> sbagents/);
  });

  it("status exits 1 when the sarban link is missing, and the next install puts it back", async () => {
    const b = box();
    const src = fakeCheckout();
    expect((await install(b, src)).exitCode).toBe(0);
    const alias = join(b.bin, "sarban");
    rmSync(alias);

    const status = await install(b, src, ["--status"]);
    expect(status.exitCode).toBe(1);
    expect(status.stdout).toContain("sarban alias is missing");

    const again = await install(b, src);
    expect(again.exitCode, again.stderr).toBe(0);
    expect(readlinkSync(alias)).toBe("sbagents");
    expect((await install(b, src, ["--status"])).exitCode).toBe(0);

    const third = await install(b, src);
    expect(third.stdout).toContain("already exists");
    expect(readlinkSync(alias)).toBe("sbagents");
  });

  it("leaves a foreign sarban alone unless --force, which moves it aside", async () => {
    const b = box();
    const src = fakeCheckout();
    mkdirSync(b.bin);
    const alias = join(b.bin, "sarban");
    const target = join(b.bin, "sbagents");
    writeFileSync(alias, "#!/bin/sh\necho mine\n");

    const kept = await install(b, src);
    expect(kept.exitCode, kept.stderr).toBe(0);
    expect(kept.stderr).toContain("--force");
    expect(kept.stdout).not.toContain("(or sarban)");
    expect(readFileSync(alias, "utf8")).toBe("#!/bin/sh\necho mine\n");
    expect(manifest(target).name).toBe("sbagents");

    const status = await install(b, src, ["--status"]);
    expect(status.exitCode, status.stdout).toBe(0);
    expect(status.stdout).toContain("not our symlink");

    const gone = await install(b, src, ["--uninstall"]);
    expect(gone.exitCode).toBe(0);
    expect(existsSync(target)).toBe(false);
    expect(readFileSync(alias, "utf8")).toBe("#!/bin/sh\necho mine\n");

    const forced = await install(b, src, ["--force"]);
    expect(forced.exitCode, forced.stderr).toBe(0);
    const moved = forced.stdout.match(/moved\s+\S+ -> (\S+)/);
    expect(moved).not.toBeNull();
    expect(readFileSync(moved![1], "utf8")).toBe("#!/bin/sh\necho mine\n");
    expect(readlinkSync(alias)).toBe("sbagents");
  });

  it("uninstall removes a sarban link whose sbagents is already gone", async () => {
    const b = box();
    const src = fakeCheckout();
    expect((await install(b, src)).exitCode).toBe(0);
    rmSync(join(b.bin, "sbagents"));
    expect(isLink(join(b.bin, "sarban"))).toBe(true);

    const gone = await install(b, src, ["--uninstall"]);
    expect(gone.exitCode, gone.stderr).toBe(0);
    expect(readdirSync(b.bin)).toEqual([]);
  });

  it("leaves a foreign file alone unless --force, which moves it aside", async () => {
    const b = box();
    const src = fakeCheckout();
    mkdirSync(b.bin);
    const target = join(b.bin, "sbagents");
    writeFileSync(target, "#!/bin/sh\necho mine\n");

    const refused = await install(b, src);
    expect(refused.exitCode).toBe(1);
    expect(refused.stderr).toContain("--force");
    expect(readFileSync(target, "utf8")).toBe("#!/bin/sh\necho mine\n");

    const keep = await install(b, src, ["--uninstall"]);
    expect(keep.exitCode).toBe(1);
    expect(existsSync(target)).toBe(true);

    const status = await install(b, src, ["--status"]);
    expect(status.exitCode).toBe(1);
    expect(status.stdout).toContain("not an sbagents bundle");

    const forced = await install(b, src, ["--force"]);
    expect(forced.exitCode, forced.stderr).toBe(0);
    const moved = forced.stdout.match(/moved\s+\S+ -> (\S+)/);
    expect(moved).not.toBeNull();
    expect(readFileSync(moved![1], "utf8")).toBe("#!/bin/sh\necho mine\n");
    expect(manifest(target).name).toBe("sbagents");
  });

  it("./sb agents-install is wired and skips the setup check", async () => {
    const b = box();
    const sb = readFileSync(join(REPO_ROOT, "sb"), "utf8");
    expect(sb).toContain('exec python3 "$SCRIPTS_DIR/sbagents-install.py" "$@"');
    expect(sb).toContain('"$1" != "agents-install"');
    expect(sb).toMatch(/_row agents-install /);
    const h = await run(join(REPO_ROOT, "sb"), ["agents-install", "--help"], b.base, b.env);
    expect(h.exitCode, h.stderr).toBe(0);
    expect(h.stdout).toContain("--build-only");
  });
});
