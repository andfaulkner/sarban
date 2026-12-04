# Scraping a whole site's text: options compared

Checked on 2026-12-03 for the `/scrape-site` skill. The job: save all the text of a public site of 20 to 500 pages as markdown, for as little money and as few model tokens as possible. Prices and limits are from each vendor's own pages on that date; "unverified" means the page did not say.

## What the skill uses, and why

| Tier | Tool | When |
|---|---|---|
| 1 | `scrape_site.py` (this repo, Python standard library) | Always first. Plain HTTP, no model in the loop, nothing to install |
| 2 | Local headless Chrome, `--render chrome` | Pages built by JavaScript |
| 3 | Jina Reader, `--render jina` | JavaScript pages on a machine with no Chrome |
| 4 | Firecrawl | Sites that block every local attempt |

A local script won tier 1 because the four test sites all serve their text in plain HTML, and because every hosted or browser option costs either dollars per page or model tokens per page. The script is our own, not trafilatura or Crawl4AI, for three reasons found in testing:

- **Coverage.** A sitemap alone misses pages. On aquilab.com the sitemap lists 62 French pages and no English ones; trafilatura's sitemap mode saved 61 pages, the script saved 144 (76 English) by also following links. The script merges four sources: sitemaps from `robots.txt`, the WordPress REST API, `llms.txt`, and links.
- **No install.** This machine runs Python 3.15 with no `pip` packages and no `uv`. Trafilatura needs lxml; Crawl4AI and Playwright need a 300 MB Chromium download. The script runs on a bare Python 3.10+.
- **All text, stored once.** Main-content extractors (trafilatura, readability, defuddle, Jina) drop text they judge to be boilerplate, and sometimes drop real content: trafilatura lost section headings and a call to action on a product page, Jina lost a "Latest news" block. The script keeps every block, and moves text repeated across pages (menus, footers) into one `shared.md`.

## One command

