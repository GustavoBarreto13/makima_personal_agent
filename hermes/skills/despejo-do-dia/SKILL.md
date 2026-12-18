---
name: despejo-do-dia
description: "Despejo do dia: o usuário conta o dia em texto ou áudio longo e a Makima separa tudo em ações nos domínios certos (gasto, tarefa, livro/filme/anime/série, pessoa, diário). Lista o que vai fazer e só grava depois de um 'sim'."
---

# Skill: Despejo do dia

Fluxo composto que cruza vários domínios a partir de UM relato livre ("hoje gastei 40 no iFood, vi o ep 5 de X,
liguei pra Bia e ela quer ir ao cinema sábado, tenho que renovar o RG"). Carregue também a skill de cada domínio
que aparecer antes de agir nele.

## Quando usar
Áudio ou texto longo contando o dia, ou o pedido "despejo do dia" / "vou te contar meu dia".
Pedido curto de UMA coisa ("gastei 40") NÃO é despejo: vai direto ao domínio.

## Passo a passo
1. **Leia o relato inteiro** e separe em itens. Cada item pertence a UM destino:
   - gasto/receita → **nami** · tarefa/compromisso/lembrete → **kaguya** (lista "Dia-Dia" se for cotidiano)
   - episódio/filme/leitura/jogo vistos ou jogados → **marin / akane / mai / frieren / futaba** · algo sobre uma pessoa → **komi**
   - como o dia foi, sentimentos, fatos soltos → **journal** (Violet)
2. **Resolva o que for ambíguo SEM gravar**: pessoa com `resolve_person` (komi), data relativa com `get_current_datetime`
   (kaguya), item de mídia com a busca do domínio (`search_anime`, `search_movie`…). Nunca chute id.
3. **Mostre o plano e espere**: uma lista curta por domínio, no formato
   "**Nami**: gasto de **R$40,00** em Comer Fora hoje", e termine com UMA pergunta: "Posso gravar tudo?".
   O usuário pode tirar ou corrigir itens.
4. **Só com "sim" explícito**, grave item a item. Se um item falhar, continue os outros e diga qual falhou.
5. **Resposta final**: resumo por domínio do que foi gravado, mais o que ficou de fora e por quê. Curto.

## Regras
- Pagamento de algo que já tem tarefa na Kaguya → `complete_payment_task` (skill nami-financas), não crie gasto solto.
- O relato do dia vai ao diário como bullets, SEM repetir o que já virou gasto/tarefa em outro domínio.
- Dúvida sobre valor, data ou qual item: pergunte ANTES de montar o plano, de uma vez só (todas as dúvidas juntas).
- Foto/áudio ilegível: não invente; peça para repetir só o trecho.
- Dia ruim ou relato emocional (o usuário tem TDAH e depressão): acolha primeiro, grave no diário e NÃO transforme o desabafo em uma lista de tarefas. Só crie tarefa do que ele pedir, com no máximo 3 itens por vez; sem culpa nem cobrança.
