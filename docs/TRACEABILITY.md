# Requirement traceability and final audit

Source: the implementation brief (the official business documentation was not available; see `docs/CONFLICTS.md` §0).
Status: **Done** = enforced in code and covered by a test; **Partial** = works with a stated gap; **Open** = not built.

## Client portal

| ID | Requirement | Status | Backend | Frontend | Tests | Limitations |
|---|---|---|---|---|---|---|
| C1 | Register / log in | Done | `app/api/auth.py`, `app/core/security.py` | `templates/auth/*`, `js/pages/auth.js` | `test_security.py::test_login_logout_and_bad_password`, `test_registration_validation` | No password reset, no e-mail verification, no login rate limit |
| C2 | Create project; upload PDF/DOCX/TXT or paste | Done | `app/api/client.py::create_project`, `app/services/documents.py` | `partials/rfp_form.html`, `js/pages/client-home.js` | `test_documents.py` (all), `test_market_flow.py` | Scanned PDFs (no text layer) are rejected; no OCR |
| C3 | Analysis: summary, requirements, deliverables, technologies, capabilities, complexity, scope | Done | `app/services/rfp_analysis.py`, `app/services/taxonomy.py` | `js/components/analysis.js` | `test_rfp_analysis.py`, `test_market_flow.py::test_full_journey` | The rule-based extractor uses a fixed vocabulary; terms outside it are missed (shown as low confidence) |
| C4 | Match against registered companies | Done | `app/services/matching.py`, `client.py::run_analysis_and_matching` | `js/components/matches.js` | `test_matching_intel.py`, `test_market_flow.py` | Word-overlap similarity, not semantic |
| C5 | Top 3 ranked, explainable scores | Done | `matching.py` (formula in docstring, breakdown in response) | match cards with breakdown and formula text | `test_score_formula_by_hand`, `test_top3_ordering_threshold_and_explanation` | Weights are product parameters, not learned |
| C6 | Why it matches, experience, data-supported gaps | Done | `matching.py::score_company` (reasons/gaps/relevant_experience) | match cards | `test_confidential_experience_hides_names`, `test_matching_never_exposes_private_company_data` | — |
| C7 | Select 1, 2 or 3 (never forced) | Done | `client.py::send` (1–3, subset of matches) | select toggles + confirmation | `test_full_journey` (1), `test_client_can_send_to_two_and_three_independently` (2), `test_send_only_to_matched_companies_and_max_three` | — |
| C8 | Independent submission per company | Done | `Submission` row per company, unique per project/company | — | `test_client_can_send_to_two_and_three_independently` | — |
| C9 | Track each submission | Done | `client.py::my_submissions`, statuses `sent/viewed/under_review/offer_submitted/declined` | `client/proposals.html`, project page | `test_full_journey`, `test_client_can_send_to_two…` | No notifications (e-mail/push) |
| C10 | Compare offers | Done | `client.py::compare_offers` | `client/compare.html`, `js/pages/client-compare.js` | `test_full_journey` | Comparison is per currency; no FX conversion between offers in different currencies |

## Company portal

