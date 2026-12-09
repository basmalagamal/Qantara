# Getting started, step by step (Windows, VS Code, uv)

Everything below is done from VS Code. Commands go in the VS Code terminal (PowerShell).

## Part A. Open the project

1. Unzip `deal-desk.zip` into a folder you choose, for example `C:\Users\<you>\deal-desk`.
2. Open VS Code. Choose **File > Open Folder** and select the `deal-desk` folder (the one that contains `pyproject.toml`). Click **Yes, I trust the authors**.
3. Open the terminal: **Terminal > New Terminal**. The prompt must end with `deal-desk>`. If it does not, run `cd` to that folder.

## Part B. Install

4. Run `uv sync`. It creates `.venv` and installs FastAPI, Chroma, Gemini and the embedding library.
   The first install is large (the embedding library pulls in PyTorch), so allow several minutes and a good connection.
5. Tell VS Code which Python to use: press **Ctrl+Shift+P**, type **Python: Select Interpreter**, choose the one inside `.venv`.

## Part C. Fill in your settings (`.env`)

6. Run `copy .env.example .env`, then open `.env` in the editor and fill these fields:

| Field | What to put | Where to get it |
|---|---|---|
| `GEMINI_API_KEY` | Your key, no quotes, no spaces | Google AI Studio, "Get API key" |
| `GEMINI_MODEL` | The exact model name you see for the free tier | Google AI Studio model list. Names change, so check it |
| `RETRIEVER` | `chroma` (semantic search) or `keyword` (no download) | Leave `chroma`. Use `keyword` only if the model download fails |
| `EMBEDDING_MODEL` | Leave as is | Multilingual model, handles Arabic |
| `DATA_DIR` | Leave commented out | Only needed if you move the `data` folder |

`.env` is in `.gitignore`, so your key is never committed. Never paste the key in chat, code or README.

## Part D. Check that everything works

7. Run `uv run pytest`. Expect **221 passed**. These tests use a fake model, so they need no key and no internet.
8. Build the Chroma index: `uv run python -m scripts.build_index`.
   The first run downloads the embedding model, so it needs internet and a few minutes. It prints the top matching past projects for `rfp_1`. Expected: the online store project appears near the top. If it fails, set `RETRIEVER=keyword` in `.env` and continue; the app still works.
9. First real Gemini call, from the terminal: `uv run python -m scripts.try_scope rfp_1`.
   Read what it prints: the items with their cited text, the assumptions and risks, the coverage list, the adjusted confidence and any NOTE lines. Ask: are the items sensible, do the quotes support them, are the hours plausible, does the implied number of engineers match your plan?
   Then try the real public RFQ: `uv run python -m scripts.try_scope rfp_real_challengegov`.
   It also prints the hours range, labour cost and the minimum price range from the rate card.
   When you are happy with a result, add `--save` to store it as the fallback scope for that RFP.
   **After this update, re-save the real RFQ scope** (`uv run python -m scripts.try_scope rfp_real_challengegov --save`) or copy the new `data/cache` folder, because the RFP is now cut differently and an old saved scope is rejected as out of date.

## Part E. Run the API

10. Run `uv run uvicorn app.main:app --reload`, then open http://127.0.0.1:8000/docs.
11. Try these in the docs page (click an endpoint, **Try it out**, paste the body, **Execute**):

| Endpoint | Body |
|---|---|
| `POST /api/v1/quotes` | `{"price_usd": 36000, "fx_rate": 55, "payroll_increase": 0.10}` |
| `POST /api/v1/quotes/scenarios` | `{"price_usd": 36000, "fx_rate": 55}` |
| `POST /api/v1/rfps/scope` | `{"rfp_id": "rfp_1"}` |
| `POST /api/v1/rfps/scope` (skip the model) | `{"rfp_id": "rfp_1", "use_cache": true}` |
| `POST /api/v1/quotes/from-hours` | `{"hours": 1087, "hours_low": 738, "hours_high": 1610, "price_usd": 36000}` (take the three hour numbers from `calibrated_range` in the scope response) |
| `POST /api/v1/quotes/from-hours` (fixed deadline) | `{"hours": 1087, "duration_weeks": 16}` returns the team size needed |

   In the scope response check `source`: `gemini` means a live answer, `cache_fallback` means the model failed or no key was found, `warnings` explains why.
