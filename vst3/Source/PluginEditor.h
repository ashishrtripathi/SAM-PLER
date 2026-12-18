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
    void refreshGridButtons();
    void openFileChooser(bool isSongA);

    SamPlerAudioProcessor& proc;
    SamPlerAudioProcessor::PadToken selectedBrush { 'B', 0 };
    std::array<int, 16> padFlashTicks {};

    juce::TextButton playBtn { "PLAY" }, recBtn { "REC PADS" }, stopBtn { "STOP" };
    juce::TextButton bankMixBtn { "A+B MIX" }, bankABtn { "ALL A (16)" }, bankBBtn { "STABS B" };
    juce::TextButton loadABtn { "Load Song A" }, loadBBtn { "Load Song B" }, autoFlipBtn { "AUTO-FLIP" };
    juce::TextButton clearGridBtn { "Clear" };
    std::array<juce::TextButton, 4> secBtns;
    std::array<juce::TextButton, 16> padBtns;
    std::array<juce::TextButton, 16> stepBtns;

    juce::Slider sldBpm, sldHpf, sldLpf, sldLevel, sldRoom, sldChoke;
    juce::Label lblHpf, lblLpf, lblLevel, lblRoom, lblChoke, lblBpm;
    juce::Label lblStartA, lblPitchA, lblPitchB;
    juce::TextEditor txtStartA, txtPitchA, txtPitchB;
    juce::ToggleButton chkHostSync { "DAW Sync" };

    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> attBpm, attHpf, attLpf, attLevel, attRoom, attChoke;
    std::unique_ptr<juce::AudioProcessorValueTreeState::ButtonAttachment> attSync;
    std::unique_ptr<juce::FileChooser> fileChooser;

    juce::Rectangle<int> dropZoneA, dropZoneB, lcdArea;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR(SamPlerAudioProcessorEditor)
};
