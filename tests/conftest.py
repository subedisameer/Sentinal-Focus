import tempfile

import pytest

from sentinel import winsys

# Captured before the autouse fixture below ever patches the module attribute, so a test that asks
# for the real_downloads_dir fixture still reaches winsys.downloads_dir()'s actual implementation.
_real_downloads_dir = winsys.downloads_dir


@pytest.fixture(autouse=True)
def _sandboxed_downloads_dir(monkeypatch):
    """No test may ever read or write the real Downloads folder. FocusStore's backup/restore
    feature (see focusdata.py) calls winsys.downloads_dir() from every save and every first load,
    and most tests build a FocusStore/App/Dashboard without knowing that feature exists at all --
    without this, their saves would leak real files into whatever machine happens to run the
    suite, and worse, a leftover file from one test run would then get silently "restored" into a
    later, otherwise-pristine test's brand new data folder, corrupting its result. A fresh
    temporary directory per test (not a shared one) keeps tests from contaminating each other
    through it, the same way each already gets its own data-folder tempdir.
    """
    with tempfile.TemporaryDirectory() as fake_downloads:
        monkeypatch.setattr(winsys, "downloads_dir", lambda: fake_downloads)
        yield fake_downloads


@pytest.fixture
def real_downloads_dir():
    """For the handful of tests whose whole point is to exercise winsys.downloads_dir() itself --
    bypasses the autouse sandboxing above."""
    return _real_downloads_dir
