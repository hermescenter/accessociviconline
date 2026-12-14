#!/bin/bash
# Snapshot settimanale pubblico di Accesso Civico Online (decisione di Fabio del 13/12/2026; per ACO solo le campagne
# pubbliche, decisione del 14/12/2026, #24). Stesso strumento degli altri progetti (tools/release/snapshot.py):
# 1. `aco istantanea esporta` scrive la proiezione pubblica dell'istanza in pubblicazione/dati, con il controllo
#    bloccante (DL-R08): se fallisce, niente snapshot;
# 2. bundle git del repository in pubblicazione/git;
# 3. build, verify (sha256 e IP di casa), si tengono 3 settimane, SNAPSHOTS.md su GitHub dopo i test.
# Cron (domenica 05:20): 20 5 * * 0 /home/ubuntu/accessociviconline/tools/release/weekly_snapshot.sh >> /home/ubuntu/accessociviconline/.lavoro/snapshot.log 2>&1
set -u
cd "$(dirname "$0")/../.." || exit 1
export PATH="/usr/local/bin:/usr/bin:/bin"
mkdir -p .lavoro
exec 9>.lavoro/snapshot.lock
flock -n 9 || { echo "$(date -u +%FT%TZ) snapshot già in corso"; exit 0; }
ISTANZA=${ACO_ISTANZA:-$HOME/.local/share/accessociviconline}
STORE=$(python3 -c 'import json;print(json.load(open("pipeline/snapshot.json"))["store"])')
mkdir -p "$STORE" && [ -w "$STORE" ] || { echo "$(date -u +%FT%TZ) store $STORE non scrivibile"; exit 1; }
MIN_FREE_GB=${MIN_FREE_GB:-25}
free_gb=$(df -BG --output=avail "$STORE" | tail -1 | tr -dc 0-9)
if [ "$free_gb" -lt "$MIN_FREE_GB" ]; then
  echo "$(date -u +%FT%TZ) spazio libero ${free_gb} GB < ${MIN_FREE_GB} GB: snapshot non fatto"; exit 2
fi
git pull -q --rebase --autostash || exit 1
PY=.venv/bin/python
rm -rf pubblicazione && mkdir -p pubblicazione/git
$PY -m aco.cli.principale --dati "$ISTANZA" init > /dev/null || exit 1
if ! nice -n 15 $PY -m aco.cli.principale --dati "$ISTANZA" istantanea esporta --out pubblicazione/dati; then
  echo "$(date -u +%FT%TZ) istantanea NON pubblicabile: snapshot non fatto (cartella pubblicazione/dati lasciata per l'esame)"
  exit 1
fi
git bundle create -q pubblicazione/git/accessociviconline.bundle --all || exit 1
nice -n 15 ionice -c3 $PY tools/release/snapshot.py build || exit 1
nice -n 15 ionice -c3 $PY tools/release/snapshot.py verify || exit 1
$PY tools/release/snapshot.py gc --keep "${KEEP_WEEKS:-3}"
$PY tools/release/snapshot.py index --out SNAPSHOTS.md || exit 1
rm -rf pubblicazione
if ! git diff --quiet -- SNAPSHOTS.md || [ -n "$(git ls-files --others -- SNAPSHOTS.md)" ]; then
  if $PY -m pytest -q -x tests/test_snapshot.py > .lavoro/snapshot-pytest.log 2>&1; then
    git add SNAPSHOTS.md && git commit -q -m "SNAPSHOTS: snapshot settimanale $(python3 -c 'import json;print(json.load(open("'$STORE'/latest.json"))["week"])') (#24)" \
      -m "Generato da tools/release/weekly_snapshot.sh (decisioni di Fabio del 13 e 14/12/2026)." \
      -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01D25ELMnB3icZoBvsPxwufd" && git push -q
  else
    echo "$(date -u +%FT%TZ) test falliti: SNAPSHOTS.md non pubblicato (.lavoro/snapshot-pytest.log)"; exit 1
  fi
fi
echo "$(date -u +%FT%TZ) snapshot settimanale fatto"
