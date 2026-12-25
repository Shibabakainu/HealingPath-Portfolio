"""One process-wide gate around actual synchronous Argon2 execution, never a queue."""
import os
import threading
from contextlib import contextmanager
from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError, InvalidHashError

hasher = PasswordHasher(type=Type.ID)


class PasswordUnavailable(Exception):pass
class PasswordBusy(PasswordUnavailable):pass


class PasswordGate:
    def __init__(self, maximum):
        if maximum not in (1, 2):raise ValueError('Password concurrency must be 1 or 2')
        self.permits=threading.BoundedSemaphore(maximum)
        self.lock=threading.Lock()
        self.active=0
        self.peak=0

    @contextmanager
    def execution(self):
        # No waiting workers retaining request/password/DB state behind this gate.
        if not self.permits.acquire(blocking=False):raise PasswordBusy()
        with self.lock:
            self.active+=1
            self.peak=max(self.peak,self.active)
        try:yield
        finally:
            with self.lock:self.active-=1
            self.permits.release()


gate=PasswordGate(int(os.getenv('HEALINGPATH_PASSWORD_CONCURRENCY','2')))


def hash_password(password):
    # The permit belongs to the executing thread, including if its caller cancels.
    with gate.execution():
        try:return hasher.hash(password)
        except Exception:raise PasswordUnavailable() from None


def verify(encoded, password):
    with gate.execution():
        try:return hasher.verify(encoded, password)
        except (VerificationError, InvalidHashError):return False
        except Exception:raise PasswordUnavailable() from None


# Unknown users take the same guarded verification path. Parameters stay unchanged.
dummy_hash = hash_password('nonparticipant-dummy-verification')
