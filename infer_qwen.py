import sys
import re
import json
import time
import string
import torch
from transformers import AutoTokenizer, AutoModelForCausalLM
from datasets import load_dataset

# python infer_qwen_supergpqa.py <modello> <durata_s> supergpqa [url_api]
torch.set_num_threads(4)

MODEL = sys.argv[1] if len(sys.argv) > 1 else "Qwen/Qwen2.5-0.5B-Instruct"
DURATION = int(sys.argv[2]) if len(sys.argv) > 2 else 300
TASK_TYPE = sys.argv[3] if len(sys.argv) > 3 else "supergpqa"   # ignorato: usa sempre SuperGPQA matematica
API_URL = sys.argv[4] if len(sys.argv) > 4 else None            # es. http://IP_PC:8000 (opzionale)

MAX_NEW_TOKENS = 8
ANSWER_PREFIX = "Answer: ("   # inizio della risposta gia' scritto: il modello continua con la lettera
PROMPT_SUFFIX = "\nReply with only the letter of the correct option."

print("[*] Inizializzazione Test Green AI...")
print(f"    Modello : {MODEL}")
print(f"    Durata  : {DURATION} secondi")
print(f"    Task    : {TASK_TYPE} (SuperGPQA - Mathematics)")

# 2. DATASET (solo matematica; 100 domande fisse: stesso seed = stesse domande nello stesso ordine)
print("[*] Download del dataset in corso...")
dataset_hf = load_dataset("m-a-p/SuperGPQA", split="train")
math_hf = dataset_hf.filter(lambda r: r["field"] == "Mathematics")
print(f"[*] Domande di matematica trovate: {len(math_hf)}")
workload = math_hf.shuffle(seed=42).select(range(100)).to_list()
print(f"[*] Caricate {len(workload)} query dal dataset.")

# 3. MODELLO
print(f"[*] Caricamento di {MODEL} in memoria...")
device = "cuda" if torch.cuda.is_available() else "cpu"
dtype = torch.bfloat16 if device == "cuda" else torch.float32
tokenizer = AutoTokenizer.from_pretrained(MODEL)
model = AutoModelForCausalLM.from_pretrained(MODEL, dtype=dtype).to(device)
model.eval()
model.generation_config.max_length = None   # toglie l'avviso su max_length
print(f"    Device: {device}")


def build_prompt(item):
    opts = "\n".join(f"{l}. {o}" for l, o in zip(string.ascii_uppercase, item["options"]))
    return f"Question: {item['question']}\n{opts}{PROMPT_SUFFIX}"


def extract_letter(text, n_options):
    valid = string.ascii_uppercase[:n_options]
    pattern = (r"^\s*(?:(?:the\s+)?(?:correct\s+)?(?:answer|option)(?:\s+is)?\s*:?\s*)?"
               rf"\**\(?([{valid}])(?=[ \t]+is the correct|\)|\.|:|\*|[ \t]*$|[ \t]*\n)")
    m = re.search(pattern, text, flags=re.I)
    return m.group(1).upper() if m else None


def generate(prompt):
    msgs = [{"role": "user", "content": prompt}]
    text = tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True) + ANSWER_PREFIX
    inputs = tokenizer(text, return_tensors="pt", add_special_tokens=False).to(device)
    n_in = inputs["input_ids"].shape[1]
    limit = model.config.max_position_embeddings - MAX_NEW_TOKENS
    if n_in > limit:
        raise ValueError(f"Prompt troppo lungo: {n_in} token (limite {limit})")
    out = model.generate(**inputs, max_new_tokens=MAX_NEW_TOKENS, do_sample=False,
                         pad_token_id=tokenizer.eos_token_id)
    new_ids = out[0][n_in:]
    return tokenizer.decode(new_ids, skip_special_tokens=True), len(new_ids), n_in


# 4. WARM-UP E SINCRONIZZAZIONE
print("[*] Esecuzione del Warm-up hardware...")
with torch.inference_mode():
    generate("Question: What is 2 + 2?\nA. 3\nB. 4" + PROMPT_SUFFIX)

input(">>> PRONTO. Avvia l'API di Grafana e premi INVIO qui per partire... ")

# 5. MISURA A TEMPO (energia + accuratezza sulle stesse query)
total_tokens = 0     # token generati (R)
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
        ans, n_new, _ = generate(build_prompt(item))
        total_latency += time.time() - q_start

        pred = extract_letter(ans, len(item["options"]))
        ok = pred == item["answer_letter"]
        correct += ok

        total_tokens += n_new
        total_queries += 1
        idx += 1
        print(f"    query {total_queries}: estratto={pred} atteso={item['answer_letter']} "
              f"{'OK' if ok else 'X'}  ({correct}/{total_queries}) risposta={ans!r}", flush=True)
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
name = MODEL.split("/")[-1] + "_supergpqa_math"
with open(f"vm_result_{name}.json", "w") as f:   # salvato subito, anche se cade SSH
    json.dump(result, f)

print("\n" + "=" * 55)
print(f" RISULTATI INFERENZA: {MODEL}")
print("=" * 55)
print(f" - Durata effettiva        : {elapsed:.2f} s")
print(f" - Dataset utilizzato      : SuperGPQA Mathematics ({len(workload)} domande)")
print(f" - Query elaborate in loop : {total_queries}")
print(f" - Token totali generati   : {total_tokens}")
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

# 7. OPZIONALE: se la VM raggiunge l'API del PC, scarica subito il summary
if API_URL:
    try:
        import requests
        time.sleep(20)  # lascia a Prometheus il tempo dell'ultimo scrape
        r = requests.get(f"{API_URL}/api/v1/telemetry/summary", params={
            "start": t0, "end": t1, "functional_units": total_tokens}, timeout=30)
        r.raise_for_status()
        with open(f"summary_vm_{name}.json", "w") as f:
            json.dump(r.json(), f, indent=4)
        print(f"[+] Summary scaricato dall'API: summary_vm_{name}.json")
    except Exception as e:
        print(f"[!] API non raggiungibile dalla VM ({e}). Usa run_test.py sul PC.")
