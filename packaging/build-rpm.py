"""Build the x86_64 ROSA RPM from pinned LGPL PySide6/Shiboken wheels.
Usage: python packaging/build-rpm.py --wheels build/pyside-6.6.3.1 --output releases/2.1.5/linux
Requires nfpm and pyelftools in the build environment. Never installs the package.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import zipfile

from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parent.parent
VERSION = "2.1.5"
PYSIDE_VERSION = "6.6.3.1"

def sha256(data): return hashlib.sha256(data).hexdigest()

def select_vendor(wheels, destination):
    files = {}
    archives = []
    hashes = {
        "PySide6_Essentials-6.6.3.1-cp38-abi3-manylinux_2_28_x86_64.whl":
            "1f41f357ce2384576581e76c9c3df1c4fa5b38e347f0bcd0cae7c5bce42a917c",
        "shiboken6-6.6.3.1-cp38-abi3-manylinux_2_28_x86_64.whl":
            "b1aeff0d79d84ddbdc9970144c1bbc3a52fcb45618d1b33d17d57f99f1246d45",
    }
    try:
        for name, digest in hashes.items():
            p = wheels / name
            if sha256(p.read_bytes()) != digest:
                raise ValueError(f"Incorrect wheel: {name}")
            z = zipfile.ZipFile(p)
            archives.append(z)
            files.update({n:z for n in z.namelist() if not n.endswith("/")})
        selected_names = ("QtCore.abi3.so","QtGui.abi3.so","QtWidgets.abi3.so","Shiboken.abi3.so",
                          "libqxcb.so","libqoffscreen.so","libqminimal.so","libqsvg.so","libqsvgicon.so",
                          "libqico.so","libqjpeg.so","libqwayland-egl.so","libqwayland-generic.so",
                          "libcomposeplatforminputcontextplugin.so","libibusplatforminputcontextplugin.so")
        plugin_dirs = ("xcbglintegrations","wayland-shell-integration",
                       "wayland-decoration-client","wayland-graphics-integration-client")
        wanted = [n for n in files if n.endswith(selected_names) or
                  ("Qt/plugins/" in n and any("/"+d+"/" in n for d in plugin_dirs))]
        index = {PurePosixPath(n).name:n for n in files}
        selected, external = set(), set()
        while wanted:
            n = wanted.pop()
            if n in selected: continue
            selected.add(n)
            elf = ELFFile(io.BytesIO(files[n].read(n)))
            dynamic = elf.get_section_by_name(".dynamic")
            for tag in dynamic.iter_tags("DT_NEEDED") if dynamic else ():
                dep = tag.needed
                if dep in index: wanted.append(index[dep])
                else: external.add(dep)
        for n in files:
            parts = PurePosixPath(n).parts
            if n.startswith(("PySide6/","shiboken6/")) and n.endswith(".py") and (
                len(parts)==2 or n.startswith("PySide6/support/")):
                selected.add(n)
            if n.endswith((".dist-info/METADATA",".dist-info/LicenseRef-Qt-Commercial.txt")):
                selected.add(n)
        for n in sorted(selected):
            p = destination / Path(*PurePosixPath(n).parts)
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(files[n].read(n))
        return sorted(external)
    finally:
        for z in archives:z.close()

def build(wheels, output, nfpm):
    work = ROOT/"build"/"rpm-2.1.5"
    vendor = work/"vendor"
    work.mkdir(parents=True,exist_ok=True)
    deps = select_vendor(wheels, vendor)
    contents = []
    def add(src,dst,mode=0o644,kind=None):
        d={"src":str(src.resolve()),"dst":dst,"file_info":{"mode":mode,"owner":"root","group":"root"}}
        if kind:d["type"]=kind
        contents.append(d)
    for n in ["app.py","backend.py","drive_info.py","history.py","panels.py","qt.py","ui_strings.py"]:
        add(ROOT/n,"/usr/share/dno-driveinfo/"+n)
    for n in ["dno-driveinfo.svg","dno_logo.png"]:
        add(ROOT/"packaging"/n,"/usr/share/dno-driveinfo/"+n)
    add(ROOT/"packaging/driveinfo-smart-session","/usr/share/dno-driveinfo/driveinfo-smart-session",0o755)
    add(ROOT/"packaging/driveinfo","/usr/bin/driveinfo",0o755)
    add(ROOT/"packaging/dno-driveinfo.desktop","/usr/share/applications/dno-driveinfo.desktop")
    add(ROOT/"packaging/dno-driveinfo.svg","/usr/share/icons/hicolor/scalable/apps/dno-driveinfo.svg")
    add(ROOT/"packaging/driveinfo.1","/usr/share/man/man1/driveinfo.1")
    add(ROOT/"README.md","/usr/share/doc/dno-disk-info/README.md")
    for p in (ROOT/"licenses/2.1.5").glob("*.txt"):
        add(p,"/usr/share/licenses/dno-disk-info/"+p.name,kind="license")
    add(ROOT/"LICENSE.txt","/usr/share/licenses/dno-disk-info/LICENSE.txt",kind="license")
    for p in vendor.rglob("*"):
        if p.is_file():add(p,"/usr/share/dno-driveinfo/vendor/"+p.relative_to(vendor).as_posix(),0o755 if ".so" in p.name else 0o644)
    dependencies=["/bin/sh","/usr/bin/pkexec","python3 >= 3.8","python3 < 3.13","smartmontools","util-linux"]
    dependencies += [s+"()(64bit)" for s in deps]
    if "python3-qt6-widgets" in dependencies:raise ValueError("GPL binding dependency")
    config={"name":"dno-disk-info","arch":"amd64","platform":"linux","version":VERSION,"release":1,
            "section":"System/Kernel and hardware","maintainer":"DNO-iT","vendor":"DNO-iT",
            "homepage":"https://dno-it.ru","description":"DNO.Disk Info graphical SMART viewer for ROSA Linux",
            "license":"Proprietary freeware; unmodified rebuilds permitted; LGPL-3.0; Unicode-DFS-2016",
            "depends":dependencies,"provides":["dno-driveinfo = "+VERSION+"-1"],"replaces":["dno-driveinfo < 1.0.1-2"],
            "contents":contents,"rpm":{"compression":"gzip"}}
    p=work/"nfpm.json";p.write_text(json.dumps(config,indent=2),encoding="utf-8")
    output.mkdir(parents=True,exist_ok=True)
    target=output/"dno-disk-info-2.1.5-1-rosa2021.1.x86_64.rpm"
    subprocess.run([nfpm,"package","--config",str(p),"--packager","rpm","--target",str(target)],check=True)
    print(target)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--wheels",type=Path,default=ROOT/"build/pyside-6.6.3.1")
    p.add_argument("--output",type=Path,default=ROOT/"releases/2.1.5/linux")
    p.add_argument("--nfpm",default=shutil.which("nfpm") or str(Path.home()/"go/bin/nfpm.exe"))
    a=p.parse_args()
    build(a.wheels.resolve(),a.output.resolve(),a.nfpm)
