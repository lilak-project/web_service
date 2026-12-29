"""What runs on this machine and what it uses, as one JSON line. Reads /proc and /sys/fs/cgroup only.

sysread sends this file to `python3 -` on the target (here or over ssh), so it is stdlib only, works on
Python 3.8, and takes no input. Two looks one second apart give CPU as it is now (100 = one core).

A job is what a portal service's backend started: the service is known by PORTAL_SERVICE in its environment
(the only variables read are the three in ENV), the job by being its child. Its log is its standard output,
and how far a LILAK run is comes from there.
"""
import json
import os
import re
import subprocess
import sys
import time

ENV = ("PORTAL_SERVICE", "PORTAL_PROJECT", "RUN")
JOB_SERVICES = ("runboard", "lilak_flow", "nptool_runner", "jobboard")
BY_HAND = ("root.exe", "npsimulation", "npanalysis")        # outside the portal: started by a person
# runboard/backend/pipeline.py STEP
STEP = re.compile(r"(?:Execute Event \d+ \(|New merged event!.*? event )(\d+)/(\d+)")
# What a command line may carry that nobody should read, in order. A little too much hidden is fine:
# `-p` is a password for some programs and a port for others.
SECRETS = [re.compile(x) for x in (
    r"(?i)(authorization[\"']?\s*[:=]\s*)\S+(?:\s+\S+)?",      # the scheme and the word after it
    r"(?i)(\bbearer\s+)\S+",
    r"(://[^/\s:@]*:)[^@\s]+(?=@)",                             # user:password@host
    r"((?<!\S)(?:-u|--user)[\s=]*[^\s:=]+:)\S+",                # curl -u user:password
    r"((?<!\S)-p\s*)\S+",
    r"(?i)((?:pass|pwd|token|secret|credential|(?:api|access|private|auth)[-_]?key)[a-z_-]*(?:[\"']?\s*[=:]\s*[\"']?|\s+))\S+")]
CG = "/sys/fs/cgroup"


def read(path):
    try:
        with open(path, "rb") as f:
            return f.read().decode(errors="replace")
    except OSError:
        return ""


def number(path):
    s = read(path).strip()
    return int(s) if s.isdigit() else None


def pairs(path):
    return {k: int(v) for k, v in (x.split()[:2] for x in read(path).splitlines() if len(x.split()) > 1) if v.isdigit()}


def parse_stat(s):
    """/proc/<pid>/stat; the name may hold spaces and brackets, so split after the last ')'."""
    f = s[s.rindex(")") + 2:].split()
    return {"comm": s[s.index("(") + 1:s.rindex(")")], "state": f[0], "ppid": int(f[1]),
            "ticks": int(f[11]) + int(f[12]), "start": int(f[19]), "rss": int(f[21])}


def hide(args):
    for x in SECRETS:
        args = x.sub(r"\1***", args)
    return args


def look():
    out = {}
    for p in os.listdir("/proc"):
        if p.isdigit():
            s = read("/proc/%s/stat" % p)
            if s and ") Z " not in s:                       # ended, only not collected yet
                out[int(p)] = parse_stat(s)
    return out


def cpu_ticks():
    f = [int(x) for x in read("/proc/stat").splitlines()[0].split()[1:9]]
    return sum(f), f[3] + f[4]                              # all, idle + iowait


def memory_cgroup(text):
    """(path, v2?) of the memory cgroup in /proc/<pid>/cgroup."""
    v2 = ""
    for line in text.splitlines():
        n, names, path = line.split(":", 2)
        if "memory" in names.split(","):
            return path, False
        if n == "0":
            v2 = path
    return v2, True


PODS = re.compile(r"kubepods|cri-containerd")               # Kubernetes' own: a pod's limit is its job's, not a person's


