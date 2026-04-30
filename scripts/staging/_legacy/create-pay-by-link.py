#!/usr/bin/env python3
"""
Create a Pay By Link on a Cloudbeds staging property via the REST API.

Executes the API call through your Chrome browser session so authentication
is automatic. Works on macOS (AppleScript) and Linux (Chrome DevTools Protocol).

Usage:
    ./scripts/create-pay-by-link.py --property-id <id> --reservation-room-id <id> --amount <n> --email <email>

Required:
    --property-id ID           Property ID (e.g. 177070)
    --reservation-room-id ID   Reservation room ID (the booking room)
    --amount NUMBER            Amount in property currency
    --email EMAIL              Guest email address

Optional:
    --domain DOMAIN            Base domain (default: hotels.cloudbeds-stage.com)
    --expires-after DAYS       Days until expiry, 0-30 (default: 5)
    --description TEXT         Private note (default: empty)
    --auth-payment             Use auth (hold) instead of charge
    --folio-id ID              Folio ID (default: 0)
    --inventory-type TYPE      reservation_room | reservation | group_profile |
                               house_account | accounts_receivable_ledger
                               (default: reservation_room)

Platform setup:
    macOS:  Chrome > View > Developer > Allow JavaScript from Apple Events
    Linux:  Start Chrome with --remote-debugging-port=9222

Examples:
    ./scripts/create-pay-by-link.py \\
        --property-id 177070 \\
        --reservation-room-id 39191110 \\
        --amount 50 \\
        --email guest@example.com

    ./scripts/create-pay-by-link.py \\
        --property-id 177070 \\
        --reservation-room-id 39191110 \\
        --amount 200 \\
        --email guest@example.com \\
        --auth-payment \\
        --expires-after 10 \\
        --description "Damage deposit hold"
"""

import argparse
import hashlib
import http.client
import json
import os
import platform
import struct
import subprocess
import sys
import time
import urllib.parse
import urllib.request


def build_fetch_js(args: argparse.Namespace) -> str:
    payment = json.dumps({
        "paid": args.amount,
        "expiresAfter": args.expires_after,
        "email": args.email,
        "description": args.description,
        "authPayment": args.auth_payment,
        "folioId": args.folio_id,
        "inventoryObjectType": {
            "type": args.inventory_type,
            "id": str(args.reservation_room_id),
        },
    })
    inventory_object = json.dumps({
        "type": args.inventory_type,
        "id": str(args.reservation_room_id),
    })
    encoded_payment = urllib.parse.quote(payment)
    encoded_inv = urllib.parse.quote(inventory_object)
    body = f"property_id={args.property_id}&payment={encoded_payment}&inventory_object={encoded_inv}"

    return f"""
window.__pblResult = null;
window.__pblDone = false;
fetch('/connect/PayByLink/create', {{
    method: 'POST',
    headers: {{'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'}},
    body: '{body}'
}})
.then(function(r) {{ return r.text(); }})
.then(function(t) {{ window.__pblResult = t; window.__pblDone = true; }})
.catch(function(e) {{ window.__pblResult = JSON.stringify({{error: e.message}}); window.__pblDone = true; }});
'fired';
""".strip()


POLL_JS = "window.__pblDone ? window.__pblResult : 'PENDING'"


# ---------------------------------------------------------------------------
# macOS: AppleScript
# ---------------------------------------------------------------------------

def applescript_run_js(js: str, domain: str) -> str:
    js_escaped = js.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    script = f'''
tell application "Google Chrome"
    repeat with w in windows
        repeat with t in tabs of w
            if URL of t contains "{domain}" then
                tell t
                    return execute javascript "{js_escaped}"
                end tell
            end if
        end repeat
    end repeat
    return "ERROR:No tab found on {domain}. Open staging in Chrome first."
end tell
'''
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True, text=True, timeout=15,
    )
    output = result.stdout.strip()
    if result.returncode != 0:
        raise RuntimeError(f"AppleScript failed: {result.stderr.strip()}")
    if output.startswith("ERROR:"):
        raise RuntimeError(output[6:])
    return output


