#pragma once

#include <JuceHeader.h>
#include <array>
#include <atomic>
#include <mutex>

class SamPlerAudioProcessor : public juce::AudioProcessor
{
public:
    enum class BankMode     { DrumsBassDj = 0, MixAB = 1, AllA = 2, DjFx = 3 };
    enum class SectionId    { VerseA = 0, VerseB = 1, Hook = 2, Breakdown = 3 };
    enum class PlaybackMode { FullArrangement = 0, SampleOnly = 1 };

    enum DrumLane { Kick = 0, Snare = 1, HiHat = 2, Clap = 3, TomHi = 4, TomMid = 5, TomLow = 6, NumDrumHits = 7 };
    enum DjFxType { DjNone = 0, DjBaby = 1, DjChirp = 2, DjTransform = 3, DjCrab = 4, DjStop = 5 };

    struct PadToken
    {
        char bank = '-'; // 'A' (0..15), 'B' (0..7), 'D' (0..6 drum hits), 'S' (0..3 bass notes), 'X' (1..5 DJ FX), '-' rest
        int index = 0;

        juce::String toString() const
        {
            if (bank == 'A') return "A" + juce::String(index + 1);
            if (bank == 'B') return "B" + juce::String(index + 1);
            if (bank == 'S') return "BS" + juce::String(index + 1);
            if (bank == 'D')
            {
                static constexpr const char* names[7] = { "KICK", "SNARE", "HAT", "CLAP", "TOM H", "TOM M", "TOM L" };
                return names[juce::jlimit(0, 6, index)];
            }
            if (bank == 'X')
            {
                static constexpr const char* fx[6] = { "-", "BABY", "CHIRP", "XFRM", "CRAB", "STOP" };
                return fx[juce::jlimit(0, 5, index)];
            }
            return "-";
        }

        static PadToken fromString(const juce::String& s)
        {
            auto u = s.trim().toUpperCase();
            if (u.startsWith("BS")) return { 'S', juce::jlimit(0, 3, u.substring(2).getIntValue() - 1) };
            if (u.startsWith("A")) return { 'A', juce::jlimit(0, 15, u.substring(1).getIntValue() - 1) };
            if (u.startsWith("B")) return { 'B', juce::jlimit(0, 7, u.substring(1).getIntValue() - 1) };
            if (u.startsWith("D")) return { 'D', juce::jlimit(0, 6, u.substring(1).getIntValue()) };
            if (u.startsWith("X")) return { 'X', juce::jlimit(0, 5, u.substring(1).getIntValue()) };
            return { '-', 0 };
        }
    };

    SamPlerAudioProcessor();
    ~SamPlerAudioProcessor() override = default;

    void prepareToPlay(double sampleRate, int samplesPerBlock) override;
    void releaseResources() override;
    bool isBusesLayoutSupported(const BusesLayout& layouts) const override;
    void processBlock(juce::AudioBuffer<float>&, juce::MidiBuffer&) override;

    juce::AudioProcessorEditor* createEditor() override;
    bool hasEditor() const override { return true; }

    const juce::String getName() const override { return "SAM-PLER"; }
    bool acceptsMidi() const override { return true; }
    bool producesMidi() const override { return false; }
    bool isMidiEffect() const override { return false; }
    double getTailLengthSeconds() const override { return 1.5; }

    int getNumPrograms() override { return 1; }
    int getCurrentProgram() override { return 0; }
    void setCurrentProgram(int) override {}
    const juce::String getProgramName(int) override { return "Default"; }
    void changeProgramName(int, const juce::String&) override {}

    void getStateInformation(juce::MemoryBlock& destData) override;
    void setStateInformation(const void* data, int sizeInBytes) override;

    // 4 Audio Track Loaders (Song A, Song B Stabs, Drum Break Splitter, Scratch Vocal)
    bool loadSongA(const juce::File& file, double startSec, float pitchSemitones);
    bool loadSongB(const juce::File& file, float pitchSemitones);
    bool loadDrumTrack(const juce::File& file);
    bool loadScratchVocal(const juce::File& file);

    // Pad Triggering & Live Recording
    void triggerPadFromUI(PadToken token);
    void triggerPadIndexFromUI(int padIndex0to15);
    PadToken getPadTokenForBankSlot(int padIndex0to15) const;

