#!/usr/bin/env bash
# Distributed render farm for the N차로 demo video. See FARM.md.
# Usage: bash farm.sh <comp.html> <outdir>
# Env:   DSF=2 SUB=4 START=0 END=3400  HOSTS="host:procs:workers:fps ..."  NOSYNC=1 SYNCONLY=1 RETRIES=2
set -u
# bash reads scripts lazily: run from a private copy so edits to farm.sh can't break a running render
if [ -z "${FARM_SELF:-}" ]; then T="$(mktemp -t farm.XXXXXX.sh)"; cp "$0" "$T"; FARM_SELF="$(cd "$(dirname "$0")" && pwd)" exec bash "$T" "$@"; fi
HERE="$FARM_SELF"
DECK="$(cd "$HERE/../.." && pwd)"
COMP_ARG="${1:?usage: bash farm.sh <comp.html> <outdir>}"
OUT_ARG="${2:?usage: bash farm.sh <comp.html> <outdir>}"
COMP="$(basename "$COMP_ARG")"
[ -f "$HERE/$COMP" ] || { echo "comp must live in $HERE (got $COMP_ARG)"; exit 1; }
mkdir -p "$OUT_ARG"; OUT="$(cd "$OUT_ARG" && pwd)"; OUTW="$(cygpath -m "$OUT")"
export DSF="${DSF:-2}" SUB="${SUB:-4}"
START="${START:-0}"; END="${END:-3400}"; RETRIES="${RETRIES:-2}"
# host:slots:workers_per_slot:fps(info only). Each slot = one render.py process (render.py is single-threaded in Python, so several per box).
HOSTS="${HOSTS:-local:6:3:4.3 lab-main:6:3:3.5 lab-sub:7:3:4.9 lab-black:6:3:2.7}"
RROOT='C:/nchalo-render'; RREN="$RROOT/deck/video/render"; RPY="$RROOT/venv/Scripts/python.exe"
JOB="$(date +%m%d_%H%M%S)"; ROUT="$RROOT/out/$JOB"
LOG="$OUT/_farm_logs"; mkdir -p "$LOG"
SSHO=(-o ConnectTimeout=15 -o ServerAliveInterval=30 -o ServerAliveCountMax=6 -o LogLevel=ERROR)
# lab-sub/lab-black are only reachable via a slow Tailscale DERP relay from here, but sit on the
# same LAN as lab-main -> route them through lab-main (ProxyJump): ~6 MB/s instead of ~1 MB/s.
VIA_MAIN="${VIA_MAIN:-lab-sub lab-black}"
rs(){ local h=$1; shift; local j=(); case " $VIA_MAIN " in *" $h "*) j=(-J lab-main);; esac
  ssh "${SSHO[@]}" "${j[@]}" "$h" "$@"; }
t0=$(date +%s)
say(){ echo "[farm $(( $(date +%s)-t0 ))s] $*"; }

# ---------- 1. sync (only changed files: size+mtime manifest diff) ----------
sync_host(){ local h=$1 l="$LOG/sync_$h.txt"
  # push farm helper first (tiny), then diff manifests
  tar -C "$DECK" -cf - video/render/farm_manifest.py | rs "$h" "tar -xf - -C $RROOT/deck" || return 1
  rs "$h" "$RPY $RREN/farm_manifest.py $RROOT/deck" | tr -d '\r' | sort > "$l.remote" || return 1
  python "$HERE/farm_manifest.py" "$DECK" | tr -d '\r' | sort > "$l.local"
  comm -23 "$l.local" "$l.remote" | cut -f1 > "$l.todo"
  local n; n=$(wc -l < "$l.todo")
  if [ "$n" -gt 0 ]; then
    tar -C "$DECK" -cf - -T "$l.todo" | rs "$h" "tar -xf - -C $RROOT/deck" || return 1
  fi
  echo "$h: synced $n changed files"
}
if [ "${NOSYNC:-0}" != 1 ]; then
  say "sync ..."
  for spec in $HOSTS; do h=${spec%%:*}; [ "$h" = local ] && continue; sync_host "$h" > "$LOG/sync_$h.log" 2>&1 & done; wait
  for spec in $HOSTS; do h=${spec%%:*}; [ "$h" = local ] || tail -n1 "$LOG/sync_$h.log"; done
fi

[ "${SYNCONLY:-0}" = 1 ] && { say "sync only, done"; exit 0; }
# ---------- 2. work queue: CHUNK-frame chunks, every host slot pulls the next free chunk ----------
# (3D shots cost ~5x more per frame than 2D, so a static split would leave machines idle.)
TOTAL=$((END-START)); CHUNK="${CHUNK:-30}"
Q="$LOG/queue"; CL="$LOG/claimed"; rm -rf "$Q" "$CL"; mkdir -p "$Q" "$CL"
# last ~25% of the range in small chunks so the slowest slot can't hold up the tail
TAILC=$(( CHUNK/3 > 6 ? CHUNK/3 : 6 )); TAILA=$(( END - TOTAL/4 ))
a=$START; while [ $a -lt $END ]; do c=$CHUNK; [ $a -ge $TAILA ] && c=$TAILC; b=$((a+c)); [ $b -gt $END ] && b=$END
  : > "$Q/$(printf '%05d_%05d' $a $b)"; a=$b; done
