#include "PluginEditor.h"

namespace
{
    const juce::Colour kBg      (0xff0e1015);
    const juce::Colour kChassis (0xff191d26);
    const juce::Colour kPanel   (0xff12151c);
    const juce::Colour kBorder  (0xff2c3345);
    const juce::Colour kAmber   (0xfff59e0b);
    const juce::Colour kCyan    (0xff38bdf8);
    const juce::Colour kGreen   (0xff10b981);
    const juce::Colour kRed     (0xffef4444);

    // Real MPC 4x4 layout: top row = Pads 13..16, bottom row = Pads 1..4
    constexpr std::array<int, 16> kMpcLayout = { 12,13,14,15, 8,9,10,11, 4,5,6,7, 0,1,2,3 };
    const juce::String kKeyChars = "zxcvasdfqwer1234";
}

SamPlerAudioProcessorEditor::SamPlerAudioProcessorEditor(SamPlerAudioProcessor& p)
    : AudioProcessorEditor(&p), proc(p)
{
    setSize(980, 650);
    setWantsKeyboardFocus(true);

    auto styleBtn = [](juce::TextButton& b, juce::Colour bg, juce::Colour txt = juce::Colours::white) {
        b.setColour(juce::TextButton::buttonColourId, bg);
        b.setColour(juce::TextButton::textColourOffId, txt);
    };

    styleBtn(playBtn, kGreen, juce::Colours::black);
    styleBtn(recBtn, juce::Colour(0xff4c1d24), juce::Colour(0xfffca5a5));
    styleBtn(stopBtn, juce::Colour(0xff262c3d));
    styleBtn(autoFlipBtn, kAmber, juce::Colours::black);
    styleBtn(loadABtn, juce::Colour(0xff3b2c12), kAmber);
    styleBtn(loadBBtn, juce::Colour(0xff102c3d), kCyan);
    styleBtn(clearGridBtn, juce::Colour(0xff262c3d));

    addAndMakeVisible(playBtn);
    addAndMakeVisible(recBtn);
    addAndMakeVisible(stopBtn);
    addAndMakeVisible(bankMixBtn);
    addAndMakeVisible(bankABtn);
    addAndMakeVisible(bankBBtn);
    addAndMakeVisible(loadABtn);
    addAndMakeVisible(loadBBtn);
    addAndMakeVisible(autoFlipBtn);
    addAndMakeVisible(clearGridBtn);
    addAndMakeVisible(chkHostSync);

    playBtn.onClick = [this] { proc.setPlaying(!proc.isSeqPlaying(), false); };
    recBtn.onClick  = [this] { proc.setPlaying(!(proc.isSeqPlaying() && proc.isSeqRecording()), true); };
    stopBtn.onClick = [this] { proc.setPlaying(false, false); };

    bankMixBtn.onClick = [this] { proc.setBankMode(SamPlerAudioProcessor::BankMode::MixAB); refreshPadLabels(); };
    bankABtn.onClick   = [this] { proc.setBankMode(SamPlerAudioProcessor::BankMode::AllA);  refreshPadLabels(); };
    bankBBtn.onClick   = [this] { proc.setBankMode(SamPlerAudioProcessor::BankMode::AllB);  refreshPadLabels(); };

    loadABtn.onClick = [this] { openFileChooser(true); };
    loadBBtn.onClick = [this] { openFileChooser(false); };
    autoFlipBtn.onClick = [this] { proc.autoFlipAllSections(); refreshGridButtons(); };
    clearGridBtn.onClick = [this] { proc.clearActiveSection(); refreshGridButtons(); };

    // Section selector tabs
    const std::array<const char*, 4> secNames = { "VERSE A", "VERSE B", "HOOK", "BREAKDOWN" };
    for (int s = 0; s < 4; ++s)
    {
        secBtns[s].setButtonText(secNames[s]);
        secBtns[s].onClick = [this, s] {
            proc.setActiveSection(static_cast<SamPlerAudioProcessor::SectionId>(s));
            refreshGridButtons();
        };
        addAndMakeVisible(secBtns[s]);
    }

    // 16 Hardware MPC Pads
    for (int i = 0; i < 16; ++i)
    {
        padBtns[i].onClick = [this, i] {
            selectedBrush = proc.getPadTokenForBankSlot(i);
            padFlashTicks[i] = 4;
            proc.triggerPadIndexFromUI(i);
            refreshPadLabels();
            refreshGridButtons();
        };
        addAndMakeVisible(padBtns[i]);
    }

    // 16-Step Intermingled Arrangement Grid
    for (int i = 0; i < 16; ++i)
    {
        stepBtns[i].onClick = [this, i] {
            if (juce::ModifierKeys::getCurrentModifiers().isRightButtonDown())
                proc.setGridSlot(proc.getActiveSection(), i, { '-', 0 });
            else
            {
                proc.setGridSlot(proc.getActiveSection(), i, selectedBrush);
                proc.triggerPadFromUI(selectedBrush);
            }
            refreshGridButtons();
        };
        addAndMakeVisible(stepBtns[i]);
    }

    // Live Stab Mixing & Filter Rotary Knobs
    auto setupKnob = [this](juce::Slider& s, juce::Label& l, const juce::String& name, const juce::String& suffix) {
        s.setSliderStyle(juce::Slider::RotaryHorizontalVerticalDrag);
        s.setTextBoxStyle(juce::Slider::TextBoxBelow, false, 64, 18);
        s.setTextValueSuffix(suffix);
        s.setColour(juce::Slider::rotarySliderFillColourId, kCyan);
        s.setColour(juce::Slider::thumbColourId, juce::Colours::white);
        addAndMakeVisible(s);
        l.setText(name, juce::dontSendNotification);
        l.setJustificationType(juce::Justification::centred);
        l.setColour(juce::Label::textColourId, juce::Colour(0xff9aa5bc));
        l.setFont(juce::FontOptions(11.0f, juce::Font::bold));
        addAndMakeVisible(l);
    };

    setupKnob(sldHpf,   lblHpf,   "STAB HPF",   " Hz");
    setupKnob(sldLpf,   lblLpf,   "STAB LPF",   " Hz");
    setupKnob(sldLevel, lblLevel, "STAB VOL",   "");
    setupKnob(sldRoom,  lblRoom,  "ROOM GLUE",  "");
    setupKnob(sldChoke, lblChoke, "A CHOKE",    "");

    sldBpm.setSliderStyle(juce::Slider::LinearHorizontal);
    sldBpm.setTextBoxStyle(juce::Slider::TextBoxRight, false, 50, 20);
    addAndMakeVisible(sldBpm);
    lblBpm.setText("BPM", juce::dontSendNotification);
    lblBpm.setColour(juce::Label::textColourId, juce::Colour(0xff9aa5bc));
    addAndMakeVisible(lblBpm);

    attBpm   = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(proc.apvts, "bpm", sldBpm);
    attHpf   = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(proc.apvts, "stabHpf", sldHpf);
    attLpf   = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(proc.apvts, "stabLpf", sldLpf);
    attLevel = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(proc.apvts, "stabLevel", sldLevel);
    attRoom  = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(proc.apvts, "stabRoom", sldRoom);
    attChoke = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(proc.apvts, "chokeDepth", sldChoke);
    attSync  = std::make_unique<juce::AudioProcessorValueTreeState::ButtonAttachment>(proc.apvts, "syncHost", chkHostSync);

    auto setupField = [this](juce::Label& l, juce::TextEditor& e, const juce::String& name, const juce::String& val) {
        l.setText(name, juce::dontSendNotification);
        l.setColour(juce::Label::textColourId, juce::Colour(0xff9aa5bc));
        l.setFont(juce::FontOptions(11.0f));
        addAndMakeVisible(l);
        e.setText(val, false);
        e.setColour(juce::TextEditor::backgroundColourId, juce::Colour(0xff0b0d12));
        e.setColour(juce::TextEditor::textColourId, juce::Colours::white);
        addAndMakeVisible(e);
    };
    setupField(lblStartA, txtStartA, "Start(s):", "169.7");
    setupField(lblPitchA, txtPitchA, "Pitch(st):", "3");
    setupField(lblPitchB, txtPitchB, "Pitch(st):", "1");

    refreshPadLabels();
    refreshGridButtons();
    startTimerHz(25);
}

