// Corpseplicator - Corpsesoniq
//
// A bucket-brigade flanger and doubler, after the MXR-style rack unit of 1976 - the one in
// Dimebag Darrell's chain. Not a clone of anyone's code: built from the published circuit
// description, which is a set of facts about how a box works rather than anything to copy.
//
//   in -> [ 512-stage BBD  (FLANGER) ] -> regen -> invert -> mix -> out
//      -> [ 4096-stage BBD (DOUBLER) ]
//
// The point of the original is that those are two different chips, not two settings. Eight
// times the buckets means eight times the charge-transfer loss, so the doubler is soft and
// dark where the flanger is bright and glassy, and neither had to be filtered on purpose to
// get there. The circuit is in bbd.h; this file is the panel around it.

#include "mpc_plugin.h"
#include "bbd.h"

#include <algorithm>
#include <cstdio>
#include <string>

class Corpseplicator : public mpc::Plugin
{
public:
    // Parameter order is permanent once anyone has a project saved: new ones go on the end.
    enum { kOutput = 0, kMix, kWidth, kSpeed, kManual, kRegen,
           kMode, kInvert, kPedal, kLamp, kNumParams };

    // The two chips of the original, and what each is for.
    static constexpr int kFlangerStages = 512;      // Reticon SAD1024, used as dual 512
    static constexpr int kDoublerStages = 4096;     // Reticon RD5101

    static mpc::PluginInfo makeInfo()
    {
        mpc::PluginInfo i;
        i.name = "Corpseplicator";
        i.vendor = "Corpsesoniq";
        i.uniqueId = MPC_FOURCC('C', 'b', 'e', 'q');
        i.version = 1210;
        i.isInstrument = false;
        i.numInputs = 2;
        i.numOutputs = 2;
        i.tailSamples = 8000;           // a doubler delay plus whatever the regen is holding
        return i;
    }

    Corpseplicator() : mpc::Plugin(makeInfo())
    {
        using namespace mpc;
        // Parameter 0 is nudged by the host on every load, so it is the one that only changes
        // level. It gets no knob on the panel - the hardware has five and so does this.
        addParam(floatParam("out",    "Output", 0.0f, 100.0f, 70.0f, "%", 0));
        addParam(floatParam("mix",    "Mix",    0.0f, 100.0f, 50.0f, "%", 0));
        addParam(floatParam("width",  "Width",  0.0f, 100.0f, 65.0f, "%", 0));
        addParam(floatParam("speed",  "Speed",  0.0f, 100.0f, 30.0f, "%", 0));
        addParam(floatParam("manual", "Manual", 0.0f, 100.0f, 20.0f, "%", 0));
        addParam(floatParam("regen",  "Regen",  0.0f, 100.0f, 45.0f, "%", 0));
        addParam(choiceParam("mode",   "Mode",   {"FLANGER", "DOUBLER"}, 0));
        addParam(choiceParam("invert", "Invert", {"NORMAL", "INVERT"}, 0));
        addParam(choiceParam("pedal",  "Pedal",  {"BYPASS", "ON"}, 1));
        // Driven by the plugin: the sweep lamp. The panel draws it from here.
        addParam(intParam("lamp", "Lamp", 0, 32, 0, ""));

        if (numParams() != kNumParams) mpc::log("Corpseplicator: parameter count mismatch");
        addPrograms();
    }

    void prepare(double sampleRate, int /*maxBlock*/) override
    {
        sr_ = (float)sampleRate;
        for (int c = 0; c < 2; ++c)
        {
            chip_[c].setSampleRate(sr_);
            dc_[c].setSampleRate(sr_);
            fb_[c] = 0.0f;
        }
        lfo_.setSampleRate(sr_);
        lfo_.clear();
        outSm_ = mixSm_ = 0.0f;
        lastMode_ = -1;
        lastLamp_ = -1;
        smoothedDelay_ = 0.0f;
    }

    bool formatValue(int index, float plainValue, std::string& out) override
    {
        // Manual sets a delay time, and the number that matters is the milliseconds - which
        // also makes plain why the two modes feel so different.
        if (index == kManual)
        {
            const bool doubler = get(kMode) >= 0.5f;
            char b[32];
            std::snprintf(b, sizeof b, "%.2f ms", (double)(delayFor(plainValue, doubler) * 1000.0f));
            out = b;
            return true;
        }
        if (index == kSpeed)
        {
            char b[32];
            std::snprintf(b, sizeof b, "%.2f Hz", (double)rateFrom(plainValue));
            out = b;
            return true;
        }
        return false;
    }

