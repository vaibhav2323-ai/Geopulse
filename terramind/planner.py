"""Turns a sentence into steps that GeoPulse can really carry out.

The local AI model only fills in a fixed form: which tools, which place, which period, which kinds of change. It cannot name a tool
that does not exist and it never writes results. The form is then checked and corrected with facts that need no AI: years and
distances that stand in the sentence, and names that the place register knows."""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from . import llm, rag

TOOLS = {
    "overview": "what changed in an area, in short: a general question, a summary, or what matters there",
    "show_changes": "list stored changes, or look for new ones when the area was not analysed yet",
    "rank_places": "which places or parts changed most, or fastest",
    "compare_years": "compare how much changed in two years or periods",
    "show_pictures": "satellite pictures before and after, or on a date",
    "similar_events": "changes elsewhere that look like the selected one",
    "predict": "future built-up land or urban growth",
    "monitor": "check an area again and again and send alerts",
    "investigate": "deep investigation of causes and connections with a written report by the agent",
    "report": "document with maps and numbers about an area, for download",
    "analyse": "run a new satellite analysis, only when the user asks to run, scan or analyse again",
    "answer": "a question about how something works, what a word or a satellite signal means, or why",
    "status": "what is running or finished",
}
KINDS = ["building", "vegetation", "water", "radar"]
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["steps"], "properties": {"steps": {"type": "array", "minItems": 1, "maxItems": 3, "items": {
    "type": "object", "additionalProperties": False, "required": ["tool", "where"], "properties": {
        "tool": {"type": "string", "enum": list(TOOLS)},
        "where": {"type": "string", "enum": ["named", "selected", "world"]},
        "place": {"type": "string", "maxLength": 80},
        "kinds": {"type": "array", "maxItems": 4, "items": {"type": "string", "enum": KINDS}},
        "from": {"type": "integer"}, "to": {"type": "integer"},
        "sort": {"type": "string", "enum": ["priority", "largest", "first", "newest", "longest"]},
        "years_ahead": {"type": "integer"}, "every_days": {"type": "integer"}}}}}}
SYSTEM = ("You translate requests to GeoPulse, a system that finds changes on Earth in satellite images, into steps. Fill the form only. Tools:\n" + "\n".join(f"- {k}: {v}" for k, v in TOOLS.items()) + """
Rules:
- overview for "what changed", "what is important", "give me insights". show_changes when the user wants a list, one kind of change, or to see them on the map.
- Use one step for one request. Use two or three only when the user asks for several things.
- where: "named" when the sentence names a place, and copy the name into place. "selected" for here, this area, this region, this event, it, them, or when no place is named and one is selected. "world" only when nothing is named and nothing is selected.
- kinds: building for construction, urban expansion, houses, roads. vegetation for forest, crops, trees, green. water for lakes, rivers, floods. radar only when the user says radar. Leave kinds out when none is named.
- from and to are years. "since 2020": from 2020. "in 2022": from 2022, to 2022. "across five years": from five years ago to now. compare_years always has both.
- "first" sorts by first, "latest" by newest, "biggest" by largest.
- every_days for monitor: daily 1, weekly 7, monthly 30.
Examples (current year 2026):
"Show building changes in Nagpur since 2020" -> {"steps":[{"tool":"show_changes","where":"named","place":"Nagpur","kinds":["building"],"from":2020,"to":2026}]}
"Compare them with 2021" -> {"steps":[{"tool":"compare_years","where":"selected","from":2021,"to":2026}]}
"Find similar events and make a report" -> {"steps":[{"tool":"similar_events","where":"selected"},{"tool":"report","where":"selected"}]}
"How sure is a radar signal?" -> {"steps":[{"tool":"answer","where":"world"}]}""")