void SamPlerAudioProcessorEditor::openFileChooser(bool isSongA)
{
    fileChooser = std::make_unique<juce::FileChooser>(
        isSongA ? "Select Sample A (Main Song)" : "Select Sample B (Stab Song)",
        juce::File::getSpecialLocation(juce::File::userMusicDirectory),
        "*.wav;*.mp3;*.flac;*.aiff;*.ogg");

    auto flags = juce::FileBrowserComponent::openMode | juce::FileBrowserComponent::canSelectFiles;
    fileChooser->launchAsync(flags, [this, isSongA](const juce::FileChooser& fc) {
        auto f = fc.getResult();
        if (!f.existsAsFile()) return;
        if (isSongA)
            proc.loadSongA(f, txtStartA.getText().getDoubleValue(), txtPitchA.getText().getFloatValue());
        else
            proc.loadSongB(f, txtPitchB.getText().getFloatValue());
        repaint();
    });
}

bool SamPlerAudioProcessorEditor::isInterestedInFileDrag(const juce::StringArray& files)
{
    for (const auto& f : files)
        if (f.endsWithIgnoreCase(".mp3") || f.endsWithIgnoreCase(".wav") || f.endsWithIgnoreCase(".flac") || f.endsWithIgnoreCase(".aiff"))
            return true;
    return false;
}

