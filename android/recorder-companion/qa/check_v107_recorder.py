"""Focused source wiring tests only, no physical sensor claims."""
from pathlib import Path
base=Path(__file__).resolve().parents[1]/"app/src/main/java/com/cybra/recorder"
a=(base/"RecorderActivity.java").read_text()
s=(base/"RecorderService.java").read_text()
t={
"manual STOP remains available after Activity recreation": "if(consent.isChecked())consent.setChecked(false);else requestStop()" in a,
"consent uncheck routes to same explicit STOP": "if(!checked)requestStop();setButtons();" in a,
"STOP revokes pending ON and requests private service": "private void requestStop(){\n        RecorderService.GATE.revokePending();" in a and 'setAction(RecorderService.ACTION_STOP)' in a,
"destroyed controller cannot stop later session": "if(destroyed||!GATE.requestStop())return;" in s,
"stale camera callback closes without start": 'if(destroyed||GATE.phase()!=RecorderPolicy.Phase.STARTING||recorder==null){d.close();return;}' in s and 'if(destroyed||GATE.phase()!=RecorderPolicy.Phase.STARTING||camera!=d||recorder==null){s.close();return;}' in s,
"destroyed service cannot begin media": 'if(destroyed||GATE.phase()!=RecorderPolicy.Phase.STARTING||recorder==null)return;' in s,
"denied start diagnostic preserved": '!status.startsWith("OFF")&&!status.startsWith("BLOCKED")' in s,
"SAF copy cannot be mistaken for recoverable backup": all(x in a for x in ["ключа цього пристрою","немає імпорту або відновлення з .cyb","НЕ резервна копія відновлення","експорт MP4/M4A"]) and "не резервне відновлення" in s,
"activity pause revokes pending but does not stop established capture": "GATE.revokePending();super.onPause();" in a and "requestStop()" not in a.split("protected void onPause()",1)[1].split("protected void onDestroy()",1)[0],
"swipe removal stays stop-only": 'onTaskRemoved(Intent rootIntent){stopCapture(' in s and "START_NOT_STICKY" in s,
}
for label,ok in t.items(): print(("PASS " if ok else "FAIL ")+label)
assert all(t.values())
print("V107_RECORDER_SOURCE_PASS="+str(len(t)))
