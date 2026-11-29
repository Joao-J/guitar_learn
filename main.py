"""Ponto de entrada do jogo Violão Flash."""
import sys

from guitar_learn.ui.app import GuitarLearnApp


def main() -> None:
    app = GuitarLearnApp(start_audio=True)
    # Duplo clique em um .vfchart / .vfskin (ou arrastar sobre o main.py/run.bat) importa o arquivo
    files = [a for a in sys.argv[1:] if a.lower().endswith((".vfchart", ".vfskin"))]
    if files:
        app.import_files(files)
    app.run()


if __name__ == "__main__":
    main()