void SamPlerAudioProcessorEditor::filesDropped(const juce::StringArray& files, int x, int y)
{
    if (files.isEmpty()) return;
    juce::File f(files[0]);
    if (dropZoneB.contains(x, y))
        proc.loadSongB(f, txtPitchB.getText().getFloatValue());
    else
        proc.loadSongA(f, txtStartA.getText().getDoubleValue(), txtPitchA.getText().getFloatValue());
    repaint();
}

bool SamPlerAudioProcessorEditor::keyPressed(const juce::KeyPress& key)
{
    if (key == juce::KeyPress::spaceKey)
    {
        proc.setPlaying(!proc.isSeqPlaying(), false);
        return true;
    }
    const auto c = juce::CharacterFunctions::toLowerCase(key.getTextCharacter());
    const int idx = kKeyChars.indexOfChar(c);
    if (idx >= 0 && idx < 16)
    {
        selectedBrush = proc.getPadTokenForBankSlot(idx);
        padFlashTicks[idx] = 4;
        proc.triggerPadIndexFromUI(idx);
        refreshPadLabels();
        refreshGridButtons();
        return true;
    }
    return false;
}

void SamPlerAudioProcessorEditor::refreshPadLabels()
{
    const auto mode = proc.getBankMode();
    bankMixBtn.setColour(juce::TextButton::buttonColourId, mode == SamPlerAudioProcessor::BankMode::MixAB ? kCyan : juce::Colour(0xff232938));
    bankABtn.setColour(juce::TextButton::buttonColourId,   mode == SamPlerAudioProcessor::BankMode::AllA  ? kAmber : juce::Colour(0xff232938));
    bankBBtn.setColour(juce::TextButton::buttonColourId,   mode == SamPlerAudioProcessor::BankMode::AllB  ? kCyan : juce::Colour(0xff232938));

    for (int i = 0; i < 16; ++i)
    {
        const auto tok = proc.getPadTokenForBankSlot(i);
        const bool isSel = (tok.bank == selectedBrush.bank && tok.index == selectedBrush.index);
        const bool flash = (padFlashTicks[i] > 0);
        juce::Colour base = (tok.bank == 'A') ? juce::Colour(0xff2b2519) : juce::Colour(0xff172734);
        if (flash) base = (tok.bank == 'A') ? kAmber : kCyan;
        else if (isSel) base = base.brighter(0.35f);

        padBtns[i].setColour(juce::TextButton::buttonColourId, base);
        padBtns[i].setColour(juce::TextButton::textColourOffId, flash ? juce::Colours::black : juce::Colours::white);
        padBtns[i].setButtonText(tok.toString() + "\n[" + juce::String::charToString(juce::CharacterFunctions::toUpperCase(kKeyChars[i])) + "]");
    }
}

