from __future__ import annotations

import array
import io
import math
import random
import struct
import sys
import wave
from pathlib import Path

RATE = 24000  # mono, 16 bit

_FULL_SCALE = 32767.0
_MIN_FADE_SAMPLES = int(math.ceil(0.003 * RATE))  # 3 ms minimum anti-click ramp

# Precomputed byte-to-bipolar-float table lets randbytes() generate noise in C speed.
_BYTE_TO_FLOAT: tuple[float, ...] = tuple((b / 127.5) - 1.0 for b in range(256))


def _clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def _biquad_lp(cutoff_hz: float, q: float = 0.7071) -> tuple[float, float, float, float, float]:
    """Second-order Butterworth low-pass coefficients (b0, b1, b2, a1, a2) with a true Nyquist zero."""
    w0 = math.tau * min(cutoff_hz, RATE * 0.42) / RATE
    cos_w0 = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * q)
    inv_a0 = 1.0 / (1.0 + alpha)
    b1 = (1.0 - cos_w0) * inv_a0
    b0 = 0.5 * b1
    b2 = b0
    a1 = (-2.0 * cos_w0) * inv_a0
    a2 = (1.0 - alpha) * inv_a0
    return b0, b1, b2, a1, a2


def _hp_alpha(cutoff_hz: float) -> float:
    # One-pole high-pass retention coefficient for RATE.
    rc = 1.0 / (math.tau * cutoff_hz)
    dt = 1.0 / RATE
    return rc / (rc + dt)


def _apply_fades_and_pack(
    buf: list[float],
    target_peak: float,
    fade_in_ms: float = 4.0,
    fade_out_ms: float = 6.0,
) -> bytes:
    """Apply click-free fades, peak-normalize, and return little-endian int16 PCM."""
    n = len(buf)
    if n == 0:
        return b""

    fi = max(_MIN_FADE_SAMPLES, int(round(fade_in_ms * 0.001 * RATE)))
    fo = max(_MIN_FADE_SAMPLES, int(round(fade_out_ms * 0.001 * RATE)))
    if fi + fo > n:
        half = n // 2
        fi = min(fi, half)
        fo = min(fo, n - fi)

    if fi > 1:
        inv_fi = 1.0 / (fi - 1)
        for i in range(fi):
            # Half-cosine ramp avoids slope discontinuities at the start.
            buf[i] *= 0.5 - 0.5 * math.cos(math.pi * i * inv_fi)
    buf[0] = 0.0

    if fo > 1:
        inv_fo = 1.0 / (fo - 1)
        start_o = n - fo
        for k in range(fo):
            buf[start_o + k] *= 0.5 + 0.5 * math.cos(math.pi * k * inv_fo)
    buf[-1] = 0.0

    peak = 0.0
    for v in buf:
        av = -v if v < 0.0 else v
        if av > peak:
            peak = av

    scale = (target_peak * _FULL_SCALE / peak) if peak > 1e-12 else 0.0
    out = array.array("h", (int(round(v * scale)) for v in buf))
    out[0] = 0
    out[-1] = 0
    if sys.byteorder != "little":
        out.byteswap()
    return out.tobytes()


