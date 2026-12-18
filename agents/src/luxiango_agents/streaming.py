"""Publish completed, reviewed text progressively without exposing model drafts."""
import asyncio
import math
import unicodedata


def text_chunks(text: str, max_chunks: int = 240):
    # Keep combining marks, joined emoji and flag pairs together at display boundaries.
    units = []
    for char in text:
        regional = 0x1F1E6 <= ord(char) <= 0x1F1FF
        if units and (unicodedata.category(char).startswith("M") or char == "\u200d"
                      or units[-1].endswith("\u200d") or 0x1F3FB <= ord(char) <= 0x1F3FF
                      or regional and len(units[-1]) == 1 and 0x1F1E6 <= ord(units[-1]) <= 0x1F1FF):
            units[-1] += char
        else:
            units.append(char)
    size = max(1, math.ceil(len(units) / max_chunks))
    for offset in range(0, len(units), size):
        yield "".join(units[offset:offset + size])


async def text_deltas(text: str):
    # At most ~3 seconds of presentation time, even for long reviewed replies.
    # An await between deltas lets ASGI / Java flush each frame before completion.
    for index, chunk in enumerate(text_chunks(text)):
        if index:
            await asyncio.sleep(0.012)
        yield chunk
