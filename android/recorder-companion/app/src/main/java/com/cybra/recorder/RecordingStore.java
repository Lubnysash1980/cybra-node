package com.cybra.recorder;

import android.content.Context;
import android.content.ContentResolver;
import android.net.Uri;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import java.io.*;
import java.nio.file.Files;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.util.*;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;

/** App-private media temporary files + authenticated Android Keystore storage. */
final class RecordingStore {
    private static final String ALIAS="CYBRA_RECORDER_LOCAL_V1";
    private static final int MAX_RECORDS=20;
    private static final java.util.concurrent.atomic.AtomicBoolean EXPORT_BUSY=new java.util.concurrent.atomic.AtomicBoolean(false);
    static boolean exportBusy(){return EXPORT_BUSY.get();}
    private final Context context;
    private final File cache,records;
    RecordingStore(Context c) throws IOException {
        context=c.getApplicationContext();
        cache=new File(context.getCacheDir(),"cybra-recorder-tmp");
        records=new File(context.getFilesDir(),"cybra-recordings");
        if ((!cache.isDirectory()&&!cache.mkdirs())||(!records.isDirectory()&&!records.mkdirs()))throw new IOException("storage");
    }
    static final class Info {
        final File file; final RecorderPolicy.Mode mode;
        Info(File f){file=f;mode=f.getName().endsWith("-v.cyb")?RecorderPolicy.Mode.FRONT_VIDEO:RecorderPolicy.Mode.AUDIO;}
        String name(){return file.getName();}
        String mime(){return mode==RecorderPolicy.Mode.AUDIO?"audio/mp4":"video/mp4";}
        String exportName(){return name().replace(".cyb",mode==RecorderPolicy.Mode.AUDIO?".m4a":".mp4");}
    }
    private static boolean validName(String n){return n!=null&&n.matches("rec-[0-9]{1,19}-[0-9a-f-]{36}-[av]\\.cyb");}
    List<Info> list(){
        File[] files=records.listFiles(f->validName(f.getName())&&f.isFile());
        if(files==null)return Collections.emptyList();
        Arrays.sort(files,Comparator.comparingLong(File::lastModified).reversed());
        List<Info> out=new ArrayList<>();for(File f:files)out.add(new Info(f));return out;
    }
    boolean hasCapacity(long cap,boolean autoSave){long overhead=64L*1024*1024;return cap>=1_000_000L&&cap<=RecorderPolicy.MAX_BYTES&&!EXPORT_BUSY.get()&&list().size()<MAX_RECORDS&&Math.min(cache.getUsableSpace(),records.getUsableSpace())>cap*(autoSave?3:2)+overhead;}
    File newRaw()throws IOException{return File.createTempFile("active-",".raw",cache);}
    void cleanupAbandoned(){
        if(RecorderService.GATE.phase()!=RecorderPolicy.Phase.IDLE||EXPORT_BUSY.get())return;
        File[] a=cache.listFiles(f->f.getName().matches("(active|export)-[a-zA-Z0-9_-]+\\.raw"));
        if(a!=null)for(File f:a)if(f.isFile())f.delete();
        File[] b=records.listFiles(f->f.getName().matches("seal-[a-zA-Z0-9_-]+\\.part"));
        if(b!=null)for(File f:b)if(f.isFile())f.delete();
    }
    private synchronized SecretKey key(boolean allowCreate)throws Exception{
        KeyStore ks=KeyStore.getInstance("AndroidKeyStore");ks.load(null);
        java.security.Key k=ks.getKey(ALIAS,null);
        if(k instanceof SecretKey)return(SecretKey)k;
        if(!allowCreate||!list().isEmpty())throw new IOException("existing key unavailable");
        KeyGenerator gen=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");
        gen.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256).setRandomizedEncryptionRequired(true).build());
        return gen.generateKey();
    }
    private File exactRecord(String n)throws IOException{
        if(!validName(n))throw new IOException("record name");
        File file=new File(records,n);
        if(!file.isFile()||Files.isSymbolicLink(file.toPath())||!file.getCanonicalFile().getParentFile().equals(records.getCanonicalFile()))
            throw new IOException("record missing");
        return file;
    }
    Info seal(File raw,RecorderPolicy.Mode mode)throws Exception{
        File stage=File.createTempFile("seal-",".part",records);boolean published=false;
        try{
            if(raw.length()<=0||raw.length()>RecorderPolicy.MAX_BYTES||records.getUsableSpace()<=raw.length()+64L*1024*1024||!raw.isFile()||Files.isSymbolicLink(raw.toPath())||!raw.getCanonicalFile().getParentFile().equals(cache.getCanonicalFile())||!hasSealableCapacity())
                throw new IOException("record storage");
            SecretKey k=key(true);long len=raw.length();byte[] expected;
            try(InputStream in=new BufferedInputStream(new FileInputStream(raw));FileOutputStream file=new FileOutputStream(stage);
                BufferedOutputStream out=new BufferedOutputStream(file)){
                expected=RecordingCrypto.seal(in,len,mode,k,out);out.flush();file.getFD().sync();
            }
            RecordingCrypto.Result check;
            try(InputStream in=new BufferedInputStream(new FileInputStream(stage))){
                check=RecordingCrypto.open(in,k,new OutputStream(){@Override public void write(int b){} @Override public void write(byte[] b,int off,int n){}});
            }
            if(check.mode!=mode||check.length!=len||!MessageDigest.isEqual(check.digest,expected))throw new IOException("readback");
            if(!raw.delete())throw new IOException("raw cleanup");
            File target=new File(records,"rec-"+System.currentTimeMillis()+"-"+UUID.randomUUID()+"-"+(mode==RecorderPolicy.Mode.AUDIO?"a":"v")+".cyb");
            Files.move(stage.toPath(),target.toPath());published=true;return new Info(target);
        }finally{if(!published)stage.delete();raw.delete();}
    }
    private boolean hasSealableCapacity(){return list().size()<MAX_RECORDS;}
    void exportTo(String n,Uri uri)throws Exception{
        if(uri==null||!"content".equals(uri.getScheme()))throw new IOException("SAF content URI required");
        if(RecorderService.GATE.phase()!=RecorderPolicy.Phase.IDLE)throw new IOException("recording busy");
        if(!EXPORT_BUSY.compareAndSet(false,true))throw new IOException("export busy");
        File tmp=null;try{
            if(RecorderService.GATE.phase()!=RecorderPolicy.Phase.IDLE)throw new IOException("recording busy");
            SecretKey k=key(false);File source=exactRecord(n);tmp=File.createTempFile("export-",".raw",cache);
            // Fully authenticate a private temporary candidate before opening user destination.
            RecordingCrypto.Result verified;
            try(InputStream in=new BufferedInputStream(new FileInputStream(source));FileOutputStream file=new FileOutputStream(tmp);
                BufferedOutputStream out=new BufferedOutputStream(file)){
                verified=RecordingCrypto.open(in,k,out);out.flush();file.getFD().sync();
            }
            Info info=new Info(source);
            if(verified.mode!=info.mode||verified.length!=tmp.length())throw new IOException("export integrity");
            ContentResolver resolver=context.getContentResolver();
            try(InputStream in=new BufferedInputStream(new FileInputStream(tmp));OutputStream user=resolver.openOutputStream(uri,"w")){
                if(user==null)throw new IOException("destination unavailable");
                byte[] buf=new byte[64*1024];try{int count;while((count=in.read(buf))!=-1){
                    if(Thread.currentThread().isInterrupted())throw new InterruptedIOException();user.write(buf,0,count);
                }user.flush();}finally{Arrays.fill(buf,(byte)0);}
            }
        }finally{if(tmp!=null)tmp.delete();EXPORT_BUSY.set(false);}
    }
    /** User selected CREATE_DOCUMENT URI before ON; ciphertext only, no plaintext auto export. */
    String copyEncryptedTo(Info info,Uri uri)throws Exception{
        if(uri==null||!"content".equals(uri.getScheme()))throw new IOException("SAF URI");
        File source=exactRecord(info.name());long total=source.length();
        if(total<=0||total>RecorderPolicy.MAX_BYTES+2L*1024*1024)throw new IOException("encrypted size bound");
        ContentResolver resolver=context.getContentResolver();MessageDigest expected=MessageDigest.getInstance("SHA-256");
        byte[] buf=new byte[64*1024];long written=0;
        try{
            try(InputStream in=new BufferedInputStream(new FileInputStream(source));OutputStream out=resolver.openOutputStream(uri,"w")){
                if(out==null)throw new IOException("destination unavailable");
                int n;while((n=in.read(buf))!=-1){if(Thread.currentThread().isInterrupted())throw new InterruptedIOException();written+=n;if(written>total)throw new IOException("source changed");expected.update(buf,0,n);out.write(buf,0,n);}out.flush();
            }
            if(written!=total)throw new IOException("source size changed");
            byte[] pin=expected.digest();long read=0;MessageDigest actual=MessageDigest.getInstance("SHA-256");
            try(InputStream in=resolver.openInputStream(uri)){
                if(in==null)return "COPY_UNVERIFIED";
                int n;while((n=in.read(buf))!=-1){if(Thread.currentThread().isInterrupted())throw new InterruptedIOException();read+=n;if(read>total)return "COPY_INTEGRITY_FAILED";actual.update(buf,0,n);}
            }catch(FileNotFoundException|SecurityException e){return "COPY_UNVERIFIED";}
            return read==total&&MessageDigest.isEqual(pin,actual.digest())?"COPY_VERIFIED":"COPY_INTEGRITY_FAILED";
        }finally{Arrays.fill(buf,(byte)0);}
    }
    boolean delete(String n)throws IOException{
        if(RecorderService.GATE.phase()!=RecorderPolicy.Phase.IDLE||EXPORT_BUSY.get())throw new IOException("recording busy");
        return exactRecord(n).delete();
    }
}

