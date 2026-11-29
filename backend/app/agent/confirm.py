"""Spoken confirmation: the one way a voice can approve something, and how it is checked.

The model never approves. When a tool prepares something during a voice conversation (a transfer,
an order, a customer text, a plan, new work on an RO), that one item is *armed*. The model can then
only relay the person's answer, and the server acts only if every one of these holds:

1. PartsPilot *spoke* after the item was armed (the read-back);
2. the person began a new utterance after that read-back began, so a request and its "yes" can't
   be one breath, however the transcripts arrive. In a live voice session the mic audio must also
   carry speech after the read-back began (a transcript that arrives late can't fake that);
3. the model relayed the answer in a later reply that started after that utterance began, so it
   can't pre-confirm on its own or relay a "yes" that was meant for something else;
4. the utterance was spoken (typed answers use the card's button), and as a whole it is a short
   confirm in English, Spanish or Hindi: made only of confirm words, polite filler and words for
   the item ("yes, confirm the transfer"), never a question or a change ("send it to Westside
   instead"). A "no" from either the person or the model cancels;
5. it was armed in the last three minutes (and the action itself is still open, which the
   button's code checks);
6. the signed-in person may approve it, checked by the same code as the on-screen button.

Anything else leaves the item on screen for a click.
"""

from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass
from typing import Literal

from app.domain.agent import ActionCard, AgentCard, BookingCard, ConfirmLineCard, LotUpdateCard, PlanCard
from app.domain.models import ActionStatus

Answer = Literal["confirm", "cancel"]
ArmedKind = Literal["action", "plan", "line", "booking", "lot"]

ARM_TTL_S = 180.0
MAX_WORDS = 8

# Words that decide: each makes a short answer a "yes".
CONFIRM = [
    # English
    "confirm", "confirmed", "i confirm", "yes", "yeah", "yep", "yup", "approve", "approved", "go ahead",
    "do it", "send", "send it", "apply", "apply it", "add", "add it", "place", "sounds good", "please do",
    "sure", "absolutely", "correct", "that's right",
    # Spanish
    "confirmar", "confirmo", "confirma", "confirmado", "confirmada", "confírmalo", "confírmala", "sí",
    "adelante", "hazlo", "apruebo", "aprobar", "aprueba", "apruébalo", "dale", "de acuerdo", "claro",
    "envíalo", "envíala", "aplícalo", "vale", "correcto",
    # Hindi (the spellings speech recognition produces) and romanized
    "हां", "जी हां", "हां जी", "कंफर्म", "कन्फर्म", "कनफर्म", "पुष्टि", "ठीक है", "कर दो", "कर दीजिए",
    "भेज दो", "भेज दीजिए", "बिल्कुल", "haan", "han", "haa", "theek hai", "thik hai", "kar do", "bhej do",
]  # fmt: skip
# Words allowed around them: politeness, the assistant's name, and the item itself.
FILLER = [
    "please", "ok", "okay", "alright", "all right", "it", "that", "this", "the", "a", "one", "now",
    "right now", "thanks", "thank you", "partspilot", "parts pilot", "pilot", "transfer", "order",
    "request", "text", "message", "plan", "work", "line", "job", "i", "we", "let's", "lets", "go",
    "por favor", "lo", "la", "el", "eso", "esto", "ya", "ahora", "gracias", "bueno", "transferencia",
    "pedido", "orden", "mensaje", "trabajo",
    "जी", "करो", "करें", "कीजिए", "करिए", "इसे", "यह", "ये", "इसको", "प्लीज़", "प्लीज", "अभी", "धन्यवाद",
    "ट्रांसफर", "ऑर्डर", "प्लान", "मैसेज", "ji", "karo", "abhi",
]  # fmt: skip
CANCEL = [
    # English
    "cancel", "cancelled", "no", "nope", "don't", "do not", "dont", "stop", "wait", "hold on",
    "never mind", "nevermind", "not yet", "abort", "reject",
    # Spanish
    "cancela", "cancelar", "cancelo", "espera", "alto", "todavía no", "déjalo", "rechaza", "rechazar",
    # Hindi
    "रद्द", "कैंसल", "कैंसिल", "कैन्सल", "नहीं", "नही", "मत", "रुको", "रुकिए", "रहने दो",
    "nahi", "nahin", "mat", "ruko", "rehne do",
]  # fmt: skip


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFC", text).lower().replace("ँ", "ं")
    text = re.sub(r"[^\w\s'’ऀ-ॿ]|[।॥]", " ", text).replace("’", "'")
    return re.sub(r"\s+", " ", text).strip()


def _pattern(phrases: list[str]) -> re.Pattern[str]:
    alts = sorted({_norm(p) for p in phrases}, key=len, reverse=True)
    # \b doesn't work around Devanagari vowel signs, so words are bounded by spaces or the ends.
    return re.compile(r"(?:^|\s)(" + "|".join(map(re.escape, alts)) + r")(?=\s|$)")


_CONFIRM, _FILLER, _CANCEL = _pattern(CONFIRM), _pattern(FILLER), _pattern(CANCEL)
# "si" without the accent is also "if", so on its own it only counts as the whole answer.
_SI = re.compile(r"^si(?: por favor)?$")


