"""Devanagari -> romanised Latin, for Hinglish output.

Whisper's Hindi decoder emits Devanagari; "Hinglish" means the same words in
Latin script ("mera naam shivam hai"), not an English translation. This is a
small hand mapping, not a full Hindi orthography engine.

shortcut: only word-final schwa is deleted and only final aa/ee/oo are
shortened; medial schwa ("करना" -> "karana", not "karna") and anusvara
("में" -> "men", not "mein") are approximate. Swap in a proper
Hindi transliteration library when accuracy on running text matters.
"""

VOWELS = {
    "\u0905": "a", "\u0906": "aa", "\u0907": "i", "\u0908": "ee",
    "\u0909": "u", "\u090a": "oo", "\u090b": "ri", "\u090f": "e",
    "\u0910": "ai", "\u0913": "o", "\u0914": "au",
}

CONSONANTS = {
    "\u0915": "k", "\u0916": "kh", "\u0917": "g", "\u0918": "gh", "\u0919": "ng",
    "\u091a": "ch", "\u091b": "chh", "\u091c": "j", "\u091d": "jh", "\u091e": "ny",
    "\u091f": "t", "\u0920": "th", "\u0921": "d", "\u0922": "dh", "\u0923": "n",
    "\u0924": "t", "\u0925": "th", "\u0926": "d", "\u0927": "dh", "\u0928": "n",
    "\u092a": "p", "\u092b": "ph", "\u092c": "b", "\u092d": "bh", "\u092e": "m",
    "\u092f": "y", "\u0930": "r", "\u0932": "l", "\u0933": "l", "\u0935": "v",
    "\u0936": "sh", "\u0937": "sh", "\u0938": "s", "\u0939": "h",
}

MATRAS = {
    "\u093e": "aa", "\u093f": "i", "\u0940": "ee", "\u0941": "u",
    "\u0942": "oo", "\u0943": "ri", "\u0947": "e", "\u0948": "ai",
    "\u0949": "o", "\u094a": "o", "\u0945": "e",
    "\u094b": "o", "\u094c": "au",
}

PUNCTUATION = {"\u0964": ".", "\u0965": ".", "\u093c": "", "\u093d": "",
               "\u0950": "om"}


def _word(word: str) -> str:
    out: list[str] = []
    pending = False  # a consonant is waiting for its inherent "a"
    for char in word:
        if char in CONSONANTS:
            if pending:
                out.append("a")
            out.append(CONSONANTS[char])
            pending = True
        elif char in MATRAS:
            out.append(MATRAS[char])
            pending = False
        elif char == "\u094d":          # virama kills the inherent "a"
            pending = False
        elif char in VOWELS:
            if pending:
                out.append("a")
                pending = False
            out.append(VOWELS[char])
        elif char in ("\u0902", "\u0901"):  # anusvara / chandrabindu
            # "में" is "mein", not "men"; other vowels already read right.
            out.append("in" if out and out[-1] == "e" else "n")
            pending = False
        elif char == "\u0903":          # visarga
            out.append("h")
            pending = False
        elif char in PUNCTUATION:
            pending = False
            out.append(PUNCTUATION[char])
        else:
            pending = False
            out.append(char)
    text = "".join(out)  # trailing inherent "a" is dropped (Hindi schwa deletion)
    for long, short in (("aa", "a"), ("ee", "i"), ("oo", "u")):
        if text.endswith(long):
            text = text[:-2] + short
    return text


def to_latin(text: str) -> str:
    """Romanise Devanagari runs; Latin words, digits and spacing pass through."""
    out: list[str] = []
    buffer: list[str] = []
    for char in text:
        if "\u0900" <= char <= "\u097f":
            buffer.append(char)
        else:
            if buffer:
                out.append(_word("".join(buffer)))
                buffer = []
            out.append(char)
    if buffer:
        out.append(_word("".join(buffer)))
    return "".join(out)
