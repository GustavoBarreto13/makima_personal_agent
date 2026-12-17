# Artes das personagens (spec 087)

Ilustrações extras de cada agente, sorteadas como "arte do dia" pelo `AgentPortrait` (`../ui/AgentPortrait.tsx`).

## Como incluir uma arte

1. Crie (se ainda não existir) a pasta com o id do agente de `../agents.json`, por exemplo `portraits/makima/`.
2. Copie a imagem para ela em **PNG, WebP ou AVIF**. Prefira fundo transparente e recorte de busto/meio corpo.
3. Publique a web e o APK. Não é preciso mexer em código: o Vite encontra os arquivos sozinho no build.

O retrato original de `agents.json` (por exemplo `/kaguya.png`, recorte transparente; o `/kaguya.jpg` antigo fica
preservado em `public/`) continua no sorteio como mais uma variante e serve de reserva se a arte não carregar.
Sem nenhuma imagem disponível, aparece a silhueta padrão do Design System.

## Regras do sorteio

- A escolha depende só da personagem, do catálogo (nomes de arquivo em ordem alfabética) e da data de São Paulo:
  celular e computador mostram a mesma arte no mesmo dia, e recarregar não troca.
- Num ciclo do tamanho do catálogo, cada arte aparece uma vez; dias seguidos nunca repetem (com 2+ artes).
- A arte muda à meia-noite de São Paulo e quando o app volta do segundo plano.
- Renomear, incluir ou remover arquivos muda o catálogo e, portanto, a sequência a partir do dia da publicação.

## Enquadramento (opcional)

Por padrão o avatar mostra o topo da imagem (rosto) e o cartão/destaque mostram a base (corpo apoiado).
Para ajustar, crie `portraits/<agente>/framing.json` com o `object-position` por arquivo e por uso:

```json
{
  "praia.webp": { "avatar": "50% 12%", "portrait": "center 80%", "hero": "center bottom" }
}
```

Usos: `avatar` (bolinha na lateral, agenda e chat), `portrait` (cartão da galeria de Agentes) e `hero` (destaque do Hoje
e heróis das páginas internas). Capas de conteúdo (livros, filmes) e ícones de instalação não passam por aqui.
