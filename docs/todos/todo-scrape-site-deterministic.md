# scrape-site: one command, no judgment calls

Today `/scrape-site` runs a script and then asks the model to read a summary and decide what to do next. This plan moves those decisions into the script, so one command does the whole job, reports a result a program can act on, and gives the same files for the same input.

Chain: `docs/prompts/scrape-site-deterministic-2026-12-03-prompt.md` (4 steps: result contract and stable output, `auto` mode, `./sb scrape-site` and the skill, verify on real sites).

## Goal

`python3 .claude/skills/scrape-site/scripts/scrape_site.py auto <url> [url ...]` (also `./sb scrape-site <url> ...`):

1. picks the scope of each crawl by a fixed rule,
2. crawls, and works through a fixed list of recoveries (refused pages, failed pages, JavaScript pages) without being asked,
3. writes `result.json` with a `status`, the `reasons` for anything short of complete, and the exact `next` command for each one,
4. exits with a code that matches the status,
5. writes byte-identical content files when run again on the same responses.

The skill then says: run `auto`, read `status`, do what `next` says.

## Where things are

| Path | What |
|---|---|
| `.claude/skills/scrape-site/scripts/scrape_site.py` | The script. One file, Python 3.10+, standard library only. Keep it that way |
| `.claude/skills/scrape-site/SKILL.md` | The skill |
| `tests/scrape-site/test_scrape_site.py` | Unit tests. No network: `FakeFetcher` serves a dict |
| `tests/scrape-site/unit.test.ts` | Runs the Python tests under Vitest (`npx vitest run --project scrape-site`) |
| `docs/tools/web-scraping-options.md` | Why the script works the way it does, and measured results on four real sites |

The script today has two commands, `probe` and `crawl`. Its main parts: `Scope`, `Fetcher`, `RawCache`, discovery (`load_robots`, `read_sitemaps`, `wordpress_urls`, `load_llms`), `Extractor` / `Page` / `split_shared`, `Renderer`, `Crawl` (`discover`, `fetch_one`, `take`, `drain`, `run`, `finish`, `manifest`, `summary`), `probe`, `build_parser`, `parse_args`, `main`.

## Rules for every step

- Work in the Sarban workspace repo, in place, on the current branch `main`. No worktree. Do not push and do not open a PR.
- Commit format: `type(scope): description`, scope `skills` (or `sb` for the `sb` file), lines under 100 characters, no `Co-Authored-By` or other attribution trailers, never `--no-verify`. Name your files on both `git add -- <file>…` and `git commit -m "…" -- <file>…`.
- Do not commit the chain file or anything under `tmp/` (both are gitignored).
- Sandboxed Bash cannot write under `.claude/skills/`. Change those files with the Edit and Write tools. Run Python with `PYTHONDONTWRITEBYTECODE=1` so it does not try to write `__pycache__` there.
- `probe` and `crawl` keep working with the flags they have now. The existing tests stay green; change a test only where this plan changes what the script writes, and say so in your status section.
- Standard library only. One script file. No new files under the skill folder except what this plan names.
- No real network in tests. Steps 1 to 3 need no network at all.
- Before editing `SKILL.md`, invoke the `/claude-expertise` skill (a workspace rule).
- Write docs and messages in plain English, short.
- Before you start, check what is already done: `git log --oneline -15`, `git status --short`, and the Status sections at the end of this file. A rerun of a step picks up where the last attempt stopped.
- You cannot ask anyone a question. If the plan is unclear, choose the most reasonable reading, record the assumption in your status section, and carry on.

## What the model decides today, and what replaces it

| Today the skill asks the model to | Replaced by |
|---|---|
| Run `probe`, then choose `--prefix` for a deep URL on a large host | The scope rule (Design 3) |
| Re-run with `--browser-ua` when pages come back 403 | Recovery A (Design 4) |
| Re-run the command when network errors remain | Recovery B |
| Re-run with `--render chrome` when the summary says `SHELL pages` | Recovery C |
| Check a thin page in a browser render | Recovery C |
| Read a 12-line summary and map each line to an action | `result.json` `status`, `reasons`, `next` (Design 1) |
| Split sites into separate commands when they need different options | `auto` decides scope and rendering per site |

What stays with a person: raising the page cap, ignoring `robots.txt`, sending URLs to a hosted service, turning the sandbox off. The script never does these on its own. It names them in `next`.

## Design

### 1. Result contract

Every crawl (`crawl` and `auto`) writes `<out>/<host>/result.json`:

