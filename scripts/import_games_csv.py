#!/usr/bin/env python3
"""Importador idempotente de CSV para a Futaba (Backloggd, Playnite e tabular padrão — spec 083).

Por padrão roda em modo ``--dry-run``. Use ``--apply`` para gravar no PostgreSQL.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

from agents.db import run_dml
from agents.futaba.models_pure import validate_platform, validate_rating, validate_status
from agents.futaba.schema import ensure_schema
from agents.futaba.tools import _resolve_game_identity, add_game

_STATUS_MAP = {
    "playing": "jogando",
    "jogando": "jogando",
    "backlog": "backlog",
    "plan to play": "backlog",
    "completed": "zerado",
    "beaten": "zerado",
    "played": "zerado",
    "zerado": "zerado",
    "endless": "continuo",
    "continuo": "continuo",
    "shelved": "pausado",
    "on hold": "pausado",
    "pausado": "pausado",
    "abandoned": "abandonado",
    "dropped": "abandonado",
    "abandonado": "abandonado",
    "wishlist": "wishlist",
    "library": "biblioteca",
    "biblioteca": "biblioteca",
}


def parse_csv_row(row: dict[str, str]) -> dict[str, Any]:
    """Normaliza uma linha CSV (Backloggd, Playnite ou formato padrão) para dict interno."""
    # Avisos = coisas que o importador não entendeu e trocou por um padrão (nunca ficam em silêncio).
    avisos: list[str] = []
    lower = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
    title = lower.get("title") or lower.get("name") or lower.get("game") or ""
    raw_status = (lower.get("status") or lower.get("completionstatus") or "backlog").lower()
    status = _STATUS_MAP.get(raw_status)
    if status is None:
        avisos.append(f"status '{raw_status}' desconhecido → backlog")
        status = "backlog"
    try:
        status = validate_status(status)
    except ValueError:
        status = "backlog"

    raw_plat = lower.get("platform") or lower.get("platform_played") or lower.get("source") or "pc"
    try:
        platform = validate_platform(raw_plat)
    except ValueError:
        avisos.append(f"plataforma '{raw_plat}' desconhecida → pc")
        platform = "pc"

    rating = None
    raw_rating = lower.get("rating") or lower.get("score") or ""
    if raw_rating:
        try:
            r_val = float(raw_rating.replace(",", "."))
            # Escalas 0–10 viram 0–5; qualquer valor vai para o meio ponto mais próximo.
            if r_val > 5.0:
                r_val = r_val / 2.0
            r_val = round(r_val * 2) / 2.0
            rating = validate_rating(r_val) if r_val > 0 else None
        except ValueError:
            avisos.append(f"nota '{raw_rating}' inválida → sem nota")
            rating = None

    hours = 0.0
    raw_hours = lower.get("hours") or lower.get("playtime_hours") or lower.get("playtime") or ""
    if raw_hours:
        try:
            hours = max(0.0, float(raw_hours.replace(",", ".")))
        except ValueError:
            avisos.append(f"horas '{raw_hours}' inválidas → 0")
            hours = 0.0

    steam_appid = None
    if lower.get("steam_appid", "").isdigit():
        steam_appid = int(lower["steam_appid"])

    return {
        "title": title,
        "status": status,
        "platform_played": platform,
        "rating": rating,
        "manual_minutes": int(round(hours * 60)),
        "steam_appid": steam_appid,
        "via_gamepass": lower.get("via_gamepass", "").lower() in ("1", "true", "sim", "yes") or platform == "pc_gamepass",
        "avisos": avisos,
    }


def import_games_csv(
    csv_path: str | Path,
    apply: bool = False,
    enrich_metadata: bool = True,
) -> dict[str, Any]:
    """Importa um CSV de jogos de forma idempotente via ``_resolve_game_identity``."""
    p = Path(csv_path)
    if not p.exists():
        return {"status": "error", "message": f"Arquivo não encontrado: {p}"}

    if apply:
        ensure_schema()

    criados = 0
    fundidos = 0
    pulados = 0
    erros: list[str] = []
    avisos: list[str] = []
    # Chaves já vistas no arquivo (no dry-run ainda não há linha no banco para a repetição aparecer).
    vistos: set[tuple[str, str]] = set()
    # No dry-run lê o catálogo para prever o resultado real; sem banco, avisa que só comparou o arquivo.
    comparou_catalogo = True

    with p.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for idx, raw_row in enumerate(reader, start=2):
            parsed = parse_csv_row(raw_row)
            if not parsed["title"]:
                pulados += 1
                continue
            avisos.extend(f"Linha {idx} ({parsed['title']}): {a}" for a in parsed.pop("avisos", []))

            key = ("steam", str(parsed["steam_appid"])) if parsed["steam_appid"] else ("title", parsed["title"].casefold().strip())
            try:
                existing = None
                if apply or comparou_catalogo:
                    try:
                        existing = _resolve_game_identity(title=parsed["title"], steam_appid=parsed["steam_appid"], include_deleted=True)
                    except Exception:  # noqa: BLE001
                        if apply:
                            raise
                        comparou_catalogo = False
                if not apply:
                    # Simula exatamente o que o --apply faria.
                    if existing and existing.get("deleted"):
                        pulados += 1
                    elif existing or key in vistos:
                        fundidos += 1
                    else:
                        criados += 1
                    vistos.add(key)
                    continue

                if existing and existing.get("deleted"):
                    # Jogo que o usuário excluiu nunca volta por importação.
                    pulados += 1
                    continue
                if existing:
                    if parsed["manual_minutes"] > int(existing.get("manual_minutes") or 0):
                        run_dml(
                            "UPDATE games SET manual_minutes = %s, updated_at = NOW() WHERE id = %s",
                            (parsed["manual_minutes"], existing["id"]),
                        )
                    fundidos += 1
                else:
                    res = add_game(
                        title=parsed["title"],
                        steam_appid=parsed["steam_appid"],
                        status=parsed["status"],
                        platform_played=parsed["platform_played"],
                        via_gamepass=parsed["via_gamepass"],
                        rating=parsed["rating"],
                        enrich_metadata=enrich_metadata,
                        source="csv",
                    )
                    if res.get("status") != "ok":
                        erros.append(f"Linha {idx} ({parsed['title']}): {res.get('message')}")
                    else:
                        if parsed["manual_minutes"] > 0:
                            run_dml(
                                "UPDATE games SET manual_minutes = %s WHERE id = %s",
                                (parsed["manual_minutes"], res["game"]["id"]),
                            )
                        criados += 1
            except Exception as exc:  # noqa: BLE001
                erros.append(f"Linha {idx} ({parsed['title']}): {exc}")

    return {
        "status": "ok",
        "dry_run": not apply,
        "criados": criados,
        "fundidos": fundidos,
        "pulados": pulados,
        "erros": erros,
        "avisos": avisos,
        "comparou_catalogo": comparou_catalogo,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Importador CSV idempotente para a Futaba.")
    parser.add_argument("csv_path", help="Caminho para o arquivo CSV")
    parser.add_argument("--apply", action="store_true", help="Grava no banco (sem isso roda em dry-run)")
    parser.add_argument("--no-metadata", action="store_true", help="Não consulta IGDB/HLTB")
    args = parser.parse_args(argv)

    summary = import_games_csv(args.csv_path, apply=args.apply, enrich_metadata=not args.no_metadata)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary.get("status") == "ok" and not summary.get("erros") else 1


if __name__ == "__main__":
    sys.exit(main())
