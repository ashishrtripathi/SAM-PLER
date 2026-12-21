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
    setSize(1120, 792);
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
        &playBtn, &recBtn, &stopBtn, &chkHostSync, &chkAutoFills, &chkAutoRests,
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

    bankJamBtn.onClick   = [this] { proc.setBankMode(SamPlerAudioProcessor::BankMode::DrumsBassDj); refreshPadLabels(); };
    bankMixBtn.onClick   = [this] { proc.setBankMode(SamPlerAudioProcessor::BankMode::MixAB);       refreshPadLabels(); };
    bankABtn.onClick     = [this] { proc.setBankMode(SamPlerAudioProcessor::BankMode::AllA);        refreshPadLabels(); };
    bankDjBtn.onClick    = [this] { proc.setBankMode(SamPlerAudioProcessor::BankMode::DjFx);        refreshPadLabels(); };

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
    refreshSampleGrid();
    refreshDrumDjGrid();
    startTimerHz(25);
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
    const int dStep = proc.isSeqPlaying() ? proc.getCurrentDrumStep() : -1;
    const std::array<juce::Colour, 4> laneCols = { kRed, kAmber, kGreen, kPurple };

    for (int l = 0; l < 4; ++l)
    {
        for (int s = 0; s < 16; ++s)
        {
            const bool on = proc.getDrumGridStep(l, s);
            juce::Colour bg = on ? laneCols[l] : ((s % 4 == 0) ? juce::Colour(0xff232938) : juce::Colour(0xff161a24));
            if (s == dStep) bg = bg.brighter(0.65f);
            drumStepBtns[l][s].setColour(juce::TextButton::buttonColourId, bg);
            drumStepBtns[l][s].setButtonText(on ? "•" : "");
        }
    }

    static constexpr const char* bassShort[5] = { "-", "BS1", "BS2", "BS3", "BS4" };
    for (int s = 0; s < 16; ++s)
    {
        const int b = proc.getBassGridStep(s);
        juce::Colour bg = (b > 0) ? kGreen : ((s % 4 == 0) ? juce::Colour(0xff232938) : juce::Colour(0xff161a24));
        if (s == dStep) bg = bg.brighter(0.65f);
        bassStepBtns[s].setColour(juce::TextButton::buttonColourId, bg);
        bassStepBtns[s].setColour(juce::TextButton::textColourOffId, (b > 0) ? juce::Colours::black : juce::Colour(0xff707b94));
        bassStepBtns[s].setButtonText(bassShort[juce::jlimit(0, 4, b)]);
    }

    static constexpr const char* djShort[6] = { "-", "BBY", "CHR", "XFR", "CRB", "STP" };
    for (int s = 0; s < 16; ++s)
    {
        const auto fx = proc.getDjGridStep(s);
        juce::Colour bg = (fx != SamPlerAudioProcessor::DjNone) ? kPink : ((s % 4 == 0) ? juce::Colour(0xff232938) : juce::Colour(0xff161a24));
        if (s == dStep) bg = bg.brighter(0.65f);
        djStepBtns[s].setColour(juce::TextButton::buttonColourId, bg);
        djStepBtns[s].setColour(juce::TextButton::textColourOffId, (fx != SamPlerAudioProcessor::DjNone) ? juce::Colours::black : juce::Colour(0xff707b94));
        djStepBtns[s].setButtonText(djShort[static_cast<int>(fx)]);
    }
}

