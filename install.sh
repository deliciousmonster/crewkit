#!/bin/sh
# crewkit's installer. crewkit is a command-line tool you drive through your coding agent. Read this before you run
# it; it is short on purpose.
#
#   curl -fsSL https://raw.githubusercontent.com/deliciousmonster/crewkit/main/install.sh | sh
#   curl -fsSL .../install.sh | sh -s -- --home ~/crews --ref vX.Y.Z --install-uv
#
# What it does, and nothing else:
#   1. checks for git, and for uv (https://docs.astral.sh/uv), which brings its own Python. Without uv it stops and
#      says how to get it; with --install-uv, or your yes at a terminal, it runs uv's own installer.
#   2. clones crewkit into <home>/crewkit at the newest release tag (or --ref), or moves an existing clean clone to it.
#   3. builds crewkit's environment there with `uv sync`.
#   4. writes one launcher, ~/.local/bin/crewkit (or $CREWKIT_BIN/crewkit).
#   5. makes <home> your own git repository, with crewkit a submodule pinned at that release. It is never pushed.
# <home> is the folder your crews live in, beside crewkit: --home, else $CREWKIT_HOME, else ~/crewkit.
# It edits no shell profile, installs no agent skill and starts nothing. Run `crewkit` from your agent for that.
set -eu

REPO="${CREWKIT_REPO:-https://github.com/deliciousmonster/crewkit}"
HOME_DIR="${CREWKIT_HOME:-$HOME/crewkit}"
BIN="${CREWKIT_BIN:-$HOME/.local/bin}"
REF="${CREWKIT_REF:-}"
INSTALL_UV="${CREWKIT_INSTALL_UV:-}"

say() { printf 'crewkit: %s\n' "$*"; }
die() { printf 'crewkit: %s\n' "$*" >&2; exit 1; }
usage() {  # piped to sh, the script has no file to print its own top from
  cat <<'USAGE'
usage: install.sh [--home <folder>] [--ref <tag or branch>] [--install-uv]
  --home        the folder your crews live in (default: $CREWKIT_HOME, else ~/crewkit)
  --ref         the crewkit release to install (default: the newest release tag)
  --install-uv  run uv's own installer when uv is missing
It clones crewkit, builds its environment and writes one launcher, ~/.local/bin/crewkit; run `crewkit` from your
coding agent next.
USAGE
}

while [ $# -gt 0 ]; do
  case "$1" in
    --home) [ $# -ge 2 ] || die "--home needs a folder"; HOME_DIR="$2"; shift 2 ;;
    --ref) [ $# -ge 2 ] || die "--ref needs a tag or branch"; REF="$2"; shift 2 ;;
    --install-uv) INSTALL_UV=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown option $1 (see the top of install.sh)" ;;
  esac
done
case "$HOME_DIR" in "~"*) HOME_DIR="$HOME${HOME_DIR#\~}" ;; esac

asked() {  # asked "question": yes only from a person at a terminal; a pipe or an agent's shell answers no
  if [ -r /dev/tty ] && { : < /dev/tty; } 2>/dev/null; then
    printf 'crewkit: %s [y/N] ' "$1" > /dev/tty
    read -r answer < /dev/tty || answer=""
    case "$answer" in y|Y|yes|YES) return 0 ;; esac
  fi
  return 1
}

# 1. prerequisites
command -v git > /dev/null 2>&1 || die "git is needed (macOS: xcode-select --install; Debian/Ubuntu: apt install git)"
if ! command -v uv > /dev/null 2>&1; then
  for d in "$HOME/.local/bin" "$HOME/.cargo/bin"; do [ -x "$d/uv" ] && PATH="$d:$PATH"; done
fi
if ! command -v uv > /dev/null 2>&1; then
  if [ -n "$INSTALL_UV" ] || asked "uv is needed; install it now with its own installer from astral.sh?"; then
    command -v curl > /dev/null 2>&1 || die "curl is needed to install uv"
    curl -LsSf https://astral.sh/uv/install.sh | sh
    PATH="$HOME/.local/bin:$PATH"
    command -v uv > /dev/null 2>&1 || die "uv installed but is not on PATH; open a new shell and run this again"
  else
    die "uv is needed and was not installed. Install it (https://docs.astral.sh/uv/getting-started/installation/), or rerun with: sh -s -- --install-uv"
  fi
fi

# 2. the clone, at a release tag. A clone your home repository already holds (after `git clone --recursive`) stays at
#    the commit the home repository pins, unless --ref names another.
CLONE="$HOME_DIR/crewkit"
PINNED=""
if [ -z "$REF" ] && [ -f "$CLONE/.git" ] && [ -e "$CLONE/pyproject.toml" ]; then
  PINNED=1
fi
if [ -z "$REF" ] && [ -z "$PINNED" ]; then
  REF=$(git ls-remote --tags --refs "$REPO" 'v*' 2>/dev/null | sed 's|.*refs/tags/||' \
        | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sed 's/^v//' | sort -t. -k1,1n -k2,2n -k3,3n | tail -1)
  [ -n "$REF" ] || die "could not read crewkit's release tags from $REPO (offline?)"
  REF="v$REF"
fi
mkdir -p "$HOME_DIR"
if [ -n "$PINNED" ]; then
  say "crewkit at $(git -C "$CLONE" describe --tags --always) in $CLONE, as your home repository pins it"
elif [ -e "$CLONE/.git" ]; then
  [ -z "$(git -C "$CLONE" status --porcelain)" ] || die "$CLONE has uncommitted changes; commit or stash them, then run this again"
  git -C "$CLONE" fetch --quiet --tags origin
  git -C "$CLONE" -c advice.detachedHead=false checkout --quiet "$REF" || die "no $REF in $CLONE"
  say "crewkit at $REF in $CLONE (existing clone)"
elif [ -e "$CLONE" ]; then
  die "$CLONE exists and is not a crewkit clone; move it aside or pass --home"
else
  git clone --quiet --no-checkout "$REPO" "$CLONE" || die "clone of $REPO failed"
  git -C "$CLONE" -c advice.detachedHead=false checkout --quiet "$REF" || die "no $REF in $REPO"
  say "crewkit $REF cloned into $CLONE"
fi

# 3. the environment
uv sync --quiet --project "$CLONE" || die "uv sync failed in $CLONE"

# 4. the launcher
mkdir -p "$BIN"
cat > "$BIN/crewkit" <<EOF
#!/bin/sh
# crewkit's launcher, written by install.sh. The clone it runs: $CLONE
exec "$CLONE/.venv/bin/crewkit" "\$@"
EOF
chmod 755 "$BIN/crewkit"
say "launcher $BIN/crewkit"
# 5. the home repository: the crews folder as your own git repository, crewkit a submodule pinned at $REF
"$CLONE/.venv/bin/crewkit" home init | sed 's/^/crewkit: /' || say "the home repository was not set up; run: crewkit home init"

case ":$PATH:" in
  *":$BIN:"*) ;;
  *) say "$BIN is not on your PATH; add it to your shell profile (export PATH=\"$BIN:\$PATH\")" ;;
esac

say "installed. crewkit is a command-line tool you drive through your coding agent (Claude Code, Codex,"
say "Cursor, opencode, Gemini CLI). Open the agent in any folder and paste this into it:"
# shellcheck disable=SC2016  # the backticks are text to paste, not a substitution
printf '\n    Run `crewkit` and follow the next: lines it prints.\n\n'