```json
{
  "start": "https://example.com/en/products/widgets",
  "out": "tmp/scrape-site/example.com",
  "status": "partial",
  "reasons": ["not_fetched_cap"],
  "next": [
    {"reason": "not_fetched_cap", "needs": "user_decision",
     "say": "412 more pages exist than the 300-page cap.",
     "command": "python3 scrape_site.py auto https://example.com/en/products/widgets --max-pages 800"}
  ],
  "scope": {"rule": "start_path", "prefix": "/en/products/widgets", "known_urls": 8049, "under_prefix": 34},
  "steps": [{"step": "crawl", "user_agent": "default", "saved": 30},
            {"step": "retry_browser_ua", "tried": 4, "saved": 4}],
  "counts": {"saved": 34, "words": 16064, "duplicates": 0, "errors": 0, "shell": 0, "thin": 1,
             "not_fetched": 412, "beyond_max_depth": 0, "documents": 5},
  "content_sha256": "…",
  "run": {"generated": "2026-12-03T22:10:00-0500", "seconds": 48, "requests": 90, "retried": 19,
          "cut_responses": 16, "from_cache": 0}
}
```

`status`, in this order of checks:

| Status | Means | Exit code |
|---|---|---|
| `failed` | No page saved, for a reason that is not a refusal | 5 |
| `blocked` | No page saved because the site, `robots.txt` or the network proxy refused | 4 |
| `partial` | Pages saved, and at least one reason below applies | 3 |
| `complete` | Pages saved and no reason applies | 0 |

With several sites the exit code is the highest one. Usage errors stay 2 (argparse).

`reasons` come from this fixed list, in this order. Each has one `next` entry.

| Reason | When | `needs` | `command` in `next` |
|---|---|---|---|
| `proxy_refused` | An error says `Tunnel connection failed` | `allowed_domains` | The same command |
| `robots_blocked_start` | `robots.txt` disallows the start URL | `user_permission` | The same command plus `--ignore-robots` |
| `refused` | Pages still 401, 403, 406, 429 or 451 after Recovery A and C | `user_decision` | None. `say` names Firecrawl and points to the skill's Fallbacks table |
| `errors_network` | Pages still failing with no HTTP status after Recovery B | `rerun` | The same command (the cache keeps what worked). If most reasons are cut-off responses, `needs` is `sandbox_off` |
| `errors_http` | Pages that returned another 4xx or 5xx (404, 410, 500 …) | `none` | None. These are the site's own broken links |
| `shell_pages` | Shell pages left unrendered | `sandbox_off` if a browser was found but could not start, else `install_browser` | The same command |
| `not_fetched_cap` | The queue was not empty at `--max-pages` | `user_decision` | The same command with `--max-pages` set to the known total rounded up to the next 100 |
| `not_fetched_time` | The time limit stopped the crawl | `rerun` | The same command |
| `beyond_max_depth` | In-scope links deeper than `--max-depth` | `rerun` | The same command with `--max-depth` doubled |
| `docs_failed` | `--docs` was given and a download failed | `rerun` | The same command |

`errors_http` and thin pages do not make a crawl `partial` on their own: a site with dead links is still fully scraped. `errors_http` is listed in `reasons` only so the count is visible; it does not change `status`.

"The same command" is rebuilt from the parsed options, with the script path as `python3 <path as run>`. It must be runnable as printed.

`auto` and `crawl` print, per site, the current summary followed by one line: `RESULT <status> [reason, reason] -> <out>/result.json`. `--json` prints `result.json` instead of the summary.

### 2. Stable output

Running twice on the same responses (the second run reads `raw/`) must give byte-identical `pages/**`, `site.md`, `shared.md`, and identical `manifest.json` and `result.json` apart from the `run` key.

- Move every value that changes between runs under one `run` key in both files: `generated`, `seconds`, `requests`, `retried`, `cut_responses`, `from_cache`. Today they sit in `manifest.json` `counts` and at its top level.
- Sort `errors`, `skipped`, `documents`, `not_fetched` and `beyond_max_depth` by URL. `pages` keeps its current order (start page first, then by path).
- `found_by` and the fetch order under a cap must not depend on thread timing. Results are already taken in batch order; keep it that way and add a test that pins it.
- `content_sha256`: SHA-256 over each saved page file's relative path and bytes, in sorted path order, then `shared.md`. Two runs agree on it exactly when their content files agree.

### 3. Scope rule (`auto` only)

`crawl` keeps today's behaviour: the whole host unless `--prefix` is given. `auto` chooses per start URL, after discovery and before fetching pages:

Let `K` be the number of in-scope URLs known on the host from sitemaps, the WordPress API, `llms.txt` and the start page's links, and `P` the start URL's path.

