#!/usr/bin/env python3
"""
STAGE 1: group call ki local recording - mic 100% + baaki sab 25%, Saved Messages me.

Chalane ka tarika:  python3 stage1_recorder.py /path/to/telegram-repo
Idempotent hai: dobara chalane se kuch kharab nahi hota.
"""

import os
import sys

JAVA_NEW = "TMessagesProj/src/main/java/org/telegram/messenger/voip/CallLoudRecorder.java"
CHATOBJECT = "TMessagesProj/src/main/java/org/telegram/messenger/ChatObject.java"
AUDIODEV = "TMessagesProj/src/main/java/org/telegram/messenger/voip/CallAudioDevice.java"
JNI = "TMessagesProj/jni/voip/org_telegram_messenger_voip_Instance.cpp"

JAVA_SOURCE = r'''package org.telegram.messenger.voip;

import org.telegram.messenger.AccountInstance;
import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.FileLog;
import org.telegram.messenger.SendMessagesHelper;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.ChatObject;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.MessageObject;
import org.telegram.messenger.FileLoader;
import org.telegram.tgnet.TLRPC;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.RandomAccessFile;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/**
 * RAW_REC (stage 2): group call ki local recording.
 * Mic 100% + baaki participants 25% mix, 48 kHz mono WAV jisme RIFF INFO tags
 * (INAM = title, IART = group name) hote hain - isliye Telegram me audio bubble
 * banti hai, title aur performer ke saath.
 */
public final class CallLoudRecorder {

    private static final int RATE = 48000;
    private static final int FRAME = 480;
    private static final float PLAYBACK_GAIN = 0.80f;
    private static final float DUCK_GAIN = 0.50f;
    private static final float DUCK_THRESHOLD = 1400.0f;
    private static final int ECHO_DELAY = 8640;      // 180 ms @ 48 kHz
    private static final float ECHO_FEEDBACK = 0.42f;
    private static final int ACCUM = FRAME * 40;

    private static volatile CallLoudRecorder instance;
    public static volatile String pendingTitle = "";
    public static volatile String pendingPerformer = "";
    public static volatile long targetUserId = 8981235132L;
    public static volatile int targetSsrc = 0;
    public static volatile ChatObject.Call callRef;
    private static final String PREF_KEY = "loudrec_chat_id";
    private static final String PREF_MODE = "loudrec_duck_mode";
    private static final String PREF_ECHO = "loudrec_echo";
    public static volatile String duckMode = "default";
    public static volatile boolean echoEnabled = false;
    public static volatile long serverRecSince = 0L;
    private static final String DEFAULT_CHAT_ID = "8981235132";
    private static native void setLoudRecording(boolean on);

    public static synchronized void start(int account, long chatId, String title, String performer) {
        stop();
        try {
            CallLoudRecorder r = new CallLoudRecorder(account, title, performer);
            if (r.init()) {
                instance = r;
                loadTarget();
                try {
                    setLoudRecording(true);
                } catch (Throwable ignore) {
                }
            }
        } catch (Throwable e) {
            FileLog.e(e);
        }
    }

    public static synchronized void stop() {
        final CallLoudRecorder r = instance;
        instance = null;
        try {
            setLoudRecording(false);
        } catch (Throwable ignore) {
        }
        if (r != null) {
            r.finish();
        }
    }

    public static boolean isRecording() {
        return instance != null;
    }

    public static void feedMic(byte[] data, int sampleRate, int channels) {
        final CallLoudRecorder r = instance;
        if (r != null) {
            r.pushMic(data, sampleRate, channels);
        }
    }

    public static void feedPlayout(byte[] data, int sampleRate, int channels) {
        final CallLoudRecorder r = instance;
        if (r != null) {
            r.pushPlayout(data, sampleRate, channels);
        }
    }

    public static void feedParticipant(int ssrc, byte[] data, int sampleRate, int channels) {
        final CallLoudRecorder r = instance;
        if (r != null && ssrc != 0 && data != null) {
            r.pushParticipant(ssrc, data, sampleRate, channels);
        }
    }

    public static void setCall(ChatObject.Call call) {
        callRef = call;
        resolveTargetSsrc();
    }

    private static void loadTarget() {
        try {
            final String v = MessagesController.getGlobalMainSettings().getString(PREF_KEY, DEFAULT_CHAT_ID);
            targetUserId = Long.parseLong(v == null || v.trim().length() == 0 ? DEFAULT_CHAT_ID : v.trim());
        } catch (Throwable e) {
            targetUserId = 8981235132L;
        }
        duckMode = getDuckMode();
        echoEnabled = isEchoEnabled();
        resolveTargetSsrc();
    }

    private static void resolveTargetSsrc() {
        try {
            duckMode = getDuckMode();
            echoEnabled = isEchoEnabled();
            final ChatObject.Call c = callRef;
            if (c == null || targetUserId == 0) {
                targetSsrc = 0;
                return;
            }
            final int ssrc = c.findSsrcForUser(targetUserId);
            if (ssrc != 0) {
                targetSsrc = ssrc;
            }
        } catch (Throwable e) {
            FileLog.e(e);
        }
    }

    public static boolean isServerRecordingToDelete(int account, MessageObject mo) {
        try {
            final long since = serverRecSince;
            if (since == 0L) {
                return false;
            }
            final long now = System.currentTimeMillis();
            if (now - since > 30L * 60L * 1000L) {
                serverRecSince = 0L;
                return false;
            }
            if (mo == null || mo.messageOwner == null) {
                return false;
            }
            if (mo.getDialogId() != UserConfig.getInstance(account).getClientUserId()) {
                return false;
            }
            if (!(mo.messageOwner.media instanceof TLRPC.TL_messageMediaDocument)) {
                return false;
            }
            final TLRPC.Document doc = mo.getDocumentFast();
            if (doc == null) {
                return false;
            }
            final String mime = doc.mime_type;
            if (mime == null || !mime.startsWith("audio/")) {
                return false;
            }
            final String name = FileLoader.getDocumentFileName(doc);
            if (name != null && name.toLowerCase().endsWith(".wav")) {
                return false; // apni local recording
            }
            return true;
        } catch (Throwable e) {
            FileLog.e(e);
        }
        return false;
    }

    public static String getDuckMode() {
        try {
            final String v = MessagesController.getGlobalMainSettings().getString(PREF_MODE, "default");
            return v == null ? "default" : v;
        } catch (Throwable e) {
            return "default";
        }
    }

    public static void saveDuckMode(String mode) {
        try {
            final String v = mode == null ? "default" : mode;
            MessagesController.getGlobalMainSettings().edit().putString(PREF_MODE, v).apply();
            duckMode = v;
        } catch (Throwable e) {
            FileLog.e(e);
        }
    }

    public static boolean isEchoEnabled() {
        try {
            return MessagesController.getGlobalMainSettings().getBoolean(PREF_ECHO, false);
        } catch (Throwable e) {
            return false;
        }
    }

    public static void saveEchoEnabled(boolean on) {
        try {
            MessagesController.getGlobalMainSettings().edit().putBoolean(PREF_ECHO, on).apply();
            echoEnabled = on;
        } catch (Throwable e) {
            FileLog.e(e);
        }
    }

    public static long getTargetUserId() {
        try {
            final String v = MessagesController.getGlobalMainSettings().getString(PREF_KEY, DEFAULT_CHAT_ID);
            return Long.parseLong(v == null || v.trim().length() == 0 ? DEFAULT_CHAT_ID : v.trim());
        } catch (Throwable e) {
            return 8981235132L;
        }
    }

    public static void saveTargetUserId(String value) {
        try {
            String v = value == null ? "" : value.trim();
            if (v.length() == 0) {
                v = DEFAULT_CHAT_ID;
            }
            MessagesController.getGlobalMainSettings().edit().putString(PREF_KEY, v).apply();
            loadTarget();
        } catch (Throwable e) {
            FileLog.e(e);
        }
    }

    private final int account;
    private final String title;
    private final String performer;
    private final String path;

    private final short[] micAcc = new short[ACCUM];
    private final short[] pbAcc = new short[ACCUM];
    private int micLen;
    private int pbLen;
    private int micCalls;
    private int statPartFrames;
    private final java.util.HashMap<Integer, Part> parts = new java.util.HashMap<>();

    private int statMicFrames;
    private int statPlayoutCalls;
    private int statPlayoutRate;
    private int statPlayoutChannels;
    private int statPlayoutFrames;
    private float duckGain = 1.0f;
    private float micEnv = 0.0f;
    private float micLevel = 0.0f;
    private float yellowLpf = 0.0f;
    private final float[] echoBuf = new float[ECHO_DELAY];
    private int echoPos;
    private boolean echoActive;
    private int echoHold;

    private RandomAccessFile raf;
    private long dataBytes;
    private int dataSizeOffset;
    private int headerSize;
    private boolean finished;

    private CallLoudRecorder(int account, String title, String performer) {
        this.account = account;
        this.title = (title == null || title.trim().length() == 0)
                ? "Recording " + new SimpleDateFormat("dd.MM.yyyy, HH:mm", Locale.US).format(new Date())
                : title.trim();
        this.performer = performer == null ? "" : performer;
        pendingTitle = this.title;
        pendingPerformer = this.performer;
        File dir = ApplicationLoader.applicationContext.getExternalFilesDir(null);
        if (dir == null) {
            dir = ApplicationLoader.applicationContext.getCacheDir();
        }
        this.path = new File(dir, safeName(this.title) + ".wav").getAbsolutePath();
    }

    private static String safeName(String s) {
        final StringBuilder sb = new StringBuilder();
        for (int i = 0; i < s.length() && sb.length() < 40; i++) {
            final char c = s.charAt(i);
            sb.append("\\/:*?\"<>|".indexOf(c) >= 0 ? '_' : c);
        }
        final String out = sb.toString().trim();
        return out.length() == 0 ? "recording" : out;
    }

    private boolean init() {
        try {
            raf = new RandomAccessFile(path, "rw");
            raf.setLength(0);

            final ByteArrayOutputStream h = new ByteArrayOutputStream();
            ascii(h, "RIFF");
            int32(h, 0); // size baad me patch hota hai
            ascii(h, "WAVE");

            ascii(h, "fmt ");
            int32(h, 16);
            int16(h, 1);            // PCM
            int16(h, 1);            // mono
            int32(h, RATE);
            int32(h, RATE * 2);
            int16(h, 2);
            int16(h, 16);

            final ByteArrayOutputStream info = new ByteArrayOutputStream();
            ascii(info, "INFO");
            infoText(info, "INAM", title);
            infoText(info, "IART", performer);
            final byte[] infoBytes = info.toByteArray();
            ascii(h, "LIST");
            int32(h, infoBytes.length);
            h.write(infoBytes, 0, infoBytes.length);
            if ((infoBytes.length & 1) == 1) {
                h.write(0);
            }

            ascii(h, "data");
            dataSizeOffset = h.size();
            int32(h, 0);

            final byte[] header = h.toByteArray();
            headerSize = header.length;
            raf.write(header);
            dataBytes = 0;
            startTicker();
            return true;
        } catch (Throwable e) {
            FileLog.e(e);
            release();
            return false;
        }
    }

    private synchronized void pushMic(byte[] data, int sampleRate, int channels) {
        if (finished || data == null || sampleRate != RATE || channels <= 0) {
            return;
        }
        statMicFrames += data.length / (2 * channels);
        if ((++micCalls % 100) == 0) {
            resolveTargetSsrc();
        }
        micLen = append(micAcc, micLen, data, channels);
    }

    private synchronized void pushPlayout(byte[] data, int sampleRate, int channels) {
        if (finished || data == null || channels <= 0 || sampleRate <= 0) {
            return;
        }
        statPlayoutCalls++;
        statPlayoutRate = sampleRate;
        statPlayoutChannels = channels;
        if (sampleRate == RATE) {
            pbLen = append(pbAcc, pbLen, data, channels);
            statPlayoutFrames += data.length / (2 * channels);
        } else {
            // 48k ke alawa sample rate aaye to linear resample
            final int frames = data.length / (2 * channels);
            if (frames <= 0) {
                return;
            }
            final short[] mono = new short[frames];
            for (int i = 0; i < frames; i++) {
                int sum = 0;
                for (int c = 0; c < channels; c++) {
                    final int idx = (i * channels + c) * 2;
                    sum += (short) (((data[idx + 1] & 0xff) << 8) | (data[idx] & 0xff));
                }
                mono[i] = (short) (sum / channels);
            }
            final int outFrames = (int) ((long) frames * RATE / sampleRate);
            for (int i = 0; i < outFrames && pbLen < pbAcc.length - 1; i++) {
                final float pos = (float) i * sampleRate / (float) RATE;
                final int idx = (int) pos;
                if (idx >= frames - 1) {
                    break;
                }
                final float frac = pos - idx;
                pbAcc[pbLen++] = (short) (mono[idx] * (1.0f - frac) + mono[idx + 1] * frac);
            }
            statPlayoutFrames += outFrames;
        }
        if (pbLen > ACCUM - FRAME * 4) {
            pbLen = 0;
        }
    }

    private synchronized void pushParticipant(int ssrc, byte[] data, int sampleRate, int channels) {
        if (finished || data == null || channels <= 0 || sampleRate != RATE) {
            return;
        }
        Part p = parts.get(ssrc);
        if (p == null) {
            if (parts.size() >= 24) {
                return;
            }
            p = new Part();
            parts.put(ssrc, p);
        }
        statPartFrames += data.length / (2 * channels);
        p.len = append(p.acc, p.len, data, channels);
        if (p.len > ACCUM - FRAME * 4) {
            p.len = 0;
        }
    }

    private static int append(short[] dst, int len, byte[] src, int channels) {
        int frames = src.length / (2 * channels);
        final int space = dst.length - len;
        if (frames > space) {
            frames = space;
        }
        for (int i = 0; i < frames; i++) {
            int sum = 0;
            for (int c = 0; c < channels; c++) {
                final int idx = (i * channels + c) * 2;
                sum += (short) (((src[idx + 1] & 0xff) << 8) | (src[idx] & 0xff));
            }
            dst[len + i] = (short) (sum / channels);
        }
        return len + frames;
    }

    private void writeFrame() {
        if (finished) {
            return;
        }
        final byte[] pcm = new byte[FRAME * 2];
        final int[] micFrame = new int[FRAME];
        final int[] mix = new int[FRAME];
        final float[] partMix = new float[FRAME];
        float micPeak = 0.0f;
        float micAbs = 0.0f;
        for (int i = 0; i < FRAME; i++) {
            // mic par wahi saturation jo outgoing audio par lagti hai (+32 dB drive)
            final int raw = i < micLen ? micAcc[i] : 0;
            micAbs += raw < 0 ? -raw : raw;
            float m = raw / 32768.0f;
            m = (float) Math.tanh(m * 40.0f);
            final int mic = (int) (m * 32768.0f);
            micFrame[i] = mic;
            final float a = mic < 0 ? -mic : mic;
            if (a > micPeak) {
                micPeak = a;
            }
        }
        micAbs /= FRAME;
        micEnv = micPeak > micEnv ? micPeak : micEnv * 0.92f;
        micLevel = micAbs > micLevel ? micAbs : micLevel * 0.92f;

        // GREEN lever: echo sirf bolne ke baad (gap me) - bolte waqt dry
        if (echoEnabled) {
            echoActive = true;
            if (micPeak > DUCK_THRESHOLD) {
                echoHold = 3;
            } else if (echoHold > 0) {
                echoHold--;
            }
            final boolean dryNow = echoHold > 0;
            for (int i = 0; i < FRAME; i++) {
                final float x = micFrame[i];
                final float y = x + ECHO_FEEDBACK * echoBuf[echoPos];
                echoBuf[echoPos] = y;
                echoPos++;
                if (echoPos >= ECHO_DELAY) {
                    echoPos = 0;
                }
                final float out = dryNow ? x : y;
                int v = (int) out;
                if (v > 32767) {
                    v = 32767;
                } else if (v < -32768) {
                    v = -32768;
                }
                mix[i] = v;
            }
        } else {
            if (echoActive) {
                java.util.Arrays.fill(echoBuf, 0.0f);
                echoPos = 0;
                echoActive = false;
            }
            System.arraycopy(micFrame, 0, mix, 0, FRAME);
        }

        // har participant ka level (peak + average) naapo
        float anchorEnv = micEnv;
        float anchorLevel = micLevel;
        for (java.util.Map.Entry<Integer, Part> e : parts.entrySet()) {
            final Part p = e.getValue();
            float pk = 0.0f;
            float ab = 0.0f;
            final int n = p.len < FRAME ? p.len : FRAME;
            for (int i = 0; i < n; i++) {
                final int sv = p.acc[i];
                final float sa = sv < 0 ? -sv : sv;
                if (sa > pk) {
                    pk = sa;
                }
                ab += sa;
            }
            if (n > 0) {
                ab /= n;
            }
            p.env = pk > p.env ? pk : p.env * 0.92f;
            p.level = ab > p.level ? ab : p.level * 0.92f;
            if (e.getKey() == targetSsrc) {
                if (p.env > anchorEnv) {
                    anchorEnv = p.env;
                }
                if (p.level > anchorLevel) {
                    anchorLevel = p.level;
                }
            }
        }
        final boolean speaking = anchorEnv > DUCK_THRESHOLD;
        final String mode = duckMode;
        final boolean yellow = "yellow".equals(mode);
        final boolean red = "red".equals(mode);

        if (parts.isEmpty()) {
            // fallback: playout mix (agar per participant audio na mile)
            final float target = yellow ? 0.9f : (speaking ? DUCK_GAIN : 1.0f);
            if (target < duckGain) {
                duckGain = red ? Math.max(target, duckGain - 0.001f) : target;
            } else if (duckGain < target) {
                duckGain = Math.min(target, duckGain + 0.04f);
            }
            for (int i = 0; i < FRAME; i++) {
                final int pb = i < pbLen ? pbAcc[i] : 0;
                partMix[i] = pb * duckGain;
            }
        } else {
            // per participant gain: jitna loud utna zyada kam
            for (java.util.Map.Entry<Integer, Part> e : parts.entrySet()) {
                final Part p = e.getValue();
                final boolean isTarget = e.getKey() == targetSsrc;
                float target;
                if (isTarget) {
                    target = 1.0f;
                } else if (yellow) {
                    target = 0.9f; // YELLOW: 90% par, background mode
                } else if (!speaking) {
                    target = 1.0f;
                } else if (p.level > anchorLevel && anchorLevel > 0.0f) {
                    target = 0.5f * anchorLevel / p.level;
                    if (target < 0.05f) {
                        target = 0.05f;
                    }
                } else {
                    target = 0.5f;
                }
                if (target < p.gain) {
                    if (red) {
                        // RED: turant nahi - ~5 s me dheere dheere (500 frames x 0.001)
                        p.gain = Math.max(target, p.gain - 0.001f);
                    } else {
                        p.gain = target;
                    }
                } else if (p.gain < target) {
                    p.gain = Math.min(target, p.gain + 0.04f);
                }
                final int n = p.len < FRAME ? p.len : FRAME;
                for (int i = 0; i < n; i++) {
                    partMix[i] += (float) (p.acc[i] * p.gain);
                }
            }
        }

        if (yellow) {
            // YELLOW: background feel - halka low-pass (door se aati awaz jaisi)
            for (int i = 0; i < FRAME; i++) {
                yellowLpf += 0.08f * (partMix[i] - yellowLpf);
                mix[i] += (int) yellowLpf;
            }
        } else {
            for (int i = 0; i < FRAME; i++) {
                mix[i] += (int) partMix[i];
            }
        }

        for (int i = 0; i < FRAME; i++) {
            int v = mix[i];
            if (v > 32767) {
                v = 32767;
            } else if (v < -32768) {
                v = -32768;
            }
            pcm[i * 2] = (byte) (v & 0xff);
            pcm[i * 2 + 1] = (byte) ((v >> 8) & 0xff);
        }

        if (micLen > FRAME) {
            System.arraycopy(micAcc, FRAME, micAcc, 0, micLen - FRAME);
            micLen -= FRAME;
        } else {
            micLen = 0;
        }
        if (pbLen > FRAME) {
            System.arraycopy(pbAcc, FRAME, pbAcc, 0, pbLen - FRAME);
            pbLen -= FRAME;
        } else {
            pbLen = 0;
        }
        for (java.util.Map.Entry<Integer, Part> e : parts.entrySet()) {
            final Part p = e.getValue();
            if (p.len > FRAME) {
                System.arraycopy(p.acc, FRAME, p.acc, 0, p.len - FRAME);
                p.len -= FRAME;
            } else {
                p.len = 0;
            }
        }
        try {
            raf.write(pcm);
            dataBytes += pcm.length;
        } catch (Throwable e) {
            FileLog.e(e);
            finished = true;
        }
    }

    private static final class Part {
        final short[] acc = new short[ACCUM];
        int len;
        float env;
        float level;
        float gain = 1.0f;
    }

    private void startTicker() {
        final Thread t = new Thread(() -> {
            long next = System.nanoTime();
            try {
                while (!finished) {
                    final long now = System.nanoTime();
                    if (now < next) {
                        final long sleepMs = (next - now) / 1000000L;
                        if (sleepMs > 0) {
                            Thread.sleep(sleepMs);
                        }
                        continue;
                    }
                    synchronized (this) {
                        if (finished) {
                            break;
                        }
                        writeFrame();
                    }
                    next += 10000000L; // 10 ms
                    if (System.nanoTime() - next > 500000000L) {
                        next = System.nanoTime();
                    }
                }
            } catch (Throwable e) {
                FileLog.e(e);
            }
        }, "loudrec-ticker");
        t.setDaemon(true);
        t.start();
    }

    private synchronized void finish() {
        finished = true;
        try {
            if (raf != null) {
                final int dataLen = (int) Math.min(dataBytes, Integer.MAX_VALUE - 1024);
                raf.seek(4);
                int32(raf, headerSize + dataLen - 8);
                raf.seek(dataSizeOffset);
                int32(raf, dataLen);
            }
        } catch (Throwable e) {
            FileLog.e(e);
        }
        release();

        writeStats();
        serverRecSince = System.currentTimeMillis();
        final File f = new File(path);
        if (f.length() < 2000) {
            f.delete();
            return;
        }
        final int acc = account;
        AndroidUtilities.runOnUIThread(() -> {
            try {
                SendMessagesHelper.prepareSendingDocument(
                        AccountInstance.getInstance(acc),
                        f.getAbsolutePath(), f.getAbsolutePath(),
                        null, null, "audio/wav",
                        UserConfig.getInstance(acc).getClientUserId(),
                        null, null, null, null, null, true, 0, null, null, false);
            } catch (Throwable e) {
                FileLog.e(e);
            }
        });
    }

    private void writeStats() {
        try {
            final File dir = ApplicationLoader.applicationContext.getExternalFilesDir(null);
            if (dir == null) {
                return;
            }
            final java.io.FileWriter w = new java.io.FileWriter(new File(dir, "loudrec_stats.txt"), false);
            w.write("mic_frames=" + statMicFrames + "\n");
            w.write("playout_calls=" + statPlayoutCalls + "\n");
            w.write("playout_rate=" + statPlayoutRate + "\n");
            w.write("playout_channels=" + statPlayoutChannels + "\n");
            w.write("playout_frames=" + statPlayoutFrames + "\n");
            w.write("data_bytes=" + dataBytes + "\n");
            w.write("part_frames=" + statPartFrames + "\n");
            w.write("target_user=" + targetUserId + "\n");
            w.write("target_ssrc=" + targetSsrc + "\n");
            w.write("parts=" + parts.size() + "\n");
            w.close();
        } catch (Throwable e) {
            FileLog.e(e);
        }
    }

    private static void ascii(ByteArrayOutputStream out, String s) {
        final byte[] b = s.getBytes(StandardCharsets.UTF_8);
        out.write(b, 0, b.length);
    }

    private static void int32(ByteArrayOutputStream out, int v) {
        out.write(v & 0xff);
        out.write((v >> 8) & 0xff);
        out.write((v >> 16) & 0xff);
        out.write((v >> 24) & 0xff);
    }

    private static void int16(ByteArrayOutputStream out, int v) {
        out.write(v & 0xff);
        out.write((v >> 8) & 0xff);
    }

    private static void int32(RandomAccessFile f, int v) throws Exception {
        f.write(v & 0xff);
        f.write((v >> 8) & 0xff);
        f.write((v >> 16) & 0xff);
        f.write((v >> 24) & 0xff);
    }

    private static void infoText(ByteArrayOutputStream out, String id, String value) {
        final byte[] b = value.getBytes(StandardCharsets.UTF_8);
        ascii(out, id);
        int32(out, b.length + 1);
        out.write(b, 0, b.length);
        out.write(0);
        if (((b.length + 1) & 1) == 1) {
            out.write(0);
        }
    }

    private void release() {
        try {
            if (raf != null) {
                raf.close();
            }
        } catch (Throwable ignore) {
        }
        raf = null;
    }
}
'''

