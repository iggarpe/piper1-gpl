"""Pure-Python FFI adapter for espeak-ng used by Piper.

Provides a compatible API with the compiled `espeakbridge` module:
- initialize(data_dir: str) -> None
- set_voice(voice: str) -> None
- get_phonemes(text: str) -> list[tuple[str, str, bool]]

This implementation dynamically loads `libespeak-ng.so` at runtime and
invokes a minimal subset of the C API using ctypes.
"""

from __future__ import annotations

import os
from ctypes import (
    CDLL,
    POINTER,
    byref,
    c_char_p,
    c_int,
    pointer,
)


# Allow overriding the shared library path via environment variable.
_LIB_PATH = os.environ.get("ESPEAK_LIB_PATH", "libespeak-ng.so")
_es = CDLL(_LIB_PATH)


# ---- Clause constants mirrored from espeakbridge.c ----
CLAUSE_INTONATION_FULL_STOP = 0x00000000
CLAUSE_INTONATION_COMMA = 0x00001000
CLAUSE_INTONATION_QUESTION = 0x00002000
CLAUSE_INTONATION_EXCLAMATION = 0x00003000

CLAUSE_TYPE_CLAUSE = 0x00040000
CLAUSE_TYPE_SENTENCE = 0x00080000

CLAUSE_PERIOD = 40 | CLAUSE_INTONATION_FULL_STOP | CLAUSE_TYPE_SENTENCE
CLAUSE_COMMA = 20 | CLAUSE_INTONATION_COMMA | CLAUSE_TYPE_CLAUSE
CLAUSE_QUESTION = 40 | CLAUSE_INTONATION_QUESTION | CLAUSE_TYPE_SENTENCE
CLAUSE_EXCLAMATION = 45 | CLAUSE_INTONATION_EXCLAMATION | CLAUSE_TYPE_SENTENCE
CLAUSE_COLON = 30 | CLAUSE_INTONATION_FULL_STOP | CLAUSE_TYPE_CLAUSE
CLAUSE_SEMICOLON = 30 | CLAUSE_INTONATION_COMMA | CLAUSE_TYPE_CLAUSE


# ---- espeak-ng API constants (common defaults) ----
# audio_output: PLAYBACK=0, RETRIEVAL=1, SYNCHRONOUS=2, SYNCH_PLAYBACK=3
AUDIO_OUTPUT_SYNCHRONOUS = 2

# textmode
espeakCHARS_AUTO = 0

# phonememode flags; IPA commonly 0x02 across espeak-ng versions
espeakPHONEMES_IPA = 0x02

# return codes
EE_OK = 0


# ---- ctypes signatures ----
_es.espeak_Initialize.argtypes = [c_int, c_int, c_char_p, c_int]
_es.espeak_Initialize.restype = c_int

_es.espeak_SetVoiceByName.argtypes = [c_char_p]
_es.espeak_SetVoiceByName.restype = c_int

_es.espeak_TextToPhonemesWithTerminator.argtypes = [POINTER(c_char_p), c_int, c_int, POINTER(c_int)]
_es.espeak_TextToPhonemesWithTerminator.restype = c_char_p


def initialize(data_dir: str) -> None:
    """Initialize espeak-ng with the given data directory."""
    if _es.espeak_Initialize(AUDIO_OUTPUT_SYNCHRONOUS, 0, data_dir.encode("utf-8"), 0) < 0:
        raise RuntimeError("Failed to initialize espeak-ng")


def set_voice(voice: str) -> None:
    """Set the active voice by name (e.g., "en", "en-us")."""
    if _es.espeak_SetVoiceByName(voice.encode("utf-8")) != EE_OK:
        raise RuntimeError(f"Failed to set voice: {voice}")


def get_phonemes(text: str) -> list[tuple[str, str, bool]]:
    """Convert text to IPA phonemes and return clause terminators.

    Returns a list of tuples: (phonemes_str, terminator_str, end_of_sentence_bool)
    to match the behavior of the compiled bridge used by Piper.
    """
    text_bytes = text.encode("utf-8")
    text_p = c_char_p(text_bytes)
    text_pp = pointer(text_p)

    phonemes_and_terms: list[tuple[str, str, bool]] = []

    while True:
        term = c_int(0)
        phon_ptr = _es.espeak_TextToPhonemesWithTerminator(
            text_pp, espeakCHARS_AUTO, espeakPHONEMES_IPA, byref(term)
        )
        if not phon_ptr:
            break

        phonemes = phon_ptr.decode("utf-8")

        # Strip flags and map the low bits to punctuation like espeakbridge.c
        term_bits = term.value & 0x000FFFFF
        if term_bits == CLAUSE_PERIOD:
            term_str = "."
        elif term_bits == CLAUSE_QUESTION:
            term_str = "?"
        elif term_bits == CLAUSE_EXCLAMATION:
            term_str = "!"
        elif term_bits == CLAUSE_COMMA:
            term_str = ","
        elif term_bits == CLAUSE_COLON:
            term_str = ":"
        elif term_bits == CLAUSE_SEMICOLON:
            term_str = ";"
        else:
            term_str = ""

        end_of_sentence = bool(term.value & CLAUSE_TYPE_SENTENCE)
        phonemes_and_terms.append((phonemes, term_str, end_of_sentence))

        # The C API updates the input pointer; stop when it becomes NULL
        if text_pp[0] is None:
            break

    return phonemes_and_terms


__all__ = [
    "initialize",
    "set_voice",
    "get_phonemes",
]


