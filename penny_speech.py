# penny_speech.py - Penny's ears and voice, all on this PC. In a process of its own (Parakeet hears, Kokoro speaks).
#
# The microphone is always open. The last seconds are kept in memory only, so the words right after
# "Penny" are never lost; nothing is saved or sent.
#   stdin  (JSON lines): {"cmd": "listen", "greet": bool, "wait": seconds} {"cmd": "cancel"|"hush"}
#                        {"cmd": "resume"}: go on with what "barge" cut off
#                        {"cmd": "voice", "name", "speed"} {"cmd": "wake"|"always", "on": bool} {"cmd": "say", "text", "listen": bool, "add": bool}
#                        (add: after what is being said, instead of in its place)
#   stdout (JSON lines): {"ev": "ready"|"wake"|"listening"|"hearing"|"quiet"|"nospeech"|"spoken"
#                                "barge"}  (you started talking over its voice, so it stopped)
#                        {"ev": "text", "text", "named": bool, "sure": bool}  (named: "Penny" was said)
#                        {"ev": "level", "v": 0..1} {"ev": "mic", "ok": bool}
import collections
import gc
import json
import os
import queue
import re
import sys
import threading
import time
import warnings
from pathlib import Path

import numpy as np

warnings.filterwarnings("ignore")
HERE = Path(__file__).resolve().parent
MODELS = HERE / "models"
RATE, BLOCK = 16000, 640  # 40 ms
PRE_ROLL_S = 1.5  # kept from before the wake word was recognised
SOFTEST = 14  # a voice can be this soft (rms of 32767): softer than a breath, so loudness alone proves nothing
VOICED = 0.55  # how regular a sound must be to be a voice; breath, clicks and fans stay under 0.4
QUIETEST = 45  # speech can be this soft (rms of 32767); the room itself is louder in noisy places
GREET_AFTER_S = 0.6  # nothing said right after "Penny": answer "Yes?"
GUESS_AFTER_S = 0.24  # start transcribing at this pause; how long it waits for more depends on the words
NO_SPEECH_S = 7.0
MAX_SPEECH_S = 25.0
BARGE_AFTER_S = 0.24  # this much of your voice over ours: we stop talking
BARGE_CLEAN_S = 0.12  # the same on headphones, where nothing of ours comes back: "stop" is this short
ECHO_LEFT = 0.55  # what stays of our own voice after taking the echo out is quieter than this part of it
STEADY = 0.75  # how evenly a voice fills an eighth of a second; a key press is over in a sixth of that
HISS_S = 0.28  # sounds without a voice in speech are no longer than this
LOOK_S = 0.55  # with noise in the room there is no silence: read the words this often, and stop when they stay the same
TAIL_S = 0.35  # our last word is still on its way to the microphone
MAX_LAG_S = 0.8  # speaker to microphone, Bluetooth included
VOICES = {"female": "af_heart", "male": "am_michael", "british": "bf_emma", "deep": "am_onyx"}
CACHED = ("Yes?", "Done.", "Should I press Enter?", "Should I close this?", "Yes or no?", "Okay, I won't.", "Stopped.")

# Its name at the start of what is said, or at the very end. Said softly, "Hey Penny" is also written like this:
CALL = (r"(?:(?:hey|hay|ok|okay|hi|hello|yo|so|and|a)\W+)?penn(?:y|ey|ie|i)\b(?!'s| for)"
        r"|(?:hey|hay|hi|ok|okay)\W+(?:penn?|benny|annie|tiny|any|jenny|kenny|pennies|denny|bemmy|bammy|bunny|peggy|penning)\b"
        # said fast, it runs together
        r"|(?:e|he|hey|hay|a|ha)-?penn(?:y|i|ey|ie)\b|(?:by|be|new|hate|hit|hip|hep|hope|holy|pay)\W+(?:penny|benny|bemmy|bennie|pennie|panning)\b|hel+i?pan\w*"
        r"|(?:depending|if any|epic|happening)\b\W*(?:on\W+)?(?=(?:what(?:'s| is| are| does| do)|how (?:do|does|to|can)|why (?:is|are|do|does)|can you|could you|"
        r"open|explain|draw|close|teach me|show me|tell me|take me|help me)\b)")
WAKE_TEXT = re.compile(rf"^\W*(?:{CALL})|,\s*penny\W*$", re.I)
WAKE_ALONE = re.compile(rf"^\W*(?:{CALL})\W*(?:yes\W*)?$", re.I)
LEAD = re.compile(rf"^\W*(?:{CALL})\W*(?:yes\?\W*)?|,\s*penny(?=\W*$)", re.I)
# What it may make of breathing and background noise.
NOISE = re.compile(r"^\W*(?:yes\?|you|thank you|(?:thanks|thank you)(?: so much)? for watching|(?:please )?subscribe|bye|m+|h+m+|uh+|\[.*\]|\(.*\))?\W*$", re.I)
# The sentence is not over: somebody who stops here is thinking.
UNFINISHED = re.compile(
    r"(?:,|\b(?:and|or|but|so|because|the|a|an|to|of|in|on|at|for|with|from|about|like|my|your|this|is|are|was|if|when|that|than|then|"
    r"um+|uh+|er|i|you|we|can|could|what|how|why|me how|explain|tell me|teach me|show me|draw|draw me|open|let's|i mean|the one))\W*$", re.I)


