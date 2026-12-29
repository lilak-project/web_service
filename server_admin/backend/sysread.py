"""Fixed, read-only server commands for each target machine.

A target is this machine (`ssh` absent) or one reached by ssh with a key
(`ssh: {host, port?, user?}`). Targets come from `<PORTAL_DATA_ROOT>/server_admin/targets.json`;
without that file there is one target, this machine.

Nothing typed by a person reaches a shell: a request picks a command by name, and the only
values put into a command are numbers clamped to a range or paths taken from the target's
own config (`du_paths`), each shlex-quoted. No sudo, no docker. Stage 1 is read-only.
"""
import json
import os
import shlex
import socket
import subprocess
import time
from pathlib import Path

DATA = Path(os.environ.get("PORTAL_DATA_ROOT", Path(__file__).resolve().parents[1] / "data")) / "server_admin"
TARGETS_FILE = DATA / "targets.json"
PROBE = Path(__file__).with_name("probe.py")
DEFAULT_DU = ["/home", "/var", "/opt", "/tmp"]

# Failed logins: lastb needs root, so read them from auth.log (adm group can read it).
_FAILED_RE = "Failed password|Invalid user|authentication failure|Connection closed by authenticating user"


_K8S = {"k8s_nodes": "kubectl get nodes -o wide", "k8s_pods": "kubectl get pods -A -o wide",
        "k8s_top_nodes": "kubectl top nodes", "k8s_top_pods": "kubectl top pods -A"}


def targets() -> list[dict]:
    try:
        got = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
        rows = got.get("targets") if isinstance(got, dict) else got
        if isinstance(rows, list) and rows:
            return [t for t in rows if isinstance(t, dict) and t.get("id")]
    except FileNotFoundError:
        pass
    return [{"id": "local", "label": socket.gethostname()}]


def target(tid: str) -> dict:
    for t in targets():
        if t["id"] == tid:
            return t
    raise KeyError(tid)


def _n(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def command(name: str, t: dict, arg: dict) -> str:
    """The shell text for one named read command. `arg` values are clamped or picked from config."""
    n = _n(arg.get("lines"), 20, 5000, 300)
    q = shlex.quote
    if name == "journal":
        return f"journalctl -n {n} --no-pager -o short-iso"
    if name == "syslog":
        return f"tail -n {n} /var/log/syslog"
    if name == "auth":
        return f"tail -n {n} /var/log/auth.log"
    if name == "passwd":
        return "getent passwd"
    if name == "group":
        return "getent group"
    if name == "homes":
        # home folders of login accounts (uid >= 1000), sizes in KiB; unreadable subfolders are skipped
        return ("getent passwd | awk -F: '$3>=1000 && $3<65534 && $6 ~ /^\\/home\\// {print $6}' | sort -u "
                "| while read -r h; do [ -d \"$h\" ] && timeout 60 du -skx \"$h\" 2>/dev/null; done; true")
    if name == "who":
        return "who -u"
    if name == "last":
        return f"last -n {n} -F -w"
    if name == "failed":
        return f"grep -E {q(_FAILED_RE)} /var/log/auth.log | tail -n {n}"
    if name == "df":
        return "df -PTk -x tmpfs -x devtmpfs -x squashfs -x overlay"
    if name == "du":
        paths = t.get("du_paths") or DEFAULT_DU
        i = _n(arg.get("path"), 0, len(paths) - 1, 0)
        # one level deep, biggest first; skip other filesystems, unreadable folders give partial sizes
        return f"timeout 120 du -kx -d 1 {q(paths[i])} 2>/dev/null | sort -rn | head -n 40"
    if name == "load":
        return "python3 -"                                  # probe.py, on its standard input
    if name in _K8S:
        return "command -v kubectl >/dev/null || { echo 'kubectl not installed on this machine'; exit 0; }; " + _K8S[name]
    raise KeyError(name)


def run(t: dict, name: str, arg: dict | None = None) -> dict:
    text = "export LC_ALL=C; " + command(name, t, arg or {})
    ssh = t.get("ssh")
    if ssh:
        where = (f"{ssh['user']}@" if ssh.get("user") else "") + ssh["host"]
        argv = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8"]
        if ssh.get("port"):
            argv += ["-p", str(int(ssh["port"]))]
        argv += [where, text]
    else:
        argv = ["sh", "-c", text]
    # A fixed program of this service's own, never anything from the request.
    feed = {"input": PROBE.read_text(encoding="utf-8")} if name == "load" else {"stdin": subprocess.DEVNULL}
    t0 = time.monotonic()
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=150, **feed)
        rc, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        rc, out, err = -1, "", "시간 초과 (150초)"
    return {"cmd": text.split("; ")[-1], "rc": rc, "out": out[-400_000:], "err": err[-4000:],
            "ms": int((time.monotonic() - t0) * 1000)}


