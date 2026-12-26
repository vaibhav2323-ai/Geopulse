"""docs/research/PLATFORM_RESULTS.md and the result tables (CSV) from the saved result files.   usage: make_results.py <runs folder> <docs folder>
Every number comes from a file in the runs folder; the sentences that judge them were written by hand after reading the numbers."""

import csv, json, sys
from pathlib import Path

import numpy as np

R, DOCS = Path(sys.argv[1]), Path(sys.argv[2])
T = DOCS / "tables"
T.mkdir(parents=True, exist_ok=True)
load = lambda p: json.load(open(R / p))
out: list[str] = []
P = lambda *s: out.extend([*s, ""])
REG = {
    "akurdi": "Akurdi / Pimpri",
    "navi_mumbai": "Navi Mumbai",
    "thane_creek": "Thane Creek",
    "manhattan": "Manhattan",
}


def table(name: str, head: list[str], rows: list[list], fmt="{:.3f}"):
    f = lambda v: fmt.format(v) if isinstance(v, float) else f"{v:,}" if isinstance(v, int) else str(v)
    with open(T / f"{name}.csv", "w", newline="") as h:
        w = csv.writer(h)
        w.writerow(head)
        w.writerows(rows)
    P(
        "| "
        + " | ".join(head)
        + " |\n|"
        + "---|" * len(head)
        + "\n"
        + "\n".join("| " + " | ".join(f(v) for v in r) + " |" for r in rows),
        f"<sub>Table file: `tables/{name}.csv`</sub>",
    )


def exp_a():
    d = load("expA/exp_a.json")
    o = d["tables"]["optical"]
    m = d["meta"]
    P(
        "## Experiment A: does the neural network find new buildings better than the existing method?",
        f"**Data.** SpaceNet 7: building outlines drawn and tracked by people, 60 areas on six continents, 2017 to 2020. Input images are {m['images']}. 35 areas for training, 10 for choosing settings, 15 for this test. Areas closer than 250 km are always in the same part. The test has {o['pixels']:,} pixels of 10 m, of which {o['positive_pixels']:,} are new buildings.",
        '**Method.** Every method sees the same pairs of images and the same pixels. A pixel is a new building when new outlines cover at least 25 % of it. Thresholds marked "tuned" were chosen on the 10 validation areas. The 95 % intervals come from drawing whole areas again 2,000 times.',
    )
    table(
        "A1_detection",
        [
            "Method",
            "Precision",
            "Recall",
            "F1",
            "F1 low",
            "F1 high",
            "IoU",
            "False positive rate",
            "F1 with 1 pixel tolerance",
            "TP",
            "FP",
            "FN",
            "TN",
        ],
        [
            [
                r["title"],
                r["precision"],
                r["recall"],
                r["f1"],
                r["f1_low"],
                r["f1_high"],
                r["iou"],
                r["false_positive_rate"],
                r["f1_1px"],
                r["tp"],
                r["fp"],
                r["fn"],
                r["tn"],
            ]
            for r in o["rows"]
        ],
    )
    P(
        "![F1 of all methods](figures/fig_detection_f1.png)",
        "![Confusion matrices](figures/fig_detection_confusion.png)",
        "![F1 per test area](figures/fig_detection_per_area.png)",
        "![Three test areas](figures/fig_detection_maps.png)",
    )
    s = d["tables"]["radar_subset"]
    P(f"**Radar.** The same test on the {len(s['areas'])} test areas that have matching Sentinel-1 images:")
    table(
        "A2_radar",
        ["Method", "Precision", "Recall", "F1", "F1 low", "F1 high", "IoU"],
        [[r["title"], r["precision"], r["recall"], r["f1"], r["f1_low"], r["f1_high"], r["iou"]] for r in s["rows"]],
    )
    P("![Radar](figures/fig_detection_radar.png)")
    x = o["difference_to_cnn"]["existing_either"]
    y = o["difference_to_cnn"]["pixel_ml"]
    P(
        "**Result.** "
        f"The network finds as many building pixels as the existing index method, with 22 times fewer false alarms. Its F1 is higher by {x['cnn_minus_method_f1']:.3f} (95 % interval {x['low']:.3f} to {x['high']:.3f}), and higher than a simple learned model on single pixels by {y['cnn_minus_method_f1']:.3f} ({y['low']:.3f} to {y['high']:.3f}).",
        '**What is not good.** The network is still far from complete: about 7 of 10 labelled pixels are missed, and about 7 of 10 flagged pixels are not labelled. In one test area it is worse than the index method, and in four it finds very little. Radar added nothing to the network for buildings. The index method was never meant to find buildings only, so many of its "false alarms" are real changes of plants or soil. The labels cannot say how many.',
        f"<sub>Files: `experiments/platform/results/expA/`. Script: `experiments/platform/exp_a_detection.py`. Run {m['run_at']}, {m['hardware']}, code {m['commit'][:7]}.</sub>",
    )


