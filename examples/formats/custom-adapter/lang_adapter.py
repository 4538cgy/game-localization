"""Adapter for simple key=value .lang files with # comments."""
from l10n_core.adapters import Adapter, Parsed


class Lang(Adapter):
    name = "lang"

    def parse(self, text, locale):
        parsed, note = Parsed(), ""
        for line in text.split("\n"):
            if line.startswith("#"):
                note = line[1:].strip()
            elif "=" in line:
                key, value = line.split("=", 1)
                if key in parsed.entries:
                    parsed.problems.append((key, "key appears twice"))
                parsed.entries[key] = value.replace("\\n", "\n")
                if note:
                    parsed.notes[key] = note
                note = ""
        return parsed

    def render(self, text, locale, changes, removals=(), source=None):
        left = {k: v.replace("\n", "\\n") for k, v in changes.items()}
        lines = []
        for line in text.rstrip("\n").split("\n") if text else []:
            key = line.split("=", 1)[0] if "=" in line and not line.startswith("#") else None
            if key in removals:
                continue
            lines.append(f"{key}={left.pop(key)}" if key in left else line)
        lines += [f"{key}={value}" for key, value in left.items()]
        return "\n".join(lines) + "\n"


ADAPTER = Lang
