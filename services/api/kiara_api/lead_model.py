"""Kiara's own lead model: learns from real CRM outcomes which leads answer, on top of the fixed rules.

The lead score on each search result comes from fixed rules (lead_fit + tier + specialty). This module learns
from what actually happened after salespeople approached leads found by Kiara:

- positive: the lead replied, or moved to qualified / opportunity / won;
- negative: approached at least NEGATIVE_AFTER_DAYS ago and none of that happened.

Only business traits Kiara sees at search time go in (WhatsApp, reviews, website, ads, source, tier...): no
names, phones, texts or workspace ids. Training pools every workspace (the result is only weights, like the
general patterns) and needs data from at least MIN_WORKSPACES workspaces.

It runs in shadow first. Each learning tick trains on the older 75% of the examples and tests on the newest 25%
against the fixed-rule score. The model only starts adjusting the scores ("active") when it ranks the newest
leads clearly better than the rules (AUC margin), and it goes back to shadow on its own if a later tick says
otherwise. Even active, the rules keep most of the weight, so a lead is never scored by the model alone.
Pure Python (logistic regression): no new dependency on the API.
"""
from __future__ import annotations

import contextvars
import math
from typing import Any

MODEL_NAME = "lead_reply"
NEGATIVE_AFTER_DAYS = 10
MIN_SAMPLES = 60
MIN_POSITIVES = 10
MIN_WORKSPACES = 2
MIN_TEST = 30
MIN_TEST_POSITIVES = 6
AUC_MARGIN = 0.03         # the model must beat the rules by this much on the newest leads to be used
MODEL_WEIGHT = 0.4        # share of the final score when active; the rules keep the rest
EPOCHS = 400
MAX_EXAMPLES = 4000       # the most recent ones: keeps a tick to a few seconds
LEARNING_RATE = 0.3
L2 = 0.01

# The active model for the search being run (set by the hunter from the learning hints).
ACTIVE_MODEL: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar("lead_model_active", default=None)


def features(data: dict[str, Any], source: str = "") -> dict[str, float]:
    """Business traits known when the search scores the lead (nothing that identifies anyone)."""
    reviews = data.get("user_rating_count")
    rating = data.get("rating")
    quality = data.get("website_quality_score")
    signals = data.get("buying_signals") if isinstance(data.get("buying_signals"), dict) else {}
    followers = data.get("followers_count")
    days = data.get("days_since_post")
    website = data.get("website_status")
    phone_kind = data.get("phone_kind") or ""
    tier = data.get("lead_tier") or ""
    return {
        "whatsapp": float(bool(data.get("whatsapp_url"))),
        "mobile": float(phone_kind == "celular"),
        "landline": float(phone_kind == "fixo"),
        "email": float(bool(data.get("email"))),
        "reviews": min(math.log10(1 + reviews) / 3, 1.0) if isinstance(reviews, (int, float)) and reviews > 0 else 0.0,
        "rating_high": float(isinstance(rating, (int, float)) and rating >= 4.5),
        "rating_low": float(isinstance(rating, (int, float)) and 0 < rating < 3.5),
        "no_website": float(website in {"not_listed", "absent", "missing", "none"}),
        "weak_website": float(isinstance(quality, (int, float)) and quality < 50),
        "has_website": float(website == "present"),
        "ads": float(bool(signals.get("meta_ads") or signals.get("google_ads"))),
        "signals": min(sum(bool(value) for value in signals.values()) / 3, 1.0),
        "followers": min(math.log10(1 + followers) / 5, 1.0) if isinstance(followers, (int, float)) and followers > 0 else 0.0,
        "active_poster": float(isinstance(days, int) and days <= 31),
        "specialty": float(data.get("specialty_match") is True),
        "confirmed": float(tier == "confirmed"),
        "probable": float(tier == "probable"),
        "maps": float(source == "google_maps"),
        "instagram": float(source == "instagram"),
        "facebook": float(source == "facebook"),
    }


def _sigmoid(value: float) -> float:
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, value))))


def predict(weights: dict[str, float], row: dict[str, float]) -> float:
    return _sigmoid(weights.get("_bias", 0.0) + sum(weights.get(name, 0.0) * value for name, value in row.items()))


