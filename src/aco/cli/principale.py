# SPDX-License-Identifier: AGPL-3.0-or-later
"""Comando «aco» (spec 12 § 5, 09 CLI): init, serve, enti aggiorna, backup, stato.

I sottocomandi non riconosciuti passano a django-admin (migrate, shell, ...).
Codice di colla: argparse, Django, huey e uvicorn fanno il lavoro.
"""
import argparse
import os
import sys

SOTTOCOMANDI = {"init", "serve", "enti", "archivio", "backup", "stato", "pec", "pratica", "firma", "scadenze", "eventi",
               "campagna", "token", "risposte", "mcp", "categoria", "estrazione", "ambito",
               "verifica-audit", "conservazione", "webhook", "richiedente", "casella", "demo", "istantanea"}


def _django():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "aco.settings")
    import django

    django.setup()


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="aco", description="Accesso Civico Online")
    p.add_argument("--dati", help="cartella dati (altrimenti ACO_DATI / ACCESSOCIVICO_DATI, LOC-R22); vale anche dopo "
                                  "il sottocomando")
    sub = p.add_subparsers(dest="comando", required=True)
    sub.add_parser("init", help="crea la cartella dati, la configurazione d'esempio e applica le migrazioni")
    s = sub.add_parser("serve", help="processo unico: web ASGI + consumer huey (spec 12 LOC-R30)")
    s.add_argument("--host", default=None, help="predefinito: host di config.toml / ACO_HOST")
    s.add_argument("--porta", type=int, default=None, help="predefinito: porta di config.toml / ACO_PORTA")
    s.add_argument("--worker", type=int, default=2, help="thread del consumer huey")
    s.add_argument("--senza-coda", action="store_true", help="non avvia il consumer huey")
    e = sub.add_parser("enti", help="anagrafe degli enti")
    esub = e.add_subparsers(dest="azione", required=True)
    ea = esub.add_parser("aggiorna", help="importa IndicePA (06 § 2, ENT-R01)")
    ea.add_argument("--da-file", dest="da_file", help="CSV IndicePA locale invece dell'URL ACO_IPA_URL")
    ea.add_argument("--forza", action="store_true", help="importa anche se lo sha256 non è cambiato")
    am = sub.add_parser("ambito", help="ambito soggettivo dell'accesso civico per ente (spec 18)")
    amsub = am.add_subparsers(dest="azione", required=True)
    aa = amsub.add_parser("aggiorna", help="importa il file aperto dell'osservatorio (AMB-R03)")
    aa.add_argument("--da-file", dest="da_file", help="file JSON locale invece dell'URL ACO_AMBITO_URL")
    aa.add_argument("--istantanea", action="store_true", help="usa l'istantanea inclusa nel pacchetto (senza rete)")
    aa.add_argument("--forza", action="store_true", help="importa anche se lo sha256 non è cambiato")
    amm = amsub.add_parser("mostra", help="il record di un ente per codice fiscale (AMB-R06)")
    amm.add_argument("codice_fiscale")
    a = sub.add_parser("archivio", help="archivio content-addressed")
    asub = a.add_subparsers(dest="azione", required=True)
    asub.add_parser("verifica", help="ricalcola gli sha256 dei blob (ARC-R04, CA-11)")
    b = sub.add_parser("backup", help="copia coerente di dati.db, coda.db e archivio (LOC-R60)")
    b.add_argument("destinazione", nargs="?", help="cartella di destinazione; predefinita <cartella dati>/backup")
    sub.add_parser("stato", help="mostra lo stato della cartella dati")
    pc = sub.add_parser("pec", help="caselle PEC, invio e lettura (spec 02)")
    psub = pc.add_subparsers(dest="azione", required=True)
    psub.add_parser("caselle", help="elenca le caselle con stato e limiti")
    pp = psub.add_parser("prova-casella", help="login SMTP e IMAP senza invio (PEC-R07)")
    pp.add_argument("casella", help="id o indirizzo della casella")
    for nome, aiuto in (("invia", "invia la coda (un lotto per casella)"),
                        ("leggi", "legge IMAP: ricevute e risposte")):
        x = psub.add_parser(nome, help=aiuto)
        x.add_argument("--casella", help="id o indirizzo; predefinito tutte le attive")
    psub.add_parser("anomalie", help="regole a tempo: A-24H, A-ACC-30M, invii interrotti")
    pr = psub.add_parser("riprendi", help="riporta attiva una casella sospesa (02 § 4.2)")
    pr.add_argument("casella", help="id o indirizzo della casella")
    pt = psub.add_parser("taratura", help="taratura prudente dei limiti di invio (02 PEC-R05d): stato, avvio, fermo")
    pt.add_argument("--casella", help="id o indirizzo; predefinito tutte")
    g = pt.add_mutually_exclusive_group()
    g.add_argument("--avvia", action="store_true", help="parte da 2/20/50 e cresce del passo dopo ogni giorno provato")
    g.add_argument("--ferma", action="store_true", help="smette di aumentare, tiene i limiti attuali")
    g.add_argument("--controlla", action="store_true", help="controllo giornaliero adesso (normalmente il job)")
    for k in ("minuto", "ora", "giorno"):
        pt.add_argument(f"--massimo-{k}", type=int, help=f"tetto per {k} (mai sopra i limiti pubblicati del preset)")
    pt.add_argument("--passo", type=float, default=0.25, help="aumento dopo un giorno provato (0.25 = +25 %%)")
    from aco.cli import pratica

    sub.add_parser("verifica-audit", help="ricalcola la catena dell'audit (07 SEC-R16)")
    sub.add_parser("conservazione", help="IP scaduti, contatori, chiavi di idempotenza, ancora dell'audit (PRIV-R11)")
    w = sub.add_parser("webhook", help="webhook (07 § 6)")
    w.add_subparsers(dest="azione", required=True).add_parser("consegna", help="accoda e invia le consegne dovute")
    pratica.aggiungi_parser(sub)
    from aco.cli import m4

    m4.aggiungi_parser(sub)
    from aco.cli import anagrafe

    anagrafe.aggiungi_parser(sub)
    from aco.cli import demo

    demo.aggiungi_parser(sub)
    ist = sub.add_parser("istantanea", help="istantanea pubblica dei dati: solo campagne pubbliche (08 DL-R06, #24)")
    isub = ist.add_subparsers(dest="azione", required=True)
    ie = isub.add_parser("esporta", help="scrive la proiezione pubblica in una cartella vuota e la controlla")
    ie.add_argument("--out", required=True, help="cartella di destinazione (vuota o da creare)")
    ic = isub.add_parser("controlla", help="controllo bloccante di una cartella già esportata (DL-R08)")
    ic.add_argument("cartella")
    return p


