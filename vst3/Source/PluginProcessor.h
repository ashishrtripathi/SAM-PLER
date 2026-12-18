#pragma once

#include <JuceHeader.h>
#include <array>
#include <atomic>
#include <mutex>

class SamPlerAudioProcessor : public juce::AudioProcessor
{
public:
    enum class BankMode { MixAB = 0, AllA = 1, AllB = 2 };
    enum class SectionId { VerseA = 0, VerseB = 1, Hook = 2, Breakdown = 3 };

    struct PadToken
    {
        char bank = '-'; // 'A', 'B', or '-'
        int index = 0;   // 0..15 for A, 0..7 for B

        juce::String toString() const
        {
            if (bank == 'A') return "A" + juce::String(index + 1);
            if (bank == 'B') return "B" + juce::String(index + 1);
            return "-";
        }
        static PadToken fromString(const juce::String& s)
        {
            auto u = s.trim().toUpperCase();
            if (u.startsWith("A")) return { 'A', juce::jlimit(0, 15, u.substring(1).getIntValue() - 1) };
            if (u.startsWith("B")) return { 'B', juce::jlimit(0, 7, u.substring(1).getIntValue() - 1) };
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

    // Sample loading & slicing (safe to call from UI thread)
    bool loadSongA(const juce::File& file, double startSec, float pitchSemitones);
    bool loadSongB(const juce::File& file, float pitchSemitones);

    // Pad triggering & live recording
    void triggerPadFromUI(PadToken token);
    void triggerPadIndexFromUI(int padIndex0to15);
    PadToken getPadTokenForBankSlot(int padIndex0to15) const;

    // Sequencer & Grid API
    void setPlaying(bool shouldPlay, bool withRecord = false);
    bool isSeqPlaying() const { return seqPlaying.load(); }
    bool isSeqRecording() const { return seqRecording.load(); }
    int getCurrentStep() const { return currentStep.load(); }
    int getCountInRemaining() const { return countInBeats.load(); }

    void setBankMode(BankMode m) { bankMode.store(static_cast<int>(m)); }
    BankMode getBankMode() const { return static_cast<BankMode>(bankMode.load()); }

    void setActiveSection(SectionId s) { activeSection.store(static_cast<int>(s)); }
    SectionId getActiveSection() const { return static_cast<SectionId>(activeSection.load()); }

    PadToken getGridSlot(SectionId sec, int step) const;
    void setGridSlot(SectionId sec, int step, PadToken tok);
    void autoFlipAllSections();
    void clearActiveSection();

    juce::String getSampleAName() const { std::lock_guard<std::mutex> g(metaMutex); return sampleAName; }
    juce::String getSampleBName() const { std::lock_guard<std::mutex> g(metaMutex); return sampleBName; }
    int getLoadedACount() const { return loadedACount.load(); }
    int getLoadedBCount() const { return loadedBCount.load(); }
    double getEffectiveBpm() const { return effectiveBpm.load(); }
    juce::String getStatusText() const { std::lock_guard<std::mutex> g(metaMutex); return statusText; }
    int getLastTriggeredPadSlot() const { return lastTriggeredPadSlot.load(); }

    juce::AudioProcessorValueTreeState apvts;

private:
    static juce::AudioProcessorValueTreeState::ParameterLayout createParameterLayout();

    struct Voice
    {
        bool active = false;
        char bank = 'A';
        int sliceIndex = 0;
        double playPos = 0.0;
        float gain = 1.0f;
        int samplesRemaining = -1;
    };

    void spawnVoiceLocked(PadToken tok, float velocity, int maxSamples = -1);
    void renderStabFilters(juce::AudioBuffer<float>& stabBuf);
    static juce::AudioBuffer<float> resamplePitch(const juce::AudioBuffer<float>& src, int startSample, int numSamples, float pitchSemitones, double srcRate, double dstRate);

    juce::AudioFormatManager formatManager;

    std::mutex audioDataMutex;
    std::array<juce::AudioBuffer<float>, 16> slicesA;
    std::array<juce::AudioBuffer<float>, 8> stabsB;
    std::array<Voice, 16> voices;

    // 4 sections x 16 steps
    mutable std::mutex gridMutex;
    std::array<std::array<PadToken, 16>, 4> grids;

    // Real-time Stab DSP chain
    juce::dsp::ProcessorDuplicator<juce::dsp::IIR::Filter<float>, juce::dsp::IIR::Coefficients<float>> stabHpf;
    juce::dsp::ProcessorDuplicator<juce::dsp::IIR::Filter<float>, juce::dsp::IIR::Coefficients<float>> stabLpf;
    juce::Reverb stabReverb;
    juce::AudioBuffer<float> tempABuf, tempBBuf;
    float currentChokeGain = 1.0f;
    float clickPhase = 0.0f;
    int clickSamplesLeft = 0;
    bool clickAccent = false;

    double currentSampleRate = 44100.0;
    double stepSampleAccum = 0.0;
    std::atomic<bool> seqPlaying { false };
    std::atomic<bool> seqRecording { false };
    std::atomic<int> currentStep { 0 };
    std::atomic<int> countInBeats { 0 };
    std::atomic<int> bankMode { 0 };
    std::atomic<int> activeSection { 0 };
    std::atomic<int> loadedACount { 0 };
    std::atomic<int> loadedBCount { 0 };
    std::atomic<double> effectiveBpm { 87.8 };
    std::atomic<int> lastTriggeredPadSlot { -1 };

    mutable std::mutex metaMutex;
    juce::String sampleAName { "Drop Song A (MP3/WAV)" };
    juce::String sampleBName { "Drop Song B (MP3/WAV)" };
    juce::String sampleAPath, sampleBPath;
    double sampleAStartSec = 0.0;
    float sampleAPitchSt = 3.0f;
    float sampleBPitchSt = 1.0f;
    juce::String statusText { "READY - DROP SONG A & B OR HIT MIDI C1-D#2" };

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR(SamPlerAudioProcessor)
};
