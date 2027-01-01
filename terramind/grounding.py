"""Evidence items and the check that keeps AI text honest.

Every claim the language model writes must cite evidence items. This module decides, with plain rules and no model, whether a
claim may be shown: unknown citations, numbers or dates that are not in the cited evidence, and causes stated as facts are
caught here. Rejected claims are kept with the reason, so users and tests can see what was removed."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re
from typing import Any

OBSERVATION, PREDICTION, CONTEXT, DOCUMENT, METHOD = "observation", "prediction", "context", "document", "method"


@dataclass
class Evidence:
    kind: str
    text: str
    source: str                      # human-readable origin
    date: str | None = None
    ref: dict[str, Any] = field(default_factory=dict)   # ids for links: event_id, detection_id, item_id, doc_id, url
    id: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


MAX_TEXT = 320   # longest statement that the model may write


def number(items: list[Evidence]) -> list[Evidence]:
    for i, e in enumerate(items, 1):
        e.id = f"E{i}"
    return items


_SPAN = r"between (\d{4}-\d\d-\d\d) and (\d{4}-\d\d-\d\d): "
_SHORTER = (
    (re.compile(r"\bChange event of type '[^'\n]+' at "), "At "),
    (re.compile(r" event ((?:TM|EVT)-\w+) in ([^.\n]+)\. At ([^\n]*?), in the area '\2'"), r" event \1. At \3, area \2"),
    (re.compile(_SPAN + r"the neural network gave a mean score of ([\d.]+) for new buildings \(threshold [\d.]+\), on "), r"\1 to \2: building score \3, "),
    (re.compile(_SPAN + r"([^\n]*?) on average \(threshold [^)\n]*\), on "), r"\1 to \2: \3, "),
    (re.compile(r"\bNew-construction signal \(neural network\)"), "New construction"), (re.compile(r"\b(Vegetation)-(loss|gain) signal \(NDVI \w+\)"), r"\1 \2"),
    (re.compile(r"\bRadar backscatter (increase|decrease) \(Sentinel-1\)"), r"Radar \1"), (re.compile(r"\bgreenness \(vegetation index NDVI\)"), "greenness"),
    (re.compile(r"\blast supported (?:on )?"), "last "),
)
_REPEATED = re.compile(r"(?m)^[A-Z][^\n:]{3,60}? (?=\d{4}-\d\d-\d\d to )")


def shorten(text: str) -> str:
    """The same facts in fewer words. On a normal processor the model reads about 45 tokens in a second, so half the words is half the wait.
    Numbers, dates and ids stay exactly as they are. The full text is what a person sees and what every statement is checked against."""
    for pattern, short in _SHORTER:
        text = pattern.sub(short, text)
    first, *rest = text.split("\n")
    if rest and rest[-1][-1:] not in (".", ")", ""):      # the text was cut inside its last line: half a detection only confuses
        rest = rest[:-1]
    return "\n".join([first, *(_REPEATED.sub("- ", r) for r in rest)])


def as_prompt(items: list[Evidence], limit_chars: int = 9000) -> str:
    out, n = [], 0
    for e in items:
        line = f"[{e.id}] ({e.kind}{', ' + e.date if e.date else ''}) {shorten(e.text)}"
        if n + len(line) > limit_chars:
            break
        out.append(line)
        n += len(line) + 1
    return "\n".join(out)


_MONTHS = {m: i for i, m in enumerate("january february march april may june july august september october november december".split(), 1)}
_MONTHS |= {m[:3]: i for m, i in list(_MONTHS.items())} | {"sept": 9}
_ISO = re.compile(r"\b(\d{4})-(\d{2})(?:-(\d{2}))?\b")
_MON = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DMY = re.compile(rf"\b(?:(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?)?({_MON})\.?\s+(?:(\d{{1,2}})(?:st|nd|rd|th)?,\s*)?(\d{{4}})\b", re.I)
_NUM = re.compile(r"(?<![\w.])[-−+]?\d[\d,]*(?:\.\d+)?")
_ID = re.compile(r"\b(?:EVT|DET|RUN|INV|DOC|TM|E)-?[A-Z0-9]*\d[A-Z0-9\-]*\b")
_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
_COUNTED = re.compile(rf"(?<![\w.\-])(\d+|{'|'.join(_WORDS)})[ -](?:different |independent |separate )?(year|month|week|day|date|detection|detector|event|image)s?\b")
_CAUSE = re.compile(r"\b(because|due to|caused?(?: by)?|as a result of|resulting from|driven by|led to|leading to|in order to|illegal\w*|deliberate\w*|developers?|owners?|government)\b", re.I)
_ACTIVITY = re.compile(r"\b(construction|constructed|built|building work|deforest\w*|logging|urbani[sz]ation|flood\w*|fire|burn\w*|harvest\w*|mining|clear(?:ed|ing|ance)|development|drought|reclamation)\b", re.I)
_HEDGE = re.compile(r"\b(may|might|could|possibl[ey]|likely|unlikely|suggests?|consistent with|appears?|seems?|probabl[ey]|cannot|not known|unknown|uncertain|would)\b", re.I)


def _dates(text: str) -> tuple[set[tuple], str]:
    """All dates in a text as (year, month|0, day|0) and the text without them."""
    out: set[tuple] = set()

    def iso(m):
        out.add((int(m[1]), int(m[2]), int(m[3] or 0)))
        return " "

    def dmy(m):
        out.add((int(m[4]), _MONTHS[m[2].lower()], int(m[1] or m[3] or 0)))
        return " "

    return out, _DMY.sub(dmy, _ISO.sub(iso, text))


def _numbers(text: str) -> list[tuple[float, int]]:
    out = []
    for t in _NUM.findall(_ID.sub(" ", text)):
        t = t.replace(",", "").replace("−", "-").lstrip("+")
        if t in ("", "-"):
            continue
        out.append((float(t), len(t.partition(".")[2])))
    return out


def unsupported_facts(claim: str, evidence_text: str) -> list[str]:
    """Numbers and dates of the claim that its evidence does not contain (rounding of the evidence value is allowed)."""
    cd, crest = _dates(claim)
    ed, erest = _dates(evidence_text)
    bad = []
    for d in cd:
        if not any(d[0] == e[0] and (d[1] in (0, e[1])) and (d[2] in (0, e[2])) for e in ed):
            bad.append("-".join(f"{x:02d}" for x in d if x))
    ev = [abs(v) for v, _ in _numbers(erest)] + [float(e[0]) for e in ed]
    words = {float(_WORDS[w]) for w in re.findall(r"[a-z]+", erest.lower()) if w in _WORDS}
    for v, dec in _numbers(crest):
        a, tol = abs(v), 0.5 * 10 ** -dec + 1e-9
        if not any(abs(a - e) <= tol for e in ev) and a not in words:
            bad.append(f"{v:g}")
    counted = lambda t: {(float(_WORDS.get(n, n)), u) for n, u in _COUNTED.findall(t.lower())}  # "6 years" is not supported by "6.01 dB"
    have = counted(evidence_text)
    bad += [f"{n:g} {u}s" for n, u in counted(claim) if (n, u) not in have and f"{n:g}" not in bad]
    return bad


_UP = r"rose|rising|increas\w*|grew|grow\w*|improv\w*|climb\w*|gain\w*|stronger|higher"
_DOWN = r"drop\w*|fell|fall\w*|decreas\w*|declin\w*|reduc\w*|shrank|weaker|lower"
_FROM_TO = re.compile(r"\bfrom\s+([-−+]?\d[\d,]*(?:\.\d+)?)(?:(?!\bfrom\b|\bto\b)[^;]){0,40}?\bto\s+([-−+]?\d[\d,]*(?:\.\d+)?)", re.I)
_BACKWARDS = re.compile(r"\bfrom\b(?:(?!\bto\b)[^;]){0,40}?\b((?:19|20)\d\d)\b(?:(?!\bto\b)[^;]){0,20}?\bto\b(?:(?!\bfrom\b)[^;]){0,40}?\b((?:19|20)\d\d)\b", re.I)
# A named source must be one that the cited evidence comes from: a radar patch is not a result of the neural network.
_SOURCES = {"the neural network": (r"neural network|new-construction signal", r"neural network"), "radar": (r"\bradar\b|backscatter", r"radar|sar_"),
            "the vegetation index": (r"\bndvi\b|vegetation-(?:loss|gain) signal", r"ndvi")}


_EVENT_ID = re.compile(r"\b(?:EVT|TM)-[0-9A-Z]+\b")


def wrong_source(text: str, evidence: str) -> str | None:
    for name, (said, needed) in _SOURCES.items():
        if re.search(said, text, re.I) and not re.search(needed, evidence, re.I):
            return f"names {name}, but its evidence comes from another source"
    return None


_STRENGTH = re.compile(r"\b(?:strong(?:ly)?|solid|robust|weak(?:ly)?|convincing|clear)\b[^.;]{0,15}\b(?:evidence|support\w*|confidence)\b|\bevidence\b[^.;]{0,25}\b(?:strong|solid|robust|weak|convincing|clear)\b|\b(?:high|low) confidence\b", re.I)


def contradiction(claim: str) -> str | None:
    """'Dropped from 0.18 to 0.32': the word and the numbers disagree. Both numbers can be in the evidence, so the number check does not see it."""
    for m in _BACKWARDS.finditer(claim):
        if int(m[2]) < int(m[1]):
            return f"tells the years backwards, from {m[1]} to {m[2]}"
    text = _dates(claim)[1]
    for m in _FROM_TO.finditer(text):
        a, b = (float(x.replace(",", "").replace("−", "-").lstrip("+")) for x in m.groups())
        if all(x == int(x) and 1900 <= x <= 2100 for x in (a, b)):
            continue
        words = list(re.finditer(rf"\b(?:(?P<up>{_UP})|(?P<down>{_DOWN}))\b", text[max(0, m.start() - 60):m.start()], re.I))
        if words and (a == b or (words[-1]["up"] is not None) != (b > a)):
            return f"says '{words[-1][0]}' for {a:g} to {b:g}"
    return None


def whole_sentences(text: str) -> str:
    """A text that ran into its length limit loses its broken end: back to the last full sentence, else to the last full part."""
    cut = len(text) >= MAX_TEXT - 5
    if not text or text[-1] in "!?" or text[-1] == "." and not (cut and text[-2:-1].isdigit()):
        return text
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s+[A-Z0-9])", text)] or [m.start() for m in re.finditer(r"(?<=\))[,;:]\s|[,;:]\s(?=[a-z])", text)]
    return text[:ends[-1]].rstrip(" ,;:") + ("" if text[ends[-1] - 1] in ".!?" else ".") if ends and cut else text + "."


_E = r"E\d+(?:(?:,? and |, )E\d+)*"


def without_numbers_of_evidence(text: str, by_id: dict[str, Evidence]) -> str:
    """ "As shown by E4" says nothing to a reader, who sees the sources as marks behind the sentence. What is left gets the name of the change."""
    text = re.sub(rf",? (?:as|which is) (?:shown|noted|seen|stated|indicated|described|supported|mentioned) (?:by|in) {_E}\b", "", text)
    text = re.sub(rf"^(?:According to|Based on|As shown in|As noted in) {_E},? |^{_E} (?:shows?|states?|indicates?|says?|notes?|suggests?) that ", "", text)
    text = re.sub(r"\bE\d+\b", lambda m: str(e.ref.get("event_id") or "the evidence") if (e := by_id.get(m.group())) else m.group(), text)
    text = re.sub(r"\b(TM-\w+)(?:(?:, and |,? and |, )\1\b)+", r"\1", text)         # several sources about the same change
    return text[:1].upper() + text[1:]


def check_claims(claims: list[dict], items: list[Evidence]) -> dict[str, list[dict]]:
    """Sort raw model claims ({text, evidence, kind}) into observations, predictions, interpretations, methods and rejected."""
    by_id = {e.id: e for e in items}
    out: dict[str, list[dict]] = {"observations": [], "predictions": [], "interpretations": [], "rejected": []}
    seen = set()
    for c in claims:
        text = " ".join(str(c.get("text", "")).split())
        cited = list(dict.fromkeys(str(i).strip("[] ") for i in c.get("evidence") or []))
        inline = re.findall(r"\bE\d+\b", text)
        cited += [i for i in dict.fromkeys(inline) if i not in cited]
        text = re.sub(r"\s*[\[(](?:E\d+(?:\s*[,;–-]\s*|\s+and\s+)?)+[\])]", "", text).strip()
        text = without_numbers_of_evidence(text, by_id)
        text = whole_sentences(text)
        if len(text) < 8 or text.lower() in seen:
            continue
        seen.add(text.lower())
        row = {"text": text, "evidence": cited}

        def reject(why: str) -> None:
            out["rejected"].append(row | {"reason": why})

        unknown = [i for i in {*cited, *inline} if i not in by_id]
        if unknown:
            reject(f"cites evidence that does not exist ({', '.join(sorted(unknown))})")
            continue
        if not cited:
            reject("has no evidence")
            continue
        wrong = contradiction(text)
        if wrong:
            reject(wrong)
            continue
        if _STRENGTH.search(text):
            reject("judges how strong the evidence is; GeoPulse calculates that from countable facts")
            continue
        named = set(_EVENT_ID.findall(text))
        # A sentence about one event can only take its facts from evidence about that event.
        fits = lambda e: not named or not e.ref.get("event_id") or e.ref["event_id"] in named or any(n in e.text for n in named)
        src = [by_id[i] for i in cited if fits(by_id[i])]
        etext = " ".join(f"{e.text} {e.date or ''}" for e in src)
        bad = unsupported_facts(text, etext)
        if bad:
            added: list[Evidence] = []
            while bad and len(added) < 8:  # the fact may stand in other items: the citation is completed, never the text
                best = min((e for e in items if e.id not in cited and e not in added and fits(e)), key=lambda e: len(unsupported_facts(text, f"{etext} {e.text} {e.date or ''}")), default=None)
                left = unsupported_facts(text, f"{etext} {best.text} {best.date or ''}") if best else bad
                if len(left) >= len(bad):
                    break
                added.append(best)
                etext += f" {best.text} {best.date or ''}"
                bad = left
            if bad:
                reject(f"contains facts that are not in its evidence ({', '.join(bad)})")
                continue
            row["evidence"] = cited + [e.id for e in added]
            src += added
            row["citation_completed"] = True
        source = wrong_source(text, " ".join(e.text for e in src))
        if source:   # the source may stand in another item about the same event
            about = {e.ref["event_id"] for e in src if e.ref.get("event_id")}
            more = next((e for e in items if e.ref.get("event_id") in about and e not in src and not wrong_source(text, " ".join(x.text for x in [*src, e]))), None)
            if more:
                src.append(more)
                row["evidence"] = [*row["evidence"], more.id]
                source = None
        if source and (c.get("kind") != "interpretation" or "neural" in source):   # a possible reason may name a source without citing it
            reject(source)
            continue
        kind = c.get("kind") or OBSERVATION
        activity = {m.lower() for m in _ACTIVITY.findall(text)} - {m.lower() for m in _ACTIVITY.findall(etext)}
        if any(e.kind == PREDICTION for e in src):
            kind = PREDICTION
        elif kind != "interpretation" and (_CAUSE.search(text) or activity):
            kind, row["moved"] = "interpretation", "states a cause or activity that the satellite evidence does not show directly"
        elif kind == PREDICTION:
            kind = "interpretation"
        if kind == "interpretation":
            if not _HEDGE.search(text):
                row["text"] = "Possible explanation, not confirmed: " + text[0].lower() + text[1:] if text[:2] != text[:2].upper() else "Possible explanation, not confirmed: " + text
            out["interpretations"].append(row)
        elif kind == PREDICTION:
            out["predictions"].append(row)
        else:
            out["observations"].append(row)
    return out


def uncertainty_level(*, detectors: int, dates: int, flags: int, ambiguous: bool, reviewed: str | None, min_clear: float | None = None) -> dict:
    """Level from countable facts, not from the language model's own opinion."""
    pts, why = 0, []
    pts += 2 if detectors >= 2 else 0
    why.append(f"{detectors} independent detector{'s' if detectors != 1 else ''}")
    pts += 2 if dates >= 3 else 1 if dates == 2 else 0
    why.append(f"{dates} supporting date{'s' if dates != 1 else ''}")
    if min_clear is not None and min_clear < 0.6:
        pts -= 1
        why.append(f"only {100 * min_clear:.0f} % of the outline or area was clear on the worst date")
    if ambiguous:
        pts -= 1
        why.append("a detection also fitted another event")
    if flags >= 2:
        pts -= 1
        why.append(f"{flags} caution flags")
    if reviewed == "confirmed":
        pts, _ = pts + 2, why.append("confirmed by an analyst")
    if reviewed == "rejected":
        pts, _ = -9, why.append("rejected by an analyst")
    level = "low" if pts >= 4 else "medium" if pts >= 2 else "high"
    return {"uncertainty": level, "reasons": why}
