#!/usr/bin/env python3
"""
RAW_AUDIO patcher for DrKLO/Telegram group voice calls.

Use this when the .diff does not apply cleanly (upstream moved lines around).
It does the same three edits with exact string matching, so it survives small
line-number changes. Idempotent: running it twice is safe.

Usage:  python3 apply_raw_audio.py /path/to/telegram-repo
"""

import sys
import os

CXX = "TMessagesProj/jni/voip/org_telegram_messenger_voip_Instance.cpp"
JAVA = "TMessagesProj/src/main/java/org/telegram/messenger/voip/CallAudioDevice.java"

# --- edit 1: native side, group call descriptor -------------------------------
CXX_ANCHOR = """            .isConference = (bool) conference,
    };"""
CXX_PATCHED = """            .isConference = (bool) conference,
    };
    // RAW_AUDIO: bhejte waqt koi processing nahi - echo cancellation, noise suppression,
    // AGC (auto gain control) aur highpass filter sab off. Mic jaisa capture hua waisa jaata hai.
    descriptor.disableOutgoingAudioProcessing = true;
    descriptor.initialEnableNoiseSuppression = false;
    // Opus ko thodi jagah do, warna processing hatane ka fayda codec kha jaayega
    descriptor.outgoingAudioBitrateKbit = 64;"""

# --- edit 2: hardware AEC/NS off ---------------------------------------------
JAVA_ANCHOR_1 = "            final boolean effects = !SharedConfig.disableVoiceAudioEffects;"
JAVA_PATCHED_1 = "            // RAW_AUDIO: hardware AEC/NS hamesha off\n            final boolean effects = false;"

# --- edit 3: raw AudioRecord source ------------------------------------------
JAVA_ANCHOR_2 = "                .setUseHardwareNoiseSuppressor(effects && JavaAudioDeviceModule.isBuiltInNoiseSuppressorSupported())"
JAVA_PATCHED_2 = JAVA_ANCHOR_2 + """
                // RAW_AUDIO: VOICE_COMMUNICATION ki jagah raw source, taaki vendor ka AGC chain na chale
                .setAudioSource(rawAudioSource())"""

JAVA_ANCHOR_3 = "    // ---- controls: the Java module of the current call takes them now, a new one at creation"
JAVA_PATCHED_3 = """    // RAW_AUDIO: aisa AudioRecord source jo vendor ke AGC/NS chain se bache; UNPROCESSED sabse saaf hai
    private static int rawAudioSource() {
        try {
            final android.media.AudioManager am = (android.media.AudioManager) ApplicationLoader.applicationContext.getSystemService(Context.AUDIO_SERVICE);
            if (am != null && "true".equals(am.getProperty(android.media.AudioManager.PROPERTY_SUPPORT_AUDIO_SOURCE_UNPROCESSED))) {
                return android.media.MediaRecorder.AudioSource.UNPROCESSED;
            }
        } catch (Throwable ignore) {
        }
        return android.media.MediaRecorder.AudioSource.VOICE_RECOGNITION;
    }

""" + JAVA_ANCHOR_3


def patch(path, anchor, patched, label, already_marker):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if already_marker in text:
        print("  [skip] %s: already patched" % label)
        return
    n = text.count(anchor)
    if n != 1:
        sys.exit("  [FAIL] %s: anchor found %d times (expected 1). Upstream changed too much; "
                 "edit this file by hand." % (label, n))
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.replace(anchor, patched))
    print("  [ok]   %s" % label)


def main():
    repo = sys.argv[1] if len(sys.argv) > 1 else "."
    cxx = os.path.join(repo, CXX)
    java = os.path.join(repo, JAVA)
    for p in (cxx, java):
        if not os.path.isfile(p):
            sys.exit("not found: %s (repo path galat hai?)" % p)

    print("patching group call raw audio:")
    patch(cxx, CXX_ANCHOR, CXX_PATCHED, "disableOutgoingAudioProcessing + bitrate",
          "RAW_AUDIO")
    patch(java, JAVA_ANCHOR_1, JAVA_PATCHED_1, "hardware AEC/NS off", "RAW_AUDIO")
    patch(java, JAVA_ANCHOR_3, JAVA_PATCHED_3, "rawAudioSource() helper", "private static int rawAudioSource()")
    patch(java, JAVA_ANCHOR_2, JAVA_PATCHED_2, "setAudioSource(raw)", ".setAudioSource(rawAudioSource())")
    print("done. ab build karo.")


if __name__ == "__main__":
    main()
