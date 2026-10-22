import { describe, it, expect, beforeEach, afterEach } from "vitest";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { PYTHON } from "../python-bin";

const REPO_ROOT = path.resolve(__dirname, "..", "..");
const SCRIPT = path.join(REPO_ROOT, "scripts", "what-next.py");
const AGENTS_FIXTURE = path.join(__dirname, "fixtures", "agents.json");
const NOW = "2026-10-15T16:00:00-04:00";
const NOW_Z = Date.parse(NOW);

const hoursAgo = (h: number) => new Date(NOW_Z - h * 3600_000).toISOString().replace(/\.\d+Z$/, "Z");
const daysAgo = (d: number) => hoursAgo(d * 24);

type Json = any;

function pr(over: Json = {}): Json {
  return {
    repo: "cloudbeds/r1", repo_short: "r1", number: 1, title: "T", url: "https://github.com/cloudbeds/r1/pull/1",
    author: "me", is_draft: false, is_issue: false, created: daysAgo(1), updated: hoursAgo(1),
    head_ref: "feat/x", review_decision: null, mergeable: "MERGEABLE", ci: "SUCCESS", unresolved_threads: 0,
    ...over,
  };
}

function issue(key: string, status: string, over: Json = {}): Json {
  return {
    key, project: key.split("-")[0], summary: `Summary ${key}`, status, status_category: "new", type: "Story",
    priority: "Standard", assignee: { displayName: "Me" }, updated: daysAgo(1), resolved: null, parent: null,
    sprint: null, flagged: false, ...over,
  };
}

function git(cwd: string, ...args: string[]) {
  const r = spawnSync("git", ["-c", "user.name=T", "-c", "user.email=t@t.t", ...args], { cwd, encoding: "utf-8" });
  if (r.status !== 0) throw new Error(`git ${args.join(" ")}: ${r.stderr}`);
  return r.stdout;
}

class Env {
  dir = fs.mkdtempSync(path.join(os.tmpdir(), "what-next-"));
  root = path.join(this.dir, "root");
  snap = path.join(this.dir, "snap");
  prsCache = path.join(this.dir, "prs.json");
  jiraCache = path.join(this.dir, "jira.json");
  repos: string[] = [];
  bases: string[] = [];

  constructor() {
    fs.mkdirSync(path.join(this.root, ".claude"), { recursive: true });
    this.writeEnv("full_name=Test User\nemail=t@t.t\ngithub_username=me\nslack_user_id=U1\nJIRA_EMAIL=j@t.t\n");
    this.writePrs([]);
    this.writeJira([]);
  }

  writeEnv(text: string) {
    fs.writeFileSync(path.join(this.root, ".env"), text);
  }

  writePrs(mine: Json[], extra: Json = {}, fetchedAt = hoursAgo(1)) {
    fs.writeFileSync(this.prsCache, JSON.stringify({ fetched_at: fetchedAt, mine, review: [], involves: [], ...extra }));
  }

  writeJira(issues: Json[], extra: Json = {}) {
    const map: Json = {};
    for (const i of issues) map[i.key] = i;
    fs.writeFileSync(this.jiraCache, JSON.stringify({ synced_at: hoursAgo(1), issues: map, ...extra }));
  }

  addRepo(name: string, base = "main"): string {
    const p = path.join(this.dir, "repos", name);
    fs.mkdirSync(p, { recursive: true });
    git(p, "init", "-q", "-b", base);
    fs.writeFileSync(path.join(p, "a.txt"), "a\n");
    git(p, "add", "a.txt");
    git(p, "commit", "-q", "-m", "init");
    this.repos.push(name);
    this.bases.push(`${name}\t${base}`);
    return p;
  }

  withRemote(p: string) {
    const bare = `${p}-remote.git`;
    git(this.dir, "init", "-q", "--bare", bare);
    git(p, "remote", "add", "origin", bare);
    git(p, "push", "-q", "-u", "origin", "HEAD");
  }

