"""Package worlds/sticker_star into dist/sticker_star.apworld (a clean zip archive)."""
import os, zipfile

os.makedirs("dist", exist_ok=True)
out_path = os.path.join("dist", "sticker_star.apworld")
with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk(os.path.join("worlds", "sticker_star")):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for f in sorted(files):
            if f.endswith((".pyc", ".pyo")):
                continue
            full = os.path.join(root, f)
            rel = os.path.relpath(full, "worlds").replace("\\", "/")
            zf.write(full, rel)
print("Packaged:", out_path, os.path.getsize(out_path), "bytes")
