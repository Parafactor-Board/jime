"""Turns raw JiME UI / localization text into speakable text (Hungarian; lang= the other translations).

The Hungarian translation marks dialogue with plain hyphens and inconsistent punctuation
("kérem, - szólal meg. - Az én nevem"), and uses icon-font glyphs with Hungarian suffixes
("1 \uf468-t"). This module fixes both and splits a message into narration / speech /
instruction segments so the narrator can voice them separately.
"""

import re
from collections import namedtuple

Segment = namedtuple("Segment", "kind text")  # kind: narration | speech | instruction

# Icon-font glyphs (GLYPH_* keys of the localization) -> base word and suffixed forms
# as they occur in the translation ("\uf468-t" -> "félelmet").
GLYPHS = {
    "\uf460": ("Bölcsesség", {"-gel": "Bölcsességgel"}),
    "\uf461": ("Lélek", {"-d": "Lelked"}),
    "\uf462": ("Ügyesség", {"-ed": "Ügyességed"}),
    "\uf463": ("Erő", {"-d": "Erőd", "-vel": "Erővel"}),
    "\uf472": ("Észjárás", {}),
    "\uf479": ("tetszőleges", {}),
    "\uf464": ("hátas", {"-a": "hátasa", "-od": "hátasod", "-sal": "hátassal", "-t": "hátast", "-át": "hátasát"}),
    "\uf467": ("ismeret", {}),
    "\uf468": ("félelem", {"-t": "félelmet", "-edet": "félelmedet", "-ek": "félelmek", "-mel": "félelemmel",
                           "-ért": "félelemért", "-ét": "félelmét"}),
    "\uf469": ("sebzés", {"-t": "sebzést", "-e": "sebzése", "-edet": "sebzésedet", "-ek": "sebzések",
                          "-sel": "sebzéssel", "-ért": "sebzésért", "-ét": "sebzését", "-": "sebzés"}),
    "\uf46a": ("felfedés", {}),
    "\uf46b": ("siker", {"-ek": "sikerek", "-ekké": "sikerekké", "-ré": "sikerré", "-t": "sikert", "-ért": "sikerért"}),
    "\uf46c": ("előkészített", {}),
    "\uf46d": ("egykezes", {}),
    "\uf46e": ("kétkezes", {}),
    "\uf46f": ("páncél", {}),
    "\uf471": ("távolsági", {}),
    "\uf473": ("eszköz", {"-e": "eszköze", "-eikről": "eszközeikről", "-höz": "eszközhöz", "-re": "eszközre",
                          "-ről": "eszközről", "-t": "eszközt", "-ére": "eszközére", "-ét": "eszközét",
                          "-öd": "eszközöd", "-ödről": "eszközödről"}),
    "\uf474": ("sorsjel", {"-ek": "sorsjelek", "-eket": "sorsjeleket", "-et": "sorsjelet", "-t": "sorsjelet"}),
    "\uf475": ("", {}),  # action marker in front of choice buttons
    "\uf477": ("romlottság", {}),
}
# The other translations use the glyphs bare ("Test \uf463; 2", "suffers 2 \uf468") or in German compounds
# ("\uf460-Probe" -> "Weisheit-Probe"); the words below follow the order of GLYPH_ORDER.
GLYPH_ORDER = "\uf460 \uf461 \uf462 \uf463 \uf472 \uf479 \uf464 \uf467 \uf468 \uf469 \uf46a \uf46b \uf46c \uf46d \uf46e " \
              "\uf46f \uf471 \uf473 \uf474 \uf477".split()
GLYPH_WORDS = {code: dict(zip(GLYPH_ORDER, words.split("|"))) for code, words in {
    "en": "Wisdom|Spirit|Agility|Might|Wit|any|mount|lore|fear|damage|reveal|success|prepared|one-handed|"
          "two-handed|armor|ranged|trinket|fate|corruption",
    "de": "Weisheit|Geist|Geschick|Stärke|Verstand|beliebig|Reittier|Wissen|Furcht|Schaden|Aufdecken|Erfolg|"
          "vorbereitet|einhändig|zweihändig|Rüstung|Fernkampf|Schmuckstück|Schicksal|Verderbnis",
    "fr": "Sagesse|Esprit|Agilité|Force|Ruse|au choix|monture|savoir|peur|dégât|révélation|succès|préparé|"
          "à une main|à deux mains|armure|à distance|babiole|destin|corruption",
    "es": "Sabiduría|Espíritu|Agilidad|Fuerza|Ingenio|cualquiera|montura|saber|miedo|daño|revelar|éxito|"
          "preparado|a una mano|a dos manos|armadura|a distancia|abalorio|destino|corrupción",
    "it": "Saggezza|Spirito|Agilità|Forza|Arguzia|qualsiasi|cavalcatura|sapere|paura|danno|rivelazione|successo|"
          "preparato|a una mano|a due mani|armatura|a distanza|ninnolo|fato|corruzione",
    "pl": "Mądrość|Duch|Zręczność|Siła|Spryt|dowolny|wierzchowiec|wiedza|strach|obrażenia|odkrycie|sukces|"
          "przygotowany|jednoręczny|dwuręczny|pancerz|dystansowy|błyskotka|los|zepsucie",
}.items()}

