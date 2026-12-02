# SPDX-License-Identifier: AGPL-3.0-or-later
"""Collaudo dell'installazione da zero (#11, spec 12 LOC-R01): aco init, aco stato, aco serve, GET /salute.

Uso: python strumenti/collaudo_installazione.py [percorso-del-comando-aco]
Solo libreria standard: gira con qualunque Python, anche fuori dal venv del pacchetto.
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request


def main() -> int:
    aco = sys.argv[1] if len(sys.argv) > 1 else shutil.which("aco")
    if not aco:
        print("comando «aco» non trovato", file=sys.stderr)
        return 1
    radice = tempfile.mkdtemp(prefix="aco-collaudo-")
    try:
        return collauda(aco, radice)
    finally:
        shutil.rmtree(radice, ignore_errors=True)


def collauda(aco: str, radice: str) -> int:
    dati = os.path.join(radice, "dati")
    env = dict(os.environ, ACO_DATI=dati)
    subprocess.run([aco, "init"], env=env, check=True)
    subprocess.run([aco, "stato"], env=env, check=True)
    # La porta scelta con bind su 0 potrebbe essere presa da altri prima di «serve»: in quel caso
    # il collaudo fallisce con il messaggio di porta occupata (raro, si ripete il job).
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        porta = s.getsockname()[1]
    proc = subprocess.Popen([aco, "serve", "--porta", str(porta)], env=env)
    try:
        url = f"http://127.0.0.1:{porta}/salute"
        for _ in range(120):
            try:
                with urllib.request.urlopen(url, timeout=2) as r:
                    corpo = r.read().decode()
                if r.status == 200 and corpo == "ok":
                    print(f"/salute ok su {url}")
                    break
            except OSError:
                pass
            if proc.poll() is not None:
                print(f"«aco serve» è uscito con codice {proc.returncode}", file=sys.stderr)
                return 1
            time.sleep(0.5)
        else:
            print("/salute non risponde entro 60 s", file=sys.stderr)
            return 1
        # Secondo avvio sulla stessa porta: messaggio chiaro e codice 2, non l'errore grezzo di uvicorn
        # Cartella dati diversa: isola il caso della porta dal blocco di «serve» sulla stessa cartella
        env2 = dict(os.environ, ACO_DATI=os.path.join(radice, "dati2"))
        subprocess.run([aco, "init"], env=env2, check=True)
        r = subprocess.run([aco, "serve", "--porta", str(porta)], env=env2, capture_output=True, text=True, timeout=60)
        if r.returncode != 2 or "già in uso" not in r.stderr:
            print(f"porta occupata: atteso codice 2 con messaggio, avuto {r.returncode}: {r.stderr[-500:]}", file=sys.stderr)
            return 1
        print("porta occupata: messaggio chiaro ok")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
