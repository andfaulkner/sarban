/**
 * Chrome browser execution — runs JavaScript in an authenticated Chrome tab.
 *
 * macOS: AppleScript (execute javascript)
 * Linux/fallback: Chrome DevTools Protocol over raw WebSocket
 */

import { execSync } from "node:child_process";
import { createConnection } from "node:net";
import { get } from "node:http";
import { randomBytes } from "node:crypto";
import { platform } from "node:os";


const IS_MAC = platform() === "darwin";

// ---------------------------------------------------------------------------
// AppleScript (macOS)
// ---------------------------------------------------------------------------

function applescriptRunJs(js, domain) {
  const escaped = js.replace(/\\/g, "\\\\").replace(/"/g, '\\"').replace(/\n/g, " ");
  const script = `
tell application "Google Chrome"
    repeat with w in windows
        repeat with t in tabs of w
            if URL of t contains "${domain}" then
                tell t
                    return execute javascript "${escaped}"
                end tell
            end if
        end repeat
    end repeat
    return "ERROR:No tab found on ${domain}. Open staging in Chrome first."
end tell`;

  const result = execSync(`osascript -e '${script.replace(/'/g, "'\"'\"'")}'`, {
    encoding: "utf-8",
    timeout: 15_000,
    // HTML error/login pages can exceed the 1MB default, which fails as ENOBUFS
    maxBuffer: 10 * 1024 * 1024,
  }).trim();

  if (result.startsWith("ERROR:")) {
    throw new Error(result.slice(6));
  }
  return result;
}

// ---------------------------------------------------------------------------
// Chrome DevTools Protocol (cross-platform)
// ---------------------------------------------------------------------------

function cdpHttpGet(port, path) {
  return new Promise((resolve, reject) => {
    get(`http://localhost:${port}${path}`, { timeout: 5000 }, (res) => {
      let data = "";
      res.on("data", (chunk) => (data += chunk));
      res.on("end", () => {
        if (res.statusCode !== 200) return reject(new Error(`CDP HTTP ${res.statusCode}`));
        resolve(JSON.parse(data));
      });
    }).on("error", reject);
  });
}

async function cdpFindTab(domain, port) {
  const tabs = await cdpHttpGet(port, "/json");
  const tab = tabs.find((t) => t.url?.includes(domain));
  if (!tab) {
    throw new Error(
      `No Chrome tab on ${domain}.\nStart Chrome with: google-chrome --remote-debugging-port=${port}`
    );
  }
  if (!tab.webSocketDebuggerUrl) {
    throw new Error("Tab has no webSocketDebuggerUrl — is another debugger attached?");
  }
  return tab;
}

function cdpWebSocket(wsUrl) {
  return new Promise((resolve, reject) => {
    const url = new URL(wsUrl);
    const sock = createConnection({ host: url.hostname, port: Number(url.port) }, () => {
      const key = randomBytes(16).toString("base64");
      const handshake =
        `GET ${url.pathname} HTTP/1.1\r\n` +
        `Host: ${url.hostname}:${url.port}\r\n` +
        `Upgrade: websocket\r\nConnection: Upgrade\r\n` +
        `Sec-WebSocket-Key: ${key}\r\nSec-WebSocket-Version: 13\r\n\r\n`;
      sock.write(handshake);
    });

    let headerBuf = Buffer.alloc(0);
    let handshakeDone = false;
    let msgId = 0;
    const pending = new Map();

    function wsSend(data) {
      const payload = Buffer.from(data, "utf-8");
      const frame = [];
      frame.push(0x81);
      const maskKey = randomBytes(4);
      if (payload.length < 126) {
        frame.push(0x80 | payload.length);
      } else if (payload.length < 65536) {
        frame.push(0x80 | 126);
        frame.push((payload.length >> 8) & 0xff, payload.length & 0xff);
      } else {
        frame.push(0x80 | 127);
        const buf = Buffer.alloc(8);
        buf.writeBigUInt64BE(BigInt(payload.length));
        frame.push(...buf);
      }
      frame.push(...maskKey);
      for (let i = 0; i < payload.length; i++) {
        frame.push(payload[i] ^ maskKey[i % 4]);
      }
      sock.write(Buffer.from(frame));
    }

    function wsRecv(buf) {
      if (buf.length < 2) return { data: null, consumed: 0 };
      let len = buf[1] & 0x7f;
      let offset = 2;
      if (len === 126) {
        if (buf.length < 4) return { data: null, consumed: 0 };
        len = buf.readUInt16BE(2);
        offset = 4;
      } else if (len === 127) {
        if (buf.length < 10) return { data: null, consumed: 0 };
        len = Number(buf.readBigUInt64BE(2));
        offset = 10;
      }
      if (buf.length < offset + len) return { data: null, consumed: 0 };
      return { data: buf.subarray(offset, offset + len).toString("utf-8"), consumed: offset + len };
    }

    let recvBuf = Buffer.alloc(0);

    sock.on("data", (chunk) => {
      if (!handshakeDone) {
        headerBuf = Buffer.concat([headerBuf, chunk]);
        const idx = headerBuf.indexOf("\r\n\r\n");
        if (idx === -1) return;
        const header = headerBuf.subarray(0, idx).toString();
        if (!header.includes("101")) {
          sock.destroy();
          return reject(new Error("WebSocket handshake failed"));
        }
        handshakeDone = true;
        recvBuf = headerBuf.subarray(idx + 4);

        resolve({
          evaluate(expression) {
            return new Promise((res) => {
              const id = ++msgId;
              pending.set(id, res);
              wsSend(JSON.stringify({
                id,
                method: "Runtime.evaluate",
                params: { expression, returnByValue: true, awaitPromise: false },
              }));
            });
          },
          close() {
            sock.destroy();
          },
        });

        // Process any leftover data
        processRecvBuf();
        return;
      }
      recvBuf = Buffer.concat([recvBuf, chunk]);
      processRecvBuf();
    });

    function processRecvBuf() {
      while (recvBuf.length >= 2) {
        const { data, consumed } = wsRecv(recvBuf);
        if (data === null) break;
        recvBuf = recvBuf.subarray(consumed);
        try {
          const msg = JSON.parse(data);
          if (msg.id && pending.has(msg.id)) {
            pending.get(msg.id)(msg);
            pending.delete(msg.id);
          }
        } catch {}
      }
    }

    sock.on("error", reject);
  });
}

// ---------------------------------------------------------------------------
// Public API
// ---------------------------------------------------------------------------

const POLL_JS = "window.__cbDone ? window.__cbResult : 'PENDING'";

export function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

/**
 * Run arbitrary JS in a Chrome tab matching the given domain.
 * Uses fire-and-poll: sets window.__cbResult / window.__cbDone, then polls.
 *
 * @param {string} injectJs - JS that sets window.__cbResult and window.__cbDone
 * @param {string} domain - Domain to match in Chrome tabs
 * @param {object} [opts]
 * @param {number} [opts.cdpPort=9222]
 * @param {number} [opts.timeoutMs=15000]
 * @returns {Promise<string>} The value of window.__cbResult
 */
export async function runJsInChrome(injectJs, domain, opts = {}) {
  const { cdpPort = 9222, timeoutMs = 15_000 } = opts;
  const maxPolls = Math.ceil(timeoutMs / 500);

  if (IS_MAC) {
    try {
      applescriptRunJs(injectJs, domain);
      for (let i = 0; i < maxPolls; i++) {
        await sleep(500);
        const result = applescriptRunJs(POLL_JS, domain);
        if (result !== "PENDING") return result;
      }
      throw new Error(`Timed out after ${timeoutMs}ms`);
    } catch (e) {
      if (!e.message.includes("AppleScript")) throw e;
      process.stderr.write("AppleScript failed, trying CDP fallback...\n");
    }
  }

  // CDP path
  const tab = await cdpFindTab(domain, cdpPort);
  const ws = await cdpWebSocket(tab.webSocketDebuggerUrl);
  try {
    await ws.evaluate(injectJs);
    for (let i = 0; i < maxPolls; i++) {
      await sleep(500);
      const resp = await ws.evaluate(POLL_JS);
      const value = resp?.result?.result?.value;
      if (value != null && value !== "PENDING") return value;
    }
    throw new Error(`Timed out after ${timeoutMs}ms`);
  } finally {
    ws.close();
  }
}

// ---------------------------------------------------------------------------
// Session auth handling
// ---------------------------------------------------------------------------

const isTTY = process.stderr.isTTY;
const _BOLD = isTTY ? "\x1b[1m" : "";
const _DIM = isTTY ? "\x1b[2m" : "";
const _YELLOW = isTTY ? "\x1b[33m" : "";
const _CYAN = isTTY ? "\x1b[36m" : "";
const _RESET = isTTY ? "\x1b[0m" : "";

function isSessionExpired(data) {
  return data && !data.success && (data.error === "session_expired" || data.silentSsoUrl || data.logoutUrl);
}

function buildLoginUrl(domain, propertyId) {
  const pid = propertyId || "";
  if (pid) return `https://${domain}/connect/${pid}#/dashboard`;
  return `https://${domain}`;
}

/**
 * Bring Chrome to the foreground so the user can watch automation happen.
 * No-op on Linux.
 */
export function activateChrome() {
  if (!IS_MAC) return;
  try {
    execSync(`osascript -e 'tell application "Google Chrome" to activate'`, {
      stdio: "ignore",
      timeout: 3000,
    });
  } catch { /* non-fatal */ }
}

export function openInChrome(url) {
  try {
    if (IS_MAC) {
      execSync(`open -a "Google Chrome" ${JSON.stringify(url)}`, { stdio: "ignore", timeout: 5000 });
    } else {
      execSync(`xdg-open ${JSON.stringify(url)}`, { stdio: "ignore", timeout: 5000 });
    }
    return true;
  } catch {
    return false;
  }
}

/**
 * Get the URL of the active (front) tab in Chrome without JavaScript injection.
 * macOS only — uses AppleScript to read Chrome's tab URL property directly.
 * Returns null on Linux or if Chrome isn't running.
 */
export function getActiveTabUrl() {
  if (!IS_MAC) return null;
  try {
    const script = 'tell application "Google Chrome" to return URL of active tab of front window';
    return execSync(`osascript -e '${script}'`, {
      encoding: "utf-8",
      timeout: 5000,
    }).trim();
  } catch {
    return null;
  }
}

/**
 * Run JavaScript in the active tab of the front Chrome window.
 * Unlike runJsInChrome (which matches by domain), this targets exactly
 * the tab the user is looking at — critical after focusChromeTab.
 * macOS only. Returns the string result or null.
 */
export function runJsInActiveTab(js) {
  if (!IS_MAC) return null;
  try {
    const escaped = js.replace(/\\/g, "\\\\").replace(/"/g, '\\"').replace(/\n/g, " ");
    const script = `
tell application "Google Chrome"
    tell active tab of front window
        return execute javascript "${escaped}"
    end tell
end tell`;
    return execSync(`osascript -e '${script.replace(/'/g, "'\"'\"'")}'`, {
      encoding: "utf-8",
      timeout: 10_000,
    }).trim();
  } catch {
    return null;
  }
}

/**
 * Find and focus an existing Chrome tab whose URL contains the given string.
 * macOS: uses AppleScript to activate the tab and bring its window to front.
 * Linux/CDP: searches /json endpoint for matching tab.
 * @returns {string|null} The tab's URL if found, or null.
 */
export function focusChromeTab(urlContains, opts = {}) {
  const { cdpPort = 9222 } = opts;
  if (IS_MAC) {
    try {
      const escaped = urlContains.replace(/"/g, '\\"');
      const script = `
tell application "Google Chrome"
    set wCount to count of windows
    repeat with wi from 1 to wCount
        set w to window wi
        set tCount to count of tabs of w
        repeat with ti from 1 to tCount
            if URL of tab ti of w contains "${escaped}" then
                set active tab index of w to ti
                set index of w to 1
                activate
                return URL of tab ti of w
            end if
        end repeat
    end repeat
    return "NOT_FOUND"
end tell`;
      const result = execSync(`osascript -e '${script.replace(/'/g, "'\"'\"'")}'`, {
        encoding: "utf-8",
        timeout: 5000,
      }).trim();
      return result === "NOT_FOUND" ? null : result;
    } catch {
      return null;
    }
  }

  // CDP fallback (Linux)
  try {
    const tabs = JSON.parse(
      execSync(`curl -s http://localhost:${cdpPort}/json`, {
        encoding: "utf-8",
        timeout: 3000,
      }),
    );
    const tab = tabs.find((t) => t.url?.includes(urlContains));
    if (tab) {
      execSync(
        `curl -s http://localhost:${cdpPort}/json/activate/${tab.id}`,
        { timeout: 3000 },
      );
      return tab.url;
    }
  } catch { /* CDP not available */ }
  return null;
}

export function openChromeTab(url) {
  if (IS_MAC) {
    const escaped = url.replace(/"/g, '\\"');
    const script = `tell application "Google Chrome" to open location "${escaped}"`;
    execSync(`osascript -e '${script.replace(/'/g, "'\"'\"'")}'`, {
      stdio: "ignore",
      timeout: 5000,
    });
  } else {
    execSync(`xdg-open ${JSON.stringify(url)}`, { stdio: "ignore", timeout: 5000 });
  }
}

function waitForEnter(message) {
  process.stderr.write(message);
  try {
    execSync('old=$(stty -g); stty sane; read -r; stty "$old"', {
      shell: "/bin/bash",
      stdio: ["inherit", "ignore", "ignore"],
      timeout: 300_000,
    });
  } catch {
    // timeout or interrupt — continue anyway
  }
}

async function promptReauth(domain, propertyId) {
  const url = buildLoginUrl(domain, propertyId);
  process.stderr.write(`\n${_YELLOW}${_BOLD}Session expired.${_RESET}\n`);
  process.stderr.write(`\n  Log in to staging ${_BOLD}in Chrome${_RESET}, then come back here.\n`);
  process.stderr.write(`  ${_CYAN}${url}${_RESET}\n\n`);
  openInChrome(url);
  process.stderr.write(`  ${_DIM}(opening in Chrome)${_RESET}\n\n`);
  waitForEnter(`  Press ${_BOLD}Enter${_RESET} when you're logged in... `);
  await sleep(2000);
  process.stderr.write(`\n  ${_DIM}Retrying...${_RESET}\n`);
}

async function promptOpenTab(domain, propertyId) {
  const url = buildLoginUrl(domain, propertyId);
  process.stderr.write(`\n${_YELLOW}${_BOLD}No Chrome tab found on ${domain}${_RESET}\n`);
  process.stderr.write(`\n  Opening a tab — log in if prompted.\n`);
  process.stderr.write(`  ${_CYAN}${url}${_RESET}\n\n`);
  openChromeTab(url);
  waitForEnter(`  Press ${_BOLD}Enter${_RESET} when the page has loaded... `);
  await sleep(2000);
}

/**
 * Execute an authenticated fetch() in a Chrome tab and return parsed JSON.
 * Detects session_expired responses and prompts the user to re-authenticate.
 *
 * @param {string} domain - Domain of the Chrome tab (e.g. "hotels.cloudbeds-stage.com")
 * @param {string} path - API path (e.g. "/connect/PayByLink/create")
 * @param {Record<string, string>} formFields - URL-encoded form fields
 * @param {object} [opts]
 * @param {string} [opts.propertyId] - Property ID (for building login URL)
 * @returns {Promise<object>} Parsed JSON response
 */
export async function fetchJson(domain, path, formFields, opts = {}) {
  const MAX_RETRIES = 3;
  const propertyId = formFields.property_id || opts.propertyId || "";

  for (let attempt = 0; attempt <= MAX_RETRIES; attempt++) {
    let data;
    try {
      data = await _fetchJsonOnce(domain, path, formFields, opts);
    } catch (e) {
      if (e.message.includes("No tab found") && process.stdin.isTTY && attempt < MAX_RETRIES) {
        await promptOpenTab(domain, propertyId);
        continue;
      }
      throw e;
    }

    if (isSessionExpired(data)) {
      const htmlHint = data.htmlTitle ? ` (server returned HTML page: "${data.htmlTitle}")` : "";
      if (attempt >= MAX_RETRIES) {
        throw new Error(`Session still expired after multiple login attempts.${htmlHint}`);
      }
      if (!process.stdin.isTTY) {
        throw new Error(
          `Session expired${htmlHint}. Log in at: ${buildLoginUrl(domain, propertyId)}`
        );
      }
      await promptReauth(domain, propertyId);
      continue;
    }

    return data;
  }
}

/**
 * Parse a raw API response body into JSON. Expired or unauthenticated browser
 * sessions come back as a full HTML page (the MFD login or error view) rather
 * than the JSON session_expired envelope — those are classified as session
 * expiry so fetchJson's re-auth retry loop handles them instead of crashing.
 *
 * @param {string} raw - Response body text from the in-browser fetch.
 * @returns {Record<string, any>} Parsed JSON, or a
 *   `{ success: false, error: "session_expired", htmlTitle }` sentinel when
 *   the body is an HTML page.
 * @throws {Error} When the body is neither JSON nor HTML.
 */
export function parseApiResponse(raw) {
  try {
    return JSON.parse(raw);
  } catch {
    if (/^\s*(<!doctype\b|<html\b)/i.test(raw)) {
      const title = raw.match(/<title>([^<]*)/i);
      return { success: false, error: "session_expired", htmlTitle: title ? title[1].trim() : "" };
    }
    throw new Error(`Non-JSON response: ${raw.slice(0, 300)}`);
  }
}

function _fetchJsonOnce(domain, path, formFields, opts = {}) {
  const bodyParts = Object.entries(formFields)
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`)
    .join("&");

  const js = `
window.__cbResult = null;
window.__cbDone = false;
fetch('${path}', {
  method: 'POST',
  headers: {'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'},
  body: '${bodyParts.replace(/'/g, "\\'")}'
})
.then(function(r) { return r.text(); })
.then(function(t) { window.__cbResult = t; window.__cbDone = true; })
.catch(function(e) { window.__cbResult = JSON.stringify({error: e.message}); window.__cbDone = true; });
'fired';`.trim();

  return runJsInChrome(js, domain, opts).then(parseApiResponse);
}
