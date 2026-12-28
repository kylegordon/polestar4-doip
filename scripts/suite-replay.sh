#!/bin/bash
# Feed saved gates to scripts/suite-choice.sh and print what it decides. Used by scripts/suite-replay.py and the tests; no car, no Docker.
# Input lines (stdin), time in seconds:
#   set HOME_LL|DEST_LL LAT LON      set ROT_FAST|ROT_MID|TYRE_MODS NAME...      set TYRE_AFTER|ARRIVE_M|MOBW_N N
#   start TIME                       the runner starts here (its memory is empty; the flag files stay)
#   flag mob|mobw|cem|keycard on|off     moved TIME     tyres-parked-done YYYY-MM-DD
#   faults MODULE...                 the runner reads fault codes, from these modules (without this line it does not)
#   gate TIME GEAR SPEED CURRENT POSITION [slot=SCAN_SLOT] [missed=MODULE,...] [nofault=MODULE,...] [then=SPEED:POSITION:SECONDS|parked] [wide=ended] [queue=UNIT]
#                                    replies as in the gate watch, - for none; slot: the scan slot still to do (none = all done);
#                                    missed: modules the tyre snapshot at this gate did not read; nofault: the same for the fault codes (stop: that read was stopped); then: the gate last read inside a wide
#                                    1301 pass, which is what the suite is chosen from, SECONDS later (parked: no suite; wide=ended: it ended the wide reads);
#                                    queue: the job queue had this unit for the gate (the runner does it and reads the gate again)
# Output: one line per decision, "TIME text", in the order the runner logs them.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
LIB=${SUITE_CHOICE:-$HERE/suite-choice.sh}
TMP=$(mktemp -d) || exit 1
trap 'rm -rf "$TMP"' EXIT
export TZ=UTC
NOW=0
unset SECONDS; SECONDS=0  # a plain variable from here on: the replay's clock, not the shell's
date() { command date -d "@$NOW" "$@"; }
touch() { command touch -d "@$NOW" "$@"; }
log() { echo "$NOW $*"; }

HOME_LL="0 0"; DEST_LL="0 1"; ROT_FAST=(); ROT_MID=(); TYRE_MODS=(); GATED=(); SCANS=(); FAULT_MODS=(); FAULTS_FILE=""
MOVED_FILE=$TMP/moved; TYRE_PARKED_FILE=$TMP/parked-done; CEM_FLAG=$TMP/cem; KEYCARD_FLAG=$TMP/keycard; MOB_OK=$TMP/mob; MOBW_OK=$TMP/mobw
command touch "$CEM_FLAG"
QUEUE_NOW=""
queue_due() { [[ -n $QUEUE_NOW ]]; }  # the job queue's answer at this gate is part of the gate line

