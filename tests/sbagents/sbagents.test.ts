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
import { createHash } from "crypto";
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

/** Paths the bundle always packs besides scripts/: the dashboard's extras. */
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

/**
 * The bundle's input files, relative to this checkout, as the installer's own
 * `--list-payload` prints them (PAYLOAD_GLOBS plus every kit.json `src`).
 */
function payloadList(): string[] {
  const out = execFileSync(PYTHON, [INSTALL, "--list-payload"], { encoding: "utf8" });
  return out.split("\n").filter(Boolean);
}

/** A copy of the bundle's inputs plus scripts/sbagents.py and an empty sb. */
function fakeCheckout(): string {
  const root = join(tmp("sba-src-"), "sarban");
  for (const rel of [...payloadList(), "scripts/sbagents.py"]) {
    copyKeepingMode(join(REPO_ROOT, rel), join(root, rel));
  }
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
  input?: string,
) {
  const { execa } = await import("execa");
  const opts = { cwd, env, extendEnv: false, reject: false, timeout: 60_000 };
  return execa(cmd, args, input === undefined ? opts : { ...opts, input });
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
    expect(readdirSync(b.bin).sort()).toEqual(["chain-watch", "claude-chain", "sarban", "sbagents"]);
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

describe("setup files in the bundle", () => {
  /** Every `src` of kit.json, relative to the checkout. */
  function kitSources(): string[] {
    const kit = JSON.parse(readFileSync(join(SCRIPTS, "setup", "kit.json"), "utf8"));
    return kit.groups.flatMap((g: any) => g.files.map((f: any) => f.src));
  }

  it("--list-payload names the setup scripts and every kit source, and the build packs them", async () => {
    const listed = payloadList();
    for (const rel of [
      "scripts/setup/setup-project.sh",
      "scripts/setup/setup-single.sh",
      "scripts/setup/setup-polyrepo.sh",
      "scripts/setup/_project-common.sh",
      "scripts/setup/_defaults.sh",
      "scripts/setup/kit.json",
      "scripts/setup/templates/rule-sarban-single.md.tmpl",
      "scripts/generate-missing-claude-md.sh",
      "scripts/generate-repo-oneliners.sh",
      "scripts/generate-integration-map.sh",
      "scripts/regenerate-context.sh",
      "scripts/_load-repo-paths.sh",
      "scripts/sb-git",
      "scripts/sarban-project.sh",
      "scripts/sbagents-install.py",
      "scripts/sb-agents-setup.py",
      ".env.example",
      ".claude/settings.json",
    ]) {
      expect(listed, rel).toContain(rel);
    }
    for (const src of kitSources()) {
      // A file is listed itself; a folder by the files in it.
      expect(listed.some((p) => p === src || p.startsWith(`${src}/`)), src).toBe(true);
    }
    expect(listed).toContain(".devin/skills/fix-pr-loop/SKILL.md");
    expect(listed.filter((p) => p.includes("__pycache__") || p.includes("/tests/"))).toEqual([]);

    // The bundle packs exactly what --list-payload names.
    const b = box();
    const src = fakeCheckout();
    const m = manifest(await build(b, src));
    expect(m.files.map((f: any) => f.path)).toEqual(listed);
    for (const rel of ["scripts/sarban-project.sh", "scripts/sb-git"]) {
      expect(m.files.find((f: any) => f.path === rel).mode, rel).toBe(0o755);
    }
  });

  it("the build fails when a kit source is missing", async () => {
    const b = box();
    const src = fakeCheckout();
    rmSync(join(src, ".claude", "skills", "repo-expert"), { recursive: true });
    const r = await run(PYTHON, [INSTALL, "--build-only", "--source-root", src, "--output", join(b.base, "x")], b.base, b.env);
    expect(r.exitCode).toBe(1);
    expect(r.stderr).toContain(".claude/skills/repo-expert is missing");
  });
});

describe("sarban commands for the current folder", () => {
  /** box() plus the setup tests' stubs (claude, gh, npm, pinchtab) first on
   * PATH, git config in the temp HOME, and the turn hook's settings file there. */
  function setupBox(): Box {
    const b = box();
    const stubs = join(b.base, "stubs");
    mkdirSync(stubs);
    const stub = (name: string, body: string) =>
      writeFileSync(join(stubs, name), `#!/usr/bin/env bash\n${body}\n`, { mode: 0o755 });
    stub("claude", "exit 1");
    stub("gh", "exit 1");
    stub("npm", "exit 1");
    stub("pinchtab", 'echo "pinchtab 1.0.0"');
    writeFileSync(
      join(b.home, ".gitconfig"),
      "[user]\n\tname = Test Name\n\temail = test@example.com\n[init]\n\tdefaultBranch = main\n",
    );
    b.env = {
      ...b.env,
      PATH: `${stubs}:${b.env.PATH}`,
      GIT_CONFIG_GLOBAL: join(b.home, ".gitconfig"),
      GIT_CONFIG_NOSYSTEM: "1",
      SB_AGENTS_CLAUDE_SETTINGS: join(b.home, ".claude", "settings.json"),
      NO_COLOR: "1",
    };
    for (const k of ["SB_WORKSPACE", "SB_ENV_FILE", "SB_TMP_DIR", "SB_SETUP_CMD", "SB_HELPER", "GITHUB_ORG"]) {
      delete b.env[k];
    }
    return b;
  }

  /** `s` without ANSI colour codes. */
  const plain = (s: string) => s.replace(/\x1b\[[0-9;]*m/g, "");

  function git(cwd: string, ...args: string[]) {
    execFileSync("git", args, { cwd, env: { ...process.env, GIT_CONFIG_NOSYSTEM: "1" }, stdio: "pipe" });
  }

  it("sarban setup --type single --defaults --no-ai from the bundle copy writes the record", async () => {
    const b = setupBox();
    const out = await build(b, fakeCheckout());
    const env = { ...b.env, SBAGENTS_SOURCE: "bundle" };
    const repo = tmp("sba-setup-");
    git(repo, "init", "-q", "-b", "main");

    const r = await run(out, ["setup", "--type", "single", "--defaults", "--no-ai"], repo, env, "");
    expect(r.exitCode, `${r.stdout}\n${r.stderr}`).toBe(0);
    const rec = JSON.parse(readFileSync(join(repo, ".sarban", "setup.json"), "utf8"));
    expect(rec.type).toBe("single");
    expect(rec.root).toBe(repo);
    expect(rec.runs).toBe(1);
    // The code ran from the unpacked copy, not the source checkout.
    expect(rec.sarban.code_root.startsWith(b.cache + "/")).toBe(true);
    expect(existsSync(join(repo, ".claude", "rules", "sarban.md"))).toBe(true);
  });

  it("sarban git status runs sb-git on the polyrepo root, and fails elsewhere", async () => {
    const b = setupBox();
    const src = fakeCheckout();
    const out = await build(b, src);
    const root = tmp("sba-poly-");
    const alpha = join(root, "repos", "alpha");
    mkdirSync(alpha, { recursive: true });
    git(alpha, "init", "-q", "-b", "feature-x");
    writeFileSync(join(alpha, "only-in-alpha.txt"), "x\n");
    mkdirSync(join(root, ".claude"));
    writeFileSync(join(root, ".claude", "selected-repos.txt"), "alpha\n");
    const rec = await run(out, ["cli", "setup", "record", "--root", root, "--type", "polyrepo", "--repos", "alpha"], root, b.env);
    expect(rec.exitCode, rec.stderr).toBe(0);

    for (const cwd of [root, alpha]) {
      const r = await run(out, ["git", "status"], cwd, b.env, "");
      expect(r.exitCode, r.stderr).toBe(0);
      // sb-git colours its output whatever the terminal.
      const text = plain(r.stdout);
      expect(text).toContain("alpha (feature-x)");
      expect(text).toContain("untracked only-in-alpha.txt");
    }
    const short = await run(out, ["branches"], root, b.env, "");
    expect(short.exitCode, short.stderr).toBe(0);
    expect(plain(short.stdout)).toMatch(/alpha\s+feature-x/);

    // An empty folder, and a folder set up as a single repo.
    const empty = tmp("sba-none-");
    const single = tmp("sba-single-");
    git(single, "init", "-q");
    const srec = await run(out, ["cli", "setup", "record", "--root", single, "--type", "single"], single, b.env);
    expect(srec.exitCode, srec.stderr).toBe(0);
    for (const cwd of [empty, single]) {
      for (const args of [["git", "status"], ["status"], ["regenerate-context"]]) {
        const r = await run(out, args, cwd, b.env, "");
        expect(r.exitCode, args.join(" ")).toBe(1);
        expect(r.stderr).toContain("not in a Sarban polyrepo workspace (run: sarban setup)");
      }
    }
    expect(readdirSync(empty)).toEqual([]);

    // In a Sarban checkout: use ./sb.
    const inCheckout = await run(out, ["status"], src, b.env, "");
    expect(inCheckout.exitCode).toBe(1);
    expect(inCheckout.stderr).toContain("use ./sb status");
  });

  it("--help lists the project commands", async () => {
    const r = await run(PYTHON, [LAUNCHER, "--help"], REPO_ROOT, box().env);
    expect(r.exitCode).toBe(0);
    for (const word of ["setup", "git <cmd>", "status | branches | changes | pull", "regenerate-context"]) {
      expect(r.stdout).toContain(`sbagents ${word}`);
    }
  });
});

describe("chains from the bundle and the installed shims", () => {
  const CHAIN_INSTALL = join(SCRIPTS, "chain-install.sh");
  const install = (b: Box, src: string, args: string[] = []) =>
    run(PYTHON, [INSTALL, "--source-root", src, "--bin-dir", b.bin, ...args], b.base, b.env);

  /** The `name: value` lines of claude-chain --where. */
  function chainWhere(stdout: string): Record<string, string> {
    const out: Record<string, string> = {};
    for (const line of stdout.split("\n")) {
      const m = line.match(/^([a-z ]+):\s+(.*)$/);
      if (m) out[m[1]] = m[2];
    }
    return out;
  }

  function gitInit(dir: string) {
    execFileSync("git", ["init", "-q"], { cwd: dir, env: { ...process.env, GIT_CONFIG_NOSYSTEM: "1" }, stdio: "pipe" });
  }

  /** A two-step chain file in `<dir>/docs/prompts/`. */
  function twoSteps(dir: string): string {
    const file = join(dir, "docs", "prompts", "two-2026-12-13-prompt.md");
    mkdirSync(join(file, ".."), { recursive: true });
    writeFileSync(
      file,
      "# Two Steps\n\n## First\n\nDo one.\n\n-----[NEXT_PROMPT]-----\n\n## Second\n\nDo two.\n",
    );
    return file;
  }

  /** chain-install.sh with a temp bin and skills folder. */
  function chainInstall(b: Box, args: string[] = []) {
    return run("bash", [CHAIN_INSTALL, "--bin-dir", b.bin, "--skills-dir", join(b.base, "skills"), ...args],
      b.base, b.env);
  }

  it("sarban chain --where, a dry run and chain-watch --help work from the bundle copy", async () => {
    const b = box();
    const out = await build(b, fakeCheckout());
    const env = { ...b.env, SBAGENTS_SOURCE: "bundle" };
    const repo = tmp("sba-chain-");
    gitInit(repo);
    mkdirSync(join(repo, "src"));

    const w = await run(out, ["chain", "--where"], join(repo, "src"), env);
    expect(w.exitCode, w.stderr).toBe(0);
    const where = chainWhere(w.stdout);
    expect(where["project root"]).toBe(repo);
    expect(where["state dir"]).toBe(join(repo, "tmp", "chain-runs"));
    expect(where["runner"].startsWith(b.cache + "/")).toBe(true);
    // The preamble that ships in the bundle.
    expect(where["preamble file"].startsWith(b.cache + "/")).toBe(true);

    const file = twoSteps(repo);
    const dry = await run(out, ["chain", file, "--dry-run"], repo, env);
    expect(dry.exitCode, dry.stderr).toBe(0);
    expect(dry.stdout).toContain("Chain: Two Steps (2 steps)");
    expect(dry.stdout).toContain("[1/2] First");
    expect(dry.stdout).toContain("[2/2] Second");

    const help = await run(out, ["chain-watch", "--help"], repo, env);
    expect(help.exitCode, help.stderr).toBe(0);
    expect(help.stdout).toContain("{start,status,wait}");

    const usage = await run(out, ["--help"], repo, env);
    expect(usage.stdout).toContain("sbagents chain <file>");
    expect(usage.stdout).toContain("sbagents chain-watch");
  });

  it("in a polyrepo root that is not a git repo, the project is that root", async () => {
    const b = box();
    const out = await build(b, fakeCheckout());
    const root = tmp("sba-chainpoly-");
    const rec = await run(out, ["cli", "setup", "record", "--root", root, "--type", "polyrepo"], root, b.env);
    expect(rec.exitCode, rec.stderr).toBe(0);
    mkdirSync(join(root, "docs", "prompts"), { recursive: true });

    for (const cwd of [root, join(root, "docs", "prompts")]) {
      const w = await run(out, ["chain", "--where"], cwd, b.env);
      expect(w.exitCode, w.stderr).toBe(0);
      expect(chainWhere(w.stdout)["project root"]).toBe(root);
    }
    // A CHAIN_ROOT the caller set wins.
    const other = tmp("sba-chainother-");
    const pinned = await run(out, ["chain", "--where"], join(root, "docs"), { ...b.env, CHAIN_ROOT: other });
    expect(chainWhere(pinned.stdout)["project root"]).toBe(other);

    // No record and no git: the folder it runs in, as claude-chain does alone.
    const plain = tmp("sba-chainplain-");
    mkdirSync(join(plain, "sub"));
    const w = await run(out, ["chain", "--where"], join(plain, "sub"), b.env);
    expect(chainWhere(w.stdout)["project root"]).toBe(join(plain, "sub"));
  });

  it("the install writes both shims, which run the sbagents beside them, off PATH or on it", async () => {
    const b = box();
    const src = fakeCheckout();
    const first = await install(b, src);
    expect(first.exitCode, first.stderr).toBe(0);
    for (const name of ["claude-chain", "chain-watch"]) {
      const shim = join(b.bin, name);
      expect(isLink(shim)).toBe(false);
      expect(statSync(shim).mode & 0o777).toBe(0o755);
      const text = readFileSync(shim, "utf8");
      expect(text.startsWith("#!/bin/sh\n# sarban-shim")).toBe(true);
      expect(text).not.toContain(src); // never names the code root
    }
    expect(first.stdout).toContain("Chains: claude-chain and chain-watch");

    const repo = tmp("sba-shim-");
    gitInit(repo);
    // Off PATH: called by its full path.
    const off = await run(join(b.bin, "claude-chain"), ["--where"], repo, b.env);
    expect(off.exitCode, off.stderr).toBe(0);
    expect(chainWhere(off.stdout)["project root"]).toBe(repo);
    expect(chainWhere(off.stdout)["runner"]).toBe(join(src, "scripts", "claude-chain"));
    // On PATH: found by name.
    const env = { ...b.env, PATH: `${b.bin}:${b.env.PATH}` };
    const on = await run("claude-chain", ["--where"], repo, env);
    expect(on.exitCode, on.stderr).toBe(0);
    expect(chainWhere(on.stdout)["project root"]).toBe(repo);
    const watch = await run("chain-watch", ["--help"], repo, env);
    expect(watch.exitCode, watch.stderr).toBe(0);
    expect(watch.stdout).toContain("{start,status,wait}");

    const status = await install(b, src, ["--status"]);
    expect(status.exitCode, status.stdout).toBe(0);
    expect(status.stdout).toMatch(/chain\s+\S+\/claude-chain: shim/);
    expect(status.stdout).toMatch(/chain\s+\S+\/chain-watch: shim/);

    // A second install rewrites nothing.
    const again = await install(b, src);
    expect(again.stdout).toMatch(/shim\s+\S+\/claude-chain \(already exists\)/);

    // A missing shim fails --status, like a missing alias.
    rmSync(join(b.bin, "chain-watch"));
    const missing = await install(b, src, ["--status"]);
    expect(missing.exitCode).toBe(1);
    expect(missing.stdout).toMatch(/chain\s+\S+\/chain-watch: missing/);
  });

  it("never replaces a symlink or a foreign file, even with --force; uninstall removes only shims", async () => {
    const b = box();
    const src = fakeCheckout();
    mkdirSync(b.bin);
    symlinkSync("/usr/bin/true", join(b.bin, "claude-chain"));
    writeFileSync(join(b.bin, "chain-watch"), "#!/bin/sh\necho mine\n", { mode: 0o755 });

    for (const args of [[], ["--force"]]) {
      const r = await install(b, src, args);
      expect(r.exitCode, r.stderr).toBe(0);
      expect(r.stdout).toMatch(/kept\s+\S+\/claude-chain -> \/usr\/bin\/true/);
      expect(r.stdout).toMatch(/kept\s+\S+\/chain-watch is not our shim/);
      expect(r.stdout).not.toContain("Chains:");
      expect(readlinkSync(join(b.bin, "claude-chain"))).toBe("/usr/bin/true");
      expect(readFileSync(join(b.bin, "chain-watch"), "utf8")).toBe("#!/bin/sh\necho mine\n");
    }

    const status = await install(b, src, ["--status"]);
    expect(status.exitCode, status.stdout).toBe(0);
    expect(status.stdout).toMatch(/chain\s+\S+\/claude-chain: link to \/usr\/bin\/true/);
    expect(status.stdout).toMatch(/chain\s+\S+\/chain-watch: other file/);

    const gone = await install(b, src, ["--uninstall"]);
    expect(gone.exitCode, gone.stderr).toBe(0);
    expect(readdirSync(b.bin).sort()).toEqual(["chain-watch", "claude-chain"]);
    expect(readlinkSync(join(b.bin, "claude-chain"))).toBe("/usr/bin/true");
    expect(readFileSync(join(b.bin, "chain-watch"), "utf8")).toBe("#!/bin/sh\necho mine\n");
  });

  it("install, then chain-install.sh: the links replace the shims, and uninstall keeps them", async () => {
    const b = box();
    const src = fakeCheckout();
    expect((await install(b, src)).exitCode).toBe(0);

    const ci = await chainInstall(b);
    expect(ci.exitCode, `${ci.stdout}\n${ci.stderr}`).toBe(0);
    expect(ci.stdout).toMatch(/replaced \S+\/claude-chain \(a sarban shim\)/);
    expect(readlinkSync(join(b.bin, "claude-chain"))).toBe(join(SCRIPTS, "claude-chain"));
    expect(readlinkSync(join(b.bin, "chain-watch"))).toBe(join(SCRIPTS, "chain-watch.py"));

    const status = await install(b, src, ["--status"]);
    expect(status.exitCode, status.stdout).toBe(0);
    expect(status.stdout).toMatch(/claude-chain: link to \S+\/scripts\/claude-chain/);

    const again = await install(b, src);
    expect(again.stdout).toMatch(/kept\s+\S+\/claude-chain ->/);
    expect(readlinkSync(join(b.bin, "claude-chain"))).toBe(join(SCRIPTS, "claude-chain"));

    const gone = await install(b, src, ["--uninstall"]);
    expect(gone.exitCode, gone.stderr).toBe(0);
    expect(readdirSync(b.bin).sort()).toEqual(["chain-watch", "claude-chain"]);
    expect(isLink(join(b.bin, "claude-chain"))).toBe(true);
  });

  it("chain-install.sh, then install: the links stay and still run", async () => {
    const b = box();
    const src = fakeCheckout();
    const ci = await chainInstall(b);
    expect(ci.exitCode, `${ci.stdout}\n${ci.stderr}`).toBe(0);

    const r = await install(b, src);
    expect(r.exitCode, r.stderr).toBe(0);
    expect(r.stdout).toMatch(/kept\s+\S+\/claude-chain -> \S+\/scripts\/claude-chain/);
    expect(r.stdout).toMatch(/kept\s+\S+\/chain-watch -> \S+\/scripts\/chain-watch\.py/);
    expect(readlinkSync(join(b.bin, "claude-chain"))).toBe(join(SCRIPTS, "claude-chain"));

    const repo = tmp("sba-order-");
    gitInit(repo);
    const w = await run(join(b.bin, "claude-chain"), ["--where"], repo, b.env);
    expect(w.exitCode, w.stderr).toBe(0);
    expect(chainWhere(w.stdout)["runner"]).toBe(join(SCRIPTS, "claude-chain"));

    // chain-install --uninstall then leaves the bin folder to sarban's own files.
    const un = await chainInstall(b, ["--uninstall"]);
    expect(un.exitCode).toBe(0);
    expect(readdirSync(b.bin).sort()).toEqual(["sarban", "sbagents"]);
  });
});

describe("release package", () => {
  const INSTALL_SH = join(SCRIPTS, "install.sh");
  const PACKAGE = join(SCRIPTS, "package-release.sh");
  const TAG = "v0.0.0-test";

  function gitIn(cwd: string, ...args: string[]) {
    execFileSync("git", ["-c", "user.name=Test", "-c", "user.email=test@example.com", ...args], {
      cwd,
      env: { ...process.env, GIT_CONFIG_NOSYSTEM: "1", GIT_CONFIG_GLOBAL: "/dev/null" },
      stdio: "pipe",
    });
  }

  /**
   * fakeCheckout() plus the release files (install.sh, package-release.sh,
   * package.json), committed in a new git repo: the temp copy a release test
   * builds from, never this working tree.
   */
  function gitCheckout(): string {
    const root = fakeCheckout();
    for (const rel of ["scripts/install.sh", "scripts/package-release.sh", "package.json"]) {
      copyKeepingMode(join(REPO_ROOT, rel), join(root, rel));
    }
    gitIn(root, "init", "-q", "-b", "main");
    gitIn(root, "add", "-A");
    gitIn(root, "commit", "-q", "-m", "release test");
    return root;
  }

  async function buildRelease(b: Box, src: string, out = join(b.base, "rel", "sarban")) {
    return run(PYTHON, [INSTALL, "--build-only", "--release", TAG, "--source-root", src, "--output", out], b.base, b.env);
  }

  /** A folder with sarban, install.sh and SHA256SUMS, made by package-release.sh. */
  async function packaged(b: Box): Promise<string> {
    const out = join(b.base, "dist");
    const r = await run("bash", [PACKAGE, "--tag", TAG, "--out", out, "--source-root", gitCheckout()], b.base, b.env);
    expect(r.exitCode, `${r.stdout}\n${r.stderr}`).toBe(0);
    return out;
  }

  function sha256(path: string): string {
    return createHash("sha256").update(readFileSync(path)).digest("hex");
  }

  it("--release records the tag and no source checkout, and --version prints the tag", async () => {
    const b = box();
    const src = gitCheckout();
    const out = join(b.base, "rel", "sarban");
    const r = await buildRelease(b, src, out);
    expect(r.exitCode, r.stderr).toBe(0);
    expect(r.stdout).toContain(`release ${TAG}`);
    const m = manifest(out);
    expect(m.release).toBe(TAG);
    expect(m.source_root).toBe("");
    expect(m.commit).toMatch(/^[0-9a-f]{4,}$/);
    expect(m.dirty).toBe(false);

    const v = await run(out, ["--version"], b.base, b.env);
    expect(v.exitCode, v.stderr).toBe(0);
    expect(v.stdout).toContain(`release: ${TAG}`);
    // With no source checkout it runs its own unpacked copy.
    const w = await run(out, ["--where"], b.base, b.env);
    expect(w.exitCode, w.stderr).toBe(0);
    expect(w.stdout).toContain("because:   bundle copy (source checkout not found)");

    // A build without --release prints "release: -".
    const plainOut = await build(b, src, join(b.base, "plain"));
    const pv = await run(plainOut, ["--version"], b.base, b.env);
    expect(pv.stdout).toContain("release: -");
  });

  it("--release refuses a changed, a staged or an untracked payload file, naming it", async () => {
    const b = box();
    const out = join(b.base, "rel", "sarban");

    const changed = gitCheckout();
    writeFileSync(join(changed, "docs/prompts/chain-step-preamble.md"), "local edit\n");
    let r = await buildRelease(b, changed, out);
    expect(r.exitCode).toBe(1);
    expect(r.stderr).toContain("differ from HEAD");
    expect(r.stderr).toContain("docs/prompts/chain-step-preamble.md");

    const staged = gitCheckout();
    writeFileSync(join(staged, "scripts/sb-git"), "#!/usr/bin/env bash\necho staged\n");
    gitIn(staged, "add", "scripts/sb-git");
    r = await buildRelease(b, staged, out);
    expect(r.exitCode).toBe(1);
    expect(r.stderr).toContain("scripts/sb-git");

    const modeOnly = gitCheckout();
    chmodSync(join(modeOnly, ".env.example"), 0o755);
    r = await buildRelease(b, modeOnly, out);
    expect(r.exitCode).toBe(1);
    expect(r.stderr).toContain(".env.example");

    const untracked = gitCheckout();
    writeFileSync(join(untracked, "scripts", PARTS_DIR, "zz_local.py"), "# not committed\n");
    r = await buildRelease(b, untracked, out);
    expect(r.exitCode).toBe(1);
    expect(r.stderr).toContain("not tracked by git");
    expect(r.stderr).toContain(`scripts/${PARTS_DIR}/zz_local.py`);

    // A change outside the payload does not matter.
    const other = gitCheckout();
    writeFileSync(join(other, "notes.txt"), "scratch\n");
    writeFileSync(join(other, "package.json"), "{}\n");
    r = await buildRelease(b, other, out);
    expect(r.exitCode, r.stderr).toBe(0);
    rmSync(out);

    expect(existsSync(out)).toBe(false);
  });

  it("--release refuses a folder that is not a git repo, or not its top, and a bad tag", async () => {
    const b = box();
    const out = join(b.base, "rel", "sarban");
    let r = await buildRelease(b, fakeCheckout(), out);
    expect(r.exitCode).toBe(1);
    expect(r.stderr).toContain("is not the top of a git repository");

    const outer = tmp("sba-outer-");
    gitIn(outer, "init", "-q");
    const inner = join(outer, "sarban");
    for (const rel of [...payloadList(), "scripts/sbagents.py"]) {
      copyKeepingMode(join(REPO_ROOT, rel), join(inner, rel));
    }
    gitIn(outer, "add", "-A");
    gitIn(outer, "commit", "-q", "-m", "x");
    r = await buildRelease(b, inner, out);
    expect(r.exitCode).toBe(1);
    expect(r.stderr).toContain("is not the top of a git repository");

    r = await run(PYTHON, [INSTALL, "--build-only", "--release", "1.2.3", "--source-root", gitCheckout(), "--output", out], b.base, b.env);
    expect(r.exitCode).toBe(1);
    expect(r.stderr).toContain("is not a tag like v1.2.3");

    r = await run(PYTHON, [INSTALL, "--status", "--release", TAG], b.base, b.env);
    expect(r.exitCode).toBe(1);
    expect(r.stderr).toContain("--release goes with --build-only or a plain install");
    expect(existsSync(out)).toBe(false);
  });

  it("sarban install installs the file itself, with the alias; a plain file refuses", async () => {
    const b = box();
    const out = join(b.base, "rel", "sarban");
    expect((await buildRelease(b, gitCheckout(), out)).exitCode).toBe(0);

    const r = await run(PYTHON_PATH, [out, "install", "--bin-dir", b.bin], b.base, b.env);
    expect(r.exitCode, `${r.stdout}\n${r.stderr}`).toBe(0);
    expect(r.stdout).toContain(`release ${TAG}`);
    const installed = join(b.bin, "sbagents");
    expect(readFileSync(installed).equals(readFileSync(out))).toBe(true);
    expect(statSync(installed).mode & 0o777).toBe(0o755);
    expect(readlinkSync(join(b.bin, "sarban"))).toBe("sbagents");
    const v = await run(join(b.bin, "sarban"), ["--version"], b.base, b.env);
    expect(v.stdout).toContain(`release: ${TAG}`);

    // Again over itself: fine, and a foreign file needs --force.
    const again = await run(join(b.bin, "sarban"), ["install", `--bin-dir=${b.bin}`], b.base, b.env);
    expect(again.exitCode, again.stderr).toBe(0);
    expect(readFileSync(installed).equals(readFileSync(out))).toBe(true);
    const other = join(b.base, "bin2");
    mkdirSync(other);
    writeFileSync(join(other, "sbagents"), "mine\n");
    const refused = await run(out, ["install", "--bin-dir", other], b.base, b.env);
    expect(refused.exitCode).toBe(1);
    expect(readFileSync(join(other, "sbagents"), "utf8")).toBe("mine\n");
    const forced = await run(out, ["install", "--bin-dir", other, "--force"], b.base, b.env);
    expect(forced.exitCode, forced.stderr).toBe(0);
    expect(readdirSync(other).some((n) => n.startsWith("sbagents.bak-"))).toBe(true);

    const bad = await run(out, ["install", "--nope"], b.base, b.env);
    expect(bad.exitCode).toBe(1);
    expect(bad.stderr).toContain("install: unknown option --nope");
    const help = await run(out, ["install", "--help"], b.base, b.env);
    expect(help.exitCode).toBe(0);
    expect(help.stdout).toContain("Usage: sarban install");

    const plain = await run(PYTHON, [LAUNCHER, "install", "--bin-dir", join(b.base, "bin3")], b.base, b.env);
    expect(plain.exitCode).toBe(1);
    expect(plain.stderr).toContain("run ./sb agents-install");
    expect(existsSync(join(b.base, "bin3"))).toBe(false);
  });

  it("--from-bundle refuses a file that is not a bundle and leaves the bin folder alone", async () => {
    const b = box();
    const notBundle = join(b.base, "not-a-bundle");
    writeFileSync(notBundle, "hello\n");
    const r = await run(PYTHON, [INSTALL, "--from-bundle", notBundle, "--bin-dir", b.bin], b.base, b.env);
    expect(r.exitCode).toBe(1);
    expect(r.stderr).toContain("is not an sbagents bundle");
    expect(existsSync(b.bin)).toBe(false);
  });

  it("package-release.sh writes sarban, install.sh and SHA256SUMS with matching sums", async () => {
    const b = box();
    const out = await packaged(b);
    expect(readdirSync(out).sort()).toEqual(["SHA256SUMS", "install.sh", "sarban"]);
    const sums = readFileSync(join(out, "SHA256SUMS"), "utf8").trim().split("\n");
    expect(sums).toEqual([
      `${sha256(join(out, "sarban"))}  sarban`,
      `${sha256(join(out, "install.sh"))}  install.sh`,
    ]);
    expect(readFileSync(join(out, "install.sh"), "utf8")).toBe(readFileSync(INSTALL_SH, "utf8"));
    expect(manifest(join(out, "sarban")).release).toBe(TAG);
  });

  it("package-release.sh takes the tag from package.json and defaults to <source>/dist", async () => {
    const b = box();
    const src = gitCheckout();
    const version = JSON.parse(readFileSync(join(src, "package.json"), "utf8")).version;
    const r = await run("bash", [PACKAGE, "--source-root", src], b.base, b.env);
    expect(r.exitCode, `${r.stdout}\n${r.stderr}`).toBe(0);
    expect(manifest(join(src, "dist", "sarban")).release).toBe(`v${version}`);
    expect(existsSync(join(src, "dist", "SHA256SUMS"))).toBe(true);
  });

  it("package-release.sh fails on a dirty payload and leaves no files of an older build", async () => {
    const b = box();
    const src = gitCheckout();
    const out = join(b.base, "dist");
    expect((await run("bash", [PACKAGE, "--tag", TAG, "--out", out, "--source-root", src], b.base, b.env)).exitCode).toBe(0);
    writeFileSync(join(src, "scripts/sb-git"), "#!/usr/bin/env bash\n# local\n");
    const r = await run("bash", [PACKAGE, "--tag", TAG, "--out", out, "--source-root", src], b.base, b.env);
    expect(r.exitCode).not.toBe(0);
    expect(r.stderr).toContain("scripts/sb-git");
    expect(readdirSync(out)).toEqual([]);
  });

  it("./sb package runs package-release.sh", () => {
    const sb = readFileSync(join(REPO_ROOT, "sb"), "utf8");
    expect(sb).toContain('exec "$SCRIPTS_DIR/package-release.sh" "$@"');
    expect(sb).toContain('"$1" != "package"');
    expect(sb).toMatch(/_row package /);
  });

  describe("install.sh", () => {
    it("is bash 3.2 syntax", () => {
      execFileSync("/bin/bash", ["-n", INSTALL_SH]);
    });

    it("--from a folder checks the sum, installs and names the release", async () => {
      const b = box();
      const dist = await packaged(b);
      const dl = join(b.base, "dl-tmp");
      mkdirSync(dl);
      const r = await run("bash", [INSTALL_SH, "--from", dist, "--bin-dir", b.bin], b.base, { ...b.env, TMPDIR: dl });
      expect(r.exitCode, `${r.stdout}\n${r.stderr}`).toBe(0);
      expect(r.stdout).toContain("Checksum OK");
      expect(r.stdout).toContain("run: sarban");
      expect(readFileSync(join(b.bin, "sbagents")).equals(readFileSync(join(dist, "sarban")))).toBe(true);
      const v = await run(join(b.bin, "sarban"), ["--version"], b.base, b.env);
      expect(v.stdout).toContain(`release: ${TAG}`);
      // The temp download folder is gone.
      expect(readdirSync(dl)).toEqual([]);
    });

    it("--from a file:// URL downloads with curl", async () => {
      const b = box();
      const dist = await packaged(b);
      const r = await run("bash", [INSTALL_SH, "--from", `file://${dist}/`, "--bin-dir", b.bin], b.base, b.env);
      expect(r.exitCode, `${r.stdout}\n${r.stderr}`).toBe(0);
      expect(existsSync(join(b.bin, "sbagents"))).toBe(true);
    });

    it("stops on a checksum mismatch and installs nothing", async () => {
      const b = box();
      const dist = await packaged(b);
      const sums = readFileSync(join(dist, "SHA256SUMS"), "utf8");
      writeFileSync(join(dist, "SHA256SUMS"), sums.replace(/^[0-9a-f]{64}  sarban$/m, `${"0".repeat(64)}  sarban`));
      const r = await run("bash", [INSTALL_SH, "--from", dist, "--bin-dir", b.bin], b.base, b.env);
      expect(r.exitCode).toBe(1);
      expect(r.stderr).toContain("checksum mismatch for sarban");
      expect(existsSync(b.bin)).toBe(false);

      writeFileSync(join(dist, "SHA256SUMS"), `${sha256(join(dist, "install.sh"))}  install.sh\n`);
      const none = await run("bash", [INSTALL_SH, "--from", dist, "--bin-dir", b.bin], b.base, b.env);
      expect(none.exitCode).toBe(1);
      expect(none.stderr).toContain("SHA256SUMS has no line for sarban");
    });

    it("refuses a python3 older than 3.10, and a missing file", async () => {
      const b = box();
      const dist = await packaged(b);
      const old = join(b.base, "oldpy");
      mkdirSync(old);
      writeFileSync(join(old, "python3"), "#!/bin/sh\necho 3.9\n", { mode: 0o755 });
      const r = await run("bash", [INSTALL_SH, "--from", dist, "--bin-dir", b.bin], b.base, {
        ...b.env,
        PATH: `${old}:${b.env.PATH}`,
      });
      expect(r.exitCode).toBe(1);
      expect(r.stderr).toContain("sarban needs python3 3.10 or newer on PATH (found 3.9)");
      expect(existsSync(b.bin)).toBe(false);

      rmSync(join(dist, "SHA256SUMS"));
      const missing = await run("bash", [INSTALL_SH, "--from", dist, "--bin-dir", b.bin], b.base, b.env);
      expect(missing.exitCode).toBe(1);
      expect(missing.stderr).toContain("SHA256SUMS does not exist");
    });

    it("--help prints the usage, and an unknown option fails", async () => {
      const b = box();
      const h = await run("bash", [INSTALL_SH, "--help"], b.base, b.env);
      expect(h.exitCode).toBe(0);
      expect(h.stdout).toContain("releases/latest/download/install.sh | bash");
      const u = await run("bash", [INSTALL_SH, "--bogus"], b.base, b.env);
      expect(u.exitCode).toBe(1);
      expect(u.stderr).toContain("unknown option: --bogus");
    });
  });
});
