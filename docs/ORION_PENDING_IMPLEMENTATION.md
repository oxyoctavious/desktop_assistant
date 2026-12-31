# O.R.I.O.N Pending Implementation Backlog

## Purpose

This document lists verified implementation work that remains after the AI orchestration roadmap phases A through G. It is not a claim that the items are complete.

Status values:

- **Not implemented**: No repository implementation exists.
- **Partial**: Foundations exist, but the feature is incomplete.
- **Needs verification**: Code exists, but end-to-end runtime verification is not complete.

## 1. API Key Management and Rotation

**Status:** Partial — vault, import, HUD SETTINGS keys section, and same-provider rotation landed; OS store is Windows Credential Manager with an in-memory fallback. End-to-end PC verification is still item 2.

Current behavior requires provider API keys to be set through environment variables or the existing `.env` configuration.

Required implementation:

- A settings sidebar for provider API-key entry.
- One-time import from `.env`, text, or JSON files.
- Multiple API keys per provider.
- Automatic key rotation.
- Retry the next key on quota, rate-limit, authentication, or temporary provider errors.
- Masked key display.
- Add/edit/delete/enable/disable provider keys.
- Provider-level key order.
- Secret storage in Windows Credential Manager or another OS credential store.
- Keep secrets out of SQLite, renderer payloads, logs, and exported settings.

Recommended provider variables:

```env
NVIDIA_API_KEYS=key-1,key-2
GROQ_API_KEYS=key-1,key-2
OPENAI_API_KEYS=key-1,key-2
GEMINI_API_KEYS=key-1,key-2
HUGGINGFACE_API_KEYS=key-1,key-2
```

Preferred import format:

```env
NVIDIA_API_KEY_1=nvapi-key-one
NVIDIA_API_KEY_2=nvapi-key-two
GROQ_API_KEY_1=gsk-key-one
GROQ_API_KEY_2=gsk-key-two
```

Acceptance criteria:

- A user can add several keys without repeatedly editing source files.
- Keys can be imported from a selected file or pasted into a secure sidebar.
- Plaintext keys are removed from memory after secure storage where practical.
- API calls use only enabled keys.
- Quota/rate-limit failures rotate to another key.
- Existing `.env` and environment-variable configuration remains compatible.
- No secret value appears in SQLite, WebSocket events, UI DOM, logs, or source control.

## 2. End-to-End Windows Runtime Verification

**Status:** Partial — automated Windows HUD E2E suite landed in `tests/test_windows_runtime_e2e.py`; live WebView2 window open/close is still a manual check.

The repository contains implementations for startup, voice, TTS, and desktop launch, but the complete target-PC flow has not been fully verified.

Required verification:

- Clean application startup.
- Clean application shutdown.
- Native WebView2 launch.
- Browser fallback launch.
- Node/Vite dependency startup.
- Python/WebSocket bridge startup.
- Text query round trip.
- Microphone capture.
- Speech recognition.
- Edge TTS.
- Windows SAPI fallback.
- pyttsx3 fallback.
- Wake-word activation.
- Timer and reminder notifications.
- Particle-orb states.
- Missing microphone behavior.
- Missing TTS output behavior.
- Missing provider credentials behavior.
- Port conflict recovery.
- Browser and native-window reconnection.

Acceptance criteria:

- The complete text and voice flows work on the target Windows PC.
- Missing optional dependencies produce actionable errors.
- No silent startup or shutdown failures.
- Existing local commands remain available without an AI provider.

## 3. Study and Learning Workflows

**Status:** Implemented — `luna/study.py` SQLite topics/quiz/cards/progress, HUD STUDY drawer, and voice/text commands. Provider JSON enrichment is optional; offline local outlines still work.

Required implementation:

- Study view or entry point.
- Topic explanation flow.
- Guided follow-up questions.
- Quiz generation.
- Flashcard generation.
- Saved study topics.
- Saved answers and progress.
- Resume after restart.
- Local SQLite persistence.
- Offline behavior for local commands.
- AI-provider requirement messaging.

Acceptance criteria:

