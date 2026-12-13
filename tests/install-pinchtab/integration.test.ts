import { describe, it, expect, beforeAll } from "vitest";
import { execaSync, execa } from "execa";
import { copyFileSync, existsSync } from "fs";
import { join } from "path";
import { homedir } from "os";

// ── Paths ────────────────────────────────────────────────────────────────────

const DOCKER_DIR = join(__dirname, "docker");
const DEPS_SH_SRC = join(
  __dirname,
  "..",
  "..",
  "scripts",
  "setup",
  "_deps.sh",
);
const DEPS_SH_STAGED = join(DOCKER_DIR, "_deps.sh");
const IMAGE_NAME = "sb-install-pinchtab-test";

// Corporate VPN proxy endpoints — deliberately unreachable inside the container
// so we can verify `install_pinchtab` strips them before running `npm install`.
const BROKEN_PROXY_ENV = {
  HTTP_PROXY: "http://localhost:60753",
  HTTPS_PROXY: "http://localhost:60753",
  http_proxy: "http://localhost:60753",
  https_proxy: "http://localhost:60753",
  ALL_PROXY: "socks5h://localhost:60759",
  all_proxy: "socks5h://localhost:60759",
};

// ── Docker availability check ────────────────────────────────────────────────

function dockerAvailable(): boolean {
  // Respect Colima socket like the migrate-repos helper does
  if (!process.env.DOCKER_HOST) {
    const colimaSocket = join(homedir(), ".colima", "default", "docker.sock");
    if (existsSync(colimaSocket)) {
      process.env.DOCKER_HOST = `unix://${colimaSocket}`;
    }
  }
  try {
    execaSync("docker", ["info"], { stdio: "pipe" });
    return true;
  } catch {
    return false;
  }
}

const DOCKER_AVAILABLE = dockerAvailable();

// ── Tests ────────────────────────────────────────────────────────────────────

describe.skipIf(!DOCKER_AVAILABLE)(
  "install_pinchtab integration (docker)",
  () => {
    beforeAll(() => {
      // Stage _deps.sh (holds install_pinchtab) into the Docker build context so the image always ships
      // with the current version of the function under test.
      copyFileSync(DEPS_SH_SRC, DEPS_SH_STAGED);
      execaSync("docker", ["build", "-t", IMAGE_NAME, "."], {
        cwd: DOCKER_DIR,
        stdio: "pipe",
      });
    }, 300_000);

    it("installs pinchtab despite broken proxy env (proxy stripping works)", async () => {
      const args = ["run", "--rm"];
      for (const [k, v] of Object.entries(BROKEN_PROXY_ENV)) {
        args.push("-e", `${k}=${v}`);
      }
      args.push(IMAGE_NAME);

      const { stdout } = await execa("docker", args, { timeout: 300_000 });

      expect(stdout).toContain("=== INSTALL_PINCHTAB START ===");
      // Function should report a successful install (not the short-circuit branch,
      // since the container starts without pinchtab)
      expect(stdout).toMatch(/^OK: pinchtab\b/m);
      expect(stdout).toMatch(/BINARY_PRESENT: \S*\bpinchtab\b/);
      expect(stdout).not.toContain("BINARY_MISSING");
      // Proxy stripping must prevent the ECONNREFUSED to :60753 we saw on the host
      expect(stdout).not.toContain("ECONNREFUSED");
      expect(stdout).not.toMatch(/Failed to install pinchtab/);
    }, 300_000);

    it('is idempotent — second invocation short-circuits with "already installed"', async () => {
      // Run the harness twice in one container: the first call installs, the
      // second should detect the existing binary and take the early return.
      const script = [
        "bash /test/run-install.sh",
        'echo "=== SECOND RUN ==="',
        "bash /test/run-install.sh",
      ].join(" && ");

      const { stdout } = await execa(
        "docker",
        ["run", "--rm", "--entrypoint", "bash", IMAGE_NAME, "-c", script],
        { timeout: 300_000 },
      );

      const [firstPart, secondPart] = stdout.split("=== SECOND RUN ===");
      expect(firstPart).toBeDefined();
      expect(secondPart).toBeDefined();

      // First run: installs fresh (no "already installed" short-circuit)
      expect(firstPart).not.toMatch(/already installed/);

      // Second run: must take the short-circuit path reporting existing install
      expect(secondPart).toMatch(/OK: pinchtab \S+ already installed/);
      expect(secondPart).not.toContain("Failed to install");
    }, 300_000);
  },
);