say "comp=$COMP DSF=$DSF SUB=$SUB frames [$START,$END) in $(ls "$Q" | wc -l) chunks of $CHUNK; hosts: $HOSTS"

# ---------- 3. render: each host runs P slots, each slot = one render.py with W Chromium workers ----------
claim(){ local f; for f in "$Q"/*; do [ -e "$f" ] || return 1; mv "$f" "$CL/" 2>/dev/null && { basename "$f"; return 0; }; done; return 1; }
render_chunk(){ local h=$1 w=$2 a=$3 b=$4
  if [ "$h" = local ]; then (cd "$HERE" && COMP="$COMP" python render.py "$OUTW" "$a" "$b" "$w"); return $?; fi
  local d="$ROUT/c$a"
  # BELOW_NORMAL priority so anything else running on the lab keeps its CPU share
  rs "$h" "cmd /c \"set COMP=$COMP&& set DSF=$DSF&& set SUB=$SUB&& cd /d $RREN&& start \"\" /b /wait /belownormal $RPY render.py $d $a $b $w\"" || return 1
  rs "$h" "tar -cf - -C $d ." | tar -xf - -C "$OUT" || return 1
  rs "$h" "$RPY -c \"import shutil;shutil.rmtree('$d',True)\"" ; return 0
}
slot(){ local h=$1 w=$2 id=$3 fails=0 c a b s
  while c=$(claim); do a=$((10#${c%_*})); b=$((10#${c#*_})); s=$(date +%s)
    if render_chunk "$h" "$w" "$a" "$b" >> "$LOG/render_${h}_$id.log" 2>&1; then fails=0
      echo "$h $id [$a,$b) $(( $(date +%s)-s ))s" >> "$LOG/chunks.txt"
    else mv "$CL/$c" "$Q/" 2>/dev/null; fails=$((fails+1)); say "$h slot$id chunk [$a,$b) failed ($fails)"
      [ $fails -ge 2 ] && { say "$h slot$id giving up"; return; }; fi
  done; }
SLOTS=(); for spec in $HOSTS; do IFS=: read -r h p w _ <<< "$spec"
  for ((k=0; k<p; k++)); do slot "$h" "$w" "$k" & SLOTS+=($!); sleep 0.3; done
done
( while sleep 30; do n=$(ls "$OUT" | grep -cE '^f[0-9]{5}\.jpg$'); say "progress: $n/$TOTAL frames, $(ls "$Q" | wc -l) chunks queued"; done ) & PROG=$!
wait "${SLOTS[@]}"; kill $PROG 2>/dev/null
for spec in $HOSTS; do h=${spec%%:*}; say "$h rendered $(grep -c "^$h " "$LOG/chunks.txt" 2>/dev/null) chunks"; done

# ---------- 4. verify + re-render missing/broken frames locally ----------
missing(){ python - "$OUTW" "$START" "$END" <<'EOF'
import sys,os
from PIL import Image
d,a,b=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]); bad=[]
for f in range(a,b):
    p=os.path.join(d,'f%05d.jpg'%f)
    try:
        if os.path.getsize(p)<10000: raise IOError
        with Image.open(p) as im:
            if im.size!=(1920,1080): raise IOError
    except Exception: bad.append(f)
# print as runs a:b
runs=[];
for f in bad:
    if runs and runs[-1][1]==f: runs[-1][1]=f+1
    else: runs.append([f,f+1])
print(' '.join('%d:%d'%(x,y) for x,y in runs))
EOF
}
LW=8
for try in $(seq 1 "$RETRIES"); do
  M="$(missing | tr -d '\r')"; [ -z "$M" ] && break
  say "retry $try: re-rendering locally: $M"
  for run in $M; do a=${run%%:*}; b=${run##*:}; n=$((b-a)); w=$(( n<LW ? n : LW ))
    (cd "$HERE" && COMP="$COMP" python render.py "$OUTW" "$a" "$b" "$w") >> "$LOG/retry.log" 2>&1
  done
done
M="$(missing | tr -d '\r')"
CNT=$(ls "$OUT" | grep -cE '^f[0-9]{5}\.jpg$')
if [ -z "$M" ]; then say "OK: $CNT/$TOTAL frames in $OUT. wall $(( $(date +%s)-t0 ))s"; exit 0
else say "FAILED: missing/broken runs: $M (logs: $LOG). wall $(( $(date +%s)-t0 ))s"; exit 1; fi
