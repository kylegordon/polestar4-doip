#!/bin/bash
# What the unattended runner does at each gate: scan, charge watch, tyre snapshot or which drive suite, and for how long.
# Functions only; the runner (local/unattended/run.sh, not in git) sources this file, so tool/tests/test_suite_choice.py
# tests the code that runs in the car. Nothing here talks to the car or holds a position.
# The runner sets, before calling: HOME_LL and DEST_LL ("lat lon"), ROT_FAST, ROT_MID, DRIVE_REQUIRED, GATED, SCANS, TYRE_MODS
# and the flag files MOVED_FILE, TYRE_PARKED_FILE, CEM_FLAG, KEYCARD_FLAG, MOB_OK, MOBW_OK; and a log function. A runner that reads
# fault codes also sets FAULT_MODS and FAULTS_FILE. A runner with a job queue defines queue_due. A runner whose rotation goes on from one
# drive to the next sets ROT_FILE (see pick_suite), and may set ROT_HEAD, ROT_HOME, ROT_SLOW and SUITE_LENS.
# shellcheck disable=SC2034  # the runner reads the variables set here

ARRIVE_M=${ARRIVE_M:-1500}  # arrival zone radius round DEST_LL
HOME_M=${HOME_M:-1000}      # fast-suite zone round HOME_LL
MIN_SUITE=${MIN_SUITE:-60}  # shortest suite a zone cut leaves
MAX_FAILS=${MAX_FAILS:-3}   # failed attempts per scan slot before it waits for a later retry round
TYRE_KMH=${TYRE_KMH:-35}; TYRE_AFTER=${TYRE_AFTER:-180}; TYRE_COLD=${TYRE_COLD:-10800}; TYRE_RETRY=${TYRE_RETRY:-600}
declare -gA DONE=() FAILS=() SUSPECTS=()  # -g: also when sourced inside a function
LAST_GPS="" LAST_SPEED="" CHARGING=0 CHARGE_TURN=0
LAST_PARKED_ROT=1 DEPARTING=0 ROT_N=0 PREV_MD=0 PREV_MH=0
MOB_N=0 MOB_LAST=-999 MOBW_N=0

