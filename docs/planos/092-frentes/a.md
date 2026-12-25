# Frente A · Entradas: e-mail sem duplicar, boletos, importação e Itaú (US 2, 9 e 11)

Pasta: `/opt/makima_personal_agent/.claude/worktrees/092-a-entradas` · branch `092-a-entradas` · banco `nami092-a-testdb` em `127.0.0.1:55521` · API 8121 · tela 5121 · relatório `/tmp/claude-1001/s/725497043504/scratchpad/tarefas/rel/a.md`

**Você é dona de:** `agents/lucy/*`, `agents/nami/{bank_parse,tools_inbox,pareamento}.py`, `scripts/send_lucy_digest.py`, skills `hermes/skills/{digest-lucy,lucy-email}`, `components/Inbox.tsx`.

## Entregar
1. **Conciliação pura** (FR-016 a FR-018), usada por TODAS as fontes: mesmo valor em centavos, até 2 dias, mesma origem quando conhecida; a loja só desempata.
   Um candidato certo = não cria nada e guarda o comprovante. Dúvida = pendência "talvez seja o mesmo" com "É o mesmo" / "É outro gasto". Nunca junta sozinha. Reaproveite o que `tools_inbox` e `pareamento` já fazem, sem uma segunda regra concorrente.
2. **E-mail no digest** (US 2, FR-015 a FR-020): campos a mais na classificação que já existe, sem chamada de IA extra por e-mail; leitor sem IA antes quando o remetente é banco conhecido.
   Conta que chega e bate com uma conta fixa atualiza só o valor esperado DAQUELE mês (com Desfazer), e "A pagar", "Paguei" e o "livre" usam esse valor. Uma linha da Nami no digest, nos dois caminhos (Python e skill do Hermes). Rodar 2 vezes não duplica nada.
3. **Boletos** (US 11, FR-060 a FR-065): extrair PDF anexado (a caixa segue só leitura, com limite de tamanho e de tipo), ler valor, vencimento e cobrador do texto e da linha digitável (conferindo os dígitos; o que não ler fica em branco).
   Pendência com "Criar lembrete" e "Ignorar". Só depois do toque: PDF no Drive e lembrete na Kaguya (`create_expense_reminder`) com o link. Se é conta fixa, liga a ela sem lembrete repetido. Desfazer tira o lembrete e manda o arquivo para a lixeira.
   Drive: API direta do Google, escopo mínimo `drive.file`, credencial OAuth própria em variável de ambiente e um script de autorização no molde de `scripts/authorize_calendar.py`. **Sem a credencial, tudo funciona**: o lembrete é criado, o PDF fica guardado na Makima e a tela diz em uma linha que o Drive ainda não está ligado. Nada de Composio.
   Boleto de saúde nunca vai ao Drive nem a serviço externo; na dúvida, trate como saúde e deixe a pessoa corrigir. Teste o Drive com um cliente falso.
   Pagar o boleto não pode contar duas vezes: lembrete + conta fixa + notificação do banco = um gasto.
4. **Importar CSV e OFX** (FR-048) de fatura e extrato do Itaú e do Nubank: cada linha vira pendência e passa pela conciliação; pagamento de fatura e transferência própria não viram gasto. Reimportar o mesmo arquivo não cria nada. Desfazer a importação inteira.
   Entrada na tela em Mais, com prévia antes de gravar ("12 novas, 30 já estavam"). Um arquivo grande não pode virar uma parede: a caixa continua mostrando 3 por vez, com "Tudo certo" e "Ignorar as mais antigas que X".
5. **Itaú na notificação:** regras tolerantes no leitor para os formatos públicos conhecidos (compra, PIX, boleto, estorno). O formato real ainda não foi visto: o que não bater vira "não entendi bem". Diga no relatório que falta confirmar no celular.

Fora: Open Finance (o Gustavo ainda não decidiu), leitor nativo do Android (frente D), metas (frente B).
Prove também: dois cafés iguais no mesmo dia continuam dois; notificação + e-mail + importação da mesma compra = um; estorno e parcelado; PDF quebrado, com senha ou enorme não derruba o digest.