_GLYPH_RE = re.compile(r"([\ue000-\uf8ff])(-[a-záéíóöőúüű]*)?")
_GLYPH_TEST_RE = re.compile(r"([\ue000-\uf8ff])[ \u00a0]*[;:][ \u00a0]*(\d+|\{\d\})")   # "Test \uf463; 2" -> "\uf463 2"
_TEST_RE = re.compile(r"((?:Bölcsesség|Lélek|Ügyesség|Erő|Észjárás|tetszőleges)(?: vagy (?:Bölcsesség|Lélek|Ügyesség|Erő|Észjárás))*);\s*(\d+|\{\d\})")
_TAG_RE = re.compile(r"\[/?(?:i|b|u|s|sup|sub|url[^\]]*|c|[0-9a-fA-F]{6,8}|-)\]", re.I)
_BROKEN_OPEN_RE = re.compile(r"\[(/?)([ibIB])(?=[^\]a-z])")
# Circumflex letters are kept: Tolkien names use them (Khazad-dûm, sindarin "ôl").
_LATIN1_FIX = str.maketrans({"õ": "ő", "Õ": "Ő"})
_PLACEHOLDER_RE = re.compile(r"\{\d\}")
_SPACES_RE = re.compile(r"[ \t\u00a0]+")
_DASH_RE = re.compile(r"(^|\s)[-–—]+(?=\s|$)")
_QUOTE_RE = re.compile(r"[„\"“]([^\"”“„]{2,}?)[\"”]")
_END_PUNCT = ".!?…"


def _glyph(m):
    word, forms = GLYPHS.get(m.group(1), ("", {}))
    suffix = m.group(2) or ""
    if not word:
        return " "
    return forms.get(suffix) or (word + suffix.lstrip("-"))


def _glyph_word(words, m):
    word = words.get(m.group(1), "")
    return word + (m.group(2) or "") if word else " "


def normalize(raw, lang="hu"):
    """Fixes the translation's markup issues; keeps [i] tags so story text can still be found."""
    text = raw.replace("\\n", "\n")
    if lang == "hu":
        text = text.translate(_LATIN1_FIX)
    text = _BROKEN_OPEN_RE.sub(lambda m: f"[{m.group(1)}{m.group(2).lower()}]", text)
    text = text.replace("[I]", "[i]").replace("[/I]", "[/i]")
    if lang == "hu":
        text = _GLYPH_RE.sub(_glyph, text)
        return _TEST_RE.sub(r"\1 \2", text)
    text = _GLYPH_TEST_RE.sub(r"\1 \2", text)
    words = GLYPH_WORDS.get(lang, GLYPH_WORDS["en"])
    return _GLYPH_RE.sub(lambda m: _glyph_word(words, m), text)


def clean(text, lang="hu"):
    text = _TAG_RE.sub("", normalize(text, lang))
    text = _PLACEHOLDER_RE.sub("", text)
    text = text.replace("¢", "").replace("\u200b", "").replace("\ufeff", "")
    text = re.sub(r"\s+([;,.!?:])", r"\1", text)
    text = re.sub(r"\s*\n\s*", "\n", text)
    text = _SPACES_RE.sub(" ", text)
    return text.strip()


def split_story_and_instruction(raw, lang="hu"):
    """Returns (story, instruction): italic narrative vs. plain rules text."""
    text = normalize(raw, lang)
    story_parts = re.findall(r"\[i\](.*?)(?:\[/i\]|$)", text, flags=re.S)
    instruction = re.sub(r"\[i\].*?(?:\[/i\]|$)", " ", text, flags=re.S)
    return clean(" ".join(story_parts)), clean(instruction)


def _finish(text, kind):
    text = text.strip().strip(",;:").strip()
    text = re.sub(r"^[-–—]\s*", "", text)
    if not text:
        return ""
    if text.rstrip(")\"”»'")[-1:] not in tuple(_END_PUNCT):
        text += "."
    return text[0].upper() + text[1:] if kind == "speech" else text


