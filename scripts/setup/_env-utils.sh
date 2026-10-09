#!/usr/bin/env bash
# _env-utils.sh — Read and update dotenv files in place, used by setup.sh.
# Sourced; defines env_get and env_set.

# env_get KEY FILE — value of the first uncommented KEY= line ('' when absent).
# Surrounding matching quotes are stripped.
env_get() {
  local key="$1" file="$2"
  [[ -f "$file" ]] || return 0
  KEY="$key" awk '
    {
      line = $0; sub(/^[ \t]+/, "", line)
      if (line ~ /^#/ || index(line, "=") == 0) next
      k = substr(line, 1, index(line, "=") - 1); gsub(/[ \t]+$/, "", k)
      if (k != ENVIRON["KEY"]) next
      v = substr(line, index(line, "=") + 1)
      gsub(/^[ \t]+|[ \t]+$/, "", v)
      if (length(v) >= 2 && substr(v, 1, 1) == substr(v, length(v), 1) && (substr(v, 1, 1) == "\"" || substr(v, 1, 1) == "\x27")) v = substr(v, 2, length(v) - 2)
      print v; exit
    }
  ' "$file"
}

# env_set KEY VALUE FILE — replace the first uncommented KEY= line in place,
# else append KEY=VALUE. Other lines are left untouched. Creates FILE (0600).
env_set() {
  local key="$1" value="$2" file="$3" tmp
  [[ -f "$file" ]] || ( umask 077; : > "$file" )
  tmp=$(mktemp)
  KEY="$key" VALUE="$value" awk '
    {
      line = $0; sub(/^[ \t]+/, "", line)
      if (!done && line !~ /^#/ && index(line, "=") > 0) {
        k = substr(line, 1, index(line, "=") - 1); gsub(/[ \t]+$/, "", k)
        if (k == ENVIRON["KEY"]) { print ENVIRON["KEY"] "=" ENVIRON["VALUE"]; done = 1; next }
      }
      print
    }
    END { if (!done) print ENVIRON["KEY"] "=" ENVIRON["VALUE"] }
  ' "$file" > "$tmp" && cat "$tmp" > "$file"
  rm -f "$tmp"
}
