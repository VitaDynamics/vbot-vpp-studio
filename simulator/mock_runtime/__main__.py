"""Allow running `python -m simulator.mock_runtime <app_dir>` cleanly without runpy warnings."""
from .runner import main

if __name__ == "__main__":
    raise SystemExit(main())
