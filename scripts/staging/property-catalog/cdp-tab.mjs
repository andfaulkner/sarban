/**
 * Minimal CDP client pinned to ONE page target for a whole run.
 *
 * Unlike ../shared/chrome-api.js (which re-resolves a tab by host substring on
 * every call — unsafe when multiple cloudbeds tabs are open), this binds a single
 * targetId + one persistent WebSocket and routes every Page.navigate /
 * Runtime.evaluate to that exact tab. WS framing is lifted from chrome-api.js.
 */
import { createConnection } from 'node:net';
import { request } from 'node:http';
import { randomBytes } from 'node:crypto';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function httpJson(method, port, path) {
  return new Promise((resolve, reject) => {
    const req = request({ host: '127.0.0.1', port, path, method, timeout: 8000 }, (res) => {
      let d = '';
      res.on('data', (c) => (d += c));
      res.on('end', () => { try { resolve(d ? JSON.parse(d) : {}); } catch { resolve({ raw: d }); } });
    });
    req.on('error', reject);
    req.on('timeout', () => req.destroy(new Error('CDP http timeout')));
    req.end();
  });
}

function connectWs(wsUrl) {
  return new Promise((resolve, reject) => {
    const url = new URL(wsUrl);
    const sock = createConnection({ host: url.hostname, port: Number(url.port) }, () => {
      const key = randomBytes(16).toString('base64');
      sock.write(
        `GET ${url.pathname} HTTP/1.1\r\nHost: ${url.hostname}:${url.port}\r\n` +
        `Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: ${key}\r\nSec-WebSocket-Version: 13\r\n\r\n`,
      );
    });

    let headerBuf = Buffer.alloc(0);
    let done = false;
    let recvBuf = Buffer.alloc(0);
    let msgId = 0;
    const pending = new Map();
    const listeners = new Map(); // method -> Set(cb)

    function wsSend(text) {
      const payload = Buffer.from(text, 'utf-8');
      const frame = [0x81];
      const mask = randomBytes(4);
      if (payload.length < 126) frame.push(0x80 | payload.length);
      else if (payload.length < 65536) frame.push(0x80 | 126, (payload.length >> 8) & 0xff, payload.length & 0xff);
      else { frame.push(0x80 | 127); const b = Buffer.alloc(8); b.writeBigUInt64BE(BigInt(payload.length)); frame.push(...b); }
      frame.push(...mask);
      for (let i = 0; i < payload.length; i++) frame.push(payload[i] ^ mask[i % 4]);
      sock.write(Buffer.from(frame));
    }
    function wsRecv(buf) {
      if (buf.length < 2) return { data: null, consumed: 0 };
      let len = buf[1] & 0x7f, off = 2;
      if (len === 126) { if (buf.length < 4) return { data: null, consumed: 0 }; len = buf.readUInt16BE(2); off = 4; }
      else if (len === 127) { if (buf.length < 10) return { data: null, consumed: 0 }; len = Number(buf.readBigUInt64BE(2)); off = 10; }
      if (buf.length < off + len) return { data: null, consumed: 0 };
      return { data: buf.subarray(off, off + len).toString('utf-8'), consumed: off + len };
    }
    function pump() {
      while (recvBuf.length >= 2) {
        const { data, consumed } = wsRecv(recvBuf);
        if (data === null) break;
        recvBuf = recvBuf.subarray(consumed);
        let msg; try { msg = JSON.parse(data); } catch { continue; }
        if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
        else if (msg.method && listeners.has(msg.method)) for (const cb of listeners.get(msg.method)) cb(msg.params);
      }
    }

    sock.on('data', (chunk) => {
      if (!done) {
        headerBuf = Buffer.concat([headerBuf, chunk]);
        const idx = headerBuf.indexOf('\r\n\r\n');
        if (idx === -1) return;
        if (!headerBuf.subarray(0, idx).toString().includes('101')) { sock.destroy(); return reject(new Error('WS handshake failed')); }
        done = true;
        recvBuf = headerBuf.subarray(idx + 4);
        resolve({
          send(method, params = {}) {
            return new Promise((res, rej) => {
              const id = ++msgId;
              pending.set(id, (m) => (m.error ? rej(new Error(`${method}: ${m.error.message}`)) : res(m.result)));
              wsSend(JSON.stringify({ id, method, params }));
              setTimeout(() => { if (pending.has(id)) { pending.delete(id); rej(new Error(`${method} timeout`)); } }, 30_000);
            });
          },
          on(method, cb) { if (!listeners.has(method)) listeners.set(method, new Set()); listeners.get(method).add(cb); return () => listeners.get(method)?.delete(cb); },
          close() { try { sock.destroy(); } catch {} },
        });
        pump();
        return;
      }
      recvBuf = Buffer.concat([recvBuf, chunk]);
      pump();
    });
    sock.on('error', reject);
    sock.on('timeout', () => reject(new Error('WS socket timeout')));
  });
}

