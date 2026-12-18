"""Memória unificada da Kurisu (spec 028).

Este subpacote contém a lógica de domínio da memória operacional: ler os dados que os
agentes geram no PostgreSQL (somente leitura) e renderizá-los em documentos de texto.
Quem indexa esses documentos é o RAG local (`agents/kurisu/rag_local/`, spec 085), que
reaproveita o `exporters` daqui. O antigo sync para o Vertex AI RAG foi removido.

Módulos:
- `render`: transforma linhas do banco em documentos de memória (resumo vs individual).
- `exporters`: um exporter read-only por domínio (Nami, Kaguya, Violet, ...).
"""
