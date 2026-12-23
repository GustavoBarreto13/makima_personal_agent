# Análise de consistência (spec 091)

Feita em 2026-12-23 sobre `spec.md`, `plan.md`, `tasks.md` e a constituição. É uma revisão dos documentos: nada foi executado nem testado.

## Achados

| ID | Tipo | Gravidade | Resumo | Situação |
|---|---|---|---|---|
| C1 | Constituição | **CRÍTICA** | A constituição mandava usar `gemini-2.5-flash` e não criar memória por domínio | Resolvido: constituição 2.1.0, aprovada pelo Gustavo |
| I1 | Inconsistência | Alta | A fila é de todos os agentes, mas a rota estava dentro da Kurisu | Corrigido: `/api/jobs` |
| U1 | Falta detalhe | Alta | "Criar flashcard" de uma resposta (FR-016) não tinha rota nem tarefa | Corrigido: contrato e T033 |
| U2 | Falta detalhe | Alta | Não dizia o que acontece com a conversa quando o limite acaba (FR-046) | Corrigido: `waiting_limit`, pedido `chat_answer` e T032 |
| G1 | Cobertura | Média | Nada garantia por teste o "sem Gemini" (FR-044, SC-009) | Corrigido: T007 |
| G2 | Cobertura | Média | SC-001, SC-002, SC-007 e SC-008 sem medição | Corrigido: T034 e quickstart |
| I2 | Inconsistência | Média | Teste de rota em pasta que não existe | Corrigido: `tests/routers/` |
| I3 | Ordem | Baixa | T043 e T044 marcadas como paralelas no mesmo arquivo | Corrigido |
| I4 | Sobreposição | Baixa | T066 e a #1122 tratam do Tutor | Corrigido: a T066 cumpre essa parte |

### Segunda passada, depois do grill

| ID | Tipo | Gravidade | Resumo | Situação |
|---|---|---|---|---|
| D1 | Falta detalhe | Alta | A mesma aula existe em duas notas e seria citada em dobro | Corrigido: FR-051 e T020 |
| D2 | Inconsistência | Média | A tela vinha depois do quiz, mas a 1A publica a tela antes | Corrigido: ordem em `tasks.md` |
| D3 | Inconsistência | Média | O plano pedia pausa de 2 semanas, que o Gustavo dispensou | Corrigido: `plan.md`, SC-011 |
| D4 | Risco aceito | Média | Tudo no mesmo Hermes: uma falha pode afetar WhatsApp e avisos | Teste em cópia, volta atrás e checagem 1 (Kaguya #1139) |

## Cobertura

| Requisitos | Tarefas |
|---|---|
| FR-001 a FR-004 | T020, T023, T047, T049 |
| FR-005 a FR-012 | T016 a T027, T053 |
| FR-013 a FR-016 | T028 a T034, T051 |
| FR-017 a FR-020, FR-024 | T035 a T041, T052 |
| FR-021 a FR-023 | T038, T061 a T064 |
| FR-025, FR-026 | T058 a T060 |
| FR-027, FR-028 | T065 a T068 |
| FR-029, FR-031 | T069 a T071 |
| FR-030, FR-037 | T081 a T085 |
| FR-032 a FR-036 | T072 a T080 |
| FR-038 a FR-043 | T042 a T057 |
| FR-044 a FR-048 | T000, T004 a T015, T028 |
| FR-049, FR-050 | T017, T022, T026, T056 |
| FR-051 a FR-054 | T020, T027, T032, T033 |
| FR-055 a FR-058 | T090 a T093 |

## Números

- Requisitos: 58, todos com tarefa. Critérios de sucesso: 11.
- Tarefas: 94, em 15 blocos (T001 feita).
- Ambiguidades abertas: 0. Duplicações: 0. Críticos abertos: 0.

## O que ainda depende de teste real

Perfil do Hermes, envio de imagem, gasto do limite, limite do proxy para PDF grande, OCR japonês e legendas do YouTube. Cada um tem uma tarefa que decide antes de construir em cima.
