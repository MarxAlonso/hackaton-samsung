"""Benchmark de nuestro modelo frente a otros modelos gratuitos: precisión, velocidad y tamaño (compresión).

Misma tarea y mismos datos que train.py: ¿habrá brote de dengue en las próximas 4 semanas? Variables de la familia
«con casos recientes» (17), entrenamiento 2015–2021 y prueba 2022–2025.

  1) Modelos de código abierto entrenados aquí con los mismos datos: nuestro Gradient Boosting, regresión logística,
     Random Forest, red neuronal pequeña (MLP), LightGBM y XGBoost.
  2) Compresión: el mismo modelo con menos árboles y exportado a ONNX (tamaño, velocidad y pérdida de precisión).
  3) Con --llm: modelos Qwen gratuitos (Qwen2.5 0,5B y 1,5B) preguntados sin entrenamiento (zero-shot) sobre un
     subconjunto de la prueba, que se mide con los mismos indicadores.

Indicadores: AUC-ROC y PR-AUC (¿ordena bien el riesgo?), Brier (error cuadrático de la probabilidad), recall (brotes
detectados), latencia por predicción (ms, CPU) y tamaño del modelo en disco.

Uso:  python benchmark_modelos.py [--llm]      Salida: reports/benchmark_modelos.json
"""
import gzip
import io
import json
import os
import sys
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, recall_score, roc_auc_score
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from config import DATA_PROCESSED, REPORTS, SEED, TRAIN_END
from features import FEATURES, complete_rows
from train import PARAMS

FEATS = FEATURES["casos"]
SUBSET_N = 200


def metrics(y, p):
    y = np.asarray(y).astype(int)
    return {"auc": round(float(roc_auc_score(y, p)), 3), "pr_auc": round(float(average_precision_score(y, p)), 3),
            "brier": round(float(brier_score_loss(y, p)), 4), "recall": round(float(recall_score(y, (np.asarray(p) >= 0.5).astype(int))), 3)}


def gb(n):
    return GradientBoostingClassifier(n_estimators=n, max_depth=PARAMS["max_depth"], learning_rate=PARAMS["lr_clf"],
                                      subsample=PARAMS["subsample"], random_state=SEED)


def size_of(obj):
    buf = io.BytesIO()
    joblib.dump(obj, buf)
    raw = buf.getvalue()
    return len(raw), len(gzip.compress(raw, 6))


def latency(fn, x1, x47, reps=300):
    """Mediana (ms) de una predicción de 1 fila y de 47 filas (un distrito y todos los distritos)."""
    out = []
    for x in (x1, x47):
        for _ in range(20):
            fn(x)
        ts = []
        for _ in range(reps):
            t = time.perf_counter()
            fn(x)
            ts.append((time.perf_counter() - t) * 1000)
        out.append(round(float(np.median(ts)), 3))
    return out


def to_onnx(clf):
    from skl2onnx import convert_sklearn
    from skl2onnx.common.data_types import FloatTensorType
    m = convert_sklearn(clf, initial_types=[("features", FloatTensorType([None, len(FEATS)]))], options={id(clf): {"zipmap": False}}, target_opset=17)
    return m.SerializeToString()


def onnx_runner(raw):
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 1
    sess = ort.InferenceSession(raw, opts)
    return lambda x: sess.run(None, {"features": x})[1][:, 1]


