#!/usr/bin/env python3
"""
Builds the self-contained interactive 16-Pad MPC Studio HTML app (mpc_studio.html)
pre-loaded with a project's 16 Sample A chops, 8 warm-filtered Sample B stabs,
Pete Rock filtered bass, and Signature Drum Kit — while also supporting live
drag-and-drop loading of ANY new songs directly in the browser, live stab EQ/filtering,
interactive 16-step grid editing, live quantized pad recording, WAV loop export,
and 1-click JSON export back to engine.py for full 3-minute mastering.
"""

from __future__ import annotations

import argparse
import base64
import json
import subprocess
import shutil
from pathlib import Path
from typing import Dict, List


def _wav_to_b64_mp3(wav_path: Path, bitrate: str = "96k") -> str:
    if not wav_path.exists():
        return ""
    mp3_p = wav_path.with_suffix(".mpc.mp3")
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        subprocess.run(
            [ffmpeg, "-y", "-loglevel", "error", "-i", str(wav_path), "-codec:a", "libmp3lame", "-b:a", bitrate, str(mp3_p)],
            check=True,
        )
        data = mp3_p.read_bytes()
        try:
            mp3_p.unlink()
        except Exception:
            pass
        return base64.b64encode(data).decode("ascii")
    return base64.b64encode(wav_path.read_bytes()).decode("ascii")


def build_mpc_studio(project_dir: Path, out_html: Path | None = None) -> Path:
    proj = json.loads((project_dir / "project.json").read_text(encoding="utf-8"))
    chops_dir = project_dir / "chops"
    oneshots_dir = project_dir / "oneshots"
    manifest = json.loads((chops_dir / "manifest.json").read_text(encoding="utf-8")) if (chops_dir / "manifest.json").exists() else {}

    bpm = float(manifest.get("target_bpm") or proj["dsp"].get("target_bpm") or proj.get("bpm", 88))
    key_label = manifest.get("pitched_key", {}).get("label", "F# major")

    # Embed 16 Sample A slices (tiny ~0.34s each -> ~6 KB each as MP3!)
    slices_a: List[str] = []
    for i in range(1, 17):
        p = chops_dir / f"slice_{i:02d}.wav"
        slices_a.append(_wav_to_b64_mp3(p, bitrate="96k") if p.exists() else "")

    # Embed 8 Sample B stabs (tiny ~0.5s each -> ~8 KB each as MP3!)
    stabs_b: List[str] = []
    for i in range(1, 9):
        p = chops_dir / f"stab_{i:02d}.wav"
        stabs_b.append(_wav_to_b64_mp3(p, bitrate="96k") if p.exists() else "")

    # Embed Signature Drum Kit one-shots
    drums_b64: Dict[str, str] = {}
    for hit in ["kick", "snare", "hihat", "clap", "tom_hi", "tom_mid", "tom_low"]:
        p = oneshots_dir / f"{hit}.wav"
        if p.exists():
            drums_b64[hit] = _wav_to_b64_mp3(p, bitrate="96k")

    # Embed 2-bar Pete Rock filtered bass loop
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

    payload = {
        "slug": proj.get("slug", "vibe-beat"),
        "label": proj.get("label", "Vibe Sampling MPC Studio"),
        "bpm": round(bpm, 2),
        "key": key_label,
        "sample_a_name": Path(manifest.get("source_audio", "Sample A")).name,
        "sample_b_name": Path(proj.get("provenance", {}).get("intro", "Sample B")).name if not proj.get("provenance", {}).get("intro", "").startswith("Sample B") else "Copper Staircase.mp3",
        "slices_a": slices_a,
        "stabs_b": stabs_b,
        "drums": drums_b64,
        "bass_loop": bass_b64,
        "patterns": patterns,
    }

    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>MPC-16 VIBE STUDIO — {payload['slug']}</title>
