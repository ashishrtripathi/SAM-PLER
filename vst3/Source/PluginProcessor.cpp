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

    // Initialize default DJ Premier intermingled MPC grids
    const std::array<const char*, 16> defVA = { "A1","A2","A3","B1","A5","A6","B2","A8","A9","A10","B3","A12","A13","B4","A15","B5" };
    const std::array<const char*, 16> defVB = { "B1","A2","B2","A4","A5","B3","A7","B4","B5","A10","B6","A12","A13","A14","B7","B8" };
    const std::array<const char*, 16> defHK = { "A1","B1","A2","B2","A5","A6","B3","B4","A9","B5","A10","B6","A13","B7","A11","B8" };
    const std::array<const char*, 16> defBD = { "B1","A1","B2","A3","B3","A5","B4","A7","B5","A9","B6","A11","B7","A13","B8","A15" };
    for (int i = 0; i < 16; ++i)
    {
        grids[0][i] = PadToken::fromString(defVA[i]);
        grids[1][i] = PadToken::fromString(defVB[i]);
        grids[2][i] = PadToken::fromString(defHK[i]);
        grids[3][i] = PadToken::fromString(defBD[i]);
    }
}

juce::AudioProcessorValueTreeState::ParameterLayout SamPlerAudioProcessor::createParameterLayout()
{
    std::vector<std::unique_ptr<juce::RangedAudioParameter>> p;
    p.push_back(std::make_unique<juce::AudioParameterFloat>("bpm", "BPM", juce::NormalisableRange<float>(60.0f, 170.0f, 0.1f), 87.8f));
    p.push_back(std::make_unique<juce::AudioParameterFloat>("stabHpf", "Stab HPF", juce::NormalisableRange<float>(100.0f, 800.0f, 1.0f, 0.5f), 320.0f));
    p.push_back(std::make_unique<juce::AudioParameterFloat>("stabLpf", "Stab LPF", juce::NormalisableRange<float>(1200.0f, 9500.0f, 10.0f, 0.5f), 3800.0f));
    p.push_back(std::make_unique<juce::AudioParameterFloat>("stabLevel", "Stab Level", juce::NormalisableRange<float>(0.0f, 1.5f, 0.01f), 0.82f));
    p.push_back(std::make_unique<juce::AudioParameterFloat>("stabRoom", "Stab Room", juce::NormalisableRange<float>(0.0f, 0.65f, 0.01f), 0.26f));
    p.push_back(std::make_unique<juce::AudioParameterFloat>("chokeDepth", "A Choke", juce::NormalisableRange<float>(0.0f, 0.95f, 0.01f), 0.65f));
    p.push_back(std::make_unique<juce::AudioParameterFloat>("sampleALevel", "Sample A Level", juce::NormalisableRange<float>(0.0f, 1.5f, 0.01f), 0.90f));
    p.push_back(std::make_unique<juce::AudioParameterBool>("syncHost", "Host BPM Sync", true));
    return { p.begin(), p.end() };
}

