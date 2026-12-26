# Models shipped with GeoPulse 1.0

## cnn-v1.0: new buildings between two Sentinel-2 images
- **Type:** Siamese U-Net (width 20, 4 levels), three training runs, scores averaged. Files `cnn_seed0..2.onnx`, settings in `ensemble.json`.
- **Input:** blue, green, red, near infrared, short-wave infrared 1.6 µm of two dates, 10 m grid. **Output:** score from 0 to 1 per pixel. The score is not a calibrated probability.
- **Training data:** SpaceNet 7 building footprints, drawn and tracked month by month by people (CC BY-SA 4.0), 60 areas on six continents, 2017 to 2020, matched with 691 Sentinel-2 L2A images from AWS. A pixel counts as new when new footprints cover at least 25 % of it.
- **Split:** 35 training, 10 validation, 15 test areas. Areas closer than 250 km are always in the same part. Training steps and the threshold (0.328) were chosen on the validation areas.
- **Measured on the 15 test areas:** precision 0.282, recall 0.312, F1 0.297 (95 % interval over areas 0.221 to 0.375), IoU 0.174. The earlier index threshold reaches F1 0.033 on the same pixels. Allowing an offset of one pixel, F1 is 0.458.
- **Limits:** about 7 of 10 flagged pixels are not labelled as new buildings, and about 7 of 10 new building pixels are missed. Most labelled houses are smaller than one or two Sentinel-2 pixels. The network looks for new buildings only: it says nothing about roads, vegetation, water or demolition. Its accuracy in the four study regions is not known, because no human labels exist there.

## link-logit-v1: does a new change patch belong to an existing event?
- **Type:** logistic model with six inputs (overlap, distance, time gap, size ratio, same signal). File `link_model.json`.
- **Fitted on** the 10 validation areas with pairs of patches that touch the same or different human-tracked buildings. Links need a confidence of at least 0.94. Events are not merged automatically, because every setting with automatic merging made more wrong links; possible merges are shown for a person to decide.
- **Limits:** the labels are buildings. How well links work for vegetation or water change has not been measured.

## Language and search models (downloaded at the first start, not in this folder)
- Qwen3-4B-Instruct-2507, 4-bit (Apache 2.0): writes explanations, answers and agent reports. Every sentence is checked against the evidence before it is shown.
- EmbeddingGemma 300M, 8-bit (Gemma terms of use): search by meaning.
