"""Model zoo: naive baseline, Random Forest, XGBoost (all predict next log-return)."""
from __future__ import annotations

from typing import Protocol

import numpy as np
from sklearn.ensemble import RandomForestRegressor

from app.core.logging import get_logger

log = get_logger("models")

try:
    from xgboost import XGBRegressor

    XGB_AVAILABLE = True
except Exception as exc:  # missing libomp etc.
    XGBRegressor = None  # type: ignore[assignment]
    XGB_AVAILABLE = False
    log.warning("XGBoost unavailable: %s", exc)


class Regressor(Protocol):
    def fit(self, X, y): ...
    def predict(self, X): ...


class PreviousCloseBaseline:
    """Predicts zero return, i.e. Close(t+1) = Close(t) (random-walk benchmark)."""

    def fit(self, X, y):
        return self

    def predict(self, X):
        return np.zeros(len(X))


MODEL_GRIDS: dict[str, list[dict]] = {
    "baseline": [{}],
    "random_forest": [
        {"n_estimators": 150, "max_depth": 3, "min_samples_leaf": 10},
        {"n_estimators": 150, "max_depth": 5, "min_samples_leaf": 10},
    ],
    "xgboost": [
        {"n_estimators": 200, "max_depth": 2, "learning_rate": 0.03},
        {"n_estimators": 200, "max_depth": 3, "learning_rate": 0.03},
    ],
}


def available_models() -> list[str]:
    return [m for m in MODEL_GRIDS if m != "xgboost" or XGB_AVAILABLE]


def make_model(name: str, params: dict) -> Regressor:
    if name == "baseline":
        return PreviousCloseBaseline()
    if name == "random_forest":
        return RandomForestRegressor(random_state=42, n_jobs=-1, **params)
    if name == "xgboost":
        if not XGB_AVAILABLE:
            raise RuntimeError("xgboost is not installed")
        return XGBRegressor(
            subsample=0.8, colsample_bytree=0.8, reg_lambda=1.0, random_state=42,
            n_jobs=2, verbosity=0, **params,
        )
    raise ValueError(name)


def feature_importance(model, features: list[str]) -> dict[str, float]:
    imp = getattr(model, "feature_importances_", None)
    if imp is None:
        return {}
    return {f: round(float(v), 5) for f, v in sorted(zip(features, imp, strict=True), key=lambda kv: -kv[1])}
