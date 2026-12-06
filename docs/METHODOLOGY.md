# Model & sentiment methodology

## 1. Sentiment scoring

| Text | Model | Why |
|---|---|---|
| English (news titles/excerpts, English posts) | **FinBERT** (`ProsusAI/finbert`) when `requirements-nlp.txt` is installed | Domain-tuned on financial text |
| Traditional Chinese / Cantonese (LIHKG, HK Telegram), Korean (Naver) | **Multilingual financial lexicon** (`app/ml/sentiment_model.py`) | FinBERT is English-only; applying it to Cantonese slang or Korean boards would be invalid |
| English, FinBERT not installed | Lexicon (`lexicon-en`) | Transparent fallback |

Every stored `sentiment_results` row records the model that produced it, and the UI shows it per post.

* Document score: `s = p_positive − p_negative ∈ [−1, 1]`. Labels with |s| < 0.15 collapse to *neutral*.
* The lexicon handles simple negation (`not`, `唔/不/冇/未`, `안/못`). Confidence grows with the amount of matched evidence. The negation handling is deliberately simple; see Limitations.
* News is scored on the **original title + excerpt**, never on the AI-generated summary.

### Engagement-weighted sentiment

```
w = (1 + ln(1 + likes + 2·reposts + replies + views/100))
    × (1 + 0.5 · min(log10(1 + followers), 6) / 6)
w = clip(w, 1, 10)

EW sentiment = Σ wᵢ·rᵢ·sᵢ / Σ wᵢ·rᵢ        (rᵢ = ticker relevance: 1.0 source-specific board, 0.8 alias match)
```

Logarithms make influence sub-linear. The reach term is capped at 1M followers (max ×1.5), and the overall clip at 10× means one viral account cannot dominate an asset.

**Overall sentiment** = 0.6 × EW social + 0.4 × news. If only one is available, that one is used. Direction: > +0.10 bullish, < −0.10 bearish.

## 2. Prediction target

Predict the **next trading session's close**, `Close(t+1)`. Models are trained on the log return `y_t = ln(Close(t+1)/Close(t))`, which is roughly stationary, and the prediction is mapped back to price: `Ĉ(t+1) = Close(t)·exp(ŷ)`. All error metrics are computed in **price space**.

## 3. Features (row t = information available at the close of day t)

| Group | Features |
|---|---|
| Returns | `ret_1, ret_5, ret_10, ret_20` (log) |
| Trend | `ma_ratio_{5,10,20}` = Close/MA − 1 |
| Oscillator | `rsi_14` (Wilder EMA) |
| Volatility | `vol_10, vol_20` (std of daily log returns), `hl_range`, `oc_ret` |
| Volume | `volume_z20` |
| Sentiment | `social_sent`, `social_sent_ew`, `news_sent`, `mentions_log`, `bull_ratio`, `bear_ratio`, `sent_momentum` (3-session EW mean minus the prior 3), `has_sentiment` |

### Look-ahead prevention

1. All rolling windows are backward-looking. Nothing is centered, and no backward fill comes from the future.
2. **Information date.** A post published before the exchange close (HKEX 08:00 UTC, KRX 06:30 UTC) on day D informs row D. A post published after it informs the next trading session. Weekends and holidays roll forward to the next trading day (`app/utils/timeutils.information_date`, `app/ml/features.daily_sentiment`).
3. Posts published after the latest close are **excluded** from features. They would only be usable for a session whose close has not happened yet.
4. Trees are scale-invariant, so no scaler is fitted. If one is ever added, it must be fitted inside the walk-forward loop on training rows only.
5. `tests/test_features.py` asserts that rewriting all future prices leaves row t's features unchanged, that the after-close post rolls forward, and that each walk-forward refit sees only rows before its block.

## 4. Models

| Model | Notes |
|---|---|
| **Baseline**: previous close | ŷ = 0. The random-walk benchmark every model must beat. |
| **Random Forest** | `n_estimators=150`, grid over `max_depth ∈ {3,5}`, `min_samples_leaf=10` |
| **XGBoost** | `n_estimators=200`, `lr=0.03`, grid over `max_depth ∈ {2,3}`, subsample/colsample 0.8 |

The trees are kept shallow and heavily regularised on purpose: about 500 training rows per asset of noisy daily returns would otherwise be overfit.

## 5. Validation protocol (per asset)

```
|------------- train 70% -------------|-- validation 15% --|----- test 15% -----|
                                       walk-forward          walk-forward
                                       (tuning + selection)  (reporting only)
```

1. **Chronological split**, no shuffling.
2. **Hyper-parameters**: chosen by walk-forward MAE on the validation block, with expanding-window refits.
3. **Model selection** (baseline vs RF vs XGB): by validation MAE. The test block is never used for any choice.
4. **Test evaluation**: expanding-window walk-forward. Refit on everything before the block, predict the next `WF_REFIT_EVERY` (default 5) sessions, then repeat.
5. **Forecast**: the selected model is refit on all labelled rows and applied to the latest row.

### Metrics

* **MAE, RMSE** in currency units.
* **MAPE**, which is meaningful here because prices are far from zero.
* **Directional accuracy**: sign(Ĉ−C_t) vs sign(C_{t+1}−C_t), excluding zero calls and zero moves. *n* is reported. The baseline makes no directional call, so its accuracy is n/a.
* **MAE skill vs baseline** = 1 − MAE_model / MAE_baseline. Positive means the model beats the previous close.
* **Confidence** (UI): the selected model's test-block directional hit rate, shrunk toward 50% as `0.5 + (hit − 0.5)·n/(n+30)`. This is a historical hit rate, not a probability calibrated for the next session.

Once a forecast's target session has closed, the next pipeline run evaluates it (`prediction_evaluations`). This builds a genuine live track record over time.

## 6. Results and limitations

**Observed (live mode, Yahoo Finance daily data to 2026‑12‑04, no social/news keys):** the validation step selected the previous-close baseline for 8 of 10 assets. Random Forest beat the baseline's test MAE on 2/10 assets and XGBoost on 1/10, by at most about 1.6%. Directional accuracy ranged from 43% to 57%. This is the expected result for daily large-cap equity returns, which are close to a random walk, and the platform reports it as-is. **No profitability claim is made.** No trading simulation with costs has been run.

Limitations:

* **Ten days of social data cannot validate a sentiment signal.** Of ~735 labelled sessions per asset, at most ~7 carry text features, all at the end of the series (in the test block). Sentiment features are zero-filled before that, with a `has_sentiment` flag, so the trees cannot learn their effect. Testing the hypothesis properly needs months of archived social history. The pipeline is built to accumulate it: run the scheduler, and posts are deduplicated and stored indefinitely.
* The lexicon model is transparent but coarse: no sarcasm, limited negation scope. A multilingual financial transformer, or the LLM, could replace it per language.
* Yahoo Finance data are delayed and best-effort. Corporate actions are handled by the provider.
* Per-asset models ignore cross-asset information. Pooled or panel models are a natural extension.
