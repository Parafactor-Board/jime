"""Pronunciation of names, per narration language: XTTS reads Hungarian spelling, so 'Thranduil' is sent as 'Tranduil'.

Every language has a template shipped with the program and the user's own entries, the latter win:
    sablon/<lang>/kiejtes.json, sablon/<lang>/kiejtes_jeloltek.txt     # shipped
    egyeni/<lang>/kiejtes.json                                         # written by the GUI
    {"Eadris": "Eadrisz", "Suhatag": null}      # string = own pronunciation, null = leave as written
Hungarian candidates without an entry get an automatic Hungarian-spelling suggestion; other languages have none.
Entries match the word start, so inflected forms follow ('Eadrisnek' -> 'Eadrisznek').
"""

import json
import re
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATE_DIR = HERE / "sablon"
CUSTOM_DIR = HERE / "egyeni"
LEXICON_NAME = "kiejtes.json"
CANDIDATES_NAME = "kiejtes_jeloltek.txt"

LETTERS = "A-Za-zÀ-ÿŐőŰűĄąĆćĘęŁłŃńŚśŹźŻż"
SUFFIX_LETTERS = "a-zß-öø-ÿőűąćęłńśźż"
MAX_SUFFIX = 7
_FOREIGN_RE = re.compile(r"[wxqâêîôûëïäàèìòùñç]|th|ch|ph|ck|kh|dh|rh|lh|ae|qu|(?<![lgnt])y|c(?![sz])|(?<![szc])s(?![sz])", re.I)
_TH_HU_RE = re.compile(r"t(h[aáeéoóöő]t|ház|hoz|hajnal|hon|hegy|hely)|(?<=[a-z])h[oeö]z$", re.I)
_HU_MARK_RE = re.compile(r"sz|zs|cs|gy|ny|ty|ly|[öüőű]", re.I)
_S_RE = re.compile(r"(?<![szc])s(?![sz])", re.I)
_DIACRITICS = str.maketrans("âêîôûëïäàèìòùÂÊÎÔÛËÏÄ", "áéíóúeiaáéíóúÁÉÍÓÚEIA")
_SUGGEST_RULES = [
    (r"(?<![sz])ss", "ssz"), (r"(?<![szc])s(?![sz])", "sz"),
    (r"th", "t"), (r"ph", "f"), (r"ch", "k"), (r"ck", "k"), (r"kh", "k"), (r"dh", "d"), (r"rh", "r"), (r"lh", "l"),
    (r"qu", "kv"), (r"w", "v"), (r"c(?![sz])", "k"), (r"ae", "e"), (r"ie$", "i"),
    (r"^y(?=[aeiouáéíóú])", "j"), (r"(?<![lgnt])y", "i"),
]


def looks_foreign(word):
    """Only signals that also exist outside Hungarian compounds ('Esthajnal', 'Átkutathatod' have a t+h seam)."""
    probe = _TH_HU_RE.sub("t", word)
    if _HU_MARK_RE.search(probe):
        probe = _S_RE.sub("", probe)  # 'Kék-hegység': a Hungarian word, its s is Hungarian too
    return bool(_FOREIGN_RE.search(probe))


def _match_case(src, dst):
    return dst[:1].upper() + dst[1:] if src[:1].isupper() else dst


def suggest(word):
    out = word.translate(_DIACRITICS)
    parts = []
    for part in out.split("-"):
        low = part.lower()
        m = re.search(r"(?<=[a-z])h[oeö]z$", low)
        stem, suffix = (low[:m.start()], low[m.start():]) if m else (low, "")
        hungarian = bool(_HU_MARK_RE.search(stem)) or stem.endswith(("ság", "ség"))
        if not hungarian and not _TH_HU_RE.search(stem):
            for pattern, repl in _SUGGEST_RULES:
                stem = re.sub(pattern, repl, stem)
        parts.append(_match_case(part, stem + suffix))
    return "-".join(parts)


def _read_json(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(sorted(data.items(), key=lambda x: x[0].lower())), ensure_ascii=False, indent=1),
                   encoding="utf-8")
    tmp.replace(path)


