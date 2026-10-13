"""Shared fixtures."""
import pytest


@pytest.fixture(autouse=True)
def isolated_dirs(tmp_path_factory, monkeypatch):
    """Point HOME, the speaker library, export profiles and note backups at throwaway dirs, never the real ones.

    HOME matters because the viewer looks for a result's recording in ~ as a last resort; without this a
    same-named real recording would leak into tests.
    """
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path_factory.mktemp("xdg-data")))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path_factory.mktemp("xdg-config")))
