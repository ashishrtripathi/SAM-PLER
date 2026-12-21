#!/usr/bin/env python3
"""
SAM-PLER v2.0 — Interactive 16-Pad MPC Vibe Studio HTML Builder
Full browser Web Audio parity with the native JUCE 8 VST3 v2.0 plugin:
  - 4 Drag-and-Drop Loaders:
      1) Sample A (Main Song -> 16 chops, Start sec & Pitch st)
      2) Sample B (Stab Song -> 8 onset-extracted warm-filtered stabs)
      3) Drum Track (client-side onset + spectral auto-splitter -> Kick/Snare/Hat/Clap)
      4) DJ Scratch Vocal (auto-trims to 12:00 cue; built-in "Fshh-Ahhh" battle vocal included)
  - 4 Pad Banks: Drums+Bass+DJ (unified 16-pad groove page), A+B Mix, All A (16), Stabs+DJ
  - Strictly Separate Sequencers:
      * Sequencer 1: Sample A+B Chop Grid (2 bars = 16 eighth notes across Verse A/B, Hook, Breakdown)
      * Sequencer 2: Separate Drum, Bass & DJ FX Sequencer (1 bar = 16 sixteenth notes)
  - Transport Playback Mode Toggle: Full Arrangement vs. Sample Only (live switchable without altering saved mutes)
  - Channel Mute Mixer Strip: M SAMPLES, M BASS, M DRUMS, M DJ FX
  - Automatic Rotating 8-Pattern Boom-Bap Drum Fills + Drum Rests toggle
  - Live Quantized Pad Recording, Offline 2-Bar WAV Loop Export, & 1-Click Bot Settings Export
  - Zero external CDN dependencies (runs identically as a published website or offline file://)
"""

from __future__ import annotations

import argparse
import base64
import json
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List


def _wav_to_b64_mp3(wav_path: Path, bitrate: str = "96k") -> str:
    if not wav_path.exists():
        return ""
    mp3_p = wav_path.with_suffix(".mpc.mp3")
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(wav_path),
                "-codec:a",
                "libmp3lame",
                "-b:a",
                bitrate,
                str(mp3_p),
            ],
            check=True,
        )
        data = mp3_p.read_bytes()
        try:
            mp3_p.unlink()
        except Exception:
            pass
        return base64.b64encode(data).decode("ascii")
    return base64.b64encode(wav_path.read_bytes()).decode("ascii")


def _load_drums_b64(oneshots_dir: Path) -> Dict[str, str]:
    drums_b64: Dict[str, str] = {}
    for hit in ["kick", "snare", "hihat", "clap", "tom_hi", "tom_mid", "tom_low"]:
        p = oneshots_dir / f"{hit}.wav"
        if p.exists():
            drums_b64[hit] = _wav_to_b64_mp3(p, bitrate="96k")
    return drums_b64


def _render_html(payload: dict) -> str:
    payload_json = json.dumps(payload)
    title_slug = payload.get("slug", "SAM-PLER")

    template = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>SAM-PLER v2.0 — 16-Pad MPC Vibe Studio (__TITLE__)</title>