void SamPlerAudioProcessorEditor::refreshGridButtons()
{
    const auto activeSec = proc.getActiveSection();
    const int playStep = proc.isSeqPlaying() ? ((proc.getCurrentStep() + 15) % 16) : -1;

    for (int s = 0; s < 4; ++s)
    {
        const bool on = (s == static_cast<int>(activeSec));
        secBtns[s].setColour(juce::TextButton::buttonColourId, on ? kCyan : juce::Colour(0xff232938));
        secBtns[s].setColour(juce::TextButton::textColourOffId, on ? juce::Colours::black : juce::Colours::white);
    }

    for (int i = 0; i < 16; ++i)
    {
        const auto tok = proc.getGridSlot(activeSec, i);
        juce::Colour bg(0xff1c212e);
        if (tok.bank == 'A') bg = juce::Colour(0xff4a3310);
        else if (tok.bank == 'B') bg = juce::Colour(0xff123c52);
        if (i == playStep) bg = bg.brighter(0.75f);

        stepBtns[i].setColour(juce::TextButton::buttonColourId, bg);
        stepBtns[i].setButtonText(juce::String(i + 1) + "\n" + tok.toString());
    }
}

void SamPlerAudioProcessorEditor::timerCallback()
{
    bool needPadRefresh = false;
    const int midiPad = proc.getLastTriggeredPadSlot();
    for (int i = 0; i < 16; ++i)
    {
        if (padFlashTicks[i] > 0) { --padFlashTicks[i]; needPadRefresh = true; }
    }
    if (needPadRefresh || midiPad >= 0) refreshPadLabels();
    refreshGridButtons();
    recBtn.setColour(juce::TextButton::buttonColourId, proc.isSeqRecording() ? kRed : juce::Colour(0xff4c1d24));
    repaint(lcdArea);
}

void SamPlerAudioProcessorEditor::paint(juce::Graphics& g)
{
    g.fillAll(kBg);
    auto chassis = getLocalBounds().reduced(10);
    g.setColour(kChassis);
    g.fillRoundedRectangle(chassis.toFloat(), 12.0f);
    g.setColour(kBorder);
    g.drawRoundedRectangle(chassis.toFloat(), 12.0f, 1.5f);

    // Header Title
    g.setColour(kAmber);
    g.setFont(juce::FontOptions(18.0f, juce::Font::bold));
    g.drawText("SAM-PLER  MPC-16  VST3", 24, 18, 250, 26, juce::Justification::left);

    // Emerald MPC LCD Display
    g.setColour(juce::Colour(0xff0a1914));
    g.fillRoundedRectangle(lcdArea.toFloat(), 6.0f);
    g.setColour(juce::Colour(0xff1c3d32));
    g.drawRoundedRectangle(lcdArea.toFloat(), 6.0f, 1.5f);
    g.setColour(juce::Colour(0xff34d399));
    g.setFont(juce::FontOptions(12.0f, juce::Font::bold));
    juce::String lcdTxt = proc.getStatusText();
    if (proc.getCountInRemaining() > 0)
        lcdTxt = "REC COUNT-IN: " + juce::String(5 - proc.getCountInRemaining()) + " / 4";
    else if (proc.isSeqPlaying())
        lcdTxt = (proc.isSeqRecording() ? "REC OVERDUB  |  " : "PLAYING  |  ") + juce::String(proc.getEffectiveBpm(), 1) + " BPM  |  BRUSH: " + selectedBrush.toString();
    g.drawText(lcdTxt, lcdArea.reduced(8, 2), juce::Justification::centredLeft, true);

    // Drop Zones A & B
    auto drawDrop = [&](juce::Rectangle<int> r, juce::Colour col, const juce::String& title, const juce::String& fileTxt) {
        g.setColour(kPanel);
        g.fillRoundedRectangle(r.toFloat(), 8.0f);
        g.setColour(col.withAlpha(0.65f));
        g.drawRoundedRectangle(r.toFloat(), 8.0f, 1.5f);
        g.setColour(col);
        g.setFont(juce::FontOptions(12.0f, juce::Font::bold));
        g.drawText(title, r.getX() + 10, r.getY() + 6, r.getWidth() - 20, 18, juce::Justification::left);
        g.setColour(kGreen);
        g.setFont(juce::FontOptions(11.0f));
        g.drawText(fileTxt, r.getX() + 10, r.getY() + 24, r.getWidth() - 20, 16, juce::Justification::left, true);
    };
    drawDrop(dropZoneA, kAmber, "SAMPLE A — Main Song (16 Pads) [Drag MP3/WAV]", proc.getSampleAName());
    drawDrop(dropZoneB, kCyan,  "SAMPLE B — Stab Song (8 Stabs) [Drag MP3/WAV]",  proc.getSampleBName());

    // Section Labels
    g.setColour(juce::Colour(0xff8d97ad));
    g.setFont(juce::FontOptions(11.0f, juce::Font::bold));
    g.drawText("STAB FILTER & MIXING (DAW AUTOMATABLE)", 424, 214, 420, 16, juce::Justification::left);
    g.drawText("16-STEP INTERMINGLED CHOP GRID (CLICK = PAINT " + selectedBrush.toString() + " | RIGHT-CLICK = REST)", 424, 384, 520, 16, juce::Justification::left);
}

