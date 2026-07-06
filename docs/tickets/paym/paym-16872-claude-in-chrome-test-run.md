# PAYM-16872 — Live Browser Test Run with Claude in Chrome

Companion to [`paym-16872-wcag-fixes-test-plan.md`](./paym-16872-wcag-fixes-test-plan.md). That doc defines *what* to verify; this one defines *how Claude executes it live in your Chrome*, with you watching, and what remains manual.

**How to start a run:** open a Claude Code session in the ai-workspace, make sure the Claude in Chrome extension is connected, and say: *"Run the PAYM-16872 browser test plan"* pointing at this doc. Claude drives; you watch the tab it opens and take over only at the GUIDED steps.

---

## 1. Automation coverage map

Three execution modes:

- **AUTO** — Claude performs and verifies the step end-to-end (navigation, typing, DOM assertions, focus tracking, network watching). You just watch.
- **DOM-PROXY** — the real requirement is a screen-reader behavior Claude cannot hear; Claude verifies the *DOM contract that produces it* (label text, `aria-*` wiring, fieldset structure) and flags the residual manual VoiceOver check.
- **GUIDED** — Claude cannot do it (VoiceOver audio, DevTools panels, browser relaunch); Claude sets up the state, tells you exactly what to do and what you should hear/see, and records your reported result.

| TC | Test | Mode | Why not fully auto |
|---|---|---|---|
| TC-3.1 | Required errors on empty submit | **AUTO** | |
| TC-3.2 | Invalid-value errors | **AUTO** | |
| TC-3.3 | SR announces errors | **DOM-PROXY** + GUIDED | VoiceOver audio; proxy = `aria-describedby` → error node |
| TC-3.4 | Gateway matrix | **AUTO** (repeat per property) | |
| TC-4.1 | Visible required note | **AUTO** (incl. 200% zoom screenshots) | |
| TC-4.2 | Note in reading order | **DOM-PROXY** | Proxy = DOM position before first control; VO pass optional |
| TC-4.3 | Iframe "(required)" labels | **DOM-PROXY** + GUIDED | Proxy = label text + clip styles; VO confirms announcement |
| TC-5.1 | form/fieldset/legend DOM | **AUTO** | |
| TC-5.2 | Group announced | **DOM-PROXY** + GUIDED | Native fieldset semantics; proxy = valid fieldset/legend markup |
| TC-5.3 | Native validation suppressed | **AUTO** | |
| TC-6.1 | Single tab stop per method row | **AUTO** | Real Tab presses + `document.activeElement` tracking |
| TC-6.2 | SR parity on method rows | **DOM-PROXY** + GUIDED | Proxy = radio `aria-hidden` + not in tab walk |
| TC-6.3 | Selection still works | **AUTO** | Keyboard + mouse via `computer` |
| TC-6.4 | Radio DOM attrs | **AUTO** | |
| §7 | Spanish — PT demo | **AUTO** | Claude edits `demo/App.tsx` lang, reverts after |
| §7 | Spanish — Booking Engine | **AUTO** | `/es/` URL |
| §7 | Spanish — PBL | **GUIDED / SKIP** | Language = browser locale; Claude can't relaunch your Chrome with `--lang=es`. Coverage from the other two surfaces usually suffices |
| §8 | axe scan | **GUIDED** (see §5) | Claude can't drive the axe DevTools panel; best-effort in-page axe injection may be CSP-blocked |
| TC-9.1 | Happy-path payment | **AUTO** (with your go-ahead before submit) | Claude watches the tokenize call via `read_network_requests` |
| TC-9.2 | Keyboard-only sweep | **AUTO** | Tab walk + focus-ring screenshots |
| TC-9.3 | Visual diff vs production | **AUTO-assisted** | Claude screenshots branch + production side tabs; you judge pixel parity |
| TC-9.4 | Both gateways render | **AUTO** | |

Bottom line: **everything except the actual VoiceOver listening and the axe DevTools panel runs in front of you automatically.** The VO checks shrink to a ~10-minute guided pass at the end because every DOM precondition has already been proven.

