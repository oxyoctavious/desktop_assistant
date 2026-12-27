# ORION Windows Safety and Testing

Use this skill for authentication, PIN handling, permissions, desktop automation, SQLite migrations, system actions, Office file handling, and test design.

Read these references first:

- `../../../docs/ORION_CURRENT_ARCHITECTURE.md`
- `../../../luna/auth.py`
- `../../../luna/permissions.py`
- `../../../luna/system_ops.py`
- `../../../luna/computer_agent.py`
- `../../../luna/tools.py`
- `../../../luna/memory.py`
- `../../../tests`

## Security Rules

- Never commit `.env`, API keys, PINs, databases, logs, caches, virtual environments, or model files.
- Use `hmac.compare_digest()` for PIN verification.
- Preserve session timeout and lockout behavior.
- Protected shutdown, restart, lock, and deletion-like actions require authentication.
- Keep unknown tools denied.
- Keep app launches allowlisted.
- Never accept arbitrary executable paths or shell commands from model output.
- Mark web, file, document, and clipboard evidence untrusted.
- Do not persist prompts, tool arguments, file text, clipboard content, or PINs in audit tables.

## Permission Boundaries

Use typed permission levels:

- READ
- PREPARE
- EXECUTE
- RESTRICTED

Before adding a tool:

1. Define its exact permission level.
2. Decide whether confirmation is required.
3. Validate its arguments.
4. Add metadata-only audit coverage.
5. Add a focused denial/failure test.
6. Add a success test with mocked OS hooks.

Do not grant broad shell or filesystem access to satisfy a feature.

## Safe File and Office Handling

- Resolve paths and enforce `safe_files_dir` containment.
- Bound file size and text length.
- XLSX/DOCX support must remain read-only unless a separate confirmed implementation phase is approved.
- Archive entry count and expanded size must remain bounded.
- Reject traversal, invalid XML, damaged archives, and unsupported formats with explicit errors.

## SQLite and Migration Rules

- Preserve existing user data.
- Use additive schema changes.
- Test migrations against copied legacy-style databases.
- Never delete or recreate user tables merely to add a column.
- Use bounded inserts/pruning and explicit contexts.
- Keep database writes behind existing stores unless an additive store is clearly needed.

## Testing Rules

Use pytest, temp paths, fake clocks, fake OS hooks, and fake provider clients.

Minimum tests for a change:

- Success behavior
- Denied behavior
- Invalid input behavior
- Failure behavior
- State cleanup or lockout behavior
- Migration behavior when persistence changes

Mock platform dependencies:

- `subprocess.Popen`
- `os.system`
- `ctypes` workstation lock
- `pyautogui`
- speech and TTS devices
- network lookups
- provider clients

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

The suite should remain offline and not spend API tokens.

## Windows Runtime Verification

When the target environment is available, verify:

- Microphone and TTS
- Native WebView2 or browser fallback
- App launch allowlist
- Volume/system controls
- Lock/shutdown/restart authentication
- Timer notifications
- Screen/camera capture
- Clean shutdown

Do not label those behaviors verified until an actual runtime check exists.

## Git Rules

- Confirm branch and uncommitted state before changes.
- Use `bugfix/<short-name>` for fixes and `feature/<short-name>` for features.
- Add reproduction tests before a bug fix when practical.
- Open PRs to `dev` immediately after verification.
- Never push untested code or rewrite shared history.
