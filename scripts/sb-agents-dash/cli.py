# Part of scripts/sb-agents-dash.py: the command line: _build_args ... main.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── CLI ────────────────────────────────────────────────────────────────────

def _build_args():
    p = argparse.ArgumentParser(prog="sb-agents-dash")
    p.add_argument("--render", action="store_true")
    p.add_argument("--render-json", action="store_true")
    p.add_argument("--render-transcript", default="",
                   metavar="SESSION_ID_OR_PATH")
    p.add_argument("--sort", default="date",
                   choices=SORT_MODES)
    p.add_argument("--group", default="none",
                   choices=GROUP_MODES)
    p.add_argument("--filter", default="")
    p.add_argument("--tab", default=TAB_JOBS, choices=TABS,
                   help="Tab to start on (default: jobs)")
    p.add_argument("--expand-chains", action="store_true")
    p.add_argument("--expand-groups", action="store_true")
    p.add_argument("--expand-prs", action="store_true",
                   help="With --tab prs: expand every PR that has linked jobs")
    p.add_argument("--expand-job-prs", action="store_true",
                   help="Expand linked PRs under every job")
    p.add_argument("--prs-from-cache", action="store_true",
                   help="With --tab prs: read the on-disk PR cache, not gh")
    p.add_argument("--jira-from-cache", action="store_true",
                   help="With --tab jira: read the on-disk Jira cache, no HTTP")
    p.add_argument("--hyperlinks", default="auto",
                   choices=["auto", "always", "never"],
                   help="With --tab jira: OSC 8 links on ticket keys")
    p.add_argument("--color", default="auto",
                   choices=["auto", "always", "never"],
                   help="With --tab jira: ANSI colours")
    p.add_argument("--width", type=int, default=None,
                   help="With --tab jira: render rows for N columns (default: the terminal "
                        "width on a tty, else unlimited)")
    p.add_argument("--jobs-dir", default="")
    p.add_argument("--sidecar", default="")
    p.add_argument("--archive-dir", default="")
    p.add_argument("--archive-log", default="")
    p.add_argument("--resume-file", default="",
                   help="Temp file for bash-wrapper hand-off commands")
    p.add_argument("--select", default="",
                   help="Job ID to pre-select on launch (cursor lands here)")
    p.add_argument("--open", default="",
                   help="Job ID to attach to straight away (as if opened "
                        "from the table); ← then returns to the dashboard")
    return p


def _resolve_dash_paths(args):
    jobs_dir = Path(
        os.environ.get("SB_AGENTS_JOBS_DIR", "")
        or args.jobs_dir
        or str(_helper.DEFAULT_JOBS_DIR)
    )
    sidecar = Path(
        os.environ.get("SB_AGENTS_SIDECAR", "")
        or args.sidecar
        or str(_helper.DEFAULT_SIDECAR)
    )
    archive_dir = Path(
        os.environ.get("SB_AGENTS_ARCHIVE_DIR", "")
        or args.archive_dir
        or str(_helper.DEFAULT_ARCHIVE_DIR)
    )
    archive_log = Path(
        os.environ.get("SB_AGENTS_ARCHIVE_LOG", "")
        or args.archive_log
        or str(_helper.DEFAULT_ARCHIVE_LOG)
    )
    return jobs_dir, sidecar, archive_dir, archive_log


def write_panel_note(path):
    """Inside the panel host: save the current exception's traceback to
    `path` (SB_AGENTS_PANEL_NOTE). The pane closes as soon as the dashboard
    exits, so `scripts/sb-agents` prints the note once the terminal is back."""
    if not path:
        return
    import traceback

    try:
        with open(path, "w") as f:
            f.write("sb agents: the dashboard crashed\n")
            f.write(traceback.format_exc())
    except OSError:
        pass