def split_dialogue(story):
    """Splits story text into narration / speech segments.

    A dash opens or closes speech when it starts the text, follows sentence punctuation or a comma,
    or ends a short attribution right after speech ("- Bolond, - sziszegi - Arnor holtjai...").
    Other dashes are parentheticals ("másféle - ez itt") and become commas.
    """
    segments, buf = [], []
    kind, pos, words_since_speech = "narration", 0, None

    def flush(new_kind):
        nonlocal buf
        text = "".join(buf)
        buf = []
        segments.append((kind, text))
        return new_kind

    for m in _DASH_RE.finditer(story):
        before = story[pos:m.start()]
        buf.append(before)
        prev = "".join(buf).rstrip()
        after_attribution = kind == "narration" and words_since_speech is not None and len(prev.split()) <= 8
        if not prev or prev[-1] in _END_PUNCT + ",;:\"”" or after_attribution:
            words_since_speech = 0 if kind == "speech" else None
            kind = flush("speech" if kind == "narration" else "narration")
        else:
            buf.append(",")
        pos = m.end()
    buf.append(story[pos:])
    flush(kind)

    out = []
    for k, text in segments:
        if k == "narration":
            last = 0
            for q in _QUOTE_RE.finditer(text):
                quoted = q.group(1).strip()
                if quoted[-1:] not in _END_PUNCT and len(quoted.split()) < 4:
                    continue
                out.append(Segment("narration", _unquote(text[last:q.start()])))
                out.append(Segment("speech", quoted))
                last = q.end()
            out.append(Segment("narration", _unquote(text[last:])))
        else:
            out.append(Segment("speech", text))
    return _merge(out)


def _unquote(text):
    return re.sub(r"[„\"“”]", "", text)


def _merge(segments):
    merged = []
    for seg in segments:
        text = _finish(re.sub(r"\s+,", ",", seg.text), seg.kind)
        if not text:
            continue
        if merged and merged[-1].kind == seg.kind:
            merged[-1] = Segment(seg.kind, merged[-1].text + " " + text)
        else:
            merged.append(Segment(seg.kind, text))
    return merged


def as_narration(raw, lang="hu"):
    """Whole text is story. Cutscenes are not wrapped in [i], so message_segments would call them instructions."""
    segments = []
    for paragraph in clean(raw, lang).split("\n"):
        segments.extend(split_dialogue(paragraph))
    return segments


def message_segments(raw, lang="hu"):
    """Full message -> ordered segments: story (narration/speech) first, then the rules text."""
    story, instruction = split_story_and_instruction(raw, lang)
    segments = []
    for paragraph in story.split("\n"):
        segments.extend(split_dialogue(paragraph))
    for line in instruction.split("\n"):
        if _has_dialogue(line):
            segments.extend(split_dialogue(line))
            continue
        line = _finish(_DASH_RE.sub(",", line), "instruction")
        if line:
            segments.append(Segment("instruction", line))
    return segments


def _has_dialogue(line):
    """Story text that the translation left outside [i] tags still uses dialogue dashes."""
    line = line.strip()
    if re.match(r"^[-–—]\s", line):
        return True
    return any(line[:m.start()].rstrip()[-1:] in tuple(_END_PUNCT + ",") for m in _DASH_RE.finditer(line) if m.start())


_TAG_SKIP_RE = re.compile(r"^(a|az|egy)\s")
_TAG_FIRST_RE = re.compile(r"^.*?[.!?…]+(?:\s+|$)", re.S)
TAG_MAX_WORDS = 5
_TAG_PARTICLES = {"meg", "ki", "el", "oda", "be", "hozzá", "fel", "le"}
_TAG_VERB_RE = re.compile(
    r"^(mond|szól|kérd|felel|válaszol|kiált|suttog|sziszeg|mormol|morog|motyog|üvölt|ordít|dörmög|közl|jelent|"
    r"teszi hozzá|folytat|ismeri el|veti oda|figyelmeztet|kérlel|hadar|zeng|bömböl|ismétel|köszönt|parancsol|"
    r"nyög|sóhajt|feleli|tudakol|érdeklőd|erősít|helyesel|hörög|zsörtölőd|vicsorog|horkant|morogja|mormogja)")


def strip_speech_tag(text):
    """Narration right after speech: drops a bare attribution ('szólal meg.', 'mondja az őr.').

    Anything carrying more information ('mondja Meldrum, a patikus, aki...') stays untouched.
    Only lowercase openings count: a capitalised sentence after speech is ordinary narration.
    """
    if not text[:1].islower() or _TAG_SKIP_RE.match(text):
        return text
    m = _TAG_FIRST_RE.match(text)
    first, rest = (m.group(0).strip(), text[m.end():].strip()) if m else (text.strip(), "")
    if "," in first or len(first.split()) > TAG_MAX_WORDS or not _TAG_VERB_RE.match(first):
        return text
    words = re.sub(r"[.!?…]+$", "", first).split()[1:]
    if words and words[0] in _TAG_PARTICLES:
        words = words[1:]
    if len(words) == 3 and words[1] in ("egyik", "másik"):
        words = [words[0], words[2]]
    bare = (not words or (len(words) == 1 and (words[0][:1].isupper() or words[0] in ("egyikük", "valaki")))
            or (len(words) == 2 and words[0] in ("a", "az", "egy")))
    return rest if bare else text


def choice_text(raw, lang="hu"):
    """Choice button label -> speakable text without the leading action icon / dialogue dash."""
    text = clean(raw, lang)
    text = re.sub(r"^[-–—]\s*", "", text)
    return _finish(text, "speech") if text else ""


def speakable(raw, lang="hu"):
    return " ".join(seg.text for seg in message_segments(raw, lang))
