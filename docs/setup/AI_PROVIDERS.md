# Free AI service (optional)

GeoPulse writes with the AI on its own server. That works without any account, but takes up to a minute per answer on a processor. A hosted service answers in seconds. It is switched off until the operator stores a key.

## Recommended: Groq

1. Open https://console.groq.com/keys and sign in. No payment card is asked for on the free plan.
2. Press **Create API Key**, give it a name, and copy the key. It is shown once.
3. On the server run `sudo bash deploy/set_ai_key.sh` in the folder of GeoPulse, paste the key and press Enter. The key stays invisible. The script tests it, stores it in `.env`, which only root can read, and starts GeoPulse again.
4. Open **More, System health**. The line **AI service** says "Groq ready".

On your own computer write `GEOPULSE_AI_PROVIDER=groq` and `GEOPULSE_AI_KEY=...` into the file `.env` instead. Do not paste the key into a chat, a web page of GeoPulse, or Git. If it was seen by somebody, delete it on the page of step 1 and make a new one.

Back to the server's own AI only: `sudo bash deploy/set_ai_key.sh off`.

## What was compared

Read on 2 January 2027. Limits change without notice, and the account page of each service shows the ones that count. No service was called with a real key while this was written.

| Service | Free limits | Learns from your data | Notes |
|---|---|---|---|
| **Groq**, `openai/gpt-oss-120b` | [10 requests a minute, 100 a day, 8,000 tokens a minute, 200,000 a day](https://console.groq.com/docs/rate-limits) | No, [agreement 4.2](https://console.groq.com/docs/legal/services-agreement) | Context of 131,072 tokens, [answers in a fixed form](https://console.groq.com/docs/structured-outputs), may keep data [up to 30 days against abuse](https://console.groq.com/docs/your-data), in the USA |
| Google Gemini, Flash-Lite | [Shown in the account](https://ai.google.dev/gemini-api/docs/rate-limits); [another site reports](https://imisofts.com/blog/gemini-api-free-tier-limits/) 15 a minute, 500 a day | [Yes, on the free plan](https://aistudio.google.com/docs/pricing) | [Available in India](https://ai.google.dev/gemini-api/docs/available-regions) |
| OpenRouter, free models | [20 a minute, 50 a day](https://openrouter.ai/docs/api/reference/limits.md) | Depends on the model | The model behind it changes |
| Mistral | [1 a second, 500,000 tokens a minute](https://help.mistral.ai/en/articles/225174-what-are-the-limits-of-the-free-tier) | See its terms | Through `custom` |
| Cerebras | [One credit of 5 dollars](https://www.cerebras.ai/pricing), needs a payment method | | Not free in the long run |

Groq is recommended because it does not train on what is sent. For Groq no official list of countries was found; India is not excluded in the pages that were read.

## What is sent, and what is not

Sent: the instructions of GeoPulse, the question, and the numbered evidence for it. That is kinds of change, dates, areas, coordinates, place names, notes of reviewers, and matching parts of documents that were added.
Not sent: accounts, e-mail addresses, passwords, keys and pictures.

Questions of private projects stay on the server when the service may learn from data. `GEOPULSE_AI_PRIVATE_PROJECTS=local` keeps them there with every service.

## How it works

1. A question is first tried with fixed rules over the stored data. Counts, lists and the common questions of a study need no AI.
2. Otherwise the evidence is collected and numbered.
3. The hosted service writes, if one is set up, its limits allow it and the project may use it.
4. If it is slow, full, refuses or is not reachable, the AI on the server writes. If that is away too, the evidence is shown without a text.
5. Every sentence, from either AI, is checked against the evidence. Sentences with unknown sources or numbers are left out.

Equal questions within 7 days are answered from a store on the server. Requests and tokens of each day are counted on the server and shown in System health. All models, limits and times are settings, see [CONFIGURATION.md](CONFIGURATION.md). Another service with the same protocol is used with `GEOPULSE_AI_PROVIDER=custom`, `GEOPULSE_AI_URL`, `GEOPULSE_AI_MODEL` and a key.
