"""Language of the text being read aloud (settings "narration_language").

The bridge does not report the game's language, so "auto" recognises it from the texts themselves by their most
common short words. One text is enough to switch, but only when it is clear; short labels ("Kilépés", "OK")
never change it. Until the first clear text the interface language is assumed.
"""

import re

import i18n

STOPWORDS = {
    "hu": "az és hogy nem egy is meg már ha van vagy csak ki fel ez azt kell te ott itt mint majd amikor "
          "ami aki volt lesz neked téged minden még mert nincs pedig így sem rá neki amely azonban hozzá őt "
          "mindig valami semmi talán vele nekik őket akkor ezt",
    "en": "the and to of you is in that it your for with on are be this as at from have not will can there "
          "they their an",
    "de": "der die und das ist nicht du ein eine zu den mit sich auf dem es ich dich dir wird sie von im ihr "
          "auch noch",
    "fr": "le les et des un une est vous pas que qui dans pour sur ne au aux du votre ce cette il elle sont avec",
    "es": "el los las y que en un una es no por con se del para su tu al como más pero este esta lo",
    "it": "il le e di che un una non per con è del della sono si gli ti alla nel tuo questo questa ma lo",
    "pl": "i w nie się na z że to do jest jak co ale po tak jego go mi ci od za już przez",
}
_WORDS = {code: set(words.split()) for code, words in STOPWORDS.items()}
_WORD_RE = re.compile(r"[^\W\d_]+")
_TAG_RE = re.compile(r"\[[^\]]*\]|\{\d\}|\\n")
MIN_HITS = 3          # stop words needed before a text may decide
MARGIN = 2.0          # the winner needs this many times the hits of the runner-up


def detect(text):
    """Language code of a text, or None when it is too short or unclear."""
    words = _WORD_RE.findall(_TAG_RE.sub(" ", text or "").lower())
    scores = sorted(((sum(w in _WORDS[c] for w in words), c) for c in _WORDS), reverse=True)
    (best, code), (second, _) = scores[0], scores[1]
    if best < MIN_HITS or best < MARGIN * second:
        return None
    return code


class NarrationLanguage:
    """The language the narrator reads in: the setting, or in "auto" mode the one seen last in the game."""

    def __init__(self, settings=None):
        self.s = settings
        self.detected = None

    def setting(self):
        value = getattr(self.s, "narration_language", "auto") if self.s is not None else "auto"
        return value if value in i18n.LANGUAGES else "auto"

    def observe(self, text):
        """-> the newly recognised language when it changed, else None."""
        if self.setting() != "auto":
            return None
        code = detect(text)
        if code is None or code == self.detected:
            return None
        self.detected = code
        return code

    def current(self):
        chosen = self.setting()
        if chosen != "auto":
            return chosen
        return self.detected or i18n.language()
