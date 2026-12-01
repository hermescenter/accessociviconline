#!/usr/bin/env python3
"""Sintesi AI degli aggiornamenti di sviluppo per il gruppo Telegram.

Stesso approccio del Registro attività dell'Osservatorio
(mxmap-it/osservatorio-nazionale-sovranita-digitale, tools/registro/registro.py):
raccoglie commit e issue dall'ultima sintesi, chiede a un modello una sintesi
breve in italiano e la posta. I link sono costruiti dal codice, mai dal modello.

Uso:  sintesi_telegram.py [--prova] [--dal ISO]
Env:  TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, SINTESI_STATO (file stato),
      SINTESI_MOTORE (comando che legge il prompt da stdin; default `claude -p`).
Se non c'è nulla di nuovo non posta niente.
"""
import argparse, time, datetime as dt, html, json, os, shlex, subprocess, sys, urllib.parse, urllib.request

REPO = "hermescenter/accessociviconline"
STATO = os.environ.get("SINTESI_STATO", os.path.expanduser("~/.local/share/aco-bot/stato.json"))
ESCLUDI = ("Merge ",)


def gh(path):
    for tentativo in range(4):  # GitHub a volte risponde 502
        r = subprocess.run(["gh", "api", "--paginate", "--jq", ".[] | tojson", path], capture_output=True, text=True)
        if r.returncode == 0:
            break
        time.sleep(15 * (tentativo + 1))
    else:
        raise SystemExit(f"gh api fallito: {r.stderr[:300]}")
    out = r.stdout
    return [json.loads(r) for r in out.splitlines() if r.strip()]


def raccogli(dal):
    commits = [c for c in gh(f"repos/{REPO}/commits?since={dal}&per_page=100")
               if not c["commit"]["message"].startswith(ESCLUDI)]
    issues = [i for i in gh(f"repos/{REPO}/issues?state=all&since={dal}&per_page=100")
              if "pull_request" not in i]
    return commits, issues


def sintetizza(commits, issues):
    voci = [f"commit {c['sha'][:7]}: {c['commit']['message'].strip()[:1500]}" for c in reversed(commits)]
    voci += [f"issue #{i['number']} ({i['state']}): {i['title']}" for i in issues]
    prompt = (
        "Sei il bot di sviluppo di «Accesso Civico Online», piattaforma libera (AGPL) per richieste di "
        "accesso civico generalizzato (FOIA italiano) via PEC, anche in campagne massive verso molti enti.\n"
        "Scrivi in italiano semplice, per persone interessate ma non sviluppatori, una sintesi di quanto fatto: "
        "al massimo 6 punti elenco brevi (inizia ogni punto con «• »), raggruppando i commit per risultato, "
        "niente sigle tecniche non spiegate, niente nomi di file, niente numeri di commit. Poi una riga «Prossimo:» "
        "se dal materiale emerge cosa viene dopo. Niente intestazione, niente markdown, niente link. "
        "Non inventare nulla che non sia nel materiale.\n\nMateriale:\n" + "\n".join(voci))
    cmd = shlex.split(os.environ.get("SINTESI_MOTORE", "claude -p"))
    r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=600)
    if r.returncode or not r.stdout.strip():
        raise SystemExit(f"sintesi fallita: {r.stderr[:500]}")
    return r.stdout.strip()


def componi(testo, commits, issues):
    n = len(commits)
    link = f"https://github.com/{REPO}/commits/main" if n else f"https://github.com/{REPO}/issues"
    righe = [f"🛠 <b>Accesso Civico Online — aggiornamento di sviluppo</b>", "", html.escape(testo, quote=False), ""]
    chiuse = [i for i in issues if i["state"] == "closed"]
    if chiuse:
        righe.append("Chiuse: " + ", ".join(f'<a href="{i["html_url"]}">#{i["number"]}</a>' for i in chiuse[:10]))
    righe.append(f'<a href="{link}">{n} modifiche al codice</a> · <a href="https://hermescenter.github.io/accessociviconline/">sito</a>')
    return "\n".join(righe)


def invia(testo):
    dati = urllib.parse.urlencode({"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": testo[:4000],
                                   "parse_mode": "HTML", "disable_web_page_preview": "true"}).encode()
    url = f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/sendMessage"
    with urllib.request.urlopen(url, dati, timeout=30) as r:
        assert json.load(r)["ok"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prova", action="store_true", help="stampa senza postare né aggiornare lo stato")
    ap.add_argument("--dal")
    a = ap.parse_args()
    stato = json.load(open(STATO)) if os.path.exists(STATO) else {}
    ora = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    dal = a.dal or stato.get("ultimo") or (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    commits, issues = raccogli(dal)
    if not commits and not issues:
        print("niente di nuovo"); return
    testo = componi(sintetizza(commits, issues), commits, issues)
    if a.prova:
        print(testo); return
    invia(testo)
    os.makedirs(os.path.dirname(STATO), exist_ok=True)
    json.dump({"ultimo": ora}, open(STATO, "w"))
    print(f"postato: {len(commits)} commit, {len(issues)} issue")


if __name__ == "__main__":
    main()