export async function pinTab({ port = 9242 } = {}) {
  // create a fresh dedicated tab (PUT, fallback GET)
  let target;
  try { target = await httpJson('PUT', port, '/json/new?about:blank'); } catch { /* */ }
  if (!target?.webSocketDebuggerUrl) target = await httpJson('GET', port, '/json/new?about:blank').catch(() => null);
  if (!target?.webSocketDebuggerUrl) throw new Error('could not create CDP tab on port ' + port);

  const ws = await connectWs(target.webSocketDebuggerUrl);
  await ws.send('Page.enable');
  await ws.send('Runtime.enable');

  async function rawEval(expression, awaitPromise = false) {
    const r = await ws.send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text || 'eval exception');
    return r.result?.value;
  }

  return {
    targetId: target.id,
    async navigate(url, { waitLoadMs = 9000 } = {}) {
      const loaded = new Promise((res) => {
        const off = ws.on('Page.loadEventFired', () => { off(); res(true); });
        setTimeout(() => { off(); res(false); }, waitLoadMs);
      });
      await ws.send('Page.navigate', { url });
      await loaded;
    },
    eval: rawEval,
    /** in-page POST form fetch -> parsed JSON (throws on non-JSON/HTML) */
    async fetchJson(path, formFields) {
      const body = Object.entries(formFields).map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join('&');
      const expr = `fetch(${JSON.stringify(path)},{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded',Accept:'application/json'},body:${JSON.stringify(body)}}).then(function(r){return r.text();})`;
      const text = await rawEval(expr, true);
      try { return JSON.parse(text); } catch { throw new Error(`non-json: ${String(text).slice(0, 120)}`); }
    },
    /** in-page GET fetch -> parsed JSON (throws on non-JSON) */
    async getJson(path) {
      const expr = `fetch(${JSON.stringify(path)},{headers:{Accept:'application/json'}}).then(function(r){return r.text();})`;
      const text = await rawEval(expr, true);
      try { return JSON.parse(text); } catch { throw new Error(`non-json: ${String(text).slice(0, 120)}`); }
    },
    async waitReady({ timeoutMs = 35_000 } = {}) {
      // Gate on the legacy app actually being up: window.mfd.BET + mfd.isAppInitialized.
      // (readyState=complete fires BEFORE the legacy bundle attaches window.mfd — reading
      // then yields a false "undefined".)
      const deadline = Date.now() + timeoutMs;
      let last = {};
      while (Date.now() < deadline) {
        try {
          last = await rawEval(`(function(){var m=window.mfd;return {
            mfd: typeof m, betOk: !!(m&&m.BET), appInit: !!(m&&m.isAppInitialized),
            ldOk: Object.keys(localStorage).some(function(k){return k.indexOf('ld:')===0;}),
            ready: document.readyState };})()`);
          if (last && last.betOk && last.appInit) return { ok: true, ...last };
        } catch { /* mid-navigation */ }
        await sleep(1500);
      }
      return { ok: false, ...last };
    },
    close() { ws.close(); },
  };
}