def main(with_llm=False):
    feats = pd.read_parquet(DATA_PROCESSED / "features.parquet")
    data = complete_rows(feats, FEATS)
    train, test = data[data.week <= TRAIN_END], data[data.week > TRAIN_END]
    Xtr, ytr = train[FEATS].values.astype(np.float32), train.dengue_outbreak.values.astype(int)
    Xte, yte = test[FEATS].values.astype(np.float32), test.dengue_outbreak.values.astype(int)
    x1, x47 = Xte[:1], Xte[:47]
    print(f"entrenamiento {len(train):,} filas · prueba {len(test):,} filas · tasa de brote {yte.mean():.1%}")

    import lightgbm as lgb
    import xgboost as xgb
    models = {
        "Nuestro modelo (Gradient Boosting, 250 árboles)": gb(PARAMS["n_estimators_clf"]),
        "Regresión logística": make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)),
        "Random Forest (300 árboles)": RandomForestClassifier(n_estimators=300, min_samples_leaf=5, n_jobs=1, random_state=SEED),
        "Red neuronal pequeña (MLP 64-32)": make_pipeline(StandardScaler(), MLPClassifier((64, 32), max_iter=400, random_state=SEED)),
        "LightGBM (250 árboles)": lgb.LGBMClassifier(n_estimators=250, max_depth=3, learning_rate=0.05, subsample=0.8, subsample_freq=1, random_state=SEED, verbose=-1, n_jobs=1),
        "XGBoost (250 árboles)": xgb.XGBClassifier(n_estimators=250, max_depth=3, learning_rate=0.05, subsample=0.8, random_state=SEED, n_jobs=1),
    }
    result = {"prueba": {"periodo": f"{test.week.min().date()} a {test.week.max().date()}", "filas": int(len(test)), "tasa_brote": round(float(yte.mean()), 3),
                         "entrenamiento_filas": int(len(train)), "variables": len(FEATS)}, "modelos": {}, "compresion": []}
    probas = {}
    for name, m in models.items():
        t0 = time.perf_counter()
        m.fit(Xtr, ytr)
        fit_s = time.perf_counter() - t0
        p = m.predict_proba(Xte)[:, 1]
        probas[name] = p
        raw, gz = size_of(m)
        l1, l47 = latency(lambda x: m.predict_proba(x), x1, x47)
        result["modelos"][name] = {**metrics(yte, p), "tamano_kb": round(raw / 1024), "tamano_gzip_kb": round(gz / 1024), "latencia_ms_1": l1, "latencia_ms_47": l47,
                                   "entrenamiento_s": round(fit_s, 1), "formato": "scikit-learn / nativo"}
        print(f"{name:50s} AUC {result['modelos'][name]['auc']}  Brier {result['modelos'][name]['brier']}  {raw // 1024} KB  {l1} ms")
    ours = list(models)[0]
    # Nuestro modelo exportado a ONNX (el que corre en el navegador)
    raw_onnx = to_onnx(models[ours])
    run = onnx_runner(raw_onnx)
    diff = float(np.abs(run(Xte[:500]) - probas[ours][:500]).max())
    l1, l47 = latency(run, x1, x47)
    result["modelos"][ours + " · ONNX"] = {**metrics(yte, run(Xte)), "tamano_kb": round(len(raw_onnx) / 1024), "tamano_gzip_kb": round(len(gzip.compress(raw_onnx, 6)) / 1024),
                                           "latencia_ms_1": l1, "latencia_ms_47": l47, "formato": "ONNX (navegador)", "diferencia_max_vs_sklearn": diff}
    print(f"{'Nuestro modelo · ONNX':50s} AUC {result['modelos'][ours + ' · ONNX']['auc']}  {len(raw_onnx) // 1024} KB  {l1} ms  (dif. {diff:.1e})")
    # Compresión: menos árboles
    for n in (250, 100, 50, 25, 10):
        m = models[ours] if n == 250 else gb(n).fit(Xtr, ytr)
        raw = to_onnx(m)
        r = onnx_runner(raw)
        l1, _ = latency(r, x1, x47, reps=300)
        result["compresion"].append({"arboles": n, **metrics(yte, r(Xte)), "onnx_kb": round(len(raw) / 1024, 1), "onnx_gzip_kb": round(len(gzip.compress(raw, 6)) / 1024, 1), "latencia_onnx_ms": l1})
        print(f"  {n:3d} árboles: AUC {result['compresion'][-1]['auc']}  ONNX {len(raw) / 1024:.0f} KB  {l1} ms")
    # Subconjunto fijo para comparar con los modelos de lenguaje (que son lentos)
    rng = np.random.default_rng(SEED)
    idx = np.sort(rng.choice(len(test), SUBSET_N, replace=False))
    sub = test.iloc[idx].copy()
    sub["y"] = yte[idx]
    result["subconjunto"] = {"n": SUBSET_N, "tasa_brote": round(float(yte[idx].mean()), 3), "modelos": {k: metrics(yte[idx], v[idx]) for k, v in probas.items()}}
    sub[FEATS + ["district_id", "week", "y"]].assign(**{"p_nuestro": probas[ours][idx]}).to_parquet(REPORTS.parent / "data" / "processed" / "benchmark_subset.parquet", index=False)
    (REPORTS / "benchmark_modelos.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("guardado reports/benchmark_modelos.json")
    if with_llm:
        import benchmark_llm
        benchmark_llm.main()


if __name__ == "__main__":
    main("--llm" in sys.argv)
