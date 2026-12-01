import sys
import json
import time
import torch
from transformers import pipeline, AutoTokenizer
from datasets import load_dataset

# python infer_lingua.py <modello> <durata_s> generico
torch.set_num_threads(4)

MODEL = sys.argv[1] if len(sys.argv) > 1 else "distilbert-base-uncased-finetuned-sst-2-english"
DURATION = int(sys.argv[2]) if len(sys.argv) > 2 else 300
TASK_TYPE = sys.argv[3] if len(sys.argv) > 3 else "generico"   # ignorato: usa sempre SST-2

print("[*] Inizializzazione Test Green AI...")
print(f"    Modello : {MODEL}")
print(f"    Durata  : {DURATION} secondi")
print(f"    Task    : {TASK_TYPE} (sentiment SST-2)")

# 2. DATASET
print("[*] Download del dataset in corso...")
dataset_hf = load_dataset("nyu-mll/glue", "sst2", split="validation")
workload = [{"query": r["sentence"].strip(), "label": int(r["label"])} for r in dataset_hf]
print(f"[*] Caricate {len(workload)} query dal dataset.")

# 3. MODELLO
print(f"[*] Caricamento di {MODEL} in memoria...")
tokenizer = AutoTokenizer.from_pretrained(MODEL)
clf = pipeline("text-classification", model=MODEL, tokenizer=tokenizer, device=-1)


def n_tokens(text):
    return len(tokenizer(text, truncation=True, max_length=512, verbose=False)["input_ids"])


def predict(text):
    out = clf(text, truncation=True, max_length=512)[0]
    return 1 if out["label"].upper().startswith("POS") else 0


# 4. WARM-UP E SINCRONIZZAZIONE
print("[*] Esecuzione del Warm-up hardware...")
with torch.inference_mode():
    predict("This movie is great.")

input(">>> PRONTO. Avvia l'API di Grafana e premi INVIO qui per partire... ")

# 5. MISURA A TEMPO (energia + accuratezza sulle stesse query)
total_tokens = 0     # token di ingresso processati (R)
total_queries = 0
correct = 0
total_latency = 0.0
idx = 0

t0 = time.time()
print(f"[*] Esecuzione del workload per {DURATION} secondi. Attendere...")
with torch.inference_mode():
    while time.time() - t0 < DURATION:
        item = workload[idx % len(workload)]

        q_start = time.time()
        pred = predict(item["query"])
        total_latency += time.time() - q_start

        correct += int(pred == item["label"])
        total_tokens += n_tokens(item["query"])
        total_queries += 1
        idx += 1
t1 = time.time()
elapsed = t1 - t0

# 6. RISULTATI
result = {
    "model": MODEL,
    "start": round(t0, 2),
    "end": round(t1, 2),
    "tokens": total_tokens,
    "queries": total_queries,
    "latency_s_per_query": round(total_latency / total_queries, 4),
    "correct": int(correct),
}
name = MODEL.split("/")[-1]
with open(f"vm_result_{name}.json", "w") as f:
    json.dump(result, f)

print("\n" + "=" * 55)
print(f" RISULTATI INFERENZA: {MODEL}")
print("=" * 55)
print(f" - Durata effettiva        : {elapsed:.2f} s")
print(f" - Dataset utilizzato      : SST-2 ({len(workload)} frasi uniche)")
print(f" - Query elaborate in loop : {total_queries}")
print(f" - Token totali (ingresso) : {total_tokens}")
print(f" - Risposte Corrette       : {correct} su {total_queries}")
print(f" - Accuratezza             : {100 * correct / total_queries:.2f}%")
print("-" * 55)
print(f" - Latenza Media per Query : {total_latency / total_queries:.4f} s/query")
print(f" - Latenza Media per Token : {total_latency / total_tokens:.5f} s/token")
print(f" - Throughput Token        : {total_tokens / elapsed:.1f} tokens/s")
print("=" * 55)

print("\n[*] COPIA QUESTA RIGA E INCOLLALA IN run_test.py:")
print("RISULTATO_VM: " + json.dumps(result))
print(f"(salvata anche in vm_result_{name}.json)")