def patience(text):
    """How long a pause ends what is being said: short after a whole question, long in the middle of a thought."""
    if text.rstrip().endswith("?"):
        return 0.40 if len(text.split()) < 7 else 0.55  # a long one often goes on
    if UNFINISHED.search(text):
        return 1.15
    if re.match(r"^\W*(?:stop|wait|yes|yeah|no|okay|next|clear)\W*$", text, re.I):
        return 0.40
    return 0.50 if len(text.split()) > 3 else 0.62


SHORT = re.compile(r"^\W*(?:y[aeu]\w{0,3}|yeah\W.*|sure|okay|ok|no|nope|nah|stop)\W*$", re.I)  # a yes or a no, however it was spelled

_out = threading.Lock()


def emit(ev, **more):
    with _out:
        sys.stdout.write(json.dumps({"ev": ev, **more}) + "\n")
        sys.stdout.flush()


def clean(text):
    """The request without the wake word, or "" when nothing was asked."""
    text = LEAD.sub("", text).strip(" ,")
    return "" if NOISE.match(text) else text


def voicing(sound, rate=RATE):
    """How much a sound repeats itself at the pitch of a voice (70-400 Hz): 0 for breath and noise, up to 1."""
    size = 4096 * rate // RATE
    wave = np.fft.rfft(sound.astype(np.float32) - sound.mean(), size)
    pitch = np.fft.rfftfreq(size, 1 / rate)
    wave[(pitch < 70) | (pitch > 1000)] = 0
    same = np.fft.irfft(np.abs(wave) ** 2)
    return float(same[rate // 400:rate // 70].max() / max(1e-9, same[0]))


def tones(sound, rate, level):
    """How loud a voice is in 12 bands from its lowest to its highest tones, for the rays of the logo."""
    size = len(sound)
    if size < 64 or not level:
        return [0.0] * 12
    wave = np.abs(np.fft.rfft(sound * np.hanning(size)))
    edges = np.geomspace(110, 5000, 13) * size / rate
    loud = np.array([wave[int(a):max(int(a) + 1, int(b))].max() for a, b in zip(edges, edges[1:])])
    loud *= np.geomspace(1, 5, 12)  # high tones are softer, but they are what makes speech lively
    return [round(float(v), 2) for v in min(1.0, level * 1.25) * (loud / max(1.0, loud.max())) ** 0.65]


LOW = np.sinc(np.arange(-24, 25) * 0.2) * np.hamming(49)
LOW /= LOW.sum()


def steadiness(sound):
    """1 for a sound that goes on evenly, a third or less for a knock."""
    wave = np.fft.rfft(sound.astype(np.float32) - sound.mean())
    pitch = np.fft.rfftfreq(len(sound), 1 / RATE)
    wave[(pitch < 70) | (pitch > 1000)] = 0
    parts = np.sqrt(np.mean(np.fft.irfft(wave, len(sound))[:len(sound) // 160 * 160].reshape(-1, 160) ** 2, axis=1))
    return float(parts.mean() ** 2 / max(1e-9, np.mean(parts ** 2)))


def low(sound):
    """A quarter of the rate: enough for the pitch of a voice, and a long echo fits in a short filter."""
    return np.convolve(sound.astype(np.float64), LOW)[:len(sound)][::4]


def unecho(mic, ref, taps=256, before=64):
    """`mic` without our own voice. `ref` is what we played, longer (by the most it can be late) and ending at
    the same time. Finds how late it comes back, then how the room changed it, and takes that away."""
    mic, ref = mic.astype(np.float64), ref.astype(np.float64)
    n, size = len(mic), (len(mic) + len(ref) + 639) // 640 * 640  # a length the FFT is quick with
    if np.sqrt(np.mean(ref ** 2)) < 30:
        return mic
    sharp_mic, sharp_ref = np.diff(mic, prepend=0), np.diff(ref, prepend=0)
    match = np.fft.irfft(np.fft.rfft(sharp_ref, size) * np.conj(np.fft.rfft(sharp_mic, size)))[:len(ref) - n + 1]
    start = int(np.abs(match).argmax())
    played = np.concatenate([np.zeros(taps), ref, np.zeros(taps)])[start + before:][:n + taps]
    spectrum = np.fft.rfft(played, size)
    same = np.fft.irfft(np.abs(spectrum) ** 2)[:taps]
    late = np.fft.irfft(np.fft.rfft(np.concatenate([np.zeros(taps), mic]), size) * np.conj(spectrum))[:taps]
    same[0] += same[0] * 1e-3 + 1
    # Conjugate gradients: a few dozen small FFTs, where a matrix solver would take every core.
    ring = np.fft.rfft(np.concatenate([same, [0], same[:0:-1]]))
    room, rest = np.zeros(taps), late.copy()
    way, size_now = rest.copy(), rest @ rest
    for _ in range(40):
        if size_now < 1e-9 * (late @ late) + 1e-9:
            break
        bent = np.fft.irfft(ring * np.fft.rfft(way, 2 * taps), 2 * taps)[:taps]
        step = size_now / (way @ bent)
        room += step * way
        rest -= step * bent
        size_before, size_now = size_now, rest @ rest
        way = rest + way * (size_now / size_before)
    return mic - np.fft.irfft(spectrum * np.fft.rfft(room, size))[taps:taps + n]


# ---------------------------------------------------------------- Parakeet
class Ears:
    """NVIDIA's Parakeet, on the processor: a fifth of a second for a sentence."""

    def __init__(self):
        import onnx_asr
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = min(6, os.cpu_count() or 4)
        options.enable_cpu_mem_arena = False  # clips of every length: the arena would only grow
        self.model = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v2", MODELS / "parakeet", quantization="int8",
                                         sess_options=options, providers=["CPUExecutionProvider"]).with_timestamps()
        self.lock = threading.Lock()
        self.sure = True  # of the last thing it heard

    def name(self, audio):
        """Her name, said so fast that it was missed: the first moment again, slower and with silence around it."""
        loud = np.flatnonzero(np.abs(audio) > max(60, np.abs(audio).max() * 0.10))
        if not len(loud):
            return ""
        start, quiet = max(0, loud[0] - RATE // 20), np.zeros(RATE * 3 // 8)
        for slower, seconds in ((1.0, 9.0), (1.25, 9.0), (1.0, 0.75)):
            piece = audio[start:min(loud[-1] + RATE // 8, start + int(seconds * RATE))].astype(np.float32)
            piece = np.interp(np.arange(0, len(piece), 1 / slower), np.arange(len(piece)), piece)
            text = self.text(np.concatenate([quiet, piece, quiet]).astype(np.int16), -1.2)
            if WAKE_TEXT.search(text):
                return text
        return ""

    def answer(self, audio):
        """One short word, "yes" or "no". Alone it is easily missed: listen again, with silence around it."""
        text = self.text(audio)
        if text and (SHORT.match(text) or len(text.split()) > 2):
            return text
        loud = np.flatnonzero(np.abs(audio) > max(60, np.abs(audio).max() * 0.12))
        if len(loud):
            word = audio[max(0, loud[0] - RATE // 8):loud[-1] + RATE // 5]
            for around in (RATE // 4, RATE):
                again = self.text(np.concatenate([np.zeros(around, np.int16), word, np.zeros(around, np.int16)]), -1.7)
                if SHORT.match(again):
                    return again
        return text

    def text(self, audio, least=-0.95):
        """Transcribe int16 audio."""
        wave = audio.astype(np.float32) / 32768
        peak = float(np.abs(wave).max()) if len(wave) else 0
        if peak < 1e-3 or len(wave) < RATE // 5:
            return ""
        wave *= min(25.0, 0.6 / peak)
        with self.lock:
            heard = self.model.recognize(np.concatenate([wave, np.zeros(RATE // 4, np.float32)]), sample_rate=RATE)
        text, trust = heard.text.strip(), float(np.mean(heard.logprobs)) if heard.logprobs else -9.0
        if trust < min(-1.3, least) or (len(text.split()) < 3 and trust < least):
            return ""  # a cough, a far-off mumble: it was only guessing
        self.sure = trust > -0.42
        return re.sub(r"\b(?:roe?|row|robe?)[\s-]?(?:blocks?|blox|locks)\b", "Roblox", text, flags=re.I)


# -------------------------------------------------------------------- Kokoro
def pieces(text):
    """Sentences, the first one cut at its first comma: that much is made in under half a second."""
    parts = [p for p in re.split(r"(?<=[.!?;:])\s+", text) if p.strip()]
    if parts and len(parts[0]) > 48 and (cut := re.match(r"(.{10,60}?[,;])\s+(.{8,})", parts[0], re.S)):
        parts[:1] = cut.groups()
    return parts


class Voice:
    def __init__(self):
        import onnxruntime
        from kokoro_onnx import Kokoro

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = min(6, os.cpu_count() or 4)
        session = onnxruntime.InferenceSession(str(MODELS / "kokoro-v1.0.onnx"), options,
                                               providers=["CPUExecutionProvider"])
        self.kokoro = Kokoro.from_session(session, str(MODELS / "voices-v1.0.bin"))
        self.name, self.speed = "female", 1.08
        self.cache = {t: self.make(t) for t in CACHED}
        self.jobs = queue.Queue()
        self.now = None  # (text, then) being said
        self.said = collections.deque(maxlen=6)  # (time, text), to know our own voice when it comes back
        self.turn = 0  # raised to cut off whatever is being said
        self.speaking = False
        self.sounding = False  # the speaker is really on, not only about to be
        self.ended = 0.0  # when it last finished by itself
        self.mute_wake = False
        self.wait_for = lambda: False  # true while you are in the middle of a sentence
        self.played = collections.deque()  # (time, sound at RATE), to take our own echo out of the microphone
        self.clock = 0.0
        self.left = None  # what was not said yet when you cut it off
        self.output_device = None  # None = Windows default Sound Mapper
        threading.Thread(target=self._run, daemon=True).start()

    def make(self, text):
        samples, self.rate = self.kokoro.create(
            text, voice=VOICES[self.name], speed=self.speed, lang="en-gb" if self.name == "british" else "en-us")
        return (np.clip(samples, -1, 1) * 29000).astype(np.int16)

    def change(self, name, speed):
        name, speed = name if name in VOICES else "female", min(1.6, max(0.7, speed))
        if (name, speed) != (self.name, self.speed):
            self.name, self.speed = name, speed
            self.cache = {t: self.make(t) for t in CACHED}

    def say(self, text, then=None, add=False):
        if not (add and self.speaking):
            self.hush()
            self.left = None
        self.said.append((time.monotonic(), text))
        self.speaking = True
        self.jobs.put((self.turn, text, then))

    def hush(self, keep=False):
        if keep and self.now:
            text, then = self.now
            while not self.jobs.empty():  # what was still to come
                _, more, then = self.jobs.get_nowait()
                text += " " + more
            self.left = (text, then)
        self.turn += 1
        self.speaking = self.sounding = False

    def resume(self):
        if self.left:
            self.say(*self.left)

    def recent(self, seconds, now):
        """What we played in the last seconds, as the microphone would have it: mono, RATE, silence in between."""
        out = np.zeros(int(seconds * RATE))
        for at, sound in list(self.played):
            start = int((at - now + seconds) * RATE)
            a, b = max(0, start), min(len(out), start + len(sound))
            if a < b:
                out[a:b] = sound[a - start:b - start]
        return out

    def _run(self):
        while True:
            turn, text, then = self.jobs.get()
            patience = time.monotonic() + 8
            while turn == self.turn and self.wait_for() and time.monotonic() < patience:
                time.sleep(0.03)  # it would talk over you
            if turn != self.turn:
                continue
            self.now = (text, then)
            self.mute_wake = bool(re.search(r"penn[yi]", text, re.I))
            try:
                self._speak(turn, text, then)
            except Exception as exc:  # no speaker: carry on silently
                print(f"voice: {exc}", file=sys.stderr)
            self.mute_wake = False
            if turn == self.turn and not self.jobs.empty():
                if then:
                    then()
            elif turn == self.turn:
                self.speaking = self.sounding = False
                self.ended = time.monotonic()
                emit("level", v=0)
                if then:
                    then()

    def _speak(self, turn, text, then):
        parts = [text] if text in self.cache else pieces(text)
        ready = queue.Queue()

        def prepare():  # the next sentence is made while this one plays
            for part in parts:
                if turn != self.turn:
                    break
                ready.put(self.cache[part] if part in self.cache else self.make(part))
            ready.put(None)  # nothing more, or it was cut off

        threading.Thread(target=prepare, daemon=True).start()
        import sounddevice

        step = self.rate // 25
        out = sounddevice.RawOutputStream(samplerate=self.rate, channels=1, dtype="int16",
                                          device=resolve_device("output", self.output_device), latency="low")
        out.start()
        try:
            for at, _ in enumerate(parts):
                self.now = (" ".join(parts[at:]), then)  # from the sentence being said
                samples = ready.get()
                if samples is None or turn != self.turn:
                    return
                heard = np.interp(np.arange(0, len(samples), self.rate / RATE), np.arange(len(samples)), samples)
                for i in range(0, len(samples), step):
                    if turn != self.turn:
                        return
                    self.clock = max(self.clock, time.monotonic())
                    self.played.append((self.clock, heard[i * RATE // self.rate:(i + step) * RATE // self.rate]))
                    self.clock += step / self.rate
                    while self.clock - self.played[0][0] > 4:
                        self.played.popleft()
                    self.sounding = True
                    piece = samples[i:i + step]
                    out.write(piece.tobytes())
                    level = round(min(1.0, float(np.sqrt(np.mean(piece.astype(np.float32) ** 2))) / 5000), 2)
                    emit("level", v=level, b=tones(piece, self.rate, level))
            time.sleep(out.latency)
        finally:
            out.abort()  # at once: stop() would first play what is still waiting
            out.close()


# ---------------------------------------------------------------- microphone
def mapper(kind):
    """Windows' "Sound Mapper": always the current default device, even after it changes."""
    import sounddevice

    for i, d in enumerate(sounddevice.query_devices()):
        if d["name"].startswith("Microsoft Sound Mapper") and d[f"max_{kind}_channels"]:
            return i
    return None


def resolve_device(kind, preferred=None):
    """Match a chosen device name, falling back to Windows' Sound Mapper."""
    if preferred:
        import sounddevice

        want = preferred.strip().lower()
        for i, d in enumerate(sounddevice.query_devices()):
            if d[f"max_{kind}_channels"] and d["name"].strip().lower() == want:
                return i
    return mapper(kind)


class Listener:
    """Turns microphone blocks into events. feed() is called with every block, in order."""

    def __init__(self, ears, voice):
        self.ears, self.voice = ears, voice
        self.recent = collections.deque(maxlen=int(6 * RATE / BLOCK))
        self.count = 0  # blocks heard so far
        self.phrase = None  # where the phrase being said began (a block number)
        self.phrase_done = False  # checked, or too long to start with the wake word
        self.talked = self.paused = 0.0
        self.looked = 0  # each look costs a quarter of a second of work: three per phrase at most
        self.checks = queue.Queue()
        threading.Thread(target=self._checker, daemon=True).start()
        self.floor = 60.0  # loudness of the room between words: a low percentile of the last 5 s
        self.levels = collections.deque(maxlen=int(5 * RATE / BLOCK))
        self.voice_now = False  # the last block is part of a voice
        self.voiced = self.phrase_voiced = 0.0  # seconds of voice in what is being said
        self.wake_on = True
        self.always = False  # every phrase is passed on, "Penny" or not
        self.capturing = False
        self.hint = False
        self.run, self.unvoiced = 0, 9.0  # blocks in a row that are a voice; how long ago the last one was
        self.looks, self.look_at, self.looking = [], 0.0, False  # what the words were, each time they were read again
        self.asking = False  # she asked something: one short "yes" is all there will be
        self.lock = threading.RLock()
        self.session = 0
        self.over = 0.0  # seconds of your voice on top of ours
        self.echo_left = ECHO_LEFT
        self.noticed, self.quiet = False, 0.0
        self.meter_on = False  # emit raw mic levels for the Home window even while idle
        self._meter_tick = 0
        self.input_device = None  # None = Windows default Sound Mapper
        self.reopen_mic = False
        voice.wait_for = lambda: self.capturing and self.noticed and self.quiet < 0.9

    # commands
    def begin(self, audio=(), greeted=False, wait=NO_SPEECH_S):
        with self.lock:
            self.session += 1
            self.capturing = True
            self.audio = list(audio)
            self.greeted = greeted
            self.wait = wait
            self.started = self.heard = self.quiet = self.spoken = self.first = 0.0
            self.noticed = self.over_voice = False
            self.voiced = 0.0
            self.last_level = 0.0
            self.guess = None
            self.guess_at = -1
            self.looks, self.look_at, self.looking = [], 0.0, False
        emit("listening")

    def cancel(self):
        with self.lock:
            self.session += 1
            self.capturing = False
            if self.always:
                self.begin(greeted=True, wait=float("inf"))

    def listen_always(self, on):
        with self.lock:
            self.always = on
            if on and self.capturing:  # "Penny, what is...": the sentence it is hearing must not be lost
                self.wait = float("inf")
            else:
                self.cancel()

    def ask(self, on):
        """A yes or no is expected: the shortest word counts, and nothing said is taken for a noise."""
        with self.lock:
            self.asking = on

    # audio
    def feed(self, block):
        loud = float(np.sqrt(np.mean(block.astype(np.float32) ** 2)))
        with self.lock:
            self.recent.append(block)
            self.count += 1
            self.levels.append(loud)
            self.floor = max(8.0, sorted(self.levels)[len(self.levels) // 8])
            if self.meter_on:
                self._meter_tick += 1
                if self._meter_tick % 2 == 0:
                    raw_lvl = round(min(1.0, max(0.0, np.log10(max(loud, 1.0) / 14.0) / 2.6)), 2)
                    emit("mic_level", v=raw_lvl)
            regular = 0.0
            if loud > max(self.floor * 1.8, SOFTEST):
                regular = voicing(np.concatenate(list(self.recent)[-3:]))
            # Keys, a mouse and knocks can ring like a voice, but only for a moment: a voice goes on.
            even = steadiness(np.concatenate(list(self.recent)[-3:])) if regular > VOICED else 0.0
            self.run = self.run + 1 if even > STEADY else 0
            fresh = self.unvoiced > 0.4
            self.hint = regular > VOICED  # it may be a voice: enough to look for the name, which the words decide
            self.voice_now = self.run >= 2 or (self.voice_now and even > STEADY - 0.15)
            self.unvoiced = 0.0 if self.voice_now else self.unvoiced + BLOCK / RATE
            talking = self.voice_now or loud > max(self.floor * 2.6, QUIETEST)
            if self.capturing:
                self._capture(block, loud, talking)
            else:
                if self.phrase_done and fresh and self.voice_now:
                    self.phrase = None  # it was only a noise that went on and on; now somebody speaks
                self._spot(block, self.hint or (talking and self.unvoiced < HISS_S))

    def _spot(self, block, talking):
        """Notices its name: the start of every phrase is read."""
        if not self.wake_on or self.voice.mute_wake:
            self.phrase = None
            return
        dt = BLOCK / RATE
        if talking:
            if self.phrase is None:
                self.phrase, self.phrase_done, self.talked, self.looked = self.count - 8, False, 0.0, 0
                self.phrase_voiced = 0.0
            self.talked += dt
            self.phrase_voiced += dt * (self.voice_now or self.hint)
            self.paused = 0.0
        elif self.phrase is not None:
            self.paused += dt
        if self.phrase is None:
            return
        length = (self.count - self.phrase) * dt
        if not self.phrase_done and self.talked >= 0.14 and self.phrase_voiced >= 0.07:
            at_pause = any(abs(self.paused - at) < dt / 2 for at in (0.2, 0.44))  # after its soft last sound
            on_the_way = any(abs(length - at) < dt / 2 for at in (1.2, 1.9))  # said in one breath with the request
            if at_pause or on_the_way:
                self._check(self.phrase)
                self.looked += 1
        if length > 2.4 or self.looked >= 3:
            self.phrase_done = True
        if self.paused >= 0.5:
            self.phrase = None

    def _check(self, start):
        if self.checks.qsize() < 3:
            self.checks.put((self.session, start, self._since(start)))

    def _since(self, start):
        return list(self.recent)[-max(1, min(len(self.recent), self.count - start)):]

    def _checker(self):
        while True:
            session, start, blocks = self.checks.get()
            if session != self.session or self.capturing:
                continue
            try:
                text = self.ears.text(np.concatenate(blocks))
            except Exception as exc:  # this thread must outlive one bad clip
                print(f"check: {exc}", file=sys.stderr)
                continue
            if not WAKE_TEXT.search(text):  # said fast it is over in a third of a second: once more, slower and by itself
                try:
                    text = self.ears.name(np.concatenate(blocks)) or text
                except Exception as exc:
                    print(f"check: {exc}", file=sys.stderr)
            if WAKE_TEXT.search(text) or WAKE_ALONE.match(text):
                with self.lock:
                    if session == self.session and not self.capturing:
                        self._wake(start)

    def _wake(self, start):
        self.voice.hush()
        self.phrase = None
        emit("wake")
        self.begin(self._since(start))  # with everything said since, while it was being recognised

    def _talked_over(self, block, loud):
        """Our voice is on: is that you, on top of it? On headphones nothing of it comes back; from a speaker
        it does, so it is taken out first."""
        self.audio = (self.audio + [block])[-int(PRE_ROLL_S * RATE / BLOCK):]
        self.spoken = self.started = self.voiced = self.quiet = 0.0
        self.noticed = False
        yours, now = 0.0, time.monotonic()
        if self.voice_now or self.over:
            mic = np.concatenate(list(self.recent)[-int(2 * RATE / BLOCK):])
            ref = self.voice.recent(len(mic) / RATE + MAX_LAG_S, now)
            mic = low(mic)
            last = unecho(mic, low(ref), 600, 60)[-3 * BLOCK // 4:]
            left = float(np.sqrt(np.mean(last ** 2)))
            yours = left / max(1.0, float(np.sqrt(np.mean(mic[-3 * BLOCK // 4:] ** 2))))
            if yours < self.echo_left or left < max(self.floor * 1.2, SOFTEST) or voicing(last, RATE // 4) < 0.5:
                yours = 0.0
        self.over = self.over + BLOCK / RATE if yours else max(0.0, self.over - BLOCK / RATE / 4)
        if self.over < (BARGE_CLEAN_S if yours > 0.85 or self.asking else BARGE_AFTER_S) - 1e-6:
            return
        mic = np.concatenate(self.audio)
        rest = unecho(mic, self.voice.recent(len(mic) / RATE + MAX_LAG_S, now)) if yours < 0.85 else mic
        cut = self.voice.sounding
        if cut:
            self.voice.hush(keep=True)
        self.voice.ended = 0.0
        self.audio = [np.clip(rest, -32768, 32767).astype(np.int16)]
        self.spoken = self.voiced = self.started = self.heard = max(0.2, self.over)
        self.first, self.over = 0.0, 0.0
        self.noticed, self.over_voice = True, yours < 0.8
        self.guess, self.guess_at = None, -1
        emit("barge" if cut else "hearing")

    def _capture(self, block, loud, talking):
        dt = BLOCK / RATE
        if self.always and (self.voice.sounding or time.monotonic() - self.voice.ended < TAIL_S):
            self._talked_over(block, loud)
            return
        self.audio.append(block)
        self.started += dt
        level = round(min(1.0, max(0.0, np.log10(max(loud, 1) / max(self.floor * 1.5, 12)) / 2)), 2)
        if not self.voice_now and (self.always or not talking):
            level = 0.0
        if level or self.last_level:
            emit("level", v=level, b=tones(block, RATE, level))
        self.last_level = level
        if self.voice.speaking and not self.always:  # our own "Yes?" may come back through speakers
            self.over_voice = self.over_voice or talking
            self.quiet = 0.0
            if not talking:
                return
        if talking:
            if self.spoken == 0:
                self.first = self.started
            self.spoken += dt
            self.voiced += dt * (self.voice_now or self.asking)  # after a question every sound is read: the words decide
            self.quiet = 0.0
            self.heard = self.started
        else:
            self.quiet += dt
        if not self.greeted and self.started >= GREET_AFTER_S:
            self.greeted = True
            if self.voiced < 0.15:  # only the wake word so far
                self.voice.say("Yes?")
                # Keep only what came after the wake word: a first word may have slipped in.
                self.audio = self.audio[-int(GREET_AFTER_S * RATE / BLOCK):]
                self.spoken = self.started = self.voiced = 0.0
                return
        enough = 0.07 if self.asking else 0.2
        if self.voiced < enough and self.quiet > 0.8 and self.spoken:
            self.spoken = self.voiced = 0.0  # a breath, a click or a cough, not a voice
            self.over_voice = False
        if self.always and not self.noticed and self.voiced >= (enough if self.asking else 0.28):
            self.noticed = True
            emit("hearing")
        if self.voiced < enough:
            if self.started > self.wait:
                self.capturing = False
                emit("nospeech")
            elif len(self.audio) > PRE_ROLL_S * RATE / BLOCK and self.greeted:
                self.audio = self.audio[-int(PRE_ROLL_S * RATE / BLOCK):]
            return
        if self.unvoiced >= 0.45 and self.quiet < 0.2 and not self.looking and self.started - self.look_at >= LOOK_S and self.guess_at != -2:
            self.looking, self.look_at = True, self.started
            threading.Thread(target=self._look, args=(self.session, list(self.audio)), daemon=True).start()
        elif self.unvoiced < 0.1:
            self.looks = []
        if self.quiet >= GUESS_AFTER_S and self.guess_at != self.heard:
            self.guess_at, self.guess = self.heard, None
            threading.Thread(target=self._transcribe, args=(self.session, self.heard, list(self.audio)),
                             daemon=True).start()
        if self.guess is not None and self.guess[0] == self.heard and self.quiet >= patience(self.guess[1]):
            self._finish(*self.guess[1:])
        elif self.started - self.first > MAX_SPEECH_S and self.guess_at != -2:
            self.guess_at = self.heard = -2
            self.quiet = 9.0
            threading.Thread(target=self._transcribe, args=(self.session, -2, list(self.audio)), daemon=True).start()

    def _look(self, session, blocks):
        """Something goes on sounding (a keyboard, a fan, music), so there will be no pause: are there still new words?"""
        raw = self.ears.text(np.concatenate(blocks))
        sure = self.ears.sure
        with self.lock:
            if session != self.session or not self.capturing:
                return
            self.looking = False
            self.looks.append(re.findall(r"\w+", raw.lower()))
            enough = 3 if UNFINISHED.search(clean(raw)) else 2
            if len(self.looks) < enough or any(x != self.looks[-1] for x in self.looks[-enough:]):
                return
            named = bool(WAKE_TEXT.search(raw[:40]) or WAKE_ALONE.match(raw))
            self._finish("" if named and WAKE_ALONE.match(raw) else clean(raw), named, sure)

    def _transcribe(self, session, heard, blocks):
        audio = np.concatenate(blocks)
        raw = self.ears.answer(audio) if self.asking else self.ears.text(audio)
        sure = self.ears.sure
        text, named = raw.strip() if self.asking else clean(raw), bool(WAKE_TEXT.search(raw[:40]) or WAKE_ALONE.match(raw))
        if named and WAKE_ALONE.match(raw) and not (self.asking and re.search(r"yes", raw, re.I)):
            text = ""
        with self.lock:
            if session == self.session:
                self.guess = (heard, text, named, sure)

    def _echo(self, text):
        """Is this our own voice, back through the speakers?"""
        words = re.findall(r"[a-z0-9']+", text.lower())
        now = time.monotonic()
        said = {w for t, s in self.voice.said if now - t < 25 for w in re.findall(r"[a-z0-9']+", s.lower())}
        return bool(words) and self.over_voice and sum(w in said for w in words) >= 0.6 * len(words)

    def _finish(self, text, named, sure=True):
        if text and self.always and self._echo(text):
            text, named = "", False
            self.echo_left = min(0.9, self.echo_left + 0.1)  # this room gives more of it back: be more careful
        if text:
            self.capturing = False
            emit("text", text=text, named=named, sure=sure)
            if self.always:
                self.begin(greeted=True, wait=float("inf"))
            return
        if self.always:
            if named:
                emit("wake")
                self.voice.say("Yes?")
            else:
                emit("quiet")
            self.begin(greeted=True, wait=float("inf"))
            return
        # A noise, or only the wake word: keep listening.
        self.audio, self.spoken, self.voiced, self.guess = self.audio[-10:], 0.0, 0.0, None
        self.started = min(self.started, self.wait / 2)
        if not self.greeted:
            self.greeted = True
            self.voice.say("Yes?")


def microphone(listener):
    """Keep the default microphone open for ever, whatever is plugged in or out."""
    import sounddevice

    ok = None
    while True:
        blocks = queue.Queue(maxsize=250)

        def arrived(data, *_):
            try:
                blocks.put_nowait(np.frombuffer(bytes(data), np.int16))
            except queue.Full:
                pass

        try:
            listener.reopen_mic = False
            with sounddevice.RawInputStream(samplerate=RATE, blocksize=BLOCK, channels=1, dtype="int16",
                                            device=resolve_device("input", listener.input_device), callback=arrived, latency="low"):
                last_sound = time.monotonic()
                while not listener.reopen_mic:
                    block = blocks.get(timeout=4)
                    if np.abs(block).max() > 8:
                        last_sound = time.monotonic()
                        if ok is not True:
                            ok = True
                            emit("mic", ok=True)
                    elif time.monotonic() - last_sound > 10:
                        break  # muted or a virtual microphone: see whether the default has changed
                    listener.feed(block)
                if listener.reopen_mic:
                    continue
        except Exception as exc:
            print(f"microphone: {type(exc).__name__} {exc}", file=sys.stderr)
            if not listener.voice.speaking:
                try:
                    sounddevice._terminate()
                    sounddevice._initialize()
                except Exception:
                    pass
            time.sleep(2)
        if ok is not False:
            ok = False
            emit("mic", ok=False)


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    voice, ears = Voice(), Ears()
    ears.text(np.random.default_rng(0).integers(-900, 900, RATE * 2).astype(np.int16))  # first call is slow
    gc.collect()
    listener = Listener(ears, voice)
    threading.Thread(target=microphone, args=(listener,), daemon=True).start()
    emit("ready")
    for line in sys.stdin:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        cmd = m.get("cmd")
        if cmd == "listen":
            listener.begin(greeted=True, wait=float(m.get("wait", NO_SPEECH_S)))
            if listener.always:
                listener.cancel()
            if m.get("greet"):
                voice.say("Yes?")
        elif cmd == "voice":
            voice.change(str(m.get("name")), float(m.get("speed", 1.08)))
        elif cmd == "always":
            listener.listen_always(bool(m.get("on")))
        elif cmd == "ask":
            listener.ask(bool(m.get("on")))
        elif cmd == "cancel":
            listener.cancel()
        elif cmd == "hush":
            voice.hush()
        elif cmd == "resume":
            voice.resume()
        elif cmd == "wake":
            listener.wake_on = bool(m.get("on"))
        elif cmd == "meter":
            listener.meter_on = bool(m.get("on"))
        elif cmd == "devices":
            mic = (m.get("mic") or "").strip() or None
            spk = (m.get("speaker") or "").strip() or None
            if mic != listener.input_device:
                listener.input_device = mic
                listener.reopen_mic = True
            voice.output_device = spk
        elif cmd == "test_mic":
            def run_test():
                start_count = listener.count
                deadline = time.monotonic() + 3.2
                while time.monotonic() < deadline:
                    time.sleep(0.08)
                with listener.lock:
                    blocks = list(listener.recent)[-max(1, min(len(listener.recent), max(1, listener.count - start_count))):]
                if not blocks:
                    emit("mic_test", ok=False, text="")
                    return
                try:
                    heard = ears.text(np.concatenate(blocks))
                    emit("mic_test", ok=True, text=heard)
                except Exception:
                    emit("mic_test", ok=False, text="")

            threading.Thread(target=run_test, daemon=True).start()
        elif cmd == "say":
            follow = m.get("listen")

            def then(follow=follow):
                emit("spoken")
                if follow and not listener.always:
                    listener.begin(greeted=True)

            voice.say(str(m.get("text", ""))[:1500], then, bool(m.get("add")))
    os._exit(0)


if __name__ == "__main__":
    main()
