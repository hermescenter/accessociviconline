---
title: "Analisi delle risposte"
description: "Come Accesso Civico Online legge le risposte degli enti: testo di tutti i documenti (PDF, scansioni, p7m, DOCX, ZIP), interpretazione solo via LLM con revisione umana, schema di estrazione configurabile per campagna (domande, campi, metadati) e KPI dichiarativi, esportati via API, CSV, JSON e webhook."
---

# Analisi delle risposte

**Versione 0.1 (7/12/2026), attuata e provata con un LLM finto e documenti sintetici; nessuna risposta reale ancora.** Specifica: [20 — Analisi delle risposte](spec/20-analisi-risposte.md) e [05 — LLM](spec/05-llm.md). Issue [#19](https://github.com/hermescenter/accessociviconline/issues/19).

## Le due decisioni (Fabio, 7/12/2026)

1. **All'inizio l'interpretazione si fa solo via LLM**: una pipeline semplice e completa. Le regole fisse di oggi restano come **segnale registrato**; dopo, misurando, si scorporano pezzi in software dedicato per ridurre il costo (regole, classificatori addestrati, [#8](https://github.com/hermescenter/accessociviconline/issues/8)).
2. **Ogni campagna dichiara le domande che la richiesta pone e i metadati che le risposte devono arricchire**: un framework configurabile (lo **schema di estrazione**) con i **KPI** da calcolare.

## Che cosa succede a una risposta

| passo | che cosa fa | chi decide |
|---|---|---|
| 1. documenti | corpo e ogni allegato, anche dentro `.p7m`, `.zip` ed `.eml` annidati; testo da PDF, DOCX, ODT, XLSX; OCR delle scansioni se installato; tutto archiviato con sha256 | software |
| 2. interpretazione | tipo della risposta (documenti, diniego con i motivi dell'art. 5-bis, chiarimenti, protocollo…) e, per **ogni documento**: che documento è, a quale voce richiesta e a quali CIG corrisponde, se soddisfa la richiesta o il ripiego | LLM propone, software controlla le citazioni |
| 3. estrazione | i campi dello schema della campagna, ciascuno con la frase del documento da cui viene e una confidenza | LLM propone, software valida e normalizza |
| 4. revisione | dinieghi, chiarimenti, documenti e ogni caso incerto vanno a una persona; solo ricevute di protocollo e risposte automatiche sopra soglia passano da sole | persona |
| 5. KPI ed esportazione | risposte entro 30 giorni, dinieghi per motivo, documenti ottenuti… via API, CSV, JSON, pagina della campagna; metadati al consumatore con webhook `estrazione.completata` | software |

Impostazione: `interpretazione_motore = "llm"` (predefinita), `"regole+llm"` o `"regole"` in `config.toml`; l'LLM resta da accendere con `llm_attivo = true` e l'extra `[llm]`. Senza LLM ogni risposta va in revisione umana.

## Schema di estrazione: un esempio breve

```yaml
formato: aco.schema-estrazione/1
codice: contratti-cloud
nome: Contratti cloud
applica_a: {campagne: ["cloud-*"]}
domande:
  - {codice: Q1, testo: "Quale prodotto è stato comprato, ed è cloud?", voci_richieste: [1], campi: [prodotto, cloud]}
campi:
  - {nome: prodotto, tipo: testo, ripetibile: true, obbligatorio: true, descrizione: "Prodotto o piattaforma"}
  - nome: cloud
    tipo: booleano
    descrizione: "Servizio cloud (IaaS, PaaS, SaaS)? sì/no"
    consumatore: {campo: imbuto.asse_cloud, asse: cloud, mappa: {"true": incluso-certo, "false": escluso-certo}}
kpi:
  - {codice: tasso_risposta_30g, nome: Risposte entro 30 giorni, misura: quota, filtro: {inviata: true},
     numeratore: {giorni_prima_risposta: {"<=": 30}}, per: [campagna, categoria_ente], unita: "%"}
```

Tipi dei campi: `testo`, `numero`, `importo_eur` («1.234,56 €», «12 mila»), `data` (giorno-mese-anno), `booleano`, `enum` (con sinonimi: «AWS» → `amazon`), `cig`, `paese` (codice ISO), `elenco`. Un valore senza citazione nel documento, fuori dai valori ammessi o con un CIG che non è della pratica è registrato come **non valido** e non conta.

I KPI sono **dichiarativi**: una misura (conteggio, quota, somma, media, mediana, rapporto) su pratiche, documenti o valori estratti, con filtri e gruppi; nessuna formula eseguita.

## Comandi e API

| azione | CLI | API |
|---|---|---|
| importare uno schema | `aco estrazione importa schema.yaml` | `POST /api/v1/schemi-estrazione` |
| estrarre le risposte già interpretate | `aco estrazione estrai [--campagna X]` | (automatico dopo l'interpretazione) |
| metadati estratti | `aco estrazione esporta X [--formato csv] [--dopo id]` | `GET /api/v1/campagne/X/estrazioni[?formato=csv&dopo=id]` |
| KPI | `aco estrazione kpi X [--formato csv]` | `GET /api/v1/campagne/X/kpi`, pubblici in `GET /api/v1/pub/campagne/X/kpi` |
| conferma, correzione, scarto | `aco estrazione decidi id conferma` | `POST /api/v1/estrazioni/id/decisione` |

## Il primo consumatore: l'osservatorio sulla spesa ICT

Gli schemi delle cinque campagne A-E dell'[osservatorio analisi-spesa-ict](https://analisi-spesa-ict.mxmap.it/progetto/campagne-accesso-civico-ict/#analisi-delle-risposte) sono negli esempi del repository (`esempi/estrazione/`): listini delle convenzioni, acquisti in adesione, servizi del Polo Strategico Nazionale, contratti incerti e residuo PNRR, con la mappatura di ogni campo agli assi della sua analisi (è cloud? quale giurisdizione?) e dieci KPI. Sono proposte: i numeri arriveranno con le prime risposte.

## Registro delle revisioni

| versione | data | cambiamento |
|---|---|---|
| 0.1 | 7/12/2026 | prima versione (decisioni di Fabio del 7/12/2026, #19) |
