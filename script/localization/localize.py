#!/usr/bin/env python3
"""Replaces user-visible English string literals in Zed's source with translations.

Only literals in a known UI position (see `UI_CALLS` and `UI_BINDINGS`) are
candidates, so identifiers, settings keys, log messages and strings that are
sent to language models are left alone.

    localize.py extract   Print the strings that have no translation yet, as JSON.
    localize.py apply     Rewrite the source files in place.
    localize.py check     Validate the translations. Run it on sources that aren't translated yet.
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

from rust_strings import encode, find_literals, split_elements

ROOT = Path(__file__).resolve().parents[2]
TRANSLATIONS = Path(__file__).resolve().parent / "zh-CN.json"

EXCLUDED_CRATES = {
    # Text produced here is sent to models or to other processes, or isn't part of the app.
    # Only strings listed for a specific file are translated.
    "acp_tools", "agent", "agent_servers", "cli", "collab", "component_preview",
    "edit_prediction_cli", "eval", "eval_cli", "eval_utils", "extension_cli", "install_cli_helper",
    "language_model", "language_model_core", "remote_server", "schema_generator", "storybook",
    "project_benchmarks", "worktree_benchmarks", "xtask",
    "acp_thread", "anthropic", "client", "context_server", "copilot_chat", "dap_adapters",
    "debugger_tools", "etw_tracing", "extension_suggest", "fs", "google_ai", "http_proxy",
    "inspector_ui", "languages", "managed_resources", "migrator", "miniprofiler_ui", "mistral",
    "open_router", "project", "settings", "sqlez_macros", "git_hosting_providers", "theme_importer", "docs_preprocessor",
}
EXCLUDED_PATH = re.compile(r"/(tests?|examples|benches|stories|previews?)/|(_|/)tests?\.rs$|/build\.rs$")

# Maps a call to the indexes of the arguments that it displays.
UI_CALLS = {
    "Label::new": {0}, "LabelLike::new": {0}, "Headline::new": {0}, "LoadingLabel::new": {0},
    "HighlightedLabel::new": {0}, "SpinnerLabel::with_text": {0},
    "Button::new": {1}, "ButtonLink::new": {0}, "ToggleButtonWithIcon::new": {0},
    "ToggleButtonSimple::new": {0}, "SplitButton::new": {1}, "split_button": {1},
    "CopyButton::new": set(), "PickerAction::button": {0},
    "Tooltip::text": {0}, "Tooltip::simple": {0}, "Tooltip::new": {0},
    "Tooltip::for_action": {0}, "Tooltip::for_action_in": {0},
    "Tooltip::for_action_title": {0}, "Tooltip::for_action_title_in": {0},
    "Tooltip::with_meta": {0, 2}, "Tooltip::with_meta_in": {0, 2},
    ".tooltip_label": {0}, ".aria_label": {0}, ".meta": {0},
    ".header": {0}, ".entry": {0}, ".action": {0}, ".toggleable_entry": {0}, ".submenu": {0},
    ".action_disabled_when": {1}, ".link": {0}, ".action_checked": {0}, ".label": {0},
    ".custom_entry": set(), ".submenu_with_icon": {0}, ".action_checked_with_disabled": {0},
    ".action_with_disabled": {0}, ".entry_with_end_slot": {0}, ".link_with_handler": {0},
    ".selected_label": {0}, "ContextMenuEntry::new": {0}, "toggle_entry": {1},
    "MenuItem::action": {0}, "MenuItem::os_action": {0}, "MenuItem::os_submenu": {0},
    "Menu::new": {0}, "Menu": {0},
    ".child": {0}, ".children": {0}, ".title": {0}, ".with_title": {0}, ".description": {0},
    ".primary_message": {0}, ".secondary_message": {0}, ".more_info_message": {0},
    ".button_label": {0}, ".set_placeholder_text": {0}, ".placeholder": {0},
    "MessageNotification::new": {0}, "StatusToast::new": {0}, "Toast::new": {1}, ".on_click": {0},
    ".show_error": {0}, ".detach_and_prompt_err": {0}, ".prompt_err": {0}, ".prompt": {1, 2, 3},
    "ListBulletItem::new": {0}, "ListHeader::new": {0}, "ListSubHeader::new": {0},
    "ModalHeader::headline": {0}, ".headline": {0}, "AlertModal::new": {1}, "Callout::new": set(),
    "InputField::new": {2}, "SettingsSectionHeader::new": {0}, "InlineDescription::Text": {0},
    "SettingsPageItem::SettingItem": {0}, "SettingsPageItem::SectionHeader": {0},
    "SettingsPageItem::SubPageLink": {0}, "SettingsPageItem::DynamicItem": {0},
    "SettingsPageItem::ActionLink": {0}, ".push_dynamic_sub_page": {1}, "SettingItem": {0},
    "ErrorAction::link": {0}, "ProjectPickerEntry::Header": {0}, "PermissionOption::new": set(),
    "Switch::new": set(), "SwitchField::new": {1, 2}, ".render_error_callout": {0},
    "render_form_field": {0, 1, 2}, "render_capability_checkbox": {2}, "SandboxGroup::new": {0},
    "render_local_action_button": {3}, "action_tooltip_container": {0}, "add_filter": {0},
    "SandboxRow::message": {0}, "InstructionListItem::new": {0, 1, 2}, "ConfiguredApiCard::new": {0, 1},
    "Self::render_history_placeholder": {0}, ".render_feature_upsell_banner": {0},
}

UI_BINDINGS = re.compile(
    r"^(\w*_)?(label|title|tooltip|tooltip_text|tooltip_label|message|text|description"
    r"|header|heading|headline|placeholder|placeholder_text|meta|subtitle|caption|prompt|detail"
    r"|answers|LABEL|TITLE|MESSAGE|DESCRIPTION|PLACEHOLDER)$"
)
UI_FIELDS = {
    "title", "description", "label", "tooltip", "tooltip_label", "tooltip_text", "placeholder",
    "headline", "subtitle", "message", "button_label",
}

# These only pass a string through to the call or binding around them.
TRANSPARENT = {
    "format!", "Some", "Ok", "SharedString::from", "SharedString::new_static", "SharedString::new",
    "String::from", "Arc::from", "Cow::Borrowed", "Text::new", "text!", "vec!", ".when", ".when_some",
    ".map", ".unwrap_or", ".unwrap_or_else", ".then", ".then_some", ".map_or", ".map_or_else",
    ".unwrap_or_default", ".or_else", ".or", ".and_then", ".chain", "Box::new", ".into",
    ".concat", ".when_else",
}
# Anything nested in one of these is never shown, or only shown in developer tooling.
OPAQUE = {
    "single_example", "example_group_with_title", "example_group", "ThreadItem::new", "TreeViewItem::new",
    "telemetry::event!", "json!", "serde_json::json!", ".key_context", ".id", ".debug_selector",
    "metric_rating",
}

# Literals that code compares with a translated string.
COMPARED = {
    ("crates/settings_ui/src/settings_ui.rs", "LLM Providers"),
    ("crates/workspace/src/pane.rs", "Rename"),
}
UNTRANSLATED = {
    # GPUI looks for the menu with this exact name to add the list of open windows on macOS.
    ("crates/zed/src/zed/app_menus.rs", "Window"),
    # These end up in the suggested commit message.
    ("crates/git_ui/src/git_panel.rs", "Create"),
    ("crates/git_ui/src/git_panel.rs", "Delete"),
    ("crates/git_ui/src/git_panel.rs", "Update"),
}

WORD = re.compile(r"[A-Za-z]{2,}")
PLACEHOLDER = re.compile(r"\{\{|\}\}|\{[^{}]*\}")


def is_excluded(relative):
    return relative.split("/")[1] in EXCLUDED_CRATES


def source_files(translations):
    for path in sorted((ROOT / "crates").rglob("*.rs")):
        relative = path.relative_to(ROOT).as_posix()
        if EXCLUDED_PATH.search(relative):
            continue
        if is_excluded(relative) and relative not in translations.files:
            continue
        yield path, relative


def is_ui_literal(literal):
    if literal.in_test or literal.in_attribute or not WORD.search(PLACEHOLDER.sub("", literal.value)):
        return False
    if literal.next in ("=>", "==", "!=", "|") or literal.previous in ("==", "!=", "|"):
        return False
    if any(entry[1] in OPAQUE for entry in literal.context):
        return False
    for kind, name, *argument in literal.context:
        if kind == "let":
            return bool(UI_BINDINGS.match(name))
        if kind == "field":
            return name in UI_FIELDS
        if name not in TRANSPARENT:
            return argument[0] in UI_CALLS.get(name, ())
    return False


def is_prompt_answer(literal):
    return literal.context[:1] in (
        [("call", ".prompt", 3)], [("let", "answers")], [("let", "options")]
    )


class Translations:
    def __init__(self):
        data = json.loads(TRANSLATIONS.read_text(encoding="utf-8")) if TRANSLATIONS.exists() else {}
        self.shared = data.get("shared", {})
        # Strings in these files are translated wherever they appear outside of tests.
        self.files = data.get("files", {})

    def is_candidate(self, relative, literal):
        if (relative, literal.value) in UNTRANSLATED or literal.in_test or literal.in_attribute:
            return False
        if (relative, literal.value) in COMPARED:
            return True
        if literal.value in self.files.get(relative, {}):
            # In `.map_err(|_| "...")` the pipe closes the closure's parameters, not a pattern.
            in_closure = bool(literal.context) and literal.context[0][1] == ".map_err"
            return (
                literal.next not in ("=>", "==", "!=", "|")
                and (literal.previous not in ("==", "!=", "|") or in_closure)
                and not any(entry[1] in OPAQUE for entry in literal.context)
            )
        return not is_excluded(relative) and is_ui_literal(literal)

    def get(self, relative, value):
        return self.files.get(relative, {}).get(value) or self.shared.get(value)


def rewrite(source, relative, translations):
    replacements = []
    answer_arrays = {}
    for literal in find_literals(source):
        if not translations.is_candidate(relative, literal):
            continue
        translation = translations.get(relative, literal.value)
        if translation is None:
            continue
        if is_prompt_answer(literal) and source[literal.opening] == "[":
            answer_arrays[literal.opening] = None
        else:
            replacements.append((literal.start, literal.end, encode(translation)))

    # GPUI recognizes the OK and Cancel buttons by their English labels unless they are explicit.
    for opening in answer_arrays:
        elements, _ = split_elements(source, opening)
        for start, end in elements:
            text = source[start:end]
            if not text.startswith('"'):
                replacements.append((start, end, f"gpui::PromptButton::new({text})"))
                continue
            value = text[1:-1]
            constructor = {"ok": "ok", "cancel": "cancel"}.get(value.lower(), "new")
            label = encode(translations.get(relative, value) or value)
            replacements.append((start, end, f"gpui::PromptButton::{constructor}({label})"))

    for start, end, text in sorted(replacements, reverse=True):
        source = source[:start] + text + source[end:]
    return source, len(replacements)


def extract(translations):
    missing = {}
    for path, relative in source_files(translations):
        for literal in find_literals(path.read_text(encoding="utf-8")):
            if translations.is_candidate(relative, literal) and not translations.get(relative, literal.value):
                missing.setdefault(literal.value, f"{relative}:{literal.line}")
    json.dump(missing, sys.stdout, ensure_ascii=False, indent=1)
    print()


def apply(translations):
    total = 0
    for path, relative in source_files(translations):
        source = path.read_text(encoding="utf-8")
        rewritten, count = rewrite(source, relative, translations)
        if count:
            path.write_text(rewritten, encoding="utf-8")
            total += count
    print(f"replaced {total} strings; run `cargo fmt --all` next")


def placeholders(value):
    """Returns the arguments that a format string uses, numbering the implicit ones."""
    result = set()
    position = 0
    for match in PLACEHOLDER.findall(value):
        if match in ("{{", "}}"):
            continue
        name = match[1:-1].split(":")[0]
        if not name:
            name = str(position)
            position += 1
        result.add(name)
    return result


def check(translations):
    problems = []
    scopes = [("shared", translations.shared), *translations.files.items()]
    for scope, entries in scopes:
        for original, translation in entries.items():
            translation = translation or translations.shared.get(original)
            if translation is None:
                problems.append(f"{scope}: no translation for {original!r}")
            elif placeholders(original) != placeholders(translation):
                problems.append(f"{scope}: placeholders differ: {original!r} -> {translation!r}")
    for relative, entries in translations.files.items():
        path = ROOT / relative
        source = path.read_text(encoding="utf-8") if path.exists() else ""
        present = {
            literal.value
            for literal in find_literals(source)
            if translations.is_candidate(relative, literal)
        }
        problems += [f"{relative}: not found: {original!r}" for original in entries if original not in present]
    print("\n".join(problems) or "no problems found")
    return 1 if problems else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = {"extract": extract, "apply": apply, "check": check}
    parser.add_argument("command", choices=commands)
    sys.exit(commands[parser.parse_args().command](Translations()))
