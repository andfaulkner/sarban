import { readFileSync, writeFileSync, mkdirSync } from 'fs';
import { homedir } from 'os';
import { join, dirname } from 'path';

const PINS_PATH = join(homedir(), '.config', 'sb-docker-monitor', 'pins.json');

export function loadPins() {
  try {
    return new Set(JSON.parse(readFileSync(PINS_PATH, 'utf8')));
  } catch {
    return new Set();
  }
}

export function savePins(names) {
  try {
    mkdirSync(dirname(PINS_PATH), { recursive: true });
    writeFileSync(PINS_PATH, JSON.stringify([...names]), 'utf8');
  } catch {}
}
