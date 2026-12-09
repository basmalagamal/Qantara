"""Opportunity 3 helper (T21): find the client's budget, tender type, payment terms and quote validity in an RFP.

The model only LOCATES text. Code does the rest:
- every quote must appear word for word in the RFP, otherwise it is dropped
- numbers are read from the quote by code, never taken from the model
- each result says needs_confirmation, because a person must confirm before it is used
Without a model, simple rules find the same kinds of sentences.
"""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from app.services.llm import LLMClient
from app.services.rfp import render_segments, segment_rfp

TermName = Literal["budget", "tender_type", "payment_terms", "validity"]

SYSTEM = """You find specific sentences in a client's RFP. Return JSON only.
For each field, copy ONE sentence from the RFP word for word, or null if the RFP does not say it.
Never paraphrase, never combine sentences, never invent text.
- budget_quote: the sentence stating the budget, price ceiling or indicative price
- tender_type_quote: the sentence saying how the winner is chosen (for example lowest price or best value)
- payment_terms_quote: the sentence about when the client pays (days after invoice or milestones)
- validity_quote: the sentence about how long a proposal or price must remain valid"""

RULES: dict[str, re.Pattern] = {
    "budget": re.compile(r"(budget|not to exceed|ceiling|indicative price|maximum price)", re.IGNORECASE),
    "tender_type": re.compile(r"(lowest[- ]price|lowest cost|lowest bid|best value|most advantageous|lowest[- ]priced)", re.IGNORECASE),
    "payment_terms": re.compile(r"(payment|paid|pay)\b.*\b(days|milestone)", re.IGNORECASE),
    "validity": re.compile(r"(valid|validity)\b.*\bdays", re.IGNORECASE),
}
AMOUNT = re.compile(
    r"(?:USD|US\$|\$)\s?(\d[\d,]*(?:\.\d+)?)(?:\s*(?:to|-|and)\s*(?:USD|US\$|\$)?\s?(\d[\d,]*(?:\.\d+)?))?", re.IGNORECASE)
DAYS = re.compile(r"(\d{1,3})\s*(?:calendar\s*)?days", re.IGNORECASE)


class TermsLLM(BaseModel):
    budget_quote: str | None = None
    tender_type_quote: str | None = None
    payment_terms_quote: str | None = None
    validity_quote: str | None = None


class FoundTerm(BaseModel):
    name: TermName
    quote: str
    value: dict
    verified: bool = True
    needs_confirmation: bool = True


class TermsOutcome(BaseModel):
    source: Literal["gemini", "rules"]
    terms: list[FoundTerm]
    warnings: list[str]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_in_rfp(quote: str, rfp_text: str) -> bool:
    """The quote must appear word for word (ignoring spaces, line breaks and capitals)."""
    return bool(quote.strip()) and _norm(quote) in _norm(rfp_text)


def parse_term(name: TermName, quote: str) -> dict:
    if name == "budget":
        m = AMOUNT.search(quote)
        if not m:
            return {"note": "No amount in US dollars found in the quote. Other currencies are not converted."}
        low = Decimal(m.group(1).replace(",", ""))
        high = Decimal(m.group(2).replace(",", "")) if m.group(2) else None
        return {"low_usd": float(low), "high_usd": float(high) if high is not None else None}
    if name == "tender_type":
        q = quote.lower()
        if re.search(r"lowest[- ]price|lowest cost|lowest bid|lowest[- ]priced", q):
            return {"type": "lowest_price"}
        if re.search(r"best value|most advantageous", q):
            return {"type": "best_value"}
        return {"type": "unknown"}
    days = DAYS.search(quote)
    key = "payment_days" if name == "payment_terms" else "validity_days"
    return {key: int(days.group(1))} if days else {"note": "No number of days found in the quote."}


def _sentences(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text)
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+", flat) if len(x.strip()) > 15]


def _usable(name: str, sentence: str) -> bool:
    """A budget sentence must contain an amount, and a payment or validity sentence a number of days."""
    if name == "budget":
        return bool(AMOUNT.search(sentence))
    if name in ("payment_terms", "validity"):
        return bool(DAYS.search(sentence))
    return True


def find_by_rules(rfp_text: str) -> dict[str, str | None]:
    sentences = [x for seg in segment_rfp(rfp_text) for x in _sentences(seg.text)]
    found: dict[str, str | None] = {}
    for name, pattern in RULES.items():
        found[name] = next((x for x in sentences if pattern.search(x) and _usable(name, x)), None)
    return found


def extract_terms(rfp_text: str, llm: LLMClient | None) -> TermsOutcome:
    warnings: list[str] = []
    source: Literal["gemini", "rules"] = "rules"
    quotes: dict[str, str | None]
    if llm is None:
        quotes = find_by_rules(rfp_text)
    else:
        prompt = f"RFP, one segment per line:\n<<<\n{render_segments(segment_rfp(rfp_text))}\n>>>"
        raw = llm.generate_json(SYSTEM, prompt, TermsLLM.model_json_schema())
        parsed = TermsLLM.model_validate_json(raw)
        source = "gemini"
        quotes = {
            "budget": parsed.budget_quote, "tender_type": parsed.tender_type_quote,
            "payment_terms": parsed.payment_terms_quote, "validity": parsed.validity_quote,
        }
    terms: list[FoundTerm] = []
    for name, quote in quotes.items():
        if not quote:
            continue
        if not quote_in_rfp(quote, rfp_text):
            warnings.append(f"The {name.replace('_', ' ')} text returned by the model is not in the RFP and was dropped.")
            continue
        terms.append(FoundTerm(name=name, quote=quote.strip(), value=parse_term(name, quote)))  # type: ignore[arg-type]
    return TermsOutcome(source=source, terms=terms, warnings=warnings)