def exp_b():
    d = load("link_test.json")
    v = load("link_val.json")
    keys = [
        ("never link", "Never link"),
        ("iou_last", "Overlap with the last outline"),
        ("nearest_100m", "Nearest event within 100 m"),
        ("v0.6 rules", "Rules of v0.6.0"),
        ("v1.0 confidence", "Link confidence (GeoPulse 1.0)"),
        ("v1.0 + automatic merging 0.998", "Link confidence with automatic merging"),
    ]
    t = d["v1.0 confidence"]["total"]
    P(
        "## Experiment B: are changes linked to the right event?",
        f"**Data.** Changes found by the network in the time series of the 15 test areas ({t['detections']:,} patches). The human outlines have an identity over time, so two patches that touch the same buildings belong together, and patches on different buildings do not. {t['tp'] + t['fn']:,} pairs belong together and {t['fp'] + t['tn']:,} do not. Patches that touch no labelled building cannot be judged.",
        f"**Method.** The model was fitted on {v['fit']['pairs']:,} pairs of the 10 validation areas, and its settings were chosen there. The test areas were used once.",
        "*Wrong links* are pairs in one event that do not belong together. *Missed links* are pairs that belong together but are in two events. *Mixed events* contain more than one building group. *Split buildings* are spread over several events.",
    )
    table(
        "B1_linking",
        [
            "Method",
            "Precision",
            "Recall",
            "F1",
            "F1 low",
            "F1 high",
            "Wrong links",
            "Missed links",
            "Mixed events",
            "Split buildings",
        ],
        [
            [
                n,
                d[k]["total"]["precision"],
                d[k]["total"]["recall"],
                d[k]["total"]["f1"],
                *d[k]["f1_95"],
                d[k]["total"]["fp"],
                d[k]["total"]["fn"],
                d[k]["total"]["merge_rate"],
                d[k]["total"]["split_rate"],
            ]
            for k, n in keys
        ],
    )
    P("![Event linking](figures/fig_linking.png)")
    x = d["v1.0 minus v0.6 F1"]
    c = load("link_test_cases.json")
    a, b = d["v0.6 rules"]["total"], t
    P(
        f"**Result.** Wrong links fell from {a['fp']:,} to {b['fp']:,} and F1 rose from {a['f1']:.3f} to {b['f1']:.3f} (difference {x['difference']:.3f}, 95 % interval {x['low']:.3f} to {x['high']:.3f}).",
        f'**What is not good.** Missed links rose from {a["fn"]:,} to {b["fn"]:,}. The very simple rule "nearest event within 100 m" reaches a slightly higher F1 ({d["nearest_100m"]["total"]["f1"]:.3f}); the intervals overlap, so the test cannot say which is better. GeoPulse keeps its own method because fewer events mix different sites ({100 * b["merge_rate"]:.0f} % against {100 * d["nearest_100m"]["total"]["merge_rate"]:.0f} %) and fewer buildings are split ({100 * b["split_rate"]:.0f} % against {100 * d["nearest_100m"]["total"]["split_rate"]:.0f} %). Automatic merging made F1 lower, so it is switched off and possible merges are shown to the user. The labels are buildings; links between other changes are not measured.',
    )
    ex = []
    for want in (
        ("different building sites", "fixed by the new method"),
        ("same building site", "fixed by the new method"),
        ("same building site", "broken by the new method"),
        ("different building sites", "both wrong"),
        ("same building site", "both wrong"),
    ):
        one = {}
        for q in c:
            if (q["truth"], q["outcome"]) == want:
                one.setdefault(q["area"], q)  # one pair per area, two areas per kind
        ex += list(one.values())[:2]
    P("Representative pairs from the smaller test areas:")
    table(
        "B2_cases",
        ["Area", "Truth", "Outcome", "First patch", "Second patch", "Distance, m"],
        [
            [
                q["area"].split("_")[0],
                q["truth"],
                q["outcome"],
                f"{q['first']['before']} to {q['first']['after']}, {q['first']['ha']} ha",
                f"{q['second']['before']} to {q['second']['after']}, {q['second']['ha']} ha",
                q["distance_m"],
            ]
            for q in ex
        ],
        "{:.1f}",
    )
    P(
        "<sub>Files: `experiments/platform/results/link_val.json`, `link_test.json`, `link_test_cases.json`. Script: `experiments/platform/event_linking.py`.</sub>"
    )


