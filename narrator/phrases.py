"""Rewrites rules phrases before they reach the voice server, per narration language.

XTTS reads "Szükséges nyomok: 2." as "második", and "1-gyel" letter by letter. Every language has a template shipped
with the program and the user's own entries, the latter win (null switches a template entry off):
    sablon/<lang>/kifejezesek.json      # shipped
    egyeni/<lang>/kifejezesek.json      # written by the GUI
    {"Szükséges nyomok: {n}.": "{n:jelzős} szükséges nyom kell."}
Variables match a whole number. In Hungarian the output {n} is "kettő", {n:jelzős} "két", {n:vel} "kettővel",
{n:szám} "2", and the remaining numbers at sentence ends and with -vel suffixes are spelled out automatically;
other languages keep the digits, the voice server reads them.
"""

import json
import re
import threading
from pathlib import Path

from pronounce import CUSTOM_DIR, TEMPLATE_DIR, write_json

PHRASES_NAME = "kifejezesek.json"
PHRASES_FILE = TEMPLATE_DIR / "hu" / PHRASES_NAME
FORMS = ("", "jelzős", "vel", "szám")

_ONES = ["", "egy", "kettő", "három", "négy", "öt", "hat", "hét", "nyolc", "kilenc"]
_TENS = ["", "tíz", "húsz", "harminc", "negyven", "ötven", "hatvan", "hetven", "nyolcvan", "kilencven"]
_TENS_JOINED = {1: "tizen", 2: "huszon"}
_INSTRUMENTAL = {
    "nulla": "nullával", "egy": "eggyel", "kettő": "kettővel", "két": "kettővel", "három": "hárommal",
    "négy": "néggyel", "öt": "öttel", "hat": "hattal", "hét": "héttel", "nyolc": "nyolccal", "kilenc": "kilenccel",
    "tíz": "tízzel", "húsz": "hússzal", "harminc": "harminccal", "negyven": "negyvennel", "ötven": "ötvennel",
    "hatvan": "hatvannal", "hetven": "hetvennel", "nyolcvan": "nyolcvannal", "kilencven": "kilencvennel",
    "száz": "százzal", "ezer": "ezerrel",
}
_ENDINGS = sorted(_INSTRUMENTAL, key=len, reverse=True)

_VAR_RE = re.compile(r"\{(\w+)(?::([\wő]*))?\}")
_UPPER = "A-ZÁÉÍÓÖŐÚÜŰ"
_SENTENCE_END_RE = re.compile(rf"(?<![\w./+-])(\d+)\.(?=\s*$|\s+[{_UPPER}])")
_INSTRUMENTAL_RE = re.compile(r"(?<![\w./+-])(\d+)-(?:gy|v|m|t|n|ny|s|z|k|c|l|r|h)?[ae]l(?![\w])")


def _below_thousand(n, attributive):
    hundreds, rest = divmod(n, 100)
    tens, ones = divmod(rest, 10)
    out = ""
    if hundreds:
        out += ("" if hundreds == 1 else _ONES[hundreds] if hundreds != 2 else "két") + "száz"
    if tens:
        out += _TENS_JOINED.get(tens, _TENS[tens]) if ones else _TENS[tens]
    if ones:
        out += "két" if ones == 2 and attributive else _ONES[ones]
    return out


def number_word(n, form=""):
    """Hungarian cardinal: number_word(2) 'kettő', (2, 'jelzős') 'két', (2, 'vel') 'kettővel'."""
    if form == "szám":
        return str(n)
    if n == 0:
        word = "nulla"
    else:
        attributive = form == "jelzős"
        thousands, rest = divmod(n, 1000)
        word = ""
        if thousands:
            word = ("" if thousands == 1 else _below_thousand(thousands, True)) + "ezer"
            if rest and n > 2000:
                word += "-"
        word += _below_thousand(rest, attributive)
    if form == "vel":
        for ending in _ENDINGS:
            if word.endswith(ending):
                return word[:-len(ending)] + _INSTRUMENTAL[ending]
    return word


def _spelled(word, m):
    """A spelled number opening a sentence gets a capital letter."""
    before = m.string[:m.start()].rstrip()
    return word[:1].upper() + word[1:] if not before or before[-1] in ".!?…" else word


def spell_numbers(text):
    """Spells the numbers XTTS misreads: sentence-final ones ('nyomok: 2.') and instrumentals ('1-gyel')."""
    text = _INSTRUMENTAL_RE.sub(lambda m: _spelled(number_word(int(m.group(1)), "vel"), m), text)
    return _SENTENCE_END_RE.sub(lambda m: _spelled(number_word(int(m.group(1))), m) + ".", text)


