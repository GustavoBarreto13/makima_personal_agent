"""Empacotar as skills do claude.ai em arquivos .zip prontos para upload.

Cada pasta de ``claude_ai/skills/<nome>/`` vira ``claude_ai/dist/<nome>.zip``, o formato que o
claude.ai (Customize → Skills) aceita. O zip tem a pasta da skill na raiz.

Usage:
    python claude_ai/build_skills.py            # empacota todas
    python claude_ai/build_skills.py nami-financas makima   # só as citadas
"""

import shutil
import sys
from pathlib import Path

# Pasta onde ficam as skills (uma subpasta por skill, cada uma com um SKILL.md).
SKILLS_DIR = Path(__file__).resolve().parent / "skills"
# Pasta de saída dos zips (fica fora do Git, ver .gitignore).
DIST_DIR = Path(__file__).resolve().parent / "dist"


def build(nomes: list[str] | None = None) -> list[Path]:
    """Gerar o zip de cada skill.

    Args:
        nomes: Nomes das skills a empacotar. Vazio ou ``None`` empacota todas.

    Returns:
        Os caminhos dos zips gerados.

    Raises:
        SystemExit: Quando um nome pedido não existe ou a pasta não tem ``SKILL.md``.
    """
    # Cria a pasta de saída se ainda não existir.
    DIST_DIR.mkdir(exist_ok=True)
    # Sem nomes, usa todas as pastas que têm SKILL.md.
    todas = sorted(p.parent.name for p in SKILLS_DIR.glob("*/SKILL.md"))
    alvo = nomes or todas
    gerados: list[Path] = []
    for nome in alvo:
        # Falha cedo com mensagem clara em vez de gerar um zip vazio.
        if not (SKILLS_DIR / nome / "SKILL.md").is_file():
            raise SystemExit(f"skill inexistente ou sem SKILL.md: {nome}")
        # make_archive acrescenta o ".zip" sozinho; root_dir/base_dir deixam a pasta na raiz do zip.
        arquivo = shutil.make_archive(str(DIST_DIR / nome), "zip", SKILLS_DIR, nome)
        gerados.append(Path(arquivo))
        print(f"ok  {arquivo}")
    return gerados


if __name__ == "__main__":
    build(sys.argv[1:])
