# Relatório — estado do refactor do Inventário

**Branch:** `refactor/inventario-frontend`  
**Último commit:** `a087374 chore(inventario): versiona templates e testes de início, stock, operações e correção`  
**Alterações locais:** seis ficheiros modificados (`routes.py`, `pipe.css`, `sw.js`, `base.html`, `inventario/_navegacao.html`, `inventario/inicio.html`). Sem commit/push das alterações parciais.

## Suite no estado actual

`pytest -q tests/test_inventario*.py`: **414 passed, 1 failed** (3136 avisos, 60,09 s).

Falhou `test_inicio_apresenta_as_quatro_tarefas_e_a_nova_navegacao`: a alteração removeu o `aria-current="page"` esperado no painel inicial. As alterações parciais permanecem sem commit e precisam de correcção antes de criar checkpoint.

## Âmbito ainda pendente

Não foram concluídos os Lotes A, B ou C. O resultado de teste acima valida apenas o estado parcial actual. Não foi feito push.
