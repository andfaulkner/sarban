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
model in the loop: it picks the scope, crawls, retries what failed, renders
JavaScript pages and writes markdown files. Python 3.10+, standard library
only. You run `auto`, read its status and do what `next` says.

Below, `$S` is that script, under the "Base directory for this skill" shown
when the skill loads (e.g. `.claude/skills/scrape-site/scripts/scrape_site.py`).
In a Sarban workspace, `./sb scrape-site <url> ...` is the same as `auto`.

## Steps

1. **Run it.** Set the Bash `timeout` to `600000`, or use `run_in_background`
   (do that for several sites). In a sandboxed session, list each site's hosts,
   with and without `www.`, in `allowed_domains`.

   ```bash
   python3 $S auto https://example.com/ https://other.example.org/en/home
   ```

   Choose no flags unless the user asked for something under Scope, or named
   a folder: then add `--out <folder>` (each site goes in `<folder>/<host>/`).
   Options may go before or after the URLs. A relative `--out` is under the
   folder you run from, and so is the `command` in `next`: run both from the
   same folder.

   Inside a sandbox the run may print `headless Chrome did not start`. That is
   expected: `result.json` then says how to get the JavaScript pages.

2. **Read the `RESULT` line** for each site:
   `RESULT <status> [reasons] -> <out>/result.json`. Status is `complete`
   (exit 0), `partial` (3), `blocked` (4) or `failed` (5), so a non-zero exit
   is not a crash.

3. **Follow `next`** in `result.json`: one entry per reason, with `needs`,
   `say` and usually `command`.

   | `needs` | Do this |
   |---|---|
   | `none` | Nothing. Mention it in the report |
   | `rerun` | Run `command` once |
   | `allowed_domains` | Run `command` once, with the hosts listed in the Bash call's `allowed_domains` |
   | `sandbox_off` | Run `command` once, with the sandbox off |
   | `install_browser`, `user_decision`, `user_permission` | Do not act. Put `say` and `command` (if any) in the report for the user |

   If the same reason comes back after its one run, report it. Re-runs are
   cheap: fetched pages come from the cache in `raw/`.

4. **Report** where the files are, the status, pages and words, the scope used
   (`result.json` `scope`), and what `next` left to the user. Mention paths
   skipped for `robots.txt`, linked documents (`--docs` downloads them) and a
   saved `llms.txt` if there are any. Read page text only if the task needs it,
   by `grep` or single files under `pages/`; `site.md` is often over 100,000
   tokens.

## Scope

`auto` takes the whole host (`www.` or not) when it fits the 300-page cap or
the start URL is a home page; otherwise only the start URL's path or its parent
folder. Add these only when the user asks:

- `--prefix /path`: just that section, also on a small host. Use it when the
  user says "only this section"; a deep URL alone still gets the whole host
  if the host fits the cap.
- `--exclude REGEX` / `--include REGEX`: e.g. `--exclude '/(fr|de)/'`.
- `--subdomains`, `--page-only`, `--urls-file FILE`, `--docs`, `--max-pages N`.
- `--hosted-ok`: lets Jina Reader render JavaScript pages if no local browser
  works. It sends Jina the page URLs.

Options apply to every URL in a command. Each run rewrites `pages/`, `site.md`
and the JSON files for its hosts; use another `--out` for a one-off check.

## Output

Under `tmp/scrape-site/<host>/` (change the root with `--out`):

| Path | Holds |
|---|---|
| `pages/<path>.md` | One file per page: `url`, `title`, `description`, `lang`, `words`, then the text as markdown (headings, lists, tables, image alt text) |
| `site.md` | Every page in one file. `grep -n '^===== ' site.md` lists the pages |
| `shared.md` | Menus, headers and footers. Text repeated across pages is cut from the page files and kept here once |
| `result.json` | `status`, `reasons`, `next`, `scope`, `steps`, counts, `content_sha256` |
| `manifest.json` | Every URL and what happened to it: `pages`, `errors`, `skipped`, `not_fetched`, `documents`, counts |
| `llms.txt`, `docs/` | The site's own llms files; downloaded documents (`--docs`) |
| `raw/` | Gzipped HTML cache. `--refresh` ignores it |

Link targets are dropped from the text to save tokens; `--links` keeps them
as `[text](url)`.

## Fallbacks

Only for what `auto` could not get, and as the user decides. The comparison is
in `docs/tools/web-scraping-options.md`. `--render` is a `crawl` flag.

| Situation | Use |
|---|---|
| JavaScript pages | `--render chrome`: local headless Chrome, a throwaway profile, free |
| JavaScript pages, no Chrome on the machine | `--render jina`: r.jina.ai, free, no key, 20 requests a minute. It sends the page URLs to Jina |
| Another renderer | `--render 'cmd:<command> {url}'`: any command that prints the page's HTML or markdown |
| Site blocks every local attempt (bot protection) | Firecrawl: `curl -X POST https://api.firecrawl.dev/v2/scrape -H 'Content-Type: application/json' -d '{"url":"URL","formats":["markdown"]}'` works without a key for a few pages; a whole site needs a free account (1,000 pages a month). Ask the user before sending a client's URLs to a hosted service |
| Pages behind a login | Not this skill. Use the `pinchtab` skill, which drives the user's own Chrome; the domain must be on PinchTab's allowlist |

## By hand

- `python3 $S probe <url>`: page count, sections and a suggested command,
  without crawling.
- `python3 $S crawl <url> ...`: no scope rule (whole host unless `--prefix`)
  and no recoveries. Takes `auto`'s options except `--hosted-ok`, plus
  `--render chrome|jina|cmd:…`, `--render-all` and `--browser-ua`.
  `--help` lists them all.

## Rules

- Pass `--ignore-robots` only when the user says the site is theirs or they have
  permission.
- Run the script. Do not write a new crawler, loop WebFetch over pages, or
  open pages in a browser to copy text: each costs more and covers less.
- Do not read `raw/` or pipe HTML into the conversation.
- Keep the default pace (4 requests a second at most, slower when the server
  struggles). Do not raise `--workers` on a small site's server.
- The output folder is under `tmp/`, which is not committed. Move files
  somewhere durable only if the user asks.
