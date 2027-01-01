"""Short messages that need no satellite record and no language model: greetings, thanks, "what can you do", and orders with one clear meaning.

The language model of a small server needs up to a minute to read a sentence. These rules only answer when nothing else can be meant; everything else goes on to the planner."""
from __future__ import annotations

from datetime import date
from difflib import get_close_matches
import re

from . import planner

_NAMES = r"(?: (?:there|geopulse|geo ?pulse|assistant|bot|friend|bro|sir|everyone|all|buddy|dear))*"
_HI = rf"(?:h+i+|he+y+|hel+o+|hola|namast[ea]\w*|namaskar|salaam|salam|as+alam\w*(?: o? ?alaikum)?|adaab|sat sri akal|yo|good (?:morning|afternoon|evening|day)|greetings){_NAMES}"
_HOW = r"(?:and )?(?:how (?:are|r|is) (?:you|u|ur|your|yu|things|it going|everything|your day|ur day)(?: doing| going| today| all)*|how do you do|how(?:'?s| is) (?:it going|life|everything|things|your day)|(?:what'?s|whats|wats|wat'?s|sup|wassup) ?(?:up)?|are you (?:ok|okay|fine|good|well)|kaise ho|kya haal(?: hai)?|aap kaise (?:ho|hain|hai))(?: bro| sir| friend| geopulse)?"
_THANKS = r"(?:ok(?:ay)? )?(?:(?:many )?thank(?:s| you| u)\w*(?: (?:so much|very much|a lot|you|geopulse|bro|sir))*|thx|ty|shukriya|dhanyavaad|dhanyawad)"
_BYE = r"(?:good ?bye|bye+(?: bye)?|see (?:you|u|ya)(?: later| soon)?|good ?night|cya)(?: geopulse)?"
_OK = r"(?:ok(?:ay)?|k|cool|nice|great|good|perfect|wow|awesome|super|very good|well done|good job|yes|no|hmm+|lol|haha+|test(?:ing)?)"
_WHO = r"(?:who|what) (?:are|r|is) (?:you|u|this|geopulse)|what(?:'s| is) your name|are you (?:a |an )?(?:bot|robot|human|ai|real)(?: person)?|introduce yourself"
_HELP = r"help(?: me)?(?: please)?|(?:how|what) (?:can|do|could|should) (?:you|u|i|we) (?:do|help|ask|use)(?: me| you| this| it| geopulse| here| with this| for me)*|(?:how|what) (?:can|do) (?:you|u) (?:help|do)\b.{0,12}|how (?:does|do) (?:this|it|geopulse|the app|you|u) work|what (?:is|are) (?:this|these) (?:for|app|site|website)|(?:show|give) me (?:some )?(?:examples?|ideas)|how to use(?: this| it| geopulse)?"

CAN = "I can show what changed in an area, rank the places that changed most, compare two years, show pictures from before and after, predict growth, watch a place for you, or write a report."


