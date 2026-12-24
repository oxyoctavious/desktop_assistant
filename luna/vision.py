"""Screen and camera capture helpers for multimodal Luna queries."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Callable, Optional


class VisionCapture:
    def __init__(
        self,
        output_dir: Optional[Path] = None,
        screen_capture: Optional[Callable[[], object]] = None,
        camera_reader: Optional[Callable[[int], object]] = None,
    ) -> None:
        self.output_dir = Path(output_dir) if output_dir else Path("data") / "vision"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._screen_capture = screen_capture
        self._camera_reader = camera_reader

    @staticmethod
    def _encode_jpeg(image: object) -> tuple[bytes, str]:
        try:
            import cv2

            ok, encoded = cv2.imencode(".jpg", image)
            if ok:
                return encoded.tobytes(), "camera.jpg"
        except Exception:
            pass

        from PIL import Image

        if not isinstance(image, Image.Image):
            image = Image.frombytes(
                "RGB",
                getattr(image, "shape", (1, 1))[1::-1],
                bytes(image.tobytes()),
            )
        buffer = BytesIO()
        image.convert("RGB").save(buffer, format="JPEG", quality=88)
        return buffer.getvalue(), "screen.jpg"

    def capture_screen(self) -> tuple[bytes, str]:
        if self._screen_capture is not None:
            image = self._screen_capture()
        else:
            import pyautogui

            image = pyautogui.screenshot()
        data, name = self._encode_jpeg(image)
        path = self.output_dir / name
        path.write_bytes(data)
        return data, str(path)

    def capture_camera(self, camera_index: int = 0) -> tuple[bytes, str]:
        if self._camera_reader is not None:
            frame = self._camera_reader(camera_index)
        else:
            import cv2

            camera = cv2.VideoCapture(camera_index)
            try:
                ok, frame = camera.read()
                if not ok or frame is None:
                    raise RuntimeError("Could not access the camera.")
            finally:
                camera.release()
        data, name = self._encode_jpeg(frame)
        path = self.output_dir / name
        path.write_bytes(data)
        return data, str(path)
