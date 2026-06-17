#!/usr/bin/env node

if (process.argv.includes('--snapshot')) {
  const { snapshot } = await import('../src/snapshot.js');
  await snapshot();
} else {
  await import('../src/index.js');
}
