# ADR-0004: Daily sync trigger — pull-based scheduled workflow in the Hub

Status: Accepted (the owner delegated the choice of the least-privilege design on 2026-11-25; not yet run live) · Date: 2026-11-25

## Context

[ADR-0003](0003-visual-developer-atlas-scope.md) D2 asks for one daily batch after merges to the platform's `main`
and one rolling docs PR per day in this repository. On 2026-11-25 the owner allowed a platform-side trigger and asked
for the least-privilege design, with a pull-based job in the Hub evaluated first: `hjung3113/analytics-platform` is
public, so a scheduled workflow here can read merged `main` without a token and without a change in the platform
repository. A workflow or GitHub App on the platform side is added only if pull cannot meet D2.

## Decision

Use a **scheduled workflow in `hjung3113/knowledge-hub`** (`schedule` plus `workflow_dispatch`) that pulls the
platform's merged `main`. Nothing is added to the platform repository: no workflow, no secret, no App installation.

The workflow has five jobs with separate privileges. `scripts/check_workflows.py` enforces the split statically
against `.github/workflow-policy.json` in CI.

| Job | Token permissions | Secrets | Reads the platform repo | Does |
| --- | --- | --- | --- | --- |
| `inspect` | `contents: read` | none | yes, as data | Resolves the merged SHA range, regenerates snapshots, exports source bundles and emits an independent evidence digest |
| `key-check` | none | `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` | no | Emits key-presence flags without checking out code or making requests |
| `reserve` | `contents: write` | none | no | Checks inspected evidence and both budgets, then pushes the draft and review reservations to `sync-journal` |
| `draft` | `contents: read`, `pull-requests: read` | `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` | no | Finds open batch branches and checks inspected evidence and the fresh remote reservation before each request. Validates proposals and verdicts |
| `publish` | `contents: write`, `pull-requests: write` | none | no | Validates the separate handoff against inspection and reservations, appends settlements, reconciles open proposals using the commit graph, and gates the proposed docs tree |

Rules that hold across the jobs:

- The platform tree is fetched without any platform credential (anonymous HTTPS, or a checkout with
  `persist-credentials: false`) and read through Git plumbing only. No platform script, dependency install or build
  runs in any job. Hub tooling runs from the Hub's default branch.
- The head revision is taken from the platform's `main` ref at run time. A `workflow_dispatch` input that names a
  revision is accepted only if it is an ancestor of that ref, and it reaches scripts through `env`, never through
  inline expression expansion.
- The base revision is the revision the committed snapshots in `atlas/snapshots/` describe, so each batch compares
  the merged range with what the docs were last verified against.
- No job holds a model key and a write token together. `draft` cannot write to the repository; `publish` cannot call a
  provider and treats the `draft` artifacts as untrusted input that must pass every gate again.
