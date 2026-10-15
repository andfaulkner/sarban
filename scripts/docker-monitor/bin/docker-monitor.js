#!/usr/bin/env node

if (process.argv.includes('--snapshot')) {
  const { snapshot } = await import('../src/snapshot.js');
  await snapshot().catch(err => {
    console.error('Failed to snapshot Docker:', err.message);
    process.exit(1);
  });
} else {
  await import('../src/index.js');
}
