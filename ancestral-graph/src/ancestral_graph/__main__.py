"""CLI entry point for ancestral-graph."""

import argparse
import sys


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="ancestral-graph",
        description="Ancestral Graph — genealogy data tier (GEDCOM ingest, SQLite store, graph traversal).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="%(prog)s 0.1.0",
    )

    subparsers = parser.add_subparsers(dest="command")

    # gedcom subcommand
    gedcom_parser = subparsers.add_parser(
        "gedcom", help="Import a GEDCOM 5.5.1 file into the tree store."
    )
    gedcom_parser.add_argument("file", help="Path to the .ged file")
    gedcom_parser.add_argument(
        "--db",
        default="data/tree.db",
        help="Path to the SQLite database (default: data/tree.db)",
    )
    gedcom_parser.add_argument(
        "--root-id",
        action="append",
        default=None,
        help="GEDCOM XREF ID of a root person (repeatable, e.g. --root-id @I1@ --root-id @I2@)",
    )

    # ingest subcommand
    ingest_parser = subparsers.add_parser(
        "ingest", help="Process extraction inbox JSON files into the tree store."
    )
    ingest_parser.add_argument(
        "--inbox",
        required=True,
        help="Path to extraction_inbox directory",
    )
    ingest_parser.add_argument(
        "--db",
        default="data/tree.db",
        help="Path to the SQLite database (default: data/tree.db)",
    )
    ingest_parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable debug logging",
    )

    args = parser.parse_args()

    if args.command == "gedcom":
        from ancestral_graph.gedcom_importer import import_gedcom

        report = import_gedcom(args.file, args.db, root_xrefs=args.root_id)
        print("\n=== GEDCOM Import Report ===")
        print(f"Source file:            {report.source_file}")
        print(f"Individuals parsed:     {report.individuals_parsed}")
        print(f"Families parsed:        {report.families_parsed}")
        print(f"Persons created:        {report.persons_created}")
        print(f"Persons merged:         {report.persons_merged}")
        print(f"Relationships created:  {report.relationships_created}")
        print(f"Relationships skipped:  {report.relationships_skipped}")
        print(f"Generations assigned:   {report.generations_assigned}")
        if report.warnings:
            print("\nWarnings:")
            for w in report.warnings:
                print(f"  - {w}")
        return 0

    if args.command == "ingest":
        import logging
        from pathlib import Path

        from ancestral_graph.ingest_processor import process_inbox
        from ancestral_graph.tree_store import TreeStore

        logging.basicConfig(
            level=logging.DEBUG if args.verbose else logging.INFO,
            format="%(levelname)s: %(message)s",
        )

        store = TreeStore(args.db)
        report = process_inbox(Path(args.inbox), store)
        store.close()

        print("\n=== Ingest Report ===")
        print(f"Files processed:       {report.files_processed}")
        print(f"Records processed:     {report.records_processed}")
        print(f"Persons created:       {report.persons_created}")
        print(f"Persons merged:        {report.persons_merged}")
        print(f"Relationships created: {report.relationships_created}")
        print(f"Warnings:              {len(report.warnings)}")
        print(f"Errors:                {len(report.errors)}")

        if report.warnings:
            print("\nWarnings:")
            for w in report.warnings:
                print(f"  - {w}")

        if report.errors:
            print("\nErrors:")
            for e in report.errors:
                print(f"  - {e}")

        return 1 if report.errors else 0

    if len(sys.argv) == 1:
        parser.print_help()

    return 0


if __name__ == "__main__":
    sys.exit(main())
