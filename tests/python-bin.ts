import { execFileSync } from "child_process";

// The dashboard code uses `str | None` and friends, so Apple's /usr/bin/python3
// (3.9) cannot even import it; a PATH that lists it first used to fail 100+ tests.
const MIN_VERSION: [number, number] = [3, 10];
const CANDIDATES = ["python3", "python3.14", "python3.13", "python3.12", "python3.11", "python3.10"];

function meetsMinimum(bin: string): boolean {
  try {
    const out = execFileSync(
      bin,
      ["-c", `import sys; print(sys.version_info >= (${MIN_VERSION[0]}, ${MIN_VERSION[1]}))`],
      { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] },
    );
    return out.trim() === "True";
  } catch {
    return false;
  }
}

function resolvePython(): string {
  const override = process.env.SB_TEST_PYTHON;
  if (override) {
    if (!meetsMinimum(override)) {
      throw new Error(`SB_TEST_PYTHON=${override} is not a Python >= ${MIN_VERSION.join(".")}`);
    }
    return override;
  }
  const found = CANDIDATES.find(meetsMinimum);
  if (!found) {
    throw new Error(
      `No Python >= ${MIN_VERSION.join(".")} found on PATH (tried ${CANDIDATES.join(", ")}); set SB_TEST_PYTHON`,
    );
  }
  return found;
}

/** Interpreter the Python-backed test suites run under; resolved once per worker. */
export const PYTHON = resolvePython();
