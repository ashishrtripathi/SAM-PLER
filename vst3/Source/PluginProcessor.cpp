#include "PluginProcessor.h"
#include "PluginEditor.h"
#include <cmath>
#include <algorithm>
#include <random>

SamPlerAudioProcessor::SamPlerAudioProcessor()
    : AudioProcessor(BusesProperties().withOutput("Output", juce::AudioChannelSet::stereo(), true)),
      apvts(*this, nullptr, "PARAMETERS", createParameterLayout())
{
    formatManager.registerBasicFormats();

    // Default DJ Premier intermingled 16-step Sample A+B chop grids
    const std::array<const char*, 16> defVA = { "A1","A2","A3","B1","A5","A6","B2","A8","A9","A10","B3","A12","A13","B4","A15","B5" };
    const std::array<const char*, 16> defVB = { "B1","A2","B2","A4","A5","B3","A7","B4","B5","A10","B6","A12","A13","A14","B7","B8" };
    const std::array<const char*, 16> defHK = { "A1","B1","A2","B2","A5","A6","B3","B4","A9","B5","A10","B6","A13","B7","A11","B8" };
    const std::array<const char*, 16> defBD = { "B1","A1","B2","A3","B3","A5","B4","A7","B5","A9","B6","A11","B7","A13","B8","A15" };
    for (int i = 0; i < 16; ++i)
    {
        sampleGrids[0][i] = PadToken::fromString(defVA[i]);
        sampleGrids[1][i] = PadToken::fromString(defVB[i]);
        sampleGrids[2][i] = PadToken::fromString(defHK[i]);
        sampleGrids[3][i] = PadToken::fromString(defBD[i]);
    }

    loadDefaultBoomBapDrums();
    synthesizeDefaultDrumKit(44100.0);
    synthesizeDefaultBassPads(44100.0);
    synthesizeDefaultScratchVocal(44100.0);
}

juce::AudioProcessorValueTreeState::ParameterLayout SamPlerAudioProcessor::createParameterLayout()
{
    std::vector<std::unique_ptr<juce::RangedAudioParameter>> p;
    p.push_back(std::make_unique<juce::AudioParameterFloat>("bpm",          "BPM",            juce::NormalisableRange<float>(60.0f, 170.0f, 0.1f), 87.8f));
    p.push_back(std::make_unique<juce::AudioParameterFloat>("stabHpf",      "Stab HPF",       juce::NormalisableRange<float>(100.0f, 800.0f, 1.0f, 0.5f), 320.0f));
    p.push_back(std::make_unique<juce::AudioParameterFloat>("stabLpf",      "Stab LPF",       juce::NormalisableRange<float>(1200.0f, 9500.0f, 10.0f, 0.5f), 3800.0f));
    p.push_back(std::make_unique<juce::AudioParameterFloat>("stabLevel",    "Stab Level",     juce::NormalisableRange<float>(0.0f, 1.5f, 0.01f), 0.78f));
    p.push_back(std::make_unique<juce::AudioParameterFloat>("stabRoom",     "Stab Room",      juce::NormalisableRange<float>(0.0f, 0.65f, 0.01f), 0.26f));
    p.push_back(std::make_unique<juce::AudioParameterFloat>("chokeDepth",   "A Choke",        juce::NormalisableRange<float>(0.0f, 0.95f, 0.01f), 0.65f));
    p.push_back(std::make_unique<juce::AudioParameterFloat>("sampleALevel", "Sample A Level", juce::NormalisableRange<float>(0.0f, 1.5f, 0.01f), 0.90f));
    p.push_back(std::make_unique<juce::AudioParameterFloat>("bassLevel",    "Bass Level",     juce::NormalisableRange<float>(0.0f, 1.5f, 0.01f), 0.85f));
    p.push_back(std::make_unique<juce::AudioParameterFloat>("drumLevel",    "Drum Level",     juce::NormalisableRange<float>(0.0f, 1.5f, 0.01f), 0.92f));
    p.push_back(std::make_unique<juce::AudioParameterFloat>("djLevel",      "DJ FX Level",    juce::NormalisableRange<float>(0.0f, 1.5f, 0.01f), 0.72f));
    p.push_back(std::make_unique<juce::AudioParameterBool>("muteSamples",   "Mute Samples",   false));
    p.push_back(std::make_unique<juce::AudioParameterBool>("muteBass",      "Mute Bass",      false));
    p.push_back(std::make_unique<juce::AudioParameterBool>("muteDrums",     "Mute Drums",     false));
    p.push_back(std::make_unique<juce::AudioParameterBool>("muteDj",        "Mute DJ FX",     false));
    p.push_back(std::make_unique<juce::AudioParameterBool>("autoFills",     "Auto Drum Fills",true));
    p.push_back(std::make_unique<juce::AudioParameterBool>("autoRests",     "Auto Drum Rests",true));
    p.push_back(std::make_unique<juce::AudioParameterBool>("syncHost",      "Host BPM Sync",  true));
    p.push_back(std::make_unique<juce::AudioParameterChoice>("playbackMode", "Playback Mode",
                                                             juce::StringArray { "Full Arrangement", "Sample Only" }, 0));
    return { p.begin(), p.end() };
}

void SamPlerAudioProcessor::setPlaybackMode(PlaybackMode m)
{
    if (auto* param = apvts.getParameter("playbackMode"))
        param->setValueNotifyingHost(m == PlaybackMode::SampleOnly ? 1.0f : 0.0f);

    if (m == PlaybackMode::SampleOnly && seqPlaying.load())
    {
        std::lock_guard<std::mutex> lock(audioDataMutex);
        for (auto& v : voices)
            if (v.active && (v.bank == 'D' || v.bank == 'S'))
                v.active = false;
        djState.active = false;
        stopState.active = false;
    }

    std::lock_guard<std::mutex> g(metaMutex);
    statusText = (m == PlaybackMode::SampleOnly)
        ? "PLAYBACK MODE: SAMPLE ONLY (CHOPS SOLO · MUTES PRESERVED)"
        : "PLAYBACK MODE: FULL ARRANGEMENT";
}

SamPlerAudioProcessor::PlaybackMode SamPlerAudioProcessor::getPlaybackMode() const
{
    if (auto* raw = apvts.getRawParameterValue("playbackMode"))
        return (raw->load() > 0.5f) ? PlaybackMode::SampleOnly : PlaybackMode::FullArrangement;
    return PlaybackMode::FullArrangement;
}

void SamPlerAudioProcessor::loadDefaultBoomBapDrums()
{
    std::lock_guard<std::mutex> g(gridMutex);
    // Classic 16-step Boom Bap pocket
    const std::array<int, 16> k = { 1,0,0,0, 0,0,0,1, 0,0,1,0, 0,0,0,0 };
    const std::array<int, 16> s = { 0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,0 };
    const std::array<int, 16> h = { 1,0,1,0, 1,0,1,0, 1,0,1,0, 1,0,1,0 };
    const std::array<int, 16> c = { 0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,0 };
    const std::array<int, 16> b = { 1,0,0,0, 0,0,0,2, 0,0,3,0, 0,0,4,0 };
    for (int i = 0; i < 16; ++i)
    {
        drumGrid[Kick][i]  = (k[i] != 0);
        drumGrid[Snare][i] = (s[i] != 0);
        drumGrid[HiHat][i] = (h[i] != 0);
        drumGrid[Clap][i]  = (c[i] != 0);
        bassGrid[i] = b[i];
        djGrid[i] = DjNone;
    }
    djGrid[14] = DjChirp;
}

void SamPlerAudioProcessor::clearDrumGrid()
{
    std::lock_guard<std::mutex> g(gridMutex);
    for (int l = 0; l < 4; ++l) drumGrid[l].fill(false);
    bassGrid.fill(0);
    djGrid.fill(DjNone);
}