# ── parsers (text → rows) ────────────────────────────────────────────────────

def parse_passwd(out: str, groups_out: str) -> list[dict]:
    member: dict[str, list[str]] = {}
    gid_name = {}
    for line in groups_out.splitlines():
        f = line.split(":")
        if len(f) >= 4:
            gid_name[f[2]] = f[0]
            for u in filter(None, f[3].split(",")):
                member.setdefault(u, []).append(f[0])
    rows = []
    for line in out.splitlines():
        f = line.split(":")
        if len(f) < 7:
            continue
        uid = int(f[2]) if f[2].isdigit() else -1
        rows.append({"user": f[0], "uid": uid, "gid": f[3], "primary": gid_name.get(f[3], f[3]),
                     "groups": member.get(f[0], []), "name": f[4].split(",")[0], "home": f[5], "shell": f[6],
                     "login": uid == 0 or 1000 <= uid < 65534})
    return rows


def parse_df(out: str) -> list[dict]:
    rows = []
    for line in out.splitlines()[1:]:
        f = line.split()
        if len(f) >= 7 and f[2].isdigit():
            rows.append({"fs": f[0], "type": f[1], "size": int(f[2]) * 1024, "used": int(f[3]) * 1024,
                         "avail": int(f[4]) * 1024, "pct": int(f[5].rstrip("%") or 0), "mount": " ".join(f[6:])})
    return rows


def parse_du(out: str) -> list[dict]:
    rows = []
    for line in out.splitlines():
        size, _, path = line.partition("\t")
        if size.strip().isdigit() and path:
            rows.append({"path": path, "size": int(size) * 1024})
    return rows


