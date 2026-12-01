import json
import sys
import time
import requests

API_URL = "http://localhost:8000/api/v1/telemetry"

if len(sys.argv) < 2:
    print("Uso: python run_test.py <nome_test> [summary_idle.json]")
    sys.exit(1)

TEST_NAME = sys.argv[1]
BASELINE_FILE = sys.argv[2] if len(sys.argv) > 2 else None

# 1. Legge la riga stampata dalla VM
print(f"[*] Test: {TEST_NAME}")
print("[*] Incolla la riga 'RISULTATO_VM: {...}' stampata dalla VM, poi premi INVIO:")
raw = input("    > ").strip()
if raw.startswith("RISULTATO_VM:"):
    raw = raw[len("RISULTATO_VM:"):].strip()
try:
    vm = json.loads(raw)
    start_ts = float(vm["start"])
    end_ts = float(vm["end"])
    R_tokens = float(vm["tokens"])
    tot_queries = float(vm["queries"])
    latenza_query = float(vm["latency_s_per_query"])
    corrette = vm.get("correct")
except (json.JSONDecodeError, KeyError, ValueError) as e:
    sys.exit(f"[!] Riga non valida ({e}). Copia tutta la riga, parentesi graffe incluse.")

DURATA = end_ts - start_ts
if DURATA <= 0 or R_tokens <= 0 or tot_queries <= 0:
    sys.exit("[!] Dati non validi: durata, token e query devono essere > 0.")

# 2. Attende che Prometheus abbia l'ultimo campione della finestra
wait = 20 - (time.time() - end_ts)
if wait > 0:
    print(f"[*] Attendo {wait:.0f} s per l'ultimo scrape di Prometheus...")
    time.sleep(wait)

# 3. Chiamate all'API
try:
    r = requests.get(f"{API_URL}/summary", params={
        "start": start_ts, "end": end_ts, "functional_units": R_tokens}, timeout=30)
    r.raise_for_status()
    summary = r.json()
    r = requests.get(f"{API_URL}/timeseries", params={
        "start": start_ts, "end": end_ts, "format": "csv"}, timeout=30)
    r.raise_for_status()
    csv_data = r.text
except requests.RequestException as e:
    sys.exit(f"[!] Errore chiamando l'API ({e}). Controlla che telemetry-api sia attivo (docker ps).")

with open(f"summary_{TEST_NAME}.json", "w") as f:
    json.dump(summary, f, indent=4)
with open(f"timeseries_{TEST_NAME}.csv", "w") as f:
    f.write(csv_data)

# 4. Calcoli
ep = summary.get("energy_and_power", {})
sci = summary.get("sci_framework", {})
srv_only = sci.get("server_only", {})

if not srv_only:
    print("[!] Il summary non contiene 'server_only': l'API non e' aggiornata "
          "(docker compose restart telemetry-api).")

srv_energy_wh = ep.get("server_total_energy_wh", 0.0)
sys_energy_wh = ep.get("system_total_energy_wh", 0.0)
srv_power_w = ep.get("server_avg_power_w", 0.0)
sys_power_w = sys_energy_wh * 3600 / DURATA

srv_j_query = srv_energy_wh * 3600 / tot_queries
srv_j_token = srv_energy_wh * 3600 / R_tokens
sys_j_query = sys_energy_wh * 3600 / tot_queries
sys_j_token = sys_energy_wh * 3600 / R_tokens

print(f"\n[+] Salvati: summary_{TEST_NAME}.json e timeseries_{TEST_NAME}.csv")
print(f"[+] Durata finestra          : {DURATA:.1f} s")
print(f"[+] Token per query          : {R_tokens / tot_queries:.1f}")
if corrette is not None:
    print(f"[+] Accuratezza              : {corrette} su {tot_queries:.0f} "
          f"({100 * corrette / tot_queries:.1f}%)  [campione piccolo: indicativa]")

print("\n--- SOLO SERVER (misure dirette iLO, valore principale) ---")
print(f"    Potenza media            : {srv_power_w:.1f} W")
print(f"    Energia                  : {srv_energy_wh:.3f} Wh")
print(f"    Emissioni O              : {srv_only.get('operational_emissions_g_co2eq_O')} gCO2eq")
print(f"    SCI                      : {srv_only.get('sci_g_co2eq_per_unit')} gCO2eq/token")
print(f"    Energia per Query        : {srv_j_query:.2f} J")
print(f"    Energia per Token        : {srv_j_token:.4f} J")

print("\n--- SERVER + LCP (scenario, formula I x 380 V) ---")
print(f"    Potenza media            : {sys_power_w:.1f} W")
print(f"    Energia                  : {sys_energy_wh:.3f} Wh")
print(f"    Emissioni O              : {sci.get('operational_emissions_g_co2eq_O')} gCO2eq")
print(f"    SCI                      : {sci.get('sci_score_g_co2eq_per_token')} gCO2eq/token")
print(f"    Energia per Query        : {sys_j_query:.2f} J")
print(f"    Energia per Token        : {sys_j_token:.4f} J")

# 5. Contributo netto rispetto all'idle (opzionale)
net = None
if BASELINE_FILE:
    try:
        with open(BASELINE_FILE) as f:
            base = json.load(f)
        idle_w = base["energy_and_power"]["server_avg_power_w"]
        net_wh = srv_energy_wh - idle_w * DURATA / 3600
        net = {"idle_power_w": idle_w, "extra_power_w": srv_power_w - idle_w,
               "energy_wh": net_wh, "j_per_query": net_wh * 3600 / tot_queries,
               "j_per_token": net_wh * 3600 / R_tokens}
        print(f"\n--- CONTRIBUTO NETTO DEL CARICO (server, idle {idle_w:.1f} W) ---")
        print(f"    Potenza in piu'          : {net['extra_power_w']:+.1f} W")
        print(f"    Energia netta            : {net_wh:.3f} Wh")
        print(f"    Energia netta per Query  : {net['j_per_query']:.2f} J")
        print(f"    Energia netta per Token  : {net['j_per_token']:.4f} J")
    except (OSError, KeyError, json.JSONDecodeError) as e:
        print(f"\n[!] Baseline non utilizzabile ({BASELINE_FILE}): {e}")

# 6. Riepilogo finale
result = {
    "test": TEST_NAME, "model": vm.get("model"),
    "window": {"start": start_ts, "end": end_ts, "duration_s": DURATA},
    "workload": {"tokens_R": R_tokens, "queries": tot_queries,
                 "latency_s_per_query": latenza_query, "correct": corrette},
    "server_only": {"energy_wh": srv_energy_wh, "avg_power_w": srv_power_w,
                    "j_per_query": srv_j_query, "j_per_token": srv_j_token,
                    "sci_g_per_token": srv_only.get("sci_g_co2eq_per_unit")},
    "server_plus_lcp": {"energy_wh": sys_energy_wh, "avg_power_w": sys_power_w,
                        "j_per_query": sys_j_query, "j_per_token": sys_j_token,
                        "sci_g_per_token": sci.get("sci_score_g_co2eq_per_token")},
    "net_vs_idle": net,
}
with open(f"result_{TEST_NAME}.json", "w") as f:
    json.dump(result, f, indent=4)
print(f"\n[+] Riepilogo finale: result_{TEST_NAME}.json")