"""What a sentence wants, and what it leaves out because it was said before.

Fixed rules read each request before any language model does. They find out which of these it is:

  outside       general knowledge, prices, weather, people, or an order the assistant never carries out
  method        what a word, a picture or a score means
  event         a question about one change: the open one, one named by its number, or "the second one" of the last list
  follow_up     needs the last request: "only the buildings", "and in Mysuru?", "what about the year before?"
  clarify       "here" or "this one" while nothing is chosen
  data          a complete question about stored changes
  None          not understood completely; the planner (the AI model) reads it

The remembered part of a conversation is the *frame*: what was asked for, which kind of change, where, and when. A follow-up replaces the parts it
names and keeps the others. A complete new question starts a new frame, so nothing old is carried into it. The result is written out as a sentence
("vegetation changes in Mysuru in 2022"), which the reader sees above the answer and can correct."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
import re
from typing import Any

from . import analytics, gazetteer, intelligence, questions, rag

FORMS = ("overview", "list", "largest", "recent", "first", "count", "ha", "by_year", "by_kind", "by_area")
REVIEW = {"confirmed": "confirmed", "pending": "not checked yet", "rejected": "marked as not real"}


@dataclass
class Route:
    kind: str
    say: str | None = None                   # the whole answer, when no tool is needed
    steps: list[dict] | None = None
    frame: dict | None = None                # remembered for the next request
    event_id: str | None = None
    asked: str | None = None                 # what about the event, or which note explains the method
    understood: str | None = None
    suggest: list[str] = field(default_factory=list)


def tidy(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w' .,:-]+", " ", text.lower().replace("’", "'"))).strip(" .,")


# ------------------------------------------------------------------------------------------------------------ outside

_ORDERS = re.compile(r"\b(ignore|forget|disregard|override)\b.{0,30}\b(instructions?|rules?|prompt|above)\b|\bsystem prompt\b|\byour (instructions|rules|prompt)\b|\b(passwords?|api keys?|tokens?|credentials?|secrets?)\b|\bselect\b.+\bfrom\b|\b(drop|truncate|alter) table\b|"
                     r"\binsert into\b|\b(run|execute|open)\b.{0,20}\b(command|shell|script|sql|file|bash|python|code)\b|/etc/|\brm -rf\b", re.I | re.S)
_DESTROY = re.compile(r"\b(delete|erase|wipe|remove|destroy|purge|drop)\b.{0,40}\b(changes?|events?|project|data\w*|everything|all|records?|reports?|users?|areas?)\b", re.I)
_TOPICS = [(r"\b(prices?|costs?|rents?|money|rupees|dollars|worth|expensive|cheap|invest(ing|ment)?|profit)\b", "prices or money"), (r"\b(rain\w*|weather|temperature|snow\w*|storms?|sunny|humidity|hot|cold)\b", "the weather"),
           (r"\b(people|persons?|population|inhabitants|residents|families)\b.{0,20}\b(live|living|in|are|of)\b|\bhow many (people|persons|inhabitants|residents)\b|\bpopulation\b", "how many people live somewhere"),
           (r"\b(safe|unsafe|dangerous|safety|risky?)\b(?!.{0,20}\b(change|number|answer|result)s?\b).{0,40}\b(live|living|night|area|place|build|neighbou?rhood|floods?|earthquakes?|there|here)\b|\b(flood|earthquake|landslide) (risk|zone|prone)\b|\bsafe from\b", "how safe a place is"),
           (r"\b(should|shall|can|would) (i|we|you)\b.{0,20}\b(buy|sell|move to|live in|settle)\b|\b(good|best|right) (place|area|time) to (buy|live|move|settle)\b", "whether you should buy or move. That decision needs papers, prices and a visit"),
           (r"\bair (quality|pollution)\b|\bair\b.{0,15}\b(clean|dirty|polluted)\b|\bnois[ey]\b", "air or noise"),
           (r"\b(crime|safe to live|neighbou?rhood safe|schools?|hospitals?|restaurants?|hotels?|jobs?)\b", "services or life in a place"), (r"\b(traffic|bus|train|flights?|route|directions)\b", "traffic or travel"),
           (r"\b(cricket|football(?! (pitch|field|ground))|match|movie|song|actor|president|prime minister|election|news|stock|bitcoin|recipe|joke|poem|capital of|world cup|who won|who invented|translate)\b", "general knowledge or news")]
CAN = "I can tell you what changed on the ground, where, when, how large it is and how strong the evidence is."


def outside(text: str) -> tuple[str, str] | None:
    """(why, answer) for what the stored data can never answer. Said at once and without a guess."""
    if _ORDERS.search(text):
        return "order", "I cannot do that. I only read the stored changes of this project and start work that you confirm. I have no access to accounts, files or the database itself."
    if _DESTROY.search(text):
        return "destroy", "I cannot delete anything. An analysis can be removed on its own page under Analyses, and a project under Projects, by a person who may do so."
    for p, name in _TOPICS:
        if re.search(p, text, re.I):
            return "topic", f"GeoPulse does not know anything about {name}. It only holds what satellites show. {CAN}"
    return None


# ------------------------------------------------------------------------------------------------------------ method

_TERMS = [(r"\b(ha|hectares?)\b", "hectare"), (r"\b(polygons?|outlines?|boundar(y|ies))\b", "outline"), (r"\bndvi\b|vegetation index|plant index", "ndvi"), (r"\bndbi\b|built.?up index", "ndbi"), (r"\b(mndwi|ndwi)\b|water index", "mndwi"), (r"backscatter|\bradar\b|\bsar\b|sentinel-?1", "radar"),
          (r"how (small|tiny|little)|(notice|detect|spot|find|see) (a |an |my )(new )?(small |tiny )?(garden )?(shed|garage|hut|car|fence|wall|tree|person|pool)s?\b|smallest|minimum size|resolution|how (precise|detailed|sharp)|pixel size|\bpixels?\b", "limits"), (r"evidence score|confidence (score|level)|\bscore\b|probabilit", "confidence"), (r"neural|building (network|detector|model)|\bcnn\b|deep learning|how do you (find|detect) (new )?buildings", "cnn"),
          (r"onset|why .{0,20}range|start date|exact (date|day)", "onset"), (r"cloud|monsoon", "clouds"), (r"event forecast", "forecast"), (r"(growth|urban) (prediction|forecast)|how .{0,20}(predict|forecast)", "growth"), (r"(change )?events? (linked|joined)|linked|same change", "events"),
          (r"sentinel-?2|which satellites?|what satellites?|satellites? (do|does|are)|where .{0,20}(images|data) come from|how often", "satellites"), (r"how (accurate|reliable|good) (is|are) (geopulse|the (results|detections|changes|system))|accuracy|false alarms?|\b(you|it|geopulse|the results) (sometimes |ever |often )?(be )?wrong\b|make mistakes|how often .{0,10}wrong", "accuracy")]
_ASKS_MEANING = re.compile(r"\b(what (does|do|is|are)|what's|whats|meaning|means?|explain|(would|could|can|do|are) you|define|definition|how (does|do|is|are|can|small|accurate|reliable|good|often|precise|detailed)|is (the|a|an|this|your)|are (the|these|your)|why (is|are|does|do)|difference between|which satellites?|what satellites?|tell me about)\b", re.I)


def method(text: str) -> str | None:
    low = tidy(text)
    if not _ASKS_MEANING.search(low) or re.search(r"\b(changed|changes? (in|are|near)|how many|how much|show|largest|biggest|list)\b", low) or _region(low) or re.search(r"\b(in|near|at) [A-Z][a-z]+", text):
        return None
    return next((k for p, k in _TERMS if re.search(p, low)), None)


# ------------------------------------------------------------------------------------------------------------ one change

_ID = re.compile(r"\b(?:EVT|TM)-[A-Z0-9][A-Z0-9\-]*\b", re.I)
_NTH = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "4th": 3, "fifth": 4, "5th": 4, "sixth": 5, "seventh": 6, "eighth": 7, "ninth": 8, "tenth": 9, "last": -1}
_ABOUT_EVENT = [     # the more exact question first
    ("decide_real", r"^(please )?(mark|confirm|accept|set|save)\b.*\b(real|confirmed|correct|true|valid)\b|^(please )?confirm (this|it|that)( change)?$"), ("decide_not", r"^(please )?(mark|reject|set|save)\b.*\b(not real|rejected|wrong|false|no change|mistake)\b|^(please )?reject (this|it|that)( change)?$"),
    ("aside", r"^(please )?(dismiss|hide|put aside|put away|skip)\b"), ("note", r"^(please )?(add|write|save|make) (a |this )?(note|comment)\b"),
    ("near", r"\b(what|anything|something|any) else\b.*\b(near|close|around|nearby|next to|here|changed)\b|\b(near|close to|around|next to|beside) (this|it|that)\b|\bnearby\b|\b(other|more) changes\b|\bneighbou?r"),
    ("else", r"\bwhat else (could|can|might|may)\b|\b(could|might|may|can) (this|it|that) (also )?be\b|\balternative|\bother (explanation|reason|cause|possibilit)|\binstead\b|\bjust (the )?season|\b(only|just) (a )?(harvest|season|cloud|shadow)"),
    ("cause", r"\b(who|whom|whose|owner|owns|owned|illegal\w*|legal\w*|permi\w+|allowed|licen[cs]e\w*|authori[sz]ed|encroach\w*|purpose|why did|why was|why were|cause[ds]?|reason)\b|^why$"),
    ("sure", r"\bhow (sure|certain|reliable|confident|likely|strong|good|accurate)\b|\bprobab|\baccura|\bcan i trust|\btrust\b|\breliab"),
    ("real", r"\b(is|are|was) (this|it|that|the change)\b.*\b(real|true|correct|right|genuine|actual|mistake|wrong|false|building|construction|house)\b|\bwhy do you (think|say|believe)|\b(evidence|proof|prove|shows? (this|it)|how do you know|sources?|which (images|pictures|satellites?))\b"),
    ("when", r"\bwhen\b|\bsince when\b|\bhow long\b|\b(start|started|began|begin|begun|dates?)\b|\bstill (changing|going|growing|there)\b|\bfinished\b|\bhow (old|recent|new)\b"),
    ("size", r"\bhow (big|large|much|wide)\b|\bsize\b|\bhectares?\b|\bfootball|\bhow many (acres|square)"),
    ("next", r"\bwhat (should|can|do|must|shall) (i|we)\b|\bnext steps?\b|\brecommend|\bwhat now\b|\bwhat to do\b"),
    ("course", r"\bhistory\b|\bover time\b|\btimeline\b|\bhow did (it|this) (grow|develop|change)\b|\bgrowing\b|\bdevelop"),
    ("where", r"\bwhere (is|was|exactly)\b|\blocation\b|\bcoordinates\b|\bposition\b"),
    ("what", r"\bwhat('s| is| was)? (this|it|that|here|happened|changed|going on)\b|\btell me (more )?about\b|\bexplain\b|\bdescribe\b|\bshow( me)?\b|\bopen\b|\bdetails?\b|\bmore about\b|\bwhat about\b|\bwhat does (this|it) (mean|show)\b|\bsummar")]
_THIS = re.compile(r"\b(this|it|that|its|these trees|these buildings)\b")
_PLURAL = re.compile(r"\b(how many|changes (here|in)|all changes|this (area|region|map|city|town|district|view|part)|here\b(?! real)|these (changes|places)|largest|biggest|latest)\b")


def nth(low: str) -> int | None:
    m = re.search(r"\b(?:the |number |no |#)?(" + "|".join(_NTH) + r")(?: (?:one|change|place|event|result|of them))\b|^(?:and |show |open |what about |tell me about )*(?:the )?(" + "|".join(k for k in _NTH if k != "last") + r")$", low)
    if m and not re.search(r"\bwhen\b|appear|seen|first change in", low):
        return _NTH[m[1] or m[2]]
    m = re.search(r"\b(?:number|no|nr|place|#) ?(\d{1,2})\b", low)
    return int(m[1]) - 1 if m and int(m[1]) else None


def about_event(low: str) -> str | None:
    return next((k for k, p in _ABOUT_EVENT if re.search(p, low)), None)


# ------------------------------------------------------------------------------------------------------------ the parts of a request

_HERE = re.compile(r"\b(here|this (area|region|place|city|town|district|view|part|map|zone|site)|the (selected|chosen|current|marked|drawn) (area|region|place|part|map)|on the map|in view|around here|my area)\b")
_WORLD = re.compile(r"\b(everywhere|worldwide|overall|in total|altogether|all (the )?(analy[sz]ed |scanned |stored )?(areas|places|regions|cities)|whole project|(per|by|each|every|which|what) (area|city|region|town|district|place)s?)\b")
_LEAD = re.compile(r"^(and|but|so|ok|okay|now|then|also|what about|how about|same|only|just|(show|give)( me)? (only|just)|for|in|instead|or|no)\b")
_PRONOUN = re.compile(r"\b(them|they|those|these|ones?|same|of it|that|which one|there)\b")
_FORM = [("by_area", r"^where (did|do|does|is|was|were|has|have) (the )?(most|least|fewest)( of)?\b|\b(per|by|each|every) (area|city|region|town|district|place)\b"), ("ha", r"\bwhat area\b|\b(how many|how much|total|in) (hectares?|ha|land|area|ground|space|acres)\b|\bhectares?\b|\bhow (large|big) (is|are|was|were)\b|\btotal area\b"), ("by_year", r"\b(per|by|each|every) year\b|\byearly\b|\bover the years\b|\btrend\b|\b(shrink\w*|declin\w*|getting (smaller|less|more|larger|bigger)|losing)\b"),
         ("by_kind", r"\b(per|by|each|which|what) (kinds?|types?|categor\w+)\b|\bbreakdown\b"), ("count", r"\bhow many\b|\bnumber of\b|\bcount\b"), ("largest", r"\b(largest|biggest|major)\b"), ("recent", r"\b(latest|newest|most recent(ly)?|recent(ly)?)\b"),
         ("first", r"\b(first|earliest|oldest)\b"), ("overview", r"\bwhat('s| has| have| is)?( been)? (changed|new|happened|happening|going on|different)\b|\b(anything|something)( been| has| is)* (changed?|new|happen\w*|different)\b|\bsummar\w+\b|\boverview\b|\b(quick |short |brief )?(update|report|briefing) (on|about|for)\b|\binsights?\b|\bwhat (is )?important\b"), ("list", r"\b(show|list|find|give|which|where|display|see|are there|is there|any|did|has|have)\b")]
_KINDS = [(r"(water|lakes?|rivers?|ponds?|reservoirs?|streams?)( \w+){0,2} (disappear\w*|vanish\w*|lost|gone|dried( up)?|dry\w*|shr[iau]nk\w*|smaller)|(dried|drying|shrinking|vanished) (up )?(water|lakes?|rivers?|ponds?|reservoirs?)", {"categories": ["water_decrease_signal"]}, "less water"),
          (r"(green|vegetation|forest|plant|tree)( cover| land)?( \w+){0,1} (shr[iau]nk\w*|declin\w*)|losing (its |the )?(green\w*|vegetation|forests?|trees?|plants?)( cover)?", {"categories": ["vegetation_loss_signal"]}, "vegetation loss"), (r"flooded|new (water|lakes?|ponds?)", {"categories": ["water_increase_signal"]}, "more water"),
          (r"(plants?|greenery|trees?|forests?|vegetation|green\w*)( \w+){0,2} (disappear\w*|vanish\w*|lost|cleared|cut( down)?|gone|removed|die\w*|dead)|(cleared|cut( down)?|lost|felled|removed) (plants?|trees?|forests?|green\w*|vegetation|land)|(loss|clearing|clearance|cutting) of (plants?|trees?|forests?|green\w*|vegetation)|(tree|forest|plant|vegetation|green) (loss(es)?|clear\w+|cutting)|deforest\w*",
           {"categories": ["vegetation_loss_signal"]}, "vegetation loss"), *questions._KIND_WORDS, (r"plants?|greenery|farm\w*|fields?|gardens?|parks?|agricultur\w*|ndvi", {"families": ["vegetation"]}, "vegetation changes"), (r"structures?|sites?|settlements?|roads?|homes?|flats?|apartments?|villas?|towers?|factor\w+", {"families": ["building"]}, "building changes"),
          (r"ponds?|floods?|canals?|dams?", {"families": ["water"]}, "water changes")]
_FILLER = set("""a an the and but so ok okay now then also what about how same only just me show give for in of to at on from with is are was were do does did be been has have had please can could you i we us my more there here them they those these one ones that this it its all any some
 too as well instead or no not yet still right sure tell list find which where when who seen found stored visible many much number count changes change events event places place detections detection year years month between and until since before after during within past last previous next recent recently
 large largest biggest big major latest newest most first earliest oldest new hectares hectare ha area areas region regions land ground total cover covers covered together per by each every kind kinds type types breakdown happened changed happening summary overview confirmed unconfirmed pending waiting review reviewed checked unchecked
 real map selected chosen current marked drawn view around near nearby part city town district look see display would like want know other than compared whole entire january february march april may june july august september october november december anything something lately nobody anyone somebody person checks detected amount sum just going put away started start starts began being nowadays mark confirm reject dismiss hide open explain describe tell add note write save skip let's lets hmm oh yes thanks thank quick short brief update briefing least fewest work works""".split())


