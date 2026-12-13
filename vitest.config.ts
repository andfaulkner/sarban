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
          name: "install-pinchtab",
          include: ["tests/install-pinchtab/integration.test.ts"],
          testTimeout: 300_000,
          hookTimeout: 300_000,
        },
      },
      {
        test: {
          name: "sb-menu",
          include: ["tests/sb-menu/unit.test.ts"],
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
          name: "setup-project",
          include: ["tests/setup-project/*.test.ts"],
          testTimeout: 120_000,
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
          name: "sb-agents",
          include: ["tests/sb-agents/*.test.ts"],
          testTimeout: 30_000,
        },
      },
      {
        test: {
          name: "sbagents",
          include: ["tests/sbagents/*.test.ts"],
          testTimeout: 60_000,
        },
      },
      {
        test: {
          name: "dispatch-comment-fix",
          include: ["tests/dispatch-comment-fix/*.test.ts"],
          testTimeout: 30_000,
        },
      },
      {
        test: {
          name: "scrape-site",
          include: ["tests/scrape-site/*.test.ts"],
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
          name: "chain-watch",
          include: ["tests/chain-watch/*.test.ts"],
          testTimeout: 30_000,
        },
      },
      {
        test: {
          name: "hooks",
          include: ["tests/hooks/*.test.ts"],
          testTimeout: 30_000,
        },
      },
      {
        test: {
          name: "statusline",
          include: ["tests/statusline/*.test.ts"],
          testTimeout: 30_000,
        },
      },
    ],
  },
});