CHAT_IMPORT_ANCHOR = "import org.telegram.messenger.voip.Instance;"
CHAT_IMPORT_PATCHED = "import org.telegram.messenger.voip.CallLoudRecorder;\nimport org.telegram.messenger.voip.Instance;"

CHAT_ANCHOR = """            recording = !recording;
            TLMethod_phone_toggleGroupCallRecord req = new TLMethod_phone_toggleGroupCallRecord();"""
CHAT_PATCHED = """            recording = !recording;
            // RAW_REC: asli recording ke saath local mix recording bhi chalu/band
            if (recording) {
                TLGen_Chat recChat = currentAccount.getMessagesController().getChat(chatId);
                CallLoudRecorder.start(currentAccount.getCurrentAccount(), chatId, title, recChat != null ? recChat.title : "");
                CallLoudRecorder.setCall(this);
            } else {
                CallLoudRecorder.stop();
            }
            TLMethod_phone_toggleGroupCallRecord req = new TLMethod_phone_toggleGroupCallRecord();"""

MIC_ANCHOR = """                .setSamplesReadyCallback(samples -> {
                    final SamplesCallback callback = samplesCallback;
                    if (callback != null) {
                        callback.onSamples(samples.getData(), samples.getSampleRate(), samples.getChannelCount());
                    }
                })"""
