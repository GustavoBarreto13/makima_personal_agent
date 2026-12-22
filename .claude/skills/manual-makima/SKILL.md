---
name: manual-makima
description: Explica e atualiza o manual do usuário da Makima no cofre do Obsidian (pasta "70 Documentação/Makima"). Use sempre que uma entrega mudar algo que o Gustavo vê ou usa (tela, comando, agente, atalho, aviso), quando ele pedir para atualizar "a doc da pasta 70", "o manual" ou "a documentação do Obsidian", e ao criar ou revisar nota nessa pasta. Não usar para docs técnicas do repositório, para a Kaguya nem para o resto do cofre.
---

# Manual da Makima (cofre do Obsidian)

**Onde:** `/opt/Obisidan-Knowledge-Base/70 Documentação/Makima/` (o nome da pasta do cofre é escrito assim mesmo, "Obisidan").

**Para quem:** o Gustavo e quem quer entender o produto sem ler código. Diz o que a Makima faz, por que e como usar. Detalhe técnico mora no repositório (`docs/README.md` é o mapa); roadmap e pendências, na Kaguya.

## Como a doc é organizada

| Pasta | Responde a | Muda quando |
|---|---|---|
| `00 - Índice Geral.md` | Onde está cada coisa? | Nasce uma nota ou muda o resumo dela |
| `01 - Visão Geral` | O que é e como começo? | Muda canal de acesso ou o conjunto de agentes |
| `02 - Por Que a Makima Existe` | Quais são os princípios? | Muda uma regra de produto (ex.: tudo pode ser desfeito) |
| `03 - Conceitos e Metodologias` | Em que método isso se apoia? | Entra um método novo |
| `04 - Núcleo da Experiência` | Como funcionam Hub, chat, app e avisos? | Muda algo comum a todos os agentes |
| `05 - Agentes/NN - Nome` | O que este agente faz? | **O caso mais comum:** muda uma tela ou função do agente |
| `06 - Conexões entre Agentes` | O que um agente faz com o outro? | Nasce ou muda uma ponte |
| `07 - Fluxos do Dia a Dia (Playbooks)` | Como uso isso na rotina? | O passo a passo mudou |
| `08 - Referência Rápida` | Qual atalho, termo ou comando? | Muda atalho, comando ou aparece termo novo |
| `09 - Bastidores e Arquitetura (Case)` | Como foi construído? | Muda a arquitetura de verdade |

Cada agente tem uma `Visão Geral`, notas por assunto e `Exemplos Práticos`.

## Como atualizar

1. **Ver se o cofre está livre.** `git -C /opt/Obisidan-Knowledge-Base status --short`. Arquivo alterado por outra pessoa: pare e avise.
2. **Descobrir o que mudou para quem usa.** `git log --oneline --since=<data do atualizado:>` no repositório da Makima, com `webapp/docs/FEATURE_MAP.md` e `webapp/docs/FRONTEND.md` como fonte. Correção interna sem efeito visível não entra.
3. **Achar as notas afetadas.** Leia o índice e procure o assunto com `grep -ril`. Abra só essas. Uma função nova costuma tocar: nota do assunto, `Visão Geral` e `Exemplos Práticos` do agente, e `08` se houver atalho, comando ou termo.
4. **Editar a nota que já existe.** Crie outra só quando o assunto não couber em nenhuma. Troque o trecho velho em vez de somar um "agora também": a nota descreve o presente, não o histórico.
5. **Atualizar `atualizado:`** (data de São Paulo) nas notas que mudaram, e só nelas.
6. **Conferir**, da raiz do repositório da Makima: `python3 .claude/skills/manual-makima/scripts/confere_manual.py`
7. **Entregar sem commit.** Informe as notas mudadas e o que não deu para confirmar. O commit e o push do cofre são do Trilho, com ok do Gustavo; a mudança só chega ao Obsidian dele depois do push.

## Nota nova

Nome legível, com acento; em `05`, `Agente — Assunto.md` (travessão, como as outras). Depois, ligue-a no índice com um resumo de uma linha e na `Visão Geral` do agente.

```markdown
---
tipo: documentacao
produto: Makima
secao: Agentes
agente: Kurisu
ordem: 6
atualizado: 2026-12-22
---
```

`secao` é o nome da pasta sem o número (sem o parêntese final, se houver). `agente` só existe em `05`. `ordem` é a posição na pasta.

## Como escrever

- Comece pelo que a pessoa consegue fazer. Exemplo: "Desligue um card pelo interruptor **Ativo**; ele sai do estudo e o progresso fica guardado".
- Use os nomes que aparecem na tela. Caminho de arquivo, tabela, rota e número de spec cabem só em `Fontes e Referências`, no fim da nota, e na pasta `09`.
- Tom acolhedor, sem culpa nem sequências (streaks): o Gustavo tem TDAH e depressão. Passos curtos.
- Escreva só o que está na `master` e que você confirmou na fonte. Na dúvida, deixe fora e avise.

## Limites

- Edite só `70 Documentação/Makima/`. `10 Diário`, `50 Mídia` e `60 Pessoas` são sincronizadas pela Kurisu, e uma edição manual vira conflito.
- Apagar, renomear ou mover nota quebra links: proponha e espere o ok.
- Use exemplos inventados. Dado pessoal, de saúde, financeiro real ou segredo não entra, porque o cofre vai para o GitHub.
- A skill `obsidian-vault` descreve uma estrutura antiga do cofre. Para esta pasta, vale esta aqui.
