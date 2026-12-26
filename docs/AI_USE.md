# Use of AI

Two different things are called AI in this project. This page keeps them apart.

## AI as part of GeoPulse

These models belong to the software. They are described in the [model card](../terramind/models_store/MODEL_CARD.md).

| Component | Task |
|---|---|
| Three Siamese U-Nets, trained in this project | Find new buildings in pairs of Sentinel-2 images |
| Logistic link model, fitted in this project | Decides whether a detection belongs to an existing event |
| Gradient boosting and statistical models | Predict built-up land and event signals |
| Qwen3-4B and EmbeddingGemma, ready-made models of other makers | Search, written explanations, assistant and agent |

Index change, radar change, areas, dates, counts and rankings are calculated by ordinary code.

## AI as a tool during development

An AI coding assistant was used while GeoPulse was developed. What the records of the project show:

- It was used for writing and debugging code, for tests, for running the experiments and evaluating their output, and for documentation.
- Most of the code of versions 1.0 and 1.1 was written with it: 36 of the 46 development steps in the local working copy are marked accordingly. How much it was used for the 0.x prototype is not recorded.
- It was also used to prepare this repository.
- It read the sample of generated texts in [PLATFORM_RESULTS.md](research/PLATFORM_RESULTS.md). That is not an independent review, and the results page says so.

The measured results do not rest on its opinion: detection, linking, forecasts and search were scored by scripts against labels made by people, later images or stored records.

## Work done by people

The owner of the repository, Vaibhav Langoo, states that none of the other three thesis authors worked on the code. The records show that the subject, the requirements and the scope were set by the project, and that changes were asked for after looking at the running prototypes. They do not show how much code was written or checked by hand, so this page gives no share.
