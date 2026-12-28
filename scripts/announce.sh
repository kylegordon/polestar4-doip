#!/bin/bash
# Speak one of the recorded lines: scripts/announce.sh "Fast watch running."
# No internet and no speech engine: it plays a sound file made earlier by scripts/announce-render.sh. Only lines in
# scripts/announce/phrases.txt are spoken; anything else is logged, so no reading can be said aloud.
# Returns at once with exit code 0, whatever the sound device does: a recording must never wait for it.
# Log: local/announce/announce.log ("playing" with no "done" after it: cut off), or the system log if that cannot be written.
# P4_ANNOUNCE_PLAYER: the play command, given the file as its last argument. The default writes to the built-in sound card:
# it works from a service with nobody logged in, if the user is in the audio group. PipeWire (Bluetooth) needs pw-play and a session.
LC_ALL=C
HERE=.
[[ ${BASH_SOURCE[0]} == */* ]] && HERE=${BASH_SOURCE[0]%/*}
DIR=$HERE/../local/announce
MAX_SECS=15
TASK_WAIT=20

# The system log only gets the reason, not the name: an unlisted line could hold a private value, and that log is not in local/.
log() {
  printf '%s %s\n' "$(date '+%F %T')" "$*" 2>/dev/null >>"$DIR/announce.log" || logger -t p4-announce -- "announce.log cannot be written; ${1%%:*}"
}

# "Fast watch running." -> fast-watch-running (the same rule as slug() in scripts/announce/render.py)
slug() {
  local s=${1:0:200}
  s=${s,,}
  s=${s//[^a-z0-9]/-}
  while [[ $s == *--* ]]; do s=${s//--/-}; done
  s=${s#-}
  printf '%s' "${s%-}"
}

# An old recording can outlive its line on a laptop that got a plain copy, so the list decides.
# A line listed with a leading "!" asks the driver to do something (TASK=1).
listed() {
  local line
  while IFS= read -r line || [[ -n $line ]]; do
    [[ $line != \#* && $(slug "$line") == "$1" ]] || continue
    [[ $line == \!* ]] && TASK=1
    return 0
  done <"$HERE/announce/phrases.txt"
  return 1
}

speak() {
  local name file err rc fd player TASK=0 wait=(-n)
  # The caller's other open files (a lock, a pipe) must not stay open for as long as the sound plays. 255 is bash's own.
  for fd in "/proc/$BASHPID/fd/"*; do
    fd=${fd##*/}
    ((fd > 2 && fd != 255)) && exec {fd}>&-
  done
  mkdir -p "$DIR"
  read -ra player <<<"${P4_ANNOUNCE_PLAYER:-}"
  ((${#player[@]})) || player=(aplay -q -D plughw:CARD=PCH)
  name=$(slug "$1")
  file=$DIR/wav/$name.wav
  if [[ ! -r $HERE/announce/phrases.txt ]]; then log "not spoken, cannot read phrases.txt: $name"; return; fi
  if [[ -z $name ]] || ! listed "$name"; then log "not spoken, not in phrases.txt: ${name:-(empty)}"; return; fi
  if [[ ! -f $file ]]; then log "not spoken, no recording: $name"; return; fi
  exec 9>>"$DIR/announce.lock" || { log "not spoken, cannot open the lock: $name"; return; }
  # One at a time: a second line is dropped rather than spoken late, but a task for the driver waits its turn.
  ((TASK)) && wait=(-w "$TASK_WAIT")
  if ! flock "${wait[@]}" 9; then log "not spoken, another is playing: $name"; return; fi
  log "playing: $name"
  err=$(timeout -k 2 "$MAX_SECS" "${player[@]}" "$file" 2>&1)
  rc=$?
  err=$(printf '%s' "${err:0:200}" | tr '\n' ' ')
  if ((rc)); then log "failed, player exit $rc: $name: $err"; else log "done: $name${err:+ (player: $err)}"; fi
}

speak "${1:-}" </dev/null >/dev/null 2>&1 &
exit 0