void SamPlerAudioProcessorEditor::timerCallback()
{
    bool needPad = false;
    for (int i = 0; i < 16; ++i)
        if (padFlashTicks[i] > 0) { --padFlashTicks[i]; needPad = true; }
    if (needPad || proc.getLastTriggeredPadSlot() >= 0) refreshPadLabels();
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
    g.setFont(juce::FontOptions(17.0f, juce::Font::bold));
    g.drawText("SAM-PLER  MPC-16  v2.0", 20, 16, 230, 26, juce::Justification::left);

    // LCD Display
    g.setColour(juce::Colour(0xff0a1914));
    g.fillRoundedRectangle(lcdArea.toFloat(), 6.0f);
    g.setColour(juce::Colour(0xff1c3d32));
    g.drawRoundedRectangle(lcdArea.toFloat(), 6.0f, 1.5f);
    g.setColour(juce::Colour(0xff34d399));
    g.setFont(juce::FontOptions(11.5f, juce::Font::bold));
    juce::String lcdTxt = proc.getStatusText();
    if (proc.getCountInRemaining() > 0)
        lcdTxt = "REC COUNT-IN: " + juce::String(5 - proc.getCountInRemaining()) + " / 4";
    else if (proc.isSeqPlaying())
    {
        const int bar = (proc.getCurrentBarNumber() % 8) + 1;
        lcdTxt = (proc.isSeqRecording() ? "REC  |  " : "PLAY  |  ") + juce::String(proc.getEffectiveBpm(), 1)
               + " BPM  |  BAR " + juce::String(bar) + "/8  |  BRUSH: " + selectedBrush.toString();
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

    // Section headers
    g.setColour(juce::Colour(0xff8d97ad));
    g.setFont(juce::FontOptions(11.0f, juce::Font::bold));
    g.drawText("STAB FILTER & MIXING (DAW AUTOMATABLE)", 408, 178, 360, 16, juce::Justification::left);
    g.drawText("SAMPLE A+B CHOP GRID (2 BARS · CLICK=PAINT " + selectedBrush.toString() + " · R-CLICK=REST)", 408, 306, 620, 16, juce::Justification::left);
    g.drawText("SEPARATE DRUM, BASS & DJ FX SEQUENCER (1 BAR · 16 STEPS · AUTO FILLS ON BAR 4 & 8)", 408, 476, 560, 16, juce::Justification::left);

    // Drum / Bass / DJ lane labels
    const std::array<std::pair<const char*, juce::Colour>, 6> laneLbls = {{
        { "KICK",  kRed }, { "SNARE", kAmber }, { "HI-HAT", kCyan }, { "CLAP", kPurple }, { "BASS", kGreen }, { "DJ FX", kPink }
    }};
    for (int i = 0; i < 6; ++i)
    {
        g.setColour(laneLbls[i].second);
        g.setFont(juce::FontOptions(11.0f, juce::Font::bold));
        g.drawText(laneLbls[i].first, 408, 530 + i * 39, 54, 32, juce::Justification::centredLeft);
    }
}

void SamPlerAudioProcessorEditor::resized()
{
    // Top bar
    lcdArea = { 246, 14, 340, 30 };
    playBtn.setBounds(596, 14, 62, 28);
    recBtn.setBounds(664, 14, 78, 28);
    stopBtn.setBounds(748, 14, 56, 28);
    chkHostSync.setBounds(812, 16, 86, 24);
    chkAutoFills.setBounds(902, 16, 94, 24);
    chkAutoRests.setBounds(1000, 16, 70, 24);

    // 4 Drag-and-Drop Sample Loaders across top
    const int dzY = 56, dzH = 108, dzW = 264, dzGap = 10;
    dropZoneA     = { 20,                  dzY, dzW, dzH };
    dropZoneB     = { 20 + (dzW + dzGap),  dzY, dzW, dzH };
    dropZoneDrums = { 20 + 2*(dzW + dzGap),dzY, dzW, dzH };
    dropZoneVocal = { 20 + 3*(dzW + dzGap),dzY, dzW - 6, dzH };

    lblStartA.setBounds(28, 96, 38, 20); txtStartA.setBounds(66, 96, 48, 20);
    lblPitchA.setBounds(122, 96, 26, 20); txtPitchA.setBounds(148, 96, 34, 20);
    loadABtn.setBounds(28, 124, 248, 30);

    lblPitchB.setBounds(dropZoneB.getX() + 8, 96, 54, 20); txtPitchB.setBounds(dropZoneB.getX() + 64, 96, 42, 20);
    loadBBtn.setBounds(dropZoneB.getX() + 8, 124, 248, 30);

    loadDrumsBtn.setBounds(dropZoneDrums.getX() + 8, 114, 248, 40);
    loadVocalBtn.setBounds(dropZoneVocal.getX() + 8, 114, 242, 40);

    // Left Column: Bank Buttons + 4x4 MPC Pads + Mute Strip + BPM + Auto-Flip
    const int bx = 20, bw = 88, bgap = 5;
    bankJamBtn.setBounds(bx,                 178, bw, 26);
    bankMixBtn.setBounds(bx + (bw+bgap),     178, bw, 26);
    bankABtn.setBounds(bx + 2*(bw+bgap),     178, bw, 26);
    bankDjBtn.setBounds(bx + 3*(bw+bgap),    178, bw, 26);

    const int padSz = 84, pGap = 10, px0 = 20, py0 = 214;
    for (int cell = 0; cell < 16; ++cell)
    {
        const int r = cell / 4, c = cell % 4;
        padBtns[kMpcLayout[cell]].setBounds(px0 + c * (padSz + pGap), py0 + r * (padSz + pGap), padSz, padSz);
    }

    // Mute Strip right under pads
    const int my = 594;
    muteSamplesBtn.setBounds(20,  my, 94, 26);
    muteBassBtn.setBounds(116,    my, 82, 26);
    muteDrumsBtn.setBounds(200,   my, 88, 26);
    muteDjBtn.setBounds(290,      my, 90, 26);

    lblBpm.setBounds(20, 634, 36, 24);
    sldBpm.setBounds(58, 634, 310, 24);
    autoFlipBtn.setBounds(20, 674, 348, 38);

    // Right Column Top: 5 Rotary Knobs
    const int kW = 132, kY = 196;
    auto placeKnob = [&](int idx, juce::Slider& s, juce::Label& l) {
        const int x = 408 + idx * (kW + 8);
        l.setBounds(x, kY, kW, 15);
        s.setBounds(x, kY + 15, kW, 88);
    };
    placeKnob(0, sldHpf,   lblHpf);
    placeKnob(1, sldLpf,   lblLpf);
    placeKnob(2, sldLevel, lblLevel);
    placeKnob(3, sldRoom,  lblRoom);
    placeKnob(4, sldChoke, lblChoke);

    // Right Column Middle: Sample A+B 16-Step Grid
    for (int s = 0; s < 4; ++s) secBtns[s].setBounds(408 + s * 102, 326, 96, 24);
    clearSampleBtn.setBounds(1012, 326, 86, 24);

    const int sw = 82, sh = 50, sgap = 5;
    for (int i = 0; i < 16; ++i)
    {
        const int r = i / 8, c = i % 8;
        sampleStepBtns[i].setBounds(408 + c * (sw + sgap), 356 + r * (sh + sgap), sw, sh);
    }

    // Right Column Bottom: Separate 16-Step Drum + Bass + DJ FX Sequencer Grid
    boomBapBtn.setBounds(900, 496, 94, 24);
    clearDrumsBtn.setBounds(1000, 496, 98, 24);

    const int dx0 = 466, dw = 36, dh = 32, dgap = 4;
    for (int l = 0; l < 4; ++l)
        for (int s = 0; s < 16; ++s)
            drumStepBtns[l][s].setBounds(dx0 + s * (dw + dgap), 530 + l * 39, dw, dh);

    for (int s = 0; s < 16; ++s)
        bassStepBtns[s].setBounds(dx0 + s * (dw + dgap), 530 + 4 * 39, dw, dh);

    for (int s = 0; s < 16; ++s)
        djStepBtns[s].setBounds(dx0 + s * (dw + dgap), 530 + 5 * 39, dw, dh);
}
