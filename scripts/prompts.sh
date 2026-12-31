#!/bin/bash
# Speak a list of test steps ("Fasten the driver's belt." ... "Now.") and write the time of each "now" next to the recording.
# Parked car only. Never talks to the car and never starts, stops or waits for a recording.
#   prompts.sh check FILE.steps     what would be said, and how long it takes (no sound)
#   prompts.sh run FILE.steps [N] [WATCH]   speak the steps, from step N; WATCH = name of the running watch, for "expect" steps
#   prompts.sh ready | pause | resume | repeat | skip | goto N | wrong [N] | stop     to a running list
# pause, repeat, skip and goto cut the step under way; resume says that step again from the start. Give wrong its step number when
# the news comes late: without one it means the last step that got a "now". Orders still work for 10 min after the last step.
# ready = "done, go on now": it ends the wait or hold under way.
# A step line is: text | part | part ...
#   pause S      silence before "Now." (2)             hold S     longest time from "Now." to the next step
#   wait S       moving about: no "Now."               ready      wait for the order "ready", no "Now.", no time limit
#   release      say "Release." when the hold ends, or is cut     gap S      silence after that
#   settle S     wait after a change is seen (0: the next line follows at once)
#   expect KEY[=VALUE][,KEY...]   go on as soon as the watch log shows this change; hold or wait is then only the fallback, and when
#                it runs out "No change seen." is said and marked. KEY as in the log (1A01:4218), VALUE may use * and ?. A VALUE counts
#                when the reading changes into it: from one wanted value of the KEY to another is not the step. Without a
#                value any change counts, but only after "Now." and not on a key the watch has muted as noisy. Read errors never
#                count. A list with expect needs a watch that writes at least once a minute. A watch from 2026-12-27 on writes a
#                line after every pass, so it does while it gets answers (a minute of passes with no read answered counts as
#                silence); an older one only when a value changes (put a busy reading in it). If the watch loses the car the step
#                is marked "do not count" and the list pauses (in such a list, a step with a "now" and no expect, and the settle time, too).
# The next step then follows the reading, so a missed change shows as "no change seen", never as a normal step.
# Marks: "now" and "release" go to runs/<day>/marks.jsonl and local/session-log.md, everything to local/prompts/steps.log.
# A step whose sound failed gets no "now" mark, and the list pauses. Cut, unheard and wrong steps are marked as such.
# Step lists: scripts/prompts/*.steps. Recordings: local/prompts/wav, made by scripts/prompts-render.sh.
# P4_PROMPT_PLAYER: play command, the file is added last (scripts/prompts/car-player.sh plays through the car over Bluetooth).
# P4_PROMPT_ROOT and P4_PROMPT_WAV: repository and recordings folder (tests).
set -u
LC_ALL=C
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT=${P4_PROMPT_ROOT:-$(cd "$HERE/.." && pwd)}
WAV=${P4_PROMPT_WAV:-$ROOT/local/prompts/wav} CMD=$ROOT/local/prompts/cmd LOG=$ROOT/local/prompts/steps.log
LOCK=$ROOT/local/announce/announce.lock      # shared with scripts/announce.sh: one voice at a time
read -ra PLAYER <<<"${P4_PROMPT_PLAYER:-aplay -q -D plughw:CARD=PCH}"

