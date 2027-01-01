"""In-memory dashboard sessions for ROCK's single-process desktop server."""
import secrets
import time
from threading import Lock


class Connections:
    def __init__(self, idle_seconds=3600):
        self.idle_seconds = idle_seconds
        self._active = {}
        self._lock = Lock()

    def _expire(self):
        cutoff = time.time() - self.idle_seconds
        self._active = {k: v for k, v in self._active.items() if v["seen"] > cutoff}

    def create(self, address):
        with self._lock:
            self._expire()
            key = secrets.token_hex(16)
            self._active[key] = {"address": address, "seen": time.time()}
            return key

    def touch(self, key):
        with self._lock:
            self._expire()
            if key not in self._active:
                return False
            self._active[key]["seen"] = time.time()
            return True

    def remove(self, key):
        with self._lock:
            self._active.pop(key, None)

    def devices(self, current):
        with self._lock:
            self._expire()
            return [{"id": key, "current": key == current, **data}
                    for key, data in self._active.items()]