1. `--prefix` given: use it. Rule `explicit`.
2. `K` ≤ `--max-pages`: whole host. Rule `whole_host`.
3. `P` is root-like: whole host, capped. Rule `whole_host`. The result will carry `not_fetched_cap`.
   Root-like means: `/`; or one segment; or two segments where the last is one of `home`, `index`, `accueil`, `start`, `welcome`, `default` (any case, with or without `.html` / `.php`). For the two-segment case use the first segment as the prefix (`/en/home` → `/en/`), rule `locale_root`, when `K` > `--max-pages`.
4. Otherwise the prefix is `P`. Rule `start_path`. If fewer than 3 known URLs sit under it, use its parent folder (rule `parent_folder`), at most two levels up and never `/`.

Record the rule, the prefix, `K` and the count under the prefix in `result.json` `scope`.

Worked examples, from the measured sites in `docs/tools/web-scraping-options.md`:

| Start URL | `K` | Rule | Prefix |
|---|---|---|---|
| `https://realizemed.com/` | 86 | `whole_host` | none |
| `https://www.aquilab.com/en/home` | 87 | `whole_host` | none |
| `https://xinapse.com/` | 32 | `whole_host` | none |
| `https://www.gehealthcare.com/en/products/software/mim-software` | about 8,000 | `start_path` | `/en/products/software/mim-software` |

### 4. Recoveries (`auto` only)

`auto` runs the crawl and then these, in order, each at most the stated number of times, each only for the pages that need it. All of them reuse the cache and count against `--time-limit`. Each one appends an entry to `steps`.

- **A. Refused pages.** If the start page is refused (401, 403, 406, 429, 451) with the default User-Agent, start over with the browser User-Agent (`UA_BROWSER`). Otherwise, after the crawl, fetch the refused pages once more with the browser User-Agent and follow the links they give.
- **B. Failed pages.** The crawl already gives failed pages one slow second try. `auto` adds up to two more passes, and stops as soon as a pass saves nothing new.
- **C. JavaScript pages.** Before the crawl, find a browser with `find_chrome()` and test it once by rendering a `data:text/html,<p>ok</p>` URL. If the test passes, crawl with rendering on, so shell pages are rendered as they are met and their links are followed. After the crawl, also render pages that are thin and have JavaScript-app markers (`js_markers`), and keep the render when it has at least 1.5 times the words. If no browser is found or the test fails, crawl without rendering; shell pages then give the reason `shell_pages`.
  - Jina Reader is used only when `--hosted-ok` is given (it sends page URLs to a third party): then it replaces the local browser when that is missing or cannot start.
  - Also try rendering pages that are still refused after A.

`crawl` runs none of these unless asked with its existing flags.

### 5. `./sb scrape-site`

`./sb scrape-site <url> [url ...] [options]` runs `auto` with the arguments passed through. It is a thin `exec` in `sb`, like `what-next`, with a row in `./sb help` and in the menu list.

### 6. The skill

`SKILL.md` becomes: run `auto` (with the Bash timeout and `allowed_domains` notes it has now); read the `RESULT` line; for each `next` entry do what `needs` says:

| `needs` | The model does |
|---|---|
| `none` | Nothing. Mention it in the report |
| `rerun` | Run `command` once. If the same reason comes back, report it |
| `allowed_domains` | Run `command` with the hosts listed in the Bash call's `allowed_domains` |
| `sandbox_off` | Run `command` with the sandbox off |
| `install_browser`, `user_decision`, `user_permission` | Do not act. Put `say` and `command` in the report for the user |

The "What the summary flags" table goes. `probe`, `crawl` and their flags move to a short "By hand" section. The Fallbacks table and the Output table stay.

## Steps

### Step 1: Result contract and stable output

Design 1 and 2, for `crawl`. No `auto` yet.

- `Crawl.result()` builds the dict; `finish()` writes `result.json`; `main()` prints the `RESULT` line and returns the exit code.
- Move the volatile values under `run` in `manifest.json`.
- Tests: one per status; one per reason in the table that `crawl` can reach (`proxy_refused`, `robots_blocked_start`, `refused`, `errors_network`, `errors_http`, `shell_pages`, `not_fetched_cap`, `not_fetched_time`, `beyond_max_depth`, `docs_failed`); exit codes through `main()` with a fake fetcher; each `next` `command` parses with `parse_args`; a twice-run test that compares every content file byte for byte, `content_sha256`, and the two JSON files without `run`.

Done when: both test commands pass, and `crawl` on a fake site prints a `RESULT` line and exits with the code in the table.

### Step 2: `auto` mode

Design 3 and 4.

