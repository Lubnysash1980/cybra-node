package com.cybra.recorder;
import java.io.*;
import java.util.Arrays;
import java.security.SecureRandom;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;

public final class RecorderCoreChecks {
    private static int pass;
    private static void ok(boolean condition,String label){if(!condition)throw new AssertionError(label);pass++;System.out.println("PASS "+label);}
    @FunctionalInterface interface Attempt {void run()throws Exception;}
    private static boolean rejects(Attempt f){try{f.run();return false;}catch(Exception e){return true;}}
    private static byte[] seal(byte[] raw,SecretKey key,RecorderPolicy.Mode mode)throws Exception{
        ByteArrayOutputStream b=new ByteArrayOutputStream();RecordingCrypto.seal(new ByteArrayInputStream(raw),raw.length,mode,key,b);return b.toByteArray();
    }
    private static byte[] open(byte[] sealed,SecretKey key)throws Exception{
        ByteArrayOutputStream b=new ByteArrayOutputStream();RecordingCrypto.open(new ByteArrayInputStream(sealed),key,b);return b.toByteArray();
    }
    public static void main(String[] args)throws Exception{
        RecorderPolicy.Mode audio=RecorderPolicy.Mode.AUDIO,video=RecorderPolicy.Mode.FRONT_VIDEO;
        ok(!RecorderPolicy.mayStart(false,true,true,true,true,audio)&&!RecorderPolicy.mayStart(true,false,true,true,true,audio),"foreground + consent required");
        ok(!RecorderPolicy.mayStart(true,true,false,true,true,audio)&&!RecorderPolicy.mayStart(true,true,true,false,true,audio),"mic + visible notifications required");
        ok(RecorderPolicy.mayStart(true,true,true,true,false,audio)&&!RecorderPolicy.mayStart(true,true,true,true,false,video),"camera optional; video camera permission required");
        RecorderPolicy g=new RecorderPolicy();String token=g.issue(audio,100,true,true,true,true,false);
        ok(token!=null&&g.consume(token,audio,101)&&!g.consume(token,audio,102),"single-use gesture");
        ok(g.markRecording()&&g.phase()==RecorderPolicy.Phase.RECORDING&&g.issue(audio,110,true,true,true,true,false)==null,"no simultaneous start");
        ok(g.requestStop()&&!g.markRecording()&&g.phase()==RecorderPolicy.Phase.SEALING&&!g.requestStop(),"stop is irreversible/idempotent until finish");
        g.finish();String expired=g.issue(video,100,true,true,true,true,true);
        ok(!g.consume(expired,video,5100)&&g.phase()==RecorderPolicy.Phase.IDLE,"expired gesture rejected");
        String revoked=g.issue(audio,1,true,true,true,true,false);g.revokePending();ok(!g.consume(revoked,audio,2),"activity pause revokes pending start");
        ok(RecorderPolicy.shouldStop(false,true,true,false,audio,0,0)&&RecorderPolicy.shouldStop(true,false,true,false,audio,0,0)&&RecorderPolicy.shouldStop(true,true,false,false,video,0,0)&&RecorderPolicy.shouldStop(true,true,true,true,audio,0,0),"revocation/silencing HOLD");
        ok(!RecorderPolicy.shouldStop(true,true,false,false,audio,1,1)&&RecorderPolicy.shouldStop(true,true,true,false,video,RecorderPolicy.MAX_DURATION_MS,1)&&RecorderPolicy.shouldStop(true,true,true,false,audio,1,RecorderPolicy.MAX_BYTES),"hard time/file caps");
        ok(RecorderPolicy.DEFAULT_DURATION_MS==900000&&RecorderPolicy.MAX_DURATION_MS==1800000&&RecorderPolicy.MAX_BYTES==2000000000L&&RecorderPolicy.validLimits(900000,128000000),"default 15, optional 30 and decimal 2GB");
        ok(RecorderPolicy.validLimits(1800000,2000000000L)&&!RecorderPolicy.validLimits(1800001,2000000000L)&&!RecorderPolicy.validLimits(900000,2000000001L)&&!RecorderPolicy.validLimits(900000,0),"strict adjustable limits");
        String selected="content://user-selected.provider/document/test";
        String bound=g.issue(audio,100,true,true,true,true,false,900000,2000000000L,selected);
        ok(bound!=null&&!g.consume(bound,audio,200,1800000,2000000000L,selected),"duration change invalidates one-time ON");
        bound=g.issue(audio,300,true,true,true,true,false,900000,2000000000L,selected);
        ok(bound!=null&&!g.consume(bound,audio,301,900000,2000000000L,"content://different/document"),"autosave URI bound to explicit gesture");
        bound=g.issue(audio,400,true,true,true,true,false,900000,2000000000L,selected);
        ok(g.consume(bound,audio,401,900000,2000000000L,selected)&&!RecorderPolicy.validDestination("file:///tmp/output"),"same SAF grant accepted; non-content URI blocked");
        g.finish();
        ok(RecorderPolicy.shouldStop(true,true,true,false,audio,900000,1,900000,2000000000L)&&RecorderPolicy.shouldStop(true,true,true,false,audio,1,2000000000L,900000,2000000000L),"selected duration and 2GB cap stop");
        KeyGenerator gen=KeyGenerator.getInstance("AES");gen.init(256);SecretKey key=gen.generateKey(),wrong=gen.generateKey();
        byte[] raw=new byte[600_123];new SecureRandom().nextBytes(raw);byte[] sealed=seal(raw,key,video);
        ok(Arrays.equals(open(sealed,key),raw),"real AES-GCM authenticated multi-chunk roundtrip");
        ok(!Arrays.equals(sealed,seal(raw,key,video)),"fresh randomized IV/file nonce");
        ok(rejects(()->open(sealed,wrong)),"wrong AES key fails closed");
        byte[] changed=sealed.clone();changed[changed.length/2]^=4;
        ok(rejects(()->open(changed,key)),"ciphertext tamper rejected");
        byte[] header=sealed.clone();header[9]=1;
        ok(rejects(()->open(header,key)),"mode/header AAD tamper rejected");
        ok(rejects(()->open(Arrays.copyOf(sealed,sealed.length-1),key))&&rejects(()->open(Arrays.copyOf(sealed,sealed.length+1),key)),"truncation and trailing bytes rejected");
        // swap equal-sized first two encrypted chunks. Per-sequence AAD prevents reorder.
        final int hdr=34,chunk=12+4+256*1024+16;byte[] ordered=sealed.clone();System.arraycopy(sealed,hdr+chunk,ordered,hdr,chunk);System.arraycopy(sealed,hdr,ordered,hdr+chunk,chunk);
        ok(rejects(()->open(ordered,key)),"chunk reorder rejected");
        ok(rejects(()->RecordingCrypto.seal(new ByteArrayInputStream(raw),0,audio,key,new ByteArrayOutputStream()))
           &&rejects(()->RecordingCrypto.seal(new ByteArrayInputStream(raw),RecordingCrypto.MAX+1,audio,key,new ByteArrayOutputStream()))
           &&rejects(()->RecordingCrypto.seal(new ByteArrayInputStream(raw),raw.length-1,audio,key,new ByteArrayOutputStream())),"bounded source length exact");
        System.out.println("CORE_TESTS_PASS="+pass);
    }
}

