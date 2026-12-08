"""
privacy.py (chat) - removes private numbers from a chat message BEFORE it leaves our server for Google.

People in a hurry often type everything they know: "my phone 01712345678 was stolen, GD 123, NID 1990...".
Google's free tier may let people at Google read prompts, so these are replaced with a placeholder:
  - phone numbers and NID numbers (any run of 10 or more digits, also in Bangla digits)
  - email addresses
  - GD / FIR / case numbers ("GD 123", "জিডি নং ৪৫")
The bot can still help ("I have a GD number" is enough for it); it never needs the number itself.

Same rules as the alert privacy filter (app/modules/alerts/privacy.py), so both stay in step.
"""
from app.modules.alerts.privacy import BN_TO_EN, DIGIT_RUN, PATTERNS

PLACEHOLDER = {"phone": "[number removed]", "email": "[email removed]", "gd_number": "[GD number removed]"}


def mask_private(text: str) -> tuple[str, list[str]]:
    """('my phone 01712345678', ...) -> ('my phone [number removed]', ['phone'])."""
    plain = text.translate(BN_TO_EN)  # same length as text: one Bangla digit -> one English digit
    spans: list[tuple[int, int, str]] = []
    for found in DIGIT_RUN.finditer(plain):
        if sum(ch.isdigit() for ch in found.group()) >= 10:
            spans.append((found.start(), found.end(), "phone"))
    for code, pattern, _ in PATTERNS:
        if code in PLACEHOLDER:  # house numbers are fine in a chat ("near Road 5" helps the answer)
            spans += [(f.start(), f.end(), code) for f in pattern.finditer(plain)]

    # Two patterns can find overlapping text ("GD 1234567890"): keep the longer, earlier one
    keep: list[tuple[int, int, str]] = []
    for span in sorted(spans, key=lambda s: (s[0], -s[1])):
        if not keep or span[0] >= keep[-1][1]:
            keep.append(span)
    # Replace from the end, so the positions of the earlier ones stay correct
    for start, end, code in reversed(keep):
        text = text[:start] + PLACEHOLDER[code] + text[end:]
    return text, sorted({code for _, _, code in keep})