void SamPlerAudioProcessor::synthesizeDefaultDrumKit(double sr)
{
    std::mt19937 rng(42);
    std::normal_distribution<float> norm(0.0f, 1.0f);

    auto makeStereo = [](const std::vector<float>& mono) {
        juce::AudioBuffer<float> b(2, static_cast<int>(mono.size()));
        for (int i = 0; i < static_cast<int>(mono.size()); ++i)
        {
            b.setSample(0, i, mono[i]);
            b.setSample(1, i, mono[i]);
        }
        return b;
    };

    // 1. Dusty SP-1200 Boom-Bap Kick
    {
        const int n = static_cast<int>(sr * 0.34);
        std::vector<float> m(n);
        double ph = 0.0;
        for (int i = 0; i < n; ++i)
        {
            double t = i / sr;
            double f = 46.0 + 130.0 * std::exp(-t * 42.0) + 45.0 * std::exp(-t * 140.0);
            ph += juce::MathConstants<double>::twoPi * f / sr;
            float v = static_cast<float>(std::sin(ph) * std::exp(-t * 9.5) + 0.30 * std::sin(juce::MathConstants<double>::twoPi * 108.0 * t) * std::exp(-t * 28.0));
            v += 0.18f * norm(rng) * static_cast<float>(std::exp(-t * 120.0));
            m[i] = std::tanh(v * 1.85f) * 0.85f;
        }
        drumHits[Kick] = makeStereo(m);
    }

    // 2. Cracking Vintage Snare
    {
        const int n = static_cast<int>(sr * 0.28);
        std::vector<float> m(n);
        double ph = 0.0;
        float lp = 0.0f, hp = 0.0f;
        for (int i = 0; i < n; ++i)
        {
            double t = i / sr;
            double f = 185.0 + 62.0 * std::exp(-t * 80.0);
            ph += juce::MathConstants<double>::twoPi * f / sr;
            float body = static_cast<float>(std::sin(ph) * std::exp(-t * 20.0));
            float wn = norm(rng);
            hp = 0.72f * (hp + wn - lp); lp = wn;
            float wires = hp * static_cast<float>(std::exp(-t * 15.0));
            m[i] = std::tanh((0.62f * body + 0.85f * wires) * 1.7f) * 0.82f;
        }
        drumHits[Snare] = makeStereo(m);
    }

    // 3. Dusty Acoustic Hi-Hat
    {
        const int n = static_cast<int>(sr * 0.095);
        std::vector<float> m(n);
        float prev = 0.0f;
        for (int i = 0; i < n; ++i)
        {
            double t = i / sr;
            float metal = 0.0f;
            static constexpr double mf[5] = { 3240.0, 4610.0, 5940.0, 7380.0, 9120.0 };
            for (double f : mf) metal += (std::sin(juce::MathConstants<double>::twoPi * f * t) >= 0.0 ? 1.0f : -1.0f);
            float wn = norm(rng);
            float hp = wn - prev; prev = wn;
            float raw = 0.35f * (metal * 0.2f) + 0.65f * hp;
            m[i] = std::tanh(raw * 1.2f) * static_cast<float>(std::exp(-t * 48.0)) * 0.42f;
        }
        drumHits[HiHat] = makeStereo(m);
    }

    // 4. Woody Rimshot / Clap
    {
        const int n = static_cast<int>(sr * 0.22);
        std::vector<float> m(n, 0.0f);
        for (int i = 0; i < n; ++i)
        {
            double t = i / sr;
            float rim = static_cast<float>((0.6 * std::sin(juce::MathConstants<double>::twoPi * 430.0 * t) + 0.4 * std::sin(juce::MathConstants<double>::twoPi * 1580.0 * t)) * std::exp(-t * 68.0));
            float env = 0.0f;
            for (double d : { 0.0, 0.0085, 0.0175 })
                if (t >= d) env += static_cast<float>(std::exp(-(t - d) / 0.011));
            float cl = norm(rng) * (0.45f * env + 0.32f * static_cast<float>(std::exp(-t * 18.0)));
            m[i] = std::tanh((0.55f * rim + 0.55f * cl) * 1.5f) * 0.65f;
        }
        drumHits[Clap] = makeStereo(m);
    }

    // 5..7. Vintage Dusty Toms (Hi / Mid / Low) for authentic automatic boom-bap drum fills
    struct TomSpec { int lane; double f0, f1, dur, dec; };
    for (const auto& ts : std::array<TomSpec, 3> {{
        { TomHi,  225.0, 148.0, 0.26, 12.0 },
        { TomMid, 165.0, 108.0, 0.32, 10.0 },
        { TomLow, 118.0,  74.0, 0.38,  8.5 },
    }})
    {
        const int n = static_cast<int>(sr * ts.dur);
        std::vector<float> m(n);
        double ph = 0.0;
        for (int i = 0; i < n; ++i)
        {
            double t = i / sr;
            double f = ts.f1 + (ts.f0 - ts.f1) * std::exp(-t * 28.0);
            ph += juce::MathConstants<double>::twoPi * f / sr;
            float v = static_cast<float>(std::sin(ph) * std::exp(-t * ts.dec)) + 0.16f * norm(rng) * static_cast<float>(std::exp(-t * 95.0));
            m[i] = std::tanh(v * 1.6f) * 0.78f;
        }
        drumHits[ts.lane] = makeStereo(m);
    }
}

void SamPlerAudioProcessor::synthesizeDefaultBassPads(double sr)
{
    // 4 Playable Warm Pete Rock Boom-Bap Bass Pads: F#1, A1, C#2, E2
    static constexpr double freqs[4] = { 46.25, 55.00, 69.30, 82.41 };
    const int n = static_cast<int>(sr * 0.62);
    for (int b = 0; b < 4; ++b)
    {
        juce::AudioBuffer<float> buf(2, n);
        double ph = 0.0;
        for (int i = 0; i < n; ++i)
        {
            const double t = i / sr;
            const double f = freqs[b] * (1.0 + 0.14 * std::exp(-t * 36.0));
            ph += juce::MathConstants<double>::twoPi * f / sr;
            const double atk = std::min(1.0, t / 0.008);
            const double dec = std::exp(-t * 3.1);
            const double raw = 0.82 * std::sin(ph) + 0.28 * std::sin(ph * 2.0) + 0.10 * std::sin(ph * 3.0) * std::exp(-t * 8.0);
            const float s = static_cast<float>(std::tanh(raw * 2.1) * atk * dec * 0.88);
            buf.setSample(0, i, s);
            buf.setSample(1, i, s);
        }
        bassNotes[b] = std::move(buf);
    }
}

void SamPlerAudioProcessor::synthesizeDefaultScratchVocal(double sr)
{
    // Built-in battle-record "Fshh-Ahhh" vocal-formant scratch source (works immediately on boot!)
    const int n = static_cast<int>(sr * 1.15);
    juce::AudioBuffer<float> b(2, n);
    std::mt19937 rng(1984);
    std::normal_distribution<float> norm(0.0f, 1.0f);

    // 3 simple resonant biquads for F1=740 Hz, F2=1180 Hz, F3=2620 Hz
    auto c1 = juce::dsp::IIR::Coefficients<float>::makeBandPass(sr, 740.0f, 4.5f);
    auto c2 = juce::dsp::IIR::Coefficients<float>::makeBandPass(sr, 1180.0f, 5.5f);
    auto c3 = juce::dsp::IIR::Coefficients<float>::makeBandPass(sr, 2620.0f, 6.5f);
    juce::dsp::IIR::Filter<float> f1(c1), f2(c2), f3(c3);

    double ph = 0.0;
    float prevN = 0.0f;
    for (int i = 0; i < n; ++i)
    {
        double t = i / sr;
        double f0 = 185.0 * (1.0 + 0.04 * std::exp(-t * 14.0) + 0.007 * std::sin(juce::MathConstants<double>::twoPi * 5.4 * t));
        ph += juce::MathConstants<double>::twoPi * f0 / sr;
        float glot = 0.0f;
        for (int k = 1; k <= 16; ++k)
            glot += static_cast<float>(std::sin(k * ph + 0.15 * k) / std::pow(k, 0.82));
        float vowel = (1.0f * f1.processSample(glot) + 0.85f * f2.processSample(glot) + 0.50f * f3.processSample(glot));
        vowel *= static_cast<float>((1.0 - std::exp(-t / 0.005)) * std::exp(-t / 1.6));

        // Crisp "FSHH" consonant attack right at 12:00 (0..42ms)
        float wn = norm(rng);
        float hp = wn - prevN; prevN = wn;
        float fshh = hp * static_cast<float>(std::exp(-t / 0.026) * (1.0 - std::exp(-t / 0.002))) * 0.42f;
        float s = std::tanh((vowel * 1.4f + fshh) * 1.4f) * 0.75f;
        b.setSample(0, i, s);
        b.setSample(1, i, s);
    }
    scratchVocalBuf = std::move(b);
}

void SamPlerAudioProcessor::prepareToPlay(double sampleRate, int samplesPerBlock)
{
    currentSampleRate = sampleRate > 0 ? sampleRate : 44100.0;
    juce::dsp::ProcessSpec spec { currentSampleRate, static_cast<juce::uint32>(samplesPerBlock), 2 };
    stabHpf.prepare(spec);
    stabLpf.prepare(spec);
    bassLpf1.prepare(spec);
    bassLpf2.prepare(spec);
    bassHpf.prepare(spec);
    sampleAHpf.prepare(spec);

    *bassLpf1.state = *juce::dsp::IIR::Coefficients<float>::makeLowPass(currentSampleRate, 140.0f);
    *bassLpf2.state = *juce::dsp::IIR::Coefficients<float>::makeLowPass(currentSampleRate, 140.0f);
    *bassHpf.state  = *juce::dsp::IIR::Coefficients<float>::makeHighPass(currentSampleRate, 32.0f);
    *sampleAHpf.state = *juce::dsp::IIR::Coefficients<float>::makeHighPass(currentSampleRate, 95.0f);

    stabReverb.setSampleRate(currentSampleRate);
    djReverb.setSampleRate(currentSampleRate);

    tempABuf.setSize(2, samplesPerBlock);
    tempBBuf.setSize(2, samplesPerBlock);
    tempBassBuf.setSize(2, samplesPerBlock);
    tempDrumBuf.setSize(2, samplesPerBlock);
    tempDjBuf.setSize(2, samplesPerBlock);

    const int ringLen = static_cast<int>(currentSampleRate * 2.0);
    stopState.ringL.assign(ringLen, 0.0f);
    stopState.ringR.assign(ringLen, 0.0f);
    stopState.ringWrite = 0;

    djState.echoL.assign(ringLen, 0.0f);
    djState.echoR.assign(ringLen, 0.0f);
    djState.echoWrite = 0;

    if (drumHits[Kick].getNumSamples() == 0) synthesizeDefaultDrumKit(currentSampleRate);
    if (bassNotes[0].getNumSamples() == 0) synthesizeDefaultBassPads(currentSampleRate);
    if (scratchVocalBuf.getNumSamples() == 0) synthesizeDefaultScratchVocal(currentSampleRate);
    sixteenthAccum = 0.0;
}

void SamPlerAudioProcessor::releaseResources() {}

bool SamPlerAudioProcessor::isBusesLayoutSupported(const BusesLayout& layouts) const
{
    return layouts.getMainOutputChannelSet() == juce::AudioChannelSet::stereo();
}

