"""Bound expensive derived caches by serialized size as well as entry count."""
from collections import OrderedDict
import pickle


class _Counter:
    def __init__(self):
        self.size = 0

    def write(self, data):
        self.size += memoryview(data).nbytes


class BoundedCache(OrderedDict):
    def __init__(self, max_bytes, max_entries):
        super().__init__()
        self.max_bytes, self.max_entries = max_bytes, max_entries
        self.sizes = {}

    def __setitem__(self, key, value):
        counter = _Counter()
        pickle.Pickler(counter, protocol=pickle.HIGHEST_PROTOCOL).dump(value)
        super().__setitem__(key, value)
        self.sizes[key] = counter.size
        self.move_to_end(key)
        # Keep one currently used result even if it alone exceeds the budget.
        while len(self) > 1 and (len(self) > self.max_entries or sum(self.sizes.values()) > self.max_bytes):
            self.popitem(last=False)

    def __delitem__(self, key):
        super().__delitem__(key)
        self.sizes.pop(key, None)

    def pop(self, key, *default):
        if len(default) > 1:
            raise TypeError('pop expected at most 2 arguments')
        if key not in self:
            if default:
                return default[0]
            raise KeyError(key)
        value = self[key]
        del self[key]
        return value

    def popitem(self, last=True):
        key, value = super().popitem(last)
        self.sizes.pop(key, None)
        return key, value

    def clear(self):
        super().clear()
        self.sizes.clear()
