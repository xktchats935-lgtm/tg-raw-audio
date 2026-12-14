#!/usr/bin/env python3
"""
RAW_AUDIO patcher for DrKLO/Telegram (main repo, group voice calls).

Use when raw_audio_group_vc.diff does not apply cleanly (upstream moved lines).
Two edits, exact string matching, idempotent.

Usage:  python3 apply_raw_audio.py /path/to/telegram-repo
"""

import os
import sys

CXX = "TMessagesProj/jni/voip/org_telegram_messenger_voip_Instance.cpp"
JAVA = "TMessagesProj/src/main/java/org/telegram/messenger/voip/CallAudioDevice.java"

CXX_ANCHOR = """            .isConference = (bool) conference,
    };"""
CXX_PATCHED = """            .isConference = (bool) conference,
    };
    // RAW_AUDIO: bhejte waqt koi processing nahi - echo cancellation, noise suppression,
    // AGC (auto gain control) aur highpass filter sab off. Loudness ka kaam tgcalls ka
    // saturator karta hai (encoder se pehle), taaki bass aur high dono bache.
    descriptor.disableOutgoingAudioProcessing = true;
    descriptor.initialEnableNoiseSuppression = false;
    // Clipped signal ke harmonics ko bachane ke liye Opus ko zyada jagah do
    descriptor.outgoingAudioBitrateKbit = 96;"""

JAVA_ANCHOR = "            final boolean effects = !SharedConfig.disableVoiceAudioEffects;"
JAVA_PATCHED = """            // RAW_AUDIO: hardware AEC/NS off. AudioRecord source default (VOICE_COMMUNICATION)
            // hi rakha hai - wahi poora band aur mic gain deta hai, warna awaaz patli/dabi lagti hai.
            final boolean effects = false;"""


def patch(path, anchor, patched, label, marker):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if marker in text:
        print("  [skip] %s: already patched" % label)
        return
    n = text.count(anchor)
    if n != 1:
        sys.exit("  [FAIL] %s: anchor found %d times (expected 1). File haath se edit karo." % (label, n))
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

    print("patching group call audio:")
    patch(cxx, CXX_ANCHOR, CXX_PATCHED, "descriptor: processing off + 96 kbps", "RAW_AUDIO")
    patch(java, JAVA_ANCHOR, JAVA_PATCHED, "hardware AEC/NS off", "final boolean effects = false;")
    print("done.")


if __name__ == "__main__":
    main()
