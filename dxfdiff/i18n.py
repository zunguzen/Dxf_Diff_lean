"""Minimal i18n for the GUI: a translation table plus a small persisted
settings file that remembers the user's chosen language across runs.

Russian is the default language; English is the alternative.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

DEFAULT_LANGUAGE = "ru"
LANGUAGES = {"ru": "Русский", "en": "English"}

# key -> {"ru": ..., "en": ...}. Values may contain str.format() placeholders.
TRANSLATIONS: dict[str, dict[str, str]] = {
    "app_title": {"ru": "dxfdiff — визуальное сравнение DXF/DWG", "en": "dxfdiff - DXF/DWG graphical diff"},
    "menu_file": {"ru": "Файл", "en": "File"},
    "menu_open_old": {"ru": "Открыть старый файл...", "en": "Open Old File..."},
    "menu_open_new": {"ru": "Открыть новый файл...", "en": "Open New File..."},
    "menu_export_diff": {"ru": "Экспорт результата...", "en": "Export Diff File..."},
    "menu_export_image": {"ru": "Экспорт изображения...", "en": "Export Image..."},
    "menu_exit": {"ru": "Выход", "en": "Exit"},
    "menu_preferences": {"ru": "Настройки", "en": "Preferences"},
    "menu_language": {"ru": "Язык", "en": "Language"},
    "menu_help": {"ru": "Справка", "en": "Help"},
    "menu_about": {"ru": "О программе", "en": "About"},
    "label_old_file": {"ru": "Старый файл:", "en": "Old file:"},
    "label_new_file": {"ru": "Новый файл:", "en": "New file:"},
    "label_precision": {"ru": "Точность:", "en": "Precision:"},
    "btn_browse": {"ru": "Обзор...", "en": "Browse..."},
    "btn_compare": {"ru": "Сравнить", "en": "Compare"},
    "legend_title": {"ru": "Легенда / видимость", "en": "Legend / visibility"},
    "status_unchanged": {"ru": "Без изменений", "en": "Unchanged"},
    "status_removed": {"ru": "Удалено", "en": "Removed"},
    "status_added": {"ru": "Добавлено", "en": "Added"},
    "status_modified_old": {"ru": "Изменено (было)", "en": "Modified - old"},
    "status_modified_new": {"ru": "Изменено (стало)", "en": "Modified - new"},
    "summary_title": {"ru": "Сводка", "en": "Summary"},
    "summary_unchanged": {"ru": "Без изменений : {n}", "en": "Unchanged : {n}"},
    "summary_removed": {"ru": "Удалено      : {n}", "en": "Removed   : {n}"},
    "summary_added": {"ru": "Добавлено    : {n}", "en": "Added     : {n}"},
    "summary_modified": {"ru": "Изменено     : {n}", "en": "Modified  : {n}"},
    "summary_identical": {"ru": "Чертежи идентичны.", "en": "Drawings are identical."},
    "details_title": {"ru": "Изменения", "en": "Changes"},
    "col_status": {"ru": "Статус", "en": "Status"},
    "col_detail": {"ru": "Подробности", "en": "Detail"},
    "value_removed": {"ru": "удалено", "en": "removed"},
    "value_added": {"ru": "добавлено", "en": "added"},
    "value_modified": {"ru": "изменено", "en": "modified"},
    "status_initial": {
        "ru": "Выберите два файла DXF/DWG и нажмите «Сравнить».",
        "en": "Pick two DXF/DWG files and click Compare.",
    },
    "status_comparing": {"ru": "Сравнение...", "en": "Comparing..."},
    "status_failed": {"ru": "Ошибка.", "en": "Failed."},
    "status_done": {
        "ru": "Готово. без изменений={u} удалено={r} добавлено={a} изменено={m}",
        "en": "Done. unchanged={u} removed={r} added={a} modified={m}",
    },
    "warn_zero": {
        "ru": (
            "В одном из файлов не найдено сопоставимых объектов "
            "(старый={old}, новый={new}). Возможно, файл загрузился не "
            "полностью (внешние ссылки/xref, объекты на другом листе, "
            "или неудачная конвертация DWG), а не то что чертёж пуст."
        ),
        "en": (
            "One file loaded with 0 comparable entities (old={old}, "
            "new={new}). It may not have loaded fully (missing xrefs, "
            "content on a different layout, or a failed DWG conversion) "
            "rather than the drawing actually being empty."
        ),
    },
    "warn_ratio": {
        "ru": (
            "В старом файле {old} сопоставимых объектов, а в новом только "
            "{new} ({ratio}% от старого). Похоже на проблему загрузки "
            "(внешние ссылки/xref, объекты на другом листе, неполная "
            "конвертация DWG), а не на реальное массовое изменение чертежа."
        ),
        "en": (
            "Old file has {old} comparable entities but new has only "
            "{new} ({ratio}% of old). This looks like a loading problem "
            "(missing xrefs, content on a different layout, or an "
            "incomplete DWG conversion) rather than an actual "
            "large-scale drawing change."
        ),
    },
    "label_include_paperspace": {
        "ru": "Включая листы (paperspace)",
        "en": "Include paperspace",
    },
    "label_explode_blocks": {
        "ru": "Разбирать блоки (INSERT)",
        "en": "Explode blocks",
    },
    "label_overlay": {
        "ru": "Сохранять структуру нового файла (наложение)",
        "en": "Preserve new file structure (overlay diff)",
    },
    "label_matching": {
        "ru": "Сопоставление:",
        "en": "Matching:",
    },
    "warn_oversized_group": {
        "ru": "Для некоторых групп объектов точный (оптимальный) подбор пар "
        "пришлось заменить на приближённый из-за большого размера группы:"
        "\n\n{groups}",
        "en": "Exact (optimal) pairing had to fall back to an approximate "
        "match for some entity groups because of their size:\n\n{groups}",
    },
    "warn_oversized_group_item": {
        "ru": "- {dxftype} [{layer}]: {size} объектов в одной связной группе",
        "en": "- {dxftype} [{layer}]: {size} entities in one connected group",
    },
    "warn_unbounded_group": {
        "ru": "Для некоторых групп объектов ограничение на расстояние перемещения "
        "отключено, поэтому все пары старых/новых объектов были перебраны "
        "полностью - это может быть медленно и требовать много памяти:"
        "\n\n{groups}",
        "en": "Some entity groups had no effective move-distance cutoff, so "
        "every old/new pair had to be examined in full - this can be slow "
        "and memory-heavy:\n\n{groups}",
    },
    "warn_unbounded_group_item": {
        "ru": "- {dxftype} [{layer}]: {old}x{new} пар",
        "en": "- {dxftype} [{layer}]: {old}x{new} pairs",
    },
    "version_dialog_title": {
        "ru": "Версия файла",
        "en": "File version",
    },
    "version_dialog_label": {
        "ru": "Сохранить в формате версии:",
        "en": "Save in format version:",
    },
    "version_dialog_hint": {
        "ru": "Выберите версию, которую понимает ваша CAD-программа (например, "
        "AutoCAD 2013–2017 используют формат R2013 и не могут открыть "
        "более новый).",
        "en": "Pick the version your CAD application actually supports (e.g. "
        "AutoCAD 2013-2017 all use the R2013 format and cannot open a "
        "newer one).",
    },
    "export_dialog_title": {
        "ru": "Экспорт результата сравнения",
        "en": "Export diff result",
    },
    "export_dialog_path_label": {
        "ru": "Файл:",
        "en": "File:",
    },
    "msg_export_path_required": {
        "ru": "Укажите путь к файлу.",
        "en": "Please specify a file path.",
    },
    "btn_ok": {"ru": "ОК", "en": "OK"},
    "btn_cancel": {"ru": "Отмена", "en": "Cancel"},
    "warn_dxf_structure": {
        "ru": "Обнаружены проблемы структуры DXF, которые не удалось исправить "
        "автоматически (могут вызвать предупреждение или восстановление при "
        "открытии в CAD-программе):\n\n{errors}",
        "en": "Found DXF structure issues that couldn't be fixed automatically "
        "(may cause a repair/recovery prompt when opening in CAD software):"
        "\n\n{errors}",
    },
    "progress_read_dxf": {"ru": "Чтение {name}...", "en": "Reading {name}..."},
    "progress_read_dwg": {
        "ru": "Конвертация {name} через ODA File Converter...",
        "en": "Converting {name} via ODA File Converter...",
    },
    "progress_write_dxf": {"ru": "Запись {name}...", "en": "Writing {name}..."},
    "progress_write_dwg": {
        "ru": "Конвертация в {name} через ODA File Converter...",
        "en": "Converting to {name} via ODA File Converter...",
    },
    "progress_comparing": {"ru": "Сравнение сущностей...", "en": "Comparing entities..."},
    "progress_building": {"ru": "Построение чертежа сравнения...", "en": "Building diff drawing..."},
    "msg_select_both": {
        "ru": "Пожалуйста, выберите старый и новый файлы.",
        "en": "Please select both an old and a new DXF/DWG file.",
    },
    "msg_file_not_found": {"ru": "Файл не найден:\n{path}", "en": "File not found:\n{path}"},
    "msg_compare_failed": {"ru": "Ошибка сравнения:\n{err}", "en": "Comparison failed:\n{err}"},
    "msg_render_failed": {"ru": "Ошибка отрисовки:\n{err}", "en": "Rendering failed:\n{err}"},
    "msg_run_compare_first": {"ru": "Сначала выполните сравнение.", "en": "Run a comparison first."},
    "msg_export_failed": {"ru": "Ошибка экспорта:\n{err}", "en": "Export failed:\n{err}"},
    "msg_saved_diff": {"ru": "Результат сохранён в {path}", "en": "Diff file saved to {path}"},
    "msg_saved_image": {"ru": "Изображение сохранено в {path}", "en": "Diff image saved to {path}"},
    "dialog_select_old": {"ru": "Выберите старый файл", "en": "Select old file"},
    "dialog_select_new": {"ru": "Выберите новый файл", "en": "Select new file"},
    "about_title": {"ru": "О программе dxfdiff", "en": "About dxfdiff"},
    "about_text": {
        "ru": (
            "dxfdiff {version} — визуальное сравнение чертежей DXF/DWG\n"
            "Использует ezdxf, matplotlib и scipy.\n\n"
            "Цвета: серый — без изменений, красный — удалено, зелёный — добавлено, "
            "оранжевый — изменено (было), голубой — изменено (стало).\n\n"
            "© {year} {author}. Лицензия MIT."
        ),
        "en": (
            "dxfdiff {version} - graphical diff for DXF/DWG drawings\n"
            "Built with ezdxf, matplotlib and scipy.\n\n"
            "Colors: gray=unchanged, red=removed, green=added, "
            "orange=modified(old), cyan=modified(new).\n\n"
            "© {year} {author}. MIT License."
        ),
    },
    "filetype_dxfdwg": {"ru": "Файлы DXF/DWG", "en": "DXF/DWG files"},
    "filetype_dxf": {"ru": "Файлы DXF", "en": "DXF files"},
    "filetype_dwg": {"ru": "Файлы DWG", "en": "DWG files"},
    "filetype_all": {"ru": "Все файлы", "en": "All files"},
    "filetype_png": {"ru": "Изображение PNG", "en": "PNG image"},
    "filetype_svg": {"ru": "Изображение SVG", "en": "SVG image"},
}


def translate(key: str, lang: str, **kwargs) -> str:
    entry = TRANSLATIONS.get(key)
    if entry is None:
        return key
    text = entry.get(lang, entry.get(DEFAULT_LANGUAGE, key))
    return text.format(**kwargs) if kwargs else text


def _settings_path() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", str(Path.home())))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    return base / "dxfdiff" / "settings.json"


def load_language() -> str:
    """Read the persisted language preference, defaulting to Russian."""
    try:
        data = json.loads(_settings_path().read_text(encoding="utf-8"))
        lang = data.get("language")
        if lang in LANGUAGES:
            return lang
    except (OSError, ValueError):
        pass
    return DEFAULT_LANGUAGE


def save_language(lang: str) -> None:
    """Persist the chosen language preference for next launch."""
    path = _settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        existing: dict = {}
        if path.exists():
            try:
                existing = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                existing = {}
        existing["language"] = lang
        path.write_text(json.dumps(existing, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass  # best-effort persistence; a failure here shouldn't break the GUI
