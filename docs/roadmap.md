---
description: "Roadmap di Accesso Civico Online: dalle fondamenta e dal nucleo PEC all'MVP (pratiche singole e campagne private via API), poi LLM, mappatura, campagne pubbliche, escalation, moduli degli enti e scala nazionale."
title: Roadmap
---

# Roadmap

**Versione 0.3 (2/12/2026).** Ogni fase ha un criterio di uscita verificabile. Le fasi 1-4 formano l'**MVP** (release 1.0) definito nella [specifica tecnica](spec/index.md#5-mvp-cosa-entra-nella-prima-release); l'ordine segue il primo cliente, analisi-spesa-ict, che ha bisogno di campagne private via API prima che di pagine pubbliche.

| fase | contenuto | criterio di uscita |
|---|---|---|
| **0. Progetto** (ora) | specifica funzionale e [tecnica](spec/index.md), analisi legale, politica di invio, modello di richiesta, prototipo interfacce; decisioni D-01…D-11 | revisione collaborativa chiusa; revisione legale del modello; decisioni D-01, D-02, D-03, D-07 prese |
| **1. Fondamenta** (MVP, M1) | schema SQLite con trigger, eventi con catena di hash, archivio sha256, import IndicePA, job periodici, backup | schema identico alla spec (CA-01); import IPA ripetibile; ripristino da backup provato |
| **2. Nucleo PEC** (MVP, M2) | caselle, invio, sbustamento, ricevute, verifica firme, anomalie | 100 messaggi di prova fra caselle proprie con tutti gli stati riconosciuti |
| **3. Pratica singola** (MVP, M3) | profilo, richiedenti e documenti per rapporto, più caselle, PDF unico con anteprima, limite 1 richiesta ogni N giorni per ente, termini, sollecito, riesame, classificazione manuale, ZIP della pratica | 10 richieste reali, revisionate a mano, ciclo completo |
| **4. Campagne private e API** (MVP, M4 → **release 1.0**) | caricamento, prova a secco, limiti, calendario, sospensioni, variabili per ente (CIG), API privata, webhook, riesame in blocco | campagna pilota di ≥ 100 enti per analisi-spesa-ict, creata e seguita via API |
| **5. Interpretazione** | LLM sulle risposte, coda di revisione, misure di accuratezza | ≥ 95 % di accordo con la revisione umana su 200 risposte |
| **6. Mappatura enti** | crawler di Amministrazione trasparente > Accesso civico: ufficio, modulo, registro accessi, RPCT; correzioni degli utenti; open data e dashboard | mappatura di tutti gli enti IndicePA pubblicata, con metodo e tassi di copertura |
| **7. Trasparenza ed escalation** | pagine pubbliche, log, documenti, API pubblica, Telegram, statistiche trasversali, invito a pubblicare; segnalazioni ANAC con RPCT in copia, difensore civico, potere sostitutivo | campagna pilota pubblica consultabile da chiunque; modelli di escalation approvati dalla revisione legale |
| **8. Moduli degli enti** | compilazione dei moduli propri degli enti, in aggiunta alla nostra richiesta | il 50 % dei moduli mappati compilabile |
| **9. Scala** | campagne da decine di migliaia di enti | campagna nazionale senza sospensioni per anomalie della piattaforma; dashboard < 300 ms su 50.000 pratiche |

**Stato reale (collaudo del 2/12/2026).** Fasi 1-4 implementate e provate senza invii reali: installazione pulita, procedura guidata, campagna di 120 enti reali creata dall'osservatorio via API fino alla prova a secco, MCP in lettura, interfaccia web; LLM, MCP e cancellazione della posta estranea spenti di default. Criteri di uscita ancora aperti: 100 messaggi fra caselle proprie (fase 2) e 10 richieste reali (fase 3) con le caselle PEC di Fabio ([#9](https://github.com/hermescenter/accessociviconline/issues/9)); campagna pilota di ≥ 100 enti **inviata** e seguita via API (fase 4, [#10](https://github.com/hermescenter/accessociviconline/issues/10)); installazione dal vivo su Windows e macOS ([#11](https://github.com/hermescenter/accessociviconline/issues/11)). Fase 0: revisione legale del modello ([#1](https://github.com/hermescenter/accessociviconline/issues/1)) ancora da fare.

Prima campagna prevista: atti dei contratti ICT per il progetto analisi-spesa-ict (documenti non reperibili in BDNCP né sui siti), alla fine della fase 4, in forma **privata**; diventa pubblica dopo la fase 7.

## Cambiamenti rispetto alla 0.1

La mappatura con crawler passa dopo l'MVP (nell'MVP si usa la PEC di IndicePA più le correzioni manuali); campagne private e API vengono prima della trasparenza; LLM dopo l'MVP (nell'MVP la classificazione è manuale); trasparenza ed escalation unite nella fase 7.

## Cambiamenti rispetto alla 0.2

Aggiunto lo stato reale dopo il collaudo finale del 2/12/2026.
