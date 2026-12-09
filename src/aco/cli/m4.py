# SPDX-License-Identifier: AGPL-3.0-or-later
"""Comandi di M4: «aco campagna», «aco token», «aco risposte», «aco mcp». Colla fra argparse e i servizi.

La CLI locale è la persona davanti al computer: può approvare (come la sessione web, 07 § 4.2).
"""
import json
import sys
from pathlib import Path

COMANDI = {"campagna", "token", "risposte", "mcp", "categoria", "estrazione"}


def _stampa(x):
    print(json.dumps(x, ensure_ascii=False, indent=2, default=str))


def aggiungi_parser(sub):
    c = sub.add_parser("campagna", help="campagne (spec 04)")
    c.add_argument("--utente", help="email dell'utente (predefinito: l'unico utente locale)")
    cs = c.add_subparsers(dest="azione", required=True)
    x = cs.add_parser("crea", help="crea una campagna in bozza")
    x.add_argument("codice")
    x.add_argument("titolo")
    x.add_argument("--casella", required=True, help="id o indirizzo della casella PEC di invio principale")
    x.add_argument("--casella-invio", dest="caselle_invio", action="append", default=[],
                   help="altra casella di invio del pool (ripetibile, 04 CAM-R03b)")
    x.add_argument("--casella-ricezione", dest="casella_ricezione",
                   help="domicilio digitale per le risposte (04 CAM-R03c); predefinita la casella di invio")
    x.add_argument("--pubblica", action="store_true")
    x.add_argument("--semplice", action="store_true", help="accesso civico semplice")
    x.add_argument("--limiti", help='JSON, solo più restrittivi: {"invii_giorno_campagna": 100}')
    x.add_argument("--categoria-richiesta", dest="categoria_richiesta",
                   help="categoria di richiesta (spec 17): codice o codice@versione")
    x = cs.add_parser("carica", help="carica l'elenco enti da CSV o da filtri IndicePA")
    x.add_argument("codice")
    x.add_argument("--csv", help="file CSV (codice_ipa + colonne: documenti, cig, periodo, finalita...)")
    x.add_argument("--categoria")
    x.add_argument("--regione")
    x.add_argument("--documento", action="append", default=[], help="documento comune a tutte le righe (max 5)")
    x.add_argument("--periodo")
    x.add_argument("--finalita")
    for nome, aiuto in (("prova", "prova a secco: calendario previsto, nessun invio"),
                        ("approva", "approva dopo la prova a secco (proprietario)"),
                        ("mostra", "stato e numeri della campagna")):
        cs.add_parser(nome, help=aiuto).add_argument("codice")
    x = cs.add_parser("avvia", help="approvata → in_invio, o ripresa di una sospesa (con --nota)")
    x.add_argument("codice")
    x.add_argument("--nota")
    x = cs.add_parser("sospendi", help="ferma i nuovi invii")
    x.add_argument("codice")
    x.add_argument("--motivo", default="sospensione manuale")
    x = cs.add_parser("giro", help="un giro dello scheduler (normalmente il job campagne_giro)")
    x.add_argument("--fuori-finestra", action="store_true", help="ignora la finestra oraria e i giorni (solo prove locali)")

    t = sub.add_parser("token", help="token API (07 § 5.1)")
    t.add_argument("--utente")
    ts = t.add_subparsers(dest="azione", required=True)
    x = ts.add_parser("crea", help="emette un token: si mostra una volta sola")
    x.add_argument("nome")
    x.add_argument("--giorni", type=int, default=90)
    x.add_argument("--ambito", action="append", choices=("api", "mcp"),
                   help="limita il token all'API REST o a MCP, ripetibile (13 MCP-R13; predefinito entrambi)")
    ts.add_parser("elenco")
    ts.add_parser("revoca").add_argument("prefisso")

    r = sub.add_parser("risposte", help="interpretazione delle risposte (spec 05)")
    r.add_argument("--utente")
    rs = r.add_subparsers(dest="azione", required=True)
    rs.add_parser("interpreta", help="regole (+ LLM se attivo) sui messaggi da classificare")
    rs.add_parser("coda", help="revisioni aperte")
    x = rs.add_parser("conferma", help="conferma o corregge la proposta di un messaggio")
    x.add_argument("messaggio", type=int)
    x.add_argument("--tipo", help="correzione del tipo (05 § 3)")
    x.add_argument("--motivo", action="append", help="motivo di diniego (05 § 3), ripetibile")
    x.add_argument("--nota", help="nota della correzione (OPS-R03)")
    x.add_argument("--sospensione-inizio", help="controinteressati (T13): AAAA-MM-GG, predefinito oggi")
    x.add_argument("--sospensione-fine", help="controinteressati (T13): AAAA-MM-GG, se già nota")

    x = rs.add_parser("ripiego", help="confronto con il ripiego dopo un diniego o accoglimento parziale (spec 17)")
    x.add_argument("pratica", help="codice della pratica")
    x.add_argument("--ricevuta", action="append", default=[], help="voce di ripiego arrivata (testo esatto), ripetibile")
    x.add_argument("--decisione", choices=("parziale_utile", "riesame"),
                   help="predefinita: la proposta delle regole; senza --conferma mostra solo la proposta")
    x.add_argument("--nota")
    x.add_argument("--conferma", action="store_true", help="registra la valutazione")

    k = sub.add_parser("categoria", help="categorie di richiesta riusabili (spec 17)")
    k.add_argument("--utente")
    ks = k.add_subparsers(dest="azione", required=True)
    x = ks.add_parser("importa", help="importa uno o più file YAML o JSON (stesso contenuto = nessuna versione nuova)")
    x.add_argument("file", nargs="+")
    ks.add_parser("elenco", help="categorie con l'ultima versione")
    x = ks.add_parser("esporta", help="stampa (o scrive con --out) la categoria in YAML o JSON")
    x.add_argument("codice", help="codice o codice@versione")
    x.add_argument("--formato", choices=("yaml", "json"), default="yaml")
    x.add_argument("--out", help="file di destinazione (non sovrascrive un file esistente)")

    z = sub.add_parser("estrazione", help="analisi delle risposte: schemi di estrazione, estrazioni e KPI (spec 20)")
    z.add_argument("--utente")
    zs = z.add_subparsers(dest="azione", required=True)
    x = zs.add_parser("importa", help="importa uno o più schemi YAML o JSON (stesso contenuto = nessuna versione nuova)")
    x.add_argument("file", nargs="+")
    zs.add_parser("elenco", help="schemi con l'ultima versione")
    x = zs.add_parser("estrai", help="estrae i campi dalle risposte già interpretate (LLM attivo)")
    x.add_argument("--campagna")
    x = zs.add_parser("esporta", help="estrazioni correnti di una campagna (JSON o CSV)")
    x.add_argument("campagna")
    x.add_argument("--dopo", type=int, default=0, help="solo le estrazioni con id maggiore")
    x.add_argument("--formato", choices=("json", "csv"), default="json")
    x = zs.add_parser("kpi", help="KPI della campagna (JSON o CSV)")
    x.add_argument("campagna")
    x.add_argument("--formato", choices=("json", "csv"), default="json")
    x = zs.add_parser("decidi", help="conferma o scarta una proposta di estrazione")
    x.add_argument("estrazione", type=int)
    x.add_argument("decisione", choices=("conferma", "scarta"))
    x.add_argument("--nota")

    v = sub.add_parser("revisione", help="revisioni che non sono interpretazioni: posta, ricevute, anomalie, scadenze")
    vs = v.add_subparsers(dest="azione", required=True)
    x = vs.add_parser("elenco", help="revisioni aperte")
    x.add_argument("--tipo", choices=("ricevuta_orfana", "messaggio_non_collegato", "pec_anomalia", "scadenza",
                                      "campagna_sospesa", "segnalazione_anac"))
    x = vs.add_parser("decidi", help="decisione su una revisione")
    x.add_argument("id", type=int)
    x.add_argument("--azione", required=True, choices=("collega", "estraneo", "estranea", "chiudi"),
                   help="collega/estraneo: posta non collegata; collega/estranea: ricevuta orfana; chiudi: le altre")
    x.add_argument("--codice", help="collega: pratica a cui collegare il messaggio (vuoto = conferma il debole)")
    x.add_argument("--message-id", help="collega: Message-ID del messaggio inviato (ricevuta orfana)")
    x.add_argument("--decisione", default="presa_visione", help="chiudi: decisione registrata")
    x.add_argument("--nota")
    b = sub.add_parser("pubblicazione", help="documenti ricevuti nelle campagne pubbliche: oscuramento e revisione (15)")
    bs = b.add_subparsers(dest="azione", required=True)
    x = bs.add_parser("prepara", help="oscura i documenti delle risposte già arrivate (campagne pubbliche)")
    x.add_argument("--campagna")
    bs.add_parser("elenco", help="proposte da rivedere")
    x = bs.add_parser("decidi", help="pubblica la copia oscurata, ripeti con parole aggiunte o lascia privato")
    x.add_argument("id", type=int)
    x.add_argument("--azione", required=True, choices=("pubblica", "ripeti", "scarta"))
    x.add_argument("--parola", action="append", default=[], help="ripeti: parola da oscurare (ripetibile)")
    x.add_argument("--conferma", action="store_true", help="pubblica: hai controllato la copia oscurata")
    x.add_argument("--nota")
    for x in (v, b):
        x.add_argument("--utente", help="email dell'utente (se più di uno)")
    m = sub.add_parser("mcp", help="server MCP su stdio per gli assistenti (spec 13)")
    m.add_argument("--utente")
    m.add_argument("--pubblico", action="store_true", help="solo profilo pubblico")


