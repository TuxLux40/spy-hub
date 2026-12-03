#!/usr/bin/env bash
# Python / Go OSINT tools. Sourced after common.sh and packages.sh.

PY_EXERCISER=""   # "pipx" or path to venv pip

setup_python_installer() {
  if have pipx; then
    PY_EXERCISER="pipx"
    if [[ "$DRY_RUN" -eq 0 ]]; then
      pipx ensurepath >/dev/null 2>&1 || true
    fi
    log "Python tools via pipx"
    return
  fi
  local py
  py="$(python_bin)" || die "No python3 for the tool venv"
  log "pipx missing — using venv $VENV_DIR"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    PY_EXERCISER="$VENV_DIR/bin/pip"
    printf '[dry-run] %s -m venv %q\n' "$py" "$VENV_DIR"
    return
  fi
  if [[ ! -x "$VENV_DIR/bin/python" ]]; then
    "$py" -m venv "$VENV_DIR"
  fi
  "$VENV_DIR/bin/pip" install --upgrade pip wheel setuptools
  PY_EXERCISER="$VENV_DIR/bin/pip"
}

pip_tool() {
  # pip_tool <pip-spec> [wrapper-name]
  local spec="$1"
  local name="${2:-}"
  log "Python tool: $spec"
  if [[ "$PY_EXERCISER" == "pipx" ]]; then
    if [[ "$spec" == git+* ]]; then
      run pipx install --force "$spec" || warn "pipx install failed: $spec"
    else
      if [[ "$DRY_RUN" -eq 1 ]]; then
        printf '[dry-run] pipx install %q || pipx upgrade %q\n' "$spec" "$spec"
      else
        if pipx list --short 2>/dev/null | awk '{print $1}' | grep -qx "$spec"; then
          pipx upgrade "$spec" || warn "pipx upgrade failed: $spec"
        else
          pipx install "$spec" || warn "pipx install failed: $spec"
        fi
      fi
    fi
  else
    run "$PY_EXERCISER" install --upgrade "$spec" || warn "pip install failed: $spec"
  fi
  if [[ -n "$name" ]]; then
    write_wrapper "$name"
  fi
}

write_wrapper() {
  local name="$1"
  local target=""
  if [[ "$PY_EXERCISER" == "pipx" ]]; then
    local candidate=""
    local d
    for d in "${HOME:-/root}/.local/bin" /usr/local/bin /usr/bin; do
      if [[ -x "$d/$name" && "$d" != "$BIN_DIR" ]]; then
        candidate="$d/$name"
        break
      fi
    done
    if [[ -n "$candidate" ]]; then
      target="$candidate"
    else
      write_file "$BIN_DIR/$name" 0755 <<WRAP
#!/usr/bin/env bash
set -euo pipefail
for d in "\${HOME:-/root}/.local/bin" /usr/local/bin /usr/bin; do
  if [[ -x "\$d/$name" && "\$d" != ${BIN_DIR@Q} ]]; then
    exec "\$d/$name" "\$@"
  fi
done
echo "$name is installed but not on PATH. Run pipx ensurepath." >&2
exit 127
WRAP
      return
    fi
  else
    target="$VENV_DIR/bin/$name"
  fi
  write_file "$BIN_DIR/$name" 0755 <<WRAP
#!/usr/bin/env bash
set -euo pipefail
exec ${target@Q} "\$@"
WRAP
}

install_investigo() {
  if ! have go; then
    warn "Go is missing — skipping Investigo."
    return 0
  fi
  local dest="$TOOLS_DIR/Investigo"
  log "Investigo -> $dest"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] clone/build investigo in %q\n' "$dest"
    return 0
  fi
  if [[ ! -d "$dest/.git" ]]; then
    git clone --depth 1 https://github.com/tdh8316/Investigo.git "$dest"
  else
    git -C "$dest" pull --ff-only || warn "Investigo: git pull failed, keeping the existing tree."
  fi
  (cd "$dest" && go build -o investigo .)
  write_file "$BIN_DIR/investigo" 0755 <<WRAP
#!/usr/bin/env bash
set -euo pipefail
ROOT=${dest@Q}
cd "\$ROOT"
if [[ -f "\$ROOT/data.json" ]]; then
  exec "\$ROOT/investigo" --database "\$ROOT/data.json" "\$@"
fi
exec "\$ROOT/investigo" "\$@"
WRAP
}

install_python_tools() {
  setup_python_installer
  pip_tool "sherlock-project" "sherlock"
  pip_tool "maigret" "maigret"
  pip_tool "holehe" "holehe"
  pip_tool "instaloader" "instaloader"
  pip_tool "shodan" "shodan"
  pip_tool "dnsrecon" "dnsrecon"
  # HEAD needs Python >= 3.14 on some dates; pin the last 3.12/3.13-friendly tag.
  pip_tool "git+https://github.com/laramies/theHarvester.git@4.11.1" "theHarvester"
  # CrossLinked's upstream pins break on current Python; try anyway, then unpinned.
  log "Python tool: crosslinked"
  if [[ "$PY_EXERCISER" == "pipx" ]]; then
    if [[ "$DRY_RUN" -eq 1 ]]; then
      printf '[dry-run] pipx install crosslinked (fallback: unpinned deps)\n'
    else
      pipx install crosslinked \
        || pipx install --pip-args='--no-deps' crosslinked \
        || warn "crosslinked could not be installed"
    fi
  else
    if ! run "$PY_EXERCISER" install --upgrade crosslinked; then
      warn "crosslinked with pins failed, installing without dependency pins."
      if run "$PY_EXERCISER" install --upgrade --no-deps crosslinked; then
        run "$PY_EXERCISER" install --upgrade lxml certifi requests \
          || warn "crosslinked: dependencies incomplete"
      else
        warn "crosslinked could not be installed"
      fi
    fi
  fi
  write_wrapper "crosslinked" || true

  if [[ "${WITH_SESSION_TOOLS:-0}" -eq 1 ]]; then
    pip_tool "ghunt" "ghunt"
    pip_tool "git+https://github.com/HowToFind-bot/YaSeeker.git" "yaseeker"
    pip_tool "git+https://github.com/l4rm4nd/XingDumper.git@0.2.3" "xingdumper"
  fi
}

write_activate() {
  write_file "$BIN_DIR/activate-osint" 0755 <<WRAP
#!/usr/bin/env bash
# source $BIN_DIR/activate-osint
OSINT_ROOT=${PREFIX@Q}
if [[ -f "\$OSINT_ROOT/venv/bin/activate" ]]; then
  # shellcheck disable=SC1091
  source "\$OSINT_ROOT/venv/bin/activate"
fi
export PATH="\$OSINT_ROOT/bin:\$PATH"
echo "OSINT PATH is active. Wrappers are under \$OSINT_ROOT/bin"
WRAP

  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] write /etc/profile.d/opsat-osint.sh\n'
    return 0
  fi
  if [[ -d /etc/profile.d && -w /etc/profile.d ]]; then
    write_file /etc/profile.d/opsat-osint.sh 0644 <<WRAP
# OPSAT OSINT node — prepend tool wrappers
export PATH=${BIN_DIR@Q}:\$PATH
WRAP
  fi
}
