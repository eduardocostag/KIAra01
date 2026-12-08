"""Kiara's own lead model: learns who replies, proves itself against the rules, then blends in."""
import random

from kiara_api import lead_model
from kiara_api.hunter_research import apply_lead_tier
from kiara_api.lead_model import ACTIVE_MODEL, adjust, auc, features, fit, predict, train
from kiara_api.learning import lead_examples, model_note


def _examples(count=200, seed=7, rule_knows=False):
    """Synthetic outcomes: businesses with WhatsApp and many reviews answer far more often."""
    rng = random.Random(seed)
    rows = []
    for index in range(count):
        data = {"whatsapp_url": "https://wa.me/5519999999999" if rng.random() < 0.5 else "",
                "user_rating_count": rng.choice([0, 5, 40, 300]), "rating": rng.choice([3.0, 4.2, 4.8]),
                "website_status": rng.choice(["present", "not_listed"]), "lead_tier": "confirmed"}
        chance = 0.08 + 0.45 * bool(data["whatsapp_url"]) + 0.2 * (data["user_rating_count"] >= 40)
        label = int(rng.random() < chance)
        rule = (80 if label else 20) if rule_knows else rng.randint(0, 100)
        rows.append({"at": f"2026-{1 + index // 20:02d}-{1 + index % 20:02d}", "features": features(data, "google_maps"),
                     "label": label, "rule": rule})
    return rows


def test_features_are_business_traits_only_between_zero_and_one():
    row = features({"whatsapp_url": "https://wa.me/1", "user_rating_count": 5000, "rating": 4.9, "phone": "+5519",
                    "title": "Padaria", "followers_count": 10**9, "buying_signals": {"meta_ads": True}}, "instagram")
    assert all(0.0 <= value <= 1.0 for value in row.values())
    assert row["whatsapp"] == 1.0 and row["ads"] == 1.0 and row["instagram"] == 1.0
    assert not any(name in row for name in ("phone", "title", "name", "url"))


def test_auc_ranks_and_handles_ties():
    assert auc([0.9, 0.8, 0.1, 0.2], [1, 1, 0, 0]) == 1.0
    assert auc([0.5, 0.5], [1, 0]) == 0.5
    assert auc([0.1, 0.2], [0, 0]) is None


def test_model_learns_that_whatsapp_answers_more():
    rows = _examples()
    weights = train([(row["features"], row["label"]) for row in rows])
    assert weights["whatsapp"] > 0.5
    assert auc([predict(weights, row["features"]) for row in rows], [row["label"] for row in rows]) > 0.7


def test_needs_enough_examples_and_two_workspaces():
    assert fit(_examples(30), workspaces=3) is None
    assert fit(_examples(), workspaces=1) is None


def test_model_goes_active_only_when_it_beats_the_rules():
    beaten = fit(_examples(rule_knows=False), workspaces=3)
    assert beaten["status"] == "active" and beaten["metrics"]["model_auc"] > beaten["metrics"]["rule_auc"]
    kept = fit(_examples(rule_knows=True), workspaces=3)
    assert kept["status"] == "shadow"  # the rules already rank perfectly: the model stays in test


def test_adjust_blends_only_with_an_active_model():
    data = {"whatsapp_url": "https://wa.me/1", "user_rating_count": 300, "lead_tier": "confirmed"}
    assert adjust(data, "google_maps", 50) == (50, None)
    model = fit(_examples(), workspaces=3)
    token = ACTIVE_MODEL.set({**model, "status": "shadow"})
    try:
        assert adjust(data, "google_maps", 50) == (50, None)
        ACTIVE_MODEL.set({**model, "status": "active"})
        score, reason = adjust(data, "google_maps", 50)
        assert score > 50 and reason == "Parecido com os leads que mais respondem"
        assert adjust({"lead_tier": "confirmed"}, "google_maps", 50)[0] < 50
    finally:
        ACTIVE_MODEL.reset(token)


def test_search_card_keeps_the_rule_score_apart_when_the_model_adjusts():
    model = {**fit(_examples(), workspaces=3), "status": "active"}
    item = {"source": "google_maps", "title": "Padaria", "url": "https://maps.google.com/?cid=1",
            "public_data": {"whatsapp_url": "https://wa.me/5519999999999", "phone": "+5519999999999", "user_rating_count": 300}}
    apply_lead_tier(item, "confirmed")
    without = item["public_data"]["lead_score"]
    assert item["public_data"]["rule_score"] == without
    token = ACTIVE_MODEL.set(model)
    try:
        apply_lead_tier(item, "confirmed")
    finally:
        ACTIVE_MODEL.reset(token)
    data = item["public_data"]
    assert data["rule_score"] == without and data["lead_score"] != without
    assert data["temperature"] in {"hot", "warm", "cold"}


def test_outcome_rows_become_examples_with_the_pure_rule_score():
    rows = [{"source": "google_maps", "first_at": "2026-11-01", "answered": True,
             "public_data": {"whatsapp_url": "https://wa.me/1", "lead_score": 90, "rule_score": 70}},
            {"source": "instagram", "first_at": "2026-11-02", "answered": False, "public_data": {"lead_score": 40}}]
    examples = lead_examples(rows)
    assert [item["label"] for item in examples] == [1, 0] and [item["rule"] for item in examples] == [70, 40]


def test_vault_note_explains_progress():
    assert "Juntando exemplos" in model_note(None)
    model = fit(_examples(), workspaces=3)
    note = model_note(model)
    assert "whatsapp" in note and str(model["metrics"]["model_auc"]) in note
    assert lead_model.MODEL_NAME
