# Luna Git Workflow

This policy applies to every code change made in this repository.

## Branches

- `main` is production/release code.
- `dev` is the integration branch for completed features and bug fixes.
- Feature work starts from `dev` and uses `feature/<short-feature-name>`.
- Bug fixes start from `dev` and use `bugfix/<short-bug-name>`.
- Documentation-only work may use `docs/<short-topic-name>`.

## Immediate Pull-Request Rule

As soon as a feature implementation is complete and verified, immediately create or update the pull request targeting `dev`.

As soon as a bug fix is complete and verified, immediately create or update the pull request targeting `dev`, unless the user explicitly approved a direct production fix targeting `main`.

Do not wait for later feature work, unrelated changes, or a separate reminder to open the PR. A pull request is required before moving on to another task.

Examples:

- `feature/continuous-voice-mode`
- `feature/openjarvis-vision`
- `bugfix/microphone-transcript`
- `docs/git-workflow-policy`

## Feature Workflow

1. Start from the latest `dev`.
2. Create `feature/<short-feature-name>`.
3. Implement the feature and add focused tests.
4. Run `pytest -v` and the relevant build/check commands.
5. Open a pull request from the feature branch into `dev`.
6. Merge only after checks pass.
7. Push the merged `dev` branch.
8. Open a pull request from `dev` into `main`.
9. Add the release label/tag to that PR:
   - `release:major`
   - `release:minor`
   - `release:patch`
10. Merge into `main` only after tests pass.

Features normally use `release:minor` unless they are breaking changes, in which case use `release:major`.

## Bug-Fix Workflow

1. Start from the latest `dev`.
2. Create `bugfix/<short-bug-name>`.
3. Add a reproduction test when practical.
4. Implement and verify the fix.
5. Open a pull request from the bug branch into `dev`.
6. Merge the fix into `dev` after checks pass.
7. Open a pull request from `dev` into `main`.
8. Add `release:patch` to the PR into `main`.
9. Merge into `main` after checks pass.

For a direct production fix, use the bug-fix branch and open a pull request directly into `main`. Always bring the fix back into `dev` afterward and add `release:patch` to that direct-main PR.

## Pull-Request Labels

Every pull request into `main` must have exactly one release label:

- `release:major` — breaking change
- `release:minor` — feature
- `release:patch` — bug fix or performance fix
- `release:none` — documentation or non-release change

Conventional Commit subjects remain required:

- `feat:` for features
- `fix:` or `perf:` for fixes/performance
- `feat!:` or `fix!:` for breaking changes
- `docs:` or `chore:` for non-release work

## Merge and Push Rules

- Never commit or push directly to `main` except for an explicitly approved direct bug-fix PR.
- Never merge untested code into `dev` or `main`.
- Use merge commits or PR merge commits; do not rewrite shared branch history.
- Delete the temporary feature or bug-fix branch after the PR is merged.
- Push `dev` and `main` through GitHub pull requests, not ad-hoc local merges.
- Keep `.env`, credentials, model files, logs, caches, and local databases out of commits.

## Pre-Merge Checklist

- [ ] Branch name follows `feature/`, `bugfix/`, or `docs/`.
- [ ] Tests pass.
- [ ] Focused tests cover the changed behavior.
- [ ] README/help documentation is updated if behavior changed.
- [ ] No secrets or local runtime files are included.
- [ ] PR target is `dev` or `main` according to the workflow.
- [ ] PR into `main` has exactly one release label.
