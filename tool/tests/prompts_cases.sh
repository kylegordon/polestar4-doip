#!/bin/bash
# shellcheck disable=SC2016,SC2030,SC2031,SC2163  # the pretend player is written as text; PATH is changed for one case only; $c is a function name
# Runs prompts.sh with a pretend player, each case in its own folder, 12 at once, no sound: run by test_prompts.py; one argument: the script to test. Works in the current folder.
export P4_PROMPT_LINGER=1
TOP=$PWD SCRIPT=$1
marks() { python -c 'import json,glob
for f in glob.glob("r/runs/*/marks.jsonl"):
  for l in open(f): print(json.loads(l)["mark"])'; }
ok() { if [[ "$2" == "$3" ]]; then echo "ok   $1"; else echo "FAIL $1"; diff <(echo "$3") <(echo "$2"); fi; }
until_log() { for _ in {1..400}; do grep -qF -- "$1" r/local/prompts/steps.log 2>/dev/null && return; sleep 0.05; done; echo "FAIL $(date +%T) never logged: $1"; }
slow_steps() { sed -i 's/hold 0.6/hold 3/; s/pause 0.3/pause 1.5/' t.steps; }  # room to give an order in time on a busy machine
run() { ./prompts.sh run t.steps "$@" >/dev/null 2>&1; }
o() { ./prompts.sh "$@"; }
P='prompt step'
A1="$P 2 round 1: A in: now"
REST="$P 3 round 1: A out: now
$P 4 round 2: A in: now
$P 5 round 2: A out: now
$P 6: Press: now
$P 6: Press: release"
ALL="$A1
$REST"
c_all() { run; ok "all steps, both rounds" "$(marks)" "$ALL"; ok "session log has the same marks" "$(cut -d' ' -f3- r/local/session-log.md)" "$ALL"
  ok "mark is within 200 ms before the sound starts" "$(python - <<'Y'
import json,glob,datetime
p=[float(l.split()[0]) for l in open("played") if l.split()[1] in("now.wav","release.wav")]
m=[datetime.datetime.fromisoformat(json.loads(l)["t"]).timestamp() for l in open(glob.glob("r/runs/*/marks.jsonl")[0])]
print(len(p)==len(m) and all(-0.002<=a-b<0.2 for a,b in zip(p,m)))
Y
)" True; }
c_date() { mkdir bin; printf '#!/bin/bash\nfor a; do [[ $a == @*.* || $a == *%%*N* ]] && { echo "date was given a fraction: $a" >&2; exit 1; }; done\nexec %s "$@"\n' "$(command -v date)" >bin/date; chmod +x bin/date
  eval "$(grep '^stamp()' prompts.sh)"; ok "milliseconds keep their zeros" "$(PATH=$PWD/bin:$PATH; for t in 1798389091009 1798389091050 1798389091000; do TZ=UTC stamp $t %FT%T.%3N%:z; done)" "2026-12-27T16:31:31.009+00:00
2026-12-27T16:31:31.050+00:00
2026-12-27T16:31:31.000+00:00"
  sed -i "s|date +%s.%N|$(command -v date) +%s.%N|" player; PATH=$PWD/bin:$PATH run 6; ok "no fraction is handed to date" "$(marks)" "$P 6: Press: now
$P 6: Press: release"
  ok "every log line has its time" "$(grep -cvE '^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3} ' r/local/prompts/steps.log)" 0; }
c_broken() { echo now.wav >broken; run & until_log PAUSED; ok "now not heard: no now mark, paused" "$(marks)" "${A1%now}announced, cut before now"
  rm broken; o resume; wait; ok "resume says the step again" "$(marks)" "${A1%now}announced, cut before now
$ALL"; }
c_pause() { slow_steps; run & until_log 'A in: now'; o pause; until_log 'cut short'; sleep 0.3; n=$(marks | wc -l); sleep 3; ok "pause holds" "$(marks | wc -l)" "$n"
  o resume; wait; ok "pause cuts the step, resume repeats it" "$(marks)" "$A1
${A1%now}cut short
$ALL"; }
c_early() { slow_steps; run & until_log 'prompt step 2'; o pause; until_log 'cut before'; o resume; wait; ok "cut before now is marked" "$(marks)" "${A1%now}announced, cut before now
$ALL"; }
c_queue() { slow_steps; run & until_log 'prompt step 3'; o wrong; o pause; until_log 'order: pause'; o stop; wait; ok "two orders while a line plays: both taken" "$(marks)" "$A1
${A1%now}WENT WRONG, do not count
$P 3 round 1: A out: announced, cut before now"; }
c_wrong() { slow_steps; run 5 & until_log 'A out: now'; o wrong step 3 2>/dev/null; ok "wrong with a bad number is refused" $? 1; o wrong 3; until_log 'step 3 round 1: A out: WENT'; o stop; wait
  ok "wrong names the step, stop marks the cut" "$(marks)" "$P 5 round 2: A out: now
$P 3 round 1: A out: WENT WRONG, do not count
$P 5 round 2: A out: cut short"; }
c_wrong_on() { run 5 & until_log 'A out: now'; o wrong; wait; ok "wrong does not disturb the step" "$(marks)" "$P 5 round 2: A out: now
$P 5 round 2: A out: WENT WRONG, do not count
$P 6: Press: now
$P 6: Press: release"; }
c_late() { touch slow; printf 'Press. | pause 0.3 | hold 0.5\n' >t.steps; run; ok "late sound: mark counts back from its end" "$(python - <<'Y'
import json,glob,datetime
p=[float(l.split()[0]) for l in open("played") if "now" in l][0]
m=datetime.datetime.fromisoformat(json.loads(open(glob.glob("r/runs/*/marks.jsonl")[0]).readline())["t"]).timestamp()
print(2.2<m-p<3.5)
Y
)" True; }
c_goto() { slow_steps; run & until_log 'prompt step 1'; o goto 6; wait; ok "goto" "$(marks)" "$P 6: Press: now
$P 6: Press: release"; }
c_after() { slow_steps; run 6 & until_log 'end of the list'; o wrong; o goto 5; until_log 'A out: now'; o stop; wait; ok "wrong and goto after the last step" "$(marks)" "$P 6: Press: now
$P 6: Press: release
$P 6: Press: WENT WRONG, do not count
$P 5 round 2: A out: now
$P 5 round 2: A out: cut short"; }
c_kill() { slow_steps; ./prompts.sh run t.steps >/dev/null 2>&1 & k=$!; until_log 'A in: now'; kill $k; wait; ok "killed in the hold: cut is marked" "$(marks)" "$A1
${A1%now}cut short"; }
c_pipe() { ./prompts.sh run t.steps 2>&1 | head -1 >/dev/null; ok "output reader gone: carries on" "$(marks)" "$ALL"; }
c_lock() { mkdir -p r/local/announce; flock r/local/announce/announce.lock sleep 1 & sleep 0.2; s=$(date +%s%N); run 6; ok "waits for another voice" "$(( ($(date +%s%N)-s)/1000000 > 2500 ))" 1; wait; }
c_missing() { local n; for n in a-out now release no-change-seen; do mv wav/$n.wav x; run; ok "missing recording $n: refuses" "$? $(marks 2>/dev/null)" "1 "; mv x wav/$n.wav; done; }
c_mute() { unset P4_PROMPT_PLAYER; mkdir bin; printf '#!/bin/bash\ncat vol\n' >bin/amixer; printf '#!/bin/bash\n' >bin/aplay; chmod +x bin/*; PATH=$PWD/bin:$PATH
  for v in '[50%] [off] 1' '[0%] [on] 1' '[9%] [on] 1' '[60%] [on] 0'; do echo "Mono: Playback 8 ${v% *}" >vol; run 6; ok "volume ${v% *}" $? "${v##* }"; done; }
W=r/runs/2026-12-26/watch-w.log
# NEWFMT: the watch log as written since 2026-12-27, a millisecond stamp on every line and a line after each pass. Every c_x_ case
# runs in both forms and must end the same.
PASSLINE='pass 7: 0.090s, 10 answered, 0 failed'
line() { if [[ -n ${NEWFMT:-} ]]; then printf '%s\n' "2026-12-26T12:00:00.250+00:00 1C01:$*" "2026-12-26T12:00:00.297+00:00 $PASSLINE" >>$W; else echo "2026-12-26T12:00:00+00:00 1C01:$*" >>$W; fi; }
steps() { mkdir -p r/runs/2026-12-26; line '5B2D 01'; line '5B2E 0a0b'; printf '%s\n' "$@" >t.steps; }
took() { python - "$@" <<'Y'
import sys,datetime
t={}
for l in open("r/local/prompts/steps.log"):
    a=l.split(" ",2); t.setdefault(a[2].strip(), datetime.datetime.fromisoformat(a[0]+" "+a[1]))
f=lambda k: next(v for n,v in t.items() if k in n)
d=(f(sys.argv[2])-f(sys.argv[1])).total_seconds(); print(float(sys.argv[3])<=d<=float(sys.argv[4]))
Y
}
S='A in. | pause 0.3 | hold 4 | settle 0.5 | expect 1C01:5B2D=02'
c_x_seen() { steps "${S/hold 4/hold 12}" 'A out. | pause 0.3 | hold 12 | settle 0.5 | expect 1C01:5B2E,1C01:5B2D=0*'; run 1 w & until_log 'A in: now'; line '5B2E CHANGE 0a0b -> 0a0c'; line '5B2D CHANGE 01 -> 03'; sleep 0.9; ok 'another value does not count' "$(grep -c 'step 2' r/local/prompts/steps.log)" 0; printf '2026-12-26T12:00:00+00:00 1C01:5B2D CHA' >>$W; sleep 0.2; echo 'NGE 03 -> 02  [x=1]' >>$W
  ok "the follower is visible while running" "$(cat /proc/[0-9]*/cmdline 2>/dev/null | tr "\0" " " | grep -c "[t]ail -s 0.1 -n 0 -F $PWD/")" 1; until_log 'A out: now'; line '5B2E CHANGE 0a0c -> 0a0b'; wait
  ok "change moves on, half-written line is joined" "$(marks)" "$P 1: A in: now
$P 2: A out: now"; ok "settles, then speaks at once" "$(took 'change seen: 1C01:5B2D' 'prompt step 2' 0.5 3)" True; ok "no follower left" "$(cat /proc/[0-9]*/cmdline 2>/dev/null | tr "\0" " " | grep -c "[t]ail -s 0.1 -n 0 -F $PWD/")" 0; }
c_x_timeout() { steps 'A in. | pause 0.3 | hold 1 | expect 1C01:5B2D=02' "$S"; run 1 w & until_log 'step 2: A in: now'; line '5B2D CHANGE 01 -> 02'; wait
  ok "timeout is marked and said" "$(marks; grep -c no-change played)" "$P 1: A in: now
$P 1: A in: no change seen
$P 2: A in: now
1"; }
c_x_early() { steps 'A in. | pause 2 | hold 2 | settle 0.2 | expect 1C01:5B2D=02' 'A out. | pause 2 | hold 1 | expect 1C01:5B2D'; run 1 w & until_log 'prompt step 1'; line '5B2D CHANGE 01 -> 02'; until_log 'prompt step 2'; line '5B2D CHANGE 02 -> 01'; wait
  ok "early: named value counts, any-change does not" "$(marks; grep -c 'changed before now' r/local/prompts/steps.log)" "$P 1: A in: now
$P 1: A in: changed before now
$P 2: A out: now
$P 2: A out: no change seen
2"; }
c_x_stale() { steps "$S" "$S"; run 1 w & until_log 'step 1: A in: now'; line '5B2D CHANGE 01 -> 02'; until_log 'change seen'; line '5B2D CHANGE 02 -> 03'; line '5B2D CHANGE 03 -> 02'; wait
  ok "a change left over from the last step does not count" "$(marks)" "$P 1: A in: now
$P 2: A in: now
$P 2: A in: no change seen"; }
c_x_error() { steps 'A in. | pause 0.3 | hold 1 | expect 1C01:5B2D' 'A out. | pause 0.3 | hold 1 | expect 1C01:5B2D=00'; run 1 w & until_log 'step 1: A in: now'; line '5B2D CHANGE 01 -> NRC 22'; until_log 'step 2: A out: now'; line '5B2D CHANGE NRC 22 -> 00'; wait
  ok "read errors do not count" "$(marks)" "$P 1: A in: now
$P 1: A in: no change seen
$P 2: A out: now
$P 2: A out: no change seen"; }
c_x_lost() { steps "$S"; run 1 w & until_log 'step 1: A in: now'; echo '2026-12-26T12:00:00+00:00 ERROR connection lost' >>$W; until_log PAUSED; ok "watch lost: marked and paused" "$(marks)" "$P 1: A in: now
$P 1: A in: the watch lost the car, do not count"; o stop; wait; }
c_x_gap() { steps 'A in. | pause 0.3 | hold 1 | expect 1C01:5B2D=02'; run 1 w & until_log 'step 1: A in: now'; echo '2026-12-26T12:00:00+00:00 ERROR connection lost' >>$W; echo '2026-12-26T12:00:01+00:00 connected: 2 reads per pass' >>$W; until_log PAUSED
  ok "a hole in the readings: do not count, even when the car is back" "$(marks | tail -1)" "$P 1: A in: the watch lost the car, do not count"; o stop; wait; }
c_x_gapchange() { steps 'A in. | pause 0.3 | hold 2 | expect 1C01:5B2D=02'; run 1 w & until_log 'step 1: A in: now'; printf '%s\n' '2026-12-26T12:00:00+00:00 ERROR connection lost' '2026-12-26T12:00:08+00:00 connected: 2 reads per pass' '2026-12-26T12:00:08+00:00 1C01:5B2D CHANGE 01 -> 02' >>$W; until_log PAUSED
  ok "a change first seen after a hole does not count" "$(marks | tail -1)" "$P 1: A in: the watch lost the car, do not count"; o stop; wait; }
c_x_gapearly() { steps 'A in. | pause 1 | hold 2 | expect 1C01:5B2D=02'; run 1 w & until_log 'prompt step 1'; printf '%s\n' '2026-12-26T12:00:00+00:00 ERROR connection lost' '2026-12-26T12:00:08+00:00 connected: 2 reads per pass' '2026-12-26T12:00:08+00:00 1C01:5B2D CHANGE 01 -> 02' >>$W; until_log PAUSED
  ok "nor one before now" "$(marks | tail -1)" "$P 1: A in: the watch lost the car, do not count"; o stop; wait; }
c_x_dead() { steps 'A in. | pause 0.3 | hold 1 | expect 1C01:5B2D=02'; run 1 w & until_log 'step 1: A in: now'; touch -d '-5 min' $W; until_log PAUSED
  ok "the watch dies during a step: do not count" "$(marks | tail -1)" "$P 1: A in: the watch lost the car, do not count"; o stop; wait; }
c_x_gapbefore() { steps 'move. | wait 1' 'A in. | pause 0.3 | hold 3 | settle 0.1 | expect 1C01:5B2D=02'; run 1 w & until_log 'prompt step 1'; printf '%s\n' '2026-12-26T12:00:00+00:00 ERROR connection lost' '2026-12-26T12:00:08+00:00 connected: 2 reads per pass' >>$W; until_log 'step 2: A in: now'; line '5B2D CHANGE 01 -> 02'; wait
  ok "a gap that ended before the step does not spoil it" "$(marks)" "$P 2: A in: now"; }
c_x_gappass() { steps 'move. | wait 1' 'A in. | pause 0.3 | hold 1 | settle 0.1 | expect 1C01:5B2D=02'; run 1 w & until_log 'prompt step 1'; printf '%s\n' '2026-12-26T12:00:00+00:00 ERROR connection lost' "$(date -d '-5 sec' +%FT%T%:z) connected: 2 reads per pass" >>$W; sleep 2.2; line '5B2D CHANGE 01 -> 02'; wait
  ok "a change made in the gap, logged in the pass after it, does not count" "$(marks)" "$P 2: A in: now
$P 2: A in: no change seen"; }
c_x_gaporder() { steps 'move. | wait 1' 'A in. | pause 0.3 | hold 1 | settle 0.1 | expect 1C01:5B2D=02'; run 1 w & until_log 'prompt step 1'; printf '%s\n' '2026-12-26T12:00:00+00:00 ERROR connection lost' "$(date -d '-4 sec' +%FT%T%:z) connected: 2 reads per pass" >>$W; until_log 'waiting for the first readings'; o repeat; until_log 'order: repeat'; line '5B2D CHANGE 01 -> 02'; wait
  ok "an order during the wait after a gap does not end the wait" "$(marks)" "$P 2: A in: now
$P 2: A in: no change seen"; }
c_x_revive() { steps 'A in. | pause 0.3 | hold 6 | settle 0.1 | expect 1C01:5B2D=02'; run 1 w & until_log 'step 1: A in: now'; touch -d '-5 min' $W; until_log PAUSED; line '5B2E CHANGE 0a0b -> 0a0c'; o resume
  for _ in {1..150}; do (($(grep -c 'mark .*A in: now' r/local/prompts/steps.log) == 2)) && break; sleep 0.05; done; line '5B2D CHANGE 01 -> 02'; wait
  ok "a quiet watch that writes again: resume works" "$(marks)" "$P 1: A in: now
$P 1: A in: the watch lost the car, do not count
$P 1: A in: now"; }
c_x_readymiss() { steps 'A in. | pause 0.3 | hold 9 | expect 1C01:5B2D=02'; run 1 w & until_log 'step 1: A in: now'; o ready; wait; ok "ready without the change is marked" "$(marks)" "$P 1: A in: now
$P 1: A in: ended by ready, no change seen"; }
c_x_passalive() { steps 'A in. | pause 0.3 | hold 6 | settle 0.1 | expect 1C01:5B2D=02'; run 1 w & until_log 'step 1: A in: now'; touch -d '-5 min' $W; until_log PAUSED; echo "2026-12-26T12:00:09.120+00:00 $PASSLINE" >>$W; o resume
  for _ in {1..150}; do (($(grep -c 'mark .*A in: now' r/local/prompts/steps.log) == 2)) && break; sleep 0.05; done; line '5B2D CHANGE 01 -> 02'; wait
  ok "a pass line with answers after a silence: the watch reads again" "$(marks)" "$P 1: A in: now
$P 1: A in: the watch lost the car, do not count
$P 1: A in: now"; }
c_x_passdead() { steps 'A in. | pause 0.3 | hold 1 | settle 0.1 | expect 1C01:5B2D=02'; run 1 w & until_log 'step 1: A in: now'; touch -d '-5 min' $W; until_log PAUSED; printf '%s\n' '2026-12-26T12:00:09.120+00:00 pass 8: 2.004s, 0 answered, 2 failed' '2026-12-26T12:00:09.320+00:00 1C01:5B2E CHANGE no response -> NRC 22' >>$W; o resume
  until_log 'the watch has lost the car'; ok "a pass line with no answer is no sign of life" "$(marks | grep -c ': now')" 1; o stop; wait; }
c_x_passfresh() { export P4_PROMPT_STALE=5; steps 'A in. | pause 0.3 | hold 8 | expect 1C01:5B2D=02'; run 1 w & until_log 'step 1: A in: now'; line '5B2D CHANGE 01 -> no response'
  for n in {1..80}; do grep -q PAUSED r/local/prompts/steps.log && break; ((n != 20)) || echo "$(date -u +%FT%T.090+00:00) connected: 2 reads per pass -> x" >>$W; printf '%s\n' "$(date -u +%FT%T.100+00:00) 1C01:5B2E CHANGE no response -> NRC 22" "$(date -u +%FT%T.120+00:00) pass $n: 2.004s, 0 answered, 2 failed" >>$W; sleep 0.2; done
  ok "passes with no read answered, still being written: the watch lost the car" "$(marks | tail -1)" "$P 1: A in: the watch lost the car, do not count"; o stop; wait; }
c_x_badstamp() { steps 'move. | wait 1' 'A in. | pause 0.3 | hold 1 | settle 0.1 | expect 1C01:5B2D=02'; run 1 w & until_log 'prompt step 1'; printf '%s\n' '2026-12-26T12:00:00+00:00 ERROR connection lost' 'not-a-time connected: 2 reads per pass' >>$W; until_log 'cannot read the time'; until_log 'waiting for the first readings'
  ok "a stamp that cannot be read: the pass after the gap still goes by" "$(marks | grep -c ': now')" 0; o stop; wait; }
c_x_passlate() { steps 'move. | wait 1' 'A in. | pause 0.3 | hold 1 | expect 1C01:5B2D=02'; run 1 w & until_log 'prompt step 1'; echo "$(date -u -d '-5 min' +%FT%T.120+00:00) pass 8: 2.004s, 0 answered, 2 failed" >>$W
  until_log PAUSED; ok "a pass with no answer, read long after it was written, counts from its own time" "$(marks | tail -1)" "$P 2: A in: the watch lost the car, do not count"; o stop; wait; }
c_x_passgap() { steps 'A in. | pause 0.3 | hold 4 | expect 1C01:5B2D=02'; run 1 w & until_log 'step 1: A in: now'
  printf '%s\n' "$(date -u -d '-90 sec' +%FT%T.120+00:00) pass 8: 2.004s, 0 answered, 2 failed" "$(date -u +%FT%T.120+00:00) 1C01:5B2D CHANGE 01 -> 02" >>$W
  until_log 'no read answered for'; until_log PAUSED; ok "a silence that ended inside the step still spoils it" "$(marks | tail -1)" "$P 1: A in: the watch lost the car, do not count"; o stop; wait; }
c_x_passshort() { steps 'A in. | pause 0.3 | hold 4 | settle 0.1 | expect 1C01:5B2D=02'; run 1 w & until_log 'step 1: A in: now'
  printf '%s\n' "$(date -u -d '-10 sec' +%FT%T.120+00:00) pass 8: 2.004s, 0 answered, 2 failed" "$(date -u -d '-2 sec' +%FT%T.120+00:00) $PASSLINE" "$(date -u +%FT%T.120+00:00) 1C01:5B2D CHANGE 01 -> 02" >>$W; wait
  ok "a short silence spoils nothing" "$(marks)" "$P 1: A in: now"; }
c_x_passrefuse() { steps "$S"; echo '2026-12-26T12:00:09.120+00:00 pass 8: 2.004s, 0 answered, 2 failed' >>$W; run 1 w; ok "a watch whose last pass had no answer is refused" "$? $(marks 2>/dev/null)" "1 "; }
c_x_quiet() { steps 'A in. | pause 0.3 | hold 1 | expect 1C01:5B2D=02'; run 1 w & until_log 'step 1: A in: now'; touch -d '-30 sec' $W; wait
  ok "a log gone quiet shows in the mark" "$(marks | tail -1 | sed 's/3[0-9] s/30 s/')" "$P 1: A in: no change seen (nothing logged for the last 30 s)"; }
c_x_earlyready() { touch slow; steps 'A in. | pause 1 | hold 2 | expect 1C01:5B2D=02'; run 1 w & until_log 'prompt step 1'; sleep 2.9; line '5B2D CHANGE 01 -> 02'; for _ in {1..150}; do grep -q now.wav played && break; sleep 0.05; done; o ready; wait
  ok "ready after an early change is no miss" "$(marks | grep -c 'no change seen')" 0; }
c_x_old() { steps "$S"; touch -d '-5 min' $W; run 1 w; ok "a finished watch is refused" "$? $(marks 2>/dev/null)" "1 "; }
c_x_during() { touch slow; steps 'A in. | pause 0.3 | hold 1 | settle 0.1 | expect 1C01:5B2D'; run 1 w & until_log 'prompt step 1'; for _ in {1..150}; do grep -q now.wav played && break; sleep 0.05; done; sleep 0.3; line '5B2D CHANGE 01 -> 02'; wait
  ok "a change while Now is spoken counts" "$(marks)" "$P 1: A in: now"; }
c_unheard() { echo a-in.wav >broken; run 2 & until_log PAUSED; ok "instruction not heard: no now, paused" "$(marks)" ""; o stop; wait; }
c_norelease() { echo release.wav >broken; run 6 & until_log PAUSED; ok "Release not heard: marked, paused" "$(marks)" "$P 6: Press: now
$P 6: Press: release not heard"; o stop; wait; }
c_order() { slow_steps; run & until_log 'step 2 round 1: A in: now'; o skip; until_log 'step 3 round 1: A out: now'; o repeat; for _ in {1..150}; do (($(grep -c 'mark .*step 3 round 1: A out: now' r/local/prompts/steps.log) == 2)) && break; sleep 0.05; done; o stop; wait
  ok "skip goes on, repeat says the same step" "$(marks)" "$A1
${A1%now}cut short
$P 3 round 1: A out: now
$P 3 round 1: A out: cut short
$P 3 round 1: A out: now
$P 3 round 1: A out: cut short"; }
c_repair() { mkdir -p "r/runs/$(date +%F)"; printf '{"t": "2026' >"r/runs/$(date +%F)/marks.jsonl"; run 6; ok "a half-written line does not swallow the next mark" "$(sed 1d r/runs/*/marks.jsonl | cut -c1-24; sed -n '3s/.*step/step/p' r/runs/*/marks.jsonl)" '{"_p4_repaired": true}
'"$(sed -n '3,4p' r/runs/*/marks.jsonl | cut -c1-24)"'
step 6: Press: now"}'; }
c_x_muted() { steps 'A in. | pause 0.3 | hold 1 | expect 1C01:5B2D'; run 1 w & until_log 'A in: now'; line '5B2D MUTED after 01 -> 02 (changing more than 5 times in 10s; still logged)'; line '5B2D noisy 02 -> 03'; wait; ok "noisy key: any change does not count" "$(marks | tail -1)" "$P 1: A in: no change seen"; }
c_x_ready() { steps 'move. | ready' 'move. | wait 9' 'move. | wait 9 | settle 0.1 | expect 1C01:5B2D=02' 'A in. | pause 0.3 | hold 9'; run 1 w & until_log 'prompt step 1'; sleep 1; ok "ready step waits" "$(grep -c 'step 2' r/local/prompts/steps.log)" 0; o ready
  until_log 'prompt step 2'; sleep 0.4; o ready; until_log 'prompt step 3'; sleep 0.4; line '5B2D CHANGE 01 -> 02'; until_log 'step 4: A in: now'; o ready; wait; ok "ready ends a wait and a hold, a change ends a wait" "$(marks) $(took 'prompt step 1' 'end of the list' 1 8)" "$P 4: A in: now True"; }
c_x_refuse() { steps "$S"; run; ok "expect without a watch: refuses" $? 1; run 1 nolog; ok "no such watch log: refuses" $? 1; steps 'A in. | hold 1 | expect 1C01:9999'; run 1 w; ok "reading not watched: refuses" $? 1; steps 'A in. | hold 1 | expect 5B2D'; run 1 w; ok "bad expect: refuses" $? 1; }
released() { grep -c ' release.wav$' played; }
c_relcut() { sed -i 's/hold 0.5/hold 5/' t.steps; run 6 & until_log 'Press: now'; o pause; until_log 'order: pause'; for _ in {1..150}; do (($(released))) && break; sleep 0.05; done; ok "a hold cut by pause still says Release" "$(released)" 1; o stop; wait
  ok "and is not marked as released" "$(marks)" "$P 6: Press: now
$P 6: Press: cut short"; }
c_relstop() { sed -i 's/hold 0.5/hold 5/' t.steps; run 6 & until_log 'Press: now'; o stop; wait; ok "stop in a hold says Release" "$(released)" 1; }
c_x_bit() { steps 'A in. | pause 0.3 | hold 3 | expect 1C01:5B2D=0?'; run 1 w & until_log 'step 1: A in: now'; line '5B2D CHANGE 01 -> 03'; wait
  ok "a change between two wanted values is not the step" "$(marks)" "$P 1: A in: now
$P 1: A in: no change seen"; }
c_x_lostplain() { steps 'Press. | pause 0.3 | hold 3 | release' "$S"; run 1 w & until_log 'step 1: Press: now'; echo '2026-12-26T12:00:00+00:00 ERROR connection lost' >>$W; until_log PAUSED
  ok "watch lost on a step with no expect: marked and paused" "$(marks)" "$P 1: Press: now
$P 1: Press: the watch lost the car, do not count"; ok "and Release is still said" "$(released)" 1; o stop; wait; }
c_x_lostsettle() { steps 'A in. | pause 0.3 | hold 3 | settle 2 | expect 1C01:5B2D=02' "$S"; run 1 w & until_log 'step 1: A in: now'; line '5B2D CHANGE 01 -> 02'; until_log 'change seen'
  echo '2026-12-26T12:00:00+00:00 ERROR connection lost' >>$W; until_log PAUSED
  ok "watch lost in the settle time: marked and paused" "$(marks)" "$P 1: A in: now
$P 1: A in: the watch lost the car, do not count"; o stop; wait; }
c_relcutoff() { echo now.wav >cutoff; run 6 & until_log PAUSED; ok "Now cut off by its time limit: marked as perhaps heard, Release said" "$(marks); $(released)" "$P 6: Press: now may have been heard, do not count; 1"; o stop; wait; }
c_x_noisyerr() { steps 'A in. | pause 0.3 | hold 2 | expect 1C01:5B2D=02,1C01:5B2E=??'; run 1 w & until_log 'step 1: A in: now'; line '5B2D noisy NRC 22 -> 02'; line '5B2D MUTED after NRC 22 -> 02 (changing more than 5 times in 10s; still logged)'; line '5B2E noisy 0101 -> no response'; wait
  ok "a read error on a noisy key is no change" "$(marks | tail -1)" "$P 1: A in: no change seen"; }
c_x_mutedin() { steps "$S"; run 1 w & until_log 'step 1: A in: now'; line '5B2D MUTED after 01 -> 02 (changing more than 5 times in 10s; still logged)'; wait
  ok "the change that mutes a key counts when it is into the wanted value" "$(marks)" "$P 1: A in: now"; }
c_x_twokeys() { steps 'A in. | pause 0.3 | hold 3 | settle 0.1 | expect 1C01:5B2D=??01,1C01:5B2E=0a0b'; run 1 w & until_log 'step 1: A in: now'; line '5B2D CHANGE 0a0b -> 0101'; wait
  ok "a value wanted for another key does not stand in the way" "$(marks)" "$P 1: A in: now"; }
c_x_silentplain() { steps 'Press. | pause 0.3 | hold 2 | release' "$S"; run 1 w & until_log 'step 1: Press: now'; touch -d '-5 min' $W; until_log PAUSED
  ok "watch gone silent on a step with no expect: marked" "$(marks | tail -1)" "$P 1: Press: the watch lost the car, do not count"; o stop; wait; }
c_relmark() { sed -i 's/hold 0.5/hold 5/' t.steps; run 6 & until_log 'Press: now'; o stop; wait
  ok "the cut is marked before Release is said" "$(grep -nE 'cut short|release said' r/local/prompts/steps.log | sed 's/.*\(cut short\|release said\).*/\1/' | paste -sd,)" "cut short,release said"; }
c_x_tailfd() { steps "$S"; run 1 w & until_log 'step 1: A in: now'; local p d n=0; for p in /proc/[0-9]*; do tr '\0' ' ' 2>/dev/null <"$p/cmdline" | grep -q "^tail -s 0.1 -n 0 -F $PWD/" || continue
    for d in "$p"/fd/*; do [[ $(readlink "$d") != */run.lock ]] || n=$((n + 1)); done; done
  ok "the follower does not hold the run lock, so a killed list leaves it free" "$n" 0; o stop; wait; }
# The stamps a case writes by itself get milliseconds too in the new form.
newfmt() { declare -f "$1" | sed -E 's/(2026-12-26T12:00:[0-9]{2})\+00:00/\1.250+00:00/g; s/\+%FT%T%:z/+%FT%T.250%:z/g'; }
for c in c_all c_late - $(compgen -A function c_ | grep -vxE 'c_all|c_late') $(compgen -A function c_x_ | sed 's/$/@new/'); do  # those two measure times: they run before the others
  [[ $c == - ]] && { wait; continue; }
  while (($(jobs -rp | wc -l) >= 12)); do wait -n; done; (  # more at once starve each other on a small machine
  [[ $c != *@new ]] || { c=${c%@new}; export NEWFMT=1; eval "$(newfmt "$c")"; }
  mkdir -p "$TOP/$c${NEWFMT:+_new}/wav" "$TOP/$c${NEWFMT:+_new}/r/local"; cd "$TOP/$c${NEWFMT:+_new}" || exit; cp "$SCRIPT" prompts.sh
  for n in now release a-in a-out move press no-change-seen; do head -c 13274 /dev/zero >wav/$n.wav; done
  printf '#!/bin/bash\necho "$(date +%%s.%%N) ${!###*/}" >>played\n[[ -e broken && $(<broken) == "${!###*/}" ]] && exit 1\n[[ -e cutoff && $(<cutoff) == "${!###*/}" ]] && exit 124\n[[ -e slow ]] && sleep 2.5\nsleep 0.2\n' >player; chmod +x player
  export P4_PROMPT_PLAYER=$PWD/player P4_PROMPT_ROOT=$PWD/r P4_PROMPT_WAV=$PWD/wav
  printf 'move. | wait 0.2\nrepeat 2\nA in. | pause 0.3 | hold 0.6\nA out. | pause 0.3 | hold 0.6\nend\nPress. | pause 0.3 | hold 0.5 | release | gap 0.2\n' >t.steps
  export -f released marks ok until_log slow_steps run o line steps took "$c"; export P A1 REST ALL W S PASSLINE
  timeout 90 bash -c "$c; exit 0" >out 2>&1 || echo "FAIL $c ended with $?" >>out
  [[ -z ${NEWFMT:-} ]] || { sed -i 's/^ok   /ok   new form: /' out; grep -q 'pass 7' r/runs/*/watch-w.log && ! grep -vE '^[0-9T:-]{19}\.[0-9]{3}[+-]' r/runs/*/watch-w.log | grep -qv '^not-a-time ' || echo "FAIL $c did not run in the new form" >>out; } ) & done; wait
cat "$TOP"/c_*/out; ! grep -q FAIL "$TOP"/c_*/out
