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
    const juce::Colour kPink    (0xffec4899);
    const juce::Colour kPurple  (0xffa855f7);

    constexpr std::array<int, 16> kMpcLayout = { 12,13,14,15, 8,9,10,11, 4,5,6,7, 0,1,2,3 };
    const juce::String kKeyChars = "zxcvasdfqwer1234";
}

SamPlerAudioProcessorEditor::SamPlerAudioProcessorEditor(SamPlerAudioProcessor& p)
    : AudioProcessorEditor(&p), proc(p)
{
    setSize(1180, 822);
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
    styleBtn(loadDrumsBtn, juce::Colour(0xff3b181b), juce::Colour(0xfffca5a5));
    styleBtn(loadVocalBtn, juce::Colour(0xff3d142c), juce::Colour(0xfff9a8d4));
    styleBtn(clearSampleBtn, juce::Colour(0xff262c3d));
    styleBtn(boomBapBtn, juce::Colour(0xff1c3329), kGreen);
    styleBtn(clearDrumsBtn, juce::Colour(0xff262c3d));

    for (auto* c : std::initializer_list<juce::Component*> {
        &playBtn, &recBtn, &stopBtn, &modeFullBtn, &modeSampleBtn, &chkHostSync, &chkAutoFills, &chkAutoRests,
        &loadABtn, &loadBBtn, &loadDrumsBtn, &loadVocalBtn,
        &bankJamBtn, &bankMixBtn, &bankABtn, &bankDjBtn,
        &muteSamplesBtn, &muteBassBtn, &muteDrumsBtn, &muteDjBtn,
        &autoFlipBtn, &clearSampleBtn, &boomBapBtn, &clearDrumsBtn })
        addAndMakeVisible(c);

    for (auto* mb : std::initializer_list<juce::ToggleButton*> { &muteSamplesBtn, &muteBassBtn, &muteDrumsBtn, &muteDjBtn })
    {
        mb->setClickingTogglesState(true);
        mb->setColour(juce::ToggleButton::tickColourId, kRed);
        mb->setColour(juce::ToggleButton::textColourId, juce::Colour(0xffe2e8f0));
    }

    playBtn.onClick = [this] { proc.setPlaying(!proc.isSeqPlaying(), false); };
    recBtn.onClick  = [this] { proc.setPlaying(!(proc.isSeqPlaying() && proc.isSeqRecording()), true); };
    stopBtn.onClick = [this] { proc.setPlaying(false, false); };

    modeFullBtn.onClick = [this] {
        proc.setPlaybackMode(SamPlerAudioProcessor::PlaybackMode::FullArrangement);
        refreshPlaybackModeUi();
        refreshDrumDjGrid();
        repaint();
    };
    modeSampleBtn.onClick = [this] {
        proc.setPlaybackMode(SamPlerAudioProcessor::PlaybackMode::SampleOnly);
        refreshPlaybackModeUi();
        refreshDrumDjGrid();
        repaint();
    };

    bankJamBtn.onClick   = [this] { proc.setBankMode(SamPlerAudioProcessor::BankMode::DrumsBassDj); refreshPadLabels(); repaint(padRouteArea); };
    bankMixBtn.onClick   = [this] { proc.setBankMode(SamPlerAudioProcessor::BankMode::MixAB);       refreshPadLabels(); repaint(padRouteArea); };
    bankABtn.onClick     = [this] { proc.setBankMode(SamPlerAudioProcessor::BankMode::AllA);        refreshPadLabels(); repaint(padRouteArea); };
    bankDjBtn.onClick    = [this] { proc.setBankMode(SamPlerAudioProcessor::BankMode::DjFx);        refreshPadLabels(); repaint(padRouteArea); };

    loadABtn.onClick     = [this] { openFileChooser(0); };
    loadBBtn.onClick     = [this] { openFileChooser(1); };
    loadDrumsBtn.onClick = [this] { openFileChooser(2); };
    loadVocalBtn.onClick = [this] { openFileChooser(3); };

    autoFlipBtn.onClick    = [this] { proc.autoFlipAllSections(); refreshSampleGrid(); };
    clearSampleBtn.onClick = [this] { proc.clearActiveSampleSection(); refreshSampleGrid(); };
    boomBapBtn.onClick     = [this] { proc.loadDefaultBoomBapDrums(); refreshDrumDjGrid(); };
    clearDrumsBtn.onClick  = [this] { proc.clearDrumGrid(); refreshDrumDjGrid(); };

    // Section tabs for Sample Chop Grid
    const std::array<const char*, 4> secNames = { "VERSE A", "VERSE B", "HOOK", "BREAKDOWN" };
    for (int s = 0; s < 4; ++s)
    {
        secBtns[s].setButtonText(secNames[s]);
        secBtns[s].onClick = [this, s] {
            proc.setActiveSection(static_cast<SamPlerAudioProcessor::SectionId>(s));
            refreshSampleGrid();
        };
        addAndMakeVisible(secBtns[s]);
    }

    // 16 Hardware MPC Pads
    for (int i = 0; i < 16; ++i)
    {
        padBtns[i].onClick = [this, i] {
            auto tok = proc.getPadTokenForBankSlot(i);
            if (tok.bank == 'A' || tok.bank == 'B') selectedBrush = tok;
            padFlashTicks[i] = 4;
            proc.triggerPadIndexFromUI(i);
            refreshPadLabels();
            refreshSampleGrid();
        };
        addAndMakeVisible(padBtns[i]);
    }

    // 16-Step Sample A+B Chop Grid
    for (int i = 0; i < 16; ++i)
    {
        sampleStepBtns[i].onClick = [this, i] {
            if (juce::ModifierKeys::getCurrentModifiers().isRightButtonDown())
                proc.setSampleGridSlot(proc.getActiveSection(), i, { '-', 0 });
            else
            {
                proc.setSampleGridSlot(proc.getActiveSection(), i, selectedBrush);
                proc.triggerPadFromUI(selectedBrush);
            }
            refreshSampleGrid();
        };
        addAndMakeVisible(sampleStepBtns[i]);
    }

    // Separate 16-Step Drum Grid (Kick, Snare, Hat, Clap)
    for (int lane = 0; lane < 4; ++lane)
    {
        for (int s = 0; s < 16; ++s)
        {
            drumStepBtns[lane][s].onClick = [this, lane, s] {
                proc.toggleDrumGridStep(lane, s);
                if (proc.getDrumGridStep(lane, s))
                    proc.triggerPadFromUI({ 'D', lane });
                refreshDrumDjGrid();
            };
            addAndMakeVisible(drumStepBtns[lane][s]);
        }
    }

    // 16-Step Playable Bass Lane right inside the Drum/Bass/DJ Sequencer!
    for (int s = 0; s < 16; ++s)
    {
        bassStepBtns[s].onClick = [this, s] {
            const bool rightClick = juce::ModifierKeys::getCurrentModifiers().isRightButtonDown();
            proc.cycleBassGridStep(s, rightClick);
            const int b = proc.getBassGridStep(s);
            if (b > 0) proc.triggerPadFromUI({ 'S', b - 1 });
            refreshDrumDjGrid();
        };
        addAndMakeVisible(bassStepBtns[s]);
    }

    // 16-Step Sequenced DJ FX Lane right inside the Drum Sequencer!
    for (int s = 0; s < 16; ++s)
    {
        djStepBtns[s].onClick = [this, s] {
            const bool rightClick = juce::ModifierKeys::getCurrentModifiers().isRightButtonDown();
            proc.cycleDjGridStep(s, rightClick);
            const auto fx = proc.getDjGridStep(s);
            if (fx != SamPlerAudioProcessor::DjNone)
                proc.triggerPadFromUI({ 'X', static_cast<int>(fx) });
            refreshDrumDjGrid();
        };
        addAndMakeVisible(djStepBtns[s]);
    }

    // Rotary Knobs
    auto setupKnob = [this](juce::Slider& s, juce::Label& l, const juce::String& name, const juce::String& suffix) {
        s.setSliderStyle(juce::Slider::RotaryHorizontalVerticalDrag);
        s.setTextBoxStyle(juce::Slider::TextBoxBelow, false, 64, 16);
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
    setupKnob(sldHpf,   lblHpf,   "STAB HPF",  " Hz");
    setupKnob(sldLpf,   lblLpf,   "STAB LPF",  " Hz");
    setupKnob(sldLevel, lblLevel, "STAB VOL",  "");
    setupKnob(sldRoom,  lblRoom,  "ROOM GLUE", "");
    setupKnob(sldChoke, lblChoke, "A CHOKE",   "");

    sldBpm.setSliderStyle(juce::Slider::LinearHorizontal);
    sldBpm.setTextBoxStyle(juce::Slider::TextBoxRight, false, 48, 20);
    addAndMakeVisible(sldBpm);
    lblBpm.setText("BPM", juce::dontSendNotification);
    lblBpm.setColour(juce::Label::textColourId, juce::Colour(0xff9aa5bc));
    addAndMakeVisible(lblBpm);

    attBpm         = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(proc.apvts, "bpm", sldBpm);
    attHpf         = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(proc.apvts, "stabHpf", sldHpf);
    attLpf         = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(proc.apvts, "stabLpf", sldLpf);
    attLevel       = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(proc.apvts, "stabLevel", sldLevel);
    attRoom        = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(proc.apvts, "stabRoom", sldRoom);
    attChoke       = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(proc.apvts, "chokeDepth", sldChoke);
    attSync        = std::make_unique<juce::AudioProcessorValueTreeState::ButtonAttachment>(proc.apvts, "syncHost", chkHostSync);
    attAutoFills   = std::make_unique<juce::AudioProcessorValueTreeState::ButtonAttachment>(proc.apvts, "autoFills", chkAutoFills);
    attAutoRests   = std::make_unique<juce::AudioProcessorValueTreeState::ButtonAttachment>(proc.apvts, "autoRests", chkAutoRests);
    attMuteSamples = std::make_unique<juce::AudioProcessorValueTreeState::ButtonAttachment>(proc.apvts, "muteSamples", muteSamplesBtn);
    attMuteBass    = std::make_unique<juce::AudioProcessorValueTreeState::ButtonAttachment>(proc.apvts, "muteBass", muteBassBtn);
    attMuteDrums   = std::make_unique<juce::AudioProcessorValueTreeState::ButtonAttachment>(proc.apvts, "muteDrums", muteDrumsBtn);
    attMuteDj      = std::make_unique<juce::AudioProcessorValueTreeState::ButtonAttachment>(proc.apvts, "muteDj", muteDjBtn);

    auto setupField = [this](juce::Label& l, juce::TextEditor& e, const juce::String& name, const juce::String& val) {
        l.setText(name, juce::dontSendNotification);
        l.setColour(juce::Label::textColourId, juce::Colour(0xff9aa5bc));
        l.setFont(juce::FontOptions(10.5f));
        addAndMakeVisible(l);
        e.setText(val, false);
        e.setColour(juce::TextEditor::backgroundColourId, juce::Colour(0xff0b0d12));
        e.setColour(juce::TextEditor::textColourId, juce::Colours::white);
        addAndMakeVisible(e);
    };
    setupField(lblStartA, txtStartA, "Start:", "169.7");
    setupField(lblPitchA, txtPitchA, "St:", "3");
    setupField(lblPitchB, txtPitchB, "Pitch(st):", "1");

    refreshPadLabels();
    refreshPlaybackModeUi();
    refreshSampleGrid();
    refreshDrumDjGrid();
    startTimerHz(25);
}

void SamPlerAudioProcessorEditor::refreshPlaybackModeUi()
{
    const bool sampleOnly = proc.isSampleOnlyMode();
    modeFullBtn.setColour(juce::TextButton::buttonColourId,   sampleOnly ? juce::Colour(0xff1e2432) : kCyan);
    modeFullBtn.setColour(juce::TextButton::textColourOffId,  sampleOnly ? juce::Colour(0xff9aa5bc) : juce::Colours::black);
    modeSampleBtn.setColour(juce::TextButton::buttonColourId, sampleOnly ? kAmber : juce::Colour(0xff1e2432));
    modeSampleBtn.setColour(juce::TextButton::textColourOffId,sampleOnly ? juce::Colours::black : juce::Colour(0xff9aa5bc));
    lastSampleOnlyState = sampleOnly;
}

void SamPlerAudioProcessorEditor::openFileChooser(int slotType)
{
    static constexpr const char* titles[4] = {
        "Select Sample A (Main Song -> 16 Chops)",
        "Select Sample B (Stab Song -> 8 Auto-Stabs)",
        "Select Drum Track (Auto-Split -> Kick/Snare/Hat/Clap)",
        "Select DJ Scratch Vocal (Auto-Cue at 12:00)"
    };
    fileChooser = std::make_unique<juce::FileChooser>(
        titles[juce::jlimit(0, 3, slotType)],
        juce::File::getSpecialLocation(juce::File::userMusicDirectory),
        "*.wav;*.mp3;*.flac;*.aiff;*.ogg");

    const auto chooserFlags = juce::FileBrowserComponent::openMode | juce::FileBrowserComponent::canSelectFiles;
    fileChooser->launchAsync(chooserFlags, [this, slotType](const juce::FileChooser& fc) {
        auto f = fc.getResult();
        if (!f.existsAsFile()) return;
        if (slotType == 0)      proc.loadSongA(f, txtStartA.getText().getDoubleValue(), txtPitchA.getText().getFloatValue());
        else if (slotType == 1) proc.loadSongB(f, txtPitchB.getText().getFloatValue());
        else if (slotType == 2) proc.loadDrumTrack(f);
        else                    proc.loadScratchVocal(f);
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
    if (dropZoneB.contains(x, y))          proc.loadSongB(f, txtPitchB.getText().getFloatValue());
    else if (dropZoneDrums.contains(x, y)) proc.loadDrumTrack(f);
    else if (dropZoneVocal.contains(x, y)) proc.loadScratchVocal(f);
    else                                   proc.loadSongA(f, txtStartA.getText().getDoubleValue(), txtPitchA.getText().getFloatValue());
    repaint();
}

bool SamPlerAudioProcessorEditor::keyPressed(const juce::KeyPress& key)
{
    if (key == juce::KeyPress::spaceKey) { proc.setPlaying(!proc.isSeqPlaying(), false); return true; }
    const auto c = juce::CharacterFunctions::toLowerCase(key.getTextCharacter());
    const int idx = kKeyChars.indexOfChar(c);
    if (idx >= 0 && idx < 16)
    {
        auto tok = proc.getPadTokenForBankSlot(idx);
        if (tok.bank == 'A' || tok.bank == 'B') selectedBrush = tok;
        padFlashTicks[idx] = 4;
        proc.triggerPadIndexFromUI(idx);
        refreshPadLabels();
        refreshSampleGrid();
        return true;
    }
    return false;
}

void SamPlerAudioProcessorEditor::refreshPadLabels()
{
    const auto mode = proc.getBankMode();
    bankJamBtn.setColour(juce::TextButton::buttonColourId, mode == SamPlerAudioProcessor::BankMode::DrumsBassDj ? kGreen : juce::Colour(0xff232938));
    bankMixBtn.setColour(juce::TextButton::buttonColourId, mode == SamPlerAudioProcessor::BankMode::MixAB       ? kCyan  : juce::Colour(0xff232938));
    bankABtn.setColour(juce::TextButton::buttonColourId,   mode == SamPlerAudioProcessor::BankMode::AllA        ? kAmber : juce::Colour(0xff232938));
    bankDjBtn.setColour(juce::TextButton::buttonColourId,  mode == SamPlerAudioProcessor::BankMode::DjFx        ? kPink  : juce::Colour(0xff232938));

    for (int i = 0; i < 16; ++i)
    {
        const auto tok = proc.getPadTokenForBankSlot(i);
        const bool isSel = (tok.bank == selectedBrush.bank && tok.index == selectedBrush.index);
        const bool flash = (padFlashTicks[i] > 0);
        juce::Colour base(0xff1e2432), hi = kAmber;
        if (tok.bank == 'A')      { base = juce::Colour(0xff2b2416); hi = kAmber; }
        else if (tok.bank == 'B') { base = juce::Colour(0xff142836); hi = kCyan;  }
        else if (tok.bank == 'D') { base = juce::Colour(0xff33181c); hi = kRed;   }
        else if (tok.bank == 'S') { base = juce::Colour(0xff133326); hi = kGreen; }
        else if (tok.bank == 'X') { base = juce::Colour(0xff35152b); hi = kPink;  }

        if (flash) base = hi;
        else if (isSel) base = base.brighter(0.35f);

        padBtns[i].setColour(juce::TextButton::buttonColourId, base);
        padBtns[i].setColour(juce::TextButton::textColourOffId, flash ? juce::Colours::black : juce::Colours::white);
        padBtns[i].setButtonText(tok.toString() + "\n[" + juce::String::charToString(juce::CharacterFunctions::toUpperCase(kKeyChars[i])) + "]");
    }
}

void SamPlerAudioProcessorEditor::refreshSampleGrid()
{
    const auto activeSec = proc.getActiveSection();
    const int playStep = proc.isSeqPlaying() ? proc.getCurrentSampleStep() : -1;

    for (int s = 0; s < 4; ++s)
    {
        const bool on = (s == static_cast<int>(activeSec));
        secBtns[s].setColour(juce::TextButton::buttonColourId, on ? kCyan : juce::Colour(0xff232938));
        secBtns[s].setColour(juce::TextButton::textColourOffId, on ? juce::Colours::black : juce::Colours::white);
    }

    for (int i = 0; i < 16; ++i)
    {
        const auto tok = proc.getSampleGridSlot(activeSec, i);
        juce::Colour bg(0xff1c212e);
        if (tok.bank == 'A') bg = juce::Colour(0xff4a3310);
        else if (tok.bank == 'B') bg = juce::Colour(0xff123c52);
        if (i == playStep) bg = bg.brighter(0.75f);
        sampleStepBtns[i].setColour(juce::TextButton::buttonColourId, bg);
        sampleStepBtns[i].setButtonText(juce::String(i + 1) + "\n" + tok.toString());
    }
}

void SamPlerAudioProcessorEditor::refreshDrumDjGrid()
{
    const bool sampleOnly = proc.isSampleOnlyMode();
    const int dStep = (proc.isSeqPlaying() && !sampleOnly) ? proc.getCurrentDrumStep() : -1;
    const float dimAlpha = sampleOnly ? 0.45f : 1.0f;
    const std::array<juce::Colour, 4> laneCols = { kRed, kAmber, kGreen, kPurple };

    for (int l = 0; l < 4; ++l)
    {
        for (int s = 0; s < 16; ++s)
        {
            const bool on = proc.getDrumGridStep(l, s);
            juce::Colour bg = on ? laneCols[l] : ((s % 4 == 0) ? juce::Colour(0xff232938) : juce::Colour(0xff161a24));
            if (s == dStep) bg = bg.brighter(0.65f);
            drumStepBtns[l][s].setColour(juce::TextButton::buttonColourId, bg.withMultipliedAlpha(dimAlpha));
            drumStepBtns[l][s].setButtonText(on ? "•" : "");
        }
    }

    static constexpr const char* bassShort[5] = { "-", "BS1", "BS2", "BS3", "BS4" };
    for (int s = 0; s < 16; ++s)
    {
        const int b = proc.getBassGridStep(s);
        juce::Colour bg = (b > 0) ? kGreen : ((s % 4 == 0) ? juce::Colour(0xff232938) : juce::Colour(0xff161a24));
        if (s == dStep) bg = bg.brighter(0.65f);
        bassStepBtns[s].setColour(juce::TextButton::buttonColourId, bg.withMultipliedAlpha(dimAlpha));
        bassStepBtns[s].setColour(juce::TextButton::textColourOffId, ((b > 0) ? juce::Colours::black : juce::Colour(0xff707b94)).withMultipliedAlpha(sampleOnly ? 0.65f : 1.0f));
        bassStepBtns[s].setButtonText(bassShort[juce::jlimit(0, 4, b)]);
    }

    static constexpr const char* djShort[6] = { "-", "BBY", "CHR", "XFR", "CRB", "STP" };
    for (int s = 0; s < 16; ++s)
    {
        const auto fx = proc.getDjGridStep(s);
        juce::Colour bg = (fx != SamPlerAudioProcessor::DjNone) ? kPink : ((s % 4 == 0) ? juce::Colour(0xff232938) : juce::Colour(0xff161a24));
        if (s == dStep) bg = bg.brighter(0.65f);
        djStepBtns[s].setColour(juce::TextButton::buttonColourId, bg.withMultipliedAlpha(dimAlpha));
        djStepBtns[s].setColour(juce::TextButton::textColourOffId, ((fx != SamPlerAudioProcessor::DjNone) ? juce::Colours::black : juce::Colour(0xff707b94)).withMultipliedAlpha(sampleOnly ? 0.65f : 1.0f));
        djStepBtns[s].setButtonText(djShort[static_cast<int>(fx)]);
    }
}

void SamPlerAudioProcessorEditor::timerCallback()
{
    bool needPad = false;
    for (int i = 0; i < 16; ++i)
        if (padFlashTicks[i] > 0) { --padFlashTicks[i]; needPad = true; }
    if (needPad || proc.getLastTriggeredPadSlot() >= 0) refreshPadLabels();
    if (proc.isSampleOnlyMode() != lastSampleOnlyState)
    {
        refreshPlaybackModeUi();
        repaint(drumSeqCard);
    }
    refreshSampleGrid();
    refreshDrumDjGrid();
    recBtn.setColour(juce::TextButton::buttonColourId, proc.isSeqRecording() ? kRed : juce::Colour(0xff4c1d24));
    repaint(lcdArea);
}

void SamPlerAudioProcessorEditor::paint(juce::Graphics& g)
{
    g.fillAll(kBg);
    auto chassis = getLocalBounds().reduced(8);
    g.setColour(kChassis);
    g.fillRoundedRectangle(chassis.toFloat(), 12.0f);
    g.setColour(kBorder);
    g.drawRoundedRectangle(chassis.toFloat(), 12.0f, 1.5f);

    g.setColour(kAmber);
    g.setFont(juce::FontOptions(16.0f, juce::Font::bold));
    g.drawText("SAM-PLER MPC-16 v2.0", 20, 14, 190, 26, juce::Justification::left);

    // LCD Display
    g.setColour(juce::Colour(0xff0a1914));
    g.fillRoundedRectangle(lcdArea.toFloat(), 6.0f);
    g.setColour(juce::Colour(0xff1c3d32));
    g.drawRoundedRectangle(lcdArea.toFloat(), 6.0f, 1.5f);
    g.setColour(juce::Colour(0xff34d399));
    g.setFont(juce::FontOptions(11.0f, juce::Font::bold));
    juce::String lcdTxt = proc.getStatusText();
    if (proc.getCountInRemaining() > 0)
        lcdTxt = "REC COUNT-IN: " + juce::String(5 - proc.getCountInRemaining()) + " / 4";
    else if (proc.isSeqPlaying())
    {
        const int bar = (proc.getCurrentBarNumber() % 8) + 1;
        const juce::String modeTag = proc.isSampleOnlyMode() ? "SAMPLE ONLY" : "FULL ARR";
        lcdTxt = (proc.isSeqRecording() ? "REC [" : "PLAY [") + modeTag + "]  |  " + juce::String(proc.getEffectiveBpm(), 1)
               + " BPM  |  BAR " + juce::String(bar) + "/8";
    }
    g.drawText(lcdTxt, lcdArea.reduced(8, 2), juce::Justification::centredLeft, true);

    // 4 Drag-and-Drop Sample Loaders
    auto drawDrop = [&](juce::Rectangle<int> r, juce::Colour col, const juce::String& title, const juce::String& fileTxt) {
        g.setColour(kPanel);
        g.fillRoundedRectangle(r.toFloat(), 8.0f);
        g.setColour(col.withAlpha(0.65f));
        g.drawRoundedRectangle(r.toFloat(), 8.0f, 1.5f);
        g.setColour(col);
        g.setFont(juce::FontOptions(11.5f, juce::Font::bold));
        g.drawText(title, r.getX() + 8, r.getY() + 5, r.getWidth() - 16, 16, juce::Justification::left);
        g.setColour(kGreen);
        g.setFont(juce::FontOptions(10.5f));
        g.drawText(fileTxt, r.getX() + 8, r.getY() + 21, r.getWidth() - 16, 15, juce::Justification::left, true);
    };
    drawDrop(dropZoneA,     kAmber, "1. SAMPLE A (16 Chops) [Drop]",     proc.getSampleAName());
    drawDrop(dropZoneB,     kCyan,  "2. SAMPLE B (8 Stabs) [Drop]",      proc.getSampleBName());
    drawDrop(dropZoneDrums, kRed,   "3. DRUM TRACK (Auto-Split) [Drop]", proc.getDrumTrackName());
    drawDrop(dropZoneVocal, kPink,  "4. DJ VOCAL (FX & Fills) [Drop]",   proc.getScratchVocalName());

    // Pad Bank -> Sequencer Routing Indicator Strip
    {
        const auto bm = proc.getBankMode();
        juce::Colour rc = kGreen;
        juce::String rt = "REC TARGET -> SEQ 2 (DRUM / BASS / DJ FX ONLY)";
        if (bm == SamPlerAudioProcessor::BankMode::MixAB || bm == SamPlerAudioProcessor::BankMode::AllA)
        {
            rc = kAmber;
            rt = "REC TARGET -> SEQ 1 (SAMPLE A+B CHOP GRID ONLY)";
        }
        else if (bm == SamPlerAudioProcessor::BankMode::DjFx)
        {
            rc = kPurple;
            rt = "SPLIT TARGET -> B1-B8: SEQ 1 | BASS/DJ: SEQ 2";
        }
        g.setColour(kPanel);
        g.fillRoundedRectangle(padRouteArea.toFloat(), 5.0f);
        g.setColour(rc.withAlpha(0.75f));
        g.drawRoundedRectangle(padRouteArea.toFloat(), 5.0f, 1.2f);
        g.setColour(rc);
        g.setFont(juce::FontOptions(10.5f, juce::Font::bold));
        g.drawText(rt, padRouteArea.reduced(8, 0), juce::Justification::centredLeft, true);
    }

    // Distinct Framed Cards for Sequencer 1 (Samples) and Sequencer 2 (Drums/Bass/DJ FX)
    const bool sampleOnly = proc.isSampleOnlyMode();
    auto drawSeqCard = [&](juce::Rectangle<int> r, juce::Colour accent) {
        g.setColour(kPanel);
        g.fillRoundedRectangle(r.toFloat(), 8.0f);
        g.setColour(kBorder);
        g.drawRoundedRectangle(r.toFloat(), 8.0f, 1.2f);
        g.setColour(accent);
        g.fillRoundedRectangle(static_cast<float>(r.getX()), static_cast<float>(r.getY()), 4.0f, static_cast<float>(r.getHeight()), 2.0f);
    };
    drawSeqCard(sampleSeqCard, kAmber);
    drawSeqCard(drumSeqCard, sampleOnly ? juce::Colour(0xff475569) : kGreen);

    // Section headers
    g.setColour(juce::Colour(0xff8d97ad));
    g.setFont(juce::FontOptions(11.0f, juce::Font::bold));
    g.drawText("STAB FILTER & MIXING (DAW AUTOMATABLE)", 408, 174, 360, 16, juce::Justification::left);

    g.setColour(kAmber);
    g.drawText("SEQUENCER 1 · SAMPLE A+B CHOP GRID (2 BARS · SAMPLE PADS · BRUSH: " + selectedBrush.toString() + ")",
               sampleSeqCard.getX() + 12, sampleSeqCard.getY() + 7, 580, 16, juce::Justification::left);

    g.setColour(sampleOnly ? juce::Colour(0xff94a3b8) : kGreen);
    g.drawText("SEQUENCER 2 · SEPARATE DRUM, BASS & DJ FX SEQUENCER (1 BAR · 16 STEPS)",
               drumSeqCard.getX() + 12, drumSeqCard.getY() + 7, 470, 16, juce::Justification::left);

    // Status pill inside Sequencer 2 header (ACTIVE vs BYPASSED - SAMPLE ONLY)
    juce::Rectangle<int> badgeRect(drumSeqCard.getX() + 480, drumSeqCard.getY() + 6, 168, 18);
    g.setColour((sampleOnly ? kAmber : kGreen).withAlpha(0.18f));
    g.fillRoundedRectangle(badgeRect.toFloat(), 9.0f);
    g.setColour(sampleOnly ? kAmber : kGreen);
    g.drawRoundedRectangle(badgeRect.toFloat(), 9.0f, 1.0f);
    g.setFont(juce::FontOptions(9.5f, juce::Font::bold));
    g.drawText(sampleOnly ? "BYPASSED · SAMPLE ONLY" : "ACTIVE · FULL ARR", badgeRect, juce::Justification::centred);

    // Drum / Bass / DJ lane labels
    const std::array<std::pair<const char*, juce::Colour>, 6> laneLbls = {{
        { "KICK",  kRed }, { "SNARE", kAmber }, { "HI-HAT", kCyan }, { "CLAP", kPurple }, { "BASS", kGreen }, { "DJ FX", kPink }
    }};
    for (int i = 0; i < 6; ++i)
    {
        g.setColour(laneLbls[i].second.withMultipliedAlpha(sampleOnly ? 0.55f : 1.0f));
        g.setFont(juce::FontOptions(11.0f, juce::Font::bold));
        g.drawText(laneLbls[i].first, drumSeqCard.getX() + 12, drumSeqCard.getY() + 58 + i * 38, 54, 32, juce::Justification::centredLeft);
    }
}

void SamPlerAudioProcessorEditor::resized()
{
    // Top bar (1180px wide)
    lcdArea = { 214, 12, 306, 30 };
    playBtn.setBounds(528, 13, 58, 28);
    recBtn.setBounds(590, 13, 74, 28);
    stopBtn.setBounds(668, 13, 52, 28);
    modeFullBtn.setBounds(728, 13, 86, 28);
    modeSampleBtn.setBounds(816, 13, 98, 28);
    chkHostSync.setBounds(922, 15, 84, 24);
    chkAutoFills.setBounds(1008, 15, 90, 24);
    chkAutoRests.setBounds(1100, 15, 64, 24);

    // 4 Drag-and-Drop Sample Loaders across top
    const int dzY = 54, dzH = 108, dzW = 278, dzGap = 10;
    dropZoneA     = { 20,                  dzY, dzW, dzH };
    dropZoneB     = { 20 + (dzW + dzGap),  dzY, dzW, dzH };
    dropZoneDrums = { 20 + 2*(dzW + dzGap),dzY, dzW, dzH };
    dropZoneVocal = { 20 + 3*(dzW + dzGap),dzY, dzW - 4, dzH };

    lblStartA.setBounds(28, 94, 38, 20); txtStartA.setBounds(66, 94, 48, 20);
    lblPitchA.setBounds(122, 94, 26, 20); txtPitchA.setBounds(148, 94, 34, 20);
    loadABtn.setBounds(28, 122, 262, 30);

    lblPitchB.setBounds(dropZoneB.getX() + 8, 94, 54, 20); txtPitchB.setBounds(dropZoneB.getX() + 64, 94, 42, 20);
    loadBBtn.setBounds(dropZoneB.getX() + 8, 122, 262, 30);

    loadDrumsBtn.setBounds(dropZoneDrums.getX() + 8, 112, 262, 40);
    loadVocalBtn.setBounds(dropZoneVocal.getX() + 8, 112, 258, 40);

    // Left Column: Bank Buttons (Sample Banks | Groove Banks) + Route Bar + 4x4 MPC Pads + Mute Strip + BPM + Auto-Flip
    const int bx = 20, bw = 88, bgap = 5;
    bankMixBtn.setBounds(bx,                 174, bw, 26);
    bankABtn.setBounds(bx + (bw+bgap),       174, bw, 26);
    bankJamBtn.setBounds(bx + 2*(bw+bgap),   174, bw, 26);
    bankDjBtn.setBounds(bx + 3*(bw+bgap),    174, bw, 26);

    padRouteArea = { 20, 206, 367, 22 };

    const int padSz = 84, pGap = 10, px0 = 20, py0 = 236;
    for (int cell = 0; cell < 16; ++cell)
    {
        const int r = cell / 4, c = cell % 4;
        padBtns[kMpcLayout[cell]].setBounds(px0 + c * (padSz + pGap), py0 + r * (padSz + pGap), padSz, padSz);
    }

    // Mute Strip right under pads
    const int my = 618;
    muteSamplesBtn.setBounds(20,  my, 94, 26);
    muteBassBtn.setBounds(116,    my, 82, 26);
    muteDrumsBtn.setBounds(200,   my, 88, 26);
    muteDjBtn.setBounds(290,      my, 90, 26);

    lblBpm.setBounds(20, 658, 36, 24);
    sldBpm.setBounds(58, 658, 328, 24);
    autoFlipBtn.setBounds(20, 698, 366, 38);

    // Right Column Top: 5 Rotary Knobs
    const int kW = 142, kY = 192;
    auto placeKnob = [&](int idx, juce::Slider& s, juce::Label& l) {
        const int x = 408 + idx * (kW + 10);
        l.setBounds(x, kY, kW, 15);
        s.setBounds(x, kY + 15, kW, 84);
    };
    placeKnob(0, sldHpf,   lblHpf);
    placeKnob(1, sldLpf,   lblLpf);
    placeKnob(2, sldLevel, lblLevel);
    placeKnob(3, sldRoom,  lblRoom);
    placeKnob(4, sldChoke, lblChoke);

    // Right Column Middle: Sequencer 1 Card (Sample A+B 16-Step Grid)
    sampleSeqCard = { 408, 300, 752, 174 };
    for (int s = 0; s < 4; ++s) secBtns[s].setBounds(sampleSeqCard.getX() + 12 + s * 102, sampleSeqCard.getY() + 28, 96, 24);
    clearSampleBtn.setBounds(sampleSeqCard.getRight() - 96, sampleSeqCard.getY() + 28, 86, 24);

    const int sw = 86, sh = 50, sgap = 6;
    for (int i = 0; i < 16; ++i)
    {
        const int r = i / 8, c = i % 8;
        sampleStepBtns[i].setBounds(sampleSeqCard.getX() + 12 + c * (sw + sgap), sampleSeqCard.getY() + 58 + r * (sh + sgap), sw, sh);
    }

    // Right Column Bottom: Sequencer 2 Card (Separate 16-Step Drum + Bass + DJ FX Sequencer Grid)
    drumSeqCard = { 408, 486, 752, 316 };
    boomBapBtn.setBounds(drumSeqCard.getRight() - 202, drumSeqCard.getY() + 26, 94, 24);
    clearDrumsBtn.setBounds(drumSeqCard.getRight() - 102, drumSeqCard.getY() + 26, 92, 24);

    const int dx0 = drumSeqCard.getX() + 70, dw = 38, dh = 32, dgap = 4;
    for (int l = 0; l < 4; ++l)
        for (int s = 0; s < 16; ++s)
            drumStepBtns[l][s].setBounds(dx0 + s * (dw + dgap), drumSeqCard.getY() + 58 + l * 38, dw, dh);

    for (int s = 0; s < 16; ++s)
        bassStepBtns[s].setBounds(dx0 + s * (dw + dgap), drumSeqCard.getY() + 58 + 4 * 38, dw, dh);

    for (int s = 0; s < 16; ++s)
        djStepBtns[s].setBounds(dx0 + s * (dw + dgap), drumSeqCard.getY() + 58 + 5 * 38, dw, dh);
}