def execute_via_applescript(args: argparse.Namespace) -> str:
    inject_js = build_fetch_js(args)
    applescript_run_js(inject_js, args.domain)

    for _ in range(20):
        time.sleep(0.5)
        result = applescript_run_js(POLL_JS, args.domain)
        if result != "PENDING":
            return result

    raise RuntimeError("Timed out waiting for response (10s)")


# ---------------------------------------------------------------------------
# Cross-platform: Chrome DevTools Protocol
# ---------------------------------------------------------------------------

def cdp_find_tab(domain: str, port: int = 9222) -> dict:
    """Find a Chrome tab matching the domain via CDP HTTP API."""
    conn = http.client.HTTPConnection("localhost", port, timeout=5)
    conn.request("GET", "/json")
    resp = conn.getresponse()
    if resp.status != 200:
        raise RuntimeError(f"CDP returned HTTP {resp.status}")
    tabs = json.loads(resp.read().decode())
    conn.close()

    for tab in tabs:
        if domain in tab.get("url", ""):
            return tab

    raise RuntimeError(
        f"No Chrome tab found on {domain}.\n"
        f"Make sure Chrome is open with a tab on {domain} and was started with:\n"
        f"  google-chrome --remote-debugging-port={port}"
    )


def cdp_ws_send_js(ws_url: str, js: str) -> str:
    """Evaluate JS in a Chrome tab via the CDP WebSocket using raw sockets."""
    import socket
    import ssl

    parsed = urllib.parse.urlparse(ws_url)
    host = parsed.hostname
    port = parsed.port or 80

    sock = socket.create_connection((host, port), timeout=10)

    # WebSocket handshake
    key = "dGhlIHNhbXBsZSBub25jZQ=="
    path = parsed.path
    handshake = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: {host}:{port}\r\n"
        f"Upgrade: websocket\r\n"
        f"Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        f"Sec-WebSocket-Version: 13\r\n"
        f"\r\n"
    )
    sock.sendall(handshake.encode())

    # Read handshake response
    response = b""
    while b"\r\n\r\n" not in response:
        response += sock.recv(4096)

    if b"101" not in response.split(b"\r\n")[0]:
        sock.close()
        raise RuntimeError(f"WebSocket handshake failed: {response[:200].decode()}")

    def ws_send(data: str):
        payload = data.encode("utf-8")
        frame = bytearray()
        frame.append(0x81)  # text frame, FIN
        mask_key = os.urandom(4)
        length = len(payload)
        if length < 126:
            frame.append(0x80 | length)  # masked
        elif length < 65536:
            frame.append(0x80 | 126)
            frame.extend(struct.pack(">H", length))
        else:
            frame.append(0x80 | 127)
            frame.extend(struct.pack(">Q", length))
        frame.extend(mask_key)
        masked = bytearray(b ^ mask_key[i % 4] for i, b in enumerate(payload))
        frame.extend(masked)
        sock.sendall(bytes(frame))

    def ws_recv() -> str:
        header = sock.recv(2)
        if len(header) < 2:
            raise RuntimeError("WebSocket connection closed")
        length = header[1] & 0x7F
        if length == 126:
            length = struct.unpack(">H", sock.recv(2))[0]
        elif length == 127:
            length = struct.unpack(">Q", sock.recv(8))[0]

        data = b""
        while len(data) < length:
            chunk = sock.recv(length - len(data))
            if not chunk:
                break
            data += chunk
        return data.decode("utf-8")

    msg_id = 1

    def evaluate(expression: str) -> dict:
        nonlocal msg_id
        cmd = json.dumps({
            "id": msg_id,
            "method": "Runtime.evaluate",
            "params": {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": False,
            },
        })
        msg_id += 1
        ws_send(cmd)

        while True:
            raw = ws_recv()
            msg = json.loads(raw)
            if msg.get("id") == msg_id - 1:
                return msg

    try:
        # Inject the fetch
        evaluate(js)

        # Poll for result
        for _ in range(20):
            time.sleep(0.5)
            resp = evaluate(POLL_JS)
            value = resp.get("result", {}).get("result", {}).get("value")
            if value is not None and value != "PENDING":
                return value

        raise RuntimeError("Timed out waiting for response (10s)")
    finally:
        sock.close()


