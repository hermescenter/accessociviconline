---
description: "Politica di invio di Accesso Civico Online: al massimo una richiesta a settimana per ente pubblico, pochi documenti individuati, orari d'ufficio, sospensione automatica."
title: Politica di invio
---

# Politica di invio: limiti per non pesare sugli enti

**Versione 0.2 (1/12/2026).** Limite cardine deciso da Fabio Pietrosanti: al massimo una richiesta a settimana per ente. Questi limiti sono **pubblici** e sono il default della piattaforma. Una campagna può renderli più restrittivi; una **campagna pubblica non può allentarli**. Un'istanza privata può cambiarli, ma la dashboard pubblica mostra sempre i limiti effettivi di ogni campagna.

| limite | default | perché |
|---|---|---|
| **richieste inviate per ente destinatario** | **al massimo 1 a settimana** (7 giorni di calendario), considerando **tutte** le campagne e tutti i richiedenti della piattaforma | è il limite cardine: il carico su ogni ente resta quello di un cittadino qualunque |
| richieste aperte per ente, per campagna | 1 | una richiesta alla volta per lo stesso tema |
| documenti per richiesta | ≤ 5, individuati (CIG, numero atto, anno) | carico prevedibile, niente «tutti gli atti» |
| invii per giorno, stesso dominio PEC destinatario | ≤ 3 | non intasare lo stesso gestore o protocollo condiviso |
| invii per giorno, totale della campagna | ≤ 500 (rampa: 50 → 200 → 500 nelle prime tre settimane) | assorbire risposte e anomalie |
| orario di invio | lun-ven 9:00-12:00 | protocollo presidiato |
| invii il giorno prima di festivi e dal 5 al 25 agosto | no | termini che scadono con uffici chiusi |
| sospensione automatica | dinieghi per irragionevolezza > 2 %, o anomalie PEC > 5 % in un giorno | revisione umana prima di proseguire |
| sollecito | 1, al giorno 25 | promemoria, non pressione |

Solleciti, riesami e segnalazioni relativi a una richiesta già inviata **non** contano nel limite settimanale: sono il seguito della stessa pratica, previsto dalla legge. Il limite è applicato dallo scheduler a livello di **istanza**: se una campagna vorrebbe scrivere a un ente già contattato nella settimana, l'invio slitta alla settimana successiva e la dashboard lo mostra.

La stima del carico è scritta nella richiesta: «si chiedono N documenti già esistenti, in formato elettronico, senza elaborazione; è sufficiente indicare il link se già pubblicati».
