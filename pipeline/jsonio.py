"""Writing a JSON file so that a reader never finds half of it: the text goes to a temporary file of its own in the
same folder, is flushed to the disk, and then takes the file's name in one step (os.replace). When writing fails,
the file keeps what it held before and the temporary file is removed. Nothing here imports more than the standard
library, so the light steps (run.py, bridge.py) can use it too. The file comes out as open(path, 'w') would make
it: the same text encoding and the same permissions."""
import json, os, tempfile


def dump_atomic(obj, path, **how):
    """json.dump(obj, open(path, 'w'), **how), all or nothing: how is passed to json.dump unchanged"""
    d = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix='.' + os.path.basename(path) + '.', suffix='.tmp', dir=d)
    try:
        mask = os.umask(0); os.umask(mask)
        os.chmod(tmp, 0o666 & ~mask)          # mkstemp makes the file for its owner only
        with os.fdopen(fd, 'w') as f:
            json.dump(obj, f, **how)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
