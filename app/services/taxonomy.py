"""A small controlled vocabulary so 'ReactJS', 'react.js' and 'React' count as the same technology.

Used by the rule-based RFP extractor and to normalise tags on both sides of the matching engine.
Unknown tags are kept (lower-cased); the vocabulary only merges spelling variants.
"""
from __future__ import annotations

import re

TECHNOLOGIES: dict[str, list[str]] = {
    "python": ["python", "django", "flask", "fastapi"],
    "javascript": ["javascript", "js", "node", "nodejs", "node.js", "express"],
    "typescript": ["typescript"],
    "react": ["react", "reactjs", "react.js", "next.js", "nextjs"],
    "angular": ["angular"],
    "vue": ["vue", "vuejs", "vue.js", "nuxt"],
    "java": ["java", "spring", "spring boot"],
    "dotnet": [".net", "dotnet", "c#", "asp.net"],
    "php": ["php", "laravel", "symfony"],
    "mobile": ["mobile app", "mobile application", "ios", "android", "flutter", "react native", "kotlin", "swift"],
    "postgresql": ["postgresql", "postgres"],
    "mysql": ["mysql", "mariadb"],
    "mongodb": ["mongodb", "mongo"],
    "cloud": ["aws", "azure", "gcp", "google cloud", "cloud hosting", "cloud"],
    "docker": ["docker", "kubernetes", "k8s", "containers"],
    "payments": ["payment", "payments", "payment gateway", "card payments", "checkout", "stripe", "paymob"],
    "maps": ["maps", "map", "gps", "geolocation", "live map"],
    "search": ["search", "elasticsearch", "full-text search"],
    "ai-ml": ["machine learning", "ml", "artificial intelligence", "ai", "llm", "nlp", "computer vision"],
    "data-analytics": ["analytics", "data warehouse", "etl", "bi", "power bi", "data pipeline"],
    "arabic-rtl": ["arabic", "rtl", "right-to-left", "bilingual", "عربي", "العربية"],
    "api-integration": ["api", "apis", "integration", "webhook", "webhooks", "rest", "graphql", "erp integration"],
    "ecommerce": ["ecommerce", "e-commerce", "online store", "storefront", "shopping cart", "cart"],
    "sms-notifications": ["sms", "push notifications", "notifications", "email notifications"],
}

CAPABILITIES: dict[str, list[str]] = {
    "web-development": ["web app", "web application", "website", "portal", "web portal", "frontend", "backend"],
    "mobile-development": ["mobile app", "mobile application", "ios", "android", "flutter"],
    "ui-ux-design": ["ui", "ux", "user experience", "design system", "wireframe", "prototype", "accessibility"],
    "dashboards-reporting": ["dashboard", "dashboards", "reporting", "reports", "kpi", "csv export", "export"],
    "systems-integration": ["integration", "integrate", "api", "erp", "crm", "webhook", "third-party"],
    "security-compliance": ["security", "compliance", "gdpr", "iso 27001", "penetration", "encryption", "audit log",
                            "role-based", "roles", "permissions", "authentication", "sso"],
    "data-engineering": ["data migration", "etl", "data pipeline", "data warehouse", "analytics"],
    "ai-ml": ["machine learning", "artificial intelligence", "ai model", "llm", "nlp", "chatbot"],
    "devops-cloud": ["devops", "ci/cd", "hosting", "deployment", "aws", "azure", "kubernetes", "docker"],
    "qa-testing": ["testing", "qa", "quality assurance", "test automation", "uat"],
    "maintenance-support": ["maintenance", "technical support", "post-launch support", "sla", "warranty", "helpdesk"],
    "ecommerce": ["ecommerce", "e-commerce", "online store", "storefront", "checkout", "cart"],
    "localization": ["arabic", "bilingual", "rtl", "right-to-left", "localization", "localisation", "translation"],
}

INDUSTRIES: dict[str, list[str]] = {
    "retail": ["retail", "store", "shop", "ecommerce", "e-commerce", "furniture", "fashion"],
    "finance": ["bank", "banking", "fintech", "finance", "insurance", "loan", "wallet"],
    "healthcare": ["health", "healthcare", "hospital", "clinic", "patient", "medical", "pharmacy"],
    "education": ["education", "school", "university", "student", "learning", "lms", "course"],
    "government": ["government", "ministry", "municipal", "public sector", "agency", "federal", "citizen"],
    "logistics": ["logistics", "courier", "delivery", "fleet", "shipping", "warehouse", "dispatch"],
    "hospitality": ["restaurant", "hotel", "tourism", "travel", "booking", "events", "ticketing"],
    "real-estate": ["real estate", "property", "construction"],
    "telecom": ["telecom", "telecommunications", "mobile operator"],
    "manufacturing": ["manufacturing", "factory", "industrial", "production line"],
}


def _pattern(alias: str) -> re.Pattern:
    escaped = re.escape(alias.lower())
    return re.compile(rf"(?<![\w.#+]){escaped}(?![\w#+])")


_COMPILED = {
    name: {key: [_pattern(a) for a in aliases] for key, aliases in vocab.items()}
    for name, vocab in (("tech", TECHNOLOGIES), ("cap", CAPABILITIES), ("ind", INDUSTRIES))
}


def find_terms(text: str, vocab: str) -> dict[str, int]:
    """Canonical term -> number of mentions in the text."""
    low = text.lower()
    found: dict[str, int] = {}
    for key, patterns in _COMPILED[vocab].items():
        hits = sum(len(p.findall(low)) for p in patterns)
        if hits:
            found[key] = hits
    return found


def normalize_tag(tag: str, vocab: str = "tech") -> str:
    """Map a free-text tag to its canonical name if it is a known alias."""
    low = tag.strip().lower()
    table = {"tech": TECHNOLOGIES, "cap": CAPABILITIES, "ind": INDUSTRIES}[vocab]
    for key, aliases in table.items():
        if low == key or low in aliases:
            return key
    return low


def normalize_tags(tags: list[str], vocab: str = "tech") -> set[str]:
    return {normalize_tag(t, vocab) for t in tags if t and t.strip()}
