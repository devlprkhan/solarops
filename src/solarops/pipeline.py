"""SolarOps data pipeline: load → align → split → impute → evaluate."""

from pathlib import Path
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

# column name - one place, use everywhere
IRRADIANCE_COL = "poa_irradiance_o_149574"
TEMPERATURE_COL = "ambient_temperature_o_149575"
WIND_SPEED_COL  = "wind_speed_o_149576"
TARGET_COL      = "meter_revenue_grade_ac_output_meter_149578"
FEATURES = [IRRADIANCE_COL, TEMPERATURE_COL, WIND_SPEED_COL]

# Daytime window used for irradiance imputation. Outside it, missing POA is
# physically zero rather than an unknown daytime reading.
DAYLIGHT_START_HOUR = 6
DAYLIGHT_END_HOUR = 20
# 4 x 15 minutes = short sensor gaps only; longer gaps fall back to the
# month/hour median instead of inventing a multi-hour trend.
MAX_IRRADIANCE_GAP_STEPS = 4

def load_raw(data_dir: Path) -> dict[str, pd.DataFrame]:
    """Load meter, environment, irradiance CSVs. Parse measured_on as datetime."""
    files = {
        "meter":       data_dir / "2107_meter_15m_data.csv",
        "environment": data_dir / "2107_environment_data.csv",
        "irradiance":  data_dir / "2107_irradiance_data.csv",
    }
    out = {}
    for name, path in files.items():
        if not path.is_file():
            raise FileNotFoundError(f"Missing {name} file: {path}")
        out[name] = pd.read_csv(path, parse_dates=["measured_on"])
    return out

def align_15m(raw: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Filter to common window, resample irradiance to 15min, merge, sort."""
    # 1. common window across sources
    common_start = max(df["measured_on"].min() for df in raw.values())
    common_end   = min(df["measured_on"].max() for df in raw.values())

    # 2. meter target, filtered to window
    meter = raw["meter"].loc[
        raw["meter"]["measured_on"].between(common_start, common_end, inclusive="both"),
        ["measured_on", TARGET_COL],
    ].copy()

    # 3. environment features
    env = raw["environment"][["measured_on", TEMPERATURE_COL, WIND_SPEED_COL]].copy()

    # 4. irradiance resample 5min → 15min
    irr = (
        raw["irradiance"][["measured_on", IRRADIANCE_COL]]
        .sort_values("measured_on")
        .set_index("measured_on")
        .resample("15min", label="right", closed="right")
        .mean()
        .reset_index()
    )

    # 5. merge + sort
    return (
        meter
        .merge(env, on="measured_on", how="left", validate="one_to_one")
        .merge(irr, on="measured_on", how="left", validate="one_to_one")
        .sort_values("measured_on")
        .reset_index(drop=True)
    )

def split_time(df: pd.DataFrame, split_date: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Chronological split: train < split_date <= test."""
    cutoff = pd.Timestamp(split_date)
    train = df[df["measured_on"] <  cutoff].copy()
    test  = df[df["measured_on"] >= cutoff].copy()
    return train, test


def fit_imputer(train: pd.DataFrame) -> dict:
    """Fit missing-value statistics on the training split only.

    Irradiance statistics are kept per (month, hour) so a daytime gap is filled
    with a realistic value for that time of year instead of the global median,
    which is dominated by night-time zeros.
    """
    hours = train["measured_on"].dt.hour
    daylight = train[hours.between(DAYLIGHT_START_HOUR, DAYLIGHT_END_HOUR)]

    medians = daylight.groupby(
        [daylight["measured_on"].dt.month, daylight["measured_on"].dt.hour]
    )[IRRADIANCE_COL].median()
    medians.index.names = ["month", "hour"]

    return {
        "irradiance_medians": medians,
        "irradiance_fallback": daylight[IRRADIANCE_COL].median(),
        "temperature_median": train[TEMPERATURE_COL].median(),
        "wind_speed_median": train[WIND_SPEED_COL].median(),
        "feature_medians": {column: train[column].median() for column in FEATURES},
    }


def _impute_training_frame(df: pd.DataFrame, imputer: dict) -> pd.DataFrame:
    """Conservative fills for training: the historical distribution the model learns.

    Training gaps are usually outages or curtailment, so the median is the least
    surprising fill. Inference uses physics-aware fills instead.
    """
    out = df.copy()
    for column in FEATURES:
        out[column] = out[column].fillna(imputer["feature_medians"][column])
    return out


def _impute_inference_frame(df: pd.DataFrame, imputer: dict) -> pd.DataFrame:
    """Apply irradiance-aware imputation to a copy of df."""
    out = df.copy()

    # 1. Night-time irradiance is physically zero.
    series = out.set_index("measured_on")[IRRADIANCE_COL].sort_index()
    hours = series.index.hour
    night = (hours < DAYLIGHT_START_HOUR) | (hours > DAYLIGHT_END_HOUR)
    series = series.copy()
    series.loc[night] = series.loc[night].fillna(0.0)

    # 2. Short daytime gaps: time interpolation over at most one hour.
    series = series.interpolate(
        method="time", limit=MAX_IRRADIANCE_GAP_STEPS, limit_direction="both"
    )

    # 3. Remaining daytime gaps: median for that month and hour.
    keys = pd.MultiIndex.from_arrays(
        [series.index.month, series.index.hour], names=["month", "hour"]
    )
    fallback_values = imputer["irradiance_medians"].reindex(keys)
    series = series.fillna(pd.Series(fallback_values.values, index=series.index))
    series = series.fillna(imputer["irradiance_fallback"])

    out[IRRADIANCE_COL] = series.reindex(out["measured_on"]).values
    out[TEMPERATURE_COL] = out[TEMPERATURE_COL].fillna(imputer["temperature_median"])
    out[WIND_SPEED_COL] = out[WIND_SPEED_COL].fillna(imputer["wind_speed_median"])
    return out


def impute_features(train: pd.DataFrame, test: pd.DataFrame):
    """Impute features using training statistics; return X_train, X_test, y_train, y_test.

    Training uses median fills to preserve the learned distribution. Evaluation
    and inference use physics-aware irradiance fills: zero at night, short-gap
    time interpolation during daylight, then the training median for that
    month/hour.
    """
    imputer = fit_imputer(train)
    train = _impute_training_frame(train, imputer)
    test = _impute_inference_frame(test, imputer)

    X_train = train[FEATURES]
    X_test = test[FEATURES]

    y_train = train[TARGET_COL].values
    y_test = test[TARGET_COL].values

    return X_train, X_test, y_train, y_test


def evaluate(model, X, y, name: str) -> dict:
    """Return {'model': name, 'MAE': ..., 'RMSE': ..., 'R2': ...}."""
    pred = model.predict(X)
    return {
        "model": name,
        "MAE":  mean_absolute_error(y, pred),
        "RMSE": mean_squared_error(y, pred) ** 0.5,
        "R2":   r2_score(y, pred),
    }

def add_time_features(df: pd.DataFrame) -> pd.DataFrame:
    """Add hour, month, dayofyear from measured_on. Returns a copy."""
    out = df.copy()
    out["hour"]      = out["measured_on"].dt.hour
    out["month"]     = out["measured_on"].dt.month
    out["dayofyear"] = out["measured_on"].dt.day_of_year
    return out