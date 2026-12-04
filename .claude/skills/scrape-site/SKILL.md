---
name: scrape-site
description: >
  Use when the user wants all the text of a website, or of one section of it,
  saved to disk: "scrape this site", "get everything on these sites", "crawl
  and save the content", "website to markdown", "pull all the pages of X",
  one or many URLs. Also when a task needs a whole site's content as input
  (competitor or vendor research, a content audit, building a knowledge base)
  and reading it page by page with WebFetch or a browser would be slow and
  costly. NOT for reading one page to answer a question (WebFetch), filling
  forms or clicking through a flow (pinchtab), or pages behind a login.
when_to_use: >
  scrape website, scrape all text, crawl site, crawl website, whole site,
  every page, all pages, site content, website to markdown, site to text,
  download site text, mirror site text, extract website content, sitemap
  crawl, competitor site content, vendor site content, content audit
argument-hint: "<url> [url ...]"
allowed-tools: Bash(python3 *scrape_site.py*)
---

# Scrape a site's text

`scripts/scrape_site.py` in this skill's folder does the whole job with no
model in the loop: it finds the pages, fetches them, turns the HTML into
markdown and writes files. Python 3.10+, standard library only, nothing to
install. You run it, read its short summary, and act on what the summary flags.

Below, `$S` is that script. Its folder is the "Base directory for this skill"
line shown when the skill loads; in the Sarban workspace it is
`.claude/skills/scrape-site/scripts/scrape_site.py`.

## Steps

1. **Probe** when the host may be large or the URL is a deep path (about 10
   requests, a few seconds). Skip it for a small company site.

   ```bash
   python3 $S probe https://example.com/en/products/widgets
   ```

   It prints the page count it can see, the sections, whether the HTML holds
   real text, and a suggested `crawl` command.

2. **Crawl.** Set the Bash `timeout` to `600000`, or use `run_in_background`:
   a 300-page site takes one to five minutes.

   ```bash
   python3 $S crawl https://example.com/ https://other.example.org/en/home
   ```

   Several sites can go in one command, and each host gets its own folder.
   Options apply to every URL in the command, so a site that needs its own
   `--prefix` or `--render` gets its own command (send them as parallel Bash
   calls).

3. **Read the summary** (about 12 lines per site) and act on the lines in
   capitals, using the table below. Re-running the same command is cheap:
   pages already fetched come from the cache in `raw/`.

4. **Report** where the files are, how many pages and words, and anything
   skipped, blocked or failed. Read page text only if the task needs it, and
   then `grep` or read single files under `pages/`; `site.md` for a whole site
   is often over 100,000 tokens.

In a sandboxed Claude Code session, list each site's hosts (with and without
`www.`) in the Bash call's `allowed_domains`. Without that the proxy refuses
the host and the script prints `PROXY REFUSED`.

## What the summary flags

| Summary line | Meaning | Do this |
|---|---|---|
| `SHELL pages` | The HTML has almost no text: the page is built by JavaScript | Re-run with `--render chrome`. Headless Chrome cannot start inside the Bash sandbox, so run that command with the sandbox off. No Chrome: `--render jina` |
| `PROXY REFUSED` | The sandbox blocked the host; the site was never reached | Add the hosts to `allowed_domains` and run again |
| `(N retries, K cut-off responses …)` on the first line | The sandbox's network proxy cut some responses and the script fetched them again | Nothing, unless an `ERRORS` line is also there |
| `ERRORS … network` | Pages that still failed after the retries. `manifest.json` `errors` has the reason | Re-run the same command; the cache keeps what worked. Many `IncompleteRead` or `RemoteDisconnected` reasons: re-run with the sandbox off |
| `ERRORS … 403` / `401` / `429` | The site refuses the request | Re-run with `--browser-ua`; if still refused, add `--render chrome`; then see Fallbacks |
| `NOT FETCHED` | More pages exist than `--max-pages` (300), the time limit hit, or pages sit deeper than `--max-depth` | Whole site wanted: raise the limit the line names. One section wanted: `--prefix /path` |
| `blocked by robots.txt` | The site asks crawlers to stay out of those paths | Report it. Pass `--ignore-robots` only when the user says the site is theirs or they have permission |
| `documents linked` | PDFs and other files the pages link to | `--docs` downloads them; PDFs also become `.txt` when `pdftotext` is installed |
| `thin pages` | Little text left once menus and footers are removed | Normal for contact or redirect pages. If one should have content, check it in a browser render: `crawl <url> --page-only --render chrome --render-all --out tmp/scrape-site-check`, and compare the word count |
| `site publishes: llms.txt` | The site wrote its own summary for AI tools | It is saved next to the pages; it may point at data files worth fetching |