- New `auto` subcommand taking the same options as `crawl` except `--render` / `--render-all` (it decides), plus `--hosted-ok`.
- The scope rule as a pure function of (`start`, known URLs, `max_pages`, `prefix`), tested on its own with the worked examples and the edge cases (root, one segment, `/en/home`, a leaf page with nothing under it, a prefix given).
- The recoveries, each tested with `FakeFetcher` and a fake renderer: start page refused then accepted with the browser User-Agent; some pages refused then accepted; pages that fail twice then work; a shell site with a working fake browser (links from rendered pages are followed); the same site with no browser (`shell_pages`, `needs` `install_browser`) and with a browser whose self-test fails (`needs` `sandbox_off`); `--hosted-ok` falling back to Jina; a thin page with markers that the render improves.
- Five fake sites modelled on the real patterns, each asserting scope, status, reasons and exit code: a static site whose sitemap is complete and which publishes `llms.txt`; a two-language site whose sitemap lists one language only; a large host (a sitemap of 1,000 URLs) with a deep start URL; a WordPress site with the REST API and a section no sitemap lists, larger than the cap; a JavaScript shell site.

Done when: both test commands pass, and `auto` on each fake site gives the expected `result.json`.

### Step 3: `./sb scrape-site`, the skill and the docs

Design 5 and 6.

- `sb`: the `scrape-site` command, its help row and menu entry. Check how `what-next` is wired, including the long `if` near the end of `sb` that lists the commands which skip `check_setup`.
- `SKILL.md` rewritten around `auto` as in Design 6. Keep the frontmatter `name`, `description` and `when_to_use`; update `allowed-tools` only if the command pattern changes.
- `CLAUDE.md` command table, `README.md` (commands table and the skills table text if it changed), `CHANGELOG.md` Unreleased, and a short "One command" section in `docs/tools/web-scraping-options.md`.
- A Vitest check that `./sb scrape-site --help` reaches the script.

Done when: both test commands pass, `./sb help` lists the command, and the skill no longer tells the model to choose flags from a summary.

### Step 4: Verify on real sites

The only step that uses the network.

- Run `auto` on the four example sites and on the JavaScript demo site, into `tmp/scrape-site-verify/`: `https://realizemed.com/`, `https://www.aquilab.com/en/home`, `https://www.gehealthcare.com/en/products/software/mim-software`, `https://xinapse.com/`, `https://quotes.toscrape.com/js/`. One command for all five.
- Compare with the baseline (default options, measured 2026-12-03): realizemed.com 86 pages; aquilab.com 144 saved with 9 left at the 300-fetch cap; gehealthcare.com 34 with prefix `/en/products/software/mim-software`; xinapse.com 288 saved at the cap; quotes.toscrape.com `/js/` pages hold quote text only when rendered. Fewer pages than the baseline, a different scope, or a status that does not match what the site did, is a defect: find the cause and fix it in the script, with a test.
- Run the same command a second time. Every site's `content_sha256` must match the first run's, and the second run must make no page requests (everything from the cache) unless the first run left errors.
- Follow each `next` entry whose `needs` is `rerun`, `allowed_domains` or `sandbox_off` once, and record what changed.
- Give a fresh subagent only this job: "Use the `scrape-site` skill to get all the text from <two of the sites> into `tmp/scrape-site-verify-agent/`", and ask it for the commands it ran and where the skill was unclear. It should need one `auto` command per run and no flag choices. Fix what it reports.
- Update the results table in `docs/tools/web-scraping-options.md` with the new numbers.

Network rules for this step: list each site's hosts (with and without `www.`) in the Bash call's `allowed_domains`. The sandbox's proxy cuts some responses short; the script retries them. Headless Chrome cannot start inside the sandbox: a run that needs rendering goes with the sandbox off. Keep the default pace and page cap; do not raise `--workers`; never pass `--ignore-robots`; do not use `--hosted-ok` except once on the JavaScript demo site to check the Jina path. Do not change PinchTab's configuration: it cannot open these sites and is not needed.

Done when: all five sites match or beat the baseline, the second run's hashes match, the subagent ran the job with `auto` alone, and both test commands pass.

## Risks

- **A wrong scope guess crawls too little.** The rule only narrows when the host is larger than the cap, and `result.json` records the rule and both counts, so a wrong guess is visible. `--prefix` overrides it.
- **Recoveries hide a site's refusal.** Each recovery is logged in `steps`; a browser User-Agent is the only disguise used, and `robots.txt` is still obeyed.
- **The file grows.** It is about 1,500 lines. Keep new code in the same file but small: `auto` is a loop over `Crawl` plus pure helper functions.
- **Real sites change.** Step 4's baseline numbers are from one day. A site that has added or removed pages is not a defect; say so in the status section.

## Status

## Status — 2026-12-04 — step 1: Result contract and stable output

Done, in commit `9934f20b`. `crawl` only; no `auto`.

**What changed in `scrape_site.py`**

