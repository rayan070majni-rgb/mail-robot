#!/bin/bash
# Mac fallback for GitHub's scheduler (which can skip or delay runs): launchd calls this to start a run.
# Doubled runs are harmless: envoi.py stops at once when the day's target is reached, lecture.py reports each reply once.
# No network yet (Mac just woke up)? Try again every 5 minutes, for up to an hour.
for i in $(seq 1 12); do
  if /opt/homebrew/bin/gh workflow run "$1.yml" -R rayan070majni-rgb/mail-robot >> /tmp/robot-stage.log 2>&1; then
    echo "$(date '+%F %T') $1 lancé" >> /tmp/robot-stage.log; exit 0
  fi
  sleep 300
done
exit 1
