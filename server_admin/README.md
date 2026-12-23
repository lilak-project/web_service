# server_admin (서버 관리)

What the servers are doing, read-only: jobs and usage, logs, accounts, logins, storage, Kubernetes.

- **Who:** the portal account named `admin` only (`SERVER_ADMIN_OWNER`); other managers get 403.
- **Targets:** `<PORTAL_DATA_ROOT>/server_admin/targets.json`; without it, this machine.
  `{"targets": [{"id": "a", "label": "A", "ssh": {"host": "h", "port": 22, "user": "u"}, "du_paths": ["/home"]}]}`
  (`ssh` left out = this machine; it needs a key that works without a password).
- **Commands:** the fixed list in `backend/sysread.py`, and `backend/probe.py` for jobs and usage
  (sent to the target's `python3 -`; Linux only). No sudo, no docker, nothing typed reaches a shell.
- **Checks:** `python backend/sysread.py`, `python backend/test_access.py` (both in `scripts/test-all.sh`).
- **Build:** `cd frontend && LILAK_UI_PATH=<stack>/lilak_ui npm install && npm run build`.
- **Manifest:** `<PORTAL_DATA_ROOT>/server_admin/service.json`, `start.cwd` = this `backend/` on that
  host, `"visibility": 3`.
