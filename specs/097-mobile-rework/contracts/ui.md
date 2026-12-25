# Contrato da interface

## Barra do celular (`MobileNav`, abaixo de 640 px)

| Item | Toque | Marcado quando |
|---|---|---|
| Hoje | `/#hoje` | Hub na aba Hoje |
| Buscar | Abre a busca por cima da tela | Busca aberta |
| Registrar | Abre o painel por cima da tela | Painel aberto |
| Chat | `/#conversar` | Hub na aba Chat |
| Apps | `/#agentes` | Aba Apps ou dentro de qualquer agente |

- Some com teclado aberto e em tela cheia. Alvo mínimo de 48 px, com ícone e rótulo.
- Os endereços do Hub não mudam, então links e avisos antigos continuam valendo.

## Faixa de seções (`SectionTabs`)

- Abaixo do título, rolagem lateral, aba ativa sempre à vista, navegável por setas.
- Contém todos os itens do menu do agente. Escondida quando o agente tem uma seção só.
- Telas sem barra do topo (notas do Caderno) não mostram a faixa e mantêm o botão de menu próprio.

## Painel Registrar

Ordem: campo de texto (com microfone, se houver) → ação do agente aberto → até 6 atalhos → recentes (3 e "ver todos") → "Todas as ações".

| Estado | O que aparece |
|---|---|
| Escrevendo | Texto. A prévia aparece sozinha cerca de meio segundo depois da última letra; Enter adianta. Nada é gravado |
| Prévia | Campos editáveis e Salvar, sempre visível acima do teclado. Mudar o texto refaz a prévia, sem apagar o que foi corrigido à mão se o tipo for o mesmo. O foco continua no texto |
| Dúvida | Pergunta curta com até 3 botões |
| Enviando | Salvar desativado |
| Salvo | Painel fecha; toast com Desfazer |
| Sem rede | "Aguardando envio" nos recentes, com Cancelar |
| Falhou | Texto e campos mantidos, com "Tentar de novo" |

Fechar (Voltar, arrastar, Esc ou botão) guarda o rascunho. "Descartar" apaga, com Desfazer.

## Contratos internos do front

- `AppShell.primary.capture?: boolean` (padrão `true`): se a ação entra em primeiro lugar no painel.
- `?registrar=1` em qualquer rota de agente: executa a ação principal uma vez e sai do endereço.
- `useQuick().open({ text?, kind? })`: abre o painel de qualquer componente.
- `lib/drafts.ts`: `saveDraft`, `readDraft`, `clearDraft`, `clearAccountDrafts`.
- `lib/navMemory.ts`: `remember(agent, path, scroll)` e `lastPath(agent)`.
