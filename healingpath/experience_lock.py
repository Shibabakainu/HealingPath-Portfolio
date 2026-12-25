"""Local cross-worker creation lock; no DB transaction across provider processing.

One lock per participant/database, suitable for this single-host SQLite prototype. Lock files
contain one zero byte, never participant IDs, request inputs or credentials.
"""
import asyncio
import hashlib
import os
from pathlib import Path
import tempfile
import time
from contextlib import asynccontextmanager
from .auth import fail


@asynccontextmanager
async def creation_lock(engine,participant='legacy-test-scope'):
    from .security import positive
    identity = engine.url.render_as_string(hide_password=True)+'|'+participant
    path = Path(tempfile.gettempdir()) / ('healingpath-experience-'+hashlib.sha256(identity.encode()).hexdigest()+'.lock')
    with path.open('a+b') as handle:
        handle.seek(0,2)
        if handle.tell()==0:handle.write(b'0');handle.flush()
        deadline=time.monotonic()+positive('HEALINGPATH_EXPERIENCE_LOCK_SECONDS',2,2)
        while True:
            try:
                handle.seek(0)
                if os.name=='nt':
                    import msvcrt
                    msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
                else:
                    import fcntl
                    fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic()>=deadline:fail(503,'experience_busy')
                await asyncio.sleep(.05)
        try:yield
        finally:
            handle.seek(0)
            if os.name=='nt':msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(handle,fcntl.LOCK_UN)
