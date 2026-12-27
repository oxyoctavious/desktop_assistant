"""Focused tests for deterministic task classification and capability routing."""

from luna.ai import ModelMetadata, ModelRegistry
from luna.ai.routing import RoutingPolicy, TaskClassifier, TaskType
from luna.brain import LunaBrain
from luna.config import LunaConfig
from luna.memory import MemoryStore


def test_classifier_detects_specialized_tasks():
    classifier = TaskClassifier()

    coding = classifier.classify("Debug this Python code")
    tools = classifier.classify("Summarize the file", has_tools=True)
    vision = classifier.classify("Describe this screen", has_vision=True)
    chat = classifier.classify("Hello")

    assert coding.task_type == TaskType.CODING
    assert tools.task_type == TaskType.TOOL_USE
    assert "tools" in tools.capabilities
    assert vision.task_type == TaskType.VISION
    assert "vision" in vision.capabilities
    assert chat.task_type == TaskType.CHAT


def test_routing_policy_rejects_missing_tool_or_vision_capability():
    registry = ModelRegistry(
        (
            ModelMetadata(
                alias="chat-only",
                provider="ollama",
                model_id="chat-only:1",
                capabilities=("chat",),
            ),
        )
    )
    policy = RoutingPolicy(registry)
    classifier = TaskClassifier()

    tool_route = policy.route(
        "ollama",
        "chat-only:1",
        "ollama",
        "http://localhost:11434/v1",
        classifier.classify("Open the file", has_tools=True),
    )
    vision_route = policy.route(
        "ollama",
        "chat-only:1",
        "ollama",
        "http://localhost:11434/v1",
        classifier.classify("Describe image", has_vision=True),
    )

    assert not tool_route.allowed
    assert "tools" in tool_route.reason
    assert not vision_route.allowed
    assert "vision" in vision_route.reason


def test_routing_policy_allows_custom_model_with_unknown_capabilities():
    policy = RoutingPolicy(ModelRegistry.default())
    classification = TaskClassifier().classify("Summarize the file", has_tools=True)

    route = policy.route(
        "ollama",
        "user-custom:latest",
        "ollama",
        "http://localhost:11434/v1",
        classification,
    )

    assert route.allowed
    assert "Custom model ID" in route.reason


def test_brain_exposes_classified_route(tmp_path):
    cfg = LunaConfig(
        llm_provider="openai",
        llm_model="openai-mini",
        openai_api_key="test-key",
        db_path=tmp_path / "luna.db",
    )
    brain = LunaBrain(
        config=cfg,
        memory=MemoryStore(db_path=cfg.db_path),
    )

    tool_route = brain.resolve_provider_for_task(
        "Use a task tool",
        has_tools=True,
    )
    vision_route = brain.resolve_provider_for_task(
        "Describe the image",
        has_vision=True,
    )

    assert tool_route.allowed
    assert tool_route.task.task_type.value == "tool_use"
    assert vision_route.allowed
    assert vision_route.task.task_type.value == "vision"
