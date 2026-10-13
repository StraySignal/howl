"""Shared fixtures."""
import pytest


@pytest.fixture(autouse=True)
def isolated_library(tmp_path_factory, monkeypatch):
    """Point the speaker library at a throwaway dir so no test can touch the real one."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path_factory.mktemp("xdg")))