def _strip(text: str, pattern: re.Pattern[str]) -> str:
    while True:
        out = pattern.sub(" ", text)
        if out == text:
            return out
        text = out


def classify(utterance: str) -> Answer | None:
    """The person's answer, or None when it isn't a short, unambiguous confirm or cancel."""
    text = _norm(utterance)
    if not text or len(text.split()) > MAX_WORDS:
        return None
    if _SI.search(text):
        return "confirm"
    yes = bool(_CONFIRM.search(text))
    if _CANCEL.search(text):
        return None if yes else "cancel"  # "no, wait, yes" is ambiguous: ask again rather than guess
    if not yes:
        return None
    # A yes only counts when nothing else was said: no question, no "instead", no new instruction.
    rest = _strip(_strip(text, _CONFIRM), _FILLER)
    return "confirm" if not rest.strip() else None


@dataclass
class Utterance:
    """One thing the person said (or typed) in a voice conversation."""

    seq: int
    text: str
    spoken: bool
    started: float  # time.monotonic() when its first words arrived


@dataclass
class Armed:
    """The one item waiting for a spoken answer in this conversation."""

    kind: ArmedKind
    ref: str  # action id, plan id, "<ro id>:<op code>" for new work, "<quote id>:<option>" to book
    label: str  # what was read back
    store_id: str
    card: AgentCard
    at: float
    armed_in: int  # the model reply (sequence number) whose tool prepared it
    read_back_in: int | None = None  # the reply in which PartsPilot first spoke after arming
    read_back_after: int | None = None  # the latest utterance when that read-back began
    read_back_at: float | None = None  # time.monotonic() when it began

    def fresh(self, now: float | None = None) -> bool:
        return ((now if now is not None else time.monotonic()) - self.at) <= ARM_TTL_S

    def spoken(self, reply: int, utterance: int) -> None:
        """PartsPilot is speaking: the first time after arming, that's the read-back."""
        if self.read_back_in is None:
            self.read_back_in, self.read_back_after = reply, utterance
            self.read_back_at = time.monotonic()


def arm_from(cards: list[AgentCard], reply: int) -> Armed | None:
    """The last card in a reply that a spoken confirm could act on."""
    now = time.monotonic()
    for card in reversed(cards):
        if isinstance(card, ActionCard) and card.action.status == ActionStatus.PENDING_APPROVAL:
            a = card.action
            return Armed("action", a.id, a.summary, a.store_id, card, now, reply)
        if isinstance(card, PlanCard):
            return Armed("plan", card.plan_id, card.headline, card.store_id, card, now, reply)
        if isinstance(card, ConfirmLineCard):
            label = f"Add {card.description.lower()} to RO {card.ro_number}"
            return Armed("line", f"{card.ro_id}:{card.op_code}", label, "", card, now, reply)
        if isinstance(card, LotUpdateCard):
            return Armed("lot", card.stock_no, card.readback, card.store_id, card, now, reply)
        if isinstance(card, BookingCard) and card.option_id:
            ref = f"{card.quote.id}:{card.option_id}"
            return Armed("booking", ref, card.label, card.quote.store_id, card, now, reply)
    return None


@dataclass
class Gate:
    """What the server decided about a relayed answer, before anything runs."""

    answer: Answer | None
    error: str | None = None


NO_READ_BACK = "Read it back first, then ask the user to say confirm or cancel."
NO_ANSWER = "There's no answer from the user since the read-back. Ask them to say confirm or cancel."


def check(
    armed: Armed | None,
    utterance: Utterance | None,
    relayed: Answer,
    reply: int,
    reply_started: float,
    voiced_at: float | None = None,
) -> Gate:
    """Rules 1–5 from the module docstring (rule 6 runs with the action itself). `reply` is the
    model reply that relayed the answer and `reply_started` when it began; `voiced_at` is the last
    time the mic carried speech before that reply (live sessions only; None in the fallback)."""
    if armed is None:
        return Gate(None, "Nothing is waiting for a spoken answer. Ask the user to use the card on screen.")
    if not armed.fresh():
        return Gate(None, "That was a few minutes ago; ask the user to look at the card on screen again.")
    if armed.read_back_in is None or armed.read_back_after is None or reply <= armed.read_back_in:
        return Gate(None, NO_READ_BACK)
    if utterance is None or utterance.seq <= armed.read_back_after or utterance.started > reply_started:
        return Gate(None, NO_ANSWER)
    if not utterance.spoken:
        return Gate(None, "Typed answers use the card's button. Ask them to say it, or to click the card.")
    if voiced_at is not None and (armed.read_back_at is None or voiced_at <= armed.read_back_at):
        return Gate(None, NO_ANSWER)
    words = classify(utterance.text)
    if words == "cancel" or (words == "confirm" and relayed == "cancel"):
        return Gate("cancel")  # either side saying no is enough to stop
    if words is None:
        return Gate(None, "The answer wasn't a clear confirm or cancel. Ask them to say confirm or cancel.")
    return Gate("confirm")
