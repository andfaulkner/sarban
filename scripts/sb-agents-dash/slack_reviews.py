# Part of scripts/sb-agents-dash.py: Slack API, channel list, threads, review sync, GraphQL PR state.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

def slack_api_get(method, params, token, timeout=15):
    req = urllib.request.Request(
        f"{SLACK_API_URL}{method}?{urllib.parse.urlencode(params)}",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def slack_whoami(token, api_get=slack_api_get):
    """(label, err): "@user (team)" from auth.test, else the Slack error."""
    try:
        data = api_get("auth.test", {}, token)
    except Exception as exc:  # noqa: BLE001 - network/URL errors become a status line
        return "", _first_line(exc, "slack unreachable")
    if not data.get("ok"):
        return "", str(data.get("error") or "slack error")
    return f"@{data.get('user') or '?'} ({data.get('team') or '?'})", ""


def parse_review_request(text):
    """Parse a "PR review request" Slack post; None when it isn't one."""
    pr = PR_URL_RE.search(text or "")
    reviewers_line = REVIEWERS_LINE_RE.search(text or "")
    if not pr or not reviewers_line:
        return None
    requested_by = REQUESTED_BY_RE.search(text)
    return {
        "url": pr.group(0),
        "owner": pr.group(1),
        "repo": pr.group(2),
        "number": int(pr.group(3)),
        "reviewers": SLACK_USER_RE.findall(reviewers_line.group(1)),
        "requested_by": requested_by.group(1) if requested_by else "",
    }


def _slack_call(store, api_get, method, params, token):
    team_id = store["identity"].get("team_id")
    if team_id:
        params = {**params, "team_id": team_id}
    return api_get(method, params, token)


def slack_channels_cache_path():
    raw = os.environ.get("SB_AGENTS_SLACK_CHANNELS_CACHE", "").strip()
    return Path(raw) if raw else SLACK_CHANNELS_CACHE_FILE


def empty_channel_dir():
    return {"version": 1, "fetched_at": None, "user_id": "", "team_id": "", "channels": [],
            "enriched_at": None, "activity_sources": []}


def load_channel_dir(path=None):
    cache = empty_channel_dir()
    try:
        data = json.loads((path or slack_channels_cache_path()).read_text())
    except (OSError, ValueError):
        return cache
    if not isinstance(data, dict) or not isinstance(data.get("channels"), list):
        return cache
    for key in cache:
        if key in data and key != "channels":
            cache[key] = data[key]
    cache["channels"] = [c for c in data["channels"] if isinstance(c, dict) and c.get("id")]
    if not isinstance(cache["activity_sources"], list):
        cache["activity_sources"] = []
    return cache


def save_channel_dir(cache, path=None):
    path = path or slack_channels_cache_path()
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(cache))
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass


def clear_channel_dir(path=None):
    try:
        (path or slack_channels_cache_path()).unlink()
    except OSError:
        pass


def channel_activity(chan):
    """(source, epoch secs) from the strongest signal present, else None."""
    for source, key in (("you", "own_last_ts"), ("read", "last_read"),
                        ("updated", "updated"), ("created", "created")):
        if chan.get(key):
            return source, float(chan[key])
    return None


def sort_review_channels(channels, mode):
    by_name = sorted(channels, key=lambda c: (c.get("name") or "").lower())
    if mode != "activity":
        return by_name

    def key(chan):
        act = channel_activity(chan)
        return (act is None, -(act[1] if act else 0))

    return sorted(by_name, key=key)


def filter_review_channels(rows, query, haystack):
    kept = [r for r in rows if fuzzy_match(query, haystack(r))]
    if query:
        kept.sort(key=lambda r: fuzzy_rank(query, haystack(r)))
    return kept


def _epoch_or_none(value):
    try:
        return float(value) if value else None
    except (TypeError, ValueError):
        return None