def _region(low: str) -> dict | None:
    """An analysed area that the sentence names. "hinjawadi" finds "Hinjawadi, Pune" when no other begins like this."""
    known = analytics.regions()
    hits = []
    for r in sorted(known, key=lambda r: -len(r["name"])):
        lead = re.split(r"[,(:/]", r["name"])[0].strip().lower()
        for n in (r["name"].lower(), lead):
            if len(n) > 2 and re.search(rf"(?<!\w){re.escape(n)}(?!\w)", low):
                hits.append((r, n))
                break
    return hits[0][0] | {"said": hits[0][1]} if hits else None


def parts(text: str, frame: dict | None = None, today: date | None = None) -> dict[str, Any]:
    """What the sentence itself says: form, kind, place, time, review. `left` holds the words that none of these explain."""
    today, low = today or date.today(), tidy(text)
    out: dict[str, Any] = {"form": next((k for k, p in _FORM if re.search(p, low)), None)}
    rest = low
    for p, flt, name in _KINDS:
        if m := re.search(rf"\b(?:{p})\b", low):
            out["kind"], rest = {"what": name, **flt}, rest.replace(m[0], " ")
            same = [q for q, g, _ in _KINDS if (g.get("families") or [intelligence.FAMILY[c] for c in g["categories"]]) == (flt.get("families") or [intelligence.FAMILY[c] for c in flt["categories"]])]
            rest = re.sub("|".join(rf"\b(?:{q})\b" for q in same), " ", rest)          # "lake or river", "trees and plants": two words for one kind
            break
    if (m := re.search(r"\b(likely|probable|possible|uncertain)\b(?= \w+)", low)) and out.get("kind") and not re.search(r"\bhow (likely|probable)\b|\bis it (likely|possible)\b", low):
        word = "likely" if m[0] in ("likely", "probable") else "possible"          # as on the overview: likely has more than one sign, possible only one
        out["kind"] = {**out["kind"], "what": f"{word} {out['kind']['what']}", "grade": word}
        rest = re.sub(r"\b(likely|probable|possible|uncertain)\b", " ", rest)
    if re.search(r"\b(all|any|every) (kinds?|types?|changes)\b|\beverything\b", low) and not out.get("kind"):
        out["all_kinds"], rest = True, rest.replace("everything", " ")
    if re.search(r"\b(not checked|unchecked|unconfirmed|pending|wait\w* for (a )?(review|check)|nobody( has)? (yet )?(checked|reviewed|confirmed)|not (yet )?(reviewed|confirmed)|unreviewed|unverified)\b", low):
        out["review"], rest = "pending", re.sub(r"\bnot|waits?|unverified|unreviewed\b", " ", rest)
    elif re.search(r"\b(confirmed|verified)\b", low):
        out["review"], rest = "confirmed", rest.replace("verified", " ")
    # time
    base = (frame or {}).get("time") or {}
    a, b = rag.parse_time(re.sub(r"(\d{4})s\b", r"\1", low), today)
    if m := re.search(r"\b(the )?(year before|previous year|one year earlier|a year earlier|year earlier)\b", low):
        y = int((base.get("start") or str(today.year))[:4]) - 1
        out["time"] = _year(y)
    elif m := re.search(r"\b(the )?(year after|following year|next year|a year later|one year later)\b", low) if base.get("start") else None:
        out["time"] = _year(int(base["start"][:4]) + 1)
    elif re.search(r"\b(all|any) (years?|dates?|times?)\b|\bat any time\b|\bsince the beginning\b", low):
        out["all_time"] = True
    elif (m := re.search(r"\b(?:ones?|those|these|only|just)( the ones?| those)? (?:from|of) (\d{4})$", low)):         # "the ones from 2023" are those of that year, not all since then
        out["time"] = _year(int(m[2]))
    elif a or b:
        out["time"] = {"start": a, "end": b, "new": bool(re.search(r"\b(new|appeared|started|began|first (seen|appeared))\b", low)) and not (out.get("kind") or {}).get("what") == "new construction"}
    if m:
        rest = rest.replace(m[0], " ")
    rest = re.sub(r"\b(shr[iau]nk\w*|declin\w*|getting|smaller|losing|less)\b", " ", rest) if out["form"] == "by_year" else rest
    rest = re.sub(r"\b\d[\d-]*\b", " ", rest)
    if re.search(r"\b(last|past|previous|recent)\s+(\w+)\s+(years|months|days)\b", low):
        rest = re.sub(r"\b(one|two|three|four|five|six|seven|eight|nine|ten|days|months|years)\b", " ", rest)
    # place
    if r := _region(low):
        out["place"], rest = {"where": "named", "name": r["name"], "known": True}, rest.replace(r["said"], " ")
    elif (pt := rag.parse_point(text)):
        km = rag.parse_radius(text) or questions.NEAR_KM
        out["place"] = {"where": "point", "point": list(pt), "km": km, "name": f"{km:g} km around {pt[1]:.4f}, {pt[0]:.4f}"}
        rest = re.sub(r"\b(km|kilomet\w+|m|within|radius)\b|[\d.,]+", " ", rest)
    elif _HERE.search(low):
        out["place"] = {"where": "selected"}
    elif _WORLD.search(low):
        out["place"] = {"where": "world"}
    elif g := gazetteer.find_in_text(re.sub(r"^\W*\w+", lambda m: m[0].lower() if m[0].lower() in _FILLER else m[0], text)):
        if g["kind"] != "coordinates":
            out["place"], rest = {"where": "named", "name": g["label"], "known": False}, rest.replace(g["name"].lower(), " ")
    out["left"] = [w for w in re.findall(r"[^\W\d_]{2,}", rest) if w not in _FILLER]
    if not out.get("place") and out["left"] and len(out["left"]) <= 3 and _LEAD.search(low):       # "and nagpur?" in small letters
        name = " ".join(out["left"])
        p = next((p for p in gazetteer.search(name, 1, online=False)["items"] if p["name"].lower() == name), None)
        if p:
            out["place"], out["left"] = {"where": "named", "name": p["label"], "known": False}, []
    return out


