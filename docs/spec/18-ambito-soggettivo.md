---
description: "Ambito soggettivo dell'accesso civico per ente: dati importati dal file aperto dell'osservatorio analisi-spesa-ict (categoria art. 2-bis, catena di controllo, titoli quotati con fonte), lettura via API e CLI, blocco «Ambito di applicazione» nel modello di richiesta v4."
title: "18 — Ambito soggettivo per ente"
---

# 18 — Ambito soggettivo per ente

**Versione 0.1 (2/12/2026), attuata.** Requisiti **AMB-Rnn**. Ciò che non è verificato è marcato **[da verificare]**. Dipende da: 01 (tabelle), 06 (enti), 07 (API), 10 (modelli), [modello di richiesta](../legale/modello-richiesta.md) 0.3.

## 1. Perché

Alcune società pubbliche negano l'accesso civico dicendosi «società quotate» (art. 2-bis c. 2 lett. b d.lgs. 33/2013, art. 2 c. 1 lett. p TUSP) perché hanno emesso obbligazioni quotate, anche quando quei titoli sono rimborsati da anni. L'osservatorio [analisi-spesa-ict](https://analisi-spesa-ict.mxmap.it/progetto/societa-quotate-obbligazioni/) pubblica per ogni società la catena di controllo e i titoli (ISIN, date, mercato, rimborso, fonte con sha256). La piattaforma importa quei dati e li cita nella richiesta: l'ente che vuole negare deve rispondere titolo per titolo.

## 2. Dati

**AMB-R01.** Tabella `ambito_soggettivo` (modello `AmbitoSoggettivo`, migrazione `aco_enti 0003`), una riga per codice fiscale: `slug`, `denominazione`, `tipo`, `categoria_art2bis`, `esito` (`includere`, `escludere`, `includere-pubblico-interesse`, `incerto`, `includere-ente-di-appartenenza`), `livello` (V verificato, R riferito), `motivazione`, `controllo`, `catena` (JSON), `termine` (31/12/2015, o 31/12/2021 per il comparto energetico), `titoli` (JSON: `isin`, `emissione`, `scadenza`, `mercato`, `regolamentato`, `rimborso`, `in_circolazione`, `entro_termine`, `livello`, `nota`, `fonte` con `url` e `sha256`), `prove` (JSON), `categoria_richiesta`, `conclusione_richiesta`, `url_analisi`, `fonte_versione`, `fonte_sha256` (sha256 delle regole dell'osservatorio) e il collegamento all'import (`import_fonte`, con URL e sha256 del file).

**AMB-R02.** Il file d'ingresso è il JSON aperto dell'osservatorio, formato `spesaict.ambito-soggettivo-dati/1`, con [schema](https://analisi-spesa-ict.mxmap.it/dati/ambito-soggettivo/ambito.schema.json). Si rifiuta (errore, nessuna scrittura) un file che non è JSON, ha un altro `formato`, non ha `versione` o `fonte.sha256`, ha un ente senza `cf`, `denominazione`, `tipo`, `categoria_art2bis`, `esito`, `livello`, `url_analisi`, ripete un codice fiscale o ha `titoli` che non sono una lista.

## 3. Import

**AMB-R03.** `aco ambito aggiorna` scarica `ACO_AMBITO_URL` (predefinito `https://analisi-spesa-ict.mxmap.it/dati/ambito-soggettivo/ambito.json`); `--da-file F` legge un file locale; `--istantanea` usa la copia inclusa nel pacchetto (`aco/enti/dati/ambito-soggettivo.json`, con lo schema), per l'uso senza rete e per i test. L'istantanea si aggiorna a ogni rilascio copiandola dall'osservatorio.

**AMB-R04.** Ogni import registra una riga `import_fonte` (fonte `ambito_soggettivo`, URL, sha256, righe, esito, nota con versione e sha256 delle regole) e salva il file nell'archivio content-addressed. Se lo sha256 è uguale all'ultimo import riuscito l'esito è `invariato` e non si scrive nulla (`--forza` reimporta). L'import sostituisce **tutti** i record in una transazione: un ente tolto dall'osservatorio sparisce.

**AMB-R05.** Il codice fiscale si normalizza (solo cifre e lettere maiuscole; se numerico, 11 cifre con gli zeri iniziali), sia all'import sia nella ricerca: `6382641006` trova `06382641006`. L'ente di una pratica si collega al record per `ente.codice_fiscale`.

## 4. Lettura

**AMB-R06.** Lettura pubblica (dati dell'osservatorio, nessun dato personale): `GET /api/v1/pub/ambito` (paginata, filtro `esito`) e `GET /api/v1/pub/ambito/{codice_fiscale}` (404 se manca), con `fonte` = versione, sha256 delle regole, URL e sha256 del file, data dell'import. CLI: `aco ambito mostra <cf>` (uscita 1 se manca). Nessuna scrittura via API o MCP: i dati cambiano solo con un import.

## 5. Blocco «Ambito di applicazione» nella richiesta

**AMB-R10.** Il modello `richiesta_generalizzato` **v4** è la v3 più un blocco facoltativo, prima del richiamo ai termini. Il blocco compare solo se il destinatario ha un record con `titoli` non vuoti **e** `conclusione_richiesta` (l'osservatorio la scrive solo per le società in controllo pubblico che per il criterio della circolazione non sono «quotate»). Variabili: `ambito_categoria`, `ambito_controllo`, `ambito_titoli` (righe `isin`, `data_emissione`, `mercato`, `scadenza`, `data_rimborso`, `fonte`), `ambito_analisi_url`, `ambito_conclusione`. Testo nel [modello di richiesta](../legale/modello-richiesta.md) 0.3; chiusa fissa: «Qualora codesta società ritenga di non rientrare nell'ambito, si chiede di indicarne nel provvedimento la ragione puntuale, con riferimento agli strumenti finanziari sopra elencati.»

**AMB-R11.** Le variabili si leggono dal record **al momento della composizione** (prova a secco, anteprima, PDF che parte); il PDF inviato è archiviato con il suo sha256, quindi il testo partito resta fisso anche se un import successivo cambia il record. Una riga di campagna o una bozza può spegnere il blocco con `ambito_titoli: []`.

**AMB-R12.** Le campagne create prima della v4 e le pratiche già create restano sulla loro versione (TPL-R01); la v3 non cambia. Le date si scrivono GG/MM/AAAA; un titolo senza rimborso è «in circolazione» o «non indicato».

## 6. Criteri di accettazione

1. L'istantanea del pacchetto si importa (≥ 20 enti); la seconda volta l'esito è `invariato`; con `--forza` di nuovo `ok`.
2. Un file con un altro formato, JSON rotto, un ente senza denominazione o un codice fiscale ripetuto è rifiutato e i record restano quelli di prima.
3. Un file con un solo ente sostituisce tutti i record.
4. `aco ambito aggiorna --da-file` e `aco ambito mostra` funzionano; `GET /api/v1/pub/ambito/06382641006` restituisce RAI con titoli e sha256 della fonte; un codice fiscale assente dà 404.
5. Una campagna nuova usa la v4; per un ente con il codice fiscale di RAI la prova a secco contiene il blocco con la riga di XS1237519571 (28/5/2015), l'URL `…/societa-quotate-obbligazioni/#rai` e la chiusa; per un ente senza record il testo è quello della v3. CDP (esclusa) e Trenitalia (senza titoli) non hanno blocco.

Test: `tests/test_ambito.py`.

## Registro delle revisioni

| versione | data | cambiamento |
|---|---|---|
| 0.1 | 2026-12-02 | prima stesura e attuazione (richiesta di Fabio): modello `AmbitoSoggettivo`, `aco ambito aggiorna|mostra`, istantanea nel pacchetto, API pubblica in lettura, modello `richiesta_generalizzato` v4 con il blocco «Ambito di applicazione» |
