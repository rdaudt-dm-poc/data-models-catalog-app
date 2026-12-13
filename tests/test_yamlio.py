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


def test_fast_flag_matches_libyaml_availability():
    assert yamlio.FAST is bool(yaml.__with_libyaml__)