juce::AudioBuffer<float> SamPlerAudioProcessor::resamplePitch(
    const juce::AudioBuffer<float>& src, int startSample, int numSamples,
    float pitchSemitones, double srcRate, double dstRate)
{
    const double rate = std::pow(2.0, static_cast<double>(pitchSemitones) / 12.0) * (srcRate / dstRate);
    const int avail = juce::jmax(1, src.getNumSamples() - startSample);
    const int srcLen = juce::jmin(numSamples, avail);
    const int outLen = juce::jmax(64, static_cast<int>(std::round(srcLen / rate)));
    juce::AudioBuffer<float> out(2, outLen);
    out.clear();

    const int nCh = src.getNumChannels();
    for (int ch = 0; ch < 2; ++ch)
    {
        const float* inPtr = src.getReadPointer(juce::jmin(ch, nCh - 1));
        float* outPtr = out.getWritePointer(ch);
        for (int i = 0; i < outLen; ++i)
        {
            const double p = startSample + i * rate;
            const int i0 = static_cast<int>(p);
            const float f = static_cast<float>(p - i0);
            const float s0 = (i0 >= 0 && i0 < src.getNumSamples()) ? inPtr[i0] : 0.0f;
            const float s1 = (i0 + 1 >= 0 && i0 + 1 < src.getNumSamples()) ? inPtr[i0 + 1] : 0.0f;
            outPtr[i] = s0 * (1.0f - f) + s1 * f;
        }
        const int fade = juce::jmin(static_cast<int>(dstRate * 0.005), outLen / 4);
        for (int i = 0; i < fade; ++i)
        {
            const float r = static_cast<float>(i) / static_cast<float>(juce::jmax(1, fade));
            outPtr[i] *= r;
            outPtr[outLen - 1 - i] *= r;
        }
    }
    return out;
}

bool SamPlerAudioProcessor::loadSongA(const juce::File& file, double startSec, float pitchSemitones)
{
    std::unique_ptr<juce::AudioFormatReader> reader(formatManager.createReaderFor(file));
    if (!reader) return false;

    const int totalSamples = static_cast<int>(juce::jmin<juce::int64>(reader->lengthInSamples, static_cast<juce::int64>(reader->sampleRate * 300.0)));
    juce::AudioBuffer<float> raw(juce::jmax(1, static_cast<int>(reader->numChannels)), totalSamples);
    reader->read(&raw, 0, totalSamples, 0, true, true);

    const double bpm = effectiveBpm.load();
    const double twoBarSrcSec = (60.0 / bpm) * 8.0 * std::pow(2.0, static_cast<double>(pitchSemitones) / 12.0);
    const double sliceSrcSec = twoBarSrcSec / 16.0;
    const int sliceSrcSamples = juce::jmax(128, static_cast<int>(std::round(sliceSrcSec * reader->sampleRate)));
    const double safeStart = juce::jlimit(0.0, juce::jmax(0.0, (totalSamples / reader->sampleRate) - twoBarSrcSec), startSec);

    std::array<juce::AudioBuffer<float>, 16> newSlices;
    for (int i = 0; i < 16; ++i)
    {
        const int st = static_cast<int>(std::round((safeStart + i * sliceSrcSec) * reader->sampleRate));
        newSlices[i] = resamplePitch(raw, st, sliceSrcSamples, pitchSemitones, reader->sampleRate, currentSampleRate);
    }

    {
        std::lock_guard<std::mutex> lock(audioDataMutex);
        slicesA = std::move(newSlices);
    }
    {
        std::lock_guard<std::mutex> g(metaMutex);
        sampleAName = file.getFileName();
        sampleAPath = file.getFullPathName();
        sampleAStartSec = safeStart;
        sampleAPitchSt = pitchSemitones;
        statusText = "SLICED SONG A -> 16 PADS (" + file.getFileName() + ")";
    }
    return true;
}

bool SamPlerAudioProcessor::loadSongB(const juce::File& file, float pitchSemitones)
{
    std::unique_ptr<juce::AudioFormatReader> reader(formatManager.createReaderFor(file));
    if (!reader) return false;

    const int maxScan = static_cast<int>(juce::jmin<juce::int64>(reader->lengthInSamples, static_cast<juce::int64>(reader->sampleRate * 150.0)));
    juce::AudioBuffer<float> raw(juce::jmax(1, static_cast<int>(reader->numChannels)), maxScan);
    reader->read(&raw, 0, maxScan, 0, true, true);

    const float* ch0 = raw.getReadPointer(0);
    const double sr = reader->sampleRate;
    const int win = juce::jmax(64, static_cast<int>(sr * 0.08));
    const int hop = juce::jmax(32, static_cast<int>(sr * 0.04));

    struct Peak { float score; int samplePos; };
    std::vector<Peak> peaks;
    for (int i = static_cast<int>(sr); i < maxScan - static_cast<int>(sr); i += hop)
    {
        float prevE = 0.0f, curE = 0.0f;
        for (int k = 0; k < win; ++k) { prevE += std::abs(ch0[i - win + k]); curE += std::abs(ch0[i + k]); }
        const float flux = curE - prevE * 1.15f;
        if (flux > 0.01f) peaks.push_back({ flux * (0.5f + curE / win), i });
    }
    std::sort(peaks.begin(), peaks.end(), [](const Peak& a, const Peak& b) { return a.score > b.score; });

    std::vector<int> picked;
    const int minGap = static_cast<int>(sr * 2.2);
    for (const auto& pk : peaks)
    {
        bool ok = true;
        for (int prev : picked) if (std::abs(prev - pk.samplePos) < minGap) { ok = false; break; }
        if (ok) { picked.push_back(pk.samplePos); if (picked.size() >= 8) break; }
    }
    while (picked.size() < 8)
        picked.push_back(juce::jmin(maxScan - win * 4, static_cast<int>((picked.size() * 2.5 + 0.5) * sr)));

    const double bpm = effectiveBpm.load();
    const double stabDurSrc = (60.0 / bpm) * 0.72 * std::pow(2.0, static_cast<double>(pitchSemitones) / 12.0);
    const int stabSrcSamples = juce::jmax(256, static_cast<int>(std::round(stabDurSrc * sr)));

    std::array<juce::AudioBuffer<float>, 8> newStabs;
    for (int i = 0; i < 8; ++i)
    {
        auto buf = resamplePitch(raw, picked[i], stabSrcSamples, pitchSemitones, sr, currentSampleRate);
        const int n = buf.getNumSamples();
        const int decStart = static_cast<int>(n * 0.55);
        float sumSq = 0.0f;
        for (int c = 0; c < 2; ++c)
        {
            auto* d = buf.getWritePointer(c);
            for (int s = decStart; s < n; ++s)
            {
                const float r = 1.0f - static_cast<float>(s - decStart) / static_cast<float>(juce::jmax(1, n - decStart));
                d[s] *= std::pow(r, 1.6f);
            }
            for (int s = 0; s < n; ++s) sumSq += d[s] * d[s];
        }
        const float rms = std::sqrt(sumSq / static_cast<float>(juce::jmax(1, n * 2))) + 1e-6f;
        buf.applyGain(juce::jmin(4.0f, 0.16f / rms));
        newStabs[i] = std::move(buf);
    }

    {
        std::lock_guard<std::mutex> lock(audioDataMutex);
        stabsB = std::move(newStabs);
    }
    {
        std::lock_guard<std::mutex> g(metaMutex);
        sampleBName = file.getFileName();
        sampleBPath = file.getFullPathName();
        sampleBPitchSt = pitchSemitones;
        statusText = "EXTRACTED 8 STABS FROM SONG B (" + file.getFileName() + ")";
    }
    return true;
}

bool SamPlerAudioProcessor::loadDrumTrack(const juce::File& file)
{
    // Marley Marl Onset Splitter: detects single drum hits & classifies Kick, Snare, Hi-Hat, Clap!
    std::unique_ptr<juce::AudioFormatReader> reader(formatManager.createReaderFor(file));
    if (!reader) return false;

    const int maxScan = static_cast<int>(juce::jmin<juce::int64>(reader->lengthInSamples, static_cast<juce::int64>(reader->sampleRate * 60.0)));
    juce::AudioBuffer<float> raw(juce::jmax(1, static_cast<int>(reader->numChannels)), maxScan);
    reader->read(&raw, 0, maxScan, 0, true, true);

    const float* ch0 = raw.getReadPointer(0);
    const double sr = reader->sampleRate;
    const int hop = juce::jmax(64, static_cast<int>(sr * 0.015));
    const int win = hop * 2;

    std::vector<int> onsets;
    float prevE = 0.0f;
    int lastOnset = -static_cast<int>(sr);
    for (int i = 0; i < maxScan - win; i += hop)
    {
        float e = 0.0f;
        for (int k = 0; k < win; ++k) e += std::abs(ch0[i + k]);
        e /= static_cast<float>(win);
        if (e > 0.04f && e > prevE * 1.85f && (i - lastOnset) > static_cast<int>(sr * 0.07))
        {
            onsets.push_back(juce::jmax(0, i - static_cast<int>(sr * 0.004)));
            lastOnset = i;
        }
        prevE = 0.65f * prevE + 0.35f * e;
    }

    if (onsets.size() < 3) return false;

    // Classify hits via zero-crossing rate (high ZCR = hi-hat, low ZCR + strong low-pass energy = kick, mid ZCR = snare/clap)
    struct HitCand { int start, len; float rms, zcr, lowR, highR; };
    std::vector<HitCand> cands;
    for (size_t idx = 0; idx < onsets.size(); ++idx)
    {
        const int st = onsets[idx];
        const int nxt = (idx + 1 < onsets.size()) ? onsets[idx + 1] : maxScan;
        const int len = juce::jmin(static_cast<int>(sr * 0.36), nxt - st);
        if (len < static_cast<int>(sr * 0.04)) continue;

        float sumSq = 0.0f, lowSq = 0.0f, highSq = 0.0f;
        int zc = 0;
        float lp = 0.0f;
        for (int k = 0; k < len; ++k)
        {
            float s = ch0[st + k];
            sumSq += s * s;
            if (k > 0 && ((s >= 0.0f) != (ch0[st + k - 1] >= 0.0f))) ++zc;
            lp = 0.94f * lp + 0.06f * s; // ~400 Hz simple 1-pole LPF proxy
            lowSq += lp * lp;
            float hp = s - lp;
            highSq += hp * hp;
        }
        const float rms = std::sqrt(sumSq / static_cast<float>(len));
        if (rms < 0.02f) continue;
        const float zcr = static_cast<float>(zc) / static_cast<float>(len);
        const float lowR = lowSq / (sumSq + 1e-9f);
        const float highR = highSq / (sumSq + 1e-9f);
        cands.push_back({ st, len, rms, zcr, lowR, highR });
    }
    if (cands.empty()) return false;

    auto pickBest = [&](auto scoreFn) {
        return *std::max_element(cands.begin(), cands.end(), [&](const HitCand& a, const HitCand& b) { return scoreFn(a) < scoreFn(b); });
    };

    const auto bestKick  = pickBest([](const HitCand& c) { return c.lowR * (0.5f + c.rms) - 0.8f * c.zcr; });
    const auto bestHiHat = pickBest([](const HitCand& c) { return c.zcr * c.highR * (1.2f - c.lowR); });
    const auto bestSnare = pickBest([](const HitCand& c) { return c.rms * (1.0f - 0.8f * c.lowR) * (1.0f - std::abs(c.zcr - 0.14f) * 3.0f); });
    const auto bestClap  = pickBest([](const HitCand& c) { return c.rms * c.highR * (1.0f - std::abs(c.zcr - 0.22f) * 2.5f); });

    auto extractNorm = [&](const HitCand& c, float targetRms) {
        auto buf = resamplePitch(raw, c.start, c.len, 0.0f, sr, currentSampleRate);
        const int n = buf.getNumSamples();
        float sq = 0.0f;
        for (int ch = 0; ch < 2; ++ch)
            for (int i = 0; i < n; ++i) sq += buf.getSample(ch, i) * buf.getSample(ch, i);
        const float rms = std::sqrt(sq / static_cast<float>(juce::jmax(1, n * 2))) + 1e-6f;
        buf.applyGain(juce::jmin(5.0f, targetRms / rms));
        return buf;
    };

    {
        std::lock_guard<std::mutex> lock(audioDataMutex);
        drumHits[Kick]  = extractNorm(bestKick,  0.30f);
        drumHits[Snare] = extractNorm(bestSnare, 0.26f);
        drumHits[HiHat] = extractNorm(bestHiHat, 0.14f);
        drumHits[Clap]  = extractNorm(bestClap,  0.22f);
    }
    {
        std::lock_guard<std::mutex> g(metaMutex);
        drumTrackName = file.getFileName() + " (Split)";
        drumTrackPath = file.getFullPathName();
        statusText = "SPLIT DRUM TRACK -> KICK, SNARE, HAT, CLAP (" + file.getFileName() + ")";
    }
    return true;
}

