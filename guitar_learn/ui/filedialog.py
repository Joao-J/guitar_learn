"""Caixas de diálogo nativas de arquivo (via tkinter, que já vem com o Python do Windows/macOS).

Se o tkinter não existir (ou falhar), as funções devolvem None e a interface cai para as pastas
`data/import/` (importar) e `data/export/` (exportar), que sempre funcionam.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Optional, Sequence


def _make_root():
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
    except Exception:
        pass
    return root


def pick_open_file(title: str, patterns: Sequence[str], label: str = "Pacotes do Violão Flash") -> Optional[Path]:
    try:
        from tkinter import filedialog

        root = _make_root()
        try:
            res = filedialog.askopenfilename(
                title=title,
                filetypes=[(label, " ".join(f"*{p}" for p in patterns)), ("Todos", "*.*")],
            )
        finally:
            root.destroy()
        return Path(res) if res else None
    except Exception:
        return None


def pick_save_file(title: str, default_name: str, ext: str, label: str = "Pacote do Violão Flash") -> Optional[Path]:
    try:
        from tkinter import filedialog

        root = _make_root()
        try:
            res = filedialog.asksaveasfilename(
                title=title,
                initialfile=default_name,
                defaultextension=ext,
                filetypes=[(label, f"*{ext}")],
            )
        finally:
            root.destroy()
        return Path(res) if res else None
    except Exception:
        return None


def open_folder(path: Path) -> bool:
    """Abre a pasta no Explorer/Finder/gerenciador de arquivos."""
    try:
        path.mkdir(parents=True, exist_ok=True)
        if sys.platform.startswith("win"):
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
        return True
    except Exception:
        return False


def dialogs_available() -> bool:
    """True se o tkinter existe (e há tela) para abrir os diálogos nativos."""
    try:
        import tkinter  # noqa: F401
    except Exception:
        return False
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        return False
    return True