def plan(text: str, *, area: str | None = None, event: str | None = None, before: str | None = None, today: date | None = None, timeout: float = 90) -> dict[str, Any]:
    """{"steps": [...], "model": ...}. `before` is the previous request, so that "and vegetation?" can be understood."""
    today = today or date.today()
    ctx = f"Current year: {today.year}. Selected area: {area or 'none'}. Selected change: {event or 'none'}." + (f'\nPrevious request: "{before[:200]}"' if before else "")
    raw, info = llm.chat_json(SYSTEM, f'{ctx}\nRequest: "{text[:500]}"', SCHEMA, max_tokens=260, timeout=timeout)
    return {"steps": check(raw.get("steps") or [], text, selected=bool(area or event), today=today), "model": info}


_WORDS = {"building": r"build|construct|urban|hous|road|built|city|cities|settlement|develop|factor|airport|industr|sprawl|grow", "vegetation": r"vegetat|forest|tree|crop|green|farm|agricul|plant|jungle|mangrove|ndvi",
          "water": r"water|lake|river|flood|reservoir|pond|dam\b|coast|shore|wetland", "radar": r"radar|sar\b|backscatter|sentinel-1"}
_NEEDS = {"report": r"\b(reports?|pdf|documents?|export|summary)\b", "investigate": r"\b(investigat\w*|look into|find out|dig|in depth|deep\w*|detail\w*)\b", "analyse": r"\b(scan|re-?analy[sz]e|analy[sz]e|new analysis|another analysis|run)\b", "monitor": r"\b(monitor|watch\w*|keep|alerts?|notif\w*|tell me|every|daily|weekly|monthly|check|each)\b"}
_SORTS = (("newest", r"\b(latest|newest|most recent|recent)\b"), ("largest", r"\b(biggest|largest|major)\b"), ("longest", r"\b(longest|long-lasting)\b"), ("first", r"\b(first|earliest|oldest)\b"))


def _words(s: dict, low: str) -> dict:
    """Kinds, order and three easily confused tools are settled by the words of the sentence."""
    s = dict(s)
    s["kinds"] = [k for k in KINDS if re.search(_WORDS[k], low)] if s["tool"] != "answer" else []
    s["sort"] = next((k for k, p in _SORTS if re.search(p, low)), None) if s["tool"] == "show_changes" or s["tool"] == "rank_places" else None
    if s["tool"] == "rank_places" and (s["sort"] or not re.search(r"\b(which|where|rank|areas?|places?|parts?|regions?|cit(y|ies)|most|fast\w*)\b", low)) and not re.search(r"\b(rank|which (areas?|parts?|places?|regions?))\b", low):
        s["tool"] = "show_changes"
    if s["tool"] in ("show_changes", "analyse") and re.search(r"\bwhich (districts?|parts?|areas?|places?|regions?|sides?|cit(y|ies)|towns?|villages?)\b.*\b(most|least|fastest|quickest|more)\b", low):
        s["tool"], s["sort"] = "rank_places", None
    if s["tool"] == "show_changes" and re.search(r"\b(scan|re-?analy[sz]e|analy[sz]e|run (a|an|the|another) )", low):
        s["tool"] = "analyse"
    return s