bool SamPlerAudioProcessor::loadScratchVocal(const juce::File& file)
{
    std::unique_ptr<juce::AudioFormatReader> reader(formatManager.createReaderFor(file));
    if (!reader) return false;

    const int maxSamples = static_cast<int>(juce::jmin<juce::int64>(reader->lengthInSamples, static_cast<juce::int64>(reader->sampleRate * 8.0)));
    juce::AudioBuffer<float> raw(juce::jmax(1, static_cast<int>(reader->numChannels)), maxSamples);
    reader->read(&raw, 0, maxSamples, 0, true, true);

    // Auto-trim leading silence right to the 12:00 transient cue point!
    const float* ch0 = raw.getReadPointer(0);
    float peak = 0.0f;
    for (int i = 0; i < maxSamples; ++i) peak = juce::jmax(peak, std::abs(ch0[i]));
    const float thresh = juce::jmax(0.015f, peak * 0.08f);
    int start = 0;
    for (int i = 0; i < maxSamples; ++i)
        if (std::abs(ch0[i]) >= thresh) { start = juce::jmax(0, i - static_cast<int>(reader->sampleRate * 0.004)); break; }

    const int grabLen = juce::jmin(maxSamples - start, static_cast<int>(reader->sampleRate * 2.0));
    auto trimmed = resamplePitch(raw, start, grabLen, 0.0f, reader->sampleRate, currentSampleRate);

    // Normalize + subtle 12-bit vinyl cartridge warmth
    float sq = 0.0f;
    for (int c = 0; c < 2; ++c)
        for (int i = 0; i < trimmed.getNumSamples(); ++i) sq += trimmed.getSample(c, i) * trimmed.getSample(c, i);
    const float rms = std::sqrt(sq / static_cast<float>(juce::jmax(1, trimmed.getNumSamples() * 2))) + 1e-6f;
    trimmed.applyGain(juce::jmin(5.0f, 0.28f / rms));
    for (int c = 0; c < 2; ++c)
    {
        auto* p = trimmed.getWritePointer(c);
        for (int i = 0; i < trimmed.getNumSamples(); ++i) p[i] = std::tanh(p[i] * 1.4f);
    }

    {
        std::lock_guard<std::mutex> lock(audioDataMutex);
        scratchVocalBuf = std::move(trimmed);
    }
    {
        std::lock_guard<std::mutex> g(metaMutex);
        scratchVocalName = file.getFileName();
        scratchVocalPath = file.getFullPathName();
        statusText = "LOADED DJ SCRATCH VOCAL -> 12:00 CUE READY (" + file.getFileName() + ")";
    }
    return true;
}

SamPlerAudioProcessor::PadToken SamPlerAudioProcessor::getPadTokenForBankSlot(int padIndex0to15) const
{
    const auto mode = getBankMode();
    if (mode == BankMode::DrumsBassDj)
    {
        // UNIFIED 1-PAGE LIVE PERFORMANCE LAYOUT (7 Drums + 4 Bass + 5 DJ Scratches = 16 Pads!)
        //   P1-P4  [Z X C V]: KICK, SNARE, HAT, CLAP
        //   P5-P8  [A S D F]: BS1, BS2, BS3, BS4 (Playable Warm Pete Rock Bass)
        //   P9-P12 [Q W E R]: STOP, TOM HI, TOM MID, TOM LOW
        //   P13-P16[1 2 3 4]: BABY, CHIRP, XFRM, CRAB
        static constexpr std::array<PadToken, 16> jamPads = {{
            { 'D', Kick },  { 'D', Snare },  { 'D', HiHat },  { 'D', Clap },
            { 'S', 0 },     { 'S', 1 },      { 'S', 2 },      { 'S', 3 },
            { 'X', DjStop },{ 'D', TomHi },  { 'D', TomMid }, { 'D', TomLow },
            { 'X', DjBaby },{ 'X', DjChirp },{ 'X', DjTransform }, { 'X', DjCrab }
        }};
        return jamPads[juce::jlimit(0, 15, padIndex0to15)];
    }
    if (mode == BankMode::AllA)
        return { 'A', juce::jlimit(0, 15, padIndex0to15) };
    if (mode == BankMode::DjFx)
    {
        if (padIndex0to15 < 5) return { 'X', padIndex0to15 + 1 };
        if (padIndex0to15 < 8) return { 'S', padIndex0to15 - 5 };
        return { 'B', padIndex0to15 - 8 };
    }
    // MixAB: Pads 1..8 = Sample A key chops, Pads 9..16 = Sample B Stabs B1..B8
    static constexpr std::array<int, 8> mixAIdx = { 0, 1, 2, 4, 5, 8, 10, 12 };
    if (padIndex0to15 < 8) return { 'A', mixAIdx[padIndex0to15] };
    return { 'B', padIndex0to15 - 8 };
}

void SamPlerAudioProcessor::triggerDjFxLocked(DjFxType fx, double bpm)
{
    if (fx == DjNone) return;
    const double beatSamples = (60.0 / bpm) * currentSampleRate;
    if (fx == DjStop)
    {
        stopState.active = true;
        stopState.sampleCursor = 0;
        stopState.stopSamples = static_cast<int>(beatSamples * 0.90);
        stopState.silenceSamples = static_cast<int>(beatSamples * 0.15);
        stopState.brakeReadPos = 0.0;
        return;
    }
    djState.active = true;
    djState.type = fx;
    djState.sampleCursor = 0;
    djState.prevPlatterPos = 0.0;
    djState.totalSamples = static_cast<int>(beatSamples * (fx == DjTransform ? 2.0 : 1.5));
}

void SamPlerAudioProcessor::spawnVoiceLocked(PadToken tok, float velocity, int maxSamples)
{
    if (tok.bank == 'X')
    {
        triggerDjFxLocked(static_cast<DjFxType>(tok.index), effectiveBpm.load());
        return;
    }
    if (tok.bank == 'A')
    {
        if (slicesA[tok.index].getNumSamples() == 0) return;
        for (auto& v : voices) if (v.active && v.bank == 'A') v.active = false;
    }
    else if (tok.bank == 'B')
    {
        if (stabsB[tok.index].getNumSamples() == 0) return;
        currentChokeGain = 1.0f - apvts.getRawParameterValue("chokeDepth")->load();
    }
    else if (tok.bank == 'D')
    {
        if (drumHits[tok.index].getNumSamples() == 0) return;
        if (tok.index == Kick) currentKickDuck = 0.68f;
    }
    else if (tok.bank == 'S')
    {
        if (bassNotes[tok.index].getNumSamples() == 0) return;
        for (auto& v : voices) if (v.active && v.bank == 'S') v.active = false; // Monophonic bass choke!
    }
    else return;

    for (auto& v : voices)
    {
        if (!v.active)
        {
            v = { true, tok.bank, tok.index, 0.0, velocity, maxSamples };
            return;
        }
    }
    voices[0] = { true, tok.bank, tok.index, 0.0, velocity, maxSamples };
}

