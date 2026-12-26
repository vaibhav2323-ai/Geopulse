# Excluded files

These files belong to the project but are not in the repository.

| Files | Size | Reason | How to get them |
|---|---|---|---|
| `.env`, databases, analysis results (`data/`) | – | Private or made by the application | Made at the first start |
| SpaceNet 7 labels, Sentinel-1 and Sentinel-2 image stacks | several GB | Large; public at the source | Scripts in [experiments](../../experiments/README.md) |
| IARPA SMART annotations | – | Public at the source, which states two licences (MIT, CC BY 4.0) and may ask for a login | IEEE DataPort, doi:10.21227/qd5j-5m17 |
| Detections of the linking study (`sn7.pkl`, `smart.pkl`, `final.pkl`) | 63 MB | Large intermediate files; contain annotation data; the pickle format can run code when opened | `detect.py` |
| Intermediate linking results (`*.pkl`) | 62 MB | Same; the JSON files next to them hold all reported numbers | `run_linking.py`, `run_round2.py`, `run_final.py`, `run_radar.py` |
| Networks of the linking study (`fold0.pt` to `fold4.pt`) | 15 MB | Research only; the licence question is open | `train_fold.py`, or on request |
| PyTorch checkpoints of the shipped networks | 9 MB | The ONNX files are what the application uses | `train_cnn.py`, or on request |
| Detailed development history between versions 0.5 and 1.1 | – | Working steps, kept locally; the public history has the first prototype and the released version | On request |
| Training and run logs (`*.log`) | small | Working files; the JSON logs are kept | – |
| Language and search models | 2.8 GB | Large; own terms | Downloaded at the first start, with checksums |
| Thesis | – | Not released for publication by the authors and the institute | – |
| Journal manuscript with its forms and receipts | – | Copyright of the journal may apply; personal documents | – |
| Internal notes, literature notes, packages of older versions | – | No use for readers | Changelog |

**Files over 50 MB.** `terramind/data/places.sqlite` (61 MB) is included, because place search needs it at once and offline. It is below GitHub's limit of 100 MB; GitHub shows a warning when it is pushed. It can be made again with `experiments/platform/build_gazetteer.py`. Git LFS is not needed for one file that rarely changes.

Datasets and intermediate files could later be published in a research archive with a DOI, such as Zenodo, once their terms allow it.
