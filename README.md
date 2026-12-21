![Tests](https://github.com/arsalanqasim/verity-fact-checker/actions/workflows/tests.yml/badge.svg)

# Verity

Verity checks claims, articles and YouTube transcripts in Slack. It uses Gemini and Brave Search via MCP to gather evidence, filter citations and return a threaded verdict with sources.

**[Download the interactive dashboard](https://raw.githubusercontent.com/arsalanqasim/verity-fact-checker/master/reports/scifact-v1/dashboard.html)** · [Benchmark findings](docs/evaluation.md) · [Dataset](data/eval/README.md) · [Live cost monitor](docs/usage-monitor.md)

Save the HTML file and open it locally to explore verdict errors, citation matches, latency and token costs. No API key is needed for the saved runs.

![Verity evaluation dashboard showing the prompt comparison, latency and verdict breakdown](docs/dashboard-preview.png)

## What changed after evaluation

The rubric corrected seven complete answers and broke seven others. The joint accuracy change was **0 percentage points** (paired 95% bootstrap interval −7 to +7). The [promotion check](scripts/candidate_gate.py) blocks this change even though verdict macro F1 improved.

The [retrieval and adaptation study](docs/lab.md) measured **72.8% cited-document Recall@5** on 300 dev claims across 5,183 abstracts. A separate PEFT LoRA experiment improved DistilBERT macro F1 from 0.269 to 0.315 on 221 dev pairs, but missed every contradiction. Both classifiers remain offline. Reproduce the metrics, replay 200 OpenTelemetry spans and inspect MLflow results using the lab guide.

## What the evaluation found

A rubric helped the model recognize insufficient evidence, but it still cited a source when it abstained. Across **260 local Qwen2.5-1.5B calls**, two prompts were evaluated on 30 development claims and the same 100 held-out SciFact claims.

| Held-out metric | Direct prompt | Rubric prompt |
| --- | ---: | ---: |
| Macro F1 | 0.257 | 0.478 |
| Correct verdicts | 37/100 | 49/100 |
| Correct verdict and exact citations | 37/100 | 37/100 |
| p95 latency | 508 ms | 444 ms |

Each case supplied one abstract. These results measure three-class evidence verification. The Slack agent separately uses live retrieval and a fourth verdict, Misleading. The local comparison does not establish end-to-end Slack accuracy.

Rebuild the dashboard with Python 3.11+ from the repository root using `python -m scripts.rebuild_report`. The [evaluation guide](docs/evaluation.md) covers fresh inference, split fingerprints and paired bootstrap intervals.

Originally built for the Slack Agent Builder Hackathon, Slack Agent for Good track.

## Prerequisites

- Python **3.11 or later**
- A Slack workspace where you have permission to install apps
- A [Google AI Studio API key](https://aistudio.google.com/apikey) (free tier, `GEMINI_API_KEY`)
- A Brave Search MCP server URL (local or hosted)

---

## 1. Clone the repo

```bash
git clone https://github.com/arsalanqasim/verity-fact-checker.git
cd verity-fact-checker
```

---

## 2. Create and activate a virtual environment

```bash
# Create venv (name it "venv" — it is gitignored)
python -m venv venv

# Activate — macOS / Linux
source venv/bin/activate

# Activate — Windows (PowerShell)
venv\Scripts\Activate.ps1

# Activate — Windows (cmd.exe)
venv\Scripts\activate.bat
```

---

## 3. Install dependencies

```bash
pip install -r requirements.txt
```

---

## 4. Configure environment variables

```bash
# Copy the template
cp .env.example .env
```

Then edit `.env` and fill in every value:

| Variable | Where to find it |
|---|---|
| `SLACK_BOT_TOKEN` | Slack app dashboard → **OAuth & Permissions** → Bot User OAuth Token (starts with `xoxb-`) |
| `SLACK_SIGNING_SECRET` | Slack app dashboard → **Basic Information** → Signing Secret |
| `SLACK_APP_TOKEN` | Slack app dashboard → **Basic Information** → App-Level Tokens → create one with `connections:write` scope (starts with `xapp-`) |
| `SLACK_USER_TOKEN` | (Optional) Slack app dashboard → **OAuth & Permissions** → User OAuth Token (starts with `xoxp-`), required for Workspace Memory search. |
| `GEMINI_API_KEY` | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) (free tier) |
| `BRAVE_SEARCH_MCP_URL` | Your local or hosted Brave Search MCP server endpoint, e.g. `http://localhost:3001` |

---

## 5. Set up the Slack app

The easiest way to set up the Slack app is by using the provided [manifest.json](file:///C:/Users/arsal/Desktop/slack-agent/manifest.json):

1. Go to the [Slack App Dashboard](https://api.slack.com/apps) and click **Create New App**.
2. Select **From an app manifest**.
3. Choose your workspace, then copy and paste the contents of `manifest.json` into the JSON tab.
4. Click **Create** and install the app to your workspace.

### Manual Scopes Configuration (If needed)

If you prefer to configure the app manually, ensure Socket Mode is enabled and the following bot token scopes are added in **OAuth & Permissions**:
- `app_mentions:read`
- `chat:write`
- `chat:write.public` (to post in public channels)
- `assistant:write`
- `channels:history`
- `groups:history`
- `canvases:write`
- `lists:write`
- `channels:join` (to automatically join a public channel when sharing a fact-check report if the bot is not already in it)

### Workflow Builder Custom Step Constraints

> [!NOTE]
> Custom Workflow Steps (using Bolt app functions) require the Slack app to be **org-ready** and installed at the **enterprise org level**. 
> Due to this native Slack platform constraint:
> 1. You must use a Slack Enterprise Grid sandbox workspace to test the custom step in Workflow Builder.
> 2. The step will only be available in workflows built within that specific enterprise org.
> 
> The code in [slack_app.py](file:///C:/Users/arsal/Desktop/slack-agent/src/slack_app.py) registers the `verify_claim` custom step handler natively, but the step itself will only appear in Workflow Builder once the manifest is imported into an Enterprise Grid workspace.

### Required user token scopes (`OAuth & Permissions` - Optional for Workspace Memory)

If utilizing `SLACK_USER_TOKEN` for workspace history checks via the Real-Time Search (RTS) API, grant the following granular user scopes to your app:

| Scope | Reason |
|---|---|
| `search:read.public` | Read access to all public channel messages |
| `search:read.private` | Read access to all private channel messages |
| `search:read.mpim` | Read access to all multi-person direct messages |
| `search:read.im` | Read access to all direct messages |
| `search:read.files` | Read access to all files |
| `search:read.users` | Read access to a workspace's users |

### Enable Socket Mode

In your Slack app dashboard → **Socket Mode** → enable it.  
Create an App-Level Token with the `connections:write` scope and save it as
`SLACK_APP_TOKEN`.

### Subscribe to bot events (`Event Subscriptions`)

- `message.channels`
- `message.groups`
- `app_mention`

---

## 6. Run the Brave Search MCP server locally

The Brave Search MCP server handles the Server-Sent Events (SSE) connection that acts as Verity's core verification engine. 

1. Ensure you have Node.js 18+ installed.
2. Navigate to the MCP server directory:
   ```bash
   cd brave-search-mcp-sse
   ```
3. Install dependencies:
   ```bash
   npm install
   ```
4. Create a `.env` file in the `brave-search-mcp-sse` folder containing your Brave Search API key:
   ```env
   BRAVE_API_KEY=your_brave_api_key_here
   PORT=3001
   ```
5. Start the server:
   ```bash
   npm run dev
   ```
   The server will start on `http://localhost:3001`.

---

## 7. Run the Slack app locally

```bash
python -m src.slack_app
```

The app uses Socket Mode so no public URL / reverse proxy is needed for local
development.

---

## 8. Run the tests

```bash
pytest
```

All pipeline modules under `src/pipeline/` have corresponding test files under
`tests/`.  Per project convention, a module is not considered done until its
unit test passes with a fixed input/output.

---

## Project structure

```
verity-fact-checker/
├── src/
│   ├── slack_app.py          # Bolt entrypoint — event handlers only
│   └── pipeline/
│       ├── ingestion.py      # Stage 1: detect input type, extract text
│       ├── claims.py         # Stage 2: identify checkable claim(s) via Gemini
│       ├── verification.py   # Brave Search MCP query + source authority scoring
│       ├── mcp_client.py     # Background loop event loop transport for MCP client
│       ├── reporting.py      # Stage 5: create Slack Canvas reports & update Slack Lists
│       └── agent.py          # Stage 3 & 4: agentic loop + verdict synthesis (Gemini)
├── tests/
│   ├── test_ingestion.py
│   ├── test_claims.py
│   ├── test_verification.py
│   ├── test_mcp_client.py
│   ├── test_reporting.py
│   ├── test_agent.py
│   ├── test_agent_fallback.py
│   └── test_slack_app.py
├── .env.example              # Variable names — copy to .env, never commit .env
├── requirements.txt
└── README.md
```

---

## Pipeline overview

```
User pastes link or claim in Slack
           │
           ▼
    [1] Ingestion
    Detect input type → extract raw text
    (plain text / YouTube transcript / article body)
           │
           ▼
    [2] Claim Extraction  (Gemini)
    Identify the checkable claim(s) and their type
    (single-fact / comparative / causal)
           │
           ▼
    [3] Agentic Verification  (Brave Search MCP, via agent.py)
    Gemini runs a manual tool loop calling search_web_evidence;
    query external sources; rank by authority tier
    (.gov/.edu/peer-reviewed > established news > generic web)
           │
           ▼
    [4] Verdict Synthesis  (Gemini, in agent.py)
    Forced structured synthesis turn produces typed JSON:
    { verdict, confidence, summary, sources[] }
    (citation whitelist + post-processing filter enforced here)
           │
           ▼
    [5] Slack Delivery  (Bolt + Block Kit)
    Post formatted threaded reply
```

---

## How web verification works (for judges / operators)

Web evidence is gathered via a **Brave Search MCP server connected over SSE**
(`BRAVE_SEARCH_MCP_URL`). The agent loop calls this server live for every
fact-check. **If the MCP server is unreachable, Verity does not guess:** it
returns an honest `Unverifiable` verdict (confidence capped at 0.30) with no
fabricated source citations. This is the intended safety design, not a failure
mode — a confident answer is never produced from ungrounded parametric
knowledge.

---

## Contributing

- Commit after each working stage, not in one giant commit.
- Never commit `.env` or any file containing real secrets.
- Every new pipeline function needs a corresponding pytest test before it is
  merged.

## Citation support and trace replay

Run these commands from the repository root after installing requirements.

```sh
python scripts/evaluate_citations.py
python -m scripts.evaluate_support --output support-report.json
python -m pytest tests/test_support.py -q
```

The first suite checks provenance. The second replays ten authored variants of one
fictional claim through the real agent loop, with both Gemini and retrieval mocked.
The excerpt labels are visible in `scripts/evaluate_support.py`. They are used only
for offline grading. A real URL in the retrieval list can still point to the wrong
entity or contradict the verdict. Inspect `wrong-direction` in the report to see
one citation pass provenance and fail the support check.

The initial fixtures produce seven correct verdicts, four abstentions and four
supporting citations out of seven distinct citations counted within asserted
answers. The report includes a simulated search failure. These counts describe
scripted scenarios, not model accuracy or live latency. The grader checks the
verdict against preassigned document labels. It does not read free-form text or
change the online verdict. The CLI exits nonzero for changes to known error sets,
including improvements that require baseline review. The standard CI test suite
checks this baseline.

Pass a fresh list to `run_agent(claim, trace=events)` as the trace argument.
Each planning, retrieval and synthesis call records status and elapsed milliseconds.
Model events include a total token count when supplied by the SDK. Successful
structured synthesis adds counts of retained and removed URLs. Events omit prompts,
URLs, content and error text. Existing application logs are separate and may
contain claims or query details. Keep those logs private.

### Model and retrieval comparisons

[Reproduce the experiments](docs/lab.md#vector-retrieval-and-model-size). On 300 SciFact dev queries, TF-IDF recovered 72.8% of cited documents at rank five versus 53.0% for MiniLM with exact pgvector search. On a separate fixed 100-claim protocol, Qwen2.5 1.5B returned 37 correct verdict/citation pairs versus 31 for 0.5B. One invalid small-model answer counts as a failure. These are local benchmarks independent of the live Slack agent.