void SamPlerAudioProcessor::prepareToPlay(double sampleRate, int samplesPerBlock)
{
    currentSampleRate = sampleRate > 0 ? sampleRate : 44100.0;
    juce::dsp::ProcessSpec spec { currentSampleRate, static_cast<juce::uint32>(samplesPerBlock), 2 };
    stabHpf.prepare(spec);
    stabLpf.prepare(spec);
    stabReverb.setSampleRate(currentSampleRate);
    tempABuf.setSize(2, samplesPerBlock);
    tempBBuf.setSize(2, samplesPerBlock);
    stepSampleAccum = 0.0;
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
        // Smooth 5ms anti-click edges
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
    loadedACount.store(16);
    {
        std::lock_guard<std::mutex> g(metaMutex);
        sampleAName = file.getFileName();
        sampleAPath = file.getFullPathName();
        sampleAStartSec = safeStart;
        sampleAPitchSt = pitchSemitones;
        statusText = "SLICED SONG A -> 16 MPC PADS (" + file.getFileName() + ")";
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

    // Onset-flux transient peak detector for 8 distinct musical stabs spaced >= 2.2s apart
    const float* ch0 = raw.getReadPointer(0);
    const double sr = reader->sampleRate;
    const int win = juce::jmax(64, static_cast<int>(sr * 0.08));
    const int hop = juce::jmax(32, static_cast<int>(sr * 0.04));

    struct Peak { float score; int samplePos; };
    std::vector<Peak> peaks;
    for (int i = static_cast<int>(sr); i < maxScan - static_cast<int>(sr); i += hop)
    {
        float prevE = 0.0f, curE = 0.0f;
        for (int k = 0; k < win; ++k)
        {
            prevE += std::abs(ch0[i - win + k]);
            curE += std::abs(ch0[i + k]);
        }
        const float flux = curE - prevE * 1.15f;
        if (flux > 0.01f)
            peaks.push_back({ flux * (0.5f + curE / win), i });
    }
    std::sort(peaks.begin(), peaks.end(), [](const Peak& a, const Peak& b) { return a.score > b.score; });

    std::vector<int> picked;
    const int minGap = static_cast<int>(sr * 2.2);
    for (const auto& pk : peaks)
    {
        bool farEnough = true;
        for (int prev : picked)
            if (std::abs(prev - pk.samplePos) < minGap) { farEnough = false; break; }
        if (farEnough)
        {
            picked.push_back(pk.samplePos);
            if (picked.size() >= 8) break;
        }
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
        // Sculpt smooth musical release over last 45% + normalize RMS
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
        const float gain = juce::jmin(4.0f, 0.16f / rms);
        buf.applyGain(gain);
        newStabs[i] = std::move(buf);
    }

    {
        std::lock_guard<std::mutex> lock(audioDataMutex);
        stabsB = std::move(newStabs);
    }
    loadedBCount.store(8);
    {
        std::lock_guard<std::mutex> g(metaMutex);
        sampleBName = file.getFileName();
        sampleBPath = file.getFullPathName();
        sampleBPitchSt = pitchSemitones;
        statusText = "EXTRACTED 8 STABS FROM SONG B (" + file.getFileName() + ")";
    }
    return true;
}

SamPlerAudioProcessor::PadToken SamPlerAudioProcessor::getPadTokenForBankSlot(int padIndex0to15) const
{
    const auto mode = getBankMode();
    if (mode == BankMode::AllA)
        return { 'A', juce::jlimit(0, 15, padIndex0to15) };
    if (mode == BankMode::AllB)
        return { 'B', padIndex0to15 % 8 };
    // MixAB: Pads 0..7 = key Sample A chops, Pads 8..15 = Sample B Stabs B1..B8
    static constexpr std::array<int, 8> mixAIdx = { 0, 1, 2, 4, 5, 8, 10, 12 };
    if (padIndex0to15 < 8)
        return { 'A', mixAIdx[padIndex0to15] };
    return { 'B', padIndex0to15 - 8 };
}

void SamPlerAudioProcessor::spawnVoiceLocked(PadToken tok, float velocity, int maxSamples)
{
    if (tok.bank != 'A' && tok.bank != 'B') return;
    if (tok.bank == 'A' && slicesA[tok.index].getNumSamples() == 0) return;
    if (tok.bank == 'B' && stabsB[tok.index].getNumSamples() == 0) return;

    // Monophonic choke on Sample A slices (classic MPC choke group!)
    if (tok.bank == 'A')
    {
        for (auto& v : voices)
            if (v.active && v.bank == 'A') v.active = false;
    }
    else if (tok.bank == 'B')
    {
        // Trigger smooth A-choke dip when a Sample B stab hits
        const float choke = apvts.getRawParameterValue("chokeDepth")->load();
        currentChokeGain = 1.0f - choke;
    }

    for (auto& v : voices)
    {
        if (!v.active)
        {
            v.active = true;
            v.bank = tok.bank;
            v.sliceIndex = tok.index;
            v.playPos = 0.0;
            v.gain = velocity;
            v.samplesRemaining = maxSamples;
            return;
        }
    }
    // Steal voice 0 if all busy
    voices[0] = { true, tok.bank, tok.index, 0.0, velocity, maxSamples };
}

void SamPlerAudioProcessor::triggerPadFromUI(PadToken token)
{
    {
        std::lock_guard<std::mutex> lock(audioDataMutex);
        spawnVoiceLocked(token, 1.0f, -1);
    }
    // Live quantized recording onto the 16-step grid!
    if (seqRecording.load() && seqPlaying.load() && countInBeats.load() <= 0)
    {
        const int slot = (currentStep.load() + 15) % 16;
        setGridSlot(getActiveSection(), slot, token);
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
        stepSampleAccum = 0.0;
        currentStep.store(0);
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
    }
}

SamPlerAudioProcessor::PadToken SamPlerAudioProcessor::getGridSlot(SectionId sec, int step) const
{
    std::lock_guard<std::mutex> g(gridMutex);
    return grids[static_cast<int>(sec)][juce::jlimit(0, 15, step)];
}

void SamPlerAudioProcessor::setGridSlot(SectionId sec, int step, PadToken tok)
{
    std::lock_guard<std::mutex> g(gridMutex);
    grids[static_cast<int>(sec)][juce::jlimit(0, 15, step)] = tok;
}

void SamPlerAudioProcessor::autoFlipAllSections()
{
    std::mt19937 rng(static_cast<unsigned>(juce::Time::getMillisecondCounter()));
    std::uniform_int_distribution<int> distA(0, 15), distB(0, 7);
    std::lock_guard<std::mutex> g(gridMutex);
    for (int i = 0; i < 16; ++i)
    {
        grids[0][i] = (i % 4 == 3 || i == 6 || i == 13) ? PadToken { 'B', distB(rng) } : PadToken { 'A', i };
        grids[1][i] = (i % 2 == 0 && i % 4 != 2) ? PadToken { 'B', distB(rng) } : PadToken { 'A', distA(rng) };
        static constexpr std::array<int, 8> hkA = { 0, 1, 4, 5, 8, 9, 12, 10 };
        grids[2][i] = (i % 2 == 1) ? PadToken { 'B', distB(rng) } : PadToken { 'A', hkA[(i / 2) % 8] };
        grids[3][i] = (i % 2 == 0) ? PadToken { 'B', distB(rng) } : PadToken { 'A', distA(rng) };
    }
    std::lock_guard<std::mutex> mg(metaMutex);
    statusText = "AUTO-FLIPPED NEW INTERMINGLED MPC ARRANGEMENT";
}

void SamPlerAudioProcessor::clearActiveSection()
{
    std::lock_guard<std::mutex> g(gridMutex);
    const int s = activeSection.load();
    for (int i = 0; i < 16; ++i) grids[s][i] = { '-', 0 };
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

    // Subtle 12-bit SP-1200 vinyl warmth on stabs
    for (int c = 0; c < stabBuf.getNumChannels(); ++c)
    {
        auto* p = stabBuf.getWritePointer(c);
        for (int i = 0; i < stabBuf.getNumSamples(); ++i)
            p[i] = std::tanh(p[i] * 1.35f) * 0.88f;
    }

    juce::Reverb::Parameters rp;
    rp.roomSize = 0.28f;
    rp.damping = 0.65f;
    rp.wetLevel = room;
    rp.dryLevel = 1.0f - room * 0.45f;
    rp.width = 0.85f;
    stabReverb.setParameters(rp);
    stabReverb.processStereo(stabBuf.getWritePointer(0), stabBuf.getWritePointer(1), stabBuf.getNumSamples());
    stabBuf.applyGain(level);
}

void SamPlerAudioProcessor::processBlock(juce::AudioBuffer<float>& buffer, juce::MidiBuffer& midiMessages)
{
    juce::ScopedNoDenormals noDenormals;
    const int numSamples = buffer.getNumSamples();
    buffer.clear();

    // Sync BPM from DAW Host when available & enabled
    double bpm = static_cast<double>(apvts.getRawParameterValue("bpm")->load());
    if (apvts.getRawParameterValue("syncHost")->load() > 0.5f)
    {
        if (auto* ph = getPlayHead())
        {
            if (auto pos = ph->getPosition())
            {
                if (auto hostBpm = pos->getBpm())
                    if (*hostBpm >= 40.0 && *hostBpm <= 240.0)
                        bpm = *hostBpm;
            }
        }
    }
    effectiveBpm.store(bpm);

    // Handle incoming MIDI notes C1..D#2 (36..51) -> 16 MPC Pads!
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
                std::unique_lock<std::mutex> lk(audioDataMutex, std::try_to_lock);
                if (lk.owns_lock())
                    spawnVoiceLocked(tok, msg.getFloatVelocity(), -1);
                if (seqRecording.load() && seqPlaying.load() && countInBeats.load() <= 0)
                    setGridSlot(getActiveSection(), (currentStep.load() + 15) % 16, tok);
            }
        }
    }

    if (tempABuf.getNumSamples() < numSamples) tempABuf.setSize(2, numSamples, false, false, true);
    if (tempBBuf.getNumSamples() < numSamples) tempBBuf.setSize(2, numSamples, false, false, true);
    tempABuf.clear();
    tempBBuf.clear();

    const double eighthSamples = (60.0 / bpm) * 0.5 * currentSampleRate;

    // Advance internal 16-step sequencer
    if (seqPlaying.load())
    {
        stepSampleAccum += static_cast<double>(numSamples);
        if (stepSampleAccum >= eighthSamples)
        {
            stepSampleAccum -= eighthSamples;
            int ci = countInBeats.load();
            if (ci > 0)
            {
                // Click every quarter note (2 eighth steps) during count-in
                const int s = currentStep.load();
                if (s % 2 == 0)
                {
                    clickSamplesLeft = static_cast<int>(currentSampleRate * 0.035);
                    clickAccent = (ci == 4);
                    clickPhase = 0.0f;
                    countInBeats.store(ci - 1);
                }
                currentStep.store((s + 1) % 16);
                if (countInBeats.load() == 0) currentStep.store(0);
            }
            else
            {
                const int step = currentStep.load();
                const auto tok = getGridSlot(getActiveSection(), step);
                std::unique_lock<std::mutex> lk(audioDataMutex, std::try_to_lock);
                if (lk.owns_lock())
                    spawnVoiceLocked(tok, 1.0f, tok.bank == 'A' ? static_cast<int>(eighthSamples * 1.08) : -1);
                currentStep.store((step + 1) % 16);
            }
        }
    }

    // Render active voices into separate Sample A & Sample B buses
    {
        std::unique_lock<std::mutex> lk(audioDataMutex, std::try_to_lock);
        if (lk.owns_lock())
        {
            for (auto& v : voices)
            {
                if (!v.active) continue;
                const auto& src = (v.bank == 'A') ? slicesA[v.sliceIndex] : stabsB[v.sliceIndex];
                const int srcLen = src.getNumSamples();
                if (srcLen == 0) { v.active = false; continue; }
                auto& dst = (v.bank == 'A') ? tempABuf : tempBBuf;

                for (int i = 0; i < numSamples; ++i)
                {
                    const int idx = static_cast<int>(v.playPos);
                    if (idx >= srcLen || (v.samplesRemaining == 0))
                    {
                        v.active = false;
                        break;
                    }
                    dst.addSample(0, i, src.getSample(0, idx) * v.gain);
                    dst.addSample(1, i, src.getSample(1, idx) * v.gain);
                    v.playPos += 1.0;
                    if (v.samplesRemaining > 0) --v.samplesRemaining;
                }
            }
        }
    }

    // Apply live Stab Filter + Room Glue on Bus B
    renderStabFilters(tempBBuf);

    // Smooth recovery of Sample A Choke envelope + mix both buses into stereo output
    const float aLvl = apvts.getRawParameterValue("sampleALevel")->load();
    const float releaseCoeff = static_cast<float>(std::exp(-1.0 / (currentSampleRate * 0.14)));
    for (int i = 0; i < numSamples; ++i)
    {
        currentChokeGain = 1.0f - (1.0f - currentChokeGain) * releaseCoeff;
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
            const float s = tempABuf.getSample(c, i) * aLvl * currentChokeGain + tempBBuf.getSample(c, i) + clickVal;
            buffer.setSample(c, i, std::tanh(s));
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
        xml->setAttribute("sampleAStartSec", sampleAStartSec);
        xml->setAttribute("sampleAPitchSt", sampleAPitchSt);
        xml->setAttribute("sampleBPitchSt", sampleBPitchSt);
    }
    {
        std::lock_guard<std::mutex> g(gridMutex);
        for (int s = 0; s < 4; ++s)
        {
            juce::StringArray arr;
            for (int i = 0; i < 16; ++i) arr.add(grids[s][i].toString());
            xml->setAttribute("grid_" + juce::String(s), arr.joinIntoString(","));
        }
    }
    copyXmlToBinary(*xml, destData);
}

