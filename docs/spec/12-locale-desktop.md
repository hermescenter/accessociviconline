---
title: "Specifica tecnica 12 — Uso locale sul computer di una persona"
description: "Installazione con un comando su Linux, macOS e Windows, procedura guidata (PEC, anagrafica, documento, firma autografa, enti), cartella dati unica, processo unico contro modalità server, segreti nel portachiavi, aggiornamenti, backup, limiti di invio, LLM locale, nessun servizio esterno obbligatorio."
---

# 12 — Uso locale sul computer di una persona

**Versione 0.2 (1/12/2026), bozza rivista (vedi «Revisione» in fondo).** Attua la decisione di Fabio del 1/12/2026: il software nasce per il server ma deve girare **anche** sul computer di una persona, con poche dipendenze e nessun servizio esterno obbligatorio. Requisiti con prefisso **LOC-Rnn**. Ciò che non è verificato è marcato [da verificare]. Si lega a [09 — Architettura](09-architettura-operativita.md), [07 — API e sicurezza](07-api-sicurezza.md) e [10 — Profilo e documenti](10-profilo-documenti-estensioni.md).

## 1. Idea in breve

Una persona installa il programma con un comando, risponde a una procedura guidata (casella PEC, dati anagrafici, documento d'identità, foto della firma, enti a cui scrivere) e parte. Tutto sta in **una cartella dati**. Un **solo processo** fa da sito web locale, coda, scheduler e lettore IMAP. Non servono Redis, un database server o Docker. Le parti opzionali (Sentry, Telegram, LLM remoto) sono spente se non le si attiva.

Lo stesso codice gira sul server: cambia solo la configurazione (modalità `server`), non il programma.

## 2. Installazione

| # | requisito |
|---|---|
| LOC-R01 | Il programma si distribuisce come pacchetto Python su PyPI (wheel puro Python) e si installa con **un comando**: `uv tool install accessocivico` oppure `pipx install accessocivico`. |
| LOC-R02 | Nessuna libreria di sistema da installare a mano (niente Pango/GTK, ImageMagick, libmagic, compilatori). Per questo il PDF usa **fpdf2** e non WeasyPrint ([doc WeasyPrint](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html)). I modelli di documento restano file di testo versionati (Jinja2 per il testo, impaginazione in codice fpdf2): `write_html` di fpdf2 rende solo HTML semplice, quindi la resa conforme dei modelli di richiesta va provata [da verificare]. La sez. 09 (stack, licenze) va allineata a fpdf2 e la decisione annotata in `DECISIONI.md`. Le dipendenze con parti in C devono avere wheel per Windows, macOS (x86_64 e arm64) e Linux [da verificare per ogni pacchetto in CI]. |
| LOC-R03 | Le funzioni opzionali sono *extra* pip: `accessocivico[llm,telegram,sentry,ocr]`. L'installazione di base non le porta. |
| LOC-R04 | Versione minima di Python dichiarata in `pyproject.toml` (proposta: 3.12). `uv` scarica da sé una versione gestita di Python se manca ([guida uv](https://docs.astral.sh/uv/guides/install-python/)) [da verificare su Windows senza Python]. |
| LOC-R05 | La base installa al massimo 70 pacchetti, contati con `uv pip install --dry-run accessocivico` (o `pip install --dry-run --report`) su Linux, macOS e Windows separatamente, con la versione di Python indicata; l'elenco va allegato in CI. Il numero varia per sistema (keyring porta SecretStorage e jeepney solo su Linux, pywin32-ctypes solo su Windows). Stima attuale circa 66 [S], non una misura. L'SDK MCP porta con sé starlette, uvicorn, pydantic, httpx, sse-starlette e anyio [da verificare con un'installazione di prova]: l'effetto di renderlo un extra va misurato, non stimato. |
| LOC-R06 | Un eseguibile unico per Windows (PyInstaller) è **facoltativo** e viene dopo l'MVP. |

**Criteri di accettazione**
- CA-LOC-01. Prova manuale [S], non ripetibile in CI: su una macchina pulita **Windows 11**, con solo `uv` installato, dalla prima istruzione all'apertura della procedura guidata passano **meno di 10 minuti** con connessione da 20 Mbit/s.
- CA-LOC-02. Lo stesso su **macOS 14** e **Ubuntu 24.04**, verificato in CI (GitHub Actions su tre sistemi).
- CA-LOC-03. Nessun passo chiede compilatori o permessi di amministratore.
- CA-LOC-04. `pip-licenses` in CI: tutte le licenze compatibili con AGPL-3.0. Licenze dei pacchetti nuovi, a memoria [da verificare con pip-licenses] e da aggiungere alla tabella della sez. 09: fpdf2 LGPL-3.0, keyring MIT, platformdirs MIT, Pillow MIT-CMU (ex HPND), PyInstaller GPL-2.0 con eccezione per il bootloader.

## 3. Procedura guidata (`accessocivico init`)

La procedura si apre nel browser (pagina locale) oppure in terminale (`--testo`). Si può interrompere e riprendere: ogni passo salva su disco.

| # | requisito |
|---|---|
| LOC-R10 | **Cartella dati**: si propone la cartella standard del sistema (via `platformdirs` [da verificare se aggiungere la dipendenza o usare un percorso fisso]) oppure una scelta dall'utente. |
| LOC-R11 | **Casella PEC** (della persona: l'istanza inviata dalla PEC del richiedente è valida ai sensi dell'art. 65 CAD) [da verificare la lettera applicabile]: indirizzo, server IMAP/SMTP (precompilati per i gestori più diffusi da una tabella in `config/`, [da verificare i parametri dei gestori]), password. Prova di connessione IMAP e SMTP **senza inviare nulla**; invio di prova solo alla propria casella, su richiesta. |
| LOC-R12 | **Anagrafica**: nome, cognome, codice fiscale (controllo formale), indirizzo; dati usati solo nei PDF e mai pubblicati (sez. 10). |
| LOC-R13 | **Documento d'identità**: caricamento di PDF o immagine, tipo e scadenza. Salvato cifrato; avviso 30 giorni prima della scadenza. |
| LOC-R14 | **Firma autografa**: foto della firma, pulizia con Pillow (EXIF rimossi, soglia, sfondo trasparente, ritaglio), anteprima con cursore della soglia, conferma a mano. Salvata cifrata, mai pubblica, mai inviata a un LLM (requisiti FIR-1..FIR-9 in sez. 10). |
| LOC-R15 | **Firma digitale (facoltativa, extra `[firma-digitale]`)**: se la persona ha una firma qualificata (file o smart card), si configura pyHanko e si usa al posto dell'immagine. La smart card passa da python-pkcs11, estensione in C: sta nell'extra perché potrebbe non avere wheel per tutte le piattaforme (LOC-R02) [da verificare su PyPI i wheel disponibili e il supporto su Windows]. |
| LOC-R16 | **Enti**: ricerca su IndicePA (dati scaricati e messi in cache nella cartella dati) e scelta di uno o più enti; oppure caricamento di un elenco CSV. |
| LOC-R17 | **Riepilogo e prova a secco**: il sistema genera il PDF di una richiesta di esempio con firma e mostra cosa invierebbe, senza inviare. L'invio vero parte solo dopo conferma esplicita. |

**Criteri di accettazione**
- CA-LOC-10. Una persona che non ha mai usato il programma completa la procedura in meno di 15 minuti (prova con 3 persone non tecniche) [S].
- CA-LOC-11. Interrompendo al passo 4 e rilanciando `init`, si riparte dal passo 4.
- CA-LOC-12. Con una password PEC sbagliata la procedura dice quale prova è fallita (IMAP o SMTP) e non va avanti.

## 4. Cartella dati unica

| # | requisito |
|---|---|
| LOC-R20 | Tutto lo stato sta in una cartella, con gli stessi nomi della sez. 01 § 2: `dati.db` (dominio), `coda.db` (huey), `archivio/blobs/sha256/…` (mail grezze, ricevute PEC, PDF; firma e documento d'identità vi stanno **cifrati**, come ogni file privato), `segreti/` (solo in assenza di portachiavi, § 6), `config.toml`, `log/`. Non esiste una cartella `privato/` separata. |
| LOC-R21 | Il programma non scrive altrove, salvo il portachiavi del sistema (§ 6) e la cache di `uv`. |
| LOC-R22 | La cartella si indica con `--dati` o con la variabile `ACCESSOCIVICO_DATI`; più cartelle = più profili indipendenti. |
| LOC-R23 | Un file di blocco impedisce di aprire la stessa cartella con due processi. |

**Criteri di accettazione**
- CA-LOC-20. Copiare la cartella (a programma fermo) su un altro computer e lanciare `serve` riproduce lo stesso stato, tranne i segreti nel portachiavi (§ 6), che la procedura richiede di nuovo.
- CA-LOC-21. Un secondo `serve` sulla stessa cartella esce con un messaggio chiaro.

## 5. Un solo processo, due modalità

| # | requisito |
|---|---|
| LOC-R30 | `accessocivico serve` avvia in **un processo**: web e API (Django + django-ninja, D-02), MCP su HTTP, consumer huey in un thread [da verificare che il consumer giri in un thread nello stesso processo di Django], scheduler (`periodic_task` di huey), lettura IMAP con IDLE dove il gestore lo supporta e polling come ripiego (come 09 ARC-R07). |
| LOC-R31 | **Modalità locale** (predefinita): ascolto solo su `127.0.0.1`, un solo utente (il proprietario della cartella), accesso senza password dalla stessa macchina tramite token in un file della cartella dati; MCP anche via **stdio** (`accessocivico mcp`). |
| LOC-R32 | **Modalità server**: stessi componenti, più utenti, autenticazione, pagine pubbliche; i componenti girano come processi separati con i nomi della sez. 09 (`aco-web`, `aco-worker`, `aco-imap`, `aco-bot`), sempre sullo stesso SQLite. Il comando è unico (`accessocivico`); la sez. 09 va allineata al nome `accessocivico` al posto di `python -m aco` [da decidere]. |
| LOC-R33 | Un `periodic_task` di huey **non** recupera le esecuzioni perse a computer spento: le salta. Il recupero si ottiene così: al primo giro dopo l'avvio il job scadenze elabora tutte le scadenze superate e non ancora notificate; l'idempotenza (WF-R28) evita i doppioni. La lettura PEC riprende dall'ultimo UID (09 ARC-R07). |
| LOC-R35 | **MCP: divieti (decisione 4).** Gli strumenti MCP sono un sottoinsieme in sola lettura o di sola bozza. Invio, approvazione e segnalazione ANAC non sono mai esposti via MCP. Anche nell'API HTTP locale queste azioni richiedono un'azione nell'interfaccia web con conferma umana (o un PIN), mai il solo token di LOC-R31: così un agente LLM locale che legge il token non può inviare. |
| LOC-R36 | **MCP su HTTP locale**: il server controlla gli header `Host` e `Origin` e rifiuta richieste con valori diversi da `127.0.0.1`/`localhost`, contro il DNS rebinding da una pagina web aperta nel browser, come indicato dalla specifica MCP per il trasporto Streamable HTTP ([specifica](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports)) [da verificare il link]. |
| LOC-R34 | Avvio automatico facoltativo: il programma stampa le istruzioni per servizio utente systemd, LaunchAgent macOS o Utilità di pianificazione Windows; non le installa da sé. |

**Criteri di accettazione**
- CA-LOC-30. Con `serve` attivo, `ps` mostra un solo processo del programma, esclusi i sottoprocessi LLM (LOC-R82).
- CA-LOC-33. La lista dei tool MCP non contiene strumenti per inviare, approvare o segnalare; una chiamata HTTP di invio con il solo token è rifiutata.
- CA-LOC-34. Una richiesta all'endpoint MCP con `Origin` estraneo o `Host` diverso da `127.0.0.1`/`localhost` riceve 403.
- CA-LOC-31. In modalità locale nessuna porta è aperta su interfacce diverse da `127.0.0.1`.
- CA-LOC-32. Spento il computer per 3 giorni, al riavvio le scadenze maturate compaiono una sola volta.

## 6. Segreti

| # | requisito |
|---|---|
| LOC-R40 | Password PEC, chiave di cifratura dei file privati, token API e chiavi LLM stanno nel **portachiavi del sistema** tramite `keyring` (Windows Credential Manager, macOS Keychain, Secret Service su Linux). |
| LOC-R41 | Senza portachiavi (server headless, Linux senza Secret Service) si usa un file cifrato nella cartella dati, con chiave da passphrase (scrypt) o da variabile d'ambiente. |
| LOC-R43 | **Eccezione alla sez. 07.** In modalità locale SEC-R02 e SEC-R04 (processo web che non legge i segreti, utenti Unix distinti) non si applicano: c'è un solo utente, il proprietario del computer, e l'ascolto è solo su `127.0.0.1`. In modalità server valgono la 07 e la 09 (CFG-R02, `/etc/aco/segreti.env`); il portachiavi vale solo in locale. |
| LOC-R42 | Nessun segreto in `config.toml`, nei log o nei backup in chiaro. |

**Criteri di accettazione**
- CA-LOC-40. `grep` della password PEC su tutta la cartella dati: zero risultati.
- CA-LOC-41. Su Ubuntu senza Secret Service il programma chiede la passphrase e funziona.

## 7. Aggiornamenti

| # | requisito |
|---|---|
| LOC-R50 | Aggiornamento con `uv tool upgrade accessocivico` (o `pipx upgrade`). |
| LOC-R51 | All'avvio le migrazioni dello schema si applicano da sole, **dopo** un backup automatico del database (`dati.db.<versione>.bak`). |
| LOC-R52 | Controllo della nuova versione su PyPI facoltativo e disattivabile; nessuna telemetria. |
| LOC-R53 | Si può tornare alla versione precedente reinstallandola e ripristinando il backup pre-migrazione. |

**Criteri di accettazione**
- CA-LOC-50. Aggiornando dalla versione N-1 alla N con dati reali di prova, nessun evento si perde e il backup pre-migrazione esiste.

## 8. Backup ed esportazione

| # | requisito |
|---|---|
| LOC-R60 | `accessocivico backup <destinazione>` crea un archivio coerente (SQLite con l'API di backup online, più l'archivio sha256) anche a programma acceso. In locale il backup è questo comando; Litestream (09 BAK-R01) resta solo per il server ed è facoltativo. |
| LOC-R61 | `accessocivico esporta` produce, per ogni richiesta, una cartella leggibile senza il programma: PDF inviati, ricevute PEC, risposte, cronologia in CSV e JSON. |
| LOC-R62 | `accessocivico importa` accetta un backup o un'esportazione e permette di **spostare** una persona da locale a un server (e viceversa) [da verificare la gestione dei conflitti di ID]. |
| LOC-R63 | Firma, documento d'identità e altri file privati restano cifrati nel backup. |

**Criteri di accettazione**
- CA-LOC-60. Ripristino di un backup su un computer nuovo: stessi conteggi di richieste, eventi e blob (sha256 verificati).

## 9. Limiti di invio uguali

| # | requisito |
|---|---|
| LOC-R70 | In locale valgono gli stessi limiti del server: **massimo 1 richiesta a settimana per ente** (slot settimanale, sez. 01 e 04) e i limiti di campagna. |
| LOC-R71 | Il limite non si spegne da configurazione. Poiché un'installazione locale non vede le altre, il limite vale per la singola installazione; il coordinamento fra installazioni (consultazione dell'API pubblica del server per sapere se l'ente ha già ricevuto una richiesta nella settimana) è **proposta per Fabio** [da verificare]. |

**Criteri di accettazione**
- CA-LOC-70. Due richieste allo stesso ente nella stessa settimana: la seconda va in coda alla settimana dopo, anche in modalità locale.

## 10. LLM: locale o a abbonamento

| # | requisito |
|---|---|
| LOC-R80 | Senza LLM il programma funziona: la classificazione delle risposte è manuale. |
| LOC-R81 | LLM **locale** compatibile OpenAI (Ollama, llama.cpp) tramite `base_url`, con l'extra `llm` ([openai-python](https://github.com/openai/openai-python)). |
| LOC-R82 | LLM tramite una **CLI in abbonamento** già installata dalla persona (es. Claude Code, Codex CLI), chiamata come sottoprocesso con input su stdin e risposta JSON [da verificare le opzioni non interattive di ciascuna CLI e i termini d'uso]. |
| LOC-R83 | LLM remoto via API solo se configurato esplicitamente. Firma, documento d'identità e codice fiscale non vanno mai al modello (FIR-5). |

**Criteri di accettazione**
- CA-LOC-80. Con l'extra `llm` non installato, la pagina di classificazione funziona a mano e non compaiono errori.

## 11. Nessun servizio esterno obbligatorio

| # | requisito |
|---|---|
| LOC-R90 | Le sole connessioni di rete obbligatorie sono verso i server PEC configurati. IndicePA si scarica su comando; Sentry, Telegram, LLM remoto e controllo versioni sono spenti per impostazione predefinita. |
| LOC-R91 | Ogni componente opzionale si attiva da `config.toml` e la pagina «Stato» mostra quali sono attivi. |

**Criteri di accettazione**
- CA-LOC-90. Con le impostazioni predefinite, una cattura del traffico per 24 ore mostra solo connessioni ai server PEC (e a IndicePA se richiesto). Eventuali controlli di revoca dei certificati TLS (OCSP/CRL) verso i gestori PEC vanno elencati come connessioni ammesse [da verificare se avvengono].

## 12. Fonti

- uv, installazione di strumenti: https://docs.astral.sh/uv/guides/tools/
- pipx: https://pipx.pypa.io/
- huey e SqliteHuey: https://huey.readthedocs.io/en/latest/api.html#SqliteHuey
- keyring: https://github.com/jaraco/keyring
- fpdf2: https://py-pdf.github.io/fpdf2/
- pyHanko: https://github.com/MatthiasValvekens/pyHanko
- SQLite, backup online: https://www.sqlite.org/backup.html
- MCP Python SDK (trasporto stdio): https://github.com/modelcontextprotocol/python-sdk
- platformdirs: https://github.com/platformdirs/platformdirs
- Pillow: https://python-pillow.org/
- PyInstaller: https://pyinstaller.org/
- Ollama: https://ollama.com/ ; llama.cpp: https://github.com/ggml-org/llama.cpp
- Specifica MCP, trasporti: https://modelcontextprotocol.io/specification/2025-06-18/basic/transports
- uv, installazione di Python: https://docs.astral.sh/uv/guides/install-python/
- Art. 65 CAD: https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2005-03-07;82~art65

## Revisione

Versione 0.2 (1/12/2026). Correzioni applicate dalla revisione: nomi della cartella dati allineati alla 01 (`dati.db`, `coda.db`, niente `privato/`); fpdf2 con nota sui modelli; Django + django-ninja (D-02); eccezione SEC-R02/R04 in locale (LOC-R43); IMAP IDLE con polling di ripiego e nomi dei processi della 09; backup locale senza Litestream; divieti MCP (LOC-R35) e protezione Host/Origin (LOC-R36) con criteri CA-LOC-33/34; conteggio dipendenze riformulato come stima; licenze dei pacchetti nuovi; LOC-R33 riscritto (huey non recupera da sé); python-pkcs11 in extra; art. 65 CAD collegato a LOC-R11; fonti aggiunte; CA-LOC-01, -30, -90 corretti.

Non applicate in questo file, perché toccano altri file (da fare a parte, nessuna è infondata): aggiornare la 09 (fpdf2, licenze, nome del comando), `index.md` (sezione 12, conteggi, sezione 11 mancante sul perché niente fork di froide/Alaveteli) e `DECISIONI.md` (decisioni del 1/12/2026). Nessuna correzione proposta è stata scartata come infondata; le affermazioni su licenze, wheel e dipendenze restano [da verificare].
