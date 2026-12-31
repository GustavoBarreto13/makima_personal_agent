# Implementation Plan: Timer visual do Foco

**Branch**: `111-timer-visual` | **Date**: 2026-12-30 | **Spec**: [spec.md](spec.md)

## Summary

Um componente de disco (`TimeDial`) substitui o anel e a árvore dos timers em andamento. Um vigia único (`FocusBell`), montado na raiz do site, marca a hora do fim e toca o sinal. No Android, o widget desenha o mesmo disco, e o aviso fixo ganha o alarme do fim da pausa e dois canais com o sinal.

## Technical Context

**Language/Version**: TypeScript 5.8 com React 19; Kotlin no app Android; Python 3.12

**Primary Dependencies**: nenhuma nova

**Storage**: nenhuma tabela ou coluna. Preferências no `localStorage`; o áudio próprio no IndexedDB do aparelho

**Testing**: Vitest, pytest e os testes Kotlin de regra pura

**Constraints**: caber em 300 × 320 (janela) e em 92 dp (widget 2×2)

## Constitution Check

I a V: OK. Tudo fica na Kaguya e nas telas dela, em português, sem tabela, dependência ou job novo.

## Decisões

| # | Decisão | Por quê |
|---|---|---|
| D1 | A geometria do disco é uma função pura (`lib/focusDial.ts`), com a mesma regra repetida no Kotlin | Testável, e os dois lados ficam iguais |
| D2 | Um vigia só, na raiz do site, e não em cada timer | O sinal toca em qualquer tela, sem duplicar |
| D3 | Um `setTimeout` por fim, refeito quando o foco muda | Timer único não é atrasado em aba escondida, ao contrário de um que se repete a cada segundo |
| D4 | Mudança de foco avisada em `kaguyaApi.focus` por evento e `localStorage` | Todas as janelas se acertam na hora, sem perguntar toda hora ao servidor |
| D5 | Trava do navegador (`navigator.locks`) e marca do que já tocou | Só uma janela toca. Se ela estiver bloqueada pelo navegador, outra pode tentar |
| D6 | No app Android, o site não toca | O alarme do sistema já toca, inclusive com o app fechado |
| D7 | Canais novos no Android (`foco_sinal`, `pausa_sinal`) | O Android não deixa trocar o som de um canal que já existe |
| D8 | O servidor manda `break_ends_at` no foco dos widgets | O celular marca o fim da pausa sem repetir a regra |
| D9 | Widget 2×2: disco com o relógio no meio. Mais largo: disco inteiro e o relógio ao lado | O número por cima da cor não dá para ler |

## Project Structure

```text
webapp/frontend/src/
├── assets/sons/                               # novo: os dois toques e a origem deles
├── focusBell/FocusBell.tsx, bell.ts, prefs.ts # novo: vigia, toque e preferências
├── pages/kaguya/lib/focusDial.ts              # novo: geometria
├── pages/kaguya/components/TimeDial.tsx       # novo: o disco
├── pages/kaguya/components/TimerSettings.tsx  # novo: cores e sons
├── pages/kaguya/components/FocusSession.tsx   # muda: timer flutuante
├── pages/kaguya/screens/Focus.tsx             # muda: botão dos ajustes
├── janela/Foco.tsx                            # muda: disco no lugar do anel
└── pages/makima/screens/Today.tsx             # muda: disco no foco em andamento
webapp/frontend/android/app/src/main/          # NowWidget, FocusNotice, plugin e res/raw
webapp/backend/widget_content.py               # muda: break_ends_at
scripts/sons/sinal_escola.py                   # novo: refaz os toques a partir das gravações
```

## Riscos

- **Kotlin sem aparelho aqui**: compilar e rodar os testes puros; o visual no celular fica para a conferência do Gustavo.
- **Navegador que bloqueia som**: aviso escrito e botão "Ativar som".