void SamPlerAudioProcessor::triggerAutoDrumFillStepLocked(int fillVariant, int step16, bool isBigFill)
{
    // 8 distinct rotating boom-bap drum fills on beats 3-4 (steps 8..15), plus a dramatic full-bar chorus fill!
    if (isBigFill)
    {
        switch (step16)
        {
            case 0: spawnVoiceLocked({'D', Kick}, 1.0f); break;
            case 2: spawnVoiceLocked({'D', Snare}, 0.68f); break;
            case 3: spawnVoiceLocked({'D', Kick}, 0.85f); break;
            case 4: spawnVoiceLocked({'D', Snare}, 0.98f); spawnVoiceLocked({'D', Clap}, 0.72f); break;
            case 6: spawnVoiceLocked({'D', Kick}, 0.90f); break;
            case 7: spawnVoiceLocked({'D', Snare}, 0.75f); break;
            case 8: spawnVoiceLocked({'D', TomHi}, 0.90f); break;
            case 9: spawnVoiceLocked({'D', TomHi}, 0.80f); break;
            case 10: spawnVoiceLocked({'D', TomMid}, 0.92f); break;
            case 11: spawnVoiceLocked({'D', TomMid}, 0.84f); break;
            case 12: spawnVoiceLocked({'D', Snare}, 1.0f); spawnVoiceLocked({'D', Clap}, 0.86f); break;
            case 13: spawnVoiceLocked({'D', TomLow}, 0.95f); break;
            case 14: spawnVoiceLocked({'D', TomLow}, 0.98f); spawnVoiceLocked({'D', Kick}, 0.85f); break;
            case 15: spawnVoiceLocked({'D', Snare}, 1.0f); spawnVoiceLocked({'D', Clap}, 0.90f); break;
            default: break;
        }
        return;
    }

    const int v = fillVariant % 8;
    if (v == 0) { // Crisp 16th snare pickup roll
        if (step16 == 10) spawnVoiceLocked({'D', Snare}, 0.42f);
        if (step16 == 11) spawnVoiceLocked({'D', Snare}, 0.56f);
        if (step16 == 12) spawnVoiceLocked({'D', Snare}, 0.95f);
        if (step16 == 13) spawnVoiceLocked({'D', Snare}, 0.62f);
        if (step16 == 14) spawnVoiceLocked({'D', Snare}, 0.82f);
        if (step16 == 15) { spawnVoiceLocked({'D', Snare}, 0.96f); spawnVoiceLocked({'D', Kick}, 0.75f); }
    } else if (v == 1) { // Dusty tom cascade
        if (step16 == 10) spawnVoiceLocked({'D', TomHi}, 0.88f);
        if (step16 == 11) spawnVoiceLocked({'D', TomHi}, 0.68f);
        if (step16 == 12) spawnVoiceLocked({'D', TomMid}, 0.92f);
        if (step16 == 13) spawnVoiceLocked({'D', TomMid}, 0.72f);
        if (step16 == 14) spawnVoiceLocked({'D', TomLow}, 0.96f);
        if (step16 == 15) { spawnVoiceLocked({'D', Kick}, 0.88f); spawnVoiceLocked({'D', Snare}, 0.78f); }
    } else if (v == 2) { // Syncopated kick-snare-clap bounce
        if (step16 == 9)  spawnVoiceLocked({'D', Kick}, 0.85f);
        if (step16 == 10) spawnVoiceLocked({'D', Snare}, 0.78f);
        if (step16 == 11) spawnVoiceLocked({'D', Kick}, 0.80f);
        if (step16 == 12) { spawnVoiceLocked({'D', Snare}, 0.92f); spawnVoiceLocked({'D', Clap}, 0.90f); }
        if (step16 == 14) spawnVoiceLocked({'D', Kick}, 0.84f);
        if (step16 == 15) spawnVoiceLocked({'D', Clap}, 0.90f);
    } else if (v == 3) { // Rimshot / tom turnaround
        if (step16 == 10) spawnVoiceLocked({'D', Snare}, 0.82f);
        if (step16 == 11) spawnVoiceLocked({'D', Clap}, 0.80f);
        if (step16 == 12) spawnVoiceLocked({'D', Snare}, 0.95f);
        if (step16 == 13) spawnVoiceLocked({'D', TomHi}, 0.84f);
        if (step16 == 14) spawnVoiceLocked({'D', TomLow}, 0.90f);
        if (step16 == 15) spawnVoiceLocked({'D', Snare}, 0.92f);
    } else if (v == 4) { // Snare accent + double kick pickup
        if (step16 == 12) { spawnVoiceLocked({'D', Snare}, 1.0f); spawnVoiceLocked({'D', Clap}, 0.72f); }
        if (step16 == 13) spawnVoiceLocked({'D', HiHat}, 0.80f);
        if (step16 == 14) spawnVoiceLocked({'D', Kick}, 0.88f);
        if (step16 == 15) { spawnVoiceLocked({'D', Snare}, 0.92f); spawnVoiceLocked({'D', Kick}, 0.88f); }
    } else if (v == 5) { // High-mid tom + ghost snare drag
        if (step16 == 8)  spawnVoiceLocked({'D', TomHi}, 0.84f);
        if (step16 == 10) spawnVoiceLocked({'D', TomMid}, 0.86f);
        if (step16 == 12) spawnVoiceLocked({'D', Snare}, 0.95f);
        if (step16 == 13) spawnVoiceLocked({'D', TomHi}, 0.80f);
        if (step16 == 14) spawnVoiceLocked({'D', TomLow}, 0.92f);
        if (step16 == 15) spawnVoiceLocked({'D', Kick}, 0.86f);
    } else if (v == 6) { // Offbeat clap-snare-tom call
        if (step16 == 9)  spawnVoiceLocked({'D', Clap}, 0.82f);
        if (step16 == 10) spawnVoiceLocked({'D', Kick}, 0.88f);
        if (step16 == 11) spawnVoiceLocked({'D', Snare}, 0.78f);
        if (step16 == 12) spawnVoiceLocked({'D', Clap}, 0.92f);
        if (step16 == 13) spawnVoiceLocked({'D', TomHi}, 0.82f);
        if (step16 == 14) spawnVoiceLocked({'D', Snare}, 0.86f);
        if (step16 == 15) spawnVoiceLocked({'D', TomLow}, 0.94f);
    } else { // Dilla staggered kick-tom-snare stumble
        if (step16 == 9)  spawnVoiceLocked({'D', Kick}, 0.86f);
        if (step16 == 11) spawnVoiceLocked({'D', TomMid}, 0.82f);
        if (step16 == 12) spawnVoiceLocked({'D', Snare}, 0.96f);
        if (step16 == 13) spawnVoiceLocked({'D', Kick}, 0.88f);
        if (step16 == 14) spawnVoiceLocked({'D', TomLow}, 0.86f);
        if (step16 == 15) { spawnVoiceLocked({'D', Snare}, 0.92f); spawnVoiceLocked({'D', Clap}, 0.65f); }
    }
}

void SamPlerAudioProcessor::triggerPadFromUI(PadToken token)
{
    const bool suppressAccomp = isSampleOnlyMode() && seqPlaying.load();
    if (!(suppressAccomp && (token.bank == 'D' || token.bank == 'S' || token.bank == 'X')))
    {
        std::lock_guard<std::mutex> lock(audioDataMutex);
        spawnVoiceLocked(token, 1.0f, -1);
    }

    // Strictly separate live recording:
    //   Sample A+B pads -> Sequencer 1 (Sample Chop Grid ONLY)
    //   Drum / Bass / DJ FX pads -> Sequencer 2 (Drum/Bass/DJ Grid ONLY)
    if (seqRecording.load() && seqPlaying.load() && countInBeats.load() <= 0)
    {
        if (token.bank == 'A' || token.bank == 'B')
        {
            setSampleGridSlot(getActiveSection(), (currentSampleStep.load() + 15) % 16, token);
        }
        else if (token.bank == 'D' && token.index < 4)
        {
            std::lock_guard<std::mutex> g(gridMutex);
            drumGrid[token.index][(currentDrumStep.load() + 15) % 16] = true;
        }
        else if (token.bank == 'S' && token.index >= 0 && token.index < 4)
        {
            std::lock_guard<std::mutex> g(gridMutex);
            bassGrid[(currentDrumStep.load() + 15) % 16] = token.index + 1;
        }
        else if (token.bank == 'X' && token.index >= 1 && token.index <= 5)
        {
            std::lock_guard<std::mutex> g(gridMutex);
            djGrid[(currentDrumStep.load() + 15) % 16] = static_cast<DjFxType>(token.index);
        }
    }
}

void SamPlerAudioProcessor::triggerPadIndexFromUI(int padIndex0to15)
{
    lastTriggeredPadSlot.store(padIndex0to15);
    triggerPadFromUI(getPadTokenForBankSlot(padIndex0to15));
}

void SamPlerAudioProcessor::setPlaying(bool shouldPlay, bool withRecord)
{
    if (shouldPlay)
    {
        sixteenthAccum = 0.0;
        totalSixteenthCounter = 0;
        currentSampleStep.store(0);
        currentDrumStep.store(0);
        currentBarCount.store(0);
        countInBeats.store(withRecord ? 4 : 0);
        seqRecording.store(withRecord);
        seqPlaying.store(true);
    }
    else
    {
        seqPlaying.store(false);
        seqRecording.store(false);
        countInBeats.store(0);
        std::lock_guard<std::mutex> lock(audioDataMutex);
        for (auto& v : voices) v.active = false;
        djState.active = false;
        stopState.active = false;
    }
}

SamPlerAudioProcessor::PadToken SamPlerAudioProcessor::getSampleGridSlot(SectionId sec, int step) const
{
    std::lock_guard<std::mutex> g(gridMutex);
    return sampleGrids[static_cast<int>(sec)][juce::jlimit(0, 15, step)];
}

void SamPlerAudioProcessor::setSampleGridSlot(SectionId sec, int step, PadToken tok)
{
    std::lock_guard<std::mutex> g(gridMutex);
    sampleGrids[static_cast<int>(sec)][juce::jlimit(0, 15, step)] = tok;
}

bool SamPlerAudioProcessor::getDrumGridStep(int lane0to3, int step0to15) const
{
    std::lock_guard<std::mutex> g(gridMutex);
    return drumGrid[juce::jlimit(0, 3, lane0to3)][juce::jlimit(0, 15, step0to15)];
}

void SamPlerAudioProcessor::toggleDrumGridStep(int lane0to3, int step0to15)
{
    std::lock_guard<std::mutex> g(gridMutex);
    auto& cell = drumGrid[juce::jlimit(0, 3, lane0to3)][juce::jlimit(0, 15, step0to15)];
    cell = !cell;
}

int SamPlerAudioProcessor::getBassGridStep(int step0to15) const
{
    std::lock_guard<std::mutex> g(gridMutex);
    return bassGrid[juce::jlimit(0, 15, step0to15)];
}

