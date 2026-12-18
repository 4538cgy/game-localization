"""Shared test tools. Every test works on a temporary copy and never touches the network."""
import contextlib
import io
import json
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
SCRIPTS = PLUGIN / "skills" / "game-localization" / "scripts"
EXAMPLES = PLUGIN / "examples"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPTS))
import l10n  # noqa: E402


def run(*args, config=None):
    """Run the command line in this process. Return (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    extra = ["--config", str(config)] if config else []
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = l10n.main([*map(str, args), *extra])
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class ProjectCase(unittest.TestCase):
    """Gives each test a scratch folder."""

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.root = Path(self._temp.name).resolve()

    def copy(self, name):
        shutil.copytree(EXAMPLES / name, self.root, dirs_exist_ok=True)
        self.config = self.root / "l10n.config.json"
        return self.root

    def project(self, source, targets, **config):
        """A flat JSON project from plain dicts."""
        self.config = self.root / "l10n.config.json"
        settings = {"source_locale": "en", "locales": list(targets), "files": "{locale}.json", **config}
        self.save("l10n.config.json", settings)
        self.save(f"{settings['source_locale']}.json", source)
        for locale, table in targets.items():
            self.save(f"{locale}.json", table)

    def save(self, rel, data):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def read(self, rel):
        return json.loads((self.root / rel).read_text(encoding="utf-8"))

    def l10n(self, *args):
        return run(*args, config=self.config)

    def data(self, *args):
        return json.loads(self.l10n(*args, "--json")[1])

    def found(self, *args):
        return {(f["locale"], f["key"], f["check"]) for f in self.data("check", *args)["findings"]}

    def checks(self, source, value, locale="de", **config):
        """Names of the checks one translation trips."""
        self.project({"k": source}, {locale: {"k": value}}, **config)
        return {f["check"] for f in self.data("check")["findings"]}

    def answer(self, chunk, translations, **more):
        self.save(f"l10n-work/{chunk}.out.json", {"chunk": chunk, "translations": translations, **more})
        return self.root / "l10n-work" / f"{chunk}.out.json"


def tiny_font(widths, units=1000):
    """Build a font file that has only a character map and widths. `widths` maps characters to units."""
    chars = sorted(widths)
    groups = b"".join(struct.pack(">III", ord(c), ord(c), i + 1) for i, c in enumerate(chars))
    table12 = struct.pack(">HHIII", 12, 0, 16 + len(groups), 0, len(chars)) + groups
    bmp = [c for c in chars if ord(c) < 0xFFFF]
    segments = [(ord(c), ord(c), (chars.index(c) + 1 - ord(c)) & 0xFFFF) for c in bmp] + [(0xFFFF, 0xFFFF, 1)]
    n = len(segments)
    body = struct.pack(f">{n}H", *(s[1] for s in segments)) + b"\0\0" + struct.pack(f">{n}H", *(s[0] for s in segments))
    body += struct.pack(f">{n}H", *(s[2] for s in segments)) + b"\0\0" * n
    table4 = struct.pack(">HHHHHHH", 4, 14 + len(body), 0, n * 2, 0, 0, 0) + body
    cmap = struct.pack(">HH", 0, 2) + struct.pack(">HHI", 3, 1, 20) + struct.pack(">HHI", 3, 10, 20 + len(table4)) + table4 + table12
    head = bytearray(54)
    head[18:20] = struct.pack(">H", units)
    hhea = bytearray(36)
    hhea[34:36] = struct.pack(">H", len(chars) + 1)
    hmtx = struct.pack(">Hh", 500, 0) + b"".join(struct.pack(">Hh", widths[c], 0) for c in chars)
    tables = {b"cmap": cmap, b"head": bytes(head), b"hhea": bytes(hhea), b"hmtx": hmtx}
    out, offset, blob = struct.pack(">4sHHHH", b"\0\1\0\0", len(tables), 0, 0, 0), 12 + 16 * len(tables), b""
    for tag, data in tables.items():
        out += struct.pack(">4sIII", tag, 0, offset + len(blob), len(data))
        blob += data + b"\0" * (-len(data) % 4)
    return out + blob