---

## 2. Session protocol

1. **Recording:** Claude records each phase with `gif_creator` (e.g. `tc-6-radio-focus.gif`) — these become ticket evidence alongside screenshots.
2. **Narration:** before each TC, Claude posts one line: what it's about to do and the pass condition. You can interrupt any time.
3. **Checkpoints (Claude pauses and asks):**
   - before submitting any real payment (TC-9.1);
   - before editing/reverting `demo/App.tsx` for the Spanish pass;
   - after each surface's run, with a pass/fail summary, before moving to the next surface.
4. **Results:** Claude fills the Section-12 results log in the test-plan doc as it goes (edit + commit at the end), marking GUIDED rows with your reported outcome.
5. **No destructive actions:** staging only; no prod URLs; the only file edits are the demo `lang` toggle (reverted) and the results log.

## 3. Pre-flight (Claude runs; ~10 min)

1. **Terminal side (Bash, not browser):**
   - `git checkout feat/PAYM-16872-wcag-payment-form && npm install` in the monorepo.
   - Start surface A: `npm run demo --workspace=@cloudbeds/payment-tokenization` (background task; port 80 or local override).
   - Start surface B: `./psw start` (background; https://localhost:3000).
   - Surface C: `./psw beng` (background; longest startup — kick off first).
   - Generate a staging PBL: `./cb create-pbl` (needs your input for property/amount — first GUIDED moment).
2. **Browser side:**
   - `tabs_context_mcp` first (never reuse stale tab IDs), then `tabs_create_mcp` for a dedicated test tab.
   - Confirm extension site permissions cover `localhost`, `hotels.cloudbeds-stage.com`, and the BE dev host — if a tool call bounces on permissions, Claude stops and asks you to grant them in the extension.
   - Staging session check: navigate to the property; if redirected to login, Claude pauses for you to authenticate (GUIDED).
3. **Stale-bundle check (surface C):** `javascript_tool` → `!!document.querySelector('.RequiredFieldsNote')` after the payment step loads. `false` = stale SDK bundle; Claude restarts `./psw beng` before testing anything.

---

## 4. Execution scripts per TC

The JS snippets below are what Claude runs via `javascript_tool` (results come back as JSON; console.log + `read_console_messages` for larger dumps). Selectors are from the branch diff.

### TC-5.1 — Structure assertion (run FIRST on each surface; everything else depends on it)

```js
(() => {
  const form = document.querySelector('form');
  const fieldsets = [...(form?.querySelectorAll('fieldset') ?? [])];
  return {
    hasForm: !!form,
    noValidate: form?.noValidate === true,
    noteText: form?.querySelector('.RequiredFieldsNote, p')?.textContent?.trim(),
    fieldsets: fieldsets.map(fs => ({
      classes: fs.className,
      legend: fs.querySelector('legend')?.textContent?.trim(),
      legendIsFirstChild: fs.firstElementChild?.tagName === 'LEGEND'
        || fs.querySelector('legend') === fs.querySelector(':scope > *:first-child, :scope legend'),
      borderless: getComputedStyle(fs).borderStyle === 'none'
        || getComputedStyle(fs).borderWidth === '0px',
    })),
  };
})()
```

Pass: `hasForm`, `noValidate`, note text `Fields marked with * are required`, one fieldset per configured section with the expected legend (`Contact information` / `Payment details` / `Billing Address Details`), all borderless.

### TC-4.1 / TC-4.2 — Note visibility and DOM position

```js
(() => {
  const note = [...document.querySelectorAll('form p, form div')]
    .find(el => /Fields marked with \* are required/.test(el.textContent));
  const firstControl = document.querySelector(
    'form input, form select, form iframe, form [tabindex="0"]');
  return {
    found: !!note,
    visible: !!note && note.offsetParent !== null,
    precedesFirstControl: !!note && !!firstControl &&
      (note.compareDocumentPosition(firstControl) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0,
  };
})()
```

Then: `computer` key `cmd+plus` ×4 → screenshot (200% zoom legibility) → `cmd+0`.

### TC-4.3 — Hidden "(required)" on iframe field labels

```js
[...document.querySelectorAll('label')].map(l => {
  const hidden = [...l.querySelectorAll('span')].find(s => {
    const cs = getComputedStyle(s);
    return cs.position === 'absolute' && (cs.clip !== 'auto' || cs.width === '1px');
  });
  return {
    label: l.textContent.trim(),          // includes hidden text
    visibleText: [...l.childNodes]
      .filter(n => n.nodeType === 3 || (n.offsetParent ?? null) !== null)
      .map(n => n.textContent).join('').trim(),
    hasHiddenRequired: !!hidden && /\(required\)|\(obligatorio\)/.test(hidden.textContent),
  };
})
```

Pass per card field: `label` contains `(required)`, `visibleText` does **not** (proves VisuallyHidden), `hasHiddenRequired: true`. CVV on a `useCVV:false` Tokenex property: `hasHiddenRequired: false`.

### TC-3.1 / TC-3.2 — Error messages

1. `computer`/`form_input`: click submit with everything empty (AUTO). For invalid values: click into the card iframe area and type `4111` via `computer` keystrokes (typing INTO cross-origin iframes works via real key events since the iframe has focus), then Tab out to blur.
2. Read errors:
   ```js
   [...document.querySelectorAll('[id*="feedback"], [class*="error" i], [role="alert"]')]
     .map(e => e.textContent.trim()).filter(Boolean)
   ```
3. Compare against the exact-strings table in the main plan (Claude string-matches, char for char).
4. TC-3.3 proxy — error wired to field:
   ```js
   [...document.querySelectorAll('[aria-describedby]')].map(el => ({
     name: el.closest('div')?.querySelector('label')?.textContent?.trim(),
     describedBy: el.getAttribute('aria-describedby')?.split(' ')
       .map(id => document.getElementById(id)?.textContent?.trim()),
     invalid: el.getAttribute('aria-invalid'),
   }))
   ```
   Pass: erroring fields have `aria-invalid="true"` and `describedBy` containing the specific message.

### TC-6.1 / TC-6.4 — Radio focus walk (the flagship AUTO check)

1. `javascript_tool` — static attrs first:
   ```js
   [...document.querySelectorAll('input[type="radio"]')].map(r => ({
     value: r.value, tabIndex: r.tabIndex,
     ariaHidden: r.getAttribute('aria-hidden'),
   }))
   ```
   Pass: every method radio `tabIndex: -1`, `ariaHidden: "true"`.
2. Dynamic walk: `computer` click on the page heading (known start), then loop ~25×: press `Tab` → `javascript_tool`:
   ```js
   (() => { const a = document.activeElement;
     return { tag: a.tagName, type: a.type ?? null, cls: a.className,
              text: a.textContent?.trim().slice(0, 60) }; })()
   ```
   Claude assembles the full focus-order list and asserts: each `.TabButton` appears **exactly once**, and **no** `input[type=radio]` ever appears. The list is pasted into chat — this is the audit's "focus twice" reproduction, mechanized.
3. TC-6.3: focus a collapsed row → `Enter` → screenshot (expanded + radio dot filled) → collapse check with `Space` on another row → `computer` mouse click directly on a radio circle → screenshot.
4. All recorded as `tc-6-radio-focus.gif`.

### TC-5.3 — Native validation suppressed

1. `javascript_tool`: `document.querySelector('form').noValidate` → `true`.
2. `computer`: click into a text input, press `Enter`. Then `javascript_tool`: `location.href` unchanged + screenshot shows no native bubble. (`read_network_requests`: no form-encoded POST fired.)

### TC-9.1 — Happy path (checkpoint first)

1. Claude fills all fields (`form_input` for selects/inputs; `computer` typing for iframe card fields) with the test-data table values.
2. **PAUSE** — Claude shows a screenshot and asks you to confirm submit.
3. Submit → `read_network_requests` filtered to the tokenize/payments call → assert single call, 2xx → screenshot of success state → `read_console_messages` with pattern `error` to confirm clean console.

### §7 Spanish

1. Surface C: navigate to the `/es/` payment URL → re-run TC-5.1/TC-4.1/TC-3.1 snippets with Spanish expected strings (`Los campos marcados con * son obligatorios`, `(obligatorio)`, `Introduzca…`). Screenshot each error state.
2. Surface A: **checkpoint**, then Edit `demo/App.tsx` `lang="en"`→`"es"`, wait for hot reload, re-run the same three snippets, **revert the edit**, confirm `git status` clean.
3. Surface B: skipped by default (browser-locale limitation) — noted as N/A in the log unless you want the `--lang=es` side-profile dance done manually.

### TC-9.2 — Keyboard sweep

Same Tab-walk technique as TC-6.1 across the whole form: Claude asserts logical order and screenshots every 5th stop to spot missing focus rings; flags any stop where `document.activeElement` stays unchanged after `Tab` (trap — expected especially around the Tokenex iframe; that's exactly what this catches).

---

## 5. The two genuinely manual blocks (Claude guides, ~15 min total)

### VoiceOver pass (covers the GUIDED half of TC-3.3, 4.2/4.3, 5.2, 6.2)

Claude will have already proven every DOM precondition, so this compresses to one scripted walkthrough per surface. Claude posts this checklist and waits for your ✔/✘ on each:

1. `Cmd+F5`. Tab to the card number field → you should hear: **"Card Number (required)"** (+ error text if TC-3 state is still present).
2. Tab into the first contact field → you should hear the group: **"Contact information, group"**.
3. Tab through the payment-method rows → each announced **once**, no "radio button" echo.
4. `VO+Right` from the form top → the required-fields note is read **before** the first field.
5. `VO+Shift+C` → screenshot the caption panel for evidence; `Cmd+F5` off.

Claude records your answers in the results log verbatim.

### axe scan

The axe DevTools panel is not reachable by the extension. Order of preference:

1. **Best effort in-page (Claude tries first):** `javascript_tool` injecting axe-core source and running `axe.run(document.querySelector('form'))`. Works only if the page CSP allows it (`script-src` on staging BE may not). If it runs, Claude reports violations filtered to the rules named in the main plan (§8) — zero expected on the form.
2. **Fallback (GUIDED):** you click axe DevTools → Scan; Claude tells you which rule IDs matter (`label`, `fieldset-legend`, `tabindex`, `aria-hidden-focus`, `duplicate-id-aria`) and you read back the counts; Claude logs them.

---

## 6. Outputs at the end of a run

1. **Results log** in `paym-16872-wcag-fixes-test-plan.md` §12 filled per surface, committed (`docs(paym): PAYM-16872 record browser test run results`).
2. **Evidence bundle**: GIFs (`tc-3-errors.gif`, `tc-6-radio-focus.gif`, `tc-9-happy-path.gif`), zoom/Spanish/error screenshots, the focus-order lists, and network-call captures — ready to attach to PAYM-16873/-16874/-16875/-16880.
3. **Verdict summary** in chat: per-ticket pass/fail with the residual manual items called out explicitly (nothing silently skipped).

## 7. Known limitations (read before trusting a green run)

- **DOM proxies are necessary but not sufficient** for the SR tickets: correct markup almost always yields correct announcements, but only the VoiceOver pass (Section 5) closes 16874/16875's screen-reader acceptance criteria on the audited surface. Don't mark those tickets Done on AUTO results alone.
- Typing into cross-origin card iframes relies on real focus + key events; if a `computer` keystroke doesn't land in the Tokenex field (rare focus race), Claude retries by clicking the iframe center first. Two failures → GUIDED (you type, Claude verifies).
- Claude cannot see the macOS focus ring itself — it infers focus from `document.activeElement` and screenshots. A technically-focused element with an invisible focus *indicator* (TC-9.2's real target) is judged from the screenshots, where your eyes are the better instrument — speak up if a screenshot shows no visible ring.
- If the extension loses the tab or a dialog blocks events, Claude stops and asks rather than flailing (per browser-automation guardrails).
