"""Merge em 3 vias por linha (spec 080, espelho Git) — motor PURO, sem banco nem rede.

Quando a mesma nota mudou nos dois lados desde o último sincronismo, o espelho combina as duas edições a partir do
texto-base (o que os dois lados viam no último sync): trechos diferentes se juntam; o mesmo trecho mexido de jeitos
diferentes é conflito (quem chama guarda a versão do outro lado numa cópia, nada é perdido).

Usage:
    >>> merge("a\\nb\\nc\\n", "A\\nb\\nc\\n", "a\\nb\\nC\\n")
    MergeResult(text='A\\nb\\nC\\n', conflict=False)
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass
from typing import NamedTuple


class MergeResult(NamedTuple):
    """Saída do merge: o texto resultante e se sobrou conflito (mesmas linhas mudadas nos dois lados)."""
    text: str
    conflict: bool


@dataclass(frozen=True)
class _Change:
    start: int            # linha inicial no texto-base (inclusive)
    end: int              # linha final no texto-base (exclusive); start == end é uma inserção
    lines: tuple[str, ...]  # o que entra no lugar


def _changes(base: list[str], other: list[str]) -> list[_Change]:
    """Calcular as mudanças de `other` em relação a `base` (trechos que não são iguais)"""
    sm = difflib.SequenceMatcher(None, base, other, autojunk=False)
    return [_Change(i1, i2, tuple(other[j1:j2])) for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal"]


def _clash(a: _Change, b: _Change) -> bool:
    """Duas mudanças disputam o mesmo trecho? Linhas vizinhas (uma termina onde a outra começa) NÃO disputam."""
    if a.start == a.end and b.start == b.end:
        return a.start == b.start
    if a.start == a.end:
        return b.start <= a.start < b.end
    if b.start == b.end:
        return a.start <= b.start < a.end
    return a.start < b.end and b.start < a.end


def merge(base: str, ours: str, theirs: str) -> MergeResult:
    """Combina ``ours`` e ``theirs`` (duas edições de ``base``). Em conflito devolve ``MergeResult(ours, True)``."""
    if ours == theirs:
        return MergeResult(ours, False)
    if base == ours:
        return MergeResult(theirs, False)
    if base == theirs:
        return MergeResult(ours, False)

    b = base.splitlines(keepends=True)
    mine = _changes(b, ours.splitlines(keepends=True))
    other = _changes(b, theirs.splitlines(keepends=True))

    for m in mine:
        for t in other:
            if _clash(m, t) and (m.start, m.end, m.lines) != (t.start, t.end, t.lines):
                return MergeResult(ours, True)

    # Sem disputa: aplica todas as mudanças (a mesma mudança feita nos dois lados entra uma vez só), em ordem.
    todo = sorted({(c.start, c.end, c.lines) for c in [*mine, *other]})
    out: list[str] = []
    pos = 0
    for start, end, lines in todo:
        out.extend(b[pos:start])
        out.extend(lines)
        pos = max(pos, end)
    out.extend(b[pos:])
    return MergeResult("".join(out), False)