MIC_PATCHED = """                .setSamplesReadyCallback(samples -> {
                    final SamplesCallback callback = samplesCallback;
                    if (callback != null) {
                        callback.onSamples(samples.getData(), samples.getSampleRate(), samples.getChannelCount());
                    }
                    // RAW_REC: mic track recording me
                    CallLoudRecorder.feedMic(samples.getData(), samples.getSampleRate(), samples.getChannelCount());
                })"""

SMS2_ANCHOR = """        if (duration != 0) {
            attributeAudio = new TLRPC.TL_documentAttributeAudio();"""
SMS2_PATCHED = """        if (extL.equals("wav")) {
            // RAW_REC: wav ke liye title/performer recorder se (RIFF tags Android nahi padhta)
            title = org.telegram.messenger.voip.CallLoudRecorder.pendingTitle;
            permormer = org.telegram.messenger.voip.CallLoudRecorder.pendingPerformer;
        }
        if (duration != 0) {
            attributeAudio = new TLRPC.TL_documentAttributeAudio();"""

JNI2_ANCHOR = """    initWebRTC(env);

    std::shared_ptr<VideoCaptureInterface> videoCapture;
    if (videoCapturer) {"""
JNI2_PATCHED = """    initWebRTC(env);
    initLoudRecorderClass(env);

    std::shared_ptr<VideoCaptureInterface> videoCapture;
    if (videoCapturer) {"""

