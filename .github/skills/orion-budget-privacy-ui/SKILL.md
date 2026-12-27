# ORION Budget, Privacy, and Usage UI Engineer

Use this skill for Phases F and G: usage dashboards, cost tracking, budgets, privacy controls, provider toggles, and integration settings UI.

Read these references first:

- `../../../docs/ORION_AI_ORCHESTRATION_DEVELOPMENT_GUIDE.md`
- `../../../docs/ORION_AI_ORCHESTRATION_INTEGRATION_PLAN.md`
- `../../../luna/memory.py`
- `../../../luna/renderer_bridge.py`
- `../../../renderer/src/main.js`
- `../../skills/orion-windows-safety-and-tests/SKILL.md`

## Scope

This skill covers additive usage and privacy features. It does not authorize account integrations or external service connectors before their exact permissions and data flows are approved.

## Usage Ledger

Additive SQLite data should track:

- Provider
- Model
- Route reason
- Prompt/completion/total tokens
- Confirmed or estimated cost
- Latency
- Retry count
- Fallback count
- Privacy classification
- Cache hit
- Timestamp

Preserve existing `usage_stats` semantics and migrate additively.

Do not store:

- API keys
- PINs
- Prompt text
- Tool arguments
- Clipboard text
- Document text
- Personal memory text

## Budget Rules

Support later configuration for:

- Session limit
- Daily limit
- Provider limit
- Model limit
- Hard or soft limit behavior

A budget check must happen before provider request creation. Cached and local-only requests should not consume provider budgets.

Confirmed provider-reported usage is preferable to estimates. If cost estimates are used, label them clearly.

## Privacy Rules

Minimum privacy modes:

- Local-only
- Cloud fallback allowed
- Provider-specific allow/deny
- Explicit external lookup consent

Privacy decisions must cover:

- Personal and professional memory
- Local files and Office documents
- Clipboard contents
- Web lookup data
- Tool output
- Provider/model routing

Never fall back across a privacy boundary. Never send sensitive authentication or destructive action text to a provider.

## UI Rules

The renderer is a presentation layer. Provider credentials and usage policy logic remain in Python.

Use the existing loopback WebSocket bridge for provider-neutral events.

The UI may show:

- Active provider/model
- Local versus external route
- Session/daily usage
- Cache hits
- Budget status
- Provider enabled/disabled state
- Failure reason
- Privacy mode

The UI must never receive API keys or unredacted prompt/tool content.

## Integration Settings

Each external integration must have an independent setting.

An integration toggle must:

- Stop that integration's use
- Preserve local features
- Display connection state
- Display non-secret failure reasons
- Keep credentials outside UI bundles

Do not add a connector merely because provider support exists. Confirm exact service, permissions, and data flows first.

## Testing

Test:

- Additive SQLite migration
- Existing usage command compatibility
- Session/daily/provider totals
- Hard budget stop
- Soft budget warning
- Cache hit
- Local-only mode
- Cloud fallback denial
- Provider toggle
- Privacy leak prevention
- Renderer event payload
- Missing provider configuration

Use temp databases and fake providers. Keep tests offline.

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Acceptance

Phase F or G is complete only when:

- Existing usage behavior remains backward-compatible.
- No secrets or prompt content enter logs or SQLite.
- Budget checks happen before provider calls.
- Privacy policy cannot be bypassed.
- UI receives provider-neutral events only.
- Local-only operation remains functional.
- Focused tests and full suite pass.
