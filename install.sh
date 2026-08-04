#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${PREFIX:-/usr/local}"
ETC_DIR="${ETC_DIR:-/etc/smb-home-router}"
STATE_DIR="${STATE_DIR:-/var/lib/smb-home-router}"

if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
  echo "Run as root: sudo $0" >&2
  exit 1
fi

install -d -m 0755 "$PREFIX/bin"
install -d -m 0750 "$ETC_DIR"
install -d -m 0755 "$STATE_DIR"

install -m 0755 "$ROOT/smb-home-router.py" "$PREFIX/bin/smb-home-router"
install -m 0755 "$ROOT/mount-smb.sh" "$PREFIX/bin/smb-home-mount"

if [[ ! -f "$ETC_DIR/config.yaml" ]]; then
  install -m 0640 "$ROOT/config.example.yaml" "$ETC_DIR/config.yaml"
  echo "Created $ETC_DIR/config.yaml — edit watch_dir, routes, and homes."
fi

if ! command -v python3 >/dev/null; then
  echo "python3 is required" >&2
  exit 1
fi

if ! python3 -c "import yaml" 2>/dev/null; then
  apt-get update
  apt-get install -y python3-yaml cifs-utils
fi

install -m 0644 "$ROOT/systemd/smb-home-router.service" /etc/systemd/system/smb-home-router.service
install -m 0644 "$ROOT/systemd/smb-home-mount.service" /etc/systemd/system/smb-home-mount.service

systemctl daemon-reload
systemctl enable smb-home-mount.service smb-home-router.service

cat <<EOF
Installed.

1. Edit $ETC_DIR/config.yaml
2. Create $ETC_DIR/credentials for SMB (see mount-smb.sh)
3. systemctl start smb-home-mount.service
4. systemctl start smb-home-router.service
5. journalctl -u smb-home-router -f
EOF
