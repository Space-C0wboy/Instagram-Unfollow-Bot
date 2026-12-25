import runpy
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

SPEC = Path(__file__).parents[1] / "igcleanup.spec"


def test_bundle_leaves_out_files_that_record_build_paths(monkeypatch):
    private = [
        "igcleanup-0.1.0.dist-info\\direct_url.json",
        "playwright\\driver\\package\\.local-browsers\\.links\\0a1b2c",
        "playwright/driver/package/.local-browsers/.links/3d4e5f",
    ]
    wanted = ["igcleanup-0.1.0.dist-info\\METADATA", "igcleanup\\ui\\static\\app.js"]
    hooks = ModuleType("PyInstaller.utils.hooks")
    hooks.collect_all = lambda pkg: ([], [], [])
    monkeypatch.setitem(sys.modules, "PyInstaller.utils.hooks", hooks)
    bundled = []
    # PyInstaller's own hooks add entries during Analysis, so only the result matters.
    analysis = SimpleNamespace(
        datas=[(dest, "src", "DATA") for dest in private + wanted],
        binaries=[],
        pure=[],
        scripts=[],
    )

    runpy.run_path(
        str(SPEC),
        init_globals={
            "Analysis": lambda *args, **kwargs: analysis,
            "PYZ": lambda *args, **kwargs: None,
            "EXE": lambda *args, **kwargs: None,
            "COLLECT": lambda exe, binaries, datas, **kwargs: bundled.extend(datas),
        },
    )

    assert [dest for dest, _, _ in bundled] == wanted