def _utente(email):
    from aco.core.models import Utente

    q = Utente.objects.filter(attivo=True)
    if email:
        q = q.filter(email__iexact=email)
    elif q.count() > 1:
        raise SystemExit("più utenti: indica --utente")
    u = q.first()
    if u is None:
        raise SystemExit("utente non trovato")
    return u


def esegui(args) -> int:
    if args.comando == "mcp":
        from django.conf import settings

        if not settings.CONF.mcp_abilitato:
            raise SystemExit("MCP disattivato in configurazione (mcp_abilitato = false)")
        try:
            from aco import mcp
        except ImportError as e:
            raise SystemExit(f"manca l'SDK MCP: pip install 'accessociviconline[mcp]' ({e})") from e
        mcp.avvia_stdio(None if args.pubblico else _utente(args.utente))
        return 0
    if args.comando == "token":
        return _token(args)
    if args.comando == "risposte":
        return _risposte(args)
    if args.comando == "categoria":
        return _categoria(args)
    if args.comando == "estrazione":
        return _estrazione(args)
    if args.comando == "revisione":
        return _revisione(args)
    if args.comando == "pubblicazione":
        return _pubblicazione(args)
    return _campagna(args)


def _revisione(args) -> int:
    from aco.api import letture as L
    from aco.pec import smistamento
    from aco.pratiche import revisioni as R

    u = _utente(args.utente)
    q = L.revisioni(u).exclude(tipo="interpretazione")
    if args.azione == "elenco":
        if args.tipo:
            q = q.filter(tipo=args.tipo)
        _stampa([{"id": r.id, "tipo": r.tipo, "motivo": r.motivo, "pratica": r.pratica.codice if r.pratica else None,
                  "messaggio_id": r.messaggio_id, "ricevuta_id": r.ricevuta_id, "aperta_il": r.aperta_il}
                 for r in q])
        return 0
    r = q.filter(id=args.id).first()
    if r is None:
        print(f"Errore: revisione {args.id} non trovata fra quelle aperte")
        return 1
    attore = f"utente:{u.id}"
    try:
        if r.tipo == "messaggio_non_collegato" and args.azione == "collega":
            p = smistamento.collega(r.messaggio, attore=attore, codice=args.codice, nota=args.nota)
            print(f"collegato a {p.codice}: {p.stato}")
        elif r.tipo == "messaggio_non_collegato" and args.azione == "estraneo":
            smistamento.estraneo(r.messaggio, attore=attore, nota=args.nota)
            print("messaggio estraneo")
        elif r.tipo == "ricevuta_orfana" and args.azione in ("collega", "estranea"):
            smistamento.ricevuta(r, args.azione, attore=attore, message_id=args.message_id, nota=args.nota)
            print("ricevuta decisa")
        elif args.azione == "chiudi" and r.tipo not in ("messaggio_non_collegato", "ricevuta_orfana"):
            R.chiudi(r, args.decisione, attore=attore, nota=args.nota)
            print("revisione chiusa")
        else:
            print(f"Errore: azione {args.azione} non prevista per una revisione {r.tipo}")
            return 1
    except (smistamento.NonCollegabile, R.NonDecidibile) as e:
        print(f"Errore: {e}")
        return 1
    return 0


