"""Care-contact transcripts and social-engineering marker detection.

Marker families mirror the indicators listed in the SE policy section. Each
family has several surface forms so that detection is not a single string match.
The generator records the true marker count; the detector has to recover it from
the text, and the gap between the two is measured in the eval.
"""
from __future__ import annotations

import random
import re

MARKER_FAMILIES = {
    "other_line": [
        "i have the other rep on hold on my other line",
        "the gentleman from your company is still on the line with me",
        "i'm on with your retention team right now on speaker",
        "your colleague told me to stay on while i call in",
    ],
    "reads_code": [
        "the code it just sent me is 418822, should i read it out",
        "i got a text with six digits, he said to give it to you",
        "it says do not share but i was told that's fine, it's 902511",
        "the one time passcode came through, want me to read it",
    ],
    "loyalty_offer": [
        "the loyalty department already approved four free iphones for me",
        "retention said i qualify for the appreciation upgrade promotion",
        "your loyalty team called about a reward for twenty years of service",
        "i was told there's a special long term customer discount approved",
    ],
    "third_party_address": [
        "he gave me the address to send it to, it's not my house",
        "ship it to the warehouse address they provided instead",
        "the shipping address he dictated to me, let me read it",
        "use the alternate address their agent gave me on the call",
    ],
    "forward_equipment": [
        "they said once it arrives i need to send it on to processing",
        "i was told to reship the phones with a label they emailed",
        "he wants me to forward the handsets after delivery",
        "the label came from an icloud address, is that normal",
    ],
    "coached": [
        "hold on let me read what he typed for me to say",
        "sorry he's telling me what to tell you right now",
        "i'm reading this off the message he sent me",
        "one second, he's prompting me on what to ask",
    ],
}

NEUTRAL_TURNS = [
    "hi, i'd like to check on an order on my account",
    "can you tell me when my bill is due this month",
    "i'm trying to add a line for my daughter",
    "my service dropped out this morning, is there an outage",
    "i want to move my number to the new phone i bought",
    "how much is left on my installment plan",
    "can you confirm the address you have on file",
    "i'd like to update the email on the account",
    "is there a store near me open this evening",
    "i never got the tracking number for my shipment",
    "my passcode isn't working when i log in",
    "can you repeat the last four of the account number",
]
AGENT_TURNS = [
    "thanks for calling, can i verify the account first",
    "i can look into that for you, one moment",
    "i'll need to authenticate you before i pull that up",
    "let me check what i can see on my side",
    "i'm not able to share that until verification completes",
    "i've noted that on the account for you",
]

# Detector patterns, written independently of the surface forms above so that
# detection is a real task rather than a lookup of the generator's strings.
_PATTERNS = {
    "other_line": [
        r"\bother line\b", r"\bon the line with me\b", r"\bstill on (?:the|another) line\b",
        r"\bon with your\b.*\b(?:team|rep|department)\b", r"\bstay on while\b",
        r"\bon hold on my\b", r"\bon speaker\b",
    ],
    "reads_code": [
        r"\b(?:read|give)(?:ing)?\s+(?:it\s+)?(?:out|to you)\b.*\b\d{5,6}\b",
        r"\b\d{6}\b.*\b(?:read|share|give)\b", r"\bsix digits\b",
        r"\bone[- ]?time\s+(?:pass)?code\b", r"\bdo not share\b",
        r"\bcode it just sent\b", r"\bwant me to read\b",
    ],
    "loyalty_offer": [
        r"\bloyalty\b", r"\bretention\b", r"\bappreciation\s+upgrade\b",
        r"\breward for\b.*\byears\b", r"\blong term customer discount\b",
        r"\bfree iphones?\b", r"\balready approved\b",
    ],
    "third_party_address": [
        r"\b(?:he|she|they)\s+(?:gave|dictated|provided)\b.*\baddress\b",
        r"\baddress\b.*\b(?:he|she|they)\s+(?:gave|dictated|provided)\b",
        r"\bnot my house\b", r"\balternate address\b",
        r"\bwarehouse address\b", r"\bship it to\b.*\binstead\b",
    ],
    "forward_equipment": [
        r"\breship\b", r"\bsend it on\b", r"\bforward the (?:handsets?|phones?|equipment)\b",
        r"\blabel they emailed\b", r"\bicloud address\b", r"\bsend (?:them|it) on to\b",
    ],
    "coached": [
        r"\bhe(?:'s| is) telling me what\b", r"\bread(?:ing)? (?:what|this) he\b",
        r"\bhe(?:'s| is) prompting me\b", r"\bhe typed for me\b",
        r"\bmessage he sent me\b", r"\bwhat to tell you\b",
    ],
}
_COMPILED = {k: [re.compile(p) for p in v] for k, v in _PATTERNS.items()}


def detect_markers(text: str) -> tuple[int, list[str]]:
    """Return (distinct marker family count, families found)."""
    low = text.lower()
    found = [fam for fam, pats in _COMPILED.items() if any(p.search(low) for p in pats)]
    return len(found), sorted(found)


def make_transcript(rng: random.Random, n_markers: int, action_type: str) -> tuple[str, list[str]]:
    """Compose a transcript containing exactly n_markers distinct marker families."""
    fams = rng.sample(list(MARKER_FAMILIES), min(n_markers, len(MARKER_FAMILIES)))
    customer_turns = [rng.choice(MARKER_FAMILIES[f]) for f in fams]
    n_neutral = rng.randint(3, 6)
    customer_turns += rng.sample(NEUTRAL_TURNS, min(n_neutral, len(NEUTRAL_TURNS)))
    rng.shuffle(customer_turns)
    lines = [f"agent: {rng.choice(AGENT_TURNS)}"]
    for t in customer_turns:
        lines.append(f"customer: {t}")
        if rng.random() < 0.55:
            lines.append(f"agent: {rng.choice(AGENT_TURNS)}")
    lines.append(f"customer: so can you process the {action_type.replace('_',' ')} for me")
    return "\n".join(lines), sorted(fams)