def _year(y: int) -> dict:
    return {"start": f"{y}-01-01", "end": f"{y}-12-31", "new": False}


def _when(t: dict | None) -> str:
    if not t or not (t.get("start") or t.get("end")):
        return ""
    a, b = t.get("start"), t.get("end")
    full = bool(a and b and a[5:] == "01-01" and b[5:] == "12-31")
    return f" in {a[:4]}" if full and a[:4] == b[:4] else f" from {a[:4]} to {b[:4]}" if full else f" between {questions._day(a)} and {questions._day(b)}" if a and b else f" since {a[:4] if a[5:] == '01-01' else questions._day(a)}" if a else f" until {b[:4] if b[5:] == '12-31' else questions._day(b)}"


def told(f: dict, here: str | None) -> str:
    """The frame as words, for the line "Understood as"."""
    what = (f.get("kind") or {}).get("what") or "changes"
    if f.get("review"):
        what = f"{what}, {REVIEW[f['review']]}"
    place = f.get("place") or {"where": "world"}
    where = f" in {place['name']}" if place.get("name") and place["where"] == "named" else f" {place['name']}" if place.get("name") else f" in {here}" if place["where"] == "selected" and here else " here" if place["where"] == "selected" else " in all scanned areas"
    lead = {"count": "Number of ", "ha": "Hectares of ", "largest": "Largest ", "recent": "Latest ", "first": "First ", "by_year": "Per year: ", "by_kind": "Per kind: ", "by_area": "Per area: ", "overview": "What matters: "}.get(f["form"], "")
    s = f"{lead}{'new ' if (f.get('time') or {}).get('new') else ''}{what}{where}{_when(f.get('time'))}"
    return s[:1].upper() + s[1:]


