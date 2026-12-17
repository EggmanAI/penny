from __future__ import annotations

import array
import math
import sys
import time
import wave
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import penny_sounds as ps

FULL_SCALE = 32767.0


def _samples(pcm: bytes) -> array.array:
    assert isinstance(pcm, bytes)
    assert len(pcm) > 0 and len(pcm) % 2 == 0
    arr = array.array("h")
    arr.frombytes(pcm)
    return arr


def _peak_ratio(pcm: bytes) -> float:
    arr = _samples(pcm)
    return max(abs(v) for v in arr) / FULL_SCALE


@pytest.mark.parametrize(
    "fn, kwargs, expected_sec",
    [
        (ps.chalk, {"seconds": 0.5, "speed": 0.5, "seed": 1}, 0.5),
        (ps.chalk, {"seconds": 1.4, "speed": 0.9, "seed": 2}, 1.4),
        (ps.highlighter, {"seconds": 0.6, "seed": 1}, 0.6),
        (ps.eraser, {"seconds": 0.9, "strokes": 3, "seed": 1}, 0.9),
        (ps.pencil, {"seconds": 0.75, "speed": 0.3, "seed": 1}, 0.75),
        (ps.board_slide, {"seconds": 1.0}, 1.0),
        (ps.chalk_tap, {"seed": 1}, 0.06),
    ],
)
def test_length_in_samples_within_two_percent(fn, kwargs, expected_sec: float) -> None:
    pcm = fn(**kwargs)
    got_samples = len(pcm) // 2
    want_samples = expected_sec * ps.RATE
    assert abs(got_samples - want_samples) <= want_samples * 0.02


def test_fixed_sound_durations() -> None:
    assert len(ps.right()) // 2 < int(0.600 * ps.RATE)
    assert len(ps.wrong()) // 2 < int(0.500 * ps.RATE)
    assert len(ps.pop()) // 2 < int(0.090 * ps.RATE)
    assert len(ps.level_up()) // 2 < int(1.400 * ps.RATE)


def _all_sounds() -> list[tuple[str, bytes]]:
    return [
        ("chalk", ps.chalk(0.5, speed=0.5, seed=0)),
        ("chalk_tap", ps.chalk_tap(seed=0)),
        ("highlighter", ps.highlighter(0.5, seed=0)),
        ("eraser", ps.eraser(0.8, strokes=3, seed=0)),
        ("pencil", ps.pencil(0.5, speed=0.6, seed=0)),
        ("board_slide", ps.board_slide(1.0)),
        ("right", ps.right()),
        ("wrong", ps.wrong()),
        ("pop", ps.pop()),
        ("level_up", ps.level_up()),
    ]


def test_starts_and_ends_near_zero() -> None:
    edge_limit = int(0.01 * FULL_SCALE)
    for name, pcm in _all_sounds():
        arr = _samples(pcm)
        assert abs(arr[0]) <= edge_limit, f"{name} start click: {arr[0]}"
        assert abs(arr[1]) <= edge_limit, f"{name} near-start click: {arr[1]}"
        assert abs(arr[-1]) <= edge_limit, f"{name} end click: {arr[-1]}"
        assert abs(arr[-2]) <= edge_limit, f"{name} near-end click: {arr[-2]}"


def test_loudness_limits() -> None:
    effects = {"chalk", "pencil", "highlighter", "eraser"}
    for name, pcm in _all_sounds():
        peak = _peak_ratio(pcm)
        assert 0.15 <= peak <= 0.50, f"{name} peak {peak:.3f} outside [0.15, 0.50]"
        if name in effects:
            assert peak < 0.22, f"effect {name} peak {peak:.3f} not under 0.22"


