package com.cybra.recorder;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.hardware.camera2.*;
import android.hardware.camera2.params.StreamConfigurationMap;
import android.media.*;
import android.os.*;
import android.net.Uri;
import android.util.Size;
import android.view.Surface;
import java.io.File;
import java.util.*;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Visible FGS; explicit start only, never boot/restart or background launch. */
public final class RecorderService extends Service {
    static final String ACTION_START="com.cybra.recorder.START";
    static final String ACTION_STOP="com.cybra.recorder.STOP";
    static final String CHANNEL="cybra_recording_visible";
    static final int NOTIFICATION_ID=919;
    static final RecorderPolicy GATE=new RecorderPolicy();
    static volatile String status="OFF · запис не активний";
    private final Handler main=new Handler(Looper.getMainLooper());
    private final ExecutorService io=Executors.newSingleThreadExecutor();
    private RecorderPolicy.Mode mode;
    private RecordingStore store; private File raw;
    private MediaRecorder recorder;private CameraDevice camera;private CameraCaptureSession session;
    private PowerManager.WakeLock wake;private boolean started,destroyed,sealing;
    private long startedAt,durationLimit,byteLimit;private Uri autoSave;
    private static final String STOPPED="OFF · запис зупинено";
    private final Runnable watchdog=new Runnable(){@Override public void run(){
        RecorderPolicy.Phase phase=GATE.phase();
        if(phase!=RecorderPolicy.Phase.STARTING&&phase!=RecorderPolicy.Phase.RECORDING)return;
        long elapsed=SystemClock.elapsedRealtime()-startedAt;
        if(phase==RecorderPolicy.Phase.STARTING&&elapsed>=15000){stopCapture("час підготовки вичерпано",false);return;}
        boolean silenced=false;
        if(started&&recorder!=null)try{AudioRecordingConfiguration c=recorder.getActiveRecordingConfiguration();silenced=c!=null?c.isClientSilenced():elapsed>=3000;}
        catch(RuntimeException e){stopCapture("аудіо недоступне",false);return;}
        long bytes=raw!=null?raw.length():0;
        if(RecorderPolicy.shouldStop(has(Manifest.permission.RECORD_AUDIO),notificationsAllowed(RecorderService.this)&&(elapsed<2000||notificationPosted()),
            has(Manifest.permission.CAMERA),silenced,mode,elapsed,bytes,durationLimit,byteLimit)){
            stopCapture("ліміт, дозвіл або видимість сповіщення",true);
        }else main.postDelayed(this,1000);
    }};
    private final AudioManager.AudioRecordingCallback audioCallback=new AudioManager.AudioRecordingCallback(){
        @Override public void onRecordingConfigChanged(List<AudioRecordingConfiguration> configs){
            if(!started||recorder==null)return;
            try{AudioRecordingConfiguration own=recorder.getActiveRecordingConfiguration();
                if(own!=null&&own.isClientSilenced())stopCapture("система приглушила мікрофон",true);}
            catch(RuntimeException e){stopCapture("аудіо недоступне",false);}
        }
    };
    private boolean has(String p){return checkSelfPermission(p)==PackageManager.PERMISSION_GRANTED;}
    static void ensureChannel(Context c){
        NotificationManager n=c.getSystemService(NotificationManager.class);
        if(n==null)return;
        NotificationChannel channel=new NotificationChannel(CHANNEL,"CYBRA · активний запис",NotificationManager.IMPORTANCE_LOW);
        channel.setDescription("Видиме сповіщення з кнопкою Stop під час запису");
        channel.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
        n.createNotificationChannel(channel);
    }
    static boolean notificationsAllowed(Context c){
        NotificationManager n=c.getSystemService(NotificationManager.class);
        NotificationChannel ch=n!=null?n.getNotificationChannel(CHANNEL):null;
        return c.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)==PackageManager.PERMISSION_GRANTED&&
            n!=null&&n.areNotificationsEnabled()&&ch!=null&&ch.getImportance()!=NotificationManager.IMPORTANCE_NONE;
    }
    private boolean notificationPosted(){NotificationManager n=getSystemService(NotificationManager.class);if(n==null)return false;try{for(android.service.notification.StatusBarNotification x:n.getActiveNotifications())if(x.getId()==NOTIFICATION_ID)return true;}catch(RuntimeException ignored){}return false;}
    private Notification notification(String detail){
        Intent open=new Intent(this,RecorderActivity.class);
        PendingIntent show=PendingIntent.getActivity(this,1,open,PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
        Intent stop=new Intent(this,RecorderService.class).setAction(ACTION_STOP);
        PendingIntent end=PendingIntent.getService(this,2,stop,PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this,CHANNEL).setSmallIcon(R.drawable.ic_recorder)
            .setContentTitle("CYBRA Recorder · "+(sealing?"завершення":"запис"))
            .setContentText(detail).setVisibility(Notification.VISIBILITY_PUBLIC)
            .setCategory(Notification.CATEGORY_SERVICE).setOngoing(true).setOnlyAlertOnce(true)
            .setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE)
            .setContentIntent(show).setDeleteIntent(end)
            .addAction(new Notification.Action.Builder(android.R.drawable.ic_media_pause,"STOP",end).build()).build();
    }
    @Override public IBinder onBind(Intent intent){return null;}
    @Override public void onCreate(){super.onCreate();ensureChannel(this);}
    @Override public int onStartCommand(Intent i,int flags,int id){
        if(i==null){stopSelfResult(id);return START_NOT_STICKY;}
        if(ACTION_STOP.equals(i.getAction())){stopCapture("користувач натиснув STOP",true);if(GATE.phase()==RecorderPolicy.Phase.IDLE)stopSelfResult(id);return START_NOT_STICKY;}
        if(!ACTION_START.equals(i.getAction())){if(GATE.phase()==RecorderPolicy.Phase.IDLE)stopSelfResult(id);return START_NOT_STICKY;}
        if(GATE.phase()!=RecorderPolicy.Phase.IDLE)return START_NOT_STICKY;
        RecorderPolicy.Mode requested;
        try{requested=RecorderPolicy.Mode.valueOf(i.getStringExtra("mode"));}catch(Exception e){GATE.revokePending();stopSelfResult(id);return START_NOT_STICKY;}
        long duration=i.getLongExtra("duration",-1),cap=i.getLongExtra("byteCap",-1);String dest=i.getStringExtra("autoSave");
        if(!GATE.consume(i.getStringExtra("token"),requested,SystemClock.elapsedRealtime(),duration,cap,dest)){
            status="BLOCKED · потрібна нова явна команда ON з відкритого CYBRA";stopSelfResult(id);return START_NOT_STICKY;
        }
        mode=requested;durationLimit=duration;byteLimit=cap;autoSave=dest==null?null:Uri.parse(dest);startedAt=SystemClock.elapsedRealtime();
        if(!has(Manifest.permission.RECORD_AUDIO)||!notificationsAllowed(this)||RecordingStore.exportBusy()||
           (autoSave!=null&&(!"content".equals(autoSave.getScheme())||checkUriPermission(autoSave,android.os.Process.myPid(),android.os.Process.myUid(),Intent.FLAG_GRANT_WRITE_URI_PERMISSION)!=PackageManager.PERMISSION_GRANTED))||
           (mode==RecorderPolicy.Mode.FRONT_VIDEO&&!has(Manifest.permission.CAMERA))){
            status="BLOCKED · необхідні дозволи";stopSelfResult(id);return START_NOT_STICKY;
        }
        try{
            int type=ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE;
            if(mode==RecorderPolicy.Mode.FRONT_VIDEO)type|=ServiceInfo.FOREGROUND_SERVICE_TYPE_CAMERA;
            // Android foreground service visible BEFORE opening either sensor.
            startForeground(NOTIFICATION_ID,notification(mode==RecorderPolicy.Mode.AUDIO?"Мікрофон · підготовка":"Фронтальна камера + мікрофон · підготовка"),type);
            if(!notificationsAllowed(this))throw new SecurityException("notification disabled");
            store=new RecordingStore(this);if(!store.hasCapacity(byteLimit,autoSave!=null))throw new java.io.IOException("storage");
            PowerManager pm=getSystemService(PowerManager.class);
            if(pm!=null){wake=pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"CYBRA:VisibleRecording");wake.setReferenceCounted(false);wake.acquire(durationLimit+10*60_000);}
            status="ON · підготовка; вимикайте дисплей лише після статусу «запис активний»";
            raw=store.newRaw();
            main.post(watchdog);
            if(mode==RecorderPolicy.Mode.AUDIO){configure(null);beginRecorder();}
            else beginFrontCamera();
        }catch(Exception e){stopCapture("не вдалося розпочати запис",false);}
        return START_NOT_STICKY;
    }
    private void configure(Size size)throws Exception{
        recorder=new MediaRecorder(this);
        recorder.setAudioSource(MediaRecorder.AudioSource.MIC);
        if(size!=null)recorder.setVideoSource(MediaRecorder.VideoSource.SURFACE);
        recorder.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4);
        recorder.setAudioEncoder(MediaRecorder.AudioEncoder.AAC);
        recorder.setAudioEncodingBitRate(96_000);recorder.setAudioSamplingRate(44_100);
        if(size!=null){recorder.setVideoEncoder(MediaRecorder.VideoEncoder.H264);recorder.setVideoSize(size.getWidth(),size.getHeight());recorder.setVideoFrameRate(30);recorder.setVideoEncodingBitRate(1_500_000);}
        recorder.setOutputFile(raw.getAbsolutePath());
        recorder.setMaxDuration((int)durationLimit);recorder.setMaxFileSize(byteLimit);
        recorder.setOnErrorListener((mr,what,extra)->stopCapture("помилка MediaRecorder",false));
        recorder.setOnInfoListener((mr,what,extra)->{if(what==MediaRecorder.MEDIA_RECORDER_INFO_MAX_DURATION_REACHED||what==MediaRecorder.MEDIA_RECORDER_INFO_MAX_FILESIZE_REACHED)stopCapture("досягнуто ліміт запису",true);});
        recorder.registerAudioRecordingCallback(getMainExecutor(),audioCallback);
        recorder.prepare();
    }
    private void beginRecorder(){
        if(destroyed||GATE.phase()!=RecorderPolicy.Phase.STARTING||recorder==null)return;
        if(!notificationsAllowed(this)||!has(Manifest.permission.RECORD_AUDIO)||
           (mode==RecorderPolicy.Mode.FRONT_VIDEO&&!has(Manifest.permission.CAMERA))){stopCapture("дозвіл відкликано",false);return;}
        try{recorder.start();started=true;
            if(!GATE.markRecording())throw new IllegalStateException("state");
            status=mode==RecorderPolicy.Mode.AUDIO?"ON · запис мікрофона активний":"ON · запис фронтальної камери + мікрофона активний";
            getSystemService(NotificationManager.class).notify(NOTIFICATION_ID,notification(status+" · STOP"));
        }catch(RuntimeException e){stopCapture("MediaRecorder не запустився",false);}
    }
    private void beginFrontCamera()throws Exception{
        CameraManager manager=getSystemService(CameraManager.class);
        if(manager==null)throw new CameraAccessException(CameraAccessException.CAMERA_DISABLED);
        String chosen=null;Size size=null;
        for(String id:manager.getCameraIdList()){
            CameraCharacteristics c=manager.getCameraCharacteristics(id);
            Integer facing=c.get(CameraCharacteristics.LENS_FACING);
            if(facing==null||facing!=CameraCharacteristics.LENS_FACING_FRONT)continue;
            StreamConfigurationMap map=c.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP);
            if(map==null)continue;
            Size[] sizes=map.getOutputSizes(MediaRecorder.class);if(sizes==null)continue;
            for(Size s:sizes){
                if(s.getWidth()<=1280&&s.getHeight()<=720&&s.getWidth()>=320&&s.getHeight()>=240){
                    if(size==null||(long)s.getWidth()*s.getHeight()>(long)size.getWidth()*size.getHeight()){size=s;chosen=id;}
                }
            }
        }
        if(chosen==null||size==null)throw new java.io.IOException("front camera unavailable");
        configure(size);
        manager.openCamera(chosen,new CameraDevice.StateCallback(){
            @Override public void onOpened(CameraDevice d){
                if(destroyed||GATE.phase()!=RecorderPolicy.Phase.STARTING||recorder==null){d.close();return;}
                camera=d;
                try{
                    Surface surface=recorder.getSurface();
                    CaptureRequest.Builder request=d.createCaptureRequest(CameraDevice.TEMPLATE_RECORD);request.addTarget(surface);
                    d.createCaptureSession(Collections.singletonList(surface),new CameraCaptureSession.StateCallback(){
                        @Override public void onConfigured(CameraCaptureSession s){
                            if(destroyed||GATE.phase()!=RecorderPolicy.Phase.STARTING||camera!=d||recorder==null){s.close();return;}
                            session=s;try{s.setRepeatingRequest(request.build(),null,main);beginRecorder();}
                            catch(Exception e){stopCapture("не вдалося налаштувати фронтальну камеру",false);}
                        }
                        @Override public void onConfigureFailed(CameraCaptureSession s){s.close();stopCapture("камера недоступна",false);}
                    },main);
                }catch(Exception e){stopCapture("фронтальна камера недоступна",false);}
            }
            @Override public void onDisconnected(CameraDevice d){d.close();stopCapture("камера відключена ОС",true);}
            @Override public void onError(CameraDevice d,int error){d.close();stopCapture("помилка камери",false);}
        },main);
    }
    private boolean releaseCapture(boolean finish){
        boolean valid=false;main.removeCallbacks(watchdog);
        if(recorder!=null){
            if(started&&finish)try{recorder.stop();valid=true;}catch(RuntimeException e){valid=false;}
            try{recorder.unregisterAudioRecordingCallback(audioCallback);}catch(RuntimeException ignored){}
        }
        started=false;
        if(session!=null){try{session.stopRepeating();}catch(Exception ignored){}session.close();session=null;}
        if(camera!=null){camera.close();camera=null;}
        if(recorder!=null){try{recorder.release();}catch(RuntimeException ignored){}recorder=null;}
        return valid;
    }
    private void stopCapture(String reason,boolean finish){
        if(destroyed||!GATE.requestStop())return;
        boolean valid=releaseCapture(finish);
        File input=raw;raw=null;
        if(!valid||input==null||store==null||input.length()==0||input.length()>byteLimit){
            if(input!=null)input.delete();finishStop(STOPPED+" · "+reason+" · файл не збережено");return;
        }
        sealing=true;status="OFF · сенсори вимкнено, шифрування файла";
        if(notificationsAllowed(this))getSystemService(NotificationManager.class).notify(NOTIFICATION_ID,notification("Сенсори вимкнено · локальне шифрування"));
        final RecordingStore target=store;final RecorderPolicy.Mode capturedMode=mode;final Uri targetUri=autoSave;
        io.execute(()->{String result;
            try{RecordingStore.Info info=target.seal(input,capturedMode);result=STOPPED+" · зашифровано та перечитано";if(targetUri!=null){try{String copied=target.copyEncryptedTo(info,targetUri);result+=copied.equals("COPY_VERIFIED")?" · autosave SHA PASS (копія для цього пристрою, не резервне відновлення)":copied.equals("COPY_UNVERIFIED")?" · autosave без підтвердження читання":" · autosave SHA ERROR; локальний оригінал збережено";}catch(Exception copyError){result+=" · autosave не завершено; локальний оригінал збережено";}}}
            catch(Exception e){result=STOPPED+" · шифрування не вдалося, файл не збережено";}
            finally{input.delete();}
            final String message=result;main.post(()->{if(!destroyed)finishStop(message);});
        });
    }
    private void finishStop(String message){
        sealing=false;if(wake!=null){try{if(wake.isHeld())wake.release();}catch(RuntimeException ignored){}wake=null;}
        status=message;
        stopForeground(STOP_FOREGROUND_REMOVE);stopSelf();
    }
    @Override public void onTaskRemoved(Intent rootIntent){stopCapture("застосунок прибрано з недавніх",true);super.onTaskRemoved(rootIntent);}
    @Override public void onDestroy(){
        destroyed=true;main.removeCallbacks(watchdog);releaseCapture(false);io.shutdownNow();
        if(raw!=null){raw.delete();raw=null;}
        if(wake!=null){try{if(wake.isHeld())wake.release();}catch(RuntimeException ignored){}wake=null;}
        GATE.finish();if(!status.startsWith("OFF")&&!status.startsWith("BLOCKED"))status=STOPPED+" · служба завершена ОС";
        super.onDestroy();
    }
}