die() { echo "prompts: $*" >&2; exit 1; }
now_ms() { local t=$EPOCHREALTIME; echo $((${t/./} / 1000)); }
# The milliseconds are put in here: the date of Ubuntu 26.04 reads .009 as .9 and prints 009 as 9.
stamp() { local f; f=${2//%3N/$(printf %03d $(($1 % 1000)))}; date -d "@$(($1 / 1000))" "+$f"; }
note() { local l; l="$(stamp "$(now_ms)" '%F %T.%3N') $*"; echo "$l" >>"$LOG"; echo "$l" 2>/dev/null || :; }
slug() { local s=${1,,}; s=${s//[^a-z0-9]/-}; while [[ $s == *--* ]]; do s=${s//--/-}; done; s=${s#-}; printf %s "${s%-}"; }
ms() { [[ $1 =~ ^([0-9]{1,3})(\.([0-9]))?$ ]] || die "not a number of seconds: $1"; echo $((10#${BASH_REMATCH[1]} * 1000 + ${BASH_REMATCH[3]:-0} * 100)); }

REPAIR='{"_p4_repaired": true}'   # REPAIR_MARKER in tool/p4doip/store.py
mark() {  # mark TIME_MS TEXT
  local day; day=$(stamp "$1" %F)
  local f=$ROOT/runs/$day/marks.jsonl
  mkdir -p "$ROOT/runs/$day"
  [[ ! -s $f || -z $(tail -c 1 "$f") ]] || printf '\n%s\n' "$REPAIR" >>"$f"
  if printf '{"t": "%s", "mark": "%s"}\n' "$(stamp "$1" %FT%T.%3N%:z)" "$2" >>"$f" &&
     printf -- '- %s %s\n' "$(stamp "$1" %T.%3N)" "$2" >>"$ROOT/local/session-log.md"; then note "mark $(stamp "$1" %T.%3N) $2"
  else note "MARK NOT SAVED $(stamp "$1" %FT%T.%3N%:z) $2"; return 1; fi
}

EXPECTED='[0-9A-F]{4}:[0-9A-F]{4}(=[0-9a-f*?]+)?'
SAY=() PAUSE=() HOLD=() GAP=() REL=() WAIT=() ROUND=() EXPECT=() SETTLE=() READY=()
add() {  # add LINE ROUND
  local f parts text p=2000 h='' g=0 r=0 w='' e='' s=0 y=0
  IFS='|' read -ra parts <<<"$1"
  text=$(xargs -d '\n' <<<"${parts[0]}" | sed 's/^ *//; s/ *$//')
  [[ -n $text && $text != *[\"\\]* ]] || die "bad line: $1"
  for f in "${parts[@]:1}"; do
    read -ra f <<<"$f"
    case "${f[0]:-}" in
      pause) p=$(ms "${f[1]:-}") || exit 1 ;; hold) h=$(ms "${f[1]:-}") || exit 1 ;; gap) g=$(ms "${f[1]:-}") || exit 1 ;;
      wait) w=$(ms "${f[1]:-}") || exit 1 ;; release) r=1 ;; ready) y=1 ;; settle) s=$(ms "${f[1]:-}") || exit 1 ;;
      expect) e=${f[1]:-}; [[ $e =~ ^$EXPECTED(,$EXPECTED)*$ ]] || die "bad expect '$e' in: $1" ;; *) die "unknown part '${f[*]}' in: $1" ;;
    esac
  done
  [[ -n $h || -n $w ]] || ((y)) || die "needs hold, wait or ready: $1"
  [[ -z $h && -z $w ]] || ((!y)) || die "ready has no time limit, leave out hold or wait: $1"
  [[ -z $h || -z $w ]] || die "hold and wait together: $1"
  SAY+=("$text") PAUSE+=("$p") HOLD+=("$h") GAP+=("$g") REL+=("$r") WAIT+=("$w") ROUND+=("$2") EXPECT+=("$e") SETTLE+=("$s") READY+=("$y")
}
load() {
  local line n=0 i l block=()
  [[ -r $1 ]] || die "cannot read $1"
  while IFS= read -r line || [[ -n $line ]]; do
    line=${line#"${line%%[![:space:]]*}"}; line=${line%"${line##*[![:space:]]}"}
    [[ -z $line || $line == \#* ]] && continue
    if [[ $line =~ ^repeat\ +([1-9])$ ]]; then ((n)) && die "repeat inside repeat"; n=${BASH_REMATCH[1]}; block=()
    elif [[ $line == end ]]; then
      ((n)) || die "end without repeat"
      for ((i = 1; i <= n; i++)); do for l in "${block[@]}"; do add "$l" "$i"; done; done
      n=0
    elif ((n)); then block+=("$line"); else add "$line" 0; fi
  done <"$1"
  ((n)) && die "repeat without end"
  ((${#SAY[@]})) || die "no steps in $1"
  for l in "${SAY[@]}" Now. Release. "No change seen."; do [[ -s $WAV/$(slug "$l").wav ]] || die "no recording for: $l"; done
}
name() { local r=${ROUND[$1]}; printf 'step %d%s: %s' $(($1 + 1)) "$( ((r)) && echo " round $r")" "${SAY[$1]%.}"; }
wav_ms() { echo $((($(stat -c %s "$WAV/$(slug "$1").wav") - 44) * 1000 / 44100)); }   # 22050 Hz, 16 bit, mono

heard() {  # is the built-in sound on? A muted card plays without any error.
  [[ -n ${P4_PROMPT_PLAYER:-} ]] && return 0
  local c out
  for c in Master Speaker; do
    out=$(amixer -c PCH sget $c 2>/dev/null)
    if [[ $out != *'[on]'* || ! $out =~ \[([0-9]+)%\] ]] || ((BASH_REMATCH[1] < 30)); then
      note "sound is off or under 30 % ($c)"; return 1
    fi
  done
}
play() {  # play LINE: T0 = start, T1 = end, CUTOFF = 1 when the time limit ended it, so part of it may have been heard
  local err rc
  CUTOFF=0
  heard || return 1
  T0=$(now_ms)
  err=$(P4_PLAYER_SECS=11 timeout -k 1 12 "${PLAYER[@]}" "$WAV/$(slug "$1").wav" 2>&1 9>&- </dev/null); rc=$? CUTOFF=$((rc == 124))
  T1=$(now_ms)
  # A player that fell back to another speaker says the line late: then count back from its end.
  ((rc == 0 && T1 - T0 > $(wav_ms "$1") + 1500)) && { note "sound started late: took $((T1 - T0)) ms: $1"; T0=$((T1 - $(wav_ms "$1"))); }
  ((rc == 0)) || { note "sound failed, exit $rc: $1 ${err:0:200}"; return 1; }
  [[ -z $err ]] || note "player: ${err:0:200}"
}

NEXT=0 PAUSED=0 LAST=-1 CUR=0 HOLDING=0 NOWED=0 GO=0
valid() { [[ $1 =~ ^[1-9][0-9]{0,2}$ ]] && (($1 <= ${#SAY[@]})); }
orders() {  # take every waiting order; returns 1 when the step under way must be cut
  local c a cut=0 list n=$CUR
  [[ -e $CMD ]] || return 0
  exec 7>>"$CMD.lock"; flock 7; list=$(<"$CMD"); rm -f "$CMD"; exec 7>&-
  while read -r c a; do
    note "order: $c $a"
    case "$c" in
      pause) PAUSED=1 cut=1 ;;
      resume) PAUSED=0 ;;
      ready) if ((PAUSED)); then PAUSED=0; else GO=1; fi ;;
      repeat) PAUSED=0 cut=1 ;;
      skip) PAUSED=0 cut=1 n=$((n + 1)) ;;
      goto) if valid "$a"; then PAUSED=0 cut=1 n=$((a - 1)); else note "no such step: $a"; fi ;;
      wrong) [[ -n $a ]] || a=$((LAST + 1))
        if valid "$a"; then mark "$(now_ms)" "prompt $(name $((a - 1))): WENT WRONG, do not count"; else note "no such step: $a"; fi ;;
      stop) note "stopped"; exit 0 ;;
      *) note "unknown order: $c" ;;
    esac
  done <<<"$list"
  ((cut)) && NEXT=$n
  return "$cut"
}
let_go() {  # the person is still holding: say "Release." whatever cut the step. No "release" mark, the step does not count
  ((HELD)) || return 0
  HELD=0
  say_late Release. && { note "release said after a cut step"; return; }
  mark "$(now_ms)" "prompt $(name "$CUR"): release not heard"
}
leave() {  # the mark first: a second signal can end the script while "Release." is said
  ((HOLDING)) && mark "$(now_ms)" "prompt $(name "$CUR"): cut short"
  HOLDING=0; let_go
}
cut_early() { ((ASKED && !NOWED)) && mark "$(now_ms)" "prompt $(name "$CUR"): announced, cut before now"; ASKED=0; }
quit() { leave; cut_early; [[ -z $FOLLOW ]] || { kill "$FOLLOW"; wait "$FOLLOW"; } 2>/dev/null; }
CUTOFF=0 BACK=0 WATCHLOG='' FOLLOW='' PART='' SEEN='' HIT=0 LOST=0 STALE=0 HOLE=0 ASKED=0
HELD=0       # "Now." was said on a step that still owes its "Release."
S=0 DEAD=0   # when the passes with no read answered began (0: the last pass or line had an answer)
STALE_S=${P4_PROMPT_STALE:-60}; [[ $STALE_S =~ ^[1-9][0-9]*$ ]] || STALE_S=60
DEADPASS='^[^ ]+ pass [0-9]+: [0-9.]+s, 0 answered,' UNANSWERED='(-> |^[^ ]+ [^ ]+ )(no response|NACK |NRC )'
at_s() {  # at_s STAMP: S = its time in seconds; now, with a note, when date cannot read it or it is ahead of the clock
  S=$(date -d "$1" +%s 2>/dev/null); [[ $S =~ ^[1-9][0-9]*$ ]] && ((S <= EPOCHSECONDS)) && return
  S=$EPOCHSECONDS; note "cannot read the time $1: taken as now"
}
answered() {  # answered STAMP: the watch has an answer again. A minute or more of passes with none is a hole in this step's readings
  ((DEAD)) || return 0
  at_s "$1"
  ((S - DEAD < STALE_S)) || { HOLE=1; note "no read answered for $((S - DEAD)) s"; }
  DEAD=0
}
wanted() {  # wanted EXPECT KEY VALUE: is VALUE one that EXPECT names for KEY?
  local k e
  IFS=, read -ra e <<<"$1"
  # shellcheck disable=SC2053  # * and ? in the wanted value are meant to match
  for k in "${e[@]}"; do [[ $k == "$2="* && $3 == ${k#*=} ]] && return 0; done
  return 1
}
changes() {  # changes EXPECT [early]: read the new watch lines; 0 when one of them is the expected change
  local line e k v o kind rest key at
  HIT=0
  while :; do
    if IFS= read -r -t 0.02 -u 6 line; then line=$PART$line PART=''; else PART+=$line; break; fi
    read -r at key kind rest <<<"$line"
    # Stamps carry milliseconds since 2026-12-27: dropped here, not every date reads them.
    [[ $at =~ ^([^.]*)\.[0-9]+(.*)$ ]] && at=${BASH_REMATCH[1]}${BASH_REMATCH[2]}
    if [[ $key == pass ]]; then   # the line after each pass (logs since 2026-12-27): no reading. One with an answer shows the watch reads;
      if [[ $rest != *" 0 answered,"* ]]; then answered "$at"; ((STALE)) && LOST=0 STALE=0   # one with none starts a silence, as if nothing were written
      elif ((!DEAD)); then at_s "$at"; DEAD=$S; fi   # timed by the line itself: it may be read long after it was written (a paused list, a step with no expect)
      continue
    fi
    # A reading with a value is an answer. A read that failed in a new way is not, nor is a watch that started again.
    [[ $key =~ ^[0-9A-F]{4}:[0-9A-F]{4}$ && ! $line =~ $UNANSWERED ]] && answered "$at"
    ((STALE && !DEAD)) && LOST=0 STALE=0   # the watch is writing again (not while its passes still get no answer)
    [[ $key != ERROR* ]] || { LOST=1 HOLE=1; note "the watch lost the car: $kind $rest"; }
    if [[ $key == connected: ]]; then   # HOLE stays: this step had a hole in its readings
      at_s "$at"; LOST=0 BACK=$((S + 10))
    fi
    ((HIT)) && continue
    case "$kind" in CHANGE | MUTED | noisy) ;; *) continue ;; esac
    IFS=, read -ra e <<<"$1"
    for k in "${e[@]}"; do
      [[ $key == "${k%%=*}" ]] || continue
      v=${rest#*-> }; v=${v%% *}
      o=${rest#after }; o=${o%% -> *}   # "MUTED after 01 -> 02 (...)"
      [[ $o$v =~ ^[0-9a-f]+$ ]] || { note "not counted (read error): $key ${rest:0:60}"; continue; }
      if [[ $k == *=* ]]; then
        # shellcheck disable=SC2053  # * and ? in the wanted value are meant to match
        [[ $v == ${k#*=} ]] || continue
        ! wanted "$1" "$key" "$o" || { note "not counted (was a wanted value already): $key ${rest:0:60}"; continue; }
      elif [[ $kind != CHANGE || -n ${2:-} ]]; then note "not counted (${2:-$kind}): $key"; continue; fi
      HIT=1 SEEN="$key ${rest%%  *}"
    done
  done
  ((HIT))
}
# Seconds since the watch last wrote, or since its passes stopped getting answers if that is longer.
age() { local a=$((EPOCHSECONDS - $(stat -c %Y "$WATCHLOG" 2>/dev/null || echo 0))); ((DEAD && EPOCHSECONDS - DEAD > a)) && a=$((EPOCHSECONDS - DEAD)); echo "$a"; }
stale() { (($(age) >= STALE_S)); }   # has the watch stopped writing, or reading?
hole() {  # hole STEP: true, and marked, when the readings had a gap in this step; a change seen after it may be older than it looks
  ((HOLE)) || return 1
  HOLDING=0 WHY=lost; mark "$(now_ms)" "prompt $(name "$1"): the watch lost the car, do not count" || :
}
watched() {  # watched STEP: true, and marked, when the watch has stopped or this step's readings had a gap
  stale && { ((LOST)) || STALE=1; LOST=1 HOLE=1; note "$( ((DEAD)) && echo "no read answered in" || echo "nothing written to") $WATCHLOG for a minute"; }
  hole "$1"
}
await() {  # await STEP END_MS|"" : wait for the change, "ready" or the end. WHY = change | ready | timeout. 1 = cut by an order
  WHY='timeout'
  while [[ -z $2 ]] || (($(now_ms) < $2)); do
    orders || return 1
    ((GO && !EARLY)) && { GO=0 WHY=ready; note "ready: $(name "$1")"; break; }
    if [[ -n ${EXPECT[$1]} ]] && { ((EARLY)) || changes "${EXPECT[$1]}"; }; then
      ((EARLY)) && note "changed before now: $(name "$1")"
      EARLY=0 WHY=change; note "change seen: $SEEN"
      hole "$1" && return 2
      until_ms $(($(now_ms) + SETTLE[$1])) || return
      changes "" || :
      ! watched "$1" || return 2   # the settle time is part of the step
      return 0
    fi
    sleep 0.05
  done
  [[ $WHY == ready ]] || orders || return 1
  if [[ -z ${EXPECT[$1]} ]]; then
    ((!HOLDING)) || [[ -z $WATCHLOG ]] || { changes ""; ! watched "$1"; } || return 2
  else
    changes "${EXPECT[$1]}" && { WHY=change; note "change seen: $SEEN"; hole "$1" && return 2; return 0; }
    ! watched "$1" || return 2
    mark "$(now_ms)" "prompt $(name "$1"): $([[ $WHY == ready ]] && echo "ended by ready, ")no change seen$(a=$(age); ((a < 10)) || echo " ($( ((DEAD)) && echo "no read answered" || echo "nothing logged") for the last $a s)")" || return 2
  fi
}
until_ms() { while (($(now_ms) < $1)); do orders || return 1; sleep 0.05; done; orders; }

say_late() { exec 9>>"$LOCK"; flock -w 35 9 && play "$1"; local rc=$?; exec 9>&-; return $rc; }
step() {  # 0 done, 1 cut by an order, 2 not heard
  local i=$1 t EARLY=0 WHY
  GO=0
  [[ -n $WATCHLOG ]] && changes "${EXPECT[$i]}" "before the step" && note "not counted (before the step): $SEEN"
  ((LOST)) && { note "the watch has lost the car"; return 2; }
  # A gap that ended before this step does not spoil it, but what changed in the gap is logged in the first pass after
  # it: let that pass go by (10 s), and drop what it says.
  while ((HOLE)); do
    (($(now_ms) < BACK * 1000)) && note "waiting for the first readings after the gap"
    until_ms $((BACK * 1000)) || return 1   # cut by an order: the gap still counts for the next step
    HOLE=0
    changes "${EXPECT[$i]}" "before the step" && note "not counted (before the step): $SEEN"
    ((LOST)) && { note "the watch has lost the car"; return 2; }
  done
  exec 9>>"$LOCK" || return 2
  flock -w 35 9 || { note "another voice kept the sound"; return 2; }
  note "prompt $(name "$i")"
  play "${SAY[$i]}" || return 2
  if [[ -z ${HOLD[$i]} ]]; then
    exec 9>&-
    await "$i" "${WAIT[$i]:+$((T1 + ${WAIT[$i]:-0}))}" || return
    [[ $WHY == timeout && -n ${EXPECT[$i]} ]] && { say_late "No change seen." || return 2; }
    return 0
  fi
  ASKED=1
  until_ms $((T1 + PAUSE[i])) || return 1
  [[ -n ${EXPECT[$i]} ]] && changes "${EXPECT[$i]}" "before now" && EARLY=1
  play Now. || {
    ((!CUTOFF)) || { NOWED=1 HELD=${REL[i]}; mark "$(now_ms)" "prompt $(name "$i"): now may have been heard, do not count" || :; }
    return 2
  }
  t=$T0 LAST=$i NOWED=1 HOLDING=1 GO=0 HELD=${REL[i]}
  mark "$t" "prompt $(name "$i"): now" || return 2
  ((!EARLY)) || mark "$(now_ms)" "prompt $(name "$i"): changed before now" || return 2
  note "now: played for $((T1 - T0)) ms, recording is $(wav_ms Now.) ms"
  ((REL[i])) || exec 9>&-
  await "$i" $((t + HOLD[i])) || return
  if ((REL[i])); then
    HELD=0
    play Release. || { HOLDING=0; mark "$(now_ms)" "prompt $(name "$i"): release not heard"; return 2; }
    HOLDING=0
    mark "$T0" "prompt $(name "$i"): release" || return 2
    exec 9>&-
  fi
  HOLDING=0
  [[ $WHY == timeout && -n ${EXPECT[$i]} ]] && { say_late "No change seen." || return 2; }
  until_ms $(($(now_ms) + GAP[i]))
}

case "${1:-}" in
  check)
    load "${2:?steps file}"; total=0
    for i in "${!SAY[@]}"; do
      d=$(($(wav_ms "${SAY[$i]}") + (${WAIT[$i]:-0}) + (${HOLD[$i]:-0}) + GAP[i])); [[ -n ${HOLD[$i]} ]] && d=$((d + PAUSE[i]))
      printf '%d:%02d  %s%s\n' $((total / 60000)) $((total / 1000 % 60)) "$(name "$i")" "${EXPECT[$i]:+  [until ${EXPECT[$i]}]}"; total=$((total + d))
    done
    printf 'total at most (without "ready" waits) about %d:%02d\n' $((total / 60000)) $((total / 1000 % 60)) ;;
  run)
    mkdir -p "$ROOT/local/prompts" "$ROOT/local/announce"
    load "${2:?steps file}"
    CUR=$((${3:-1} - 1)); ((CUR >= 0 && CUR < ${#SAY[@]})) || die "no step ${3:-}"
    exec 8>>"$ROOT/local/prompts/run.lock"; flock -n 8 || die "a list is already running"
    rm -f "$CMD"; : >>"$LOG" || die "cannot write $LOG"
    d=$ROOT/runs/$(date +%F)
    { mkdir -p "$d" && : >>"$d/marks.jsonl" && : >>"$ROOT/local/session-log.md"; } || die "cannot write the marks"
    heard || die "the sound is off"
    if [[ -n $(printf %s "${EXPECT[@]}") ]]; then
      [[ -n ${4:-} ]] || die "this list follows readings: give the watch name, e.g. run $2 1 day_srs"
      for d in "$ROOT"/runs/*/watch-"$4".log; do [[ -r $d && ( -z $WATCHLOG || $d -nt $WATCHLOG ) ]] && WATCHLOG=$d; done
      [[ -n $WATCHLOG ]] || die "no watch log watch-$4.log"
      ! stale || die "nothing written to $WATCHLOG for a minute: is the watch running?"
      [[ ! $(tail -n 1 "$WATCHLOG") =~ $DEADPASS ]] || die "the last pass in $WATCHLOG had no read answered: is the car awake?"
      for d in $(printf '%s\n' "${EXPECT[@]}" | tr , '\n' | sed 's/=.*//' | sort -u); do
        grep -qF -- " $d " "$WATCHLOG" || die "$d is not in $WATCHLOG"
      done
      exec 6< <(exec tail -s 0.1 -n 0 -F "$WATCHLOG" 2>/dev/null 8>&-); FOLLOW=$!
      note "following $WATCHLOG"
    fi
    trap '' PIPE; trap quit EXIT; trap 'exit 1' HUP INT TERM
    note "start $2, ${#SAY[@]} steps, from $((CUR + 1))"
    while :; do
      while ((CUR < ${#SAY[@]})); do
        NEXT=$((CUR + 1)) NOWED=0 ASKED=0
        step "$CUR"; rc=$?
        exec 9>&-
        leave
        ((rc)) && cut_early
        ((rc == 2)) && { PAUSED=1 NEXT=$CUR; note "PAUSED: $(name "$CUR") was not heard or not marked. Then: resume"; }
        CUR=$NEXT
        while ((PAUSED)); do orders || CUR=$NEXT; sleep 0.1; done
      done
      CUR=${#SAY[@]}; note "end of the list; goto N and wrong N still work for a while"
      t=$(($(now_ms) + ${P4_PROMPT_LINGER:-600} * 1000))
      while (($(now_ms) < t)); do orders || { CUR=$NEXT; ((CUR < ${#SAY[@]})) && break; note "no step there: use goto N"; CUR=${#SAY[@]} PAUSED=0; }; sleep 0.1; done
      ((CUR < ${#SAY[@]})) || break
      while ((PAUSED)); do orders || CUR=$NEXT; sleep 0.1; done
    done
    note "finished" ;;
  ready | pause | resume | repeat | skip | goto | wrong | stop)
    exec 8>>"$ROOT/local/prompts/run.lock"; flock -n 8 && die "no list is running"
    [[ $1 != wrong && $1 != goto || $1$# == wrong1 || ($# == 2 && ${2:-} =~ ^[1-9][0-9]{0,2}$) ]] || die "$1 needs a step number"
    exec 7>>"$CMD.lock"; flock 7; printf '%s %s\n' "$1" "${2:-}" >>"$CMD" ;;
  *) sed -n '2,12p' "$0"; exit 1 ;;
esac
