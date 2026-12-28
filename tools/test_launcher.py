"""Offline test of the launcher's update check and self-update.  python tools/test_launcher.py"""
import hashlib
import io
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "launcher"))
import launcher as L

DATA = b"new launcher" * 1000


def serve(body):
    def urlopen(req, timeout):
        r = io.BytesIO(body)
        r.headers = {"Content-Length": str(len(body))}
        return r
    L.urllib.request.urlopen = urlopen


def release(version, name=L.LAUNCHER_ASSET, **more):
    asset = {"name": name, "browser_download_url": f"{L.REPO}/releases/download/v{version}/{name}",
             "digest": "sha256:" + hashlib.sha256(DATA).hexdigest()}
    return {"tag_name": f"v{version}", "draft": False, "prerelease": True, "assets": [asset], **more}


L.VERSION = "0.9.0"
serve(json.dumps([release("0.9.0"), release("0.10.0"), release("0.11.0", draft=True), release("0.12.0", "other.zip")]).encode())
update = L.newer_release()
assert update["version"] == "0.10.0"
L.VERSION = "0.10.0"
assert L.newer_release() is None

with tempfile.TemporaryDirectory() as d:
    exe = os.path.join(d, "Launcher.exe")
    read = lambda p: open(p, "rb").read()
    open(exe, "wb").write(b"old")
    for bad, body in ((update, DATA[:-1]), ({**update, "sha256": ""}, DATA), ({**update, "url": "https://example.com/x.exe"}, DATA)):
        serve(body)
        try:
            L.install_update(bad, lambda f: None, exe)
        except RuntimeError:
            assert read(exe) == b"old" and os.listdir(d) == ["Launcher.exe"]
        else:
            raise AssertionError("A bad update was installed!")
    serve(DATA)
    seen = []
    L.install_update(update, seen.append, exe)
    assert read(exe) == DATA and read(exe + ".old") == b"old" and seen[-1] == 1.0

with tempfile.TemporaryDirectory() as d:
    home = os.path.join(d, "game")
    os.mkdir(home)
    mine, copy = os.path.join(d, "mine.exe"), os.path.join(home, L.LAUNCHER_ASSET)
    for path, body, age in ((mine, b"mine", 2000), (copy, b"copy", 1000)):
        open(path, "wb").write(body)
        os.utime(path, (age, age))
    L.sync_launcher({"home": home}, mine)
    assert read(copy) == b"mine"
    open(copy, "wb").write(b"newer")
    L.sync_launcher({"home": home}, mine)
    assert read(copy) == b"newer"
print("ALL LAUNCHER TESTS PASSED!")
