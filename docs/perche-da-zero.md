---
title: Perché costruiamo da zero
description: "Perché Accesso Civico Online non è un fork di froide o Alaveteli: motivi tecnici e funzionali verificati sul codice, cosa fanno bene e quali idee riprendiamo."
---

# Perché costruiamo da zero (e non usiamo froide o Alaveteli)

**Versione 0.3 (2/12/2026).** Decisione di Fabio Pietrosanti del 1/12/2026: Accesso Civico Online si scrive da zero, con un design nostro, **senza fork** di [froide](https://github.com/okfde/froide) (Open Knowledge Foundation Deutschland, base di FragDenStaat) né di [Alaveteli](https://github.com/mysociety/alaveteli) (mySociety, base di WhatDoTheyKnow). Questa pagina spiega il perché.

Le verifiche sono state fatte il 1/12/2026 sul ramo `main` di froide e sul ramo `develop` di Alaveteli. Dove non abbiamo letto il file per intero scriviamo **[da verificare]**.

Costruire da zero non vuol dire scrivere tutto: usiamo il più possibile librerie esistenti (posta, code, PDF, firma, festività, web, MCP) e scriviamo solo la colla e la logica dell'accesso civico italiano. Vedi la [specifica tecnica](spec/index.md).

## 1. I nostri vincoli

1. Python, SQLite, licenza AGPL-3.0.
2. Gira anche sul computer di una persona: installazione con un comando (`pipx` o `uv tool`), tutto in una cartella dati, nessun servizio esterno obbligatorio (niente Redis, database server o Docker).
3. Solo PEC, inviata dalla casella del richiedente, con ricevute come prova.
4. Procedura dell'accesso civico generalizzato (art. 5 d.lgs. 33/2013).
5. Al massimo 1 richiesta ogni N giorni per ente (predefinito 7, configurabile).
6. Fotografia della firma autografa caricata nel profilo, apposta in richiesta, sollecito, riesame e segnalazione; mai pubblica (vedi [spec/14-firma-autografa.md](spec/14-firma-autografa.md)).

7. API e MCP con le stesse funzioni e gli stessi permessi: pubblico in sola lettura, privato autenticato; invio, approvazioni e segnalazioni ANAC mai via MCP.

Per l'uso locale vedi [spec/12-locale-desktop.md](spec/12-locale-desktop.md).

## 2. Motivi tecnici

| # | tema | froide | Alaveteli | perché pesa per noi |
|---|---|---|---|---|
| T1 | Linguaggio e framework | Python, Django 5.2 ([pyproject.toml](https://github.com/okfde/froide/blob/main/pyproject.toml)) | Ruby on Rails 8.1 ([Gemfile](https://github.com/mysociety/alaveteli/blob/develop/Gemfile), r. 84) | Python è fisso; Ruby escluderebbe Alaveteli già da solo. Django in sé non è il problema (lo proponiamo anche noi, decisione D-02 in [spec/index.md](spec/index.md)): pesano PostGIS, Celery, Elasticsearch e le librerie di sistema (T2-T5). |
| T2 | Database | PostgreSQL con PostGIS; `django.contrib.gis` predefinito e richiesto da GeoDjango; SpatiaLite non provato [da verificare] ([settings.py](https://github.com/okfde/froide/blob/main/froide/settings.py), r. 37 e 84) | PostgreSQL (`pg`, Gemfile r. 86) | Noi usiamo solo SQLite in una cartella dati. |
| T3 | Ricerca | Elasticsearch 8, aggiornato a ogni salvataggio | Xapian, gem compilata apposta (Gemfile r. 139) | Un servizio o una compilazione in più; per noi basta la ricerca di SQLite (FTS5) [da verificare sui volumi]. |
| T4 | Code di lavoro | Celery 5 con broker e django-celery-beat; serializzatore `pickle` (settings.py r. 411-484) | Sidekiq 6.5, quindi Redis (Gemfile r. 131-132) | Noi vogliamo coda e scheduler nello stesso processo, su SQLite (es. huey `SqliteHuey`). |
| T5 | Librerie di sistema | ImageMagick (wand), libmagic, weasyprint (Pango) | MTA (Exim o Postfix) obbligatorio ([general.yml-example](https://github.com/mysociety/alaveteli/blob/develop/config/general.yml-example)) | Su Windows e macOS servono installazioni manuali: niente installazione con un comando. Noi pensiamo a librerie in wheel senza dipendenze di sistema (es. pypdf, reportlab, pikepdf) per PDF, firma in immagine e oscuramento [da verificare l'installazione con pipx su Windows e macOS]. |
| T6 | Numero di dipendenze | 47 dipendenze dirette ([pyproject.toml](https://github.com/okfde/froide/blob/main/pyproject.toml), 1/12/2026); due puntano a git `@main` (`django-filingcabinet`, `dogtail`) | monolite Rails con `commonlib` come sottomodulo; `InfoRequest` da solo è di 1763 righe ([info_request.rb](https://github.com/mysociety/alaveteli/blob/develop/app/models/info_request.rb)) | Vogliamo poche dipendenze, con versioni fissate. |
| T7 | Dimensione | 22 app Django proprie in `INSTALLED_APPS` (mappe, websocket, commenti, frontpage…), più quelle di terzi | portale unico con amministrazione centrale | Pensati per un grande portale pubblico; noi anche per un solo utente in locale. |
| T8 | Interfacce | API REST con OAuth e OpenAPI (drf-spectacular), nessun MCP | nessuna API di scrittura, API di lettura limitata [da verificare], nessun MCP | API e MCP sono un requisito di base. |

## 3. Motivi funzionali

| # | tema | come funziona lì | cosa serve a noi |
|---|---|---|---|
| F1 | Chi spedisce | La piattaforma spedisce per conto dell'utente da un **dominio proprio**, con un indirizzo segreto per richiesta: froide `generate_secret_address` ([utils.py](https://github.com/okfde/froide/blob/main/froide/foirequest/utils.py)); Alaveteli `foi+request-<id>-<hash>@dominio` ([magic_email.rb](https://github.com/mysociety/alaveteli/blob/develop/app/models/info_request/magic_email.rb)). | L'istanza parte dalla **PEC del richiedente** (una casella, molte richieste). Non possiamo creare indirizzi per richiesta su un gestore PEC: l'abbinamento va fatto su Message-ID/In-Reply-To, oggetto con codice, protocollo e mittente. |
| F2 | Ricezione | froide: IMAP ogni minuto ([foi_mail.py](https://github.com/okfde/froide/blob/main/froide/foirequest/foi_mail.py)); Alaveteli: consegna passiva dall'MTA ([script/mailin](https://github.com/mysociety/alaveteli/blob/develop/script/mailin)), POP come ripiego. | IMAP sulle caselle PEC dell'utente. |
| F3 | Prova legale | Nessuna gestione delle **ricevute PEC** (`daticert.xml`, `postacert.eml`); froide ha rimbalzi e controlli SPF/DKIM/DMARC. | Ricevute di accettazione e consegna come prova dell'invio, conservate con sha256. |
| F4 | Stati della procedura | froide: 7 stati generici più un esito ([request.py](https://github.com/okfde/froide/blob/main/froide/foirequest/models/request.py), r. 190); Alaveteli: stati del FOI britannico, come `internal_review`, `vexatious`, `not_foi` ([state.rb](https://github.com/mysociety/alaveteli/blob/develop/app/models/info_request/state.rb)). | Termine di 30 giorni, sollecito, riesame al RPCT (20 giorni) o difensore civico, segnalazione ANAC, TAR, sospensione per i controinteressati (art. 5 c. 5). Va rimodellato, non tradotto. |
| F5 | Termini e festività | froide: regola tedesca `calculate_month_range_de` e lista statica di festività ([date_utils.py](https://github.com/okfde/froide/blob/main/froide/helper/date_utils.py)); Alaveteli: 20/40 giorni lavorativi, festività in tabella ([holiday.rb](https://github.com/mysociety/alaveteli/blob/develop/app/models/holiday.rb)). | Giorni di calendario e festività italiane (libreria `holidays`). |
| F6 | Limite per ente | froide limita l'**utente** (`check_throttle`); Alaveteli ha batch con approvazione amministrativa ([info_request_batch.rb](https://github.com/mysociety/alaveteli/blob/develop/app/models/info_request_batch.rb)) [da verificare], senza limite per ente. | Al massimo 1 richiesta ogni N giorni per ente (predefinito 7), controllata dallo scheduler su migliaia di enti. |
| F7 | Firma e documento | froide stampa solo il nome sotto la lettera; nessuna firma in immagine né documento d'identità ([letter/templates/letter/pdf/default.html](https://github.com/okfde/froide/blob/main/froide/letter/templates/letter/pdf/default.html), r. 49). In Alaveteli non abbiamo trovato nulla di simile [da verificare]. | Firma in immagine nei PDF (richiesta, sollecito, riesame, segnalazione) e copia del documento quando serve (art. 65 CAD), mai pubbliche. |
| F8 | Classificazione | Fatta dall'utente: promemoria settimanale in froide, «com'è andata?» in Alaveteli. | Proposta da un LLM configurabile e confermata da una persona. |
| F9 | Uso locale | Portale centralizzato. | Anche un'installazione personale con procedura guidata (caselle PEC, anagrafica, documenti, firma). |

## 4. Cosa fanno bene

- Sono progetti **maturi e attivi**: froide ha commit il 1/12/2026 con versione 6.0.0 dichiarata in [pyproject.toml](https://github.com/okfde/froide/blob/main/pyproject.toml) (r. 16); Alaveteli ha ricevuto un push il 30/11/2026, con ultimo rilascio 0.46.0.0 del 10/11/2025.
- Hanno reso possibili migliaia di richieste pubbliche in Germania, nel Regno Unito e in altri paesi ([installazioni di Alaveteli](https://alaveteli.org/deployments/), elenco [da verificare]).
- Licenze libere: froide è MIT ([LICENSE.txt](https://github.com/okfde/froide/blob/main/LICENSE.txt)), Alaveteli è AGPL-3.0-or-later ([LICENSE.txt](https://github.com/mysociety/alaveteli/blob/develop/LICENSE.txt), r. 8-10). Entrambe compatibili con la nostra AGPL-3.0.
- Alaveteli ha una policy pubblica sui contributi AI ([AI_POLICY.md](https://github.com/mysociety/alaveteli/blob/develop/AI_POLICY.md)), che valuteremo per il nostro repository.

## 5. Idee che riprendiamo (come design, non come codice)

| # | idea | fonte |
|---|---|---|
| I1 | Stato della procedura ed esito su due assi distinti; i ritardi si calcolano, non si salvano | froide `Status`/`Resolution` ([request.py](https://github.com/okfde/froide/blob/main/froide/foirequest/models/request.py)); Alaveteli `calculate_status` ([info_request.rb](https://github.com/mysociety/alaveteli/blob/develop/app/models/info_request.rb), r. 844) |
| I2 | Registro eventi tipizzato e append-only come fonte di verità | froide `FoiEvent` ([event.py](https://github.com/okfde/froide/blob/main/froide/foirequest/models/event.py)); Alaveteli `log_event` (info_request.rb, r. 972) |
| I3 | Messaggi di più tipi (email, posta, caricamento a mano) nella stessa cronologia | froide `MessageKind` ([message.py](https://github.com/okfde/froide/blob/main/froide/foirequest/models/message.py)) |
| I4 | Coda della posta non abbinata, da smistare a mano senza perderla | froide `DeferredMessage` (URL [da verificare]); Alaveteli «holding pen» ([request_mailer.rb](https://github.com/mysociety/alaveteli/blob/develop/app/mailers/request_mailer.rb)) |
| I5 | Mail grezza conservata intatta; parsing ripetibile; deduplica per Message-ID e checksum | Alaveteli `RawEmail`, `already_received?` ([incoming_message.rb](https://github.com/mysociety/alaveteli/blob/develop/app/models/incoming_message.rb)) |
| I6 | In caso di errore interno, riprovare più tardi invece di rispondere male all'ente | Alaveteli [script/mailin](https://github.com/mysociety/alaveteli/blob/develop/script/mailin) (uscita 75) |
| I7 | Oscuramento minimo automatico dei dati del richiedente; allegato oscurato distinto dall'originale, pubblicato solo dopo approvazione | froide `apply_minimum_redaction`, [attachment.py](https://github.com/okfde/froide/blob/main/froide/foirequest/models/attachment.py) |
| I8 | Oscuramento dei PDF per rasterizzazione con strato di testo (da noi senza ImageMagick, con librerie in wheel come pikepdf o pypdf [da verificare]) | froide [redaction.py](https://github.com/okfde/froide/blob/main/froide/helper/redaction.py) |
| I9 | Regole di censura a più livelli (sito, ente, utente, richiesta), applicate in visualizzazione, con audit | Alaveteli [censor_rule.rb](https://github.com/mysociety/alaveteli/blob/develop/app/models/censor_rule.rb) |
| I10 | Visibilità a livelli (pubblico, nascosto, solo richiedente) su richiesta, messaggio e allegato | Alaveteli `prominence` (URL [da verificare]) |
| I11 | Una richiesta a molti enti come entità padre, con deduplica e riepilogo delle fasi: base delle campagne | froide `FoiProject` ([project.py](https://github.com/okfde/froide/blob/main/froide/foirequest/models/project.py)); Alaveteli `InfoRequestBatch` |
| I12 | Avvisi deduplicati per tipo ed evento (da noi un indice unico in SQLite) | Alaveteli `UserInfoRequestSentAlert` (URL [da verificare]) |
| I13 | Import di richieste fatte fuori dalla piattaforma (es. PEC già inviate) | Alaveteli `external_user_name`, `external_url` (URL [da verificare]) |
| I14 | Job notturni idempotenti per scadenze e promemoria | froide `detect_overdue`, `detect_asleep` (URL [da verificare]) |

Dove riusiamo codice MIT di froide, conserviamo l'avviso di copyright. Per ora non è previsto.

## 6. Riconoscimenti

Ringraziamo **mySociety** e **Open Knowledge Foundation Deutschland** per anni di lavoro aperto sull'accesso all'informazione. WhatDoTheyKnow e FragDenStaat hanno mostrato che una piattaforma pubblica di richieste funziona, e il loro codice ci ha insegnato molto. Se qualcosa che costruiamo può servire anche a loro, saremo felici di condividerlo.

## Registro delle revisioni

| versione | data | modifica |
|---|---|---|
| 0.1 | 1/12/2026 | Prima versione, dalla decisione di Fabio del 1/12/2026 e dall'analisi del codice. |
| 0.3 | 2/12/2026 | F6: «1 richiesta ogni N giorni per ente» (D-01) al posto di «a settimana». |
| 0.2 | 1/12/2026 | Correzioni dalla revisione: numeri di app e dipendenze di froide, licenza di Alaveteli, firma nel PDF di froide, PostGIS, Django non è il problema, librerie PDF in wheel, vincoli 6 e 7 completati, versione 6.0.0 da pyproject, URL mancanti marcati. |

## Revisione

Nota sulla revisione del 1/12/2026: accolte 11 osservazioni su 12. Scartata l'aggiunta di Python 3.10 di froide: non è un motivo contro froide, quindi non la citiamo. Restano fuori da questa pagina, da fare in [spec/index.md](spec/index.md): aggiungere all'indice le sezioni 11-14 e questa pagina, e allineare LOC-R30 di 12 («Starlette o Django») con D-02. Restano [da verificare]: elenco delle installazioni di Alaveteli, URL esatti di alcune idee della tabella I.
