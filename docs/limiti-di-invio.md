---
description: "Politica di invio di Accesso Civico Online: al massimo una richiesta ogni N giorni per ente pubblico (predefinito 7), pochi documenti individuati, orari d'ufficio, sospensione automatica."
title: Politica di invio
---

# Politica di invio: limiti per non pesare sugli enti

**Versione 0.3 (1/12/2026).** Questi limiti sono **pubblici** e sono il default della piattaforma. Una campagna può renderli più restrittivi; una **campagna pubblica non può allentarli**. Un'istanza privata può cambiarli, ma la dashboard pubblica mostra sempre i limiti effettivi di ogni campagna.

## Il parametro principale: 1 richiesta ogni N giorni per ente

| parametro | default | a cosa serve |
|---|---|---|
| `giorni_fra_richieste_per_ente` | **7** | **serve a non dare noia all'ente.** Fra due richieste nuove allo stesso ente passano almeno N giorni, contando **tutte** le campagne e tutti i richiedenti della piattaforma. Così il carico su ogni ufficio resta quello di un cittadino qualunque. |

È un solo numero, facile da cambiare (decisione di Fabio Pietrosanti, 1/12/2026, D-01). Esempio con N = 7: se il Comune X riceve una richiesta venerdì 4/12, la successiva parte non prima di venerdì 11/12. Non c'è più una seconda regola sulla «settimana di calendario».

**Una PEC che non è mai partita consuma comunque lo slot** (D-07): se l'invio fallisce (quota del gestore, non accettazione), l'ente non riceve un nuovo tentativo prima di N giorni. È la scelta prudente: meglio un ritardo che due messaggi ravvicinati.

## Gli altri limiti

| limite | default | perché |
|---|---|---|
| richieste aperte per ente, per campagna | 1 | una richiesta alla volta per lo stesso tema |
| documenti per richiesta | ≤ 5, individuati (CIG, numero atto, anno) | carico prevedibile, niente «tutti gli atti» |
| invii per giorno, stesso dominio PEC destinatario | ≤ 3 | non intasare lo stesso gestore o protocollo condiviso |
| invii per giorno, totale della campagna | ≤ 500 (rampa: 50 → 200 → 500 nelle prime tre settimane) | assorbire risposte e anomalie |
| orario di invio | lun-ven 9:00-12:00 | protocollo presidiato |
| invii il giorno prima di festivi e dal 5 al 25 agosto | no | termini che scadono con uffici chiusi |
| sospensione automatica | dinieghi per irragionevolezza > 2 %, o anomalie PEC > 5 % in un giorno | revisione umana prima di proseguire |
| sollecito | 1, al giorno 25 | promemoria, non pressione |

Solleciti, riesami e segnalazioni relativi a una richiesta già inviata **non** contano nel limite: sono il seguito della stessa pratica. Il riesame è previsto dall'art. 5 c. 7 d.lgs. 33/2013 (<https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2013-03-14;33>); il sollecito non ha una norma specifica ed è una nostra scelta di prassi; la segnalazione ad ANAC segue la sua disciplina [da verificare la base normativa precisa]. Se una campagna vorrebbe scrivere a un ente contattato negli ultimi N giorni, l'invio slitta e la dashboard lo mostra.

## Mancate risposte e riesame

Nelle campagne, quando l'ente non risponde entro 30 giorni, il riesame si decide **in blocco** per tutte le pratiche senza risposta (D-05); resta comunque un atto per singola pratica verso il responsabile della prevenzione della corruzione e della trasparenza (RPCT) dell'ente (art. 5 c. 7 d.lgs. 33/2013). I dinieghi motivati si valutano uno per uno.

## Chi può fare cosa

Esistono solo due ruoli: **utente** e **amministratore**. Qualunque utente può creare una campagna, anche pubblica (D-11). Chi crea la campagna ne è il proprietario: approva i testi, fa le revisioni (compresa la verifica legale dei testi) e decide i riesami. L'amministratore gestisce l'istanza e può sospendere qualunque campagna.

La stima del carico è scritta nella richiesta: «si chiedono N documenti già esistenti, in formato elettronico, senza elaborazione; è sufficiente indicare il link se già pubblicati».

---

*Registro delle revisioni.* 0.3 (1/12/2026): parametro unico `giorni_fra_richieste_per_ente` (default 7) al posto di «1 a settimana»; PEC non partita consuma lo slot; riesame in blocco per i silenzi; solo ruoli utente/amministratore; campagne pubbliche aperte a tutti. 0.2 (1/12/2026): prima versione pubblica.
