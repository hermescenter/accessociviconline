---
title: Modelli decisionali per le PEC di risposta
description: "Come un «AI decision model» (Laya, Jev, Nev) classifica le PEC di risposta degli enti, quanto addestramento in italiano esiste e quale architettura proponiamo per Accesso Civico Online."
---

# Modelli decisionali per interpretare le PEC di risposta

**Versione 0.1 (1/12/2026).** Analisi per l'issue [#8](https://github.com/hermescenter/accessociviconline/issues/8). Le cifre su Laya, Jev e Nev sono **dichiarate dagli autori**: nessuno le ha replicate e nessun modello è stato provato sulle nostre PEC. Dove non abbiamo una fonte primaria scriviamo **[da verificare]**. Tutto ciò che è proposta è marcato «proposta per Fabio».

Il compito è quello di [spec/05-llm.md § 3](../spec/05-llm.md): dare a ogni risposta uno dei 12 tipi (ricevuta_protocollo, risposta_automatica, documenti, link, diniego, diniego_parziale, differimento, controinteressati, chiarimenti, incompetenza, richiesta_pagamento, altro) ed estrarre date, protocollo, motivi dell'art. 5-bis e PEC indicata.

## 1. Cosa intendeva Fabio con «Laya AI» e «jev training»

| Nome detto | Cosa è, molto probabilmente | Certezza |
|---|---|---|
| «Laya AI» | **Laya** di Convai Innovations: modello decisionale a pesi aperti, Apache 2.0 ([scheda](https://huggingface.co/convaiinnovations/laya)) | alta |
| «jev» | **Jev** di TypeSafe AI: modello decisionale chiuso, via API ([InfoWorld](https://infoworld.com/article/4223468/typesafe-ais-new-models-work-with-machines-not-humans.html)) | media-alta |
| «jev» (alternativa) | **JEV** di AutoTrust AI: modelli aperti ispirati a Jev, non affiliati a TypeSafe ([JEV-35B](https://huggingface.co/autotrust/jev-35b), [JEV 9B](https://huggingface.co/autotrust/JEV)) | possibile |

La coppia Laya/Jev compare insieme in letteratura (es. [arXiv:2609.28940](https://arxiv.org/abs/2609.28940)), ma questo non prova cosa intendesse Fabio. **[da chiedere a Fabio]**: TypeSafe o AutoTrust? E «training» significa «addestrarlo noi»?

Scartati: GEPA ottimizza prompt, non è un modello ([arXiv:2507.19457](https://arxiv.org/abs/2507.19457)); LLaMAntino è un LLM generativo.

## 2. Come funziona un modello decisionale su una email

Un modello decisionale **non scrive testo**. Riceve:

- uno **stato**: il testo della PEC;
- una o più **domande tipizzate**: `choice` (una fra N opzioni), `noul` (sì/no), `score` (punteggio).

Restituisce **una probabilità per ogni opzione**, in un solo passaggio. Non c'è niente da interpretare e niente da inventare: la risposta è sempre una delle opzioni previste.

Esempio per una nostra PEC:

```
stato:    "Si comunica che la richiesta prot. 12345 del 3/11/2026 è respinta
           ai sensi dell'art. 5-bis c. 2 lett. a) (protezione dei dati personali)…"
domanda1: choice  tipo ∈ {ricevuta_protocollo, …, diniego, diniego_parziale, …, altro}
domanda2: choice  motivo_5bis ∈ {c1_a…c1_g, c2_a, c2_b, c2_c, nessuno}
domanda3: noul    "l'ente chiede un pagamento?"
risposta: tipo = diniego (0,91) · motivo = c2_a (0,84) · pagamento = no (0,97)
```

Quello che **non** sa fare: estrarre testo libero. Date, numero di protocollo e PEC indicata non sono «opzioni»: servono regole o un LLM.

### La pipeline concreta per le nostre PEC

1. **Busta PEC.** Si leggono `daticert.xml` e `postacert.eml` con il modulo `email` di Python. Le ricevute di sistema (accettazione, consegna) si separano con regole certe.
2. **Pulizia.** HTML → testo, via il messaggio citato, firme e disclaimer.
3. **Allegati.** Testo dei PDF (pypdf/pdfminer), OCR con Tesseract `ita` per gli scansionati, apertura dei `.p7m`. Spesso la decisione vera è nell'allegato, non nel corpo.
4. **Segmentazione.** Gli encoder classici leggono 512 token; Laya multilingue 1024 (fino a 8192). Un provvedimento lungo va spezzato, oppure si usano le parti chiave (oggetto, dispositivo).
5. **Classificazione del tipo**, poi **estrazione dei campi**, poi **revisione umana** dei casi incerti.

## 3. Censimento dei modelli

| Nome | Tipo | Licenza | CPU locale | Italiano / qualità | Link |
|---|---|---|---|---|---|
| Laya | decision model, ModernBERT-large, 421M | Apache 2.0 | sì | solo inglese | [HF](https://huggingface.co/convaiinnovations/laya) |
| laya-multilingual | decision model, mmBERT-base, 322M | Apache 2.0 | sì, 193–464 ms a richiesta | «100+ lingue», 45/51 usabili; italiano non nominato **[da verificare]** | [HF](https://huggingface.co/convaiinnovations/laya) |
| Jev (TypeSafe) | decision model chiuso | commerciale, API | no | inglese; nessun dato sull'italiano | [InfoWorld](https://infoworld.com/article/4223468/typesafe-ais-new-models-work-with-machines-not-humans.html) |
| JEV-35B (AutoTrust) | decision model da Qwen3.5-35B-A3B | Apache 2.0 | no (GPU ≥ 32–80 GB) | «English-centric» | [HF](https://huggingface.co/autotrust/jev-35b) |
| JEV 9B (AutoTrust) | distillato da Jev, base Qwen3.5-9B | Apache 2.0 | solo se esiste un GGUF **[da verificare]** | inglese, multilingue non valutato | [HF](https://huggingface.co/autotrust/JEV) |
| Nev (mii-llm) | decision model bilingue EN/IT, ~0,4B | Apache 2.0 | sì, via release GGUF | italiano tradotto a macchina; 45–47 % su test sintetici | [HF](https://huggingface.co/mii-llm/nev) |
| Italian-Legal-BERT | encoder giuridico italiano | AFL-3.0 | sì | testi di giurisprudenza civile; da fine-tunare | [HF](https://huggingface.co/dlicari/Italian-Legal-BERT) |
| dbmdz bert-base-italian-xxl | encoder italiano | MIT **[da verificare]** | sì | da fine-tunare | [HF](https://huggingface.co/dbmdz/bert-base-italian-xxl-cased) |
| mmBERT-base | encoder multilingue (base di laya-multilingual) | **[da verificare]** | sì | da fine-tunare | [HF](https://huggingface.co/jhu-clsp/mmBERT-base) |
| SetFit + e5/mpnet multilingue | classificatore con pochi esempi | Apache 2.0 **[da verificare]** | sì | buono con 20–50 esempi per classe (RAFT, inglese) | [paper](https://arxiv.org/abs/2209.11055) |
| LLaMAntino-3-ANITA 8B | LLM generativo italiano | **[da verificare]** | lento (GGUF) | per estrarre, non per decidere | [HF](https://huggingface.co/swap-uniba/LLaMAntino-3-ANITA-8B-Inst-DPO-ITA) |

**Quanto «training italiano fatto bene» c'è?** Poco.

- **Laya**: nessun checkpoint italiano. Il multilingue non nomina l'italiano.
- **Jev**: nessun dato sull'italiano; un audit indipendente ([arXiv:2610.36311](https://arxiv.org/abs/2610.36311), Brom) trova che le confidenze di Jev, calibrate in inglese, reggono solo in 8 locale su 51.
- **Nev** è l'unico decision model addestrato anche in italiano: 713.198 esempi metà inglese e metà italiano, ma l'italiano è **tradotto a macchina** e la valutazione è **sintetica**. Accuratezza 45,5 % (v2) e 46,6 % (v3); gli autori dicono che nessuna soglia di confidenza è utilizzabile. È un prototipo di ricerca.
- Non esiste un benchmark pubblico di email o PEC amministrative italiane, né un dataset di risposte FOIA: **il corpus lo dobbiamo costruire noi**.

### Numeri chiave di Laya (dalla scheda)

- Senza addestramento sul compito: 0,362 (inglese) e 0,342 (multilingue) su typed-decisions, **sotto** la classe più frequente (0,461).
- Dopo fine-tuning (`laya-typed-decisions`): 0,766, contro 0,727 riportato per Jev.
- Molte opzioni: Banking77 (77 classi) 0,425, contro 0,870 di Jev. Con 12 classi l'effetto dovrebbe essere minore **[da verificare]**.
- Probabilità troppo sicure: la ricalibrazione porta l'ECE da 0,466 a 0,081.
- Fine-tuning: notebook Kaggle su 2 GPU T4 gratuite.
- Un preprint indipendente ([arXiv:2610.02267](https://arxiv.org/abs/2610.02267), senza revisione) trova che Laya cambia il 30 % delle risposte se si inverte l'ordine delle opzioni.

## 4. Confronto con un LLM intero e con la giuria

| | Regole | Classificatore / decision model fine-tunato | LLM intero | Giuria di LLM |
|---|---|---|---|---|
| Uscita | certa | sempre un'opzione prevista | testo da validare (schema JSON) | voto fra più LLM |
| Ripetibile | sì | sì (pesi fissi) | non garantito, anche a temperatura 0 | meno ancora |
| CPU locale | sì | sì, decine–centinaia di ms | 7–8B: secondi per PEC | costo × N |
| Estrae campi liberi | regex | no | sì | sì |
| Prompt injection | immune | uscita chiusa, ma può sbagliare | attaccabile ([arXiv:2512.10104](https://arxiv.org/abs/2512.10104)) | attaccabile |
| Dati etichettati | nessuno | centinaia | pochi esempi | pochi esempi |

La letteratura recente (es. [arXiv:2406.08660](https://arxiv.org/abs/2406.08660), [arXiv:2502.11830](https://arxiv.org/abs/2502.11830); letti solo gli abstract) trova che un modello piccolo addestrato sul compito batte un LLM usato senza esempi; il risultato non è unanime. Anche per Jev vale: un LLM aperto letto sulle probabilità delle opzioni e fine-tunato con LoRA lo supera ([arXiv:2610.17205](https://arxiv.org/abs/2610.17205)).

La giuria ha senso solo per i casi incerti o come controllo a campione, non su tutte le PEC.

## 5. Proposta per Fabio

### Architettura

1. **Regole** su `daticert.xml` e frasi tipiche: ricevute di protocollo e risposte automatiche escono qui. Regex e `dateparser` per protocollo, date e PEC indicata.
2. **Classificatore italiano fine-tunato** per i 12 tipi e per i motivi art. 5-bis (valori chiusi). Candidati da confrontare: TF-IDF + regressione logistica calibrata (solo scikit-learn), SetFit multilingue, laya-multilingual fine-tunato, Nev, un encoder italiano (dbmdz, Italian-Legal-BERT).
3. **LLM** solo sotto soglia di confidenza e per estrarre campi in testo libero o citazioni, con uscita vincolata a schema JSON. Facoltativo, disattivabile.
4. **Revisione umana** sui disaccordi fra livelli e sui casi incerti; ogni correzione diventa una nuova etichetta.

Jev (TypeSafe) è escluso come motore: chiuso, non gira in locale, le PEC con dati personali uscirebbero dal server. Al più è un confronto su PEC anonimizzate. JEV-35B è troppo pesante.

### Dati necessari

- **300–500 PEC reali etichettate a mano**, almeno 30 per classe [S]. Senza questo set nessun confronto ha senso.
- Un insieme tenuto da parte per calibrare le confidenze **in italiano** (l'audit Brom mostra che la calibrazione inglese non si trasferisce).

### Piano di prova

Sullo stesso set, per ciascun candidato:

- F1 per ogni classe e matrice di confusione;
- calibrazione (ECE) prima e dopo ricalibrazione;
- stabilità all'ordine delle opzioni (per i decision model);
- ripetibilità su più esecuzioni;
- latenza e RAM su CPU;
- resistenza a PEC con istruzioni nascoste nel testo.

Si adotta il più semplice che raggiunge il criterio della fase 5 della [roadmap](../roadmap.md): ≥ 95 % di accordo con la revisione umana su 200 risposte.

## 6. Lacune aperte

- L'italiano è fra le 45 lingue «usabili» di laya-multilingual? **[da verificare]**
- Esiste un GGUF di JEV 9B? Prestazioni CPU del GGUF di Nev? **[da verificare]**
- I preprint «alla Jev» (2610.24929, 2610.02076, 2611.18629) non sono stati letti **[da verificare]**.

## Fonti

- Laya: <https://huggingface.co/convaiinnovations/laya>
- Jev (TypeSafe): <https://infoworld.com/article/4223468/typesafe-ais-new-models-work-with-machines-not-humans.html>
- JEV AutoTrust: <https://huggingface.co/autotrust/jev-35b>, <https://huggingface.co/autotrust/JEV>
- Nev: <https://huggingface.co/mii-llm/nev>
- Audit Brom: <https://arxiv.org/abs/2610.36311>
- Preprint Li: <https://arxiv.org/abs/2610.02267>
- Releasing the Inner Jev: <https://arxiv.org/abs/2610.17205>
- Barbosa: <https://arxiv.org/abs/2609.28940>
- Italian-Legal-BERT: <https://huggingface.co/dlicari/Italian-Legal-BERT>
- SetFit: <https://arxiv.org/abs/2209.11055>
- Thoughtworks (6 documenti, campione troppo piccolo): <https://www.thoughtworks.com/insights/blog/generative-ai/evaluating-decision-models-for-document-categorization>

## Registro delle revisioni

| Versione | Data | Modifica |
|---|---|---|
| 0.1 | 1/12/2026 | Prima versione, da quattro rapporti verificati (#8). |
