#pragma once

#include <JuceHeader.h>
#include "PluginProcessor.h"
#include <array>

class SamPlerAudioProcessorEditor : public juce::AudioProcessorEditor,
                                    public juce::FileDragAndDropTarget,
                                    private juce::Timer
{
public:
    explicit SamPlerAudioProcessorEditor(SamPlerAudioProcessor&);
    ~SamPlerAudioProcessorEditor() override = default;

    void paint(juce::Graphics&) override;
    void resized() override;
    bool keyPressed(const juce::KeyPress& key) override;

    bool isInterestedInFileDrag(const juce::StringArray& files) override;
    void filesDropped(const juce::StringArray& files, int x, int y) override;

private:
    void timerCallback() override;
    void refreshPadLabels();
    void refreshPlaybackModeUi();
    void refreshSampleGrid();
    void refreshDrumDjGrid();
    void openFileChooser(int slotType); // 0=SongA, 1=SongB, 2=Drums, 3=ScratchVocal

    SamPlerAudioProcessor& proc;
    SamPlerAudioProcessor::PadToken selectedBrush { 'B', 0 };
    std::array<int, 16> padFlashTicks {};
    bool lastSampleOnlyState = false;

    // Transport, Playback Mode Segmented Toggle & Global Toggles
    juce::TextButton playBtn { "PLAY" }, recBtn { "REC PADS" }, stopBtn { "STOP" };
    juce::TextButton modeFullBtn { "FULL ARR" }, modeSampleBtn { "SAMPLE ONLY" };
    juce::ToggleButton chkHostSync { "DAW Sync" }, chkAutoFills { "Auto Fills" }, chkAutoRests { "Rests" };

    // 4-Slot Audio Loaders
    juce::TextButton loadABtn { "Load Song A" }, loadBBtn { "Load Song B" };
    juce::TextButton loadDrumsBtn { "Load Drum Track" }, loadVocalBtn { "Load DJ Vocal" };
    juce::Label lblStartA, lblPitchA, lblPitchB;
    juce::TextEditor txtStartA, txtPitchA, txtPitchB;

    // 4 Bank Switchers + 16 MPC Pads
    juce::TextButton bankJamBtn { "DRUM+BS+DJ" }, bankMixBtn { "A+B MIX" }, bankABtn { "ALL A" }, bankDjBtn { "STABS+DJ" };
    std::array<juce::TextButton, 16> padBtns;

    // Mute Mixer Strip (Samples / Bass / Drums / DJ FX)
    juce::ToggleButton muteSamplesBtn { "M SAMPLES" }, muteBassBtn { "M BASS" }, muteDrumsBtn { "M DRUMS" }, muteDjBtn { "M DJ FX" };
    juce::TextButton autoFlipBtn { "AUTO-FLIP SAMPLES" };

    // Rotary Filter & Mix Knobs
    juce::Slider sldBpm, sldHpf, sldLpf, sldLevel, sldRoom, sldChoke;
    juce::Label lblBpm, lblHpf, lblLpf, lblLevel, lblRoom, lblChoke;

    // Sample Chop Grid (16 steps)
    std::array<juce::TextButton, 4> secBtns;
    juce::TextButton clearSampleBtn { "Clear" };
    std::array<juce::TextButton, 16> sampleStepBtns;

    // Separate Drum + Bass + DJ FX Sequencer Grid (4 drum lanes + 1 Bass lane + 1 DJ FX lane x 16 steps)
    juce::TextButton boomBapBtn { "Boom Bap" }, clearDrumsBtn { "Clear All" };
    std::array<std::array<juce::TextButton, 16>, 4> drumStepBtns;
    std::array<juce::TextButton, 16> bassStepBtns;
    std::array<juce::TextButton, 16> djStepBtns;

    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> attBpm, attHpf, attLpf, attLevel, attRoom, attChoke;
    std::unique_ptr<juce::AudioProcessorValueTreeState::ButtonAttachment> attSync, attAutoFills, attAutoRests;
    std::unique_ptr<juce::AudioProcessorValueTreeState::ButtonAttachment> attMuteSamples, attMuteBass, attMuteDrums, attMuteDj;
    std::unique_ptr<juce::FileChooser> fileChooser;

    juce::Rectangle<int> dropZoneA, dropZoneB, dropZoneDrums, dropZoneVocal, lcdArea;
    juce::Rectangle<int> padRouteArea, sampleSeqCard, drumSeqCard;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR(SamPlerAudioProcessorEditor)
};