  flush() {
    const c = path.join(this.root, ".claude");
    fs.writeFileSync(path.join(c, "selected-repos.txt"), this.repos.join("\n") + "\n");
    fs.writeFileSync(
      path.join(c, "selected-repo-paths.txt"),
      this.repos.map((r) => `${r}\t${path.join(this.dir, "repos", r)}`).join("\n") + "\n",
    );
    fs.writeFileSync(path.join(c, "base-branches.txt"), this.bases.join("\n") + "\n");
  }

  run(args: string[] = [], opts: { now?: string; env?: Record<string, string>; snapshot?: boolean; text?: boolean } = {}) {
    this.flush();
    const full = [SCRIPT, ...(opts.text ? [] : ["--json"]), "--offline", "--now", opts.now ?? NOW, "--root", this.root, ...args];
    if (opts.snapshot === false) full.push("--no-snapshot");
    const r = spawnSync(PYTHON, full, {
      encoding: "utf-8",
      env: {
        ...process.env,
        CB_AGENTS_PRS_CACHE: this.prsCache,
        CB_AGENTS_JIRA_CACHE: this.jiraCache,
        CB_AGENTS_ENV_FILE: path.join(this.root, ".env"),
        CB_WHATNEXT_AGENTS_CMD: `cat ${AGENTS_FIXTURE}`,
        CB_WHATNEXT_SNAPSHOT_DIR: this.snap,
        ...opts.env,
      },
    });
    const parsed = !opts.text && r.status === 0 ? (JSON.parse(r.stdout) as Json) : undefined;
    return { status: r.status, stdout: r.stdout, stderr: r.stderr, json: parsed as Json };
  }

  snapFiles() {
    return fs.existsSync(this.snap) ? fs.readdirSync(this.snap).filter((f) => f.startsWith("what-next-items-")).sort() : [];
  }
}

let env: Env;
beforeEach(() => {
  env = new Env();
});
afterEach(() => {
  fs.rmSync(env.dir, { recursive: true, force: true });
});

const bucketOf = (json: Json, key: string): string | undefined =>
  Object.entries(json.jira).find(([, lst]) => (lst as Json[]).some((j) => j.key === key))?.[0];

describe("jira buckets", () => {
  it("maps statuses to buckets and marks stale only in actionable buckets", () => {
    env.writeJira([
      issue("A-1", "Staged"),
      issue("A-2", "Staging"),
      issue("A-3", "Deployed"),
      issue("A-4", "In Refinement"),
      issue("A-5", "In Progress", { flagged: true }),
      issue("A-6", "Ready for Development", { sprint: { name: "S1", state: "active" } }),
      issue("A-7", "Ready for Development", { sprint: { name: "S0", state: "closed" } }),
      issue("A-8", "Weird Status"),
      issue("A-9", "In Progress", { resolved: daysAgo(2), updated: daysAgo(2) }),
      issue("A-10", "In Progress", { updated: daysAgo(20) }),
      issue("A-11", "Backlog", { updated: daysAgo(40) }),
      issue("A-12", "Done", { updated: daysAgo(30), resolved: daysAgo(30) }),
      issue("A-13", "In Progress", { updated: daysAgo(10) }),
    ]);
    const { json } = env.run();
    const expected: Record<string, string> = {
      "A-1": "verify-stage", "A-2": "verify-stage", "A-3": "verify-prod", "A-4": "not-ready",
      "A-5": "blocked", "A-6": "ready-sprint", "A-7": "ready-backlog", "A-8": "other",
      "A-9": "done", "A-10": "in-progress", "A-11": "not-ready", "A-13": "in-progress",
    };
    for (const [k, b] of Object.entries(expected)) expect(bucketOf(json, k), k).toBe(b);
    expect(bucketOf(json, "A-12")).toBeUndefined();
    const all = Object.values(json.jira).flat() as Json[];
    const stale = Object.fromEntries(all.map((j) => [j.key, j.stale]));
    expect(stale["A-10"]).toBe(true);
    expect(stale["A-11"]).toBe(false);
    expect(stale["A-13"]).toBe(false);
    expect(stale["A-1"]).toBe(false);
  });

  it("prints the bucket map section only when the jira cache is not fresh", () => {
    env.writeJira([issue("A-1", "Staged")]);
    const fresh = env.run([], { text: true });
    expect(fresh.stdout).not.toContain("=== Jira Bucket Map ===");

    env.writeJira([issue("A-1", "Staged")], { synced_at: hoursAgo(5) });
    const stale = env.run([], { text: true });
    expect(stale.stdout).toContain("=== Jira Bucket Map ===\nIn Progress -> in-progress");
    expect(stale.stdout).toContain("Staged -> verify-stage");
    expect(stale.stdout).toContain("flagged=true -> blocked (overrides status)");
    expect(stale.stdout).toContain("<unknown> -> other");
    expect(env.run().json.jira_bucket_map["Staged"]).toBe("verify-stage");
  });
});