def test_deterministic_same_arguments() -> None:
    assert ps.chalk(0.4, speed=0.7, seed=42) == ps.chalk(0.4, speed=0.7, seed=42)
    assert ps.chalk_tap(seed=9) == ps.chalk_tap(seed=9)
    assert ps.highlighter(0.4, seed=7) == ps.highlighter(0.4, seed=7)
    assert ps.eraser(0.7, strokes=3, seed=5) == ps.eraser(0.7, strokes=3, seed=5)
    assert ps.pencil(0.4, speed=0.2, seed=11) == ps.pencil(0.4, speed=0.2, seed=11)
    assert ps.board_slide(0.8) == ps.board_slide(0.8)
    assert ps.right() == ps.right()
    assert ps.wrong() == ps.wrong()
    assert ps.pop() == ps.pop()
    assert ps.level_up() == ps.level_up()


def test_different_seeds_produce_different_bytes() -> None:
    assert ps.chalk(0.4, speed=0.5, seed=0) != ps.chalk(0.4, speed=0.5, seed=1)
    assert ps.chalk_tap(seed=0) != ps.chalk_tap(seed=1)
    assert ps.highlighter(0.4, seed=0) != ps.highlighter(0.4, seed=1)
    assert ps.eraser(0.7, strokes=3, seed=0) != ps.eraser(0.7, strokes=3, seed=1)
    assert ps.pencil(0.4, speed=0.5, seed=0) != ps.pencil(0.4, speed=0.5, seed=1)


def test_speed_limit_allows_three_times_target() -> None:
    # Target is 40 ms per second of audio; allow 3x (120 ms/s) for slower machines.
    budget_per_sec = 0.120
    cases = [
        ("chalk", lambda: ps.chalk(1.0, speed=0.6, seed=3), 1.0),
        ("highlighter", lambda: ps.highlighter(1.0, seed=3), 1.0),
        ("eraser", lambda: ps.eraser(1.0, strokes=3, seed=3), 1.0),
        ("pencil", lambda: ps.pencil(1.0, speed=0.6, seed=3), 1.0),
        ("board_slide", lambda: ps.board_slide(1.0), 1.0),
        ("level_up", ps.level_up, 1.15),
    ]
    for name, fn, audio_sec in cases:
        t0 = time.perf_counter()
        fn()
        elapsed = time.perf_counter() - t0
        assert elapsed <= budget_per_sec * audio_sec, (
            f"{name} took {elapsed * 1000:.1f} ms for {audio_sec:.2f}s of audio"
        )


def test_cli_writes_wav_files(tmp_path: Path) -> None:
    rc = ps.main([str(tmp_path)])
    assert rc == 0
    wavs = sorted(p.name for p in tmp_path.glob("*.wav"))
    assert len(wavs) == 15
    for name in wavs:
        with wave.open(str(tmp_path / name), "rb") as wf:
            assert wf.getnchannels() == 1
            assert wf.getsampwidth() == 2
            assert wf.getframerate() == ps.RATE
            assert wf.getnframes() > 0


def test_no_strong_energy_above_7khz() -> None:
    # 2nd-order Butterworth high-pass at 7 kHz checks that harsh highs stay well attenuated.
    w0 = math.tau * 7000.0 / ps.RATE
    cos_w0 = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * 0.7071)
    inv_a0 = 1.0 / (1.0 + alpha)
    b0 = (1.0 + cos_w0) * 0.5 * inv_a0
    b1 = -(1.0 + cos_w0) * inv_a0
    b2 = b0
    a1 = (-2.0 * cos_w0) * inv_a0
    a2 = (1.0 - alpha) * inv_a0

    for name, pcm in _all_sounds():
        arr = _samples(pcm)
        x1 = x2 = y1 = y2 = 0.0
        total_sq = 0.0
        high_sq = 0.0
        for s in arr:
            x = s / FULL_SCALE
            y0 = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
            x2 = x1
            x1 = x
            y2 = y1
            y1 = y0
            total_sq += x * x
            high_sq += y0 * y0
        ratio = math.sqrt(high_sq / max(1e-12, total_sq))
        assert ratio < 0.25, f"{name} has harsh high-frequency ratio {ratio:.3f}"