if __name__ == "__main__":       # self-check: parsers and that nothing typed reaches the shell
    assert parse_df("Filesystem Type 1024-blocks Used Available Capacity Mounted on\n"
                    "/dev/sda2 ext4 100 95 5 95% /\n")[0] == {
        "fs": "/dev/sda2", "type": "ext4", "size": 102400, "used": 97280, "avail": 5120, "pct": 95, "mount": "/"}
    assert parse_du("12\t/home/a\n3\t/home\n") == [{"path": "/home/a", "size": 12288}, {"path": "/home", "size": 3072}]
    u = parse_passwd("root:x:0:0:root:/root:/bin/bash\nbob:x:1000:1000:Bob,,,:/home/bob:/bin/bash\n",
                     "root:x:0:\nbob:x:1000:\ndocker:x:998:bob\n")
    assert u[1]["groups"] == ["docker"] and u[1]["primary"] == "bob" and u[1]["login"] and u[0]["login"]
    assert command("journal", {}, {"lines": "1; rm -rf /"}) == "journalctl -n 300 --no-pager -o short-iso"
    assert command("syslog", {}, {"lines": 10**9}).endswith("-n 5000 /var/log/syslog")
    assert "'/x y'" in command("du", {"du_paths": ["/x y"]}, {"path": 99})
    try:
        command("rm", {}, {})
        raise AssertionError("unknown command ran")
    except KeyError:
        pass

    import probe
    s = probe.parse_stat("7 (a b) c) S 1 7 7 0 -1 0 0 0 0 0 30 12 0 0 20 0 1 0 500 9999 25 0")
    assert (s["comm"], s["ppid"], s["ticks"], s["start"], s["rss"]) == ("a b) c", 1, 42, 500, 25)
    assert probe.parse_oom("2026-12-22T14:03:39+0900 H kernel: Memory cgroup out of memory: Killed process 7492 (root.exe) "
                           "total-vm:7kB, anon-rss:2kB, file-rss:1kB\n") == [
        {"at": "2026-12-22T14:03:39", "cgroup": True, "pid": 7492, "comm": "root.exe", "rss": 2048}]
    assert probe.memory_cgroup("5:memory:/a\n0::/b\n") == ("/a", False) and probe.memory_cgroup("0::/b\n") == ("/b", True)

    # Limits: people's, services' and Docker's stay; a pod's, at any depth of its path and by either cgroup driver, do not.
    import tempfile
    from pathlib import Path
    keep = ["/user.slice/user-1001.slice", "/system.slice/lilak-portal.service", "/system.slice/containerd.service",
            "/system.slice/docker-0123456789abcdef.scope"]
    pods = ["/kubepods.slice/kubepods-burstable.slice/kubepods-burstable-pod7a.slice/cri-containerd-9f.scope",
            "/kubepods.slice/kubepods-burstable.slice/kubepods-burstable-pod7a.slice", "/kubepods/besteffort/pod7a/9f",
            "/system.slice/containerd.service/x:cri-containerd:9f"]
    with tempfile.TemporaryDirectory() as tmp:
        probe.CG, was = tmp, probe.CG
        for path in keep + pods:
            for d, name in ((tmp, "memory.max"), (tmp + "/memory", "memory.limit_in_bytes")):
                Path(d + path).mkdir(parents=True, exist_ok=True)
                Path(d + path, name).write_text("1000\n")
        for v2 in (True, False):
            assert [x for x in keep + pods if probe.limited(x, v2, 2000)] == keep
        assert probe.limited(keep[0], True, 1000) is None           # no lower than the machine's
        probe.CG = was

    def P(ppid, comm="x", place="portal", **env):
        return {"ppid": ppid, "comm": comm, "place": place, "env": env}
    ps = {1: P(0, place="system"), 10: P(1), 11: P(10, PORTAL_SERVICE="runboard", PORTAL_PROJECT="a"),
          12: P(11, "zsh", RUN="483"), 13: P(12, "root.exe", RUN="483"),
          20: P(10, PORTAL_SERVICE="server_admin"), 21: P(20, PORTAL_SERVICE="server_admin"), 22: P(21),   # this look itself
          30: P(1, "zsh", RUN="7"), 31: P(30, "root.exe", RUN="7"),                                        # outlived its backend
          40: P(1, "root.exe", "user"), 41: P(1, "chrome", "user")}
    assert sorted(probe.find_jobs(ps, 22)) == [(12, "runboard", "a"), (30, "runboard", ""), (40, "", "")]
    assert probe.label('root.exe run_lilak.C("/x/reco_483.mac",0,1)') == "reco_483.mac"
    assert probe.label("/usr/local/bin/root.exe -l macros/rootlogon.C atomx/noise487.C") == "noise487.C"
    for line in ("x --token S3 -v", "x --token=S3", "x PASSWORD=S3", "sshpass -p S3 ssh h", "mysql -pS3 db", "x --api-key S3",
                 "curl -H Authorization: Bearer S3 http://h", "curl -H authorization:S3", "curl -u me:S3 h", "git clone https://me:S3@h/r",
                 """x {"token": "S3"}""", "AWS_SECRET_ACCESS_KEY=S3 x", "x --private-key S3", "x --user=me:S3"):
        assert "S3" not in probe.hide(line) and "***" in probe.hide(line), (line, probe.hide(line))
    line = '/usr/local/bin/root.exe -l -b -q /m/run_lilak.C("/x/reco_483.mac",0,1)'
    assert probe.hide(line) == line
    print("ok")