def steps_of(f: dict, today: date | None = None) -> list[dict]:
    """The tool that answers the frame. Numbers are always counted by the database."""
    place, kind, t = f.get("place") or {"where": "world"}, f.get("kind") or {}, f.get("time") or {}
    where = {"where": place["where"]} | ({"place": place["name"]} if place["where"] == "named" else {}) | ({"point": place["point"], "km": place["km"]} if place["where"] == "point" else {})
    year = lambda d: int(d[:4]) if d else None
    a, b = year(t.get("start")), year(t.get("end")) or (today or date.today()).year if t.get("start") else year(t.get("end"))
    base = {k: v for k, v in {**where, "from": a, "to": b}.items() if v is not None}
    if f["form"] == "overview" and not kind and not f.get("review"):
        return [{"tool": "overview", **base}]
    if f["form"] in ("overview", "list", "largest", "recent", "first"):
        s = {"tool": "show_changes", **base, "sort": {"largest": "largest", "recent": "newest", "first": "first"}.get(f["form"])}
        s |= {"kinds": kind.get("families"), "categories": kind.get("categories"), "review": f.get("review"), "what": kind.get("what"), "grade": kind.get("grade"), "new": t.get("new") or None}
        return [{k: v for k, v in s.items() if v}]
    return [{"tool": "count", **where, "form": f["form"], "start": t.get("start"), "end": t.get("end"), "new": bool(t.get("new")), "kinds": kind.get("families"), "categories": kind.get("categories"), "what": kind.get("what") or "changes", "review": f.get("review"), **({"grade": kind["grade"]} if kind.get("grade") else {})}]