def enrich_channel_activity(cache, token, user_id, api_get=slack_api_get, sleep=time.sleep,
                            progress=None, deadline_secs=180):
    """Fill own_last_ts (search.messages) and last_read (conversations.info) in place on
    cache["channels"]; returns the sources that worked. Partial results survive the deadline."""
    store = {"identity": {"team_id": cache.get("team_id") or ""}}
    channels = cache["channels"]
    by_id = {c["id"]: c for c in channels}
    sources = []
    started = time.monotonic()

    latest, search_ok = {}, False
    for page in range(1, SLACK_SEARCH_MAX_PAGES + 1):
        params = {"query": f"from:<@{user_id}>", "sort": "timestamp", "sort_dir": "desc",
                  "count": 100, "page": page}
        try:
            data = _slack_call(store, api_get, "search.messages", params, token)
        except Exception:  # noqa: BLE001 - search is best-effort
            break
        if not data.get("ok"):
            break
        search_ok = True
        messages = data.get("messages") or {}
        matches = messages.get("matches") or []
        if not matches:
            break
        for match in matches:
            cid = (match.get("channel") or {}).get("id")
            ts = _epoch_or_none(match.get("ts"))
            if cid and ts and ts > latest.get(cid, 0):
                latest[cid] = ts
        if page >= int((messages.get("paging") or {}).get("pages") or 1):
            break
    if search_ok:
        for cid, ts in latest.items():
            if cid in by_id:
                by_id[cid]["own_last_ts"] = ts
        sources.append("search")

    def read_marker(cid):
        for attempt in range(2):
            try:
                data = _slack_call(store, api_get, "conversations.info", {"channel": cid}, token)
            except urllib.error.HTTPError as exc:
                if exc.code != 429 or attempt:
                    return None
                try:
                    wait = int((exc.headers or {}).get("Retry-After") or 5)
                except (TypeError, ValueError):
                    wait = 5
                sleep(min(wait, 30))
                continue
            except Exception:  # noqa: BLE001
                return None
            if not data.get("ok"):
                return None
            return _epoch_or_none((data.get("channel") or {}).get("last_read"))
        return None

    got_read = False
    for done, chan in enumerate(channels, 1):
        if time.monotonic() - started > deadline_secs:
            break
        marker = read_marker(chan["id"])
        if marker is not None:
            chan["last_read"] = marker
            got_read = True
        if progress:
            progress(done, len(channels))
    if got_read:
        sources.append("last_read")
    cache["enriched_at"] = time.time()
    cache["activity_sources"] = sources
    return sources


def list_slack_channels(store, token, api_get=slack_api_get):
    """(channels, err): [{"name", "id", "is_private", "created", "updated", "last_read",
    "own_last_ts"}] for every channel the user is in, sorted by name. A non-ok page
    returns ([], error)."""
    found, cursor = [], ""
    for _ in range(SLACK_CONVERSATIONS_MAX_PAGES):
        params = {
            "types": "public_channel,private_channel", "exclude_archived": "true",
            "limit": 1000,
        }
        if cursor:
            params["cursor"] = cursor
        data = _slack_call(store, api_get, "users.conversations", params, token)
        if not data.get("ok"):
            return [], str(data.get("error") or "slack error")
        for chan in data.get("channels") or []:
            found.append({
                "name": chan.get("name") or chan.get("id") or "",
                "id": chan.get("id") or "",
                "is_private": bool(chan.get("is_private")),
                "created": _epoch_or_none(chan.get("created")),
                "updated": (_epoch_or_none(chan.get("updated")) or 0) / 1000 or None,
                "last_read": None,
                "own_last_ts": None,
            })
        cursor = (data.get("response_metadata") or {}).get("next_cursor") or ""
        if not cursor:
            break
    return sorted(found, key=lambda c: c["name"].lower()), ""


def _ensure_identity(store, token, user_id, api_get):
    """Fill identity once via auth.test + auth.teams.list; returns an error or ''."""
    ident = store["identity"]
    if ident.get("team_id") and (ident.get("user_id") or user_id):
        return ""
    auth = api_get("auth.test", {}, token)
    if not auth.get("ok"):
        return str(auth.get("error") or "slack error")
    team_id = auth.get("team_id") or ""
    teams = api_get("auth.teams.list", {}, token)
    if teams.get("ok") and teams.get("teams"):
        team_id = teams["teams"][0].get("id") or team_id
    ident.update({"user_id": auth.get("user_id") or "", "team_id": team_id})
    return ""


