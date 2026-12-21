"""The installation's progress, from the lines uv really prints."""
from pombagira.progress import Progress


def make():
    net = {"eth0": 1000, "docker0": 5}
    return Progress(lambda: dict(net)), net


def test_it_names_the_package_and_counts_the_bytes():
    p, net = make()
    p.feed("== plan: uv dexter-server speech")
    p.feed("== speech: Speech packages")
    for line in ("Resolved 60 packages in 211ms", "Downloading numpy (15.0MiB)", "Downloading torch (1.0GiB)"):
        p.feed(line)
    assert p.package == "torch" and p.got == 0
    net["eth0"] += 300 * 2 ** 20
    assert p.got == 300 * 2 ** 20
    p.feed(" Downloaded numpy")
    assert p.package == "torch"
    net["eth0"] += 9 * 2 ** 30                # other programs use the network too
    assert p.total * 0.98 < p.got < p.total
    p.feed(" Downloaded torch")
    p.feed("Prepared 60 packages in 9s")
    assert p.package is None and p.installing and p.got == p.total


def test_the_bar_never_goes_back_and_ends_full():
    p, net = make()
    seen = [p.fraction]
    for line in ("== plan: uv dexter-server speech", "== uv: Installer", "== dexter-server: Mouse packages",
                 "Downloading torch (100.0MiB)", " Downloaded torch", "Downloading late (900.0MiB)", "Prepared 2 packages in 1s",
                 "== speech: Speech packages", "== extension: GNOME extension"):
        p.feed(line)
        seen.append(p.fraction)
    assert seen == sorted(seen) and seen[0] == 0 and seen[-1] == 1


def test_everything_in_the_cache_downloads_nothing():
    p, _ = make()
    p.feed("== plan: speech")
    p.feed("== speech: Speech packages")
    p.feed("Installed 60 packages in 80ms")
    assert p.package is None and p.total == 0
