# Conflicts and decisions

Rule from the brief: the official business documentation wins over the implementation prompt; every conflict is
recorded here. Each entry says what conflicted, what was decided, and why.

## 0. The official business documentation was not available

| | |
|---|---|
| Conflict | The brief says to follow "official business documentation (provided and audited earlier in this conversation)". No such document or audit exists in the repository (only `README.md`, `docs/GETTING_STARTED.md`, `data/SOURCES.md`) or in the session. |
| Decision | The implementation prompt (Sections 3–14) plus the existing README are treated as the documented requirements. Requirement IDs in `docs/TRACEABILITY.md` are derived from the prompt. |
| Impact | Audit A ("documentation → code") is done against the prompt, not the official documentation. **Re-run Audit A when the official documentation is supplied.** Nothing in the code contradicts the README's financial rules. |

## 1. Test baseline

| | |
|---|---|
| Conflict | Prompt: "137 pass, 2 fail because of mutable cached-scope fixtures". Actual baseline: **221 passed, 0 failed** (checked before any change). |
| Decision | No test was weakened or deleted. As hardening, the session-scoped `projects` fixture in `tests/conftest.py` is now function-scoped (fresh objects per test), so no test can mutate shared project data. The cached-scope fixtures were already immutable strings read from disk. |

## 2. Gemini key variable name and malformed `.env.example`

| | |
|---|---|
| Conflict | `.env.example` used `GOOGLE_API_KEY` (and held a real key) while `Settings` reads `GEMINI_API_KEY`; one line was not a valid `KEY=value`. |
| Decision | `.env.example` rewritten with placeholders only and the correct `GEMINI_API_KEY` name; `.env` is confirmed in `.gitignore`; README tells you to rotate the exposed key. The key was never printed or copied. |

## 3. Reference image versus product rules

| Image element | Decision | Reason |
|---|---|---|
| Star ratings and review counts on match cards | Not shown | There is no review data; showing them would be fabricated. |
| "Team" sidebar item, "12 Engineers", progress ring "75%", "On Track" | Not implemented | Capacity, workload and employee management are out of scope (Section 4). The dashboard shows only counts computed from real submissions. |
| "Active Projects" counter | Replaced by "Offers submitted" and "Historical projects" | Qantara does not track delivery after an offer, so "active projects" would have no real data. |
| All names, scores and numbers | Never used | Placeholders per Section 6. |
| Company sidebar: Dashboard, Proposals, Analytics, Settings, Help | Kept; added Submitted Offers, Historical Projects and Company Profile as items | Section 6 says these pages must be reachable. |

## 4. Chart.js could not be vendored

| | |
|---|---|
| Conflict | Section 5 asks for Chart.js vendored under `app/static/`. Downloading it from this environment failed TLS certificate verification (`unable to get local issuer certificate`); verification was not disabled. |
| Decision | Charts use a small, local SVG helper (`app/static/js/charts.js`, horizontal bars). The FX/payroll scenarios use a colour-coded table (clearer than a chart for a 3×3 grid). No CDN dependency. |
| To switch | Put `chart.umd.min.js` in `app/static/vendor/`, load it in `company/analytics.html`, and replace `barChart` calls. |

## 5. Rate card uses pay bands

| | |
|---|---|
| Conflict | The existing rate card has monthly gross pay per seniority level; Section 4 forbids individual salary data. |
| Decision | These are company-level averages per band (junior/mid/senior) plus a team mix, never per person. The company settings form and API (`CostAssumptions`, `extra="forbid"`) accept no per-person field. The placeholder values are labelled `unverified_placeholder`, and every analysis says `assumptions_status: unverified` until the company ticks "these are our verified figures". |

## 6. Hours estimation on the client side

| | |
|---|---|
| Conflict | Section 3A asks the client analysis to show "estimated scope"; Section 8 says historical data is private per company. |
| Decision | The client analysis reports scope **size** (small/medium/large, from the requirement count) and complexity, not hours. Hours, cost and price are estimated per company from that company's own history (company portal only). This avoids inventing hours without historical data and reusing one company's data for another. |

## 7. Recommendation when data is insufficient

| | |
|---|---|
| Conflict | Section 3B lists GO / GO WITH CONDITIONS / NO-GO; Section 4 forbids fabricating output when data is insufficient. |
| Decision | A fourth explicit state, `INSUFFICIENT_DATA`, is returned when no hours estimate can be produced (no similar history, no AI, no manual hours). Management can then enter manual hours. This is an approved technical detail. |

## 8. Legacy stateless endpoints

| | |
|---|---|
| Conflict | Existing endpoints (`/quotes*`, `/rfps/scope`, `/rfps/terms`, `/deals/analyze`, …) are unauthenticated. `/rfps/scope` and `/rfps/terms` can send pasted text to Gemini without a consent record when a key is configured. |
| Decision | Kept unchanged because existing tests and the `/app/` workbench depend on them and they hold no tenant data. **Limitation:** in production, do not expose them publicly (put them behind a proxy rule or remove the routers in `app/main.py`). The marketplace flow never uses them directly. |

## 9. Company users

| | |
|---|---|
| Conflict | "Management reviews and decides" implies several roles inside a company; the brief defines only client and company roles. |
| Decision | One role, `company`. Every company user can decide. The deciding user is recorded (`submissions.decided_by`). Invitations and multiple users per company are not built (see limitations). |
