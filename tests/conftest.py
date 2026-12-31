import pytest


@pytest.fixture(autouse=True)
def fake_home(tmp_path_factory, monkeypatch):
    """No test may touch the real ~/.tangent/projects.json."""
    home = tmp_path_factory.mktemp("fake-home")
    monkeypatch.setenv("HOME", str(home))
    return home
