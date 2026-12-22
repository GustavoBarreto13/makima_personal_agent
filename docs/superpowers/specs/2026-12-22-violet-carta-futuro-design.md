# Violet: carta para mim no futuro (Kaguya #656)

Design aprovado pelo Gustavo em 2026-12-22. Prazo da tarefa: 2026-12-27.

## Intenção
Escrever hoje uma carta que só volta numa data escolhida, e que **chega** (aviso), sem depender de lembrar dela.

## Comportamento
- No compositor de carta: opção "Pra mim no futuro" com 1 mês, 6 meses, 1 ano ou outra data (sempre depois de hoje, UTC-3).
- Depois de lacrada, o texto fica **escondido** até a data. Aparecem só título, data de escrita e data de entrega.
- No dia, de manhã, um aviso na Central de Avisos, **sem o texto da carta**, com link para abri-la na Violet.
- Dá para abrir antes da data, com confirmação que diz que não dá para "desler".
- **Desfazer:** logo após lacrar (janela de 10 minutos), a carta volta a rascunho. Apagar carta (qualquer uma) passa a ter Desfazer.

## Não fazer
Sem e-mail, sem envio a terceiros, sem repetição, sem contagem regressiva com pressão, sem cobrança se a carta não for aberta.

## Invariante
Carta escondida não vaza por **nenhum** caminho de leitura: API, MCP/Hermes, lista, detalhe, Arquivo, busca, Komi, conselho/revisão/reflexão da Kurisu, contagens que revelem trecho.

## Abordagens consideradas
1. **Job diário no scheduler cria o aviso** (escolhida): a carta chega sozinha.
2. Destravar só quando a Violet é aberta: menos peças, mas exige lembrar da carta.

## Dados
`journal_letters` ganha `deliver_on DATE`, `opened_at TIMESTAMPTZ`, `delivered_at TIMESTAMPTZ`, `deleted_at TIMESTAMPTZ` (exclusão reversível). Escondida = lacrada, `deliver_on` > hoje (America/Sao_Paulo) e `opened_at` nulo.

## Entrega
Branch `feat/violet-carta-futuro`. Deploy em produção só com autorização do Gustavo.
