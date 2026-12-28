from tools import strip_classification
from tools.strip_classification import strip

TEXT = (
    "id: a.b\n"
    "description: Mentions\n"
    "  classification: kept because it is table text\n"
    "attributes:\n"
    "- id: a.b.c\n"
    "  description: |\n"
    "    classification: also kept\n"
    "  physical:\n"
    "    name: C\n"
    "  classification: unclassified\n"
    "- id: a.b.d\n"
    "  description: The word classification: stays.\n"
    "  classification: pii\n"
    "keys:\n"
    "  primary: []\n"
)


def test_two_classification_lines_are_removed_and_nothing_else():
    out = strip(TEXT)
    assert out == TEXT.replace("  classification: unclassified\n", "").replace("  classification: pii\n", "")
    assert "classification: kept because" in out and "classification: also kept" in out
    assert "The word classification: stays." in out


def test_crlf_is_kept():
    text = TEXT.replace("\n", "\r\n")
    assert strip(text) == TEXT.replace("  classification: unclassified\n", "").replace(
        "  classification: pii\n", "").replace("\n", "\r\n")


def test_a_file_without_the_field_is_unchanged():
    assert strip("id: a\nattributes: []\n") == "id: a\nattributes: []\n"


def test_main_rewrites_files_and_leaves_manifests(tmp_path, monkeypatch):
    folder = tmp_path / "models" / "p" / "m"
    folder.mkdir(parents=True)
    (folder / "T.yaml").write_bytes(TEXT.replace("\n", "\r\n").encode())
    (folder / "model.yaml").write_text("platform: p\n", encoding="utf-8")
    monkeypatch.setenv("DMC_MODELS_ROOT", str(tmp_path))
    assert strip_classification.main() == 0
    assert b"unclassified" not in (folder / "T.yaml").read_bytes()
    assert (folder / "model.yaml").read_text(encoding="utf-8") == "platform: p\n"
