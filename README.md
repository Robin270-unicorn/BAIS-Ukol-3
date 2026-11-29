# Travel Planner Agent

Homework 3 for **AI for Software Development**, Option A. A Python tool-calling
agent builds a day-by-day travel itinerary within a total budget. A local language
model chooses actions and tool arguments. Five Python tools provide simulated
travel data and assemble a checked itinerary. No API key or Python packages are
required.

The implementation is separate from [Homework 2](https://github.com/Robin270-unicorn/AI_for_Development-Ukol2).
Like that project, it supports a local Qwen model and a command-line interface.

## Quick start on Windows

Install **Python 3.10+** and [Ollama](https://ollama.com/download). Start Ollama,
open PowerShell in this repository, and run:

```powershell
ollama pull qwen2.5:1.5b
python plan.py examples/lisbon.json --output results/lisbon.json
python plan.py examples/rome.json --fail-once search_hotels --output results/rome.json
```

If the `python` command is unavailable, use `py` instead. `requirements.txt`
documents that the Python program uses only the standard library. A virtual
environment is optional. If Ollama is not running, start the app or run
`ollama serve` in a separate terminal. The first model download requires internet;
subsequent runs use the local server at `http://127.0.0.1:11434`.

On macOS/Linux use `python3` instead of `python`. See all options with
`python plan.py --help`. Use `--model` to select another local model with JSON
schema support. Small models can make poor choices; all success results still
pass the same budget and domain checks.

## Inputs and output

Example input (`examples/lisbon.json`):

```json
{
  "origin": "Prague",
  "destination": "Lisbon",
  "start_date": "2027-05-10",
  "end_date": "2027-05-12",
  "budget_eur": 550,
  "pace": "balanced",
  "interests": ["culture", "history", "nature"],
  "dietary": "vegetarian"
}
```

The fictional corpus supports departure from **Prague**, destination **Lisbon**
or **Rome**, **one adult**, and trips of **2–7 days** (1–6 lodging nights). Dates
are ISO calendar dates; the weather is a synthetic cycle for the selected dates.
Budget and prices are whole EUR. Pace is `relaxed`, `balanced` or `busy` (up to
1, 2 or 3 scheduled activities a day). Interests are `culture`, `history`,
`nature`, `food`. Dietary options are `any`, `vegetarian`, `vegan`, `gluten_free`.

The final JSON has one of three statuses:

- `success`: `itinerary` contains the flights, lodging, dated activities, meals,
  daily transport, cost breakdown, reserve and remaining budget.
- `needs_clarification`: `question` describes what the user needs to supply or
  change. Edit the input JSON and run again; there is no interactive resume state.
- `error`: a model service/configuration error is reported without a traceback.

Exit codes are 0, 2 and 1 respectively. The output is printed as JSON and may
also be saved with `--output`. The trace path is printed to stderr. The schema
files in `schemas/` describe requests, actions and results; regenerate them with
`python export_schemas.py` after changing the schema source.

## Architecture and explicit agent loop

```mermaid
flowchart TD
    A[Trip JSON] --> B[Validate input]
    B --> C[State: request, observations, recent errors]
    C --> D[Local LLM chooses one structured action]
    D --> E[Validate action and allowlisted arguments]
    E --> F{Action}
    F -->|lookup or planner| G[Execute Python tool]
    G --> H{Result}
    H -->|lookup data or recoverable error| C
    H -->|valid itinerary| I[Success JSON]
    F -->|ask_user| J[Clarification JSON]
    C -->|step or repeat limit| J
```

`travel_agent/agent.py` contains the actual `for step in range(...)` loop.
There is no agent framework. On every iteration the model receives the request,
accumulated tool observations, recent errors and an action JSON schema. It
returns a call such as:

```json
{"tool":"search_hotels","arguments":{"max_nightly_eur":100,"supplier":"backup"}}
```

This is a custom structured tool-call protocol over the model's JSON output,
not a dependency on a provider-specific native `tool_calls` response. The host
validates and dispatches the call, records the result, and asks the model again.
Only unfinished lookups are exposed while gathering data; the planner is exposed
after all four lookup observations exist. This prevents repeated successful
lookups and premature assembly. The model chooses the lookup order, search
price caps, hotel supplier and final flight/hotel/activity IDs. Once assembling,
ID enums come directly from successful observations. The model can always ask
for clarification. Supplier availability reported by a tool also constrains the
next supplier enum; a failed supplier stays unavailable for that run. A
successful planner call terminates the loop immediately.

| Tool | Implementation and role |
| --- | --- |
| `get_weather()` | Simulated daily weather for each requested date. |
| `search_flights(max_price_eur)` | Simulated return fares with a price cap. |
| `search_hotels(max_nightly_eur, supplier)` | Simulated lodging through primary/backup supplier. |
| `search_activities(indoor_only)` | Activities filtered by the user's interests and indoor preference. |
| `build_itinerary(flight_id, hotel_id, activity_ids)` | Day planner: places selected activities, applies weather/pace rules and verifies total cost. |

The registry and all five implementations are in `travel_agent/tools.py`.
Fixtures are in `data/catalog.json`. There are no booking actions.

## Structured outputs and budget rules

`travel_agent/llm.py` sends the action schema through Ollama's `format` field,
or llama.cpp's `response_format`. `validation.py` then checks the schema subset
used here: types, required fields, enums/constants, object fields, array sizes,
uniqueness and numeric bounds. Both model actions and final results are checked.
`validate_plan()` performs additional date, budget, pace, interest, dietary and
weather checks.

Costs come from the tools. All arithmetic is Python integer arithmetic, not
model-generated prices. The total includes **return flights + nights of lodging
+ three meals per day + local transport for every day + scheduled activities
+ EUR 30 reserve**. The planner refuses fixed costs above the budget and omits
activities that do not fit the remaining budget or schedule. Omitted IDs and
assumptions are included in the output. An activity is never charged twice.
Each `day_total_eur` is that day's meals, transport and activities; flight,
lodging and reserve appear separately in the full-trip breakdown.
On rainy days only indoor activities are scheduled. Unfilled time is marked as
free time/rest. Balanced/busy are upper activity limits, not promises that every
slot will be filled.

## Error handling and clean termination

- Bad request fields or reversed/invalid dates return `needs_clarification`
  before contacting the model.
- Unknown tools, malformed arguments and invented IDs produce `BAD_INPUT` or
  `UNKNOWN_TOOL` observations, allowing the loop to repair the action.
- Empty search results produce `NO_RESULTS` with a concrete next step. The model
  can increase a price cap, switch hotel supplier, or ask the user to change
  unsupported constraints.
- `BUDGET_EXCEEDED` reports the selected fixed cost and cheaper returned IDs.
  The model can select cheaper options or ask for a revised budget. The search
  returns every item below its cap, so a successful search includes the cheapest
  available item; a larger cap cannot uncover a cheaper option.
- `--fail-once search_hotels` deliberately injects one empty primary supplier
  response. This makes recovery observable and reproducible; it is recorded in
  the trace header.
- Invalid model JSON is fed back as `INVALID_MODEL_ACTION`. A maximum of 16
  model decisions, a repeated-action limit, bounded HTTP requests and a default
  60-second timeout per request prevent endless loops. These limits are per
  request/step, not a global wall-clock deadline.

Try `examples/unsupported.json` to see clarification for an unsupported city.
To demonstrate invalid input, remove a required field or reverse the dates.
The program never silently changes dates, destination, diet or budget.

## Two successful recorded runs

`traces/` contains **full JSONL traces from actual local Qwen inference**, final
result JSON files, and readable reports. One is a normal Lisbon trip; the other
is a Rome trip with an injected empty hotel response followed by recovery.
See `traces/SUMMARY.md` for exact totals and actions.

Every trace records input, model configuration, injected faults, complete model
request payloads, raw API responses, parsed actions, arguments, tool results and
the terminal result. Model request/response events distinguish the submitted
runs from unit-test doubles. No API key is used or logged. The reports show
observable decisions and results, not hidden reasoning.

Validate both submitted traces without downloading a model:

```powershell
python verify_traces.py
python -m unittest discover -s tests -v
```

The replay re-executes the real tool implementations against the recorded
arguments and injected faults, compares their outputs, checks that actions match
the recorded model responses, and validates the final result. Replay is an
offline consistency check; it does not perform new LLM inference. Unit tests use
test doubles only to exercise loop/error paths. Production has no scripted-model
fallback.

### Exact backend used to collect the included traces

The included traces use **llama.cpp**, Qwen2.5-1.5B-Instruct, Q4_K_M, CPU,
temperature 0, seed 42. Ollama is the default convenience backend; its HTTP
adapter is covered by protocol tests, while the included end-to-end evidence
comes from llama.cpp. `traces/provenance.json` records model/runtime checksums.

To use the same backend, obtain `llama-server` from the official
[llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases) and the
[Qwen GGUF model](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF).
Start it in a separate terminal, adjusting the executable/model paths:

```powershell
.\llama-server.exe -m .\qwen2.5-1.5b-instruct-q4_k_m.gguf --host 127.0.0.1 --port 8080 --alias qwen2.5-1.5b -c 8192 -t 8 --parallel 1 --cors-origins localhost
```

Then run from this repository:

```powershell
python plan.py examples/lisbon.json --provider llama-cpp --model qwen2.5-1.5b --trace results/lisbon-new.jsonl --output results/lisbon-new.json
python plan.py examples/rome.json --provider llama-cpp --model qwen2.5-1.5b --fail-once search_hotels --trace results/rome-new.jsonl --output results/rome-new.json
```

Trace paths must be new; existing traces are never silently overwritten. CPU,
runtime version and model quantization can change model decisions, wording,
number of steps and which activities are selected. Validity checks remain the
same. Model weights and runtime binaries are not included in the repository.

## Deliverables and project layout

```text
plan.py                    CLI entry point
travel_agent/agent.py       explicit model/tool loop and JSONL logging
travel_agent/llm.py         Ollama and llama.cpp local HTTP clients
travel_agent/tools.py       all five tools and domain checks
travel_agent/request.py     input model and dates
travel_agent/validation.py  JSON Schema subset validation
travel_agent/schemas.py     final output schema source
data/catalog.json          fictional travel fixtures
examples/                  example trip inputs
schemas/                   exported JSON schemas
tests/                     domain, loop and API protocol tests
traces/                    two actual successful runs + reports + results
verify_traces.py            offline tool replay/consistency check
```

GitHub repository: [Robin270-unicorn/BAIS-Ukol-3](https://github.com/Robin270-unicorn/BAIS-Ukol-3).
The repository includes the source, examples, tests, README and both complete
successful traces in `traces/`. Keep generated `results/` and downloaded model
files out of Git. To get the project on another computer:

```powershell
git clone https://github.com/Robin270-unicorn/BAIS-Ukol-3.git
cd BAIS-Ukol-3
```

The supplied ZIP contains the same source and deliverables, including local Git
history. Follow the Quick start section above after cloning or extracting it.

## References

- [Ollama structured JSON outputs](https://docs.ollama.com/capabilities/structured-outputs)
- [Ollama chat API](https://docs.ollama.com/api/chat)
- [llama.cpp server and schema-constrained chat](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)
- [Qwen2.5-1.5B-Instruct GGUF](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF)