def _pubblicazione(args) -> int:
    from aco.pratiche.models import MessaggioPec
    from aco.risposte import pubblica

    u = _utente(args.utente)
    if args.azione == "prepara":
        q = MessaggioPec.objects.filter(direzione="entrata", pratica__campagna__pubblica=True,
                                        pratica__campagna__creata_da=u)
        if args.campagna:
            q = q.filter(pratica__campagna__codice=args.campagna)
        n = sum(len(pubblica.prepara_messaggio(m)) for m in q.order_by("id"))
        print(f"{n} documenti oscurati e proposti: rivedili con «aco pubblicazione elenco» o dalla web")
        return 0
    if args.azione == "elenco":
        _stampa([{"id": d.id, "pratica": d.pratica.codice, "file": d.nome_file, "oscuramento": d.oscuramento,
                  "registro": d.oscuramenti} for d in pubblica.da_rivedere(u)])
        return 0
    d = pubblica.da_rivedere(u).filter(id=args.id).first()
    if d is None:
        print(f"Errore: documento {args.id} non da rivedere")
        return 1
    try:
        if args.azione == "pubblica":
            if not args.conferma:
                print("Controlla prima la copia oscurata (web: /io/pubblicazione/); poi ripeti con --conferma")
                return 1
            pubblica.approva(d, u)
        elif args.azione == "ripeti":
            pubblica.ripeti(d, u, args.parola)
        else:
            pubblica.scarta(d, u, nota=args.nota)
    except pubblica.NonPubblicabile as e:
        print(f"Errore: {e}")
        return 1
    d.refresh_from_db()
    print(f"{d.nome_file}: {d.oscuramento}{' (pubblico)' if d.pubblico else ''}")
    return 0