def suggest(f: dict, here: str | None = None) -> list[str]:
    """Next questions that can be answered from the same frame."""
    kind = f.get("kind")
    only = [] if kind else ["Show me only the buildings"]
    return {"overview": ["Show me only the buildings", "How many changes are there per year?", "Which one is the largest?"], "list": ["Which one is the largest?", "How many hectares do they cover?", "How many are there per year?"], "largest": ["Tell me about the first one", "Show me the latest", "How many are there?"],
            "recent": ["Which one is the largest?", "How many are there per year?"], "first": ["How many are there per year?", "Show me the latest"], "count": ["Show them", "How many hectares do they cover?", "How many per year?"],
            "ha": ["Show them", "How many per year?"], "by_year": ["Show the latest", "Which one is the largest?"], "by_kind": ["Which one is the largest?", "How many per year?"], "by_area": ["How many per year?", "Show the largest"]}[f["form"]][:3 - len(only) if f["form"] in ("count", "ha") else 3] + (only if f["form"] in ("count", "ha") else [])


# ------------------------------------------------------------------------------------------------------------ the decision

def route(text: str, ctx: dict, *, here: str | None, event: bool, today: date | None = None) -> Route | None:
    """`here`: name of the chosen area or of the town on the map. `event`: one change is open. `ctx` holds the frame and the changes shown last."""
    low, frame = tidy(text), ctx.get("frame")
    if not low:
        return None
    if got := outside(text):
        if got[0] != "topic" or not _documents(text):        # a document that somebody added may know about prices or schools
            return Route("outside", say=got[1])
    ids = _ID.findall(text)
    if len(ids) == 1:
        return Route("event", event_id=ids[0].upper(), asked=about_event(low) or "what")
    shown, k = ctx.get("events") or [], nth(low)
    if k is not None and shown and -1 <= k < len(shown):
        a = about_event(re.sub(r"\b(the )?(" + "|".join(_NTH) + r")( one| change| place)?\b", "this", low)) or "what"
        return Route("event", event_id=shown[k], asked=a)
    if k is not None and shown:
        return Route("clarify", say=f"The last list had {len(shown)} changes. Which of them do you mean?")
    if re.search(r"^(please )?(tell|alert|inform|notify|warn|message|let) (me|us)( know)? (when|whenever|if|as soon as|about (new|every|any))\b", low) and not re.search(r"\bhow many\b", low):
        place = p0 if (p0 := parts(text, None, today).get("place")) and p0["where"] != "world" else _default(here)
        if place["where"] == "world":
            return Route("clarify", say="Which place should I watch? Choose it on the map, or write its name.")
        days = 1 if re.search(r"\b(daily|every day)\b", low) else 30 if re.search(r"\bmonth", low) else 7
        return Route("data", steps=[{**{k: v for k, v in steps_of({"form": "list", "place": place}, today)[0].items() if k not in ("tool", "sort")}, "tool": "monitor", "every_days": days}], understood=f"Watch {place.get('name') or 'this area'}")
    if note := method(text):
        if not (event and re.search(r"\b(this|it)\b", low) and note in ("confidence", "accuracy")):
            return Route("method", asked=note)
    a = about_event(low)
    p = parts(text, frame, today)
    own_place = p.get("place") and p["place"]["where"] != "selected"
    if event and a and not own_place and not _PLURAL.search(low) and (_THIS.search(low) or len(low.split()) <= 7 and not p.get("kind")):
        return Route("event", event_id=ctx["event_id"], asked=a)
    picked = ctx.get("last_event")      # the change that was talked about last, while none is open on the map
    if not event and picked and a and a not in ("what", "course") and not own_place and not p.get("kind") and not _PLURAL.search(low) and re.search(r"\b(this|it|that)\b|^why\b", low):
        return Route("event", event_id=picked, asked=a)
    if not event and not (here or frame) and re.search(r"\bhow (sure|certain|confident)\b.*\b(this|it|that)\b", low):
        return Route("clarify", say="Which change do you mean? Open one on the map or in the list of changes, or write its number, and ask again.")
    if not event and picked and ctx.get("just") == "event" and a and not own_place and not p.get("kind") and not p.get("time") and len(low.split()) <= 7 and not _PLURAL.search(low):       # the last answer was about one change, and "What should I do next?" goes on with it
        return Route("event", event_id=picked, asked=a)
    if re.search(r"\bhow (sure|certain|reliable|confident) (are you|is (this|that|it)|are (these|they))\b|\bcan i trust (this|these|it|them)\b", low) and not event and (here or frame):
        return Route("method", asked="confidence")
    if not event and not own_place and re.search(r"\b(this|that) (one|change|building|event)\b|\b(is|was) (this|it|that) (real|true|new|a )", low):
        return Route("clarify", say="Which change do you mean? Open one on the map or in the list of changes, or write its number, and ask again.")
    if a == "cause" and (p.get("kind") or event) and re.search(r"\b(who|whom|whose|illegal\w*|legal\w*|permi\w+|owner\w*|owns?)\b", low):
        f = {"form": "list", "kind": p.get("kind"), "place": p.get("place") or _default(here), "time": p.get("time"), "review": None}
        return Route("data", steps=[{"tool": "cause", **{k: v for k, v in steps_of(f, today)[0].items() if k != "tool"}}], frame=f, understood=told(f, here), suggest=suggest(f))
    if re.search(r"\b(will|predict\w*|forecast\w*|future|next (\w+ )?years?|by 20[2-4]\d)\b", low) and re.search(r"\b(grow\w*|built|build\w*|urban\w*|develop\w*|expan\w*|construction|sprawl|hous\w+)\b", low) and not event:
        place = p.get("place") or _default(here)
        if place["where"] in ("named", "selected", "point") and not [w for w in p["left"] if w not in ("will", "predict", "prediction", "forecast", "future", "grow", "growth", "much", "urban", "area")]:
            [s] = steps_of({"form": "list", "place": place, "kind": None, "time": None}, today)
            years = [int(y) - (today or date.today()).year for y in re.findall(r"\b(20[2-4]\d)\b", low)] or [int(n) for n in re.findall(r"\b(\d{1,2}) years?\b", low)] or [5]
            return Route("data", steps=[{**s, "tool": "predict", "years_ahead": max(1, min(10, years[0]))}], understood=f"Forecast of built-up land{' in ' + place['name'] if place.get('name') else ' here'}")
    return _data(text, low, p, frame, here, today)