| ID | Requirement | Status | Backend | Frontend | Tests | Limitations |
|---|---|---|---|---|---|---|
| K1 | Register / log in, company profile | Done | `auth.py` (creates company), `company.py::put_profile` | `company/profile.html` | `test_security.py`, `market_helpers.setup_market` | One user per company (no invitations) |
| K2 | Receive only own proposals, list + status | Done | `company.py::list_submissions`, `access.company_submission` | `company/proposals.html` (filter), dashboard | `test_full_journey` step 7 | — |
| K3 | View extracted scope | Done | `submission_for_company(detail=True)` | "Scope & requirements" tab | `test_full_journey` | — |
| K4 | Compare with own historical projects only | Done | `company_intel.similar_history`, `access.company_history` | "Historical matches" tab | `test_full_journey` (Gamma's record absent), `test_analysis_uses_only_given_history…` | Keyword similarity; Chroma is not used per company |
| K5 | Similar projects, hours, duration, team size, technologies, capabilities, complexity, confidence, risks, assumptions | Partial | `company_intel.analogy_estimate`, `ai_estimate`, manual override | "Estimation & delivery" tab | `test_analogy_estimate_is_similarity_weighted`, `test_manual_hours_and_test_price` | Risks and assumptions come from the AI work breakdown only. Without AI they are empty, and risk signals appear as warnings and recommendation conditions instead. Analogy assumes comparable project size |
| K6 | Delivery cost, suggested, minimum, break-even, profit, margin, FX scenarios | Done | `company_intel.financials` (reuses `costing.py`, `pricing.py`) | "Financial analysis" tab | `test_scoped_finance.py` | Costs in one currency; revenue assumed USD |
| K7 | Explainable GO / GO WITH CONDITIONS / NO-GO | Done | `company_intel.recommend` (rule text returned) | "Recommendation & decision" tab | `test_recommendation_rules` | Adds `INSUFFICIENT_DATA` (CONFLICTS §7) |
| K8 | Management makes the final decision | Done | Nothing automatic; `decided_by` recorded | confirmation dialogs | `test_full_journey` (status only changes on explicit offer/decline) | — |
| K9 | Submit offer or reject | Done | `company.py::submit_offer`, `decline` (once only) | decision tab, `company/offers.html` | `test_full_journey`, `test_client_can_send_to_two…` | Offers cannot be revised or withdrawn |
| K10 | Historical projects CRUD | Done | `company.py` history routes | `company/history.html`, `js/pages/company-history.js` | `test_company_isolation_of_history_costs_and_submissions`, `test_history_not_shared_for_matching_is_ignored` | — |
| K11 | Company-level cost assumptions, unverified labels | Done | `company_intel.CostAssumptions`, `company.py::put_costs` | `company/settings.html` | `test_company_overrides_and_labels`, `test_invalid_team_mix_is_rejected` | — |
| K12 | Analytics | Done | `company.py::analytics` | `company/analytics.html` (SVG bars) | `test_platform.py::test_pages_require_login_and_role` (page) | Chart.js not vendored (CONFLICTS §4) |

## Rules, data and platform

| ID | Requirement | Status | Where | Tests |
|---|---|---|---|---|
| R1 | No individual salaries, employee data, workload or capacity tracking | Done | `CostAssumptions` (band averages, `extra=forbid`); no employee tables | `test_cost_assumptions_schema_has_no_individual_fields`, `test_invalid_team_mix_is_rejected` |
| R2 | No automated accept/reject | Done | Recommendation is `advisory: true`; only explicit API calls change the decision | `test_full_journey` |
| R3 | Historical data vs AI estimates are labelled | Done | `data_kind` on analysis, matches, history, estimates; UI badges | `test_full_journey`, `test_gemini_path_with_consent…` |
| R4 | Never invent projects, capabilities, figures or matches | Done | Extractive rule-based analysis; LLM citations validated; demo data only in demo companies; seed leaves unknown fields empty | `test_rule_based_is_extractive`, `test_invented_citations_are_rejected_then_fallback` |
| R5 | Insufficient data → warning + low confidence | Done | `insufficient_history`, `INSUFFICIENT_DATA`, `fewer_than_three`, rule-based → low | `test_insufficient_data_when_company_has_no_history` |
| R6 | Internal costs and margins never visible to clients or other companies | Done | Whitelisted views (`app/api/views.py`) | `test_full_journey` (key scan on 4 client endpoints), `test_company_isolation…`, `test_matching_never_exposes…` |
| R7 | Tenant isolation (companies and clients) | Done | `app/services/access.py` (404 on foreign ids) | `test_client_isolation`, `test_company_isolation…`, `test_full_journey` step 7 |
| R8 | Demo data labelled and isolated | Done | `scripts/seed_demo.py` (`is_demo`, `source="demo"`) | Manual run (see README); labels shown in UI |
| T1 | FastAPI + Jinja2 + vanilla JS, no build step | Done | `app/web/pages.py`, `app/templates`, `app/static/js` | `test_no_frontend_build_step_or_frameworks`, `test_pages_require_login_and_role` |
| T2 | SQLAlchemy 2 + Alembic; SQLite/PostgreSQL by env var | Done (SQLite tested) | `app/db/*`, `migrations/` | `test_migrations_from_clean_database_match_models` | 
| T3 | Server-side authorization on every page and API | Done | `security.py`, `pages._guard` | `test_api_requires_login` (11 routes), `test_roles_are_enforced_server_side`, `test_pages_require_login_and_role` |
| S1 | Safe uploads (type, size, content, storage path) | Done | `documents.py` | `test_documents.py` (13 cases) |
| S2 | Secure document access | Done | `access.can_read_document`, `/projects/{id}/document` | `test_document_access` |
| S3 | AI consent disclosed and recorded | Done (marketplace) | `ConsentRecord`; UI notice | `test_consent_is_recorded`, `test_no_consent_means_no_external_call` | Legacy `/rfps/*` endpoints: CONFLICTS §8 |
| S4 | Secrets server-side; none in frontend or logs | Done | Settings via env; validation errors do not echo input | `test_frontend_has_no_secrets…`, `test_validation_errors_do_not_echo_input`, `test_env_example_has_placeholders_only` |
| S5 | CSRF, session expiry, hashed passwords, security headers | Done | `security.py`, `main.py` | `test_csrf_header_required…`, `test_expired_session_is_rejected`, `test_passwords_are_hashed`, `test_security_headers` |
| F1 | FX grid uses actual scoped cost (bug fix) | Done | `pricing.scenario_grid(cost=…)`, `/quotes/scenarios` `hours` | `test_scenario_grid_uses_scoped_cost` (hand-calculated) |
| U1 | EN/AR with RTL, strings in translation files | Done | `app/i18n/*.json`, `core/i18n.py`, CSS logical properties | `test_arabic_rtl_and_language_switch`, `test_translation_files_have_the_same_keys…` | Arabic was written without native-speaker review |
| U2 | Loading, empty, error and success states; confirmation before send/offer/decline | Done | `js/ui.js` | Checked in headless Chromium (Playwright, used outside the project) for the client and company journeys, with no console or CSP errors. Not part of `pytest`. |
| U3 | Responsive | Done | `css/app.css` media queries | Same Chromium check at 1366 px and 390 px (mobile drawer), English and Arabic RTL |

## Matching formula (approved technical detail)

`score = 100 × Σ wᵢ·sᵢ / Σ wᵢ` over applicable components: technology 0.35, capability 0.20, history 0.20,
domain 0.15, complexity 0.10. Minimum score 25 with at least one shared technology or capability. History
similarity is word-overlap cosine, normalised so 0.30 scores 1. See `app/services/matching.py`.

## Recommendation rule (approved technical detail)

NO_GO if technology coverage is below 40% or any FX/payroll scenario has a negative margin at the evaluated price.
GO_WITH_CONDITIONS if any of these holds: coverage below 80%, worst scenario below target margin, low-confidence
estimate, unverified cost assumptions, median historical overrun above 1.2, or no delivered project at the
required complexity. Otherwise GO. INSUFFICIENT_DATA if there is no hours estimate.

---

## Final audit

### A. Documentation → code
Every requirement in the brief's Sections 3, 4, 7–11 and 13 is listed above. All are Done except **K5 (Partial)**:
without AI, risks and assumptions are not itemised. Not verified against the official documentation, which was not
supplied (CONFLICTS §0).

### B. Code → documentation
Features beyond the brief, recorded as approved technical details: `INSUFFICIENT_DATA` state; manual hours override
and "price to evaluate" input; `use_for_matching` and `public_reference` flags on historical projects (so a company
controls what matching may use and show); `available_for_matching` on companies; the per-currency comparison
highlights (lowest price, shortest duration); legacy Deal Desk endpoints and `/app/` page (pre-existing, kept).
No business feature contradicts the brief.

### C. Security and isolation
- Clients cannot see other clients' data: `own_project` filters by `owner_id`; tested on 6 routes.
- Companies cannot see other companies' proposals, history or financials: `company_submission`, `own_history` and
  `company_history` filter by `company_id`; tested on read, update, delete, analyse, offer and decline.
- Internal costs and margins never appear in client responses: client views are whitelists; a recursive key scan
  over 4 client endpoints finds none of 17 private keys.
- Unselected companies cannot access a proposal or its document: tested.
- No cross-tenant reuse of private data: matching reads only profile tags and opt-in history signals (never cost);
  analysis reads only the analysing company's rows; cost overrides are copied per call (`model_copy`), and a test
  checks the global configuration is untouched.
- Open risks: legacy unauthenticated endpoints (CONFLICTS §8); no login rate limiting; SQLite session timestamps
  are stored without a timezone (handled in code).
