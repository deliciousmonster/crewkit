#!/bin/sh
# crewkit's installer. crewkit is a command-line tool you drive through Claude Code. Read this before you run
# it; it is short on purpose.
#
#   curl -fsSL https://raw.githubusercontent.com/deliciousmonster/crewkit/main/install.sh | sh
#   curl -fsSL .../install.sh | sh -s -- --crews ~/crews --ref vX.Y.Z --install-uv
#
# What it does, and nothing else:
#   1. checks for git, and for uv (https://docs.astral.sh/uv), which brings its own Python. Without uv it stops and
#      says how to get it; with --install-uv, or your yes at a terminal, it runs uv's own installer.
#   2. asks where your crews should live (--crews skips the question; default ~/crews).
#   3. clones crewkit into ~/.local/share/crewkit at the newest release tag (or --ref), or updates a clean clone there.
#   4. builds crewkit's environment there with `uv sync`, and writes one launcher, ~/.local/bin/crewkit.
#   5. saves the crews folder and makes it your own git repository, each crew a pinned submodule. It is never pushed.
# It edits no shell profile, installs no agent skill and starts nothing. Run `crewkit` from your agent for that.
set -eu

REPO="${CREWKIT_REPO:-https://github.com/deliciousmonster/crewkit}"
CREWS="${CREWKIT_CREWS:-}"
CLONE="${XDG_DATA_HOME:-$HOME/.local/share}/crewkit"
BIN="${CREWKIT_BIN:-$HOME/.local/bin}"
REF="${CREWKIT_REF:-}"
INSTALL_UV="${CREWKIT_INSTALL_UV:-}"

say() { printf 'crewkit: %s\n' "$*"; }
die() { printf 'crewkit: %s\n' "$*" >&2; exit 1; }
usage() {  # piped to sh, the script has no file to print its own top from
  cat <<'USAGE'
usage: install.sh [--crews <folder>] [--ref <tag or branch>] [--install-uv]
  --crews       the folder your crews live in (default: asked at a terminal, else ~/crews)
  --ref         the crewkit release to install (default: the newest release tag)
  --install-uv  run uv's own installer when uv is missing
It clones crewkit into ~/.local/share/crewkit, builds its environment and writes one launcher, ~/.local/bin/crewkit;
run `crewkit` from Claude Code next.
USAGE
}

while [ $# -gt 0 ]; do
  case "$1" in
    --crews) [ $# -ge 2 ] || die "--crews needs a folder"; CREWS="$2"; shift 2 ;;
    --ref) [ $# -ge 2 ] || die "--ref needs a tag or branch"; REF="$2"; shift 2 ;;
    --install-uv) INSTALL_UV=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown option $1 (see the top of install.sh)" ;;
  esac
done
interactive() { [ -r /dev/tty ] && { : < /dev/tty; } 2>/dev/null; }  # a person at a terminal, not a pipe or an agent's shell

asked() {  # asked "question": yes only from a person at a terminal
  if interactive; then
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

# 2. the crews folder
if [ -z "$CREWS" ] && interactive; then
  printf 'crewkit: where should your crews live? [~/crews] ' > /dev/tty
  read -r CREWS < /dev/tty || CREWS=""
fi
CREWS="${CREWS:-$HOME/crews}"
case "$CREWS" in "~"*) CREWS="$HOME${CREWS#\~}" ;; esac

# 3. the clone, at a release tag
if [ -z "$REF" ]; then
  REF=$(git ls-remote --tags --refs "$REPO" 'v*' 2>/dev/null | sed 's|.*refs/tags/||' \
        | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sed 's/^v//' | sort -t. -k1,1n -k2,2n -k3,3n | tail -1)
  [ -n "$REF" ] || die "could not read crewkit's release tags from $REPO (offline?)"
  REF="v$REF"
fi
mkdir -p "$(dirname "$CLONE")"
if [ -e "$CLONE/.git" ]; then
  [ -z "$(git -C "$CLONE" status --porcelain)" ] || die "$CLONE has uncommitted changes; commit or stash them, then run this again"
  git -C "$CLONE" fetch --quiet --tags origin
  git -C "$CLONE" -c advice.detachedHead=false checkout --quiet "$REF" || die "no $REF in $CLONE"
  say "crewkit at $REF in $CLONE (existing clone)"
elif [ -e "$CLONE" ]; then
  die "$CLONE exists and is not a crewkit clone; move it aside"
else
  git clone --quiet --no-checkout "$REPO" "$CLONE" || die "clone of $REPO failed"
  git -C "$CLONE" -c advice.detachedHead=false checkout --quiet "$REF" || die "no $REF in $REPO"
  say "crewkit $REF cloned into $CLONE"
fi

# 4. the environment and the launcher
uv sync --quiet --project "$CLONE" || die "uv sync failed in $CLONE"
mkdir -p "$BIN"
cat > "$BIN/crewkit" <<EOF
#!/bin/sh
# crewkit's launcher, written by install.sh. The clone it runs: $CLONE
exec "$CLONE/.venv/bin/crewkit" "\$@"
EOF
chmod 755 "$BIN/crewkit"
say "launcher $BIN/crewkit"
# 5. the crews folder, saved, as your own git repository
"$CLONE/.venv/bin/crewkit" home init --crews "$CREWS" | sed 's/^/crewkit: /' \
  || say "the crews folder was not set up; run: crewkit home init --crews $CREWS"

case ":$PATH:" in
  *":$BIN:"*) ;;
  *) say "$BIN is not on your PATH; add it to your shell profile (export PATH=\"$BIN:\$PATH\")" ;;
esac

say "installed. crewkit is a command-line tool you drive through Claude Code. Open it in any folder and paste this:"
# shellcheck disable=SC2016  # the backticks are text to paste, not a substitution
printf '\n    Run `crewkit` and follow the next: lines it prints.\n\n'