    // Transport & Mode
    void setPlaying(bool shouldPlay, bool withRecord = false);
    bool isSeqPlaying() const { return seqPlaying.load(); }
    bool isSeqRecording() const { return seqRecording.load(); }
    int getCurrentSampleStep() const { return currentSampleStep.load(); }
    int getCurrentDrumStep() const { return currentDrumStep.load(); }
    int getCurrentBarNumber() const { return currentBarCount.load(); }
    int getCountInRemaining() const { return countInBeats.load(); }

    void setBankMode(BankMode m) { bankMode.store(static_cast<int>(m)); }
    BankMode getBankMode() const { return static_cast<BankMode>(bankMode.load()); }

    void setActiveSection(SectionId s) { activeSection.store(static_cast<int>(s)); }
    SectionId getActiveSection() const { return static_cast<SectionId>(activeSection.load()); }

    // Sequencing Playback Mode (Full Arrangement vs Sample Only — preserves saved mutes)
    void setPlaybackMode(PlaybackMode m);
    PlaybackMode getPlaybackMode() const;
    bool isSampleOnlyMode() const { return getPlaybackMode() == PlaybackMode::SampleOnly; }

    // Sample Chop Grid (4 sections x 16 eighth-note steps = 2 bars)
    PadToken getSampleGridSlot(SectionId sec, int step) const;
    void setSampleGridSlot(SectionId sec, int step, PadToken tok);
    void autoFlipAllSections();
    void clearActiveSampleSection();

    // Separate Drum + Bass + DJ FX Sequencer Grid (1 bar = 16 sixteenth-note steps)
    // Lanes 0..3 = Kick, Snare, HiHat, Clap (bool velocity > 0)
    // Bass lane  = 0 (off), 1..4 (BS1..BS4 playable bass notes)
    // DJ FX lane = DjNone..DjStop
    bool getDrumGridStep(int lane0to3, int step0to15) const;
    void toggleDrumGridStep(int lane0to3, int step0to15);
    int getBassGridStep(int step0to15) const;
    void cycleBassGridStep(int step0to15, bool clearToNone = false);
    DjFxType getDjGridStep(int step0to15) const;
    void cycleDjGridStep(int step0to15, bool clearToNone = false);
    void loadDefaultBoomBapDrums();
    void clearDrumGrid();

    juce::String getSampleAName() const { std::lock_guard<std::mutex> g(metaMutex); return sampleAName; }
    juce::String getSampleBName() const { std::lock_guard<std::mutex> g(metaMutex); return sampleBName; }
    juce::String getDrumTrackName() const { std::lock_guard<std::mutex> g(metaMutex); return drumTrackName; }
    juce::String getScratchVocalName() const { std::lock_guard<std::mutex> g(metaMutex); return scratchVocalName; }
    double getEffectiveBpm() const { return effectiveBpm.load(); }
    juce::String getStatusText() const { std::lock_guard<std::mutex> g(metaMutex); return statusText; }
    int getLastTriggeredPadSlot() const { return lastTriggeredPadSlot.load(); }

    juce::AudioProcessorValueTreeState apvts;

private:
    static juce::AudioProcessorValueTreeState::ParameterLayout createParameterLayout();

    struct SampleVoice
    {
        bool active = false;
        char bank = 'A'; // 'A', 'B', 'D'
        int sliceIndex = 0;
        double playPos = 0.0;
        float gain = 1.0f;
        int samplesRemaining = -1;
    };

    struct DjScratchState
    {
        bool active = false;
        DjFxType type = DjNone;
        int sampleCursor = 0;
        int totalSamples = 0;
        double prevPlatterPos = 0.0;
        // Simple 1/8th note DJ echo ring buffer
        std::vector<float> echoL, echoR;
        int echoWrite = 0;
    };

    struct RecordStopState
    {
        bool active = false;
        int sampleCursor = 0;
        int stopSamples = 0;
        int silenceSamples = 0;
        std::vector<float> ringL, ringR;
        int ringWrite = 0;
        double brakeReadPos = 0.0;
    };

