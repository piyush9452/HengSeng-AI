"""Look-ahead-bias tests for feature engineering and walk-forward evaluation."""
from datetime import date, datetime

import numpy as np
import pandas as pd
import pytest

from app.ml import walk_forward as wf
from app.ml.features import ALL_FEATURES, PRICE_FEATURES, build_feature_frame, daily_sentiment
from app.services.demo_data import demo_prices
from app.utils.timeutils import information_date


@pytest.fixture
def prices():
    return demo_prices("0700.HK", years=1, end=date(2026, 6, 30))


def test_information_date_respects_close():
    # HKEX closes 08:00 UTC: 07:59 informs today's close, 08:01 informs the next one.
    assert information_date(datetime(2026, 3, 2, 7, 59), "08:00") == date(2026, 3, 2)
    assert information_date(datetime(2026, 3, 2, 8, 1), "08:00") == date(2026, 3, 3)


def test_price_features_do_not_use_future_bars(prices):
    base = build_feature_frame(prices, None, "08:00")
    cut = 150
    t = pd.Timestamp(prices["date"].iloc[cut])
    shocked = prices.copy()
    shocked.loc[cut + 1:, ["open", "high", "low", "close"]] *= 3.0  # rewrite the future
    shocked.loc[cut + 1:, "volume"] *= 10
    after = build_feature_frame(shocked, None, "08:00")
    row_a = base[base["date"] == t][PRICE_FEATURES].to_numpy()
    row_b = after[after["date"] == t][PRICE_FEATURES].to_numpy()
    np.testing.assert_allclose(row_a, row_b)
    # ...but the target (next-day return) is the one column that must change.
    assert base[base["date"] == t]["target"].iloc[0] != after[after["date"] == t]["target"].iloc[0]


def test_post_after_close_maps_to_next_session(prices):
    days = pd.to_datetime(prices["date"])
    d0, d1 = days.iloc[100], days.iloc[101]
    sent = pd.DataFrame([
        {"observed_at": d0.to_pydatetime().replace(hour=7), "content_type": "social", "score": 0.9,
         "label": "positive", "engagement_weight": 1.0, "relevance": 1.0},
        {"observed_at": d0.to_pydatetime().replace(hour=9), "content_type": "social", "score": -0.9,
         "label": "negative", "engagement_weight": 1.0, "relevance": 1.0},
    ])
    daily = daily_sentiment(sent, days, "08:00").set_index("date")
    assert daily.loc[d0, "social_sent"] == pytest.approx(0.9)  # pre-close post only
    assert daily.loc[d1, "social_sent"] == pytest.approx(-0.9)  # after-close post rolls forward


def test_post_after_last_close_is_excluded(prices):
    days = pd.to_datetime(prices["date"])
    late = days.iloc[-1].to_pydatetime().replace(hour=12)
    sent = pd.DataFrame([{"observed_at": late, "content_type": "social", "score": 1.0, "label": "positive",
                          "engagement_weight": 1.0, "relevance": 1.0}])
    assert daily_sentiment(sent, days, "08:00").empty


def test_chronological_split_order():
    s = wf.chronological_split(400, 0.7, 0.15)
    assert 0 < s.train_end < s.val_end < s.n == 400


def test_walk_forward_only_fits_on_past(monkeypatch):
    seen = []

    class Spy:
        def fit(self, X, y):
            seen.append(len(X))
            return self

        def predict(self, X):
            return np.zeros(len(X))

    monkeypatch.setattr(wf, "make_model", lambda name, params: Spy())
    X, y = np.arange(200).reshape(-1, 1).astype(float), np.zeros(200)
    preds = wf.walk_forward_predict("spy", {}, X, y, start=150, end=200, refit_every=10)
    assert len(preds) == 50
    # Each refit trains strictly on rows before the block it predicts.
    assert seen == [150, 160, 170, 180, 190]


def test_feature_frame_has_all_columns(prices):
    df = build_feature_frame(prices, None, "08:00")
    assert set(ALL_FEATURES) <= set(df.columns)
    assert df[ALL_FEATURES].isna().sum().sum() == 0
    assert np.isnan(df["target"].iloc[-1])  # forecast row has no label


def test_metrics_directional_accuracy():
    base = np.array([100.0, 100.0, 100.0])
    actual = np.array([101.0, 99.0, 102.0])
    m = wf.price_metrics(base, actual, np.array([0.01, 0.01, -0.01]))
    assert m["directional_accuracy"] == pytest.approx(1 / 3, abs=1e-4)
    assert m["mae"] > 0 and m["rmse"] >= m["mae"]