- `Crawl.result()` builds `result.json`; `finish()` writes it. `Crawl.next_steps()` makes the `next` entries. `option_argv(opts, url, **changes)` turns options back into arguments.
- `main()` prints the summary and the `RESULT` line, and returns 0, 3, 4 or 5 (highest across sites).
- `generated`, `seconds`, `requests`, `retried`, `cut_responses`, `from_cache` are under `run` in both JSON files.
- `errors`, `skipped`, `documents`, `not_fetched`, `beyond_max_depth` are sorted by URL. The page order gained the URL as a last tie-break.
- Two things broke "same bytes on a second run", both fixed:
  - The `raw/` cache turned CRLF into LF when read back. It now keeps line endings.
  - A page that answered only on the slow second try was read at once from the cache, which changed the order links were queued and so which pages fit under the cap. The cache entry now remembers the first failure (`late`), and the next run repeats it.
- A failed page with no second try left now keeps its HTTP status (it was recorded as a network error). Cut-off failures carry `"cut": true`.

**Checked**

- Python tests: 30 before, 60 after, all pass. `npx vitest run --project scrape-site`: 3 of 3.
- No existing test changed: none read the moved keys.
- The CRLF and late-page tests fail when their fix is removed. The thread-order test fails when results are taken in completion order.
- A real command-line run against a closed local port: `RESULT failed [errors_network]`, exit 5, and the printed `next` command ran as is. A usage error still exits 2.

**Shape of `result.json`**: the same keys as the plan's example. `steps` has one entry, `{"step": "crawl", "user_agent": "default"|"browser"|"custom", "saved": N}`.

**Assumptions**

- `scope` for `crawl`: `rule` is `explicit` or `whole_host`; `known_urls` is every in-scope URL the crawl queued (followed links included, `robots.txt` skips not); `under_prefix` is how many of those are under the prefix.
- `--json` prints only `result.json`, one line per site, with no `RESULT` line, so the output parses.
- `robots_blocked_start`: the start page is still fetched, as before. So the status is `partial` when it answers and `blocked` only when nothing was saved.
- `shell_pages`: "shell" is the existing test (under 50 words of raw HTML), so a short static page counts. A page the renderer answered for does not count as unrendered, even if it gained no text; `counts.shell` still includes it.
- `shell_pages` for `crawl` without `--render`: the command adds `--render chrome` (the same command would only repeat the result). `needs` is `sandbox_off` if `find_chrome()` finds a browser, else `install_browser`.
- No `next` command carries `--refresh`.
- `errors_http` covers any HTTP status that is not a refusal. `proxy_refused` also looks at failed document downloads.
- `failed` can come with no reasons: the start URL redirects off-site or is not HTML.

**For step 2**

- `option_argv` works from the subcommand's own options, and ignores a change that subcommand has no option for. So `command(render="chrome")` is dropped for `auto`. `auto` still needs `opts.render` set (`None` or a mode): `next_steps` reads it.
- `parse_args` fills `extra_urls` only when `cmd == "crawl"`; include `auto`.
- `result()` hard-codes `scope` and `steps`. `auto` needs to supply its own (Design 3 and 4).
- **Stable output with recoveries.** `late` covers only the one slow retry. A page that works only on a later pass (Recovery B) or with the browser User-Agent (Recovery A) is cached too, and a second run would read it earlier than the first run got it. Cover each with a twice-run test. For B, `late` may need to record which pass worked. For A, a replayed 403 goes straight to `errors`, which keeps no queue item (depth, source).

**For step 3**: `SKILL.md` is unchanged and does not mention `result.json` or the exit codes.

**For step 4**: off-site redirects and non-HTML responses are not cached, so a second run requests those URLs again. Not covered: when renders fail three times in a row, which pages were already rendered can depend on thread timing.

## Status — 2026-12-04 — step 2: Auto mode

`auto` is in `scrape_site.py`: Design 3 and 4. Same commit as this section.

**What changed**

- `is_root_like()` and `choose_scope()` are pure functions. `auto()` builds a `Crawl`, runs discovery and the start page, fixes the scope, crawls, then runs recoveries A, B and C. Sitemaps are read once; `Crawl.narrow()` drops what falls outside the chosen prefix.
- New subcommand `auto`: the `crawl` options without `--render` / `--render-all`, plus `--hosted-ok`.
- `pick_render_mode()` runs the browser self-test once per command, not once per site.
- Stable output with recoveries: the cache entry's `late` key is now `failed`, a list of every failure the page had before it worked. A second run repeats them, but only where this run would try again, so `crawl` or `--browser-ua` over the same `raw/` reads the page directly. An old `late` key is ignored.
- One change in behaviour also reaches `crawl`: a Jina "Target URL returned error" page is no longer kept as the page's text.

**Checked**

