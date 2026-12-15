"""Over-the-air update: download, verify SHA-256, then swap atomically and reboot.
If the download or hash check fails, the running firmware is untouched."""
import os

try:
    import uhashlib as hashlib
    import ubinascii as binascii
    import urequests as requests
except ImportError:
    import binascii
    import hashlib
    import requests


def apply(cmd, target="main.py", reset=None):
    r = requests.get(cmd["url"])
    data = r.content
    r.close()
    h = binascii.hexlify(hashlib.sha256(data).digest()).decode()
    if h != cmd["sha256"]:
        return False
    with open(target + ".new", "wb") as f:
        f.write(data)
    try:
        os.remove(target + ".bak")
    except OSError:
        pass
    os.rename(target, target + ".bak")
    os.rename(target + ".new", target)
    if reset is None:
        import machine
        reset = machine.reset
    reset()
    return True
