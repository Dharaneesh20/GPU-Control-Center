"""CLI / desktop entrypoint for GPU Control Center."""

from __future__ import annotations

import sys

from .ui import GPUControlApplication


def main(argv: list[str] | None = None) -> int:
    app = GPUControlApplication()
    return app.run(argv if argv is not None else sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