def _tidy(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w' ]+", " ", text.lower().replace("’", "'"))).strip()


def reply(text: str, here: str | None = None) -> str | None:
    """The answer to small talk, or None. `here` is the place on the map, such as "in Jammu", so that the next step can be named."""
    low = _tidy(text)
    offer = f"Do you want to know what changed {here}?" if here else "Search a place above the map, or ask me what changed in a city."
    full = lambda p: re.fullmatch(p, low)
    if full(rf"(?:{_HI} ?)?{_HOW}(?: {_HI})?"):
        return f"I am fine, thank you. {offer}"
    if full(_HI):
        return f"Hello! {offer}"
    if full(_THANKS):
        return "You are welcome."
    if full(_BYE):
        return "Goodbye! Your work in progress goes on without you."
    if full(rf"(?:{_HI} )?(?:{_WHO})"):
        return f"I am the assistant of GeoPulse, a program that finds changes on the ground in satellite images. {CAN}"
    if full(rf"(?:{_HI} )?(?:{_HELP})"):
        return f"{CAN} Try “What changed {here or 'here'}?” or “Show new buildings {here or 'here'} since 2022”."
    if re.search(r"bye|good ?night|see (you|ya|u)|cya", low) and full(rf"(?:(?:{_OK}|{_THANKS}|{_BYE})(?: and | )?)+"):
        return "Goodbye! Your work in progress goes on without you."
    if re.search(r"thank|thx", low) and full(rf"(?:(?:{_OK}|{_THANKS})(?: and | )?)+"):
        return "You are welcome."
    if full(_OK):
        return f"All right. {offer}"
    return None


# Words of a request that has one clear meaning. Anything that is not here, a place name for example, makes the sentence a case for the planner.
_ORDERS = {
    "overview": r"\b(what(?:'s| has| have| is|s)? (?:changed|new|happened|happening|different)|what (?:are the )?(?:changes|insights)|insights?|summar\w+|overview|tell me about|what (?:is )?important|anything (?:new|important|interesting)|main changes|key (?:changes|findings|points))\b",
    "report": r"\b(reports?|pdf)\b", "predict": r"\b(predict\w*|forecast\w*|future|next \d+ years?)\b", "monitor": r"\b(monitor|watch|keep an eye|alerts?|notify)\b",
    "investigate": r"\binvestigat\w+\b", "status": r"\b(what is running|status|is it (?:done|ready|finished)|progress)\b", "analyse": r"\b(scan|analy[sz]e)\b",
    "rank_places": r"\b(which|what) (?:parts?|areas?|places?|side)\b.*\bmost\b", "show_pictures": r"\b(pictures?|photos?|images?)\b", "compare_years": r"\bcompare\b",
}
_PLAIN = set("""a an the this that it them these those here there area region place part parts places areas city town map view site change changes changed is are was were be of in on at for to from since until between and with me my i you we us
 can could would please show give make create write do run start tell want need get see now new all any some about what which where whats has have did happened happening different important interesting insight insights summary summarize summarise overview main key findings points
 report pdf predict prediction forecast growth urban future next last past year years monitor watch keep an eye alert alerts notify regularly every day week month daily weekly monthly check investigate status running done ready finished progress scan analyse analyze again whole entire rest most least
 picture pictures photo photos image images before after satellite compare building buildings construction houses house vegetation trees forest green crops water lake river flood radar selected chosen current anything around nearby it's what's recent recently latest depth deep deeply detail closely thoroughly""".split())


def steps(text: str, *, selected: bool, view: bool, today: date | None = None) -> list[dict] | None:
    """Steps of an order that the rules understand completely. `selected`: an area or a change is chosen. `view`: the map shows one town or less."""
    low = _tidy(text)
    text = re.sub(r"(?i)\b(cit(y|ies)|towns?)\b", "area", text)       # "the whole city" is no question about buildings
    words = [w for w in low.split() if not w.isdigit()]
    if not (selected or view) or not words or len(words) > 12:
        return None
    for w in {w for w in words if w not in _PLAIN}:         # a slip of the finger is no new word
        meant = get_close_matches(w, _PLAIN, 1, 0.7 if any(sorted(w) == sorted(x) for x in _PLAIN) else 0.86)
        if not meant:
            return None
        low = re.sub(rf"\b{re.escape(w)}\b", meant[0], low)
    hits = [t for t, p in _ORDERS.items() if re.search(p, low)]
    if hits == ["overview", "report"] or hits == ["overview", "predict"]:
        hits = hits[1:]
    if len(hits) != 1:
        return None
    t = hits[0]
    if t == "status":
        return [{"tool": t, "where": "world"}]
    if t == "overview":
        [s] = planner.check([{"tool": "show_changes", "where": "selected"}], text, selected=True, today=today or date.today())
        return [s | {"tool": t}]
    return planner.check([{"tool": t, "where": "selected"}], text, selected=True, today=today or date.today())


def unclear(text: str) -> bool:
    """A few words that name nothing GeoPulse knows about and ask nothing. An answer from the records would be a random one."""
    low = _tidy(text)
    words = low.split()
    if len(words) > 6 or re.search(r"\d", low) or re.match(r"(what|why|how|who|when|where|which|is|are|was|were|does|do|did|can|could|will|should)\b", low):
        return False
    return not any(w in _PLAIN - _EMPTY or get_close_matches(w, _PLAIN - _EMPTY, 1, 0.86) for w in words)


_EMPTY = set("a an the this that it them these those here there is are was were be of in on at for to from and with me my i you we us can could would please do get now all any some about has have did".split())
