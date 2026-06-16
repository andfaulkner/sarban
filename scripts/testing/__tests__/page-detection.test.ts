import { describe, it, expect, vi } from "vitest";
import { createContext, runInNewContext } from "node:vm";

/**
 * Unit tests for page-detection.js snippet logic.
 *
 * The snippets are compact JS designed to run in a browser context.
 * We evaluate them using Node's vm module with mock DOM objects.
 */

// Mock the chrome-api dependency so we can import the module
vi.mock("../../staging/shared/chrome-api.js", () => ({
  runJsInChrome: vi.fn(),
  runJsInActiveTab: vi.fn(),
  sleep: vi.fn(),
}));

const { snippets } = await import("../page-detection.js");

function createMockWindow(url: string) {
  return {
    location: { href: url, hash: "" },
    mfdCommon: undefined,
    __beErrors: undefined as string[] | undefined,
  };
}

function createMockDocument(html: string, title: string) {
  return {
    title,
    cookie: "",
    body: {
      innerHTML: html,
      textContent: html.replace(/<[^>]*>/g, ""),
    },
    querySelector(selector: string): MockEl | null {
      return queryMock(html, selector);
    },
    querySelectorAll(selector: string): { length: number; forEach: (cb: (el: MockEl) => void) => void } {
      const found = queryAllMock(html, selector);
      return { length: found.length, forEach: (cb) => found.forEach(cb) };
    },
  };
}

interface MockEl {
  textContent: string;
  src: string;
  name: string;
  children: { length: number };
}

function makeMockEl(content: string, attrs: string): MockEl {
  const srcMatch = attrs.match(/src="([^"]+)"/);
  const nameMatch = attrs.match(/name="([^"]+)"/);
  return {
    textContent: content.replace(/<[^>]*>/g, ""),
    src: srcMatch?.[1] || "",
    name: nameMatch?.[1] || "",
    children: { length: 1 },
  };
}

function queryMock(html: string, selector: string): MockEl | null {
  for (const part of selector.split(",")) {
    const s = part.trim();
    const found = matchSelector(html, s);
    if (found) return found;
  }
  return null;
}

function queryAllMock(html: string, selector: string): MockEl[] {
  const results: MockEl[] = [];
  for (const part of selector.split(",")) {
    const found = matchSelector(html, part.trim());
    if (found) results.push(found);
  }
  return results;
}

function matchSelector(html: string, sel: string): MockEl | null {
  // role="X" — [role=X] or [role="X"]
  const roleMatch = sel.match(/\[role[=]"?([^"\]]+)"?\]/);
  if (roleMatch) {
    const regex = new RegExp(`<\\w+[^>]*role="${roleMatch[1]}"[^>]*>([\\s\\S]*?)</`, "i");
    const m = html.match(regex);
    if (m) return makeMockEl(m[1], m[0]);
  }

  // [attr*=value] or [attr*="value"] — generic attribute-contains matcher
  // Handles: [class*=X], [class*="X"], [id*=X], [style*="X"], [data-testid*=X]
  const attrContains = sel.match(/^(?:(\w+))?\[(\w[\w-]*)\*=\\?"?([^"\]\\]+)\\?"?\]$/);
  if (attrContains) {
    const [, tag, attr, needle] = attrContains;
    const tagPat = tag || "\\w+";
    const regex = new RegExp(`<${tagPat}[^>]*${attr}="[^"]*${escapeRegex(needle)}[^"]*"[^>]*>([\\s\\S]*?)<`, "i");
    const m = html.match(regex);
    if (m) return makeMockEl(m[1], m[0]);
    // Also check if needle appears in the tag content as the attr value itself
    if (html.includes(needle)) {
      const regex2 = new RegExp(`<${tagPat}[^>]*${attr}="[^"]*${escapeRegex(needle)}[^"]*"[^>]*/?>`, "i");
      const m2 = html.match(regex2);
      if (m2) return makeMockEl("", m2[0]);
    }
    return null;
  }

  // [data-testid="X"] or [data-testid='X']
  const testid = sel.match(/\[data-testid[=]['"]([^'"]+)['"]\]/);
  if (testid) {
    const regex = new RegExp(`<\\w+[^>]*data-testid="${escapeRegex(testid[1])}"[^>]*>([\\s\\S]*?)</`, "i");
    const m = html.match(regex);
    if (m) return makeMockEl(m[1], m[0]);
  }

  // #id — anywhere in selector
  const idMatch = sel.match(/#([\w-]+)/);
  if (idMatch) {
    const regex = new RegExp(`<\\w+[^>]*id="${escapeRegex(idMatch[1])}"[^>]*>([\\s\\S]*?)</`, "i");
    const m = html.match(regex);
    if (m) return makeMockEl(m[1], m[0]);
  }

  // tag.class
  const tagClass = sel.match(/^(\w+)\.([\w-]+)$/);
  if (tagClass) {
    const regex = new RegExp(`<${tagClass[1]}[^>]*class="[^"]*${escapeRegex(tagClass[2])}[^"]*"[^>]*>([\\s\\S]*?)</${tagClass[1]}>`, "i");
    const m = html.match(regex);
    if (m) return makeMockEl(m[1], m[0]);
  }

  // tag[attr=value] — e.g., input[type=date]
  const tagAttrEq = sel.match(/^(\w+)\[(\w+)=([^\]]+)\]$/);
  if (tagAttrEq) {
    const [, tag, attr, val] = tagAttrEq;
    const cleanVal = val.replace(/['"]/g, "");
    const regex = new RegExp(`<${tag}[^>]*${attr}="${escapeRegex(cleanVal)}"[^>]*/?>`, "i");
    const m = html.match(regex);
    if (m) return makeMockEl("", m[0]);
  }

  // iframe[src*="X"] or iframe[name*="X"] — with possible escaped quotes
  const iframeAttr = sel.match(/iframe\[(\w+)\*=\\?"?([^"\]\\]+)\\?"?\]/);
  if (iframeAttr) {
    const [, attr, needle] = iframeAttr;
    const regex = new RegExp(`<iframe[^>]*${attr}="[^"]*${escapeRegex(needle)}[^"]*"[^>]*/?>`, "i");
    const m = html.match(regex);
    if (m) return makeMockEl("", m[0]);
  }

  // Plain tag name — e.g., "form", "nav"
  if (/^[a-z]+$/i.test(sel)) {
    const regex = new RegExp(`<${sel}[^>]*>([\\s\\S]*?)</${sel}>`, "i");
    const m = html.match(regex);
    if (m) return makeMockEl(m[1], m[0]);
    // self-closing
    const m2 = html.match(new RegExp(`<${sel}[^>]*/?>`, "i"));
    if (m2) return makeMockEl("", m2[0]);
  }

  return null;
}

