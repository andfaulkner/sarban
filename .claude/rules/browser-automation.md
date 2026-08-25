Use PinchTab CLI (`pinchtab`) for all browser automation - reading web pages, scraping documentation, filling forms, verifying staging UI, running JavaScript in page context. PinchTab uses accessibility-tree snapshots instead of screenshots, consuming ~800 tokens/page vs 10,000+ for screenshot-based tools.

Key commands:
- `pinchtab nav <url>` - navigate
- `pinchtab snap --interactive --max-tokens 2000` - read interactive elements
- `pinchtab snap --diff` - read only what changed since last snapshot
- `pinchtab text` - extract full page text
- `pinchtab click "label"` - click by visible text or element ref
- `pinchtab fill <ref|selector> "value"` - fill form fields (takes element ref like `e25` or CSS selector, NOT visible text)
- `pinchtab eval 'expression'` - run JavaScript
- `pinchtab console` - read console output (pipe through `grep ERROR` to filter)
- `pinchtab network` - list network requests (no built-in filter flag)
- `pinchtab tab` - list open tabs
- `pinchtab wait --text "expected" --timeout 5000` - wait for content
- `pinchtab frame --name "iframe"` / `pinchtab frame --top` - scope into iframes

PinchTab connects to a local server (localhost:9867), which the Bash sandbox blocks. Run PinchTab commands with sandbox disabled.

PinchTab reuses real Chrome profiles, so staging auth and Slack sessions are already available. Do not use Claude-in-Chrome (`mcp__claude-in-chrome__*`) or Puppeteer MCP for tasks that PinchTab handles.
