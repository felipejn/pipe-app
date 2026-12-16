# PIPE — Relatório da correção: falha de registry não ocultada (Bloco 4.1)

**Data:** 2026-12-07
**Base:** `d7404e2` + Bloco 4.0/4.1 locais
**Âmbito:** `app/admin/tarefas_agendadas.py`, `tests/test_tarefas_agendadas.py`.

## Alteração

`_carregar_registry()` deixou de engolir falhas:
```python
def _carregar_registry() -> dict:
    registry.descobrir()   # propaga; nao ocultar
    return {spec.id: spec for spec in registry.listar_tasks()}
```
- Removido o `try/except Exception: pass`.
- A rota mantém `except Exception: sessao.rollback(); raise` (rollback + propagação) e `finally: sessao.close()`.
- Sem alterações a autorização, TaskQueue, scheduler ou polling.

## Testes acrescentados (3)
1. `test_carregar_registry_propaga_falha_descobrir` — `_carregar_registry()` propaga a excepção.
2. `test_listagem_nao_devolve_200_quando_descobrir_falha` — a rota nunca devolve 200.
3. `test_rota_faz_rollback_e_propaga_em_falha_registry` — confirma `rollback()` e `close()` na falha.

## Resultados reais
- `python3 -m pytest tests/test_tarefas_agendadas.py -q` → **31 passed**
- `git diff --check` → limpo

## Restrições
Sem alterar autorização/TaskQueue/scheduler/polling; sem funcionalidades novas; sem commit/push; sem Docker/produção; `PIPE_TASKS_ARMADO` inalterado.