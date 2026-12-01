"""Un día sin lluvia registrada no debe romper la exportación (NaN no es JSON válido)."""
import json

import numpy as np
import pandas as pd

import export
import hazards


def test_dias_sin_dato_no_producen_nan():
    time = pd.date_range("2026-11-01", periods=20)
    rain = np.arange(20, dtype=float)
    rain[[9, 19]] = np.nan
    daily = pd.DataFrame({"district_id": "a", "time": time, "precipitation_sum": rain})
    fc = pd.DataFrame({"district_id": "a", "time": pd.date_range("2026-11-21", periods=5),
                       "precipitation_sum": [1.0, np.nan, 3.0, 4.0, 5.0]})
    result, series = hazards.snapshot(daily, fc, {"a": {"medio": 20.0, "alto": 60.0}}, time[-1], use_forecast=True)
    json.dumps([result, series], allow_nan=False)
    assert "2026-11-20" not in series["a"]["fechas"]  # el día sin dato se omite, no se rellena
    assert len(series["a"]["fechas"]) == len(series["a"]["mm"]) == len(series["a"]["r3"])
    assert series["a"]["n_obs"] == 12


def test_el_error_dice_que_campo_es():
    assert export.non_finite({"x": [1.0, float("nan")], "y": {"z": float("inf")}}) == ["app.x[1]", "app.y.z"]
