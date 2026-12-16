"""Writing a JSON file so that a reader never finds half of it: the text goes to a temporary file of its own in the
same folder, is flushed to the disk, and then takes the file's name in one step (os.replace). When writing fails,
the file keeps what it held before and the temporary file is removed. Nothing here imports more than the standard
library, so the light steps (run.py, bridge.py) can use it too. The file comes out as open(path, 'w') would make
it: the same text encoding and the same permissions."""
import json, os, tempfile

# The umask, read once when the module is loaded: reading it means setting it, and a file another thread made in
# between would get too wide permissions (bridge.py answers in threads).
UMASK = os.umask(0)
os.umask(UMASK)


def dump_atomic(obj, path, encoding=None, **how):
    """json.dump(obj, open(path, 'w', encoding=encoding), **how), all or nothing: how is passed to json.dump unchanged.
    A link at path is replaced by the file (open(path, 'w') would have written through it)."""
    d = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix='.' + os.path.basename(path) + '.', suffix='.tmp', dir=d)
    try:
        os.chmod(tmp, 0o666 & ~UMASK)         # mkstemp makes the file for its owner only
        with os.fdopen(fd, 'w', encoding=encoding) as f:
            json.dump(obj, f, **how)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
