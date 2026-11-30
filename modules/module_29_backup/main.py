"""In-memory ZIP of explicitly selected demo files; no filesystem restore."""
import hashlib
import io
import json
import re
import zipfile

def create_archive(files):
    if not isinstance(files, dict) or not 1 <= len(files) <= 20:
        raise ValueError("invalid file count")
    if any(not isinstance(k, str) or not re.fullmatch(r"demo-[A-Za-z0-9_-]+\.txt", k)
           or not isinstance(v, bytes) or len(v) > 65536 for k,v in files.items()):
        raise ValueError("invalid demo file")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            z.writestr(name, files[name])
    archive = out.getvalue()
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        if z.testzip() is not None or set(z.namelist()) != set(files) or any(z.read(k) != v for k,v in files.items()):
            raise ValueError("archive verification failed")
    return archive

def main():
    archive = create_archive({"demo-example.txt":b"CYBRA demo"})
    print(json.dumps({"bytes":len(archive),"sha256":hashlib.sha256(archive).hexdigest(),"verified":True,"restore":False}))

if __name__ == "__main__":
    main()
