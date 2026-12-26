import javax.tools.ToolProvider;
import java.nio.file.*;
import java.net.*;
import java.util.*;

public class RunCoreChecks {
    public static void main(String[] args)throws Exception {
        Path root=Path.of(args[0]).toAbsolutePath(),out=Files.createTempDirectory("cybra-core-java-");
        try {
            var compiler=ToolProvider.getSystemJavaCompiler();
            if(compiler==null)throw new IllegalStateException("Java compiler not present");
            int code=compiler.run(null,System.out,System.err,"-source","17","-target","17","-d",out.toString(),
                root.resolve("app/src/main/java/com/cybra/recorder/RecorderPolicy.java").toString(),
                root.resolve("app/src/main/java/com/cybra/recorder/RecordingCrypto.java").toString(),
                root.resolve("qa/RecorderCoreChecks.java").toString());
            if(code!=0)throw new IllegalStateException("core javac failed");
            try(var loader=new URLClassLoader(new URL[]{out.toUri().toURL()})){
                Class.forName("com.cybra.recorder.RecorderCoreChecks",true,loader).getMethod("main",String[].class).invoke(null,(Object)new String[0]);
            }
        }finally{try(var paths=Files.walk(out)){for(Path p:paths.sorted(Comparator.reverseOrder()).toList())Files.deleteIfExists(p);}}
    }
}