describe("pr flags and ordering", () => {
  it("emits flags, suppresses approved when CI fails, sorts and filters lists", () => {
    const mk = (n: number, over: Json) =>
      pr({ number: n, url: `https://github.com/cloudbeds/r1/pull/${n}`, head_ref: `b${n}`, ...over });
    env.writePrs(
      [
        mk(1, { review_decision: "APPROVED", updated: hoursAgo(30) }),
        mk(2, { review_decision: "CHANGES_REQUESTED", updated: hoursAgo(31) }),
        mk(3, { ci: "FAILURE", updated: hoursAgo(32) }),
        mk(4, { mergeable: "CONFLICTING", updated: hoursAgo(33) }),
        mk(5, { unresolved_threads: 3, updated: hoursAgo(34) }),
        mk(6, { is_draft: true, updated: daysAgo(10) }),
        mk(7, { updated: daysAgo(4) }),
        mk(8, { ci: "PENDING", updated: hoursAgo(1) }),
        mk(9, { review_decision: "APPROVED", ci: "FAILURE", updated: hoursAgo(35) }),
        mk(10, { is_issue: true }),
      ],
      {
        review: [
          mk(20, { author: "bob", updated: hoursAgo(5) }),
          mk(21, { author: "al", updated: hoursAgo(50) }),
        ],
        involves: [
          mk(22, { author: "zed" }),
          mk(20, { author: "bob" }),
          mk(1, { author: "me" }),
          mk(23, { is_issue: true }),
        ],
      },
    );
    const { json } = env.run();
    const flags = Object.fromEntries(json.my_prs.map((p: Json) => [p.number, p.flags]));
    expect(flags[1]).toEqual(["approved"]);
    expect(flags[2]).toEqual(["changes-requested"]);
    expect(flags[3]).toEqual(["ci-failing"]);
    expect(flags[4]).toEqual(["conflicts"]);
    expect(flags[5]).toEqual(["3-unresolved"]);
    expect(flags[6]).toEqual(["stale-draft"]);
    expect(flags[7]).toEqual(["no-activity"]);
    expect(flags[8]).toEqual(["pending-ci"]);
    expect(flags[9]).toEqual(["ci-failing"]);
    expect(flags[10]).toBeUndefined();

    const order = json.my_prs.map((p: Json) => p.number);
    expect(order.slice(0, 6)).toEqual([1, 2, 3, 4, 5, 9]);
    expect(order.slice(6)).toEqual([8, 7, 6]);
    expect(json.review_prs.map((p: Json) => p.number)).toEqual([21, 20]);
    expect(json.involved_prs.map((p: Json) => p.number)).toEqual([22]);
  });
});