def exp_c():
    d = load("expC/exp_c_event_forecast.json")
    o = d["overall"]
    P(
        "## Experiment C: do the forecasts hold on past dates?",
        "In both parts the forecast is made as if today were a past date. No image or map after that date is used as input. The result is then compared with what really happened.",
        "### C1. Forecast of one event",
        f"600 places of change in the four study regions, {o['n']:,} forecasts of greenness (NDVI) from {len(d['cutoffs'])} past dates between {d['cutoffs'][0]} and {d['cutoffs'][-1]}.",
    )
    row = lambda n, x: [
        n,
        x["n"],
        x["forecast"]["mae"],
        x["forecast"]["rmse"],
        x["persistence"]["mae"],
        x["seasonal_naive"]["mae"],
        100 * x["skill_vs_persistence"],
        100 * x["coverage_80"],
    ]
    rows = (
        [row("All", o)]
        + [row(f"{h} days ahead", d["by_horizon"][h]) for h in sorted(d["by_horizon"], key=int)]
        + [row(REG.get(k, k), v["all"]) for k, v in d.get("by_region", {}).items()]
    )
    table(
        "C1_event_forecast",
        [
            "Part",
            "Forecasts",
            "GeoPulse, mean error",
            "GeoPulse, RMSE",
            "Nothing changes, mean error",
            "Same season last year, mean error",
            'Error lower than "nothing changes", %',
            "Values inside the 80 % range, %",
        ],
        rows,
    )
    P(
        "![Event forecast](figures/fig_event_forecast_error.png)",
        "**Result.** Clearly better than both simple guesses for three and six months ahead. One year ahead the gain is small, because the same season of the year already gives a good guess. The 80 % ranges contain slightly more than 80 % of the values.",
        "### C2. Built-up land in the coming years",
        "Yearly 10 m land-cover maps of 2017 to 2025. For each region 12 tests: cut-off years 2020 to 2024, one, two and three years ahead. *Figure of merit* says how well the predicted places match the real ones (1 is perfect). The simple neighbour rule adds growth next to land that is already built up. With the true amount given, only the choice of places is tested.",
    )
    g = load("growth.json")
    rows = []
    for k, n in REG.items():
        for h in (1, 2, 3, "all"):
            q = [r for r in g[k]["rows"] if h in ("all", r["horizon"])]
            m = lambda f: float(np.mean([r[f] for r in q]))
            rows.append(
                [
                    n,
                    "all" if h == "all" else f"{h} y",
                    len(q),
                    f"{m('err_model'):.1f}",
                    f"{m('err_persistence'):.1f}",
                    f"{sum(r['covered'] for r in q)} of {len(q)}",
                    m("fom_model"),
                    m("fom_neighbour"),
                    m("fom_model_true_amount"),
                    m("fom_neighbour_true_amount"),
                ]
            )
    table(
        "C2_growth",
        [
            "Region",
            "Ahead",
            "Tests",
            "GeoPulse, area error, ha",
            "No change, area error, ha",
            "Inside the 80 % range",
            "Figure of merit",
            "Neighbour rule",
            "Figure of merit, true amount",
            "Neighbour rule, true amount",
        ],
        rows,
    )
    P(
        "![Growth tests](figures/fig_growth_backtest.png)",
        "![Growth error](figures/fig_growth_error.png)",
        '**Result.** The predicted area is better than "no change" in Akurdi and Navi Mumbai and about equal in Manhattan. **It is worse in Thane Creek**, where the map shows built-up land going up and down. In Navi Mumbai the 80 % range held in only 7 of 12 tests, so growth there was faster than expected. The predicted places are only a little better than the neighbour rule.',
        "The land-cover maps are themselves made by a model. The test therefore shows how well GeoPulse predicts the next maps, not a survey on the ground.",
        "<sub>Files: `experiments/platform/results/expC/`, `growth.json`. Scripts: `experiments/platform/exp_c_build.py`, `exp_c_event_forecast.py`, `growth_backtest.py`.</sub>",
    )


