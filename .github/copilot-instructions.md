# Git workflow instructions

Always follow [Luna Git Workflow](GIT_WORKFLOW.md).

Immediately after a feature is created and verified, raise or update its pull request to `dev`.
Immediately after a bug is fixed and verified, raise or update its pull request to `dev`, unless a direct-main production fix was explicitly approved.
Do not defer PR creation for later work or unrelated tasks.

Before implementing a feature:

1. Ensure `dev` is the source branch.
2. Create `feature/<short-feature-name>`.
3. Implement and test the feature.
4. Create a PR to `dev`.
5. Later create a PR from `dev` to `main` with exactly one release label:
   `release:major`, `release:minor`, `release:patch`, or `release:none`.

Before fixing a bug:

1. Start from `dev`.
2. Create `bugfix/<short-bug-name>`.
3. Add or run a reproduction test.
4. PR the fix to `dev`.
5. Bring it to `main` using the normal dev-to-main PR, or use a direct-main PR only when the user explicitly requests or approves a direct production fix.
6. Add `release:patch` to either PR into `main`.

Never push feature or bug-fix branches directly to `main`. Never merge untested code. Never rewrite shared history.