void SamPlerAudioProcessor::setStateInformation(const void* data, int sizeInBytes)
{
    std::unique_ptr<juce::XmlElement> xml(getXmlFromBinary(data, sizeInBytes));
    if (!xml || !xml->hasTagName(apvts.state.getType())) return;
    apvts.replaceState(juce::ValueTree::fromXml(*xml));

    {
        std::lock_guard<std::mutex> g(gridMutex);
        for (int s = 0; s < 4; ++s)
        {
            auto csv = xml->getStringAttribute("grid_" + juce::String(s));
            if (csv.isNotEmpty())
            {
                auto toks = juce::StringArray::fromTokens(csv, ",", "");
                for (int i = 0; i < juce::jmin(16, toks.size()); ++i)
                    grids[s][i] = PadToken::fromString(toks[i]);
            }
        }
    }

    const auto aPath = xml->getStringAttribute("sampleAPath");
    const auto bPath = xml->getStringAttribute("sampleBPath");
    if (aPath.isNotEmpty() && juce::File(aPath).existsAsFile())
        loadSongA(juce::File(aPath), xml->getDoubleAttribute("sampleAStartSec", 0.0), static_cast<float>(xml->getDoubleAttribute("sampleAPitchSt", 3.0)));
    if (bPath.isNotEmpty() && juce::File(bPath).existsAsFile())
        loadSongB(juce::File(bPath), static_cast<float>(xml->getDoubleAttribute("sampleBPitchSt", 1.0)));
}

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter()
{
    return new SamPlerAudioProcessor();
}