void SamPlerAudioProcessorEditor::resized()
{
    lcdArea = { 280, 18, 330, 32 };
    playBtn.setBounds(624, 18, 72, 30);
    recBtn.setBounds(702, 18, 86, 30);
    stopBtn.setBounds(794, 18, 66, 30);
    chkHostSync.setBounds(868, 20, 92, 26);

    // Left Column: Bank Buttons + 4x4 16 MPC Pads
    bankMixBtn.setBounds(24, 66, 118, 26);
    bankABtn.setBounds(148, 66, 118, 26);
    bankBBtn.setBounds(272, 66, 118, 26);

    const int padSize = 86, padGap = 10, padX0 = 24, padY0 = 102;
    for (int cell = 0; cell < 16; ++cell)
    {
        const int row = cell / 4, col = cell % 4;
        const int padIdx = kMpcLayout[cell];
        padBtns[padIdx].setBounds(padX0 + col * (padSize + padGap), padY0 + row * (padSize + padGap), padSize, padSize);
    }

    // BPM Slider under Pads
    lblBpm.setBounds(24, 500, 40, 24);
    sldBpm.setBounds(66, 500, 324, 24);
    autoFlipBtn.setBounds(24, 540, 366, 36);

    // Right Column Top: Drop Zones A & B
    dropZoneA = { 424, 66, 264, 134 };
    dropZoneB = { 698, 66, 260, 134 };

    lblStartA.setBounds(434, 114, 54, 22); txtStartA.setBounds(490, 114, 52, 22);
    lblPitchA.setBounds(550, 114, 56, 22); txtPitchA.setBounds(608, 114, 42, 22);
    loadABtn.setBounds(434, 152, 244, 34);

    lblPitchB.setBounds(708, 114, 56, 22); txtPitchB.setBounds(768, 114, 48, 22);
    loadBBtn.setBounds(708, 152, 240, 34);

    // Right Column Middle: 5 Rotary Knobs (HPF, LPF, Level, Room, Choke)
    const int kW = 104, kY = 236;
    auto placeKnob = [&](int idx, juce::Slider& s, juce::Label& l) {
        const int x = 424 + idx * (kW + 4);
        l.setBounds(x, kY, kW, 16);
        s.setBounds(x, kY + 18, kW, 108);
    };
    placeKnob(0, sldHpf,   lblHpf);
    placeKnob(1, sldLpf,   lblLpf);
    placeKnob(2, sldLevel, lblLevel);
    placeKnob(3, sldRoom,  lblRoom);
    placeKnob(4, sldChoke, lblChoke);

    // Right Column Bottom: Section Tabs + 16-Step Arrangement Grid
    for (int s = 0; s < 4; ++s)
        secBtns[s].setBounds(424 + s * 106, 408, 100, 26);
    clearGridBtn.setBounds(864, 408, 94, 26);

    const int sW = 63, sH = 66, sGap = 5, gx0 = 424, gy0 = 446;
    for (int i = 0; i < 16; ++i)
    {
        const int r = i / 8, c = i % 8;
        stepBtns[i].setBounds(gx0 + c * (sW + sGap), gy0 + r * (sH + sGap), sW, sH);
    }
}
