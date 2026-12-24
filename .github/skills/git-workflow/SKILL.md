# Git workflow skill

Use this skill for every branch, commit, merge, push, and pull request in the Luna repository.

Read `.github/GIT_WORKFLOW.md` before Git operations.

## Immediate PR requirement

- As soon as a feature is complete and verified, immediately create or update the feature PR to `dev`.
- As soon as a bug is fixed and verified, immediately create or update the bug-fix PR to `dev`, unless a direct-main fix was explicitly approved.
- Do not postpone PR creation until later feature work or a later conversation.

## Feature rules

- Branch: `feature/<short-feature-name>` from `dev`
- Implement and test
- PR: feature branch -> `dev`
- PR: `dev` -> `main`
- Add exactly one release label to the PR into `main`
- Feature label: `release:minor`, or `release:major` for breaking changes

## Bug-fix rules

- Branch: `bugfix/<short-bug-name>` from `dev`
- Reproduce and test
- PR: bug branch -> `dev`
- PR: `dev` -> `main`
- Add `release:patch`
- Direct-to-main PR is allowed only for an explicitly requested direct production fix
- After a direct-main fix, bring the fix back into `dev`

## Required Git behavior

1. Confirm the current branch and dirty worktree before branch changes.
2. Preserve unrelated uncommitted work.
3. Never rewrite shared history.
4. Never push untested code.
5. Use Conventional Commit subjects.
6. Never commit secrets or ignored runtime files.
7. If creating a release PR, ensure exactly one `release:*` label is set.