    void synthesizeDefaultDrumKit(double sr);
    void synthesizeDefaultBassPads(double sr);
    void synthesizeDefaultScratchVocal(double sr);
    void spawnVoiceLocked(PadToken tok, float velocity, int maxSamples = -1);
    void triggerDjFxLocked(DjFxType fx, double bpm);
    void triggerAutoDrumFillStepLocked(int fillVariant, int step16, bool isBigFill);
    void renderStabFilters(juce::AudioBuffer<float>& stabBuf);
    void renderPeteRockBass(const juce::AudioBuffer<float>& sampleABuf, juce::AudioBuffer<float>& bassOut);
    void renderDjScratch(juce::AudioBuffer<float>& djOut, double bpm);
    void applyQuickRecordStop(juce::AudioBuffer<float>& mixMusic);

    static juce::AudioBuffer<float> resamplePitch(const juce::AudioBuffer<float>& src, int startSample, int numSamples, float pitchSemitones, double srcRate, double dstRate);

    juce::AudioFormatManager formatManager;

    std::mutex audioDataMutex;
    std::array<juce::AudioBuffer<float>, 16> slicesA;
    std::array<juce::AudioBuffer<float>, 8> stabsB;
    std::array<juce::AudioBuffer<float>, NumDrumHits> drumHits;
    std::array<juce::AudioBuffer<float>, 4> bassNotes;
    juce::AudioBuffer<float> scratchVocalBuf;
    std::array<SampleVoice, 24> voices;
    DjScratchState djState;
    RecordStopState stopState;

    // Grids
    mutable std::mutex gridMutex;
    std::array<std::array<PadToken, 16>, 4> sampleGrids;
    std::array<std::array<bool, 16>, 4> drumGrid {};
    std::array<int, 16> bassGrid {};
    std::array<DjFxType, 16> djGrid {};

    // Real-time DSP Chains
    juce::dsp::ProcessorDuplicator<juce::dsp::IIR::Filter<float>, juce::dsp::IIR::Coefficients<float>> stabHpf;
    juce::dsp::ProcessorDuplicator<juce::dsp::IIR::Filter<float>, juce::dsp::IIR::Coefficients<float>> stabLpf;
    juce::dsp::ProcessorDuplicator<juce::dsp::IIR::Filter<float>, juce::dsp::IIR::Coefficients<float>> bassLpf1, bassLpf2, bassHpf;
    juce::dsp::ProcessorDuplicator<juce::dsp::IIR::Filter<float>, juce::dsp::IIR::Coefficients<float>> sampleAHpf;
    juce::Reverb stabReverb, djReverb;
    juce::AudioBuffer<float> tempABuf, tempBBuf, tempBassBuf, tempDrumBuf, tempDjBuf;

    float currentChokeGain = 1.0f;
    float currentKickDuck = 1.0f;
    float clickPhase = 0.0f;
    int clickSamplesLeft = 0;
    bool clickAccent = false;

    double currentSampleRate = 44100.0;
    double sixteenthAccum = 0.0;
    int totalSixteenthCounter = 0;
    int activeAutoFillVariant = 0;

    std::atomic<bool> seqPlaying { false };
    std::atomic<bool> seqRecording { false };
    std::atomic<int> currentSampleStep { 0 }; // 0..15 (eighth notes = 2 bars)
    std::atomic<int> currentDrumStep { 0 };   // 0..15 (sixteenth notes = 1 bar)
    std::atomic<int> currentBarCount { 0 };
    std::atomic<int> countInBeats { 0 };
    std::atomic<int> bankMode { 0 };
    std::atomic<int> activeSection { 0 };
    std::atomic<double> effectiveBpm { 87.8 };
    std::atomic<int> lastTriggeredPadSlot { -1 };

    mutable std::mutex metaMutex;
    juce::String sampleAName { "Drop Song A (MP3/WAV)" };
    juce::String sampleBName { "Drop Song B (MP3/WAV)" };
    juce::String drumTrackName { "Built-in Signature Kit" };
    juce::String scratchVocalName { "Built-in Battle Vocal" };
    juce::String sampleAPath, sampleBPath, drumTrackPath, scratchVocalPath;
    double sampleAStartSec = 0.0;
    float sampleAPitchSt = 3.0f;
    float sampleBPitchSt = 1.0f;
    juce::String statusText { "READY - SEPARATE SAMPLE & DRUM/DJ SEQUENCERS" };

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR(SamPlerAudioProcessor)
};
