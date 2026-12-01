#!/bin/bash
# Mac fallback for GitHub's scheduler (which can skip or delay runs): launchd calls this to start a run.
# Doubled runs are harmless: envoi.py stops at once when the half-day's target is reached, lecture.py reports each reply once.
/opt/homebrew/bin/gh workflow run "$1.yml" -R rayan070majni-rgb/mail-robot >> /tmp/robot-stage.log 2>&1