# --- readings --------------------------------------------------------------------------------------
# gate_read FILE: take the gate watch's output (time, DID, reply: bytes, NACK, NRC or "no response"; the last reply counts). Returns 0 when
# the gear is P (1201:D938 = 00) and the speed is 0 (1631:D003 = 0000); anything unreadable is not parked. Sets LAST_GPS, LAST_SPEED,
# GATE_CUR, GATE_PLUG and CHARGING. The watch shows the position as [private] on its output, so it is taken from the watch's log, which the
# "connected: ... -> LOG" line names (/w is the repo in the container; the runner works in the repo).
gate_read() {
  local gear="" did reply rest log=""
  LAST_SPEED="" GATE_CUR="" GATE_PLUG="" LAST_GPS=""
  while read -r _ did reply rest; do
    case $did in
      connected:) log=${rest##*-> } ;;
      1201:D938) gear=$reply ;;
      1631:D003) LAST_SPEED=$reply ;;
      1635:4802) GATE_CUR=$reply ;;
      1650:EE24) GATE_PLUG=$reply ;;
      1011:FD50) LAST_GPS=$reply ;;
    esac
  done <"$1"
  if [[ $LAST_GPS == "[private]" ]]; then
    [[ -e $log ]] || log=${log#/w/}
    LAST_GPS=$(grep -E ' 1011:FD50 ' "$log" 2>/dev/null | tail -n 1 | grep -oE '(FD50|->) [0-9a-f]{16,}' | tail -n 1 | grep -oE '[0-9a-f]{16,}$')
    [[ -n $LAST_GPS ]] || echo "gate: the position was read but is not in the watch log '$log'" >&2
  fi
  # Charging: pack current below -5 A (0x4000 = 0 A, 0.1 A per count, negative = into the pack). A cold, near-empty pack on a 4.4 kW
  # wallbox takes only about -10 A. The charge port status is no use: it reads the same when plugged in and not authorised.
  CHARGING=0
  [[ $GATE_CUR =~ ^[0-9a-f]{4}$ ]] && (( 16#$GATE_CUR < 16#4000 - 50 )) && CHARGING=1
  [[ $gear == 00 && $LAST_SPEED == 0000 ]]
}
have_gps() { [[ ${LAST_GPS:-} =~ ^[0-9a-f]{16} ]]; }
have_speed() { [[ ${LAST_SPEED:-} =~ ^[0-9a-f]{4}$ ]]; }
speed_kmh() { if have_speed; then echo $(( 16#$LAST_SPEED * 140625 / 10000000 )); else echo 0; fi; }
m_from() {  # m_from "lat lon" -> metres from LAST_GPS (FD50: lon, lat as s32 BE milliarcseconds), or 9999000 with no fix
  have_gps || { echo 9999000; return; }
  # Hex to signed in bash: the in-car laptop's awk is mawk, which has no strtonum.
  local lon=$((16#${LAST_GPS:0:8})) lat=$((16#${LAST_GPS:8:8})) m
  ((lon >= 2147483648)) && lon=$((lon - 4294967296))
  ((lat >= 2147483648)) && lat=$((lat - 4294967296))
  m=$(awk -v lon="$lon" -v lat="$lat" -v ll="$1" 'BEGIN{split(ll,a," "); lon/=3600000; lat/=3600000;
      d2r=3.14159265/180; x=(lon-a[2])*d2r*cos((lat+a[1])/2*d2r); y=(lat-a[1])*d2r; printf "%d\n", sqrt(x*x+y*y)*6371000}')
  if [[ $m =~ ^[0-9]+$ ]]; then echo "$m"; else echo 9999000; fi  # an awk failure must not read as 0 m (that would pick arrival)
}

# --- scans: only in P ------------------------------------------------------------------------------
is_gated() { local g; for g in "${GATED[@]}"; do [[ ${1%%:*} == "$g" ]] && return 0; done; return 1; }
# next_scan PARKED: the first scan slot still to do; gated slots only when PARKED is 1, and then first, since they cannot run
# while driving.
next_scan() {
  local s pass
  for pass in gated any; do
    [[ $pass == gated && $1 != 1 ]] && continue
    for s in "${SCANS[@]}"; do
      [[ -z ${DONE[$s]:-} && -z ${SUSPECTS[$s]:-} && ${FAILS[$s]:-0} -lt $MAX_FAILS ]] || continue
      if is_gated "$s"; then
        [[ $pass == gated ]] || continue
      else
        [[ $pass == any ]] || continue
      fi
      echo "$s"; return
    done
  done
}

# --- drive suite -----------------------------------------------------------------------------------
# The position is read only at the gate between suites, so a suite heading for a zone is cut short to end about where the car reaches
# the zone edge (straight-line distance / current speed: roads are longer, so it ends early), but never below MIN_SUITE. Only when closing in: 200 m
# or more nearer than at the previous gate (a car leaving home is near the zone but heading away).
zone_cap() {  # zone_cap METRES_TO_CENTRE RADIUS KMH: seconds until the car reaches the zone edge at this speed (99999 = not soon)
  local d=$(( $1 - $2 )) v=$3
  ((d > 0 && v >= 10)) || { echo 99999; return; }
  local t=$(( d * 36 / (v * 10) ))
  ((t < MIN_SUITE)) && t=$MIN_SUITE
  echo "$t"
}
# Which suite of a list is next. Without ROT_FILE: the next slot, and every drive starts at the first (a drive reaches two or three slots,
# so the later ones never ran). With it: the first ROT_HEAD slots of ROT_FAST or ROT_MID on every drive, then the suite not run for the
# longest time, never run first, in the list's order where that is equal. ROT_HOME and ROT_SLOW each keep their own turns ("home.", "slow."):
# a suite read in the driveway has still to come at speed. SUITE_AT holds the turn at which each last ran, a count and not a time (the
# laptop's clock can be wrong); ROT_FILE keeps it over a restart.
declare -gA SUITE_AT=()
declare -gA SUITE_LENS=([doors]=120)  # seconds, for suites that need less than their place's usual length
ROT_HEAD=${ROT_HEAD:-1}
SUITE_KEY=""
rotation_load() {
  local name at bad=0
  SUITE_AT=()
  [[ -n ${ROT_FILE:-} && -e $ROT_FILE ]] || return 0
  [[ -f $ROT_FILE && -r $ROT_FILE ]] || { log "rotation: cannot read $ROT_FILE; it starts again"; return 0; }
  while read -r name at || [[ -n $name ]]; do
    if [[ $name =~ ^[a-z0-9.]+$ && $at =~ ^[1-9][0-9]{0,14}$ ]]; then SUITE_AT[$name]=$at; else bad=$((bad + 1)); fi
  done <"$ROT_FILE"
  ((bad == 0 && ${#SUITE_AT[@]})) || log "rotation: ${#SUITE_AT[@]} suites remembered, $bad lines not understood"
  return 0
}
rotation_ran() {  # rotation_ran SECONDS, after the watch: it has had its turn if it ran for two minutes or for half its length
  [[ -n ${ROT_FILE:-} && -n $SUITE_KEY ]] && (($1 >= 120 || $1 * 2 >= SUITE_FULL)) || return 0
  local s last=0
  for s in "${SUITE_AT[@]}"; do ((s > last)) && last=$s; done
  SUITE_AT[$SUITE_KEY]=$((last + 1)); log "rotation: $SUITE_KEY had its turn"  # scripts/suite-replay.py takes the turns from these
  if ! { for s in "${!SUITE_AT[@]}"; do echo "$s ${SUITE_AT[$s]}"; done >"$ROT_FILE.tmp" && mv -T "$ROT_FILE.tmp" "$ROT_FILE"; }; then log "cannot write $ROT_FILE"; fi
}
longest_ago() {  # longest_ago PREFIX SUITE...: sets SUITE_NAME and SUITE_KEY
  local s pre=$1 best=""; shift
  for s in "$@"; do [[ -z $best || ${SUITE_AT[$pre$s]:-0} -lt $best ]] && { best=${SUITE_AT[$pre$s]:-0}; SUITE_NAME=$s; SUITE_KEY=$pre$s; }; done
}
pick_suite() {  # pick_suite SUITE...: sets SUITE_NAME and SUITE_KEY from a speed band's list
  if [[ -z ${ROT_FILE:-} ]]; then SUITE_NAME=${*:$((ROT_N % $# + 1)):1}
  elif ((ROT_N < ROT_HEAD && ROT_N < $#)); then SUITE_NAME=${*:$((ROT_N + 1)):1}
  else longest_ago "" "$@"; fi
  SUITE_KEY=$SUITE_NAME
  ROT_N=$((ROT_N + 1))
}
choose_suite() {  # sets SUITE_NAME, SUITE_LEN and SUITE_FULL (the length before any cut)
  local kmh md mh cap why=""
  kmh=$(speed_kmh); md=$(m_from "$DEST_LL"); mh=$(m_from "$HOME_LL")
  # Arrival only on the way in; a drive that starts near the destination (DEPARTING) goes straight to the rotation, first the probe
  # whatever the speed (car park speed would pick surround and miss the first pulls).
  # (With a rotation that goes on, its next suite takes the probe's place.)
  if (( DEPARTING == 1 && ROT_N == 0 )); then
    if [[ -n ${ROT_FILE:-} ]]; then pick_suite "${ROT_MID[@]}"; SUITE_LEN=300
    else SUITE_NAME=probe; SUITE_LEN=600; ROT_N=1; fi  # 10 min: covers the first main road
  elif (( DEPARTING != 1 && md < ARRIVE_M )); then SUITE_NAME=arrival; SUITE_KEY=""; SUITE_LEN=300
  elif (( mh < HOME_M )); then longest_ago home. "${ROT_HOME[@]:-fast}"; SUITE_LEN=90      # driveway turns: wheel corners (short: leaving is seen sooner)
  elif (( kmh < 25 )); then longest_ago slow. "${ROT_SLOW[@]:-surround}"; SUITE_LEN=180    # towns, junctions, car parks
  elif (( kmh >= 70 )); then pick_suite "${ROT_FAST[@]}"; SUITE_LEN=300
  else pick_suite "${ROT_MID[@]}"; SUITE_LEN=300; fi
  cap=${SUITE_LENS[$SUITE_NAME]:-$SUITE_LEN}; ((cap < SUITE_LEN)) && SUITE_LEN=$cap
  SUITE_FULL=$SUITE_LEN
  if [[ $SUITE_NAME != arrival && $SUITE_NAME != fast ]] && (( mh >= HOME_M )); then
    if (( DEPARTING != 1 && md < PREV_MD - 200 )); then
      cap=$(zone_cap "$md" "$ARRIVE_M" "$kmh"); ((cap < SUITE_LEN)) && { SUITE_LEN=$cap; why=" (cut: nearing the destination)"; }
    fi
    if (( mh < PREV_MH - 200 )); then
      cap=$(zone_cap "$mh" "$HOME_M" "$kmh"); ((cap < SUITE_LEN)) && { SUITE_LEN=$cap; why=" (cut: nearing home)"; }
    fi
  fi
  have_gps && { PREV_MD=$md; PREV_MH=$mh; }  # no fix this time: keep the old ones (a missing fix is not a move)
  log "suite choice: ${SUITE_NAME} for ${SUITE_LEN}s (speed ${kmh} km/h)${why}"
}
# drive_plan: choose_suite at 40 and 90 km/h away from both zones; returns 1 when a DRIVE_REQUIRED suite is not reached in one rotation,
# or when a zone is not "lat lon" (every distance would be wrong). It names the zone, never its position.
drive_plan() {
  local saved_gps=$LAST_GPS saved_speed=$LAST_SPEED saved_n=$ROT_N out="" bad=0 kmh i req slots seen s
  local -A saved_at=(); for s in "${!SUITE_AT[@]}"; do saved_at[$s]=${SUITE_AT[$s]}; done
  LAST_GPS=""
  for kmh in 40 90; do
    printf -v LAST_SPEED '%04x' $(( (kmh * 10000000 + 140624) / 140625 ))
    ROT_N=0; SUITE_AT=(); seen=(); slots=${#ROT_MID[@]}
    ((kmh >= 70)) && slots=${#ROT_FAST[@]}
    for ((i = 0; i < slots; i++)); do choose_suite >/dev/null 2>&1; seen+=("$SUITE_NAME"); SUITE_AT[$SUITE_KEY]=$((i + 1)); done
    out+="${kmh} km/h: ${seen[*]}; "
    for req in "${DRIVE_REQUIRED[@]}"; do [[ " ${seen[*]} " == *" $req "* ]] || { out+="MISSING $req at ${kmh} km/h; "; bad=1; }; done
  done
  for req in HOME_LL DEST_LL; do
    [[ ${!req:-} =~ ^-?[0-9]+(\.[0-9]+)?\ -?[0-9]+(\.[0-9]+)?$ ]] || { out+="BAD POSITION in $req; "; bad=1; }
  done
  LAST_GPS=$saved_gps; LAST_SPEED=$saved_speed; ROT_N=$saved_n
  SUITE_AT=(); for s in "${!saved_at[@]}"; do SUITE_AT[$s]=${saved_at[$s]}; done
  if [[ -n ${ROT_FILE:-} ]]; then  # scripts/suite-replay.py reads this part back
    out+="goes on after the first ${ROT_HEAD}; home: ${ROT_HOME[*]:-fast}; below 25 km/h: ${ROT_SLOW[*]:-surround}; seconds:"
    for s in $(printf '%s\n' "${!SUITE_LENS[@]}" | sort); do out+=" $s=${SUITE_LENS[$s]}"; done
    out+="; "
  fi
  echo "drive plan: $out"
  return $bad
}

# --- tyre snapshot timing --------------------------------------------------------------------------
# On a drive: TYRE_AFTER seconds after the first gate at TYRE_KMH or more, while still that fast, up to 3 tries. Parked: once a day, cold.
tyre_reset() { TYRE_T0=""; TYRE_LEFT=("${TYRE_MODS[@]}"); TYRE_TRIES=0; TYRE_CUTS=0; TYRE_MOVED=0; }
TYRE_P_DAY="" TYRE_P_LEFT=() TYRE_P_TRIES=0 TYRE_P_LAST=0
moved_age() { echo $(( $(date +%s) - $(stat -c %Y "$MOVED_FILE" 2>/dev/null || echo 0) )); }  # seconds since a gate last saw the car moving
tyre_open() { ((${#TYRE_LEFT[@]} && TYRE_TRIES < 3)); }
tyre_due() {  # moving gate: note the first fast gate; 0 when the snapshot should run now
  tyre_open && (( $(speed_kmh) >= TYRE_KMH )) || return 1
  [[ -n $TYRE_T0 ]] || { TYRE_T0=$SECONDS; log "tyre snapshot: due in ${TYRE_AFTER}s"; }
  ((SECONDS - TYRE_T0 >= TYRE_AFTER))
}
tyre_cap() {  # shorten the chosen suite so a gate falls when the snapshot is due; at most two 60 s suites after that if the car is slow
  tyre_open && [[ -n $TYRE_T0 && $SUITE_NAME != arrival ]] || return 0
  local left=$((TYRE_T0 + TYRE_AFTER - SECONDS))
  if ((left < 60)); then ((TYRE_CUTS < 2)) || return 0; left=60; fi
  ((left < SUITE_LEN)) || return 0
  ((left == 60)) && TYRE_CUTS=$((TYRE_CUTS + 1))
  SUITE_LEN=$left; log "suite cut to ${left}s: tyre snapshot due"
}
tyre_drive_end() {  # first parked gate after a drive: say so when the drive has no complete snapshot
  ((TYRE_MOVED && ${#TYRE_LEFT[@]})) || return 0
  local why="never read ${TYRE_KMH} km/h or more at a gate"
  [[ -n $TYRE_T0 ]] && why="first fast gate $(( (SECONDS - TYRE_T0) / 60 )) min ago, $TYRE_TRIES tries"
  log "tyre snapshot (drive): not complete so far, missing ${TYRE_LEFT[*]} ($why)"
}
tyre_parked_due() {  # once a day, not within TYRE_COLD seconds of the last gate that saw the car moving; tries TYRE_RETRY apart
  local day; day=$(date +%F)
  [[ $(cat "$TYRE_PARKED_FILE" 2>/dev/null) == "$day" ]] && return 1
  [[ -e $MOVED_FILE ]] || { touch "$MOVED_FILE"; log "tyre snapshot (parked): no record of the last drive; waiting ${TYRE_COLD}s"; return 1; }
  (( $(moved_age) >= TYRE_COLD )) || return 1
  [[ $TYRE_P_DAY == "$day" ]] || { TYRE_P_DAY=$day; TYRE_P_LEFT=("${TYRE_MODS[@]}"); TYRE_P_TRIES=0; }
  ((TYRE_P_TRIES < 3)) && ((TYRE_P_TRIES == 0 || SECONDS - TYRE_P_LAST >= TYRE_RETRY))
}

# --- fault code timing ------------------------------------------------------------------------------
# At the first gate in Park after each drive and once a day. FAULTS_FILE holds the day and the last moving gate that the last complete
# read answered for, so a restart neither repeats nor loses one. Modules that did not answer are asked again TYRE_RETRY apart, 3 tries in all.
FAULTS_FOR="" FAULTS_LEFT=() FAULTS_TRIES=0 FAULTS_LAST=0
faults_due() {
  [[ -n ${FAULTS_FILE:-} ]] || return 1  # a runner without the step
  local now; now="$(date +%F) $(stat -c %Y "$MOVED_FILE" 2>/dev/null || echo 0)"
  [[ $(cat "$FAULTS_FILE" 2>/dev/null) == "$now" ]] && return 1
  [[ $FAULTS_FOR == "$now" ]] || { FAULTS_FOR=$now; FAULTS_LEFT=("${FAULT_MODS[@]}"); FAULTS_TRIES=0; }
  ((FAULTS_TRIES < 3 && ${#FAULTS_LEFT[@]})) && ((FAULTS_TRIES == 0 || SECONDS - FAULTS_LAST >= TYRE_RETRY))
}
faults_tried() {  # faults_tried [MODULE...]: one try is over; the modules that did not answer
  FAULTS_TRIES=$((FAULTS_TRIES + 1)); FAULTS_LAST=$SECONDS; FAULTS_LEFT=("$@")
  if (($# == 0)); then echo "$FAULTS_FOR" >"$FAULTS_FILE" || log "fault codes: cannot write $FAULTS_FILE"
  elif ((FAULTS_TRIES >= 3)); then log "fault codes: giving up on $* until the next drive or day"; fi
}

# --- 1301 (driver assistance computer): slow reads only, never a watch --------------------------------
suites_ok() {  # suites_ok SPEC...: 1301 is in no watch suite (EE13 and EE14 knock it off the network)
  local s; for s in "$@"; do [[ ${s%%:*} == 1301 ]] && { echo "refusing: 1301 in a suite" >&2; return 1; }; done; return 0
}
slow_reads_ok() {  # slow_reads_ok DID...: the slow 1301 list holds neither EE13 nor EE14
  local d; for d in "$@"; do d=${d##*:}; [[ ${d^^} == *EE1[34]* ]] && { echo "refusing: 1301 $d in the slow reads" >&2; return 1; }; done; return 0
}
mob_due() { [[ -e $MOB_OK ]] && ((SECONDS - MOB_LAST >= 30)); }  # one pass of four DIDs, at least 30 s apart, while its flag exists
mob_over() { (($1 && MOB_N >= 5)); }                              # mob_over PARKED: the first parked gate after 5 or more passes ends it
mobw_on() { [[ -e $MOBW_OK ]]; }
mobw_over() { (($1 && MOBW_N >= 3)); }                            # the same after 3 full passes of the wide list
mobw_cap() { mobw_on && ((SUITE_LEN > 120)) && SUITE_LEN=120; return 0; }  # watches between wide passes stay short
# Stop rule of the wide list (owner 2026-12-27, scan ladder rung D): one missed answer no longer ends it. The four DIDs that
# were not all answered are asked again once; the same four incomplete twice running ends the reads for good. (Parked, 1301
# leaves about one read in 18 unanswered when it is read back to back.)
MOBW_MISS=""
mobw_missed() {  # mobw_missed "DID DID DID DID": 0 = ask these four again, 1 = the same four twice running: end
  [[ -n ${1:-} ]] || return 0  # no DIDs named: nothing to compare, and nothing remembered
  if [[ $MOBW_MISS == "$1" ]]; then MOBW_MISS=""; return 1; fi
  MOBW_MISS=$1; return 0
}
mobw_answered() { MOBW_MISS=""; }  # a complete four, or the reads ended: the next miss is a first one again

# --- job queue ---------------------------------------------------------------------------------------
# A runner with a job queue defines queue_due PARKED: 0 when the queue has a unit of work for this gate (a snapshot pass while moving,
# the fault code reads before and after it). The runner does the unit and reads the gate again. It comes before every other step:
# the reads after a pass belong to the first gate in Park, and a pass while moving takes seconds. The queue bounds how often
# it says yes; a runner without one has no such step.
queue_step() { declare -F queue_due >/dev/null && queue_due "$1"; }

# --- each gate -------------------------------------------------------------------------------------
# gate_update PARKED: starts and ends of drives, before next_step.
# DEPARTING = this drive began within ARRIVE_M of DEST_LL after a stop in P of 20 min or more (a short stop in P on the way in does not
# count). -1 = not decided yet: decided at the first gate in the drive's first 10 min that read both speed and position (an unreadable
# gate counts as "not parked", so it must not decide anything); after 10 min it is a normal drive.
# PARKED_AT is the start of the stop: kept through gate glitches, cleared only by a gate that read a non-zero speed.
gate_update() {
  local parked=$1
  if ((parked && parked != LAST_PARKED_ROT)); then : "${PARKED_AT:=$SECONDS}"; tyre_drive_end; fi
  if ((!parked && parked != LAST_PARKED_ROT)); then ROT_N=0; DEPARTING=-1; PREV_MD=0; PREV_MH=0; DRIVE_T0=$SECONDS; fi
  if ((!parked && DEPARTING == -1)); then
    if ((SECONDS - ${DRIVE_T0:-0} > 600)); then DEPARTING=0
    elif have_gps && have_speed; then
      DEPARTING=0
      if (( $(m_from "$DEST_LL") < ARRIVE_M && SECONDS - ${PARKED_AT:--100000} >= 1200 )); then DEPARTING=1; log "drive starts near the destination: arrival suite skipped"; fi
    fi
  fi
  if ((!parked)) && have_speed && [[ $LAST_SPEED != 0000 ]]; then
    # New drive for the tyre snapshot: 30 min since a gate last saw the car moving (a suite is up to 10 min). Not from PARKED_AT:
    # when the gateway goes before a parked gate, that is the next wake-up.
    if (( $(moved_age) >= 1800 )); then
      ((LAST_PARKED_ROT == 0)) && tyre_drive_end
      tyre_reset
    fi
    unset PARKED_AT; touch "$MOVED_FILE"; TYRE_MOVED=1
  fi
  LAST_PARKED_ROT=$parked
}
# next_step PARKED: sets STEP to what the runner does before it reads the gate again:
#   queue, faults, tyres-parked, charge, keycard, scan (SCAN_SLOT), idle; moving: queue, cem-scan (once ever, by its flag), tyres-drive, or
#   drive (1301 slow reads if on, then choose_suite). No scan while moving, cem-scan apart. While charging, the charge watch and one scan
#   slot take turns.
next_step() {
  SCAN_SLOT=""
  if queue_step "$1"; then STEP=queue; return; fi
  if (($1)); then
    if faults_due; then STEP=faults; return; fi  # early: the driver may lock the car within a minute, and then it sleeps
    if tyre_parked_due; then STEP=tyres-parked; return; fi
    if ((CHARGING && CHARGE_TURN == 0)); then STEP=charge; CHARGE_TURN=1; return; fi
    CHARGE_TURN=0
    if [[ -e $KEYCARD_FLAG ]]; then STEP=keycard; return; fi
    SCAN_SLOT=$(next_scan 1)
    if [[ -n $SCAN_SLOT ]]; then STEP=scan; else STEP=idle; fi
    return
  fi
  CHARGE_TURN=0
  if tyre_due; then
    if [[ -e $CEM_FLAG ]]; then STEP=tyres-drive; else STEP=cem-scan; fi
  else STEP=drive; fi
}
