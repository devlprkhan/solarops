"""Train, tune, and save the production SolarOps LightGBM model.

Usage:
    uv run python scripts/train_model.py            # train with tuned params
    uv run python scripts/train_model.py --tune     # run the CV search first
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from sklearn.model_selection import TimeSeriesSplit

from solarops.artifacts import METADATA_PATH, MODEL_PATH, MODEL_VERSION
from solarops.pipeline import (
    FEATURES,
    IRRADIANCE_COL,
    TARGET_COL,
    add_time_features,
    align_15m,
    evaluate,
    impute_features,
    load_raw,
    split_time,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data/raw/pvdaq/2023-solar-data-prize/system-2107"
SPLIT_DATE = "2022-07-01"
TIME_FEATURES = ["hour", "month", "dayofyear"]

# Selected by chronological cross-validation on the training split only.
TUNED_PARAMS = {
    "n_estimators": 500,
    "learning_rate": 0.03,
    "num_leaves": 31,
    "min_child_samples": 20,
    "subsample": 0.8,
    "colsample_bytree": 1.0,
    "reg_lambda": 5.0,
}

SEARCH_SPACE = {
    "n_estimators": [300, 500, 800],
    "learning_rate": [0.02, 0.03, 0.05],
    "num_leaves": [15, 31, 63],
    "min_child_samples": [20, 50, 100],
    "subsample": [0.8, 1.0],
    "colsample_bytree": [0.8, 1.0],
    "reg_lambda": [0.0, 1.0, 5.0],
}


def build_xy(train: pd.DataFrame, test: pd.DataFrame):
    """Impute features and append calendar features."""
    X_train, X_test, y_train, y_test = impute_features(train, test)

    train_fe = add_time_features(train)
    test_fe = add_time_features(test)
    X_train = pd.concat([X_train, train_fe[TIME_FEATURES]], axis=1)
    X_test = pd.concat([X_test, test_fe[TIME_FEATURES]], axis=1)
    return X_train, X_test, y_train, y_test


def cross_validate(X_train: pd.DataFrame, y_train: np.ndarray, params: dict) -> float:
    """Return mean MAE across expanding chronological folds."""
    scores = []
    splitter = TimeSeriesSplit(n_splits=3)
    for train_idx, valid_idx in splitter.split(X_train):
        model = LGBMRegressor(**params, random_state=42, verbosity=-1, n_jobs=-1)
        model.fit(X_train.iloc[train_idx], y_train[train_idx])
        pred = model.predict(X_train.iloc[valid_idx])
        scores.append(float(np.mean(np.abs(y_train[valid_idx] - pred))))
    return float(np.mean(scores))


def tune(X_train, y_train, trials: int, seed: int) -> dict:
    """Random search over the space above, picking the best CV MAE."""
    rng = np.random.default_rng(seed)
    candidates = [dict(TUNED_PARAMS)]
    for _ in range(trials - 1):
        candidate = {
            key: values[int(rng.integers(len(values)))]
            for key, values in SEARCH_SPACE.items()
        }
        candidates.append(candidate)

    best_params, best_score = None, float("inf")
    for index, params in enumerate(candidates, start=1):
        score = cross_validate(X_train, y_train, params)
        print(f"[{index:02d}/{trials}] cv_mae={score:.3f} {params}")
        if score < best_score:
            best_params, best_score = params, score
    print(f"Best CV MAE: {best_score:.3f}")
    return best_params


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tune", action="store_true", help="Run the random search")
    parser.add_argument("--trials", type=int, default=15)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    raw = load_raw(DATA_DIR)
    frame = align_15m(raw)
    train, test = split_time(frame, SPLIT_DATE)
    X_train, X_test, y_train, y_test = build_xy(train, test)

    params = tune(X_train, y_train, args.trials, args.seed) if args.tune else TUNED_PARAMS

    model = LGBMRegressor(**params, random_state=42, verbosity=-1, n_jobs=-1)
    model.fit(X_train, y_train)
    metrics = evaluate(model, X_test, y_test, MODEL_VERSION)
    print(metrics)

    import joblib

    joblib.dump(model, MODEL_PATH)

    metadata = {
        "version": MODEL_VERSION,
        "features": list(X_train.columns),
        "target": TARGET_COL,
        "split_date": SPLIT_DATE,
        "train_range": [str(train["measured_on"].min()), str(train["measured_on"].max())],
        "test_range": [str(test["measured_on"].min()), str(test["measured_on"].max())],
        "metrics": {key: round(value, 4) for key, value in metrics.items() if key != "model"},
        "trained_at": pd.Timestamp.now().isoformat(timespec="seconds"),
        "data": "PVDAQ System 2107",
        "params": params,
        "imputation": {
            "irradiance": "night=0, short daytime gaps interpolated, then month/hour median",
            "temperature": "training median",
            "wind_speed": "training median",
        },
    }
    METADATA_PATH.write_text(json.dumps(metadata, indent=2))

    print(f"Saved {MODEL_PATH}")
    print(f"Saved {METADATA_PATH}")


if __name__ == "__main__":
    main()
