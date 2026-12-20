"""Write a file whole, so no reader ever sees it half-written: debrief's last look and
the due-date calendar."""

import errno
import os
import tempfile
from pathlib import Path

# fsync's errors for a filesystem that cannot sync (FUSE, some network mounts).
SYNC_UNSUPPORTED = (errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP)


def write_atomically(path: Path, data: bytes) -> None:
    """Replace path with data: a file of its own beside it (mode 600), synced where the
    filesystem can, then renamed over it; never read half-written, even while another
    process writes it (the last renamed wins). Raise OSError when it cannot be written.
    """
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=path.name, delete=False
    ) as written:
        temporary = Path(written.name)
        try:
            written.write(data)
            written.flush()
            try:
                os.fsync(written.fileno())
            except OSError as error:  # some mounts cannot sync; any other error is one
                if error.errno not in SYNC_UNSUPPORTED:
                    raise
            written.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)  # gone once renamed
