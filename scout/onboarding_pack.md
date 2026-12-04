# Onboarding pack: sprint commitment engine

Teams plan in public. Each two-week sprint has one GitHub issue, and each team posts one comment holding its retro for the last sprint and its plan for this one. Code parsed 10 sprints (late July to mid December) across 31 team labels and found 2,376 plan items. Of these, 732 were kept, 580 slipped, 166 dropped, 77 partial, 285 unknown and 536 had no retro. That gives a baseline of about 47% of resolved commitments kept. Only 349 items (about 15%) link to an issue or PR. Status is written in at least six styles, and 534 statuses came from a model rather than code, so outcome parsing is the main risk. The engine starts in shadow mode. It reads planning issues, retros, PRs, linked issues and team pages. It drafts an at-risk list and nudges, and posts nothing. A human approves any public action. The handbook lets people reprioritise mid-sprint, so nudges must treat a slip as a planning signal, not a failure.

## Systems map

| System | What it holds | How the engine uses it |
|---|---|---|
| GitHub sprint planning issues (one per two-week sprint) | One comment per team with that team's plan items for the sprint. Extracted facts cover 10 issues, 72561 to 140326. | Read. Source of commitments. No comments or edits in shadow mode. |
| Retros (inside the same team comment on the next sprint's issue) | Status of last sprint's items, written as coloured circles, check marks and crosses, checkboxes, repeat icons, narrative paragraphs or lists of merged PRs. | Read. Decides the outcome of each commitment. Never edited. |
| Pull requests (GitHub) | Code changes, ideally linked to the issue they solve, plus merge state and deploy bot comments. | Read. Evidence of progress on linked items during a sprint, and a cross-check on retro status. |
| Linked issues (GitHub) | Detail, state and activity for the 349 plan items that carry links. | Read. Open, closed or stale state feeds the at-risk score. |
| Team pages / WIP page (handbook) | Quarterly objectives with owners, team charter and members. | Read for context only. Quarterly goals are not sprint commitments and are not scored. |
| Chat (Slack, e.g. team, support and project channels) | Support channels, project status updates and team discussion. | Not used in shadow mode. No read and no write until the customer agrees on scope. |
| Engine draft store (private to the deployment) | Drafted at-risk lists, drafted nudges and parsed outcomes. | Write. The only place the engine writes in shadow mode. Reviewed by the deployment lead and the customer. |

## Teams in the sprint issues

| Team | Sprints with a plan (of 10) |
|---|---|
| ClickHouse | 10 |
| Client Libraries | 10 |
| Cloud Platform | 10 |
| Error Tracking | 10 |
| Session Replay | 10 |
| AI Observability | 9 |
| Cloud Foundations | 9 |
| Ingestion | 9 |
| MCP Analytics | 9 |
| Product Analytics | 9 |
| APM (formerly Logs) | 8 |
| Growth | 8 |
| Workflows | 8 |
| Experiments 🧪 | 7 |
| Feature Flags | 7 |
| Web Analytics | 7 |
| Batch Exports | 6 |
| Query Performance | 6 |
| Context & MCP | 5 |
| Agent Infrastructure | 4 |
| AI Gateway | 4 |
| Analytics Platform | 4 |
| Modeling Sausages | 4 |
| Self-Driving | 4 |
| Data Fools | 3 |
| Data Modeling | 2 |
| Data Tools | 2 |
| Self-driving | 2 |
| Workflows (WIP) | 2 |
| Billing | 1 |
| Too Sexy For This Model | 1 |

## What counts as a commitment

A commitment is one plan item that a team lists in its comment on a sprint issue for that sprint. It should be concrete work meant to finish in the two weeks. Not commitments: quarterly objectives on team pages; status legends and emoji keys; support hero or support rotation lines; section headers and narrative text; lists of merged PRs in the retro, which are evidence rather than commitments; and items explicitly marked as stretch or side quest (to be confirmed with the customer). Outcome is read from the team's retro in the next sprint's comment. Kept: green circle, check mark or ticked box. Partial: marked partly done. Partial counts as not kept, like 'scraped it'. Slipped: yellow or white circle, unticked box, cross, red 'won't complete' or repeat icon, where the item reappears in the next plan. Dropped: blue 'abandoned', or not done and not carried forward. Unknown: a retro exists but the status cannot be read; these go to human review. No retro: the team posted no retro for that sprint; these are excluded from the metric and counted separately. Items are matched across sprints by normalised title plus link, so a carried-over item stays one item.

## Past cases to replay

Items that missed three or more sprints in a row (picked by code):

- ClickHouse: "Clean up secrets" (sprints 1, 2, 3, 4, 5: dropped, slipped, slipped, slipped, slipped)
- ClickHouse: "Event deletion in the app" (sprints 2, 3, 4, 5, 6: slipped, slipped, slipped, slipped, slipped)
- Ingestion: "Capture V1: Refactor the backend SDKs with v1-only capture" (sprints 1, 2, 3, 4, 5: slipped, slipped, slipped, slipped, slipped)
- Ingestion: "Capture V1: Update docs, specs and runbooks" (sprints 2, 3, 4, 5, 6: dropped, dropped, slipped, slipped, slipped)
- Ingestion: "Capture fallback: Implement selective Kafka config in capture" (sprints 3, 4, 5, 6, 7: dropped, slipped, slipped, dropped, dropped)
- Ingestion: "Capture fallback: Verify Kafka topic existence on startup" (sprints 3, 4, 5, 6, 7: dropped, dropped, dropped, dropped, dropped)
- ClickHouse: "CH Short Lived Auth" (sprints 1, 2, 3, 4: slipped, slipped, slipped, slipped)
- ClickHouse: "Backfill all data, setup ingestion on test cluster for new schema" (sprints 1, 2, 3, 4: dropped, slipped, slipped, slipped)
- ClickHouse: "Migrations integration" (sprints 2, 3, 4, 5: slipped, slipped, slipped, dropped)
- Cloud Foundations: "Vendor negotations" (sprints 1, 2, 3, 4: slipped, slipped, partial, partial)
- Cloud Platform: "Deployments - explore analysis templates more and test with our synthetic service" (sprints 1, 2, 3, 4: slipped, slipped, slipped, slipped)
- Cloud Platform: "Rollout docker terraform provider for docker hub admin" (sprints 2, 3, 4, 5: slipped, slipped, slipped, slipped)

Use the 12 past cases from four teams: ClickHouse (5), Ingestion (4), Cloud Platform (2) and Cloud Foundations (1). Each is an item that missed 4 to 5 sprints in a row within sprints 1 to 7. Replay sprint by sprint, giving the engine only what existed at that point. Pass criteria: (1) each item appears on the drafted at-risk list by its second consecutive miss, before the 4th or 5th; record the lead time. (2) The item is tracked as one item across sprints, including the 'Capture V1' and 'Capture fallback' families that share prefixes. (3) Parser check: several items read as 'dropped' and then reappear, e.g. 'Clean up secrets' and 'Capture V1: Update docs, specs and runbooks'. Hand-check those retros and fix the dropped-versus-slipped rules. (4) 'Vendor negotations' shows that partial is scored as not kept. (5) The deployment lead and the relevant team review the drafted nudges for tone. Nudges must name the team and item, never a person, and must propose a smaller next step or an explicit drop rather than blame. These cases were chosen by code and contain only misses. Add a control set of kept items from the same teams to measure false alarms before go-live. Also hand-check a sample of the 534 model-derived statuses against the retros.

## Draft approval policy

```yaml
mode: shadow
scope:
  teams: all_teams_with_sprint_comments  # confirm list and renamed teams with customer
  sources_read: [sprint_planning_issues, retros, pull_requests, linked_issues, team_pages]
  sources_never_read_in_shadow: [slack]
checkpoints:
  - name: sprint_start
    when: team plan comment posted on new sprint issue
    engine: parse commitments, score carry-overs, draft at-risk list
  - name: mid_sprint
    when: day 7 of 14
    engine: refresh risk from linked PRs and issues, draft nudges
  - name: sprint_end_retro
    when: retro posted on next sprint issue
    engine: record outcomes, compute metric, queue unknowns for human review
actions:
  draft_at_risk_list:
    allowed: true
    requires_human_click: false
    visibility: private_draft_store
  draft_nudge:
    allowed: true
    requires_human_click: false
    visibility: private_draft_store
  label_outcome_unknown_for_review:
    allowed: true
    requires_human_click: false
    visibility: private_draft_store
  post_comment_on_sprint_issue:
    allowed: false  # shadow mode
    requires_human_click: true  # when enabled later
  post_slack_message:
    allowed: false
    requires_human_click: true
  edit_plan_or_retro_or_status:
    allowed: false
  assign_or_reassign_work:
    allowed: false
rules:
  - nothing public is posted without explicit human approval
  - address teams and items, never individuals
  - treat mid-sprint reprioritisation as legitimate, not as failure
  - never suggest planning fewer items to raise the metric
approvers:
  shadow_review: deployment_lead
  go_live_public_actions: customer_named_approver  # open question
```

## Goal metric

Metric: commitment delivery rate. Formula: kept ÷ (kept + partial + slipped + dropped), per team per sprint and rolled up across teams. Unit: percent of resolved commitments. Baseline from parsed data: 732 ÷ 1,555 ≈ 47%. Excluded: items with no retro (536), items whose outcome is unknown until a human resolves them (285), quarterly goals, legends, support rotation lines and retro PR lists. Dropped stays in the denominator by default so the engine cannot win by encouraging drops. This needs the customer's confirmation. Guardrails, reported next to the metric and blocking any 'improvement' that breaks them: (1) planned commitments per team per sprint must not fall more than 20% below the team's trailing 4-sprint median (a proposed threshold); (2) the share of team-sprints with a retro must not fall, because skipping retros would hide misses; (3) the share of items with links should not fall.

## Open questions for the first meeting

- The handbook says both 'every week' and two-week iterations. The issues are two-weekly. Do any teams run weekly sprints inside one issue?
- Should a deliberate mid-sprint drop or reprioritisation count against delivery, or be excluded if the team says so in the retro?
- Is a commitment delivered when the PR is merged, when it is deployed, or when a feature flag is lifted?
- Are some team labels the same team? Examples: 'Self-Driving' vs 'Self-driving', 'Workflows' vs 'Workflows (WIP)', and 'Data Fools' / 'Data Tools' / 'Data Modeling'. Which teams are in scope?
- Would teams adopt one status legend (e.g. the coloured circles) to cut the 285 unknown outcomes?
- How should the 536 items with no retro be handled? Should the engine draft a reminder asking the team for a retro?
- Who approves nudges and at-risk lists at go-live? Is it the team lead, someone else, or the deployment lead?
- After shadow mode, may the engine comment on the public sprint issue, or only send private messages? Is Slack in scope at all?
- How are stretch items, side quests and support hero work marked in plans, so they can be excluded?
- Is there any planning data outside the public GitHub issues, such as private boards, that we would miss?

## Evidence from the public handbook

- "PostHog works in two week iterations." (https://posthog.com/handbook/engineering/development-process): Sprint cadence and the unit of measurement.
- "be concrete and probably achievable in 2 weeks" (https://posthog.com/handbook/engineering/development-process): A commitment is concrete work sized to one sprint.
- "It's up to you to then decide to work on that as opposed to what was agreed in the planning session." (https://posthog.com/handbook/engineering/development-process): Mid-sprint reprioritisation is sanctioned, so nudges must not treat it as failure.
- "Link the PR to the issue it solves, and add a clear description of what the PR does and how to test it." (https://posthog.com/handbook/engineering/development-process): PRs and linked issues can be read as progress evidence.
- "Use counter metrics where needed (X happens, but Y shouldn't happen)" (https://posthog.com/handbook/company/goal-setting): Pairing the delivery rate with a planning-volume guardrail.
- "If your team is consistently missing objectives, they are too hard or possibly the wrong objectives for PostHog/your team." (https://posthog.com/handbook/company/goal-setting): Repeated misses are framed as a planning signal, not individual blame.

Quotes removed because they were not found on the page: 0.
