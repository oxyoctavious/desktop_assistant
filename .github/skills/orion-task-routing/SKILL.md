# ORION Task Routing Engineer

Use this skill for Phase C and for future changes to task complexity classification or model capability routing.

Read these references first:

- `../../../docs/ORION_AI_ORCHESTRATION_DEVELOPMENT_GUIDE.md`
- `../../../docs/ORION_AI_ORCHESTRATION_INTEGRATION_PLAN.md`
- `../../../docs/ORION_CURRENT_ARCHITECTURE.md`
- `../../skills/orion-ai-orchestration-engineer/SKILL.md`
- `../../skills/orion-core-engineer/SKILL.md`

## Phase C Goal

Add deterministic task classification and routing after O.R.I.O.N's existing zero-token and privacy-sensitive routes, but before a provider call.

Do not replace `LunaAssistant.handle_input()` or `LocalRouter.route()`. Routing is an additional decision layer for requests that genuinely need a model.

## Routing Inputs

A route decision should receive only bounded, explicit inputs:

- Task type: chat, coding, math, summarization, tool use, vision, research
- Complexity: simple, medium, complex
- Capability needs: tools, vision, long context, structured output
- Privacy level: local-only or cloud allowed
- Latency preference
- Cost/budget preference
- Active model/provider availability

Do not infer privacy or credential handling from free-form text alone.

## Routing Outputs

Every routing result should include:

- Primary provider
- Primary model
- Ordered compatible fallbacks
- Requested token budget
- Privacy decision
- Classification reason
- Whether tools or vision are enabled

The result should be inspectable for logs and tests.

## Classification Rules

Start with deterministic patterns and metadata. Use machine learning only after the deterministic system is verified.

Examples:

- Local time, date, math, tasks, notes, identity, and system operations stay local.
- PIN, password, lock, shutdown, restart, and deletion requests stay blocked or deterministic.
- Coding and tool requests require tool-capable models.
- Screen/camera requests require vision-capable models.
- Large local-document requests require an appropriate context limit.
- General chat may use the configured default route.

Never route a sensitive request to a cloud provider solely because its model is faster or cheaper.

## Compatibility

Preserve these existing behaviors:

- `LunaBrain.ask()`
- `LunaBrain.ask_vision()`
- `AIOrchestrator.respond()`
- `ToolRegistry.select_schemas()`
- Existing provider resolution and cache behavior
- Existing `LUNA_*` configuration variables

Custom model IDs must remain valid even when absent from the registry.

## Integration Points

Recommended call order:

```text
LunaAssistant
  -> deterministic local routes
  -> privacy policy
  -> task classifier
  -> routing policy
  -> provider registry
  -> provider adapter
  -> optional tool orchestrator
```

Do not add provider calls inside `TaskClassifier`.

## Testing

Use fake providers and temp SQLite databases.

Test:

- Local routes bypass classification
- Sensitive routes bypass cloud routing
- Coding route selects tools
- Vision route selects vision capability
- Long-context route respects context limits
- Unknown task falls back to default chat route
- Budget/privacy constraints remove providers
- Custom model IDs remain supported
- Routing result is deterministic

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Acceptance

Phase C is complete only when:

- Existing local behavior remains unchanged.
- Routing decisions are explicit and testable.
- Privacy constraints cannot be bypassed.
- Tool and vision capability are enforced.
- Context limits are considered.
- Existing suite remains green.

