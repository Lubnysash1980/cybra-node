package com.cybra.recorder;

import java.util.UUID;

/** Shared pure lifecycle gate; no Android calls, no background grants. */
public final class RecorderPolicy {
    public static final long DEFAULT_DURATION_MS = 15L * 60 * 1000;
    public static final long MAX_DURATION_MS = 30L * 60 * 1000;
    public static final long DEFAULT_BYTES = 128_000_000L;
    public static final long MAX_BYTES = 2_000_000_000L;
    public static final long START_TOKEN_MS = 5_000;
    public enum Mode { AUDIO, FRONT_VIDEO }
    public enum Phase { IDLE, STARTING, RECORDING, SEALING }
    private String token;
    private Mode requested;
    private long deadline,requestedDuration,requestedBytes;
    private String requestedDestination;
    private Phase phase = Phase.IDLE;

    public static boolean mayStart(boolean visible, boolean consent, boolean audio,
                                   boolean notification, boolean frontCamera, Mode mode) {
        return mode != null && visible && consent && audio && notification &&
                (mode != Mode.FRONT_VIDEO || frontCamera);
    }
    public synchronized String issue(Mode mode, long now, boolean visible,
            boolean consent, boolean audio, boolean notification, boolean camera) {
        return issue(mode,now,visible,consent,audio,notification,camera,DEFAULT_DURATION_MS,DEFAULT_BYTES,null);
    }
    public static boolean validLimits(long duration,long bytes){return (duration==DEFAULT_DURATION_MS||duration==MAX_DURATION_MS)&&bytes>=1_000_000L&&bytes<=MAX_BYTES;}
    public static boolean validDestination(String destination){return destination==null||(destination.startsWith("content://")&&destination.length()>10&&destination.length()<=4096);}
    public synchronized String issue(Mode mode,long now,boolean visible,boolean consent,boolean audio,boolean notification,boolean camera,long duration,long bytes,String destination){
        if (!validLimits(duration,bytes)||!validDestination(destination)||phase != Phase.IDLE || !mayStart(visible, consent, audio, notification, camera, mode)
            || now < 0 || now > Long.MAX_VALUE - START_TOKEN_MS) return null;
        token = UUID.randomUUID().toString();
        requested = mode;requestedDuration=duration;requestedBytes=bytes;requestedDestination=destination;
        deadline = now + START_TOKEN_MS;
        return token;
    }
    public synchronized void revokePending() { token = null; requested = null; requestedDestination=null; requestedDuration=0;requestedBytes=0;deadline = 0; }
    public synchronized boolean consume(String candidate, Mode mode, long now) {
        return consume(candidate,mode,now,DEFAULT_DURATION_MS,DEFAULT_BYTES,null);
    }
    public synchronized boolean consume(String candidate,Mode mode,long now,long duration,long bytes,String destination){
        boolean ok = validLimits(duration,bytes)&&validDestination(destination)&&requestedDuration==duration&&requestedBytes==bytes&&java.util.Objects.equals(requestedDestination,destination)&&phase == Phase.IDLE && token != null && token.equals(candidate)
            && requested == mode && now >= deadline - START_TOKEN_MS && now < deadline;
        revokePending(); // every attempt consumes the one-time consent
        if (ok) phase = Phase.STARTING;
        return ok;
    }
    public synchronized boolean markRecording() {
        if (phase != Phase.STARTING) return false;
        phase = Phase.RECORDING; return true;
    }
    public synchronized boolean requestStop() {
        revokePending();
        if (phase != Phase.STARTING && phase != Phase.RECORDING) return false;
        phase = Phase.SEALING; return true;
    }
    public synchronized void finish() { revokePending(); phase = Phase.IDLE; }
    public synchronized Phase phase() { return phase; }
    public static boolean shouldStop(boolean microphone, boolean notifications, boolean camera,
                                     boolean clientSilenced, Mode mode, long elapsed, long bytes) {
        return shouldStop(microphone,notifications,camera,clientSilenced,mode,elapsed,bytes,MAX_DURATION_MS,MAX_BYTES);
    }
    public static boolean shouldStop(boolean microphone,boolean notifications,boolean camera,boolean clientSilenced,Mode mode,long elapsed,long bytes,long duration,long cap){
        return !validLimits(duration,cap)||mode == null || !microphone || !notifications || (mode == Mode.FRONT_VIDEO && !camera)
            || clientSilenced || elapsed < 0 || elapsed >= duration || bytes < 0 || bytes >= cap;
    }
}

