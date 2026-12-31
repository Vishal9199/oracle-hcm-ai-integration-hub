"""Explicitly initialize and seed the offline Mock Oracle HCM SQLite database (120 workers)."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mock-hcm-api"))

from app.config import settings
from app.seed import seed_database


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed offline Mock Oracle HCM SQLite DB")
    parser.add_argument("--force", action="store_true", help="Reset and re-seed all tables")
    args = parser.parse_args()
    count = seed_database(force=args.force)
    print(f"Seeded {count} workers into {settings.db_file}")


if __name__ == "__main__":
    main()
