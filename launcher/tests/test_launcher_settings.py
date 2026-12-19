"""Tests of reading launcher.yaml, and that each host's is valid."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "launcher"))
from launcher_settings import SettingsError, read_settings  # noqa: E402


@pytest.fixture
def read(tmp_path, monkeypatch):
    monkeypatch.setenv("SOME_DIR", "/some/dir")

    def read(text):
        path = tmp_path / "launcher.yaml"
        path.write_text(text)
        return read_settings(path)
    return read


@pytest.mark.parametrize("text", ["", "{}", "files: {}", "api_recorder: {}"])
def test_defaults(read, text):
    config, warnings = read(text)
    assert (config.files.copy, config.files.read, config.files.write, config.env) == ({}, [], [], {})
    assert (config.api_recorder.enabled, config.api_recorder.keep_days) == (False, 7)
    assert warnings == []


def test_values(read):
    config, warnings = read("files: {copy: {$SOME_DIR/a: '${SOME_DIR}/b'}, read: [$SOME_DIR/missing]}\n"
                            "env: {A: $SOME_DIR}\napi_recorder: {enabled: true, keep_days: 3}")
    assert config.files.copy == {"/some/dir/a": "/some/dir/b"}
    assert config.env == {"A": "/some/dir"}
    assert (config.api_recorder.enabled, config.api_recorder.keep_days) == (True, 3)
    warning, = warnings
    assert "'/some/dir/missing' does not exist" in warning


@pytest.mark.parametrize("text, where", [
    ("api_recorder: {enabled: 'yes'}", "api_recorder: enabled: 'yes' is not of type 'boolean'"),
    ("api_recorder: {enable: true}", "api_recorder: .*'enable' was unexpected"),
    ("api_recorder: {keep_days: 0}", "api_recorder: keep_days: 0 is less than"),
    ("api_recorder: true", "api_recorder: True is not of type 'object'"),
    ("api_recorder:", "api_recorder: None is not of type 'object'"),
    ("other: 1", "the top level: .*'other' was unexpected"),
    ("- a", "the top level: .* is not of type 'object'"),
    ("env: {1: a}", "env: 1 is not of type 'string'"),
    ("env: {A: 1}", "env: A: 1 is not of type 'string'"),
    ("env: {A: $NOT_DEFINED_HERE}", "NOT_DEFINED_HERE is not defined"),
    ("env: {", "cannot read"),
    ("api_recorder: {enabled: true}\napi_recorder: {keep_days: 3}", "'api_recorder' is given twice"),
    ("env: {A: a, A: b}", "'A' is given twice"),
    ("env: {A: 2026-13-45}", "cannot read"),
    ("env: {[a]: b}", "cannot read|not of type"),
])
def test_invalid(read, text, where):
    with pytest.raises(SettingsError, match=where):
        read(text)


def test_not_utf8(tmp_path):
    (tmp_path / "launcher.yaml").write_bytes(b"env: {A: \xff}")
    with pytest.raises(SettingsError, match="cannot read"):
        read_settings(tmp_path / "launcher.yaml")


def test_missing_file(tmp_path):
    with pytest.raises(SettingsError, match="cannot read"):
        read_settings(tmp_path / "missing")


@pytest.mark.parametrize("path", list(ROOT.glob("hosts/*/launcher.yaml")), ids=lambda p: p.parent.name)
def test_of_each_host(path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/run/user/1000")
    read_settings(path)
