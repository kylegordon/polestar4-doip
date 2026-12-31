#!/bin/bash
# Play one file through the car over Bluetooth (the login screen's sound server holds the link); the laptop speaker if that fails.
# The car is only heard with Bluetooth as its source and after play was pressed once on its screen. With the radio on the line is lost, and this
# still exits 0. A sound cut off by its time limit exits 124 and is not played again: part of it may have been heard. The link reports a delay of
# about 0.3 s. P4_PLAYER_SECS: most a sound may take; keep it under the caller's own limit.
W=/tmp/p4-prompt-wav; F=$W/$(basename "$1"); G=$(id -u Debian-gdm)
cmp -s "$1" "$F" || { mkdir -p "$W"; cp "$1" "$F"; chmod 755 "$W"; chmod 644 "$F"; }
g() { sudo -n -u Debian-gdm XDG_RUNTIME_DIR="/run/user/$G" timeout "${P4_PLAYER_SECS:-14}" "$@"; }
T=$(g pw-cli ls Node 2>/dev/null | grep -oE 'bluez_output[^"]*' | head -1)
if [[ -n $T ]]; then
  g pw-play --target "$T" --volume 0.7 "$F"; rc=$?
  ((rc)) || exit 0
  ((rc != 124)) || { echo "cut off after ${P4_PLAYER_SECS:-14} s, not played again" >&2; exit 124; }
fi
for c in Master Speaker; do
  v=$(amixer -c PCH sget $c 2>/dev/null)
  if [[ $v != *'[on]'* || ! $v =~ \[([0-9]+)%\] ]] || ((BASH_REMATCH[1] < 30)); then echo "no Bluetooth, and the laptop speaker is off or under 30 % ($c)" >&2; exit 1; fi
done
echo "laptop speaker" >&2
exec aplay -q -D plughw:CARD=PCH "$1"
