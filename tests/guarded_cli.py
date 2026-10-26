"""Child-process guard for offline CLI checks; no real secret is read or supplied."""

import builtins
import os
from pathlib import Path
import runpy
import socket
import sys

root = Path(sys.argv[1]).resolve()
entry = sys.argv[2]
args = sys.argv[3:]
sys.path[:0] = [str(root / "src"), str(root)]


def audit(event, arguments):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.bind"}:
        raise RuntimeError("test_network_forbidden")
    if event == "open" and isinstance(arguments[0], (str, bytes)):
        name = Path(os.fsdecode(arguments[0])).name.lower()
        if name.startswith(".env") or any(word in name for word in ("credential", "password", "id_rsa")):
            raise RuntimeError("test_sensitive_file_forbidden")


sys.addaudithook(audit)
original_getitem = type(os.environ).__getitem__


def guarded_getitem(self, key):
    upper = str(key).upper()
    if upper.endswith(("API_KEY", "ACCESS_TOKEN", "SECRET_KEY")):
        raise RuntimeError("test_key_lookup_forbidden")
    return original_getitem(self, key)


type(os.environ).__getitem__ = guarded_getitem
# Self-check catches disabled/removed guards before any application work.
try:
    builtins.open(".env-m9-test-tripwire", "rb")
except RuntimeError as exc:
    assert str(exc) == "test_sensitive_file_forbidden"
else:
    raise AssertionError("file guard inactive")
try:
    os.getenv("M9_TEST_API_KEY")
except RuntimeError as exc:
    assert str(exc) == "test_key_lookup_forbidden"
else:
    raise AssertionError("key guard inactive")
with socket.socket() as probe:
    try:
        probe.connect(("127.0.0.1", 1))
    except RuntimeError as exc:
        assert str(exc) == "test_network_forbidden"
    else:
        raise AssertionError("network guard inactive")
print("M9_TEST_GUARDS_ACTIVE", flush=True)
if entry == "cli":
    sys.argv = ["m9", *args]
    runpy.run_module("m9.cli", run_name="__main__")
elif entry == "demo":
    sys.argv = [str(root / "scripts" / "demo.py"), *args]
    runpy.run_path(sys.argv[0], run_name="__main__")
else:
    raise ValueError("unsupported test entry")
