import argparse
import sys
from pathlib import Path

from .catalog import Catalog, CatalogError


def main() -> int:
    command = argparse.ArgumentParser(description="Manage the local synthetic guide catalog.")
    command.add_argument("--catalog", type=Path, required=True)
    operations = command.add_subparsers(dest="action", required=True)
    operations.add_parser("stage").add_argument("manifest", type=Path)
    review = operations.add_parser("review")
    review.add_argument("digest")
    review.add_argument("reviewer")
    operations.add_parser("publish").add_argument("digest")
    operations.add_parser("rollback").add_argument("digest")
    operations.add_parser("active")
    args = command.parse_args()
    catalog = Catalog(args.catalog)

    try:
        match args.action:
            case "stage":
                print(catalog.stage(args.manifest))
            case "review":
                catalog.review(args.digest, args.reviewer)
            case "publish" | "rollback":
                catalog.publish(args.digest)
            case "active":
                digest, release = catalog.active()
                print(f"{digest} {release.version} ({len(release.guides)} guides)")
    except (CatalogError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
