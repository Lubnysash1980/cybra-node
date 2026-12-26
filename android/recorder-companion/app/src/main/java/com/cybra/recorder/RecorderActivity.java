package com.cybra.recorder;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.*;
import android.provider.DocumentsContract;
import android.view.*;
import android.widget.*;
import java.util.*;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Explicit permission and ON/OFF UI; no implicit start on grant or activity resume. */
public final class RecorderActivity extends Activity {
    private static final int REQUEST_PERMISSIONS=10,CREATE_EXPORT=11,CREATE_AUTOSAVE=12;
    private final Handler main=new Handler(Looper.getMainLooper());
    private final ExecutorService io=Executors.newSingleThreadExecutor();
    private TextView state,notice;
    private CheckBox consent;
    private Button audio,video,stop,refresh,save,share,delete,chooseAutosave,clearAutosave;
    private Spinner duration;private EditText byteCapMb;private TextView autosaveState;
    private Spinner records;
    private RecordingStore store;
    private List<RecordingStore.Info> list=Collections.emptyList();
    private RecordingStore.Info pendingExport;
    private Uri lastExported,autoSaveUri;
    private String lastMime;
    private boolean resumed,exporting,destroyed,choosingAutosave;
    private String lastStatus="";
    private final Runnable tick=new Runnable(){@Override public void run(){
        if(!resumed)return;
        String s=RecorderService.status;
        state.setText(s);
        if(!s.equals(lastStatus)&&RecorderService.GATE.phase()==RecorderPolicy.Phase.IDLE){lastStatus=s;loadList();}
        setButtons();main.postDelayed(this,500);
    }};
    @Override public void onCreate(Bundle savedState){
        super.onCreate(savedState);
        RecorderService.ensureChannel(this);
        ScrollView sc=new ScrollView(this);LinearLayout box=new LinearLayout(this);box.setOrientation(LinearLayout.VERTICAL);box.setPadding(24,24,24,24);sc.addView(box);setContentView(sc);
        text(box,"CYBRA Recorder · приватний Android TEST",24);
        text(box,"Відкриття з Chrome не запускає запис. Оберіть ліміти, згоду й ON. Для повернення до запису відкрийте сповіщення CYBRA.",16);
        text(box,"Телефон має залишатися увімкненим. Після підтвердженого ON можна перемикатися між застосунками, якщо Android дозволяє. ОС або інший застосунок може забрати камеру чи мікрофон; при повному вимкненні телефона запис неможливий.",16);
        text(box,"Під час запису є системні індикатори та постійне сповіщення CYBRA зі STOP. Не записуйте інших людей без належної згоди. Немає прихованого або автоматичного запуску.",16);
        state=text(box,RecorderService.status,18);
        consent=new CheckBox(this);consent.setText("Дозволяю цей запис і підтверджую, що він законний та учасники повідомлені");box.addView(consent);
        text(box,"Тривалість (хв): за замовчуванням 15",16);
        duration=new Spinner(this);ArrayAdapter<String> durations=new ArrayAdapter<>(this,android.R.layout.simple_spinner_item,Arrays.asList("15","30"));durations.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);duration.setAdapter(durations);box.addView(duration);
        text(box,"Ліміт файла, десяткові МБ (1–2000; 2000 = 2 000 000 000 байтів)",16);
        byteCapMb=new EditText(this);byteCapMb.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);byteCapMb.setText("128");byteCapMb.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(4)});box.addView(byteCapMb);
        chooseAutosave=button(box,"Вибрати зашифровану копію .cyb перед ON…");
        clearAutosave=button(box,"Скасувати autosave");
        autosaveState=text(box,"Автокопію не обрано · зберігається зашифрований локальний оригінал.",15);
        video=button(box,"ON · фронтальна камера + мікрофон");
        audio=button(box,"ON · тільки мікрофон");
        stop=button(box,"OFF · STOP");
        notice=text(box,"Ліміти: обрані 15/30 хв або кап файла до 2 GB, 20 зашифрованих записів. Потрібен запас місця; Android Keystore локальний.",15);
        text(box,"Зашифровані записи на цьому пристрої",20);
        records=new Spinner(this);box.addView(records);
        refresh=button(box,"Оновити список");
        save=button(box,"Експорт вибраного через системний вибір файла");
        share=button(box,"Поділитися останнім експортованим файлом…");
        delete=button(box,"Видалити вибраний зашифрований запис…");
        text(box,"Експорт: потрібно власноруч вибрати локальне місце збереження. Якщо вибрати хмарне сховище або інший застосунок для Share, його правила й передавання даних контролюються ним. CYBRA не завантажує файли автоматично. Внутрішні записи та автокопії .cyb можуть бути недоступні після видалення застосунку або втрати ключа. Перед оновленням/видаленням експортуйте потрібні записи явно.",14);
        try{store=new RecordingStore(this);if(!RecordingStore.exportBusy())store.cleanupAbandoned();}catch(Exception e){notice.setText("Локальне сховище недоступне.");}
        audio.setOnClickListener(v->startSelected(RecorderPolicy.Mode.AUDIO));
        video.setOnClickListener(v->startSelected(RecorderPolicy.Mode.FRONT_VIDEO));
        stop.setOnClickListener(v->{if(consent.isChecked())consent.setChecked(false);else requestStop();});
        refresh.setOnClickListener(v->loadList());
        chooseAutosave.setOnClickListener(v->chooseAutosave());clearAutosave.setOnClickListener(v->{autoSaveUri=null;autosaveState.setText("Автокопію не обрано · локальний зашифрований оригінал.");setButtons();});
        save.setOnClickListener(v->export());
        share.setOnClickListener(v->shareLast());
        delete.setOnClickListener(v->deleteSelected());
        consent.setOnCheckedChangeListener((b,checked)->{if(!checked)requestStop();setButtons();});
        loadList();setButtons();
    }
    private TextView text(LinearLayout box,String s,int size){TextView t=new TextView(this);t.setText(s);t.setTextSize(size);t.setPadding(0,12,0,12);box.addView(t);return t;}
    private Button button(LinearLayout box,String label){Button b=new Button(this);b.setText(label);box.addView(b);return b;}
    private void requestStop(){
        RecorderService.GATE.revokePending();
        if(RecorderService.GATE.phase()!=RecorderPolicy.Phase.IDLE){
            try{startService(new Intent(this,RecorderService.class).setAction(RecorderService.ACTION_STOP));}
            catch(RuntimeException e){notice.setText("Не вдалося надіслати STOP. Використайте STOP у сповіщенні або системну зупинку застосунка.");}
        }
    }
    private boolean has(String p){return checkSelfPermission(p)==PackageManager.PERMISSION_GRANTED;}
    private void startSelected(RecorderPolicy.Mode mode){
        if(!resumed||!hasWindowFocus()||!consent.isChecked()||exporting||RecordingStore.exportBusy()||store==null||RecorderService.GATE.phase()!=RecorderPolicy.Phase.IDLE){notice.setText("BLOCKED: відкрий CYBRA та підтвердь згоду.");return;}
        if(mode==RecorderPolicy.Mode.FRONT_VIDEO&&!getPackageManager().hasSystemFeature(PackageManager.FEATURE_CAMERA_FRONT)){notice.setText("Фронтальна камера не виявлена. Виберіть мікрофон.");return;}
        List<String> missing=new ArrayList<>();
        if(!has(Manifest.permission.RECORD_AUDIO))missing.add(Manifest.permission.RECORD_AUDIO);
        if(!has(Manifest.permission.POST_NOTIFICATIONS))missing.add(Manifest.permission.POST_NOTIFICATIONS);
        if(mode==RecorderPolicy.Mode.FRONT_VIDEO&&!has(Manifest.permission.CAMERA))missing.add(Manifest.permission.CAMERA);
        if(!missing.isEmpty()){requestPermissions(missing.toArray(new String[0]),REQUEST_PERMISSIONS);notice.setText("Після системного дозволу натисніть ON ще раз.");return;}
        if(!RecorderService.notificationsAllowed(this)){notice.setText("Увімкніть видиме сповіщення CYBRA в системних налаштуваннях; без нього запис BLOCKED.");return;}
        long minutes=duration.getSelectedItemPosition()==1?30:15,cap;
        try{cap=Math.multiplyExact(Long.parseLong(byteCapMb.getText().toString()),1_000_000L);}catch(Exception e){notice.setText("Вкажіть число МБ 1–2000.");return;}
        long ms=minutes*60_000L;
        if(!RecorderPolicy.validLimits(ms,cap)){notice.setText("Дозволено 15/30 хв та 1–2000 МБ.");return;}
        if(!store.hasCapacity(cap,autoSaveUri!=null)){notice.setText("BLOCKED: недостатній запас місця для raw, encrypted і, за потреби, autosave. Зменшіть кап.");return;}
        String dest=autoSaveUri==null?null:autoSaveUri.toString();
        if(autoSaveUri!=null&&checkUriPermission(autoSaveUri,android.os.Process.myPid(),android.os.Process.myUid(),Intent.FLAG_GRANT_WRITE_URI_PERMISSION)!=PackageManager.PERMISSION_GRANTED){notice.setText("Autosave URI втрачено. Виберіть файл знову або скасуйте autosave.");return;}
        String token=RecorderService.GATE.issue(mode,SystemClock.elapsedRealtime(),resumed&&hasWindowFocus(),consent.isChecked(),
            has(Manifest.permission.RECORD_AUDIO),RecorderService.notificationsAllowed(this),has(Manifest.permission.CAMERA),ms,cap,dest);
        if(token==null){notice.setText("BLOCKED: необхідна нова явна команда ON.");return;}
        try{startForegroundService(new Intent(this,RecorderService.class).setAction(RecorderService.ACTION_START)
                .putExtra("mode",mode.name()).putExtra("token",token).putExtra("duration",ms).putExtra("byteCap",cap).putExtra("autoSave",dest));
            autoSaveUri=null;autosaveState.setText("Автокопія лише для цього запису. Для наступного виберіть новий документ.");
            notice.setText("Підготовка. Дочекайтеся підтвердження ON і видимого сповіщення.");}
        catch(SecurityException|IllegalStateException e){RecorderService.GATE.revokePending();notice.setText("Android заборонив запуск. Залишайте CYBRA відкритим і перевірте дозволи.");}
    }
    @Override public void onRequestPermissionsResult(int request,String[] permissions,int[] grants){
        super.onRequestPermissionsResult(request,permissions,grants);if(request==REQUEST_PERMISSIONS){
            RecorderService.GATE.revokePending();notice.setText("Перевірте дозволи й натисніть ON вручну. Запис сам не запускається.");
        }
    }
    @Override protected void onResume(){super.onResume();resumed=true;loadList();main.post(tick);}
    @Override protected void onPause(){resumed=false;main.removeCallbacks(tick);RecorderService.GATE.revokePending();super.onPause();}
    @Override protected void onDestroy(){destroyed=true;main.removeCallbacks(tick);io.shutdownNow();super.onDestroy();}
    private void setButtons(){
        boolean idle=RecorderService.GATE.phase()==RecorderPolicy.Phase.IDLE&&!exporting&&!RecordingStore.exportBusy()&&pendingExport==null&&!choosingAutosave;
        duration.setEnabled(idle);byteCapMb.setEnabled(idle);chooseAutosave.setEnabled(idle);clearAutosave.setEnabled(idle&&autoSaveUri!=null);
        audio.setEnabled(idle&&consent.isChecked()&&store!=null);
        video.setEnabled(idle&&consent.isChecked()&&store!=null&&getPackageManager().hasSystemFeature(PackageManager.FEATURE_CAMERA_FRONT));
        stop.setEnabled(!idle||RecorderService.GATE.phase()!=RecorderPolicy.Phase.IDLE);
        save.setEnabled(idle&&store!=null&&!list.isEmpty());delete.setEnabled(idle&&store!=null&&!list.isEmpty());
        refresh.setEnabled(idle);share.setEnabled(idle&&lastExported!=null);
    }
    private void loadList(){
        if(store==null)return;list=store.list();List<String> labels=new ArrayList<>();
        for(RecordingStore.Info i:list)labels.add(i.exportName()+" · encrypted");
        ArrayAdapter<String> a=new ArrayAdapter<>(this,android.R.layout.simple_spinner_item,labels);a.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);records.setAdapter(a);
        setButtons();
    }
    private RecordingStore.Info selected(){int i=records.getSelectedItemPosition();return i>=0&&i<list.size()?list.get(i):null;}
    private void chooseAutosave(){
        if(!resumed||!hasWindowFocus()||choosingAutosave||RecorderService.GATE.phase()!=RecorderPolicy.Phase.IDLE)return;
        new AlertDialog.Builder(this).setTitle("Зашифрована автокопія .cyb")
            .setMessage("Виберіть новий файл у локальному сховищі. Після STOP CYBRA самостійно скопіює лише зашифрований фінальний файл у цей документ; локальний оригінал лишиться. Копія .cyb прив’язана до ключа цього пристрою; в цій версії немає імпорту або відновлення з .cyb. Це НЕ резервна копія відновлення. Для відтворення зробіть явний експорт MP4/M4A з локального оригіналу. Хмарний провайдер може синхронізувати файл лише якщо ви його оберете.")
            .setNegativeButton("Скасувати",null).setPositiveButton("Вибрати",(d,w)->{
              choosingAutosave=true;setButtons();
              Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("application/octet-stream").putExtra(Intent.EXTRA_TITLE,"CYBRA-recording-"+System.currentTimeMillis()+".cyb");
              try{startActivityForResult(i,CREATE_AUTOSAVE);}catch(ActivityNotFoundException e){choosingAutosave=false;notice.setText("SAF недоступний.");setButtons();}
            }).show();
    }
    private void export(){
        if(!resumed||!hasWindowFocus()||exporting||pendingExport!=null||RecorderService.GATE.phase()!=RecorderPolicy.Phase.IDLE)return;
        RecordingStore.Info info=selected();if(info==null)return;
        new AlertDialog.Builder(this).setTitle("Експорт розшифрованого файла").setMessage("Виберіть локальне місце через системний вибір. Якщо обрати хмарний провайдер, він може синхронізувати копію. Оригінал залишиться зашифрованим.")
            .setNegativeButton("Скасувати",null).setPositiveButton("Вибрати файл",(d,w)->{
                if(RecorderService.GATE.phase()!=RecorderPolicy.Phase.IDLE)return;
                pendingExport=info;setButtons();
                Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(info.mime()).putExtra(Intent.EXTRA_TITLE,info.exportName());
                try{startActivityForResult(i,CREATE_EXPORT);}catch(ActivityNotFoundException e){pendingExport=null;notice.setText("Системний вибір файла недоступний.");setButtons();}
            }).show();
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request==CREATE_AUTOSAVE){
            choosingAutosave=false;
            Uri uri=data!=null?data.getData():null;
            if(result==RESULT_OK&&uri!=null&&"content".equals(uri.getScheme())){
                autoSaveUri=uri;autosaveState.setText("Обрано .cyb для наступного ON · копія лише для цього пристрою, не резервна копія відновлення. Дані ще не записуються.");
            }else {autoSaveUri=null;autosaveState.setText("Autosave скасовано.");}
            setButtons();return;
        }
        if(request!=CREATE_EXPORT)return;
        RecordingStore.Info info=pendingExport;pendingExport=null;
        Uri uri=data!=null?data.getData():null;
        if(result!=RESULT_OK||info==null||uri==null||!"content".equals(uri.getScheme())){notice.setText("Експорт скасовано.");setButtons();return;}
        if(RecorderService.GATE.phase()!=RecorderPolicy.Phase.IDLE){notice.setText("Запис активний. Експорт не виконувався.");setButtons();return;}
        exporting=true;lastExported=null;lastMime=null;setButtons();notice.setText("Перевіряється цілісність і записується вибрана копія…");
        io.execute(()->{boolean ok;try{store.exportTo(info.name(),uri);ok=true;}catch(Exception e){ok=false;}final boolean saved=ok;
            main.post(()->{if(destroyed)return;exporting=false;
                if(saved){lastExported=uri;lastMime=info.mime();notice.setText("Експорт завершено. Оригінал залишається зашифрованим.");}
                else notice.setText("Експорт не завершився; вибраний файл може бути порожнім або неповним. Оригінал не змінено.");
                setButtons();
            });
        });
    }
    private void shareLast(){
        if(lastExported==null||lastMime==null||!resumed||!hasWindowFocus())return;
        Intent i=new Intent(Intent.ACTION_SEND).setType(lastMime).putExtra(Intent.EXTRA_STREAM,lastExported);
        i.setClipData(ClipData.newRawUri("CYBRA exported recording",lastExported));i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try{startActivity(Intent.createChooser(i,"Поділитися вибраним експортом"));}catch(RuntimeException e){notice.setText("Share недоступний. Відкрийте експорт у системному менеджері файлів.");}
    }
    private void deleteSelected(){
        RecordingStore.Info item=selected();if(item==null||store==null||exporting||RecorderService.GATE.phase()!=RecorderPolicy.Phase.IDLE)return;
        new AlertDialog.Builder(this).setTitle("Видалити цей зашифрований запис?").setMessage(item.exportName()+"\nВидаляється тільки локальна копія CYBRA. Експорту це не стосується.")
            .setNegativeButton("Скасувати",null).setPositiveButton("Видалити",(d,w)->{try{notice.setText(store.delete(item.name())?"Запис видалено.":"Не вдалося видалити.");}catch(Exception e){notice.setText("Видалення заблоковано.");}loadList();}).show();
    }
}

