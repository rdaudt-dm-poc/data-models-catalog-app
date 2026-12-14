from pathlib import Path

import pytest
import yaml

from tools import validate, yamlio
from tools.preview import working_files

FIXTURES = Path(__file__).parent / "fixtures"

EDGE_TEXTS = [
    "",
    "a: [",
    "a:\n\tb: 1\n",
    "a: 1\na: 2\n",
    "[" * 100 + "]" * 100,
    "[" * 1500 + "]" * 1500,  # too deep for both parsers (different error types)
    "a: &x [1, 2]\nb: *x\n",
    "a: |\n  line one\n  line two\n",
    "name: Zoë – 日本語\n",
    "a: !!python/object:os.system x\n",
    "a: 1\r\nb: 2\r\n",
    "﻿a: 1\n",
]


def _outcome(function, text):
    try:
        return ("ok", function(text))
    except (yaml.YAMLError, ValueError, RecursionError):
        return ("error", None)


def test_load_equals_safe_load_on_every_fixture_file():
    files = list((FIXTURES / "models").rglob("*.yaml"))
    assert files
    for path in files:
        text = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
        assert yamlio.load(text) == yaml.safe_load(text), path


@pytest.mark.parametrize("text", EDGE_TEXTS)
def test_load_equals_safe_load_on_edge_text(text):
    assert _outcome(yamlio.load, text) == _outcome(yaml.safe_load, text)


@pytest.mark.parametrize("text", ["a: [", "a: !!python/object:os.system x\n", "a: b: c\n"])
def test_bad_text_raises_yaml_error_like_safe_load(text):
    with pytest.raises(yaml.YAMLError):
        yaml.safe_load(text)
    with pytest.raises(yaml.YAMLError):
        yamlio.load(text)


def test_model_errors_parses_each_file_once(monkeypatch):
    files = working_files(FIXTURES)
    calls = []
    real = yamlio.load
    monkeypatch.setattr(yamlio, "load", lambda text: calls.append(1) or real(text))
    validate.model_errors(files)
    yaml_files = [p for p in files if p.endswith(".yaml")]
    assert len(calls) == len(yaml_files)


def test_too_deep_flow_raises_in_both_loaders():
    text = "[" * 1100 + "]" * 1100
    with pytest.raises(Exception):
        yaml.safe_load(text)
    with pytest.raises(Exception):
        yamlio.load(text)


def test_c_loader_accepts_a_tab_after_the_colon_which_safe_load_rejects():
    # Documented divergence: only libyaml accepts this.
    if not yamlio.FAST:
        pytest.skip("libyaml not available")
    with pytest.raises(yaml.YAMLError):
        yaml.safe_load("a:\tb\n")
    assert yamlio.load("a:\tb\n") == {"a": "b"}


def test_load_falls_back_to_safe_loader_without_libyaml(monkeypatch):
    monkeypatch.setattr(yamlio, "_LOADER", yaml.SafeLoader)
    assert yamlio.load("a: [1, 2]\nb: x\n") == {"a": [1, 2], "b": "x"}
    with pytest.raises(yaml.YAMLError):
        yamlio.load("a: [")


def test_import_selects_safe_loader_when_libyaml_is_missing(monkeypatch):
    import importlib
    monkeypatch.setattr(yaml, "__with_libyaml__", False)
    reloaded = importlib.reload(yamlio)
    try:
        assert reloaded.FAST is False and reloaded._LOADER is yaml.SafeLoader
        assert reloaded.load("a: 1\n") == {"a": 1}
    finally:
        monkeypatch.undo()
        importlib.reload(yamlio)