describe("cache freshness", () => {
  it("fresh at 2h, stale at 4h offline, missing file yields (none)", () => {
    env.writePrs([pr()], {}, hoursAgo(2));
    expect(env.run().json.status.github.state).toBe("ok");
    expect(env.run().json.status.github.detail).toContain("fresh");

    env.writePrs([pr()], {}, hoursAgo(4));
    const stale = env.run().json.status.github;
    expect(stale.state).toBe("stale");
    expect(stale.detail).toContain("age 4h00m");

    fs.rmSync(env.prsCache);
    const text = env.run([], { text: true });
    expect(text.status).toBe(0);
    expect(text.stdout).toContain("github: missing");
    expect(text.stdout).toMatch(/=== My PRs ===\n\(none\)/);
  });

  it("survives a malformed cache", () => {
    fs.writeFileSync(env.prsCache, "{nope");
    const r = env.run();
    expect(r.status).toBe(0);
    expect(r.json.status.github.state).toBe("failed");
  });
});

describe("git", () => {
  it("classifies clean, in-flight, lockfile-only, worktree and no-upstream repos", () => {
    const clean = env.addRepo("cleanrepo", "main");
    env.withRemote(clean);

    const pay = env.addRepo("payrepo", "main");
    env.withRemote(pay);
    git(pay, "checkout", "-q", "-b", "ci/PAYM-17979-x");
    fs.writeFileSync(path.join(pay, "b.txt"), "b\n");
    git(pay, "add", "b.txt");
    git(pay, "commit", "-q", "-m", "b");
    git(pay, "push", "-q", "-u", "origin", "ci/PAYM-17979-x");
    fs.writeFileSync(path.join(pay, "c.txt"), "c\n");
    git(pay, "add", "c.txt");
    git(pay, "commit", "-q", "-m", "c");
    fs.appendFileSync(path.join(pay, "a.txt"), "mod\n");

    const lock = env.addRepo("lockrepo", "main");
    env.withRemote(lock);
    fs.writeFileSync(path.join(lock, "package-lock.json"), "{}\n");

    const wt = env.addRepo("wtrepo", "main");
    env.withRemote(wt);
    const wtPath = path.join(env.dir, "wt-checkout");
    git(wt, "worktree", "add", "-q", "-b", "fix/ACC-1-foo", wtPath);

    env.addRepo("noup", "main");
    git(path.join(env.dir, "repos", "noup"), "checkout", "-q", "-b", "feat/NOUP-5-y");

    env.writePrs([
      pr({ number: 77, repo: "cloudbeds/payrepo", repo_short: "payrepo", head_ref: "ci/PAYM-17979-x" }),
    ]);
    const { json, stdout } = env.run([], { text: false });
    const by = (name: string, wtp?: string) =>
      json.git.find((e: Json) => e.repo === name && (wtp ? e.worktree === wtp : !e.worktree));

    expect(by("cleanrepo").in_flight).toBe(false);
    const p = by("payrepo");
    expect(p).toMatchObject({ in_flight: true, ticket: "PAYM-17979", uncommitted: 1, unpushed: 1, pr: 77 });
    const l = by("lockrepo");
    expect(l).toMatchObject({ uncommitted: 0, lockfile_only: true, in_flight: false });
    expect(by("wtrepo", fs.realpathSync(wtPath)) ?? by("wtrepo", wtPath)).toMatchObject({
      in_flight: true, ticket: "ACC-1", branch: "fix/ACC-1-foo",
    });
    expect(by("noup")).toMatchObject({ in_flight: true, unpushed: null, ticket: "NOUP-5" });
    expect(stdout.length).toBeGreaterThan(0);

    const text = env.run([], { text: true }).stdout;
    expect(text).toMatch(/payrepo \| ci\/PAYM-17979-x \| base=main \| ticket=PAYM-17979 \| uncommitted=1 \| unpushed=1 \| pr=#77/);
    expect(text).toMatch(/lockrepo/s);
    expect(text).toMatch(/clean: .*cleanrepo.*lockrepo/);
    expect(text).not.toMatch(/lockrepo \|/);
    expect(text).toMatch(/wtrepo \[worktree [^\]]+\] \| fix\/ACC-1-foo/);
    expect(text).toMatch(/noup \| feat\/NOUP-5-y \| .* \| unpushed=no upstream/);
  });

  it("reports lockfile-only count text when the branch differs from base", () => {
    const r = env.addRepo("lockfeat", "main");
    env.withRemote(r);
    git(r, "checkout", "-q", "-b", "feat/LK-1-z");
    git(r, "push", "-q", "-u", "origin", "feat/LK-1-z");
    fs.writeFileSync(path.join(r, "yarn.lock"), "x\n");
    expect(env.run([], { text: true }).stdout).toContain("uncommitted=0 (lockfile-only)");
  });
});

