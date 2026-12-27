"""
core/refusal.py - when Google's filter answers instead of the model.

Sometimes the service replies with a stock sentence ("I'm just a language model and can't help with that"). It is set off
by something in the conversation, often text or a picture from the screen, and as long as that stays in the conversation
every later question gets the same reply. The cure is a fresh conversation without it.
"""
from __future__ import annotations

import re, time

STOCK = re.compile(r"(just|only|as) an? (large )?(language model|text-based ai|ai language model)\b.{0,60}(can't|cannot|can not|unable|not able|not programmed|don't have|not designed)"
                   r"|(can't|cannot|unable to|not able to) (help|assist)( you)?( with (that|this))?,? (as|because|since) i('m| am)? (just |only )?an? (language model|text-based ai|ai)"
                   r"|مجرد (نموذج لغوي|نموذج لغة|برنامج).{0,60}(لا يمكنني|لا أستطيع|لست قادر)|(لا يمكنني|لا أستطيع) .{0,40}(نموذج لغوي|نموذج لغة)", re.I | re.S)


def is_stock(text: str) -> bool:
    text = " ".join(str(text).replace("\u2019", "'").split())
    return len(text) < 170 and bool(STOCK.search(text))


class Recovery:
    """One fresh start per request. If that is refused as well, say so honestly instead of going round in circles."""

    def __init__(self, clock=time.monotonic):
        self.clock, self.last_request, self.last_at, self.pending = clock, None, -1e9, ""

    def refused(self, request):
        """'retry' or 'give up'."""
        again = request == self.last_request and self.clock() - self.last_at < 90
        self.last_request, self.last_at = request, self.clock()
        self.pending = "" if again else request
        return "give up" if again else "retry"

    def take(self):
        text, self.pending = self.pending, ""
        return text
