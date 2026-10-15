import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    globals: true,
    testTimeout: 120_000,
    hookTimeout: 120_000,
    projects: [
      {
        test: {
          name: "unit",
          include: ["tests/migrate-repos/unit.test.ts"],
        },
      },
      {
        test: {
          name: "integration",
          include: ["tests/migrate-repos/integration.test.ts"],
          testTimeout: 300_000,
          hookTimeout: 300_000,
        },
      },
      {
        test: {
          name: "e2e",
          include: ["tests/migrate-repos/e2e.test.ts"],
          testTimeout: 600_000,
          hookTimeout: 600_000,
        },
      },
      {
        test: {
          name: "clone-repos",
          include: ["tests/clone-repos/unit.test.ts"],
        },
      },
      {
        test: {
          name: "fix-environment",
          include: ["tests/fix-environment/drift.test.ts"],
        },
      },
      {
        test: {
          name: "install-pinchtab",
          include: ["tests/install-pinchtab/integration.test.ts"],
          testTimeout: 300_000,
          hookTimeout: 300_000,
        },
      },
      {
        test: {
          name: "staging-tools",
          include: ["scripts/staging/__tests__/*.test.ts"],
        },
      },
      {
        test: {
          name: "regenerate-api-routes",
          include: ["tests/regenerate-api-routes/unit.test.ts"],
        },
      },
      {
        test: {
          name: "cb-menu",
          include: ["tests/cb-menu/unit.test.ts"],
        },
      },
      {
        test: {
          name: "testing-tools",
          include: ["scripts/testing/__tests__/*.test.ts"],
        },
      },
      {
        test: {
          name: "discover-repos",
          include: ["tests/discover-repos/*.test.ts"],
          testTimeout: 60_000,
        },
      },
      {
        test: {
          name: "setup-env",
          include: ["tests/setup-env/*.test.ts"],
          testTimeout: 60_000,
        },
      },
      {
        test: {
          name: "standup",
          include: [".claude/skills/write-standup-info/tests/unit.test.ts"],
        },
      },
      {
        test: {
          name: "standup-async",
          include: [".claude/skills/write-standup-info-async/tests/unit.test.ts"],
        },
      },
      {
        test: {
          name: "what-next",
          include: ["tests/what-next/*.test.ts"],
        },
      },
      {
        test: {
          name: "cb-agents",
          include: ["tests/cb-agents/*.test.ts"],
        },
      },
      {
        test: {
          name: "dispatch-comment-fix",
          include: ["tests/dispatch-comment-fix/*.test.ts"],
        },
      },
      {
        test: {
          name: "fix-pr-loop",
          include: ["tests/fix-pr-loop/*.test.ts"],
        },
      },
      {
        test: {
          name: "claude-chain",
          include: ["tests/claude-chain/*.test.ts"],
        },
      },
      {
        test: {
          name: "hooks",
          include: ["tests/hooks/*.test.ts"],
          testTimeout: 30_000,
        },
      },
    ],
  },
});