    void process(mpc::ProcessContext& ctx) override
    {
        const int n = ctx.numFrames;
        if (n <= 0 || ctx.numOutputs < 1) return;

        float* outL = ctx.outputs[0];
        float* outR = ctx.numOutputs > 1 ? ctx.outputs[1] : ctx.outputs[0];
        const float* inL = (ctx.numInputs > 0 && ctx.inputs) ? ctx.inputs[0] : nullptr;
        const float* inR = (ctx.numInputs > 1 && ctx.inputs) ? ctx.inputs[1] : inL;

        const bool on = get(kPedal) >= 0.5f;
        const bool doubler = get(kMode) >= 0.5f;
        const int stages = doubler ? kDoublerStages : kFlangerStages;
        if (stages != lastMode_)
        {
            for (int c = 0; c < 2; ++c) { chip_[c].setStages(stages); chip_[c].clear(); fb_[c] = 0.0f; }
            lastMode_ = stages;
        }

        lfo_.setRate(rateFrom(get(kSpeed)));
        const float width = get(kWidth) * 0.01f;
        const float manual = get(kManual);
        // Regen is gentler on the long line: 4096 stages round the loop is a great deal more
        // gain than 512, and the same knob position would run away.
        const float regen = get(kRegen) * 0.01f * (doubler ? 0.62f : 0.94f);
        const float sign = get(kInvert) >= 0.5f ? -1.0f : 1.0f;

        const float outTgt = gainFrom(get(kOutput));
        const float mixTgt = get(kMix) * 0.01f;
        const float sm = 1.0f - std::exp(-1.0f / (0.004f * sr_));

        // The sweep is set once per block rather than per sample: the delay has to be
        // re-clocked and re-filtered when it moves, which is a per-block job, and a block is
        // under 12 ms so a 10 Hz sweep still moves smoothly.
        const float lfoNow = lfo_.tick();
        const float base = delayFor(manual, doubler);
        const float span = (doubler ? 0.012f : 0.0045f) * width;
        float target = base + span * lfoNow;
        // Ease the delay towards its target instead of stepping it each block. A bucket
        // brigade's clock glides; stepping it clicks, and at high regen a click is a problem
        // that stays in the loop.
        if (smoothedDelay_ <= 0.0f) smoothedDelay_ = target;
        smoothedDelay_ += (target - smoothedDelay_) * 0.35f;
        for (int c = 0; c < 2; ++c) chip_[c].setDelay(smoothedDelay_);

        for (int i = 0; i < n; ++i)
        {
            const float dryL = inL ? inL[i] : 0.0f;
            const float dryR = inR ? inR[i] : dryL;

            outSm_ += (outTgt - outSm_) * sm;
            mixSm_ += (mixTgt - mixSm_) * sm;

            if (!on)
            {
                outL[i] = dryL;
                if (outR != outL) outR[i] = dryR;
                continue;
            }

            const float dry[2] = { dryL, dryR };
            float wet[2];
            for (int c = 0; c < 2; ++c)
            {
                // Saturate what goes back round, not what comes out: that is where the real
                // box runs out of headroom, and it is what stops high regen from screaming.
                const float in = dry[c] + bbd::sat(fb_[c] * regen);
                float y = chip_[c].tick(in);
                y = dc_[c].tick(y);
                fb_[c] = y;
                wet[c] = y * sign;
            }

            const float l = dryL + (wet[0] - dryL) * mixSm_;
            const float r = dryR + (wet[1] - dryR) * mixSm_;
            outL[i] = l * outSm_;
            if (outR != outL) outR[i] = r * outSm_;
        }

        // The sweep lamp. Writing it is not enough to move anything: the MPC draws from its
        // own copy of the value, so the host has to be told it changed.
        // Dark when bypassed, so the sweep lamp is also the on light - which is how the
        // pedal tells you anything, since the switch itself looks the same either way.
        const int lamp = on ? (int)(lfoNow * 32.0f + 0.5f) : 0;
        if (lamp != lastLamp_)
        {
            lastLamp_ = lamp;
            set(kLamp, (float)lamp);
            notifyHostParameterChanged(kLamp);
        }
    }

private:
    // Manual 0..100 to a delay time, and the range is the mode's. Flanging lives in the
    // fractions of a millisecond to ten; doubling in the tens.
    static float delayFor(float pct, bool doubler)
    {
        const float t = pct * 0.01f;
        return doubler ? (0.018f + 0.040f * t)         // 18 .. 58 ms
                       : (0.00018f + 0.0085f * t);     // 0.18 .. 8.7 ms
    }

    // 0..100 to a sweep rate, exponentially - the slow end is where a flanger is useful and a
    // linear knob would spend most of its travel above it.
    static float rateFrom(float pct) { return 0.04f * std::pow(250.0f, pct * 0.01f); }

    // Unity at the default position, about +6 dB above it.
    static float gainFrom(float pct) { const float g = pct * (1.0f / 70.0f); return g * g; }

    void addPrograms()
    {
        auto p = [&](const char* name, float out, float mix, float width, float speed,
                     float manual, float regen, float mode, float invert)
        {
            addProgram(name, { out, mix, width, speed, manual, regen, mode, invert, 1.0f, 0.0f });
        };
        //                       out mix wid spd man reg  mode inv
        p("Jet Sweep",            70, 50, 80, 28,  8, 62,  0, 0);
        p("Dimebag Rack",         70, 50, 65, 22, 18, 55,  0, 0);
        p("Through Zero",         70, 50, 70, 18,  2, 50,  0, 1);
        p("Slow Jet",             70, 50, 95,  8, 12, 70,  0, 0);
        p("Barber Pole",          70, 45, 40, 55, 30, 78,  0, 0);
        p("Hollow Body",          68, 50, 30, 14, 45, 20,  0, 1);
        p("Metal Chorus",         70, 42, 55, 34, 60, 15,  0, 0);
        p("Doubler",              70, 48, 12, 10, 25,  0,  1, 0);
        p("Wide Double",          70, 50, 30,  6, 55, 10,  1, 0);
        p("Fat Track",            70, 55, 20, 12, 70, 22,  1, 1);
        p("Tape Wobble",          68, 50, 45, 16, 40, 30,  1, 0);
        p("Dark Slap",            70, 52, 10,  5, 95, 38,  1, 0);
    }

    float sr_ = 44100.0f;
    bbd::Chip chip_[2];
    bbd::DCBlock dc_[2];
    bbd::Lfo lfo_;
    float fb_[2] = { 0.0f, 0.0f };
    float outSm_ = 0.0f, mixSm_ = 0.0f, smoothedDelay_ = 0.0f;
    int lastMode_ = -1, lastLamp_ = -1;
};

constexpr int Corpseplicator::kFlangerStages;
constexpr int Corpseplicator::kDoublerStages;

MPC_PLUGIN_ENTRY(Corpseplicator)
