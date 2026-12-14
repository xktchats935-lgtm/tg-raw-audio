#!/usr/bin/env python3
"""
RAW_AUDIO_GAIN patcher for tgcalls (group call capture post-processor).

Use when tgcalls_gain_limiter.diff does not apply cleanly (upstream moved lines).
Same two edits with exact string matching. Idempotent.

Usage:  python3 apply_gain_limiter.py /path/to/tgcalls
"""

import os
import sys

HEADER = "tgcalls/group/GroupAudioCapturePostProcessor.h"
SOURCE = "tgcalls/group/GroupAudioCapturePostProcessor.cpp"

H_ANCHOR_1 = "    void SetRuntimeSetting(webrtc::AudioProcessing::RuntimeSetting setting) override;\n"
H_PATCHED_1 = H_ANCHOR_1 + """
    // RAW_AUDIO_GAIN: +17 dB constant pre-amp, fir frame-lookahead brickwall limiter (-1 dBFS).
    // Koi compressor nahi: sirf peak protect hota hai, average loudness nahi dabti.
    void applyGainAndLimit(float *samples, int numSamples);
"""

H_ANCHOR_2 = """    int32_t _peakCount = 0;
    float _peak = 0;
"""
H_PATCHED_2 = H_ANCHOR_2 + """
    // RAW_AUDIO_GAIN state. Buffer ka scale (unit vs int16) fork me documented nahi hai,
    // isliye pehle frames se detect hota hai; detect hone tak audio chhua nahi jaata.
    bool _gainScaleKnown = false;
    float _gainFullScale = 1.0f;
    int _gainQuietFrames = 0;
    float _limiterGain = 1.0f;
"""

C_ANCHOR_1 = "    if (_externalAudioSamplesMutex && _externalAudioSamples) {"
C_PATCHED_1 = """    // RAW_AUDIO_GAIN: encoder se pehle loudness - constant pre-amp + brickwall limiter
    applyGainAndLimit(buffer->channels()[0], (int)buffer->num_frames());

""" + C_ANCHOR_1

C_ANCHOR_2 = "std::string AudioCapturePostProcessor::ToString() const {"
C_PATCHED_2 = """void AudioCapturePostProcessor::applyGainAndLimit(float *samples, int numSamples) {
    if (!samples || numSamples <= 0) {
        return;
    }

    static const float kPreamp = 7.079f;         // +17 dB
    static const float kCeilRatio = 0.891f;      // -1 dBFS
    static const float kMaxRisePerFrame = 1.1331f; // ~80 ms release

    float peak = 0.0f;
    for (int i = 0; i < numSamples; i++) {
        const float a = std::fabs(samples[i]);
        if (a > peak) {
            peak = a;
        }
    }

    if (!_gainScaleKnown) {
        // int16 scale me normal speech ka peak hazaaron me hota hai, unit scale me 1.0 se upar nahi jaata
        if (peak > 4.0f) {
            _gainFullScale = 32768.0f;
            _gainScaleKnown = true;
        } else if (peak > 0.0f && peak <= 1.0f && ++_gainQuietFrames > 500) {
            _gainFullScale = 1.0f;
            _gainScaleKnown = true;
        }
        return;
    }

    if (peak <= 0.0f) {
        return;
    }

    const float ceiling = _gainFullScale * kCeilRatio;

    float target = kPreamp;
    if (peak * kPreamp > ceiling) {
        target = ceiling / peak; // is frame ka peak ceiling par le aao
    }
    if (target > _limiterGain) {
        target = std::min(target, _limiterGain * kMaxRisePerFrame); // release dheema, pump nahi
    }
    _limiterGain = target;

    for (int i = 0; i < numSamples; i++) {
        float v = samples[i] * target;
        if (v > ceiling) {
            v = ceiling;
        } else if (v < -ceiling) {
            v = -ceiling;
        }
        samples[i] = v;
    }
}

""" + C_ANCHOR_2


def patch(path, anchor, patched, label, marker):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if marker in text:
        print("  [skip] %s: already patched" % label)
        return
    n = text.count(anchor)
    if n != 1:
        sys.exit("  [FAIL] %s: anchor found %d times (expected 1)" % (label, n))
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.replace(anchor, patched))
    print("  [ok]   %s" % label)


def main():
    repo = sys.argv[1] if len(sys.argv) > 1 else "."
    h = os.path.join(repo, HEADER)
    c = os.path.join(repo, SOURCE)
    for p in (h, c):
        if not os.path.isfile(p):
            sys.exit("not found: %s (tgcalls path galat hai?)" % p)

    print("patching tgcalls gain + limiter:")
    patch(h, H_ANCHOR_1, H_PATCHED_1, "header: method decl", "applyGainAndLimit")
    patch(h, H_ANCHOR_2, H_PATCHED_2, "header: state members", "_gainScaleKnown")
    patch(c, C_ANCHOR_1, C_PATCHED_1, "cpp: call in Process()", "RAW_AUDIO_GAIN")
    patch(c, C_ANCHOR_2, C_PATCHED_2, "cpp: applyGainAndLimit()", "void AudioCapturePostProcessor::applyGainAndLimit")
    print("done.")


if __name__ == "__main__":
    main()
