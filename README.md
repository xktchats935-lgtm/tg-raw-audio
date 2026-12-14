# Telegram raw-audio build (group VC) - GitHub par chalane wala package

Is zip me kya hai:

```
.github/workflows/build-apk.yml     <- GitHub Actions workflow (build yahin hoga)
patch/raw_audio_group_vc.diff       <- raw-audio code changes (Telegram repo)
patch/apply_raw_audio.py            <- uska backup patcher
patch/tgcalls_loudness.diff         <- +32 dB drive + soft saturation (tgcalls submodule)
patch/apply_loudness.py             <- uska backup patcher
README.md                           <- yahi file
```

Kaam kya karta hai: GitHub ka server DrKLO/Telegram clone karta hai, raw-audio patch lagata hai,
tgcalls me gain + limiter lagata hai, aapka apna api_id/api_hash BuildVars me daalta hai,
`afat` debug APK build karta hai aur artifact me daal deta hai. PC ki zaroorat nahi.

Loudness chain: mic -> +32 dB drive -> tanh soft saturation (full scale par) -> Opus -> network.
WebRTC APM ke saare modules explicitly off hain (echo canceller, noise suppression, highpass,
AGC1, AGC2, transient suppression) - kyunki `audioOptions` sirf AGC1/NS/EC control karta hai,
AGC2 aur transient suppression alag modules hain jo loud signal ko wapas neeche khinch sakte the.
Saturation memoryless hai: koi attack/release nahi, isliye pumping ya compressor feel nahi hoti.
Chhota signal ~40x gain paata hai, bada signal full scale par saturate hota hai. Distortion hoti hai -
ye jaan-boojh ke hai, kyunki had se zyada loudness isi tarah milti hai.

**Zaroori**: aapke apne `api_id` / `api_hash` chahiye, warna login par `API_ID_PUBLISHED_FLOOD`
aayega. DrKLO ke source me Telegram ka sample `APP_ID 4` hota hai, jo third-party build ke liye
Telegram block karta hai.

---

## Step 1 - apna api_id / api_hash lo (5 minute)

1. Browser me `https://my.telegram.org` kholo.
2. Apna phone number daalo (jo Telegram par registered hai) -> OTP aayega -> login.
3. **API development tools** par click.
4. Form bharo: App title (`raw audio test`), Short name (`rawaudiotest`), Platform: Android,
   baaki khaali chhod do. **Create application**.
5. `App api_id` (number) aur `App api_hash` (32 digit hex) copy kar lo.

Ek number par ek hi api_id ban sakta hai - agar pehle bana rakha hai to wahi dikhega, use kar lo.

## Step 2 - GitHub repo me secrets daalo

Termux me:

```bash
cd ~/tg-raw-audio
gh secret set TG_API_ID --body "1234567"
gh secret set TG_API_HASH --body "0123456789abcdef0123456789abcdef"
```

Ya browser se: repo -> **Settings** -> **Secrets and variables** -> **Actions** ->
**New repository secret** -> naam `TG_API_ID`, fir `TG_API_HASH`.

Secret public repo me nahi dikhta, aur build log me bhi mask rehta hai. Isliye api_hash ko
workflow file ya code me kabhi mat likho.

## Step 3 - Repo update karo (naya zip extract karke)

```bash
cd ~/tg-raw-audio
unzip -o "/storage/emulated/0/deployment/Aown telegram client/telegram-raw-audio-github.zip"
git add -A
git commit -m "own api_id from secrets"
git push
```

## Step 4 - Build chalao

```bash
gh workflow run build-apk.yml -f abi=arm64-v8a
gh run watch
```

Pehli baar 45-90 minute. Step 6 me dikhega `APP_ID set, APP_HASH length = 32` - matlab credentials
theek lage. Agar `secrets nahi mile` error aaye to Step 2 dobara karo.

## Step 5 - APK download aur install

```bash
gh run download -n telegram-raw-audio-afat-debug -D apk
find apk -name "*.apk"
cp apk/afat/debug/app.apk "/storage/emulated/0/deployment/Aown telegram client/Telegram-raw.apk"
termux-open "/storage/emulated/0/deployment/Aown telegram client/Telegram-raw.apk"
```

Package name `org.telegram.messenger.beta` hai, isliye Play Store wala Telegram delete nahi hoga.

## Step 6 - Test

Earphone laga ke group voice chat join karo (echo aayega, EC off hai), doosre account se suno.
Ab awaaz official Telegram se kaafi tez jaani chahiye, distortion ke saath. Drive badalna ho to
`apply_loudness.py` aur `tgcalls_loudness.diff` dono me `kDrive` ki value badlo:
40.0f = +32 dB (abhi), 100.0f = +40 dB, 10.0f = +20 dB. Fir dobara build.

---

## Zaroori baatein

- **ABI**: zyadatar phones `arm64-v8a`. Purana 32-bit phone `armeabi-v7a`. Pata nahi to `all` (slow).
- **Public repo** par Actions free + unlimited. Private me 2000 min/month.
- **Naya api_id** use karne par Telegram account ko "unofficial client" mark karta hai - personal
  testing ke liye theek hai, spam/flood mat karo warna account ban.
- **APK debug-signed** hai, sirf testing ke liye.
- **Sirf group VC** par asar hai, 1-on-1 call ka code alag hai.
- Build fail ho to `gh run view --log-failed` ka output bhej do.

## Kya patch karta hai (short)

| File | Badlav |
|---|---|
| `jni/voip/org_telegram_messenger_voip_Instance.cpp` | `disableOutgoingAudioProcessing = true` (EC+NS+AGC+highpass off), RNNoise off, Opus 64 kbps |
| `voip/CallAudioDevice.java` | hardware AEC/NS off, AudioRecord source `UNPROCESSED`/`VOICE_RECOGNITION` |
| `tgcalls/group/GroupAudioCapturePostProcessor.cpp` | +32 dB drive + tanh saturation, encoder se pehle |
| `tgcalls/group/GroupInstanceCustomImpl.cpp` | APM ke saare modules (AGC1, AGC2, NS, EC, highpass, transient) explicitly off |
| `BuildVars.java` (workflow se) | aapka apna `APP_ID` / `APP_HASH` |
