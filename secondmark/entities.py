"""Entity resolution: find the same borrower across lenders.

Every BDC writes its schedule of investments differently:
  'OneDigital Borrower LLC | Second lien senior secured loan | Non-Affiliated Issuer'
  'Debt Investments ... Galway Borrower LLC Industry Insurance Interest Rate 8.57% ...'
  'Inv in NCNA Prtfl Comp FLSD Halo Buyer, Inc. - Funded Revolver ...'

Step 1 (this file, deterministic): generate candidate borrower names from each string,
then pick the candidate that the most OTHER lenders also use. A name several
independent filers agree on is almost always the real borrower.

Step 2 (agents/resolver.py, LLM): review only the ambiguous or high-stakes matches.
"""
from __future__ import annotations

import re
from collections import defaultdict

import pandas as pd

SUFFIX = (
    r"(?:L\.?L\.?C\.?|Inc\.?|Incorporated|Corp\.?|Corporation|L\.?P\.?|Ltd\.?|Limited|"
    r"Co\.|Company|GmbH|S\.?A\.?R\.?L\.?|S\.A\.|B\.V\.|plc|PLC|LLP|AB|AS|Oy|N\.V\.|Pty|ULC)"
)
SUFFIX_RE = re.compile(rf"[ ,]+{SUFFIX}(?=[\s,|()\-;]|$)")
WORD_RE = re.compile(r"[A-Za-z0-9&'.\-#]+")

# Words that never identify a borrower on their own.
GENERIC = set(
    """
    buyer buyers holdings holding holdco parent intermediate topco bidco midco opco acquisition
    acquisitions acquireco acquiror group company borrower borrowers investments investment purchaser
    merger merge sub subsidiary us usa the and of inc llc lp corp co ltd limited corporation
    incorporated newco finance financing intermediate2 l.p. llc. inc. ii iii iv i 1 2 3 4 5
    """.split()
)
# Industry and business words: never enough to identify a borrower alone.
INDUSTRY = set(
    """
    energy capital solutions services service systems products brands media networks network international
    technologies technology health healthcare partners industries industrial manufacturing software data
    global america american national care medical pharma logistics marketing management consulting
    communications digital financial insurance foods food packaging chemicals retail consumer education
    learning security sports studios farms center centers fund germany operating diversified safety air
    micro staffing fertility adhesives entertainment labs laboratories resources power water environmental
    """.split()
)
# Words that are filer boilerplate, never part of a name.
NOISE = set(
    """
    investments investment debt non-controlled non-affiliated non-controlled/non-affiliated controlled
    affiliated portfolio type first second lien senior secured loan term delayed draw revolver
    united states industry interest rate reference spread maturity funded unfunded asset secured
    1st 2nd lien/senior securities software services health care technology financial
    one stop one-stop unitranche bank revolving funded unfunded
    """.split()
)


def normalize(name: str) -> str:
    s = name.lower()
    s = re.sub(r"\(.*?\)", " ", s)  # drop (fka ...), (dba ...)
    s = re.sub(rf"(?<![a-z]){SUFFIX.lower()}(?![a-z])", " ", s)
    toks = [t.strip(".,'-&#") for t in WORD_RE.findall(s)]
    toks = [t for t in toks if t and t not in GENERIC]
    return " ".join(toks)


def candidates(ident: str) -> set[str]:
    """Plausible borrower names inside one identifier string."""
    out: set[str] = set()
    # (a) pipe- or dash-delimited formats: a segment is often exactly the name
    for seg in re.split(r"\s\|\s|\s-\s", ident):
        seg = re.sub(r"\s+\d+$", "", seg.strip())
        n = normalize(seg)
        if n and len(n) >= 3 and len(n.split()) <= 6 and not set(n.split()) <= NOISE:
            out.add(n)
    # (b) windows of up to 7 words that end at a legal suffix
    for m in SUFFIX_RE.finditer(ident):
        words = WORD_RE.findall(ident[: m.start()])
        for k in range(1, 8):
            if k > len(words):
                break
            win = words[-k:]
            if win[0].lower() in NOISE:
                continue
            n = normalize(" ".join(win))
            if n and len(n) >= 3:
                out.add(n)
    return out


def resolve(pos: pd.DataFrame, common_df: int = 25) -> pd.DataFrame:
    """Add `borrower` (normalized key) and `borrower_votes` (how many managers use that key).

    Tokens that occur in many different candidate names (industry words, filer boilerplate)
    are learned from the data itself and stripped from the front of each candidate.
    """
    raw = pos.ident.map(candidates)
    df: dict[str, int] = defaultdict(int)
    for c in set().union(*raw):
        for t in set(c.split()):
            df[t] += 1
    common = {t for t, n in df.items() if n >= common_df} | INDUSTRY | NOISE

    def clean(c: str) -> str | None:
        toks = c.split()
        while toks and toks[0] in common:
            toks = toks[1:]
        if not toks or all(t in common for t in toks):
            return None
        if len(toks) == 1 and len(toks[0]) < 4:
            return None
        return " ".join(toks)

    cand = raw.map(lambda cs: {x for x in (clean(c) for c in cs) if x})
    votes: dict[str, set[str]] = defaultdict(set)
    for cs, mgr in zip(cand, pos.manager):
        for c in cs:
            votes[c].add(mgr)

    def pick(cs: set[str]) -> tuple[str | None, int]:
        if not cs:
            return None, 0
        # The most specific name that at least one other manager also uses.
        shared = [c for c in cs if len(votes[c]) >= 2]
        pool = shared or list(cs)
        best = max(pool, key=lambda c: (len(votes[c]) >= 2, len(c.split()), len(votes[c]), len(c)))
        return best, len(votes[best])

    picked = cand.map(pick)
    pos = pos.copy()
    pos["borrower"] = picked.map(lambda t: t[0])
    pos["borrower_votes"] = picked.map(lambda t: t[1])
    return pos
