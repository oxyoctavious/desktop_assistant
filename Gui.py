"""F.R.I.D.A.Y.-inspired Tkinter HUD for Luna AI with animated face, telemetry, and Face/Text toggle."""

import math
import os
import threading
import tkinter as tk
from tkinter import scrolledtext
from typing import Optional

from luna.voice import VoiceIO
from luna.renderer_bridge import RendererBridge
from luna.provenance import sanitize_source_list
from main import AssistantResponse, LunaAssistant


BG_DARK = "#070B16"
BG_CARD = "#10182C"
BG_INPUT = "#18233E"
FG_TEXT = "#F1F5F9"
FG_MUTED = "#94A3B8"
ACCENT_CYAN = "#38BDF8"
ACCENT_TEAL = "#22D3EE"
ACCENT_GREEN = "#34D399"
ACCENT_VIOLET = "#A78BFA"
ACCENT_AMBER = "#FBBF24"


class AnimatedFace(tk.Canvas):
    """F.R.I.D.A.Y.-style animated HUD face with rotating tactical arcs and reactive expressions."""

    def __init__(self, parent: tk.Widget, width: int = 270, height: int = 215) -> None:
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=BG_DARK,
            highlightthickness=0,
        )
        self.w = width
        self.h = height
        self.state = "idle"
        self._phase = 0.0
        self._arc_deg = 0.0
        self._blink_timer = 0
        self._running = True
        self._after_id: Optional[str] = None
        self.bind("<Destroy>", self._on_destroy)
        self._draw_frame()
        self._schedule_tick()

    def _on_destroy(self, _event: tk.Event) -> None:
        self._running = False
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except tk.TclError:
                pass

    def set_state(self, state: str) -> None:
        if state in ("idle", "listening", "thinking", "speaking", "alert"):
            self.state = state

    def _schedule_tick(self) -> None:
        if self._running:
            self._after_id = self.after(45, self._tick)

    def _tick(self) -> None:
        if not self._running:
            return
        self._phase += 0.22
        spin = 5.5 if self.state in ("thinking", "listening") else (3.5 if self.state == "speaking" else 1.4)
        self._arc_deg = (self._arc_deg + spin) % 360.0
        self._blink_timer = (self._blink_timer + 1) % 75
        self._draw_frame()
        self._schedule_tick()

    def _state_color(self) -> str:
        if self.state == "listening":
            return ACCENT_GREEN
        if self.state == "thinking":
            return ACCENT_VIOLET
        if self.state == "alert":
            return ACCENT_AMBER
        return ACCENT_CYAN

    def _draw_frame(self) -> None:
        self.delete("all")
        cx, cy = self.w / 2, self.h / 2
        color = self._state_color()

        # Rotating Stark-style segmented tactical HUD arcs
        r_hud = 94 + math.sin(self._phase) * (4 if self.state == "listening" else 1.8)
        for offset in (0, 120, 240):
            self.create_arc(
                cx - r_hud,
                cy - r_hud,
                cx + r_hud,
                cy + r_hud,
                start=self._arc_deg + offset,
                extent=72,
                style=tk.ARC,
                outline=color,
                width=2,
            )

        # Counter-rotating inner tactical ring
        r_inner_ring = 81
        for offset in (45, 225):
            self.create_arc(
                cx - r_inner_ring,
                cy - r_inner_ring,
                cx + r_inner_ring,
                cy + r_inner_ring,
                start=-self._arc_deg * 1.3 + offset,
                extent=95,
                style=tk.ARC,
                outline="#1E3A5F",
                width=2,
            )

        # Face visor plate
        r_face = 70
        self.create_oval(
            cx - r_face,
            cy - r_face,
            cx + r_face,
            cy + r_face,
            fill=BG_CARD,
            outline="#1E293B",
            width=2,
        )

        # Expressive eyes
        eye_y = cy - 13
        eye_dx = 24
        pupil_shift = math.sin(self._phase * 1.4) * 5 if self.state == "thinking" else 0.0
        blinking = self.state == "idle" and self._blink_timer >= 71

        for sign in (-1, 1):
            ex = cx + sign * eye_dx + pupil_shift
            if blinking:
                self.create_line(ex - 11, eye_y, ex + 11, eye_y, fill=color, width=3, capstyle=tk.ROUND)
            else:
                eye_h = 13 if self.state == "listening" else 11
                self.create_oval(
                    ex - 10,
                    eye_y - eye_h,
                    ex + 10,
                    eye_y + eye_h,
                    fill=color,
                    outline="",
                )
                self.create_oval(
                    ex - 3,
                    eye_y - 4,
                    ex + 2,
                    eye_y + 1,
                    fill="#E0F2FE",
                    outline="",
                )

        # Reactive mouth / HUD wave beneath eyes
        mouth_y = cy + 24
        if self.state in ("speaking", "alert"):
            for idx in range(-3, 4):
                bx = cx + idx * 8
                bar_h = 4 + abs(math.sin(self._phase * 2.5 + idx * 0.8)) * 13
                self.create_line(
                    bx,
                    mouth_y - bar_h,
                    bx,
                    mouth_y + bar_h,
                    fill=color,
                    width=3,
                    capstyle=tk.ROUND,
                )
        elif self.state == "thinking":
            for idx in range(-1, 2):
                dot_x = cx + idx * 14
                dy = math.sin(self._phase * 2.0 + idx) * 4
                self.create_oval(
                    dot_x - 3,
                    mouth_y + dy - 3,
                    dot_x + 3,
                    mouth_y + dy + 3,
                    fill=color,
                    outline="",
                )
        elif self.state == "listening":
            ring_w = 18 + math.sin(self._phase * 2) * 5
            self.create_oval(
                cx - ring_w,
                mouth_y - 6,
                cx + ring_w,
                mouth_y + 6,
                outline=color,
                width=2,
            )
        else:
            self.create_arc(
                cx - 18,
                mouth_y - 10,
                cx + 18,
                mouth_y + 10,
                start=200,
                extent=140,
                style=tk.ARC,
                outline=color,
                width=3,
            )


