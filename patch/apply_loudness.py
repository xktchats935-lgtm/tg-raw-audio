#!/usr/bin/env python3
"""
RAW_AUDIO_LOUD patcher for tgcalls (group call capture post-processor).

Memoryless soft saturation (+32 dB drive) applied right before Opus encoding.
Use when tgcalls_loudness.diff does not apply cleanly. Idempotent.

Usage:  python3 apply_loudness.py /path/to/tgcalls
"""

import os
import sys

HEADER = "tgcalls/group/GroupAudioCapturePostProcessor.h"
SOURCE = "tgcalls/group/GroupAudioCapturePostProcessor.cpp"

H_ANCHOR_1 = "    void SetRuntimeSetting(webrtc::AudioProcessing::RuntimeSetting setting) override;\n"
H_PATCHED_1 = H_ANCHOR_1 + """
    // RAW_AUDIO_LOUD: memoryless soft saturation - poora signal +32 dB drive se tanh me jaata hai.
    // Koi gain-reduction nahi, isliye pump/compressor feel nahi. Bass aur high dono bache rehte hain.
    void applyLoudnessSaturation(float *samples, int numSamples);
"""

H_ANCHOR_2 = """    int32_t _peakCount = 0;
    float _peak = 0;
"""
H_PATCHED_2 = H_ANCHOR_2 + """
    // RAW_AUDIO_LOUD state. Buffer ka scale (unit vs int16) fork me documented nahi hai,
    // isliye pehle frames se detect hota hai; detect hone tak audio chhua nahi jaata.
    bool _gainScaleKnown = false;
    float _gainFullScale = 1.0f;
    int _gainQuietFrames = 0;
"""

C_ANCHOR_1 = "    if (_externalAudioSamplesMutex && _externalAudioSamples) {"
C_PATCHED_1 = """    // RAW_AUDIO_LOUD: encoder se pehle maximum loudness - memoryless soft saturation
    applyLoudnessSaturation(buffer->channels()[0], (int)buffer->num_frames());

""" + C_ANCHOR_1

# --- APM ke saare modules band (AGC2/transient suppression alag se control hote hain) ---
GROUP = "tgcalls/group/GroupInstanceCustomImpl.cpp"
G_ANCHOR = "            peerConnectionFactoryDeps.audio_processing_builder = webrtc::CustomAudioProcessing(builder.Build(_webrtcEnvironment));"
G_PATCHED = """            // RAW_AUDIO_LOUD: APM ke saare modules explicitly band. audioOptions sirf AGC1/NS/EC
            // control karta hai; GainController2 (AGC2) aur transient suppression alag hote hain
            // aur loud signal ko wapas neeche khinch sakte hain.
            auto apm = builder.Build(_webrtcEnvironment);
            if (apm) {
                webrtc::AudioProcessing::Config apmConfig;
                apmConfig.echo_canceller.enabled = false;
                apmConfig.noise_suppression.enabled = false;
                apmConfig.high_pass_filter.enabled = false;
                apmConfig.gain_controller1.enabled = false;
                apmConfig.gain_controller2.enabled = false;
                apmConfig.transient_suppression.enabled = false;
                apm->ApplyConfig(apmConfig);
            }
            peerConnectionFactoryDeps.audio_processing_builder = webrtc::CustomAudioProcessing(std::move(apm));"""

C_ANCHOR_2 = "std::string AudioCapturePostProcessor::ToString() const {"
C_PATCHED_2 = """void AudioCapturePostProcessor::applyLoudnessSaturation(float *samples, int numSamples) {
    if (!samples || numSamples <= 0) {
        return;
    }

    // +32 dB drive. Isse zyada chahiye to 100.0f (+40 dB) kar do.
    static const float kDrive = 40.0f;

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

    // safety: agar baad me pata chale ki signal int16 scale ka hai, turant correct kar do
    if (_gainFullScale < 100.0f && peak > 4.0f) {
        _gainFullScale = 32768.0f;
    }

    if (peak <= 0.0f) {
        return;
    }

    const float fullScale = _gainFullScale;
    const float inv = 1.0f / fullScale;

    for (int i = 0; i < numSamples; i++) {
        // chhote signal par ~kDrive ka gain, bade signal par full scale par saturate.
        // tanh memoryless hai: koi attack/release nahi, isliye pumping nahi hoti.
        float v = std::tanh(samples[i] * inv * kDrive);
        samples[i] = v * fullScale;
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

    g = os.path.join(repo, GROUP)
    if not os.path.isfile(g):
        sys.exit("not found: %s" % g)

    print("patching tgcalls loudness saturation:")
    patch(h, H_ANCHOR_1, H_PATCHED_1, "header: method decl", "applyLoudnessSaturation")
    patch(h, H_ANCHOR_2, H_PATCHED_2, "header: state members", "_gainScaleKnown")
    patch(c, C_ANCHOR_1, C_PATCHED_1, "cpp: call in Process()", "RAW_AUDIO_LOUD")
    patch(c, C_ANCHOR_2, C_PATCHED_2, "cpp: applyLoudnessSaturation()", "void AudioCapturePostProcessor::applyLoudnessSaturation")
    patch(g, G_ANCHOR, G_PATCHED, "APM: saare modules off", "apmConfig.gain_controller2.enabled = false")
    print("done.")


if __name__ == "__main__":
    main()