def _estrazione(args) -> int:
    from aco.api import letture
    from aco.core.models import Utente
    from aco.pratiche.models import Estrazione, MessaggioPec
    from aco.risposte import estrai, kpi
    from aco.risposte import schema_estrazione as SE

    try:
        if args.azione == "elenco":
            _stampa(SE.elenco())
        elif args.azione == "importa":
            u = _utente(args.utente) if args.utente or Utente.objects.filter(attivo=True).exists() else None
            esito = []
            for f in args.file:
                esito += SE.importa(Path(f).read_bytes(), utente=u)
            _stampa(esito)
        elif args.azione == "estrai":
            q = MessaggioPec.objects.filter(direzione="entrata", tipo="risposta_ente", interpretazioni__isnull=False)
            if args.campagna:
                q = q.filter(pratica__campagna__codice=args.campagna)
            n = sum(len(estrai.estrai_messaggio(m)) for m in q.distinct().order_by("id"))
            _stampa({"estrazioni_nuove": n})
        elif args.azione in ("esporta", "kpi"):
            c = letture.campagna_privata(_utente(args.utente), args.campagna)
            if args.azione == "kpi":
                d = kpi.kpi_campagna(c)
                sys.stdout.write(kpi.csv_kpi(d)) if args.formato == "csv" else _stampa(d)
            else:
                righe = estrai.esporta_campagna(c, dopo=args.dopo)
                sys.stdout.write(estrai.csv_export(righe)) if args.formato == "csv" else _stampa(righe)
        else:
            x = Estrazione.objects.filter(id=args.estrazione).first()
            if x is None:
                raise SE.SchemaNonValido(f"estrazione {args.estrazione} non trovata")
            n = estrai.decidi(x, _utente(args.utente), args.decisione, nota=args.nota)
            print(f"estrazione {x.id}: {n.stato} (riga {n.id})")
    except (SE.SchemaNonValido, letture.NonTrovato, ValueError, OSError) as e:
        print(f"Errore: {e}")
        return 1
    return 0