def limited(path, v2, total):
    """The cgroup's memory against its own limit, or None when it has none below the machine's, or is a pod's."""
    if PODS.search(path):
        return None
    d = CG + ("" if v2 else "/memory") + path
    top = number(d + ("/memory.max" if v2 else "/memory.limit_in_bytes"))
    if not top or top >= total:
        return None
    st = pairs(d + "/memory.stat")
    if v2:
        return {"path": path, "limit": top, "usage": number(d + "/memory.current"), "rss": st.get("anon"),
                "cache": st.get("file"), "swap": number(d + "/memory.swap.current"),
                "swap_limit": number(d + "/memory.swap.max"), "peak": number(d + "/memory.peak"),
                "oom": pairs(d + "/memory.events").get("oom_kill")}
    both = number(d + "/memory.memsw.limit_in_bytes")       # memory + swap; a huge number is "no limit"
    return {"path": path, "limit": top, "usage": number(d + "/memory.usage_in_bytes"), "rss": st.get("total_rss"),
            "cache": st.get("total_cache"), "swap": st.get("total_swap"),
            "swap_limit": both - top if both and both < 1 << 60 else None,
            "peak": number(d + "/memory.max_usage_in_bytes"), "oom": pairs(d + "/memory.oom_control").get("oom_kill")}


def place(path):
    if "/lilak-portal.service" in path:
        return "portal"
    if re.search(r"/docker/|docker-[0-9a-f]{12}|kubepods", path):     # not dockerd itself
        return "container"
    return "user" if path.startswith("/user.slice") else "system"


def environ(pid):
    got = {}
    for x in read("/proc/%d/environ" % pid).split("\0"):
        k, _, v = x.partition("=")
        if k in ENV:
            got[k] = v
    return got


def job_log(pid):
    """The file a job writes its output to, when it is a log."""
    try:
        f = os.readlink("/proc/%d/fd/1" % pid)
    except OSError:
        return ""
    return f if f.endswith(".log") and os.path.isfile(f) else ""


def progress(log):
    try:
        with open(log, "rb") as f:
            f.seek(max(0, f.seek(0, 2) - 65536))
            got = STEP.findall(f.read().decode(errors="replace"))
    except OSError:
        return None
    return min(100, int(got[-1][0]) * 100 // int(got[-1][1])) if got and int(got[-1][1]) else None


def find_jobs(procs, me):
    """procs: pid -> {ppid, comm, args, place, env}. [(root pid, service, project)], each once, `me` left out."""
    def up(pid):
        seen = []
        while pid in procs and pid not in seen:
            seen.append(pid)
            pid = procs[pid]["ppid"]
        return seen                                         # itself first, then its ancestors
    mine, roots = set(up(me)), {}                           # and server_admin's other looks, below
    for pid, p in procs.items():
        line = up(pid)
        # The backend is the outermost one with the name: what it starts may inherit the variable.
        back = [i for i, x in enumerate(line) if procs[x]["env"].get("PORTAL_SERVICE")]
        if back:
            i = back[-1]
            if i:
                e = procs[line[i]]["env"]
                roots[line[i - 1]] = (e["PORTAL_SERVICE"], e.get("PORTAL_PROJECT", ""))
        elif p["place"] == "portal" and p["env"].get("RUN"):
            # Its backend was restarted and it runs on by itself: the topmost process of that run.
            top = [x for x in line if procs[x]["env"].get("RUN")][-1]
            roots[top] = ("runboard", "")
        elif p["place"] != "portal" and p["comm"] in BY_HAND:
            roots[pid] = ("", "")
    return [(r, s, j) for r, (s, j) in roots.items() if r not in mine and s != "server_admin"]


def label(args):
    """The file it works on: the parameter file of a LILAK run, else the last script or file named."""
    m = re.search(r'run_lilak\.C\("([^"]+)"', args)
    if m:
        return os.path.basename(m.group(1))
    got = re.findall(r"([\w.+-]+\.(?:C|mac|sh|py|root))\b", args)
    return got[-1] if got else ""


def oom():
    """The kernel's own record of processes it killed for memory. The journal keeps it longer than dmesg."""
    for cmd in (["journalctl", "-k", "--no-pager", "-o", "short-iso", "--since=-14d", "-g", "out of memory"],
                ["dmesg", "--time-format", "iso"]):
        try:
            out = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20).stdout.decode(errors="replace")
        except (OSError, subprocess.SubprocessError):
            continue
        rows = parse_oom(out)
        if rows:
            return rows[-20:][::-1]
    return []


def parse_oom(out):
    rows = []
    for x in out.splitlines():
        m = re.search(r"^(\S+).*?((?:Memory cgroup o|O)ut of memory).*?[Kk]illed process (\d+) \(([^)]*)\).*?anon-rss:(\d+)kB", x)
        if m:
            rows.append({"at": m.group(1)[:19].replace(",", "."), "cgroup": m.group(2).startswith("Memory"),
                         "pid": int(m.group(3)), "comm": m.group(4), "rss": int(m.group(5)) * 1024})
    return rows


