# PyInstaller spec for the voice companion (one-dir build; one-file starts
# slowly and trips antivirus more often).
#
# Build (in a venv with requirements-companion.txt + pyinstaller):
#   1. Pre-download the wake-word models so they get bundled:
#        python -c "import openwakeword.utils; openwakeword.utils.download_models()"
#   2. pyinstaller --noconfirm companion.spec
#
# Ship the dist/JarvisCompanion/ folder plus a filled-in companion.ini next to
# JarvisCompanion.exe.

from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs

# openwakeword's ONNX models live in package data; collect_all grabs them.
oww_datas, oww_binaries, oww_hidden = collect_all("openwakeword")

a = Analysis(
    ["companion/__main__.py"],
    pathex=[],
    binaries=(
        oww_binaries
        + collect_dynamic_libs("onnxruntime")   # capi DLLs
        + collect_dynamic_libs("sounddevice")   # bundled portaudio DLL
    ),
    datas=oww_datas,
    hiddenimports=["comtypes.stream", "pystray._win32"] + oww_hidden,
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="JarvisCompanion",
    console=False,  # tray app - no console window
    upx=False,      # UPX increases antivirus false positives
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    upx=False,
    name="JarvisCompanion",
)
