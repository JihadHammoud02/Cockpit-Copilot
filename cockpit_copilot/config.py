import os
from pathlib import Path

# Path to the SQLite database file.
# Override with the COCKPIT_DB environment variable.
DB_PATH: Path = Path(
    os.environ.get("COCKPIT_DB", str(Path.home() / ".cockpit" / "cockpit.sqlite"))
)

# Sessions with no activity for longer than this are marked STALE in the UI.
STALENESS_THRESHOLD_SECONDS: int = int(
    os.environ.get("COCKPIT_STALE_AFTER", 600)  # 10 minutes
)
