# Telegram raw-audio build (group VC) - GitHub par chalane wala package

Is zip me kya hai:

```
.github/workflows/build-apk.yml     <- GitHub Actions workflow (build yahin hoga)
patch/raw_audio_group_vc.diff       <- asli code changes
patch/apply_raw_audio.py            <- backup patcher (diff fail ho to ye chalega)
README.md                           <- yahi file
```

Kaam kya karta hai: GitHub ka server DrKLO/Telegram clone karta hai, `raw_audio_group_vc.diff`
lagata hai, `afat` debug APK build karta hai, aur download ke liye artifact me daal deta hai.
Aapke PC par kuch bhi install karne ki zaroorat nahi - bas phone/laptop ka browser chahiye.

---

## Step 1 - GitHub par naya repo banao

1. github.com par login karo (account nahi hai to bana lo, free hai).
2. Top-right `+` -> **New repository**.
3. Naam do: `tg-raw-audio`
4. **Public** rakho (public repo par Actions bilkul free aur unlimited hai).
5. `Create repository`.

## Step 2 - Zip extract karke files upload karo

1. Is zip ko extract karo. Andar `.github`, `patch`, `README.md` milenge.
2. Repo page par **Add file** -> **Upload files**.
3. Extract kiye hue folder ke **andar** jao, `Ctrl+A` se sab select karo
   (`.github`, `patch`, `README.md`) aur browser me drag-drop kar do.
4. Neeche **Commit changes** dabao.

Dhyan: `.github` folder ka repo ke **root** me hona zaroori hai, kisi subfolder me nahi.
Windows par hidden folder hai - Explorer me `View -> Hidden items` on kar lo.
Agar drag-drop me `.github` nahi ja raha, to manual banao:
**Add file -> Create new file** -> naam me `.github/workflows/build-apk.yml` likho ->
`build-apk.yml` ka content paste karo -> commit.

## Step 3 - Build chalao

1. Repo me **Actions** tab kholo.
2. Left side **Build raw-audio Telegram APK** par click.
3. Right side **Run workflow** -> branch `main` -> ABI `arm64-v8a` -> **Run workflow**.
4. 2-3 minute me list me naya run dikhega, us par click karo.

## Step 4 - Intezaar (pehli baar 45-90 minute)

- **3. Telegram clone** step sabse slow hai (submodules, ~20 GB) - 15-30 min.
- **8. APK build** step - 25-50 min (arm64-only hone se).
- Run fail ho jaaye to us step ka log kholo aur last 30-40 line copy karke bhej do, main fix bata dunga.

## Step 5 - APK download aur install

1. Run complete hone par page ke neeche **Artifacts** section me
   `telegram-raw-audio-afat-debug` milega - us par click, zip download hoga.
2. Zip me `app-afat-debug.apk` hai. Phone par le jao (Drive/WhatsApp/USB).
3. Phone par install karo. "Unknown source" ki permission maange to allow karo.
4. Package name `org.telegram.messenger.beta` hai, isliye Play Store wala Telegram
   **delete nahi hoga** - dono saath chalenge. Alag icon dikhega.

## Step 6 - Test

1. Naye app me apna number daalo, OTP se login karo.
2. Group voice chat join karo, earphone laga ke bolo (echo aayega, EC off hai).
3. Doosre account se suno. Pehle/baad ka farak saaf mehsoos hoga: awaaz tez, flat,
   quiet passage quiet - yahi raw ka matlab hai.

---

## Zaroori baatein

- **ABI kaise chunna**: 2018 ke baad ke zyadatar phones `arm64-v8a` hain. Purana sasta phone
  ho to `armeabi-v7a`. Pata nahi to `all` chuno (build 2-3x slow hoga).
- **Private repo** bhi chalega, par free 2000 minutes/month me sirf 2-3 build aayenge.
  Isliye public rakho.
- **Timeout**: build 350 minute par timeout hai. Us se pehle khatam ho jaata hai, par
  `all` ABI chuna to slow ho sakta hai.
- **Patch fail** ho gaya (upstream code badal gaya) to workflow khud python patcher chala deta hai.
  Wo bhi fail ho to log me `[FAIL]` line dikhegi - wahi bhej do.
- **APK debug-signed hai**: sirf testing ke liye. Play Store par upload nahi hoga.
- **Group VC par hi asar**: 1-on-1 call ka code alag hai, ye patch usko chhoota nahi.

## Kya patch karta hai (short)

| File | Badlav |
|---|---|
| `jni/voip/org_telegram_messenger_voip_Instance.cpp` | `disableOutgoingAudioProcessing = true` (EC+NS+AGC+highpass off), RNNoise off, Opus 64 kbps |
| `voip/CallAudioDevice.java` | hardware AEC/NS off, AudioRecord source `UNPROCESSED`/`VOICE_RECOGNITION` |

Detail: `RAW_AUDIO_group_vc_guide.md` (pehle bheji thi).
