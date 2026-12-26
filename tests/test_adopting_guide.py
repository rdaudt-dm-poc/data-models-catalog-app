from pathlib import Path

ROOT = Path(__file__).parent.parent
GUIDE = (ROOT / "docs" / "adopting.md").read_text(encoding="utf-8")


def test_the_guide_names_every_secret_and_variable_the_workflows_read():
    for name in ("ANTHROPIC_API_KEY", "APP_PRIVATE_KEY", "APP_CLIENT_ID", "APP_SLUG",
                 "TELEGRAM_BOT_TOKEN", "CHAT_DA", "CHAT_MEMBER"):
        assert name in GUIDE, name


def test_the_guide_names_the_configure_flags():
    for flag in ("--answers", "--force", "--check", "--render-rulesets", "--no-github"):
        assert flag in GUIDE, flag


def test_the_guide_has_no_personal_values_and_puts_no_value_on_a_command_line():
    assert "--body" not in GUIDE and not any(word in GUIDE.lower() for word in ("rda" "udt", "roque" "daudt"))


def test_the_readme_links_the_guide_and_the_guide_exists():
    assert "docs/adopting.md" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_every_flag_the_guide_names_is_one_the_tool_accepts():
    from tools import configure
    source = Path(configure.__file__).read_text(encoding="utf-8")
    for flag in ("--answers", "--force", "--check", "--render-rulesets", "--no-github"):
        assert f'"{flag}"' in source, flag