runner_start() {
  unset PARKED_AT DRIVE_T0
  # shellcheck source=scripts/suite-choice.sh
  source "$LIB" || exit 1
  tyre_reset
  T0=$NOW; SECONDS=0
}
gate() {
  local r_gear=$1 speed=$2 cur=$3 pos=$4 kv missed="" nofault="" then="" late=0 ended=0 parked=0 out=$TMP/gate; shift 4
  SCANS=(); QUEUE_NOW=""
  for kv in "$@"; do
    case $kv in
      slot=*) SCANS=("${kv#slot=}") ;;
      missed=*) missed=${kv#missed=} ;;
      nofault=*) nofault=${kv#nofault=} ;;
      then=*) then=${kv#then=} ;;
      wide=ended) ended=1 ;;
      queue=*) QUEUE_NOW=${kv#queue=} ;;
      *) echo "bad gate field: $kv" >&2; exit 2 ;;
    esac
  done
  : >"$out"
  [[ $r_gear == - ]] || echo "T 1201:D938 $r_gear" >>"$out"
  [[ $speed == - ]] || echo "T 1631:D003 $speed" >>"$out"
  [[ $cur == - ]] || echo "T 1635:4802 $cur" >>"$out"
  [[ $pos == - ]] || echo "T 1011:FD50 $pos" >>"$out"
  gate_read "$out" && parked=1
  gate_update "$parked"
  if mob_over "$parked"; then rm -f "$MOB_OK"; log "1301 drive reads end"; MOB_N=0; fi
  if mobw_over "$parked"; then rm -f "$MOBW_OK"; log "1301 slow reads end"; MOBW_N=0; fi
  next_step "$parked"
  case $STEP in
    queue) log "queue $QUEUE_NOW" ;;
    faults)
      log "$STEP ${#FAULTS_LEFT[@]}"
      local none; IFS=, read -ra none <<<"$nofault"
      [[ $nofault == stop ]] || faults_tried "${none[@]}" ;;
    tyres-parked)
      TYRE_P_TRIES=$((TYRE_P_TRIES + 1)); TYRE_P_LAST=$SECONDS; log "$STEP ${TYRE_P_LEFT[*]}"
      IFS=, read -ra TYRE_P_LEFT <<<"$missed"
      ((${#TYRE_P_LEFT[@]})) || echo "$TYRE_P_DAY" >"$TYRE_PARKED_FILE" ;;
    tyres-drive)
      TYRE_TRIES=$((TYRE_TRIES + 1)); log "$STEP ${TYRE_LEFT[*]}"
      IFS=, read -ra TYRE_LEFT <<<"$missed" ;;
    cem-scan) command touch "$CEM_FLAG"; log "$STEP" ;;
    keycard) rm -f "$KEYCARD_FLAG"; log "$STEP" ;;
    scan) log "$STEP $SCAN_SLOT" ;;
    drive)
      if mob_due; then MOB_LAST=$SECONDS; MOB_N=$((MOB_N + 1)); log "1301 drive read"; fi
      [[ $then == parked ]] && return
      if [[ -n $then ]]; then IFS=: read -r LAST_SPEED LAST_GPS late <<<"$then"; SECONDS=$((SECONDS + late)); fi
      ((ended)) && rm -f "$MOBW_OK"
      choose_suite; mobw_cap; tyre_cap; log "watch $SUITE_NAME $SUITE_LEN" ;;
    *) log "$STEP" ;;
  esac
}
runner_start
while read -ra L; do
  ((${#L[@]})) || continue
  case ${L[0]} in
    set)
      case ${L[1]} in
        HOME_LL | DEST_LL | TYRE_AFTER | ARRIVE_M | MOBW_N) printf -v "${L[1]}" '%s' "${L[*]:2}" ;;
        ROT_FAST | ROT_MID | TYRE_MODS | GATED)
          declare -n list=${L[1]}
          # shellcheck disable=SC2034  # a name reference: it sets the list named
          list=("${L[@]:2}")
          unset -n list ;;
        *) echo "cannot set ${L[1]}" >&2; exit 2 ;;
      esac ;;
    start) NOW=${L[1]}; runner_start ;;
    flag)
      declare -A F=([mob]=$MOB_OK [mobw]=$MOBW_OK [cem]=$CEM_FLAG [keycard]=$KEYCARD_FLAG)
      if [[ ${L[2]} == on ]]; then command touch "${F[${L[1]}]}"; else rm -f "${F[${L[1]}]}"; if [[ ${L[1]} == mob ]]; then MOB_N=0; fi; fi ;;
    faults) FAULT_MODS=("${L[@]:1}"); FAULTS_FILE=$TMP/faults ;;
    moved) command touch -d "@${L[1]}" "$MOVED_FILE" ;;
    tyres-parked-done) echo "${L[1]}" >"$TYRE_PARKED_FILE" ;;
    gate) NOW=${L[1]}; SECONDS=$((NOW - T0)); gate "${L[@]:2}" ;;
    *) echo "bad line: ${L[*]}" >&2; exit 2 ;;
  esac
done
