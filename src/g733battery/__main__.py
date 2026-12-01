"""
Punto de entrada.

    pythonw -m g733battery                 -> app de bandeja + widget
    python  -m g733battery estado [--json] -> imprime el estado del headset y sale
"""
from __future__ import annotations

import sys


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] in ("estado", "status"):
        from g733battery.device import g733
        g733.main()
    else:
        from g733battery import app
        app.main()


if __name__ == "__main__":
    main()
