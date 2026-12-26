#!/usr/bin/env python3
"""Source-only safety checks. Not Android compilation, installation, or sensor proof."""
import pathlib,re,xml.etree.ElementTree as E
R=pathlib.Path(__file__).resolve().parents[1]
A="{http://schemas.android.com/apk/res/android}"
m=E.parse(R/"app/src/main/AndroidManifest.xml").getroot()
app=m.find("application");service=app.find("service")
perms={p.attrib[A+"name"] for p in m.findall("uses-permission")}
base=R/"app/src/main/java/com/cybra/recorder"
svc=(base/"RecorderService.java").read_text()
act=(base/"RecorderActivity.java").read_text()
store=(base/"RecordingStore.java").read_text()
policy=(base/"RecorderPolicy.java").read_text()
all_src="\n".join(p.read_text() for p in base.glob("*.java"))
checks={
 "only exact minimal sensor/FGS/notification/wake permissions":perms=={"android.permission.RECORD_AUDIO","android.permission.CAMERA","android.permission.POST_NOTIFICATIONS","android.permission.FOREGROUND_SERVICE","android.permission.FOREGROUND_SERVICE_MICROPHONE","android.permission.FOREGROUND_SERVICE_CAMERA","android.permission.WAKE_LOCK"},
 "private foreground service camera+microphone types":service.attrib[A+"exported"]=="false" and service.attrib[A+"foregroundServiceType"]=="microphone|camera",
 "no boot receivers or autostart":not app.findall("receiver") and "BOOT_COMPLETED" not in all_src and "START_STICKY;" not in all_src and "START_NOT_STICKY" in svc,
 "explicit user gesture and activity visibility":all(v in act for v in ["setOnClickListener","hasWindowFocus()","consent.isChecked()","GATE.issue","startForegroundService"]) and "startSelected(" not in act.split("onRequestPermissionsResult",1)[1].split("onResume",1)[0],
 "visible foreground notification Stop":all(v in svc for v in ['setOngoing(true)','setDeleteIntent(end)','"STOP",end','FOREGROUND_SERVICE_IMMEDIATE','notificationsAllowed(this)','startForeground(NOTIFICATION_ID']),
 "FGS before sensor capture":svc.index("startForeground(NOTIFICATION_ID")<svc.index("configure(null);beginRecorder()") and svc.index("startForeground(NOTIFICATION_ID")<svc.index("else beginFrontCamera()"),
 "mic-only + front camera optional":'LENS_FACING_FRONT' in svc and 'if(size!=null)recorder.setVideoSource' in svc and 'Mode.AUDIO' in svc and any(x.attrib.get(A+"required")=="false" and x.attrib.get(A+"name")=="android.hardware.camera.front" for x in m.findall("uses-feature")),
 "hard stop and wake lock cleanup":all(v in svc for v in ["START_NOT_STICKY","stopForeground(STOP_FOREGROUND_REMOVE)","wake.release()","setMaxDuration","setMaxFileSize","isClientSilenced()","stopCapture","getActiveNotifications()"]),
 "no overlay/accessibility/screen capture/network API":not any(x in all_src for x in ["HttpURLConnection", "Socket(", "WebView", "MediaProjection", "AccessibilityService", "TYPE_APPLICATION_OVERLAY", "setTurnScreenOn", "setShowWhenLocked", "requestIgnoreBatteryOptimizations"]),
 "app-local encrypted final storage":all(v in store for v in ['AndroidKeyStore','setRandomizedEncryptionRequired(true)','getCacheDir()','getFilesDir()','RecordingCrypto.seal','RecordingCrypto.open','readback','raw.delete()']),
 "SAF export only and explicit share":all(v in act for v in ['ACTION_CREATE_DOCUMENT','onActivityResult','ACTION_SEND','Intent.createChooser','FLAG_GRANT_READ_URI_PERMISSION']) and '"content".equals(uri.getScheme())' in store and "openOutputStream(uri" in store,
 "explicit duration/cap controls and bound gesture":all(v in act for v in ["15","30","2000","byteCap","duration","autoSave"]) and "DEFAULT_DURATION_MS = 15L" in policy and "2_000_000_000L" in policy and "requestedDestination" in policy and "durationLimit" in svc and "byteLimit" in svc,
 "preselected encrypted-only autosave never implicit plaintext share":all(v in act for v in ["CREATE_AUTOSAVE","ACTION_CREATE_DOCUMENT","autoSaveUri=null"]) and "target.copyEncryptedTo(info,targetUri)" in svc and "SHA PASS" in svc and "cap*(autoSave?3:2)" in store and "copyEncryptedTo" in store and "COPY_VERIFIED" in store,
 "no backup or cleartext transport requested":app.attrib[A+"allowBackup"]=="false" and app.attrib[A+"usesCleartextTraffic"]=="false",
}
for name,ok in checks.items():
 print(("PASS " if ok else "FAIL ")+name)
if not all(checks.values()):raise SystemExit(1)
print("STATIC_SOURCE_CHECKS_PASS="+str(len(checks)))