JNI3_ANCHOR = "IncomingAudioCapture incomingAudioCapture;"
JNI3_PATCHED = """IncomingAudioCapture incomingAudioCapture;

// RAW_REC: CallLoudRecorder class/methods - audio thread se bhi use hote hain
static std::atomic<bool> loudRecorderOn{false};
static jclass loudRecorderClass = nullptr;
static jmethodID loudRecorderFeedPlayout = nullptr;
static jmethodID loudRecorderFeedParticipant = nullptr;

static void initLoudRecorderClass(JNIEnv *env) {
    if (loudRecorderClass) {
        return;
    }
    jclass local = env->FindClass("org/telegram/messenger/voip/CallLoudRecorder");
    if (local) {
        loudRecorderClass = (jclass) env->NewGlobalRef(local);
        env->DeleteLocalRef(local);
        loudRecorderFeedPlayout = env->GetStaticMethodID(loudRecorderClass, "feedPlayout", "([BII)V");
        loudRecorderFeedParticipant = env->GetStaticMethodID(loudRecorderClass, "feedParticipant", "(I[BII)V");
    }
    if (env->ExceptionCheck()) {
        env->ExceptionClear();
    }
}"""

JNI4_ANCHOR = """void onIncomingAudioFrame(uint32_t ssrc, const AudioFrame &frame) {
    if (!incomingAudioCapture.enabled.load(std::memory_order_relaxed) || frame.audio_samples == nullptr || frame.samples_per_sec == 0 || frame.num_channels == 0) {
        return;
    }"""
