"""Make one complete, ready-to-open download for Windows, Mac and Linux.

Usage: python tools/make_downloads.py <where to put them>
"""
import os
import shutil
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "Group Photo Namer"
STARTERS = {
    "Windows": f"{NAME}.bat",
    "Mac": f"starters/Mac/{NAME}.command",
    "Linux": f"starters/Linux/{NAME}.sh",
}
APP_FILES = ("app.py", "core.py", "importer.py", "projects.py", "ui.py", "help.txt", "icon.ico")


def fill(folder, system):
    files = os.path.join(folder, "app files")
    models = os.path.join(files, "App", "models")
    os.makedirs(models)
    starter = os.path.join(ROOT, STARTERS[system])
    with open(starter, "rb") as fh:
        text = fh.read().replace(b"\r\n", b"\n")
    with open(os.path.join(folder, os.path.basename(starter)), "wb") as fh:
        fh.write(text.replace(b"\n", b"\r\n") if system == "Windows" else text)
    shutil.copy(os.path.join(ROOT, "starters", system, "Read me first.txt"), folder)
    for name in ("LICENSE", "requirements.txt"):
        shutil.copy(os.path.join(ROOT, name), files)
    for name in APP_FILES:
        shutil.copy(os.path.join(ROOT, "app files", "App", name), os.path.join(files, "App"))
    source = os.path.join(ROOT, "app files", "App", "models")
    for name in sorted(os.listdir(source)):         # .part1 to .part9 are joined back together, in order
        whole = name.rsplit(".part", 1)[0]
        with open(os.path.join(source, name), "rb") as a, open(os.path.join(models, whole), "ab") as b:
            shutil.copyfileobj(a, b)


def pack(folder, path):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for at, _, names in sorted(os.walk(folder)):
            for name in sorted(names):
                full = os.path.join(at, name)
                info = zipfile.ZipInfo.from_file(full, os.path.relpath(full, os.path.dirname(folder)).replace(os.sep, "/"))
                info.create_system = 3                  # so Mac and Linux know which file can be opened
                info.external_attr = (0o100755 if name.endswith((".command", ".sh")) else 0o100644) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                with open(full, "rb") as fh:
                    z.writestr(info, fh.read())


def main():
    out = os.path.abspath(sys.argv[1])
    for system in STARTERS:
        folder = os.path.join(out, system, NAME)
        if os.path.exists(folder):
            sys.exit(f"{folder} is already there. Choose an empty place.")
        fill(folder, system)
        path = os.path.join(out, f"Group-Photo-Namer-{system}.zip")
        pack(folder, path)
        print(f"{system}: {os.path.getsize(path) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