void SamPlerAudioProcessor::cycleBassGridStep(int step0to15, bool clearToNone)
{
    std::lock_guard<std::mutex> g(gridMutex);
    auto& cell = bassGrid[juce::jlimit(0, 15, step0to15)];
    cell = clearToNone ? 0 : (cell + 1) % 5;
}

SamPlerAudioProcessor::DjFxType SamPlerAudioProcessor::getDjGridStep(int step0to15) const
{
    std::lock_guard<std::mutex> g(gridMutex);
    return djGrid[juce::jlimit(0, 15, step0to15)];
}

void SamPlerAudioProcessor::cycleDjGridStep(int step0to15, bool clearToNone)
{
    std::lock_guard<std::mutex> g(gridMutex);
    auto& cell = djGrid[juce::jlimit(0, 15, step0to15)];
    cell = clearToNone ? DjNone : static_cast<DjFxType>((static_cast<int>(cell) + 1) % 6);
}

void SamPlerAudioProcessor::autoFlipAllSections()
{
    std::mt19937 rng(static_cast<unsigned>(juce::Time::getMillisecondCounter()));
    std::uniform_int_distribution<int> distA(0, 15), distB(0, 7);
    std::lock_guard<std::mutex> g(gridMutex);
    for (int i = 0; i < 16; ++i)
    {
        sampleGrids[0][i] = (i % 4 == 3 || i == 6 || i == 13) ? PadToken { 'B', distB(rng) } : PadToken { 'A', i };
        sampleGrids[1][i] = (i % 2 == 0 && i % 4 != 2) ? PadToken { 'B', distB(rng) } : PadToken { 'A', distA(rng) };
        static constexpr std::array<int, 8> hkA = { 0, 1, 4, 5, 8, 9, 12, 10 };
        sampleGrids[2][i] = (i % 2 == 1) ? PadToken { 'B', distB(rng) } : PadToken { 'A', hkA[(i / 2) % 8] };
        sampleGrids[3][i] = (i % 2 == 0) ? PadToken { 'B', distB(rng) } : PadToken { 'A', distA(rng) };
    }
    std::lock_guard<std::mutex> mg(metaMutex);
    statusText = "AUTO-FLIPPED NEW INTERMINGLED MPC ARRANGEMENT";
}

void SamPlerAudioProcessor::clearActiveSampleSection()
{
    std::lock_guard<std::mutex> g(gridMutex);
    const int s = activeSection.load();
    for (int i = 0; i < 16; ++i) sampleGrids[s][i] = { '-', 0 };
}

void SamPlerAudioProcessor::renderStabFilters(juce::AudioBuffer<float>& stabBuf)
{
    const float hpfHz = apvts.getRawParameterValue("stabHpf")->load();
    const float lpfHz = apvts.getRawParameterValue("stabLpf")->load();
    const float level = apvts.getRawParameterValue("stabLevel")->load();
    const float room  = apvts.getRawParameterValue("stabRoom")->load();

    *stabHpf.state = *juce::dsp::IIR::Coefficients<float>::makeHighPass(currentSampleRate, juce::jlimit(40.0f, 1500.0f, hpfHz));
    *stabLpf.state = *juce::dsp::IIR::Coefficients<float>::makeLowPass(currentSampleRate, juce::jlimit(600.0f, 16000.0f, lpfHz));

    juce::dsp::AudioBlock<float> block(stabBuf);
    juce::dsp::ProcessContextReplacing<float> ctx(block);
    stabHpf.process(ctx);
    stabLpf.process(ctx);

    for (int c = 0; c < stabBuf.getNumChannels(); ++c)
    {
        auto* p = stabBuf.getWritePointer(c);
        for (int i = 0; i < stabBuf.getNumSamples(); ++i)
            p[i] = std::tanh(p[i] * 1.35f) * 0.88f;
    }

    juce::Reverb::Parameters rp;
    rp.roomSize = 0.28f; rp.damping = 0.65f; rp.wetLevel = room; rp.dryLevel = 1.0f - room * 0.45f; rp.width = 0.85f;
    stabReverb.setParameters(rp);
    stabReverb.processStereo(stabBuf.getWritePointer(0), stabBuf.getWritePointer(1), stabBuf.getNumSamples());
    stabBuf.applyGain(level);
}

void SamPlerAudioProcessor::renderPeteRockBass(const juce::AudioBuffer<float>& sampleABuf, juce::AudioBuffer<float>& bassOut)
{
    // Real-time Pete Rock filtered & tape-saturated bass extracted straight from Sample A!
    const int n = sampleABuf.getNumSamples();
    for (int i = 0; i < n; ++i)
    {
        const float mono = 0.5f * (sampleABuf.getSample(0, i) + sampleABuf.getSample(1, i));
        bassOut.setSample(0, i, mono);
        bassOut.setSample(1, i, mono);
    }
    juce::dsp::AudioBlock<float> block(bassOut);
    juce::dsp::ProcessContextReplacing<float> ctx(block);
    bassLpf1.process(ctx);
    bassLpf2.process(ctx);
    bassHpf.process(ctx);

    const float bLvl = apvts.getRawParameterValue("bassLevel")->load();
    for (int c = 0; c < 2; ++c)
    {
        auto* p = bassOut.getWritePointer(c);
        for (int i = 0; i < n; ++i)
            p[i] = std::tanh(p[i] * 3.4f) * 0.85f * bLvl;
    }
}

void SamPlerAudioProcessor::renderDjScratch(juce::AudioBuffer<float>& djOut, double bpm)
{
    const int n = djOut.getNumSamples();
    djOut.clear();
    if (!djState.active || scratchVocalBuf.getNumSamples() < 64) return;

    const int srcLen = scratchVocalBuf.getNumSamples();
    const float* sL = scratchVocalBuf.getReadPointer(0);
    const float* sR = scratchVocalBuf.getReadPointer(juce::jmin(1, scratchVocalBuf.getNumChannels() - 1));
    const int echoDelay = juce::jlimit(64, static_cast<int>(djState.echoL.size()) - 2, static_cast<int>((60.0 / bpm) * 0.5 * currentSampleRate));
    const int ringSize = static_cast<int>(djState.echoL.size());

    for (int i = 0; i < n; ++i)
    {
        float outL = 0.0f, outR = 0.0f;
        if (djState.active)
        {
            const double u = static_cast<double>(djState.sampleCursor) / static_cast<double>(juce::jmax(1, djState.totalSamples));
            double posSec = 0.0;
            float fader = 1.0f;

            if (djState.type == DjBaby)
            {
                // Smooth sinusoidal Baby Scratch (2 cycles)
                posSec = 0.22 * 0.5 * (1.0 - std::cos(juce::MathConstants<double>::twoPi * 2.5 * u));
                fader = (u > 0.01 && u < 0.98) ? 1.0f : 0.0f;
            }
            else if (djState.type == DjChirp)
            {
                // Exact DJ Blakey Chirp (3 cycles: fader cut around apex!)
                const double cyc = u * 3.0;
                const double frac = cyc - std::floor(cyc);
                posSec = 0.19 * 0.5 * (1.0 - std::cos(juce::MathConstants<double>::twoPi * cyc));
                fader = (frac < 0.35 || frac > 0.63) ? 1.0f : 0.0f;
            }
            else if (djState.type == DjTransform)
            {
                // Steady forward glide + crisp 16th fader taps
                posSec = juce::jmin(0.85, u * 0.95);
                const double tap = u * 6.0;
                const double tf = tap - std::floor(tap);
                fader = (tf < 0.50) ? 1.0f : 0.0f;
            }
            else if (djState.type == DjCrab)
            {
                // Classic 4-finger DMC Crab: smooth forward sweep + 4 rapid 32nd-note flicks
                const double curve = 0.5 * (1.0 - std::cos(juce::MathConstants<double>::pi * u));
                posSec = 0.45 * curve;
                const double clk = u * 4.5;
                const double cf = clk - std::floor(clk);
                fader = (u < 0.88 && cf < 0.50) ? 1.0f : 0.0f;
            }

            const double posSamples = juce::jlimit(0.0, static_cast<double>(srcLen - 2), posSec * currentSampleRate);
            const double vel = std::abs(posSamples - djState.prevPlatterPos);
            djState.prevPlatterPos = posSamples;
            const float velGain = juce::jlimit(0.0f, 1.25f, static_cast<float>(std::pow(vel + 1e-5, 0.42)));

            const int idx0 = static_cast<int>(posSamples);
            const float fr = static_cast<float>(posSamples - idx0);
            outL = (sL[idx0] * (1.0f - fr) + sL[idx0 + 1] * fr) * velGain * fader;
            outR = (sR[idx0] * (1.0f - fr) + sR[idx0 + 1] * fr) * velGain * fader;

            if (++djState.sampleCursor >= djState.totalSamples)
                djState.active = false;
        }

        // Tempo-synced 1/8th DJ mixer echo
        const int rIdx = (djState.echoWrite - echoDelay + ringSize) % ringSize;
        const float eL = djState.echoL[rIdx] * 0.28f;
        const float eR = djState.echoR[rIdx] * 0.28f;
        djState.echoL[djState.echoWrite] = outL + eL * 0.45f;
        djState.echoR[djState.echoWrite] = outR + eR * 0.45f;
        djState.echoWrite = (djState.echoWrite + 1) % ringSize;

        djOut.setSample(0, i, std::tanh((outL + eL) * 1.3f));
        djOut.setSample(1, i, std::tanh((outR + eR) * 1.3f));
    }

    juce::Reverb::Parameters drp;
    drp.roomSize = 0.22f; drp.damping = 0.70f; drp.wetLevel = 0.14f; drp.dryLevel = 0.90f;
    djReverb.setParameters(drp);
    djReverb.processStereo(djOut.getWritePointer(0), djOut.getWritePointer(1), n);
    djOut.applyGain(apvts.getRawParameterValue("djLevel")->load());
}

