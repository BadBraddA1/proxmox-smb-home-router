# SMB Home Router (Proxmox)

Watches an SMB-mounted **inbox** folder. When someone drops a new file there, the router waits until the upload finishes, picks the right **home** folder from your rules, and moves (or copies) the file there.

Use case: one messy shared drop folder on the network → files automatically land in photos, documents, movies, etc.

## How it works

1. Mount the SMB share (systemd unit or `/etc/fstab`).
2. `smb-home-router` polls the inbox every N seconds (reliable on CIFS; inotify over SMB is flaky).
3. New files must have a stable size for `settle_seconds` before moving.
4. Routes are checked top to bottom: extension → glob → regex → default route last.
5. Processed files are tracked in `/var/lib/smb-home-router/state.json` so restarts do not re-move everything.

## Quick install (Debian / Proxmox LXC)

Copy this folder to the Proxmox host or an LXC, then:

```bash
sudo ./install.sh
sudo nano /etc/smb-home-router/config.yaml
sudo nano /etc/smb-home-router/credentials   # username= / password=
sudo chmod 600 /etc/smb-home-router/credentials
sudo systemctl start smb-home-mount
sudo systemctl start smb-home-router
sudo journalctl -u smb-home-router -f
```

Optional mount overrides in `/etc/smb-home-router/mount.env`:

```bash
SMB_SHARE=//nas.local/shared/inbox
SMB_MOUNT=/mnt/smb/inbox
SMB_UID=1000
SMB_GID=1000
```

## Config

See `config.example.yaml`. Important fields:

| Field | Purpose |
|-------|---------|
| `watch_dir` | SMB inbox mount path |
| `routes[].home` | Destination folder for matching files |
| `routes[].extensions` | Match by file extension |
| `routes[].globs` | Match by filename pattern (`IMG_*`) |
| `routes[].regex` | Match by regex in filename |
| `action` | `move` (default) or `copy` |
| `settle_seconds` | Wait for uploads to finish |

Run once without daemon:

```bash
smb-home-router --once
```

## fstab alternative

Instead of `smb-home-mount.service`, add to `/etc/fstab`:

```
//192.168.1.10/shared/inbox  /mnt/smb/inbox  cifs  credentials=/etc/smb-home-router/credentials,uid=1000,gid=1000,file_mode=0660,dir_mode=0770,vers=3.0,_netdev,nofail  0  0
```

Then disable the mount unit: `systemctl disable smb-home-mount.service`.

## Troubleshooting

- **Files not moving:** Check mount (`mount | grep smb`), permissions on `home` paths, and logs (`journalctl -u smb-home-router`).
- **Partial files moved:** Increase `settle_seconds`.
- **Wrong folder:** Reorder routes in config; first match wins.
- **Duplicate `(1)` suffix:** A file with the same name already exists in that home folder.
