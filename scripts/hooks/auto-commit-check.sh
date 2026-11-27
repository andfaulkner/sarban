#!/usr/bin/env bash
# Stop hook: a background job must not end a turn with its own edits
# uncommitted. Backs the "Background Jobs Commit Their Own Work" section of
# CLAUDE.md, which is what tells the job to commit in the first place.
#
# When the session is a background job (`claude --bg`: `./sb bg`, `./sb chain`
# steps, jobs launched or queued from `./sb agents`) and files it edited are
# still uncommitted, the hook blocks the stop once and lists those files, so
# the job commits them and then finishes. It never runs git add or git commit
# itself: jobs share one working tree and one index, so only the job knows
# which changes are its own, and it writes the commit message.
#
# What counts as "its own edits": every path an Edit / Write / MultiEdit /
# NotebookEdit call touched in this session's transcript or its subagents'
# transcripts. A path is reported when git shows it changed or untracked, it
# is not gitignored, and no commit has touched it since the session last
# edited it (a later commit means the edit went in, so whatever is dirty now
# is another job's work). Changes made through Bash (sed -i, mv, generated
# files) are not seen here; the CLAUDE.md section covers those.
#
# Does nothing when:
#   - SB_AUTO_COMMIT=0
#   - the session is not a background job
#   - this stop already follows a Stop-hook block (stop_hook_active), so a
#     job that leaves a file uncommitted on purpose is asked only once a turn
#   - the job still has background tasks in flight (it stops again when
#     they finish, and is checked then)
#
# Reads the Claude Code Stop payload on stdin. Blocks by printing
# {"decision":"block","reason":…} on stdout; always exits 0.
set -uo pipefail

[ "${SB_AUTO_COMMIT:-1}" = "0" ] && exit 0
command -v jq >/dev/null 2>&1 || exit 0
command -v git >/dev/null 2>&1 || exit 0

payload=$(cat)
field() { printf '%s' "$payload" | jq -r "$1" 2>/dev/null; }

[ "$(field '.stop_hook_active // false')" = "true" ] && exit 0

transcript=$(field '.transcript_path // ""')
case "$transcript" in "~/"*) transcript="$HOME/${transcript#"~/"}" ;; esac
[ -n "$transcript" ] && [ -f "$transcript" ] || exit 0

cwd=$(field '.cwd // ""')
[ -n "$cwd" ] || cwd=$(pwd)

# Background job? The job's own environment says so; so does every entry of
# its transcript, which also covers a hook runner that drops the variable.
if [ -z "${CLAUDE_JOB_DIR:-}" ] \
  && ! grep -q -m1 -E '"sessionKind"[[:space:]]*:[[:space:]]*"bg"' "$transcript" 2>/dev/null; then
  exit 0
fi

# Still waiting on background work (a subagent, a backgrounded command)? The
# job is woken when that finishes and stops again then, so asking now would
# only interrupt the wait. Claude Code keeps the count in the job's state.json.
if [ -n "${CLAUDE_JOB_DIR:-}" ] && [ -f "$CLAUDE_JOB_DIR/state.json" ]; then
  in_flight=$(jq -r '.inFlight.tasks // 0' "$CLAUDE_JOB_DIR/state.json" 2>/dev/null)
  case "$in_flight" in
    '' | *[!0-9]*) ;;
    *) [ "$in_flight" -gt 0 ] && exit 0 ;;
  esac
fi