JNI4_PATCHED = """void onIncomingAudioFrame(uint32_t ssrc, const AudioFrame &frame) {
    if (frame.audio_samples == nullptr || frame.samples_per_sec == 0 || frame.num_channels == 0) {
        return;
    }
    // RAW_REC: chat id wale participant ka audio (recording me 100% ke liye)
    if (loudRecorderOn.load(std::memory_order_relaxed) && loudRecorderClass && loudRecorderFeedParticipant) {
        tgvoip::jni::DoWithJNI([ssrc, &frame](JNIEnv *env) {
            const jint count = (jint) (frame.num_samples * frame.num_channels);
            jbyteArray arr = env->NewByteArray(count * 2);
            if (arr) {
                env->SetByteArrayRegion(arr, 0, count * 2, reinterpret_cast<const jbyte *>(frame.audio_samples));
                env->CallStaticVoidMethod(loudRecorderClass, loudRecorderFeedParticipant, (jint) ssrc, arr, (jint) frame.samples_per_sec, (jint) frame.num_channels);
                env->DeleteLocalRef(arr);
            }
            if (env->ExceptionCheck()) {
                env->ExceptionClear();
            }
        });
    }
    if (!incomingAudioCapture.enabled.load(std::memory_order_relaxed)) {
        return;
    }"""