class Lexicon:
    """Thread-safe word -> pronunciation map of one language; reloads its files when they change on disk."""

    def __init__(self, lang="hu", template_dir=TEMPLATE_DIR, custom_dir=CUSTOM_DIR):
        self.lang = lang
        self.template_file = Path(template_dir) / lang / LEXICON_NAME
        self.candidates_file = Path(template_dir) / lang / CANDIDATES_NAME
        self.custom_file = Path(custom_dir) / lang / LEXICON_NAME
        self.hungarian = lang == "hu"
        self.lock = threading.Lock()
        self.template = {}    # shipped: word -> pronunciation, or None = leave as written
        self.custom = {}      # the user's own entries, same form; they win over the template
        self.candidates = {}  # stem -> occurrence count
        self.enabled = True
        self._stamp = None
        self._regex = None
        self._map = {}
        self.reload()

    def _stamps(self):
        files = (self.template_file, self.candidates_file, self.custom_file)
        return tuple(f.stat().st_mtime if f.is_file() else 0 for f in files)

    def reload(self):
        with self.lock:
            self._stamp = self._stamps()
            self.candidates = {}
            if self.candidates_file.is_file():
                for line in self.candidates_file.read_text(encoding="utf-8").splitlines():
                    n, _, word = line.partition("\t")
                    if word:
                        self.candidates[word] = int(n or 0)
            self.template = _read_json(self.template_file)
            self.custom = _read_json(self.custom_file)
            self._build()

    def _suggest(self, word):
        return suggest(word) if self.hungarian else word

    def _build(self):
        mapping = {word: self._suggest(word) for word in self.candidates}
        mapping.update(self.template)
        mapping.update(self.custom)
        self._map = {w: p for w, p in mapping.items() if p and p != w}
        if not self._map:
            self._regex = None
            return
        alts = "|".join(re.escape(w) for w in sorted(self._map, key=len, reverse=True))
        self._regex = re.compile(rf"(?<![{LETTERS}])({alts})(-?[{SUFFIX_LETTERS}]{{0,{MAX_SUFFIX}}})(?![{LETTERS}])")

    def words(self):
        """Every word shown in the GUI: candidates first by frequency, then the entries."""
        words = set(self.candidates) | set(self.template) | set(self.custom)
        return sorted(words, key=lambda w: (-self.candidates.get(w, 0), w.lower()))

    def save(self):
        with self.lock:
            write_json(self.custom_file, self.custom)
            self._build()
            self._stamp = self._stamps()

    def status(self, word):
        """('egyéni' | 'sablon' | 'automatikus' | 'nincs változás', pronunciation)"""
        for status, table in (("egyéni", self.custom), ("sablon", self.template)):
            if word in table:
                return status, table[word] or word
        p = self._suggest(word)
        return ("automatikus", p) if p != word else ("nincs változás", word)

    def set(self, word, pronunciation):
        """Own entry. pronunciation: str = own, None = leave as written; clear() goes back to the template."""
        with self.lock:
            self.custom[word] = pronunciation
        self.save()

    def clear(self, word):
        with self.lock:
            self.custom.pop(word, None)
        self.save()

    def _replace(self, m):
        stem, suffix = m.group(1), m.group(2)
        if len(stem) <= 3 and suffix and not suffix.startswith("-"):
            return m.group(0)  # 'Dís' must not turn 'Díszes' into 'Díszzes'
        out = self._map[stem] + suffix
        return out.replace("szsz", "ssz") if self.hungarian else out

    def _finish(self, text):
        return text.translate(_DIACRITICS) if self.hungarian else text

    def apply(self, text):
        if not self.enabled:
            return self._finish(text)
        if self._stamps() != self._stamp:
            self.reload()
        regex = self._regex
        if regex is not None:
            text = regex.sub(self._replace, text)
        return self._finish(text)


class Lexicons:
    """One Lexicon per narration language, created on first use."""

    def __init__(self, template_dir=TEMPLATE_DIR, custom_dir=CUSTOM_DIR):
        self.template_dir, self.custom_dir = template_dir, custom_dir
        self.lock = threading.Lock()
        self._by_lang = {}

    def get(self, lang):
        with self.lock:
            if lang not in self._by_lang:
                self._by_lang[lang] = Lexicon(lang, self.template_dir, self.custom_dir)
            return self._by_lang[lang]