- Python tests: 60 before, 105 after, all pass. `npx vitest run --project scrape-site`: 3 of 3. No test opens a socket or starts a browser: `find_chrome` is patched and the fake browser replaces only `Renderer._get`.
- No existing Python test changed (`FakeFetcher` got a `ua` attribute). `unit.test.ts` now checks `--help` for `auto` too.
- 15 key lines broken one at a time in a copy; the tests caught each.
- The tests found one bug, fixed: narrowing could lose a link that shares an identity with a dropped URL (`/en` and `/en/`).
- Real command line against a closed local port, inside the sandbox: the Chrome self-test failed at once ("Failed to create a ProcessSingleton", one line on stderr), `RESULT failed [errors_network]`, exit 5, and the printed `next` command ran.

**`steps` entries `auto` can write**, in this order. `saved` is the number of page files that step got the text for; a recovery's count includes pages found through its links.

| Entry | When |
|---|---|
| `{"step": "restart_browser_ua", "tried": 1, "saved": 0 or 1}` | The start page was refused with the default User-Agent. `saved` is whether it then answered |
| `{"step": "crawl", "user_agent": "default" / "browser" / "custom", "saved": N}` | Always |
| `{"step": "render_shell", "renderer": "chrome" / "jina", "tried": N, "saved": M}` | The crawl sent shell pages to the renderer. Its pages are also counted by the step that fetched them |
| `{"step": "retry_browser_ua", "tried": N, "saved": M}` | Recovery A |
| `{"step": "retry_failed", "pass": 1 or 2, "tried": N, "saved": M}` | Recovery B |
| `{"step": "render_refused", "renderer": …, "tried": N, "saved": M}` | Recovery C, pages still refused |
| `{"step": "render_thin", "renderer": …, "tried": N, "saved": M}` | Recovery C, thin pages with app markers |

**Final `next` `say` texts** (`{…}` is filled in)

| Reason | `say` |
|---|---|
| `proxy_refused` | The network sandbox's proxy refused the connection, not the site. In Claude Code, add {hosts} to the Bash call's allowed_domains. |
| `robots_blocked_start` | robots.txt disallows the start URL. Ignore it only with the site owner's consent. |
| `refused` | {N} page(s) are still refused (HTTP {status: count, …}). Firecrawl may get them: see the Fallbacks table in the scrape-site skill. (`crawl` with the default User-Agent also says "--browser-ua may get them.") |
| `errors_network` | {N} page(s) failed with a network error. Run again: the cache keeps what worked. — or, when most were cut off: … Most were cut off mid-response: run again with the sandbox off. |
| `errors_http` | {N} page(s) returned an HTTP error ({status: count, …}). These are the site's own broken links. |
| `shell_pages` | {N} page(s) hold almost no text without JavaScript. A browser is installed; headless Chrome needs the sandbox off. — or: … No Chrome, Chromium, Edge or Brave was found: install one or set SCRAPE_SITE_CHROME. `auto` without `--hosted-ok` adds: --hosted-ok would let Jina Reader render them instead; it sends Jina the page URLs. |
| `not_fetched_cap` | {N} more pages exist than the {cap}-page cap. |
| `not_fetched_time` | The {seconds}s time limit stopped the crawl. Run again: the cache keeps what worked. |
| `beyond_max_depth` | {N} page(s) are more than {depth} links from the start. |
| `docs_failed` | {N} document download(s) failed. |

**Assumptions**

- Recovery A runs only with the default User-Agent. `--browser-ua` or `--user-agent` is left as given. A start page answering 429 counts as refused.
- A start URL that `robots.txt` disallows gets no recovery (no browser User-Agent, retry pass or render).
- `K` is the queued URLs (not the ones `robots.txt` skips) plus the start page. With `--prefix`, only URLs under it are counted.
- A start page that redirects to a different path, from a start path that is not root-like, is scoped by where it went. Otherwise the crawl would hold one page and call itself complete.
- `parent_folder`: when even two levels up has fewer than 3 URLs, that folder is used anyway.
- Recovery B does not retry proxy refusals.
- A thin page's render is kept at 1.5 times the words of the whole page, menus included.
- A rendered refused page is kept only with `--shell-words` words or more and a title that does not read like a block page, because a browser reports no status code.
- "No host other than the site's own" is read as: no third-party service without `--hosted-ok`. A sitemap the site names on another host, and `--docs` downloads, are fetched as `crawl` does.
- `shell_pages` `needs` follows the plan: `sandbox_off` if a browser is installed, also when it started but the pages still did not render.

**For step 3**: `probe` still suggests a `crawl` command. An unreachable host takes about 4 minutes (discovery retries), so keep the 600000 ms Bash timeout in the skill.

**For step 4**

