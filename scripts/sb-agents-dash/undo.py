# Part of scripts/sb-agents-dash.py: undo helpers, _undoable.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── Undo / redo on the Jobs tab (u / Ctrl-Y) ────────────────────────────
# A step is what one action changed on disk: for each store it touched, the
# value before and after. Undo and redo are the same move in opposite
# directions, and each is applied to what is on disk now, so a change made
# since (another dashboard, the queue watcher, the chain runner) is kept.

UNDO_MAX = 100
UNDO_ID_STORES = ("pins", "current", "active")
UNDO_VIEW_KEYS = ("sort", "expanded_groups", "expanded_chains")
# Sidecar keys other writers own: a step never records or changes them.
UNDO_SIDECAR_SKIP = frozenset({"opened_at", "launchedBy", "launch_intent"})
# (from, to) indexes into a step's [before, after] pairs.
UNDO_DIRECTION = (1, 0)
REDO_DIRECTION = (0, 1)


def undo_shift_ids(cur, frm, to):
    """The id list `cur` after the change `frm` → `to`. When `cur` is still
    `frm` the result is `to` exactly (order kept); otherwise only the ids the
    change added or removed are touched."""
    if cur == frm:
        return list(to)
    gone = set(frm) - set(to)
    out = [i for i in cur if i not in gone]
    out.extend(i for i in to if i not in frm and i not in out)
    return out


def undo_shift_groups(cur, frm, to):
    """groups.json content `cur` after the change `frm` → `to`: groups the
    change made are added, groups it dropped are removed, and a group it
    edited gets only the edited fields and members. A job the change puts in
    a group leaves any other group (membership is exclusive)."""
    if cur == frm:
        return copy.deepcopy(to)
    frm_by = {g["id"]: g for g in frm}
    to_by = {g["id"]: g for g in to}
    out, owner = [], {}
    for g in cur:
        gid = g["id"]
        f, t = frm_by.get(gid), to_by.get(gid)
        if f is not None and t is None:
            continue
        if f is not None and f != t:
            g = dict(g)
            for key in (set(f) | set(t)) - {"id", "jobs"}:
                if key in t and t[key] != f.get(key):
                    g[key] = copy.deepcopy(t[key])
                elif key not in t:
                    g.pop(key, None)
            g["jobs"] = undo_shift_ids(g.get("jobs", []), f["jobs"], t["jobs"])
            owner.update((j, gid) for j in t["jobs"] if j not in f["jobs"])
        out.append(g)
    have = {g["id"] for g in out}
    for t in to:
        if t["id"] not in frm_by and t["id"] not in have:
            out.append(copy.deepcopy(t))
            owner.update((j, t["id"]) for j in t["jobs"])
    ids = {g["id"] for g in out}
    result = []
    for g in out:
        jobs = [j for j in g["jobs"] if owner.get(j, g["id"]) == g["id"]]
        g = {**g, "jobs": jobs}
        if g.get("parent") and g["parent"] not in ids:
            del g["parent"]
        result.append(g)
    return result


def undo_sidecar_delta(before, after):
    """{job id: {key: [[old] or [], [new] or []]}} for every sidecar key that
    differs between the two snapshots ([] = the key was absent)."""
    delta = {}
    for jid in set(before) | set(after):
        b, a = before.get(jid) or {}, after.get(jid) or {}
        for key in (set(b) | set(a)) - UNDO_SIDECAR_SKIP:
            old = [b[key]] if key in b else []
            new = [a[key]] if key in a else []
            if old != new:
                delta.setdefault(jid, {})[key] = [old, new]
    return delta


def undo_shift_sidecar(sidecar, delta, frm, to):
    """Apply `delta` to `sidecar` in place, from side `frm` to side `to`. A
    key whose value is no longer the `frm` one was changed since and is left
    alone. Returns how many keys changed."""
    changed = 0
    for jid, keys in delta.items():
        touched = False
        for key, pair in keys.items():
            meta = sidecar.get(jid) or {}
            if ([meta[key]] if key in meta else []) != pair[frm]:
                continue
            if pair[to]:
                sidecar.setdefault(jid, {})[key] = copy.deepcopy(pair[to][0])
            else:
                sidecar[jid].pop(key, None)
            touched = True
            changed += 1
        if touched and jid in sidecar and not sidecar[jid]:
            del sidecar[jid]
    return changed


def undo_entry(before, after, label="", row=None, names=None, moved=None):
    """One undo step from the snapshots taken around an action, or None when
    the action changed nothing that undo covers (view state alone does not
    make a step)."""
    entry = {}
    for key in (*UNDO_ID_STORES, "order", "groups", *UNDO_VIEW_KEYS):
        if before.get(key) != after.get(key):
            entry[key] = [before.get(key), after.get(key)]
    delta = undo_sidecar_delta(
        before.get("sidecar") or {}, after.get("sidecar") or {}
    )
    if delta:
        entry["sidecar"] = delta
    if names:
        entry["names"] = names
    if moved:
        entry["moved"] = list(moved)
    if not set(entry) - set(UNDO_VIEW_KEYS):
        return None
    entry["label"] = re.split(r" [·—] ", label or "", maxsplit=1)[0]
    entry["row"] = row
    return entry


def _undoable(fn):
    """Record what a Jobs-tab action changes as one undo step. The "before"
    snapshot is taken at the action's first write (`_undo_touch`), so time
    spent in its prompt or picker is not part of the step. Recording never
    gets in the action's way: any failure just leaves the step out."""
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        if getattr(self, "_undo_rec", None) is not None:
            return fn(self, *args, **kwargs)  # inside another undoable action
        try:
            self._undo_rec = {"row": Dashboard._cursor_row_id(self)}
        except Exception:
            return fn(self, *args, **kwargs)
        try:
            return fn(self, *args, **kwargs)
        finally:
            rec, self._undo_rec = self._undo_rec, None
            try:
                Dashboard._undo_commit(self, rec)
            except Exception:
                pass
    return wrapper