def train(samples: list[tuple[dict[str, float], int]]) -> dict[str, float]:
    """Logistic regression with balanced classes (a reply is rarer than silence) and L2 shrinkage."""
    names = sorted({name for row, _ in samples for name in row})
    weights = {name: 0.0 for name in names}
    weights["_bias"] = 0.0
    positives = sum(label for _, label in samples)
    negatives = len(samples) - positives
    if not positives or not negatives:
        return weights
    class_weight = {1: len(samples) / (2 * positives), 0: len(samples) / (2 * negatives)}
    for _ in range(EPOCHS):
        gradient = dict.fromkeys(weights, 0.0)
        for row, label in samples:
            error = (predict(weights, row) - label) * class_weight[label]
            gradient["_bias"] += error
            for name, value in row.items():
                if value:
                    gradient[name] += error * value
        for name in weights:
            shrink = L2 * weights[name] if name != "_bias" else 0.0
            weights[name] -= LEARNING_RATE * (gradient[name] / len(samples) + shrink)
    return {name: round(value, 5) for name, value in weights.items()}


def auc(scores: list[float], labels: list[int]) -> float | None:
    """Chance that a random positive is ranked above a random negative (ties count half)."""
    pairs = sorted(zip(scores, labels, strict=True), key=lambda pair: pair[0])
    positives = sum(labels)
    negatives = len(labels) - positives
    if not positives or not negatives:
        return None
    rank_sum, index = 0.0, 0
    while index < len(pairs):
        end = index
        while end + 1 < len(pairs) and pairs[end + 1][0] == pairs[index][0]:
            end += 1
        average_rank = (index + end) / 2 + 1
        rank_sum += average_rank * sum(label for _, label in pairs[index:end + 1])
        index = end + 1
    return (rank_sum - positives * (positives + 1) / 2) / (positives * negatives)


def fit(examples: list[dict[str, Any]], workspaces: int) -> dict[str, Any] | None:
    """examples: {"at": sortable time, "features": ..., "label": 0/1, "rule": the fixed-rule score}.

    Returns the model to store (weights, metrics, status) or None when there is not enough to learn from yet.
    """
    positives = sum(item["label"] for item in examples)
    if len(examples) < MIN_SAMPLES or positives < MIN_POSITIVES or workspaces < MIN_WORKSPACES:
        return None
    ordered = sorted(examples, key=lambda item: item["at"])[-MAX_EXAMPLES:]
    cut = int(len(ordered) * 0.75)
    older, newest = ordered[:cut], ordered[cut:]
    trial = train([(item["features"], item["label"]) for item in older])
    labels = [item["label"] for item in newest]
    model_auc = auc([predict(trial, item["features"]) for item in newest], labels)
    rule_auc = auc([float(item["rule"] or 0) for item in newest], labels)
    tested = len(newest) >= MIN_TEST and sum(labels) >= MIN_TEST_POSITIVES and model_auc is not None and rule_auc is not None
    active = bool(tested and model_auc >= rule_auc + AUC_MARGIN)
    return {
        "name": MODEL_NAME,
        "status": "active" if active else "shadow",
        "weights": train([(item["features"], item["label"]) for item in ordered]),
        "metrics": {"model_auc": None if model_auc is None else round(model_auc, 4),
                    "rule_auc": None if rule_auc is None else round(rule_auc, 4),
                    "test_samples": len(newest), "test_positives": sum(labels)},
        "samples": len(examples), "positives": positives, "workspaces": workspaces,
    }


def adjust(data: dict[str, Any], source: str, rule_score: int) -> tuple[int, str | None]:
    """With an active model, blend its view into the rule score; returns (score, reason for the card)."""
    model = ACTIVE_MODEL.get()
    if not model or model.get("status") != "active" or not isinstance(model.get("weights"), dict):
        return rule_score, None
    learned = round(100 * predict(model["weights"], features(data, source)))
    score = max(0, min(100, round((1 - MODEL_WEIGHT) * rule_score + MODEL_WEIGHT * learned)))
    reason = "Parecido com os leads que mais respondem" if learned >= 65 else None
    return score, reason
