---
description: "Roadmap di Accesso Civico Online: dalle fondamenta e dal nucleo PEC all'MVP (pratiche singole e campagne private via API), poi LLM, mappatura, campagne pubbliche, escalation, moduli degli enti e scala nazionale."
title: Roadmap
---

# Roadmap

**Versione 0.7 (9/12/2026).** Ogni fase ha un criterio di uscita verificabile. Le fasi 1-4 formano l'**MVP** (release 1.0) definito nella [specifica tecnica](spec/index.md#5-mvp-cosa-entra-nella-prima-release); l'ordine segue il primo cliente, analisi-spesa-ict, che ha bisogno di campagne private via API prima che di pagine pubbliche.

| fase | contenuto | criterio di uscita |
|---|---|---|
| **0. Progetto** (in chiusura) | specifica funzionale e [tecnica](spec/index.md), analisi legale, politica di invio, modello di richiesta, prototipo interfacce; decisioni D-01…D-11 | revisione collaborativa chiusa; revisione legale del modello; decisioni D-01, D-02, D-03, D-07 prese |
| **1. Fondamenta** (MVP, M1) | schema SQLite con trigger, eventi con catena di hash, archivio sha256, import IndicePA, job periodici, backup | schema identico alla spec (CA-01); import IPA ripetibile; ripristino da backup provato |
| **2. Nucleo PEC** (MVP, M2) | caselle, invio, sbustamento, ricevute (firme ignorate dal 9/12/2026, D-32), anomalie | 100 messaggi di prova fra caselle proprie con tutti gli stati riconosciuti |
| **3. Pratica singola** (MVP, M3) | profilo, richiedenti e documenti per rapporto, più caselle, PDF unico con anteprima, limite 1 richiesta ogni N giorni per ente, termini, sollecito, riesame, classificazione manuale, ZIP della pratica | 10 richieste reali, revisionate a mano, ciclo completo |
| **4. Campagne private e API** (MVP, M4 → **release 1.0**) | caricamento, prova a secco, limiti, calendario, sospensioni, variabili per ente (CIG), API privata, webhook, riesame in blocco | campagna pilota di ≥ 100 enti per analisi-spesa-ict, creata e seguita via API (categorie di richiesta riusabili, fino a 10 CIG dello stesso ente per richiesta, blocco «Ambito di applicazione» per le società con obbligazioni quotate) |
| **5. Interpretazione** | LLM sulle risposte (solo LLM all'inizio, D-30), coda di revisione, analisi delle risposte con schemi di estrazione e KPI per campagna ([spec 20](spec/20-analisi-risposte.md), D-31), misure di accuratezza | ≥ 95 % di accordo con la revisione umana su 200 risposte |
| **6. Mappatura enti** | crawler di Amministrazione trasparente > Accesso civico: ufficio, modulo, registro accessi, RPCT; correzioni degli utenti; open data e dashboard | mappatura di tutti gli enti IndicePA pubblicata, con metodo e tassi di copertura |
| **7. Trasparenza ed escalation** | pagine pubbliche, log, documenti, API pubblica, Telegram, statistiche trasversali, invito a pubblicare; segnalazioni ANAC con RPCT in copia, difensore civico, potere sostitutivo | campagna pilota pubblica consultabile da chiunque; modelli di escalation approvati dalla revisione legale |
| **8. Moduli degli enti** | compilazione dei moduli propri degli enti, in aggiunta alla nostra richiesta | il 50 % dei moduli mappati compilabile |
| **9. Scala** | campagne da decine di migliaia di enti | campagna nazionale senza sospensioni per anomalie della piattaforma; dashboard < 300 ms su 50.000 pratiche |

**Stato reale (2/12/2026, sera).** Fasi 1-4 implementate e provate **senza invii reali** (dettaglio in [spec § 5.0](spec/index.md#50-stato-reale)): installazione con `uv tool` e `pipx` collaudata in CI su Linux, macOS e Windows ([#11](https://github.com/hermescenter/accessociviconline/issues/11), chiusa); campagna di 120 enti reali creata dall'osservatorio via API fino alla prova a secco; API con webhook, idempotenza e audit ([#12](https://github.com/hermescenter/accessociviconline/issues/12), chiusa); CLI e web completi per la pratica singola ([#14](https://github.com/hermescenter/accessociviconline/issues/14), chiusa); categorie di richiesta ([spec 17](spec/17-categorie-richiesta.md), [#16](https://github.com/hermescenter/accessociviconline/issues/16)) e ambito soggettivo ([spec 18](spec/18-ambito-soggettivo.md), [#17](https://github.com/hermescenter/accessociviconline/issues/17)); nessun limite per dominio PEC (decisione di Fabio del 2/12/2026). LLM, MCP e cancellazione della posta estranea spenti di default. Criteri di uscita ancora aperti: 100 messaggi fra caselle proprie (fase 2) e 10 richieste reali (fase 3) con le caselle PEC di Fabio ([#9](https://github.com/hermescenter/accessociviconline/issues/9)); campagna pilota di ≥ 100 enti **inviata** e seguita via API (fase 4, [#10](https://github.com/hermescenter/accessociviconline/issues/10)); decisioni D-23 e D-24 ([#15](https://github.com/hermescenter/accessociviconline/issues/15)). Fase 0: revisione legale del [modello di richiesta](legale/modello-richiesta.md) 0.3 ([#1](https://github.com/hermescenter/accessociviconline/issues/1)) ancora da fare. Fase 5: alternativa all'LLM con un modello decisionale in valutazione ([#8](https://github.com/hermescenter/accessociviconline/issues/8), [analisi](analisi/modelli-decisionali-email.md)).

**Analisi delle risposte (7/12/2026, decisioni di Fabio D-30 e D-31).** La fase 5 parte con la pipeline completa **solo LLM** (testo di tutti i documenti, classificazione della risposta e di ogni documento, estrazione dei campi secondo lo schema della campagna, KPI), attuata e provata con un LLM finto e documenti sintetici ([spec 20](spec/20-analisi-risposte.md), [#19](https://github.com/hermescenter/accessociviconline/issues/19)); il criterio di uscita resta la misura su risposte reali. Lo scorporo in software dedicato (#8) viene dopo, misurando il segnale delle regole contro le decisioni dell'LLM.

**Campagna permanente (proposta, 3/12/2026).** Obiettivo di Fabio: dopo la prima campagna, l'osservatorio alimenta ogni giorno via API una campagna sempre aperta ([spec 19](spec/19-campagna-permanente.md), [#18](https://github.com/hermescenter/accessociviconline/issues/18)). Entra dopo la fase 4 e dopo il primo ciclo completo di risposte della prima campagna; criterio di uscita: 30 giorni di lotti giornalieri approvati senza righe respinte dal campione e senza richieste doppie verso lo stesso ente.

Prima campagna prevista: atti dei contratti ICT per il progetto analisi-spesa-ict (documenti non reperibili in BDNCP né sui siti; [campagne descritte dall'osservatorio](https://analisi-spesa-ict.mxmap.it/progetto/campagne-accesso-civico-ict/)), alla fine della fase 4, in forma **privata**; diventa pubblica dopo la fase 7.

## Registro delle revisioni

- **0.7 (9/12/2026).** Fase 2: le ricevute non verificano più le firme (D-32); il criterio di uscita resta.
- **0.6 (7/12/2026).** Fase 5: interpretazione solo LLM all'inizio (D-30) e analisi delle risposte con schemi di estrazione e KPI (D-31, spec 20), attuate senza risposte reali.
- **0.5 (3/12/2026).** Campagna permanente (spec 19, proposta, #18) con il suo criterio di uscita.
- **0.4 (2/12/2026).** Stato reale aggiornato: #11, #12, #13, #14 chiuse; categorie di richiesta, ambito soggettivo, fino a 10 CIG per richiesta, nessun limite per dominio PEC; issue aperte #1, #8, #9, #10, #15.
- **0.3 (2/12/2026).** Aggiunto lo stato reale dopo il collaudo finale del 2/12/2026.
- **0.2 (1/12/2026).** La mappatura con crawler passa dopo l'MVP (nell'MVP si usa la PEC di IndicePA più le correzioni manuali); campagne private e API vengono prima della trasparenza; LLM dopo l'MVP (nell'MVP la classificazione è manuale); trasparenza ed escalation unite nella fase 7.
- **0.1 (1/12/2026).** Prima stesura.