def exp_d():
    d = load("expD/regions.json")
    N = list(d)
    P(
        "## Experiment D: the whole system on the four study regions",
        "Every region went through the same steps in the running app: optical images of one season per year from 2018 to 2026, index change, neural network, radar, event linking, event forecast, growth prediction, scheduled monitoring, search, explanation and agent. **There are no human labels in these regions, so the counts say what the system found, not how much of it is right.** Of each image pair only the 40 largest patches per signal are kept.",
    )
    table(
        "D1_regions",
        ["", *N],
        [
            ["Images used", *[d[n]["images"]["used"] for n in N]],
            ["First and last image", *[f"{d[n]['images']['dates'][0]} to {d[n]['images']['dates'][-1]}" for n in N]],
            ["Area analysed, ha", *[f"{d[n]['images']['area_ha']:,.0f}" for n in N]],
            ["Radar track", *[d[n]["detectors"]["sar"]["track"] for n in N]],
            ["Patches: index", *[d[n]["patches"].get("ndvi", 0) + d[n]["patches"].get("ndbi", 0) for n in N]],
            ["Patches: neural network", *[d[n]["patches"].get("cnn", 0) for n in N]],
            ["Patches: radar", *[d[n]["patches"].get("sar", 0) for n in N]],
            ["Events", *[d[n]["events"] for n in N]],
            ["Events seen on several dates", *[d[n]["events_with_several_dates"] for n in N]],
            ["Events seen by several detectors", *[d[n]["events_with_several_detectors"] for n in N]],
            ["Possible merges shown to the user", *[d[n]["possible_merges"] for n in N]],
            ["Events with a forecast", *[d[n]["events_with_forecast"] for n in N]],
            ["Built-up land in 2025, ha", *[f"{d[n]['growth']['history'][-1]['built_ha']:,.0f}" for n in N]],
            *[
                [
                    f"Predicted for {y}, ha (80 % range)",
                    *[
                        next(
                            f"{h['built_ha']:,.0f} ({h['low_ha']:,.0f} to {h['high_ha']:,.0f})"
                            for h in d[n]["growth"]["horizons"]
                            if h["year"] == y
                        )
                        for n in N
                    ],
                ]
                for y in (2026, 2028, 2030)
            ],
            ["Scheduled check: new images", *[d[n]["monitoring"][0]["images"] for n in N]],
            [
                "Scheduled check: new and updated events",
                *[f"{d[n]['monitoring'][0]['created']} and {d[n]['monitoring'][0]['updated']}" for n in N],
            ],
        ],
    )
    P(
        "![Regions](figures/fig_regions.png)",
        "The monitoring checks were started by the scheduler, not by hand. The prediction for 2030 is outside the tested time span.",
    )
    if (R / "expD/time.json").exists():
        t = load("expD/time.json")
        table(
            "D2_time",
            ["Region", "Images", "Analysis with all three detectors, s", "Highest memory of the worker, GB"],
            [[k, d[k]["images"]["used"], f"{v['seconds']:.0f}", f"{v['peak_gb']:.1f}"] for k, v in t.items()],
        )
    P(
        "**Correction during the test.** While reading the AI texts of a first run, we saw that the app reported a loss of vegetation on the open water of the Hudson. NDVI changes from day to day on water. Since then an NDVI change counts only where there were plants (NDVI of at least 0.2) on one of the two dates, and this experiment and the event forecasts were run again. The new-building and event-linking tests do not use this rule. Radar has the same weakness on water, because wind and ships change the echo, and it is not corrected."
    )
    if (R / "rag/retrieval.json").exists():
        q = load("rag/retrieval.json")["summary"]
        ks = [k for k in q if k.endswith("| all")] + [
            k for k in q if k.startswith("GeoPulse") and not k.endswith("| all")
        ]
        P(
            "### Search",
            "Questions about place, year and signal, about single events, and about the method. Relevant records follow from the database (place, dates and signal of each event), so nobody had to judge them. Precision and recall are divided by what can be reached when fewer than 5 or 10 records are relevant.",
        )
        table(
            "D3_search",
            [
                "Search method: question type",
                "Questions",
                "Precision at 5",
                "Recall at 10",
                "First hit (reciprocal rank)",
            ],
            [
                [
                    k.replace(" | ", ": "),
                    q[k]["n"],
                    q[k]["precision_at_5"],
                    q[k]["recall_at_10"],
                    q[k]["mean_reciprocal_rank"],
                ]
                for k in ks
            ],
        )
        P(
            "![Search](figures/fig_search.png)",
            "**Result.** Words and meaning together, with the place and dates taken from the question, find the most relevant records in the first ten. The gain comes from questions about a place, a year and a signal. In the first five results a plain word search is about as good, and for a question about one exact event it is better.",
        )
    if (R / "rag/text_review.json").exists():
        w = load("rag/text_review.json")
        P("### AI texts", *w["intro"])
        table("D4_ai_texts", w["head"], w["rows"])
        P(*w["result"])


