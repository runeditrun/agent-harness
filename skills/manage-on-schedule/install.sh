#!/bin/bash
# Install the daily manager pass as this OS user, no sudo. Run from the company's folder:
#   /bin/bash <pack>/skills/manage-on-schedule/install.sh claude|codex [--at HH:MM] [--label LABEL] [--watch-releases]
# --at is this computer's local time (default 06:15; convert the company's quiet hour). The label defaults to one
# derived from the company folder. Running it again replaces the same job. It never starts a pass.
# Last line: "daily pass: installed ..." (exit 0) or "daily pass: refused: <the system's own words>" (exit 3).
set -uo pipefail
refuse() { echo "daily pass: refused: $1"; exit 3; }
usage() { echo "usage: install.sh claude|codex [--at HH:MM] [--label LABEL] [--watch-releases]" >&2; exit 2; }
agent=${1:-}; [ "$agent" = claude ] || [ "$agent" = codex ] || usage
shift; at=06:15; label=; watch_releases=0
while [ $# -gt 0 ]; do
  case $1 in
    --at) [ $# -ge 2 ] || usage; at=$2; shift 2 ;;
    --label) [ $# -ge 2 ] || usage; label=$2; shift 2 ;;
    --watch-releases) watch_releases=1; shift ;;
    *) echo "install.sh: unknown argument $1" >&2; exit 2 ;;
  esac
