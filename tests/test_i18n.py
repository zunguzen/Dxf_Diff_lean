import json

from dxfdiff import i18n


def test_default_language_is_russian():
    assert i18n.DEFAULT_LANGUAGE == "ru"


def test_translate_falls_back_to_default_for_unknown_language():
    assert i18n.translate("btn_compare", "fr") == i18n.translate("btn_compare", "ru")


def test_translate_unknown_key_returns_key_itself():
    assert i18n.translate("no_such_key", "en") == "no_such_key"


def test_translate_formats_placeholders():
    text = i18n.translate("summary_unchanged", "en", n=7)
    assert "7" in text


def test_all_translations_have_ru_and_en():
    for key, entry in i18n.TRANSLATIONS.items():
        assert set(entry) == {"ru", "en"}, key


def test_about_text_includes_version_copyright_and_license():
    for lang in ("ru", "en"):
        text = i18n.translate(
            "about_text", lang, version="0.1.0", year=2026, author="Nikolay Smolin"
        )
        assert "0.1.0" in text
        assert "2026" in text
        assert "Nikolay Smolin" in text
        assert "MIT" in text


def test_language_roundtrip_persists_to_disk(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("APPDATA", raising=False)

    assert i18n.load_language() == "ru"  # no settings file yet -> default

    i18n.save_language("en")
    assert i18n.load_language() == "en"

    settings_file = tmp_path / "dxfdiff" / "settings.json"
    assert json.loads(settings_file.read_text())["language"] == "en"


def test_save_language_preserves_other_keys(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("APPDATA", raising=False)

    settings_file = tmp_path / "dxfdiff" / "settings.json"
    settings_file.parent.mkdir(parents=True)
    settings_file.write_text(json.dumps({"other": "value"}))

    i18n.save_language("en")

    data = json.loads(settings_file.read_text())
    assert data["other"] == "value"
    assert data["language"] == "en"