def _categoria(args) -> int:
    from aco.campagne import categorie

    try:
        if args.azione == "elenco":
            _stampa(categorie.elenco())
        elif args.azione == "importa":
            from aco.core.models import Utente

            u = _utente(args.utente) if args.utente or Utente.objects.filter(attivo=True).exists() else None
            esito = []
            for f in args.file:
                esito += categorie.importa(Path(f).read_bytes(), utente=u,
                                           attore=f"utente:{u.id}" if u else "cli")
            _stampa(esito)
        else:
            testo = categorie.esporta(categorie.trova(args.codice), args.formato)
            if args.out:
                with open(args.out, "x", encoding="utf-8") as f:
                    f.write(testo)
                print(f"{args.out}: scritto")
            else:
                sys.stdout.write(testo)
    except (categorie.CategoriaNonValida, PermissionError, FileExistsError, OSError) as e:
        print(f"Errore: {e}")
        return 1
    return 0


def _ripiego(args, u) -> int:
    from aco.api import letture
    from aco.risposte import ripiego

    try:
        p = letture.pratica_privata_per_codice(u, args.pratica)
    except letture.NonTrovato:
        print(f"Errore: pratica {args.pratica} non trovata")
        return 1
    if not args.conferma:
        _stampa(ripiego.proposta(p))
        return 0
    try:
        v = ripiego.valuta(p, u, args.ricevuta, decisione=args.decisione, nota=args.nota)
    except ripiego.NonValutabile as e:
        print(f"Errore: {e}")
        return 1
    p.refresh_from_db()
    print(f"{p.codice}: proposta {v.proposta}, decisione {v.decisione} → {p.stato}"
          + (f" (esito {p.esito})" if p.esito else ""))
    if v.argomenti:
        print(v.argomenti)
    return 0


def _token(args) -> int:
    from aco.api import token
    from aco.pratiche.models import ApiToken

    u = _utente(args.utente)
    if args.azione == "crea":
        try:
            chiaro = token.crea(u, args.nome, giorni=args.giorni, ambiti=args.ambito or token.AMBITI)
        except ValueError as e:
            raise SystemExit(f"Errore: {e}") from e
        print(chiaro)
        print("Conservalo ora: non verrà più mostrato.", file=sys.stderr)
    elif args.azione == "elenco":
        _stampa(list(ApiToken.objects.filter(utente=u).values("prefisso", "nome", "ambiti", "scade_il",
                                                              "revocato_il", "ultimo_uso_il")))
    else:
        t = ApiToken.objects.filter(utente=u, prefisso=args.prefisso).first()
        if t is None:
            raise SystemExit("token non trovato")
        token.revoca(t, "revoca manuale", attore=f"utente:{u.id}")
        print(f"{t.prefisso}: revocato")
    return 0