def _resolve_channels(store, names, token, api_get):
    """Resolve channel names to IDs; returns (unresolved_names, error)."""
    chans = store["channels"]
    pending = []
    for name in names:
        if name in chans:
            continue
        if SLACK_CHANNEL_ID_RE.match(name):
            chans[name] = {"id": name, "last_ts": ""}
        else:
            pending.append(name)
    if not pending:
        return [], ""
    cursor = ""
    for _ in range(SLACK_CONVERSATIONS_MAX_PAGES):
        params = {
            "types": "public_channel,private_channel", "exclude_archived": "true",
            "limit": 1000,
        }
        if cursor:
            params["cursor"] = cursor
        data = _slack_call(store, api_get, "users.conversations", params, token)
        if not data.get("ok"):
            return pending, str(data.get("error") or "slack error")
        for chan in data.get("channels") or []:
            if chan.get("name") in pending:
                chans[chan["name"]] = {"id": chan["id"], "last_ts": ""}
                pending.remove(chan["name"])
        cursor = (data.get("response_metadata") or {}).get("next_cursor") or ""
        if not cursor or not pending:
            break
    return pending, ""


def _slack_permalink(channel_id, ts):
    base = (_env_value("SLACK_WORKSPACE_URL") or "").strip().rstrip("/") or "https://app.slack.com"
    return f"{base}/archives/{channel_id}/p{ts.replace('.', '')}"


SLACK_PERMALINK_RE = re.compile(r"slack\.com/archives/([A-Z0-9]+)/p(\d{10})(\d{6})")
SLACK_THREAD_MAX_PAGES = 5
SLACK_MENTION_RE = re.compile(r"<([^<>]+)>")


def slack_thread_ref(pr):
    """(channel_id, thread_ts) for a PR row's Slack thread, or None."""
    m = SLACK_PERMALINK_RE.search(pr.get("slack_permalink") or "")
    if not m:
        return None
    return m.group(1), pr.get("slack_ts") or f"{m.group(2)}.{m.group(3)}"


