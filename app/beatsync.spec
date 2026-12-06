# -*- mode: python ; coding: utf-8 -*-

# 打包内容：Python 界面 + Rust 渲染核心（必须随包）+ 三款字体（歌词/角字）
a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=[("../core/target/release/beatsync-core.exe", ".")],
    datas=[("fonts", "fonts"), ("assets/*.ico", "assets"), ("assets/*.png", "assets")],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='beatsync',
    icon='assets/beatsync.ico',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
