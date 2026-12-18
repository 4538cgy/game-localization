# File formats

## Built in

| `format` | Reads | `format_options` |
|---|---|---|
| `flat-json` | `{"key": "text"}`. Keys are literal, so dots and whole sentences are fine | none |
| `nested-json` | objects and lists. Paths look like `menu.start` and `tips[0]`; a dot inside a name is written `\.` | none |
| `csv` | one column per language, or one file per language | `key_column` (default: a column named key, keys or id, else the first), `columns` (`{"de": "German(de)"}` for Unity Localization exports), `value_column` (for one file per language), `note_column`, `context_column` (default `?context`), `delimiter` (`"\t"` for TSV) |
| `po` | gettext PO and POT, with contexts, plural forms, fuzzy marks and translator comments | none |

Order, indentation, byte-order mark and line endings are kept, so diffs show only real changes. Two exceptions: JSON lists and objects written on one line inside an indented file are spread over several, and CSV quotes are normalised to where they are needed.

PO with source text as `msgid`: set `"key_mode": "source"` and `"source_file": "po/game.pot"`. Extract and update the template with your engine's own tool or `xgettext` and `msgmerge`. This script then checks, splits and merges.

## Adding a format

An adapter turns file text into a table and back. It never opens files, so the writing rules (lock, re-read, atomic replace, damage check) stay the same for all formats.

An adapter is Python code that runs with your permissions on every command, including read-only ones. In a project you did not write, read the adapter named in `l10n.config.json` first.

1. Put a file in your project, for example `tools/lang_adapter.py`:

```python
from l10n_core.adapters import Adapter, Parsed


class Lang(Adapter):
    name = "lang"

    def parse(self, text, locale):
        parsed = Parsed()
        for line in text.split("\n"):
            if "=" in line and not line.startswith("#"):
                key, value = line.split("=", 1)
                parsed.entries[key] = value
        return parsed

    def render(self, text, locale, changes, removals=(), source=None):
        left, lines = dict(changes), []
        for line in text.rstrip("\n").split("\n") if text else []:
            key = line.split("=", 1)[0]
            if key in removals:
                continue
            lines.append(f"{key}={left.pop(key)}" if key in left else line)
        return "\n".join(lines + [f"{k}={v}" for k, v in left.items()]) + "\n"


ADAPTER = Lang
```

2. Set `"format": "tools/lang_adapter.py"`. Values from `format_options` arrive as `self.options`.
3. Run `status` and compare the count with what you expect. Then translate one string and look at the diff.

Rules for `render`:
- Start from `text` and change only the keys in `changes`. Keep every other line, comment and the order. The script compares before and after, and refuses to write if another entry changed.
- `text` is `""` when the language has no file yet.
- Raise `L10nError` (from `l10n_core`) for anything you cannot do safely.

`Parsed` can also carry `notes` (key to translator comment), `problems` (such as duplicate keys), `fuzzy`, `previous`, `plurals` and `categories`. The `Po` class in `scripts/l10n_core/adapters.py` uses all of them.

An adapter is Python code that runs with your permissions. Use only adapters you have read.
