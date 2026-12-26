"""How often the assistant turns a sentence into the right steps.   usage: exp_copilot.py dev|test [out.json]
The `test` sentences were written before the planner was first run and were not used to change it."""

import json, sys, time
from datetime import date

import paths  # noqa: F401
from terramind import planner

T = date(2026, 12, 24)
A, E = {"area": "Hinjawadi"}, {"area": "Hinjawadi", "event": "New construction, 8.9 ha"}
# sentence, context, tools, checks on the first step
DEV = [
    (
        "Show building changes in Jammu since 2020",
        {},
        ["show_changes"],
        {"place": "Jammu", "kinds": ["building"], "from": 2020},
    ),
    ("Find areas experiencing rapid urban expansion", {}, ["rank_places"], {"kinds": ["building"], "where": "world"}),
    ("Investigate vegetation loss", A, ["investigate"], {"where": "selected"}),
    ("Compare this region across five years", A, ["compare_years"], {"from": 2021, "to": 2026}),
    ("Find similar historical events", E, ["similar_events"], {}),
    ("Show future urban expansion predictions", A, ["predict"], {}),
    ("Monitor this region every month", A, ["monitor"], {"every_days": 30}),
    ("Generate a report", A, ["report"], {"where": "selected"}),
    ("Investigate urban expansion here", A, ["investigate"], {"where": "selected"}),
    ("Which areas changed most?", A, ["rank_places"], {}),
    ("Compare them with 2022", A, ["compare_years"], {"from": 2022, "to": 2026}),
    ("What does NDVI mean?", {}, ["answer"], {}),
    ("Show water changes in Udaipur", {}, ["show_changes"], {"place": "Udaipur", "kinds": ["water"]}),
    ("Show me before and after pictures", E, ["show_pictures"], {}),
    ("Is my analysis finished?", A, ["status"], {}),
    ("Show changes within 5 km of 18.65, 73.77", {}, ["show_changes"], {"where": "point", "km": 5.0}),
]
TEST = [
    (
        "What new construction happened in Pune between 2021 and 2024?",
        {},
        ["show_changes"],
        {"place": "Pune", "kinds": ["building"], "from": 2021, "to": 2024},
    ),
    (
        "Any deforestation around Manaus since 2019?",
        {},
        ["show_changes"],
        {"place": "Manaus", "kinds": ["vegetation"], "from": 2019},
    ),
    ("list the biggest changes here", A, ["show_changes"], {"sort": "largest", "where": "selected"}),
    (
        "where did vegetation disappear first in this area",
        A,
        ["show_changes"],
        {"kinds": ["vegetation"], "sort": "first"},
    ),
    ("latest changes in Navi Mumbai please", {}, ["show_changes"], {"place": "Navi Mumbai", "sort": "newest"}),
    ("Did the lake in Bhopal shrink?", {}, ["show_changes"], {"place": "Bhopal", "kinds": ["water"]}),
    ("Show radar changes from 2023", A, ["show_changes"], {"kinds": ["radar"], "from": 2023}),
    (
        "changes within 3 km of 32.73, 74.87 since 2021",
        {},
        ["show_changes"],
        {"where": "point", "km": 3.0, "from": 2021},
    ),
    ("Which part of this region is growing fastest?", A, ["rank_places"], {}),
    ("Rank the areas by lost vegetation", {}, ["rank_places"], {"kinds": ["vegetation"]}),
    ("where is most construction going on", A, ["rank_places"], {"kinds": ["building"]}),
    ("Compare 2020 and 2025", A, ["compare_years"], {"from": 2020, "to": 2025}),
    ("How does this year compare with 2021?", A, ["compare_years"], {"from": 2021, "to": 2026}),
    (
        "compare vegetation in Nashik over the last 4 years",
        {},
        ["compare_years"],
        {"place": "Nashik", "from": 2022, "to": 2026},
    ),
    (
        "Let me see satellite images of Dubai from 2018 and 2026",
        {},
        ["show_pictures"],
        {"place": "Dubai", "from": 2018, "to": 2026},
    ),
    ("show how this place looked before", E, ["show_pictures"], {}),
    ("Are there other events like this one?", E, ["similar_events"], {}),
    ("has something comparable happened elsewhere", E, ["similar_events"], {}),
    ("How will the city look in 2030?", A, ["predict"], {"years_ahead": 4}),
    ("Predict urban growth of Indore for 3 years", {}, ["predict"], {"place": "Indore", "years_ahead": 3}),
    ("where will new buildings appear next", A, ["predict"], {}),
    ("Keep an eye on this area and tell me every week", A, ["monitor"], {"every_days": 7}),
    ("Check Srinagar daily for new construction", {}, ["monitor"], {"place": "Srinagar", "every_days": 1}),
    ("send me an alert when something changes here", A, ["monitor"], {}),
    ("Watch this site every 10 days", A, ["monitor"], {"every_days": 10}),
    ("Investigate this change", E, ["investigate"], {"where": "selected"}),
    ("find out why this happened and what belongs to it", E, ["investigate"], {}),
    ("I need a PDF about Hinjawadi", {}, ["report"], {"place": "Hinjawadi"}),
    ("make a document with all results for my professor", A, ["report"], {}),
    ("Run a new analysis of this area since 2018", A, ["analyse"], {"from": 2018}),
    ("Scan Aurangabad for changes since 2022", {}, ["analyse"], {"place": "Aurangabad", "from": 2022}),
    ("what is the priority score", {}, ["answer"], {}),
    ("How accurate is the neural network?", {}, ["answer"], {}),
    ("why can radar see through clouds?", {}, ["answer"], {}),
    ("what are you working on right now", A, ["status"], {}),
    (
        "Show construction in Nagpur since 2021 and predict its growth",
        {},
        ["show_changes", "predict"],
        {"place": "Nagpur", "from": 2021},
    ),
    ("Compare 2019 with 2024 and give me a report", A, ["compare_years", "report"], {"from": 2019, "to": 2024}),
    ("find similar changes and monitor this area monthly", E, ["similar_events", "monitor"], {}),
    ("forest loss in Assam", {}, ["show_changes"], {"place": "Assam", "kinds": ["vegetation"]}),
    (
        "new roads and buildings near Leh after 2022",
        {},
        ["show_changes"],
        {"place": "Leh", "kinds": ["building"], "from": 2022},
    ),
]
# Second unseen set: written after the corrections that the first one led to, and run once.
TEST2 = [
    (
        "Which buildings were added in Lucknow after 2021?",
        {},
        ["show_changes"],
        {"place": "Lucknow", "kinds": ["building"], "from": 2021},
    ),
    ("newest changes on this map", A, ["show_changes"], {"sort": "newest"}),
    (
        "Has the river near Guwahati changed since 2020?",
        {},
        ["show_changes"],
        {"place": "Guwahati", "kinds": ["water"], "from": 2020},
    ),
    ("Show the earliest vegetation loss here", A, ["show_changes"], {"kinds": ["vegetation"], "sort": "first"}),
    (
        "Where are farms being turned into houses in Ludhiana?",
        {},
        ["show_changes"],
        {"place": "Ludhiana", "kinds": ["building", "vegetation"]},
    ),
    ("What happened in Kochi during 2023?", {}, ["show_changes"], {"place": "Kochi", "from": 2023, "to": 2023}),
    ("changes in a radius of 8 km around Shimla", {}, ["show_changes"], {"place": "Shimla", "km": 8.0}),
    ("Which district of this area lost the most trees?", A, ["rank_places"], {"kinds": ["vegetation"]}),
    ("Top places for new construction", {}, ["rank_places"], {"kinds": ["building"]}),
    ("Which region develops the quickest?", {}, ["rank_places"], {}),
    ("was there more change in 2024 than in 2020?", A, ["compare_years"], {"from": 2020, "to": 2024}),
    ("Compare Surat between 2019 and 2026", {}, ["compare_years"], {"place": "Surat", "from": 2019, "to": 2026}),
    ("difference between now and three years ago", A, ["compare_years"], {"from": 2023, "to": 2026}),
    ("Satellite image of Kargil in 2019", {}, ["show_pictures"], {"place": "Kargil", "from": 2019}),
    ("I want to see what this looked like from above", E, ["show_pictures"], {}),
    ("Do we know other cases like this?", E, ["similar_events"], {}),
    ("What will Bengaluru look like in 2031?", {}, ["predict"], {"place": "Bengaluru", "years_ahead": 5}),
    ("Forecast the expansion of this town", A, ["predict"], {}),
    ("Tell me every 2 weeks if something is built here", A, ["monitor"], {"every_days": 14}),
    ("Start watching Dal Lake each month", {}, ["monitor"], {"place": "Dal Lake", "every_days": 30}),
    ("Look deeper into this one and explain the reasons", E, ["investigate"], {}),
    ("Do a full investigation of vegetation loss in Ranchi", {}, ["investigate"], {"place": "Ranchi"}),
    ("Export the results as PDF", A, ["report"], {}),
    (
        "Please prepare a report about building activity in Patna since 2020",
        {},
        ["report"],
        {"place": "Patna", "kinds": ["building"], "from": 2020},
    ),
    ("Analyse this area again", A, ["analyse"], {}),
    ("What is a change event?", {}, ["answer"], {}),
    ("Can clouds cause mistakes?", {}, ["answer"], {}),
    ("Is the report ready?", A, ["status"], {}),
    (
        "Show changes in Mysuru since 2022 and then make a report",
        {},
        ["show_changes", "report"],
        {"place": "Mysuru", "from": 2022},
    ),
    (
        "Compare 2021 with 2025 and predict the next 5 years",
        A,
        ["compare_years", "predict"],
        {"from": 2021, "to": 2025},
    ),
]
if __name__ == "__main__":
    rows, tools, fields, nf = [], 0, 0, 0
    for q, ctx, want, checks in {"test": TEST, "test2": TEST2}.get(sys.argv[1], DEV):
        t = time.time()
        p = planner.plan(q, today=T, **ctx)
        s = round(time.time() - t, 1)
        got = [x["tool"] for x in p["steps"]]
        ok = got == want
        bad = {k: p["steps"][0].get(k) for k, v in checks.items() if p["steps"][0].get(k) != v}
        tools += ok
        nf += len(checks)
        fields += len(checks) - len(bad)
        rows.append({"q": q, "got": p["steps"], "want": want, "tools_right": ok, "wrong_fields": bad, "seconds": s})
        print(
            "ok " if ok and not bad else "BAD",
            s,
            q,
            "" if ok and not bad else f"-> {p['steps']}  want {want} {checks}",
            flush=True,
        )
    n = len(rows)
    sec = sorted(r["seconds"] for r in rows)
    out = {
        "set": sys.argv[1],
        "n": n,
        "steps_right": tools / n,
        "fields_right": fields / nf,
        "fields": nf,
        "all_right": sum(r["tools_right"] and not r["wrong_fields"] for r in rows) / n,
        "median_seconds": sec[n // 2],
        "slowest_seconds": sec[-1],
        "rows": rows,
    }
    print({k: v for k, v in out.items() if k != "rows"})
    if len(sys.argv) > 2:
        json.dump(out, open(sys.argv[2], "w"), indent=1)
