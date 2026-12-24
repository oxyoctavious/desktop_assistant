from pathlib import Path

from PIL import Image

from luna.auth import AuthManager
from luna.config import LunaConfig
from luna.memory import MemoryStore
from luna.system_ops import SystemController
from luna.tools import ToolRegistry
from luna.vision import VisionCapture
from main import LunaAssistant


def test_vision_capture_screen_writes_jpeg(tmp_path):
    capture = VisionCapture(
        output_dir=tmp_path,
        screen_capture=lambda: Image.new("RGB", (320, 180), (20, 40, 60)),
    )
    data, path = capture.capture_screen()
    saved = Path(path)
    assert data.startswith(b"\xff\xd8")
    assert saved.exists()
    assert saved.suffix == ".jpg"


def test_vision_capture_camera_writes_jpeg(tmp_path):
    capture = VisionCapture(
        output_dir=tmp_path,
        camera_reader=lambda _index: Image.new("RGB", (640, 360), (80, 120, 160)),
    )
    data, path = capture.capture_camera()
    saved = Path(path)
    assert data.startswith(b"\xff\xd8")
    assert saved.exists()
    assert saved.suffix == ".jpg"


def test_assistant_handles_screen_and_camera_requests(tmp_path):
    cfg = LunaConfig(
        db_path=tmp_path / "luna.db",
        safe_files_dir=tmp_path / "notes",
    )
    memory = MemoryStore(cfg.db_path)
    auth = AuthManager(pin="1234")
    system = SystemController(auth=auth)
    tools = ToolRegistry(cfg.db_path, cfg.safe_files_dir, auth, system)

    class FakeBrain:
        def __init__(self):
            self.prompts = []

        def ask_vision(self, prompt, image_bytes, prefer_online=False):
            self.prompts.append(prompt)
            from luna.brain import BrainReply

            return BrainReply(text="A test desktop is visible.", tokens_used=12)

    brain = FakeBrain()
    vision = VisionCapture(
        output_dir=tmp_path,
        screen_capture=lambda: Image.new("RGB", (320, 180), (20, 40, 60)),
        camera_reader=lambda _index: Image.new("RGB", (640, 360), (80, 120, 160)),
    )
    assistant = LunaAssistant(
        config=cfg,
        auth=auth,
        system=system,
        memory=memory,
        tools=tools,
        brain=brain,
        vision=vision,
    )

    screen = assistant.handle_input("look at my screen")
    camera = assistant.handle_input("look at the camera")
    assert "test desktop" in screen.text.lower()
    assert "test desktop" in camera.text.lower()
    assert len(brain.prompts) == 2