done
case $at in [0-9]:[0-5][0-9]|[01][0-9]:[0-5][0-9]|2[0-3]:[0-5][0-9]) ;; *) echo "install.sh: --at is HH:MM" >&2; exit 2 ;; esac
hour=$((10#${at%%:*})); minute=$((10#${at##*:}))
[ "$(id -u)" -ne 0 ] || refuse "run it as the company's own OS user, not root"
company=$(pwd -P)
pack=$(cd "$(dirname "$0")/../.." && pwd -P)
[ "$pack" != "$company" ] || refuse "run it from the company's folder, not the pack"
# The runner reads the pack as pack/ in the company folder: link it (the served steps clone it to .rer/agent-harness).
if [ ! -e "$company/pack" ] && [ ! -L "$company/pack" ]; then
  case $pack in "$company"/*) ln -s "${pack#"$company"/}" "$company/pack" ;; *) ln -s "$pack" "$company/pack" ;; esac || refuse "could not link $company/pack to $pack"
fi
runner="$company/pack/skills/manage-on-schedule/run-pass.sh"
[ -f "$runner" ] || refuse "$company/pack is not this pack (no skills/manage-on-schedule/run-pass.sh)"
slug=$(basename "$company" | tr 'A-Z' 'a-z' | tr -c 'a-z0-9' '-' | sed 's/--*/-/g; s/^-//; s/-$//')
[ -n "$label" ] || label="com.runeditrun.${slug:-company}-$(printf '%x' "$(printf %s "$company" | cksum | cut -d' ' -f1)").manager-pass"
case $label in *[!A-Za-z0-9.-]*|'') echo "install.sh: --label takes letters, digits, dots and dashes" >&2; exit 2 ;; esac
# The scheduled runner gets the PATH to node, npx and the agent that this session uses.
bin=$(command -v "$agent" || true)
[ -n "$bin" ] || [ "$agent" != codex ] || [ ! -x /Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex ] || bin=/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex
[ -n "$bin" ] || refuse "$agent is not on this session's PATH"
for t in node npx python3; do command -v "$t" >/dev/null || refuse "$t is not on this session's PATH"; done
dirs=$(printf '%s\n' "$(dirname "$bin")" "$(dirname "$(command -v node)")" "$(dirname "$(command -v npx)")" | awk '!seen[$0]++' | paste -sd: -)
mkdir -p "$company/passes" || refuse "could not make $company/passes"
release_label="$label.release-watch"
if [ "$watch_releases" -eq 1 ]; then
  watcher="$company/pack/skills/manage-on-schedule/release-watch.py"
  [ -f "$watcher" ] || refuse "$company/pack has no release watcher"
  python=$(command -v python3) || refuse "python3 is not on this session's PATH"
  out=$("$python" "$watcher" "$company" "$agent" --check-config 2>&1) || refuse "$out"
fi

case $(uname -s) in
Darwin)
  domain="gui/$(id -u)"
  # XML-escape, then escape for sed's replacement.
  esc() { printf %s "$1" | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g' | sed 's/[\\&|]/\\&/g'; }
  out=$(mkdir -p "$HOME/Library/LaunchAgents" 2>&1) || refuse "mkdir $HOME/Library/LaunchAgents: $out"
  install_plist() {
    local job=$1 template=$2 script=$3
    local plist="$HOME/Library/LaunchAgents/$job.plist" rendered="$company/passes/.$job.plist"
    sed -e '/<!--/,/-->/d' -e "s|LABEL|$(esc "$job")|g" -e "s|<string>AGENT</string>|<string>$agent</string>|" \
        -e "s|PATH_DIRS|$(esc "$dirs")|" -e "s|<string>PYTHON</string>|<string>$(esc "${python:-}")</string>|" \
        -e "s|<key>Hour</key><integer>6</integer>|<key>Hour</key><integer>$hour</integer>|" \
        -e "s|<key>Minute</key><integer>15</integer>|<key>Minute</key><integer>$minute</integer>|" \
        -e "s|COMPANY|$(esc "$company")|g" "$pack/skills/manage-on-schedule/$template" > "$rendered" || refuse "could not fill $template"
    out=$(plutil -lint "$rendered" 2>&1) || refuse "plutil: $out"
    out=$(mv -f "$rendered" "$plist" 2>&1) || { rm -f "$rendered"; refuse "write $plist: $out"; }
    launchctl bootout "$domain/$job" >/dev/null 2>&1   # replace a job already loaded under this label
    out=$(launchctl bootstrap "$domain" "$plist" 2>&1) || refuse "launchctl bootstrap $domain $plist: $out (exit $?)"
    out=$(launchctl print "$domain/$job" 2>&1) || refuse "launchctl print $domain/$job: $out"
    printf '%s\n' "$out" | grep -qF "$script" || refuse "launchctl print $domain/$job does not run $script"
  }
  install_plist "$label" launchd.plist "$runner"
  if [ "$watch_releases" -eq 1 ]; then
    install_plist "$release_label" launchd-release-watch.plist "$watcher"
    echo "release watch: installed $release_label in $domain every 10 minutes; check: launchctl print $domain/$release_label"
  fi
  echo "daily pass: installed $label in $domain at $at local, runs $runner $company $agent --user; check: launchctl print $domain/$label"
  ;;
Linux)
  command -v crontab >/dev/null || refuse "crontab is not on this computer"
  q() { printf "'%s'" "$(printf %s "$1" | sed "s/'/'\\\\''/g")"; }
  line="$minute $hour * * * PATH=$(q "$dirs:/usr/bin:/bin") /bin/bash $(q "$runner") $(q "$company") $agent --user >> $(q "$company/passes/$label.log") 2>&1 # $label"
  release_line=
  if [ "$watch_releases" -eq 1 ]; then
    release_line="2,12,22,32,42,52 * * * * PATH=$(q "$dirs:/usr/bin:/bin") $(q "$python") $(q "$watcher") $(q "$company") $agent >> $(q "$company/passes/$release_label.log") 2>&1 # $release_label"
  fi
  old=$(crontab -l 2>/dev/null | awk -v daily="$label" -v release="$release_label" -v watch="$watch_releases" '
    $0 !~ / # / || ($NF != daily && (!watch || $NF != release))
  ')
  out=$( { [ -z "$old" ] || printf '%s\n' "$old"; printf '%s\n' "$line"; [ -z "$release_line" ] || printf '%s\n' "$release_line"; } | crontab - 2>&1) || refuse "crontab: $out"
  crontab -l 2>/dev/null | grep -qxF "$line" || refuse "crontab -l does not hold the $label line"
  if [ "$watch_releases" -eq 1 ]; then
    crontab -l 2>/dev/null | grep -qxF "$release_line" || refuse "crontab -l does not hold the $release_label line"
    echo "release watch: installed $release_label in $(id -un)'s crontab every 10 minutes; check: crontab -l"
  fi
  echo "daily pass: installed $label in $(id -un)'s crontab at $at local, runs $runner $company $agent --user; check: crontab -l"
  ;;
*) refuse "no user scheduler for $(uname -s) here; use the hosted workflow in manage-on-schedule" ;;
esac