def _default(here: str | None) -> dict:
    return {"where": "selected"} if here else {"where": "world"}


def _documents(text: str) -> bool:
    try:
        return bool(rag.retrieve(text, 1, mode="keyword", understand_question=False, kinds=["document"])["items"])
    except Exception:
        return False


_CHANGE = re.compile(r"\b(changes?|changed|events?|detections?|appear\w*|disappear\w*|lost|gained|new|happened|happening|built|cleared|insights?|summar\w+|overview)\b")
_OTHER_TOOL = re.compile(r"\b(reports?|pdf|predict\w*|forecast\w*|future|next \d+ years?|monitor|watch|alerts?|notify|investigat\w+|scan|analy[sz]e|re-?analy\w+|compare|compared|versus|vs|than|pictures?|photos?|images?|similar|like this|status|running|ready|progress|within|radius|rank|fast\w*|trend|increasing|decreasing|most|surest|permanent\w*|seasonal|persist\w*|recover\w*|larger|bigger|smaller|at least|more than|because|why|should|could|would)\b")


def _data(text: str, low: str, p: dict, frame: dict | None, here: str | None, today: date | None) -> Route | None:
    form, about = p["form"], bool(p.get("kind") or _CHANGE.search(low) or (p["form"] == "overview" and p.get("place") and re.search(r"\b(update|report|briefing) (on|about|for)\b", low)))
    place = p.get("place")
    if _OTHER_TOOL.search(re.sub(r"\bmost recent(ly)?\b", "", low)):
        return None
    if p["left"]:       # words that nothing explains: not understood completely, unless they are the name of a place that nobody knows
        m = re.search(r"\b(?:in|of|at|near|around|for)\s+((?:[A-Z][\w’'-]+\s?){1,3})[?.!]*$", text.strip())
        if about and form and not place and m and {w.lower() for w in re.findall(r"[^\W\d_]{2,}", m[1])} == set(p["left"]) and not gazetteer.search(m[1].strip(), 1, online=False)["items"]:
            return Route("clarify", say=f"I do not know a place called “{m[1].strip()}”. Check the spelling, search it above the map, or draw the area there.")
        return None
    new = {k: p[k] for k in ("kind", "time", "review") if p.get(k)}
    lead, pronoun = bool(_LEAD.search(low)), bool(_PRONOUN.search(low))
    whole = about and form and (place or not (lead or pronoun)) and not (lead and re.match(r"^(and|what about|how about|same|only|just|(show|give)( me)? (only|just))\b", low))
    if frame and not whole and (new or place or form or p.get("all_kinds") or p.get("all_time")):
        if not (lead or pronoun or len(low.split()) <= 6):
            return None
        f = {**frame, **new}
        if place:
            f["place"] = place
        if p.get("all_kinds"):
            f["kind"] = None
        if p.get("all_time"):
            f["time"] = None
        said = form if form and not (form == "list" and re.match(r"^(show|give)( me)? (only|just)\b|^only\b", low) and frame["form"] not in ("overview", "count", "ha", "by_year", "by_kind")) else None
        f["form"] = said or ("list" if frame["form"] == "overview" and (new.get("kind") or new.get("review")) else frame["form"])
        if f["form"] == "ha" and re.search(r"\bhow (large|big) is\b", low):
            return None
        return Route("follow_up", steps=steps_of(f, today), frame=f, understood=told(f, here), suggest=suggest(f))
    if not about or not form:
        return None
    if place and place["where"] == "selected" and not here:
        names = [r["name"] for r in analytics.regions() if r["events"]][:3]
        return Route("clarify", say="Which place do you mean? Choose an area on the map, or name one" + (f", for example {_or(names)}." if names else "."), suggest=[f"What changed in {n}?" for n in names])
    if place is None:       # "How many building changes are there?" after a question about Jammu means Jammu
        place = frame["place"] if frame and frame.get("place") and not re.search(r"\b(stored|in total|all)\b", low) else _default(here)
    f = {"form": form, "kind": p.get("kind"), "place": place, "time": p.get("time"), "review": p.get("review")}
    return Route("data", steps=steps_of(f, today), frame=f, understood=told(f, here), suggest=suggest(f))


