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
- **Desenho escolhido em 25/12/2026: "C · Polegar".** Hoje, Buscar, Chat e Apps ficam numa pílula solta; Registrar é um botão
  redondo separado, no canto direito. Ele mostra só o ícone, e o nome continua disponível para o leitor de tela.
- Os endereços do Hub não mudam, então links e avisos antigos continuam valendo.

## Faixa de seções (`SectionTabs`)

- A própria faixa faz as vezes do título (desenho "C · Polegar"), rolagem lateral, aba ativa sempre à vista, navegável por setas.
- Contém todos os itens do menu do agente. Escondida quando o agente tem uma seção só e no Hub, cujas três telas já estão na barra.
- Telas sem barra do topo (notas do Caderno) não mostram a faixa e mantêm o botão de menu próprio.

## Hoje

- **Desenho escolhido em 25/12/2026: "B · Linha do dia".** Uma linha vertical com um ponto por bloco e um por horário que ainda vem.
- Ordem padrão: Agora, Depois, Compromissos, Precisa de você, Quando quiser, Fixados (se houver), Seus números (recolhido). A captura fica sempre no topo.
- Rodapé: Dia leve, Modo discreto e Organizar o Hoje. Conversar só no destaque e em "Precisa de você".

## Busca

- **Desenho escolhido em 25/12/2026: "B · Polegar".** Tela cheia por cima da tela atual, com o campo embaixo, perto do teclado, e o
  conteúdo encostado nele.
- Vazia: buscas recentes (com Limpar e o interruptor) e Fixados. Com texto: resultados por agente, ações em "Fazer" e os filtros logo
  acima do campo. O filtro por agente é o toque no nome dele.
- No computador, `Ctrl+K` abre a paleta com os mesmos resultados e leva à busca completa.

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
