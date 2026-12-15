"""Store-and-forward: when Wi-Fi or the broker is down, readings go to flash and are replayed
in order when the connection comes back. Capped so a long outage can't fill the flash."""
try:
    import ujson as json
except ImportError:
    import json
import os


class FlashBuffer:
    def __init__(self, path="/buffer.jsonl", max_lines=6000):     # ~2 days at 30 s
        self.path, self.max_lines = path, max_lines
        self.count = self._count()
        self.dropped = 0

    def _count(self):
        try:
            with open(self.path) as f:
                return sum(1 for _ in f)
        except OSError:
            return 0

    def push(self, msg):
        if self.count >= self.max_lines:
            self.dropped += 1                 # keep the oldest data (food-safety log), drop the newest
            return False
        with open(self.path, "a") as f:
            f.write(json.dumps(msg) + "\n")
        self.count += 1
        return True

    def drain(self, send, batch=200):
        """send(msg) -> bool. Replays oldest first; stops at the first failure, keeping the rest."""
        if not self.count:
            return 0
        with open(self.path) as f:
            lines = f.readlines()
        sent = 0
        for line in lines[:batch]:
            if not send(json.loads(line)):
                break
            sent += 1
        rest = lines[sent:]
        with open(self.path, "w") as f:
            for line in rest:
                f.write(line)
        self.count = len(rest)
        if not rest:
            try:
                os.remove(self.path)
            except OSError:
                pass
        return sent
