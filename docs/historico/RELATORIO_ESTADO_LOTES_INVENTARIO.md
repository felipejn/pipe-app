# Relatório de estado — refactor do Inventário

**Branch:** `refactor/inventario-frontend`  
**Último commit:** `a087374 chore(inventario): versiona templates e testes de início, stock, operações e correção`  
**Push:** não efectuado.

## Estado do trabalho

A implementação dos Lotes A, B e C não está concluída. As alterações parciais actualmente por commitar são:

- `app/inventario/routes.py`: `_fmt_quantidade` troca ponto por vírgula e regista o filtro Jinja `quantidade`.
- `app/static/css/pipe.css`: regras de controlos para o Inventário, estados sem opacidade global e atalhos de configuração.
- `app/static/sw.js`: cache `pipe-v5`.
- `app/templates/base.html`: cache-buster CSS `v=9`.
- `app/templates/inventario/_navegacao.html`: remove o estado activo de Início.
- `app/templates/inventario/inicio.html`: atalho “Ver histórico” aponta para o histórico global.

## Lotes pendentes

- **Lote A:** aplicar a formatação única em todos os templates; completar/verificar estilos e acessibilidade; acrescentar testes; executar testes focados e suite completa; rever e criar commit do lote.
- **Lote B:** cartões mobile de variantes, navegação inferior, safe area e testes de estrutura.
- **Lote C:** bloqueio de entrega sem stock no servidor/UI; coerência entre contagem “em falta” e filtro esgotado; testes.
- Suite completa depois de cada lote, commits locais pequenos e commit final por lote ainda pendentes.
- Screenshots headless ainda não foram tentadas nesta retoma.
- Não foi criado relatório visual/checklist final nem preparada instrução de deploy/rollback.

## Verificações

A suite do baseline `a087374` tinha passado num worktree limpo: **415 passed, 3134 avisos em 61,26 s**. Esta validação antecede as alterações parciais acima; ainda não valida o estado actual.
