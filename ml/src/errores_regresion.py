"""Errores de la regresión (absolutos y cuadráticos) y validez del semáforo, con el periodo de prueba 2022+.

El semáforo sale del clasificador (probabilidad de brote en 4 semanas → rojo ≥ 60 %, ámbar 30–59 %, verde < 30 %);
la regresión por cuantiles da los casos esperados (P10/P50/P90) y, con el P90, los recursos sugeridos.
Este script mide las dos cosas con los mismos datos de prueba que train.py:

  - Regresión (P50): MAE, MSE y RMSE en casos y RMSE en escala log (la escala en que se entrena el P50),
    frente a la línea base «repetir las últimas 4 semanas». También por año.
  - Probabilidad: Brier (= error cuadrático medio de la probabilidad).
  - Semáforo: en cada color, cuántas veces hubo brote de verdad y qué parte de los brotes captura cada color.

Salida: reports/errores_regresion.json (y un resumen en pantalla). Uso: python errores_regresion.py
"""
import json

import joblib
import numpy as np
import pandas as pd

from config import DATA_PROCESSED, MODELS, REPORTS, TRAIN_END
from content import level_of
from features import FEATURES, complete_rows
from train import FAMILY_FILE, predict_cases


def regression_errors(y, pred):
    err = pred - y
    return {
        "mae": round(float(np.abs(err).mean()), 2),
        "mse": round(float((err ** 2).mean()), 1),
        "rmse": round(float(np.sqrt((err ** 2).mean())), 2),
        "rmse_log": round(float(np.sqrt(((np.log1p(pred) - np.log1p(y)) ** 2).mean())), 3),
        "sesgo": round(float(err.mean()), 2),  # > 0: el modelo se pasa; < 0: se queda corto
    }


def semaforo(y, proba):
    niveles = np.array([level_of(p) for p in proba])
    out, brotes = {}, int(y.sum())
    for n in ("alto", "medio", "bajo"):
        m = niveles == n
        out[n] = {"semanas_distrito": int(m.sum()), "pct_del_total": round(float(m.mean()), 3),
                  "brote_real_pct": round(float(y[m].mean()), 3) if m.any() else None,
                  "brotes_capturados_pct": round(float(y[m].sum() / brotes), 3)}
    rojo_ambar = niveles != "bajo"
    out["rojo_o_ambar"] = {"brote_real_pct": round(float(y[rojo_ambar].mean()), 3), "brotes_capturados_pct": round(float(y[rojo_ambar].sum() / brotes), 3)}
    out["tasa_brote_prueba"] = round(float(y.mean()), 3)
    return out


def main():
    feats = pd.read_parquet(DATA_PROCESSED / "features.parquet")
    result = {}
    for family, features in FEATURES.items():
        bundle = joblib.load(MODELS / FAMILY_FILE[family])
        data = complete_rows(feats, features)
        test = data[data.week > TRAIN_END]
        X = test[features].values
        y_out = test.dengue_outbreak.values.astype(int)
        y = test.dengue_next.values
        proba = bundle["clf"].predict_proba(X)[:, 1]
        p50 = predict_cases(bundle["regs"], X)["p50"]
        naive = test.groupby("district_id").dengue.transform(lambda s: s.rolling(4, min_periods=1).sum()).values
        por_anio = {str(int(a)): regression_errors(y[(test.week.dt.year == a).values], p50[(test.week.dt.year == a).values])
                    for a in sorted(test.week.dt.year.unique())}
        result[family] = {
            "periodo_prueba": f"{test.week.min().date()} a {test.week.max().date()}", "filas": int(len(test)),
            "casos_reales_media_4_semanas": round(float(y.mean()), 2),
            "regresion_p50": regression_errors(y, p50),
            "linea_base_ultimas_4_semanas": regression_errors(y, naive),
            "por_anio_p50": por_anio,
            "brier_probabilidad": round(float(np.mean((proba - y_out) ** 2)), 4),
            "semaforo": semaforo(y_out, proba),
        }
    (REPORTS / "errores_regresion.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    for fam, r in result.items():
        print(f"\n[{fam}] prueba {r['periodo_prueba']} ({r['filas']:,} filas; media {r['casos_reales_media_4_semanas']} casos en 4 semanas)")
        print(f"  P50 : {r['regresion_p50']}")
        print(f"  base: {r['linea_base_ultimas_4_semanas']}")
        print(f"  Brier (error cuadrático de la probabilidad): {r['brier_probabilidad']}")
        for n in ("alto", "medio", "bajo"):
            s = r["semaforo"][n]
            print(f"  semáforo {n:5s}: {s['semanas_distrito']:5d} semanas-distrito ({s['pct_del_total']:.0%}) | hubo brote en {s['brote_real_pct']:.0%} | captura {s['brotes_capturados_pct']:.0%} de los brotes")
        print(f"  rojo+ámbar: {r['semaforo']['rojo_o_ambar']}")


if __name__ == "__main__":
    main()
