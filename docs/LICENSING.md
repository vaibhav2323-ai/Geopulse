# State of the licence

**GeoPulse has no open-source licence yet.** Without one, the usual copyright rules apply. Others may view the repository on GitHub, but have no general right to copy, change or redistribute it.

A licence can only be chosen by everybody who holds rights in the work. This page collects what has to be settled. It is a technical review and not legal advice.

## To settle before choosing one

1. **Contributors.** Everybody who wrote code or text for GeoPulse must agree in writing.
2. **Institute.** The rules of the college and the university on student projects may give them rights or require their consent. The supervisor can help to find out.
3. **Code written with an AI assistant.** An AI assistant was used extensively. In some countries code that was generated this way may have weaker copyright protection or none. A licence is still useful, but it should not claim more than there is.
4. **Trained networks and link model.** They were trained on SpaceNet 7 labels, which are under CC BY-SA 4.0. Whether the share-alike rule reaches trained weights is not settled. The careful way is to put `terramind/models_store/` under CC BY-SA 4.0 and to name the source, separately from the code.
5. **Other bundled data.** The place list comes from GeoNames (CC BY 4.0) and needs its source named, whatever licence the code gets.

## Recommendation

Apache License 2.0 for the code and CC BY 4.0 for the documentation, after points 1 and 2 are settled. Apache 2.0 is permissive like MIT, and also covers patents and the marking of changes.

The review of the installed libraries found no licence that rules this out for the source code. Two things to keep in mind:

- Docker images contain third-party software under its own terms, among it LGPL and MPL components. Whoever distributes images must follow those terms.
- EmbeddingGemma is under the Gemma terms of use and not under an open-source licence. It is downloaded at the first start and is not part of the repository.

Once decided, add a file `LICENSE`, the field `license` in `CITATION.cff`, and replace this page and the note in the README.
