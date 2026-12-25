"""Each test gets an independent process-local rate window, like its temporary DB."""
import pytest
@pytest.fixture(autouse=True)
def isolate_admission(monkeypatch):
    from healingpath.security import admission
    # All database tests must opt into their isolated get_db override. Never
    # allow a missing fixture to touch the configured participant/runtime file.
    def no_runtime_engine():raise AssertionError('Test must use an isolated database fixture')
    monkeypatch.setattr('healingpath.database.get_engine',no_runtime_engine)
    admission.reset()
    yield
    admission.reset()
