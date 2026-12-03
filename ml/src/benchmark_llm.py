"""Parte LLM del benchmark: Qwen2.5 (gratuito, Apache 2.0) preguntado sin entrenamiento sobre el subconjunto de la prueba.

Cada fila (un distrito en una semana) se describe con las MISMAS 17 variables que recibe nuestro modelo; el modelo
de lenguaje responde 1 (habrá brote) o 0 (no). La probabilidad sale de los logits de esos dos tokens, así que se mide
con los mismos indicadores (AUC, PR-AUC, Brier). La latencia es la de procesar el texto en CPU (sin generar más palabras).
"""
import json
import time

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, recall_score, roc_auc_score

from config import DATA_PROCESSED, REPORTS

MODELOS = ["Qwen/Qwen2.5-0.5B-Instruct", "Qwen/Qwen2.5-1.5B-Instruct"]


def texto(r):
    semana = pd.Timestamp(r.week)
    return (
        f"Eres un epidemiólogo. Distrito del norte del Perú, semana del {semana:%d/%m/%Y}.\n"
        f"- Casos de dengue por 100 mil habitantes: última semana {r.inc_0:.1f}; últimas 4 semanas {r.inc_0_3:.1f}; último año {r.inc_52:.1f}.\n"
        f"- Umbral del canal endémico (hay brote si los casos lo superan): {r.canal_next:.1f} por 100 mil por semana.\n"
        f"- Lluvia: últimas 2 semanas {r.rain_0_1:.0f} mm; hace 2 a 6 semanas {r.rain_2_6:.0f} mm; hace 7 a 12 semanas {r.rain_7_12:.0f} mm.\n"
        f"- Temperatura media {r.tmean_0_3:.1f} °C, máxima {r.tmax_0:.1f} °C, humedad {r.humidity_0_3:.0f} %.\n"
        f"- Mar frente a Perú (Niño 1+2): {r.nino12:+.1f} °C sobre lo normal; ONI {r.oni:+.1f}.\n"
        f"- Población {np.expm1(r.log_pop):,.0f}, altitud {r.altitude:.0f} m, agua por red {r.water_access:.0%}.\n"
        "Pregunta: ¿habrá un brote de dengue (casos por encima del canal endémico) en las próximas 4 semanas? "
        "Responde solo con 1 (sí) o 0 (no)."
    )


def main():
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    sub = pd.read_parquet(DATA_PROCESSED / "benchmark_subset.parquet")
    y = sub["y"].values.astype(int)
    report = json.loads((REPORTS / "benchmark_modelos.json").read_text(encoding="utf-8"))
    report["llm"] = {}
    torch.set_num_threads(max(1, torch.get_num_threads()))
    for name in MODELOS:
        print(f"\n== {name}")
        tok = AutoTokenizer.from_pretrained(name)
        model = AutoModelForCausalLM.from_pretrained(name, torch_dtype=torch.float32)
        model.eval()
        params = sum(p.numel() for p in model.parameters())
        t1, t0 = tok.encode("1", add_special_tokens=False)[0], tok.encode("0", add_special_tokens=False)[0]
        probs, lat, ntok = [], [], []
        for k, r in enumerate(sub.itertuples()):
            msgs = [{"role": "user", "content": texto(r)}]
            ids = tok.apply_chat_template(msgs, add_generation_prompt=True, return_tensors="pt")
            if hasattr(ids, "input_ids"):
                ids = ids["input_ids"]
            t = time.perf_counter()
            with torch.no_grad():
                logits = model(ids).logits[0, -1]
            lat.append((time.perf_counter() - t) * 1000)
            ntok.append(int(ids.shape[1]))
            two = torch.softmax(torch.stack([logits[t1], logits[t0]]), 0)
            probs.append(float(two[0]))
            if k % 50 == 0:
                print(f"  {k}/{len(sub)}  {np.median(lat):.0f} ms")
        p = np.array(probs)
        m = {"auc": round(float(roc_auc_score(y, p)), 3), "pr_auc": round(float(average_precision_score(y, p)), 3),
             "brier": round(float(brier_score_loss(y, p)), 4), "recall": round(float(recall_score(y, (p >= 0.5).astype(int))), 3),
             "responde_1_pct": round(float((p >= 0.5).mean()), 3)}
        report["llm"][name] = {**m, "parametros_millones": round(params / 1e6), "tamano_fp16_mb": round(params * 2 / 1e6),
                               "latencia_ms_mediana": round(float(np.median(lat))), "tokens_por_consulta": int(np.median(ntok))}
        print(report["llm"][name])
        del model
    report["subconjunto"]["nuestro_onnx_mismo_subconjunto"] = {
        "auc": round(float(roc_auc_score(y, sub["p_nuestro"])), 3), "brier": round(float(brier_score_loss(y, sub["p_nuestro"])), 4)}
    (REPORTS / "benchmark_modelos.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("guardado")


if __name__ == "__main__":
    main()
