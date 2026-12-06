"""Chronological splits, walk-forward evaluation and metrics.

Protocol (per asset)
--------------------
1. Rows are ordered by date. Train = first ``train_frac``; validation = next
   ``val_frac``; test = remainder. No shuffling anywhere.
2. Hyper-parameters (a small grid per model family) are chosen by
   walk-forward MAE on the validation block, fitting only on rows before each
   prediction.
3. Model selection *across* families also uses validation MAE, so the test
   block is never used for any choice.
4. The test block is evaluated by expanding-window walk-forward: refit on all
   rows before block start, predict the next ``refit_every`` rows, repeat.
5. Training rows at time i only include targets close[j+1] with j+1 <= i, so
   every label used for fitting was observable when the prediction was made.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.ml.models import make_model


@dataclass
class Split:
    train_end: int  # exclusive index
    val_end: int  # exclusive index
    n: int


def chronological_split(n: int, train_frac: float, val_frac: float) -> Split:
    train_end = int(n * train_frac)
    val_end = int(n * (train_frac + val_frac))
    if train_end < 60 or val_end - train_end < 10 or n - val_end < 10:
        raise ValueError(f"Not enough history for train/val/test ({n} labelled rows)")
    return Split(train_end, val_end, n)


def walk_forward_predict(name: str, params: dict, X: np.ndarray, y: np.ndarray,
                         start: int, end: int, refit_every: int) -> np.ndarray:
    preds = np.empty(end - start)
    for block_start in range(start, end, refit_every):
        block_end = min(block_start + refit_every, end)
        model = make_model(name, params)
        model.fit(X[:block_start], y[:block_start])
        preds[block_start - start: block_end - start] = model.predict(X[block_start:block_end])
    return preds


def price_metrics(base_close: np.ndarray, actual_close: np.ndarray, pred_return: np.ndarray) -> dict:
    pred_close = base_close * np.exp(pred_return)
    err = pred_close - actual_close
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err ** 2)))
    mape = float(np.mean(np.abs(err) / np.abs(actual_close)) * 100)
    actual_dir = np.sign(actual_close - base_close)
    pred_dir = np.sign(pred_return)
    mask = (pred_dir != 0) & (actual_dir != 0)
    dir_acc = float(np.mean(pred_dir[mask] == actual_dir[mask])) if mask.any() else None
    return {
        "mae": round(mae, 6), "rmse": round(rmse, 6), "mape": round(mape, 4),
        "directional_accuracy": None if dir_acc is None else round(dir_acc, 4),
        "directional_n": int(mask.sum()), "n": int(len(actual_close)),
    }


def tune_on_validation(name: str, grid: list[dict], X, y, split: Split, refit_every: int,
                       base_close, next_close) -> tuple[dict, dict]:
    best_params, best_metrics = grid[0], None
    for params in grid:
        p = walk_forward_predict(name, params, X, y, split.train_end, split.val_end, max(refit_every, 10))
        m = price_metrics(base_close[split.train_end:split.val_end], next_close[split.train_end:split.val_end], p)
        if best_metrics is None or m["mae"] < best_metrics["mae"]:
            best_params, best_metrics = params, m
    return best_params, best_metrics  # type: ignore[return-value]


def shrunk_confidence(hit_rate: float | None, n: int, prior_n: int = 30) -> float | None:
    """Directional hit rate shrunk toward 50% for small samples."""
    if hit_rate is None:
        return None
    return round(0.5 + (hit_rate - 0.5) * n / (n + prior_n), 4)


def dates_of(df: pd.DataFrame, a: int, b: int):
    return df["date"].iloc[a].date(), df["date"].iloc[b - 1].date()