void SamPlerAudioProcessor::applyQuickRecordStop(juce::AudioBuffer<float>& mixMusic)
{
    const int n = mixMusic.getNumSamples();
    const int ringSize = static_cast<int>(stopState.ringL.size());
    if (ringSize < 64) return;

    for (int i = 0; i < n; ++i)
    {
        const float inL = mixMusic.getSample(0, i);
        const float inR = mixMusic.getSample(1, i);
        stopState.ringL[stopState.ringWrite] = inL;
        stopState.ringR[stopState.ringWrite] = inR;

        if (stopState.active)
        {
            if (stopState.sampleCursor < stopState.stopSamples)
            {
                const double u = static_cast<double>(stopState.sampleCursor) / static_cast<double>(juce::jmax(1, stopState.stopSamples));
                const double vel = std::pow(1.0 - u, 1.85);
                if (stopState.sampleCursor == 0)
                    stopState.brakeReadPos = static_cast<double>(stopState.ringWrite);
                else
                    stopState.brakeReadPos = std::fmod(stopState.brakeReadPos + vel + ringSize, static_cast<double>(ringSize));

                const int idx0 = static_cast<int>(stopState.brakeReadPos) % ringSize;
                const int idx1 = (idx0 + 1) % ringSize;
                const float fr = static_cast<float>(stopState.brakeReadPos - std::floor(stopState.brakeReadPos));
                const float fade = (u > 0.88) ? static_cast<float>((1.0 - u) / 0.12) : 1.0f;
                mixMusic.setSample(0, i, (stopState.ringL[idx0] * (1.0f - fr) + stopState.ringL[idx1] * fr) * fade);
                mixMusic.setSample(1, i, (stopState.ringR[idx0] * (1.0f - fr) + stopState.ringR[idx1] * fr) * fade);
            }
            else
            {
                mixMusic.setSample(0, i, 0.0f);
                mixMusic.setSample(1, i, 0.0f);
            }
            if (++stopState.sampleCursor >= stopState.stopSamples + stopState.silenceSamples)
                stopState.active = false;
        }
        stopState.ringWrite = (stopState.ringWrite + 1) % ringSize;
    }
}

void SamPlerAudioProcessor::processBlock(juce::AudioBuffer<float>& buffer, juce::MidiBuffer& midiMessages)
{
    juce::ScopedNoDenormals noDenormals;
    const int numSamples = buffer.getNumSamples();
    buffer.clear();

    double bpm = static_cast<double>(apvts.getRawParameterValue("bpm")->load());
    if (apvts.getRawParameterValue("syncHost")->load() > 0.5f)
    {
        if (auto* ph = getPlayHead())
            if (auto pos = ph->getPosition())
                if (auto hostBpm = pos->getBpm())
                    if (*hostBpm >= 40.0 && *hostBpm <= 240.0) bpm = *hostBpm;
    }
    effectiveBpm.store(bpm);

    const bool sampleOnlyMode = isSampleOnlyMode();
    const bool suppressAccomp = sampleOnlyMode && seqPlaying.load();

    // Incoming MIDI notes C1..D#2 (36..51) trigger 16 active MPC pads!
    for (const auto meta : midiMessages)
    {
        const auto msg = meta.getMessage();
        if (msg.isNoteOn())
        {
            const int note = msg.getNoteNumber();
            if (note >= 36 && note < 52)
            {
                const int padIdx = note - 36;
                lastTriggeredPadSlot.store(padIdx);
                const auto tok = getPadTokenForBankSlot(padIdx);
                if (!(suppressAccomp && (tok.bank == 'D' || tok.bank == 'S' || tok.bank == 'X')))
                {
                    std::unique_lock<std::mutex> lk(audioDataMutex, std::try_to_lock);
                    if (lk.owns_lock()) spawnVoiceLocked(tok, msg.getFloatVelocity(), -1);
                }
                if (seqRecording.load() && seqPlaying.load() && countInBeats.load() <= 0)
                {
                    std::unique_lock<std::mutex> glk(gridMutex, std::try_to_lock);
                    if (glk.owns_lock())
                    {
                        if (tok.bank == 'A' || tok.bank == 'B')
                            sampleGrids[static_cast<int>(getActiveSection())][(currentSampleStep.load() + 15) % 16] = tok;
                        else if (tok.bank == 'D' && tok.index < 4)
                            drumGrid[tok.index][(currentDrumStep.load() + 15) % 16] = true;
                        else if (tok.bank == 'S' && tok.index >= 0 && tok.index < 4)
                            bassGrid[(currentDrumStep.load() + 15) % 16] = tok.index + 1;
                        else if (tok.bank == 'X' && tok.index >= 1 && tok.index <= 5)
                            djGrid[(currentDrumStep.load() + 15) % 16] = static_cast<DjFxType>(tok.index);
                    }
                }
            }
        }
    }

    auto ensureSize = [numSamples](juce::AudioBuffer<float>& b) {
        if (b.getNumSamples() < numSamples) b.setSize(2, numSamples, false, false, true);
        b.clear();
    };
    ensureSize(tempABuf); ensureSize(tempBBuf); ensureSize(tempBassBuf); ensureSize(tempDrumBuf); ensureSize(tempDjBuf);

    const double sixteenthSamples = (60.0 / bpm) * 0.25 * currentSampleRate;
    const double eighthSamples = sixteenthSamples * 2.0;

    // Advance DUAL Sequencer (16th-note Drum/DJ Grid + 8th-note Sample Chop Grid in lockstep!)
    if (seqPlaying.load())
    {
        sixteenthAccum += static_cast<double>(numSamples);
        if (sixteenthAccum >= sixteenthSamples)
        {
            sixteenthAccum -= sixteenthSamples;
            int ci = countInBeats.load();
            if (ci > 0)
            {
                if (totalSixteenthCounter % 4 == 0)
                {
                    clickSamplesLeft = static_cast<int>(currentSampleRate * 0.035);
                    clickAccent = (ci == 4);
                    clickPhase = 0.0f;
                    countInBeats.store(ci - 1);
                }
                ++totalSixteenthCounter;
                if (countInBeats.load() == 0) { totalSixteenthCounter = 0; currentDrumStep.store(0); currentSampleStep.store(0); currentBarCount.store(0); }
            }
            else
            {
                const int dStep = totalSixteenthCounter % 16;
                const int barNum = totalSixteenthCounter / 16;
                const int sStep = (totalSixteenthCounter / 2) % 16;
                currentDrumStep.store(dStep);
                currentBarCount.store(barNum);
                currentSampleStep.store(sStep);

                const bool autoFills = apvts.getRawParameterValue("autoFills")->load() > 0.5f;
                const bool autoRests = apvts.getRawParameterValue("autoRests")->load() > 0.5f;

                std::unique_lock<std::mutex> lk(audioDataMutex, std::try_to_lock);
                if (lk.owns_lock())
                {
                    // 1. Sequencer 1: Sample A+B Chop Grid fires every 8th note (even 16th steps!)
                    if (totalSixteenthCounter % 2 == 0)
                    {
                        const auto tok = getSampleGridSlot(getActiveSection(), sStep);
                        spawnVoiceLocked(tok, 1.0f, tok.bank == 'A' ? static_cast<int>(eighthSamples * 1.08) : -1);
                    }

                    // 2 & 3. Sequencer 2: Separate Drum + Bass + DJ FX Grid + Auto Drum Fills
                    //        Suppressed cleanly in Sample Only mode without modifying saved mute states!
                    if (!sampleOnlyMode)
                    {
                        const bool isBar8BigFill = autoFills && ((barNum % 8) == 7);
                        const bool isBar4SmallFill = autoFills && ((barNum % 4) == 3) && !isBar8BigFill;
                        const bool isDrumRestHalf = autoRests && ((barNum % 16) == 5) && (dStep >= 8);

                        if (dStep == 0 && isBar4SmallFill)
                            activeAutoFillVariant = (barNum / 4) % 8;

                        if (isBar8BigFill)
                        {
                            triggerAutoDrumFillStepLocked(0, dStep, true);
                        }
                        else if (isBar4SmallFill && dStep >= 8)
                        {
                            triggerAutoDrumFillStepLocked(activeAutoFillVariant, dStep, false);
                        }
                        else if (!isDrumRestHalf)
                        {
                            for (int lane = 0; lane < 4; ++lane)
                            {
                                if (getDrumGridStep(lane, dStep))
                                    spawnVoiceLocked({ 'D', lane }, (lane == HiHat && dStep % 2 == 1) ? 0.65f : 1.0f, -1);
                            }
                        }

                        // Sequenced Playable Bass lane + DJ FX lane inside Sequencer 2
                        const int bNote = getBassGridStep(dStep);
                        if (bNote > 0)
                            spawnVoiceLocked({ 'S', bNote - 1 }, 1.0f, static_cast<int>(sixteenthSamples * 3.6));

                        const auto djFx = getDjGridStep(dStep);
                        if (djFx != DjNone)
                            triggerDjFxLocked(djFx, bpm);
                    }
                }
                ++totalSixteenthCounter;
            }
        }
    }

    // Render all active Sample A, Sample B, Drum, and Playable Bass voices into separate buses
    juce::AudioBuffer<float> padBassBuf(2, numSamples);
    padBassBuf.clear();
    {
        std::unique_lock<std::mutex> lk(audioDataMutex, std::try_to_lock);
        if (lk.owns_lock())
        {
            for (auto& v : voices)
            {
                if (!v.active) continue;
                const auto& src = (v.bank == 'A') ? slicesA[v.sliceIndex]
                                : (v.bank == 'B') ? stabsB[v.sliceIndex]
                                : (v.bank == 'S') ? bassNotes[v.sliceIndex]
                                                  : drumHits[v.sliceIndex];
                const int srcLen = src.getNumSamples();
                if (srcLen == 0) { v.active = false; continue; }
                auto& dst = (v.bank == 'A') ? tempABuf
                          : (v.bank == 'B') ? tempBBuf
                          : (v.bank == 'S') ? padBassBuf
                                            : tempDrumBuf;

                for (int i = 0; i < numSamples; ++i)
                {
                    const int idx = static_cast<int>(v.playPos);
                    if (idx >= srcLen || v.samplesRemaining == 0) { v.active = false; break; }
                    dst.addSample(0, i, src.getSample(0, idx) * v.gain);
                    dst.addSample(1, i, src.getSample(1, idx) * v.gain);
                    v.playPos += 1.0;
                    if (v.samplesRemaining > 0) --v.samplesRemaining;
                }
            }
        }
    }

    // Effective mutes: Sample Only mode suppresses Bass, Drums, and DJ FX during playback
    // without touching the user's saved M SAMPLES / M BASS / M DRUMS / M DJ FX mute toggles!
    const bool muteSamples  = apvts.getRawParameterValue("muteSamples")->load() > 0.5f;
    const bool muteBass     = apvts.getRawParameterValue("muteBass")->load() > 0.5f;
    const bool muteDrums    = apvts.getRawParameterValue("muteDrums")->load() > 0.5f;
    const bool muteDj       = apvts.getRawParameterValue("muteDj")->load() > 0.5f;
    const bool effMuteBass  = muteBass  || suppressAccomp;
    const bool effMuteDrums = muteDrums || suppressAccomp;
    const bool effMuteDj    = muteDj    || suppressAccomp;
    const float aLvl = apvts.getRawParameterValue("sampleALevel")->load();
    const float dLvl = apvts.getRawParameterValue("drumLevel")->load();

    // 1. Extract Pete Rock Filtered Bass from raw Sample A BEFORE high-passing Sample A, then mix in playable Bass Pads!
    if (!effMuteBass)
    {
        renderPeteRockBass(tempABuf, tempBassBuf);
        const float bPadLvl = apvts.getRawParameterValue("bassLevel")->load();
        for (int c = 0; c < 2; ++c)
            tempBassBuf.addFrom(c, 0, padBassBuf, c, 0, numSamples, bPadLvl);
    }

    // 2. High-pass Sample A gently at 95 Hz in Full Arrangement so Pete Rock bass owns low end cleanly
    //    (in Sample Only playback, let Sample A play full-range naturally!)
    if (!suppressAccomp)
    {
        juce::dsp::AudioBlock<float> aBlk(tempABuf);
        juce::dsp::ProcessContextReplacing<float> aCtx(aBlk);
        sampleAHpf.process(aCtx);
    }

    // 3. Apply live Stab HPF/LPF/Warmth/Room on Bus B
    renderStabFilters(tempBBuf);

    // 4. Render Classic Vinyl DJ Scratches into tempDjBuf
    if (!effMuteDj)
        renderDjScratch(tempDjBuf, bpm);

    const float chokeRel = static_cast<float>(std::exp(-1.0 / (currentSampleRate * 0.14)));
    const float kickRel  = static_cast<float>(std::exp(-1.0 / (currentSampleRate * 0.085)));

    juce::AudioBuffer<float> musicMix(2, numSamples);
    musicMix.clear();
    for (int i = 0; i < numSamples; ++i)
    {
        currentChokeGain = 1.0f - (1.0f - currentChokeGain) * chokeRel;
        currentKickDuck  = 1.0f - (1.0f - currentKickDuck) * kickRel;
        const float kickDuck = suppressAccomp ? 1.0f : currentKickDuck;
        const float djDuck   = (djState.active && !effMuteDj) ? 0.68f : 1.0f;
        for (int c = 0; c < 2; ++c)
        {
            float m = 0.0f;
            if (!muteSamples)
                m += (tempABuf.getSample(c, i) * aLvl * currentChokeGain + tempBBuf.getSample(c, i)) * kickDuck * djDuck;
            if (!effMuteBass)
                m += tempBassBuf.getSample(c, i) * kickDuck;
            musicMix.setSample(c, i, m);
        }
    }

    // Apply real Technics SL-1200 Quick Record Stop brake onto the playing music!
    if (!effMuteDj) applyQuickRecordStop(musicMix);

    // Final stereo sum + soft analog master limiter
    for (int i = 0; i < numSamples; ++i)
    {
        float clickVal = 0.0f;
        if (clickSamplesLeft > 0)
        {
            const float freq = clickAccent ? 1320.0f : 880.0f;
            clickVal = std::sin(clickPhase) * 0.22f * (static_cast<float>(clickSamplesLeft) / static_cast<float>(currentSampleRate * 0.035));
            clickPhase += juce::MathConstants<float>::twoPi * freq / static_cast<float>(currentSampleRate);
            --clickSamplesLeft;
        }
        for (int c = 0; c < 2; ++c)
        {
            float out = musicMix.getSample(c, i) + clickVal;
            if (!effMuteDrums) out += tempDrumBuf.getSample(c, i) * dLvl;
            if (!effMuteDj)    out += tempDjBuf.getSample(c, i);
            buffer.setSample(c, i, std::tanh(out));
        }
    }
}

