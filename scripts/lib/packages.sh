#!/usr/bin/env bash
# Package-manager helpers. Sourced after common.sh.

PM=""
detect_pm() {
  if have apt-get; then
    PM=apt
  elif have dnf; then
    PM=dnf
  elif have yum; then
    PM=yum
  elif have pacman; then
    PM=pacman
  elif have apk; then
    PM=apk
  else
    PM=""
  fi
}

pkg_update() {
  case "$PM" in
    apt)  run apt-get update -y ;;
    dnf)  run dnf makecache -y ;;
    yum)  run yum makecache -y ;;
    pacman) run pacman -Sy --noconfirm ;;
    apk)  run apk update ;;
    *)    warn "No known package manager, skipping pkg_update." ;;
  esac
}

# Install packages; ignore individual failures so one missing name on a
# particular distro does not abort the whole run.
pkg_install() {
  local pkgs=("$@")
  [[ ${#pkgs[@]} -eq 0 ]] && return 0
  case "$PM" in
    apt)
      run env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${pkgs[@]}" \
        || warn "apt: at least one package was missing: ${pkgs[*]}"
      ;;
    dnf)
      run dnf install -y "${pkgs[@]}" || warn "dnf: at least one package was missing: ${pkgs[*]}"
      ;;
    yum)
      run yum install -y "${pkgs[@]}" || warn "yum: at least one package was missing: ${pkgs[*]}"
      ;;
    pacman)
      run pacman -S --noconfirm --needed "${pkgs[@]}" || warn "pacman: at least one package was missing: ${pkgs[*]}"
      ;;
    apk)
      run apk add --no-cache "${pkgs[@]}" || warn "apk: at least one package was missing: ${pkgs[*]}"
      ;;
    *)
      warn "No package manager, skipping: ${pkgs[*]}"
      ;;
  esac
}

install_system_packages() {
  if [[ "${SKIP_PACKAGES:-0}" -eq 1 ]]; then
    log "Package manager skipped (--skip-packages)"
    return 0
  fi
  detect_pm
  log "Package manager: ${PM:-none}"
  [[ -n "$PM" ]] || return 0
  pkg_update

  case "$PM" in
    apt)
      pkg_install ca-certificates curl git jq unzip tar make python3 python3-venv python3-pip python3-dev \
        rsync procps iproute2
      if [[ "${WITH_TOOLS:-1}" -eq 1 ]]; then
        pkg_install build-essential pipx gcc \
          bind9-dnsutils whois traceroute nmap libimage-exiftool-perl \
          golang-go wget
      fi
      ;;
    dnf|yum)
      pkg_install ca-certificates curl git jq unzip tar make python3 python3-pip python3-devel \
        rsync procps-ng iproute
      if [[ "${WITH_TOOLS:-1}" -eq 1 ]]; then
        pkg_install gcc gcc-c++ pipx \
          bind-utils whois traceroute nmap perl-Image-ExifTool \
          golang wget
      fi
      ;;
    pacman)
      pkg_install ca-certificates curl git jq unzip tar make python python-pip python-virtualenv \
        rsync iproute2
      if [[ "${WITH_TOOLS:-1}" -eq 1 ]]; then
        pkg_install base-devel python-pipx \
          bind whois traceroute nmap perl-image-exiftool \
          go wget
      fi
      ;;
    apk)
      pkg_install ca-certificates curl git jq unzip tar make python3 py3-pip py3-virtualenv \
        rsync iproute2
      if [[ "${WITH_TOOLS:-1}" -eq 1 ]]; then
        pkg_install build-base \
          bind-tools whois traceroute nmap exiftool \
          go wget
      fi
      ;;
  esac
}

# Debian/Ubuntu package list used by Dockerfile.tools (keep in sync with apt branch).
opsat_debian_tool_packages() {
  printf '%s\n' \
    ca-certificates curl git jq unzip tar make python3 python3-venv python3-pip python3-dev \
    rsync procps iproute2 build-essential pipx gcc \
    bind9-dnsutils whois traceroute nmap libimage-exiftool-perl \
    golang-go wget man-db tealdeer
}
