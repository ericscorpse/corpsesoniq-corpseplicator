// bbd.h - the bucket brigade inside Corpseplicator.
//
// The unit this follows is not one delay line with a mode switch on it. It has two different
// chips doing two different jobs: a 512-stage line for flanging and a 4096-stage line for
// doubling. Eight times the buckets. That difference is the whole character of the box, and
// it falls out of the physics rather than having to be dialled in:
//
//   * A bucket brigade's delay is stages / (2 x clock). To hold a given delay, a long line
//     runs its clock eight times faster than a short one - or, read the other way, a short
//     line reaching for a long delay has to slow its clock until the anti-alias filter in
//     front of it starts eating the top end. That is why a flanger goes dull as it sweeps out.
//
//   * Every bucket loses a little high end as it hands charge on. Over 512 stages that is
//     barely there; over 4096 it is the sound of the thing. So the doubler is soft and dark
//     next to the flanger without either being filtered on purpose.
//
// Model both and the two modes separate themselves.
//
// Realtime rules: no allocation, no locks, no transcendental functions per sample. tan() and
// exp() appear once per block.

#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>

namespace bbd
{

static constexpr float kPi = 3.14159265358979f;

// A delay tail that approaches zero is a denormal factory, and on ARM a denormal costs far
// more than a normal multiply.
inline float undenorm(float x) { return (x > -1e-20f && x < 1e-20f) ? 0.0f : x; }

// Padé tanh: saturation for one divide instead of an exponential.
inline float sat(float x)
{
    if (x < -3.0f) return -1.0f;
    if (x >  3.0f) return  1.0f;
    const float x2 = x * x;
    return x * (27.0f + x2) / (27.0f + 9.0f * x2);
}

// --------------------------------------------------------------------------------------------
// A one-pole lowpass. Used for the anti-alias filter in front of the line, the reconstruction
// filter behind it, and the per-stage charge loss - which are three different jobs with the
// same arithmetic.
class OnePole
{
public:
    void setCutoff(float hz, float sr)
    {
        if (hz < 20.0f) hz = 20.0f;
        const float nyq = 0.49f * sr;
        if (hz > nyq) hz = nyq;
        a_ = 1.0f - std::exp(-2.0f * kPi * hz / sr);
    }
    void clear() { z_ = 0.0f; }
    float tick(float x) { z_ = undenorm(z_ + (x - z_) * a_); return z_; }

private:
    float a_ = 0.5f, z_ = 0.0f;
};

// --------------------------------------------------------------------------------------------
// The line itself: a fractional delay with cubic interpolation.
//
// Cubic rather than linear because a flanger sweeps the read pointer constantly, and linear
// interpolation is a lowpass whose cutoff moves with the fractional part - which shows up as a
// gritty warble on the sweep that has nothing to do with the circuit being modelled.
template <int CAP>
class Line
{
public:
    void clear() { std::memset(buf_, 0, sizeof buf_); w_ = 0; }

    void write(float v) { buf_[w_] = undenorm(v); w_ = (w_ + 1) & (CAP - 1); }

    float read(float delaySamples) const
    {
        if (delaySamples < 1.0f) delaySamples = 1.0f;
        if (delaySamples > CAP - 4.0f) delaySamples = CAP - 4.0f;
        const int   di = (int)delaySamples;
        const float f  = delaySamples - (float)di;
        const int   i0 = (w_ - di + 1) & (CAP - 1);
        const int   i1 = (w_ - di    ) & (CAP - 1);
        const int   i2 = (w_ - di - 1) & (CAP - 1);
        const int   i3 = (w_ - di - 2) & (CAP - 1);
        const float y0 = buf_[i0], y1 = buf_[i1], y2 = buf_[i2], y3 = buf_[i3];
        // Catmull-Rom.
        const float a = 0.5f * (y3 - y0) + 1.5f * (y1 - y2);
        const float b = y0 - 2.5f * y1 + 2.0f * y2 - 0.5f * y3;
        const float c = 0.5f * (y2 - y0);
        return ((a * f + b) * f + c) * f + y1;
    }

private:
    float buf_[CAP] = {};
    int w_ = 0;
};

// --------------------------------------------------------------------------------------------
// One bucket-brigade device.
//
// Give it a stage count and a delay time; it works out the clock the real chip would need,
// filters accordingly, and hands back the delayed sample.
class Chip
{
public:
    void setSampleRate(float sr) { sr_ = sr; clear(); }

    void clear()
    {
        line_.clear();
        for (int i = 0; i < 2; ++i) { in_[i].clear(); out_[i].clear(); loss_[i].clear(); }
        state_ = 0x6d2b79f5u;
    }

    void setStages(int n) { stages_ = n < 64 ? 64 : n; }