def execute_via_cdp(args: argparse.Namespace, port: int = 9222) -> str:
    tab = cdp_find_tab(args.domain, port)
    ws_url = tab.get("webSocketDebuggerUrl")
    if not ws_url:
        raise RuntimeError("Tab has no webSocketDebuggerUrl — is another debugger attached?")

    inject_js = build_fetch_js(args)
    return cdp_ws_send_js(ws_url, inject_js)


# ---------------------------------------------------------------------------
# Display
# ---------------------------------------------------------------------------

def display_result(raw: str):
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        print(f"Unexpected response: {raw[:500]}", file=sys.stderr)
        sys.exit(1)

    if "error" in data:
        print(f"Error: {data['error']}", file=sys.stderr)
        sys.exit(1)

    if not data.get("success"):
        print("API returned success=false:", file=sys.stderr)
        print(json.dumps(data, indent=2), file=sys.stderr)
        sys.exit(1)

    d = data["data"]
    print("Pay By Link created successfully!")
    print(f"  ID:       {d['id']}")
    print(f"  URL:      {d['url']}")
    print(f"  Amount:   {d['amount']} {d['currency']}")
    print(f"  Capture:  {d['captureMethod']}")
    print(f"  Expires:  {d.get('expiresAt') or 'never'}")
    print(f"  Created:  {d['createdAt']}")
    if d.get("notes"):
        print(f"  Notes:    {d['notes']}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Create a Pay By Link on a Cloudbeds staging property.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--property-id", required=True, help="Property ID")
    parser.add_argument("--reservation-room-id", required=True, help="Reservation room ID")
    parser.add_argument("--amount", required=True, type=float, help="Amount in property currency")
    parser.add_argument("--email", required=True, help="Guest email address")
    parser.add_argument("--domain", default="hotels.cloudbeds-stage.com", help="Base domain")
    parser.add_argument("--expires-after", type=int, default=5, help="Days until expiry (0-30)")
    parser.add_argument("--description", default="", help="Private note")
    parser.add_argument("--auth-payment", action="store_true", help="Auth (hold) instead of charge")
    parser.add_argument("--folio-id", type=int, default=0, help="Folio ID")
    parser.add_argument("--inventory-type", default="reservation_room",
                        choices=["reservation_room", "reservation", "group_profile",
                                 "house_account", "accounts_receivable_ledger"],
                        help="Inventory object type")
    parser.add_argument("--cdp-port", type=int, default=9222,
                        help="Chrome DevTools Protocol port (Linux/cross-platform)")

    args = parser.parse_args()
    is_mac = platform.system() == "Darwin"

    print("Sending request via Chrome...", file=sys.stderr)

    if is_mac:
        try:
            result = execute_via_applescript(args)
            display_result(result)
            return
        except RuntimeError as e:
            print(f"AppleScript method failed: {e}", file=sys.stderr)
            print("Trying Chrome DevTools Protocol fallback...", file=sys.stderr)

    try:
        result = execute_via_cdp(args, port=args.cdp_port)
        display_result(result)
    except (ConnectionRefusedError, OSError):
        print(
            "Could not connect to Chrome DevTools Protocol.\n"
            "Start Chrome with: google-chrome --remote-debugging-port=9222\n"
            "(or on macOS, enable View > Developer > Allow JavaScript from Apple Events)",
            file=sys.stderr,
        )
        sys.exit(1)
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