juce::AudioProcessorEditor* SamPlerAudioProcessor::createEditor()
{
    return new SamPlerAudioProcessorEditor(*this);
}

void SamPlerAudioProcessor::getStateInformation(juce::MemoryBlock& destData)
{
    auto state = apvts.copyState();
    std::unique_ptr<juce::XmlElement> xml(state.createXml());
    {
        std::lock_guard<std::mutex> g(metaMutex);
        xml->setAttribute("sampleAPath", sampleAPath);
        xml->setAttribute("sampleBPath", sampleBPath);
        xml->setAttribute("drumTrackPath", drumTrackPath);
        xml->setAttribute("scratchVocalPath", scratchVocalPath);
        xml->setAttribute("sampleAStartSec", sampleAStartSec);
        xml->setAttribute("sampleAPitchSt", sampleAPitchSt);
        xml->setAttribute("sampleBPitchSt", sampleBPitchSt);
    }
    {
        std::lock_guard<std::mutex> g(gridMutex);
        for (int s = 0; s < 4; ++s)
        {
            juce::StringArray arr;
            for (int i = 0; i < 16; ++i) arr.add(sampleGrids[s][i].toString());
            xml->setAttribute("sgrid_" + juce::String(s), arr.joinIntoString(","));
        }
        for (int l = 0; l < 4; ++l)
        {
            juce::String bits;
            for (int i = 0; i < 16; ++i) bits += drumGrid[l][i] ? "1" : "0";
            xml->setAttribute("dgrid_" + juce::String(l), bits);
        }
        juce::StringArray bss;
        for (int i = 0; i < 16; ++i) bss.add(juce::String(bassGrid[i]));
        xml->setAttribute("bgrid", bss.joinIntoString(","));
        juce::StringArray djs;
        for (int i = 0; i < 16; ++i) djs.add(juce::String(static_cast<int>(djGrid[i])));
        xml->setAttribute("djgrid", djs.joinIntoString(","));
    }
    xml->setAttribute("playbackMode", static_cast<int>(getPlaybackMode()));
    copyXmlToBinary(*xml, destData);
}

void SamPlerAudioProcessor::setStateInformation(const void* data, int sizeInBytes)
{
    std::unique_ptr<juce::XmlElement> xml(getXmlFromBinary(data, sizeInBytes));
    if (!xml || !xml->hasTagName(apvts.state.getType())) return;
    apvts.replaceState(juce::ValueTree::fromXml(*xml));
    if (xml->hasAttribute("playbackMode"))
    {
        const int pm = juce::jlimit(0, 1, xml->getIntAttribute("playbackMode", 0));
        if (auto* param = apvts.getParameter("playbackMode"))
            param->setValueNotifyingHost(pm == 1 ? 1.0f : 0.0f);
    }

    {
        std::lock_guard<std::mutex> g(gridMutex);
        for (int s = 0; s < 4; ++s)
        {
            auto csv = xml->getStringAttribute("sgrid_" + juce::String(s));
            if (csv.isNotEmpty())
            {
                auto toks = juce::StringArray::fromTokens(csv, ",", "");
                for (int i = 0; i < juce::jmin(16, toks.size()); ++i)
                    sampleGrids[s][i] = PadToken::fromString(toks[i]);
            }
        }
        for (int l = 0; l < 4; ++l)
        {
            auto bits = xml->getStringAttribute("dgrid_" + juce::String(l));
            if (bits.length() == 16)
                for (int i = 0; i < 16; ++i) drumGrid[l][i] = (bits[i] == '1');
        }
        auto bCsv = xml->getStringAttribute("bgrid");
        if (bCsv.isNotEmpty())
        {
            auto toks = juce::StringArray::fromTokens(bCsv, ",", "");
            for (int i = 0; i < juce::jmin(16, toks.size()); ++i)
                bassGrid[i] = juce::jlimit(0, 4, toks[i].getIntValue());
        }
        auto djCsv = xml->getStringAttribute("djgrid");
        if (djCsv.isNotEmpty())
        {
            auto toks = juce::StringArray::fromTokens(djCsv, ",", "");
            for (int i = 0; i < juce::jmin(16, toks.size()); ++i)
                djGrid[i] = static_cast<DjFxType>(juce::jlimit(0, 5, toks[i].getIntValue()));
        }
    }

    auto reload = [](const juce::String& p, auto fn) { if (p.isNotEmpty() && juce::File(p).existsAsFile()) fn(juce::File(p)); };
    reload(xml->getStringAttribute("sampleAPath"), [&](const juce::File& f) { loadSongA(f, xml->getDoubleAttribute("sampleAStartSec", 0.0), static_cast<float>(xml->getDoubleAttribute("sampleAPitchSt", 3.0))); });
    reload(xml->getStringAttribute("sampleBPath"), [&](const juce::File& f) { loadSongB(f, static_cast<float>(xml->getDoubleAttribute("sampleBPitchSt", 1.0))); });
    reload(xml->getStringAttribute("drumTrackPath"), [&](const juce::File& f) { loadDrumTrack(f); });
    reload(xml->getStringAttribute("scratchVocalPath"), [&](const juce::File& f) { loadScratchVocal(f); });
}

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter()
{
    return new SamPlerAudioProcessor();
}
