import { describe, it, expect } from "vitest";
import { join } from "path";
import { PYTHON } from "../python-bin";

const SCRIPT = join(__dirname, "..", "..", ".claude", "skills", "scrape-site", "scripts", "scrape_site.py");
const UNIT_TESTS = join(__dirname, "test_scrape_site.py");
const ENV = { ...process.env, PYTHONDONTWRITEBYTECODE: "1" };

describe("scrape-site", () => {
  it("parses as Python", async () => {
    const { execaSync } = await import("execa");
    execaSync(PYTHON, ["-c", "import ast,sys; ast.parse(open(sys.argv[1], encoding='utf-8').read())", SCRIPT]);
  });

  it("prints help for every command", async () => {
    const { execaSync } = await import("execa");
    for (const cmd of ["probe", "crawl", "auto"]) {
      const result = execaSync(PYTHON, [SCRIPT, cmd, "--help"], { env: ENV });
      expect(result.stdout).toContain("--max-pages");
    }
  });

  it("runs `auto` through ./sb scrape-site", async () => {
    const { execaSync } = await import("execa");
    const sb = join(__dirname, "..", "..", "sb");
    const result = execaSync("bash", [sb, "scrape-site", "--help"], { env: ENV });
    expect(result.exitCode).toBe(0);
    expect(result.stdout).toContain("scrape_site.py auto");
  });

  it("unit tests pass", async () => {
    const { execaSync } = await import("execa");
    const result = execaSync(PYTHON, [UNIT_TESTS], { env: ENV });
    // unittest reports to stderr
    expect(result.stderr).toContain("OK");
  });
});
