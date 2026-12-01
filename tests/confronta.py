import glob, json, os

I = 250.0  # gCO2eq/kWh


def leggi(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def famiglia(modello, test):
    m = modello.lower()
    if "qwen" in m and "supergpqa" in test.lower():
        return "Matematica (SuperGPQA Mathematics)"
    if "qwen" in m:
        return "Matematica (GSM8K)"
    if "smollm" in m or "tinyllama" in m:
        return "Scelta multipla (SuperGPQA)"
    if "bert" in m:
        return "Sentiment (SST-2)"
    return "Altro"


gruppi = {}
for path in sorted(glob.glob("result_*.json")):
    test = path[len("result_"):-len(".json")]
    summ_path = f"summary_{test}.json"
    if not os.path.exists(summ_path):
        print(f"[!] {test}: manca {summ_path}, saltato")
        continue
    res, summ = leggi(path), leggi(summ_path)
    if not res.get("net_vs_idle"):
        print(f"[!] {test}: nel result non c'e' l'idle, saltato")
        continue
    ep = summ["energy_and_power"]
    idle = res["net_vs_idle"]["idle_power_w"]
    wh = ep["server_total_energy_wh"]
    durata = wh * 3600 / ep["server_avg_power_w"]   # durata realmente integrata dall'API
    q = res["workload"]["queries"]
    netto_j = wh * 3600 - idle * durata
    c = res["workload"].get("correct")
    gruppi.setdefault(famiglia(res["model"], test), []).append({
        "test": test, "modello": res["model"].split("/")[-1], "query": int(q),
        "idle_w": idle, "potenza_w": ep["server_avg_power_w"],
        "extra_w": ep["server_avg_power_w"] - idle,
        "latenza_s": res["workload"]["latency_s_per_query"],
        "j_query": wh * 3600 / q, "j_query_netti": netto_j / q,
        "sci_g_query": wh / 1000 * I / q,
        "lcp_j_query": ep["system_total_energy_wh"] * 3600 / q,
        "cpu_pct": summ["compute_and_memory"]["avg_cpu_utilization_pct"],
        "mem_bus_pct": summ["compute_and_memory"]["avg_memory_bus_utilization_pct"],
        "corrette_pct": 100 * c / q if c is not None else "",
    })

if not gruppi:
    raise SystemExit("Nessuna coppia result_*.json + summary_*.json in questa cartella.")

righe = []
for fam, lista in gruppi.items():
    print(f"\n=== {fam} ===")
    print(f"{'test':26s}{'query':>7}{'extra W':>9}{'J/query':>10}{'J netti':>10}{'SCI g/q':>11}{'corr.%':>8}")
    for r in sorted(lista, key=lambda x: x["j_query"]):
        corr = f"{r['corrette_pct']:.1f}" if r["corrette_pct"] != "" else "-"
        print(f"{r['test'][:25]:26s}{r['query']:>7}{r['extra_w']:>9.1f}{r['j_query']:>10.1f}"
              f"{r['j_query_netti']:>10.2f}{r['sci_g_query']:>11.6f}{corr:>8}")
        righe.append({"famiglia": fam, **r})
    base = min(lista, key=lambda x: x["j_query"])
    for r in lista:
        if r is not base and base["j_query_netti"] > 0:
            print(f"  {r['test']} / {base['test']}: {r['j_query'] / base['j_query']:.1f}x totale, "
                  f"{r['j_query_netti'] / base['j_query_netti']:.1f}x netto")

with open("confronto.csv", "w", encoding="utf-8") as f:
    f.write(";".join(righe[0]) + "\n")
    for r in righe:
        f.write(";".join(str(v).replace(".", ",") if isinstance(v, float) else str(v)
                         for v in r.values()) + "\n")
print("\n[+] Tabella completa salvata in confronto.csv")
print("    Nota: confrontare solo dentro lo stesso gruppo. Accuratezza indicativa (query diverse o ripetute).")