def slack_api_post(method, params, token, timeout=15):
    req = urllib.request.Request(
        f"{SLACK_API_URL}{method}",
        data=urllib.parse.urlencode(params).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_slack_thread(channel_id, thread_ts, token, api_get=slack_api_get):
    """(messages oldest-first, err) for a thread via conversations.replies."""
    messages, cursor = [], ""
    try:
        for _ in range(SLACK_THREAD_MAX_PAGES):
            params = {"channel": channel_id, "ts": thread_ts, "limit": 200}
            if cursor:
                params["cursor"] = cursor
            data = api_get("conversations.replies", params, token)
            if not data.get("ok"):
                return [], str(data.get("error") or "slack error")
            messages.extend(data.get("messages") or [])
            cursor = (data.get("response_metadata") or {}).get("next_cursor") or ""
            if not data.get("has_more") or not cursor:
                break
    except Exception as exc:  # noqa: BLE001 - network/URL errors become a status line
        return [], _first_line(exc, "slack unreachable")
    messages.sort(key=lambda m: float(m.get("ts") or 0))
    return messages, ""


def slack_user_names(user_ids, token, cache, api_get=slack_api_get):
    """{id: display name} for `user_ids`; `cache` is filled in place."""
    for uid in user_ids:
        if uid in cache:
            continue
        name = uid
        try:
            data = api_get("users.info", {"user": uid}, token)
            if data.get("ok"):
                user = data.get("user") or {}
                profile = user.get("profile") or {}
                name = (
                    profile.get("display_name") or profile.get("real_name")
                    or user.get("name") or uid
                )
        except Exception:  # noqa: BLE001 - a failed lookup falls back to the raw id
            pass
        cache[uid] = name
    return {uid: cache[uid] for uid in user_ids}


def _slack_token_plain(body, names):
    target, _, label = body.partition("|")
    if target.startswith("@"):
        return "@" + (label or names.get(target[1:], target[1:]))
    if target.startswith("#"):
        return "#" + (label or target[1:])
    if target.startswith("!subteam^"):
        return label if label.startswith("@") else "@" + (label or "group")
    if target.startswith("!date^"):
        return label or target
    if target.startswith("!"):
        return "@" + (label or target[1:])
    return f"{label} ({target})" if label else target


def slack_text_to_plain(text, names):
    """Slack mrkdwn tokens (mentions, links, entities) to readable plain text."""
    out = SLACK_MENTION_RE.sub(lambda m: _slack_token_plain(m.group(1), names), text or "")
    out = out.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    return strip_control_chars(out, keep="\n")


def slack_message_author(msg, names):
    if msg.get("user"):
        return names.get(msg["user"], msg["user"])
    return msg.get("username") or (msg.get("bot_profile") or {}).get("name") or "bot"


def slack_thread_lines(messages, names, width, now):
    """Modal lines [(segments, attr)] for a thread, same shape as the Jira comments."""
    if not messages:
        return [([("(no messages)", "muted")], 0)]
    lines = []
    for msg in messages:
        age = _jira.age_text(float(msg.get("ts") or 0), now)
        lines.append(([(f"{slack_message_author(msg, names)} · {age}", "emphasis")], 0))
        for raw in slack_text_to_plain(msg.get("text"), names).split("\n"):
            for chunk in wrap_cells(raw, width - 2):
                lines.append(([("  ", ""), (chunk, "")], 0))
        for f in msg.get("files") or []:
            label = f.get("name") or f.get("title") or "file"
            lines.append(([("  ", ""), (f"[file: {label}]", "muted")], 0))
        reactions = msg.get("reactions") or []
        if reactions:
            summary = "  ".join(f":{r.get('name')}: {r.get('count', 0)}" for r in reactions)
            lines.append(([("  ", ""), (summary, "muted")], 0))
        lines.append(([("", "")], 0))
    return lines


def _thread_wins(prev, ts_val, is_request):
    if not prev:
        return True
    if prev.get("is_request") and not is_request:
        return False
    if is_request and not prev.get("is_request"):
        return True
    return ts_val > float(prev["ts"])


def _sync_channel(store, name, token, user_id, now, api_get):
    entry = store["channels"][name]
    floor = now.timestamp() - SLACK_REVIEW_LOOKBACK_DAYS * 86400
    last_ts = entry.get("last_ts") or ""
    oldest = last_ts if last_ts and float(last_ts) > floor else f"{floor:.6f}"
    newest = last_ts
    cursor = ""
    complete = False
    for _ in range(SLACK_HISTORY_MAX_PAGES):
        params = {"channel": entry["id"], "oldest": oldest, "limit": 200}
        if cursor:
            params["cursor"] = cursor
        data = _slack_call(store, api_get, "conversations.history", params, token)
        if not data.get("ok"):
            return str(data.get("error") or "slack error")
        for msg in data.get("messages") or []:
            ts = str(msg.get("ts") or "")
            try:
                ts_val = float(ts)
            except ValueError:
                continue
            if ts_val > float(newest or 0):
                newest = ts
            text = msg.get("text") or ""
            req = parse_review_request(text)
            permalink = _slack_permalink(entry["id"], ts)
            for url in {m.group(0) for m in PR_URL_RE.finditer(text)}:
                if _thread_wins(store["threads"].get(url), ts_val, req is not None):
                    store["threads"][url] = {
                        "channel": name, "ts": ts, "permalink": permalink,
                        "is_request": req is not None,
                    }
            if not req or user_id not in req["reviewers"]:
                continue
            prev = store["requests"].get(req["url"])
            if prev and float(prev["ts"]) >= ts_val:
                continue
            store["requests"][req["url"]] = {
                "channel": name, "ts": ts, "permalink": permalink,
                "requested_by": req["requested_by"],
            }
        cursor = (data.get("response_metadata") or {}).get("next_cursor") or ""
        if not data.get("has_more") or not cursor:
            complete = True
            break
    # History is newest-first, so advancing last_ts after a sync that ran out
    # of its page budget would skip the older pages for good: only advance
    # once every page was read, and let the next sync pick up where this one
    # stopped.
    if complete:
        entry["last_ts"] = newest
    return ""


def sync_slack_requests(store, channels, token, user_id, now=None,
                        api_get=slack_api_get):
    """Pull new channel history into store["requests"]. Returns an error or ''."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    try:
        err = _ensure_identity(store, token, user_id, api_get)
        if err:
            return err
        user_id = user_id or store["identity"].get("user_id", "")
        missing, err = _resolve_channels(store, channels, token, api_get)
        if err:
            return err
        for name in channels:
            if name in store["channels"]:
                err = _sync_channel(store, name, token, user_id, now, api_get)
                if err:
                    return err
        return f"unknown Slack channel: {missing[0]}" if missing else ""
    except Exception as exc:  # noqa: BLE001 - the dashboard must never crash on a fetch
        return _first_line(exc, "slack failed")


PR_STATE_GRAPHQL_FIELDS = (
    "headRefName reviewDecision mergeable "
    "reviewThreads(first:100) { totalCount nodes { isResolved } } "
    "commits(last:1) { nodes { commit { statusCheckRollup { state } } } }"
)


def _graphql_query(urls):
    parts = []
    for i, url in enumerate(urls):
        owner, repo, number = PR_URL_RE.search(url).groups()
        parts.append(
            f'p{i}: repository(owner:"{owner}", name:"{repo}") {{ '
            f"pullRequest(number: {int(number)}) {{ number url title isDraft "
            f"state createdAt updatedAt author {{ login }} "
            f"{PR_STATE_GRAPHQL_FIELDS} }} }}"
        )
    return "query { " + " ".join(parts) + " }"


def _graphql_pr_states(urls, runner):
    """{url: pullRequest dict or None}, or None when gh failed."""
    try:
        proc = runner(
            ["gh", "api", "graphql", "-f", f"query={_graphql_query(urls)}"],
            capture_output=True, text=True, timeout=30,
        )
        data = json.loads(proc.stdout or "{}").get("data")
    except Exception:  # noqa: BLE001 - treated as a gh failure by the caller
        return None
    if proc.returncode != 0 and not isinstance(data, dict):
        return None
    data = data or {}
    return {
        url: ((data.get(f"p{i}") or {}).get("pullRequest"))
        for i, url in enumerate(urls)
    }


def pr_state_fields(node):
    """
    CI / review / mergeability fields from a pullRequest GraphQL node.
    Every value is None (threads: 0) when the node lacks it, so old
    caches and partial responses render as "unknown", never crash.
    """
    node = node or {}
    threads = node.get("reviewThreads") or {}
    nodes = [t for t in (threads.get("nodes") or []) if isinstance(t, dict)]
    unresolved = sum(1 for t in nodes if t.get("isResolved") is False)
    total = threads.get("totalCount")
    if isinstance(total, int) and total > len(nodes):
        # beyond the first page we can't tell resolved from open: count them all
        unresolved += total - len(nodes)
    commits = (node.get("commits") or {}).get("nodes") or [{}]
    commit = (commits[0] or {}).get("commit") or {}
    rollup = commit.get("statusCheckRollup") or {}
    return {
        "head_ref": node.get("headRefName") or None,
        "review_decision": node.get("reviewDecision") or None,
        "mergeable": node.get("mergeable") or None,
        "ci": rollup.get("state") or None,
        "unresolved_threads": unresolved,
    }


def attach_pr_states(prs_by_kind, runner=subprocess.run):
    """
    Stamp pr_state_fields onto every PR dict (issues excluded), batching
    one gh GraphQL call per GRAPHQL_BATCH URLs. The same URL in several
    kinds gets stamped in each; a failed batch leaves its dicts untouched.
    """
    by_url = {}
    for kind in PR_KINDS:
        for pr in prs_by_kind.get(kind, []):
            url = pr.get("url") or ""
            if pr.get("is_issue") or not PR_URL_RE.search(url):
                continue
            by_url.setdefault(url, []).append(pr)
    urls = list(by_url)
    for start in range(0, len(urls), GRAPHQL_BATCH):
        batch = urls[start:start + GRAPHQL_BATCH]
        states = _graphql_pr_states(batch, runner)
        if states is None:
            continue
        for url in batch:
            node = states.get(url)
            if node is None:
                continue
            fields = pr_state_fields(node)
            for pr in by_url[url]:
                pr.update(fields)
    return prs_by_kind


pr_states_by_url = pr_lookup_by_url


def _pr_entry(pr, state, stamp):
    return {
        "title": pr.get("title") or "",
        "author": (pr.get("author") or {}).get("login") or "",
        "is_draft": bool(pr.get("isDraft")),
        "created": pr.get("createdAt") or "",
        "updated": pr.get("updatedAt") or "",
        "state": state, "checked_at": stamp,
    }


def _fallback_pr_entry(url, req, stamp):
    owner, repo, number = PR_URL_RE.search(url).groups()
    posted = _iso_utc(req["ts"])
    return {
        "title": f"{owner}/{repo}#{number} (review requested in #{req['channel']})",
        "author": "", "is_draft": False, "created": posted, "updated": posted,
        "state": "UNKNOWN", "checked_at": stamp,
    }


def refresh_slack_pr_state(store, gh_prs, now=None, runner=subprocess.run):
    """Fill store["prs"] for tracked requests, spending gh calls only when needed."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    stamp = _iso_utc(now.timestamp())
    known_open = {p["url"]: p for kind in PR_KINDS for p in gh_prs.get(kind, [])}
    prs = store["prs"]
    stale = []
    for url in store["requests"]:
        if url in known_open:
            item = known_open[url]
            prs[url] = {
                "title": item["title"], "author": item["author"],
                "is_draft": item["is_draft"], "created": item["created"],
                "updated": item["updated"], "state": "OPEN", "checked_at": stamp,
            }
        elif url not in prs or prs[url].get("state") in ("OPEN", "UNKNOWN"):
            stale.append(url)
    for start in range(0, len(stale), GRAPHQL_BATCH):
        batch = stale[start:start + GRAPHQL_BATCH]
        states = _graphql_pr_states(batch, runner)
        for url in batch:
            if states is None:
                if url not in prs:
                    prs[url] = _fallback_pr_entry(url, store["requests"][url], stamp)
            elif states[url] is None:
                prs[url] = {**prs.get(url, _fallback_pr_entry(
                    url, store["requests"][url], stamp)),
                    "state": "MISSING", "checked_at": stamp}
            else:
                pr = states[url]
                prs[url] = _pr_entry(pr, pr.get("state") or "UNKNOWN", stamp)


def slack_assigned_items(store):
    """PR dicts for tracked review requests that are still open (or unverified)."""
    items = []
    for url, req in store["requests"].items():
        entry = store["prs"].get(url)
        if not entry or entry.get("state") not in ("OPEN", "UNKNOWN"):
            continue
        owner, repo, number = PR_URL_RE.search(url).groups()
        items.append({
            "id": url, "kind": "assigned", "repo": f"{owner}/{repo}",
            "repo_short": repo, "number": int(number), "title": entry["title"],
            "url": url, "author": entry["author"], "is_draft": entry["is_draft"],
            "is_issue": False, "created": entry["created"],
            "updated": entry["updated"], "via": "slack",
            "slack_channel": req["channel"],
            "slack_permalink": req.get("permalink") or "", "slack_ts": req["ts"],
        })
    items.sort(key=lambda p: p["created"], reverse=True)
    return items


def merge_slack_assigned(prs, slack_items):
    """Fold Slack-sourced PRs into prs["assigned"]; my own PRs never qualify."""
    known = {p["url"] for p in prs.get("assigned", [])}
    known.update(p["url"] for p in prs.get("mine", []))
    extra = []
    for item in slack_items:
        if item["url"] not in known:
            known.add(item["url"])
            extra.append(item)
    prs["assigned"] = sorted(
        extra + prs.get("assigned", []), key=lambda p: p["created"], reverse=True
    )
    return prs


def attach_slack_threads(prs, store):
    """Stamp the known Slack thread onto every PR dict."""
    for kind in PR_KINDS:
        for pr in prs[kind]:
            info = store["threads"].get(pr["url"]) or store["requests"].get(pr["url"])
            if info:
                pr["slack_permalink"] = info.get("permalink") or ""
                pr["slack_channel"] = info["channel"]
                pr["slack_ts"] = info["ts"]
    return prs