def world():
    a, t = load("global_availability.json"), load("global_tests.json")
    ok = [x for x in t if x["status"] == "succeeded"]
    P(
        "## Does it work everywhere?",
        f"These are tests of **function**, not of accuracy. At {a['points']} random points on land, {a['with_images']} had Sentinel-2 images for {a['window']}, {a['with_full_cover']} with full cover, and {a['median_images']:.0f} images in the middle case.",
        f"{len(t)} places were searched by name and analysed through the app. {len(ok)} analyses finished. The place in the open Pacific has no images, and the app said so. In Libya the first try found no images because of an error at the edge of a map tile; it was corrected and the test was run again.",
    )
    table(
        "E1_world",
        ["Place", "Land", "Found as", "Detectors", "Outcome"],
        [
            [
                x["query"],
                x["land"],
                x.get("found") or "",
                ", ".join(x["detectors"]),
                "analysis finished"
                if x["status"] == "succeeded"
                else "no images, clear message"
                if x["expected"] != "ok"
                else x["status"],
            ]
            for x in t
        ],
    )
    P(
        "**Large area.** One job covered 3,750 km² in Luxembourg, Belgium and Germany. It was split into 16 tiles. 14 were analysed and 2 had no image that was clear enough in the chosen months. The server was stopped in the middle, and the job went on with the open tiles after the restart."
    )
    P(
        "<sub>Files: `experiments/platform/results/global_availability.json`, `global_tests.json`. Scripts: `experiments/platform/global_availability.py`, `global_tests.py`.</sub>"
    )


