# SAM-PLER — 16-Pad MPC Vibe Studio & Sample-Based Beat Engine

DAW-free, sample-based beat production toolkit combining an interactive **16-Pad MPC Web Studio** with a repeatable **Python + FFmpeg Producer DSP Engine**.

## Features
- **Interactive 16-Pad MPC Studio (`index.html` / `mpc_studio.html`)**:
  - Drag & drop **Sample A (Main Song)** → auto-chops into 16 beat-aligned MPC pads with vinyl tape pitch-shifting.
  - Drag & drop **Sample B (Stab Song)** → onset-extracts 8 sharp musical stabs (e.g., concert harp, horns, piano).
  - **Live Stab Mixing & Filtering**: real-time HPF, warm analog LPF, level, 70s studio room glue, and Sample A choke depth.
  - **16-Step Intermingled Chop Grid**: edit **Verse A**, **Verse B**, **Hook**, and **Breakdown** arrangements pad-by-pad, or click **Auto-Flip** for instant fresh arrangements.
  - **Live Quantized Pad Recording (`● REC`)**: 4-beat metronome count-in + real-time quantization onto the grid via mouse or keyboard (`1-4 · Q-R · A-F · Z-V`).
  - **WAV Export & Mastering Sync**: export 2-bar WAV loops directly from the browser or copy your custom grid + filter JSON to render a full 3-minute mastered track.
- **Repeatable Producer DSP Engine (`engine.py`)**:
  - BPM & musical key detection (Krumhansl-Kessler) with automatic key-matching across records.
  - MPC 16-slice chopping, tape/vinyl pitch-shifting, and pad-by-pad choke-group intermingling.
  - Pete Rock-style filtered & tape-saturated bass extracted straight from the sample.
  - Marley Marl-style single-hit drum extraction & reusable **Signature Drum Kits** (`drum-kits/`).
  - 8 varied small drum fills every 4 bars, signature large chorus fills, and intentional drum rests.
  - DJ Premier-style beat-synced vinyl turntablism (**Baby**, **Quick Record Stop**, **Chirp**, **Transformer**, **Crab**, Joe Cooley & Triplet Chirps) paced cleanly at intro drops, chorus lead-ins, and hooks (supports custom recorded scratch vocals via `--scratch-audio`).
  - Self-contained multi-lane **The Desk** mixer (`desk.html`) with Mute, Solo, volume faders, and timestamped producer notes.

## Quick Start

### 1. Open the 16-Pad MPC Studio (No Install Needed)
Open `index.html` directly in Chrome, Edge, Firefox, or Safari, drag in two songs, and start chopping & recording on the 16 pads.

### 2. Full 3-Minute Python Mastering Engine
```bash
pip install -r requirements.txt
# Requires ffmpeg on PATH

# Create a project from a genre preset
python engine.py list-presets
python engine.py new-project --slug my-beat --preset harp_jazz_soul_boombap

# Save or list reusable signature drum kits
python engine.py save-kit --name signature-dusty-boom-bap
python engine.py list-kits

# Run the full 3-minute production pipeline
python engine.py run-all \
  --project projects/my-beat \
  --main-audio path/to/sample_a.mp3 \
  --intro-audio path/to/sample_b.mp3 \
  --kit signature-dusty-boom-bap

# Generate a pre-loaded 16-Pad MPC Studio for this project
python build_mpc_studio.py --project projects/my-beat
```

### 3. Build the Native VST3 + Standalone Plugin (JUCE 8 / C++20)
Includes 16 hardware-style MPC pads, MIDI C1–D#2 pad triggering, OS drag-and-drop MP3/WAV loading, onset-flux 8-stab extraction, DAW-automatable Stab HPF/LPF/Level/Room/Choke knobs, DAW BPM sync, 16-step grid editor, live quantized pad recording, and full DAW project state save/recall.

```powershell
# Windows (Visual Studio 2022 C++ Build Tools)
cd vst3
.\build.ps1                     # Builds SAM-PLER.vst3 and SAM-PLER.exe
.\build.ps1 -InstallSystemVST3  # Also copies SAM-PLER.vst3 into C:\Program Files\Common Files\VST3
```
