# Prove di inferenza AI su HPE DL380A

Prove del 30/11/2026 per verificare se un carico di inferenza AI su una VM produce variazioni misurabili sul server.

## Script

| Script | Dove | Cosa fa |
|---|---|---|
| `run_base.py` | PC | Misura la baseline e salva riepilogo e serie temporali |
| `infer_lingua.py` | VM | Sentiment analysis su SST-2 |
| `infer_qwen.py` | VM | Domande di matematica a scelta multipla (SuperGPQA) |
| `run_test.py` | PC | Raccoglie tramite API le misure di una prova |
| `confronta.py` | PC | Ricalcola netto e SCI per query e confronta i modelli |

## Esecuzione

1. PC: `python run_base.py`
2. VM, un modello alla volta (quando compare `PRONTO`, premere INVIO):

```bash
python -u infer_lingua.py distilbert-base-uncased-finetuned-sst-2-english 300 generico
python -u infer_lingua.py siebert/sentiment-roberta-large-english 300 generico
python -u infer_qwen.py Qwen/Qwen2.5-0.5B-Instruct 300 supergpqa
python -u infer_qwen.py Qwen/Qwen2.5-1.5B-Instruct 300 supergpqa
```

3. PC, dopo ogni modello: `python run_test.py <nome_prova> summary_idle.json`, incollando la riga `RISULTATO_VM`.
   Nomi usati: `ai_distilbert_sst2`, `ai_roberta_sst2`, `ai_qwen05_supergpqa`, `ai_qwen15_supergpqa`.
4. PC: `python confronta.py`

`run_test.py` e `confronta.py` leggono e salvano i file nella cartella da cui vengono lanciati. `run_base.py` sovrascrive i file della baseline.

## Impostazioni

- Inferenza su CPU, 4 thread PyTorch, una richiesta alla volta. GPU esclusa.
- SST-2: validation set, 872 frasi.
- SuperGPQA: campo Mathematics, 100 domande, seed 42.
- Qwen: risposta avviata con `Answer: (`, massimo 8 token, senza campionamento.
- Una baseline e una run energetica per modello, di circa 300 s; metriche campionate ogni 15 s.

## Risultati (solo server)

Baseline: **306,45 W**.

| Modello | Query | Potenza (W) | Extra (W) | J/query | J/query netti | SCI (g/query) |
|---|---|---|---|---|---|---|
| DistilBERT | 9505 | 330,05 | 23,60 | 10,42 | 0,745 | 0,00072 |
| RoBERTa Large | 1289 | 330,30 | 23,85 | 76,87 | 5,55 | 0,00534 |
| Qwen 0.5B | 159 | 333,00 | 26,55 | 628,30 | 50,09 | 0,0436 |
| Qwen 1.5B | 50 | 333,14 | 26,69 | 2098,80 | 168,15 | 0,1458 |

Lo SCI è solo operativo: intensità di carbonio assunta di 250 gCO2eq/kWh, emissioni incorporate escluse.
I netti sono quelli di `confronta.py`: `run_test.py` usa la durata misurata dalla VM, che può differire da quella integrata dall'API.

## Accuratezza

| Modello | Risultato |
|---|---|
| DistilBERT | 91,03% (con ripetizioni del dataset) |
| RoBERTa Large | 92,47% (con ripetizioni del dataset) |
| Qwen 0.5B | 15/100 |
| Qwen 1.5B | 20/100 (prova separata da quella energetica) |

Per Qwen, le percentuali nella colonna `corrette_pct` di `confronto.csv` riguardano le run energetiche e non vanno usate come accuratezza sulle 100 domande.

## Conclusioni

- Durante l'inferenza la potenza media del server è superiore alla baseline di circa 24-27 W, con maggiore uso di CPU e bus memoria.
- RoBERTa richiede circa 7,4 volte più energia per query di DistilBERT.
- Qwen 1.5B richiede circa 3,3 volte più energia per query di Qwen 0.5B.
- Non si osservano effetti su temperatura e raffreddamento attribuibili con sicurezza al carico.

## Limiti

Risultati preliminari: una run per modello, una sola baseline, altri carichi del server non controllati.
I due Qwen hanno elaborato un numero diverso di query (159 e 50).
La run energetica di Qwen 1.5B dura circa 319 s, con 315 s integrati.