    // Per block. delaySec is what the player asked for; everything else follows from it.
    void setDelay(float delaySec)
    {
        if (delaySec < 0.00002f) delaySec = 0.00002f;
        delaySamp_ = delaySec * sr_;

        // What the clock has to be to get that delay out of this many buckets.
        const float clock = (float)stages_ / (2.0f * delaySec);

        // The filters either side of a bucket brigade. A real one has a fixed reconstruction
        // filter up around the top of the audio band, and the clock only matters once it
        // falls low enough to come down and meet it - which is what happens when a short line
        // is stretched out to a long delay, and is why a flanger goes dull as it sweeps out.
        //
        // One pole a side, not two. Four poles sitting near Nyquist still eat several dB at
        // 12 kHz even when nominally wide open, and that was quietly doing the job the stage
        // count is supposed to do - flattening the difference between the two chips to almost
        // nothing. The reconstruction filter should be audible at the extremes and out of the
        // way otherwise.
        const float corner = std::min(19000.0f, clock * 0.42f);
        in_[0].setCutoff(corner, sr_);
        out_[0].setCutoff(corner, sr_);

        // Charge transfer loss, which is the real difference between the two chips.
        //
        // A bucket hands on all but a fraction eps of its charge, and the shortfall lands on
        // the sample behind it. Over N stages that compounds to a response of roughly
        //
        //     |H(f)| = exp( -N * eps * (1 - cos(2*pi*f / clock)) )
        //
        // Solving for where that reaches -3 dB gives the corner below. The point is the N: at
        // 512 stages the term is small enough that nothing happens inside the audio band,
        // while at 4096 the corner lands around 7 kHz and keeps falling hard above it. That
        // is why the doubler is soft and the flanger is glassy, and it is not a filter anyone
        // chose - it is eight times the buckets.
        //
        // eps is the one fitted number here; 5e-4 is in the range quoted for parts of this
        // era. Everything else follows from it and the stage count.
        const float neps = (float)stages_ * 5.0e-4f;
        const float arg = 1.0f - 0.6931f / (neps > 1e-6f ? neps : 1e-6f);
        // When the loss never reaches 3 dB inside the audio band - which is the case at 512
        // stages - the filter is switched out rather than parked at Nyquist. Those are not
        // the same thing: a pole sitting at Nyquist still costs a couple of dB at 12 kHz, and
        // that was quietly darkening the flanger by almost as much as the stage count
        // darkens the doubler, which is the one difference this whole model exists to show.
        if (arg <= -1.0f)
        {
            lossOn_ = false;
        }
        else
        {
            const float f3 = (arg >= 1.0f) ? 20.0f : clock * std::acos(arg) / (2.0f * kPi);
            const float fc = f3 * 1.55f;
            lossOn_ = fc < 0.45f * sr_;
            if (lossOn_)
                for (int i = 0; i < 2; ++i) loss_[i].setCutoff(fc, sr_);
        }

        // Longer lines are noisier, for the same reason they are darker: more transfers.
        noise_ = 2.0e-5f * std::sqrt((float)stages_ / 512.0f);
    }

    float delaySamples() const { return delaySamp_; }

    float tick(float x)
    {
        float v = in_[0].tick(x);                   // anti-alias
        line_.write(v);
        float y = line_.read(delaySamp_);
        if (lossOn_) y = loss_[1].tick(loss_[0].tick(y));   // the buckets' high-end loss
        y = out_[0].tick(y);                        // reconstruction
        return y + noise_ * rndBi();                // and the noise floor it always had
    }

private:
    uint32_t next() { state_ ^= state_ << 13; state_ ^= state_ >> 17; state_ ^= state_ << 5; return state_; }
    float rndBi() { return (float)(next() >> 8) * (2.0f / 16777216.0f) - 1.0f; }

    float sr_ = 44100.0f, delaySamp_ = 64.0f, noise_ = 0.0f;
    int stages_ = 512;
    bool lossOn_ = false;
    Line<8192> line_;
    OnePole in_[2], out_[2], loss_[2];
    uint32_t state_ = 0x6d2b79f5u;
};

// --------------------------------------------------------------------------------------------
// The sweep oscillator. Triangle, because that is what the sweep generator in these boxes
// produces and it is what makes a flanger sound like it is being wound by hand rather than
// breathing.
class Lfo
{
public:
    void setSampleRate(float sr) { sr_ = sr; }
    void setRate(float hz) { inc_ = hz / sr_; }
    void clear() { p_ = 0.0f; }

    // 0..1 triangle.
    float tick()
    {
        p_ += inc_;
        if (p_ >= 1.0f) p_ -= 1.0f;
        return p_ < 0.5f ? p_ * 2.0f : 2.0f - p_ * 2.0f;
    }
    float phase() const { return p_; }

private:
    float sr_ = 44100.0f, inc_ = 0.0001f, p_ = 0.0f;
};

// A series resistor and a capacitor to ground, which is all a DC blocker is. The saturator in
// the feedback path can leave an offset behind, and a regenerating line will happily keep it.
class DCBlock
{
public:
    void setSampleRate(float sr) { r_ = 1.0f - (2.0f * kPi * 10.0f / sr); clear(); }
    void clear() { x1_ = y1_ = 0.0f; }
    float tick(float x)
    {
        const float y = x - x1_ + r_ * y1_;
        x1_ = x; y1_ = undenorm(y);
        return y1_;
    }
private:
    float r_ = 0.999f, x1_ = 0.0f, y1_ = 0.0f;
};

} // namespace bbd
