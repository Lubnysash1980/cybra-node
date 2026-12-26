package com.cybra.recorder;

import java.io.*;
import java.nio.ByteBuffer;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Arrays;
import javax.crypto.Cipher;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Bounded authenticated chunks. Android supplies a nonexportable Keystore key. */
public final class RecordingCrypto {
    private static final byte[] MAGIC = {'C','Y','B','R','A','R','E','C',1};
    private static final int CHUNK = 256 * 1024;
    private static final int HEADER_BYTES = MAGIC.length + 1 + 8 + 16;
    public static final long MAX = RecorderPolicy.MAX_BYTES;
    private static void check(boolean ok, String msg) throws IOException {
        if (!ok) throw new IOException(msg);
    }
    private static byte modeByte(RecorderPolicy.Mode mode) {
        if (mode == null) throw new IllegalArgumentException("mode");
        return (byte)(mode == RecorderPolicy.Mode.AUDIO ? 1 : 2);
    }
    private static RecorderPolicy.Mode readMode(byte b) throws IOException {
        check(b == 1 || b == 2, "mode");
        return b == 1 ? RecorderPolicy.Mode.AUDIO : RecorderPolicy.Mode.FRONT_VIDEO;
    }
    private static byte[] aad(byte[] header, int seq, int size) {
        return ByteBuffer.allocate(header.length + 8).put(header).putInt(seq).putInt(size).array();
    }
    private static void exactRead(InputStream in, byte[] into, int n) throws IOException {
        int at = 0;
        while (at < n) { int v = in.read(into, at, n-at); if (v < 0) throw new EOFException(); at += v; }
    }
    private static void interrupted() throws IOException {
        if (Thread.currentThread().isInterrupted()) throw new InterruptedIOException();
    }
    public static byte[] seal(InputStream raw, long length, RecorderPolicy.Mode mode,
                              SecretKey key, OutputStream sealed) throws Exception {
        check(length > 0 && length <= MAX, "length");
        byte[] nonce = new byte[16]; new SecureRandom().nextBytes(nonce);
        byte[] header = ByteBuffer.allocate(HEADER_BYTES).put(MAGIC).put(modeByte(mode)).putLong(length).put(nonce).array();
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        DataOutputStream out = new DataOutputStream(sealed); out.write(header);
        byte[] clear = new byte[CHUNK]; long left = length; int seq = 0;
        try {
            while (left > 0) {
                interrupted(); int n = (int)Math.min(CHUNK,left); exactRead(raw,clear,n); digest.update(clear,0,n);
                Cipher c = Cipher.getInstance("AES/GCM/NoPadding"); c.init(Cipher.ENCRYPT_MODE,key); // provider generates random IV
                byte[] iv = c.getIV(); check(iv != null && iv.length == 12, "iv");
                c.updateAAD(aad(header,seq,n)); byte[] encrypted = c.doFinal(clear,0,n);
                check(encrypted.length == n+16, "cipher length");
                out.write(iv); out.writeInt(encrypted.length); out.write(encrypted);
                Arrays.fill(clear,(byte)0); Arrays.fill(encrypted,(byte)0); seq++; left -= n;
            }
            check(raw.read() == -1, "source extended"); out.flush(); return digest.digest();
        } finally { Arrays.fill(clear,(byte)0); }
    }
    public static final class Result {
        public final RecorderPolicy.Mode mode; public final long length; public final byte[] digest;
        Result(RecorderPolicy.Mode m,long n,byte[] d) { mode=m;length=n;digest=d; }
    }
    /** Writes only individually authenticated chunks; caller must keep destination isolated
     * until this method verifies complete length/order/EOF (never directly export to SAF). */
    public static Result open(InputStream sealed, SecretKey key, OutputStream candidate) throws Exception {
        DataInputStream in = new DataInputStream(sealed);
        byte[] header = new byte[HEADER_BYTES]; in.readFully(header);
        ByteBuffer h = ByteBuffer.wrap(header); byte[] magic = new byte[MAGIC.length]; h.get(magic);
        check(Arrays.equals(magic,MAGIC),"magic");
        RecorderPolicy.Mode mode=readMode(h.get()); long length=h.getLong();
        check(length > 0 && length <= MAX,"length");
        MessageDigest digest=MessageDigest.getInstance("SHA-256");
        long left=length; int seq=0;
        while(left>0) {
            interrupted(); int expected=(int)Math.min(CHUNK,left);
            byte[] iv=new byte[12]; in.readFully(iv);
            int n=in.readInt(); check(n==expected+16,"chunk length");
            byte[] cipher=new byte[n]; in.readFully(cipher); byte[] clear=null;
            try {
                Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
                c.init(Cipher.DECRYPT_MODE,key,new GCMParameterSpec(128,iv)); c.updateAAD(aad(header,seq,expected));
                clear=c.doFinal(cipher);check(clear.length==expected,"clear length");
                digest.update(clear);candidate.write(clear);
            } finally {Arrays.fill(cipher,(byte)0);if(clear!=null)Arrays.fill(clear,(byte)0);}
            left-=expected;seq++;
        }
        check(in.read()==-1,"trailing data");candidate.flush();
        return new Result(mode,length,digest.digest());
    }
}
