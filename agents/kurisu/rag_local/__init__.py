"""RAG local da Kurisu (spec 085): busca híbrida (vetor + texto) no próprio PostgreSQL, sem Vertex AI.

Módulos:
- ``parser`` / ``chunker``: motores PUROS (sem banco nem rede) que limpam a nota e a cortam em pedaços por seção ``##``.
- ``embeddings``: cliente HTTP do serviço interno ``makima-embed``.
- ``exporters``: documentos dos agentes (mídia, pessoas, finanças…) que complementam o Cofre.
- ``indexer``: sincroniza ``kurisu_notes`` + agentes → ``rag_chunks`` (incremental, por ``content_hash``).
- ``search``: busca híbrida por RRF, no formato que ``buscar_na_base`` e ``buscar_na_wiki`` já devolviam.
- ``querylog`` / ``metrics``: registro de cada busca, agregado diário e avaliação das perguntas-ouro.
- ``config``: variáveis de ambiente e constantes.
"""