## Scope

- The crawl covers the start URL's host (`www.` or not), not other hosts or
  subdomains (`--subdomains` adds those).
- Pages under the start URL's folder are fetched first, so a cap cuts the far
  end of the site, not the part the user pointed at.
- A deep start URL on a large host means "this section": use
  `--prefix <that path>`. `probe` says when the host is larger than the cap.
- `--include REGEX` / `--exclude REGEX` filter URLs, for example
  `--exclude '/(fr|de)/'` to keep one language.
- A start URL in a folder of a small host (`/blog/`) still crawls the whole
  host. Add `--prefix` when the user means only that folder.
- `--page-only` fetches just the URLs given. `--urls-file FILE` adds a list.
- Each run rewrites `pages/`, `site.md` and `manifest.json` for its hosts. Use
  another `--out` for a one-off check so it does not replace a full crawl.

## Output

Under `tmp/scrape-site/<host>/` (change the root with `--out`):

| Path | Holds |
|---|---|
| `pages/<path>.md` | One file per page: `url`, `title`, `description`, `lang`, `words`, then the text as markdown (headings, lists, tables, image alt text) |
| `site.md` | Every page in one file. `grep -n '^===== ' site.md` lists the pages |
| `shared.md` | Menus, headers and footers. Text repeated across pages is cut from the page files and kept here once |
| `manifest.json` | Every URL and what happened to it: `pages`, `errors`, `skipped`, `not_fetched`, `documents`, counts |
| `llms.txt`, `docs/` | The site's own llms files; downloaded documents (`--docs`) |
| `raw/` | Gzipped HTML cache. `--refresh` ignores it |

Link targets are dropped from the text to save tokens; `--links` keeps them
as `[text](url)`.

## Fallbacks

Use these only for what the script could not get. The comparison behind this
order is in `docs/tools/web-scraping-options.md`.

| Situation | Use |
|---|---|
| JavaScript pages | `--render chrome`: local headless Chrome, a throwaway profile, free |
| JavaScript pages, no Chrome on the machine | `--render jina`: r.jina.ai, free, no key, 20 requests a minute. It sends the page URLs to Jina |
| Another renderer | `--render 'cmd:<command> {url}'`: any command that prints the page's HTML or markdown |
| Site blocks every local attempt (bot protection) | Firecrawl: `curl -X POST https://api.firecrawl.dev/v2/scrape -H 'Content-Type: application/json' -d '{"url":"URL","formats":["markdown"]}'` works without a key for a few pages; a whole site needs a free account (1,000 pages a month). Ask the user before sending a client's URLs to a hosted service |
| Pages behind a login | Not this skill. Use the `pinchtab` skill, which drives the user's own Chrome; the domain must be on PinchTab's allowlist |

## Rules

- Run the script. Do not write a new crawler, loop WebFetch over pages, or
  open pages in a browser to copy text: each costs more and covers less.
- Do not read `raw/` or pipe HTML into the conversation.
- Keep the default pace (4 requests a second at most, slower when the server
  struggles). Do not raise `--workers` on a small site's server.
- The output folder is under `tmp/`, which is not committed. Move files
  somewhere durable only if the user asks.
