"""Shared setup for marketplace tests: three companies with their own profiles and history, one client."""

RFP = """1. Background
Our retail chain needs a bilingual online store with Arabic right-to-left support.

2. Requirements
2.1 The system shall provide a storefront with product search and a shopping cart.
2.2 The system must support card payments through a payment gateway with refunds.
2.3 Administrators should be able to manage products and orders with role-based permissions.
2.4 The platform shall provide a sales dashboard with CSV export for managers.
2.5 The frontend must be built with React and the backend with Python.

3. Deliverables
3.1 We expect source code, user documentation and training for staff at handover.
"""

ALPHA_PROFILE = {"name": "Alpha Commerce", "description": "E-commerce studio", "country": "EG", "website": "",
                 "industries": ["retail"], "technologies": ["React", "Python", "payments", "search", "ecommerce", "arabic-rtl"],
                 "capabilities": ["web-development", "ecommerce", "dashboards-reporting", "security-compliance",
                                  "localization"], "available_for_matching": True}
BETA_PROFILE = {"name": "Beta Mobile", "description": "Mobile apps", "country": "EG", "website": "",
                "industries": ["logistics"], "technologies": ["flutter", "maps", "payments"],
                "capabilities": ["mobile-development"], "available_for_matching": True}
GAMMA_PROFILE = {"name": "Gamma Data", "description": "Dashboards", "country": "EG", "website": "",
                 "industries": ["retail"], "technologies": ["python", "data-analytics", "react"],
                 "capabilities": ["dashboards-reporting", "web-development"], "available_for_matching": True}

ALPHA_HISTORY = [
    {"name": "Bilingual furniture online store", "description": "Storefront with search, cart, card payments, Arabic RTL",
     "technologies": ["react", "payments", "search", "ecommerce"], "industry": "retail", "complexity": "high",
     "estimated_hours": 800, "actual_hours": 950, "duration_weeks": 20, "team_size": 5, "outcome": "delivered",
     "historical_cost": 123456, "public_reference": True},
    {"name": "Payment gateway for ticketing", "description": "Card payments, refunds and webhooks",
     "technologies": ["payments", "python"], "industry": "hospitality", "complexity": "low",
     "estimated_hours": 160, "actual_hours": 200, "duration_weeks": 6, "team_size": 2, "outcome": "delivered",
     "historical_cost": 22222},
    {"name": "Retail sales dashboard", "description": "Sales dashboard with CSV export for managers",
     "technologies": ["react", "python"], "industry": "retail", "complexity": "medium",
     "estimated_hours": 300, "actual_hours": 330, "duration_weeks": 10, "team_size": 3, "outcome": "delivered",
     "historical_cost": 33333},
]
GAMMA_HISTORY = [
    {"name": "Secret analytics platform", "description": "Dashboards and CSV export for a retail group",
     "technologies": ["python", "react"], "industry": "retail", "complexity": "medium",
     "estimated_hours": 400, "actual_hours": 520, "duration_weeks": 14, "team_size": 4, "outcome": "delivered_late",
     "historical_cost": 987654, "public_reference": False},
]

PRIVATE_KEYS = {"cost", "costs", "margin", "margin_pct", "company_analysis", "financials", "historical_cost",
                "cost_assumptions", "delivery_cost", "break_even_price_usd", "minimum_price_usd", "expected_profit",
                "expected_margin_pct", "decision_note", "fx_scenarios", "suggested_price_usd", "actual_hours"}


def all_keys(obj) -> set[str]:
    keys: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            keys.add(k)
            keys |= all_keys(v)
    elif isinstance(obj, list):
        for v in obj:
            keys |= all_keys(v)
    return keys


def setup_market(market):
    alpha = market.register("company", "alpha@example.com", company_name="Alpha")
    beta = market.register("company", "beta@example.com", company_name="Beta")
    gamma = market.register("company", "gamma@example.com", company_name="Gamma")
    for c, profile, history in ((alpha, ALPHA_PROFILE, ALPHA_HISTORY), (beta, BETA_PROFILE, []),
                                (gamma, GAMMA_PROFILE, GAMMA_HISTORY)):
        assert c.put("/api/v1/company/profile", json=profile).status_code == 200
        for h in history:
            assert c.post("/api/v1/company/history", json=h).status_code == 201
    client = market.register("client", "client@example.com", organization="Retail Group")
    return client, alpha, beta, gamma


def create_project(client, text=RFP, consent=False, title="Online store"):
    r = client.post("/api/v1/client/projects", data={"title": title, "text": text, "ai_consent": str(consent).lower()})
    assert r.status_code == 201, r.text
    return r.json()
