#!/usr/bin/env python3
"""
Vibe Sampling Producer Engine
Repeatable, genre-swappable sample-based beat production pipeline (no DAW required).

Subcommands:
  list-presets
  new-project --slug SLUG [--preset PRESET] [--bpm BPM] [--pitch SEMITONES]
  analyze --audio PATH [--bars 2]
  chop --project DIR --audio PATH [--start-sec SEC] [--bars 2] [--pitch SEMITONES] [--pitch-mode tape|pitch_only]
  flip --project DIR [--verse "1,2,..."] [--hook "1,2,..."]
  bass --project DIR [--cutoff 140] [--drive 2.4]
  drums --project DIR [--drum-audio PATH] [--perc-audio PATH] [--style boom_bap|trap|boogaloo] [--fallback-kit]
  arrange --project DIR [--intro-audio PATH] [--intro-start-sec 0] [--intro-shift auto|INT] [--vocals-audio PATH]
  build-desk --project DIR
  run-all --project DIR --main-audio PATH [--intro-audio PATH] [--drum-audio PATH] [--perc-audio PATH] [--vocals-audio PATH] [--fallback-kit]
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import librosa
import numpy as np
import soundfile as sf
from scipy import signal

SR = 44100
ROOT_DIR = Path(__file__).resolve().parent
PRESETS_PATH = ROOT_DIR / "presets.json"
PROJECTS_DIR = ROOT_DIR / "projects"
DRUM_KITS_DIR = ROOT_DIR / "drum-kits"
SCRATCH_VOCALS_DIR = ROOT_DIR / "scratch-vocals"

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# Krumhansl-Kessler key profiles
KK_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KK_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


# ---------------------------------------------------------------------------
# Audio I/O & Core DSP Utilities
# ---------------------------------------------------------------------------

def ensure_stereo(y: np.ndarray) -> np.ndarray:
    """Return float32 array with shape (2, N)."""
    y = np.asarray(y, dtype=np.float32)
    if y.ndim == 1:
        return np.vstack([y, y])
    if y.shape[0] == 2:
        return y
    if y.shape[1] == 2:
        return y.T
    if y.shape[0] > 2:
        return y[:2, :]
    return np.vstack([y[0], y[0]])


def load_audio_stereo(path: str | Path, sr: int = SR) -> Tuple[np.ndarray, int]:
    """Load wav/mp3/flac/m4a into float32 stereo (2, N) at target sample rate."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Audio file not found: {p}")
    try:
        data, orig_sr = sf.read(str(p), always_2d=True, dtype="float32")
        y = ensure_stereo(data.T)
        if orig_sr != sr:
            y = np.vstack([
                librosa.resample(y[0], orig_sr=orig_sr, target_sr=sr),
                librosa.resample(y[1], orig_sr=orig_sr, target_sr=sr),
            ])
        return y.astype(np.float32), sr
    except Exception:
        # Fallback via ffmpeg for mp3/m4a/etc.
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(p), "-ar", str(sr), "-ac", "2", tmp_path],
                check=True,
            )
            data, _ = sf.read(tmp_path, always_2d=True, dtype="float32")
            return ensure_stereo(data.T).astype(np.float32), sr
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)


def save_wav(path: str | Path, y: np.ndarray, sr: int = SR) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    y_st = ensure_stereo(y)
    peak = float(np.max(np.abs(y_st))) if y_st.size else 0.0
    if peak > 0.99:
        y_st = y_st * (0.98 / peak)
    sf.write(str(p), y_st.T, sr, subtype="PCM_24")


def wav_to_mp3(wav_path: Path, mp3_path: Path, bitrate: str = "192k") -> bool:
    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-i", str(wav_path), "-codec:a", "libmp3lame", "-b:a", bitrate, str(mp3_path)],
        check=True,
    )
    return True


