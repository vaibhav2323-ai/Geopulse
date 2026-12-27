# AI models in GeoPulse

These models are part of the software. They are described in the [model card](../terramind/models_store/MODEL_CARD.md).

| Component | Task |
|---|---|
| Three Siamese U-Nets, trained in this project | Find new buildings in pairs of Sentinel-2 images |
| Logistic link model, fitted in this project | Decides whether a detection belongs to an existing event |
| Gradient boosting and statistical models | Predict built-up land and event signals |
| Qwen3-4B and EmbeddingGemma, ready-made models of other makers | Search, written explanations, assistant and agent |

Index change, radar change, areas, dates, counts and rankings are calculated by ordinary code.
