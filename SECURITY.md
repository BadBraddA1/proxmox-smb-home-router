# Security policy

## Supported versions

This project is pre-1.0. **Only the `main` branch is supported.** Older commits and unreleased branches do not receive security fixes.

## Reporting a vulnerability

Please report suspected vulnerabilities to **Hello@Braddcorp.com**. Do not open a public issue for an unpatched vulnerability. Include steps to reproduce and the affected version, and never include real secrets in a report. We aim to acknowledge reports within 7 days (best effort).

## Threat model (summary)

This router mounts an SMB share and **moves or copies** files from an inbox into destination folders. Anyone who can write to the inbox can place files on those destinations. Anyone who can edit the config can redirect that flow.

## What this project does

- Example config and mount settings use generic paths (`/mnt/smb/inbox`, `nas.local`) and empty credential placeholders.
- Install docs tell you to keep `/etc/smb-home-router/credentials` at mode `600`.

## What it does NOT do

- It does not scan files for malware or secrets.
- It does not encrypt data in transit beyond whatever you configured on the SMB mount (use SMB3 and a strong share password).
- Inotify over CIFS is unreliable; polling can lag behind a very busy drop folder.

## Operator hygiene and hardening

- Never commit the credentials file, a live `config.yaml`, or a real NAS hostname or share path.
- Run the service as a dedicated user with access only to the inbox and destination trees.
- Prefer `move` over `copy` only when you intend to leave the inbox empty; test with `--once` first.
- If the share is reachable from untrusted networks, restrict it with firewall rules and a unique account, not a personal login.
- Run a secret scanner (gitleaks or trufflehog) over your fork before publishing it.
