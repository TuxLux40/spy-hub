#!/usr/bin/env bash
# systemd units (paths rewritten to the chosen dashboard dir).

install_systemd() {
  if ! have systemctl || [[ ! -d /etc/systemd/system ]]; then
    warn "No systemd — units will not be installed. Status via cron:"
    warn "  * * * * * $DASHBOARD_DIR/scripts/opsat-status.sh"
    warn "Backend manually: cd $DASHBOARD_DIR/server && PYTHONPATH=. $DASH_VENV/bin/python -m opsatd.app"
    return 0
  fi

  local py
  py="$(python_bin)" || die "python3 is required for opsat-dash.service"
  local unit_dir="$REPO_ROOT/dashboard/systemd"
  log "systemd units -> /etc/systemd/system (Dashboard=$DASHBOARD_DIR)"

  local dash_unit status_unit timer_unit
  dash_unit="$(cat "$unit_dir/opsat-dash.service")"
  status_unit="$(cat "$unit_dir/opsat-status.service")"
  timer_unit="$(cat "$unit_dir/opsat-status.timer")"

  # Rewrite documented default paths if the operator picked another prefix.
  dash_unit="${dash_unit//\/opt\/osint\/dashboard-venv/@@VENV@@}"
  dash_unit="${dash_unit//\/opt\/osint\/dossiers/$VAULT_DIR}"
  dash_unit="${dash_unit//\/opt\/osint\/dashboard/$DASHBOARD_DIR}"
  dash_unit="${dash_unit//@@VENV@@/$DASH_VENV}"
  status_unit="${status_unit//\/opt\/osint\/dashboard/$DASHBOARD_DIR}"

  printf '%s\n' "$dash_unit"   | write_file /etc/systemd/system/opsat-dash.service 0644
  printf '%s\n' "$status_unit" | write_file /etc/systemd/system/opsat-status.service 0644
  printf '%s\n' "$timer_unit"  | write_file /etc/systemd/system/opsat-status.timer 0644
  if [[ "${WITH_TERM:-1}" -eq 1 && -f "$unit_dir/opsat-term.service" ]]; then
    local term_unit
    term_unit="$(cat "$unit_dir/opsat-term.service")"
    term_unit="${term_unit//\/opt\/osint\/bin/$BIN_DIR}"
    term_unit="${term_unit//\/opt\/osint\/runs/$PREFIX/runs}"
    printf '%s\n' "$term_unit" | write_file /etc/systemd/system/opsat-term.service 0644
  fi

  run systemctl daemon-reload
  run systemctl enable --now opsat-dash.service
  run systemctl enable --now opsat-status.timer
  if [[ "${WITH_TERM:-1}" -eq 1 ]] && { have ttyd || [[ "$DRY_RUN" -eq 1 ]]; }; then
    run systemctl enable --now opsat-term.service
  fi
  run systemctl start opsat-status.service || true
}