- The `docs-sync/*` branches are reserved for the workflow. `reserve` writes to `sync-journal` only. `publish`
  writes to `sync-journal` and `docs-sync/<batch date>` (the rolling docs PR branch). Both use ordinary fast-forward
  pushes or branch creation. See the [usage journal contract](../contracts.md#5-usage-journal).
- The batch key is the source repository plus the batch date. Provider jobs use the document ID, full input hash
  and stage across batch dates. Only the attempt that reserved a job can call it. Unsettled reservations count
  toward both budgets and prevent repeat requests. A settlement replaces its reservation only after the amount
  matches the pinned price for reconstructable usage or covers the reserve when usage cannot be reconstructed.
  Runs are serialized with a workflow-level `concurrency` group.
- A missing provider key, `EXTERNAL_LLM_ENABLED` other than `true`, or an exhausted budget ends `draft` successfully
  with one clear log line; the run still reports the impact analysis.

Several schedule ticks per day map to the same batch date, which is how later merges on the same day refresh the
same docs PR. Unchanged or unaffected ticks cost no model call.
After a `skip`, a `hold`, or a projection that matches Hub default, the publisher closes proposals at the same
platform SHA or an ancestor and keeps their branches. Each closure requires the live Hub default-branch head
to match the Hub commit used for inspection. The inspect job exports only the Git commit objects needed
for the publisher to compare source revisions. [Sync artifact contract](../contracts.md#daily-sync-artifact)

## Options compared

| | A. Pull: scheduled workflow in the Hub (chosen) | B. Platform workflow sends `repository_dispatch` to the Hub | C. GitHub App on both repositories |
| --- | --- | --- | --- |
| Change in the platform repo | None | A workflow, through that repo's issue → PR → CI process | App installation; a workflow too if the App token is minted there |
| Credential outside the Hub | None | A token that can write to the private Hub, stored as a secret of a public repository | The App private key, wherever the token is minted |
| Credential in the Hub | The workflow `GITHUB_TOKEN`, scoped per job | The same, plus the receiving workflow must distrust the payload and re-verify through the API | The App key as a Hub secret |
| Meets D2 daily batch | Yes: daily ticks, range from the last verified revision | Yes, but the event arrives per merge and still has to be batched | Yes |
| Same-day refresh of the docs PR | Later ticks or a manual run | Each merge event | Each merge event or tick |
| Latency after a merge | Up to the tick interval, plus schedule delay | Minutes | Minutes |
| Platform PR CI cost | None | A job on every push to `main` (about 1,200 merges per month) | None if the Hub mints the token |
| Owner setup | One repository setting (below) | Create and rotate a cross-repo token; platform PR | Create, install and maintain the App |

Option A needs no credential beyond the Hub's own token and no platform change, and D2 asks for a daily batch, not
per-merge latency, so the faster trigger of B and C buys nothing D2 requires. B places a Hub-write credential in a
public repository's secrets. C is the heaviest setup. **Pull meets D2, so no platform-side workflow or App is added.**

## What was verified, and how

| Claim | Status | Evidence |
| --- | --- | --- |
| The platform's `main` can be read from this repository's tooling without a platform-side change | verified | `git ls-remote https://github.com/hjung3113/analytics-platform refs/heads/main` returned `c3ccd4716858126bde6f3efd3123db62747632bc` on 2026-11-25; the repository is public |
| A pull request opened with `GITHUB_TOKEN` gets its `pull_request` runs in an approval-required state, which a user with write access approves; `workflow_dispatch` and `repository_dispatch` events always create runs | verified in documentation, not run | [GitHub docs: `GITHUB_TOKEN`](https://docs.github.com/en/actions/concepts/security/github_token) |
| `GITHUB_TOKEN` can create pull requests only when "Allow GitHub Actions to create and approve pull requests" is on; it is off by default for personal accounts | verified in documentation | [GitHub docs: Actions settings for a repository](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository) |
| That setting is off in this repository and the default token permission is read | verified | `gh api repos/hjung3113/knowledge-hub/actions/permissions/workflow` returned `default_workflow_permissions: read`, `can_approve_pull_request_reviews: false` on 2026-11-25 |
| Scheduled runs happen only on the default branch, can be delayed under load and can be dropped; the 60-day auto-disable applies to public repositories | verified in documentation | [GitHub docs: `schedule`](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) |
| A workflow can be started manually only when its file is on the default branch | verified in documentation | [GitHub docs: manually running a workflow](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow) |
| Branch protection is unavailable for this private repository on the current plan | verified | `gh api repos/hjung3113/knowledge-hub/branches/main/protection` returned HTTP 403 "Upgrade to GitHub Pro or make this repository public" on 2026-11-25 |
| The repository has no Actions secrets | verified | `gh secret list -R hjung3113/knowledge-hub` returned nothing on 2026-11-25 |
| Which fine-grained permission `repository_dispatch` needs on the target repository | unknown | The REST reference names only the classic `repo` scope. It bears only on rejected option B |
| The workflow's privilege split | verified offline | `scripts/check_workflows.py` and its fixtures; a synthetic three-job workflow passes and one violating variant per rule fails |
| The live schedule, the anonymous fetch on a hosted runner, and docs PR creation by the workflow | not verified | Needs the workflow on `main` and the setting below; scheduled and manual runs do not exist before that merge |

## Consequences

- **Owner action before the first live run:** turn on "Allow GitHub Actions to create and approve pull requests" in
  the Hub's Actions settings. Until then `publish` pushes the `docs-sync/<date>` branch, cannot open the PR, and
  prints a compare link in the run summary. If a maintainer opens the PR from that link, the workflow refreshes
  and reconciles it the same way it handles a PR opened by the bot.
- CI on the bot's docs PR waits for a maintainer to approve the run. `publish` also runs every gate itself before it
  pushes, so an unapproved CI run does not mean an unchecked branch. Approval and merge stay human decisions.
- `main` cannot be protected by GitHub on the current plan. "No push to `main`" is enforced by the publisher's own
  branch check and its tests, and by the workflow policy check, not by the platform.
- Schedule ticks can be late or dropped. A dropped tick is recovered by the next one because the range always starts
  at the last verified revision. A day with no successful tick has no docs PR for that date; the next day's batch
  covers the whole range.
- The workflow checker treats case-insensitive dot access and quoted bracket keys as equivalent for object
  properties. It accepts an unsigned decimal integer in brackets only below `github.event.<property>`, the
  webhook payload, which is the one place the contexts hold arrays (for example `github.event.commits[0].id`),
  and it continues resolving properties after the index. The checker has no webhook schema, so it does not
  tell a payload array from a payload object. Integer indexes anywhere else (`github[0]`, `github.event[0]`,
  `needs[0]`, `steps.<id>.outputs[0]`, `secrets[0]`), a quoted number in the payload, dynamic selectors,
  wildcard filters and references to the whole `secrets` context are rejected. Direct `run:` interpolation of
  GitHub event and branch inputs, workflow inputs, and step and job outputs is forbidden, indexed or not. Pass
  those values through `env:` and read them as shell variables.
- The workflow check is static and reads only the workflow files. Review the scripts they call for behavior such
  as fetching another repository.
- Unknown until measured: the Actions compute a daily run uses on a private repository, and how often ticks are
  delayed or dropped.

## Reopen conditions

- The platform repository becomes private: keep pull, and add a read-only credential for the Hub (an App installation
  with contents read on the platform).
- Documentation must follow a merge within minutes, or a week of measured runs shows scheduled ticks are too
  unreliable: add a platform-side `repository_dispatch` sender (option B) and record the credential design first.
- Required status checks or bot identity become necessary, for example after branch protection is available: replace
  `GITHUB_TOKEN` in `publish` with a Hub-only GitHub App token (contents and pull requests write on the Hub alone).