- The second run requests again: pages still failing, refused pages that only a render recovered, off-site redirects and non-HTML responses. Their text still comes out the same.
- The two runs need the same sandbox state: a browser that starts in one and not the other changes the files.
- Not tried on a real browser: the self-test passing, and what Chrome dumps for a refused page.

## Status — 2026-12-04 — step 3: sb command, skill and docs

Done.

**What changed**

- `sb`: `scrape-site` runs `auto` with the arguments passed through. It has a help row, a menu entry (Productivity) and is on the list that skips `check_setup`.
- `SKILL.md` rewritten around `auto`: run it, read the `RESULT` line, do what `next` says by `needs`. The flags table is gone; `probe` and `crawl` are under "By hand"; `result.json` is in the Output table. Frontmatter unchanged. 137 → 134 lines, 8.2 → 6.8 KB.
- Docs: `CLAUDE.md` and `README.md` command tables, `CHANGELOG.md`, "One command" in `docs/tools/web-scraping-options.md`.
- `unit.test.ts`: `./sb scrape-site --help` exits 0 and prints the `auto` usage.

**Checked**

- Python tests: 105 pass. `npx vitest run --project scrape-site`: 4 of 4. `--project sb-menu`: 20 of 20.
- `bash -n sb`; `./sb help` lists the command; `./sb scrape-site --help` prints the `auto` usage.
- Not tried: picking the entry in the interactive menu, and a real scrape through `sb`.

**Assumptions**

- The menu entry runs the command with no URL, so it only prints the usage error that names `urls`.
- `sb` does not change folder, so `tmp/scrape-site/` is made under the folder you run it from.
- The skill applies "run once, then report" to `allowed_domains` and `sandbox_off` too, not only `rerun`.
- The README skills table text still fits and is unchanged.

**For step 4**: the subagent check should use the new `SKILL.md`. Nothing here used the network.

## Status — 2026-12-04 — step 4: Verify on real sites

Done. Fixes in `acf02c67` and `38edf088`; the docs table and this section in the commit after them.

**Runs.** One `./sb scrape-site` command for the five URLs, `--out tmp/scrape-site-verify`, inside the sandbox with the nine hosts in `allowed_domains`, then the same again. After the fixes, both runs again into `tmp/scrape-site-verify-final`. The table is that final first run (cold cache, 9 min 49 s for all five).

| Site | Pages saved | Scope rule, prefix (`K`) | Status, reasons | Seconds | Baseline |
|---|---|---|---|---|---|
| realizemed.com | 86 | `whole_host` (86) | `complete` | 49 | 86. Same |
| aquilab.com `/en/home` | 142 (143 on the second run) | `whole_host` (87) | `partial`: `errors_network` (1, cut off), `errors_http` (5 × 404), `not_fetched_cap` (10) | 141 | 144, 9 left. See below |
| gehealthcare.com `/en/products/software/mim-software` | 34 | `start_path`, `/en/products/software/mim-software` (15,094) | `complete` | 25 | 34, same prefix. Same |
| xinapse.com | 297 at the cap | `whole_host` (32) | `partial`: `not_fetched_cap` (79) | 316 | 288 at the cap. Better: Recovery B |
| quotes.toscrape.com `/js/` | 203 | `whole_host` (3) | `partial`: `shell_pages` (24), `needs` `sandbox_off` | 58 | Text only when rendered. Followed `next` with the sandbox off: `complete`, 212 pages, every `/js/` page rendered by Chrome with its quotes |

**aquilab.com, 142–143 against 144.** Not a defect, I think: the site changed. The baseline had 7 errors, including two news pages that answered 404; both answer now, and with their copies under `www.`/non-`www.` and slash variants they take fetches from the 300-fetch cap (duplicates 135 → 138). Pages by path: the baseline has 2 that these runs do not reach before the cap, and these runs have 4 the baseline lacked. Both runs end at the cap with 9–11 URLs left.

**Hashes, run 1 against run 2.**

| Site | First run (pre-fix) | Final pair | Run 2 requests / from cache |
|---|---|---|---|
| realizemed.com | match | match `243afa43e35c` | 0 / 87 |
| aquilab.com | match | differs: run 1 left one cut-off page, run 2 got it | 15 / 294 |
| gehealthcare.com | match, but `scope.known_urls` and `discovery` differed | match `96f34304df96`; JSON identical but `run` | 2 / 34 (`llms.txt`, `llms-full.txt`: refused or failed, not cached on purpose) |
| xinapse.com | differs: run 1 left one failed page | match `3f51f7dd0331` | 0 / 300 |
| quotes.toscrape.com | match | match `fbb19027c3e9` | 0 / 224 |

Run 2 made no page requests except for pages run 1 left failed. The final run 2 took 27 s for all five.