def main():
    hz, page = os.sysconf("SC_CLK_TCK"), os.sysconf("SC_PAGE_SIZE")
    a, ca, ta = look(), cpu_ticks(), time.monotonic()
    time.sleep(1)
    b, cb, dt = look(), cpu_ticks(), time.monotonic() - ta
    mem = {k.rstrip(":"): v * 1024 for k, v in pairs("/proc/meminfo").items()}
    up = float(read("/proc/uptime").split()[0])
    users, groups, caps, procs = {}, {}, {}, {}
    for x in read("/etc/passwd").splitlines():
        f = x.split(":")
        users[f[2]] = f[0]
    for pid, p in b.items():
        cg, v2 = memory_cgroup(read("/proc/%d/cgroup" % pid))
        old = a.get(pid)
        args = hide(read("/proc/%d/cmdline" % pid).replace("\0", " ").strip())
        try:
            uid = str(os.stat("/proc/%d" % pid).st_uid)
        except OSError:
            continue                                        # it ended meanwhile
        p.update(pid=pid, args=args, rss=p["rss"] * page, place=place(cg), env=environ(pid), user=users.get(uid, uid),
                 cpu=round((p["ticks"] - old["ticks"]) / hz / dt * 100, 1) if old and old["start"] == p["start"] else 0.0,
                 secs=max(0, int(up - p["start"] / hz)))
        procs[pid] = p
        g = groups.setdefault(p["place"], {"place": p["place"], "n": 0, "cpu": 0.0, "rss": 0})
        g["n"] += 1
        g["cpu"] = round(g["cpu"] + p["cpu"], 1)
        g["rss"] += p["rss"]
        while cg and cg != "/":                             # a limit may sit on any folder above it
            if cg not in caps:
                caps[cg] = limited(cg, v2, mem["MemTotal"])
            cg = os.path.dirname(cg)
    kids = {}
    for pid, p in procs.items():
        kids.setdefault(p["ppid"], []).append(pid)
    jobs = []
    for root, svc, proj in find_jobs(procs, os.getpid()):
        tree, todo = [], [root]
        while todo:
            x = todo.pop()
            tree.append(procs[x])
            todo += kids.get(x, [])
        top = max(tree, key=lambda p: p["rss"])
        log = job_log(root) if svc else ""
        name = label(top["args"]) or label(procs[root]["args"])
        # data_viewer's event server waits for a page to ask: open, not working, whoever started it.
        jobs.append({"pid": root, "service": svc, "project": proj, "place": procs[root]["place"],
                     "job": name != "event_server.C" and (svc in JOB_SERVICES or not svc), "run": procs[root]["env"].get("RUN", ""),
                     "label": name, "args": top["args"][:400],
                     "comm": top["comm"], "user": top["user"], "n": len(tree), "secs": procs[root]["secs"],
                     "cpu": round(sum(p["cpu"] for p in tree), 1), "rss": sum(p["rss"] for p in tree),
                     "progress": progress(log) if log else None, "log": log})
    rows = sorted(procs.values(), key=lambda p: -p["rss"])[:20]
    rows += [p for p in sorted(procs.values(), key=lambda p: -p["cpu"])[:20] if p not in rows]
    total, idle = cb[0] - ca[0], cb[1] - ca[1]
    json.dump({"host": os.uname().nodename, "cores": os.cpu_count(), "load": list(os.getloadavg()), "uptime": int(up),
               "cpu": round(100 * (1 - idle / total), 1) if total else 0.0,
               "mem": {"total": mem["MemTotal"], "available": mem["MemAvailable"],
                       "swap": mem["SwapTotal"], "swap_used": mem["SwapTotal"] - mem["SwapFree"]},
               "limits": sorted(filter(None, caps.values()), key=lambda c: -(c["rss"] or 0) / c["limit"]),
               "groups": sorted(groups.values(), key=lambda g: -g["rss"]),
               "jobs": sorted(jobs, key=lambda j: (not j["job"], j["secs"])),
               "procs": [{k: p[k] for k in ("pid", "user", "comm", "place", "cpu", "rss", "secs")} for p in rows],
               "oom": oom()}, sys.stdout)


if __name__ == "__main__":
    if not os.path.isdir("/proc/self"):
        sys.exit("no /proc on this machine (Linux only)")
    main()