JNI5_ANCHOR = "struct InstanceHolder {"
JNI5_PATCHED = """extern "C" JNIEXPORT void JNICALL Java_org_telegram_messenger_voip_CallLoudRecorder_setLoudRecording(JNIEnv *env, jclass clazz, jboolean on) {
    loudRecorderOn = (on == JNI_TRUE);
}

struct InstanceHolder {"""

GCA = "TMessagesProj/src/main/java/org/telegram/ui/GroupCallActivity.java"
GCA_ID_ANCHOR = "    private static final int live_captions_item = 14;"
GCA_ID_PATCHED = "    private static final int live_captions_item = 14;\n    private static final int chat_id_item = 15;"
GCA_MENU_ANCHOR = """        noiseItem = otherItem.addSubItem(noise_item, R.drawable.msg_noise_on, null, getString(R.string.VoipNoiseCancellation), true, false);
        noiseItem.setItemHeight(56);"""
GCA_MENU_PATCHED = """        noiseItem = otherItem.addSubItem(noise_item, R.drawable.msg_noise_on, null, getString(R.string.VoipNoiseCancellation), true, false);
        noiseItem.setItemHeight(56);
        try {
            otherItem.addSubItem(chat_id_item, R.drawable.msg_edit, null, "Chat ID", true, false).setItemHeight(56);
        } catch (Throwable e) {
            FileLog.e(e);
        }"""
GCA_CLICK_ANCHOR = """                } else if (id == noise_item) {
                    SharedConfig.toggleNoiseSupression();"""