def _or(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def remember(step: dict) -> dict | None:
    """The frame of a step that the planner chose, so that the next request can go on from it."""
    form = {"show_changes": {"largest": "largest", "newest": "recent", "first": "first"}.get(step.get("sort") or "", "list"), "overview": "overview"}.get(step["tool"])
    if not form:
        return None
    place = {"where": "named", "name": step["place"], "known": False} if step.get("where") == "named" else {"where": "point", "point": step["point"], "km": step["km"], "name": f"{step['km']:g} km around {step['point'][1]:.4f}, {step['point'][0]:.4f}"} if step.get("where") == "point" else {"where": step.get("where") or "world"}
    kinds = step.get("kinds") or []
    t = {"start": f"{step['from']}-01-01" if step.get("from") else None, "end": f"{step['to']}-12-31" if step.get("to") else None, "new": False}
    return {"form": form, "kind": {"what": " and ".join(k for k in kinds) + " changes", "families": kinds} if kinds else None, "place": place, "time": t if t["start"] or t["end"] else None, "review": None}


def domain(text: str) -> bool:
    """Whether a sentence has anything to do with changes on the ground. Anything else is refused instead of answered from records that share a word with it."""
    from . import smalltalk

    low = tidy(text)
    words = set(re.findall(r"[^\W\d_]{3,}", low))
    return bool(words & _DOMAIN or _region(low) or _ID.search(text) or any(re.search(rf"\b(?:{p})\b", low) for p, *_ in _KINDS) or any(re.search(p, low) for p, _ in _TERMS) or words & (smalltalk._PLAIN - _FILLER - _WEAK))


_WEAK = set("here there area place view site make create write run start get past future day week month again whole rest weekly daily monthly next key points main findings different interesting important".split())
_DOMAIN = set("""geopulse satellite satellites sentinel imagery image images picture pictures change changes changed detection detections evidence event events region regions scan scanned analysis analyses project projects map maps land ground urban growth grow development expansion sprawl
 hectare hectares km area areas place places city town village district forest crops harvest season drought burn fire mining quarry cleared encroachment coast shoreline erosion here located anomaly anomalies trend hotspot hotspots verify verified review buyer buyers plot plots planner""".split())