class LunaGUI:
    """Thread-safe F.R.I.D.A.Y.-style HUD with animated face, live telemetry, and Face/Text toggle."""

    def __init__(
        self,
        root: tk.Tk,
        assistant: Optional[LunaAssistant] = None,
        voice: Optional[VoiceIO] = None,
        face_only: bool = False,
        enable_telemetry_poll: bool = True,
    ) -> None:
        self.root = root
        self.assistant = assistant or LunaAssistant(require_wake_word=False)
        self.voice = voice or VoiceIO.from_config(self.assistant.config)
        self.renderer = RendererBridge(bind=False)
        self.face_only = face_only
        self._enable_telemetry_poll = enable_telemetry_poll
        self._telemetry_after_id: Optional[str] = None

        self.root.title("O.R.I.O.N. — Operational Reasoning & Intelligent Operations Network")
        self.root.configure(bg=BG_DARK)
        self.root.geometry("700x660")

        self.tts_var = tk.BooleanVar(value=True)
        self.output_var = tk.StringVar(value="Systems nominal. Ready for input.")
        self.state_label_var = tk.StringVar(value="IDLE")
        self.telemetry_var = tk.StringVar(value="CPU -- | RAM --")
        self.status_var = tk.StringVar(value="")

        # Wire background timer and morning-digest alerts to HUD safely
        self.assistant.timers.set_callback(self._on_timer_alert_thread)
        if os.environ.get("PYTEST_CURRENT_TEST") is None:
            self.assistant.digest.set_callback(self._on_timer_alert_thread)
            self.assistant.digest.start()

        # Top HUD header
        header = tk.Frame(root, bg=BG_DARK)
        header.pack(padx=14, pady=(10, 0), fill=tk.X)

        tk.Label(
            header,
            text="O.R.I.O.N.",
            fg=FG_TEXT,
            bg=BG_DARK,
            font=("Segoe UI", 12, "bold"),
        ).pack(side=tk.LEFT)

        tk.Label(
            header,
            textvariable=self.state_label_var,
            fg=ACCENT_CYAN,
            bg=BG_CARD,
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=2,
        ).pack(side=tk.LEFT, padx=8)

        tk.Label(
            header,
            textvariable=self.telemetry_var,
            fg=ACCENT_TEAL,
            bg=BG_DARK,
            font=("Consolas", 9),
        ).pack(side=tk.LEFT, padx=4)

        self.toggle_mode_btn = tk.Button(
            header,
            text="",
            command=self.toggle_mode,
            bg=BG_INPUT,
            fg=FG_TEXT,
            activebackground=ACCENT_CYAN,
            relief=tk.FLAT,
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=4,
            cursor="hand2",
        )
        self.toggle_mode_btn.pack(side=tk.RIGHT)

        self.tts_check = tk.Checkbutton(
            header,
            text="TTS",
            variable=self.tts_var,
            command=self._sync_tts,
            bg=BG_DARK,
            fg=FG_MUTED,
            selectcolor=BG_CARD,
            activebackground=BG_DARK,
            activeforeground=FG_TEXT,
            font=("Segoe UI", 9),
        )
        self.tts_check.pack(side=tk.RIGHT, padx=(0, 8))

        # Animated F.R.I.D.A.Y. Face
        self.face = AnimatedFace(root, width=270, height=215)
        self.face.pack(pady=(6, 4))

        # Output lines directly beneath the face
        output_card = tk.Frame(root, bg=BG_CARD, padx=14, pady=10)
        output_card.pack(padx=16, pady=(2, 8), fill=tk.X)

        self.output_label = tk.Label(
            output_card,
            textvariable=self.output_var,
            fg=FG_TEXT,
            bg=BG_CARD,
            font=("Segoe UI", 11),
            wraplength=620,
            justify=tk.CENTER,
        )
        self.output_label.pack(fill=tk.X)

        # Face-only Speak control
        face_controls = tk.Frame(root, bg=BG_DARK)
        face_controls.pack(pady=(0, 6))

        self.mic_button = tk.Button(
            face_controls,
            text="Speak (Ctrl+Space)",
            command=self.handle_voice_input,
            bg=ACCENT_CYAN,
            fg="#070B16",
            relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"),
            padx=16,
            pady=5,
            cursor="hand2",
        )
        self.mic_button.pack()

        # Collapsible Text Mode section (quick chips + transcript + text input)
        self.text_frame = tk.Frame(root, bg=BG_DARK)

        chips_row = tk.Frame(self.text_frame, bg=BG_DARK)
        chips_row.pack(padx=14, pady=(0, 6), fill=tk.X)
        for label, cmd in (
            ("Briefing", "briefing"),
            ("Diagnostics", "diagnostics"),
            ("Tasks", "list tasks"),
            ("Clipboard", "summarize clipboard"),
            ("Timer 5m", "set timer for 5 minutes"),
            ("Clear", "reset chat"),
        ):
            tk.Button(
                chips_row,
                text=label,
                command=lambda c=cmd: self.submit_query(c),
                bg=BG_CARD,
                fg=ACCENT_CYAN,
                activebackground=BG_INPUT,
                relief=tk.FLAT,
                font=("Segoe UI", 8, "bold"),
                padx=8,
                pady=3,
                cursor="hand2",
            ).pack(side=tk.LEFT, padx=(0, 6))

        self.text_area = scrolledtext.ScrolledText(
            self.text_frame,
            wrap=tk.WORD,
            font=("Segoe UI", 10),
            state=tk.DISABLED,
            bg=BG_CARD,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            relief=tk.FLAT,
            height=9,
        )
        self.text_area.pack(padx=14, pady=(0, 8), fill=tk.BOTH, expand=True)

        input_row = tk.Frame(self.text_frame, bg=BG_DARK)
        input_row.pack(padx=14, pady=(0, 6), fill=tk.X)

        self.entry = tk.Entry(
            input_row,
            font=("Segoe UI", 11),
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            relief=tk.FLAT,
        )
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8), ipady=5)
        self.entry.bind("<Return>", lambda _event: self.handle_text_submit())

        self.send_button = tk.Button(
            input_row,
            text="Send",
            command=self.handle_text_submit,
            bg=ACCENT_CYAN,
            fg="#070B16",
            relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"),
            padx=14,
            pady=4,
            cursor="hand2",
        )
        self.send_button.pack(side=tk.LEFT)

        # Bottom status bar
        self.status_label = tk.Label(
            root,
            textvariable=self.status_var,
            anchor="w",
            fg=FG_MUTED,
            bg=BG_DARK,
            font=("Segoe UI", 9),
        )
        self.status_label.pack(side=tk.BOTTOM, padx=14, pady=(0, 8), fill=tk.X)

        self.root.bind("<Control-space>", self._on_hotkey)
        self.root.bind("<Destroy>", self._on_root_destroy, add="+")

        self._apply_mode()
        self._refresh_status()
        self._refresh_telemetry()
        self.append_chat("ORION", "Systems nominal. Type a command, pick a chip, or click Speak.")

    def _on_root_destroy(self, event: tk.Event) -> None:
        if event.widget is self.root and self._telemetry_after_id is not None:
            try:
                self.root.after_cancel(self._telemetry_after_id)
            except tk.TclError:
                pass
        if event.widget is self.root:
            self.assistant.digest.stop()
            self.renderer.close()

    def _on_hotkey(self, _event: tk.Event) -> None:
        if self.face_only:
            self.handle_voice_input()
        else:
            self.entry.focus_set()

    def _on_timer_alert_thread(self, message: str) -> None:
        try:
            self.root.after(0, lambda: self._show_alert(message))
        except tk.TclError:
            pass

    def _show_alert(self, message: str) -> None:
        self.output_var.set(message)
        self.append_chat("ORION", message)
        self._set_face_state("alert")
        if self.tts_var.get():
            self.voice.speak(
                message,
                on_done=lambda: self.root.after(0, lambda: self._set_face_state("idle")),
            )
        else:
            self.root.after(1800, lambda: self._set_face_state("idle"))

    def _refresh_telemetry(self) -> None:
        snap = self.assistant.telemetry.snapshot(check_network=False)
        cpu = f"{snap.cpu_percent:.0f}%" if snap.cpu_percent is not None else "--"
        ram = f"{snap.ram_percent:.0f}%" if snap.ram_percent is not None else "--"
        bat = f" | BAT {snap.battery_percent}%" if snap.battery_percent is not None else ""
        self.telemetry_var.set(f"CPU {cpu} | RAM {ram}{bat}")
        if self._enable_telemetry_poll:
            self._telemetry_after_id = self.root.after(3500, self._refresh_telemetry)

    def _set_face_state(self, state: str, text: Optional[str] = None) -> None:
        self.face.set_state(state)
        self.state_label_var.set(state.upper())
        self.renderer.publish("state", state=state, text=text)

    def _apply_mode(self) -> None:
        if self.face_only:
            self.text_frame.pack_forget()
            self.toggle_mode_btn.config(text="Switch to Text Mode")
            self.root.geometry("580x425")
        else:
            self.text_frame.pack(fill=tk.BOTH, expand=True)
            self.toggle_mode_btn.config(text="Switch to Face Only")
            self.root.geometry("700x660")

    def toggle_mode(self) -> None:
        """Toggle between Face-Only interface and Text Mode."""
        self.face_only = not self.face_only
        self._apply_mode()

    def _sync_tts(self) -> None:
        self.voice.enabled_tts = bool(self.tts_var.get())

    def _refresh_status(self) -> None:
        provider, model, _key, _url = self.assistant.brain.resolve_provider()
        stats = self.assistant.memory.get_usage_summary()
        backend = f"{provider}:{model}" if provider != "none" else "offline local-router"
        self.status_var.set(
            f"Backend: {backend}  |  Tokens: {stats.total_tokens}  |  Cache hits: {stats.cache_hits}"
        )

    def append_chat(self, speaker: str, message: str) -> None:
        self.text_area.config(state=tk.NORMAL)
        self.text_area.insert(tk.END, f"{speaker}: {message}\n")
        self.text_area.config(state=tk.DISABLED)
        self.text_area.see(tk.END)

    def _finish_response(self, reply: AssistantResponse) -> AssistantResponse:
        if reply.text:
            self.output_var.set(reply.text)
            self.renderer.publish(
                "response",
                text=reply.text,
                sources=sanitize_source_list(reply.sources),
            )
            self.append_chat("ORION", reply.text)
            self._set_face_state("speaking")
            if self.tts_var.get():
                self.voice.speak(
                    reply.text,
                    on_done=lambda: self.root.after(0, lambda: self._set_face_state("idle")),
                )
            else:
                speak_ms = min(2200, max(700, len(reply.text) * 28))
                self.root.after(speak_ms, lambda: self._set_face_state("idle"))
        else:
            self._set_face_state("idle")

        self._refresh_status()
        if reply.should_quit:
            self.root.after(500, self.root.destroy)
        return reply

    def submit_query(self, query: str) -> AssistantResponse:
        """Process a query synchronously (used by tests and quick-action chips)."""
        clean = query.strip()
        if not clean:
            return AssistantResponse("")
        self.append_chat("You", clean)
        self._set_face_state("thinking")
        self.renderer.publish("state", state="thinking", text=clean)
        reply = self.assistant.handle_input(clean)
        return self._finish_response(reply)

    def handle_text_submit(self) -> None:
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, tk.END)
        self.append_chat("You", text)
        self._set_face_state("thinking")
        self.renderer.publish("state", state="thinking", text=text)
        self.send_button.config(state=tk.DISABLED)

        def _worker() -> None:
            reply = self.assistant.handle_input(text)
            self.root.after(0, lambda: self._on_async_text_done(reply))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_async_text_done(self, reply: AssistantResponse) -> None:
        self.send_button.config(state=tk.NORMAL)
        self._finish_response(reply)

    def handle_voice_input(self) -> None:
        self.mic_button.config(state=tk.DISABLED)
        self._set_face_state("listening")
        self.output_var.set("Listening...")
        self.renderer.publish("state", state="listening", text="Listening...")
        self.append_chat("ORION", "Listening...")
        threading.Thread(target=self._process_voice, daemon=True).start()

    def _process_voice(self) -> None:
        result = self.voice.listen_once()
        self.root.after(0, lambda: self._finish_voice(result.ok, result.text, result.error))

    def _finish_voice(self, ok: bool, text: str, error: str) -> None:
        self.mic_button.config(state=tk.NORMAL)
        if not ok or not text:
            msg = error or "Could not understand audio."
            self.output_var.set(msg)
            self.append_chat("ORION", f"Mic notice: {msg}")
            self._set_face_state("idle")
            return
        self.submit_query(text)


if __name__ == "__main__":
    root = tk.Tk()
    app = LunaGUI(root)
    root.mainloop()
