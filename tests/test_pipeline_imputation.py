import numpy as np
import pandas as pd

from solarops.pipeline import (
    IRRADIANCE_COL,
    TEMPERATURE_COL,
    WIND_SPEED_COL,
    impute_features,
)


def _frame(times, poa, temp=25.0, wind=3.0, target=100.0):
    return pd.DataFrame(
        {
            "measured_on": pd.to_datetime(times),
            IRRADIANCE_COL: poa,
            TEMPERATURE_COL: temp,
            WIND_SPEED_COL: wind,
            "meter_revenue_grade_ac_output_meter_149578": target,
        }
    )


def _training_day():
    times = pd.date_range("2023-06-01", periods=96, freq="15min")
    irr = [0.0 if (t.hour < 6 or t.hour > 20) else 500.0 for t in times]
    return _frame(times, irr)


def test_missing_irradiance_at_night_is_zero():
    train = _training_day()
    test = _frame(["2023-06-02 02:00"], [np.nan])

    _, X_test, _, _ = impute_features(train, test)

    assert X_test.iloc[0][IRRADIANCE_COL] == 0.0


def test_short_daytime_gap_is_interpolated():
    train = _training_day()
    test = _frame(
        ["2023-06-02 10:00", "2023-06-02 10:15", "2023-06-02 10:30"],
        [400.0, np.nan, 500.0],
    )

    _, X_test, _, _ = impute_features(train, test)

    assert X_test.iloc[1][IRRADIANCE_COL] == 450.0


def test_isolated_daytime_gap_uses_month_hour_median():
    train = _training_day()
    test = _frame(["2023-06-02 09:00"], [np.nan])

    _, X_test, _, _ = impute_features(train, test)

    assert X_test.iloc[0][IRRADIANCE_COL] == 500.0


def test_temperature_and_wind_use_training_medians():
    train = _frame(
        pd.date_range("2023-06-01", periods=2, freq="15min"),
        [0.0, 0.0],
        temp=20.0,
        wind=4.0,
    )
    test = _frame(["2023-06-02 12:00"], [np.nan], temp=np.nan, wind=np.nan)

    _, X_test, _, _ = impute_features(train, test)

    assert X_test.iloc[0][TEMPERATURE_COL] == 20.0
    assert X_test.iloc[0][WIND_SPEED_COL] == 4.0


def test_training_rows_use_median_fill():
    train = _frame(
        ["2023-06-01 10:00", "2023-06-01 10:15", "2023-06-01 10:30", "2023-06-01 10:45"],
        [100.0, 0.0, np.nan, 200.0],
    )
    test = _frame(["2023-06-02 10:00"], [400.0])

    X_train, _, _, _ = impute_features(train, test)

    assert X_train.iloc[2][IRRADIANCE_COL] == 100.0


def test_imputation_leaves_no_missing_features():
    train = _training_day()
    test = _frame(
        ["2023-06-02 02:00", "2023-06-02 10:15", "2023-06-02 12:00"],
        [np.nan, np.nan, np.nan],
        temp=np.nan,
        wind=np.nan,
    )

    _, X_test, _, _ = impute_features(train, test)

    assert not X_test.isna().any().any()
