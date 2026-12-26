from pathlib import Path
import xml.etree.ElementTree as E
r=Path(__file__).resolve().parents[1];a='{http://schemas.android.com/apk/res/android}'
app=E.parse(r/'app/src/main/AndroidManifest.xml').getroot().find('application');activity=app.find('activity');filters=activity.findall('intent-filter');browse=[f for f in filters if any(c.attrib.get(a+'name')=='android.intent.category.BROWSABLE' for c in f.findall('category'))]
assert len(browse)==1
assert browse[0].find('data').attrib=={a+'scheme':'cybra-recorder',a+'host':'recorder',a+'path':'/open'}
assert browse[0].find('action').attrib[a+'name']=='android.intent.action.VIEW'
assert app.find('service').attrib[a+'exported']=='false' and not app.find('service').findall('intent-filter')
s=(r/'app/src/main/java/com/cybra/recorder/RecorderActivity.java').read_text();assert 'getIntent()' not in s and 'onNewIntent' not in s
assert s.count('startForegroundService(')==1 and 'hasWindowFocus()||!consent.isChecked()' in s
assert 'video=button(box,"ON · фронтальна камера + мікрофон");' in s
print('BROWSER_HANDOFF_STATIC_PASS=7')
