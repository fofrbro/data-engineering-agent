"""Lance le pilote DE-06 sur des données synthétiques, sans réseau."""

import argparse
from pathlib import Path
import sqlite3

from src.fabric.private_sqlite import PrivateSqliteError
from src.sql_ingestion import SqlPilotError, append_late_sale, load_batch, prepare


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, required=True, help="Répertoire privé du pilote")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare", help="Préparer la base et la source de départ")
    commands.add_parser("append", help="Ajouter une vente de date antérieure")
    load = commands.add_parser("load", help="Charger et vérifier un lot")
    load.add_argument("--batch-size", type=int, default=2)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            prepare(args.state_dir)
            print("Source synthétique prête.")
        elif args.command == "append":
            added = append_late_sale(args.state_dir)
            print("Vente tardive ajoutée." if added else "Vente tardive déjà présente.")
        else:
            receipt = load_batch(args.state_dir, args.batch_size)
            status = "Lot validé" if receipt.row_count else "Aucune nouvelle ligne"
            print(
                f"{status} · curseur {receipt.previous_cursor} → {receipt.cursor} "
                f"· borne {receipt.window_end} · lignes {receipt.row_count} "
                f"· ventes payées {receipt.paid_cents} centimes"
            )
    except (OSError, PrivateSqliteError, SqlPilotError, sqlite3.Error, ValueError) as error:
        parser.exit(1, f"Pilote arrêté · {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
