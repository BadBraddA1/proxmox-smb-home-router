#!/usr/bin/env bash
# Example SMB mount helper for Proxmox / Debian.
set -euo pipefail

SHARE="${SMB_SHARE:-//192.168.1.10/shared/inbox}"
MOUNT_POINT="${SMB_MOUNT:-/mnt/smb/inbox}"
CREDS="${SMB_CREDENTIALS:-/etc/smb-home-router/credentials}"
UID_MAP="${SMB_UID:-1000}"
GID_MAP="${SMB_GID:-1000}"

install -d -m 0750 "$(dirname "$CREDS")"
install -d -m 0755 "$MOUNT_POINT"

if [[ ! -f "$CREDS" ]]; then
  cat <<EOF
Create credentials at $CREDS:

username=your_smb_user
password=your_smb_password
domain=WORKGROUP

Then: chmod 600 $CREDS
EOF
  exit 1
fi

if mountpoint -q "$MOUNT_POINT"; then
  echo "Already mounted: $MOUNT_POINT"
  exit 0
fi

mount -t cifs "$SHARE" "$MOUNT_POINT" \
  -o "credentials=$CREDS,uid=$UID_MAP,gid=$GID_MAP,file_mode=0660,dir_mode=0770,vers=3.0,nofail"

echo "Mounted $SHARE at $MOUNT_POINT"
