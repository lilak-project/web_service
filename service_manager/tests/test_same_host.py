"""x-lilak-same-host: only a peer that is this machine's own address, with no proxy in between."""
import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.proxy_util import same_host  # noqa: E402


def req(host, **headers):
    return NS(client=NS(host=host), headers=headers)


def test_same_host():
    assert same_host(req("127.0.0.1"))
    assert same_host(req("::1"))
    assert not same_host(req("127.0.0.1", **{"x-forwarded-for": "8.8.8.8"}))
    assert not same_host(req("127.0.0.1", forwarded="for=8.8.8.8"))
    assert not same_host(req("127.0.0.1", **{"x-real-ip": "8.8.8.8"}))
    assert not same_host(req("8.8.8.8"))          # not an address of this machine
    assert not same_host(req("not-an-ip"))
    assert not same_host(NS(client=None, headers={}))


def test_header_only_from_portal():
    """Both proxies forward a whitelist: a browser's own x-lilak-same-host never passes."""
    import pathlib
    for f in ("app/routers/proxy.py", "app/routers/project_mgmt.py"):
        src = pathlib.Path(__file__).resolve().parents[1].joinpath(f).read_text()
        assert 'fwd["x-lilak-same-host"] = "1" if same_host(request) else "0"' in src and '"x-lilak-same-host",' not in src


if __name__ == "__main__":
    test_same_host()
    test_header_only_from_portal()
    print("ok")