<style>
  :root {{
    --bg: #0e1015; --chassis: #191d26; --panel: #12151c; --border: #2c3345;
    --text: #eef2ff; --muted: #8d97ad; --amber: #f59e0b; --cyan: #38bdf8;
    --red: #ef4444; --green: #10b981; --purple: #a855f7;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--bg); color: var(--text); font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; padding: 14px; }}
  .studio {{ max-width: 1180px; margin: 0 auto; background: var(--chassis); border: 2px solid var(--border); border-radius: 14px; padding: 16px; box-shadow: 0 20px 50px rgba(0,0,0,0.55); }}
  .topbar {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; border-bottom: 1px solid var(--border); padding-bottom: 12px; margin-bottom: 14px; }}
  .brand {{ font-size: 18px; font-weight: 800; letter-spacing: 0.08em; color: var(--amber); }}
  .lcd {{ background: #0a1914; border: 2px solid #1c3d32; border-radius: 6px; padding: 8px 14px; color: #34d399; font-size: 12px; min-width: 280px; box-shadow: inset 0 0 14px rgba(16,185,129,0.22); }}
  .transport {{ display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }}
  button {{ background: #232938; color: var(--text); border: 1px solid #394258; border-radius: 6px; padding: 7px 12px; cursor: pointer; font-family: inherit; font-size: 12px; font-weight: 600; transition: 0.1s; }}
  button:hover {{ border-color: #64748b; background: #2b3346; }}
  button.play {{ background: var(--green); color: #052014; border-color: var(--green); }}
  button.rec {{ background: #3b181b; color: #fca5a5; border-color: var(--red); }}
  button.rec.recording {{ background: var(--red); color: #fff; animation: pulse 0.7s infinite; }}
  button.accent {{ background: var(--amber); color: #161002; border-color: var(--amber); }}
  button.active {{ background: var(--cyan); color: #051924; border-color: var(--cyan); }}
  @keyframes pulse {{ 0%,100% {{ opacity: 1; }} 50% {{ opacity: 0.55; }} }}

  .main-grid {{ display: grid; grid-template-columns: 420px 1fr; gap: 16px; align-items: start; }}
  @media (max-width: 920px) {{ .main-grid {{ grid-template-columns: 1fr; }} }}

  .card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 12px; margin-bottom: 12px; }}
  .card-h {{ font-size: 12px; font-weight: 700; color: var(--muted); text-transform: uppercase; letter-spacing: 0.06em; margin-bottom: 10px; display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }}

  /* 16-PAD MPC HARDWARE MATRIX */
  .pads-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; }}
  .pad {{
    aspect-ratio: 1 / 1; background: linear-gradient(145deg, #272d3d, #1c202c);
    border: 2px solid #3c455c; border-radius: 8px; padding: 8px;
    display: flex; flex-direction: column; justify-content: space-between;
    cursor: pointer; user-select: none; position: relative; transition: transform 0.05s, box-shadow 0.08s;
  }}
  .pad:hover {{ border-color: #64748b; }}
  .pad.type-a {{ border-color: rgba(245, 158, 11, 0.55); }}
  .pad.type-b {{ border-color: rgba(56, 189, 248, 0.55); }}
  .pad.type-d {{ border-color: rgba(239, 68, 68, 0.55); }}
  .pad.selected {{ box-shadow: 0 0 0 2px #fff inset; }}
  .pad.hit {{ transform: scale(0.95); }}
  .pad.type-a.hit {{ background: var(--amber); color: #111; box-shadow: 0 0 18px rgba(245,158,11,0.75); }}
  .pad.type-b.hit {{ background: var(--cyan); color: #051621; box-shadow: 0 0 18px rgba(56,189,248,0.75); }}
  .pad.type-d.hit {{ background: var(--red); color: #fff; box-shadow: 0 0 18px rgba(239,68,68,0.75); }}
  .pad-top {{ display: flex; justify-content: space-between; font-size: 10px; opacity: 0.78; }}
  .pad-id {{ font-size: 16px; font-weight: 800; text-align: center; }}
  .pad-sub {{ font-size: 10px; text-align: center; opacity: 0.85; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}

  /* DROP ZONES */
  .drops {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
  @media (max-width: 600px) {{ .drops {{ grid-template-columns: 1fr; }} }}
  .dropzone {{
    border: 2px dashed #3e4860; border-radius: 8px; padding: 10px; text-align: center;
    background: #0e1118; cursor: pointer; transition: 0.15s;
  }}
  .dropzone.drag {{ border-color: var(--amber); background: rgba(245,158,11,0.08); }}
  .drop-title {{ font-size: 12px; font-weight: 700; margin-bottom: 4px; }}
  .drop-file {{ font-size: 11px; color: var(--green); margin-bottom: 6px; word-break: break-all; }}
  .mini-row {{ display: flex; gap: 6px; justify-content: center; flex-wrap: wrap; align-items: center; margin-top: 6px; font-size: 11px; color: var(--muted); }}
  input[type=number] {{ width: 58px; background: #181d28; color: var(--text); border: 1px solid var(--border); border-radius: 4px; padding: 3px 5px; font-family: inherit; font-size: 11px; }}

  /* KNOBS / SLIDERS */
  .sliders {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(125px, 1fr)); gap: 10px; }}
  .knob {{ background: #0e1118; border: 1px solid var(--border); border-radius: 6px; padding: 8px; font-size: 11px; }}
  .knob label {{ display: flex; justify-content: space-between; color: var(--muted); margin-bottom: 4px; }}
  .knob span {{ color: var(--cyan); font-weight: 700; }}
  .knob input[type=range] {{ width: 100%; accent-color: var(--cyan); }}

  /* 16-STEP ARRANGEMENT GRID */
  .sec-tabs {{ display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 10px; }}
  .seq-grid {{ display: grid; grid-template-columns: repeat(8, 1fr); gap: 6px; }}
  @media (max-width: 640px) {{ .seq-grid {{ grid-template-columns: repeat(4, 1fr); }} }}
  .step {{
    background: #181d28; border: 2px solid #2b3347; border-radius: 6px; padding: 8px 4px;
    text-align: center; cursor: pointer; user-select: none; position: relative;
  }}
  .step.bar-start {{ border-top: 3px solid var(--amber); }}
  .step.type-a {{ background: rgba(245, 158, 11, 0.16); border-color: rgba(245, 158, 11, 0.65); }}
  .step.type-b {{ background: rgba(56, 189, 248, 0.18); border-color: rgba(56, 189, 248, 0.72); }}
  .step.rest {{ opacity: 0.45; }}
  .step.playing {{ box-shadow: 0 0 0 2px #fff, 0 0 14px rgba(255,255,255,0.45); transform: translateY(-1px); }}
  .step-num {{ font-size: 9px; color: var(--muted); }}
  .step-tok {{ font-size: 14px; font-weight: 800; margin-top: 2px; }}

  .toggle-row {{ display: flex; gap: 10px; flex-wrap: wrap; align-items: center; font-size: 12px; color: var(--muted); margin-top: 10px; }}
  .toggle-row label {{ display: flex; align-items: center; gap: 5px; cursor: pointer; }}
  .export-bar {{ display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; }}
  .hint {{ font-size: 11px; color: var(--muted); line-height: 1.45; margin-top: 8px; }}
</style>
</head>
<body>
<div class="studio">
  <div class="topbar">
    <div>
      <div class="brand">AKAI-STYLE MPC-16 · VIBE SAMPLING STUDIO</div>
      <div style="font-size:11px;color:var(--muted);margin-top:2px;">Drop in 2 songs · Chop & Filter Stabs · Edit Grid · Record Live on 16 Pads</div>
    </div>
    <div class="lcd" id="lcd">READY · <span id="lcdInfo"></span></div>
    <div class="transport">
      <button id="playBtn" class="play">▶ Play Loop</button>
      <button id="recBtn" class="rec">● REC Pads</button>
      <button id="stopBtn">■ Stop</button>
      <label style="font-size:11px;color:var(--muted);">BPM <input type="number" id="bpmInput" min="60" max="170" step="0.1" /></label>
    </div>
  </div>

  <div class="main-grid">
    <!-- LEFT: 16 HARDWARE PADS -->
    <div>
      <div class="card">
        <div class="card-h">
          <span>16 MPC PADS (Keys: 1-4 · Q-R · A-F · Z-V)</span>
          <div style="display:flex;gap:4px;">
            <button class="bank-btn active" data-bank="mix">A+B Mix</button>
            <button class="bank-btn" data-bank="a">All A (16)</button>
            <button class="bank-btn" data-bank="b">Stabs+Drums</button>
          </div>
        </div>
        <div class="pads-grid" id="padsGrid"></div>
        <div class="hint">
          <strong>Tap pads</strong> to audition or select a brush for the grid. In <strong>● REC</strong> mode, your live hits quantize right onto the 16-step grid after a 4-beat count-in!
        </div>
      </div>

      <div class="card">
        <div class="card-h">
          <span>Sample B Stab Filter & Mixing (Live DSP)</span>
          <button id="resetFilterBtn">Reset Warm</button>
        </div>
        <div class="sliders">
          <div class="knob"><label>Stab HPF <span id="valHpf">320 Hz</span></label><input id="sldHpf" type="range" min="100" max="800" step="10" value="320" /></div>
          <div class="knob"><label>Stab LPF <span id="valLpf">3800 Hz</span></label><input id="sldLpf" type="range" min="1200" max="9000" step="100" value="3800" /></div>
          <div class="knob"><label>Stab Level <span id="valVol">82%</span></label><input id="sldVol" type="range" min="0" max="140" step="2" value="82" /></div>
          <div class="knob"><label>Room Glue <span id="valRoom">26%</span></label><input id="sldRoom" type="range" min="0" max="60" step="2" value="26" /></div>
          <div class="knob"><label>A Choke <span id="valChoke">65%</span></label><input id="sldChoke" type="range" min="0" max="95" step="5" value="65" /></div>
        </div>
      </div>
    </div>

    <!-- RIGHT: DROP ZONES + 16-STEP GRID EDITOR -->
    <div>
      <div class="card">
        <div class="card-h">
          <span>Drop In Song Samples (Instant Browser Chop & Auto-Stab)</span>
          <button id="autoFlipBtn" class="accent">⚡ Auto-Flip New Arrangement</button>
        </div>
        <div class="drops">
          <div class="dropzone" id="dropA">
            <div class="drop-title" style="color:var(--amber);">SAMPLE A — Main Song (16 Chops)</div>
            <div class="drop-file" id="fileALabel"></div>
            <input type="file" id="fileAInput" accept="audio/*" style="display:none;" />
            <div class="mini-row">
              Start(s)<input type="number" id="startA" value="0" step="0.5" min="0" />
              Pitch(st)<input type="number" id="pitchA" value="3" step="1" min="-6" max="6" />
              <button id="browseABtn">Load Song A</button>
            </div>
          </div>
          <div class="dropzone" id="dropB">
            <div class="drop-title" style="color:var(--cyan);">SAMPLE B — Stab Song (8 Auto-Stabs)</div>
            <div class="drop-file" id="fileBLabel"></div>
            <input type="file" id="fileBInput" accept="audio/*" style="display:none;" />
            <div class="mini-row">
              Pitch(st)<input type="number" id="pitchB" value="1" step="1" min="-6" max="6" />
              <button id="browseBBtn">Load Song B</button>
            </div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-h">
          <span>16-Step Intermingled Chop Grid (2 Bars · Click Step to Paint Selected Pad: <strong id="brushBadge" style="color:#fff;">B1</strong>)</span>
          <div style="display:flex;gap:6px;">
            <button id="undoBtn">Undo</button>
            <button id="clearBtn">Clear</button>
          </div>
        </div>
        <div class="sec-tabs" id="secTabs">
          <button class="sec-btn active" data-sec="verse_a">Verse A (Bars 1-8)</button>
          <button class="sec-btn" data-sec="verse_b">Verse B (Bars 9-16)</button>
          <button class="sec-btn" data-sec="hook">Hook / Chorus</button>
          <button class="sec-btn" data-sec="breakdown">Breakdown</button>
        </div>
        <div class="seq-grid" id="seqGrid"></div>
        <div class="toggle-row">
          <label><input type="checkbox" id="chkDrums" checked /> Signature Boom-Bap Drums</label>
          <label><input type="checkbox" id="chkBass" checked /> Pete Rock Filtered Bass</label>
          <label><input type="checkbox" id="chkClick" /> Metronome Click</label>
          <span style="margin-left:auto;font-size:11px;">Right-click any step for Rest (—)</span>
        </div>
        <div class="export-bar">
          <button id="exportWavBtn" class="play">⬇ Export 2-Bar WAV Loop</button>
          <button id="copyBotBtn" class="accent">📋 Copy Arrangement + Filter Settings for Bot</button>
        </div>
        <div class="hint">
          Paste the copied settings back into chat anytime and I'll render the full <strong>3-minute mastered track</strong> with your exact custom pad grids, stab filters, 8 varied drum fills, drum rests, and DJ Premier chorus scratches.
        </div>
      </div>
    </div>
  </div>
</div>

<script>
const PRELOAD = {json.dumps(payload)};

const AudioCtx = window.AudioContext || window.webkitAudioContext;
let ctx = null;
let stabHpf = null, stabLpf = null, stabGain = null, stabWet = null, stabDry = null, convolver = null;
let aMasterGain = null, bMasterGain = null, drumGain = null, bassGain = null;

let slicesA = new Array(16).fill(null);
let stabsB = new Array(8).fill(null);
let drumBufs = {{}};
let bassBuf = null;
let loadedPreload = false;

let bpm = PRELOAD.bpm || 87.8;
let currentBank = 'mix';
let currentSec = 'verse_a';
let selectedPadToken = 'B1';
let patterns = JSON.parse(JSON.stringify(PRELOAD.patterns));
let undoStack = [];

let isPlaying = false, isRecording = false, countInLeft = 0;
let stepIdx = 0, nextStepTime = 0, timerId = null;
let activeASource = null;

const KEY_MAP = ['z','x','c','v','a','s','d','f','q','w','e','r','1','2','3','4']; // Pad 1..16 (bottom-left to top-right!)
// Display order top-to-bottom like real MPC: [13,14,15,16, 9,10,11,12, 5,6,7,8, 1,2,3,4]
const MPC_LAYOUT = [12,13,14,15, 8,9,10,11, 4,5,6,7, 0,1,2,3];

document.getElementById('bpmInput').value = bpm;
document.getElementById('fileALabel').textContent = PRELOAD.sample_a_name;
document.getElementById('fileBLabel').textContent = PRELOAD.sample_b_name;
document.getElementById('lcdInfo').textContent = `${{bpm}} BPM · ${{PRELOAD.key}}`;

function setLcd(msg) {{ document.getElementById('lcd').textContent = msg; }}

function b64ToAb(b64) {{
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes.buffer;
}}

function decodeAb(ab) {{
  return new Promise((res, rej) => {{
    const p = ctx.decodeAudioData(ab.slice(0), res, rej);
    if (p && p.then) p.then(res, rej);
  }});
}}

function makeRoomIR(audioCtx, decaySec = 0.22) {{
  const len = Math.floor(audioCtx.sampleRate * decaySec);
  const ir = audioCtx.createBuffer(2, len, audioCtx.sampleRate);
  for (let ch = 0; ch < 2; ch++) {{
    const d = ir.getChannelData(ch);
    for (let i = 0; i < len; i++) {{
      d[i] = (Math.random() * 2 - 1) * Math.exp(-i / (len * 0.28));
    }}
  }}
  return ir;
}}

async function initAudio() {{
  if (!ctx) {{
    ctx = new AudioCtx();
    aMasterGain = ctx.createGain(); aMasterGain.gain.value = 0.90; aMasterGain.connect(ctx.destination);
    drumGain = ctx.createGain(); drumGain.gain.value = 0.88; drumGain.connect(ctx.destination);
    bassGain = ctx.createGain(); bassGain.gain.value = 0.72; bassGain.connect(ctx.destination);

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
    updateFilters();
  }}
  if (ctx.state === 'suspended') await ctx.resume();
  if (!loadedPreload) {{
    loadedPreload = true;
    setLcd('LOADING TRACK 1 PADS...');
    for (let i = 0; i < 16; i++) if (PRELOAD.slices_a[i]) slicesA[i] = await decodeAb(b64ToAb(PRELOAD.slices_a[i]));
    for (let i = 0; i < 8; i++) if (PRELOAD.stabs_b[i]) stabsB[i] = await decodeAb(b64ToAb(PRELOAD.stabs_b[i]));
    for (const [k, v] of Object.entries(PRELOAD.drums || {{}})) if (v) drumBufs[k] = await decodeAb(b64ToAb(v));
    if (PRELOAD.bass_loop) bassBuf = await decodeAb(b64ToAb(PRELOAD.bass_loop));
    setLcd(`READY · ${{bpm}} BPM · ${{PRELOAD.key}} · 16 A + 8 B LOADED`);
  }}
}}

function updateFilters() {{
  const hpf = +document.getElementById('sldHpf').value;
  const lpf = +document.getElementById('sldLpf').value;
  const vol = +document.getElementById('sldVol').value / 100;
  const room = +document.getElementById('sldRoom').value / 100;
  const choke = +document.getElementById('sldChoke').value;
  document.getElementById('valHpf').textContent = hpf + ' Hz';
  document.getElementById('valLpf').textContent = lpf + ' Hz';
  document.getElementById('valVol').textContent = Math.round(vol * 100) + '%';
  document.getElementById('valRoom').textContent = Math.round(room * 100) + '%';
  document.getElementById('valChoke').textContent = choke + '%';
  if (stabHpf) stabHpf.frequency.setTargetAtTime(hpf, ctx.currentTime, 0.01);
  if (stabLpf) stabLpf.frequency.setTargetAtTime(lpf, ctx.currentTime, 0.01);
  if (stabGain) stabGain.gain.setTargetAtTime(vol, ctx.currentTime, 0.01);
  if (stabWet) stabWet.gain.setTargetAtTime(room, ctx.currentTime, 0.01);
  if (stabDry) stabDry.gain.setTargetAtTime(1.0 - room * 0.5, ctx.currentTime, 0.01);
}}
['sldHpf','sldLpf','sldVol','sldRoom','sldChoke'].forEach(id => document.getElementById(id).oninput = updateFilters);
document.getElementById('resetFilterBtn').onclick = () => {{
  document.getElementById('sldHpf').value = 320;
  document.getElementById('sldLpf').value = 3800;
  document.getElementById('sldVol').value = 82;
  document.getElementById('sldRoom').value = 26;
  document.getElementById('sldChoke').value = 65;
  updateFilters();
}};

function playClick(time, accent = false) {{
  const osc = ctx.createOscillator(), g = ctx.createGain();
  osc.frequency.value = accent ? 1320 : 880;
  g.gain.setValueAtTime(accent ? 0.25 : 0.14, time);
  g.gain.exponentialRampToValueAtTime(0.001, time + 0.04);
  osc.connect(g); g.connect(ctx.destination);
  osc.start(time); osc.stop(time + 0.045);
}}

function triggerToken(tok, when = null, durLimit = null) {{
  if (!ctx || !tok || tok === '-') return;
  const t = when ?? ctx.currentTime;
  const u = tok.toUpperCase();
  const chokeDepth = (+document.getElementById('sldChoke').value) / 100;

  if (u.startsWith('A')) {{
    const idx = Math.max(0, Math.min(15, parseInt(u.slice(1)) - 1));
    const buf = slicesA[idx]; if (!buf) return;
    if (activeASource) {{ try {{ activeASource.stop(t); }} catch {{}} }}
    const src = ctx.createBufferSource(); src.buffer = buf;
    src.connect(aMasterGain);
    aMasterGain.gain.setTargetAtTime(0.90, t, 0.006);
    src.start(t);
    if (durLimit) src.stop(t + durLimit);
    activeASource = src;
  }} else if (u.startsWith('B')) {{
    const idx = Math.max(0, Math.min(7, parseInt(u.slice(1)) - 1));
    const buf = stabsB[idx]; if (!buf) return;
    // Choke Sample A down cleanly underneath the Stab!
    aMasterGain.gain.setTargetAtTime(0.90 * (1.0 - chokeDepth), t, 0.005);
    const src = ctx.createBufferSource(); src.buffer = buf;
    src.connect(stabHpf);
    src.start(t);
  }} else if (drumBufs[tok.toLowerCase()]) {{
    const src = ctx.createBufferSource(); src.buffer = drumBufs[tok.toLowerCase()];
    src.connect(drumGain); src.start(t);
  }}
}}

function getBankPads() {{
  if (currentBank === 'a') {{
    return Array.from({{length: 16}}, (_, i) => ({{ tok: `A${{i+1}}`, type: 'a', label: `Chop ${{i+1}}` }}));
  }}
  if (currentBank === 'b') {{
    const st = Array.from({{length: 8}}, (_, i) => ({{ tok: `B${{i+1}}`, type: 'b', label: `Stab ${{i+1}}` }}));
    const dr = [
      {{ tok: 'kick', type: 'd', label: 'Kick' }}, {{ tok: 'snare', type: 'd', label: 'Snare' }},
      {{ tok: 'hihat', type: 'd', label: 'Hi-Hat' }}, {{ tok: 'clap', type: 'd', label: 'Clap/Rim' }},
      {{ tok: 'tom_hi', type: 'd', label: 'Tom Hi' }}, {{ tok: 'tom_mid', type: 'd', label: 'Tom Mid' }},
      {{ tok: 'tom_low', type: 'd', label: 'Tom Low' }}, {{ tok: '-', type: 'd', label: 'Rest' }},
    ];
    return [...st, ...dr];
  }}
  // Default INTERMINGLE bank: Pads 1-8 = Sample A key chops, Pads 9-16 = Sample B Filtered Stabs!
  const aIdx = [1, 2, 3, 5, 6, 9, 11, 13];
  const aPads = aIdx.map(n => ({{ tok: `A${{n}}`, type: 'a', label: `Soul #${{n}}` }}));
  const bPads = Array.from({{length: 8}}, (_, i) => ({{ tok: `B${{i+1}}`, type: 'b', label: `Stab #${{i+1}}` }}));
  return [...aPads, ...bPads];
}}

function flashPad(padIndex) {{
  const el = document.querySelector(`.pad[data-pad="${{padIndex}}"]`);
  if (!el) return;
  el.classList.add('hit');
  setTimeout(() => el.classList.remove('hit'), 120);
}}

async function hitPad(padIndex) {{
  await initAudio();
  const pads = getBankPads();
  const p = pads[padIndex];
  if (!p) return;
  flashPad(padIndex);
  if (p.tok.startsWith('A') || p.tok.startsWith('B') || p.tok === '-') {{
    selectedPadToken = p.tok;
    document.getElementById('brushBadge').textContent = selectedPadToken;
    renderPads();
  }}
  triggerToken(p.tok);

  // LIVE QUANTIZED RECORDING onto the 16-step grid!
  if (isRecording && isPlaying && countInLeft <= 0 && (p.tok.startsWith('A') || p.tok.startsWith('B'))) {{
    const targetSlot = (stepIdx + 15) % 16; // Closest quantized 8th-note slot
    pushUndo();
    patterns[currentSec][targetSlot] = p.tok;
    renderGrid();
    setLcd(`● REC SAVED ${{p.tok}} -> STEP ${{targetSlot + 1}} (${{currentSec.toUpperCase()}})`);
  }}
}}

function renderPads() {{
  const grid = document.getElementById('padsGrid');
  const pads = getBankPads();
  grid.innerHTML = '';
  for (const padIndex of MPC_LAYOUT) {{
    const p = pads[padIndex];
    const div = document.createElement('div');
    div.className = `pad type-${{p.type}} ${{p.tok === selectedPadToken ? 'selected' : ''}}`;
    div.dataset.pad = padIndex;
    div.innerHTML = `
      <div class="pad-top"><span>P${{padIndex + 1}}</span><span>[${{KEY_MAP[padIndex].toUpperCase()}}]</span></div>
      <div class="pad-id">${{p.tok.toUpperCase()}}</div>
      <div class="pad-sub">${{p.label}}</div>
    `;
    div.onmousedown = () => hitPad(padIndex);
    grid.appendChild(div);
  }}
}}

function pushUndo() {{
  undoStack.push(JSON.stringify(patterns));
  if (undoStack.length > 30) undoStack.shift();
}}

function renderGrid(activeStep = -1) {{
  const el = document.getElementById('seqGrid');
  const pat = patterns[currentSec];
  el.innerHTML = '';
  for (let i = 0; i < 16; i++) {{
    const tok = pat[i] || '-';
    const cls = tok.startsWith('A') ? 'type-a' : tok.startsWith('B') ? 'type-b' : 'rest';
    const d = document.createElement('div');
    d.className = `step ${{cls}} ${{i % 8 === 0 ? 'bar-start' : ''}} ${{i === activeStep ? 'playing' : ''}}`;
    d.innerHTML = `<div class="step-num">${{i + 1}}</div><div class="step-tok">${{tok}}</div>`;
    d.onclick = async () => {{
      await initAudio();
      pushUndo();
      patterns[currentSec][i] = selectedPadToken;
      triggerToken(selectedPadToken);
      renderGrid(activeStep);
    }};
    d.oncontextmenu = e => {{
      e.preventDefault();
      pushUndo();
      patterns[currentSec][i] = '-';
      renderGrid(activeStep);
    }};
    el.appendChild(d);
  }}
}}

// 16-Step Backing Boom-Bap Drum Pattern (2 bars = 16 eighth-note slots, with 16th ghost hits!)
function scheduleStep(slot, time, eighthSec) {{
  if (countInLeft > 0) {{
    if (slot % 2 === 0) {{
      playClick(time, countInLeft === 4);
      setLcd(`● COUNT-IN: ${{5 - countInLeft}} / 4 ...`);
      countInLeft--;
    }}
    return;
  }}

  const tok = patterns[currentSec][slot];
  triggerToken(tok, time, eighthSec * 1.15);

  if (document.getElementById('chkClick').checked && slot % 2 === 0) {{
    playClick(time, slot % 8 === 0);
  }}

  // Trigger 2-bar Pete Rock filtered bass at step 0
  if (document.getElementById('chkBass').checked && slot === 0 && bassBuf) {{
    const bs = ctx.createBufferSource(); bs.buffer = bassBuf;
    bs.connect(bassGain); bs.start(time); bs.stop(time + eighthSec * 16);
  }}

  // Signature Boom-Bap Drums synced to 8th-note steps (with swing)
  if (document.getElementById('chkDrums').checked) {{
    const barSlot = slot % 8;
    const isBar2 = slot >= 8;
    // Kick on 1, & of 2 (bar1) / 3&, snare on 2 & 4, dusty hats on every 8th!
    if (barSlot === 0 || barSlot === 5 || (isBar2 && barSlot === 7)) triggerToken('kick', time);
    if (!isBar2 && barSlot === 3) triggerToken('kick', time + eighthSec * 0.52);
    if (barSlot === 2 || barSlot === 6) {{
      triggerToken('snare', time);
      triggerToken('clap', time);
    }}
    // Subtle small drum fill on last beat of bar 2
    if (isBar2 && barSlot === 7) {{
      triggerToken('tom_mid', time + eighthSec * 0.25);
      triggerToken('tom_low', time + eighthSec * 0.60);
    }}
    triggerToken('hihat', time + (barSlot % 2 === 1 ? eighthSec * 0.07 : 0));
  }}

  // Highlight grid cell cleanly
  const delayMs = Math.max(0, (time - ctx.currentTime) * 1000);
  setTimeout(() => {{
    document.querySelectorAll('.step').forEach((el, idx) => el.classList.toggle('playing', idx === slot));
  }}, delayMs);
}}

function scheduler() {{
  const eighthSec = (60.0 / bpm) / 2.0; // 16 slots = 2 bars = 16 eighth notes
  while (nextStepTime < ctx.currentTime + 0.12) {{
    scheduleStep(stepIdx, nextStepTime, eighthSec);
    nextStepTime += eighthSec;
    if (countInLeft === 0) stepIdx = (stepIdx + 1) % 16;
  }}
  if (isPlaying) timerId = setTimeout(scheduler, 25);
}}

async function startPlay(rec = false) {{
  await initAudio();
  stopPlay();
  isPlaying = true;
  isRecording = rec;
  countInLeft = rec ? 4 : 0;
  stepIdx = 0;
  nextStepTime = ctx.currentTime + 0.05;
  document.getElementById('playBtn').textContent = '⏸ Playing';
  document.getElementById('recBtn').classList.toggle('recording', rec);
  setLcd(rec ? '● REC ARMED — GET READY...' : `PLAYING ${{currentSec.toUpperCase()}} · ${{bpm}} BPM`);
  scheduler();
}}

function stopPlay() {{
  isPlaying = false; isRecording = false; countInLeft = 0;
  if (timerId) clearTimeout(timerId);
  if (activeASource) {{ try {{ activeASource.stop(); }} catch {{}} activeASource = null; }}
  document.getElementById('playBtn').textContent = '▶ Play Loop';
  document.getElementById('recBtn').classList.remove('recording');
  document.querySelectorAll('.step').forEach(el => el.classList.remove('playing'));
  setLcd(`STOPPED · ${{bpm}} BPM · ${{PRELOAD.key}}`);
}}

document.getElementById('playBtn').onclick = () => isPlaying ? stopPlay() : startPlay(false);
document.getElementById('recBtn').onclick = () => isRecording ? stopPlay() : startPlay(true);
document.getElementById('stopBtn').onclick = stopPlay;
document.getElementById('bpmInput').onchange = e => {{ bpm = Math.max(60, Math.min(170, +e.target.value || 87.8)); setLcd(`BPM SET TO ${{bpm}}`); }};

document.querySelectorAll('.bank-btn').forEach(b => b.onclick = () => {{
  currentBank = b.dataset.bank;
  document.querySelectorAll('.bank-btn').forEach(x => x.classList.toggle('active', x === b));
  renderPads();
}});

document.querySelectorAll('.sec-btn').forEach(b => b.onclick = () => {{
  currentSec = b.dataset.sec;
  document.querySelectorAll('.sec-btn').forEach(x => x.classList.toggle('active', x === b));
  renderGrid();
}});

document.getElementById('undoBtn').onclick = () => {{
  if (!undoStack.length) return;
  patterns = JSON.parse(undoStack.pop());
  renderGrid();
}};
document.getElementById('clearBtn').onclick = () => {{
  pushUndo();
  patterns[currentSec] = new Array(16).fill('-');
  renderGrid();
}};

// Auto-Flip New Intermingled Chop Arrangement!
document.getElementById('autoFlipBtn').onclick = () => {{
  pushUndo();
  const rA = () => 'A' + (1 + Math.floor(Math.random() * 16));
  const rB = () => 'B' + (1 + Math.floor(Math.random() * 8));
  patterns.verse_a = Array.from({{length: 16}}, (_, i) => (i % 4 === 3 || i === 6 || i === 13) ? rB() : `A${{i + 1}}`);
  patterns.verse_b = Array.from({{length: 16}}, (_, i) => (i % 2 === 0 && i % 4 !== 2) ? rB() : rA());
  patterns.hook = Array.from({{length: 16}}, (_, i) => (i % 2 === 1) ? rB() : [ 'A1','A2','A5','A6','A9','A10','A13','A11' ][(i >> 1) % 8]);
  patterns.breakdown = Array.from({{length: 16}}, (_, i) => (i % 2 === 0) ? rB() : rA());
  renderGrid();
  setLcd('⚡ GENERATED FRESH INTERMINGLED MPC ARRANGEMENT!');
}};

// Keyboard live play (1-4, Q-R, A-F, Z-V)
window.addEventListener('keydown', e => {{
  if (e.repeat || ['INPUT','TEXTAREA'].includes(document.activeElement.tagName)) return;
  if (e.code === 'Space') {{ e.preventDefault(); isPlaying ? stopPlay() : startPlay(false); return; }}
  const idx = KEY_MAP.indexOf(e.key.toLowerCase());
  if (idx >= 0) hitPad(idx);
}});

// ---------- DRAG & DROP CLIENT-SIDE SONG SLICER & AUTO-STAB EXTRACTOR ----------
function sliceAudioBuffer(buf, startSec, durSec, pitchSt) {{
  const rate = Math.pow(2, pitchSt / 12);
  const srcStart = Math.min(buf.length - 1000, Math.max(0, Math.floor(startSec * buf.sampleRate)));
  const srcLen = Math.min(buf.length - srcStart, Math.floor(durSec * buf.sampleRate));
  const outLen = Math.max(256, Math.floor(srcLen / rate));
  const out = ctx.createBuffer(buf.numberOfChannels, outLen, buf.sampleRate);
  for (let ch = 0; ch < buf.numberOfChannels; ch++) {{
    const src = buf.getChannelData(ch);
    const dst = out.getChannelData(ch);
    for (let i = 0; i < outLen; i++) {{
      const p = srcStart + i * rate;
      const i0 = Math.floor(p), f = p - i0;
      dst[i] = (src[i0] || 0) * (1 - f) + (src[i0 + 1] || 0) * f;
    }}
    // 4ms anti-click fade
    const fade = Math.min(180, outLen >> 2);
    for (let i = 0; i < fade; i++) {{ dst[i] *= i / fade; dst[outLen - 1 - i] *= i / fade; }}
  }}
  return out;
}}

async function loadSongA(file) {{
  await initAudio();
  setLcd(`SLICING SONG A: ${{file.name}}...`);
  const ab = await file.arrayBuffer();
  const full = await decodeAb(ab);
  const startS = +document.getElementById('startA').value || Math.min(15, full.duration * 0.25);
  const pitchSt = +document.getElementById('pitchA').value || 0;
  const twoBarSec = (60.0 / bpm) * 8.0 * Math.pow(2, pitchSt / 12);
  const sliceSrcSec = twoBarSec / 16.0;
  for (let i = 0; i < 16; i++) {{
    slicesA[i] = sliceAudioBuffer(full, startS + i * sliceSrcSec, sliceSrcSec, pitchSt);
  }}
  document.getElementById('fileALabel').textContent = file.name + ` (${{pitchSt >= 0 ? '+' : ''}}${{pitchSt}} st)`;
  setLcd(`LOADED SONG A -> 16 PADS READY!`);
}}

async function loadSongB(file) {{
  await initAudio();
  setLcd(`EXTRACTING 8 STABS FROM: ${{file.name}}...`);
  const ab = await file.arrayBuffer();
  const full = await decodeAb(ab);
  const pitchSt = +document.getElementById('pitchB').value || 0;
  const ch0 = full.getChannelData(0);
  const sr = full.sampleRate;
  // Find 8 sharpest transient peaks spaced >= 2.2s apart
  const win = Math.floor(sr * 0.08), hop = Math.floor(sr * 0.04);
  const peaks = [];
  for (let i = sr; i < Math.min(ch0.length - sr, sr * 120); i += hop) {{
    let ePrev = 0, eCur = 0;
    for (let k = 0; k < win; k++) {{
      ePrev += Math.abs(ch0[i - win + k] || 0);
      eCur += Math.abs(ch0[i + k] || 0);
    }}
    const flux = eCur - ePrev * 1.15;
    if (flux > 0) peaks.push({{ flux, sec: i / sr }});
  }}
  peaks.sort((a, b) => b.flux - a.flux);
  const picked = [];
  for (const pk of peaks) {{
    if (picked.every(s => Math.abs(s - pk.sec) >= 2.2)) {{
      picked.push(pk.sec);
      if (picked.length >= 8) break;
    }}
  }}
  while (picked.length < 8) picked.push(Math.min(full.duration - 1, picked.length * 2.5 + 0.5));
  const stabDur = ((60.0 / bpm) * 0.72) * Math.pow(2, pitchSt / 12);
  for (let i = 0; i < 8; i++) {{
    stabsB[i] = sliceAudioBuffer(full, picked[i], stabDur, pitchSt);
  }}
  document.getElementById('fileBLabel').textContent = file.name + ` (8 stabs, ${{pitchSt >= 0 ? '+' : ''}}${{pitchSt}} st)`;
  setLcd(`EXTRACTED 8 STABS FROM SONG B -> READY!`);
}}

function wireDrop(zoneId, inputId, btnId, handler) {{
  const z = document.getElementById(zoneId), inp = document.getElementById(inputId);
  document.getElementById(btnId).onclick = e => {{ e.stopPropagation(); inp.click(); }};
  inp.onchange = () => {{ if (inp.files[0]) handler(inp.files[0]); }};
  z.ondragover = e => {{ e.preventDefault(); z.classList.add('drag'); }};
  z.ondragleave = () => z.classList.remove('drag');
  z.ondrop = e => {{ e.preventDefault(); z.classList.remove('drag'); if (e.dataTransfer.files[0]) handler(e.dataTransfer.files[0]); }};
}}
wireDrop('dropA', 'fileAInput', 'browseABtn', loadSongA);
wireDrop('dropB', 'fileBInput', 'browseBBtn', loadSongB);

// ---------- EXPORT 2-BAR WAV LOOP DIRECTLY FROM BROWSER ----------
function bufferToWavBlob(abuf) {{
  const nCh = abuf.numberOfChannels, len = abuf.length, sr = abuf.sampleRate;
  const out = new ArrayBuffer(44 + len * nCh * 2);
  const v = new DataView(out);
  const wr = (o, s) => {{ for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); }};
  wr(0, 'RIFF'); v.setUint32(4, 36 + len * nCh * 2, true); wr(8, 'WAVE');
  wr(12, 'fmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, nCh, true);
  v.setUint32(24, sr, true); v.setUint32(28, sr * nCh * 2, true); v.setUint16(32, nCh * 2, true); v.setUint16(34, 16, true);
  wr(36, 'data'); v.setUint32(40, len * nCh * 2, true);
  let off = 44;
  for (let i = 0; i < len; i++) {{
    for (let c = 0; c < nCh; c++) {{
      const s = Math.max(-1, Math.min(1, abuf.getChannelData(c)[i]));
      v.setInt16(off, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
      off += 2;
    }}
  }}
  return new Blob([out], {{ type: 'audio/wav' }});
}}

document.getElementById('exportWavBtn').onclick = async () => {{
  await initAudio();
  setLcd('RENDERING 2-BAR WAV LOOP...');
  const eighthSec = (60.0 / bpm) / 2.0;
  const totalSec = eighthSec * 16;
  const off = new OfflineAudioContext(2, Math.ceil(totalSec * ctx.sampleRate), ctx.sampleRate);
  const aG = off.createGain(); aG.gain.value = 0.90; aG.connect(off.destination);
  const bH = off.createBiquadFilter(); bH.type = 'highpass'; bH.frequency.value = +document.getElementById('sldHpf').value;
  const bL = off.createBiquadFilter(); bL.type = 'lowpass'; bL.frequency.value = +document.getElementById('sldLpf').value;
  const bG = off.createGain(); bG.gain.value = +document.getElementById('sldVol').value / 100;
  bH.connect(bL); bL.connect(bG); bG.connect(off.destination);
  const chokeDepth = (+document.getElementById('sldChoke').value) / 100;

  for (let s = 0; s < 16; s++) {{
    const t = s * eighthSec;
    const tok = (patterns[currentSec][s] || '-').toUpperCase();
    if (tok.startsWith('A')) {{
      const buf = slicesA[parseInt(tok.slice(1)) - 1];
      if (buf) {{ const n = off.createBufferSource(); n.buffer = buf; n.connect(aG); n.start(t); n.stop(t + eighthSec * 1.05); aG.gain.setValueAtTime(0.90, t); }}
    }} else if (tok.startsWith('B')) {{
      const buf = stabsB[parseInt(tok.slice(1)) - 1];
      if (buf) {{ const n = off.createBufferSource(); n.buffer = buf; n.connect(bH); n.start(t); aG.gain.setValueAtTime(0.90 * (1 - chokeDepth), t); }}
    }}
    if (document.getElementById('chkDrums').checked) {{
      const bs = s % 8, is2 = s >= 8;
      const addD = (k, dt=0) => {{ if (drumBufs[k]) {{ const n = off.createBufferSource(); n.buffer = drumBufs[k]; const g = off.createGain(); g.gain.value = 0.85; n.connect(g); g.connect(off.destination); n.start(t + dt); }} }};
      if (bs === 0 || bs === 5 || (is2 && bs === 7)) addD('kick');
      if (!is2 && bs === 3) addD('kick', eighthSec * 0.52);
      if (bs === 2 || bs === 6) {{ addD('snare'); addD('clap'); }}
      addD('hihat', bs % 2 === 1 ? eighthSec * 0.07 : 0);
    }}
  }}
  if (document.getElementById('chkBass').checked && bassBuf) {{
    const bn = off.createBufferSource(); bn.buffer = bassBuf; const bg = off.createGain(); bg.gain.value = 0.72;
    bn.connect(bg); bg.connect(off.destination); bn.start(0);
  }}
  const rendered = await off.startRendering();
  const url = URL.createObjectURL(bufferToWavBlob(rendered));
  const a = document.createElement('a'); a.href = url; a.download = `${{PRELOAD.slug}}_${{currentSec}}_loop.wav`; a.click();
  setLcd(`EXPORTED ${{a.download}}!`);
}};

// ---------- COPY SETTINGS FOR FULL 3-MIN BOT MASTERING ----------
document.getElementById('copyBotBtn').onclick = async () => {{
  const out = {{
    project: PRELOAD.slug,
    bpm,
    stab_filter: {{
      hpf_hz: +document.getElementById('sldHpf').value,
      lpf_hz: +document.getElementById('sldLpf').value,
      level_pct: +document.getElementById('sldVol').value,
      room_pct: +document.getElementById('sldRoom').value,
      choke_pct: +document.getElementById('sldChoke').value,
    }},
    patterns,
  }};
  const txt = 'Render full 3-min beat with these MPC Studio settings:\\n```json\\n' + JSON.stringify(out, null, 2) + '\\n```';
  try {{
    await navigator.clipboard.writeText(txt);
    setLcd('COPIED! PASTE INTO CHAT TO MASTER FULL 3-MIN TRACK');
  }} catch {{
    prompt('Copy and paste into chat:', txt);
  }}
}};

renderPads();
renderGrid();
</script>
</body>
</html>
"""
    dest = out_html or (project_dir / "mpc_studio.html")
    dest.write_text(html, encoding="utf-8")
    return dest


def main() -> None:
    p = argparse.ArgumentParser(description="Build 16-Pad MPC Vibe Studio HTML")
    p.add_argument("--project", required=True)
    p.add_argument("--out", default=None)
    args = p.parse_args()
    out = build_mpc_studio(Path(args.project), Path(args.out) if args.out else None)
    print(json.dumps({"mpc_studio_html": str(out.resolve()), "size_kb": round(out.stat().st_size / 1024.0, 1)}, indent=2))


if __name__ == "__main__":
    main()