<style>
  :root {
    --bg: #0c0e13; --chassis: #171b24; --panel: #11141c; --border: #2a3244;
    --text: #eef2ff; --muted: #8b96ad; --amber: #f59e0b; --cyan: #38bdf8;
    --red: #ef4444; --green: #10b981; --purple: #a855f7; --pink: #ec4899;
  }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--text); font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; padding: 12px; }
  .studio { max-width: 1260px; margin: 0 auto; background: var(--chassis); border: 2px solid var(--border); border-radius: 14px; padding: 14px; box-shadow: 0 22px 54px rgba(0,0,0,0.6); }

  /* TOPBAR */
  .topbar { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; border-bottom: 1px solid var(--border); padding-bottom: 11px; margin-bottom: 12px; }
  .brand { font-size: 17px; font-weight: 800; letter-spacing: 0.08em; color: var(--amber); }
  .subbrand { font-size: 11px; color: var(--muted); margin-top: 2px; }
  .lcd { background: #081812; border: 2px solid #1b3f33; border-radius: 6px; padding: 7px 12px; color: #34d399; font-size: 12px; min-width: 300px; flex: 1; max-width: 460px; box-shadow: inset 0 0 14px rgba(16,185,129,0.22); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .transport { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }

  button { background: #232938; color: var(--text); border: 1px solid #394258; border-radius: 6px; padding: 6px 10px; cursor: pointer; font-family: inherit; font-size: 11px; font-weight: 700; transition: 0.09s; }
  button:hover { border-color: #64748b; background: #2c3549; }
  button.play { background: var(--green); color: #042014; border-color: var(--green); }
  button.rec { background: #3b181b; color: #fca5a5; border-color: var(--red); }
  button.rec.recording { background: var(--red); color: #fff; animation: pulse 0.7s infinite; }
  button.accent { background: var(--amber); color: #161002; border-color: var(--amber); }
  button.active { background: var(--cyan); color: #041924; border-color: var(--cyan); }
  button.mute-btn { background: #1c2230; border-color: #364159; color: #cbd5e1; padding: 5px 9px; }
  button.mute-btn.muted { background: #991b1b; border-color: var(--red); color: #fff; box-shadow: 0 0 10px rgba(239,68,68,0.45); }
  @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.55; } }

  /* PLAYBACK MODE SEGMENTED CONTROL */
  .mode-seg { display: inline-flex; background: #0d1017; border: 1px solid #394258; border-radius: 7px; padding: 2px; gap: 2px; }
  .mode-btn { background: transparent; border: 1px solid transparent; color: var(--muted); padding: 4px 9px; border-radius: 5px; font-size: 11px; font-weight: 800; }
  .mode-btn:hover { color: var(--text); background: #1d2433; border-color: transparent; }
  .mode-btn.active-full { background: var(--cyan); color: #041924; border-color: var(--cyan); box-shadow: 0 0 10px rgba(56,189,248,0.35); }
  .mode-btn.active-sample { background: var(--amber); color: #161002; border-color: var(--amber); box-shadow: 0 0 10px rgba(245,158,11,0.4); }

  /* SEPARATE SEQUENCER VISUAL STYLING */
  .seq-card-samples { border-left: 4px solid var(--amber); }
  .seq-card-groove { border-left: 4px solid var(--green); transition: opacity 0.14s, border-color 0.14s; }
  .seq-card-groove.seq-bypassed { border-left-color: #475569; }
  .seq-card-groove.seq-bypassed .drum-seq-wrap { opacity: 0.42; }
  .seq-badge { display: inline-flex; align-items: center; padding: 2px 7px; border-radius: 999px; font-size: 9.5px; font-weight: 800; letter-spacing: 0.05em; text-transform: uppercase; }
  .seq-badge.sample-badge { background: rgba(245,158,11,0.16); color: var(--amber); border: 1px solid rgba(245,158,11,0.5); }
  .seq-badge.groove-badge { background: rgba(16,185,129,0.16); color: var(--green); border: 1px solid rgba(16,185,129,0.5); }
  .seq-badge.bypassed-badge { background: rgba(245,158,11,0.2); color: #fcd34d; border: 1px solid var(--amber); }
  .route-bar { display: flex; justify-content: space-between; align-items: center; gap: 6px; font-size: 10px; font-weight: 800; padding: 5px 8px; border-radius: 6px; margin-bottom: 8px; background: #0d1017; border: 1px solid var(--border); }
  .route-bar.route-seq1 { border-color: rgba(245,158,11,0.55); color: var(--amber); }
  .route-bar.route-seq2 { border-color: rgba(16,185,129,0.55); color: var(--green); }
  .route-bar.route-split { border-color: rgba(168,85,247,0.55); color: #d8b4fe; }

  /* MUTE STRIP */
  .mixer-strip { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; background: #0d1017; border: 1px solid var(--border); border-radius: 8px; padding: 8px 12px; margin-bottom: 12px; }
  .mixer-label { font-size: 11px; font-weight: 800; color: var(--muted); letter-spacing: 0.06em; margin-right: 4px; }
  .mixer-sep { width: 1px; height: 20px; background: var(--border); margin: 0 4px; }
  .chk-pill { display: inline-flex; align-items: center; gap: 5px; font-size: 11px; color: var(--text); background: #191f2c; border: 1px solid #303a50; border-radius: 6px; padding: 4px 8px; cursor: pointer; user-select: none; }
  .chk-pill input { accent-color: var(--amber); cursor: pointer; }

  /* MAIN LAYOUT */
  .main-grid { display: grid; grid-template-columns: 410px 1fr; gap: 14px; align-items: start; }
  @media (max-width: 960px) { .main-grid { grid-template-columns: 1fr; } }

  .card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 11px; margin-bottom: 12px; }
  .card-h { font-size: 11px; font-weight: 800; color: var(--muted); text-transform: uppercase; letter-spacing: 0.06em; margin-bottom: 9px; display: flex; justify-content: space-between; align-items: center; gap: 6px; flex-wrap: wrap; }

  /* 16-PAD MPC MATRIX */
  .pads-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; }
  .pad {
    aspect-ratio: 1 / 1; background: linear-gradient(145deg, #272d3d, #1b1f2b);
    border: 2px solid #3c455c; border-radius: 8px; padding: 7px;
    display: flex; flex-direction: column; justify-content: space-between;
    cursor: pointer; user-select: none; position: relative; transition: transform 0.05s, box-shadow 0.08s;
  }
  .pad:hover { border-color: #64748b; }
  .pad.type-a { border-color: rgba(245, 158, 11, 0.58); }
  .pad.type-b { border-color: rgba(56, 189, 248, 0.58); }
  .pad.type-d { border-color: rgba(239, 68, 68, 0.58); }
  .pad.type-bs { border-color: rgba(16, 185, 129, 0.72); background: linear-gradient(145deg, #163329, #10211c); }
  .pad.type-fx { border-color: rgba(168, 85, 247, 0.72); background: linear-gradient(145deg, #2d2140, #1b1627); }
  .pad.selected { box-shadow: 0 0 0 2px #fff inset; }
  .pad.hit { transform: scale(0.94); }
  .pad.type-a.hit { background: var(--amber); color: #111; box-shadow: 0 0 18px rgba(245,158,11,0.8); }
  .pad.type-b.hit { background: var(--cyan); color: #051621; box-shadow: 0 0 18px rgba(56,189,248,0.8); }
  .pad.type-d.hit { background: var(--red); color: #fff; box-shadow: 0 0 18px rgba(239,68,68,0.8); }
  .pad.type-bs.hit { background: var(--green); color: #041d13; box-shadow: 0 0 18px rgba(16,185,129,0.85); }
  .pad.type-fx.hit { background: var(--purple); color: #fff; box-shadow: 0 0 20px rgba(168,85,247,0.85); }
  .pad-top { display: flex; justify-content: space-between; font-size: 9px; opacity: 0.78; }
  .pad-id { font-size: 14px; font-weight: 800; text-align: center; }
  .pad-sub { font-size: 9px; text-align: center; opacity: 0.85; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

  /* 4 DROP ZONES */
  .drops { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  @media (max-width: 640px) { .drops { grid-template-columns: 1fr; } }
  .dropzone {
    border: 2px dashed #3a445d; border-radius: 8px; padding: 8px; text-align: center;
    background: #0d1017; cursor: pointer; transition: 0.14s;
  }
  .dropzone.drag { border-color: var(--amber); background: rgba(245,158,11,0.09); }
  .drop-title { font-size: 11px; font-weight: 800; margin-bottom: 3px; }
  .drop-file { font-size: 10px; color: var(--green); margin-bottom: 5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .mini-row { display: flex; gap: 5px; justify-content: center; flex-wrap: wrap; align-items: center; font-size: 10px; color: var(--muted); }
  input[type=number] { width: 52px; background: #181d28; color: var(--text); border: 1px solid var(--border); border-radius: 4px; padding: 2px 4px; font-family: inherit; font-size: 11px; }

  /* SLIDERS */
  .sliders { display: grid; grid-template-columns: repeat(auto-fit, minmax(112px, 1fr)); gap: 7px; }
  .knob { background: #0d1017; border: 1px solid var(--border); border-radius: 6px; padding: 7px; font-size: 10px; }
  .knob label { display: flex; justify-content: space-between; color: var(--muted); margin-bottom: 3px; }
  .knob span { color: var(--cyan); font-weight: 700; }
  .knob input[type=range] { width: 100%; accent-color: var(--cyan); }

  /* 16-STEP SAMPLE GRID */
  .sec-tabs { display: flex; gap: 5px; flex-wrap: wrap; margin-bottom: 8px; }
  .seq-grid { display: grid; grid-template-columns: repeat(8, 1fr); gap: 5px; }
  @media (max-width: 640px) { .seq-grid { grid-template-columns: repeat(4, 1fr); } }
  .step {
    background: #181d28; border: 2px solid #2b3347; border-radius: 6px; padding: 6px 3px;
    text-align: center; cursor: pointer; user-select: none;
  }
  .step.bar-start { border-top: 3px solid var(--amber); }
  .step.type-a { background: rgba(245, 158, 11, 0.16); border-color: rgba(245, 158, 11, 0.65); }
  .step.type-b { background: rgba(56, 189, 248, 0.18); border-color: rgba(56, 189, 248, 0.72); }
  .step.rest { opacity: 0.45; }
  .step.playing { box-shadow: 0 0 0 2px #fff, 0 0 12px rgba(255,255,255,0.45); transform: translateY(-1px); }
  .step-num { font-size: 9px; color: var(--muted); }
  .step-tok { font-size: 13px; font-weight: 800; margin-top: 1px; }

  /* SEPARATE 16-STEP DRUM + DJ FX SEQUENCER */
  .drum-seq-wrap { overflow-x: auto; }
  .drum-row { display: grid; grid-template-columns: 62px repeat(16, minmax(26px, 1fr)); gap: 4px; align-items: center; margin-bottom: 4px; }
  .drum-lbl { font-size: 10px; font-weight: 800; color: var(--muted); letter-spacing: 0.04em; }
  .drum-lbl.bs-lbl { color: var(--green); }
  .drum-lbl.fx-lbl { color: var(--purple); }
  .dstep {
    height: 26px; background: #161b25; border: 1px solid #2b3347; border-radius: 4px;
    cursor: pointer; user-select: none; display: flex; align-items: center; justify-content: center;
    font-size: 9px; font-weight: 800; color: var(--muted); transition: 0.06s;
  }
  .dstep.beat-mark { border-left: 2px solid #475569; }
  .dstep.on-kick { background: #ef4444; border-color: #f87171; color: #fff; }
  .dstep.on-snare { background: #f59e0b; border-color: #fbbf24; color: #111; }
  .dstep.on-hihat { background: #38bdf8; border-color: #7dd3fc; color: #051621; }
  .dstep.on-clap { background: #ec4899; border-color: #f472b6; color: #fff; }
  .dstep.on-bass { background: #10b981; border-color: #34d399; color: #041d13; }
  .dstep.on-fx { background: #a855f7; border-color: #c084fc; color: #fff; }
  .dstep.playing { box-shadow: 0 0 0 2px #fff; transform: scale(1.06); }
  .dstep-hdr { text-align: center; font-size: 9px; color: var(--muted); }

  .export-bar { display: flex; gap: 7px; flex-wrap: wrap; margin-top: 9px; }
  .hint { font-size: 10.5px; color: var(--muted); line-height: 1.45; margin-top: 7px; }
</style>
</head>
<body>
<div class="studio">
  <div class="topbar">
    <div>
      <div class="brand">SAM-PLER v2.0 · 16-PAD MPC VIBE STUDIO</div>
      <div class="subbrand">Intermingled Sample Chops · Separate Drum &amp; DJ Scratch Sequencer · Live Mutes &amp; Auto Fills</div>
    </div>
    <div class="lcd" id="lcd">READY · <span id="lcdInfo"></span></div>
    <div class="transport">
      <button id="playBtn" class="play">▶ Play Loop</button>
      <button id="recBtn" class="rec">● REC Pads</button>
      <button id="stopBtn">■ Stop</button>
      <div class="mode-seg" role="group" aria-label="Sequencing Playback Mode" title="Switch playback between Full Arrangement and Sample Only (keeps saved mute buttons intact)">
        <button id="modeFullBtn" class="mode-btn active-full" data-mode="full" aria-pressed="true">Full Arrangement</button>
        <button id="modeSampleBtn" class="mode-btn" data-mode="sample_only" aria-pressed="false">Sample Only</button>
      </div>
      <label style="font-size:11px;color:var(--muted);">BPM <input type="number" id="bpmInput" min="60" max="170" step="0.1" /></label>
    </div>
  </div>

  <!-- LIVE MIXER MUTE & AUTO-FILL STRIP -->
  <div class="mixer-strip">
    <span class="mixer-label">MUTES:</span>
    <button id="muteSamples" class="mute-btn" title="Mute Sample A + B Chops">M SAMPLES</button>
    <button id="muteBass" class="mute-btn" title="Mute Pete Rock Filtered Bass">M BASS</button>
    <button id="muteDrums" class="mute-btn" title="Mute Drum Sequencer & Fills">M DRUMS</button>
    <button id="muteDj" class="mute-btn" title="Mute DJ Turntable FX & Scratches">M DJ FX</button>
    <div class="mixer-sep"></div>
    <label class="chk-pill"><input type="checkbox" id="chkAutoFills" checked /> Auto Drum Fills (8x)</label>
    <label class="chk-pill"><input type="checkbox" id="chkRests" checked /> Drum Rests</label>
    <label class="chk-pill"><input type="checkbox" id="chkClick" /> Metronome</label>
    <span id="barBadge" style="margin-left:auto;font-size:11px;font-weight:800;color:var(--amber);">BAR 1 / 8</span>
  </div>

  <div class="main-grid">
    <!-- LEFT COLUMN: 16 PADS + STAB FILTER -->
    <div>
      <div class="card">
        <div class="card-h">
          <span>16 MPC PADS (Keys: 1-4 · Q-R · A-F · Z-V)</span>
          <div style="display:flex;gap:4px;flex-wrap:wrap;">
            <button class="bank-btn" data-bank="mix" title="Sample A+B Chops -> Sequencer 1">A+B Mix</button>
            <button class="bank-btn" data-bank="a" title="All 16 Sample A Chops -> Sequencer 1">All A</button>
            <button class="bank-btn active" data-bank="jam" title="Drums + Bass + DJ FX -> Sequencer 2">Drums+Bass+DJ</button>
            <button class="bank-btn" data-bank="dj" title="Stabs -> Seq 1, Bass/DJ -> Seq 2">Stabs+DJ</button>
          </div>
        </div>
        <div class="route-bar route-seq2" id="padRouteBadge"></div>
        <div class="pads-grid" id="padsGrid"></div>
        <div class="hint" id="padBankHint"></div>
      </div>

      <div class="card">
        <div class="card-h">
          <span>Sample B Stab Filter &amp; Warm Mixing (Live DSP)</span>
          <button id="resetFilterBtn">Reset Warm</button>
        </div>
        <div class="sliders">
          <div class="knob"><label>Stab HPF <span id="valHpf">320 Hz</span></label><input id="sldHpf" type="range" min="100" max="800" step="10" value="320" /></div>
          <div class="knob"><label>Stab LPF <span id="valLpf">3800 Hz</span></label><input id="sldLpf" type="range" min="1200" max="9000" step="100" value="3800" /></div>
          <div class="knob"><label>Stab Vol <span id="valVol">82%</span></label><input id="sldVol" type="range" min="0" max="140" step="2" value="82" /></div>
          <div class="knob"><label>Room Glue <span id="valRoom">26%</span></label><input id="sldRoom" type="range" min="0" max="60" step="2" value="26" /></div>
          <div class="knob"><label>A Choke <span id="valChoke">65%</span></label><input id="sldChoke" type="range" min="0" max="95" step="5" value="65" /></div>
          <div class="knob"><label>DJ Level <span id="valDj">92%</span></label><input id="sldDj" type="range" min="0" max="140" step="2" value="92" /></div>
        </div>
      </div>
    </div>

    <!-- RIGHT COLUMN: 4 DROP ZONES + SAMPLE CHOP GRID + SEPARATE DRUM & DJ SEQUENCER -->
    <div>
      <div class="card">
        <div class="card-h">
          <span>4 Audio Loaders (Drag &amp; Drop Any MP3 / WAV)</span>
          <button id="autoFlipBtn" class="accent">⚡ Auto-Flip Arrangement</button>
        </div>
        <div class="drops">
          <div class="dropzone" id="dropA">
            <div class="drop-title" style="color:var(--amber);">1. SAMPLE A — Main Song (16 Chops)</div>
            <div class="drop-file" id="fileALabel"></div>
            <input type="file" id="fileAInput" accept="audio/*" style="display:none;" />
            <div class="mini-row">
              Start(s)<input type="number" id="startA" value="0" step="0.5" min="0" />
              Pitch(st)<input type="number" id="pitchA" value="3" step="1" min="-6" max="6" />
              <button id="browseABtn">Load Song A</button>
            </div>
          </div>
          <div class="dropzone" id="dropB">
            <div class="drop-title" style="color:var(--cyan);">2. SAMPLE B — Stab Song (8 Stabs)</div>
            <div class="drop-file" id="fileBLabel"></div>
            <input type="file" id="fileBInput" accept="audio/*" style="display:none;" />
            <div class="mini-row">
              Pitch(st)<input type="number" id="pitchB" value="1" step="1" min="-6" max="6" />
              <button id="browseBBtn">Load Song B</button>
            </div>
          </div>
          <div class="dropzone" id="dropDrums">
            <div class="drop-title" style="color:var(--red);">3. DRUM TRACK — Auto-Split Kit</div>
            <div class="drop-file" id="fileDrumsLabel">Signature Dusty Boom-Bap Kit (Loaded)</div>
            <input type="file" id="fileDrumsInput" accept="audio/*" style="display:none;" />
            <div class="mini-row">
              <span>Splits Kick · Snare · Hat · Clap</span>
              <button id="browseDrumsBtn">Load Drum Track</button>
            </div>
          </div>
          <div class="dropzone" id="dropVocal">
            <div class="drop-title" style="color:var(--purple);">4. DJ SCRATCH VOCAL — Auto-Cue 12:00</div>
            <div class="drop-file" id="fileVocalLabel">Built-In "Fshh-Ahhh" Battle Record</div>
            <input type="file" id="fileVocalInput" accept="audio/*" style="display:none;" />
            <div class="mini-row">
              <span>Vocals / Phrases for Scratches</span>
              <button id="browseVocalBtn">Load Vocal</button>
            </div>
          </div>
        </div>
      </div>

      <!-- SEQUENCER 1: 16-STEP INTERMINGLED SAMPLE CHOP GRID (STRICTLY SEPARATE FROM DRUMS/BASS/DJ) -->
      <div class="card seq-card-samples" id="sampleSeqCard">
        <div class="card-h">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <span style="color:var(--amber);">SEQUENCER 1 · SAMPLE A+B CHOP GRID</span>
            <span class="seq-badge sample-badge">2 BARS · SAMPLE PADS ONLY</span>
            <span>Brush: <strong id="brushBadge" style="color:#fff;">B1</strong> · R-Click = Rest</span>
          </div>
          <div style="display:flex;gap:5px;">
            <button id="undoBtn">Undo</button>
            <button id="clearBtn">Clear</button>
          </div>
        </div>
        <div class="sec-tabs" id="secTabs">
          <button class="sec-btn active" data-sec="verse_a">Verse A</button>
          <button class="sec-btn" data-sec="verse_b">Verse B</button>
          <button class="sec-btn" data-sec="hook">Hook / Chorus</button>
          <button class="sec-btn" data-sec="breakdown">Breakdown</button>
        </div>
        <div class="seq-grid" id="seqGrid"></div>
      </div>

      <!-- SEQUENCER 2: SEPARATE 16-STEP DRUM + BASS + DJ FX SEQUENCER -->
      <div class="card seq-card-groove" id="drumSeqCard">
        <div class="card-h">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <span style="color:var(--green);">SEQUENCER 2 · DRUM, BASS &amp; DJ FX SEQUENCER</span>
            <span id="drumSeqStateBadge" class="seq-badge groove-badge">ACTIVE · FULL ARRANGEMENT</span>
          </div>
          <div style="display:flex;gap:5px;">
            <button id="presetBoomBapBtn">Boom Bap</button>
            <button id="clearDrumsBtn">Clear All</button>
          </div>
        </div>
        <div class="drum-seq-wrap" id="drumSeqGrid"></div>
        <div class="export-bar">
          <button id="exportWavBtn" class="play">⬇ Export 2-Bar WAV Loop</button>
          <button id="copyBotBtn" class="accent">📋 Copy All Settings for Bot (3-Min Master)</button>
        </div>
        <div class="hint">
          Strictly separate from Sample Chops (Sequencer 1). Runs on its own 16th-note grid (click BASS/DJ FX to cycle, right-click clears). Switch top transport to <strong>Sample Only</strong> anytime to audition or record sample chops solo without altering your saved mute buttons.
        </div>
      </div>
    </div>
  </div>
</div>

<script>
const PRELOAD = __PAYLOAD__;

const AudioCtx = window.AudioContext || window.webkitAudioContext;
let ctx = null;
let aMasterGain = null, bassBusGain = null, bassLpf = null, bassSat = null;
let drumBusGain = null, djBusGain = null;
let stabHpf = null, stabLpf = null, stabGain = null, stabWet = null, stabDry = null, convolver = null;

let slicesA = new Array(16).fill(null);
let stabsB = new Array(8).fill(null);
let drumBufs = {};
let bassNoteBufs = new Array(4).fill(null);
let bassBuf = null;
let djVocalBuf = null;
let loadedPreload = false;

let bpm = PRELOAD.bpm || 87.8;
let currentBank = 'jam';
let currentSec = 'verse_a';
let selectedPadToken = 'B1';
let patterns = JSON.parse(JSON.stringify(PRELOAD.patterns));
let undoStack = [];

// Mute states & Sequencing Playback Mode ('full' | 'sample_only')
const mutes = { samples: false, bass: false, drums: false, dj: false };
let playbackMode = 'full';

function isSampleToken(tok) {
  return /^([AB]\d+|-)$/i.test(String(tok || ''));
}

function isAccompSuppressed() {
  return isPlaying && playbackMode === 'sample_only';
}

// Separate 16-step (1 bar = 16 sixteenth notes) Drum + Bass + DJ FX Sequencer
const BASS_CYCLE = ['', 'BS1', 'BS2', 'BS3', 'BS4'];
const FX_CYCLE = ['', 'BBY', 'CHR', 'XFR', 'CRB', 'STP'];
const DEFAULT_DRUM_SEQ = {
  kick:  [1,0,0,0, 0,0,0,1, 0,0,1,0, 0,0,0,0],
  snare: [0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,0],
  hihat: [1,0,1,0, 1,0,1,0, 1,0,1,0, 1,0,1,0],
  clap:  [0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,0],
  bass:  ['BS1','','','', '','','','BS2', '','','BS3','', '','','BS4',''],
  djfx:  ['','','','', '','','','', '','','','', '','','CHR',''],
};
let drumSeq = JSON.parse(JSON.stringify(DEFAULT_DRUM_SEQ));

// Playback engine state (runs on 16th-note master clock!)
let isPlaying = false, isRecording = false, countInLeft = 0;
let step16 = 0;           // 0..15 within current bar (16th notes)
let barCount = 0;         // 0..7 eight-bar phrase cycle
let sampleStepIdx = 0;    // 0..15 across 2 bars (8th notes)
let fillCursor = 0;       // rotates 0..7 across 8 small fills
let nextTickTime = 0, timerId = null;

// Track active sample/bass sources so Quick Record Stop can brake them live!
let activeASource = null;
let activeBSource = null;
let activeBassSource = null;
let activeBassPadSource = null;

const KEY_MAP = ['z','x','c','v','a','s','d','f','q','w','e','r','1','2','3','4'];
const MPC_LAYOUT = [12,13,14,15, 8,9,10,11, 4,5,6,7, 0,1,2,3];

document.getElementById('bpmInput').value = bpm;
document.getElementById('fileALabel').textContent = PRELOAD.sample_a_name;
document.getElementById('fileBLabel').textContent = PRELOAD.sample_b_name;
document.getElementById('lcdInfo').textContent = `${bpm} BPM · ${PRELOAD.key}`;

function setLcd(msg) { document.getElementById('lcd').textContent = msg; }

function b64ToAb(b64) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes.buffer;
}

function decodeAb(ab) {
  return new Promise((res, rej) => {
    const p = ctx.decodeAudioData(ab.slice(0), res, rej);
    if (p && p.then) p.then(res, rej);
  });
}

function makeRoomIR(audioCtx, decaySec = 0.22) {
  const len = Math.floor(audioCtx.sampleRate * decaySec);
  const ir = audioCtx.createBuffer(2, len, audioCtx.sampleRate);
  for (let ch = 0; ch < 2; ch++) {
    const d = ir.getChannelData(ch);
    for (let i = 0; i < len; i++) {
      d[i] = (Math.random() * 2 - 1) * Math.exp(-i / (len * 0.28));
    }
  }
  return ir;
}

function makeTapeCurve(drive = 2.4) {
  const n = 1024, curve = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const x = (i * 2) / n - 1;
    curve[i] = Math.tanh(x * drive);
  }
  return curve;
}

// Synthesize classic "Fshh-Ahhh" Battle Record DJ Scratch Vocal (ready out of the box!)
function buildDefaultBattleVocal(audioCtx) {
  const sr = audioCtx.sampleRate;
  const dur = 0.72;
  const len = Math.floor(sr * dur);
  const buf = audioCtx.createBuffer(1, len, sr);
  const d = buf.getChannelData(0);
  // 12:00 cue starts right at crisp "Fshh" consonant (0..0.11s) into warm "Ahhh" formant vowel (0.08..0.72s)
  let ph1 = 0, ph2 = 0, ph3 = 0, ph4 = 0;
  const f0 = 185.0; // F#3 warm battle-record pitch
  for (let i = 0; i < len; i++) {
    const t = i / sr;
    const fshEnv = t < 0.12 ? Math.sin(Math.PI * (t / 0.12)) : 0;
    const noise = (Math.random() * 2 - 1) * fshEnv * 0.48;
    const ahhEnv = t < 0.05 ? (t / 0.05) : Math.exp(-(t - 0.05) * 2.2);
    const vib = 1.0 + 0.012 * Math.sin(2 * Math.PI * 5.2 * t);
    ph1 += (2 * Math.PI * f0 * vib) / sr;
    ph2 += (2 * Math.PI * 730 * vib) / sr;   // Formant F1 ("Ahhh")
    ph3 += (2 * Math.PI * 1120 * vib) / sr;  // Formant F2
    ph4 += (2 * Math.PI * 2450 * vib) / sr;  // Formant F3 vinyl bite
    const voice = (
      0.42 * Math.sin(ph1) +
      0.34 * Math.sin(ph2) +
      0.24 * Math.sin(ph3) +
      0.14 * Math.sin(ph4) +
      0.16 * Math.sin(ph1 * 2)
    ) * ahhEnv;
    // Soft vinyl crackle + tape warmth
    const crackle = (Math.random() < 0.0015) ? (Math.random() * 0.18 - 0.09) : 0;
    d[i] = Math.tanh((noise + voice + crackle) * 1.45) * 0.85;
  }
  return buf;
}

// Standalone Starter Chords & Stabs (ONLY used when index.html has no pre-loaded personal song)
function buildStarterDemoSamples(audioCtx) {
  const sr = audioCtx.sampleRate;
  const stepDur = (60.0 / bpm) / 2.0 * 1.15;
  // Dusty jazz-soul Rhodes chord chops (F#m9 -> Bm9 -> C#7#9 -> Dmaj7)
  const chords = [
    [185.0, 220.0, 277.18, 329.63, 415.30],
    [185.0, 246.94, 293.66, 369.99, 440.0],
    [246.94, 293.66, 369.99, 440.0, 554.37],
    [207.65, 277.18, 329.63, 415.30, 493.88],
  ];
  for (let s = 0; s < 16; s++) {
    const len = Math.floor(sr * Math.max(0.38, stepDur));
    const buf = audioCtx.createBuffer(2, len, sr);
    const notes = chords[(s >> 2) % chords.length];
    const detune = 1.0 + ((s % 4) * 0.0012);
    for (let ch = 0; ch < 2; ch++) {
      const d = buf.getChannelData(ch);
      const pan = ch === 0 ? 0.95 : 1.02;
      for (let i = 0; i < len; i++) {
        const t = i / sr;
        const env = Math.min(1, t / 0.008) * Math.exp(-t * 3.8);
        let v = 0;
        for (let k = 0; k < notes.length; k++) {
          const f = notes[k] * detune * (k === 0 ? 0.5 : 1.0);
          v += Math.sin(2 * Math.PI * f * t) * (k === 0 ? 0.42 : 0.18);
          v += Math.sin(4 * Math.PI * f * t) * 0.05 * Math.exp(-t * 9.0);
        }
        d[i] = Math.tanh(v * 1.25) * env * 0.55 * pan;
      }
    }
    slicesA[s] = buf;
  }
  // 8 Harp/Pluck Stabs (F# pentatonic gliss bursts)
  const harpNotes = [369.99, 440.0, 493.88, 554.37, 659.25, 739.99, 880.0, 987.77];
  for (let b = 0; b < 8; b++) {
    const len = Math.floor(sr * 0.48);
    const buf = audioCtx.createBuffer(2, len, sr);
    for (let ch = 0; ch < 2; ch++) {
      const d = buf.getChannelData(ch);
      for (let i = 0; i < len; i++) {
        const t = i / sr;
        let v = 0;
        for (let n = 0; n < 3; n++) {
          const dt = t - n * 0.022;
          if (dt > 0) {
            const f = harpNotes[(b + n) % harpNotes.length];
            const e = Math.min(1, dt / 0.003) * Math.exp(-dt * 6.5);
            v += (Math.sin(2 * Math.PI * f * dt) + 0.35 * Math.sin(4 * Math.PI * f * dt)) * e * 0.28;
          }
        }
        d[i] = Math.tanh(v * 1.3) * 0.72;
      }
    }
    stabsB[b] = buf;
  }
}

// Build 4 Playable Warm Pete Rock Boom-Bap Bass Pads (BS1=F#1, BS2=A1, BS3=C#2, BS4=E2)
function buildPlayableBassPads(audioCtx) {
  const sr = audioCtx.sampleRate;
  const freqs = [46.25, 55.00, 69.30, 82.41]; // F#1, A1, C#2, E2 (locks to Track 1 & Starter Kit!)
  for (let b = 0; b < 4; b++) {
    const dur = 0.62;
    const len = Math.floor(sr * dur);
    const buf = audioCtx.createBuffer(2, len, sr);
    const f0 = freqs[b];
    for (let ch = 0; ch < 2; ch++) {
      const d = buf.getChannelData(ch);
      let ph = 0;
      for (let i = 0; i < len; i++) {
        const t = i / sr;
        const glide = f0 * (1.0 + 0.14 * Math.exp(-t * 36.0));
        ph += (2 * Math.PI * glide) / sr;
        const attack = Math.min(1.0, t / 0.008);
        const decay = Math.exp(-t * 3.1);
        const raw = Math.sin(ph) * 0.82 + Math.sin(ph * 2.0) * 0.28 + Math.sin(ph * 3.0) * 0.10 * Math.exp(-t * 8.0);
        d[i] = Math.tanh(raw * 2.1) * attack * decay * 0.88;
      }
    }
    bassNoteBufs[b] = buf;
  }
}

// Synthesize fallback drums ONLY if no embedded Signature Kit is present
function buildFallbackDrums(audioCtx) {
  const sr = audioCtx.sampleRate;
  const make = (dur, fn) => {
    const len = Math.floor(sr * dur);
    const b = audioCtx.createBuffer(1, len, sr);
    const d = b.getChannelData(0);
    for (let i = 0; i < len; i++) d[i] = fn(i / sr);
    return b;
  };
  if (!drumBufs.kick) drumBufs.kick = make(0.32, t => Math.tanh(Math.sin(2 * Math.PI * (46 + 110 * Math.exp(-t * 28)) * t) * 1.8) * Math.exp(-t * 10));
  if (!drumBufs.snare) drumBufs.snare = make(0.22, t => (Math.sin(2 * Math.PI * 190 * t) * Math.exp(-t * 20) * 0.55 + (Math.random() * 2 - 1) * Math.exp(-t * 16) * 0.65));
  if (!drumBufs.hihat) drumBufs.hihat = make(0.08, t => (Math.random() * 2 - 1) * Math.exp(-t * 52) * 0.45);
  if (!drumBufs.clap) drumBufs.clap = make(0.18, t => (Math.random() * 2 - 1) * (Math.exp(-t * 22) + 0.5 * Math.exp(-Math.abs(t - 0.015) * 80)) * 0.52);
  if (!drumBufs.tom_hi) drumBufs.tom_hi = make(0.24, t => Math.sin(2 * Math.PI * (185 + 75 * Math.exp(-t * 22)) * t) * Math.exp(-t * 12) * 0.78);
  if (!drumBufs.tom_mid) drumBufs.tom_mid = make(0.28, t => Math.sin(2 * Math.PI * (135 + 55 * Math.exp(-t * 20)) * t) * Math.exp(-t * 11) * 0.8);
  if (!drumBufs.tom_low) drumBufs.tom_low = make(0.32, t => Math.sin(2 * Math.PI * (92 + 45 * Math.exp(-t * 18)) * t) * Math.exp(-t * 9.5) * 0.85);
}

async function initAudio() {
  if (!ctx) {
    ctx = new AudioCtx();
    aMasterGain = ctx.createGain(); aMasterGain.gain.value = 0.90; aMasterGain.connect(ctx.destination);

    // Pete Rock 140 Hz LPF + Tape Saturated Bass Bus
    bassLpf = ctx.createBiquadFilter(); bassLpf.type = 'lowpass'; bassLpf.frequency.value = 145; bassLpf.Q.value = 1.1;
    bassSat = ctx.createWaveShaper(); bassSat.curve = makeTapeCurve(2.2);
    bassBusGain = ctx.createGain(); bassBusGain.gain.value = 0.78;
    bassLpf.connect(bassSat); bassSat.connect(bassBusGain); bassBusGain.connect(ctx.destination);

    drumBusGain = ctx.createGain(); drumBusGain.gain.value = 0.90; drumBusGain.connect(ctx.destination);
    djBusGain = ctx.createGain(); djBusGain.gain.value = 0.92; djBusGain.connect(ctx.destination);

    // Live Stab Mixing & Filtering Chain: HPF -> LPF -> Dry + Room Convolver -> Gain
    stabHpf = ctx.createBiquadFilter(); stabHpf.type = 'highpass'; stabHpf.frequency.value = 320;
    stabLpf = ctx.createBiquadFilter(); stabLpf.type = 'lowpass'; stabLpf.frequency.value = 3800;
    stabDry = ctx.createGain(); stabDry.gain.value = 0.74;
    stabWet = ctx.createGain(); stabWet.gain.value = 0.26;
    convolver = ctx.createConvolver(); convolver.buffer = makeRoomIR(ctx, 0.22);
    stabGain = ctx.createGain(); stabGain.gain.value = 0.82;

    stabHpf.connect(stabLpf);
    stabLpf.connect(stabDry); stabDry.connect(stabGain);
    stabLpf.connect(convolver); convolver.connect(stabWet); stabWet.connect(stabGain);
    stabGain.connect(ctx.destination);

    djVocalBuf = buildDefaultBattleVocal(ctx);
    buildPlayableBassPads(ctx);
    updateFilters();
    applyMutes();
  }
  if (ctx.state === 'suspended') await ctx.resume();
  if (!loadedPreload) {
    loadedPreload = true;
    setLcd('LOADING SAMPLES & SIGNATURE DRUM KIT...');
    let hasA = false, hasB = false;
    for (let i = 0; i < 16; i++) {
      if (PRELOAD.slices_a && PRELOAD.slices_a[i]) {
        slicesA[i] = await decodeAb(b64ToAb(PRELOAD.slices_a[i]));
        hasA = true;
      }
    }
    for (let i = 0; i < 8; i++) {
      if (PRELOAD.stabs_b && PRELOAD.stabs_b[i]) {
        stabsB[i] = await decodeAb(b64ToAb(PRELOAD.stabs_b[i]));
        hasB = true;
      }
    }
    for (const [k, v] of Object.entries(PRELOAD.drums || {})) {
      if (v) drumBufs[k] = await decodeAb(b64ToAb(v));
    }
    buildFallbackDrums(ctx);
    if (PRELOAD.bass_loop) bassBuf = await decodeAb(b64ToAb(PRELOAD.bass_loop));
    if (!hasA || !hasB) buildStarterDemoSamples(ctx);
    setLcd(`READY · ${bpm} BPM · ${PRELOAD.key} · v2.0 STUDIO`);
  }
}

function applyMutes() {
  if (!ctx) return;
  const t = ctx.currentTime;
  const volStab = (+document.getElementById('sldVol').value) / 100;
  const volDj = (+document.getElementById('sldDj').value) / 100;
  const sup = isAccompSuppressed();
  aMasterGain.gain.setTargetAtTime(mutes.samples ? 0.0 : 0.90, t, 0.008);
  stabGain.gain.setTargetAtTime(mutes.samples ? 0.0 : volStab, t, 0.008);
  bassBusGain.gain.setTargetAtTime((mutes.bass || sup) ? 0.0 : 0.78, t, 0.008);
  drumBusGain.gain.setTargetAtTime((mutes.drums || sup) ? 0.0 : 0.90, t, 0.008);
  djBusGain.gain.setTargetAtTime((mutes.dj || sup) ? 0.0 : volDj, t, 0.008);
}

function setPlaybackMode(mode) {
  playbackMode = (mode === 'sample_only') ? 'sample_only' : 'full';
  const isSampleOnly = playbackMode === 'sample_only';

  const fullBtn = document.getElementById('modeFullBtn');
  const sampBtn = document.getElementById('modeSampleBtn');
  fullBtn.classList.toggle('active-full', !isSampleOnly);
  fullBtn.setAttribute('aria-pressed', String(!isSampleOnly));
  sampBtn.classList.toggle('active-sample', isSampleOnly);
  sampBtn.setAttribute('aria-pressed', String(isSampleOnly));

  const drumCard = document.getElementById('drumSeqCard');
  const badge = document.getElementById('drumSeqStateBadge');
  drumCard.classList.toggle('seq-bypassed', isSampleOnly);
  badge.className = isSampleOnly ? 'seq-badge bypassed-badge' : 'seq-badge groove-badge';
  badge.textContent = isSampleOnly ? 'BYPASSED · SAMPLE ONLY' : 'ACTIVE · FULL ARRANGEMENT';

  if (ctx) {
    if (isSampleOnly && isPlaying) {
      [activeBassSource, activeBassPadSource].forEach(s => { if (s) { try { s.stop(); } catch {} } });
      activeBassSource = activeBassPadSource = null;
      document.querySelectorAll('.dstep').forEach(el => el.classList.remove('playing'));
      document.getElementById('barBadge').textContent = `BAR ${barCount + 1} / 8 · SAMPLE ONLY`;
    }
    applyMutes();
    if (!isSampleOnly && isPlaying && bassBuf && !mutes.bass) {
      const eighthSec = (60.0 / bpm) / 2.0;
      const offsetSec = (sampleStepIdx * eighthSec) % bassBuf.duration;
      const remSec = Math.max(0.05, bassBuf.duration - offsetSec);
      if (activeBassSource) { try { activeBassSource.stop(); } catch {} }
      const bs = ctx.createBufferSource();
      bs.buffer = bassBuf;
      bs.connect(bassBusGain);
      bs.start(ctx.currentTime, offsetSec, remSec);
      activeBassSource = bs;
    }
  }
  setLcd(isSampleOnly ? 'PLAYBACK MODE: SAMPLE ONLY (CHOPS SOLO · MUTES PRESERVED)' : 'PLAYBACK MODE: FULL ARRANGEMENT');
}

document.getElementById('modeFullBtn').onclick = () => setPlaybackMode('full');
document.getElementById('modeSampleBtn').onclick = () => setPlaybackMode('sample_only');

function wireMute(btnId, key) {
  const btn = document.getElementById(btnId);
  btn.onclick = async () => {
    await initAudio();
    mutes[key] = !mutes[key];
    btn.classList.toggle('muted', mutes[key]);
    applyMutes();
    setLcd(`${key.toUpperCase()} ${mutes[key] ? 'MUTED' : 'ACTIVE'}`);
  };
}
wireMute('muteSamples', 'samples');
wireMute('muteBass', 'bass');
wireMute('muteDrums', 'drums');
wireMute('muteDj', 'dj');

function updateFilters() {
  const hpf = +document.getElementById('sldHpf').value;
  const lpf = +document.getElementById('sldLpf').value;
  const vol = +document.getElementById('sldVol').value / 100;
  const room = +document.getElementById('sldRoom').value / 100;
  const choke = +document.getElementById('sldChoke').value;
  const djVol = +document.getElementById('sldDj').value / 100;
  document.getElementById('valHpf').textContent = hpf + ' Hz';
  document.getElementById('valLpf').textContent = lpf + ' Hz';
  document.getElementById('valVol').textContent = Math.round(vol * 100) + '%';
  document.getElementById('valRoom').textContent = Math.round(room * 100) + '%';
  document.getElementById('valChoke').textContent = choke + '%';
  document.getElementById('valDj').textContent = Math.round(djVol * 100) + '%';
  if (stabHpf) stabHpf.frequency.setTargetAtTime(hpf, ctx.currentTime, 0.01);
  if (stabLpf) stabLpf.frequency.setTargetAtTime(lpf, ctx.currentTime, 0.01);
  if (stabGain) stabGain.gain.setTargetAtTime(mutes.samples ? 0 : vol, ctx.currentTime, 0.01);
  if (stabWet) stabWet.gain.setTargetAtTime(room, ctx.currentTime, 0.01);
  if (stabDry) stabDry.gain.setTargetAtTime(1.0 - room * 0.5, ctx.currentTime, 0.01);
  if (djBusGain) djBusGain.gain.setTargetAtTime((mutes.dj || isAccompSuppressed()) ? 0 : djVol, ctx.currentTime, 0.01);
}
['sldHpf','sldLpf','sldVol','sldRoom','sldChoke','sldDj'].forEach(id => document.getElementById(id).oninput = updateFilters);
document.getElementById('resetFilterBtn').onclick = () => {
  document.getElementById('sldHpf').value = 320;
  document.getElementById('sldLpf').value = 3800;
  document.getElementById('sldVol').value = 82;
  document.getElementById('sldRoom').value = 26;
  document.getElementById('sldChoke').value = 65;
  document.getElementById('sldDj').value = 92;
  updateFilters();
};

// ---------- CLASSIC TURNTABLE DJ SCRATCH SYNTHESIS (BABY / CHIRP / XFRM / CRAB / STOP) ----------
function renderScratchBuffer(audioCtx, fxCode, beatSec) {
  const srcBuf = djVocalBuf || buildDefaultBattleVocal(audioCtx);
  const srcData = srcBuf.getChannelData(0);
  const sr = audioCtx.sampleRate;
  const maxIdx = srcData.length - 2;

  const durBeats = (fxCode === 'XFR' || fxCode === 'BBY') ? 1.0 : (fxCode === 'STP' ? 0.75 : 0.5);
  const outLen = Math.max(1024, Math.floor(sr * beatSec * durBeats));
  const out = audioCtx.createBuffer(1, outLen, sr);
  const dst = out.getChannelData(0);

  const sampleAt = (posSec) => {
    const idx = Math.max(0, Math.min(maxIdx, posSec * sr));
    const i0 = Math.floor(idx), f = idx - i0;
    return srcData[i0] * (1 - f) + srcData[i0 + 1] * f;
  };

  let vinylPos = 0.0;
  for (let i = 0; i < outLen; i++) {
    const u = i / outLen; // 0..1 normalized across scratch gesture
    let vel = 1.0;
    let fader = 1.0;

    if (fxCode === 'BBY') {
      // Classic Baby Scratch: sinusoidal push-pull across 12:00 cue (2 strokes)
      const cyc = u * 2.0 * Math.PI * 2.0;
      vel = 1.55 * Math.sin(cyc);
      fader = 0.92;
      vinylPos = Math.max(0, 0.14 * (1 - Math.cos(cyc)) * 0.5);
    } else if (fxCode === 'CHR') {
      // Chirp Scratch: open forward into apex -> razor 1.5ms fader cut -> open reverse
      const cyc = u * 2.0 * Math.PI * 1.0;
      vel = 1.75 * Math.sin(cyc);
      vinylPos = Math.max(0, 0.18 * (1 - Math.cos(cyc)) * 0.5);
      fader = (u > 0.40 && u < 0.60) ? 0.0 : 1.0;
    } else if (fxCode === 'XFR') {
      // Transformer: steady push/pull with crisp 16th-note battle-fader taps
      vel = (u < 0.55) ? 1.15 : -1.35;
      vinylPos = Math.max(0, Math.min(0.42, vinylPos + (vel / sr)));
      const tapPhase = (u * 6.0) % 1.0;
      fader = tapPhase < 0.52 ? 1.0 : 0.0;
    } else if (fxCode === 'CRB') {
      // Crab Scratch: 4-finger ultra-fast fader flick bursts over slow push
      vel = 1.25 + 0.35 * Math.sin(u * Math.PI);
      vinylPos = Math.max(0, Math.min(0.36, vinylPos + (vel / sr)));
      const finger = (u * 4.0) % 1.0;
      fader = finger < 0.44 ? 1.0 : 0.0;
    } else if (fxCode === 'STP') {
      // Quick Record Stop vinyl tail brake
      vel = Math.max(0.04, Math.pow(1.0 - u, 2.2) * 1.2);
      vinylPos = Math.max(0, Math.min(0.45, vinylPos + (vel / sr)));
      fader = Math.pow(1.0 - u, 0.7);
    }

    // 1.5ms anti-click fader smoothing on edges
    const edge = Math.min(1, i / (sr * 0.004), (outLen - 1 - i) / (sr * 0.008));
    // Slight speed-dependent presence boost
    const amp = Math.min(1.3, 0.68 + Math.abs(vel) * 0.32);
    dst[i] = sampleAt(vinylPos) * fader * edge * amp;
  }

  // Add subtle 1/8th delay echo on Transformer
  if (fxCode === 'XFR') {
    const dSamps = Math.floor(sr * beatSec * 0.5);
    for (let i = dSamps; i < outLen; i++) {
      dst[i] = Math.tanh((dst[i] + dst[i - dSamps] * 0.36) * 1.15);
    }
  }
  return out;
}

function triggerDjFx(fxCode, when = null, targetCtx = null, destNode = null) {
  const c = targetCtx || ctx;
  const dest = destNode || djBusGain;
  if (!c || !fxCode || (!targetCtx && (mutes.dj || isAccompSuppressed()))) return;
  const t = when ?? c.currentTime;
  const beatSec = 60.0 / bpm;

  // For Quick Record Stop (live mode): brake active Sample A / B / Bass sources!
  if (fxCode === 'STP' && !targetCtx) {
    const stopDur = Math.max(0.18, beatSec * 0.65);
    [activeASource, activeBSource, activeBassSource, activeBassPadSource].forEach(s => {
      if (s && s.playbackRate) {
        try {
          s.playbackRate.cancelScheduledValues(t);
          s.playbackRate.setValueAtTime(1.0, t);
          s.playbackRate.exponentialRampToValueAtTime(0.05, t + stopDur);
        } catch {}
      }
    });
  }

  const sBuf = renderScratchBuffer(c, fxCode, beatSec);
  const src = c.createBufferSource();
  src.buffer = sBuf;
  src.connect(dest);
  src.start(t);
}

function playClick(time, accent = false) {
  const osc = ctx.createOscillator(), g = ctx.createGain();
  osc.frequency.value = accent ? 1320 : 880;
  g.gain.setValueAtTime(accent ? 0.25 : 0.14, time);
  g.gain.exponentialRampToValueAtTime(0.001, time + 0.04);
  osc.connect(g); g.connect(ctx.destination);
  osc.start(time); osc.stop(time + 0.045);
}

function triggerToken(tok, when = null, durLimit = null) {
  if (!ctx || !tok || tok === '-') return;
  const t = when ?? ctx.currentTime;
  const u = tok.toUpperCase();
  const chokeDepth = (+document.getElementById('sldChoke').value) / 100;

  if (['BBY','CHR','XFR','CRB','STP'].includes(u)) {
    triggerDjFx(u, t);
    return;
  }

  if (u.startsWith('BS')) {
    const idx = Math.max(0, Math.min(3, parseInt(u.slice(2)) - 1));
    const buf = bassNoteBufs[idx]; if (!buf) return;
    if (activeBassPadSource) { try { activeBassPadSource.stop(t); } catch {} }
    const src = ctx.createBufferSource(); src.buffer = buf;
    src.connect(bassBusGain);
    src.start(t);
    if (durLimit) src.stop(t + durLimit);
    activeBassPadSource = src;
    return;
  }

  if (u.startsWith('A')) {
    const idx = Math.max(0, Math.min(15, parseInt(u.slice(1)) - 1));
    const buf = slicesA[idx]; if (!buf) return;
    if (activeASource) { try { activeASource.stop(t); } catch {} }
    const src = ctx.createBufferSource(); src.buffer = buf;
    src.connect(aMasterGain);
    if (!mutes.samples) aMasterGain.gain.setTargetAtTime(0.90, t, 0.006);
    src.start(t);
    if (durLimit) src.stop(t + durLimit);
    activeASource = src;

    // Live Pete Rock Filtered Bass derived directly from Sample A if no dedicated bassBuf (suppressed in Sample Only playback)
    if (!bassBuf && !mutes.bass && !isAccompSuppressed()) {
      if (activeBassSource) { try { activeBassSource.stop(t); } catch {} }
      const bsrc = ctx.createBufferSource(); bsrc.buffer = buf;
      bsrc.connect(bassLpf);
      bsrc.start(t);
      if (durLimit) bsrc.stop(t + durLimit);
      activeBassSource = bsrc;
    }
  } else if (u.startsWith('B')) {
    const idx = Math.max(0, Math.min(7, parseInt(u.slice(1)) - 1));
    const buf = stabsB[idx]; if (!buf) return;
    if (!mutes.samples) aMasterGain.gain.setTargetAtTime(0.90 * (1.0 - chokeDepth), t, 0.005);
    const src = ctx.createBufferSource(); src.buffer = buf;
    src.connect(stabHpf);
    src.start(t);
    activeBSource = src;
  } else if (drumBufs[tok.toLowerCase()]) {
    const src = ctx.createBufferSource(); src.buffer = drumBufs[tok.toLowerCase()];
    src.connect(drumBusGain); src.start(t);
  }
}

// ---------- 4 PAD BANKS (16 PADS EACH) ----------
function getBankPads() {
  if (currentBank === 'jam') {
    // UNIFIED LIVE PAGE: 7 Drums + 4 Playable Bass + 5 DJ Scratch FX = ALL 16 PADS ON ONE PAGE!
    // Layout bottom-to-top:
    //   P1-P4  [Z X C V]: KICK, SNARE, HI-HAT, CLAP
    //   P5-P8  [A S D F]: BS1 (F#1), BS2 (A1), BS3 (C#2), BS4 (E2)
    //   P9-P12 [Q W E R]: STOP, TOM HI, TOM MID, TOM LOW
    //   P13-P16[1 2 3 4]: BABY, CHIRP, XFRM, CRAB
    return [
      { tok: 'kick',    type: 'd',  label: 'Kick' },
      { tok: 'snare',   type: 'd',  label: 'Snare' },
      { tok: 'hihat',   type: 'd',  label: 'Hi-Hat' },
      { tok: 'clap',    type: 'd',  label: 'Clap/Rim' },
      { tok: 'BS1',     type: 'bs', label: 'Bass Root' },
      { tok: 'BS2',     type: 'bs', label: 'Bass Low' },
      { tok: 'BS3',     type: 'bs', label: 'Bass 5th' },
      { tok: 'BS4',     type: 'bs', label: 'Bass High' },
      { tok: 'STP',     type: 'fx', label: 'Rec Stop' },
      { tok: 'tom_hi',  type: 'd',  label: 'Tom Hi' },
      { tok: 'tom_mid', type: 'd',  label: 'Tom Mid' },
      { tok: 'tom_low', type: 'd',  label: 'Tom Low' },
      { tok: 'BBY',     type: 'fx', label: 'Baby Scr' },
      { tok: 'CHR',     type: 'fx', label: 'Chirp Cut' },
      { tok: 'XFR',     type: 'fx', label: 'Transfrm' },
      { tok: 'CRB',     type: 'fx', label: 'Crab 4-Tap' },
    ];
  }
  if (currentBank === 'a') {
    return Array.from({length: 16}, (_, i) => ({ tok: `A${i+1}`, type: 'a', label: `Chop ${i+1}` }));
  }
  if (currentBank === 'dj') {
    return [
      { tok: 'BBY', type: 'fx', label: 'Baby Scratch' }, { tok: 'CHR', type: 'fx', label: 'Chirp Cut' },
      { tok: 'XFR', type: 'fx', label: 'Transformer' }, { tok: 'CRB', type: 'fx', label: 'Crab 4-Tap' },
      { tok: 'STP', type: 'fx', label: 'Record Stop' }, { tok: 'BS1', type: 'bs', label: 'Bass Root' },
      { tok: 'BS2', type: 'bs', label: 'Bass Low' }, { tok: 'BS3', type: 'bs', label: 'Bass 5th' },
      ...Array.from({length: 8}, (_, i) => ({ tok: `B${i+1}`, type: 'b', label: `Stab #${i+1}` })),
    ];
  }
  // Intermingle A+B Mix bank: 8 Sample A chops + 8 Sample B stabs
  const aIdx = [1, 2, 3, 5, 6, 9, 11, 13];
  const aPads = aIdx.map(n => ({ tok: `A${n}`, type: 'a', label: `Soul #${n}` }));
  const bPads = Array.from({length: 8}, (_, i) => ({ tok: `B${i+1}`, type: 'b', label: `Stab #${i+1}` }));
  return [...aPads, ...bPads];
}

function flashPad(padIndex) {
  const el = document.querySelector(`.pad[data-pad="${padIndex}"]`);
  if (!el) return;
  el.classList.add('hit');
  setTimeout(() => el.classList.remove('hit'), 120);
}

async function hitPad(padIndex) {
  await initAudio();
  const pads = getBankPads();
  const p = pads[padIndex];
  if (!p) return;
  flashPad(padIndex);
  if (isSampleToken(p.tok)) {
    selectedPadToken = p.tok;
    document.getElementById('brushBadge').textContent = selectedPadToken;
    renderPads();
  }
  triggerToken(p.tok);

  // STRICT SEPARATION ON LIVE RECORDING:
  //   Sample A+B pads -> Sequencer 1 (Sample Chop Grid ONLY)
  //   Drum / Bass / DJ FX pads -> Sequencer 2 (Drum/Bass/DJ Grid ONLY)
  if (isRecording && isPlaying && countInLeft <= 0) {
    if (isSampleToken(p.tok)) {
      const targetSlot = (sampleStepIdx + 15) % 16;
      pushUndo();
      patterns[currentSec][targetSlot] = p.tok;
      renderGrid();
      setLcd(`● REC SEQ 1 SAMPLE ${p.tok} -> STEP ${targetSlot + 1}`);
    } else if (['kick','snare','hihat','clap'].includes(p.tok)) {
      const target16 = (step16 + 15) % 16;
      drumSeq[p.tok][target16] = 1;
      renderDrumSeq();
      setLcd(`● REC SEQ 2 DRUM ${p.tok.toUpperCase()} -> 16th #${target16 + 1}${playbackMode === 'sample_only' ? ' (SAMPLE ONLY)' : ''}`);
    } else if (['BS1','BS2','BS3','BS4'].includes(p.tok)) {
      const target16 = (step16 + 15) % 16;
      drumSeq.bass[target16] = p.tok;
      renderDrumSeq();
      setLcd(`● REC SEQ 2 BASS ${p.tok} -> 16th #${target16 + 1}${playbackMode === 'sample_only' ? ' (SAMPLE ONLY)' : ''}`);
    } else if (['BBY','CHR','XFR','CRB','STP'].includes(p.tok)) {
      const target16 = (step16 + 15) % 16;
      drumSeq.djfx[target16] = p.tok;
      renderDrumSeq();
      setLcd(`● REC SEQ 2 DJ FX ${p.tok} -> 16th #${target16 + 1}${playbackMode === 'sample_only' ? ' (SAMPLE ONLY)' : ''}`);
    }
  }
}

function renderPads() {
  const grid = document.getElementById('padsGrid');
  const pads = getBankPads();
  const routeBar = document.getElementById('padRouteBadge');
  const hintEl = document.getElementById('padBankHint');
  if (currentBank === 'mix' || currentBank === 'a') {
    routeBar.className = 'route-bar route-seq1';
    routeBar.innerHTML = '<span>REC TARGET → SEQUENCER 1 (SAMPLE CHOP GRID)</span><span>SAMPLES ONLY</span>';
    hintEl.innerHTML = '<strong>Sample Chop Pads (Sequencer 1):</strong> Click or press <code>1-4 / Q-R / A-F / Z-V</code> to audition chops and set your paint brush. In <strong>● REC</strong> mode, hits record exclusively into the Sample Chop Grid.';
  } else if (currentBank === 'jam') {
    routeBar.className = 'route-bar route-seq2';
    routeBar.innerHTML = '<span>REC TARGET → SEQUENCER 2 (DRUM / BASS / DJ FX)</span><span>GROOVE ONLY</span>';
    hintEl.innerHTML = '<strong>Unified Drums + Bass + Scratch FX (Sequencer 2):</strong> <code>Z-V</code> Kick/Snare/Hat/Clap · <code>A-F</code> 4 Bass notes · <code>Q-R</code> Record Stop + Toms · <code>1-4</code> Baby/Chirp/Xfrm/Crab. Never overwrites your Sample Chop Grid.';
  } else {
    routeBar.className = 'route-bar route-split';
    routeBar.innerHTML = '<span>SPLIT TARGET → B1-B8: SEQ 1 · BASS/DJ: SEQ 2</span><span>AUTO-SEPARATED</span>';
    hintEl.innerHTML = '<strong>Stabs + DJ Bank:</strong> Top rows <code>Q-R / 1-4</code> (Sample B Stabs) record into <strong>Sequencer 1</strong>; bottom rows <code>Z-V / A-F</code> (DJ FX + Bass) record into <strong>Sequencer 2</strong>.';
  }
  grid.innerHTML = '';
  for (const padIndex of MPC_LAYOUT) {
    const p = pads[padIndex];
    const div = document.createElement('div');
    div.className = `pad type-${p.type} ${p.tok === selectedPadToken ? 'selected' : ''}`;
    div.dataset.pad = padIndex;
    div.innerHTML = `
      <div class="pad-top"><span>P${padIndex + 1}</span><span>[${KEY_MAP[padIndex].toUpperCase()}]</span></div>
      <div class="pad-id">${p.tok.toUpperCase()}</div>
      <div class="pad-sub">${p.label}</div>
    `;
    div.onmousedown = () => hitPad(padIndex);
    grid.appendChild(div);
  }
}

function pushUndo() {
  undoStack.push(JSON.stringify(patterns));
  if (undoStack.length > 30) undoStack.shift();
}

function renderGrid(activeStep = -1) {
  const el = document.getElementById('seqGrid');
  const pat = patterns[currentSec];
  el.innerHTML = '';
  for (let i = 0; i < 16; i++) {
    const tok = pat[i] || '-';
    const cls = tok.startsWith('A') ? 'type-a' : tok.startsWith('B') ? 'type-b' : 'rest';
    const d = document.createElement('div');
    d.className = `step ${cls} ${i % 8 === 0 ? 'bar-start' : ''} ${i === activeStep ? 'playing' : ''}`;
    d.innerHTML = `<div class="step-num">${i + 1}</div><div class="step-tok">${tok}</div>`;
    d.onclick = async () => {
      await initAudio();
      pushUndo();
      patterns[currentSec][i] = selectedPadToken;
      triggerToken(selectedPadToken);
      renderGrid(activeStep);
    };
    d.oncontextmenu = e => {
      e.preventDefault();
      pushUndo();
      patterns[currentSec][i] = '-';
      renderGrid(activeStep);
    };
    el.appendChild(d);
  }
}

// ---------- SEPARATE 16-STEP DRUM + DJ FX SEQUENCER UI ----------
function renderDrumSeq() {
  const wrap = document.getElementById('drumSeqGrid');
  wrap.innerHTML = '';

  // Header numbers 1..16
  const hdr = document.createElement('div');
  hdr.className = 'drum-row';
  hdr.innerHTML = `<div class="drum-lbl">STEP</div>` + Array.from({length: 16}, (_, i) => `<div class="dstep-hdr">${i + 1}</div>`).join('');
  wrap.appendChild(hdr);

  const lanes = [
    { key: 'kick', label: 'KICK', cls: 'on-kick' },
    { key: 'snare', label: 'SNARE', cls: 'on-snare' },
    { key: 'hihat', label: 'HI-HAT', cls: 'on-hihat' },
    { key: 'clap', label: 'CLAP', cls: 'on-clap' },
  ];

  for (const lane of lanes) {
    const row = document.createElement('div');
    row.className = 'drum-row';
    const lbl = document.createElement('div');
    lbl.className = 'drum-lbl';
    lbl.textContent = lane.label;
    row.appendChild(lbl);
    for (let s = 0; s < 16; s++) {
      const cell = document.createElement('div');
      const isOn = !!drumSeq[lane.key][s];
      cell.className = `dstep ${s % 4 === 0 ? 'beat-mark' : ''} ${isOn ? lane.cls : ''}`;
      cell.dataset.dstep = s;
      cell.textContent = isOn ? '●' : '';
      cell.onclick = async () => {
        await initAudio();
        drumSeq[lane.key][s] = drumSeq[lane.key][s] ? 0 : 1;
        if (drumSeq[lane.key][s]) triggerToken(lane.key);
        renderDrumSeq();
      };
      row.appendChild(cell);
    }
    wrap.appendChild(row);
  }

  // Row 5: Playable Bass Lane (cycles BS1 / BS2 / BS3 / BS4)
  const bsRow = document.createElement('div');
  bsRow.className = 'drum-row';
  const bsLbl = document.createElement('div');
  bsLbl.className = 'drum-lbl bs-lbl';
  bsLbl.textContent = 'BASS';
  bsRow.appendChild(bsLbl);
  for (let s = 0; s < 16; s++) {
    const cell = document.createElement('div');
    const code = drumSeq.bass[s] || '';
    cell.className = `dstep ${s % 4 === 0 ? 'beat-mark' : ''} ${code ? 'on-bass' : ''}`;
    cell.dataset.dstep = s;
    cell.textContent = code || '—';
    cell.onclick = async () => {
      await initAudio();
      const idx = BASS_CYCLE.indexOf(drumSeq.bass[s] || '');
      const next = BASS_CYCLE[(idx + 1) % BASS_CYCLE.length];
      drumSeq.bass[s] = next;
      if (next) triggerToken(next);
      renderDrumSeq();
    };
    cell.oncontextmenu = e => {
      e.preventDefault();
      drumSeq.bass[s] = '';
      renderDrumSeq();
    };
    bsRow.appendChild(cell);
  }
  wrap.appendChild(bsRow);

  // Row 6: DJ FX Lane (cycles BBY / CHR / XFR / CRB / STP)
  const fxRow = document.createElement('div');
  fxRow.className = 'drum-row';
  const fxLbl = document.createElement('div');
  fxLbl.className = 'drum-lbl fx-lbl';
  fxLbl.textContent = 'DJ FX';
  fxRow.appendChild(fxLbl);
  for (let s = 0; s < 16; s++) {
    const cell = document.createElement('div');
    const code = drumSeq.djfx[s] || '';
    cell.className = `dstep ${s % 4 === 0 ? 'beat-mark' : ''} ${code ? 'on-fx' : ''}`;
    cell.dataset.dstep = s;
    cell.textContent = code || '—';
    cell.onclick = async () => {
      await initAudio();
      const idx = FX_CYCLE.indexOf(drumSeq.djfx[s] || '');
      const next = FX_CYCLE[(idx + 1) % FX_CYCLE.length];
      drumSeq.djfx[s] = next;
      if (next) triggerDjFx(next);
      renderDrumSeq();
    };
    cell.oncontextmenu = e => {
      e.preventDefault();
      drumSeq.djfx[s] = '';
      renderDrumSeq();
    };
    fxRow.appendChild(cell);
  }
  wrap.appendChild(fxRow);
}

// ---------- AUTOMATIC 8 ROTATING SMALL DRUM FILLS + BIG CHORUS FILL ----------
function scheduleAutoFill(fillId, s16, time, isBig) {
  if (isBig) {
    // Big Chorus Lead-In Fill across steps 8..15 (beat 3 & 4 of Bar 8)
    const map = { 8: 'snare', 9: 'tom_hi', 10: 'snare', 11: 'tom_hi', 12: 'tom_mid', 13: 'snare', 14: 'tom_low', 15: 'kick' };
    if (map[s16]) triggerToken(map[s16], time);
    if (s16 === 14) triggerToken('clap', time);
    return;
  }
  // 8 Distinct Small Boom-Bap Fills on final beat (steps 12..15 of Bar 4)
  const fills = [
    { 12: 'snare', 13: 'snare', 14: 'tom_mid', 15: 'tom_low' },
    { 12: 'snare', 14: 'kick', 15: 'snare' },
    { 12: 'tom_hi', 13: 'tom_mid', 14: 'tom_low', 15: 'kick' },
    { 12: 'snare', 13: 'clap', 14: 'snare', 15: 'tom_low' },
    { 12: 'kick', 13: 'snare', 14: 'snare', 15: 'kick' },
    { 12: 'tom_hi', 13: 'snare', 14: 'tom_mid', 15: 'tom_low' },
    { 12: 'snare', 13: 'kick', 14: 'tom_hi', 15: 'tom_low' },
    { 12: 'clap', 13: 'snare', 14: 'kick', 15: 'snare' },
  ];
  const pat = fills[fillId % fills.length];
  if (pat[s16]) triggerToken(pat[s16], time);
}

// ---------- MASTER 16th-NOTE SCHEDULER (SAMPLES + SEPARATE DRUMS + DJ FX + AUTO FILLS + RESTS) ----------
function schedule16th(s16, bIdx, sampIdx, time, sixteenthSec) {
  if (countInLeft > 0) {
    if (s16 % 4 === 0) {
      playClick(time, countInLeft === 4);
      setLcd(`● COUNT-IN: ${5 - countInLeft} / 4 ...`);
      countInLeft--;
    }
    return;
  }

  const eighthSec = sixteenthSec * 2.0;
  const sampleOnly = (playbackMode === 'sample_only');

  // 1) SEQUENCER 1: SAMPLE CHOP SEQUENCER (fires on every 8th note = even 16th steps!)
  if (s16 % 2 === 0) {
    const tok = patterns[currentSec][sampIdx];
    triggerToken(tok, time, eighthSec * 1.15);

    // 2-bar Pete Rock filtered bass loop (only in Full Arrangement mode)
    if (!sampleOnly && sampIdx === 0 && bassBuf) {
      if (activeBassSource) { try { activeBassSource.stop(time); } catch {} }
      const bs = ctx.createBufferSource(); bs.buffer = bassBuf;
      bs.connect(bassBusGain); bs.start(time); bs.stop(time + eighthSec * 16);
      activeBassSource = bs;
    }

    const delayMs = Math.max(0, (time - ctx.currentTime) * 1000);
    setTimeout(() => {
      if (!isPlaying) return;
      document.querySelectorAll('.step').forEach((el, idx) => el.classList.toggle('playing', idx === sampIdx));
    }, delayMs);
  }

  // Metronome
  if (document.getElementById('chkClick').checked && s16 % 4 === 0) {
    playClick(time, s16 === 0);
  }

  // 2) SEQUENCER 2: SEPARATE DRUM, BASS & DJ FX SEQUENCER (suppressed cleanly in Sample Only mode!)
  const delayMs = Math.max(0, (time - ctx.currentTime) * 1000);
  if (sampleOnly) {
    setTimeout(() => {
      document.querySelectorAll('.dstep').forEach(el => el.classList.remove('playing'));
      document.getElementById('barBadge').textContent = `BAR ${bIdx + 1} / 8 · SAMPLE ONLY`;
    }, delayMs);
    return;
  }

  const swingDt = (s16 % 2 === 1) ? sixteenthSec * 0.14 : 0.0;
  const autoFills = document.getElementById('chkAutoFills').checked;
  const allowRests = document.getElementById('chkRests').checked;

  const isSmallFillBar = autoFills && (bIdx === 3);
  const isBigFillBar = autoFills && (bIdx === 7);
  const isRestWindow = allowRests && (bIdx === 5) && (s16 >= 12); // Brief dramatic drum drop on bar 6 beat 4!

  if (!isRestWindow) {
    if (isBigFillBar && s16 >= 8) {
      scheduleAutoFill(fillCursor, s16, time + swingDt, true);
    } else if (isSmallFillBar && s16 >= 12) {
      scheduleAutoFill(fillCursor, s16, time + swingDt, false);
    } else {
      if (drumSeq.kick[s16]) triggerToken('kick', time + swingDt);
      if (drumSeq.snare[s16]) triggerToken('snare', time + swingDt);
      if (drumSeq.hihat[s16]) triggerToken('hihat', time + swingDt);
      if (drumSeq.clap[s16]) triggerToken('clap', time + swingDt);
    }
  }

  // Playable Bass row (monophonic warm Pete Rock sub/bass)
  const bsCode = drumSeq.bass[s16];
  if (bsCode) triggerToken(bsCode, time + swingDt, sixteenthSec * 3.6);

  // DJ FX row (always fires unless DJ FX is muted)
  const fxCode = drumSeq.djfx[s16];
  if (fxCode) triggerDjFx(fxCode, time);

  // Highlight active 16th column & Bar status
  const barStatus = isBigFillBar && s16 >= 8 ? `BAR ${bIdx + 1}/8 · BIG FILL` :
                    isSmallFillBar && s16 >= 12 ? `BAR ${bIdx + 1}/8 · FILL #${(fillCursor % 8) + 1}` :
                    isRestWindow ? `BAR ${bIdx + 1}/8 · DRUM REST` : `BAR ${bIdx + 1} / 8`;
  setTimeout(() => {
    if (!isPlaying || playbackMode === 'sample_only') return;
    document.querySelectorAll('.dstep').forEach(el => el.classList.toggle('playing', +el.dataset.dstep === s16));
    document.getElementById('barBadge').textContent = barStatus;
  }, delayMs);
}

function scheduler() {
  const sixteenthSec = (60.0 / bpm) / 4.0;
  while (nextTickTime < ctx.currentTime + 0.12) {
    schedule16th(step16, barCount, sampleStepIdx, nextTickTime, sixteenthSec);
    nextTickTime += sixteenthSec;
    if (countInLeft === 0) {
      if (step16 % 2 === 0) sampleStepIdx = (sampleStepIdx + 1) % 16;
      step16 = (step16 + 1) % 16;
      if (step16 === 0) {
        if (barCount === 3) fillCursor = (fillCursor + 1) % 8;
        barCount = (barCount + 1) % 8;
      }
    } else {
      step16 = (step16 + 1) % 16;
    }
  }
  if (isPlaying) timerId = setTimeout(scheduler, 22);
}

async function startPlay(rec = false) {
  await initAudio();
  stopPlay();
  isPlaying = true;
  isRecording = rec;
  countInLeft = rec ? 4 : 0;
  step16 = 0; barCount = 0; sampleStepIdx = 0;
  nextTickTime = ctx.currentTime + 0.05;
  applyMutes();
  const modeTag = playbackMode === 'sample_only' ? 'SAMPLE ONLY' : 'FULL ARR';
  document.getElementById('playBtn').textContent = '⏸ Playing';
  document.getElementById('recBtn').classList.toggle('recording', rec);
  setLcd(rec ? `● REC ARMED [${modeTag}] — 4-BEAT COUNT-IN...` : `PLAYING ${currentSec.toUpperCase()} [${modeTag}] · ${bpm} BPM`);
  scheduler();
}

function stopPlay() {
  isPlaying = false; isRecording = false; countInLeft = 0;
  if (timerId) clearTimeout(timerId);
  [activeASource, activeBSource, activeBassSource, activeBassPadSource].forEach(s => { if (s) { try { s.stop(); } catch {} } });
  activeASource = activeBSource = activeBassSource = activeBassPadSource = null;
  applyMutes();
  document.getElementById('playBtn').textContent = '▶ Play Loop';
  document.getElementById('recBtn').classList.remove('recording');
  document.querySelectorAll('.step, .dstep').forEach(el => el.classList.remove('playing'));
  document.getElementById('barBadge').textContent = playbackMode === 'sample_only' ? 'BAR 1 / 8 · SAMPLE ONLY' : 'BAR 1 / 8';
  setLcd(`STOPPED · ${bpm} BPM · ${PRELOAD.key}`);
}

document.getElementById('playBtn').onclick = () => isPlaying ? stopPlay() : startPlay(false);
document.getElementById('recBtn').onclick = () => isRecording ? stopPlay() : startPlay(true);
document.getElementById('stopBtn').onclick = stopPlay;
document.getElementById('bpmInput').onchange = e => { bpm = Math.max(60, Math.min(170, +e.target.value || 87.8)); setLcd(`BPM SET TO ${bpm}`); };

document.querySelectorAll('.bank-btn').forEach(b => b.onclick = () => {
  currentBank = b.dataset.bank;
  document.querySelectorAll('.bank-btn').forEach(x => x.classList.toggle('active', x === b));
  renderPads();
});

document.querySelectorAll('.sec-btn').forEach(b => b.onclick = () => {
  currentSec = b.dataset.sec;
  document.querySelectorAll('.sec-btn').forEach(x => x.classList.toggle('active', x === b));
  renderGrid();
});

document.getElementById('undoBtn').onclick = () => {
  if (!undoStack.length) return;
  patterns = JSON.parse(undoStack.pop());
  renderGrid();
};
document.getElementById('clearBtn').onclick = () => {
  pushUndo();
  patterns[currentSec] = new Array(16).fill('-');
  renderGrid();
};

document.getElementById('presetBoomBapBtn').onclick = () => {
  drumSeq = JSON.parse(JSON.stringify(DEFAULT_DRUM_SEQ));
  renderDrumSeq();
  setLcd('LOADED CLASSIC BOOM-BAP DRUM + DJ PATTERN');
};
document.getElementById('clearDrumsBtn').onclick = () => {
  drumSeq = { kick: new Array(16).fill(0), snare: new Array(16).fill(0), hihat: new Array(16).fill(0), clap: new Array(16).fill(0), bass: new Array(16).fill(''), djfx: new Array(16).fill('') };
  renderDrumSeq();
  setLcd('CLEARED DRUM, BASS & DJ FX SEQUENCER');
};

// Auto-Flip New Intermingled Chop Arrangement
document.getElementById('autoFlipBtn').onclick = () => {
  pushUndo();
  const rA = () => 'A' + (1 + Math.floor(Math.random() * 16));
  const rB = () => 'B' + (1 + Math.floor(Math.random() * 8));
  patterns.verse_a = Array.from({length: 16}, (_, i) => (i % 4 === 3 || i === 6 || i === 13) ? rB() : `A${i + 1}`);
  patterns.verse_b = Array.from({length: 16}, (_, i) => (i % 2 === 0 && i % 4 !== 2) ? rB() : rA());
  patterns.hook = Array.from({length: 16}, (_, i) => (i % 2 === 1) ? rB() : ['A1','A2','A5','A6','A9','A10','A13','A11'][(i >> 1) % 8]);
  patterns.breakdown = Array.from({length: 16}, (_, i) => (i % 2 === 0) ? rB() : rA());
  renderGrid();
  setLcd('⚡ GENERATED FRESH INTERMINGLED MPC ARRANGEMENT!');
};

// Keyboard live play (1-4, Q-R, A-F, Z-V)
window.addEventListener('keydown', e => {
  if (e.repeat || ['INPUT','TEXTAREA'].includes(document.activeElement.tagName)) return;
  if (e.code === 'Space') { e.preventDefault(); isPlaying ? stopPlay() : startPlay(false); return; }
  const idx = KEY_MAP.indexOf(e.key.toLowerCase());
  if (idx >= 0) hitPad(idx);
});

// ---------- 4 CLIENT-SIDE DRAG & DROP AUDIO LOADERS ----------
function sliceAudioBuffer(buf, startSec, durSec, pitchSt = 0) {
  const rate = Math.pow(2, pitchSt / 12);
  const srcStart = Math.min(Math.max(0, buf.length - 512), Math.max(0, Math.floor(startSec * buf.sampleRate)));
  const srcLen = Math.min(buf.length - srcStart, Math.floor(durSec * buf.sampleRate));
  const outLen = Math.max(256, Math.floor(srcLen / rate));
  const out = ctx.createBuffer(buf.numberOfChannels, outLen, buf.sampleRate);
  for (let ch = 0; ch < buf.numberOfChannels; ch++) {
    const src = buf.getChannelData(ch);
    const dst = out.getChannelData(ch);
    for (let i = 0; i < outLen; i++) {
      const p = srcStart + i * rate;
      const i0 = Math.floor(p), f = p - i0;
      dst[i] = (src[i0] || 0) * (1 - f) + (src[i0 + 1] || 0) * f;
    }
    const fade = Math.min(180, outLen >> 2);
    for (let i = 0; i < fade; i++) { dst[i] *= i / fade; dst[outLen - 1 - i] *= i / fade; }
  }
  return out;
}

async function loadSongA(file) {
  await initAudio();
  setLcd(`SLICING SONG A: ${file.name}...`);
  const full = await decodeAb(await file.arrayBuffer());
  const startS = +document.getElementById('startA').value || Math.min(15, full.duration * 0.25);
  const pitchSt = +document.getElementById('pitchA').value || 0;
  const twoBarSec = (60.0 / bpm) * 8.0 * Math.pow(2, pitchSt / 12);
  const sliceSrcSec = twoBarSec / 16.0;
  for (let i = 0; i < 16; i++) {
    slicesA[i] = sliceAudioBuffer(full, startS + i * sliceSrcSec, sliceSrcSec, pitchSt);
  }
  bassBuf = null; // Derive live 140 Hz Pete Rock bass directly from the new Sample A chops!
  document.getElementById('fileALabel').textContent = `${file.name} (${pitchSt >= 0 ? '+' : ''}${pitchSt} st)`;
  setLcd(`LOADED SONG A -> 16 PADS + LIVE FILTERED BASS READY!`);
}

async function loadSongB(file) {
  await initAudio();
  setLcd(`EXTRACTING 8 STABS FROM: ${file.name}...`);
  const full = await decodeAb(await file.arrayBuffer());
  const pitchSt = +document.getElementById('pitchB').value || 0;
  const ch0 = full.getChannelData(0), sr = full.sampleRate;
  const win = Math.floor(sr * 0.08), hop = Math.floor(sr * 0.04);
  const peaks = [];
  for (let i = sr; i < Math.min(ch0.length - sr, sr * 120); i += hop) {
    let ePrev = 0, eCur = 0;
    for (let k = 0; k < win; k++) {
      ePrev += Math.abs(ch0[i - win + k] || 0);
      eCur += Math.abs(ch0[i + k] || 0);
    }
    const flux = eCur - ePrev * 1.15;
    if (flux > 0) peaks.push({ flux, sec: i / sr });
  }
  peaks.sort((a, b) => b.flux - a.flux);
  const picked = [];
  for (const pk of peaks) {
    if (picked.every(s => Math.abs(s - pk.sec) >= 2.2)) {
      picked.push(pk.sec);
      if (picked.length >= 8) break;
    }
  }
  while (picked.length < 8) picked.push(Math.min(Math.max(0.1, full.duration - 1), picked.length * 2.5 + 0.5));
  const stabDur = ((60.0 / bpm) * 0.72) * Math.pow(2, pitchSt / 12);
  for (let i = 0; i < 8; i++) stabsB[i] = sliceAudioBuffer(full, picked[i], stabDur, pitchSt);
  document.getElementById('fileBLabel').textContent = `${file.name} (8 stabs, ${pitchSt >= 0 ? '+' : ''}${pitchSt} st)`;
  setLcd(`EXTRACTED 8 WARM STABS FROM SONG B!`);
}

// 3. DRUM TRACK AUTO-SPLITTER (Marley Marl style onset + ZCR/low-ratio classifier!)
async function loadDrumTrack(file) {
  await initAudio();
  setLcd(`AUTO-SPLITTING DRUM TRACK: ${file.name}...`);
  const full = await decodeAb(await file.arrayBuffer());
  const ch0 = full.getChannelData(0), sr = full.sampleRate;
  const hop = Math.floor(sr * 0.015), win = Math.floor(sr * 0.025);
  const onsets = [];
  let prevRms = 0;
  for (let i = win; i < Math.min(ch0.length - Math.floor(sr * 0.35), sr * 90); i += hop) {
    let sumSq = 0;
    for (let k = 0; k < win; k++) sumSq += ch0[i + k] * ch0[i + k];
    const rms = Math.sqrt(sumSq / win);
    if (rms > 0.06 && rms > prevRms * 1.8) {
      const sec = i / sr;
      if (!onsets.length || (sec - onsets[onsets.length - 1].sec) >= 0.14) {
        // Measure ZCR & low-pass energy ratio over 80ms slice
        const evalLen = Math.min(Math.floor(sr * 0.08), ch0.length - i - 1);
        let zc = 0, lp = 0, lowE = 0, totE = 0;
        const alpha = 0.035; // ~250 Hz 1-pole LPF
        for (let k = 1; k < evalLen; k++) {
          const s = ch0[i + k];
          if ((s >= 0) !== (ch0[i + k - 1] >= 0)) zc++;
          lp += alpha * (s - lp);
          lowE += lp * lp;
          totE += s * s;
        }
        onsets.push({ sec, rms, zcr: zc / evalLen, lowRatio: lowE / (totE + 1e-9) });
      }
    }
    prevRms = rms * 0.7 + prevRms * 0.3;
  }

  if (onsets.length >= 2) {
    const byLow = [...onsets].sort((a, b) => (b.lowRatio * b.rms) - (a.lowRatio * a.rms));
    const byZcr = [...onsets].sort((a, b) => b.zcr - a.zcr);
    const byMid = [...onsets].sort((a, b) => (b.rms * (1 - Math.abs(b.zcr - 0.12) * 3)) - (a.rms * (1 - Math.abs(a.zcr - 0.12) * 3)));

    const kickPick = byLow[0];
    const hatPick = byZcr.find(o => o !== kickPick) || byZcr[0];
    const snarePick = byMid.find(o => o !== kickPick && o !== hatPick) || byMid[0];
    const clapPick = byMid.find(o => o !== kickPick && o !== hatPick && o !== snarePick) || snarePick;

    drumBufs.kick = sliceAudioBuffer(full, Math.max(0, kickPick.sec - 0.004), 0.34, 0);
    drumBufs.snare = sliceAudioBuffer(full, Math.max(0, snarePick.sec - 0.004), 0.28, 0);
    drumBufs.hihat = sliceAudioBuffer(full, Math.max(0, hatPick.sec - 0.003), 0.12, 0);
    drumBufs.clap = sliceAudioBuffer(full, Math.max(0, clapPick.sec - 0.004), 0.22, 0);
    document.getElementById('fileDrumsLabel').textContent = `${file.name} (Split: Kick/Snare/Hat/Clap)`;
    setLcd(`SPLIT ${onsets.length} HITS -> KICK, SNARE, HAT, CLAP LOADED!`);
  } else {
    setLcd(`COULD NOT DETECT DRUM HITS IN ${file.name}`);
  }
}

// 4. DJ SCRATCH VOCAL LOADER (Auto-trims silence to 12:00 cue point!)
async function loadDjVocal(file) {
  await initAudio();
  setLcd(`CUEING DJ VOCAL TO 12:00: ${file.name}...`);
  const full = await decodeAb(await file.arrayBuffer());
  const ch0 = full.getChannelData(0), sr = full.sampleRate;
  let peak = 0;
  for (let i = 0; i < ch0.length; i++) peak = Math.max(peak, Math.abs(ch0[i]));
  const thresh = peak * 0.06;
  let startIdx = 0;
  for (let i = 0; i < ch0.length; i++) {
    if (Math.abs(ch0[i]) >= thresh) { startIdx = Math.max(0, i - Math.floor(sr * 0.005)); break; }
  }
  const maxSamps = Math.min(ch0.length - startIdx, Math.floor(sr * 2.5));
  const out = ctx.createBuffer(1, Math.max(2048, maxSamps), sr);
  const dst = out.getChannelData(0);
  const norm = peak > 1e-4 ? (0.9 / peak) : 1.0;
  for (let i = 0; i < maxSamps; i++) dst[i] = ch0[startIdx + i] * norm;
  djVocalBuf = out;
  document.getElementById('fileVocalLabel').textContent = `${file.name} (12:00 Cued!)`;
  setLcd(`DJ SCRATCH VOCAL LOADED — FIRE BABY/CHIRP/XFRM/CRAB!`);
}

function wireDrop(zoneId, inputId, btnId, handler) {
  const z = document.getElementById(zoneId), inp = document.getElementById(inputId);
  document.getElementById(btnId).onclick = e => { e.stopPropagation(); inp.click(); };
  inp.onchange = () => { if (inp.files[0]) handler(inp.files[0]); };
  z.ondragover = e => { e.preventDefault(); z.classList.add('drag'); };
  z.ondragleave = () => z.classList.remove('drag');
  z.ondrop = e => { e.preventDefault(); z.classList.remove('drag'); if (e.dataTransfer.files[0]) handler(e.dataTransfer.files[0]); };
}
wireDrop('dropA', 'fileAInput', 'browseABtn', loadSongA);
wireDrop('dropB', 'fileBInput', 'browseBBtn', loadSongB);
wireDrop('dropDrums', 'fileDrumsInput', 'browseDrumsBtn', loadDrumTrack);
wireDrop('dropVocal', 'fileVocalInput', 'browseVocalBtn', loadDjVocal);

// ---------- EXPORT 2-BAR WAV LOOP (INCLUDES CUSTOM DRUMS, DJ FX, FILTERED STABS & MUTES!) ----------
function bufferToWavBlob(abuf) {
  const nCh = abuf.numberOfChannels, len = abuf.length, sr = abuf.sampleRate;
  const out = new ArrayBuffer(44 + len * nCh * 2);
  const v = new DataView(out);
  const wr = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  wr(0, 'RIFF'); v.setUint32(4, 36 + len * nCh * 2, true); wr(8, 'WAVE');
  wr(12, 'fmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, nCh, true);
  v.setUint32(24, sr, true); v.setUint32(28, sr * nCh * 2, true); v.setUint16(32, nCh * 2, true); v.setUint16(34, 16, true);
  wr(36, 'data'); v.setUint32(40, len * nCh * 2, true);
  let off = 44;
  for (let i = 0; i < len; i++) {
    for (let c = 0; c < nCh; c++) {
      const s = Math.max(-1, Math.min(1, abuf.getChannelData(c)[i]));
      v.setInt16(off, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
      off += 2;
    }
  }
  return new Blob([out], { type: 'audio/wav' });
}

document.getElementById('exportWavBtn').onclick = async () => {
  await initAudio();
  const sampleOnly = (playbackMode === 'sample_only');
  setLcd(sampleOnly ? 'RENDERING 2-BAR SAMPLE-ONLY WAV LOOP...' : 'RENDERING 2-BAR WAV LOOP...');
  const sixteenthSec = (60.0 / bpm) / 4.0;
  const eighthSec = sixteenthSec * 2.0;
  const totalSec = sixteenthSec * 32;
  const off = new OfflineAudioContext(2, Math.ceil(totalSec * ctx.sampleRate), ctx.sampleRate);

  const aG = off.createGain(); aG.gain.value = mutes.samples ? 0 : 0.90; aG.connect(off.destination);
  const bH = off.createBiquadFilter(); bH.type = 'highpass'; bH.frequency.value = +document.getElementById('sldHpf').value;
  const bL = off.createBiquadFilter(); bL.type = 'lowpass'; bL.frequency.value = +document.getElementById('sldLpf').value;
  const bG = off.createGain(); bG.gain.value = mutes.samples ? 0 : (+document.getElementById('sldVol').value / 100);
  bH.connect(bL); bL.connect(bG); bG.connect(off.destination);
  const dG = off.createGain(); dG.gain.value = (mutes.drums || sampleOnly) ? 0 : 0.88; dG.connect(off.destination);
  const djG = off.createGain(); djG.gain.value = (mutes.dj || sampleOnly) ? 0 : (+document.getElementById('sldDj').value / 100); djG.connect(off.destination);
  const bassF = off.createBiquadFilter(); bassF.type = 'lowpass'; bassF.frequency.value = 145;
  const bassG = off.createGain(); bassG.gain.value = (mutes.bass || sampleOnly) ? 0 : 0.76;
  bassF.connect(bassG); bassG.connect(off.destination);
  const chokeDepth = (+document.getElementById('sldChoke').value) / 100;

  for (let s32 = 0; s32 < 32; s32++) {
    const t = s32 * sixteenthSec;
    const s16 = s32 % 16;
    const swingDt = (s16 % 2 === 1) ? sixteenthSec * 0.14 : 0.0;

    if (s32 % 2 === 0 && !mutes.samples) {
      const tok = (patterns[currentSec][s32 >> 1] || '-').toUpperCase();
      if (tok.startsWith('A')) {
        const buf = slicesA[parseInt(tok.slice(1)) - 1];
        if (buf) {
          const n = off.createBufferSource(); n.buffer = buf; n.connect(aG); n.start(t); n.stop(t + eighthSec * 1.05);
          aG.gain.setValueAtTime(0.90, t);
          if (!bassBuf && !mutes.bass && !sampleOnly) {
            const bn = off.createBufferSource(); bn.buffer = buf; bn.connect(bassF); bn.start(t); bn.stop(t + eighthSec * 1.05);
          }
        }
      } else if (tok.startsWith('B')) {
        const buf = stabsB[parseInt(tok.slice(1)) - 1];
        if (buf) {
          const n = off.createBufferSource(); n.buffer = buf; n.connect(bH); n.start(t);
          aG.gain.setValueAtTime(0.90 * (1 - chokeDepth), t);
        }
      }
    }

    if (!sampleOnly && !mutes.drums) {
      ['kick','snare','hihat','clap'].forEach(k => {
        if (drumSeq[k][s16] && drumBufs[k]) {
          const n = off.createBufferSource(); n.buffer = drumBufs[k]; n.connect(dG); n.start(t + swingDt);
        }
      });
    }

    if (!sampleOnly && !mutes.bass && drumSeq.bass[s16]) {
      const bIdx = Math.max(0, Math.min(3, parseInt(drumSeq.bass[s16].slice(2)) - 1));
      if (bassNoteBufs[bIdx]) {
        const bn = off.createBufferSource(); bn.buffer = bassNoteBufs[bIdx]; bn.connect(bassG); bn.start(t + swingDt); bn.stop(t + swingDt + sixteenthSec * 3.6);
      }
    }

    if (!sampleOnly && !mutes.dj && drumSeq.djfx[s16]) {
      triggerDjFx(drumSeq.djfx[s16], t, off, djG);
    }
  }

  if (!sampleOnly && !mutes.bass && bassBuf) {
    const bn = off.createBufferSource(); bn.buffer = bassBuf; bn.connect(bassG); bn.start(0);
  }

  const rendered = await off.startRendering();
  const url = URL.createObjectURL(bufferToWavBlob(rendered));
  const a = document.createElement('a'); a.href = url; a.download = `${PRELOAD.slug}_${currentSec}${sampleOnly ? '_sample_only' : ''}_v2_loop.wav`; a.click();
  setLcd(`EXPORTED ${a.download}!`);
};

// ---------- COPY SETTINGS FOR FULL 3-MIN BOT MASTERING ----------
document.getElementById('copyBotBtn').onclick = async () => {
  const out = {
    project: PRELOAD.slug,
    bpm,
    playback_mode: playbackMode,
    mutes,
    auto_fills: document.getElementById('chkAutoFills').checked,
    drum_rests: document.getElementById('chkRests').checked,
    stab_filter: {
      hpf_hz: +document.getElementById('sldHpf').value,
      lpf_hz: +document.getElementById('sldLpf').value,
      level_pct: +document.getElementById('sldVol').value,
      room_pct: +document.getElementById('sldRoom').value,
      choke_pct: +document.getElementById('sldChoke').value,
      dj_level_pct: +document.getElementById('sldDj').value,
    },
    patterns,
    drum_sequencer: drumSeq,
  };
  const txt = 'Render full 3-min beat with these SAM-PLER v2.0 settings:\n```json\n' + JSON.stringify(out, null, 2) + '\n```';
  try {
    await navigator.clipboard.writeText(txt);
    setLcd('COPIED! PASTE INTO CHAT TO MASTER FULL 3-MIN TRACK');
  } catch {
    prompt('Copy and paste into chat:', txt);
  }
};

renderPads();
renderGrid();
renderDrumSeq();
</script>
</body>
</html>
"""
    return template.replace("__TITLE__", title_slug).replace("__PAYLOAD__", payload_json)


def build_mpc_studio(project_dir: Path, out_html: Path | None = None) -> Path:
    proj = json.loads((project_dir / "project.json").read_text(encoding="utf-8"))
    chops_dir = project_dir / "chops"
    oneshots_dir = project_dir / "oneshots"
    manifest = json.loads((chops_dir / "manifest.json").read_text(encoding="utf-8")) if (chops_dir / "manifest.json").exists() else {}

    bpm = float(manifest.get("target_bpm") or proj["dsp"].get("target_bpm") or proj.get("bpm", 88))
    key_label = manifest.get("pitched_key", {}).get("label", "F# major")

    slices_a: List[str] = []
    for i in range(1, 17):
        p = chops_dir / f"slice_{i:02d}.wav"
        slices_a.append(_wav_to_b64_mp3(p, bitrate="96k") if p.exists() else "")

    stabs_b: List[str] = []
    for i in range(1, 9):
        p = chops_dir / f"stab_{i:02d}.wav"
        stabs_b.append(_wav_to_b64_mp3(p, bitrate="96k") if p.exists() else "")

    drums_b64 = _load_drums_b64(oneshots_dir)
    bass_b64 = _wav_to_b64_mp3(chops_dir / "verse_bass.wav", bitrate="96k") if (chops_dir / "verse_bass.wav").exists() else ""

    patterns = {
        "verse_a": proj["dsp"].get("intermingle_verse_a", [
            "A1", "A2", "A3", "B1", "A5", "A6", "B2", "A8",
            "A9", "A10", "B3", "A12", "A13", "B4", "A15", "B5",
        ]),
        "verse_b": proj["dsp"].get("intermingle_verse_b", [
            "B1", "A2", "B2", "A4", "A5", "B3", "A7", "B4",
            "B5", "A10", "B6", "A12", "A13", "A14", "B7", "B8",
        ]),
        "hook": proj["dsp"].get("intermingle_hook", [
            "A1", "B1", "A2", "B2", "A5", "A6", "B3", "B4",
            "A9", "B5", "A10", "B6", "A13", "B7", "A11", "B8",
        ]),
        "breakdown": proj["dsp"].get("intermingle_breakdown", [
            "B1", "A1", "B2", "A3", "B3", "A5", "B4", "A7",
            "B5", "A9", "B6", "A11", "B7", "A13", "B8", "A15",
        ]),
    }

    intro_prov = proj.get("provenance", {}).get("intro", "Sample B")
    payload = {
        "slug": proj.get("slug", "vibe-beat"),
        "label": proj.get("label", "SAM-PLER v2.0 Studio"),
        "bpm": round(bpm, 2),
        "key": key_label,
        "sample_a_name": Path(manifest.get("source_audio", "Sample A")).name,
        "sample_b_name": Path(intro_prov).name if not intro_prov.startswith("Sample B") else "Copper Staircase.mp3",
        "slices_a": slices_a,
        "stabs_b": stabs_b,
        "drums": drums_b64,
        "bass_loop": bass_b64,
        "patterns": patterns,
    }

    dest = out_html or (project_dir / "mpc_studio.html")
    dest.write_text(_render_html(payload), encoding="utf-8")
    return dest


def build_standalone_web(out_html: Path, drum_kit_dir: Path | None = None, bpm: float = 88.0) -> Path:
    drums_b64 = _load_drums_b64(drum_kit_dir) if (drum_kit_dir and drum_kit_dir.exists()) else {}
    payload = {
        "slug": "SAM-PLER-Web",
        "label": "SAM-PLER v2.0 Web Studio",
        "bpm": bpm,
        "key": "F# minor (Starter Kit)",
        "sample_a_name": "Starter Soul Rhodes (Drop Song A to replace)",
        "sample_b_name": "Starter Harp Plucks (Drop Song B to replace)",
        "slices_a": [],
        "stabs_b": [],
        "drums": drums_b64,
        "bass_loop": "",
        "patterns": {
            "verse_a": ["A1", "A2", "A3", "B1", "A5", "A6", "B2", "A8", "A9", "A10", "B3", "A12", "A13", "B4", "A15", "B5"],
            "verse_b": ["B1", "A2", "B2", "A4", "A5", "B3", "A7", "B4", "B5", "A10", "B6", "A12", "A13", "A14", "B7", "B8"],
            "hook": ["A1", "B1", "A2", "B2", "A5", "A6", "B3", "B4", "A9", "B5", "A10", "B6", "A13", "B7", "A11", "B8"],
            "breakdown": ["B1", "A1", "B2", "A3", "B3", "A5", "B4", "A7", "B5", "A9", "B6", "A11", "B7", "A13", "B8", "A15"],
        },
    }
    out_html.write_text(_render_html(payload), encoding="utf-8")
    return out_html


def main() -> None:
    p = argparse.ArgumentParser(description="Build SAM-PLER v2.0 16-Pad MPC Vibe Studio HTML")
    p.add_argument("--project", default=None, help="Project folder with project.json and chops/")
    p.add_argument("--standalone", action="store_true", help="Build clean standalone web app (index.html)")
    p.add_argument("--drum-kit", default=None, help="Optional drum kit folder to embed in standalone mode")
    p.add_argument("--bpm", type=float, default=88.0)
    p.add_argument("--out", default=None)
    args = p.parse_args()

    if args.standalone:
        out_p = Path(args.out or "index.html")
        kit_p = Path(args.drum_kit) if args.drum_kit else None
        out = build_standalone_web(out_p, kit_p, bpm=args.bpm)
    else:
        if not args.project:
            raise SystemExit("Provide --project <dir> or --standalone")
        out = build_mpc_studio(Path(args.project), Path(args.out) if args.out else None)

    print(json.dumps({"mpc_studio_html": str(out.resolve()), "size_kb": round(out.stat().st_size / 1024.0, 1)}, indent=2))


if __name__ == "__main__":
    main()
