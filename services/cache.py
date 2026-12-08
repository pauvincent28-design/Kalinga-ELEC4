"""A tiny in-memory cache with an expiry time, used for slow-changing API answers."""
import time


class TTLCache:
    """Keeps values for `ttl_seconds`. The storage is private to the class."""

    def __init__(self, ttl_seconds=3600):
        self._ttl = ttl_seconds
        self.__store = {}          # private: only this class touches it

    def get(self, key):
        entry = self.__store.get(key)
        if entry is None:
            return None
        saved_at, value = entry
        if time.time() - saved_at > self._ttl:      # expired
            del self.__store[key]
            return None
        return value

    def set(self, key, value):
        self.__store[key] = (time.time(), value)
        return value

    def clear(self):
        self.__store.clear()