def check(steps: list[dict], text: str, *, selected: bool, today: date) -> list[dict]:
    """Corrects what can be read from the sentence without any doubt and drops what cannot be right."""
    low, out = text.lower(), []
    years = [int(y) for y in re.findall(r"\b(19[89]\d|20[0-4]\d)\b", text)]
    past = [y for y in years if 2015 <= y <= today.year]
    point, km = rag.parse_point(text), rag.parse_radius(text)
    if re.search(r"^(is|are|has|have|did)\b.*\b(ready|finished|done|running|complete)\b", low):
        steps = [{"tool": "status", "where": "world"}]
    place = next((s["place"] for s in steps if s.get("place")), None)
    if not place and (m := re.search(r"\b(?:in|near|around|at)\s+((?:[A-Z][\w’'-]+\s?)+)", text)) and not re.match(r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|Sentinel|GeoPulse|PDF|English)", m[1]):
        place = m[1].strip()        # "activity in Patna": the model sometimes leaves the name out
    steps = [{**s, "where": "named", "place": place} if s.get("where") == "world" and place else s for s in steps]     # one step names the place, the others mean it too
    several = re.search(r"\b(and|then|also|plus|afterwards)\b|[,;&]", low)
    wants = {k: bool(re.search(p, low)) for k, p in _NEEDS.items()}
    steps = [{**s, "tool": "answer"} if s.get("tool") == "investigate" and not wants["investigate"] else s for s in steps]      # "why is this?" wants an answer, not a job of some minutes
    steps = [s for s in steps if wants.get(s.get("tool"), True)] or [{**s, "tool": "show_changes"} for s in steps[:1]]     # long work only when the words ask for it
    if wants["report"] and not any(s["tool"] in ("report", "investigate", "answer", "status") for s in steps):
        steps = [*steps[:1], {**steps[0], "tool": "report"}] if several and steps[0]["tool"] != "show_changes" else [{**steps[0], "tool": "report"}]
    if not several:
        steps = [next((s for s in steps if s["tool"] == "report"), steps[0])]
    for s in steps[:3]:
        if s.get("tool") in TOOLS:
            s = _words(s, low)
        s = {k: v for k, v in s.items() if v not in (None, "", [])}
        if s.get("tool") not in TOOLS or any(o["tool"] == s["tool"] and o.get("place") == s.get("place") for o in out):
            continue
        if s.get("where") == "world" and s.get("place"):
            s["where"] = "named"
        if point:
            s |= {"where": "point", "point": list(point), "km": km or 2.0}
            s.pop("place", None)
        elif s.get("where") == "named" and not (s.get("place") and all(w in low for w in re.findall(r"\w+", s["place"].lower())[:1])):
            s["where"] = "selected" if selected else "world"      # the model made up a place that is not in the sentence
            s.pop("place", None)
        elif s.get("where") == "selected" and not selected:
            s["where"] = "world"
        if km and not point:
            s["km"] = km
        s["from"], s["to"] = _period(s, low, past, today)
        if s["tool"] == "predict":
            ahead = [y - today.year for y in years if y > today.year] or [int(n) for n in re.findall(r"\b(\d{1,2}) years?\b", low)]
            s["years_ahead"] = max(1, min(10, ahead[0] if ahead else s.get("years_ahead") or 5))
        if s["tool"] == "monitor":
            s["every_days"] = _every(low) or max(1, min(365, s.get("every_days") or 30))
        out.append({k: v for k, v in s.items() if v is not None})
    return out or [{"tool": "answer", "where": "selected" if selected else "world"}]


def _period(s: dict, low: str, past: list[int], today: date) -> tuple[int | None, int | None]:
    a, b = s.get("from"), s.get("to")
    if len(past) >= 2:
        return min(past), max(past)
    if len(past) == 1:
        y = past[0]
        if re.search(rf"\b(since|after|from|starting)\b[^.]{{0,14}}{y}", low) or s["tool"] == "compare_years":
            return y, today.year
        if re.search(rf"\b(before|until|up to)\b[^.]{{0,10}}{y}", low):
            return None, y
        return y, y
    n = re.search(r"\b(?:last|past|previous|across|over|in|within|for)\s+(?:the\s+)?(?:last\s+|past\s+)?(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)\s+years\b", low)
    if n and s["tool"] != "predict":
        k = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}.get(n[1]) or int(n[1])
        return max(2017, today.year - k), today.year
    if "last year" in low:
        return today.year - 1, today.year if s["tool"] == "compare_years" else today.year - 1
    if "this year" in low:
        return today.year, today.year
    if s["tool"] == "compare_years":
        return (a if a and 2017 <= a < today.year else today.year - 5), (b if b and 2017 < b <= today.year else today.year)
    return None, None       # a year that is not in the sentence is an invention


def _every(low: str) -> int | None:
    m = re.search(r"\bevery (\d{1,3}) (day|week|month)s?\b", low)
    if m:
        return max(1, min(365, int(m[1]) * {"day": 1, "week": 7, "month": 30}[m[2]]))
    for w, d in (("daily", 1), ("every day", 1), ("weekly", 7), ("every week", 7), ("monthly", 30), ("every month", 30), ("quarter", 91), ("yearly", 365), ("every year", 365)):
        if w in low:
            return d
    return None
