#!/bin/sh
# Summarize the last week of commits.
set -e
git log --since="1 week ago" --oneline |
  claude -p "Summarize these commits for a changelog." \
    --model claude-sonnet-4-5 --fallback-model claude-haiku-4-5
