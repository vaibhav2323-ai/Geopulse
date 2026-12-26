# Experiments

Research code and its saved results. The application does not import anything from here.

| Folder | Content |
|---|---|
| [`platform/`](platform/) | Tests of the application: detection, linking, forecasts, search, land cover, speed. Results are reported in [PLATFORM_RESULTS.md](../docs/research/PLATFORM_RESULTS.md) |
| [`linking_study/`](linking_study/) | The linking study with its own networks and link models, reported in [LINKING_STUDY.md](../docs/research/LINKING_STUDY.md) |

All runs took place in December 2026 on a computer with four processor cores, about 15 GB of memory and no graphics card.

```bash
pip install -r requirements-research.txt      # from the repository root; adds PyTorch
```

## Data

Datasets, image stacks and trained checkpoints are not in the repository. The scripts build them from public sources.

| Data | How to get it |
|---|---|
| SpaceNet 7 labels (CC BY-SA 4.0) | `python experiments/linking_study/get_sn7_labels.py <folder>` |
| Sentinel-2 stacks for SpaceNet 7 | `python experiments/platform/build_sn7_s2.py . <labels> <folder>` |
| Sentinel-1 composites | `build_sn7_s1.py` (platform), `build_smart_s1.py` (linking study) |
| IARPA SMART annotations | Free account at [IEEE DataPort](https://doi.org/10.21227/qd5j-5m17). Please read its terms |
| Sentinel-2 stacks for SMART | `python experiments/linking_study/build_smart_s2.py . <annotations> <folder>` |
| Yearly land cover | Read from AWS by the backtest scripts |

The platform scripts look for data in `data/research/` (`sn7s2/`, `sn7s1/`). Set `GEOPULSE_RESEARCH_DATA` and `GEOPULSE_RESEARCH_RUNS` to use other folders.

## Tables and figures without any download

```bash
python experiments/platform/make_results.py experiments/platform/results docs/research
```

This writes `docs/research/PLATFORM_RESULTS.md` and all tables again from the saved result files.

## Platform tests, in order

| Script | Task | Result |
|---|---|---|
| `train_cnn.py`, `export_model.py` | Train three networks and export them to ONNX | `results/cnn/` (training logs) |
| `exp_a_detection.py` | Experiment A: network, radar and baselines on 15 test areas | `results/expA/` |
| `make_detections.py`, `event_linking.py fit`, `event_linking.py test` | Experiment B: fit and test the link score of the application | `results/link_*.json` |
| `exp_c_build.py`, `exp_c_event_forecast.py` | Experiment C: event forecasts on past dates | `results/expC/` |
| `growth_backtest.py`, `landcover_backtest.py` | Built-up land and other land cover on past years | `results/growth.json`, `results/landcover/` |
| `exp_d_*.py`, `exp_search.py`, `exp_copilot.py`, `exp_agent.py` | Experiment D and later: whole system, search, AI texts, assistant, agent | `results/expD/`, `results/rag/`, `results/perf/`, `results/copilot/`, `results/agent/` |
| `global_availability.py`, `global_tests.py` | Function in many countries | `results/global_*.json` |
| `perf_scale.py`, `perf_load.py` | Speed and load | `results/perf/` |

Some scripts need the running application or the local language model; the first lines of each script say so.

## Linking study, in order

The first argument `REPO` is the root of this repository. Several scripts expect the folders `data/` (image stacks, detections) and `res/` (results) in the current folder.

| Step | Script |
|---|---|
| Folds | `make_folds.py DATA folds.json` (the folds that were used: `results/folds.json`) |
| Networks, one per fold | `train_fold.py REPO DATA FOLDS FOLD STEPS THREADS OUT_DIR` |
| Detection test on 60 areas | `run_detection.py predict`, `trees`, `score` |
| Patches for linking | `detect.py REPO sn7 …` and `detect.py REPO smart …` |
| Linking, first round | `run_linking.py REPO SN7.pkl SMART.pkl OUT_STEM sn7,transfer,local` |
| Second round and frozen recipe | `run_round2.py` |
| Final test | `pick_windows.py`, then `run_final.py` |
| Review simulation, radar, extra checks | `run_review.py`, `detect_radar.py`, `run_radar.py`, `run_radar_chance.py`, `run_extra.py`, `run_review_checks.py` |
| Figures | `make_figures.py REPO OUT_DIR` (needs the intermediate files) |

The tests of the linking code run with the normal test suite:

```bash
python -m pytest experiments/linking_study
```

`test_areas.py` needs the prepared SpaceNet 7 data; set `GEOPULSE_SN7_DATA` to its folder, otherwise it is skipped.

## Not in the repository

Checkpoints of the five fold networks, detections with intermediate results (pickle files), image stacks and annotations. See [EXCLUDED_FILES.md](../docs/reports/EXCLUDED_FILES.md).