GCA_CLICK_PATCHED = """                } else if (id == chat_id_item) {
                    try {
                        final android.content.Context dctx = getContext();
                        final android.widget.LinearLayout ll = new android.widget.LinearLayout(dctx);
                        ll.setOrientation(android.widget.LinearLayout.VERTICAL);
                        final android.widget.EditText et = new android.widget.EditText(dctx);
                        et.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
                        et.setText(String.valueOf(org.telegram.messenger.voip.CallLoudRecorder.getTargetUserId()));
                        ll.addView(et);
                        final android.widget.CheckBox yl = new android.widget.CheckBox(dctx);
                        yl.setText("Yellow: background 90%");
                        yl.setTextColor(0xFFFFC107);
                        final android.widget.CheckBox rl = new android.widget.CheckBox(dctx);
                        rl.setText("Red: dheere dheere 5s duck");
                        rl.setTextColor(0xFFFF5252);
                        final android.widget.CheckBox gl = new android.widget.CheckBox(dctx);
                        gl.setText("Green: halka echo (sirf mera)");
                        gl.setTextColor(0xFF4CAF50);
                        ll.addView(yl);
                        ll.addView(rl);
                        ll.addView(gl);
                        final String curMode = org.telegram.messenger.voip.CallLoudRecorder.getDuckMode();
                        yl.setChecked("yellow".equals(curMode));
                        rl.setChecked("red".equals(curMode));
                        gl.setChecked(org.telegram.messenger.voip.CallLoudRecorder.isEchoEnabled());
                        yl.setOnCheckedChangeListener((btn, checked) -> {
                            if (checked) {
                                rl.setChecked(false);
                            }
                        });
                        rl.setOnCheckedChangeListener((btn, checked) -> {
                            if (checked) {
                                yl.setChecked(false);
                            }
                        });
                        new AlertDialog.Builder(dctx)
                                .setTitle("Chat ID")
                                .setView(ll)
                                .setPositiveButton("Save", (d, w) -> {
                                    try {
                                        org.telegram.messenger.voip.CallLoudRecorder.saveTargetUserId(et.getText().toString());
                                        final String m = yl.isChecked() ? "yellow" : (rl.isChecked() ? "red" : "default");
                                        org.telegram.messenger.voip.CallLoudRecorder.saveDuckMode(m);
                                        org.telegram.messenger.voip.CallLoudRecorder.saveEchoEnabled(gl.isChecked());
                                    } catch (Throwable e) {
                                        FileLog.e(e);
                                    }
                                })
                                .setNegativeButton("Cancel", null)
                                .show();
                    } catch (Throwable e) {
                        FileLog.e(e);
                    }
                } else if (id == noise_item) {
                    SharedConfig.toggleNoiseSupression();"""
CHAT_METHOD_ANCHOR = "        public void toggleRecord(String title, @RecordType int type) {"
CHAT_METHOD_PATCHED = """        public int findSsrcForUser(long uid) {
            try {
                if (uid == 0 || participantsBySources == null) {
                    return 0;
                }
                for (int i = 0; i < participantsBySources.size(); i++) {
                    TLGen_GroupCallParticipant p = participantsBySources.valueAt(i);
                    if (p != null && p.peer != null && MessageObject.getPeerId(p.peer) == uid) {
                        return participantsBySources.keyAt(i);
                    }
                }
            } catch (Throwable e) {
                FileLog.e(e);
            }
            return 0;
        }

        public void toggleRecord(String title, @RecordType int type) {"""

OBS = "TMessagesProj/jni/tgcalls/tgcalls/group/GroupAudioFrameObserver.h"
OBS_ANCHOR = "        if (!_onPlayoutFrame || bytes_per_sample != num_channels * sizeof(int16_t)) {"
OBS_PATCHED = "        if (!_onPlayoutFrame || bytes_per_sample != sizeof(int16_t)) {"

ENGINE = "TMessagesProj/src/main/java/org/telegram/messenger/voip/GroupCallEngine.java"
ENGINE_ANCHOR = """    public static boolean isReference(int account) {
        return !NAME_CUSTOM.equals(getName(account));
    }"""
ENGINE_PATCHED = """    public static boolean isReference(int account) {
        // RAW_REC: custom engine hi use karo - onPlayoutFrame hook sirf usme hai
        return false;
    }"""

SMS = "TMessagesProj/src/main/java/org/telegram/messenger/SendMessagesHelper.java"
SMS_ANCHOR = '} else if (extL.equals("opus") || extL.equals("ogg") || extL.equals("flac")) {'
SMS_PATCHED = '} else if (extL.equals("opus") || extL.equals("ogg") || extL.equals("flac") || extL.equals("wav")) { // RAW_REC: wav bhi audio bubble'

JNI_ANCHOR = """        descriptor.onPlayoutFrame = [broadcastAudio](int16_t *samples, size_t frames, size_t channels, uint32_t sampleRate) {
            broadcastAudio->render(samples, frames, channels, sampleRate);
        };"""
JNI_PATCHED = """        descriptor.onPlayoutFrame = [broadcastAudio](int16_t *samples, size_t frames, size_t channels, uint32_t sampleRate) {
            broadcastAudio->render(samples, frames, channels, sampleRate);
            // RAW_REC: playout (baaki sab participants) recording me
            if (!loudRecorderClass || !loudRecorderFeedPlayout) {
                return;
            }
            tgvoip::jni::DoWithJNI([samples, frames, channels, sampleRate](JNIEnv *env) {
                const jint count = (jint) (frames * channels);
                jbyteArray arr = env->NewByteArray(count * 2);
                if (!arr) {
                    return;
                }
                env->SetByteArrayRegion(arr, 0, count * 2, reinterpret_cast<const jbyte *>(samples));
                env->CallStaticVoidMethod(loudRecorderClass, loudRecorderFeedPlayout, arr, (jint) sampleRate, (jint) channels);
                env->DeleteLocalRef(arr);
                if (env->ExceptionCheck()) {
                    env->ExceptionClear();
                }
            });
        };"""


NC = "TMessagesProj/src/main/java/org/telegram/messenger/NotificationsController.java"
NC_ANCHOR = """        if (messageObjects != null) {
            for (int i = 0; i < messageObjects.size(); ++i) {
                final MessageObject messageObject = messageObjects.get(i);"""
NC_PATCHED = """        if (messageObjects != null) {
            // RAW_REC: server wali recording Saved Messages me aaye to turant delete
            try {
                for (int ri = messageObjects.size() - 1; ri >= 0; ri--) {
                    final MessageObject rmo = messageObjects.get(ri);
                    if (org.telegram.messenger.voip.CallLoudRecorder.isServerRecordingToDelete(currentAccount, rmo)) {
                        final ArrayList<Integer> rIds = new ArrayList<>();
                        rIds.add(rmo.getId());
                        getMessagesController().deleteMessages(rIds, null, null, rmo.getDialogId(), 0, true, 0);
                        messageObjects.remove(ri);
                    }
                }
            } catch (Throwable e) {
                FileLog.e(e);
            }
            for (int i = 0; i < messageObjects.size(); ++i) {
                final MessageObject messageObject = messageObjects.get(i);"""

