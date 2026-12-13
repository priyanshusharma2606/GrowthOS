"""Ask GrowthOS: held-out paraphrases, rejection, entities and consistency with the dashboard."""
import pytest

from growthos import analytics as A
from growthos import assistant as AS
from growthos import db

HELD_OUT = {  # not in the training set
    "top_contribution": ["Which SKU delivered the most contribution profit in November?", "what is our single most profitable item"],
    "top_units_revenue": ["What was the top-selling SKU by volume?", "which product moved the most units"],
    "compare_sku_channels": ["How does the Kesari ubtan face wash compare between Amazon and Blinkit?",
                             "channel by channel economics for the barrier repair cream"],
    "weakest_channel": ["Why does our lowest margin channel lag the others?", "which sales channel has the poorest margin"],
    "discount_effect": ["When we gave 10% off did we make more money?", "did the 30% black friday promotion earn more"],
    "stockout_risk": ["Which SKUs might stock out over the next two weeks?", "what should we replenish urgently"],
    "marketing_test": ["Where would an extra ₹15,000 of ads be best tested?", "suggest a marketing experiment for 20k"],
    "period_compare": ["How did October 2026 compare with September 2026?", "show me month on month change"],
    "brand_decline": ["Which brand saw the steepest drop in contribution?", "what brand declined most versus last month"],
    "loss_makers": ["Which listings are unprofitable once advertising is included?", "what products make a loss after ad spend"],
}


@pytest.mark.parametrize("intent,q", [(i, q) for i, qs in HELD_OUT.items() for q in qs])
def test_held_out_paraphrases(intent, q):
    assert AS.model().predict(q)[0] == intent


def test_held_out_accuracy_reported():
    qs = [(i, q) for i, l in HELD_OUT.items() for q in l]
    acc = sum(AS.model().predict(q)[0] == i for i, q in qs) / len(qs)
    assert acc >= 0.9


@pytest.mark.parametrize("q", ["what's the weather in Mumbai", "write a haiku about cats", "DROP TABLE daily_sales;",
                               "import os; os.remove('x')", "who is the prime minister"])
def test_out_of_scope_rejected(conn, q):
    a = AS.ask(conn, q, db.Scope())
    assert not a.supported and a.choices


def test_all_examples_answer(conn):
    for q in AS.EXAMPLES:
        a = AS.ask(conn, q, db.Scope())
        assert a.supported, q
        assert a.conclusion and a.scope and a.next_step and a.caveat


def test_answer_matches_dashboard(conn):
    s = db.Scope()
    a = AS.ask(conn, "Which product generated the highest contribution profit?", s)
    lead = A.leaders(A.sku_table(conn, s))["contribution"]
    assert lead["product_name"] in a.conclusion
    from growthos.formatting import inr
    assert inr(lead["contribution_paise"]) in a.conclusion
    d = AS.ask(conn, "Did 20% discounts increase contribution or just volume?", s)
    assert inr(A.discount_analysis(conn, s, 2000)["summary"]["contribution_gap"]) in d.conclusion


def test_filters_honoured_and_overrides_displayed(conn):
    s = db.Scope(brands=("Neelam Botanica",))
    a = AS.ask(conn, "Which product generated the highest contribution profit?", s)
    assert "Neelam" in a.conclusion and a.overrides == []
    b = AS.ask(conn, "Which Kesari product generated the highest contribution profit in October 2026?", s)
    assert "Kesari" in b.conclusion
    assert any("Brand → Kesari Labs" in o for o in b.overrides) and any("October 2026" in o for o in b.overrides)


def test_entities_ambiguous_and_unknown(conn):
    a = AS.ask(conn, "compare the ₹299 product across channels", db.Scope())
    assert not a.supported and len(a.choices) >= 2
    u = AS.ask(conn, "compare the 299 face wash on flipkart", db.Scope())
    assert not u.supported and "No match" in u.conclusion
    k = AS.ask(conn, "compare channels for XYZ-FW-09", db.Scope())
    assert not k.supported and "No match" in k.conclusion


def test_budget_and_tier_extraction():
    p = db.products(db.connect(db.DB_PATH)) if db.DB_PATH.exists() else None
    import pandas as pd
    prods = pd.DataFrame([{"sku": "AUR-FW-01", "product_name": "Aurelia Neem & Tulsi Face Wash", "mrp_paise": 29900,
                           "category": "Face Wash", "brand": "Aurelia Naturals"}])
    e = AS.extract("where should we put ₹25,000 of ads", prods)
    assert e.budget_paise == 25_000_00
    assert AS.extract("test 15k in marketing", prods).budget_paise == 15_000_00
    assert AS.extract("did 30% off work", prods).tier_bps == 3000
    assert AS.extract("next 7 days stock", prods).horizon == 7
    assert AS.extract("compare the ₹299 face wash", prods).skus == ["AUR-FW-01"]


def test_changing_fixture_changes_answer(mutable_db):
    s = db.Scope()
    before = AS.ask(mutable_db, "Which product generated the highest contribution profit?", s).conclusion
    mutable_db.execute("UPDATE daily_sales SET ad_paise = 0 WHERE sku = 'NEE-MO-02' AND day BETWEEN '2026-11-01' AND '2026-11-30'")
    mutable_db.execute("UPDATE daily_sales SET gross_paise = gross_paise * 3 WHERE sku = 'NEE-MO-02' AND day BETWEEN '2026-11-01' AND '2026-11-30'")
    mutable_db.commit()
    after = AS.ask(mutable_db, "Which product generated the highest contribution profit?", s).conclusion
    assert before != after and "Hyaluronic" in after