- Study data survives restart.
- Quiz and flashcard progress remain local.
- Study features do not require cloud access unless explicitly selected.
- Existing memory contexts remain compatible.
- Provider usage and privacy rules are respected.

## 4. Integration Settings and Service Connectors

**Status:** Partial — SETTINGS Integrations framework landed (`luna/integrations.py`). Candidate connectors (calendar, mail, cloud drive, external tasks, external notes) can be enabled independently, show status/privacy/disclosure, and store credentials in the OS vault. No live service is approved yet, so `may_use()` stays false and nothing is sent.

Required implementation:

- Integrations settings view.
- Independent provider/connector enablement.
- Connection status.
- Non-secret connection preferences.
- Credentials through OS credential storage or environment configuration.
- Independent disable behavior.
- User-visible failure reasons.
- Privacy and permission summaries.

Exact services, permissions, and data flows must be approved before implementation.

Candidate integrations:

- Calendar.
- Mail.
- Cloud drive.
- External task services.
- External note services.

Acceptance criteria:

- Disabling an integration leaves local features operational.
- No credential is exposed in UI bundle or SQLite.
- Each connector has separate enablement and permission state.
- External data sent is disclosed to the user.

## 5. Source Provenance and Source Badges

**Status:** Implemented — `luna/provenance.py` attaches a sanitized `sources` list on assistant replies; the HUD TRANSCRIPT renders FILE / NOTES / WEB / MODEL / CACHE / MEMORY badges.

Required implementation:

- Source badge for local files.
- Source badge for local knowledge search.
- Source badge for web lookup.
- Source badge for provider-generated knowledge.
- Source badge for cached answers.
- Source badge for remembered facts.
- A consistent source payload in assistant responses.
- Renderer display for source metadata.

Acceptance criteria:

- Answers derived from local files identify the file/source.
- Web-derived answers identify the web lookup source.
- Cached/provider-only answers are distinguishable.
- Source metadata is provider-neutral and cannot embed executable content.

## 6. Sensitive Tool Confirmation UI

**Status:** Partial — HUD confirmation dialog, session-tied pending actions, timeout, and audit outcomes landed for app launches, coding mode, and authenticated lock/shutdown/restart. Future connectors still need the same gate.

Backend permission types and tool audit behavior exist, and the HUD now has a confirmation flow for sensitive local actions.

Required implementation:

- Confirmation view or dialog.
- Confirm/cancel decision.
- Pending tool action details.
- Timeout or cancellation behavior.
- Confirmation tied to action and session.
- Audit outcome for confirmation/denial.
- Restriction for sensitive system and integration actions.

Acceptance criteria:

- Sensitive actions are not executed without explicit confirmation.
- Confirmed actions remain bounded and auditable.
- Rejected actions do not continue a tool plan.
- PIN and credential values are never displayed.

## 7. Office File Editing and Legacy Formats

**Status:** Implemented — bounded `.xlsx`/`.docx` create and edit with PREPARE vs EXECUTE, HUD/voice confirmation, and timestamped backups. Legacy `.xls`/`.doc` stay rejected until a library and platform behavior are approved. No Office COM or shell.

Required implementation:

- Separate PREPARE and EXECUTE permissions.
- Explicit user confirmation for writes.
- Add/create `.xlsx` and `.docx` operations.
- Controlled edit operations.
- Legacy `.xls` support if the required library and platform behavior are approved.
- Legacy `.doc` support if the required library and platform behavior are approved.
- Backup/version behavior.
- Invalid and damaged file handling.

Acceptance criteria:

- Read operations remain outside the write permission flow.
- No Office COM or shell action occurs without confirmation.
- Files outside `safe_files_dir` remain inaccessible.
- Writes are bounded and preserve a recoverable original.

## 8. API Cost and Pricing Display

**Status:** Implemented — `luna/pricing.py` list-price registry, SETTINGS usage dashboard, SYSTEM COST line, optional session/daily USD budgets. Token counts stay confirmed usage; money is always labeled estimated.

Required implementation:

- Provider/model pricing registry.
- Confirmed usage metadata.
- Estimated cost metadata.
- Currency display.
- Session/daily/provider cost totals.
- Clear estimate-versus-confirmed labeling.
- Optional provider cost budgets.
- Usage dashboard UI.