function escapeRegex(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function evalSnippet(snippet: string, mockEnv: { url?: string; html?: string; title?: string }) {
  const url = mockEnv.url || "https://hotels.cloudbeds-stage.com/connect/177070#/dashboard";
  const html = mockEnv.html || "";
  const title = mockEnv.title || "";

  const mockWindow = createMockWindow(url);
  const mockDocument = createMockDocument(html, title);

  const ctx = {
    window: mockWindow,
    document: mockDocument,
    JSON,
    Array,
  };

  const result = runInNewContext(snippet, ctx, { timeout: 5000 });
  return JSON.parse(result);
}

// ── MFD Tests ─────────────────────────────────────────────────────────────

describe("MFD page detection snippet", () => {
  it("detects AUTH_REQUIRED when on signin page", () => {
    const result = evalSnippet(snippets.mfd, {
      url: "https://signin.cloudbeds-stage.com/auth/login?redirect=xxx",
      html: "<div>Login form</div>",
      title: "Sign In",
    });
    expect(result.state).toBe("AUTH_REQUIRED");
  });

  it("detects AUTH_REQUIRED when on auth.cloudbeds", () => {
    const result = evalSnippet(snippets.mfd, {
      url: "https://auth.cloudbeds-stage.com/authorize?client_id=xxx",
      html: "<div>Authorize</div>",
      title: "Authorize",
    });
    expect(result.state).toBe("AUTH_REQUIRED");
  });

  it("detects ERROR for service down overlay", () => {
    const result = evalSnippet(snippets.mfd, {
      url: "https://hotels.cloudbeds-stage.com/connect/177070#/dashboard",
      html: '<div style="z-index: 999999999; position: fixed;">Service Unavailable</div>',
      title: "MyFrontDesk",
    });
    expect(result.state).toBe("ERROR");
    expect(result.details.error).toBe("service_down");
  });

  it("detects ERROR for error modal", () => {
    const result = evalSnippet(snippets.mfd, {
      url: "https://hotels.cloudbeds-stage.com/connect/177070#/dashboard",
      html: '<div role="alertdialog">An error occurred. Please try again.</div>',
      title: "MyFrontDesk",
    });
    expect(result.state).toBe("ERROR");
    expect(result.details.error).toBe("error_modal");
  });

  it("detects LOADING when progressbar is present", () => {
    const result = evalSnippet(snippets.mfd, {
      url: "https://hotels.cloudbeds-stage.com/connect/177070#/dashboard",
      html: '<div role="progressbar" style="width: 50%"></div><div id="root"><div></div></div>',
      title: "Loading ...",
    });
    expect(result.state).toBe("LOADING");
  });

  it("detects LOADED when navbar is present", () => {
    const result = evalSnippet(snippets.mfd, {
      url: "https://hotels.cloudbeds-stage.com/connect/177070#/dashboard",
      html: '<nav class="navbar-desktop">Dashboard</nav><div id="root"><div class="app"></div></div>',
      title: "Dashboard - MyFrontDesk",
    });
    expect(result.state).toBe("LOADED");
    expect(result.details.hasNav).toBe(true);
  });

  it("detects LOADED via sidebar testid", () => {
    const result = evalSnippet(snippets.mfd, {
      url: "https://hotels.cloudbeds-stage.com/connect/177070#/reservations",
      html: '<nav data-testid="sidebar">Nav</nav><div id="root"><div class="app">Content</div></div>',
      title: "Reservations - MyFrontDesk",
    });
    expect(result.state).toBe("LOADED");
  });

  it("detects BLANK when DOM is essentially empty", () => {
    const result = evalSnippet(snippets.mfd, {
      url: "https://hotels.cloudbeds-stage.com/connect/177070#/dashboard",
      html: "<div></div>",
      title: "Loading ...",
    });
    expect(result.state).toBe("BLANK");
  });
});

// ── Booking Engine Tests ──────────────────────────────────────────────────

describe("Booking Engine page detection snippet", () => {
  it("detects LOADED when date picker and booking widget are present", () => {
    const result = evalSnippet(snippets.bookingEngine, {
      url: "https://booking.cloudbeds-stage.com/property/12345",
      html: '<div id="hbe-widget"><input class="DatePicker" type="date"><div class="RoomType">Rooms</div></div>',
      title: "Booking Engine",
    });
    expect(result.state).toBe("LOADED");
  });

  it("detects LOADING when widget exists but no date picker/room selector", () => {
    const result = evalSnippet(snippets.bookingEngine, {
      url: "https://booking.cloudbeds-stage.com/property/12345",
      html: '<div id="hbe-widget"><div class="spinner">Loading...</div></div>',
      title: "Booking Engine",
    });
    expect(result.state).toBe("LOADING");
  });

  it("detects BLANK when page is empty", () => {
    const result = evalSnippet(snippets.bookingEngine, {
      url: "https://booking.cloudbeds-stage.com/property/12345",
      html: "",
      title: "",
    });
    expect(result.state).toBe("BLANK");
  });
});

// ── PBL Tests ─────────────────────────────────────────────────────────────

describe("PBL page detection snippet", () => {
  it("detects LOADED when Stripe iframe and payment form exist", () => {
    const result = evalSnippet(snippets.pbl, {
      url: "https://pay.cloudbeds-stage.com/link/abc123",
      html: '<form class="PaymentForm"><div>Pay $100</div></form><iframe src="https://js.stripe.com/v3/elements" name="__privateStripeFrame001"></iframe>',
      title: "Pay By Link",
    });
    expect(result.state).toBe("LOADED");
  });

  it("detects LOADING when payment form exists but no Stripe iframe", () => {
    const result = evalSnippet(snippets.pbl, {
      url: "https://pay.cloudbeds-stage.com/link/abc123",
      html: '<form class="PaymentForm"><div class="spinner">Loading Stripe...</div></form>',
      title: "Pay By Link",
    });
    expect(result.state).toBe("LOADING");
  });

  it("detects ERROR for expired links", () => {
    const result = evalSnippet(snippets.pbl, {
      url: "https://pay.cloudbeds-stage.com/link/abc123",
      html: "<div>This payment link has expired</div>",
      title: "Pay By Link",
    });
    expect(result.state).toBe("ERROR");
    expect(result.details.error).toBe("link_invalid");
  });

  it("detects ERROR for error message elements", () => {
    const result = evalSnippet(snippets.pbl, {
      url: "https://pay.cloudbeds-stage.com/link/abc123",
      html: '<div class="ErrorMessage">Payment processing failed</div>',
      title: "Pay By Link",
    });
    expect(result.state).toBe("ERROR");
    expect(result.details.error).toBe("payment_error");
  });

  it("detects BLANK when page is empty", () => {
    const result = evalSnippet(snippets.pbl, {
      url: "https://pay.cloudbeds-stage.com/link/abc123",
      html: "",
      title: "",
    });
    expect(result.state).toBe("BLANK");
  });
});
