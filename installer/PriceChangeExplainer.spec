# PyInstaller build recipe:  pyinstaller installer/PriceChangeExplainer.spec  (run from the project root)
# Bundles the code, the web page, the prompt and the small sample data. Never the real data or .env.
from pathlib import Path

root = Path(SPECPATH).parent

a = Analysis(
    [str(root / "installer" / "launch.py")],
    pathex=[str(root)],
    datas=[
        (str(root / "src" / "web" / "static"), "src/web/static"),
        (str(root / "prompts"), "prompts"),
        (str(root / "sample_data" / "exports"), "sample_data/exports"),
        (str(root / "sample_data" / "company_files"), "sample_data/company_files"),
    ],
    hiddenimports=["tkinter", "tkinter.filedialog"],
    excludes=["pandas", "numpy", "pytest", "IPython", "matplotlib"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PriceChangeExplainer",
          console=True, icon=None, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="PriceChangeExplainer", upx=False)
