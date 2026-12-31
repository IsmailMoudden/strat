# Analyst agents, desk chat and Azure

## What there is

| Piece | Code | What it does |
|---|---|---|
| Provider layer | `energylab/ai/llm.py` | One place that picks the Claude endpoint (Claude API or Microsoft Foundry) and what it supports: model, refusal fallbacks, web tool versions |
| Desk tools | `energylab/agents/tools.py`, `runtime.py` | What agents and chat can do: read the platform screens (market, curves, monitor, vol watch with the OVX forecast, Edge, models, COT, news, lab research), price a structure (payoff), test a rule, show charts and tables |
| Signal tester | `energylab/agents/signals.py` | Guardrailed backtests from a fixed menu of rules (momentum, trend, reversion, seasonal, carry): roll-clean series, positions lagged one day, costs, Holm correction over every test of a run, final verdict |
| Analyst desk | `energylab/agents/desk.py` | Four analysts (vol, crude curve, products/cracks, geopolitics/news) run in parallel with web search, each files a structured brief (signals, tested strategies, debrief, sources); a head-of-desk pass writes the summary. `flash` mode: one fast agent, no web |
| Chat | `energylab/ai/chat.py` | Streaming conversation with the same tools plus web; payoffs, equity curves, tables and charts appear inline |
| UI | `web/src/views/Desk.tsx`, `Chat.tsx`, `components/Blocks.tsx` | Desk screen (runs, live progress, briefs, signal table) and a chat screen laid out like ChatGPT |
| API | `energylab/api/server.py` | `POST /api/desk/run`, `GET /api/desk/runs[/{id}]`, `GET /api/desk/latest`, `GET/POST /api/chat`, `GET/DELETE /api/chat/{id}`, `POST /api/chat/{id}/message` (SSE) |
| CLI | `energylab desk --mode full` | Same desk run from a terminal, cron or a scheduled job |

Agents never write code: they choose rules and parameters from the menu, and the guardrails are in Python, not in
the prompt. Every test lands in `$ENERGYLAB_HOME/agents/trials.jsonl`; runs in `agents/runs/`, chats in `chat/`.

## Why the Messages API and not Managed Agents

The loop runs in-process with the SDK tool runner (`client.beta.messages.tool_runner`). Claude Managed Agents is
not offered on Microsoft Foundry, and the analyst already ran on the Messages API, so one code path serves both
providers. Agents run on the API's streaming endpoint; the runner's message thread is turned off when server-side
fallbacks are on (Claude API).

## Configuration

Claude API (default):

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
energylab ui
```

Microsoft Foundry (Azure AI Foundry):

```bash
export ENERGYLAB_PROVIDER=foundry
export ANTHROPIC_FOUNDRY_RESOURCE=<resource name>      # or ANTHROPIC_FOUNDRY_BASE_URL=https://<resource>.services.ai.azure.com/anthropic/
export ANTHROPIC_FOUNDRY_API_KEY=<key>                  # or ENERGYLAB_FOUNDRY_ENTRA=1 with azure-identity (managed identity)
export ENERGYLAB_FOUNDRY_HOSTING=azure                  # azure (default) | anthropic
```

| Variable | Default | Meaning |
|---|---|---|
| `ENERGYLAB_MODEL` | `claude-opus-5-6` (Claude API, Foundry hosted on Anthropic), `claude-opus-5-5` (Foundry hosted on Azure) | Model or Foundry deployment name |
| `ENERGYLAB_EFFORT` | `high` | Trade analyst effort |
| `ENERGYLAB_DESK_EFFORT` | `medium` | Desk analyst effort (flash runs at `low`) |
| `ENERGYLAB_NO_WEB` | unset | Set to disable web search/fetch everywhere |
| `ENERGYLAB_HOME` | `~/.energylab` | Cache, runs, chats, trial registry |

What changes on Foundry hosted on Azure, handled in `llm.py`: Claude Opus 5.6 is not served there (Opus 5.5 is
the default), only the basic web tools (`web_search_20250305`, `web_fetch_20250910`) are available, and
server-side fallbacks do not exist, so the SDK's client-side refusal middleware is registered instead. Claude Opus
5.6 requires 30-day data retention, on Foundry too.

## Running it on Azure

The app is a stateless FastAPI process plus a folder of JSON files, so it maps onto standard Azure pieces:

- **Azure Container Apps** for `energylab ui` (API + built front end), with a managed identity that has the
  *Foundry User* (or *Cognitive Services User*) role on the Foundry resource and `ENERGYLAB_FOUNDRY_ENTRA=1`.
- **Azure Files** mounted at `ENERGYLAB_HOME` so runs, chats and the trial registry survive restarts and are
  shared between replicas.
- **Container Apps Job** (cron trigger) running `energylab desk --mode full` before the morning meeting, writing
  to the same share; the Desk screen shows the result.
- **Azure Monitor / Log Analytics** for request logs; Foundry returns `request-id` and `apim-request-id` headers.

Not built: authentication in front of the UI (put Container Apps authentication / Entra ID in front of it before
exposing it beyond one machine), and a database (JSON files are enough for one desk).

## Costs and limits

A full desk run is four Opus agents with web search, typically a few hundred thousand input tokens; the flash is a
fraction of that. Data is free and delayed, option vols are proxies (not exchange quotes), and the agents can be
wrong: briefs cite the numbers and sources they used so a trader can check.