**`next` entries followed.** quotes.toscrape.com `sandbox_off`: as above. xinapse.com `errors_network` `sandbox_off` (first pair): the second run fetched the page, the reason went away. aquilab.com `errors_network` (final pair): the same, in run 2. No `rerun` or `allowed_domains` entry came up. `--hosted-ok` once, on `https://quotes.toscrape.com/js/` alone: `complete` through Jina, but see defect 3.

**Subagent.** A fresh `general-purpose` agent, given only the job text, ran:
1. `python3 ~/.claude/skills/scrape-site/scripts/scrape_site.py auto --out tmp/scrape-site-verify-agent https://www.gehealthcare.com/en/products/software/mim-software https://quotes.toscrape.com/js/` (sandboxed, both sites' hosts in `allowed_domains`): GE `complete`, quotes `partial [shell_pages]`.
2. `python3 -c …` to read both `result.json` files.
3. The `next` `command` with the sandbox off: `python3 <script> auto https://quotes.toscrape.com/js/ --out tmp/scrape-site-verify-agent`: `complete`.
4. Read-only checks (`cat`, `find`, `grep`).

Pass: `auto` only, no flag beyond `--out`. I checked its files: GE 34 pages, the same `content_sha256` as my run; quotes 212 pages, `/js/page/*.md` hold the quotes.

**Defects found and fixed**, each with a test (Python tests 105 → 110):

1. *Sitemap files fetched again on every run.* gehealthcare.com read 27 sitemap files in one run and 28 in the next (`known_urls` 14,418 and 15,094). Nothing recorded the missing file. Discovery answers (robots.txt, sitemaps, WordPress API, llms files) now go through `raw/` (`DiscoveryCache`), so a second run counts the same URLs. Network errors, 5xx and refusals are not kept.
2. *A sitemap file that failed was dropped silently.* `read_sitemaps` now tries a file that failed with a network error or 5xx (or a cut-off gzip) once more at the end; one that still fails is listed in `discovery.sitemap_files_failed` and on a summary line.
3. *Jina served a stale copy.* With `--hosted-ok`, the `/js/` start page came back with 38 words and no quotes, and the result was still `complete`. Jina's own cache held a copy from before the scripts ran: the same request with `X-No-Cache: true` gave 199 words. The script now sends that header. Checked once through the real service: 206 words with the quotes.
4. *Markdown pages kept link targets.* Pages that arrive as markdown (Jina, `text/markdown`) kept `[text](url)` although HTML pages drop targets unless `--links`. They now drop them too.
5. *Summary disagreed with `result.json`* (from the subagent). After a render, the summary still listed "SHELL pages: 23 … see `next`" while the status was `complete`. Those were short pages the browser had rendered. The summary now uses the same rule as `result.json` and lists them as "rendered and still short (nothing to do)".
6. *The self-test's Chrome error read like a crash* (from the subagent). It now prints one line: `headless Chrome did not start (inside a sandbox it needs the sandbox off) …`.
7. *Skill gaps* (from the subagent). `SKILL.md` now says `--out <folder>` puts each site in `<folder>/<host>/`, options may go before or after the URLs, a relative `--out` and the `next` command depend on the folder you run from, the Chrome line above is expected, and when to add `--prefix`.

**Checked**: both test commands pass (110 Python tests, Vitest 4 of 4). The final pair of runs used the fixed script (run 1 at `acf02c67`; run 2 also had `38edf088`, which changes only messages). `docs/tools/web-scraping-options.md` results table replaced with these numbers, marked as coming from `auto`.

**Assumptions**

- "Fewer pages than the baseline" on aquilab.com is taken as a site change, for the reasons above.
- A site whose first run left an error cannot give the same hash on run 2, because run 2 fetches that page. I counted the check as passed when the second hash equals a third run's or when the only difference is that page.
- I used the real Jina service twice more outside a crawl (a `curl` pair to find the cause, then one request through `Renderer`) to check defect 3. I did not run `--hosted-ok` a second time.

**Still open**

- *Scope for a deep URL on a small host.* `/js/` on quotes.toscrape.com took the whole host (203 pages) because `K` was 3: the start page is a JavaScript shell, so it showed almost no links. That follows Design 3, but the user may have meant only `/js/`. The subagent flagged it too. `--prefix /js` gives the narrow crawl. A rule change (e.g. narrow when the host turns out larger than the start path's section) is a design decision, not made here.
- aquilab.com wastes fetches on `www.`/non-`www.` and trailing-slash copies of the same page (138 duplicates under a 300 cap). Not new.
- The sandbox proxy still cuts a page off now and then even after Recovery B (one on aquilab.com); a second run gets it.
- Jina left out one author name on the `/js/` page that Chrome kept. That is Jina's output.