def main():
    parser = _build_args()
    args = parser.parse_args()

    if args.render_transcript:
        target = args.render_transcript
        path = target if os.path.isfile(target) else find_transcript(target)
        if not path:
            print(f"No transcript found for {target}", file=sys.stderr)
            sys.exit(1)
        for text, style in wrap_transcript(parse_transcript(path), 100):
            print(f"{style:9s}|{text}" if style != "body" else f"         |{text}")
        return

    paths = _resolve_dash_paths(args)
    jobs_dir, sidecar_path = paths[0], paths[1]

    if (args.render or args.render_json) and args.tab == TAB_JIRA:
        cache = _jira.load_jira_cache()
        config = _jira.load_columns_config()
        if args.jira_from_cache:
            if not cache.get("synced_at"):
                print("No Jira cache yet - open ./sb agents and press 3",
                      file=sys.stderr)
        else:
            email, token = _jira.jira_credentials(_helper.env_value)
            if not (email and token):
                print("jira: set JIRA_EMAIL / JIRA_API_TOKEN in .env",
                      file=sys.stderr)
                sys.exit(1)
            client = _jira.JiraClient(_jira.jira_base_url(_env_value), email, token)
            result = _jira.perform_sync(client, cache, "full", config)
            cache, _, summary = _jira.apply_sync_result(
                cache, result, time.time()
            )
            if not result["ok"]:
                print(summary, file=sys.stderr)
        prefs = _load_dash_prefs()
        jobs = _helper.read_jobs(jobs_dir)
        sidecar = _helper.load_sidecar(sidecar_path)
        cached_prs = load_prs_cache()
        prs = cached_prs[0] if cached_prs else {k: [] for k in PR_KINDS}
        _by_job, _by_pr, abbrevs, _sources = pr_links_and_abbrevs(
            jobs, sidecar, load_pr_links_cache(), prs, load_repo_abbrev_overrides()
        )
        jira_links = _jira.jira_links_map(
            jobs, sidecar, cache["issues"].values(), prs,
            name_of=_helper.display_name, branch_of=branch_of_cwd,
        )
        links = jira_card_links_from(
            jira_links, jobs, pr_lookup_by_url(prs), abbrevs,
            _helper.build_activity_map(jobs)[0],
        )
        board = _jira.build_board(
            cache["issues"].values(), config, links=links,
            hidden=prefs.get("jira_hidden_columns", []),
            filter_query=args.filter, ghosts=cache.get("ghosts"),
            hidden_keys=cache.get("hidden"), ghost_session=(),
            ghost_ttl_mins=_jira.jira_ghost_ttl_mins(prefs),
            sort_mode=_jira.jira_sort_mode(prefs),
            hide_empty=_jira.jira_hide_empty(prefs),
            pins=_jira.load_jira_pins(jobs_dir), collapsed=(),
            groups=_jira.load_jira_groups(jobs_dir),
            identity=cache.get("identity"),
        )
        if args.render_json:
            print(json.dumps(
                {c["id"]: c["cards"] for c in board["columns"]}, indent=2
            ))
        else:
            hyper = args.hyperlinks == "always" or (
                args.hyperlinks == "auto" and sys.stdout.isatty()
            )
            use_ansi = args.color == "always" or (
                args.color == "auto" and sys.stdout.isatty()
                and not os.environ.get("NO_COLOR")
            )
            stale_days = _jira.jira_stale_days(prefs)
            groups = [
                g._replace(folded=False)
                for g in _jira.build_groups(board, time.time(), stale_days)
            ]
            longest = max(
                (len(c["key"]) for g in groups for c in g.cards), default=0
            )
            width = args.width or (
                shutil.get_terminal_size().columns if sys.stdout.isatty() else None
            )
            text = _jira.format_list_plain(
                groups, max(8, min(14, longest)), width=width,
                hyperlinks=hyper, ansi=use_ansi, stale_days=stale_days,
            )
            if text:
                print(text)
        return

    if (args.render or args.render_json) and args.tab == TAB_DOCKER:
        snapshot = _docker.fetch_snapshot({}, {}, True)
        if snapshot.error:
            print(snapshot.error, file=sys.stderr)
            sys.exit(1)
        pins = set(_docker.load_docker_pins())
        shown = _docker.sort_containers(
            _docker.filter_containers(snapshot.containers, args.filter),
            "name", False, pins,
        )
        if args.render_json:
            print(json.dumps([c._asdict() for c in shown], indent=2))
        else:
            running = sum(_docker.is_running(c) for c in snapshot.containers)
            total = len(snapshot.containers)
            print(
                f"Docker — {total} containers ({running} running, "
                f"{total - running} stopped)\n"
            )
            print(_docker.format_plain_header())
            print("─" * 98)
            for c in shown:
                print(_docker.format_container_plain(c, c.name in pins))
            if shown:
                print(_docker.format_totals(shown))
        return

    if (args.render or args.render_json) and args.tab == TAB_PRS:
        if args.prs_from_cache:
            cached = load_prs_cache()
            if not cached:
                print("No PR cache yet - open ./sb agents and press 2 (or r) to fetch.",
                      file=sys.stderr)
            prs = cached[0] if cached else {k: [] for k in PR_KINDS}
        else:
            prs, err, slack_err = fetch_all_prs()
            if slack_err:
                print(f"slack: {slack_err}", file=sys.stderr)
            if err:
                print(f"gh error: {err}", file=sys.stderr)
            else:
                save_prs_cache(prs)
        pr_pinned, pr_current, pr_active = read_pr_pins(jobs_dir)
        jobs = _helper.read_jobs(jobs_dir)
        sidecar = _helper.load_sidecar(sidecar_path)
        by_job, by_pr, abbrevs, sources = render_pr_links(jobs, sidecar, prs)
        enriched = [
            enrich_job(j, sidecar, set(), None, None, None, by_job, abbrevs,
                       sources, pr_by_url=pr_lookup_by_url(prs))
            for j in jobs
        ]
        rows = build_pr_rows(
            prs, args.filter, pinned=pr_pinned, current=pr_current,
            active=pr_active,
            job_links=by_pr, jobs_by_id={e["id"]: e for e in enriched},
            expanded_prs=set(by_pr) if args.expand_prs else (),
            job_sources=sources,
        )
        if args.render_json:
            print(json.dumps(rows, indent=2))
        else:
            for r in rows:
                print(format_pr_row_plain(r))
        return

    jobs = _helper.read_jobs(jobs_dir)
    sidecar = _helper.load_sidecar(sidecar_path)
    pins = _helper.read_pins(jobs_dir)
    pin_set = set(pins)
    groups = _helper.read_groups(jobs_dir)
    expanded_groups = (
        {g["id"] for g in groups} if args.expand_groups else set()
    )

    expanded = set()
    if args.expand_chains:
        for j in jobs:
            m = _helper.match_chain(j.get("name", ""))
            if m:
                expanded.add(m.group(1).strip())

    if args.render or args.render_json:
        cached_prs = load_prs_cache()
        by_job, _by_pr, abbrevs, sources = render_pr_links(
            jobs, sidecar, cached_prs[0] if cached_prs else {}
        )
        min_conf = _load_dash_prefs().get("pr_link_min_confidence")
        cluster_groups = _load_group_clustering()
        flat = _load_flat_view()
        render_jobs = jobs
        if _load_only_chains():
            match_chain = _helper.match_chain
            chain_ids, parent_ids = set(), set()
            for j in render_jobs:
                jid = j["_id"]
                if match_chain(j.get("name", "")):
                    chain_ids.add(jid)
                    lb = (sidecar.get(jid) or {}).get(_helper.LAUNCHED_BY_KEY, "")
                    if lb:
                        parent_ids.add(lb)
            keep = chain_ids | parent_ids
            render_jobs = [j for j in render_jobs if j["_id"] in keep]
        elif _load_only_queues():
            bases = queue_base_ids(_helper.read_queue(jobs_dir))
            render_jobs = [j for j in render_jobs if j["_id"] in bases]
        elif _load_only_groups():
            grouped_ids = set()
            for g in groups or []:
                grouped_ids.update(g.get("jobs", []))
            render_jobs = [j for j in render_jobs if j["_id"] in grouped_ids]
        rows = prepare_rows(
            render_jobs, sidecar, pin_set,
            current_set=set(read_current(jobs_dir)),
            active_set=set(read_active(jobs_dir)),
            sort_key=args.sort,
            group_mode=effective_group_mode(args.group, flat),
            filter_query=args.filter,
            manual_order=read_order(jobs_dir),
            prioritize=_load_prioritize(),
            expanded_chains=expanded,
            mem_map=build_mem_map(jobs),
            groups=groups,
            expanded_groups=expanded_groups,
            pr_links=by_job,
            pr_abbrevs=abbrevs,
            pr_sources=sources,
            pr_min=min_conf if min_conf in PR_LINK_MIN_CHOICES else "any",
            expanded_job_prs=(
                {j["_id"] for j in jobs} if args.expand_job_prs else set()
            ),
            pr_titles=pr_titles_from_prs(cached_prs[0] if cached_prs else {}),
            collapsed_pr_groups=_load_collapsed_pr_groups(),
            collapsed_sections=_load_collapsed_sections(),
            pr_by_url=pr_lookup_by_url(cached_prs[0] if cached_prs else {}),
            cluster_groups=False if flat else cluster_groups,
            name_display=_load_name_display(),
            queue=_helper.read_queue(jobs_dir),
        )
        if args.render_json:
            safe_rows = []
            for r in rows:
                if r["kind"] in (ROW_SEPARATOR, ROW_BLOCK_END):
                    continue
                sr = {k: v for k, v in r.items()}
                if "tags" not in sr:
                    sr["tags"] = []
                safe_rows.append(sr)
            print(json.dumps(safe_rows, indent=2))
        else:
            hidden = set(_load_dash_prefs().get("hidden_columns", []))
            for r in rows:
                print(format_row_plain(
                    r, hidden=hidden,
                    show_group=flat or group_column_shown(args.group, cluster_groups),
                ))
        return

    open_id = args.open or ""
    hosted = _panel.in_host()
    held_entry = (
        _helper.held_job_ids(_helper.read_queue(jobs_dir)).get(open_id)
        if open_id else None
    )
    if held_entry:
        # A held job stays frozen until its queue reaches it: no attach and
        # no resume. Start the dashboard on its row inside the queue instead.
        args.select = args.select or f"{_helper.QUEUE_PREFIX}{held_entry['id']}"
        open_id = ""
    if open_id and args.resume_file and (jobs_dir / open_id).is_dir() and not hosted:
        # `sb agents --open <id>` (notification clicks): hand off to the
        # supervised `claude attach` before drawing anything, exactly as
        # if the job had been opened from the table. The wrapper loop
        # relaunches the dashboard with the job selected on the way back.
        write_handoff(args.resume_file, open_id, job_cwd(jobs_dir, open_id))
        sys.exit(Dashboard.EXIT_HANDOFF)

    if not sys.stdin.isatty():
        print("Not a terminal — use --render or --render-json",
              file=sys.stderr)
        sys.exit(1)

    # ncurses waits ESCDELAY ms after a bare ESC for a sequence
    # continuation; the 1000ms default makes Esc feel dead and swallows
    # Esc-then-key presses. 25ms still catches terminal-emitted bursts
    # (alt-arrows etc.), which arrive within a millisecond.
    os.environ.setdefault("ESCDELAY", "25")

    resume_file = args.resume_file or ""
    select_id = args.select or open_id
    # In the panel host `--open` starts the dashboard as usual and opens the
    # job in the side panel after the first draw.
    panel_open = open_id if hosted and (jobs_dir / open_id).is_dir() else ""
    handoff = [False]

    def curses_main(stdscr):
        dash = Dashboard(
            stdscr, paths,
            resume_file=resume_file or None,
            select_id=select_id,
            tab=args.tab,
            open_id=panel_open,
        )
        dash.run()
        handoff[0] = dash.handoff_exit

    # Make sure Ctrl-C reaches us even if the parent started us with SIGINT
    # ignored (Python then leaves the handler as SIG_IGN and Ctrl-C would be
    # silently dropped).
    signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        curses.wrapper(curses_main)
    except KeyboardInterrupt:
        # Ctrl-C: curses.wrapper has already restored the terminal. Exit
        # with the conventional SIGINT status so the bash wrapper stops.
        sys.exit(130)
    except Exception:
        if hosted:
            write_panel_note(os.environ.get("SB_AGENTS_PANEL_NOTE", ""))
        raise
    if handoff[0]:
        sys.exit(Dashboard.EXIT_HANDOFF)