describe("rework round", () => {
  it("treats base-like branches as on-base", () => {
    const a = env.addRepo("onmain", "main");
    env.withRemote(a);
    const b = env.addRepo("dirtymain", "main");
    env.withRemote(b);
    env.bases = ["onmain\tdev", "dirtymain\tdev"];
    fs.appendFileSync(path.join(b, "a.txt"), "mod\n");
    const text = env.run([], { text: true }).stdout;
    expect(text).toMatch(/clean: .*onmain/);
    expect(text).not.toMatch(/onmain \|/);
    expect(text).toMatch(/dirtymain \| main \| base=dev .* uncommitted=1/);
  });

  it("collapses bot PRs into a summary line and drops them from snapshot", () => {
    const mk = (n: number, author: string) =>
      pr({ number: n, author, url: `https://github.com/cloudbeds/r1/pull/${n}`, head_ref: `b${n}` });
    env.writePrs([], { review: [mk(1, "dependabot[bot]"), mk(2, "dependabot[bot]"), mk(3, "alice")] });
    const { json } = env.run();
    expect(json.review_prs.map((p: Json) => [p.number, p.is_bot]).sort()).toEqual([[1, true], [2, true], [3, false]]);
    expect(Object.keys(JSON.parse(fs.readFileSync(path.join(env.snap, env.snapFiles()[0]), "utf-8")).items).filter((k) => k.startsWith("review:"))).toEqual([
      "review:https://github.com/cloudbeds/r1/pull/3",
    ]);
    const text = env.run([], { text: true }).stdout;
    expect(text).toContain("author=alice");
    expect(text).not.toContain("author=dependabot");
    expect(text).toContain("bots: dependabot[bot] ×2 (r1 ×2)");
  });

  it("orders agents by state rank and reports counts", () => {
    const f = path.join(env.dir, "agents.json");
    const job = (id: string, state: string, eff: string, h: number) => ({
      id, backend: "devin", name: id, state, effectiveState: eff, updatedAt: hoursAgo(h), lastOutputAt: hoursAgo(h), category: "",
    });
    fs.writeFileSync(f, JSON.stringify([job("s", "stopped", "idle", 1), job("i", "open", "idle", 2), job("d", "done", "idle", 3)]));
    const r = env.run([], { env: { CB_WHATNEXT_AGENTS_CMD: `cat ${f}` } });
    expect(r.json.agents.map((a: Json) => a.id)).toEqual(["d", "i", "s"]);
    expect(r.json.status.agents.detail).toBe("3 need attention (done=1 idle=1 stopped=1)");
    expect(env.run([], { text: true, env: { CB_WHATNEXT_AGENTS_CMD: `cat ${f}` } }).stdout).toContain("| - | d");
  });

  it("degrades to the stale cache when the refresh cannot run", () => {
    env.writePrs([pr()], {}, hoursAgo(5));
    env.flush();
    const r = spawnSync(PYTHON, [SCRIPT, "--json", "--now", NOW, "--root", env.root], {
      encoding: "utf-8",
      env: {
        ...process.env, CB_AGENTS_PRS_CACHE: env.prsCache, CB_AGENTS_JIRA_CACHE: env.jiraCache,
        CB_AGENTS_ENV_FILE: path.join(env.root, ".env"), CB_WHATNEXT_AGENTS_CMD: "echo []",
        CB_WHATNEXT_SNAPSHOT_DIR: env.snap, CB_WHATNEXT_DASH_MODULE: "/nonexistent.py",
      },
    });
    expect(r.status).toBe(0);
    const json = JSON.parse(r.stdout);
    expect(json.status.github.state).toBe("stale");
    expect(json.status.github.detail).toMatch(/refresh failed \(.*\), using stale cache/);
    expect(json.my_prs).toHaveLength(1);
  });

  it("adds cache counts to the github status row", () => {
    env.writePrs([pr()], { review: Array.from({ length: 100 }, (_, i) => pr({ number: i + 10 })) });
    expect(env.run().json.status.github.detail).toContain("fresh; mine=1 review=100 [cap] involves=0");
  });
});

