#!/bin/sh
# Fetch the public PostHog handbook pages the scout reads (from the public PostHog/posthog.com repo).
set -e
mkdir -p private/handbook
for f in company/sprints company/goal-setting engineering/development-process company/small-teams; do
  n=$(echo "$f" | tr / _)
  gh api "repos/PostHog/posthog.com/contents/contents/handbook/$f.md" -H "Accept: application/vnd.github.raw" > "private/handbook/$n.md"
done