`./sb scrape-site <url> [url ...]` (the script's `auto` command) does the whole job and writes `result.json` per site: a `status`, the reasons for anything short of complete, and what to do next.

It decides:

- **Scope.** The whole host if it fits the page cap or the start URL is a home page (a locale's home page gives that locale); otherwise the start path, or its parent folder.
- **Refused pages.** Tried again with a browser User-Agent.
- **Failed pages.** Up to two more passes.
- **JavaScript pages.** Rendered with local headless Chrome, if it passes a self-test.

It leaves to a person: raising the page cap, ignoring `robots.txt`, sending URLs to a hosted service (`--hosted-ok`, Firecrawl), installing a browser and turning the sandbox off.

## Results on the example sites

Measured on 2026-12-04 with `auto` and no options: one `./sb scrape-site` command for all five URLs, inside the Claude Code sandbox, cold cache. `auto` chose every scope itself.

| Start URL | Platform | Scope `auto` chose | Pages saved | Words | Time | Status |
|---|---|---|---|---|---|---|
| `realizemed.com/` | Static site on S3 | Whole host (86 known URLs) | 86 | 269,000 | 49 s | `complete`. Sitemap covers it. Publishes `llms.txt` plus JSON and CSV data files |
| `www.aquilab.com/en/home` | Ibexa | Whole host (87 known) | 142, then the 300-fetch cap (10 left) | 50,100 | 141 s | `partial`: cap, 5 dead links (404), 1 page the proxy cut off. A second run got that page: 143 |
| `www.gehealthcare.com/en/products/software/mim-software` | Adobe Experience Manager | `start_path` `/en/products/software/mim-software` (34 of 15,094 known) | 34 | 16,100 | 25 s | `complete`. Links 5 PDFs; `--docs` saves them as text |
| `xinapse.com/` | WordPress | Whole host (32 known before the crawl) | 297, then the cap (79 left) | 183,000 | 316 s | `partial`: cap. Slow server. Most pages are an online manual that no sitemap lists |
| `quotes.toscrape.com/js/` | JavaScript demo | Whole host (3 known) | 203 | 29,800 | 58 s | `partial`: 24 shell pages; headless Chrome cannot start in the sandbox. The `next` command with the sandbox off: `complete`, 212 pages, the 10 `/js/` pages rendered with their quotes |

The same command run again read everything from `raw/`: 27 s for all five, the same `content_sha256` on every site whose first run left no error, and no requests on three of them. aquilab.com fetched the one page that had failed. gehealthcare.com asked again for `llms.txt` and `llms-full.txt`: answers that refuse or fail are not cached.

Compared with the first measurements (2026-12-03, `crawl` by hand with the prefix chosen from `probe`): aquilab.com saved 142 instead of 144 because two news pages that returned 404 then now answer, and their copies under other URLs use up fetches before the cap. xinapse.com saved 297 instead of 288, because `auto` retries failed pages twice more.

`--hosted-ok` on quotes.toscrape.com/js/ alone, inside the sandbox, rendered the shell pages through Jina Reader (`complete`, 203 pages). Jina at first served the start page from its own cache, as it was before the scripts ran (38 words); the script now asks Jina for a fresh render (`X-No-Cache`), which returns the quotes (206 words).

The sandbox's network proxy cuts many responses short (252 retries on xinapse.com; the same requests outside the sandbox had no errors). The script detects a short body and retries at once, so the times above are worst cases.

## Local crawlers and extractors

| Tool | Whole site | JavaScript | Verdict |
|---|---|---|---|
| trafilatura (7.3k stars) | Sitemap and feeds only; `--crawl` just lists links | No | Good extractor, tested here. Sitemap-only coverage, a 5 s default pause per request (6 min for 61 pages), needs lxml |
| Crawl4AI (88k stars) | Yes, `crwl <url> --deep-crawl bfs` | Yes | The best local choice if most target sites needed a browser. Heavy install (Chromium), not tested here |
| Scrapling (108k stars) | Yes, spiders in Python; no crawl CLI found | Yes | Strong on bot evasion; you still write the spider |
| Scrapy, Crawlee, Colly | Yes | Varies | Frameworks: you write the crawler and the HTML-to-text step |
| wget `--mirror`, httrack + pandoc or markitdown | Yes | No | Works, but keeps every menu on every page and needs two tools |
| sitefetch, gpt-crawler, webclaw | Yes | Some | Small projects; no clear gain over the script |
| readability, defuddle, newspaper4k, markitdown, html2text, turndown | No, one page | No | Converters. Useful inside a crawler, not a crawler |
| katana | URL list only | Optional | Finds URLs, extracts no text |

## Browser tools (the render step)

| Tool | Verdict |
|---|---|
| Headless Chrome, `--dump-dom` | **Chosen.** Already installed, one command per page, prints the rendered HTML, throwaway profile, 1 to 6 s a page. Must run outside the Bash sandbox |
| PinchTab (10.6k stars) | The workspace's browser tool, but its config here allows only local hosts and Slack and has `eval` turned off, so it cannot fetch arbitrary sites without the user widening its security settings. Still the right tool for pages behind a login |
| Playwright MCP / CLI, Chrome DevTools MCP, agent-browser, browser-use | Driven by the model one page at a time: thousands of tokens a page. Wrong shape for a 300-page job. Not tested here |
| Lightpanda, Obscura | Light headless browsers with a `fetch --dump` command. A possible swap for Chrome through `--render 'cmd:…'`. Not tested here |
| Puppeteer MCP | Archived in May 2025 |

## Hosted services

A 300-page crawl after the free allowance, from the vendors' price pages.

| Service | No key | Free account | 300 pages after that | Whole site in one call | Notes |
|---|---|---|---|---|---|
| Jina Reader | Yes, 20 requests a minute | 10M tokens | about $0.05 (unverified) | No, one URL | **Tier 3.** One GET returns text; renders JavaScript. 5-minute cache |
| Firecrawl | Scrape only, small daily cap | 1,000 pages a month | $19 a month plan | Yes | **Tier 4.** Retries blocked pages on better proxies at no extra cost. Got the GE Healthcare page that Akamai refused to plain curl in one test |
| markdown.new | Yes, 500 requests a day | Free | Free | Yes, up to 500 pages | Operator unnamed; crawl results are public by job ID for 14 days |
| Cloudflare Browser Run `/crawl` | No | 5 crawls a day, 100 pages each | $0.09 a browser hour | Yes | Its docs say it does not get past bot protection |
| Cloudflare Markdown for Agents (`Accept: text/markdown`) | Yes | Free | Free | No | Only on sites whose owner turned it on. None of the four test sites has |
| Tavily crawl | No | 1,000 credits a month | $0.72 to $1.20 | Yes | 150 s cap per call |
| Exa contents | No | $10 credit a month | $0.30 | 100 URLs a call | Serves its own index copy by default |
| Apify website-content-crawler | No | $5 a month | $0.15 to $1.50 | Yes | |
| Spider.cloud | No | Unverified | $0.01 to $0.05, $5 minimum | Yes | |
| Bright Data Web Unlocker | No | 5,000 requests a month | $0.45 | No | Best for hard bot protection: CAPTCHA solving included, pay per success. Returns HTML |
| ScrapingBee, ScraperAPI, Zyte | No | 1,000 credits or $5 | $19 to $49 a month plans | Mostly no | Proxy services; rendering and bot bypass cost extra credits |
| Parallel `web_fetch` MCP | Yes, limit unpublished | | $0.30 | 20 URLs a call | Serves a cached copy |

## Free sources the script reads before fetching pages

- `robots.txt` `Sitemap:` lines, then `/sitemap.xml`, `/sitemap_index.xml`, `/wp-sitemap.xml`
- WordPress REST API: `/wp-json/wp/v2/types`, then each type's list, 100 links a call
- `/llms.txt` and `/llms-full.txt` (about 6 to 9% of top sites publish one)
- Next.js and Nuxt page data embedded in the HTML, used when a page has no other text

Not used: the Wayback Machine and Common Crawl indexes (old copies), and Shopify, Squarespace or Drupal JSON endpoints (not verified).

## Claude Code plugins and skills seen

The official plugin marketplace has `firecrawl`, `tavily`, `exa`, `brightdata-plugin`, `zyte-web-data`, `browser-use`, `chrome-devtools-mcp` and `playwright`; skills.sh has `firecrawl/cli` (crawl, map, download) and `apify-ultimate-scraper`. All wrap a paid hosted service or a model-driven browser. `anthropics/skills` has no scraping skill.