# One "<epoch of the edit>\t<path>" line per file-editing tool call.
subagents_dir="${transcript%.jsonl}/subagents"
edits=$(
  {
    cat "$transcript"
    [ -d "$subagents_dir" ] && cat "$subagents_dir"/agent-*.jsonl 2>/dev/null
  } | jq -R -r '
    fromjson? | objects | select(.type == "assistant")
    | ((.timestamp // "") | tostring | sub("\\.[0-9]+Z$"; "Z") | (fromdateiso8601? // 0)) as $ts
    | (.message.content? // []) | arrays | .[] | objects
    | select(.type == "tool_use")
    | select(.name == "Edit" or .name == "Write" or .name == "MultiEdit" or .name == "NotebookEdit")
    | (.input.file_path? // .input.notebook_path? // "") as $path
    | select(($path | type) == "string" and $path != "" and ($path | contains("\n") | not))
    | "\($ts)\t\($path)"
  ' 2>/dev/null
)
[ -n "$edits" ] || exit 0

# Newest edit per path.
edits=$(printf '%s\n' "$edits" | sort -t "$(printf '\t')" -k2,2 -k1,1nr | awk -F '\t' '!seen[$2]++')

# One "<repo root>\t<XY status>\t<path in repo>" line per uncommitted edit.
TAB="$(printf '\t')"
dirty=$(
  printf '%s\n' "$edits" | while IFS="$TAB" read -r ts path; do
    [ -n "$path" ] || continue
    case "$path" in /*) ;; *) path="$cwd/$path" ;; esac
    dir=$(dirname "$path")
    [ -d "$dir" ] || continue
    top=$(git -C "$dir" rev-parse --show-toplevel 2>/dev/null) || continue
    [ -n "$top" ] || continue
    git -C "$dir" check-ignore -q -- "$path" 2>/dev/null && continue
    status=$(git -C "$dir" status --porcelain --untracked-files=all -- "$path" 2>/dev/null | head -1)
    [ -n "$status" ] || continue
    committed_at=$(git -C "$dir" log -1 --format=%ct -- "$path" 2>/dev/null)
    if [ -n "$committed_at" ] && [ "${ts:-0}" -gt 0 ] && [ "$committed_at" -ge "$ts" ]; then
      continue
    fi
    # Path relative to its repo root, built from git's own prefix so symlinked
    # locations (/tmp vs /private/tmp, repos linked in from elsewhere) agree.
    rel="$(git -C "$dir" rev-parse --show-prefix 2>/dev/null)$(basename "$path")"
    printf '%s\t%s\t%s\n' "$top" "${status:0:2}" "$rel"
  done | sort -u -t "$TAB" -k1,1 -k3,3
)
[ -n "$dirty" ] || exit 0

MAX_LISTED=30
count=$(printf '%s\n' "$dirty" | wc -l | tr -d ' ')
listing=$(printf '%s\n' "$dirty" | head -n "$MAX_LISTED" | awk -F '\t' '
  $1 != top { top = $1; print ""; print top ":" }
  { print "  " $2 " " $3 }')
first_top=$(printf '%s\n' "$dirty" | head -1 | cut -f1)
first_paths=$(printf '%s\n' "$dirty" | head -n "$MAX_LISTED" | awk -F '\t' -v top="$first_top" '
  $1 == top { printf " \047%s\047", $3 }')

more=""
if [ "$count" -gt "$MAX_LISTED" ]; then
  more="
  … and $((count - MAX_LISTED)) more"
fi

reason="Auto-commit check: this job edited ${count} file(s) that are still uncommitted.
${listing}${more}

Commit them now, without asking, one repo at a time. Name the files on both commands:
  git -C '${first_top}' add --${first_paths}
  git -C '${first_top}' commit -m '<type(scope): what changed>' --${first_paths}
Other jobs share this working tree and its index. Never use 'git add -A', 'git add .', 'git commit -a' or a bare 'git commit' with no paths: each takes their changes too. Do not push. The full rules are under \"Background Jobs Commit Their Own Work\" in CLAUDE.md.

Leave a file uncommitted only when the user or the task said not to commit, the work is unfinished or fails its checks, or the file also holds another job's changes. Say which and why in one line.

Then give your final message again in full. A chain step must still end with its 'result:' line."

jq -n --arg reason "$reason" '{decision: "block", reason: $reason}'
exit 0