describe("crossref", () => {
  it("lists keys present in 2+ sources and omits single-source keys", () => {
    const r = env.addRepo("payrepo", "main");
    env.withRemote(r);
    git(r, "checkout", "-q", "-b", "ci/PAYM-17979-x");
    env.writePrs([pr({ number: 5, repo_short: "payrepo", title: "PAYM-17979: t", head_ref: "ci/PAYM-17979-x" })]);
    env.writeJira([issue("PAYM-17979", "In Review"), issue("ONLY-1", "In Progress")]);
    const { json } = env.run();
    expect(Object.keys(json.crossref)).toEqual(["PAYM-17979"]);
    const x = json.crossref["PAYM-17979"];
    expect(x.jira.status).toBe("In Review");
    expect(x.prs[0].number).toBe(5);
    expect(x.branches[0].branch).toBe("ci/PAYM-17979-x");
    const text = env.run([], { text: true }).stdout;
    expect(text).toMatch(/PAYM-17979: jira=In Review \(age 1d\) \| pr=#5 \(ready, ci=SUCCESS, review=none\) \| branch=payrepo:ci\/PAYM-17979-x/);
    expect(text).not.toMatch(/ONLY-1:/);
  });
});

describe("snapshot", () => {
  const url = (n: number) => `https://github.com/cloudbeds/r1/pull/${n}`;
  const mk = (n: number) => pr({ number: n, url: url(n), head_ref: `b${n}` });

  it("computes new, cleared and carried across runs", () => {
    env.writePrs([mk(1), mk(2)]);
    env.writeJira([issue("J-1", "In Progress")]);
    const first = env.run([], { now: "2026-10-15T16:00:00-04:00" }).json;
    expect(first.snapshot.previous).toBeNull();
    expect(first.snapshot.new.length).toBeGreaterThanOrEqual(3);

    env.writePrs([mk(1)]);
    env.writeJira([issue("J-1", "In Progress"), issue("J-2", "Staged")]);
    const second = env.run([], { now: "2026-10-15T17:00:00-04:00" }).json;
    const ids = (l: Json[]) => l.map((x) => x.id);
    expect(ids(second.snapshot.new)).toContain("jira:J-2");
    expect(ids(second.snapshot.cleared)).toContain(`pr:${url(2)}`);
    const carried = second.snapshot.carried.find((c: Json) => c.id === `pr:${url(1)}`);
    expect(carried.runs).toBe(2);
    expect(carried.first_seen).toBe("2026-10-15T16:00:00-04:00");
    expect(second.snapshot.previous.file).toBe("what-next-items-2026-10-15_16-00.json");
    expect(second.snapshot.written).toMatch(/what-next-items-2026-10-15_17-00\.json$/);
    expect(env.snapFiles()).toHaveLength(2);
  });

  it("keeps at most 30 files", () => {
    env.writePrs([mk(1)]);
    fs.mkdirSync(env.snap, { recursive: true });
    for (let i = 0; i < 35; i++) {
      fs.writeFileSync(path.join(env.snap, `what-next-items-2026-01-01_00-${String(i).padStart(2, "0")}.json`), '{"now":"2026-01-01T00:00:00-04:00","items":{}}');
    }
    env.run();
    const files = env.snapFiles();
    expect(files).toHaveLength(30);
    expect(files).toContain("what-next-items-2026-10-15_16-00.json");
  });

  it("--no-snapshot writes nothing", () => {
    env.writePrs([mk(1)]);
    const r = env.run([], { snapshot: false });
    expect(r.json.status.snapshot.state).toBe("disabled");
    expect(env.snapFiles()).toHaveLength(0);
  });

  it("--sources jira keeps PR items from the prior snapshot", () => {
    env.writePrs([mk(1)]);
    env.writeJira([issue("J-1", "In Progress")]);
    env.run([], { now: "2026-10-15T16:00:00-04:00" });
    const second = env.run(["--sources", "jira"], { now: "2026-10-15T17:00:00-04:00" }).json;
    expect(second.snapshot.cleared.map((c: Json) => c.id)).not.toContain(`pr:${url(1)}`);
    const written = JSON.parse(fs.readFileSync(path.join(env.snap, "what-next-items-2026-10-15_17-00.json"), "utf-8"));
    expect(written.items[`pr:${url(1)}`].runs).toBe(1);
    expect(written.items["jira:J-1"].runs).toBe(2);
  });
});

describe("sources", () => {
  it("--sources jira skips the other sources", () => {
    env.writeJira([issue("J-1", "In Progress")]);
    const { json } = env.run(["--sources", "jira"]);
    for (const s of ["git", "github", "agents"]) expect(json.status[s].state).toBe("skipped");
    expect(json.status.jira.state).toBe("ok");
    const text = env.run(["--sources", "jira"], { text: true }).stdout;
    expect(text).not.toContain("=== In-Flight");
    expect(text).not.toContain("=== My PRs");
    expect(text).not.toContain("=== Background Agents");
    expect(text).toContain("git: skipped");
  });

  it("surfaces agents needing attention, newest first", () => {
    const { json } = env.run();
    expect(json.agents.map((a: Json) => a.id)).toEqual(["a-done", "a-idle"]);
    expect(json.status.agents.detail).toContain("2 need attention");
  });

  it("reports unavailable when the agents command fails", () => {
    const r = env.run([], { env: { CB_WHATNEXT_AGENTS_CMD: "exit 3" } });
    expect(r.status).toBe(0);
    expect(r.json.status.agents.state).toBe("unavailable");
  });
});

describe(".env handling", () => {
  it("exits 1 when .env is missing", () => {
    fs.rmSync(path.join(env.root, ".env"));
    const r = env.run([], { text: true });
    expect(r.status).toBe(1);
    expect(r.stderr).toContain(".env");
  });

  it("exits 1 when github_username is missing", () => {
    env.writeEnv("full_name=Test User\nemail=t@t.t\n");
    const r = env.run([], { text: true });
    expect(r.status).toBe(1);
    expect(r.stderr).toContain("github_username");
  });
});

describe("text format", () => {
  it("prints every section header in order", () => {
    env.writePrs([pr()]);
    env.writeJira([issue("J-1", "In Progress")]);
    const text = env.run([], { text: true }).stdout;
    const headers = [
      "=== Status ===", "=== In-Flight (git) ===", "=== My PRs ===", "=== PRs Awaiting My Review ===",
      "=== PRs I'm Involved In ===", "=== Jira ===", "=== Background Agents ===",
      "=== Cross-Reference ===", "=== Snapshot Delta ===",
    ];
    let at = -1;
    for (const h of headers) {
      const i = text.indexOf(h);
      expect(i, h).toBeGreaterThan(at);
      at = i;
    }
    expect(text).toContain("-- in-progress (1)");
    expect(text).toContain("-- other (0)");
  });
});
