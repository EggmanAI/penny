# penny_noise.py - plays the small sounds of the tools, several at once, under Penny's voice.
import array
import queue
import random
import threading
import time

import penny_sounds as sounds

VOLUME = {"chalk": 0.34, "pencil": 0.15, "highlighter": 0.28, "eraser": 0.42}  # of what the sounds are made with
QUIET_S = 6.0  # after this long without a sound the speaker is let go


class Noise:
    def __init__(self, on=True):
        self.on = on
        self.jobs = queue.Queue(maxsize=24)
        self.playing = []  # [samples, how far]
        self.lock = threading.Lock()
        self.stream, self.last = None, 0.0
        self.busy_until = 0.0  # one tool sound at a time, with a breath in between
        threading.Thread(target=self._run, daemon=True).start()

    def play(self, what, *args, gain=0.6):
        """`what`: a name in penny_sounds. Returns at once."""
        if self.on:
            try:
                self.jobs.put_nowait((what, args, gain))
            except queue.Full:
                pass  # a very busy drawing: nobody misses one scratch

    def tool(self, tool, seconds, long=0.0, under=False):
        """The sound of a tool at work. Only now and then, and softly: nobody wants to hear every line.
        `under`: she is talking, so it stays well below her voice."""
        now = time.monotonic()
        if seconds < 0.22 or now < self.busy_until:
            return
        seconds = min(1.2, seconds)
        self.busy_until = now + seconds + random.uniform(0.35, 0.9)
        seed, pace = random.randrange(40), min(1.0, long / seconds / 2200)
        gain = VOLUME.get(tool, 0.2) * (0.5 if under else 1.0)
        args = {"chalk": (seconds, pace, seed), "pencil": (seconds, pace, seed), "highlighter": (seconds, seed),
                "eraser": (seconds, max(1, round(seconds * 3)), seed)}.get(tool)
        if args:
            self.play(tool, *args, gain=gain)

    def _run(self):
        while True:
            try:
                what, args, gain = self.jobs.get(timeout=1.0)
            except queue.Empty:
                if self.stream is not None and time.monotonic() - self.last > QUIET_S and not self.playing:
                    self._close()
                continue
            try:
                made = array.array("h", (int(v * gain) for v in array.array("h", getattr(sounds, what)(*args))))
                self._open()
                with self.lock:
                    self.playing.append([made, 0])
                self.last = time.monotonic() + len(made) / sounds.RATE
            except Exception as exc:  # no speaker, or it was just unplugged: silence, and try again next time
                print(f"sound: {type(exc).__name__}: {exc}")
                self._close()

    def _open(self):
        if self.stream is None or not self.stream.active:
            import sounddevice

            self._close()
            self.stream = sounddevice.RawOutputStream(samplerate=sounds.RATE, channels=1, dtype="int16", latency="low",
                                                      callback=self._fill)
            self.stream.start()

    def _close(self):
        stream, self.stream = self.stream, None
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass

    def _fill(self, out, frames, *_):
        mix = array.array("i", bytes(4 * frames))
        with self.lock:
            for sound in self.playing:
                made, at = sound
                part = made[at:at + frames]
                for i, v in enumerate(part):
                    mix[i] += v
                sound[1] = at + frames
            self.playing = [s for s in self.playing if s[1] < len(s[0])]
        out[:] = array.array("h", [max(-32768, min(32767, v)) for v in mix]).tobytes()
