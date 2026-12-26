# CYBRA Recorder · native Android QA source

**QA APK built and signed locally (SDK 35); physical device not verified.** Android 13+ (API 33+), compiles against SDK 35 / target 35. Native modes: **microphone audio-only** or **front camera + microphone**. Independent video-only native mode is not implemented. The phone must remain powered on; recording cannot continue while the phone is switched off.

## What the source does

- User opens CYBRA, reads consent, chooses mode, duration and file cap, and explicitly presses ON. Android runtime microphone, camera (video only) and notification permissions must be granted; after the OS permission dialog, user must press ON again. A short-lived single-use token binds the exact user selection before startForegroundService. No boot receiver, process restart, hidden startup, overlay, accessibility/other-app capture, or network/INTERNET permission.
- Visible foreground service starts before sensor access: notification names mode, has a STOP action and delete action, uses the standard Android privacy indicators. It stops if permissions/notification availability are revoked, notification is absent, microphone is silenced by OS, startup times out or bounds are reached. Android can stop the app; no attempt to disable OS restrictions. Swiping CYBRA away requests stop; active system task-manager stop/force stop/reboot may kill it.
- Default 15 minutes; selectable 30 minutes; configurable 1–2000 decimal MB cap (2,000,000,000 bytes). Whichever limit occurs first ends the capture. MediaRecorder also enforces limits. Storage preflight accounts for raw + encrypted copy (+ possible SAF copy), with a 64 MiB margin. At 2 GB with autosave the conservative check needs over about 6.07 GB free; this is **not a filesystem reservation or physical guarantee**. If storage/device/encoder refuses, the app fails closed. Max 20 private recordings; remove selected files explicitly to reclaim space.
- During active capture raw media is in app-private cache. On valid STOP, sensors stop, output is encrypted in bounded 256 KiB AES-256-GCM chunks using local Android Keystore (non-exportable by API; hardware-backed status is NOT attested); verified readback before publication; raw temp removed. App-private plaintext temp may remain after a force stop/power loss, cleaned on next idle startup; no secure flash erasure guarantee. A failed/truncated capture may be discarded instead of pretending it is safe. Android privacy toggles may cause silent or blank data depending on device; no bypass. The microphone-silencing callback is best-effort and not hardware attestation.
- Optional **encrypted autosave**: before pressing ON, explicitly select a NEW document in Android SAF via ACTION_CREATE_DOCUMENT; source binds URI + duration/cap to that one recording, and after STOP streams only the authenticated encrypted .cyb file to that URI. It reports SHA/length readback PASS only if the provider allows matching readback. Otherwise status is unverified/failure, and local encrypted original remains. No automatic plaintext export. No automatic cloud choice or upload; if the owner manually selects a cloud-backed Android document provider, that provider may sync the encrypted copy. URI grant may be revoked if task/device stops; local original remains on save failure. The external encrypted copy is not portable to a different device without its original Keystore key; import of external .cyb is not implemented in this candidate. For a usable media file, use explicit manual export while the original local record is present.
- Manual export: select a sealed record, confirm, choose local destination in SAF. Fully authenticate into private scratch before writing chosen media file, then remove scratch. Explicit Share opens Android chooser for last successfully exported content URI with read-only grant; recipient app/provider controls subsequent sharing. No automatic network upload. External export may be partially written if document provider fails; original is not changed.
- Native source does not guarantee recording after lock/Doze, battery restrictions, hardware camera conflicts, OS stop or process death. Wait for confirmed ON + visible notification before locking the display. The system privacy indicator cannot be hidden by this app.

## Build on Android Studio / trusted local SDK

1. Install Android Studio (with official Android SDK Manager), Android SDK Platform 35 and SDK Build Tools; JDK 17 compatible with AGP 8.7.3. This project pins Android Gradle Plugin 8.7.3, requires Gradle 8.9, uses only Java Android framework APIs (no third-party Android dependencies).
2. Extract the source ZIP. In Android Studio choose **Open** and point to the folder containing settings.gradle. Sync Gradle using a locally installed trusted Gradle 8.9 distribution. Set SDK via Android Studio or local.properties (sdk.dir intended for your computer, do not commit it).
3. With SDK 35 and Gradle 8.9 configured, from project folder:
 
       gradle --version
       gradle :app:assembleDebug

   Expected build output if successful: app/build/outputs/apk/debug/app-debug.apk. This Gradle path was blocked by resolution of AGP 8.7.3 in the cloud. The separate official SDK build below completed; production signing and physical installation remain unverified. Do not install unknown APKs from unofficial links.