def _make_grain_envelope(
    n: int,
    rng: random.Random,
    knots_per_sec: float,
    floor: float,
    span: float,
) -> list[float]:
    """Build a smoothly interpolated irregular gain curve at control-rate speed."""
    step = max(8, int(RATE / max(1.0, knots_per_sec)))
    num_knots = (n // step) + 3
    knots = [floor + span * (rng.random() ** 0.85) for _ in range(num_knots)]
    env = [0.0] * n
    idx = 0
    k = 0
    inv_step = 1.0 / step
    while idx < n:
        v0 = knots[k]
        dv = (knots[k + 1] - v0) * inv_step
        end = idx + step
        if end > n:
            end = n
        cur = v0
        for i in range(idx, end):
            env[i] = cur
            cur += dv
        idx = end
        k += 1
    return env


def _add_damped_sine(
    buf: list[float],
    start: int,
    length: int,
    freq: float,
    amp: float,
    decay_sec: float,
    attack_sec: float = 0.004,
) -> None:
    """Accumulate a damped sine via a 2-multiply digital resonator (no per-sample sin)."""
    n = len(buf)
    if start >= n or length <= 0:
        return
    end = min(n, start + length)
    count = end - start
    w = math.tau * freq / RATE
    r = math.exp(-1.0 / max(1e-4, decay_sec * RATE))
    c1 = 2.0 * r * math.cos(w)
    c2 = r * r
    y2 = 0.0
    y1 = amp * r * math.sin(w)
    att = max(1, int(round(attack_sec * RATE)))

    if att > 1:
        inv_att = 1.0 / att
        for k in range(count):
            y0 = c1 * y1 - c2 * y2
            y2 = y1
            y1 = y0
            if k < att:
                buf[start + k] += y0 * (k * inv_att)
            else:
                buf[start + k] += y0
    else:
        for k in range(count):
            y0 = c1 * y1 - c2 * y2
            y2 = y1
            y1 = y0
            buf[start + k] += y0


def _add_marimba_note(
    buf: list[float],
    start: int,
    freq: float,
    amp: float,
    dur_sec: float,
) -> None:
    """Warm rosewood marimba bar: fundamental, soft 4th overtone, and felt mallet knock."""
    length = int(round(dur_sec * RATE))
    # Fundamental carries the warm woody pitch.
    _add_damped_sine(buf, start, length, freq, amp, decay_sec=dur_sec * 0.42, attack_sec=0.004)
    # Rosewood bars have a soft harmonic near 3.98x that fades quickly.
    if freq * 3.98 < 6200.0:
        _add_damped_sine(
            buf, start, length // 2, freq * 3.98, amp * 0.14, decay_sec=dur_sec * 0.10, attack_sec=0.003
        )
    # Gentle warm 2nd harmonic body adds fullness without turning bright.
    _add_damped_sine(buf, start, length // 2, freq * 2.0, amp * 0.08, decay_sec=dur_sec * 0.14, attack_sec=0.004)
    # Brief soft yarn-mallet contact thud.
    mallet_len = min(length, int(0.018 * RATE))
    _add_damped_sine(buf, start, mallet_len, freq * 1.48, amp * 0.12, decay_sec=0.005, attack_sec=0.002)


def chalk(seconds: float, speed: float = 0.5, seed: int = 0) -> bytes:
    secs = max(0.02, float(seconds))
    spd = _clamp01(float(speed))
    n = max(2, int(round(secs * RATE)))
    rng = random.Random(seed * 7919 + 101)

    raw = rng.randbytes(n)
    b2f = _BYTE_TO_FLOAT
    # Grain modulation follows drawing speed: slower = sparser catches, faster = tighter chatter.
    grain_env = _make_grain_envelope(n, rng, 9.0 + 14.0 * spd, floor=0.10, span=0.90)
    pressure_env = _make_grain_envelope(n, rng, 3.2 + 2.5 * spd, floor=0.55, span=0.45)

    # A low, crumbly rub, coarse enough to hear the single catches.
    a_hp = _hp_alpha(260.0 + 90.0 * spd)
    b0, b1, b2, a1, a2 = _biquad_lp(1250.0 + 450.0 * spd + rng.uniform(-90.0, 90.0))
    # The dull body of a heavy board (~650-800 Hz): this is what tells chalk from a pencil.
    res_f = 640.0 + 140.0 * spd + rng.uniform(-50.0, 50.0)
    res_r = 0.91
    res_c1 = 2.0 * res_r * math.cos(math.tau * res_f / RATE)
    res_c2 = res_r * res_r

    buf = [0.0] * n
    hp = 0.0
    prev_x = 0.0
    x1 = x2 = y1 = y2 = 0.0
    r1 = r2 = 0.0

    for i in range(n):
        x = b2f[raw[i]]
        hp = a_hp * (hp + x - prev_x)
        prev_x = x
        y0 = b0 * hp + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2 = x1
        x1 = hp
        y2 = y1
        y1 = y0
        r0 = 0.08 * y0 + res_c1 * r1 - res_c2 * r2
        r2 = r1
        r1 = r0
        buf[i] = (y0 + r0 * 0.45) * grain_env[i] * pressure_env[i]

    # Soft dry tap as the chalk first meets the slate.
    tap_len = min(n, int(0.032 * RATE))
    tap_f = 880.0 + rng.uniform(-70.0, 70.0)
    _add_damped_sine(buf, 0, tap_len, tap_f, 0.24, decay_sec=0.008, attack_sec=0.003)
    _add_damped_sine(buf, 0, tap_len, tap_f * 1.82, 0.12, decay_sec=0.005, attack_sec=0.003)

    target = 0.185 + rng.uniform(-0.01, 0.012)
    return _apply_fades_and_pack(buf, target_peak=target, fade_in_ms=4.0, fade_out_ms=min(35.0, secs * 220.0))


def chalk_tap(seed: int = 0) -> bytes:
    n = int(round(0.060 * RATE))  # 60 ms
    rng = random.Random(seed * 7919 + 202)
    raw = rng.randbytes(n)
    b2f = _BYTE_TO_FLOAT

    a_hp = _hp_alpha(800.0)
    b0, b1, b2, a1, a2 = _biquad_lp(3400.0 + rng.uniform(-220.0, 220.0))
    decay = math.exp(-1.0 / (0.010 * RATE))

    buf = [0.0] * n
    hp = 0.0
    prev_x = 0.0
    x1 = x2 = y1 = y2 = 0.0
    env = 1.0
    for i in range(n):
        x = b2f[raw[i]]
        hp = a_hp * (hp + x - prev_x)
        prev_x = x
        y0 = b0 * hp + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2 = x1
        x1 = hp
        y2 = y1
        y1 = y0
        buf[i] = y0 * env
        env *= decay

    # Crisp dry mineral body modes for chalk tapping slate.
    f0 = 960.0 + rng.uniform(-85.0, 85.0)
    _add_damped_sine(buf, 0, n, f0, 0.42, decay_sec=0.010, attack_sec=0.003)
    _add_damped_sine(buf, 0, n, f0 * 1.76, 0.22, decay_sec=0.006, attack_sec=0.003)

    target = 0.195 + rng.uniform(-0.008, 0.008)
    return _apply_fades_and_pack(buf, target_peak=target, fade_in_ms=3.5, fade_out_ms=10.0)


def highlighter(seconds: float, seed: int = 0) -> bytes:
    secs = max(0.02, float(seconds))
    n = max(2, int(round(secs * RATE)))
    rng = random.Random(seed * 7919 + 303)

    raw = rng.randbytes(n)
    b2f = _BYTE_TO_FLOAT
    # Steady felt pressure with gentle organic swell and a separate murmur envelope for the faint squeak.
    glide_env = _make_grain_envelope(n, rng, 4.0, floor=0.72, span=0.28)
    squeak_env = _make_grain_envelope(n, rng, 5.5, floor=0.0, span=1.0)

    a_hp = _hp_alpha(320.0)
    b0, b1, b2, a1, a2 = _biquad_lp(2150.0 + rng.uniform(-150.0, 150.0))

    # Very quiet, soft narrow-band felt squeak around ~2.4 kHz, kept gentle so it never grates.
    sq_freq = 2400.0 + rng.uniform(-180.0, 200.0)
    sq_phase = rng.uniform(0.0, math.tau)
    sq_inc = math.tau * sq_freq / RATE
    drift_inc = math.tau * (1.8 + rng.uniform(0.0, 1.2)) / RATE
    drift_phase = rng.uniform(0.0, math.tau)

    buf = [0.0] * n
    hp = 0.0
    prev_x = 0.0
    x1 = x2 = y1 = y2 = 0.0
    # Digital oscillator state for the whisper-quiet squeak without per-sample sin overhead.
    cos_inc = math.cos(sq_inc)
    sin_inc = math.sin(sq_inc)
    sc = math.cos(sq_phase)
    ss = math.sin(sq_phase)
    # Slow cosine modulation gently bends squeak presence in and out.
    d_cos = math.cos(drift_inc)
    d_sin = math.sin(drift_inc)
    dc = math.cos(drift_phase)
    ds = math.sin(drift_phase)

    for i in range(n):
        x = b2f[raw[i]]
        hp = a_hp * (hp + x - prev_x)
        prev_x = x
        y0 = b0 * hp + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2 = x1
        x1 = hp
        y2 = y1
        y1 = y0

        # Rotate oscillators by one sample step.
        n_sc = sc * cos_inc - ss * sin_inc
        ss = sc * sin_inc + ss * cos_inc
        sc = n_sc

        n_dc = dc * d_cos - ds * d_sin
        ds = dc * d_sin + ds * d_cos
        dc = n_dc

        sq_gate = squeak_env[i] * (0.5 + 0.5 * dc)
        buf[i] = y0 * glide_env[i] + ss * (0.022 * sq_gate * sq_gate)

    target = 0.175 + rng.uniform(-0.008, 0.010)
    return _apply_fades_and_pack(buf, target_peak=target, fade_in_ms=10.0, fade_out_ms=min(40.0, secs * 240.0))


def eraser(seconds: float, strokes: int = 3, seed: int = 0) -> bytes:
    secs = max(0.05, float(seconds))
    n = max(2, int(round(secs * RATE)))
    num_strokes = max(1, int(strokes))
    rng = random.Random(seed * 7919 + 404)

    raw = rng.randbytes(n)
    b2f = _BYTE_TO_FLOAT
    # Slightly varied stroke widths make back-and-forth rubbing feel hand-paced.
    weights = [rng.uniform(0.84, 1.16) for _ in range(num_strokes)]
    total_w = sum(weights)
    stroke_lens = [max(1, int(round(n * w / total_w))) for w in weights]
    stroke_lens[-1] = max(1, n - sum(stroke_lens[:-1]))

    # Soft broad felt-on-slate friction: low-mid warmth, very little above 2 kHz.
    a_hp = _hp_alpha(170.0)
    lp_fwd = _biquad_lp(1550.0 + rng.uniform(-120.0, 120.0))
    lp_back = _biquad_lp(1250.0 + rng.uniform(-100.0, 100.0))

    buf = [0.0] * n
    hp = 0.0
    prev_x = 0.0
    x1 = x2 = y1 = y2 = 0.0

    pos = 0
    for s_idx, s_len in enumerate(stroke_lens):
        if pos >= n:
            break
        end = min(n, pos + s_len)
        span = end - pos
        b0, b1, b2, a1, a2 = lp_fwd if (s_idx % 2 == 0) else lp_back
        stroke_gain = rng.uniform(0.86, 1.05)
        inv_span = math.pi / max(1, span)
        # Step through a raised-sine whoosh envelope using a cheap phasor.
        ec = 1.0
        es = 0.0
        step_c = math.cos(inv_span)
        step_s = math.sin(inv_span)
        for i in range(pos, end):
            x = b2f[raw[i]]
            hp = a_hp * (hp + x - prev_x)
            prev_x = x
            y0 = b0 * hp + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
            x2 = x1
            x1 = hp
            y2 = y1
            y1 = y0
            # Soft dip to 0.08 at stroke reversals keeps passes connected like a real hand.
            whoosh = 0.08 + 0.92 * (es * es)
            buf[i] = y0 * whoosh * stroke_gain
            n_ec = ec * step_c - es * step_s
            es = ec * step_s + es * step_c
            ec = n_ec
        pos = end

    target = 0.185 + rng.uniform(-0.010, 0.010)
    return _apply_fades_and_pack(buf, target_peak=target, fade_in_ms=12.0, fade_out_ms=min(45.0, secs * 220.0))


def pencil(seconds: float, speed: float = 0.5, seed: int = 0) -> bytes:
    secs = max(0.02, float(seconds))
    spd = _clamp01(float(speed))
    n = max(2, int(round(secs * RATE)))
    rng = random.Random(seed * 7919 + 505)

    raw = rng.randbytes(n)
    b2f = _BYTE_TO_FLOAT
    # A thin, even whisper on paper: high and steady where chalk is low and crumbly.
    grain_env = _make_grain_envelope(n, rng, 60.0 + 70.0 * spd, floor=0.62, span=0.38)
    pressure_env = _make_grain_envelope(n, rng, 4.5 + 3.0 * spd, floor=0.58, span=0.42)

    a_hp = _hp_alpha(2700.0 + 300.0 * spd)
    b0, b1, b2, a1, a2 = _biquad_lp(3700.0 + 300.0 * spd + rng.uniform(-120.0, 120.0))

    buf = [0.0] * n
    hp = 0.0
    prev_x = 0.0
    x1 = x2 = y1 = y2 = 0.0
    for i in range(n):
        x = b2f[raw[i]]
        hp = a_hp * (hp + x - prev_x)
        prev_x = x
        y0 = b0 * hp + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2 = x1
        x1 = hp
        y2 = y1
        y1 = y0
        buf[i] = y0 * grain_env[i] * pressure_env[i]

    # Tiny delicate graphite touch-down on paper.
    touch_len = min(n, int(0.014 * RATE))
    _add_damped_sine(buf, 0, touch_len, 1680.0 + rng.uniform(-120.0, 120.0), 0.08, decay_sec=0.004, attack_sec=0.003)

    target = 0.175 + rng.uniform(-0.008, 0.010)
    return _apply_fades_and_pack(buf, target_peak=target, fade_in_ms=5.0, fade_out_ms=min(30.0, secs * 220.0))


def board_slide(seconds: float = 1.0) -> bytes:
    secs = max(0.15, float(seconds))
    n = max(2, int(round(secs * RATE)))
    rng = random.Random(9001)

    raw = rng.randbytes(n)
    b2f = _BYTE_TO_FLOAT

    # Board glides down over the first ~82% of duration, then hits the wooden bottom stop.
    slide_end = int(n * 0.84)
    thump_at = int(n * 0.80)

    a_hp = _hp_alpha(65.0)
    b0, b1, b2, a1, a2 = _biquad_lp(560.0)
    # Hollow wooden track resonance around ~155 Hz.
    tr_r = 0.965
    tr_c1 = 2.0 * tr_r * math.cos(math.tau * 155.0 / RATE)
    tr_c2 = tr_r * tr_r

    buf = [0.0] * n
    hp = 0.0
    prev_x = 0.0
    x1 = x2 = y1 = y2 = 0.0
    r1 = r2 = 0.0

    inv_slide = math.pi / max(1, slide_end)
    ec = 1.0
    es = 0.0
    sc = math.cos(inv_slide)
    ss = math.sin(inv_slide)

    for i in range(slide_end):
        x = b2f[raw[i]]
        hp = a_hp * (hp + x - prev_x)
        prev_x = x
        y0 = b0 * hp + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2 = x1
        x1 = hp
        y2 = y1
        y1 = y0
        r0 = 0.04 * y0 + tr_c1 * r1 - tr_c2 * r2
        r2 = r1
        r1 = r0
        buf[i] = (y0 * 0.72 + r0 * 0.35) * (es ** 0.85)
        n_ec = ec * sc - es * ss
        es = ec * ss + es * sc
        ec = n_ec

    # Soft heavy wooden thump as the frame meets the bottom rail, plus a tiny secondary settle.
    thump_len = n - thump_at
    _add_damped_sine(buf, thump_at, thump_len, 78.0, 0.95, decay_sec=0.055, attack_sec=0.004)
    _add_damped_sine(buf, thump_at, thump_len, 142.0, 0.52, decay_sec=0.032, attack_sec=0.003)
    _add_damped_sine(buf, thump_at, min(thump_len, int(0.045 * RATE)), 290.0, 0.20, decay_sec=0.014, attack_sec=0.003)

    settle_at = min(n - 1, thump_at + int(0.055 * RATE))
    settle_len = n - settle_at
    if settle_len > 16:
        _add_damped_sine(buf, settle_at, settle_len, 96.0, 0.22, decay_sec=0.030, attack_sec=0.004)

    return _apply_fades_and_pack(buf, target_peak=0.34, fade_in_ms=14.0, fade_out_ms=25.0)


def right() -> bytes:
    # Three ascending rosewood marimba notes (C5, E5, G5), total 480 ms (< 600 ms).
    n = int(round(0.480 * RATE))
    buf = [0.0] * n
    notes = (
        (0.000, 523.25, 0.78, 0.22),
        (0.095, 659.25, 0.86, 0.24),
        (0.190, 783.99, 1.00, 0.29),
    )
    for t_sec, freq, amp, dur in notes:
        _add_marimba_note(buf, int(round(t_sec * RATE)), freq, amp, dur)
    return _apply_fades_and_pack(buf, target_peak=0.34, fade_in_ms=4.0, fade_out_ms=28.0)


def wrong() -> bytes:
    # Two gentle low marimba notes stepping softly down (D4 -> B3), total 420 ms (< 500 ms).
    n = int(round(0.420 * RATE))
    buf = [0.0] * n
    _add_marimba_note(buf, 0, 293.66, 0.88, 0.21)
    _add_marimba_note(buf, int(round(0.135 * RATE)), 246.94, 0.95, 0.28)
    return _apply_fades_and_pack(buf, target_peak=0.30, fade_in_ms=5.0, fade_out_ms=32.0)


def pop() -> bytes:
    # Tiny warm rising bubble pop, 68 ms (< 90 ms).
    n = int(round(0.068 * RATE))
    buf = [0.0] * n
    phase = 0.0
    inv_n = 1.0 / n
    f_start = 340.0
    f_end = 940.0
    decay_k = math.exp(-1.0 / (0.015 * RATE))
    env = 1.0
    for i in range(n):
        u = i * inv_n
        # Smooth upward pitch sweep mimics a real air bubble bursting.
        freq = f_start + (f_end - f_start) * (u ** 0.75)
        phase += math.tau * freq / RATE
        buf[i] = math.sin(phase) * env
        env *= decay_k
    return _apply_fades_and_pack(buf, target_peak=0.28, fade_in_ms=3.5, fade_out_ms=10.0)


def level_up() -> bytes:
    # Cheerful warm marimba run up a C major 9th/octave landing, total 1.15 s (< 1.4 s).
    n = int(round(1.15 * RATE))
    buf = [0.0] * n
    notes = (
        (0.000, 523.25, 0.72, 0.24),  # C5
        (0.105, 659.25, 0.78, 0.24),  # E5
        (0.210, 783.99, 0.84, 0.26),  # G5
        (0.320, 987.77, 0.88, 0.28),  # B5
        (0.440, 1046.50, 1.00, 0.68),  # C6
        (0.448, 523.25, 0.42, 0.62),  # warm octave undertone
        (0.452, 783.99, 0.36, 0.56),  # warm fifth resonance
    )
    for t_sec, freq, amp, dur in notes:
        _add_marimba_note(buf, int(round(t_sec * RATE)), freq, amp, dur)
    return _apply_fades_and_pack(buf, target_peak=0.36, fade_in_ms=4.0, fade_out_ms=55.0)


def _pcm_to_wav_bytes(pcm: bytes) -> bytes:
    bio = io.BytesIO()
    with wave.open(bio, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(RATE)
        wf.writeframes(pcm)
    return bio.getvalue()


def _export_folder(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    clips: list[tuple[str, bytes]] = [
        ("chalk_short.wav", chalk(0.45, speed=0.4, seed=1)),
        ("chalk_long.wav", chalk(1.5, speed=0.65, seed=2)),
        ("chalk_tap.wav", chalk_tap(seed=1)),
        ("highlighter_short.wav", highlighter(0.45, seed=1)),
        ("highlighter_long.wav", highlighter(1.4, seed=2)),
        ("eraser_short.wav", eraser(0.65, strokes=2, seed=1)),
        ("eraser_long.wav", eraser(1.6, strokes=4, seed=2)),
        ("pencil_short.wav", pencil(0.45, speed=0.4, seed=1)),
        ("pencil_long.wav", pencil(1.5, speed=0.7, seed=2)),
        ("board_slide_short.wav", board_slide(0.65)),
        ("board_slide_long.wav", board_slide(1.2)),
        ("right.wav", right()),
        ("wrong.wav", wrong()),
        ("pop.wav", pop()),
        ("level_up.wav", level_up()),
    ]
    for filename, pcm in clips:
        # Validate even byte alignment before writing WAV header + samples.
        assert len(pcm) % 2 == 0
        struct.unpack_from("<h", pcm, 0)
        (folder / filename).write_bytes(_pcm_to_wav_bytes(pcm))


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("Usage: python penny_sounds.py FOLDER", file=sys.stderr)
        return 2
    _export_folder(Path(args[0]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
