# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///

import os
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory


SNAPSHOT_PREFIX = "etcd-snapshot-"
SNAPSHOT_NAME = re.compile(rf"{SNAPSHOT_PREFIX}\d{{4}}-\d{{2}}-\d{{2}}-\d{{6}}\.db", re.ASCII)


def prune(backup: Path, snapshot: Path) -> None:
    saved = sorted(
        (
            path
            for path in backup.iterdir()
            if SNAPSHOT_NAME.fullmatch(path.name)
            and not path.is_symlink()
            and path.is_file()
        ),
        reverse=True,
    )
    if not saved or saved[0] != snapshot:
        print("Skipping cleanup because the new snapshot is not the newest file")
        return

    days = set()
    weeks = set()
    months = set()
    previous_month = None
    remove = []
    for path in saved:
        date_part = path.stem.removeprefix(SNAPSHOT_PREFIX).rsplit("-", 1)[0]
        day = datetime.strptime(date_part, "%Y-%m-%d").date()
        year, week, _ = day.isocalendar()
        iso_week = (year, week)
        month = (day.year, day.month)
        crosses_month = month != previous_month
        previous_month = month

        if len(days) < 14 or day in days:
            if day not in days:
                days.add(day)
                continue
        elif len(weeks) < 8 or iso_week in weeks:
            # Keep the earlier month's newest snapshot when a week spans two months.
            if iso_week not in weeks or crosses_month:
                weeks.add(iso_week)
                continue
        elif len(months) < 3 or month in months:
            if month not in months:
                months.add(month)
                continue
        remove.append(path)

    for path in remove:
        path.unlink()
        print(f"Removed old snapshot {path}")


def publish(source: Path, backup: Path, timestamp: datetime) -> None:
    snapshot = backup / f"{SNAPSHOT_PREFIX}{timestamp:%Y-%m-%d-%H%M%S}.db"
    with TemporaryDirectory(prefix=".etcd-snapshot.", dir=backup) as directory:
        staged = Path(directory) / "snapshot.db"
        with source.open("rb") as src, staged.open("xb") as dst:
            shutil.copyfileobj(src, dst)
            dst.flush()
            os.fsync(dst.fileno())
        # Publish only after the copy is complete, without replacing a backup.
        snapshot.hardlink_to(staged)
    print(f"Published snapshot {snapshot}")
    prune(backup, snapshot)


if __name__ == "__main__":
    os.umask(0o077)
    publish(Path("/snapshot/snapshot.db"), Path("/backup"), datetime.now(UTC))