def _dati_in_testa(argv: list[str]) -> list[str]:
    """«--dati DIR» vale anche dopo il sottocomando («aco serve --dati DIR», 16 DEMO-R01): si porta in testa."""
    resto, dati, i = [], None, 0
    while i < len(argv):
        if argv[i] == "--dati" and i + 1 < len(argv):
            dati, i = argv[i + 1], i + 2
            continue
        if argv[i].startswith("--dati="):
            dati = argv[i].split("=", 1)[1]
        else:
            resto.append(argv[i])
        i += 1
    return ["--dati", dati, *resto] if dati else resto


def main(argv: list[str] | None = None) -> int:
    argv = _dati_in_testa(list(sys.argv[1:] if argv is None else argv))
    # --dati vale anche per l'inoltro a django-admin
    dati_globale = None
    if len(argv) >= 2 and argv[0] == "--dati":
        dati_globale = os.path.expanduser(argv[1])
        if argv[2:3] != ["demo"]:  # la demo sceglie da sé la cartella (16 DEMO-R02), mai da ACO_DATI
            os.environ["ACO_DATI"] = dati_globale
        argv = argv[2:]
    if argv and argv[0] not in SOTTOCOMANDI and not argv[0].startswith("-"):
        # Inoltro a django-admin per i comandi di amministrazione
        os.environ.setdefault("DJANGO_SETTINGS_MODULE", "aco.settings")
        from django.core.management import execute_from_command_line

        execute_from_command_line(["aco", *argv])
        return 0
    args = _parser().parse_args(argv)
    args.dati = args.dati or dati_globale
    if args.comando == "demo":  # 16 § 9: cartella separata, preparata prima di caricare Django
        from aco.cli import demo

        if demo.prepara(args) is None:
            return 0
        _django()
        return demo.esegui(args)
    if args.dati:
        os.environ["ACO_DATI"] = os.path.expanduser(args.dati)
    _django()
    from django.conf import settings

    from aco.cli import comandi

    if args.comando == "init":
        return comandi.init()
    if args.comando == "serve":
        if settings.CONF.demo and (args.host or settings.CONF.host) not in ("127.0.0.1", "localhost", "::1"):
            print("Attenzione: istanza DEMO esposta fuori da questo computer; resta noindex e con la fascia DEMO")
        return comandi.serve(args.host or settings.CONF.host, args.porta or settings.CONF.porta, args.worker, not args.senza_coda)
    if args.comando == "enti":
        return comandi.enti_aggiorna(args.da_file, args.forza)
    if args.comando == "ambito":
        return comandi.ambito(args)
    if args.comando == "verifica-audit":
        return comandi.verifica_audit()
    if args.comando == "conservazione":
        print(comandi.conservazione())
        return 0
    if args.comando == "webhook":
        from aco.api import webhook

        print(webhook.consegna_tutte())
        return 0
    if args.comando == "archivio":
        return comandi.archivio_verifica()
    if args.comando == "pec":
        return comandi.pec(args)
    if args.comando in ("pratica", "firma", "scadenze", "eventi"):
        from aco.cli import pratica

        return pratica.esegui(args)
    if args.comando in ("campagna", "token", "risposte", "mcp", "categoria", "estrazione", "revisione",
                        "pubblicazione"):
        from aco.cli import m4

        return m4.esegui(args)
    if args.comando in ("richiedente", "casella"):
        from aco.cli import anagrafe

        return anagrafe.esegui(args)
    if args.comando == "istantanea":
        from pathlib import Path

        from aco.api import istantanea

        try:
            if args.azione == "esporta":
                n = istantanea.esporta(Path(args.out))
                print(f"istantanea in {args.out}: " + ", ".join(f"{v} {k}" for k, v in n.items()))
            else:
                istantanea.controlla(Path(args.cartella))
                print(f"{args.cartella}: controllo superato")
        except istantanea.IstantaneaNonValida as e:
            print(f"Istantanea NON pubblicabile:\n{e}", file=sys.stderr)
            return 1
        return 0
    if args.comando == "backup":
        comandi.backup(args.destinazione)
        return 0
    return comandi.stato()


if __name__ == "__main__":
    sys.exit(main())