def exp_e():
    P("## Experiment E: what version 1.1 added")
    s, l = load("perf/scale.json"), load("perf/load.json")
    P(
        "### Speed with many events",
        "Made-up events, spread like the real ones. Milliseconds in the middle case, one processor.",
    )
    a, b = s["before"]["200000"], s["after"]["200000"]
    table(
        "E2_speed",
        ["With 200,000 events", "Version 1.0", "Version 1.1"],
        [[k, f"{a[k]:,}" if k in a else "not possible", f"{b[k]:,}"] for k in b if k not in ("database_mb",)],
        fmt="{}",
    )
    if "after" in l:
        table(
            "E3_load",
            [
                "People at the same time",
                "Requests per second, 1.0",
                "Requests per second, 1.1",
                "Slowest 5 % take at least, ms, 1.0",
                "Slowest 5 % take at least, ms, 1.1",
                "Errors",
            ],
            [
                [
                    k,
                    f"{l['before'][k]['requests_per_second']:.0f}",
                    f"{l['after'][k]['requests_per_second']:.0f}",
                    l["before"][k]["p95_ms"],
                    l["after"][k]["p95_ms"],
                    l["after"][k]["errors"],
                ]
                for k in l["before"]
            ],
        )
        P(
            "**Result.** Single large queries became much faster. The number of requests per second for the usual pages stayed about the same."
        )
    q = load("perf/search_1_1.json")["summary"]
    P(
        "### Search",
        "The same 91 kinds of questions as in experiment D, drawn again. Version 1.1 reads positions and dates in the question and keeps 256 numbers per record instead of 768, which needs a third of the memory. The written answers in experiment D were made with version 1.0 and were not repeated.",
    )
    table(
        "E4_search",
        ["Search method: question type", "Questions", "Precision at 5", "Recall at 10", "First hit (reciprocal rank)"],
        [
            [k.replace(" | ", ": "), v["n"], v["precision_at_5"], v["recall_at_10"], v["mean_reciprocal_rank"]]
            for k, v in q.items()
            if k.startswith(("words only", "1.0 way, 768", "1.1 with positions, 256"))
        ],
    )
    f, g = load("copilot/plan_first.json"), load("copilot/plan_second.json")
    f, g = f.get("summary", f), g.get("summary", g)
    P(
        "### Does the assistant understand a request?",
        "Written sentences with the right tools, place, years, kinds and interval. Each set was written before its test and run once. The mistakes of each set were corrected afterwards, so later runs of the same sentences say nothing about new ones.",
    )
    table(
        "E5_assistant",
        ["Set", "Sentences", "Right tools", "Right place, years and kinds", "Everything right", "Seconds, middle case"],
        [
            [
                n,
                d["n"],
                f"{100 * d['steps_right']:.0f} %",
                f"{100 * d['fields_right']:.0f} %",
                f"{100 * d['all_right']:.0f} %",
                d["median_seconds"],
            ]
            for n, d in (("first", f), ("second", g))
        ],
        fmt="{:.1f}",
    )
    P(
        "**Result.** About five of six new sentences are understood completely. The typical mistake is an extra step or a wrong tool, not a wrong place or year. The app shows which tool ran, for which place and years. The sentences were written by the AI coding assistant used in the development, not by real users."
    )
    d = load("landcover/amounts.json")
    c, h, bu = d["chosen_test"], d["held_test"], load("landcover/built.json")["summary"]
    P(
        "### Land cover in the coming years",
        "Yearly maps of 48 places on six continents, 2017 to 2025, one to three years ahead from every year since 2020. Five simple methods were compared on 24 places. The best one for each class was then tested once on the other 24. The error is given in percent of the land of a place.",
    )
    table(
        "E6_land_cover",
        ["Class", "Method", "Places", "Error", 'Error of "nothing changes"', "Closer in", "Inside the 80 % range"],
        [
            [
                k,
                v["method"],
                v["places"],
                v["error_pct_of_land"],
                v["no_change"],
                "" if v["better_in"] is None else f"{v['better_in']} of {v['places']}",
                f"{100 * h[k]:.0f} %",
            ]
            for k, v in c.items()
        ],
        fmt="{:.2f}",
    )
    a = bu["all"]
    P(
        f'**Built-up land with the method of the product.** It was made on the four study regions, so all {bu["places"]} places with buildings are new to it. Error {a["error_pct_of_land"]:.2f} against {a["no_change"]:.2f} for "nothing changes", closer in {bu["better_in"]} of {bu["places"]} places, {100 * a["range_held"]:.0f} % of the values inside the 80 % range.',
        '**Result.** Crops, bare ground and built-up land can be predicted better than "nothing changes". The trend for water won on the first places and lost on the others, so the product does not use it. Trees, wetland and grass jump between the yearly maps, and no trend helped. The product shows no trend for these classes. For crops it was closer in 11 of 19 places and for bare ground only in 4 of 10: there, a few places with large steady change make the difference.',
    )
    t = load("landcover/tree_loss.json")["mean"]
    P(
        f'**Where will trees disappear?** A learned map marked {100 * t["learned"]:.0f} % of the right cells, the rule "at the edge of the forest" {100 * t["forest edge"]:.0f} %, and chance {100 * t["lost_share"]:.0f} %. The learned map is not better than the rule, so GeoPulse has no such map.'
    )
    if (R / "agent/review.json").exists():
        w = load("agent/review.json")
        P("### Investigation agent, old and new", *w["intro"])
        table("E7_agent", w["head"], w["rows"])
        P(*w["result"])
    P(
        "**An error that the live test found.** Asked for building changes in Jammu since 2020, the system first said that there were none. The area was 20 km wide, was read with 20 m cells, and the building detector does not work on those and had been skipped. After the correction (tiles with 10 m detail) it found 747 changes. Areas wider than 15 km that were analysed with version 1.0 have to be analysed again for buildings.",
        "<sub>Files: `experiments/platform/results/perf/`, `copilot/`, `landcover/`, `agent/`. Scripts: `experiments/platform/perf_scale.py`, `perf_load.py`, `exp_search.py`, `exp_copilot.py`, `landcover_backtest.py`, `exp_agent.py`.</sub>",
    )


def main():
    P(
        "# Results (version 1.1.0)",
        "All experiments ran on 24 December 2026 on a machine with 4 processor cores, 15 GB memory and no graphics card. Raw result files are in `experiments/platform/results/`. Weak results are listed as openly as good ones.",
    )
    exp_a()
    exp_b()
    exp_c()
    if "exp_d" in globals():
        globals()["exp_d"]()
    exp_e()
    world()
    (DOCS / "PLATFORM_RESULTS.md").write_text("\n".join(out))
    print("wrote", DOCS / "PLATFORM_RESULTS.md", len(out))


if __name__ == "__main__":
    main()