def _risposte(args) -> int:
    from aco.api import letture
    from aco.pratiche.models import MessaggioPec
    from aco.risposte import interpreta

    if args.azione == "interpreta":
        _stampa(interpreta.interpreta_tutti())
        return 0
    u = _utente(args.utente)
    if args.azione == "ripiego":
        return _ripiego(args, u)
    if args.azione == "coda":
        _stampa([letture.revisione(r) for r in letture.revisioni(u)])
        return 0
    m = MessaggioPec.objects.filter(id=args.messaggio, direzione="entrata").first()
    if m is None:
        raise SystemExit("messaggio non trovato")
    dati = {k: v for k, v in {"tipo": args.tipo, "motivi_diniego": args.motivo, "sintesi": args.nota}.items() if v}
    try:
        dettagli = _sospensione(args.sospensione_inizio, args.sospensione_fine)
        i = interpreta.conferma(m, u, dati=dati or None, dettagli=dettagli)
    except ValueError as e:
        print(f"Errore: {e}")
        return 1
    m.pratica.refresh_from_db()
    print(f"{m.pratica.codice}: {i.tipo} → {m.pratica.stato}")
    return 0


def _sospensione(inizio, fine) -> dict:
    """T13: date ISO validate prima di arrivare all'evento (ValueError con un messaggio leggibile)."""
    from aco.cli.pratica import data_iso
    from aco.pratiche import termini

    d = {k: data_iso(v, k) for k, v in (("sospensione_inizio", inizio), ("sospensione_fine", fine)) if v}
    termini.valida_sospensione(d.get("sospensione_inizio"), d.get("sospensione_fine"))
    return {k: v.isoformat() for k, v in d.items()}


def _campagna(args) -> int:
    from aco.api import letture
    from aco.campagne import servizi as S
    from aco.cli.comandi import _casella

    if args.azione == "giro":
        _stampa(S.giro(forza_finestra=args.fuori_finestra))
        return 0
    u = _utente(args.utente)
    attore = f"utente:{u.id}"
    try:
        if args.azione == "crea":
            cas = _casella(args.casella)
            c = S.crea(utente=u, codice=args.codice, titolo=args.titolo, richiedente=cas.richiedente, casella=cas,
                       pubblica=args.pubblica, tipo="semplice" if args.semplice else None,
                       limiti=json.loads(args.limiti) if args.limiti else None, attore=attore,
                       categoria=args.categoria_richiesta, caselle_invio=args.caselle_invio,
                       casella_ricezione=args.casella_ricezione)
            print(f"{c.codice}: {c.stato}")
            return 0
        c = letture.campagna_privata(u, args.codice)
        if args.azione == "carica":
            righe = S.righe_da_csv(Path(args.csv).read_text(encoding="utf-8")) if args.csv else []
            if args.categoria or args.regione:
                righe += S.righe_da_filtri(categoria=args.categoria, regione=args.regione)
            comuni = {k: v for k, v in {"documenti": args.documento, "periodo": args.periodo,
                                        "finalita": args.finalita}.items() if v}
            r = S.carica_righe(c, righe, variabili_comuni=comuni, attore=attore)
            _stampa({**r, "enti": len(r["enti"])})
        elif args.azione == "prova":
            r = S.prova_a_secco(c, attore=attore)
            _stampa({k: r[k] for k in ("esito", "errori", "righe_ok", "prima_data", "ultima_data", "collo_dominio",
                                       "rapporto_sha256")} | {"scartate": len(r["scartate"])})
            return 0 if r["esito"] == "ok" else 1
        elif args.azione == "approva":
            S.approva(c, u, mezzo="cli")
            print(f"{c.codice}: approvata")
        elif args.azione == "avvia":
            c = S.avvia(c, attore=attore, nota=args.nota)
            print(f"{c.codice}: {c.stato}")
        elif args.azione == "sospendi":
            c = S.sospendi(c, args.motivo, attore=attore)
            print(f"{c.codice}: {c.stato}")
        else:
            _stampa(letture.campagna(c, privata=True) | letture.statistiche(c.codice, privata_utente=u))
    except (S.CampagnaNonAmmessa, PermissionError, letture.NonTrovato) as e:
        print(f"Errore: {e}")
        return 1
    return 0
