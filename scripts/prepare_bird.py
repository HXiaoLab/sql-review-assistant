"""Check or regenerate the frozen manifest using the official release files."""
import argparse
import json
from pathlib import Path
from sql_assistant.benchmark import ANNOTATION_URL, annotations, manifest_for


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--annotations", type=Path, required=True, help=ANNOTATION_URL)
    parser.add_argument("--databases", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=Path("experiments/manifest.json"))
    parser.add_argument("--write", action="store_true", help="Create the manifest instead of verifying it")
    args = parser.parse_args()
    manifest = manifest_for(annotations(args.annotations), args.databases)
    if args.write:
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        args.manifest.write_text(json.dumps(manifest, indent=2) + "\n")
    elif json.loads(args.manifest.read_text()) != manifest:
        raise SystemExit("Manifest mismatch: check annotation version and full development SQLite images.")
    print(f"Verified {len(manifest['pilot'])} pilot and {len(manifest['final'])} final IDs across 11 databases.")


if __name__ == "__main__":
    main()