def compile_template(pattern):
    """'Szükséges nyomok: {n}.' -> regex with a named number group per variable."""
    out, pos, names = "", 0, set()
    for m in _VAR_RE.finditer(pattern):
        out += re.escape(pattern[pos:m.start()])
        name = m.group(1)
        out += rf"(?P={name})" if name in names else rf"(?P<{name}>\d+)"
        names.add(name)
        pos = m.end()
    out += re.escape(pattern[pos:])
    lead = r"(?<![\w])" if pattern[:1].isalnum() or pattern.startswith("{") else ""
    return re.compile(lead + out)


def fill_template(template, values, hungarian=True):
    def var(m):
        name, form = m.group(1), m.group(2) or ""
        if name not in values:
            return m.group(0)
        return number_word(int(values[name]), form) if hungarian else str(int(values[name]))
    return _VAR_RE.sub(var, template)


def _read(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


class Phrases:
    """Thread-safe template table of one language; reloads its files when they change on disk."""

    def __init__(self, lang="hu", template_dir=TEMPLATE_DIR, custom_dir=CUSTOM_DIR):
        self.lang = lang
        self.hungarian = lang == "hu"
        self.template_file = Path(template_dir) / lang / PHRASES_NAME
        self.custom_file = Path(custom_dir) / lang / PHRASES_NAME
        self.lock = threading.Lock()
        self.template = {}   # shipped: pattern -> reading
        self.custom = {}     # the user's own: pattern -> reading, or None = template entry switched off
        self.table = {}      # what applies: the template overridden by the user's entries
        self._compiled = []
        self._stamp = None
        self.reload()

    def _stamps(self):
        return tuple(f.stat().st_mtime if f.is_file() else 0 for f in (self.template_file, self.custom_file))

    def reload(self):
        with self.lock:
            self._stamp = self._stamps()
            self.template = _read(self.template_file)
            self.custom = _read(self.custom_file)
            self._build()

    def _build(self):
        table = dict(self.template)
        table.update(self.custom)
        self.table = {p: t for p, t in table.items() if t}
        compiled = []
        for pattern, template in self.table.items():
            try:
                compiled.append((compile_template(pattern), template))
            except re.error:
                continue
        compiled.sort(key=lambda x: len(x[0].pattern), reverse=True)
        self._compiled = compiled

    def rows(self):
        """[(pattern, reading, 'egyéni' | 'sablon' | 'kikapcsolva')] for the GUI, sorted by pattern."""
        out = []
        for pattern in sorted(set(self.template) | set(self.custom)):
            if pattern in self.custom:
                say = self.custom[pattern]
                out.append((pattern, say or self.template.get(pattern, ""), "egyéni" if say else "kikapcsolva"))
            else:
                out.append((pattern, self.template[pattern], "sablon"))
        return out

    def save(self):
        with self.lock:
            write_json(self.custom_file, self.custom)
            self._build()
            self._stamp = self._stamps()

    def set(self, pattern, template):
        with self.lock:
            self.custom[pattern] = template
        self.save()

    def remove(self, pattern):
        """Own entries go away; a template entry is switched off."""
        with self.lock:
            if pattern in self.template:
                self.custom[pattern] = None
            else:
                self.custom.pop(pattern, None)
        self.save()

    def revert(self, pattern):
        """Back to the template (an own entry without a template goes away)."""
        with self.lock:
            self.custom.pop(pattern, None)
        self.save()

    def apply(self, text):
        if self._stamps() != self._stamp:
            self.reload()
        for regex, template in self._compiled:
            def sub(m, template=template):
                out = fill_template(template, m.groupdict(), self.hungarian)
                if m.group(0)[:1].isupper():
                    out = out[:1].upper() + out[1:]
                return out
            text = regex.sub(sub, text)
        return spell_numbers(text) if self.hungarian else text


class PhraseTables:
    """One Phrases table per narration language, created on first use."""

    def __init__(self, template_dir=TEMPLATE_DIR, custom_dir=CUSTOM_DIR):
        self.template_dir, self.custom_dir = template_dir, custom_dir
        self.lock = threading.Lock()
        self._by_lang = {}

    def get(self, lang):
        with self.lock:
            if lang not in self._by_lang:
                self._by_lang[lang] = Phrases(lang, self.template_dir, self.custom_dir)
            return self._by_lang[lang]