Acceptance criteria:

- Costs are not fabricated or presented as billing confirmations.
- Pricing can be updated without changing provider routing code.
- Cache hits remain separate from provider cost.
- Budget checks occur before provider requests.

## 9. Provider Settings UI

**Status:** Partial — HUD SETTINGS sidebar, save/reset, and runtime overlay landed; end-to-end PC verification is still item 2.

Privacy and budget settings exist in configuration, local commands, and the HUD settings sidebar.

Required implementation:

- Provider list and enabled/disabled controls.
- Active provider/model display.
- Privacy mode control.
- Session/daily budget controls.
- Retry and fallback settings.
- API-key import/manage UI.
- Connection status.
- Masked credential management.
- Usage summary.
- Save/reset behavior.

Acceptance criteria:

- Settings update runtime behavior without exposing credentials.
- Invalid configuration is reported clearly.
- Disabling a provider stops it from being selected.
- Local-only mode remains functional.
- Existing environment configuration remains supported.

## 10. Accessibility and UI Polish

**Status:** Partial

The Three.js HUD exists, but formal accessibility and polished settings/onboarding verification remains incomplete.

Required implementation:

- Keyboard-only interaction audit.
- Visible focus states.
- Text scaling support.
- Small-window layout support.
- Reduced-motion behavior verification.
- Loading and retry states.
- Readable voice/listening/thinking/speaking states.
- Onboarding and settings screens.
- Consistent error recovery.
- UI source labels.

Acceptance criteria:

- Core controls are keyboard accessible.
- Text remains readable at supported scaling.
- The HUD and fallback UI remain usable in small windows.
- Voice and provider errors are explicit.
- Loading and completion states are distinguishable.

## 11. Architecture Cleanup and Naming

**Status:** Partial

O.R.I.O.N is the product name, but implementation identifiers remain mixed with `Luna`/`LUNA`.

Examples:

- `luna` Python package.
- `LunaAssistant`.
- `LUNA_*` environment variables.
- `data/luna.db`.
- Legacy wake phrases.

Recommended approach:

- Avoid a destructive rename unless compatibility work is separately approved.
- Introduce O.R.I.O.N-facing aliases gradually.
- Preserve old imports and environment variables during migration.
- Deprecate legacy names with compatibility warnings.
- Rename only after a migration and test plan.

Acceptance criteria:

- Public O.R.I.O.N names are consistent where practical.
- Existing users and environment variables remain compatible.
- No SQLite migration loses user data.
- Legacy wake phrases remain usable during deprecation.

## Implementation Priority

### Priority 1

1. API-key import, secure storage, and key rotation. *(partial in `luna/api_keys.py` + SETTINGS keys section)*
2. Provider settings sidebar. *(HUD SETTINGS drawer + `luna/provider_settings.py`)*
3. End-to-end Windows runtime verification. *(HUD E2E in `tests/test_windows_runtime_e2e.py`)*
4. Sensitive tool confirmation UI. *(HUD confirm dialog + `luna/confirmations.py`)*

### Priority 2

1. Source badges and provenance. *(HUD badges + `luna/provenance.py`)*
2. Provider cost display. *(HUD COST + `luna/pricing.py`)*
3. Integration settings framework. *(HUD SETTINGS + `luna/integrations.py`; no live connectors)*
4. Study workflows. *(HUD STUDY + `luna/study.py`)*

### Priority 3

1. Office writing and legacy formats. *(`.xlsx`/`.docx` write + confirmation; `.xls`/`.doc` not approved)*
2. Accessibility and UI polish.
3. Architecture naming cleanup.

## Implementation Rules

Every future phase should:

- Start from the latest `dev`.
- Create a dedicated feature or bugfix branch.
- Preserve existing functionality.
- Add focused tests.
- Run the full offline test suite.
- Update this backlog and relevant documentation.
- Open a separate PR to `dev`.
- Open a separate `dev`-to-`main` release PR when approved.
- Add exactly one `release:*` label to the release PR.

