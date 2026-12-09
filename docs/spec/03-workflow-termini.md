---
title: "Specifica tecnica 03: workflow e termini"
description: "Macchina a stati della pratica di accesso civico e calcolo dei termini: stati, eventi, transizioni, scadenze, sollecito, riesame, controinteressati, segnalazione ANAC e chiusura, con requisiti numerati, esempi e criteri di accettazione."
---

# 03. Workflow della pratica e calcolo dei termini

**Versione 0.9 (9/12/2026), bozza; attuata in M3 e, per T08, T16, T25, T26 e T27, dal 9/12/2026 (vedi § 14).** Dettaglia i §§ 4.2 e 10.2 della [specifica funzionale](../specifica.md) e il § 5 dell'[analisi legale](../legale/analisi.md). Le regole giuridiche marcate **[da verificare]** vanno confermate dalla revisione legale sul testo vigente (Normattiva) prima del rilascio; nel codice sono **parametri di configurazione**, non costanti.

## 1. Principi

- **WF-R01 — Due assi separati.** Ogni pratica ha uno `stato` (dove si trova il procedimento) e un `esito` (com'è finita, vuoto finché è aperta). Modello ripreso da froide (`Status` / `Resolution`, licenza MIT, citata in `NOTICE`).
- **WF-R02 — Eventi, non aggiornamenti.** Ogni cambio di stato nasce da un **evento** registrato nella tabella append-only `evento`. Lo stato corrente è una proiezione degli eventi e si deve poter ricostruire da zero (§ 11 della specifica: «ogni pratica e ogni stato riproducibili dagli eventi»).
- **WF-R03 — Il ritardo si calcola, non si salva.** «In ritardo» è un filtro calcolato su `scadenza` e data odierna (come froide `overdue` e Alaveteli `waiting_response_overdue`), non uno stato.
- **WF-R04 — Il giorno zero è la consegna PEC.** I termini dell'ente partono dalla data/ora certificata nel `daticert.xml` della ricevuta di **avvenuta consegna** (art. 45 c. 2 CAD), mai dalla data di invio né dalla data di protocollo dell'ente.
- **WF-R05 — Nessuna azione verso terzi senza umano** per: segnalazione ANAC, riesame, ricorso al difensore civico, riformulazione. La piattaforma prepara la bozza; l'invio richiede un evento `approvazione` firmato da un utente con ruolo adeguato. Il sollecito può essere automatico solo se la campagna lo abilita (default: sì, al giorno 25): è l'unico invio automatico verso terzi e **non si applica mai al canale ANAC**. Nessun percorso automatico porta una segnalazione allo stato `inviata` (§ 8.3, test CA-11).
- **WF-R06 — Le azioni fuori piattaforma si registrano.** Ricorso al TAR e decisioni del difensore civico non si inviano da qui: si registrano come eventi manuali con allegati.

## 2. Librerie (riuso)

| bisogno | libreria | uso |
|---|---|---|
| macchina a stati | **python-statemachine** (MIT) [da verificare: versione ≥ 2.x], indipendente dal framework web (che non è ancora deciso) | dichiarare stati e transizioni con guardie; nessuna tabella di transizioni scritta a mano |
| festività italiane | **holidays** (`holidays.Italy()`, MIT), versione minima che includa il 4 ottobre (WF-R22) | domeniche escluse a parte; festività nazionali; patroni **non** applicati (WF-R22) |
| aritmetica date | `datetime` + `zoneinfo` (standard), **python-dateutil** se servono `relativedelta` | fuso `Europe/Rome` |
| scheduler | **huey** `@periodic_task` su `SqliteHuey` (coda in `coda.db`) | controllo scadenze ogni 15 minuti |
| diagrammi | python-statemachine genera il grafo; dipendenze: **pydot** e **Graphviz** installati (CA-09) | il diagramma in documentazione è prodotto dal codice, non disegnato a mano |

## 3. Stati

### 3.1 Asse `stato`

| stato | significato | chi lo imposta |
|---|---|---|
| `bozza` | testo e destinatario in preparazione | utente |
| `approvata` | approvata dal proprietario della campagna (con revisione legale del template nuovo, come attività) | utente |
| `in_coda` | attende uno slot di invio (1/settimana per ente, finestre orarie) | sistema |
| `inviata` | messaggio consegnato al gestore del mittente, attesa ricevute | sistema |
| `accettata` | ricevuta di accettazione arrivata | sistema (PEC) |
| `consegnata` | ricevuta di avvenuta consegna arrivata: **G0**, scadenza S1 fissata | sistema (PEC) |
| `errore_invio` | non accettazione, mancata consegna, virus, o nessuna ricevuta entro 24 h | sistema (PEC) |
| `in_attesa_risposta` | consegnata e nessuna risposta definitiva | sistema |
| `da_classificare` | arrivato un messaggio dall'ente, attende classificazione (LLM + eventuale revisione) | sistema |
| `sospesa_controinteressati` | l'ente ha comunicato i controinteressati; S1 sospesa | sistema dopo classificazione |
| `chiarimento_richiesto` | l'ente chiede di ridefinire; si prepara la riformulazione | sistema dopo classificazione |
| `sollecitata` | inviato il sollecito, S1 invariata | sistema |
| `riesame_da_decidere` | silenzio o diniego: l'utente decide se chiedere il riesame | sistema |
| `riesame_inviato` | richiesta al RPCT consegnata; scadenza S2 | sistema (PEC) |
| `difensore_civico` | ricorso al difensore civico registrato (solo regioni ed enti locali) | utente |
| `escalation_da_decidere` | riesame negativo o silente: ricorso, segnalazione ANAC o chiusura | sistema |
| `chiusa` | procedimento concluso; `esito` obbligatorio | sistema o utente |

### 3.2 Asse `esito` (solo con `stato = chiusa`, più `esito_parziale` informativo durante la pratica)

`accolta` · `accolta_link` (l'ente indica un link al documento già pubblicato) · `parziale` · `non_detenuto` · `diniego_motivato` · `diniego_non_motivato` · `diniego_irragionevolezza` · `differita` · `rinviata_altro_ente` · `silenzio` · `ritirata` · `non_consegnabile` (errore PEC non risolto). Questo elenco e quello del § 3.1 sono gli elenchi unici: il `CHECK` di 01 § 5.6 li riprende. In 01 c'è in più lo stato `potere_sostitutivo` (accesso semplice, 01 PRA-R05) e `annullata` (prima dell'invio).

- **WF-R09 — Riesame nelle campagne.** Il riesame è sempre **per pratica** (è un atto del singolo richiedente verso il singolo RPCT), ma nelle campagne si **decide in blocco**: il proprietario della campagna filtra le pratiche `riesame_da_decidere` (es. «silenzio, regione Lazio, 312 pratiche»), il sistema genera per ciascuna il PDF da un template di riesame **già approvato** dal proprietario della campagna, mostra un campione di 10 PDF e il numero totale, e il proprietario della campagna conferma. Ogni pratica riceve il proprio evento `approvazione` (con riferimento al blocco). Restano singoli, fuori dai blocchi, i dinieghi motivati (`diniego_motivato`, `diniego_irragionevolezza`): lì il riesame va argomentato caso per caso. Decisione di Fabio D-05 (1/12/2026): sì al riesame in blocco per le mancate risposte (silenzio).

- **WF-R07** `esito` ammette un solo valore finale; un cambio successivo (es. documenti arrivati dopo la chiusura per silenzio) è un evento `riapertura` che riporta la pratica a `da_classificare` e poi a un nuovo esito. Lo storico resta negli eventi.

### 3.3 Sottostati PEC del singolo messaggio

Ogni messaggio inviato (richiesta, sollecito, riesame, segnalazione) ha il proprio stato PEC (§ 4.1 della specifica): `in_coda → inviato → accettato → consegnato`, rami `non_accettato`, `preavviso_mancata_consegna`, `mancata_consegna`, `virus`, `senza_ricevute_24h`. Lo stato della **pratica** avanza solo con gli eventi PEC del messaggio **di apertura** di ciascuna fase (richiesta → S1, riesame → S2).

## 4. Diagramma

```
bozza ──approva──▶ approvata ──accoda──▶ in_coda ──slot libero──▶ inviata
                                                                   │
                         ┌──── non accettazione / mancata consegna / 24h senza ricevute
                         ▼                                         │ ricevuta accettazione
                    errore_invio ──correzione PEC + ≥7 giorni──▶ in_coda   (anche in_coda ──errore SMTP definitivo, T33──▶ errore_invio)
                         │ (abbandono)                              ▼
                         └──▶ chiusa[non_consegnabile]          accettata
                                                                   │ ricevuta consegna (G0, S1)
                                                                   ▼
                               ┌────────────────────────── in_attesa_risposta ◀───────────────┐
                               │ G0+25 (se abilitato)        │ messaggio dall'ente             │
                               ▼                             ▼                                 │
                          sollecitata ──messaggio──▶ da_classificare ──ricevuta protocollo────┘
                               │                             │
                               │            ┌────────────────┼──────────────┬───────────────┬───────────────┐
                               │            ▼                ▼              ▼               ▼               ▼
                               │  sospesa_controinteressati  chiarimento_  documenti/link  diniego/       rinvio altro ente
                               │   (S1 sospesa ≤10 gg)       richiesto     → chiusa        differimento   → chiusa
                               │            │ ripresa        │ riformula   [accolta|       → riesame_da_  [rinviata_
                               │            ▼                ▼ (nuova S1)   parziale]       decidere       altro_ente]
                               │      in_attesa_risposta   in_coda*
                               │
                               └── S1 scaduta senza risposta ──▶ riesame_da_decidere
                                                                   │ approva riesame        │ rinuncia
                                                                   ▼                        ▼
                                                  riesame_inviato (S2 = G0r+20[+10])   chiusa[silenzio|…]
                                                                   │ risposta RPCT / S2 scaduta
                                                                   ▼
                                                     escalation_da_decidere ──▶ chiusa
                                                       │ collega a segnalazione ANAC (§ 8.3)   │ registra difensore civico/TAR
                                                       ▼                                       ▼
                                              stato invariato, flag `segnalata_anac`   difensore_civico ──esito──▶ escalation_da_decidere

* la riformulazione è un nuovo messaggio della stessa pratica; se consumi lo slot per ente (1 ogni N giorni) è decisione
  di Fabio aperta (WF-R25, § 13 punto 7). Rispetta comunque finestre orarie e limite di dominio.
```

## 5. Tabella completa delle transizioni

Colonne: **evento** (tipo registrato in `evento.tipo`), **da** → **a**, **guardia**, **effetti** (scadenze, notifiche, log pubblico).

| # | evento | da | a | guardia | effetti |
|---|---|---|---|---|---|
| T01 | `approvazione_richiesta` | bozza | approvata | proprietario della campagna (che fa anche la revisione legale del template nuovo) | log |
| T02 | `accodamento` | approvata | in_coda | destinatario con PEC valida (IndicePA) | calcola `slot_previsto` |
| T03 | `invio_smtp_ok` | in_coda | inviata | slot libero (WF-R30) e finestra oraria | salva `.eml` + sha256, `Message-ID` generato prima dell'invio |
| T04 | `pec_accettazione` | inviata | accettata | `X-Riferimento-Message-ID` corrisponde | salva ricevuta |
| T05 | `pec_consegna` | accettata, inviata¹ | consegnata → in_attesa_risposta | firma gestore verificata (o anomalia registrata) | **G0 = data daticert**; calcola S1, Ssoll; log pubblico |
| T06 | `pec_non_accettazione` / `pec_mancata_consegna` / `pec_virus` | inviata, accettata | errore_invio | — | allarme; blocco ritentativo N giorni (`giorni_fra_richieste_per_ente`, WF-R33) |
| T07 | `timeout_ricevute_24h` | inviata, accettata | errore_invio | nessuna ricevuta di consegna entro 24 h dall'invio | anomalia «senza ricevute» |
| T08 | `correzione_destinatario` | errore_invio | in_coda | nuova PEC verificata; ≥ 7 giorni dal tentativo precedente | nuovo messaggio |
| T09 | `abbandono` | errore_invio | chiusa | utente | esito `non_consegnabile` |
| T10 | `messaggio_ente` | in_coda², inviata², accettata², in_attesa_risposta, sollecitata, sospesa_controinteressati, chiarimento_richiesto, riesame_inviato, escalation_da_decidere | da_classificare | messaggio collegato alla pratica (Message-ID, codice pratica in oggetto) | memorizza `stato_precedente` |
| T11 | `classificazione: ricevuta_protocollo` | da_classificare | stato_precedente | confidenza ≥ soglia | registra numero/data di protocollo (non sposta S1) |
| T12 | `classificazione: documenti` / `link` | da_classificare | chiusa | confidenza ≥ soglia (WF-R51) | esito `accolta`/`accolta_link`; archivia allegati. Un esito `parziale` non passa da qui: va in T17 |
| T13 | `classificazione: controinteressati` | da_classificare | sospesa_controinteressati | revisione umana | `sospensione_inizio` = data della comunicazione ai controinteressati indicata dall'ente, altrimenti data del messaggio [stima] |
| T14 | `ripresa_termine` | sospesa_controinteressati | in_attesa_risposta | arriva comunicazione dell'ente, oppure scade la sospensione massima (WF-R24) | S1 += giorni di sospensione |
| T15 | `classificazione: chiarimenti` | da_classificare | chiarimento_richiesto | revisione umana | notifica all'utente, prepara bozza di riformulazione |
| T16 | `riformulazione_approvata` | chiarimento_richiesto | in_coda | utente | nuovo messaggio; alla consegna **nuova G0 e nuova S1** (WF-R25) |
| T17 | `classificazione: diniego*` / `differimento` / `parziale` | da_classificare | riesame_da_decidere | revisione umana sempre | `esito_parziale` (`parziale` con documenti archiviati); calcola S_tar |
| T17b | `classificazione: richiesta_identificazione` | da_classificare | chiarimento_richiesto | revisione umana | l'ente chiede documento d'identità o firma: notifica all'utente; vedi [analisi legale](../legale/analisi.md) su chi è il richiedente formale [da verificare: sezione] |
| T17c | `classificazione: diniego_irragionevolezza` | da_classificare | riesame_da_decidere | revisione umana | `esito_parziale = diniego_irragionevolezza`; azione proposta: riformulare restringendo la richiesta (WF-R37) oppure riesame; S_tar |
| T18 | `classificazione: incompetenza` | da_classificare | chiusa | revisione umana | esito `rinviata_altro_ente`; propone nuova pratica verso l'ente indicato (nuovo slot) |
| T19 | `sollecito_inviato` | in_attesa_risposta | sollecitata | oggi ≥ Ssoll, nessun sollecito precedente, campagna con sollecito abilitato | S1 invariata |
| T20 | `scadenza_S1` | in_attesa_risposta, sollecitata | riesame_da_decidere | oggi > S1, nessuna risposta classificata | `esito_parziale = silenzio`; S_tar; notifica |
| T21 | `riesame_approvato` → `pec_consegna` | riesame_da_decidere | riesame_inviato | utente; inviato al RPCT (recapito da mappatura) | **G0r**, S2 |
| T22 | `garante_sentito` | riesame_inviato | riesame_inviato | RPCT comunica di aver chiesto il parere | S2 += 10 giorni (parametro) |
| T23 | `classificazione: esito_riesame` | da_classificare (prec. riesame_inviato) | escalation_da_decidere oppure chiusa | revisione umana | se accolto → chiusa[accolta…]; se negativo → escalation; **nuova S_tar** = conoscenza della decisione RPCT + 30 (art. 5 c. 7), la precedente `superata=true` |
| T24 | `scadenza_S2` | riesame_inviato | escalation_da_decidere | oggi > S2 | `esito_parziale = silenzio_rpct`; **nuova S_tar** = S2 + 30, la precedente `superata=true` |
| T25 | `difensore_civico_registrato` | riesame_da_decidere, escalation_da_decidere | difensore_civico | ente di tipo regione o ente locale (categoria IPA); difensore competente o fallback (WF-R35) | S_dc = consegna + 30 gg; evento `notifica_ricorso_amministrazione` obbligatorio |
| T26 | `esito_difensore_civico` / `scadenza_S_dc` | difensore_civico | escalation_da_decidere | — | se il difensore dà ragione: S_conferma = + 30 gg; senza conferma del diniego → «accesso consentito» |
| T27 | `segnalazione_collegata` | escalation_da_decidere, chiusa | stato invariato | la pratica entra in una segnalazione (§ 8.3) | flag `segnalata_anac`, riferimento; **non riapre** una pratica chiusa |
| T29 | `chiusura_manuale` | qualunque stato aperto tranne inviata/accettata | chiusa | utente; esito obbligatorio; guardie WF-R50 (`silenzio` solo dopo `scadenza_S1`/`S2`) e WF-R51 | — |
| T30 | `ritiro` | qualunque stato aperto | chiusa | utente | esito `ritirata`; se già consegnata, invia comunicazione di ritiro (facoltativa) |
| T31 | `riapertura` | chiusa | da_classificare | arriva un messaggio dall'ente dopo la chiusura | esito precedente conservato negli eventi; `stato_precedente = chiusa`: uscite ammesse solo `chiusa` (nuovo esito) o `riesame_da_decidere` |
| T32 | `pec_consegna_tardiva` | errore_invio | in_attesa_risposta | ricevuta di consegna valida arrivata dopo T07 | G0 = data daticert; ricalcola S1, Ssoll; anomalia «ricevuta tardiva» |
| T33 | `errore_smtp_definitivo` | in_coda | errore_invio | il server SMTP rifiuta il messaggio in modo definitivo (5xx) o i ritentativi 4xx sono esauriti (02 PEC-R18), prima di ogni ricevuta | revisione umana; slot `non_partito`, consumato (D-07); nessun ritentativo automatico (WF-R33). Decisione di Fabio del 1/12/2026 |
| PS1 | `istanza_potere_sostitutivo_consegnata` | in_attesa_risposta, sollecitata, riesame_da_decidere | potere_sostitutivo | solo accesso semplice (PRA-R05, WF-R34): consegnata l'istanza al titolare del potere sostitutivo; oggi dopo S1 la pratica semplice passa da riesame_da_decidere (T20) e il riesame viene rifiutato **[da verificare con la revisione legale: andare direttamente a potere sostitutivo da decidere?]** | S_ps = G0ps + 15 gg |
| PS2 | `scadenza_S_ps` | potere_sostitutivo | escalation_da_decidere | oggi > S_ps senza risposta | `esito_parziale = silenzio` |

¹ Alcuni gestori consegnano la ricevuta di consegna prima di quella di accettazione: l'ordine di arrivo non è garantito. T05 vale anche da `inviata`.

² Risposta arrivata prima della ricevuta di consegna (caso limite 2): G0 resta da fissare.

**WF-R08** Ogni coppia (stato, evento) assente dalla tabella è **rifiutata** con errore e registrata come anomalia, senza cambiare stato.

## 6. Calcolo dei termini

### 6.1 Scadenze

| codice | termine | partenza | durata | regola di slittamento |
|---|---|---|---|---|
| S1 | risposta dell'ente | G0 = consegna della richiesta | 30 gg | festivi ente (WF-R22) |
| Ssoll | sollecito | G0 | 25 gg (configurabile) | se cade fuori finestra di invio, si **anticipa** al giorno valido precedente (SCH-R05, spec 04) |
| S2 | decisione del RPCT | G0r = consegna del riesame | 20 gg, +10 se si sente il Garante | festivi ente |
| S_ps | potere sostitutivo (accesso **semplice**) | consegna dell'istanza al titolare | 15 gg | festivi ente |
| S_dc | pronuncia del difensore civico | consegna del ricorso | 30 gg | festivi ente |
| S_conf | conferma del diniego dopo il difensore | ricezione dell'esito da parte dell'ente [stima: data dell'esito] | 30 gg | festivi ente |
| S_tar | ricorso al TAR (promemoria per l'utente) | conoscenza del diniego o della decisione RPCT / formazione del silenzio = S1, o S2 se c'è stato riesame (art. 116 c. 1 c.p.a. [da verificare su Normattiva]) | 30 gg | festivi **nostri** (WF-R23) |
| S_reg | controllo del registro degli accessi | data di chiusura | 6 mesi | nessuna |

### 6.2 Regole

- **WF-R20 — Giorni di calendario.** Tutte le durate sono in giorni di calendario.
- **WF-R21 — Il giorno iniziale non si conta.** `scadenza = data(G0 in Europe/Rome) + N giorni`. L'ora di consegna non conta: una consegna alle 23:59 del 2/3 e una alle 00:01 del 2/3 danno la stessa scadenza.
- **WF-R22 — Slittamento per i termini dell'ente.** Se la scadenza cade di **domenica** o in una festività nazionale (`holidays.Italy()`), slitta al primo giorno successivo che non è né l'una né l'altra. Il **sabato non sposta** [da verificare]. Le feste patronali **non** spostano [da verificare]; se la revisione legale le includerà, si useranno `holidays.Italy(subdiv=...)` (patroni per provincia; [da verificare] per comune), senza tabelle nostre. Dal 2026 il **4 ottobre** (San Francesco) è di nuovo festa nazionale [da verificare: legge e data di entrata in vigore]: si impone la versione minima di `holidays` che lo include, con test su un anno in cui cade in un feriale e su un caso di slittamento (il 4/10/2026 è domenica). Configurazione: `termini.ente.sabato_festivo: false`.
- **WF-R23 — Slittamento prudente per i nostri termini.** Per S_tar la piattaforma mostra la **data più prudente**: non applica la sospensione feriale di agosto [da verificare] e non sposta in avanti per sabato o festivi; avvisa a −10, −5 e −2 giorni. La data mostrata è un promemoria, non un parere legale (testo fisso nella notifica).
- **WF-R24 — Sospensione per controinteressati.** Durata = da `sospensione_inizio` a `sospensione_fine`. `sospensione_fine` = data comunicata dall'ente (opposizione ricevuta o termine scaduto); se l'ente non la comunica, si usa la stima `sospensione_inizio + 10 gg + margine_consegna` (default 5 gg, configurabile; **[S] stima nostra senza base normativa**, marcata così anche nella pagina pubblica) marcata `stimata=true` e mostrata come «stima». S1 nuova = S1 originale (senza slittamento) + giorni di sospensione, poi si riapplica WF-R22.
- **WF-R25 — Riformulazione.** Una riformulazione consegnata ha nuova G0 e nuova S1. Se consumi lo slot per ente (1 ogni N giorni) è una **decisione di Fabio aperta** (§ 13 punto 7). Le scadenze precedenti restano negli eventi con `superata=true`.
- **WF-R26 — Ricevuta di protocollo.** Non cambia nessun termine (WF-R04).
- **WF-R27 — Ricalcolo deterministico.** Le scadenze si ricalcolano da eventi + configurazione con una funzione pura `calcola_scadenze(eventi, config) -> dict`; il risultato si salva in `scadenza` (cache) con la versione della configurazione usata. Cambiare la configurazione non riscrive le scadenze di pratiche chiuse.
- **WF-R28 — Scheduler.** Un `@periodic_task` huey ogni 15 minuti seleziona le scadenze superate e genera gli eventi `scadenza_*`. È idempotente: un evento `scadenza_S1` per pratica e per S1 (vincolo `UNIQUE(pratica_id, tipo, riferimento)` con `riferimento NOT NULL`, es. `S1@2026-04-01`).

### 6.3 Esempi

| caso | G0 | calcolo | risultato |
|---|---|---|---|
| ordinario | lun 2/3/2026 10:14 | 2/3 + 30 | **mer 1/4/2026** |
| cade di domenica e Pasquetta | ven 6/3/2026 | 6/3 + 30 = dom 5/4 (Pasqua) → lun 6/4 (Pasquetta) | **mar 7/4/2026** |
| cade di sabato | gio 5/3/2026 | 5/3 + 30 = sab 4/4 | **sab 4/4/2026** (il sabato non sposta, WF-R22) |
| consegna a fine giornata | sab 31/1/2026 23:59 | 31/1 + 30 = lun 2/3 | **lun 2/3/2026** |
| controinteressati | G0 2/3; comunicazione 10/3; nessuna data di fine | sospensione stimata 10/3 → 25/3 (10+5) = 15 gg; 1/4 + 15 | **gio 16/4/2026** (stima) |
| riesame | G0r mar 5/5/2026 | 5/5 + 20 | **lun 25/5/2026**; col Garante +10 → **gio 4/6/2026** |
| fine anno | G0 1/12/2026 | 1/12 + 30 = gio 31/12 | **31/12/2026** |
| festività | G0 25/11/2026 | 25/11 + 30 = ven 25/12 (Natale) → sab 26/12 (S. Stefano) → dom 27/12 | **lun 28/12/2026** |

(Il test unitario del calendario usa esattamente queste righe, con date verificate su `holidays.Italy(years=2026)`.)

## 7. Sollecito, riesame, escalation

- **WF-R30 — Slot per ente (1 ogni N giorni).** Solo il **primo invio** di una pratica (e la nuova pratica verso un ente indicato per incompetenza) consuma lo slot (al massimo 1 richiesta ogni N giorni per ente (`giorni_fra_richieste_per_ente`, predefinito 7; 01 LIM-R02, D-01); tabella `slot_invio` di 01 § 6). Sollecito, riesame e segnalazione no ([politica di invio](../limiti-di-invio.md)); risposta a chiarimento esente secondo la spec 04; per la riformulazione vedi WF-R25. Rispettano comunque finestre orarie (lun-ven 9-12), limiti della casella mittente e, se acceso, il limite per dominio (04 LIM-05, disattivo di default).
- **WF-R31 — Sollecito.** Uno solo, a Ssoll, solo se dall'ente non è arrivata una risposta nel merito, cioè una classificazione fra `documenti`, `link`, `parziale`, `diniego*`, `differimento`, `controinteressati`, `chiarimenti`, `richiesta_identificazione`, `incompetenza`; la sola ricevuta di protocollo non blocca il sollecito. Testo da template versionato; tono di promemoria.
- **WF-R32 — Riesame.** Proposto (stato `riesame_da_decidere`) per silenzio a S1 o per diniego/differimento. Invio solo dopo approvazione dell'utente. Destinatario: RPCT dalla mappatura enti; se manca, PEC istituzionale IndicePA con «alla c.a. del RPCT» e anomalia registrata. Inviarlo entro S_tar è una **scelta di prudenza nostra**, non un obbligo: non risulta un termine normativo per chiederlo [da verificare]. Avviso se l'utente non decide entro 20 gg.
- **WF-R33 — Errori PEC.** Dopo un errore di invio nessun nuovo tentativo verso lo stesso ente prima di 7 giorni; mai ritentativi automatici: serve `correzione_destinatario`.
- **WF-R34 — Accesso semplice.** Se la pratica è di tipo `civico_semplice` (dato soggetto a obbligo di pubblicazione), a S1 scaduta lo stato è `riesame_da_decidere` con proposta di **istanza al titolare del potere sostitutivo** (S_ps = 15 gg) invece del riesame RPCT.
- **WF-R35 — Difensore civico.** Proposto solo se la categoria IPA è regione, provincia, città metropolitana, comune o unione/comunità montana [da verificare l'elenco esatto di categorie IPA] e se esiste un difensore civico competente nell'elenco curato `config/difensori_civici.yaml` [da verificare: censimento]. Dove manca il difensore locale è competente quello dell'ambito territoriale immediatamente superiore (art. 5 c. 8 [da verificare]): campo `fallback_livello` nel file. Il ricorso va notificato anche all'amministrazione: evento `notifica_ricorso_amministrazione`.
- **WF-R37 — Istanze irragionevoli.** A un diniego per richiesta «manifestamente irragionevole» (Circolare FP 2/2017 e Linee guida ANAC [da verificare]) la piattaforma propone di riformulare restringendo la richiesta (T17c). Metrica per campagna: quota di dinieghi per irragionevolezza, mostrata nella pagina della campagna.
- **WF-R36 — Pagamenti.** Una richiesta di pagamento classificata dall'LLM va sempre in revisione umana; per documenti inviati via PEC si registra anomalia `costo_non_dovuto` (art. 5 c. 4).

## 8. Segnalazione ANAC (§ 10.2 della specifica)

### 8.1 Quando si propone (solo proposta, mai invio)

| motivo | condizione verificabile |
|---|---|
| `silenzio_ente_e_rpct` | evento `scadenza_S1` **e** `scadenza_S2`, nessuna risposta classificata nel mezzo |
| `diniego_confermato_non_motivato` | esito riesame negativo con `motivi_diniego` vuoto o senza riferimento all'art. 5-bis (revisione umana) |
| `inadempienza_sistema` | dalla mappatura: ufficio accesso civico non indicato, registro degli accessi assente, dati obbligatori non pubblicati |

### 8.2 Requisiti

- **WF-R40** Nessuna segnalazione passa a `approvata` (§ 8.3) senza l'evento `approvazione` del proprietario della campagna, da sessione web, senza 2FA (decisioni E e G; vale anche in locale con un solo utente). Vincolo anche nel database: trigger di 01 ANAC-R01, che fallisce se manca l'approvazione sul PDF attuale.
- **WF-R41** L'LLM può solo scrivere la bozza; il campo `generato_da_llm` resta visibile al revisore.
- **WF-R42** Contenuto minimo: fatti, cronologia con le ricevute PEC (sha256), richiesta, risposte, riesame, inadempienze, richiesta di intervento. RPCT dell'ente in copia. Template versionato.
- **WF-R43** Aggregazione per campagna: più pratiche con lo stesso `inadempienza_sistema` possono confluire in una segnalazione cumulativa (§ 8.3); le pratiche ricevono il flag `segnalata_anac`, il riferimento e un evento (T27).
- **WF-R44** Le segnalazioni non toccano l'`esito` della pratica.
- **WF-R45** Il destinatario ANAC (PEC o canale indicato) sta in configurazione [da verificare: canale ufficiale ANAC per le segnalazioni in materia di trasparenza].

### 8.3 Macchina a stati della segnalazione

La segnalazione ha stati propri, non quelli della pratica: `bozza` → `preparata` → `approvata` (WF-R40: approvazione del proprietario della campagna) → `inviata` → `consegnata`.

**WF-R44 — RPCT in copia.** All'invio la segnalazione genera **due** messaggi PEC (01 PEC-R10, 02): (1) all'ANAC; (2) all'RPCT dell'ente, con lo stesso PDF e l'indicazione «per conoscenza». Lo stato `consegnata` richiede la ricevuta di consegna di **entrambi**; se manca quella all'RPCT la segnalazione resta `inviata` con anomalia. L'«invio» resta un'azione umana (08 OPS-R04): la persona che invia registra entrambi gli identificativi PEC.

**WF-R45 — Dalla classificazione LLM all'evento.** La corrispondenza fra il campo `tipo` dell'output LLM (05 § 3) e gli eventi di § 5 è fissa: `ricevuta_protocollo`→T11; `documenti`, `link`→T12; `controinteressati`→T13; `chiarimenti`→T15; `diniego`, `diniego_parziale`, `differimento`→T17 (con `motivi_diniego` che contengono `richiesta_massiva` o `richiesta_generica`→T17c); `incompetenza`→T18; `richiesta_pagamento`, `risposta_automatica`, `altro`→ nessuna transizione automatica, coda di revisione; in una pratica `riesame_inviato` qualsiasi tipo nel merito → T23. Il passaggio automatico avviene solo se le soglie di 05 § 5 sono superate; altrimenti la stessa transizione la conferma un umano. La richiesta di identificazione (T17b) si riconosce con `tipo = chiarimenti` più una citazione che chiede documento o firma [da verificare: serve un tipo dedicato nello schema 05]. Tabella `segnalazione` e tabella di collegamento `segnalazione_pratica(segnalazione_id, pratica_id)`. Una pratica chiusa può entrare in una segnalazione senza riaprirsi.

## 9. Chiusura

- **WF-R50** `chiusa` richiede `esito`; la chiusura per `silenzio` è possibile solo dopo `scadenza_S1` (o `scadenza_S2` se c'è stato riesame).
- **WF-R51** Chiusura automatica: solo per `accolta`/`accolta_link` con confidenza ≥ soglia **e** allegati o link verificati (link raggiungibile, HTTP 200, salvato nell'archivio con sha256). Un HTTP 200 non prova che la pagina contenga il documento: se il contenuto salvato non è un file del tipo atteso (es. pagina HTML generica) serve la revisione umana. Tutti gli altri esiti richiedono un umano.
- **WF-R52** Alla chiusura si pianifica S_reg (controllo registro degli accessi a 6 mesi); l'esito del controllo è un evento informativo, non riapre la pratica.
- **WF-R53** Pratiche ferme: se `riesame_da_decidere` o `escalation_da_decidere` restano senza decisione per 60 giorni (configurabile), notifica settimanale; nessuna chiusura automatica.

## 10. Dati

La tabella `evento` è **una sola** ed è definita in [01 § 7](01-dominio-dati.md#7-eventi-append-only): contiene `ts_evento`, `riferimento`, `attore`, `dati`, `blob_sha256` (la prova, qui chiamata `sha256_prova`) e l'indice unico `(pratica_id, tipo, riferimento)` usato da questa sezione. Le colonne nominate qui (`ts_registrazione`) corrispondono a `avvenuto_il` di 01.

`pratica` contiene `stato`, `esito`, `esito_parziale`, `tipo_accesso` (`generalizzato` | `civico_semplice`), `segnalata_anac`; tutti derivabili dagli eventi.

## 11. Casi limite

1. **Ricevute fuori ordine** (consegna prima di accettazione): accettato (T05 da `inviata`).
2. **Risposta prima della ricevuta di consegna**: il messaggio va in `da_classificare`; G0 resta da fissare. Se la ricevuta non arriva, G0 resta indefinita e la pratica va in `errore_invio` con anomalia (T07); la risposta dell'ente però prova la ricezione: G0 = data di quel messaggio, con anomalia e revisione umana. (Usare la data di invio anticiperebbe la scadenza e sfavorirebbe l'ente.)
3. **Più destinatari** (ufficio + RPCT in copia): G0 è la consegna all'**ufficio destinatario**; le altre ricevute si conservano.
4. **Risposta da casella non PEC**: accettata e classificata; anomalia «destinatario non PEC».
5. **Più risposte** (protocollo, poi documenti, poi integrazione): ogni messaggio passa da `da_classificare`; dopo la chiusura scatta `riapertura` (T31).
6. **Diniego parziale con documenti**: passa sempre per T17 (`riesame_da_decidere`, `esito_parziale=parziale`), mai chiusura automatica; l'utente sceglie riesame sulla parte negata o chiusura con esito `parziale`.
7. **Differimento con data**: S1 non cambia; si registra `data_differimento` e si crea promemoria a quella data.
8. **Sospensione dichiarata dopo la scadenza S1**: si accetta ma si marca anomalia «sospensione tardiva»; S1 si ricalcola comunque (WF-R24) e la revisione umana decide.
9. **Cambio di ora legale**: tutte le date si convertono in `Europe/Rome` prima di estrarre il giorno.
10. **Festività che cambiano** (nuove festività nazionali): versione della libreria `holidays` e anno registrati in `config_versione`.
11. **Ente soppresso o accorpato in IndicePA durante la pratica**: anomalia e revisione umana; nessun cambio automatico di destinatario.
12. **Pratica già chiusa per silenzio, arrivano documenti dopo mesi**: riapertura e nuovo esito; nel log pubblico compaiono entrambi gli eventi.
13. **Risposta mentre la pratica è `in_coda`, `inviata` o `accettata`** (es. ente che risponde a un invio precedente): T10 la accetta; se in `in_coda`, revisione umana per capire a cosa risponde.
14. **Ente che risponde ripetendo la richiesta a un'altra sua PEC** (inoltro interno): classificata come `ricevuta_protocollo`/inoltro, non sposta G0 né S1; anomalia se il nuovo destinatario non è in IndicePA.
15. **Seconda pratica verso un ente con una pratica aperta di un'altra campagna**: ammessa, ma consuma lo slot dell'ente come ogni primo invio (WF-R30); in pagina si mostra il collegamento fra le due.
16. **Differimento senza data**: anomalia «differimento senza termine»; revisione umana; la piattaforma propone il riesame (T17).
17. **Ricevuta di consegna dopo T07**: T32, G0 dalla ricevuta tardiva.

## 12. Criteri di accettazione

- **CA-01** Test parametrizzato (pytest) sulle righe della tabella § 6.3: tutte le scadenze coincidono.
- **CA-02** Test di proprietà (**hypothesis**): per ogni sequenza casuale di eventi validi, ricostruire lo stato dagli eventi dà lo stesso stato della proiezione incrementale.
- **CA-03** Ogni transizione non in tabella § 5 solleva errore e non modifica la pratica (WF-R08).
- **CA-04** Inserire un messaggio di tipo `segnalazione` (elenco della spec 02) in coda senza l'approvazione del proprietario fallisce **a livello di database** (test SQL diretto, senza passare dal codice applicativo).
- **CA-05** Lo scheduler lanciato due volte nello stesso minuto produce un solo evento `scadenza_S1` per pratica.
- **CA-06** Sollecito, riesame e riformulazione verso un ente già contattato negli ultimi N giorni partono; una seconda **nuova** pratica verso lo stesso ente slitta finché non sono passati N giorni.
- **CA-07** Una ricevuta di protocollo non sposta S1.
- **CA-08** Sospensione per controinteressati senza data di fine produce una scadenza con `stimata=1`, mostrata come «stima» in pagina e API.
- **CA-09** Il diagramma Graphviz generato da python-statemachine contiene esattamente gli stati di § 3.1 e le transizioni di § 5 (test di confronto).
- **CA-10** Cambiare `termini.ente.sabato_festivo` ricalcola solo le scadenze **future** delle pratiche aperte; non tocca le chiuse né le scadenze già superate e non genera eventi retroattivi.
- **CA-11** Nessun percorso senza approvazione umana porta una segnalazione a `inviata`; il sollecito automatico non è mai indirizzato al canale ANAC.
- **CA-12** Inserire due eventi con stesso `pratica_id`, `tipo`, `riferimento` fallisce; inserire `riferimento` NULL fallisce.
- **CA-13** Test `holidays`: il 4 ottobre è festivo in un anno in cui cade di feriale, e una scadenza su quel giorno slitta.

## 13. Punti aperti per la revisione legale

1. Il sabato sposta i termini dell'ente? (WF-R22)
2. Natura del silenzio FOIA (rigetto o inadempimento); S_tar è già calcolata da S1/S2 + 30.
3. Sospensione feriale di agosto sul rito dell'accesso (art. 116 c.p.a.).
4. Termine entro cui chiedere il riesame rispetto al ricorso al TAR.
5. Elenco delle categorie IPA ammesse al difensore civico e censimento dei difensori.
6. Canale ufficiale ANAC per le segnalazioni sulla trasparenza.
7. **Decisione di Fabio** (da annotare in `DECISIONI.md`): la riformulazione chiesta dall'ente è un seguito (esente dallo slot) o un'istanza nuova (consuma lo slot)? Dopo la decisione si allineano spec 03, spec 04 e `limiti-di-invio.md`.

## Registro delle revisioni

**0.2 (1/12/2026).** Applicate le correzioni della revisione: G0 senza ricevuta (caso 2), `parziale` sempre via T17, S_tar per silenzio e dopo il riesame (T23, T24), riesame entro S_tar come prudenza nostra, fallback e notifica per il difensore civico, 4 ottobre e patroni via `holidays`, richiesta di identificazione, istanze irragionevoli (WF-R37), allineamento con spec 02/04 (`invii_ente`, `settimana_iso`, SCH-R05, `tipo='segnalazione'`), sollecito mai verso ANAC, `riferimento NOT NULL`, approvazioni con id utente, solo trigger, `json_valid`, segnalazione con macchina a stati propria (T27/T28 sostituite), guardie su T29, uscite di T31, una sola libreria (python-statemachine) con pydot e Graphviz, «risposta nel merito» come elenco chiuso, HTTP 200 non sufficiente, `margine_consegna` marcato [S], CA-10 solo scadenze future, cinque casi limite nuovi (13-17, T32).

Non applicato o rinviato: la tensione riformulazione/slot non si risolve qui perché spetta a Fabio (punto aperto 7); la verifica delle norme citate dalla revisione (art. 116 c.p.a., art. 5 c. 7-8, legge sul 4 ottobre, Circolare 2/2017) non è stata verificata su Normattiva e resta [da verificare]. Nessuna correzione è stata scartata come infondata.


### 0.3 (1/12/2026) — allineamento fra sezioni

`evento` non più ridefinita (fonte: 01 § 7); slot per ente su `slot_invio` (01); doppia approvazione e RPCT in copia nella macchina a stati della segnalazione (WF-R44); corrispondenza fra tipo LLM ed eventi (WF-R45); riesame in blocco nelle campagne (WF-R09, proposta D-05); elenco unico di stati ed esiti dichiarato come fonte per 01. Resta [da verificare] la sospensione dei termini per i controinteressati.

### 0.4 (1/12/2026) — M3 e decisione T33

Nuova transizione **T33** `in_coda → errore_invio` per l'errore SMTP definitivo (decisione di Fabio del 1/12/2026), nella tabella di § 5 e nel trigger `trg_pratica_transizione` (migrazione `0004_m3_firma_t33`). § 14 con lo stato dell'attuazione.

### 0.5 (1/12/2026) — correzioni dalla revisione di M3

PS1 e PS2 (accesso semplice) nella tabella di § 5; T13/T14 ricalcolano S1 e spostano il sollecito (§ 14); errori per singola pratica nel job delle scadenze.

### 0.6 (2/12/2026) — classificazione manuale, T14 e T22 (#14)

Comandi e moduli per la classificazione manuale, la ripresa del termine (T14) e il parere del Garante (T22); dettaglio in § 14.

### 0.7 (2/12/2026) — correzioni dalla revisione di #14

WF-R24: la fine della sospensione non può precedere l'inizio. Il controllo (`termini.valida_sospensione`) sta nel calcolo e si ripete ai tre ingressi: il modulo web della classificazione, `aco risposte conferma` e T14 (`aco pratica riprendi-termine` e la web, contro l'inizio registrato con T13). Le date future non si rifiutano, perché l'ente può comunicare una fine già programmata. Dalla CLI una data non in formato AAAA-MM-GG dà un errore leggibile e non un traceback. In T22 il controllo dello stato `riesame_inviato` si fa dentro la transazione IMMEDIATE, così una decisione del riesame che arriva insieme non viene scavalcata.

### 0.9 (9/12/2026) — lacune emerse dalla demo (#21)

Servizi per T08, T16, T25, T26 e T27 (§ 14), revisione `scadenza` per WF-R53 e per S_conf, T26 alla scadenza di S_dc, tipo di interpretazione `parere_garante` con T11 + T22. Proposte marcate: S_dc e S_conf come scadenze `difensore_civico`; segno `segnalata_anac` alla preparazione della segnalazione.

### 0.8 (2/12/2026) — limite per ente, non per dominio

WF-R30: il limite per dominio vale solo se acceso (04 LIM-05, disattivo di default; decisione di Fabio del 2/12/2026).

## 14. Attuazione (M3, 1/12/2026)

- Tabella delle transizioni unica in `aco/pratiche/transizioni.py` (T01-T33, PS1-PS2), trigger generato da lì.
- Calendario `aco/pratiche/termini.py`: `holidays.Italy()` + domeniche, sabato configurabile (`termini_sabato_festivo`, predefinito no), giorno in Europe/Rome; test sulle righe di § 6.3 (CA-01) e sul 4 ottobre (CA-13).
- Alla ricevuta di consegna: S1 (G0+30) e Ssoll (G0+25 anticipato al feriale precedente). Job huey `scadenze` ogni 15 minuti: sollecito (T19 all'invio SMTP), S1 superata → `riesame_da_decidere` con `esito_parziale = silenzio` e promemoria TAR non slittato (WF-R23), S2 superata → `escalation_da_decidere` (T24), S_ps superata → `escalation_da_decidere` (PS2). Evento `scadenza.superata` idempotente con riferimento `tipo@data` (CA-05).
- Riesame singolo o **in blocco per i silenzi** (D-05), con evento `pratica.approvazione` per ogni pratica; T21 alla consegna del riesame, S2 = G0r+20. Accesso semplice: istanza al titolare del potere sostitutivo, PS1 alla consegna, S_ps = 15 giorni.
- Sospensione per controinteressati (WF-R24) collegata alle transizioni: T13 (con `sospensione_inizio`, predefinito oggi, e `sospensione_fine` se nota) sposta S1, stimata se manca la fine; T14 la ricalcola con la fine vera (predefinito oggi). Il sollecito non ancora partito si sposta a 5 giorni prima della nuova S1 e, se cade mentre la pratica è sospesa o da classificare, resta aperto invece di essere annullato **[proposta, da confermare da Fabio]**. Garante (T22) e comandi: vedi la voce sotto (#14).
- Job `scadenze`: un errore su una pratica (es. documento d'identità scaduto al momento del sollecito) non ferma le altre; si registra l'anomalia `SOLLECITO-NON-PREPARATO` una volta sola e la scadenza resta aperta finché la pratica non torna valida. Preparazione del sollecito e chiusura della scadenza in una sola transazione.
- Classificazione manuale (2/12/2026, #14): dalla web (`/io/revisioni/<id>/`, con motivi di diniego e date della sospensione) e dalla CLI (`aco risposte conferma <messaggio> --tipo ... --motivo ... --nota ... --sospensione-inizio/--sospensione-fine`) passano tutte da `interpreta.conferma` e dalla corrispondenza fissa di WF-R45 (T11, T12, T13, T15, T17, T17c, T18, T23). T14 con `aco pratica riprendi-termine <codice> [--fine]` o dal riquadro della pratica; T22 con `aco pratica garante <codice> [--il]` o dal riquadro della pratica in `riesame_inviato`: S2 sostituita da S2 + 10 giorni (`GARANTE`, slittata al feriale), una volta sola, evento `pratica.garante_sentito` (stato invariato).
- Lacune emerse dalla demo (9/12/2026, #21), ora con un servizio in `aco/pratiche/manuali.py` e `segnalazioni.py`, chiamato da web, CLI, API (dove ammessa) e demo:
  - **T08** `correggi_destinatario`: solo da `errore_invio`, PEC sintatticamente valida con la fonte della verifica, almeno 7 giorni dal tentativo precedente (WF-R33); nuovo messaggio `richiesta` con lo stesso PDF approvato e `tentativo` + 1, che prende di nuovo lo slot per ente (02 PEC-R56, D-07). Web e CLI (`aco pratica correggi-destinatario`); via token API 403 (API-R22).
  - **T16** `riformula`: solo da `chiarimento_richiesto`, testo approvato dalla persona (evento `pratica.approvazione`, WF-R05); messaggio `riformulazione` con il PDF della richiesta in allegato, nessuno slot (LIM-R04), finestra oraria come la richiesta; ha gli effetti della richiesta (T03 all'invio, T05 alla consegna con **nuova G0 e nuova S1**, WF-R25; T06, T33). Web e CLI; via token API 403.
  - **T25** `difensore_civico`: da `riesame_da_decidere` o `escalation_da_decidere`, solo se `ente.ente_locale_o_regione` (WF-R35), con il difensore competente (indicato o dal recapito `difensore_civico` dell'ente) e la notifica del ricorso all'amministrazione dichiarata (evento `pratica.notifica_ricorso_amministrazione`); S_dc = deposito + 30 giorni, registrata come scadenza `difensore_civico` con regola «S_dc». Il ricorso si deposita fuori da ACO (WF-R06).
  - **T26** `esito_difensore` (`fondato`, `infondato`, `inammissibile`) o, alla scadenza di S_dc senza pronuncia, il job `scadenze` (causa `scadenza_S_dc`). Con `fondato` si apre S_conf = esito + 30 giorni (scadenza `difensore_civico` con regola «S_conf»); se passa senza conferma del diniego si apre una revisione `scadenza` («accesso consentito», art. 5 c. 8) [da verificare con la revisione legale]. **[proposta]** S_dc e S_conf usano il tipo di scadenza già previsto `difensore_civico` invece di un tipo nuovo.
  - **T27** `segnalazioni.prepara`: una o più pratiche (cumulativa, WF-R43) in `escalation_da_decidere` o `chiusa`, motivo fra quelli di 01 § 5.11; evento `segnalazione.proposta` con codice `SEG-AAAA-NNNN`, per ogni pratica `segnalata_anac = 1`, `segnalazione_riferimento` ed evento `pratica.segnalazione_collegata` (stato invariato, una pratica chiusa non si riapre), revisione `segnalazione_anac`. **Nessun messaggio PEC**: l'invio resta umano e fuori dal servizio (WF-R05, 02 PEC-R15b); solo web e CLI, mai token API o MCP. **[proposta]** il segno si mette alla preparazione, non all'invio.
  - **WF-R53** pratiche ferme: il job `scadenze` apre una revisione `scadenza` per le pratiche in `riesame_da_decidere` o `escalation_da_decidere` da 60 giorni senza cambi di stato (una volta per sosta), nessuna chiusura automatica.
  - **Parere del Garante** (T22 da interpretazione): il tipo `parere_garante` (05 § 3) confermato da una persona riporta la pratica allo stato precedente (T11) e, da `riesame_inviato`, applica T22 con la data di ricezione del messaggio; prima la comunicazione del RPCT finiva in T23.
- Non ancora: T17b come tipo dedicato (resta `chiarimenti`, WF-R45 [da verificare]), CA-02 (hypothesis), CA-09 (Graphviz), CA-10.

## Allineamento alle decisioni del 1/12/2026

Decisioni di Fabio del 1/12/2026 (`DECISIONI.md`): costruzione da zero con design nostro ([perché](../perche-da-zero.md)), riuso massimo di librerie ([11](11-componenti-riusati.md)), uso anche locale e leggero ([12](12-locale-desktop.md)), interfaccia MCP ([13](13-mcp.md)), firma autografa in immagine ([14](14-firma-autografa.md)). In caso di conflitto sulle **librerie** vale la 11; sulla **modalità locale** la 12; su **MCP** la 13; sulla **firma** la 14.

- **WF-R60.** I PDF di richiesta, sollecito, riesame e segnalazione ANAC portano la firma autografa in immagine del richiedente, se presente (14 § 3.5); la transizione di approvazione si riferisce allo sha256 del PDF **con** firma.
- **WF-R61.** Nessuna transizione che invia o approva (T01, sollecito, riesame, segnalazione ANAC) è eseguibile via MCP (13 § 5); via API locale serve una conferma umana nell'interfaccia (12 LOC-R35).
- **WF-R62.** Computer spento: al primo avvio le scadenze superate si elaborano una volta sola (12 LOC-R33); i termini di legge non cambiano.

*Accettazione:* CA-WF-60, il PDF del riesame generato con firma attiva contiene l'immagine e l'evento `firma_apposta`.

**Ruoli (decisione E del 1/12/2026).** Esistono solo `utente` e `amministratore` (01 § 2, 07 § 5.2). Dove questa sezione nomina `operatore` si legge **proprietario della campagna** (chi l'ha creata) o, fuori dalle campagne, il titolare della pratica; dove nomina `revisore_legale` si legge **proprietario della campagna** (approvazione di template, riesami e segnalazione ANAC).

**Allineamento 1/12/2026 (sera).** Limite per ente con un solo parametro `giorni_fra_richieste_per_ente` (predefinito 7, D-01); slot `non_partito` consumato (D-07); riesame in blocco per le mancate risposte (D-05). Fonte unica: 01 § 6.

**Revisione 1/12/2026 (E — ruoli).** Tolti `operatore`/`revisore_legale` dai requisiti: agisce il proprietario della campagna; la revisione legale è un'attività, non un ruolo.

**Revisione 1/12/2026 (decisione G).** WF-R40: tolta la 2FA dall'approvazione della segnalazione ANAC; resta l'obbligo della sessione web.