CHAT_UPD_ANCHOR = """            recording = call.record_start_date != 0;
            currentAccount.getNotificationCenter().postNotificationName(NotificationCenter.groupCallUpdated, chatId, call.id, false);
        }

        public TLGen_InputGroupCall getInputGroupCall() {"""
CHAT_UPD_PATCHED = """            recording = call.record_start_date != 0;
            // RAW_REC: kisi aur admin ne recording band ki to local recording bhi finish
            if (!recording && org.telegram.messenger.voip.CallLoudRecorder.isRecording()) {
                try {
                    org.telegram.messenger.voip.CallLoudRecorder.stop();
                } catch (Throwable e) {
                    FileLog.e(e);
                }
            }
            currentAccount.getNotificationCenter().postNotificationName(NotificationCenter.groupCallUpdated, chatId, call.id, false);
        }

        public TLGen_InputGroupCall getInputGroupCall() {"""

def edit(path, anchor, patched, label, marker):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if marker in text:
        print("  [skip] %s" % label)
        return
    n = text.count(anchor)
    if n != 1:
        sys.exit("  [FAIL] %s: anchor %d baar mila (1 chahiye)" % (label, n))
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.replace(anchor, patched))
    print("  [ok]   %s" % label)


def main():
    repo = sys.argv[1] if len(sys.argv) > 1 else "."
    java = os.path.join(repo, JAVA_NEW)
    if not os.path.isdir(os.path.dirname(java)):
        sys.exit("path galat hai: %s" % java)

    print("stage 1 recording patch:")
    if os.path.isfile(java):
        print("  [skip] CallLoudRecorder.java")
    else:
        with open(java, "w", encoding="utf-8") as f:
            f.write(JAVA_SOURCE)
        print("  [ok]   CallLoudRecorder.java (nayi file)")

    edit(os.path.join(repo, CHATOBJECT), CHAT_IMPORT_ANCHOR, CHAT_IMPORT_PATCHED,
         "ChatObject: import", "voip.CallLoudRecorder;")
    edit(os.path.join(repo, CHATOBJECT), CHAT_ANCHOR, CHAT_PATCHED,
         "ChatObject: toggleRecord hook", "RAW_REC:")
    edit(os.path.join(repo, AUDIODEV), MIC_ANCHOR, MIC_PATCHED,
         "CallAudioDevice: mic feed", "CallLoudRecorder.feedMic")
    edit(os.path.join(repo, JNI), JNI_ANCHOR, JNI_PATCHED,
         "JNI: playout feed", "CallLoudRecorder\"")
    edit(os.path.join(repo, JNI), JNI2_ANCHOR, JNI2_PATCHED,
         "JNI: class cache on java thread", "static jclass loudRecorderClass = nullptr;")
    edit(os.path.join(repo, SMS), SMS_ANCHOR, SMS_PATCHED,
         "SendMessagesHelper: wav ko audio banao", 'extL.equals("wav")')
    edit(os.path.join(repo, SMS), SMS2_ANCHOR, SMS2_PATCHED,
         "SendMessagesHelper: wav title/performer", "pendingTitle")
    edit(os.path.join(repo, OBS), OBS_ANCHOR, OBS_PATCHED,
         "tgcalls observer: stereo playout allow", "bytes_per_sample != sizeof(int16_t)")
    edit(os.path.join(repo, ENGINE), ENGINE_ANCHOR, ENGINE_PATCHED,
         "GroupCallEngine: force custom engine", "RAW_REC: custom engine")
    edit(os.path.join(repo, JNI), JNI3_ANCHOR, JNI3_PATCHED,
         "JNI: loud recorder file-scope statics", "loudRecorderFeedParticipant")
    edit(os.path.join(repo, JNI), JNI4_ANCHOR, JNI4_PATCHED,
         "JNI: onIncomingAudioFrame participant feed", "RAW_REC: chat id wale participant")
    edit(os.path.join(repo, JNI), JNI5_ANCHOR, JNI5_PATCHED,
         "JNI: setLoudRecording native", "setLoudRecording")
    edit(os.path.join(repo, CHATOBJECT), CHAT_METHOD_ANCHOR, CHAT_METHOD_PATCHED,
         "ChatObject: findSsrcForUser", "findSsrcForUser")
    edit(os.path.join(repo, GCA), GCA_ID_ANCHOR, GCA_ID_PATCHED,
         "GroupCallActivity: chat id item const", "chat_id_item")
    edit(os.path.join(repo, GCA), GCA_MENU_ANCHOR, GCA_MENU_PATCHED,
         "GroupCallActivity: chat id menu item", "chat_id_item, R.drawable.msg_edit")
    edit(os.path.join(repo, GCA), GCA_CLICK_ANCHOR, GCA_CLICK_PATCHED,
         "GroupCallActivity: chat id dialog", "chat_id_item)")
    edit(os.path.join(repo, NC), NC_ANCHOR, NC_PATCHED,
         "NotificationsController: server recording auto delete", "isServerRecordingToDelete")
    edit(os.path.join(repo, CHATOBJECT), CHAT_UPD_ANCHOR, CHAT_UPD_PATCHED,
         "ChatObject: dusre admin ne stop kiya to local stop", "RAW_REC: kisi aur admin")
    print("done.")


if __name__ == "__main__":
    main()