4. Source-only checks (JDK with compiler available, Python 3):

       python qa/static_checks.py
       java qa/RunCoreChecks.java .

   The second command compiles and runs only actual pure Java RecorderPolicy + RecordingCrypto tests via ToolProvider. It does NOT compile Android Activity/Service/Keystore/Camera2 code against Android SDK.

## Physical TEST protocol (owner, informed participants only)

- Start in an empty/private room; test denied microphone, denied notification, denied camera (front video must refuse; microphone-only may still work). Verify there is no start on returning from permission dialog until explicit ON.
- Enable notifications and check notification/STOP + OS indicators before microphone-only recording. Select 15 min first and sufficiently small cap. Lock display (phone powered on), wait briefly, then unlock and check active status + actual file/integrity. Press notification STOP, verify mic/camera indicator disappears and local encrypted readback succeeds. Repeat front-camera + microphone with consent; actual front-camera size/orientation/audio quality are device-dependent.
- Start with small cap and verify automatic cap stop. Test 15-min timer, then 30-min if supported. Test 2GB maximum only after free-space check and user approval; no claim that a physical device captured 2GB. Test notification dismissal/permission revocation, camera/mic conflicts, app swipe away, force-stop. No capture while phone is powered off; no restart on reboot.
- Choose local SAF autosave document explicitly before ON; record short sample, stop; check encrypted autosave status and compare SHA-256 of copy vs local verified encrypted file when provider allows. Test cancelled selection, revoked URI, storage full. Confirm local original survives autosave failure. Test manual export only after authentication and explicit share chooser; do not send private recordings during QA.
- Physical hardware, actual Android Keystore, camera, microphone, screen-lock, notification permission, SAF provider, 2GB cap, and UI are unverified until this device test. No independently reviewed CI or release approval.

## Official Android references

- Foreground service camera/microphone types, permissions: https://developer.android.com/develop/background-work/services/fgs/service-types
- Visible activity start and background restrictions: https://developer.android.com/develop/background-work/services/fgs/restrictions-bg-start
- Foreground service launch: https://developer.android.com/develop/background-work/services/fgs/launch
- Android notifications runtime permission: https://developer.android.com/develop/ui/compose/notifications/notification-permission
- MediaRecorder and camera surface: https://developer.android.com/media/platform/mediarecorder and https://developer.android.com/reference/android/hardware/camera2/CameraDevice
- Microphone silencing and privacy: https://developer.android.com/media/platform/sharing-audio-input and https://developer.android.com/training/permissions/explaining-access
- SAF user document choice: https://developer.android.com/training/data-storage/shared/documents-files
- AGP / Gradle compatibility: https://developer.android.com/build/releases/about-agp and https://developer.android.com/build/jdks

No money, no orders, no live posting, no network. 


## V106 Chrome handoff
Visible link cybra-recorder://recorder/open opens RecorderActivity only. It cannot start recording, pass settings, or bypass consent. Use visible ON and STOP notification. Android can interrupt camera/microphone access. Physical retest required.

## V106 native build evidence (2026-12-26)

Owner approved the Android SDK terms. The cloud Gradle plugin repository did not resolve AGP; the framework-only app was compiled using official SDK 35 aapt2, Java compiler, d8, zipalign and apksigner instead. A compile-time local variable shadowing bug in RecorderActivity.onCreate was corrected. Reproduce the unsigned build via `bash qa/build_sdk_unsigned.sh` with SDK 35 and build-tools 35.0.0 installed, JDK with compiler, and zip. Sign with your own securely managed QA key; never publish the key. The QA APK is not a Play Store release or evidence of physical background capture. The exact tested artifact has SHA-256 66833c229c4f456a4523a232cc5cce9ccfe9e6c4f611c3b63e9332127e8cb1a9; signing certificate SHA-256 180620e2f9659c72ce53c0b20e4e4cab30a9c9e51586855074be2eda1c8c0cbe. Physical TEST/RETEST remains pending.