def apply_fade(y: np.ndarray, fade_in_ms: float = 3.0, fade_out_ms: float = 3.0, sr: int = SR) -> np.ndarray:
    y = ensure_stereo(y).copy()
    n = y.shape[1]
    fi = min(int(sr * fade_in_ms / 1000.0), n // 2)
    fo = min(int(sr * fade_out_ms / 1000.0), n // 2)
    if fi > 1:
        ramp = np.linspace(0.0, 1.0, fi, dtype=np.float32)
        y[:, :fi] *= ramp
    if fo > 1:
        ramp = np.linspace(1.0, 0.0, fo, dtype=np.float32)
        y[:, -fo:] *= ramp
    return y


def normalize_rms(y: np.ndarray, target_dbfs: float = -16.0, max_peak: float = 0.95) -> np.ndarray:
    y = ensure_stereo(y)
    rms = float(np.sqrt(np.mean(y ** 2))) + 1e-9
    target_rms = 10.0 ** (target_dbfs / 20.0)
    gain = target_rms / rms
    out = y * gain
    peak = float(np.max(np.abs(out))) + 1e-9
    if peak > max_peak:
        out = out * (max_peak / peak)
    return out.astype(np.float32)


def soft_limit(y: np.ndarray, ceiling_db: float = -1.0, drive: float = 1.15) -> np.ndarray:
    y = ensure_stereo(y) * drive
    ceiling = 10.0 ** (ceiling_db / 20.0)
    out = np.tanh(y / ceiling) * ceiling
    return out.astype(np.float32)


def butter_filter(y: np.ndarray, btype: str, cutoff: float | Tuple[float, float], sr: int = SR, order: int = 4) -> np.ndarray:
    y = ensure_stereo(y)
    nyq = 0.5 * sr
    if isinstance(cutoff, (tuple, list)):
        wn = [max(10.0, min(c, nyq - 100.0)) / nyq for c in cutoff]
    else:
        wn = max(10.0, min(float(cutoff), nyq - 100.0)) / nyq
    sos = signal.butter(order, wn, btype=btype, output="sos")
    return np.vstack([
        signal.sosfiltfilt(sos, y[0]),
        signal.sosfiltfilt(sos, y[1]),
    ]).astype(np.float32)


def tape_pitch_shift(y: np.ndarray, semitones: float, sr: int = SR) -> np.ndarray:
    """Classic sampler / turntable pitch + speed shift together (ratio = 2^(st/12))."""
    if abs(semitones) < 1e-4:
        return ensure_stereo(y).copy()
    y = ensure_stereo(y)
    ratio = 2.0 ** (semitones / 12.0)
    new_len = max(16, int(round(y.shape[1] / ratio)))
    # Linear/cubic interpolation via scipy.signal.resample_poly or interp for clean speed change
    x_old = np.linspace(0.0, 1.0, y.shape[1], endpoint=False)
    x_new = np.linspace(0.0, 1.0, new_len, endpoint=False)
    # High-quality resampling via librosa.resample using effective target sr
    eff_target_sr = max(4000, int(round(sr / ratio)))
    out_l = librosa.resample(y[0], orig_sr=sr, target_sr=eff_target_sr, res_type="soxr_hq")
    out_r = librosa.resample(y[1], orig_sr=sr, target_sr=eff_target_sr, res_type="soxr_hq")
    return np.vstack([out_l, out_r]).astype(np.float32)


def pitch_only_shift(y: np.ndarray, semitones: float, sr: int = SR) -> np.ndarray:
    """Shift pitch while preserving tempo/duration."""
    if abs(semitones) < 1e-4:
        return ensure_stereo(y).copy()
    y = ensure_stereo(y)
    out_l = librosa.effects.pitch_shift(y[0], sr=sr, n_steps=semitones)
    out_r = librosa.effects.pitch_shift(y[1], sr=sr, n_steps=semitones)
    return np.vstack([out_l, out_r]).astype(np.float32)


# ---------------------------------------------------------------------------
# Musical Analysis (BPM, Key, Juicy Loop Windows)
# ---------------------------------------------------------------------------

def detect_key(y_mono: np.ndarray, sr: int = SR) -> Dict[str, Any]:
    chroma = librosa.feature.chroma_cqt(y=y_mono, sr=sr)
    chroma_mean = np.mean(chroma, axis=1)
    if np.sum(chroma_mean) < 1e-8:
        return {"root": "C", "mode": "minor", "pitch_class": 0, "label": "C minor", "confidence": 0.0}
    chroma_norm = (chroma_mean - np.mean(chroma_mean)) / (np.std(chroma_mean) + 1e-9)

    best_score = -1e9
    best_pc = 0
    best_mode = "major"
    for pc in range(12):
        maj_rot = np.roll(KK_MAJOR, pc)
        maj_n = (maj_rot - np.mean(maj_rot)) / (np.std(maj_rot) + 1e-9)
        s_maj = float(np.dot(chroma_norm, maj_n) / 12.0)
        if s_maj > best_score:
            best_score, best_pc, best_mode = s_maj, pc, "major"

        min_rot = np.roll(KK_MINOR, pc)
        min_n = (min_rot - np.mean(min_rot)) / (np.std(min_rot) + 1e-9)
        s_min = float(np.dot(chroma_norm, min_n) / 12.0)
        if s_min > best_score:
            best_score, best_pc, best_mode = s_min, pc, "minor"

    return {
        "root": NOTE_NAMES[best_pc],
        "mode": best_mode,
        "pitch_class": best_pc,
        "label": f"{NOTE_NAMES[best_pc]} {best_mode}",
        "confidence": round(best_score, 3),
    }


def shortest_semitone_shift(src_pc: int, dst_pc: int) -> int:
    diff = (dst_pc - src_pc) % 12
    if diff > 6:
        diff -= 12
    return int(diff)


def analyze_audio(path: str | Path, window_bars: int = 2) -> Dict[str, Any]:
    y, sr = load_audio_stereo(path)
    y_mono = np.mean(y, axis=0)
    duration = float(len(y_mono) / sr)

    tempo_arr, beat_frames = librosa.beat.beat_track(y=y_mono, sr=sr)
    bpm = float(np.atleast_1d(tempo_arr)[0])
    if bpm < 55:
        bpm *= 2.0
    elif bpm > 175:
        bpm /= 2.0
    beat_times = librosa.frames_to_time(beat_frames, sr=sr).tolist()
    key_info = detect_key(y_mono, sr)

    # Find top candidate "juicy" bar windows based on energy + harmonic richness
    bar_sec = (60.0 / max(bpm, 40.0)) * 4.0
    win_sec = bar_sec * window_bars
    candidates = []
    if duration > win_sec:
        step_sec = max(bar_sec / 2.0, 1.0)
        t = 0.0
        while t + win_sec <= duration:
            i0 = int(t * sr)
            i1 = int((t + win_sec) * sr)
            seg = y_mono[i0:i1]
            rms = float(np.sqrt(np.mean(seg ** 2)))
            # Prefer mid-track harmonic warmth over silence or fade-outs
            cent = float(np.mean(librosa.feature.spectral_centroid(y=seg, sr=sr)))
            warmth = 1.0 / (1.0 + abs(cent - 1400.0) / 1400.0)
            score = rms * (0.6 + 0.4 * warmth)
            candidates.append({
                "start_sec": round(t, 2),
                "end_sec": round(t + win_sec, 2),
                "rms_db": round(20.0 * math.log10(rms + 1e-9), 1),
                "score": round(score, 4),
            })
            t += step_sec
        candidates.sort(key=lambda c: c["score"], reverse=True)

    return {
        "file": str(Path(path).resolve()),
        "duration_sec": round(duration, 2),
        "bpm": round(bpm, 2),
        "key": key_info,
        "beat_count": len(beat_times),
        "first_beat_sec": round(beat_times[0], 3) if beat_times else 0.0,
        "top_loop_candidates": candidates[:5],
    }


# ---------------------------------------------------------------------------
# Project Management
# ---------------------------------------------------------------------------

def load_presets() -> Dict[str, Any]:
    with open(PRESETS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def load_project(project_dir: Path) -> Dict[str, Any]:
    pfile = project_dir / "project.json"
    if not pfile.exists():
        raise FileNotFoundError(f"No project.json found in {project_dir}")
    with open(pfile, "r", encoding="utf-8") as f:
        return json.load(f)


def save_project(project_dir: Path, data: Dict[str, Any]) -> None:
    pfile = project_dir / "project.json"
    with open(pfile, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def cmd_new_project(args: argparse.Namespace) -> None:
    presets_doc = load_presets()
    preset_name = args.preset or presets_doc["default_preset"]
    if preset_name not in presets_doc["presets"]:
        raise ValueError(f"Unknown preset '{preset_name}'. Available: {list(presets_doc['presets'].keys())}")
    preset = presets_doc["presets"][preset_name]

    proj_dir = Path(args.dir) if args.dir else (PROJECTS_DIR / args.slug)
    for sub in ["raw", "chops", "oneshots", "stems", "mix", "art"]:
        (proj_dir / sub).mkdir(parents=True, exist_ok=True)

    proj = {
        "slug": args.slug,
        "preset": preset_name,
        "label": preset["label"],
        "description": preset["description"],
        "bpm": args.bpm if args.bpm is not None else preset["bpm"],
        "key": preset["key"],
        "key_mode": preset["key_mode"],
        "mozart_prompts": preset["mozart_prompts"],
        "mozart_assets": {},
        "dsp": dict(preset["dsp"]),
        "analysis": {},
        "provenance": {},
    }
    if args.pitch is not None:
        proj["dsp"]["pitch_semitones"] = float(args.pitch)

    save_project(proj_dir, proj)
    print(json.dumps({"project_dir": str(proj_dir.resolve()), "preset": preset_name, "bpm": proj["bpm"]}, indent=2))


# ---------------------------------------------------------------------------
# Stage 1: MPC 16-Slice Chop & Pitch
# ---------------------------------------------------------------------------

def cmd_chop(args: argparse.Namespace) -> None:
    proj_dir = Path(args.project)
    proj = load_project(proj_dir)
    info = analyze_audio(args.audio, window_bars=args.bars or proj["dsp"].get("chop_bars", 2))
    y, sr = load_audio_stereo(args.audio)

    bpm = float(args.bpm) if args.bpm else float(info["bpm"])
    chop_bars = int(args.bars or proj["dsp"].get("chop_bars", 2))
    num_slices = int(args.slices or proj["dsp"].get("num_slices", 16))
    pitch_st = float(args.pitch) if args.pitch is not None else float(proj["dsp"].get("pitch_semitones", 3.0))
    pitch_mode = args.pitch_mode or proj["dsp"].get("pitch_mode", "tape")

    if args.start_sec is not None:
        start_sec = float(args.start_sec)
    elif info["top_loop_candidates"]:
        start_sec = float(info["top_loop_candidates"][0]["start_sec"])
    else:
        start_sec = float(info["first_beat_sec"])

    bar_sec = (60.0 / bpm) * 4.0
    win_sec = bar_sec * chop_bars
    start_idx = max(0, int(round(start_sec * sr)))
    end_idx = min(y.shape[1], start_idx + int(round(win_sec * sr)))
    segment = y[:, start_idx:end_idx]

    # Pad if audio is shorter than requested window
    target_len = int(round(win_sec * sr))
    if segment.shape[1] < target_len:
        pad = np.zeros((2, target_len - segment.shape[1]), dtype=np.float32)
        segment = np.hstack([segment, pad])

    # Apply pitch shift
    if pitch_mode == "tape":
        shifted = tape_pitch_shift(segment, pitch_st, sr=sr)
        target_bpm = bpm * (2.0 ** (pitch_st / 12.0))
    else:
        shifted = pitch_only_shift(segment, pitch_st, sr=sr)
        target_bpm = bpm

    shifted = normalize_rms(shifted, target_dbfs=-14.0)
    chops_dir = proj_dir / "chops"
    chops_dir.mkdir(parents=True, exist_ok=True)
    save_wav(chops_dir / "source_loop_pitched.wav", shifted, sr)

    total_len = shifted.shape[1]
    slice_len = total_len // num_slices
    slice_files = []
    for i in range(num_slices):
        s0 = i * slice_len
        s1 = (i + 1) * slice_len if i < num_slices - 1 else total_len
        sl = apply_fade(shifted[:, s0:s1], fade_in_ms=3.0, fade_out_ms=4.0, sr=sr)
        fname = f"slice_{i + 1:02d}.wav"
        save_wav(chops_dir / fname, sl, sr)
        slice_files.append(fname)

    orig_pc = info["key"]["pitch_class"]
    pitched_pc = (orig_pc + int(round(pitch_st))) % 12
    pitched_key = {
        "root": NOTE_NAMES[pitched_pc],
        "mode": info["key"]["mode"],
        "pitch_class": pitched_pc,
        "label": f"{NOTE_NAMES[pitched_pc]} {info['key']['mode']}",
    }

    manifest = {
        "source_audio": str(Path(args.audio).resolve()),
        "start_sec": round(start_sec, 3),
        "orig_bpm": round(bpm, 2),
        "target_bpm": round(target_bpm, 2),
        "chop_bars": chop_bars,
        "num_slices": num_slices,
        "slice_len_samples": slice_len,
        "pitch_semitones": pitch_st,
        "pitch_mode": pitch_mode,
        "orig_key": info["key"],
        "pitched_key": pitched_key,
        "slices": slice_files,
    }
    with open(chops_dir / "manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    proj["analysis"]["main_sample"] = manifest
    proj["dsp"]["target_bpm"] = round(target_bpm, 2)
    proj["provenance"]["chops"] = (
        f"{Path(args.audio).name} ({start_sec:.1f}s, {chop_bars} bars -> {num_slices} MPC slices, "
        f"{pitch_st:+.1f} st {pitch_mode}, {pitched_key['label']} @ {target_bpm:.1f} BPM)"
    )
    save_project(proj_dir, proj)
    print(json.dumps(manifest, indent=2))


# ---------------------------------------------------------------------------
# Stage 2: Sample Flipping (Verse & Hook Sequences)
# ---------------------------------------------------------------------------

def render_flip_sequence(chops_dir: Path, pattern: List[int], slice_len: int) -> np.ndarray:
    cache: Dict[int, np.ndarray] = {}
    out_chunks = []
    for pad in pattern:
        if pad == 0:
            out_chunks.append(np.zeros((2, slice_len), dtype=np.float32))
            continue
        rev = pad < 0
        idx = abs(int(pad))
        if idx not in cache:
            sl, _ = load_audio_stereo(chops_dir / f"slice_{idx:02d}.wav")
            # Fit exactly to slice_len
            if sl.shape[1] < slice_len:
                sl = np.hstack([sl, np.zeros((2, slice_len - sl.shape[1]), dtype=np.float32)])
            else:
                sl = sl[:, :slice_len]
            cache[idx] = sl
        chunk = cache[idx][:, ::-1].copy() if rev else cache[idx].copy()
        chunk = apply_fade(chunk, fade_in_ms=2.5, fade_out_ms=3.5)
        out_chunks.append(chunk)
    return np.hstack(out_chunks).astype(np.float32)


def cmd_flip(args: argparse.Namespace) -> None:
    proj_dir = Path(args.project)
    proj = load_project(proj_dir)
    chops_dir = proj_dir / "chops"
    with open(chops_dir / "manifest.json", "r", encoding="utf-8") as f:
        manifest = json.load(f)

    verse_pat = [int(x) for x in args.verse.split(",")] if args.verse else proj["dsp"]["verse_pattern"]
    hook_pat = [int(x) for x in args.hook.split(",")] if args.hook else proj["dsp"]["hook_pattern"]
    slice_len = int(manifest["slice_len_samples"])

    verse_loop = render_flip_sequence(chops_dir, verse_pat, slice_len)
    hook_loop = render_flip_sequence(chops_dir, hook_pat, slice_len)

    # High-pass gently at 95 Hz on main chops so Pete Rock bass owns the low end cleanly
    verse_clean = butter_filter(verse_loop, "highpass", 95.0, order=2)
    hook_clean = butter_filter(hook_loop, "highpass", 95.0, order=2)

    save_wav(chops_dir / "verse_chops_raw.wav", verse_loop)
    save_wav(chops_dir / "hook_chops_raw.wav", hook_loop)
    save_wav(chops_dir / "verse_chops.wav", verse_clean)
    save_wav(chops_dir / "hook_chops.wav", hook_clean)

    proj["dsp"]["verse_pattern"] = verse_pat
    proj["dsp"]["hook_pattern"] = hook_pat
    save_project(proj_dir, proj)
    print(json.dumps({
        "verse_pattern": verse_pat,
        "hook_pattern": hook_pat,
        "loop_sec": round(verse_loop.shape[1] / SR, 3),
    }, indent=2))


# ---------------------------------------------------------------------------
# Stage 3: Pete Rock Filtered Bassline
# ---------------------------------------------------------------------------

def make_filtered_bass_loop(raw_chops: np.ndarray, cutoff_hz: float = 140.0, drive: float = 2.4) -> np.ndarray:
    # Low-pass below cutoff + sub-rumble high-pass at 32 Hz
    lp = butter_filter(raw_chops, "lowpass", cutoff_hz, order=4)
    bp = butter_filter(lp, "highpass", 32.0, order=2)
    # Mono-center bass for punch
    mono = np.mean(bp, axis=0)
    peak = float(np.max(np.abs(mono))) + 1e-9
    norm = mono / peak
    # Warm analog saturation (adds audible 2nd/3rd harmonics like SP-1200 / tape preamp)
    sat = np.tanh(drive * norm) / math.tanh(drive)
    # Gentle low-pass post-saturation at 320 Hz to keep grit warm without harsh fizz
    sat_st = np.vstack([sat, sat]).astype(np.float32)
    sat_st = butter_filter(sat_st, "lowpass", 340.0, order=2)
    return normalize_rms(sat_st, target_dbfs=-15.0)


def cmd_bass(args: argparse.Namespace) -> None:
    proj_dir = Path(args.project)
    proj = load_project(proj_dir)
    chops_dir = proj_dir / "chops"
    cutoff = float(args.cutoff) if args.cutoff is not None else float(proj["dsp"].get("bass_lowpass_hz", 140.0))
    drive = float(args.drive) if args.drive is not None else float(proj["dsp"].get("bass_saturation", 2.4))

    v_raw, _ = load_audio_stereo(chops_dir / "verse_chops_raw.wav")
    h_raw, _ = load_audio_stereo(chops_dir / "hook_chops_raw.wav")

    v_bass = make_filtered_bass_loop(v_raw, cutoff_hz=cutoff, drive=drive)
    h_bass = make_filtered_bass_loop(h_raw, cutoff_hz=cutoff, drive=drive)

    save_wav(chops_dir / "verse_bass.wav", v_bass)
    save_wav(chops_dir / "hook_bass.wav", h_bass)

    proj["dsp"]["bass_lowpass_hz"] = cutoff
    proj["dsp"]["bass_saturation"] = drive
    proj["provenance"]["bass"] = f"Pete Rock filtered bass from chopped sample (LPF {cutoff:.0f} Hz + analog tape drive {drive:.1f}x)"
    save_project(proj_dir, proj)
    print(json.dumps({"bass_lowpass_hz": cutoff, "bass_saturation": drive, "status": "ok"}, indent=2))


# ---------------------------------------------------------------------------
# Stage 4: Marley Marl One-Shot Drum Extractor + Pattern Sequencer
# ---------------------------------------------------------------------------

def _dusty_vinyl_grit(x: np.ndarray, bits: int = 12, drive: float = 1.45) -> np.ndarray:
    """Subtle SP-1200 / MPC-60 12-bit warmth + tape saturation."""
    levels = float(2 ** (bits - 1))
    q = np.round(np.clip(x, -1.0, 1.0) * levels) / levels
    blended = 0.72 * x + 0.28 * q
    return np.tanh(blended * drive) / math.tanh(drive)


def _short_room_tail(x: np.ndarray, rng: np.random.Generator, wet: float = 0.18, decay_ms: float = 75.0) -> np.ndarray:
    """Adds a tight 1970s studio room ambience so drums sit naturally with vintage samples."""
    ir_len = int((decay_ms / 1000.0) * SR)
    t = np.arange(ir_len, dtype=np.float32) / SR
    ir = rng.normal(0, 1, ir_len).astype(np.float32) * np.exp(-t / (decay_ms / 3000.0))
    ir[0] = 1.0
    ir = butter_filter(np.vstack([ir, ir]), "bandpass", (220.0, 5200.0), order=2)[0]
    ir /= (np.sqrt(np.sum(ir ** 2)) + 1e-9)
    conv = signal.fftconvolve(x, ir, mode="full")[: len(x)].astype(np.float32)
    return (1.0 - wet) * x + wet * conv


def generate_fallback_kit(oneshots_dir: Path) -> Dict[str, str]:
    """Crafts a warm, punchy, vinyl-textured Signature Boom-Bap kit (SP-1200 / MPC-60 character)."""
    oneshots_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(42)

    # 1. Signature Dusty Kick: deep sub-drop + warm 115Hz chest thump + acoustic beater knock + 12-bit tape warmth
    n_k = int(0.36 * SR)
    t = np.arange(n_k, dtype=np.float32) / SR
    f_env = 46.0 + 130.0 * np.exp(-t * 42.0) + 45.0 * np.exp(-t * 140.0)
    phase = 2.0 * np.pi * np.cumsum(f_env) / SR
    sub_body = np.sin(phase) * np.exp(-t * 9.5)
    chest = 0.35 * np.sin(2.0 * np.pi * 108.0 * t) * np.exp(-t * 28.0)
    beater_noise = rng.normal(0, 1, n_k).astype(np.float32)
    beater = butter_filter(np.vstack([beater_noise, beater_noise]), "bandpass", (600.0, 3200.0), order=2)[0]
    kick = sub_body + chest + 0.32 * beater * np.exp(-t * 120.0)
    kick = _dusty_vinyl_grit(kick, bits=12, drive=1.9)
    kick = butter_filter(np.vstack([kick, kick]), "lowpass", 6500.0, order=2)
    save_wav(oneshots_dir / "kick.wav", apply_fade(normalize_rms(kick, -9.5), 0.5, 18.0))

    # 2. Signature Cracking Vinyl Snare: woody shell + crisp wire snap + tight 70s room air
    n_s = int(0.30 * SR)
    t = np.arange(n_s, dtype=np.float32) / SR
    shell_f = 182.0 + 65.0 * np.exp(-t * 85.0)
    shell = np.sin(2.0 * np.pi * np.cumsum(shell_f) / SR) * np.exp(-t * 21.0)
    overtone = 0.25 * np.sin(2.0 * np.pi * 335.0 * t) * np.exp(-t * 32.0)
    n1 = rng.normal(0, 1, n_s).astype(np.float32)
    wires = butter_filter(np.vstack([n1, n1]), "bandpass", (1100.0, 7400.0), order=2)[0] * np.exp(-t * 15.5)
    crack = butter_filter(np.vstack([n1, n1]), "bandpass", (2200.0, 5800.0), order=2)[0] * np.exp(-t * 65.0)
    snare = 0.62 * shell + overtone + 0.78 * wires + 0.55 * crack
    snare = _short_room_tail(snare, rng, wet=0.22, decay_ms=85.0)
    snare = _dusty_vinyl_grit(snare, bits=12, drive=1.75)
    save_wav(oneshots_dir / "snare.wav", apply_fade(normalize_rms(np.vstack([snare, snare]), -10.5), 0.5, 22.0))

    # 3. Signature Dusty Acoustic Hi-Hat: metallic inharmonic cymbal partials + soft air shimmer
    n_h = int(0.11 * SR)
    t = np.arange(n_h, dtype=np.float32) / SR
    metal_freqs = [3120.0, 4490.0, 5830.0, 7110.0, 8940.0, 10820.0]
    metal = sum(np.sign(np.sin(2.0 * np.pi * f * t + rng.uniform(0, 6.28))) for f in metal_freqs) / len(metal_freqs)
    air = rng.normal(0, 1, n_h).astype(np.float32)
    hh_raw = 0.45 * metal + 0.55 * air
    hh = butter_filter(np.vstack([hh_raw, hh_raw]), "bandpass", (5400.0, 13200.0), order=3)[0]
    hh = hh * (0.75 * np.exp(-t * 52.0) + 0.25 * np.exp(-t * 22.0))
    hh = _dusty_vinyl_grit(hh, bits=12, drive=1.35)
    save_wav(oneshots_dir / "hihat.wav", apply_fade(normalize_rms(np.vstack([hh, hh]), -16.5), 0.5, 10.0))

    # 4. Signature Rimshot / Dusty Clap: woody stick rim knock + tight layered flam + room
    n_c = int(0.24 * SR)
    t = np.arange(n_c, dtype=np.float32) / SR
    rim = (np.sin(2.0 * np.pi * 430.0 * t) * 0.6 + np.sin(2.0 * np.pi * 1580.0 * t) * 0.4) * np.exp(-t * 70.0)
    cl = np.zeros(n_c, dtype=np.float32)
    for d_ms in [0.0, 8.5, 17.5]:
        idx = int(d_ms * SR / 1000.0)
        rem = n_c - idx
        burst = rng.normal(0, 1, rem).astype(np.float32) * np.exp(-np.arange(rem) / (0.011 * SR))
        cl[idx:] += burst
    cl += 0.32 * rng.normal(0, 1, n_c).astype(np.float32) * np.exp(-t * 17.0)
    cl_f = butter_filter(np.vstack([cl, cl]), "bandpass", (850.0, 4800.0), order=2)[0]
    combo = 0.52 * rim + 0.72 * cl_f
    combo = _short_room_tail(combo, rng, wet=0.20, decay_ms=75.0)
    combo = _dusty_vinyl_grit(combo, bits=12, drive=1.55)
    save_wav(oneshots_dir / "clap.wav", apply_fade(normalize_rms(np.vstack([combo, combo]), -12.5), 0.5, 18.0))

    # 5. Signature Dusty Vintage Toms (Hi / Mid / Low) for authentic live-drummer boom-bap fills
    tom_specs = [
        ("tom_hi", 225.0, 148.0, 0.28, 12.0),
        ("tom_mid", 165.0, 108.0, 0.34, 10.0),
        ("tom_low", 118.0, 74.0, 0.42, 8.5),
    ]
    for tname, f_start, f_end, dur_s, dec in tom_specs:
        n_t = int(dur_s * SR)
        tt = np.arange(n_t, dtype=np.float32) / SR
        ft = f_end + (f_start - f_end) * np.exp(-tt * 28.0)
        ph = 2.0 * np.pi * np.cumsum(ft) / SR
        body = np.sin(ph) * np.exp(-tt * dec)
        stick = butter_filter(np.vstack([rng.normal(0, 1, n_t).astype(np.float32)] * 2), "bandpass", (900.0, 4200.0), order=2)[0]
        tom = 0.82 * body + 0.28 * stick * np.exp(-tt * 95.0)
        tom = _short_room_tail(tom, rng, wet=0.24, decay_ms=90.0)
        tom = _dusty_vinyl_grit(tom, bits=12, drive=1.65)
        save_wav(oneshots_dir / f"{tname}.wav", apply_fade(normalize_rms(np.vstack([tom, tom]), -11.5), 0.5, 22.0))

    return {
        "kick": str((oneshots_dir / "kick.wav").resolve()),
        "snare": str((oneshots_dir / "snare.wav").resolve()),
        "hihat": str((oneshots_dir / "hihat.wav").resolve()),
        "clap": str((oneshots_dir / "clap.wav").resolve()),
        "tom_hi": str((oneshots_dir / "tom_hi.wav").resolve()),
        "tom_mid": str((oneshots_dir / "tom_mid.wav").resolve()),
        "tom_low": str((oneshots_dir / "tom_low.wav").resolve()),
    }


def extract_oneshots_from_break(
    drum_audio: Path,
    oneshots_dir: Path,
    perc_audio: Optional[Path] = None,
) -> Dict[str, str]:
    """Marley Marl technique: detect single hits in a drum break and classify kick/snare/hihat/clap."""
    oneshots_dir.mkdir(parents=True, exist_ok=True)
    y, sr = load_audio_stereo(drum_audio)
    y_mono = np.mean(y, axis=0)

    onset_frames = librosa.onset.onset_detect(y=y_mono, sr=sr, backtrack=True, delta=0.07, wait=4)
    onset_samples = librosa.frames_to_samples(onset_frames)
    if len(onset_samples) < 3:
        return generate_fallback_kit(oneshots_dir)

    candidates: List[Dict[str, Any]] = []
    for i, start in enumerate(onset_samples):
        nxt = onset_samples[i + 1] if i + 1 < len(onset_samples) else len(y_mono)
        end = min(len(y_mono), start + int(0.36 * sr), nxt)
        if end - start < int(0.035 * sr):
            continue
        seg = y[:, start:end]
        seg_m = y_mono[start:end]
        rms = float(np.sqrt(np.mean(seg_m ** 2)))
        if rms < 0.015:
            continue

        # Spectral profile for classification
        spec = np.abs(np.fft.rfft(seg_m * np.hanning(len(seg_m)))) ** 2
        freqs = np.fft.rfftfreq(len(seg_m), 1.0 / sr)
        total_e = float(np.sum(spec)) + 1e-12
        low_r = float(np.sum(spec[(freqs >= 30) & (freqs < 180)])) / total_e
        mid_r = float(np.sum(spec[(freqs >= 180) & (freqs < 2500)])) / total_e
        high_r = float(np.sum(spec[freqs >= 4500])) / total_e
        centroid = float(np.sum(freqs * spec) / total_e)

        candidates.append({
            "seg": apply_fade(seg, fade_in_ms=1.0, fade_out_ms=12.0),
            "rms": rms,
            "low_r": low_r,
            "mid_r": mid_r,
            "high_r": high_r,
            "centroid": centroid,
        })

    if not candidates:
        return generate_fallback_kit(oneshots_dir)

    # Pick strongest representative per hit type
    best_kick = max(candidates, key=lambda c: c["low_r"] * (0.4 + c["rms"]) - 0.5 * c["high_r"])
    best_snare = max(candidates, key=lambda c: c["mid_r"] * (0.5 + c["rms"]) * (1.0 - 0.7 * c["low_r"]))
    best_hihat = max(candidates, key=lambda c: c["high_r"] * (1.0 - c["low_r"]))

    save_wav(oneshots_dir / "kick.wav", normalize_rms(best_kick["seg"], -10.0))
    save_wav(oneshots_dir / "snare.wav", normalize_rms(best_snare["seg"], -11.0))
    save_wav(oneshots_dir / "hihat.wav", normalize_rms(best_hihat["seg"], -16.0))

    # Clap / Rimshot from perc_audio if provided, otherwise sharp mid-high hit from drum break
    if perc_audio and Path(perc_audio).exists():
        py, _ = load_audio_stereo(perc_audio)
        pm = np.mean(py, axis=0)
        p_onsets = librosa.frames_to_samples(librosa.onset.onset_detect(y=pm, sr=sr, backtrack=True, delta=0.06))
        p_cands = []
        for i, st in enumerate(p_onsets):
            en = min(len(pm), st + int(0.28 * sr), p_onsets[i + 1] if i + 1 < len(p_onsets) else len(pm))
            if en - st >= int(0.04 * sr):
                s = py[:, st:en]
                p_cands.append((float(np.sqrt(np.mean(s ** 2))), apply_fade(s, 1.0, 12.0)))
        if p_cands:
            best_clap = max(p_cands, key=lambda x: x[0])[1]
            save_wav(oneshots_dir / "clap.wav", normalize_rms(best_clap, -13.0))
        else:
            save_wav(oneshots_dir / "clap.wav", normalize_rms(best_snare["seg"], -13.0))
    else:
        clap_cand = max(candidates, key=lambda c: (c["mid_r"] + 0.5 * c["high_r"]) * (1.0 - c["low_r"]))
        save_wav(oneshots_dir / "clap.wav", normalize_rms(clap_cand["seg"], -13.0))

    return {
        "kick": str((oneshots_dir / "kick.wav").resolve()),
        "snare": str((oneshots_dir / "snare.wav").resolve()),
        "hihat": str((oneshots_dir / "hihat.wav").resolve()),
        "clap": str((oneshots_dir / "clap.wav").resolve()),
    }


def drum_patterns_4bar(style: str = "boom_bap") -> Dict[str, List[List[float]]]:
    """4-bar x 16-step velocity grids (0 = rest, 0..1 = velocity). Every bar has subtle variation."""
    if style == "trap":
        return {
            "kick": [
                [1.0, 0, 0, 0, 0, 0, 0, 0.8, 0, 0, 0.9, 0, 0, 0, 0, 0],
                [1.0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.85, 0, 0, 0.75, 0, 0],
                [1.0, 0, 0, 0.65, 0, 0, 0, 0.85, 0, 0, 0.9, 0, 0, 0, 0, 0],
                [1.0, 0, 0, 0, 0, 0, 0.7, 0, 0, 0, 0.9, 0, 0, 0, 0.8, 0],
            ],
            "snare": [
                [0, 0, 0, 0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 0, 0, 0],
                [0, 0, 0, 0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 0, 0, 0.35],
                [0, 0, 0, 0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 0, 0, 0],
                [0, 0, 0, 0, 0, 0, 0, 0, 1.0, 0, 0, 0.3, 0, 0, 0.5, 0],
            ],
            "clap": [
                [0, 0, 0, 0, 0, 0, 0, 0, 0.9, 0, 0, 0, 0, 0, 0, 0],
                [0, 0, 0, 0, 0, 0, 0, 0, 0.9, 0, 0, 0, 0, 0, 0, 0],
                [0, 0, 0, 0, 0, 0, 0, 0, 0.9, 0, 0, 0, 0, 0, 0, 0],
                [0, 0, 0, 0, 0, 0, 0, 0, 0.9, 0, 0, 0, 0, 0, 0, 0.6],
            ],
            "hihat": [
                [0.8, 0.4, 0.7, 0.4, 0.8, 0.4, 0.7, 0.5, 0.8, 0.4, 0.7, 0.4, 0.8, 0.5, 0.7, 0.5],
                [0.8, 0.4, 0.7, 0.4, 0.8, 0.4, 0.7, 0.4, 0.8, 0.4, 0.7, 0.6, 0.8, 0.6, 0.7, 0.6],
                [0.8, 0.4, 0.7, 0.4, 0.8, 0.4, 0.7, 0.4, 0.8, 0.4, 0.7, 0.4, 0.8, 0.4, 0.7, 0.4],
                [0.8, 0.5, 0.7, 0.5, 0.8, 0.5, 0.7, 0.5, 0.8, 0.5, 0.7, 0.6, 0.9, 0.6, 0.8, 0.7],
            ],
        }
    if style == "boogaloo":
        return {
            "kick": [
                [1.0, 0, 0, 0.6, 0, 0, 0.75, 0, 0, 0, 0.9, 0, 0, 0, 0.5, 0],
                [1.0, 0, 0, 0.6, 0, 0, 0, 0.7, 0, 0, 0.9, 0, 0, 0.5, 0, 0],
                [1.0, 0, 0, 0.6, 0, 0, 0.75, 0, 0, 0, 0.9, 0, 0, 0, 0.55, 0],
                [1.0, 0, 0, 0, 0, 0, 0.8, 0, 0, 0.6, 0.9, 0, 0, 0, 0.7, 0],
            ],
            "snare": [
                [0, 0, 0, 0, 0.95, 0, 0, 0.3, 0, 0, 0, 0, 0.95, 0, 0, 0.25],
                [0, 0, 0, 0, 0.95, 0, 0, 0, 0, 0.35, 0, 0, 0.95, 0, 0, 0.3],
                [0, 0, 0, 0, 0.95, 0, 0, 0.3, 0, 0, 0, 0, 0.95, 0, 0, 0],
                [0, 0, 0, 0, 0.95, 0, 0, 0.35, 0, 0, 0, 0.4, 0.95, 0, 0.5, 0.35],
            ],
            "clap": [
                [0, 0, 0, 0, 0.55, 0, 0, 0, 0, 0, 0, 0, 0.6, 0, 0, 0],
                [0, 0, 0, 0, 0.55, 0, 0, 0, 0, 0, 0, 0, 0.6, 0, 0, 0],
                [0, 0, 0, 0, 0.55, 0, 0, 0, 0, 0, 0, 0, 0.6, 0, 0, 0],
                [0, 0, 0, 0, 0.55, 0, 0, 0, 0, 0, 0, 0, 0.65, 0, 0.45, 0],
            ],
            "hihat": [
                [0.75, 0.35, 0.7, 0.4, 0.75, 0.35, 0.7, 0.4, 0.75, 0.35, 0.7, 0.4, 0.75, 0.35, 0.7, 0.4],
                [0.75, 0.35, 0.7, 0.4, 0.75, 0.35, 0.7, 0.4, 0.75, 0.35, 0.7, 0.4, 0.75, 0.45, 0.7, 0.45],
                [0.75, 0.35, 0.7, 0.4, 0.75, 0.35, 0.7, 0.4, 0.75, 0.35, 0.7, 0.4, 0.75, 0.35, 0.7, 0.4],
                [0.75, 0.35, 0.7, 0.4, 0.75, 0.35, 0.7, 0.45, 0.75, 0.35, 0.7, 0.45, 0.8, 0.5, 0.75, 0.5],
            ],
        }
    # Classic Boom Bap (J Dilla / Pete Rock / Premier feel, 4-bar variations)
    return {
        "kick": [
            [1.0, 0, 0, 0, 0, 0, 0, 0.65, 0, 0, 0.9, 0, 0, 0, 0, 0],
            [1.0, 0, 0, 0, 0, 0, 0, 0, 0, 0.6, 0.9, 0, 0, 0, 0, 0.55],
            [1.0, 0, 0, 0, 0, 0, 0, 0.7, 0, 0, 0.9, 0, 0, 0, 0.55, 0],
            [1.0, 0, 0.45, 0, 0, 0, 0, 0.7, 0, 0, 0.95, 0, 0, 0, 0, 0],
        ],
        "snare": [
            [0, 0, 0, 0, 1.0, 0, 0, 0, 0, 0.22, 0, 0, 1.0, 0, 0, 0],
            [0, 0, 0, 0, 1.0, 0, 0, 0.25, 0, 0, 0, 0, 1.0, 0, 0, 0.28],
            [0, 0, 0, 0, 1.0, 0, 0, 0, 0, 0.24, 0, 0, 1.0, 0, 0, 0],
            [0, 0, 0, 0, 1.0, 0, 0, 0.25, 0, 0, 0, 0.3, 1.0, 0, 0.35, 0.45],
        ],
        "clap": [
            [0, 0, 0, 0, 0.45, 0, 0, 0, 0, 0, 0, 0, 0.55, 0, 0, 0],
            [0, 0, 0, 0, 0.45, 0, 0, 0, 0, 0, 0, 0, 0.55, 0, 0, 0],
            [0, 0, 0, 0, 0.45, 0, 0, 0, 0, 0, 0, 0, 0.55, 0, 0, 0],
            [0, 0, 0, 0, 0.5, 0, 0, 0, 0, 0, 0, 0, 0.65, 0, 0, 0],
        ],
        "hihat": [
            [0.8, 0, 0.55, 0, 0.75, 0, 0.55, 0.25, 0.8, 0, 0.55, 0, 0.75, 0, 0.55, 0.3],
            [0.8, 0, 0.55, 0.2, 0.75, 0, 0.55, 0, 0.8, 0, 0.55, 0.25, 0.75, 0, 0.6, 0.3],
            [0.8, 0, 0.55, 0, 0.75, 0, 0.55, 0.25, 0.8, 0, 0.55, 0, 0.75, 0.25, 0.55, 0.3],
            [0.8, 0, 0.55, 0.25, 0.75, 0, 0.6, 0.3, 0.8, 0, 0.55, 0.3, 0.75, 0, 0.65, 0.4],
        ],
    }


def _place_hit(
    out: np.ndarray,
    kick_env: np.ndarray,
    hits: Dict[str, np.ndarray],
    gains: Dict[str, float],
    name: str,
    t_sec: float,
    vel: float,
) -> None:
    if vel <= 0 or name not in hits:
        return
    hit = hits[name]
    total_samples = out.shape[1]
    pos = max(0, int(round(t_sec * SR)))
    end = min(total_samples, pos + hit.shape[1])
    if end > pos:
        out[:, pos:end] += hit[:, : end - pos] * (vel * gains.get(name, 0.75))
        if name == "kick":
            d_len = min(int(0.11 * SR), total_samples - pos)
            env = vel * np.exp(-np.arange(d_len, dtype=np.float32) / (0.045 * SR))
            kick_env[pos : pos + d_len] = np.maximum(kick_env[pos : pos + d_len], env)


def _ensure_fill_toms(hits: Dict[str, np.ndarray]) -> None:
    """Synthesize matching dusty toms on the fly if an extracted break kit doesn't have separate tom files."""
    if all(k in hits for k in ("tom_hi", "tom_mid", "tom_low")):
        return
    rng = np.random.default_rng(77)
    for tname, f_start, f_end, dur_s, dec in [
        ("tom_hi", 225.0, 148.0, 0.28, 12.0),
        ("tom_mid", 165.0, 108.0, 0.34, 10.0),
        ("tom_low", 118.0, 74.0, 0.42, 8.5),
    ]:
        if tname in hits:
            continue
        n_t = int(dur_s * SR)
        tt = np.arange(n_t, dtype=np.float32) / SR
        ft = f_end + (f_start - f_end) * np.exp(-tt * 28.0)
        body = np.sin(2.0 * np.pi * np.cumsum(ft) / SR) * np.exp(-tt * dec)
        tom = _dusty_vinyl_grit(_short_room_tail(body, rng, wet=0.22, decay_ms=85.0), bits=12, drive=1.6)
        hits[tname] = apply_fade(normalize_rms(np.vstack([tom, tom]), -11.5), 0.5, 20.0)


def _small_drum_fill_events(variant: int) -> List[Tuple[str, float, float]]:
    """8 distinct half-bar small drum fills (step offsets within bar: 8.0..15.75, velocity)."""
    v = variant % 8
    if v == 0:
        # 1. Crisp 16th snare ghost-to-accent pickup roll
        return [("snare", 10.0, 0.35), ("snare", 11.0, 0.48), ("snare", 12.0, 0.92), ("snare", 13.0, 0.55), ("snare", 14.0, 0.78), ("snare", 15.0, 0.95), ("kick", 15.5, 0.72)]
    if v == 1:
        # 2. Dusty tom cascade (hi -> mid -> low -> kick)
        return [("tom_hi", 10.0, 0.85), ("tom_hi", 11.0, 0.65), ("tom_mid", 12.0, 0.90), ("tom_mid", 13.0, 0.70), ("tom_low", 14.0, 0.95), ("kick", 15.0, 0.88), ("snare", 15.5, 0.75)]
    if v == 2:
        # 3. Syncopated kick-snare-clap boom-bap bounce
        return [("kick", 9.0, 0.85), ("snare", 10.0, 0.75), ("kick", 11.0, 0.78), ("clap", 12.0, 0.92), ("snare", 12.0, 0.85), ("kick", 13.5, 0.80), ("snare", 14.5, 0.70), ("clap", 15.0, 0.88)]
    if v == 3:
        # 4. Rimshot / clap triplet turnaround
        return [("snare", 10.0, 0.82), ("clap", 11.33, 0.78), ("snare", 12.0, 0.95), ("clap", 13.33, 0.85), ("tom_mid", 14.0, 0.80), ("tom_low", 14.66, 0.85), ("snare", 15.33, 0.92)]
    if v == 4:
        # 5. Double snare flam + rapid 32nd kick pickup
        return [("snare", 11.8, 0.45), ("snare", 12.0, 1.0), ("clap", 12.0, 0.65), ("hihat", 13.0, 0.75), ("kick", 14.0, 0.85), ("kick", 14.5, 0.65), ("snare", 15.0, 0.90), ("kick", 15.5, 0.88)]
    if v == 5:
        # 6. High-mid tom + ghost snare pocket drag
        return [("tom_hi", 8.0, 0.82), ("snare", 9.5, 0.40), ("tom_mid", 10.5, 0.85), ("snare", 12.0, 0.95), ("tom_hi", 13.5, 0.78), ("tom_low", 14.5, 0.92), ("kick", 15.5, 0.85)]
    if v == 6:
        # 7. Offbeat clap-snare-tom call-and-response
        return [("clap", 9.0, 0.80), ("kick", 10.0, 0.88), ("snare", 11.0, 0.75), ("clap", 12.0, 0.90), ("tom_hi", 13.0, 0.80), ("snare", 14.0, 0.85), ("tom_low", 15.0, 0.92)]
    # 8. J Dilla staggered kick-tom-snare stumble
    return [("kick", 9.25, 0.85), ("snare", 10.5, 0.62), ("tom_mid", 11.5, 0.80), ("snare", 12.1, 0.95), ("kick", 13.5, 0.88), ("tom_low", 14.5, 0.85), ("snare", 15.25, 0.90), ("clap", 15.25, 0.60)]


def _large_drum_fill_events() -> List[Tuple[str, float, float]]:
    """Signature full 1-bar dramatic drum fill (used at start drop, chorus lead-ins, and end/final chorus)."""
    return [
        # Beats 1-2: punchy tension build
        ("kick", 0.0, 1.0), ("hihat", 0.0, 0.7),
        ("snare", 2.0, 0.65), ("kick", 3.0, 0.85),
        ("snare", 4.0, 0.98), ("clap", 4.0, 0.70),
        ("snare", 5.5, 0.45), ("kick", 6.0, 0.90), ("snare", 7.0, 0.75),
        # Beats 3-4: rolling snare + descending vintage tom cascade into slam
        ("tom_hi", 8.0, 0.90), ("snare", 8.5, 0.55), ("tom_hi", 9.0, 0.85),
        ("tom_mid", 10.0, 0.92), ("snare", 10.5, 0.60), ("tom_mid", 11.0, 0.88),
        ("snare", 12.0, 1.0), ("clap", 12.0, 0.85),
        ("tom_low", 13.0, 0.95), ("snare", 13.5, 0.70),
        ("tom_low", 14.0, 0.98), ("kick", 14.5, 0.88),
        ("snare", 15.0, 1.0), ("clap", 15.0, 0.90), ("kick", 15.5, 0.95),
    ]


def render_drum_loop(
    oneshots_dir: Path,
    bpm: float,
    bars: int = 4,
    style: str = "boom_bap",
    swing: float = 0.14,
    bar_actions: Optional[Dict[int, Any]] = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Returns (drums_stereo, kick_envelope_mono).
    bar_actions maps 0-based bar index inside this section to:
      - ("small_fill", variant_int)  -> groove on beats 1-2, small fill on beats 3-4
      - ("large_fill", 0)            -> full 1-bar signature dramatic fill
      - ("rest_full", 0)             -> full 1-bar drum dropout (pure variety!)
      - ("rest_half", 0)             -> groove on beats 1-2, clean drum rest on beats 3-4
    """
    bar_sec = (60.0 / bpm) * 4.0
    step_sec = bar_sec / 16.0
    total_samples = int(round(bars * bar_sec * SR))
    out = np.zeros((2, total_samples), dtype=np.float32)
    kick_env = np.zeros(total_samples, dtype=np.float32)

    hits: Dict[str, np.ndarray] = {}
    gains = {"kick": 0.95, "snare": 0.86, "clap": 0.58, "hihat": 0.46, "tom_hi": 0.78, "tom_mid": 0.82, "tom_low": 0.86}
    for name in ["kick", "snare", "clap", "hihat", "tom_hi", "tom_mid", "tom_low"]:
        p = oneshots_dir / f"{name}.wav"
        if p.exists():
            hits[name], _ = load_audio_stereo(p)
    _ensure_fill_toms(hits)

    grids = drum_patterns_4bar(style)
    rng = np.random.default_rng(101 + bars)
    actions = bar_actions or {}

    for b in range(bars):
        act = actions.get(b)
        if act and act[0] == "rest_full":
            continue
        if act and act[0] == "large_fill":
            for hname, st_off, vel in _large_drum_fill_events():
                t_sec = (b * 16 + st_off) * step_sec + float(rng.uniform(-0.0025, 0.0025))
                _place_hit(out, kick_env, hits, gains, hname, t_sec, vel)
            continue

        pat_idx = b % 4
        max_groove_step = 8 if (act and act[0] in ("small_fill", "rest_half")) else 16

        for name, grid in grids.items():
            if name not in hits:
                continue
            step_vels = grid[pat_idx]
            for s in range(max_groove_step):
                vel = step_vels[s]
                if vel <= 0:
                    continue
                t_sec = (b * 16 + s) * step_sec
                if s % 2 == 1:
                    t_sec += swing * step_sec
                if not (name == "kick" and s == 0):
                    t_sec += float(rng.uniform(-0.004, 0.004))
                _place_hit(out, kick_env, hits, gains, name, t_sec, vel)

        if act and act[0] == "small_fill":
            for hname, st_off, vel in _small_drum_fill_events(int(act[1])):
                t_sec = (b * 16 + st_off) * step_sec + float(rng.uniform(-0.0025, 0.0025))
                _place_hit(out, kick_env, hits, gains, hname, t_sec, vel)

    out = soft_limit(out, ceiling_db=-1.5, drive=1.1)
    return out, kick_env


# ---------------------------------------------------------------------------
# Classic Vinyl Turntablism Scratch Engine
# Techniques: Baby Scratch, Quick Record Stop, Chirp, Transformer, Crab
# ---------------------------------------------------------------------------

def load_custom_scratch_vocal(audio_path: str | Path, sr: int = SR) -> np.ndarray:
    """
    Prepares a user-recorded vocal phrase/word for authentic DJ turntable scratching:
    trims leading silence right to the 12:00 transient cue point, applies warm vinyl
    cartridge EQ + subtle 12-bit grit, and normalizes for crisp Baby/Chirp/Transform/Crab cuts.
    """
    y, _ = load_audio_stereo(audio_path, sr=sr)
    ym = np.mean(y, axis=0)
    abs_m = np.abs(ym)
    thresh = max(0.015, float(np.max(abs_m)) * 0.08)
    above = np.where(abs_m >= thresh)[0]
    start = max(0, int(above[0]) - int(0.004 * sr)) if len(above) else 0
    end = min(y.shape[1], start + int(1.8 * sr))
    seg = y[:, start:end]
    if seg.shape[1] < int(0.45 * sr):
        seg = np.hstack([seg, np.zeros((2, int(0.45 * sr) - seg.shape[1]), dtype=np.float32)])
    seg = butter_filter(seg, "bandpass", (240.0, 7400.0), order=2)
    seg = np.vstack([
        _dusty_vinyl_grit(seg[0], bits=12, drive=1.45),
        _dusty_vinyl_grit(seg[1], bits=12, drive=1.45),
    ]).astype(np.float32)
    return apply_fade(normalize_rms(seg, -10.0), fade_in_ms=1.5, fade_out_ms=12.0)


def build_battle_scratch_source(pitched_loop: np.ndarray, key_pc: int = 6, sr: int = SR) -> np.ndarray:
    """
    Creates an authentic key-locked classic vinyl battle-record scratch source ('Fshh-Ahhh!')
    blended lightly with the track's own harmonic vocal stab so every Baby, Chirp, Transformer,
    and Crab scratch has unmistakable classic turntable formant sweep and zero cue-point lag.
    """
    dur = 1.15
    n = int(dur * sr)
    t = np.arange(n, dtype=np.float64) / sr
    rng = np.random.default_rng(1984)

    # Pitch-lock vocal formant root to track's key in classic male hip-hop vocal register (~165-245 Hz)
    midi_note = 52 + ((key_pc - 4) % 12)  # E3..D#4 range
    f0 = 440.0 * (2.0 ** ((midi_note - 69) / 12.0))
    # Natural slight pitch drop + subtle vocal vibrato like a sampled soul/battle record vocal
    f_inst = f0 * (1.0 + 0.04 * np.exp(-t * 14.0) + 0.007 * np.sin(2.0 * np.pi * 5.4 * t))
    phase = 2.0 * np.pi * np.cumsum(f_inst) / sr

    # Band-limited glottal harmonic pulse train (rich odd+even vocal overtones up to ~5.5 kHz)
    glottal = np.zeros(n, dtype=np.float64)
    max_h = min(28, int(5500.0 / f0))
    for k in range(1, max_h + 1):
        glottal += (1.0 / (k ** 0.82)) * np.sin(k * phase + 0.15 * k)
    glottal = glottal.astype(np.float32)

    # Classic open "AAAHHH" vowel 3-formant vocal tract resonators (F1=740, F2=1180, F3=2620 Hz)
    def _formant(x: np.ndarray, fc: float, bw: float) -> np.ndarray:
        low = max(60.0, fc - bw * 0.5)
        high = min(sr * 0.45, fc + bw * 0.5)
        sos = signal.butter(2, [low / (0.5 * sr), high / (0.5 * sr)], btype="bandpass", output="sos")
        return signal.sosfilt(sos, x).astype(np.float32)

    vowel = (
        1.00 * _formant(glottal, 740.0, 150.0)
        + 0.82 * _formant(glottal, 1180.0, 190.0)
        + 0.48 * _formant(glottal, 2620.0, 320.0)
        + 0.22 * _formant(glottal, 3650.0, 450.0)
    )
    # Tight crisp onset right at 12:00 (0.000s) with sustained body so long transforms/crabs hold strong
    v_env = (1.0 - np.exp(-t / 0.006)) * np.exp(-t / 1.65)
    vowel *= v_env.astype(np.float32)

    # Iconic "FSHH / CH" breathy consonant attack at 12:00 (first 42ms) — makes Chirps & Crabs POP!
    breath = rng.normal(0, 1, n).astype(np.float32)
    fshh = butter_filter(np.vstack([breath, breath]), "bandpass", (2300.0, 7600.0), order=2)[0]
    fshh *= (np.exp(-t / 0.028) * (1.0 - np.exp(-t / 0.002))).astype(np.float32)

    # Subtle vinyl groove noise + cartridge grit
    crackle = butter_filter(np.vstack([rng.normal(0, 1, n).astype(np.float32)] * 2), "highpass", 4200.0, order=2)[0] * 0.015
    battle_mono = normalize_rms(np.vstack([vowel, vowel]), -10.5)[0] + 0.52 * normalize_rms(np.vstack([fshh, fshh]), -11.5)[0] + crackle

    # Lightly blend 22% harmonic-isolated brightest vocal stab from the track itself for cohesive tone
    y = ensure_stereo(pitched_loop)
    ym = np.mean(y, axis=0)
    try:
        y_harm = librosa.effects.harmonic(ym, margin=2.0)
    except Exception:
        y_harm = ym
    band = butter_filter(np.vstack([y_harm, y_harm]), "bandpass", (420.0, 3800.0), order=2)[0]
    onsets = librosa.frames_to_samples(librosa.onset.onset_detect(y=band, sr=sr, backtrack=True))
    best_seg = band[:n]
    if len(onsets) > 0:
        best_sc = -1.0
        for st in onsets:
            if st + int(0.35 * sr) >= len(band):
                continue
            seg = band[st : min(len(band), st + n)]
            sc = float(np.sqrt(np.mean(seg[: int(0.18 * sr)] ** 2)))
            if sc > best_sc:
                best_sc = sc
                best_seg = seg
    if len(best_seg) < n:
        best_seg = np.pad(best_seg, (0, n - len(best_seg)))
    else:
        best_seg = best_seg[:n]
    track_stab = normalize_rms(np.vstack([best_seg, best_seg]), -12.0)[0] * np.exp(-t / 1.4).astype(np.float32)

    blended = 0.82 * battle_mono + 0.22 * track_stab
    blended = _dusty_vinyl_grit(blended, bits=12, drive=1.55)
    blended = butter_filter(np.vstack([blended, blended]), "bandpass", (260.0, 7400.0), order=2)
    return normalize_rms(blended, -10.0)


def _scrub_platter(source: np.ndarray, pos_sec: np.ndarray, fader: np.ndarray) -> np.ndarray:
    """
    Smooth turntable platter playback engine:
      pos_sec: instantaneous vinyl needle position in seconds (smooth continuous curve!)
      fader: battle-mixer crossfader envelope (0.0 closed .. 1.0 open)
    """
    src = ensure_stereo(source)
    max_idx = float(src.shape[1] - 3)
    pos = np.clip(pos_sec * SR, 0.0, max_idx)
    idx0 = np.floor(pos).astype(np.int64)
    frac = (pos - idx0).astype(np.float32)
    # Cubic-smooth interpolation (4-point Catmull-Rom) for glassy, artifact-free vinyl pitch sweeps
    im1 = np.clip(idx0 - 1, 0, src.shape[1] - 1)
    ip1 = np.clip(idx0 + 1, 0, src.shape[1] - 1)
    ip2 = np.clip(idx0 + 2, 0, src.shape[1] - 1)

    def _catmull(ch: np.ndarray) -> np.ndarray:
        y0, y1, y2, y3 = ch[im1], ch[idx0], ch[ip1], ch[ip2]
        f = frac
        f2 = f * f
        f3 = f2 * f
        return 0.5 * (
            (2.0 * y1)
            + (-y0 + y2) * f
            + (2.0 * y0 - 5.0 * y1 + 4.0 * y2 - y3) * f2
            + (-y0 + 3.0 * y1 - 3.0 * y2 + y3) * f3
        )

    out = np.vstack([_catmull(src[0]), _catmull(src[1])]).astype(np.float32)

    # Physical magnetic cartridge output drops cleanly to 0 at platter turnaround points
    vel = np.abs(np.gradient(pos))
    vel_gain = np.clip(np.power(vel + 1e-6, 0.42), 0.0, 1.30).astype(np.float32)
    vel_gain = np.where(vel < 0.03, vel / 0.03 * vel_gain, vel_gain)

    out *= (vel_gain * fader.astype(np.float32))
    out = np.tanh(out * 1.35) / math.tanh(1.35)
    return out.astype(np.float32)


def _smooth_gate(n: int, intervals: List[Tuple[float, float]], edge_ms: float = 2.0) -> np.ndarray:
    """Ultra-crisp battle-mixer crossfader gate envelope over normalized time 0..1."""
    env = np.zeros(n, dtype=np.float32)
    edge = max(3, int(round((edge_ms / 1000.0) * SR)))
    for g0, g1 in intervals:
        i0 = max(0, int(round(g0 * n)))
        i1 = min(n, int(round(g1 * n)))
        if i1 <= i0:
            continue
        env[i0:i1] = 1.0
        ei = min(edge, (i1 - i0) // 2)
        eo = min(edge, (i1 - i0) // 2)
        if ei > 1:
            env[i0 : i0 + ei] = np.linspace(0.0, 1.0, ei, dtype=np.float32)
        if eo > 1:
            env[i1 - eo : i1] = np.linspace(1.0, 0.0, eo, dtype=np.float32)
    return env


def _add_tempo_echo(y: np.ndarray, bpm: float, subdiv: float = 0.5, feedback: float = 0.32, wet: float = 0.24) -> np.ndarray:
    """DJ mixer tempo-synced echo tail (e.g. 1/8th-note delay like DJ Blakey's club combos)."""
    delay_s = (60.0 / bpm) * subdiv
    d = max(1, int(round(delay_s * SR)))
    out = ensure_stereo(y).copy()
    # Add 2 clean decaying taps inside existing clip length
    n = out.shape[1]
    tap1 = np.zeros_like(out)
    tap2 = np.zeros_like(out)
    if d < n:
        tap1[:, d:] = out[:, : n - d] * wet
    if 2 * d < n:
        tap2[:, 2 * d :] = out[:, : n - 2 * d] * (wet * feedback)
    echo = butter_filter(tap1 + tap2, "bandpass", (450.0, 4200.0), order=2)
    return (out + echo).astype(np.float32)


def _seg_baby(src: np.ndarray, n: int, cycles: float = 2.0, depth: float = 0.22, release: bool = False) -> np.ndarray:
    """Classic smooth sinusoidal Baby Scratch (fader open the entire time)."""
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float64)
    if release:
        # Finish last push by letting the record play forward at 1.0x speed
        split = 0.65
        n1 = int(round(n * split))
        n2 = n - n1
        u1 = np.linspace(0.0, 1.0, n1, endpoint=False, dtype=np.float64)
        p1 = depth * 0.5 * (1.0 - np.cos(2.0 * np.pi * cycles * u1))
        p2 = np.arange(n2, dtype=np.float64) / SR
        pos = np.concatenate([p1, p2])
    else:
        pos = depth * 0.5 * (1.0 - np.cos(2.0 * np.pi * cycles * u))
    fader = _smooth_gate(n, [(0.005, 0.99)], edge_ms=2.0)
    return _scrub_platter(src, pos, fader)


def _seg_chirp(src: np.ndarray, n: int, cycles: int = 2, depth: float = 0.20) -> np.ndarray:
    """Exact DJ Blakey Chirp Scratch: open at 12:00, cut closed at forward apex, open before 12:00 on reverse."""
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float64)
    pos = depth * 0.5 * (1.0 - np.cos(2.0 * np.pi * cycles * u))
    gates = []
    for c in range(cycles):
        c0 = c / cycles
        span = 1.0 / cycles
        # Forward chirp ("CHIK!"): open 0.00..0.34 of cycle | Reverse chirp ("KA!"): open 0.64..0.97 of cycle
        gates.append((c0 + 0.005 * span, c0 + 0.35 * span))
        gates.append((c0 + 0.63 * span, c0 + 0.97 * span))
    fader = _smooth_gate(n, gates, edge_ms=1.6)
    return _scrub_platter(src, pos, fader)


def _seg_transformer(src: np.ndarray, n: int, taps: int = 4, speed: float = 1.15, reverse: bool = False) -> np.ndarray:
    """Exact DJ Blakey Transformer Scratch: steady record glide + rhythmic crossfader taps on beat subdivisions."""
    dur_s = n / SR
    if reverse:
        pos = np.linspace(min(0.85, dur_s * speed + 0.03), 0.01, n, endpoint=False, dtype=np.float64)
    else:
        pos = np.linspace(0.0, min(0.95, dur_s * speed), n, endpoint=False, dtype=np.float64)
    gates = []
    for k in range(taps):
        k0 = k / taps
        span = 1.0 / taps
        gates.append((k0 + 0.02 * span, k0 + 0.52 * span))
    fader = _smooth_gate(n, gates, edge_ms=1.5)
    return _scrub_platter(src, pos, fader)


def _seg_crab(src: np.ndarray, n: int, clicks: int = 4, speed: float = 1.35, reverse: bool = False) -> np.ndarray:
    """Classic 4-finger DMC Crab Scratch: 1 smooth platter sweep + 4 rapid 32nd/64th-note crossfader flicks."""
    dur_s = n / SR
    # Slight curved hand acceleration on the sweep
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float64)
    curve = 0.5 * (1.0 - np.cos(np.pi * u))
    span_s = min(0.55, dur_s * speed)
    pos = (span_s * (1.0 - curve)) if reverse else (span_s * curve)
    # 4 lightning-fast finger flicks packed into the sweep
    gates = []
    burst_start, burst_end = 0.04, 0.88
    step = (burst_end - burst_start) / clicks
    for k in range(clicks):
        g0 = burst_start + k * step
        g1 = g0 + step * 0.52
        gates.append((g0, g1))
    fader = _smooth_gate(n, gates, edge_ms=1.2)
    return _scrub_platter(src, pos, fader)


def apply_quick_record_stop(
    lane_chops: np.ndarray,
    lane_bass: np.ndarray,
    start_idx: int,
    stop_samples: int,
    silence_tail_samples: int = 0,
) -> None:
    """
    Real Technics SL-1200 Quick Record Stop turntable brake applied directly to the playing music!
    Smoothly decelerates playback speed from 1.0x -> 0.0x along an exponential motor-off curve.
    """
    total = lane_chops.shape[1]
    end_idx = min(total, start_idx + stop_samples)
    n = end_idx - start_idx
    if n < 64:
        return

    # Speed curve v(u) = (1 - u)^1.85 -> exact integral gives cumulative sample position
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float64)
    vel = np.power(1.0 - u, 1.85)
    pos = np.cumsum(vel)
    pos = np.clip(pos, 0.0, n - 2.0)
    idx0 = np.floor(pos).astype(np.int64)
    frac = (pos - idx0).astype(np.float32)

    # Smooth fade-out at the very end of the stop so there's zero DC click
    fade = np.ones(n, dtype=np.float32)
    tail_f = min(int(0.035 * SR), n // 3)
    if tail_f > 1:
        fade[-tail_f:] = np.linspace(1.0, 0.0, tail_f, dtype=np.float32)

    for lane in (lane_chops, lane_bass):
        seg = lane[:, start_idx:end_idx].copy()
        out_l = (seg[0, idx0] * (1.0 - frac) + seg[0, idx0 + 1] * frac) * fade
        out_r = (seg[1, idx0] * (1.0 - frac) + seg[1, idx0 + 1] * frac) * fade
        lane[:, start_idx:end_idx] = np.vstack([out_l, out_r]).astype(np.float32)
        if silence_tail_samples > 0:
            s_end = min(total, end_idx + silence_tail_samples)
            lane[:, end_idx:s_end] = 0.0


def render_small_scratch(src: np.ndarray, bpm: float, variant: int) -> Tuple[np.ndarray, bool]:
    """
    8 distinct beat-synced classic vinyl scratch fills (2 beats = half a bar each).
    Returns (scratch_audio_stereo, wants_quick_record_stop).
    """
    beat_n = int(round((60.0 / bpm) * SR))
    half_n = beat_n // 2
    v = variant % 8

    if v == 0:
        # 1. Classic Baby Scratch (16ths bounce -> 8th push-pull release)
        a = _seg_baby(src, beat_n, cycles=2.0, depth=0.18, release=False)
        b = _seg_baby(src, beat_n, cycles=1.0, depth=0.26, release=True)
        return np.hstack([a, b]), False
    if v == 1:
        # 2. Classic DJ Blakey Straight Chirps (4 crisp 8th-note chirps)
        out = _seg_chirp(src, 2 * beat_n, cycles=4, depth=0.19)
        return out, False
    if v == 2:
        # 3. Transformer 16th Stutter + DJ Echo (steady glide, 6 crisp taps)
        a = _seg_transformer(src, beat_n, taps=4, speed=1.05, reverse=False)
        b = _seg_transformer(src, beat_n, taps=3, speed=1.20, reverse=True)
        return _add_tempo_echo(np.hstack([a, b]), bpm, subdiv=0.5, wet=0.22), False
    if v == 3:
        # 4. Quick Record Stop (beats 3 -> turntable brake on beat itself, beat 4 -> crisp baby pickup!)
        sil = np.zeros((2, beat_n), dtype=np.float32)
        pickup = _seg_baby(src, beat_n, cycles=2.0, depth=0.17, release=False)
        return np.hstack([sil, pickup]), True
    if v == 4:
        # 5. 4-Finger Crab Scratch Burst + Reverse Chirp
        a = _seg_crab(src, beat_n, clicks=4, speed=1.35, reverse=False)
        b = _seg_chirp(src, beat_n, cycles=2, depth=0.18)
        return np.hstack([a, b]), False
    if v == 5:
        # 6. Joe Cooley Combo (DJ Blakey #3: 3 crisp chirps -> 2 snappy baby scratches)
        n_chirp = int(round(1.2 * beat_n))
        n_baby = 2 * beat_n - n_chirp
        a = _seg_chirp(src, n_chirp, cycles=3, depth=0.16)
        b = _seg_baby(src, n_baby, cycles=2.0, depth=0.17, release=False)
        return np.hstack([a, b]), False
    if v == 6:
        # 7. Triplet Timing Chirps (DJ Blakey #4: 1-2-3, 1-2-3 across 2 beats!)
        out = _seg_chirp(src, 2 * beat_n, cycles=3, depth=0.21)
        return out, False
    # 8. Chirp -> Transformer Mini-Combo (DJ Blakey #1 + subtle tempo echo)
    a = _seg_chirp(src, beat_n, cycles=2, depth=0.19)
    b = _seg_transformer(src, beat_n, taps=4, speed=1.12, reverse=False)
    return _add_tempo_echo(np.hstack([a, b]), bpm, subdiv=0.5, wet=0.24), False


def render_large_scratch(src: np.ndarray, bpm: float) -> np.ndarray:
    """
    Signature full 1-bar (4-beat) classic DJ scratch combo (used at start drop, chorus lead-ins, and end):
      Beat 1: Space for Quick Record Stop brake on the playing track + vinyl grab stab
      Beat 2: 2 crisp Chirp scratches (chik-ka! chik-ka!)
      Beat 3: 4-finger Crab Scratch forward sweep (b-b-b-brap!)
      Beat 4: Transformer 16th stutter + tempo-synced DJ echo slamming into Beat 1!
    """
    beat_n = int(round((60.0 / bpm) * SR))
    b1_sil = np.zeros((2, beat_n // 2), dtype=np.float32)
    b1_grab = _seg_baby(src, beat_n - beat_n // 2, cycles=1.0, depth=0.18, release=False)
    b2_chirp = _seg_chirp(src, beat_n, cycles=2, depth=0.20)
    b3_crab = _seg_crab(src, beat_n, clicks=4, speed=1.40, reverse=False)
    b4_xform = _seg_transformer(src, beat_n, taps=4, speed=1.18, reverse=False)
    full = np.hstack([b1_sil, b1_grab, b2_chirp, b3_crab, b4_xform])
    return _add_tempo_echo(full, bpm, subdiv=0.5, feedback=0.35, wet=0.25)


def save_kit_from_dir(oneshots_dir: Path, kit_name: str, source_desc: str = "") -> Path:
    """Persist extracted/crafted drum one-shots into the reusable Signature Drum Kits library."""
    kit_dir = DRUM_KITS_DIR / kit_name
    kit_dir.mkdir(parents=True, exist_ok=True)
    saved = {}
    for hit in ["kick", "snare", "hihat", "clap", "tom_hi", "tom_mid", "tom_low"]:
        src = oneshots_dir / f"{hit}.wav"
        if src.exists():
            dst = kit_dir / f"{hit}.wav"
            if src.resolve() != dst.resolve():
                shutil.copy2(src, dst)
            saved[hit] = str(dst.resolve())
    meta = {"name": kit_name, "source": source_desc, "hits": saved}
    with open(kit_dir / "kit.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    return kit_dir


def load_kit_into_dir(kit_name: str, oneshots_dir: Path) -> Dict[str, str]:
    kit_dir = DRUM_KITS_DIR / kit_name
    if not kit_dir.exists():
        avail = [p.name for p in DRUM_KITS_DIR.iterdir() if p.is_dir()] if DRUM_KITS_DIR.exists() else []
        raise FileNotFoundError(f"Drum kit '{kit_name}' not found. Available: {avail}")
    oneshots_dir.mkdir(parents=True, exist_ok=True)
    loaded = {}
    for hit in ["kick", "snare", "hihat", "clap", "tom_hi", "tom_mid", "tom_low"]:
        src = kit_dir / f"{hit}.wav"
        if src.exists():
            dst = oneshots_dir / f"{hit}.wav"
            shutil.copy2(src, dst)
            loaded[hit] = str(dst.resolve())
    return loaded


def cmd_list_kits() -> None:
    DRUM_KITS_DIR.mkdir(parents=True, exist_ok=True)
    kits = []
    for p in sorted(DRUM_KITS_DIR.iterdir()):
        if p.is_dir() and (p / "kit.json").exists():
            with open(p / "kit.json", "r", encoding="utf-8") as f:
                kits.append(json.load(f))
    print(json.dumps({"drum_kits_dir": str(DRUM_KITS_DIR.resolve()), "kits": kits}, indent=2))


def cmd_save_kit(args: argparse.Namespace) -> None:
    kit_dir = DRUM_KITS_DIR / args.name
    kit_dir.mkdir(parents=True, exist_ok=True)
    if args.drum_audio and Path(args.drum_audio).exists():
        extract_oneshots_from_break(
            Path(args.drum_audio),
            kit_dir,
            perc_audio=Path(args.perc_audio) if args.perc_audio else None,
        )
        desc = f"Extracted from {Path(args.drum_audio).name}" + (f" + {Path(args.perc_audio).name}" if args.perc_audio else "")
    elif args.from_project:
        src_dir = Path(args.from_project) / "oneshots"
        save_kit_from_dir(src_dir, args.name, source_desc=f"Copied from project {Path(args.from_project).name}")
        desc = f"Copied from project {Path(args.from_project).name}"
    else:
        generate_fallback_kit(kit_dir)
        desc = "Signature dusty analog boom-bap starter kit"
    save_kit_from_dir(kit_dir, args.name, source_desc=desc)
    print(json.dumps({"kit": args.name, "path": str(kit_dir.resolve()), "source": desc}, indent=2))


def cmd_drums(args: argparse.Namespace) -> None:
    proj_dir = Path(args.project)
    proj = load_project(proj_dir)
    oneshots_dir = proj_dir / "oneshots"

    if getattr(args, "kit", None):
        kits = load_kit_into_dir(args.kit, oneshots_dir)
        src_note = f"Signature Drum Kit '{args.kit}'"
    elif args.drum_audio and Path(args.drum_audio).exists():
        kits = extract_oneshots_from_break(
            Path(args.drum_audio),
            oneshots_dir,
            perc_audio=Path(args.perc_audio) if args.perc_audio else None,
        )
        src_note = f"Marley Marl single hits extracted from {Path(args.drum_audio).name}"
        if args.perc_audio:
            src_note += f" + {Path(args.perc_audio).name}"
        if getattr(args, "save_kit", None):
            save_kit_from_dir(oneshots_dir, args.save_kit, source_desc=src_note)
            src_note += f" (saved as kit '{args.save_kit}')"
    elif args.fallback_kit:
        kits = generate_fallback_kit(oneshots_dir)
        src_note = "Signature dusty vintage boom-bap kit"
        if getattr(args, "save_kit", None):
            save_kit_from_dir(oneshots_dir, args.save_kit, source_desc=src_note)
    else:
        raise ValueError("Provide --kit NAME, --drum-audio PATH, or --fallback-kit")

    bpm = float(proj["dsp"].get("target_bpm") or proj["bpm"])
    style = args.style or proj["dsp"].get("drum_style", "boom_bap")
    swing = float(args.swing) if args.swing is not None else float(proj["dsp"].get("swing", 0.14))

    drums_4bar, _ = render_drum_loop(oneshots_dir, bpm=bpm, bars=4, style=style, swing=swing)
    save_wav(proj_dir / "chops" / "drums_4bar.wav", drums_4bar)

    proj["dsp"]["drum_style"] = style
    proj["dsp"]["swing"] = swing
    proj["provenance"]["drums"] = f"{src_note} ({style}, swing {int(swing*100)}% @ {bpm:.1f} BPM)"
    save_project(proj_dir, proj)
    print(json.dumps({"oneshots": kits, "style": style, "bpm": round(bpm, 2), "status": "ok"}, indent=2))


# ---------------------------------------------------------------------------
# Stage 5: Key-Matched Intro + Full Arrangement + Master Mix
# ---------------------------------------------------------------------------

def tile_to_length(loop: np.ndarray, target_samples: int) -> np.ndarray:
    if loop.shape[1] == 0:
        return np.zeros((2, target_samples), dtype=np.float32)
    reps = math.ceil(target_samples / loop.shape[1])
    tiled = np.tile(loop, (1, reps))[:, :target_samples]
    return tiled.astype(np.float32)


def make_next_room_chops(verse_chops: np.ndarray, target_samples: int) -> np.ndarray:
    """Muffled 'room next door' bandpass chops under the intro, gently rising into the drop."""
    tiled = tile_to_length(verse_chops, target_samples)
    muffled = butter_filter(tiled, "bandpass", (260.0, 1150.0), order=3)
    # Gentle volume swell over the intro bars
    swell = np.linspace(0.28, 0.72, target_samples, dtype=np.float32)
    out = muffled * swell * 0.42
    return apply_fade(out, fade_in_ms=250.0, fade_out_ms=20.0)


def _extract_sample_b_stabs(
    audio_path: str | Path,
    shift_st: float,
    slice_len: int,
    num_stabs: int = 8,
    sr: int = SR,
) -> Dict[str, Any]:
    """
    Extracts `num_stabs` sharp, transient-aligned, key-matched musical stabs (e.g. concert harp plucks/chords)
    from Sample B using onset detection so each stab triggers cleanly like an MPC-60 pad.
    """
    info = analyze_audio(audio_path)
    iy, _ = load_audio_stereo(audio_path, sr=sr)
    ym = np.mean(iy, axis=0)

    max_scan = min(iy.shape[1], int(150.0 * sr))
    scan_seg = iy[:, :max_scan]

    # Detect crisp melodic/harp note attacks FIRST (100x faster than shifting 150s!)
    band = butter_filter(scan_seg, "bandpass", (350.0, 5500.0), order=2)
    bm = np.mean(band, axis=0)
    onset_frames = librosa.onset.onset_detect(y=bm, sr=sr, backtrack=True, delta=0.08, wait=12)
    onset_samples = librosa.frames_to_samples(onset_frames)

    # Score candidate stabs by crisp attack + harmonic brightness + key richness, spaced apart so all 8 sound distinct!
    stab_len = int(round(slice_len * 1.45))  # Slight musical tail overlap beyond 1 slice
    raw_grab = int(round(stab_len * 1.35))
    cands = []
    for st in onset_samples:
        if st < int(1.0 * sr) or st + raw_grab >= scan_seg.shape[1]:
            continue
        seg_b = bm[st : st + stab_len]
        attack_e = float(np.sqrt(np.mean(seg_b[: int(0.09 * sr)] ** 2)))
        body_e = float(np.sqrt(np.mean(seg_b ** 2)))
        if body_e < 0.025:
            continue
        punch = attack_e / (body_e + 1e-6)
        score = body_e * (0.45 + 0.55 * min(punch, 2.2))
        cands.append((score, int(st)))

    cands.sort(key=lambda x: x[0], reverse=True)
    # Pick `num_stabs` distinct stabs separated by at least 2.5 seconds so every pad has a fresh chord/voicing!
    chosen: List[Tuple[int, np.ndarray]] = []
    min_gap = int(2.5 * sr)
    rng_stab = np.random.default_rng(707)
    for sc, st in cands:
        if all(abs(st - prev_st) >= min_gap for prev_st, _ in chosen):
            raw_seg = scan_seg[:, st : st + raw_grab]
            # Tape-pitch shift tiny stab cleanly (zero phase-vocoder metallic artifacts on acoustic harp!)
            seg = tape_pitch_shift(raw_seg, shift_st, sr=sr)
            if seg.shape[1] < stab_len:
                seg = np.hstack([seg, np.zeros((2, stab_len - seg.shape[1]), dtype=np.float32)])
            else:
                seg = seg[:, :stab_len]
            # Warm analog stab filtering & studio mixing:
            #   - HPF 320 Hz clears low-mid mud so Pete Rock bass & R&B warmth stay clean
            #   - LPF 3800 Hz tames brittle modern harp highs to match 1974 vinyl warmth
            #   - 12-bit SP-1200 tape grit + matching 70s studio room tail glues stabs INTO the track!
            s_eq = butter_filter(seg, "bandpass", (320.0, 3800.0), order=2)
            s_eq = np.vstack([
                _dusty_vinyl_grit(s_eq[0], bits=12, drive=1.40),
                _dusty_vinyl_grit(s_eq[1], bits=12, drive=1.40),
            ]).astype(np.float32)
            n = s_eq.shape[1]
            t_env = np.ones(n, dtype=np.float32)
            fi = max(8, int(0.006 * sr))
            t_env[:fi] = np.linspace(0.0, 1.0, fi, dtype=np.float32)
            dec_start = int(n * 0.52)
            t_env[dec_start:] = np.power(np.linspace(1.0, 0.0, n - dec_start, dtype=np.float32), 1.65)
            s_eq = (s_eq * t_env).astype(np.float32)
            s_room = np.vstack([
                _short_room_tail(s_eq[0], rng_stab, wet=0.26, decay_ms=110.0),
                _short_room_tail(s_eq[1], rng_stab, wet=0.26, decay_ms=110.0),
            ]).astype(np.float32)
            s_room = normalize_rms(s_room, -18.0, max_peak=0.72)
            chosen.append((st, s_room))
            if len(chosen) >= num_stabs:
                break

    # Fallback if fewer onsets found
    while len(chosen) < num_stabs:
        idx = len(chosen)
        st = min(scan_seg.shape[1] - stab_len - 1, int((idx * 3.0 + 1.0) * sr))
        seg = tape_pitch_shift(scan_seg[:, st : st + stab_len], shift_st, sr=sr)[:, :stab_len]
        if seg.shape[1] < stab_len:
            seg = np.hstack([seg, np.zeros((2, stab_len - seg.shape[1]), dtype=np.float32)])
        seg = apply_fade(normalize_rms(butter_filter(seg, "bandpass", (320.0, 3800.0), order=2), -18.0, max_peak=0.72), 6.0, 80.0)
        chosen.append((st, seg))

    return {
        "stabs": [s for _, s in chosen],
        "stab_times_sec": [round(st / sr, 2) for st, _ in chosen],
        "orig_key": info["key"]["label"],
        "semitone_shift": shift_st,
    }


def _render_intermingled_2bar(
    chops_dir: Path,
    b_stabs: List[np.ndarray],
    pattern: List[str],
    slice_len: int,
    target_2bar_samples: int,
    choke_a_on_b_gain: float = 0.28,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    True DJ Premier MPC-60 Two-Sample Intermingled Sequencer!
    `pattern` is a 16-slot list of tokens like:
      - "A1".."A16"  -> Sample A (R&B/Soul) pad plays full; Sample B silent
      - "B1".."B8"   -> Sample B (Harp) stab PUNCHES front-and-center with musical tail overlap,
                        while Sample A chokes/ducks cleanly underneath (choke-group groove!)
    Returns (lane_a_2bar, lane_b_2bar) on separate stems so The Desk can solo either sample!
    """
    lane_a = np.zeros((2, target_2bar_samples), dtype=np.float32)
    lane_b = np.zeros((2, target_2bar_samples), dtype=np.float32)
    a_cache: Dict[int, np.ndarray] = {}

    def _get_a(pad_num: int) -> np.ndarray:
        idx = max(1, min(16, abs(pad_num)))
        if idx not in a_cache:
            sl, _ = load_audio_stereo(chops_dir / f"slice_{idx:02d}.wav")
            if sl.shape[1] < slice_len:
                sl = np.hstack([sl, np.zeros((2, slice_len - sl.shape[1]), dtype=np.float32)])
            else:
                sl = sl[:, :slice_len]
            # High-pass gently at 95 Hz so Pete Rock bass owns sub
            sl = butter_filter(sl, "highpass", 95.0, order=2)
            a_cache[idx] = apply_fade(sl, 2.5, 4.0)
        return a_cache[idx]

    last_a_pad = 1
    for slot_i, tok in enumerate(pattern[:16]):
        pos = slot_i * slice_len
        if pos >= target_2bar_samples:
            break
        end_slot = min(target_2bar_samples, pos + slice_len)
        seg_w = end_slot - pos
        tok_u = str(tok).strip().upper()

        if tok_u.startswith("B") and b_stabs:
            b_idx = (max(1, int(tok_u[1:])) - 1) % len(b_stabs)
            stab = b_stabs[b_idx]
            b_end = min(target_2bar_samples, pos + stab.shape[1])
            lane_b[:, pos:b_end] += stab[:, : b_end - pos]
            # Choke Sample A down cleanly underneath the Harp Stab so both fuse without clashing!
            a_under = _get_a(last_a_pad)[:, :seg_w] * choke_a_on_b_gain
            lane_a[:, pos:end_slot] += apply_fade(a_under, 3.0, 6.0)
        elif tok_u.startswith("A"):
            a_num = int(tok_u[1:])
            last_a_pad = a_num
            lane_a[:, pos:end_slot] += _get_a(a_num)[:, :seg_w]

    return lane_a, lane_b


def _compute_smooth_env(y: np.ndarray, attack_ms: float = 8.0, release_ms: float = 90.0) -> np.ndarray:
    """Fast smooth RMS/peak envelope (0..1) for crossfader-style chop ducking under scratches."""
    mono = np.max(np.abs(ensure_stereo(y)), axis=0)
    win = max(16, int(round((release_ms / 1000.0) * SR)))
    kernel = np.ones(win, dtype=np.float32) / float(win)
    env = np.convolve(mono, kernel, mode="same").astype(np.float32)
    peak = float(np.max(env)) + 1e-9
    if peak < 1e-4:
        return np.zeros_like(mono, dtype=np.float32)
    return np.clip(env / (peak * 0.65), 0.0, 1.0)


def cmd_arrange(args: argparse.Namespace) -> None:
    proj_dir = Path(args.project)
    proj = load_project(proj_dir)
    chops_dir = proj_dir / "chops"
    oneshots_dir = proj_dir / "oneshots"
    stems_dir = proj_dir / "stems"
    mix_dir = proj_dir / "mix"
    stems_dir.mkdir(parents=True, exist_ok=True)
    mix_dir.mkdir(parents=True, exist_ok=True)

    with open(chops_dir / "manifest.json", "r", encoding="utf-8") as f:
        manifest = json.load(f)

    bpm = float(manifest["target_bpm"])
    pitched_key = manifest["pitched_key"]
    bar_sec = (60.0 / bpm) * 4.0
    bar_samples = int(round(bar_sec * SR))

    verse_chops, _ = load_audio_stereo(chops_dir / "verse_chops.wav")
    hook_chops, _ = load_audio_stereo(chops_dir / "hook_chops.wav")
    verse_bass, _ = load_audio_stereo(chops_dir / "verse_bass.wav")
    hook_bass, _ = load_audio_stereo(chops_dir / "hook_bass.wav")

    # Warm low-passed Sample A bed for Verse B switch-ups (lets Sample B harp lead without mud!)
    verse_chops_warm_bed = butter_filter(verse_chops, "lowpass", 950.0, order=2) * 0.58

    arrangement = proj["dsp"].get("arrangement", [
        {"section": "intro", "bars": 4},
        {"section": "verse", "bars": 16},
        {"section": "hook", "bars": 8},
        {"section": "verse", "bars": 16},
        {"section": "hook", "bars": 8},
        {"section": "breakdown", "bars": 4},
        {"section": "hook", "bars": 8},
        {"section": "outro", "bars": 4},
    ])

    total_bars = sum(int(s["bars"]) for s in arrangement)
    total_samples = total_bars * bar_samples

    lane_intro = np.zeros((2, total_samples), dtype=np.float32)      # Sample B interwoven lane!
    lane_chops = np.zeros((2, total_samples), dtype=np.float32)      # Sample A main chops lane!
    lane_bass = np.zeros((2, total_samples), dtype=np.float32)
    lane_drums = np.zeros((2, total_samples), dtype=np.float32)
    lane_scratches = np.zeros((2, total_samples), dtype=np.float32)
    lane_vocals = np.zeros((2, total_samples), dtype=np.float32)
    kick_env_full = np.zeros(total_samples, dtype=np.float32)

    # Prepare classic vinyl scratch source (prefer user-recorded vocal phrase if provided!)
    scratches_enabled = bool(proj["dsp"].get("scratches_enabled", True))
    drum_fills_enabled = bool(proj["dsp"].get("drum_fills_enabled", True))
    drum_rests_enabled = bool(proj["dsp"].get("drum_rests_enabled", True))
    pitched_loop_path = chops_dir / "source_loop_pitched.wav"
    scratch_src_label = "battle-record formant"
    if scratches_enabled and getattr(args, "scratch_audio", None) and Path(args.scratch_audio).exists():
        scratch_stab = load_custom_scratch_vocal(args.scratch_audio)
        scratch_src_label = f"recorded vocal '{Path(args.scratch_audio).name}'"
    elif scratches_enabled and pitched_loop_path.exists():
        scratch_stab = build_battle_scratch_source(load_audio_stereo(pitched_loop_path)[0], key_pc=int(pitched_key["pitch_class"]))
    else:
        scratch_stab = None
    large_scratch_clip = render_large_scratch(scratch_stab, bpm) if scratch_stab is not None else None
    beat_samples = int(round((60.0 / bpm) * SR))
    # 8 distinct small scratches cycled smoothly without repeats
    small_scratch_order = [0, 1, 2, 4, 3, 5, 6, 7]
    small_drum_order = [0, 2, 1, 4, 3, 6, 5, 7]
    scratch_cursor_idx = 0
    drum_fill_idx = 0
    verse_count = 0
    record_stop_cues: List[Tuple[int, int, int]] = []

    def _add_scratch_at_bar_end(bar_abs_end_sample: int, clip: np.ndarray, gain: float = 0.90) -> None:
        start_s = max(0, bar_abs_end_sample - clip.shape[1])
        end_s = min(total_samples, start_s + clip.shape[1])
        if end_s > start_s:
            lane_scratches[:, start_s:end_s] += clip[:, : end_s - start_s] * gain

    # Prepare Sharp Onset-Extracted Sample B Stabs (e.g., Copper Staircase Harp Stabs!)
    # and intermingle Sample A (R&B chops) + Sample B (Harp stabs) pad-by-pad into brand-new riffs!
    intro_meta = None
    sample_b_stabs = None
    slice_len = int(manifest.get("slice_len_samples", (2 * bar_samples) // 16))
    two_bar_samples = 2 * bar_samples

    # Default DJ Premier MPC-60 intermingled 16-slice riffs (A = R&B pads, B = sharp Harp Stabs!)
    pat_verse_a = proj["dsp"].get("intermingle_verse_a", [
        "A1", "A2", "A3", "B1",  "A5", "A6", "B2", "A8",
        "A9", "A10", "B3", "A12", "A13", "B4", "A15", "B5",
    ])
    pat_verse_b = proj["dsp"].get("intermingle_verse_b", [
        "B1", "A2", "B2", "A4",  "A5", "B3", "A7", "B4",
        "B5", "A10", "B6", "A12", "A13", "A14", "B7", "B8",
    ])
    pat_hook = proj["dsp"].get("intermingle_hook", [
        "A1", "B1", "A2", "B2",  "A5", "A6", "B3", "B4",
        "A9", "B5", "A10", "B6", "A13", "B7", "A11", "B8",
    ])
    pat_breakdown = proj["dsp"].get("intermingle_breakdown", [
        "B1", "A1", "B2", "A3",  "B3", "A5", "B4", "A7",
        "B5", "A9", "B6", "A11", "B7", "A13", "B8", "A15",
    ])

    va_a, va_b = verse_chops, None
    vb_a, vb_b = verse_chops, None
    hk_a, hk_b = hook_chops, None
    bd_a, bd_b = verse_chops, None

    if args.intro_audio and Path(args.intro_audio).exists():
        b_info = analyze_audio(args.intro_audio)
        if args.intro_shift is not None and args.intro_shift != "auto":
            shift_st = float(args.intro_shift)
        else:
            shift_st = float(shortest_semitone_shift(b_info["key"]["pitch_class"], pitched_key["pitch_class"]))
        sample_b_stabs = _extract_sample_b_stabs(
            args.intro_audio,
            shift_st=shift_st,
            slice_len=slice_len,
            num_stabs=8,
            sr=SR,
        )
        stabs_list = sample_b_stabs["stabs"]
        # Save individual filtered Sample B stabs to chops/stab_01.wav..stab_08.wav for the 16-Pad MPC Studio!
        for s_i, s_wav in enumerate(stabs_list):
            save_wav(chops_dir / f"stab_{s_i + 1:02d}.wav", s_wav)
        va_a, va_b = _render_intermingled_2bar(chops_dir, stabs_list, pat_verse_a, slice_len, two_bar_samples, choke_a_on_b_gain=0.38)
        vb_a, vb_b = _render_intermingled_2bar(chops_dir, stabs_list, pat_verse_b, slice_len, two_bar_samples, choke_a_on_b_gain=0.30)
        hk_a, hk_b = _render_intermingled_2bar(chops_dir, stabs_list, pat_hook, slice_len, two_bar_samples, choke_a_on_b_gain=0.34)
        bd_a, bd_b = _render_intermingled_2bar(chops_dir, stabs_list, pat_breakdown, slice_len, two_bar_samples, choke_a_on_b_gain=0.25)

        intro_meta = {
            "source": str(Path(args.intro_audio).resolve()),
            "orig_key": sample_b_stabs["orig_key"],
            "semitone_shift": shift_st,
            "matched_key": pitched_key["label"],
            "stab_count": len(stabs_list),
            "stab_times_sec": sample_b_stabs["stab_times_sec"],
            "mode": "mpc_intermingled_stabs",
        }
        proj["provenance"]["intro"] = (
            f"Sample B Stabs: {Path(args.intro_audio).name} (8 onset-extracted harp stabs, "
            f"{sample_b_stabs['orig_key']} -> {shift_st:+.0f} st to {pitched_key['label']}, "
            "intermingled pad-by-pad with Sample A into a new unified melody)"
        )
    else:
        proj["provenance"]["intro"] = "Filtered Sample A intro (no Sample B stabs provided)"

    drum_style = proj["dsp"].get("drum_style", "boom_bap")
    swing = float(proj["dsp"].get("swing", 0.14))

    sections_timeline = []
    cursor = 0
    for sec_i, sec in enumerate(arrangement):
        name = sec["section"]
        bars = int(sec["bars"])
        seg_len = bars * bar_samples
        next_sec = arrangement[sec_i + 1]["section"] if sec_i + 1 < len(arrangement) else None
        sections_timeline.append({
            "section": name,
            "bars": bars,
            "start_sec": round(cursor / SR, 3),
            "end_sec": round((cursor + seg_len) / SR, 3),
        })

        if name == "intro":
            # Opens straight with the new intermingled R&B + Harp Stab motif (warm filtered rise) -> Large Start Fill!
            nr_a = make_next_room_chops(va_a, seg_len)
            lane_chops[:, cursor : cursor + seg_len] += nr_a * 1.15
            if va_b is not None:
                b_in = tile_to_length(va_b, seg_len)
                swell = np.linspace(0.55, 1.0, seg_len, dtype=np.float32)
                lane_intro[:, cursor : cursor + seg_len] += apply_fade(b_in * swell * 0.95, 40.0, 20.0)
            if drum_fills_enabled and bars >= 2:
                intro_acts = {b: ("rest_full", 0) for b in range(bars - 1)}
                intro_acts[bars - 1] = ("large_fill", 0)
                d, kenv = render_drum_loop(oneshots_dir, bpm=bpm, bars=bars, style=drum_style, swing=swing, bar_actions=intro_acts)
                lane_drums[:, cursor : cursor + seg_len] += tile_to_length(d, seg_len) * 0.94
                kick_env_full[cursor : cursor + min(seg_len, len(kenv))] = kenv[:seg_len]
            if scratches_enabled and large_scratch_clip is not None:
                _add_scratch_at_bar_end(cursor + seg_len, large_scratch_clip, gain=0.92)

        elif name == "verse":
            verse_count += 1
            # Intermingled Verse:
            #   Bars 1-8 (Part A): R&B chops punctuated by crisp Harp Stabs (va_a + va_b)
            #   Bars 9-16 (Part B): Harp-stab-driven call answered by R&B vocal chops (vb_a + vb_b)
            half_bars = bars // 2
            a_len = half_bars * bar_samples
            b_len = seg_len - a_len
            if va_b is not None and bars >= 8:
                lane_chops[:, cursor : cursor + a_len] += tile_to_length(va_a, a_len)
                lane_intro[:, cursor : cursor + a_len] += tile_to_length(va_b, a_len) * 0.95
                lane_chops[:, cursor + a_len : cursor + seg_len] += tile_to_length(vb_a, b_len)
                lane_intro[:, cursor + a_len : cursor + seg_len] += tile_to_length(vb_b, b_len) * 1.02
            else:
                lane_chops[:, cursor : cursor + seg_len] += tile_to_length(va_a, seg_len)
            lane_bass[:, cursor : cursor + seg_len] += tile_to_length(verse_bass, seg_len)

            v_acts: Dict[int, Any] = {}
            for b in range(bars):
                is_last = (b == bars - 1)
                if is_last and next_sec == "hook" and drum_fills_enabled:
                    # DJ Premier 'Classic' / 'Mass Appeal' pacing: verses stay open & uncluttered,
                    # saving the big DJ scratch + drum fill for the chorus lead-in!
                    v_acts[b] = ("large_fill", 0)
                    if scratches_enabled and large_scratch_clip is not None:
                        bar_start = cursor + b * bar_samples
                        record_stop_cues.append((bar_start, int(0.85 * beat_samples), int(0.15 * beat_samples)))
                        _add_scratch_at_bar_end(cursor + (b + 1) * bar_samples, large_scratch_clip, gain=0.95)
                elif drum_rests_enabled and bars >= 12 and b == 7:
                    # Maintain intentional drum rest at bar 8 (no scratch clutter in verses!)
                    v_acts[b] = ("rest_half", 0) if verse_count == 1 else ("rest_full", 0)
                elif (b + 1) % 4 == 0:
                    # Maintain all 8 varied small drum fills every 4 bars throughout verses!
                    if drum_fills_enabled:
                        v_acts[b] = ("small_fill", small_drum_order[drum_fill_idx % 8])
                        drum_fill_idx += 1
            d, kenv = render_drum_loop(oneshots_dir, bpm=bpm, bars=bars, style=drum_style, swing=swing, bar_actions=v_acts)
            lane_drums[:, cursor : cursor + seg_len] += tile_to_length(d, seg_len)
            kick_env_full[cursor : cursor + min(seg_len, len(kenv))] = kenv[:seg_len]

        elif name == "hook":
            # Explosive DJ Premier Intermingled Chorus: alternating R&B vocal hits + dramatic Harp Stabs + Scratch Hook!
            lane_chops[:, cursor : cursor + seg_len] += tile_to_length(hk_a, seg_len) * 1.06
            if hk_b is not None:
                lane_intro[:, cursor : cursor + seg_len] += tile_to_length(hk_b, seg_len) * 1.04
            lane_bass[:, cursor : cursor + seg_len] += tile_to_length(hook_bass, seg_len) * 1.06

            h_acts: Dict[int, Any] = {}
            for b in range(bars):
                is_last = (b == bars - 1)
                if is_last and next_sec == "outro" and drum_fills_enabled:
                    h_acts[b] = ("large_fill", 0)
                    if scratches_enabled and large_scratch_clip is not None:
                        bar_start = cursor + b * bar_samples
                        record_stop_cues.append((bar_start, int(0.85 * beat_samples), int(0.15 * beat_samples)))
                        _add_scratch_at_bar_end(cursor + (b + 1) * bar_samples, large_scratch_clip, gain=0.94)
                elif (b + 1) % 4 == 0:
                    if drum_fills_enabled:
                        h_acts[b] = ("small_fill", small_drum_order[drum_fill_idx % 8])
                        drum_fill_idx += 1
                    if scratches_enabled and scratch_stab is not None:
                        sc, wants_stop = render_small_scratch(scratch_stab, bpm, small_scratch_order[scratch_cursor_idx % 8])
                        scratch_cursor_idx += 1
                        if wants_stop:
                            record_stop_cues.append((cursor + b * bar_samples + 2 * beat_samples, int(0.90 * beat_samples), int(0.10 * beat_samples)))
                        _add_scratch_at_bar_end(cursor + (b + 1) * bar_samples, sc, gain=0.92)
                elif (b + 1) % 2 == 0 and scratches_enabled and scratch_stab is not None:
                    sc, _ = render_small_scratch(scratch_stab, bpm, small_scratch_order[scratch_cursor_idx % 8])
                    scratch_cursor_idx += 1
                    _add_scratch_at_bar_end(cursor + (b + 1) * bar_samples, sc, gain=0.72)
            d, kenv = render_drum_loop(oneshots_dir, bpm=bpm, bars=bars, style=drum_style, swing=swing, bar_actions=h_acts)
            lane_drums[:, cursor : cursor + seg_len] += tile_to_length(d, seg_len) * 1.04
            kick_env_full[cursor : cursor + min(seg_len, len(kenv))] = kenv[:seg_len]

        elif name == "breakdown":
            # 3-bar drum rest spotlighting Harp Stabs + R&B chops + Pete Rock bass -> Signature Large Fill!
            lane_chops[:, cursor : cursor + seg_len] += butter_filter(tile_to_length(bd_a, seg_len), "lowpass", 1500.0, order=2) * 0.80
            if bd_b is not None:
                lane_intro[:, cursor : cursor + seg_len] += tile_to_length(bd_b, seg_len) * 1.04
            lane_bass[:, cursor : cursor + seg_len] += tile_to_length(verse_bass, seg_len) * 1.04
            bd_acts: Dict[int, Any] = {b: ("rest_full", 0) for b in range(bars)}
            if drum_fills_enabled and bars >= 1:
                bd_acts[bars - 1] = ("large_fill", 0)
            d, kenv = render_drum_loop(oneshots_dir, bpm=bpm, bars=bars, style=drum_style, swing=swing, bar_actions=bd_acts)
            lane_drums[:, cursor : cursor + seg_len] += tile_to_length(d, seg_len)
            kick_env_full[cursor : cursor + min(seg_len, len(kenv))] = kenv[:seg_len]
            if scratches_enabled and large_scratch_clip is not None:
                bar_start = cursor + (bars - 1) * bar_samples
                record_stop_cues.append((bar_start, int(0.85 * beat_samples), int(0.15 * beat_samples)))
                _add_scratch_at_bar_end(cursor + seg_len, large_scratch_clip, gain=0.95)

        elif name == "outro":
            if va_b is not None:
                lane_intro[:, cursor : cursor + seg_len] += apply_fade(tile_to_length(va_b, seg_len) * 0.85, 40.0, 2400.0)
            nr_out = butter_filter(tile_to_length(va_a, seg_len), "bandpass", (260.0, 1400.0), order=3)
            lane_chops[:, cursor : cursor + seg_len] += apply_fade(nr_out * 0.48, fade_in_ms=40.0, fade_out_ms=2600.0)
            if scratches_enabled and scratch_stab is not None:
                sc_end, _ = render_small_scratch(scratch_stab, bpm, 7)
                _add_scratch_at_bar_end(cursor + bar_samples * min(2, bars), sc_end, gain=0.65)

        cursor += seg_len

    # Apply real Technics SL-1200 Quick Record Stop turntable brakes onto Sample A + Sample B + Bass!
    for st_i, stop_n, sil_n in record_stop_cues:
        apply_quick_record_stop(lane_chops, lane_bass, st_i, stop_n, sil_n)
        apply_quick_record_stop(lane_intro, np.zeros_like(lane_intro), st_i, stop_n, sil_n)

    # Glue scratches into the exact same 70s vinyl room + warmth as the samples & drums
    if scratches_enabled and float(np.max(np.abs(lane_scratches))) > 1e-5:
        rng_r = np.random.default_rng(99)
        sc_l = _short_room_tail(lane_scratches[0], rng_r, wet=0.14, decay_ms=68.0)
        sc_r = _short_room_tail(lane_scratches[1], rng_r, wet=0.14, decay_ms=68.0)
        lane_scratches = butter_filter(np.vstack([sc_l, sc_r]).astype(np.float32), "bandpass", (300.0, 5600.0), order=2)

    # Optional vocal stem placement (starts on first verse)
    has_vocals = False
    if args.vocals_audio and Path(args.vocals_audio).exists():
        vy, _ = load_audio_stereo(args.vocals_audio)
        vy = normalize_rms(butter_filter(vy, "highpass", 110.0, order=2), -13.0)
        first_verse = next((s for s in sections_timeline if s["section"] == "verse"), sections_timeline[0])
        v_start = int(round(first_verse["start_sec"] * SR))
        v_len = min(vy.shape[1], total_samples - v_start)
        if v_len > 0:
            lane_vocals[:, v_start : v_start + v_len] += apply_fade(vy[:, :v_len], 20.0, 400.0)
            has_vocals = True
            proj["provenance"]["vocals"] = f"Isolated vocal stem from {Path(args.vocals_audio).name}"

    if scratches_enabled:
        proj["provenance"]["scratches"] = (
            f"DJ Premier style beat-synced vinyl scratches ({scratch_src_label}: Baby, Quick Record Stop, "
            "Chirp, Transformer, Crab, Joe Cooley & Triplet Chirps) tucked in pocket with crossfader chop-ducking"
        )

    # Sidechain kick ducking + real DJ crossfader ducking when scratches cut in!
    duck_chops = 1.0 - 0.22 * np.clip(kick_env_full, 0.0, 1.0)
    duck_bass = 1.0 - 0.35 * np.clip(kick_env_full, 0.0, 1.0)
    if scratches_enabled:
        sc_env = _compute_smooth_env(lane_scratches, release_ms=85.0)
        crossfader_duck = 1.0 - 0.36 * sc_env  # ~ -3.8 dB dip while DJ cuts the fader!
        lane_chops *= (duck_chops * crossfader_duck)
        lane_intro *= (duck_chops * crossfader_duck)
    else:
        lane_chops *= duck_chops
        lane_intro *= duck_chops
    lane_bass *= duck_bass

    # Cohesive Golden-Era Boom-Bap Mix Balance (Harp Stabs warm-filtered & glued right beside R&B chops!)
    lane_intro *= 0.72
    lane_chops *= 0.90
    lane_bass *= 0.80
    lane_drums *= 0.94
    lane_scratches *= 0.36
    lane_vocals *= 0.95

    # Export individual bar-aligned stems
    stems_written = {}
    for lname, arr in [
        ("intro", lane_intro),
        ("chops", lane_chops),
        ("bass", lane_bass),
        ("drums", lane_drums),
    ]:
        p = stems_dir / f"{lname}.wav"
        save_wav(p, arr)
        stems_written[lname] = str(p.resolve())

    if scratches_enabled:
        sp = stems_dir / "scratches.wav"
        save_wav(sp, lane_scratches)
        stems_written["scratches"] = str(sp.resolve())

    if has_vocals:
        vp = stems_dir / "vocals.wav"
        save_wav(vp, lane_vocals)
        stems_written["vocals"] = str(vp.resolve())

    master = (
        lane_intro
        + lane_chops
        + lane_bass
        + lane_drums
        + (lane_scratches if scratches_enabled else 0.0)
        + (lane_vocals if has_vocals else 0.0)
    )
    master = soft_limit(master, ceiling_db=-1.0, drive=1.12)
    master_wav = mix_dir / "master_mix.wav"
    master_mp3 = mix_dir / "master_mix.mp3"
    save_wav(master_wav, master)
    wav_to_mp3(master_wav, master_mp3, bitrate="192k")

    arr_meta = {
        "bpm": round(bpm, 2),
        "key": pitched_key["label"],
        "total_bars": total_bars,
        "duration_sec": round(total_samples / SR, 2),
        "sections": sections_timeline,
        "intro": intro_meta,
        "stems": stems_written,
        "master_wav": str(master_wav.resolve()),
        "master_mp3": str(master_mp3.resolve()) if master_mp3.exists() else None,
        "provenance": proj["provenance"],
    }
    with open(mix_dir / "arrangement.json", "w", encoding="utf-8") as f:
        json.dump(arr_meta, f, indent=2)
    save_project(proj_dir, proj)
    print(json.dumps(arr_meta, indent=2))


# ---------------------------------------------------------------------------
# Stage 6: Build "The Desk" Interactive Lane-by-Lane Producer Console
# ---------------------------------------------------------------------------

def cmd_build_desk(args: argparse.Namespace) -> None:
    proj_dir = Path(args.project)
    proj = load_project(proj_dir)
    arr_path = proj_dir / "mix" / "arrangement.json"
    if not arr_path.exists():
        raise FileNotFoundError("Run arrange first so mix/arrangement.json and stems/ exist.")
    with open(arr_path, "r", encoding="utf-8") as f:
        arr = json.load(f)

    lane_order = ["intro", "chops", "bass", "drums", "scratches", "vocals"]
    lane_colors = {
        "intro": "#60a5fa",
        "chops": "#f59e0b",
        "bass": "#a855f7",
        "drums": "#ef4444",
        "scratches": "#ec4899",
        "vocals": "#10b981",
    }
    lane_titles = {
        "intro": "Sample B (Harp Stabs)",
        "chops": "Sample A (R&B Chops)",
        "bass": "Filtered Bass",
        "drums": "Signature Drums",
        "scratches": "DJ Scratches",
        "vocals": "Vocals / MC",
    }

    lanes_data = []
    for lname in lane_order:
        if lname not in arr["stems"]:
            continue
        wav_p = Path(arr["stems"][lname])
        if not wav_p.exists():
            continue
        y, _ = load_audio_stereo(wav_p)
        if float(np.max(np.abs(y))) < 1e-5:
            continue
        mp3_p = wav_p.with_suffix(".desk.mp3")
        br = "64k" if lname in ("intro", "scratches") else "96k"
        wav_to_mp3(wav_p, mp3_p, bitrate=br)
        b64 = base64.b64encode(mp3_p.read_bytes()).decode("ascii")
        m = np.mean(np.abs(y), axis=0)
        bins = 140
        chunk = max(1, len(m) // bins)
        peaks = [round(float(np.max(m[i * chunk : (i + 1) * chunk])), 3) for i in range(bins)]
        max_p = max(peaks) if peaks and max(peaks) > 0 else 1.0
        peaks = [round(p / max_p, 3) for p in peaks]

        lanes_data.append({
            "id": lname,
            "title": lane_titles.get(lname, lname.title()),
            "color": lane_colors.get(lname, "#94a3b8"),
            "source": arr.get("provenance", {}).get(lname, ""),
            "b64": b64,
            "peaks": peaks,
        })

    master_b64 = ""
    master_wav = Path(arr["master_wav"])
    if master_wav.exists():
        m_mp3 = master_wav.with_suffix(".desk.mp3")
        wav_to_mp3(master_wav, m_mp3, bitrate="112k")
        master_b64 = base64.b64encode(m_mp3.read_bytes()).decode("ascii")

    payload = {
        "slug": proj["slug"],
        "label": proj.get("label", proj["slug"]),
        "bpm": arr["bpm"],
        "key": arr["key"],
        "duration_sec": arr["duration_sec"],
        "sections": arr["sections"],
        "lanes": lanes_data,
        "master_b64": master_b64,
    }

    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>THE DESK — {proj['slug']}</title>
<style>
  :root {{
    --bg: #0c0e12; --panel: #151922; --border: #262c3a; --text: #e6ebf5; --muted: #8b95ab;
    --accent: #f59e0b; --green: #10b981; --red: #ef4444;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; background: var(--bg); color: var(--text); padding: 16px; }}
  .wrap {{ max-width: 1020px; margin: 0 auto; }}
  .header {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; border-bottom: 1px solid var(--border); padding-bottom: 12px; margin-bottom: 14px; }}
  .title {{ font-size: 18px; font-weight: 700; letter-spacing: 0.04em; }}
  .meta {{ color: var(--muted); font-size: 12px; margin-top: 3px; }}
  .transport {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
  button {{ background: #1e2432; color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 7px 12px; cursor: pointer; font-family: inherit; font-size: 12px; }}
  button:hover {{ border-color: #4b556b; }}
  button.primary {{ background: var(--accent); color: #111; border-color: var(--accent); font-weight: 700; }}
  button.active-m {{ background: var(--red); color: #fff; border-color: var(--red); }}
  button.active-s {{ background: var(--green); color: #071b12; border-color: var(--green); font-weight: 700; }}
  .timeline {{ background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; margin-bottom: 12px; }}
  .sections {{ display: flex; gap: 4px; margin-bottom: 8px; }}
  .sec-pill {{ font-size: 11px; padding: 4px 6px; border-radius: 4px; background: #1e2534; color: #cbd5e1; text-align: center; cursor: pointer; border: 1px solid transparent; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
  .sec-pill:hover {{ border-color: var(--accent); }}
  .scrubber {{ position: relative; height: 18px; background: #0c0e12; border-radius: 4px; cursor: pointer; overflow: hidden; border: 1px solid var(--border); }}
  .scrub-fill {{ height: 100%; width: 0%; background: rgba(245, 158, 11, 0.35); border-right: 2px solid var(--accent); }}
  .time-readout {{ font-size: 12px; color: var(--accent); min-width: 92px; text-align: right; }}
  .lane {{ background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; margin-bottom: 8px; display: grid; grid-template-columns: 220px 1fr 110px; gap: 12px; align-items: center; }}
  .lane-title {{ font-weight: 700; font-size: 13px; display: flex; align-items: center; gap: 8px; }}
  .dot {{ width: 9px; height: 9px; border-radius: 50%; display: inline-block; }}
  .lane-src {{ font-size: 11px; color: var(--muted); margin-top: 4px; line-height: 1.3; }}
  .wave {{ display: flex; align-items: flex-end; gap: 2px; height: 42px; cursor: pointer; position: relative; padding: 2px 0; }}
  .bar {{ flex: 1; min-height: 2px; border-radius: 2px; opacity: 0.78; }}
  .playhead {{ position: absolute; top: 0; bottom: 0; width: 2px; background: #fff; pointer-events: none; left: 0%; }}
  .controls {{ display: flex; flex-direction: column; gap: 6px; align-items: flex-end; }}
  .ms-row {{ display: flex; gap: 5px; }}
  .vol {{ width: 100px; accent-color: var(--accent); }}
  .notes-box {{ background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 12px; margin-top: 14px; }}
  .notes-row {{ display: flex; gap: 8px; margin-top: 8px; flex-wrap: wrap; }}
  select, input[type=text] {{ background: #0c0e12; color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 7px 10px; font-family: inherit; font-size: 12px; }}
  input[type=text] {{ flex: 1; min-width: 220px; }}
  .note-list {{ margin-top: 10px; display: flex; flex-direction: column; gap: 6px; }}
  .note-item {{ background: #0c0e12; border: 1px solid var(--border); border-radius: 6px; padding: 7px 10px; font-size: 12px; display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
  .badge {{ color: var(--accent); font-weight: 700; }}
  @media (max-width: 720px) {{ .lane {{ grid-template-columns: 1fr; }} .controls {{ align-items: flex-start; }} }}
</style>
</head>
<body>
<div class="wrap">
  <div class="header">
    <div>
      <div class="title">THE DESK — <span id="projTitle"></span></div>
      <div class="meta" id="projMeta"></div>
    </div>
    <div class="transport">
      <button id="playBtn" class="primary">Play</button>
      <button id="stopBtn">Stop</button>
      <span class="time-readout" id="timeReadout">0:00 / 0:00</span>
    </div>
  </div>

  <div class="timeline">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px;flex-wrap:wrap;">
      <span id="statusMsg" style="font-size:12px;color:#10b981;">Ready — click Play to audition all stems (or solo/mute lanes below)</span>
      <audio id="quickMaster" controls style="height:28px;max-width:300px;"></audio>
    </div>
    <div class="sections" id="sectionsBar"></div>
    <div class="scrubber" id="scrubber"><div class="scrub-fill" id="scrubFill"></div></div>
  </div>

  <div id="lanesContainer"></div>

  <div class="notes-box">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
      <strong style="font-size:13px;">Producer Notes (pause where something bothers you, log a note, send back to bot)</strong>
      <button id="copyNotesBtn">Copy Notes for Bot</button>
    </div>
    <div class="notes-row">
      <select id="noteLane"></select>
      <input type="text" id="noteInput" placeholder="e.g. Make the piano intro louder, or chop pad 5 twice on the hook..." />
      <button id="addNoteBtn">Add Note @ Playhead</button>
    </div>
    <div class="note-list" id="noteList"></div>
  </div>
</div>

<script>
const DATA = {json.dumps(payload)};

const fmt = s => {{
  const m = Math.floor(s / 60), sec = Math.floor(s % 60);
  return `${{m}}:${{String(sec).padStart(2, '0')}}`;
}};

document.getElementById('projTitle').textContent = DATA.label;
document.getElementById('projMeta').textContent = `${{DATA.bpm}} BPM · Key: ${{DATA.key}} · ${{DATA.lanes.length}} stems · ${{fmt(DATA.duration_sec)}}`;

const AudioCtx = window.AudioContext || window.webkitAudioContext;
let ctx = null, buffers = {{}}, gains = {{}}, sources = {{}};
let isPlaying = false, startWall = 0, offsetSec = 0, rafId = null;
const state = {{}};
const notes = [];
const statusEl = document.getElementById('statusMsg');

if (DATA.master_b64) {{
  document.getElementById('quickMaster').src = 'data:audio/mpeg;base64,' + DATA.master_b64;
}} else {{
  document.getElementById('quickMaster').style.display = 'none';
}}

DATA.lanes.forEach(l => {{
  state[l.id] = {{ muted: false, solo: false, vol: 1.0 }};
}});

function b64ToArrayBuffer(b64) {{
  const bin = atob(b64);
  const len = bin.length;
  const bytes = new Uint8Array(len);
  for (let i = 0; i < len; i++) bytes[i] = bin.charCodeAt(i);
  return bytes.buffer;
}}

function decodeBuf(audioCtx, ab) {{
  return new Promise((resolve, reject) => {{
    const p = audioCtx.decodeAudioData(ab, resolve, reject);
    if (p && typeof p.then === 'function') p.then(resolve, reject);
  }});
}}

async function ensureAudio() {{
  try {{
    if (!ctx) ctx = new AudioCtx();
    if (ctx.state === 'suspended') await ctx.resume();
    if (Object.keys(buffers).length === DATA.lanes.length) return true;
    statusEl.style.color = '#f59e0b';
    for (let i = 0; i < DATA.lanes.length; i++) {{
      const l = DATA.lanes[i];
      if (buffers[l.id]) continue;
      statusEl.textContent = `Decoding stem ${{i + 1}}/${{DATA.lanes.length}} (${{l.title}})...`;
      const ab = b64ToArrayBuffer(l.b64);
      buffers[l.id] = await decodeBuf(ctx, ab);
    }}
    statusEl.style.color = '#10b981';
    statusEl.textContent = `Loaded ${{DATA.lanes.length}} stems — synced multi-lane playback ready`;
    return true;
  }} catch (err) {{
    statusEl.style.color = '#ef4444';
    statusEl.textContent = 'Stem audio error: ' + (err && err.message ? err.message : String(err)) + ' (use Quick Master player on the right)';
    return false;
  }}
}}

function applyMix() {{
  const anySolo = Object.values(state).some(s => s.solo);
  for (const l of DATA.lanes) {{
    const g = gains[l.id];
    if (!g) continue;
    const st = state[l.id];
    const audible = anySolo ? st.solo : !st.muted;
    g.gain.setTargetAtTime(audible ? st.vol : 0.0, ctx.currentTime, 0.015);
  }}
}}

function stopSources() {{
  Object.values(sources).forEach(src => {{ try {{ src.stop(); }} catch {{}} }});
  sources = {{}};
  if (rafId) cancelAnimationFrame(rafId);
  rafId = null;
}}

function currentPos() {{
  if (!isPlaying) return offsetSec;
  return Math.min(DATA.duration_sec, offsetSec + (ctx.currentTime - startWall));
}}

function updateUI() {{
  const pos = currentPos();
  const pct = Math.min(100, (pos / Math.max(0.01, DATA.duration_sec)) * 100);
  document.getElementById('scrubFill').style.width = pct + '%';
  document.getElementById('timeReadout').textContent = `${{fmt(pos)}} / ${{fmt(DATA.duration_sec)}}`;
  document.querySelectorAll('.playhead').forEach(el => el.style.left = pct + '%');
  if (isPlaying && pos >= DATA.duration_sec - 0.02) {{
    isPlaying = false; offsetSec = 0; stopSources();
    document.getElementById('playBtn').textContent = 'Play';
    updateUI(); return;
  }}
  if (isPlaying) rafId = requestAnimationFrame(updateUI);
}}

async function playFrom(sec) {{
  const ok = await ensureAudio();
  if (!ok) return;
  stopSources();
  offsetSec = Math.max(0, Math.min(sec, DATA.duration_sec - 0.05));
  startWall = ctx.currentTime;
  for (const l of DATA.lanes) {{
    const src = ctx.createBufferSource();
    src.buffer = buffers[l.id];
    const g = ctx.createGain();
    src.connect(g); g.connect(ctx.destination);
    gains[l.id] = g; sources[l.id] = src;
    src.start(0, offsetSec);
  }}
  isPlaying = true;
  applyMix();
  document.getElementById('playBtn').textContent = 'Pause';
  updateUI();
}}

document.getElementById('playBtn').onclick = async () => {{
  if (isPlaying) {{
    offsetSec = currentPos();
    isPlaying = false;
    stopSources();
    document.getElementById('playBtn').textContent = 'Play';
    updateUI();
  }} else {{
    await playFrom(offsetSec);
  }}
}};

document.getElementById('stopBtn').onclick = () => {{
  isPlaying = false; offsetSec = 0; stopSources();
  document.getElementById('playBtn').textContent = 'Play';
  updateUI();
}};

// Sections bar
const secBar = document.getElementById('sectionsBar');
DATA.sections.forEach(s => {{
  const d = document.createElement('div');
  d.className = 'sec-pill';
  d.style.flex = s.bars;
  d.textContent = `${{s.section.toUpperCase()}} (${{s.bars}}b)`;
  d.onclick = () => playFrom(s.start_sec);
  secBar.appendChild(d);
}});

document.getElementById('scrubber').onclick = e => {{
  const r = e.currentTarget.getBoundingClientRect();
  const sec = ((e.clientX - r.left) / r.width) * DATA.duration_sec;
  if (isPlaying) playFrom(sec); else {{ offsetSec = sec; updateUI(); }}
}};

// Lanes UI
const lanesEl = document.getElementById('lanesContainer');
const laneSel = document.getElementById('noteLane');
const optAll = document.createElement('option'); optAll.value = 'overall'; optAll.textContent = 'Overall Mix'; laneSel.appendChild(optAll);

DATA.lanes.forEach(l => {{
  const opt = document.createElement('option'); opt.value = l.id; opt.textContent = l.title; laneSel.appendChild(opt);
  const row = document.createElement('div');
  row.className = 'lane';
  const barsHtml = l.peaks.map(p => `<div class="bar" style="height:${{Math.max(6, Math.round(p*100))}}%;background:${{l.color}}"></div>`).join('');
  row.innerHTML = `
    <div>
      <div class="lane-title"><span class="dot" style="background:${{l.color}}"></span>${{l.title}}</div>
      <div class="lane-src">${{l.source || ''}}</div>
    </div>
    <div class="wave" data-lane="${{l.id}}">${{barsHtml}}<div class="playhead"></div></div>
    <div class="controls">
      <div class="ms-row">
        <button class="btn-m">M</button>
        <button class="btn-s">S</button>
      </div>
      <input type="range" class="vol" min="0" max="1.4" step="0.02" value="1" />
    </div>
  `;
  row.querySelector('.wave').onclick = e => {{
    const r = e.currentTarget.getBoundingClientRect();
    const sec = ((e.clientX - r.left) / r.width) * DATA.duration_sec;
    if (isPlaying) playFrom(sec); else {{ offsetSec = sec; updateUI(); }}
  }};
  const bm = row.querySelector('.btn-m'), bs = row.querySelector('.btn-s'), vr = row.querySelector('.vol');
  bm.onclick = () => {{ state[l.id].muted = !state[l.id].muted; bm.classList.toggle('active-m', state[l.id].muted); applyMix(); }};
  bs.onclick = () => {{ state[l.id].solo = !state[l.id].solo; bs.classList.toggle('active-s', state[l.id].solo); applyMix(); }};
  vr.oninput = () => {{ state[l.id].vol = parseFloat(vr.value); applyMix(); }};
  lanesEl.appendChild(row);
}});

function renderNotes() {{
  const list = document.getElementById('noteList');
  list.innerHTML = notes.map((n, i) => `
    <div class="note-item">
      <span><span class="badge">@ ${{fmt(n.t)}} [${{n.lane}}]</span> ${{n.text}}</span>
      <button onclick="notes.splice(${{i}},1);renderNotes()">x</button>
    </div>
  `).join('');
}}

document.getElementById('addNoteBtn').onclick = () => {{
  const inp = document.getElementById('noteInput');
  const txt = inp.value.trim();
  if (!txt) return;
  notes.push({{ t: currentPos(), lane: laneSel.value, text: txt }});
  inp.value = '';
  renderNotes();
}};

document.getElementById('copyNotesBtn').onclick = async () => {{
  if (!notes.length) return;
  const msg = `Producer notes for ${{DATA.slug}}:\\n` + notes.map(n => `- @ ${{fmt(n.t)}} [${{n.lane}}]: ${{n.text}}`).join('\\n');
  try {{ await navigator.clipboard.writeText(msg); document.getElementById('copyNotesBtn').textContent = 'Copied!'; setTimeout(() => document.getElementById('copyNotesBtn').textContent = 'Copy Notes for Bot', 1500); }} catch {{ prompt('Copy notes:', msg); }}
}};

updateUI();
</script>
</body>
</html>
"""
    desk_path = proj_dir / "desk.html"
    desk_path.write_text(html, encoding="utf-8")
    print(json.dumps({"desk_html": str(desk_path.resolve()), "lanes": [l["id"] for l in lanes_data]}, indent=2))


# ---------------------------------------------------------------------------
# Convenience All-in-One Runner
# ---------------------------------------------------------------------------

def cmd_run_all(args: argparse.Namespace) -> None:
    cmd_chop(argparse.Namespace(
        project=args.project,
        audio=args.main_audio,
        start_sec=args.start_sec,
        bpm=args.bpm,
        bars=args.bars,
        slices=args.slices,
        pitch=args.pitch,
        pitch_mode=args.pitch_mode,
    ))
    cmd_flip(argparse.Namespace(project=args.project, verse=args.verse, hook=args.hook))
    cmd_bass(argparse.Namespace(project=args.project, cutoff=args.cutoff, drive=args.drive))
    cmd_drums(argparse.Namespace(
        project=args.project,
        drum_audio=args.drum_audio,
        perc_audio=args.perc_audio,
        kit=args.kit,
        save_kit=args.save_kit,
        style=args.style,
        swing=args.swing,
        fallback_kit=args.fallback_kit,
    ))
    cmd_arrange(argparse.Namespace(
        project=args.project,
        intro_audio=args.intro_audio,
        intro_start_sec=args.intro_start_sec,
        intro_shift=args.intro_shift,
        vocals_audio=args.vocals_audio,
        scratch_audio=getattr(args, "scratch_audio", None),
    ))
    cmd_build_desk(argparse.Namespace(project=args.project))


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Vibe Sampling Producer Engine")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list-presets")
    sub.add_parser("list-kits")

    sk_p = sub.add_parser("save-kit")
    sk_p.add_argument("--name", required=True)
    sk_p.add_argument("--drum-audio", default=None)
    sk_p.add_argument("--perc-audio", default=None)
    sk_p.add_argument("--from-project", default=None)

    np_p = sub.add_parser("new-project")
    np_p.add_argument("--slug", required=True)
    np_p.add_argument("--preset", default=None)
    np_p.add_argument("--dir", default=None)
    np_p.add_argument("--bpm", type=int, default=None)
    np_p.add_argument("--pitch", type=float, default=None)

    an_p = sub.add_parser("analyze")
    an_p.add_argument("--audio", required=True)
    an_p.add_argument("--bars", type=int, default=2)

    ch_p = sub.add_parser("chop")
    ch_p.add_argument("--project", required=True)
    ch_p.add_argument("--audio", required=True)
    ch_p.add_argument("--start-sec", type=float, default=None)
    ch_p.add_argument("--bpm", type=float, default=None)
    ch_p.add_argument("--bars", type=int, default=None)
    ch_p.add_argument("--slices", type=int, default=None)
    ch_p.add_argument("--pitch", type=float, default=None)
    ch_p.add_argument("--pitch-mode", choices=["tape", "pitch_only"], default=None)

    fl_p = sub.add_parser("flip")
    fl_p.add_argument("--project", required=True)
    fl_p.add_argument("--verse", default=None)
    fl_p.add_argument("--hook", default=None)

    ba_p = sub.add_parser("bass")
    ba_p.add_argument("--project", required=True)
    ba_p.add_argument("--cutoff", type=float, default=None)
    ba_p.add_argument("--drive", type=float, default=None)

    dr_p = sub.add_parser("drums")
    dr_p.add_argument("--project", required=True)
    dr_p.add_argument("--kit", default=None)
    dr_p.add_argument("--save-kit", default=None)
    dr_p.add_argument("--drum-audio", default=None)
    dr_p.add_argument("--perc-audio", default=None)
    dr_p.add_argument("--style", choices=["boom_bap", "trap", "boogaloo"], default=None)
    dr_p.add_argument("--swing", type=float, default=None)
    dr_p.add_argument("--fallback-kit", action="store_true")

    ar_p = sub.add_parser("arrange")
    ar_p.add_argument("--project", required=True)
    ar_p.add_argument("--intro-audio", default=None)
    ar_p.add_argument("--intro-start-sec", type=float, default=0.0)
    ar_p.add_argument("--intro-shift", default="auto")
    ar_p.add_argument("--vocals-audio", default=None)
    ar_p.add_argument("--scratch-audio", default=None)

    dk_p = sub.add_parser("build-desk")
    dk_p.add_argument("--project", required=True)

    ra_p = sub.add_parser("run-all")
    ra_p.add_argument("--project", required=True)
    ra_p.add_argument("--main-audio", required=True)
    ra_p.add_argument("--intro-audio", default=None)
    ra_p.add_argument("--intro-start-sec", type=float, default=0.0)
    ra_p.add_argument("--intro-shift", default="auto")
    ra_p.add_argument("--drum-audio", default=None)
    ra_p.add_argument("--perc-audio", default=None)
    ra_p.add_argument("--kit", default=None)
    ra_p.add_argument("--save-kit", default=None)
    ra_p.add_argument("--vocals-audio", default=None)
    ra_p.add_argument("--scratch-audio", default=None)
    ra_p.add_argument("--start-sec", type=float, default=None)
    ra_p.add_argument("--bpm", type=float, default=None)
    ra_p.add_argument("--bars", type=int, default=None)
    ra_p.add_argument("--slices", type=int, default=None)
    ra_p.add_argument("--pitch", type=float, default=None)
    ra_p.add_argument("--pitch-mode", choices=["tape", "pitch_only"], default=None)
    ra_p.add_argument("--verse", default=None)
    ra_p.add_argument("--hook", default=None)
    ra_p.add_argument("--cutoff", type=float, default=None)
    ra_p.add_argument("--drive", type=float, default=None)
    ra_p.add_argument("--style", choices=["boom_bap", "trap", "boogaloo"], default=None)
    ra_p.add_argument("--swing", type=float, default=None)
    ra_p.add_argument("--fallback-kit", action="store_true")

    return p


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if args.cmd == "list-presets":
        doc = load_presets()
        out = {k: {"label": v["label"], "bpm": v["bpm"], "description": v["description"]} for k, v in doc["presets"].items()}
        print(json.dumps(out, indent=2))
    elif args.cmd == "list-kits":
        cmd_list_kits()
    elif args.cmd == "save-kit":
        cmd_save_kit(args)
    elif args.cmd == "new-project":
        cmd_new_project(args)
    elif args.cmd == "analyze":
        print(json.dumps(analyze_audio(args.audio, window_bars=args.bars), indent=2))
    elif args.cmd == "chop":
        cmd_chop(args)
    elif args.cmd == "flip":
        cmd_flip(args)
    elif args.cmd == "bass":
        cmd_bass(args)
    elif args.cmd == "drums":
        cmd_drums(args)
    elif args.cmd == "arrange":
        cmd_arrange(args)
    elif args.cmd == "build-desk":
        cmd_build_desk(args)
    elif args.cmd == "run-all":
        cmd_run_all(args)


if __name__ == "__main__":
    main()