12. Stop the server with **Ctrl+C**.

## Part E2. The web page and the financial tools

With the server running, open http://127.0.0.1:8000/app/ . You will see the contract inputs, five result panels, a list of
warnings and the Assumptions table. Try this:

1. Change **EGP per USD** to 50 and **Payroll growth** to 22%, and watch the margin and the scenario grid change.
2. Click **Find budget and terms in the RFP** (Sample RFP 1). It shows the sentence it found. A person must confirm it, so press
   **Use USD 45,000 as client budget** and the price corridor ceiling changes.
3. Open the Assumptions table at the bottom. Each number shows SOURCED, DERIVED, KNOB or YOURS.

In the docs page (`/docs`) you can also try `POST /api/v1/deals/analyze` with `{"hours": 1087, "hours_low": 738, "hours_high": 1610}`.

**Replace the exchange rate every day you present.** Put today's rate and its date in `data/config.json` under `usd_egp`
(value and as_of). The page warns when the rate is more than 7 days old.

## Part F. The data you should fill in or replace

| File | What to do |
|---|---|
| `data/config.json` | Check every value. The key ones: `usd_egp` (today's CBE rate and its date), `rate_card` (monthly gross pay per level, team mix that adds up to 1, other on-costs, billable hours, tools), `overhead` (a ratio of labour, or `monthly_egp` for your own overhead), `scenarios`, `cash.milestones`, `retention`. Set `"confirmed": true` in `rate_card` only when the numbers are real. Any value you change is shown as YOURS on the page |
| `data/assumptions.json` | The label and source of each value. Do not edit unless you add or change a source |
| `data/past_projects.json` | Replace the sample projects with real ones if you can. One entry per project: `id`, `split` (`train` or `test`), `title`, `summary` (what was built), `tech_tags`, `story_points`, `estimated_hours`, `actual_hours`, `contract_usd`. Keep at least 8 `train` and 3 `test`. Ask founders or teammates for 3 to 5 finished projects, anonymised |
| `data/engineers.json` | Sample engineers for the radar. Keep them fictional |
| `data/rfp_*.txt` | Add your own RFPs as `data/<id>.txt`. The id may contain only lowercase letters, digits, `_` and `-` |
| `data/cache/scope_<id>.json` | Fallback scopes. Replace the hand-written ones with real Gemini output using `--save` |

After you change `past_projects.json`, run `uv run python -m scripts.build_index` again (only changed projects are re-embedded).

## Part G. Save your work with Git

13. `git init`, then commit in small steps (the suggested messages are at the end of `README.md`).
14. Before every push run `git status` and make sure `.env` and `data/chroma/` are not listed.

## If something goes wrong

| Symptom | Fix |
|---|---|
| `uv` is not recognised | Install uv, then open a new terminal |
| `503 GEMINI_API_KEY is not set` | Check the `.env` file name and that the key line has no quotes |
| `502` or `source: cache_fallback` with a Gemini error in `warnings` | Check the key, the `GEMINI_MODEL` name and your quota, then retry |
| Warning "keyword search was used" | The embedding model could not load. Check internet, or set `RETRIEVER=keyword` |
| First scope call is slow | The embedding model loads once per server start |
| Port 8000 is busy | Add `--port 8001` to the uvicorn command |
| A test fails after you edit data | Read the assertion. Hand-calculated pricing and costing tests depend on `config.json` values, including the rate card |
| Warning "saved scope is out of date" | The RFP file or the segmenter changed. Re-run `try_scope <id> --save` |
