"""Caderno da Kurisu (spec 080): notas em Markdown no PostgreSQL.

Regra de ouro: o texto cru (``kurisu_notes.body_md``) é a única fonte da verdade. Título, tags, links,
prévia e busca são derivados dele a cada salvamento e nunca editados à mão.
"""
