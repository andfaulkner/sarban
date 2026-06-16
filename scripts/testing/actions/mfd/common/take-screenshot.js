/**
 * Take a screenshot of the current Chrome page and save it.
 *
 * macOS: Uses screencapture (captures the Chrome window).
 * Linux/CDP: Uses CDP Page.captureScreenshot.
 *
 * Usage (imported):
 *   import { takeScreenshot } from "./common/take-screenshot.js";
 *   const path = await takeScreenshot({ name: "dashboard-loaded", reportDir });
 */

import { execSync } from "node:child_process";
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { platform } from "node:os";

const IS_MAC = platform() === "darwin";

/**
 * @param {object} opts
 * @param {string} [opts.name="screenshot"] - Base name for the file
 * @param {string} [opts.reportDir] - Directory to save in (default: .test-reports/latest/)
 * @param {number} [opts.cdpPort=9222] - CDP port for Linux
 * @returns {Promise<string>} Path to the saved screenshot
 */
export async function takeScreenshot(opts = {}) {
  const { name = "screenshot", reportDir, cdpPort = 9222 } = opts;

  const dir = reportDir || getDefaultReportDir();
  if (!existsSync(dir)) mkdirSync(dir, { recursive: true });

  const timestamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
  const filename = `${name}-${timestamp}.png`;
  const filepath = join(dir, filename);

  if (IS_MAC) {
    await captureChromeMac(filepath);
  } else {
    await captureChromeCdp(filepath, cdpPort);
  }

  return filepath;
}

function getDefaultReportDir() {
  const __dir = dirname(fileURLToPath(import.meta.url));
  const workspaceRoot = join(__dir, "..", "..", "..", "..", "..");
  const now = new Date();
  const dateStr = now.toISOString().slice(0, 10);
  const timeStr = now.toISOString().slice(11, 19).replace(/:/g, "");
  return join(workspaceRoot, ".test-reports", `${dateStr}-${timeStr}-manual`);
}

async function captureChromeMac(filepath) {
  try {
    const script = `
tell application "Google Chrome"
    set winId to id of front window
end tell
do shell script "screencapture -l " & winId & " " & quoted form of "${filepath.replace(/"/g, '\\"')}"`;
    execSync(`osascript -e '${script.replace(/'/g, "'\"'\"'")}'`, { timeout: 10_000 });
  } catch {
    execSync(`screencapture -x "${filepath}"`, { timeout: 10_000 });
  }
}

async function captureChromeCdp(filepath, port) {
  const { get } = await import("node:http");

  const tabs = await new Promise((resolve, reject) => {
    get(`http://localhost:${port}/json`, { timeout: 5000 }, (res) => {
      let data = "";
      res.on("data", (chunk) => (data += chunk));
      res.on("end", () => resolve(JSON.parse(data)));
    }).on("error", reject);
  });

  const tab = tabs.find((t) => t.type === "page" && t.url && !t.url.startsWith("chrome"));
  if (!tab || !tab.webSocketDebuggerUrl) {
    throw new Error("No suitable Chrome tab found for screenshot via CDP");
  }

  const { createConnection } = await import("node:net");
  const { randomBytes } = await import("node:crypto");

  const ws = await new Promise((resolve, reject) => {
    const url = new URL(tab.webSocketDebuggerUrl);
    const sock = createConnection({ host: url.hostname, port: Number(url.port) }, () => {
      const key = randomBytes(16).toString("base64");
      sock.write(
        `GET ${url.pathname} HTTP/1.1\r\nHost: ${url.hostname}:${url.port}\r\n` +
        `Upgrade: websocket\r\nConnection: Upgrade\r\n` +
        `Sec-WebSocket-Key: ${key}\r\nSec-WebSocket-Version: 13\r\n\r\n`
      );
    });

    let buf = Buffer.alloc(0);
    let done = false;

    sock.on("data", (chunk) => {
      buf = Buffer.concat([buf, chunk]);
      if (!done) {
        const idx = buf.indexOf("\r\n\r\n");
        if (idx !== -1) {
          done = true;
          resolve({ sock, buf: buf.subarray(idx + 4) });
        }
      }
    });

    sock.on("error", reject);
  });

  const sendWsFrame = (data) => {
    const payload = Buffer.from(data, "utf-8");
    const frame = [0x81];
    const maskKey = randomBytes(4);
    if (payload.length < 126) {
      frame.push(0x80 | payload.length);
    } else {
      frame.push(0x80 | 126, (payload.length >> 8) & 0xff, payload.length & 0xff);
    }
    frame.push(...maskKey);
    for (let i = 0; i < payload.length; i++) {
      frame.push(payload[i] ^ maskKey[i % 4]);
    }
    ws.sock.write(Buffer.from(frame));
  };

  const response = await new Promise((resolve) => {
    let recvBuf = ws.buf;
    const onData = (chunk) => {
      recvBuf = Buffer.concat([recvBuf, chunk]);
      if (recvBuf.length < 2) return;
      let len = recvBuf[1] & 0x7f;
      let offset = 2;
      if (len === 126) { len = recvBuf.readUInt16BE(2); offset = 4; }
      else if (len === 127) { len = Number(recvBuf.readBigUInt64BE(2)); offset = 10; }
      if (recvBuf.length >= offset + len) {
        ws.sock.removeListener("data", onData);
        resolve(JSON.parse(recvBuf.subarray(offset, offset + len).toString("utf-8")));
      }
    };
    ws.sock.on("data", onData);
    sendWsFrame(JSON.stringify({
      id: 1,
      method: "Page.captureScreenshot",
      params: { format: "png" },
    }));
  });

  ws.sock.destroy();

  if (response.result?.data) {
    writeFileSync(filepath, Buffer.from(response.result.data, "base64"));
  } else {
    throw new Error("CDP screenshot failed: " + JSON.stringify(response.error || {}));
  }
}
