---
title: "Specifica tecnica 12 — Uso locale sul computer di una persona"
description: "Installazione con un comando su Linux, macOS e Windows, procedura guidata (PEC, anagrafica, documento, firma autografa, enti), cartella dati unica, processo unico contro modalità server, segreti in file + variabili d'ambiente come sul server, aggiornamenti, backup, limiti di invio, LLM locale, nessun servizio esterno obbligatorio."
---

# 12 — Uso locale sul computer di una persona

**Versione 0.5 (2/12/2026), bozza rivista (vedi «Revisione» in fondo); installazione con `uv tool` e `pipx` collaudata in CI su Linux, macOS e Windows (#11).** Attua la decisione di Fabio del 1/12/2026: il software nasce per il server ma deve girare **anche** sul computer di una persona, con poche dipendenze e nessun servizio esterno obbligatorio. Requisiti con prefisso **LOC-Rnn**. Ciò che non è verificato è marcato [da verificare]. Si lega a [09 — Architettura](09-architettura-operativita.md), [07 — API e sicurezza](07-api-sicurezza.md) e [10 — Profilo e documenti](10-profilo-documenti-estensioni.md).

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
| LOC-R05 | La base installa al massimo 70 pacchetti, contati con `uv pip install --dry-run accessocivico` (o `pip install --dry-run --report`) su Linux, macOS e Windows separatamente, con la versione di Python indicata; l'elenco va allegato in CI. Il numero varia per sistema (es. pywin32 su Windows, portato da mcp). Stima attuale circa 66 [S], non una misura. L'SDK MCP porta con sé starlette, uvicorn, pydantic, httpx, sse-starlette e anyio [da verificare con un'installazione di prova]: l'effetto di renderlo un extra va misurato, non stimato. |
| LOC-R06 | Un eseguibile unico per Windows (PyInstaller) è **facoltativo** e viene dopo l'MVP. |

**Criteri di accettazione**
- CA-LOC-01. Prova manuale [S], non ripetibile in CI: su una macchina pulita **Windows 11**, con solo `uv` installato, dalla prima istruzione all'apertura della procedura guidata passano **meno di 10 minuti** con connessione da 20 Mbit/s.
- CA-LOC-02. Lo stesso su **macOS 14** e **Ubuntu 24.04**, verificato in CI (GitHub Actions su tre sistemi).
- CA-LOC-03. Nessun passo chiede compilatori o permessi di amministratore.
- CA-LOC-04. `pip-licenses` in CI: tutte le licenze compatibili con AGPL-3.0. Licenze dei pacchetti nuovi, a memoria [da verificare con pip-licenses] e da aggiungere alla tabella della sez. 09: fpdf2 LGPL-3.0, platformdirs MIT, Pillow MIT-CMU (ex HPND), PyInstaller GPL-2.0 con eccezione per il bootloader.

## 3. Procedura guidata (`accessocivico init`)

La procedura si apre nel browser (pagina locale) oppure in terminale (`--testo`). Si può interrompere e riprendere: ogni passo salva su disco.

| # | requisito |
|---|---|
| LOC-R10 | **Cartella dati**: si propone la cartella standard del sistema (via `platformdirs` [da verificare se aggiungere la dipendenza o usare un percorso fisso]) oppure una scelta dall'utente. |
| LOC-R11 | **Casella PEC** (della persona: l'istanza inviata dalla PEC del richiedente è valida ai sensi dell'art. 65 CAD) [da verificare la lettera applicabile]: indirizzo; SMTP (host, porta, TLS `ssl`/`starttls`) e IMAP (host, porta, TLS), utente e password, inseriti come in un normale programma di posta (02 PEC-R04: il gestore è irrilevante); limiti di invio della casella (`max_per_minuto`, `max_per_ora`, `max_per_giorno`) con i default dell'istanza proposti e la spiegazione «se il tuo fornitore ha limiti più bassi, mettili qui» (02 PEC-R05b). I preset dei fornitori sono facoltativi e futuri (02 PEC-R05c): se ci sono, precompilano i campi, che restano modificabili. Prova di connessione IMAP e SMTP **senza inviare nulla**; invio di prova solo alla propria casella, su richiesta. |
| LOC-R12 | **Anagrafica**: nome, cognome, codice fiscale (controllo formale), indirizzo; dati usati solo nei PDF e mai pubblicati (sez. 10). |
| LOC-R13 | **Documento d'identità**: caricamento di PDF o immagine, tipo e scadenza. Salvato come file privato (`0600`, non cifrato: decisione J); avviso 30 giorni prima della scadenza. |
| LOC-R14 | **Firma autografa**: foto della firma, pulizia con Pillow (EXIF rimossi, soglia, sfondo trasparente, ritaglio), anteprima con cursore della soglia, conferma a mano. Salvata come file privato (`0600`, non cifrato: decisione J), mai pubblica, mai inviata a un LLM (requisiti FIR-1..FIR-9 in sez. 10). |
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
| LOC-R20 | Tutto lo stato sta in una cartella, con gli stessi nomi della sez. 01 § 2: `dati.db` (dominio), `coda.db` (huey), `archivio/blobs/sha256/…` (mail grezze, ricevute PEC, PDF; firma e documento d'identità vi stanno come blob **privati**, `privato = 1`, permessi `0600`, non cifrati: 14 FIR-R09, 01 RICH-R21), `segreti.env` (§ 6), `config.toml`, `log/`. Non esiste una cartella `privato/` separata. |
| LOC-R21 | Il programma non scrive altrove, salvo la cache di `uv`. Non usa mai il portachiavi del sistema (§ 6). |
| LOC-R22 | La cartella si indica con `--dati` o con la variabile `ACCESSOCIVICO_DATI`; più cartelle = più profili indipendenti. |
| LOC-R23 | Un file di blocco impedisce di aprire la stessa cartella con due processi. |

**Criteri di accettazione**
- CA-LOC-20. Copiare la cartella (a programma fermo) su un altro computer e lanciare `serve` riproduce lo stesso stato; se i segreti stanno in variabili d'ambiente vanno reimpostati (§ 6).
- CA-LOC-21. Un secondo `serve` sulla stessa cartella esce con un messaggio chiaro.

## 5. Un solo processo, due modalità

| # | requisito |
|---|---|
| LOC-R30 | `accessocivico serve` avvia in **un processo**: web e API (Django + django-ninja, D-02), MCP su HTTP, consumer huey in un thread [da verificare che il consumer giri in un thread nello stesso processo di Django], scheduler (`periodic_task` di huey), lettura IMAP con IDLE dove il gestore lo supporta e polling come ripiego (come 09 ARC-R07). |
| LOC-R30a | Se la porta di ascolto è occupata, `serve` non avvia nulla, esce con codice 2 e spiega in italiano che la porta è in uso e come sceglierne un'altra (`--porta N`), invece dell'errore grezzo di uvicorn (#11). Il socket aperto dal controllo resta aperto e passa a uvicorn (`Server.run(sockets=…)`), così fra controllo e avvio nessuno può prendere la porta. Gli altri errori hanno un messaggio proprio: permesso negato (porta < 1024), indirizzo non della macchina (`--host`). Limite: su macOS/BSD `SO_REUSEADDR` permette di aprire `127.0.0.1:N` anche se un altro servizio ascolta su `0.0.0.0:N`; in quel caso entrambi ascoltano e il sistema instrada a quello più specifico, senza errore. |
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
| LOC-R40 | **Mai nel portachiavi del sistema** (decisione di Fabio del 1/12/2026). Le **password PEC** stanno nel database (`casella_pec.password`, in chiaro, 07 SEC-R01; decisioni H e J). Gli altri segreti (token API, chiavi LLM, token Telegram) si leggono **prima dalle variabili d'ambiente** (`ACO_…`), **poi** dal file `segreti.env` (righe `CHIAVE=valore`): in locale nella cartella dati, sul server `/etc/aco/segreti.env` (09 CFG-R02). `config.toml` contiene solo il **nome** della variabile (es. `api_key_env`). Lettura con `pydantic-settings` (`env_file`), già nella base. |
| LOC-R41 | Permessi ristretti: il programma crea `segreti.env` con `0600` (`os.open(..., 0o600)`) in una cartella `0700` (in locale, la cartella dati). All'avvio, se i permessi del file sono più larghi di `0600`, si ferma con un messaggio chiaro («esegui `chmod 600 segreti.env`»). Sul server `/etc/aco` resta `0755` (contiene anche `aco.toml`, 09 CFG-R01); il controllo vale per `segreti.env` e `web.env`: proprietario dell'unità e `0600`. Poiché systemd legge il file come root prima che parta il processo, il controllo lo fanno sia il processo all'avvio (sul percorso noto) sia `aco controlla`. **Windows:** `chmod` e `0600` non hanno senso; il programma verifica con `icacls` che l'ACL del file conceda accesso solo all'utente corrente (e a SYSTEM/Administrators) e altrimenti si ferma; il file sta in `%LOCALAPPDATA%` [da verificare: ACL predefinite di `%LOCALAPPDATA%` e lettura delle ACL da Python senza dipendenze nuove]. |
| LOC-R41a | **Stato attuale su Windows (1/12/2026):** i `chmod` 0600/0700 non falliscono ma su NTFS agiscono solo sul flag di sola lettura, quindi file e cartelle hanno le ACL ereditate dalla cartella che li contiene; il controllo all'avvio (`controlla_permessi`) gira solo su POSIX. Il controllo con `icacls` di LOC-R41 **non è ancora implementato**: fino ad allora la riservatezza di segreti, firma e documento su Windows dipende dalle ACL del profilo utente (`%LOCALAPPDATA%` è di norma accessibile solo all'utente, a SYSTEM e agli amministratori) [da verificare]. In CI i test sui bit di permesso si saltano su Windows (`tests/_ambiente.py: modo_ok`). |
| LOC-R41b | **Nessuna cifratura** di `segreti.env`, della base dati o dei file (decisione J di Fabio del 1/12/2026, principio «easy life»): niente passphrase, niente `segreti.env.enc`. La protezione sono i permessi (LOC-R41) e, a scelta della persona o dell'amministratore, il disco cifrato del sistema operativo, fuori dal programma. |
| LOC-R41c | Nessuna dipendenza: `os` e `stat` (stdlib), `pydantic-settings` (già nella base), più il nostro modulo `aco/segreti.py` (lettura e controllo dei permessi). `keyring` è tolto dalle dipendenze (11). |
| LOC-R43 | **Eccezione alla sez. 07.** In modalità locale c'è un solo utente, il proprietario del computer, e l'ascolto è solo su `127.0.0.1`. La segnalazione ANAC si approva come sul server, con **una sola approvazione del proprietario** da sessione web (03 WF-R40, 01 ANAC-R01, 07 API-R15; decisione E e G, nessuna 2FA). In modalità server valgono la 07 e la 09. Password PEC in `dati.db` (07 SEC-R01) e altri segreti con LOC-R40, uguali nelle due modalità. |
| LOC-R42 | Nessun segreto in `config.toml` né nei log. I backup contengono `dati.db`, quindi le password PEC: vanno protetti come la cartella dati (LOC-R63). |

**Criteri di accettazione**
- CA-LOC-40. `grep` della password PEC di prova su log, eventi, `config.toml`, `segreti.env` e risposte di API e MCP: zero risultati (in `dati.db` c'è, per scelta: decisione J).
- CA-LOC-41. Con `segreti.env` a permessi `0644` si ferma con il messaggio di LOC-R41; dopo un'installazione pulita `pip show keyring` non trova il pacchetto; lo stesso `segreti.env` funziona copiato da un computer personale al server.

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
| LOC-R63 | Firma, documento d'identità e altri file privati sono nel backup come nella cartella dati (non cifrati, decisione J): il comando avvisa che la destinazione del backup va protetta come la cartella dati e crea l'archivio con permessi `0600`. |

**Criteri di accettazione**
- CA-LOC-60. Ripristino di un backup su un computer nuovo: stessi conteggi di richieste, eventi e blob (sha256 verificati).

## 9. Limiti di invio uguali

| # | requisito |
|---|---|
| LOC-R70 | In locale valgono gli stessi limiti del server: **al massimo 1 richiesta ogni N giorni per ente** (`giorni_fra_richieste_per_ente`, predefinito 7, 01 LIM-R02: serve a non dare noia all'ente) e i limiti di campagna. |
| LOC-R71 | Il limite non si spegne da configurazione. Poiché un'installazione locale non vede le altre, il limite vale per la singola installazione; il coordinamento fra installazioni (consultazione dell'API pubblica del server per sapere se l'ente ha già ricevuto una richiesta negli ultimi N giorni) è **proposta per Fabio** [da verificare]. |

**Criteri di accettazione**
- CA-LOC-70. Con N = 7, due richieste allo stesso ente a 3 giorni di distanza: la seconda parte non prima di 7 giorni dalla prima, anche in modalità locale.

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
- pydantic-settings, file dotenv: https://docs.pydantic.dev/latest/concepts/pydantic_settings/#dotenv-env-support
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

## Registro delle revisioni (1/12/2026, decisioni «easy life»)

- § 6 riscritta (decisione C di Fabio): segreti mai nel portachiavi; stesso meccanismo del server (variabili d'ambiente + `segreti.env` 0600, cifratura facoltativa con passphrase); `keyring` tolto da dipendenze, licenze, fonti e conteggi. LOC-R20: firma e documento cifrati nell'archivio con nome = sha256 del cifrato, allineata a 14 FIR-R09 e 01 RICH-R21 (decisione F). [superato dalla decisione J del 1/12/2026: nessuna cifratura]

Correzioni del 1/12/2026 (sera): LOC-R70/R71 e CA-LOC-70 portati al parametro N giorni (D-01); LOC-R41 con controllo dei permessi sul server e regola per Windows; LOC-R41b con scrypt N=2^17 e `maxmem`, modulo di decifratura, `ACO_PASSPHRASE` solo per test, `.enc` non ammesso con systemd; LOC-R43 dichiara che la segnalazione ANAC non è approvabile in locale. [superato dalla decisione J del 1/12/2026: nessuna cifratura]

**Revisione 1/12/2026 (decisioni H e I di Fabio, 1/12/2026).** LOC-R11: la procedura guidata chiede SMTP e IMAP (host, porta, TLS, utente, password) come un normale programma di posta e i limiti di invio della casella; preset dei fornitori solo facoltativi.

**0.3 (1/12/2026), decisione J (e G).** Niente cifratura: LOC-R41b riscritto (nessuna passphrase, nessun `segreti.env.enc`), LOC-R41c senza `cryptography` né `hashlib.scrypt`, LOC-R13/R14/R20/R63 con file privati `0600` non cifrati, CA-LOC-20/41 aggiornati, tolte le fonti su scrypt; nessuna chiave master. Niente 2FA neppure in locale (decisione G).

**1/12/2026 (CI Windows).** Aggiunto LOC-R41a: comportamento reale dei permessi su Windows e test dei bit saltati su quella piattaforma.

**0.4 (2/12/2026), #11, installazione con un comando.** Provati dal repo locale su Linux, in cartelle pulite: `uv tool install .` (uv 0.13, 47 pacchetti, ~1,4 s senza cache) e `pipx install .`; con entrambi `aco init`, `aco stato`, `aco serve` e `/salute` funzionano. Aggiunto LOC-R30a (porta occupata) e il job CI `installazione` (Linux, macOS, Windows × uv, pipx) che esegue `strumenti/collaudo_installazione.py`. Nota: il pacchetto si chiama oggi `accessociviconline`, non `accessocivico` come in LOC-R01/R50; la pubblicazione su PyPI e il nome restano da decidere.

**0.5 (2/12/2026), revisione di #11.** LOC-R30a: socket tenuto aperto e passato a uvicorn (niente finestra fra controllo e avvio), messaggi distinti per porta in uso, permesso negato e indirizzo non disponibile, limite documentato per `0.0.0.0` su macOS/BSD. Collaudo: cartella temporanea cancellata, secondo `serve` su cartella dati diversa. `lavoro/` in `.gitignore`.
