# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=[('build/smart/bin/smartctl.exe', '.')],
    datas=[('packaging/dno-driveinfo.svg', 'packaging'), ('packaging/dno_logo.png', 'packaging'), ('build/smart/bin/drivedb.h', '.'), ('build/smart/doc/COPYING.txt', 'smartmontools'), ('build/smart/doc/AUTHORS.txt', 'smartmontools')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['PyQt5', 'PyQt6', 'tkinter'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='DNO.Disk.Info',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version='packaging/version.txt',
    icon=['packaging/driveinfo.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='DNO.Disk.Info',
)
