"""The engines' readings, once fuse_page has placed them in a bar, are not changed again (stage 2A): fuse.decide adopts a
copy, and the corrections and grace_check.py's grace check change only that copy.

Under tests and the dev tools (CSA_GUARD_READINGS=1) the readings are held in lists and dicts that refuse every
change, so that a correction that writes to a reading fails there. A normal run does not pay for it.
json writes them as it writes lists and dicts."""
import os

ON = os.environ.get('CSA_GUARD_READINGS') == '1'


class ReadingChanged(TypeError):
    pass


def _refuse(self, *a, **k):
    raise ReadingChanged('an engine reading is not changed once placed in a bar: change the adopted events')


class FrozenList(list):
    pass


class FrozenDict(dict):
    pass


for _cls, _ops in ((FrozenList, ('__setitem__', '__delitem__', '__iadd__', '__imul__', 'append', 'extend', 'insert', 'pop',
                                 'remove', 'clear', 'sort', 'reverse')),
                   (FrozenDict, ('__setitem__', '__delitem__', '__ior__', 'pop', 'popitem', 'clear', 'update', 'setdefault'))):
    for _op in _ops:
        setattr(_cls, _op, _refuse)


def freeze(x):
    """x held so that it cannot change (lists and dicts in it too); x itself when the guard is off"""
    if not ON:
        return x
    if isinstance(x, list):
        return FrozenList(freeze(v) for v in x)
    if isinstance(x, dict):
        return FrozenDict((k, freeze(v)) for k, v in x.items())
    return x


def copied(x):
    """a copy that can be changed: lists and dicts anew all the way down (a frozen reading gives plain ones)"""
    if isinstance(x, list):
        return [copied(v) for v in x]
    if isinstance(x, dict):
        return {k: copied(v) for k, v in x.items()}
    return x
