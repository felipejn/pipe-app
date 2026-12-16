# PIPE — Plano de correção pontual Bloco 4.1: erro no carregamento do registry

**Data:** 2026-12-07
**Base:** `d7404e2` + Bloco 4.0 (local) + Bloco 4.1 (local, por rever)
**Fase:** planeamento. Sem implementação.

## Problema

Em `app/admin/tarefas_agendadas.py`, `_carregar_registry()`:
```python
try:
    registry.descobrir()
except Exception:
    pass
```
Engole qualquer falha de `registry.descobrir()`. Uma falha real passa a ser indistinguível de "registry vazio" / "tarefa inexistente", e a listagem/detalhe mostrariam informação incompleta em silêncio.

## Correção proposta (mínima)

- Remover o `try/except` que engole o erro; chamar `registry.descobrir()` directamente, deixando a excepção **propagar**.
- A rota já tem `except Exception: sessao.rollback(); raise`; o Flask regista a excepção (500) — falha visível, sem dados incompletos.
- Não alterar autorização, TaskQueue, scheduler ou polling.

```python
def _carregar_registry() -> dict:
    registry.descobrir()  # propaga falhas; nao ocultar
    return {spec.id: spec for spec in registry.listar_tasks()}
```

## Ficheiros a alterar

1. `app/admin/tarefas_agendadas.py` — apenas `_carregar_registry()`.
2. `tests/test_tarefas_agendadas.py` — testes:
   - `_carregar_registry()` propaga a falha (patch `registry.descobrir` a lançar).
   - A rota não devolve 200 quando a descoberta falha.

## Resultado pretendido

Falha de descoberta → erro registado/propagado; listagem e detalhe nunca mostram estado incompleto silenciosamente.

## Restrições

Sem alterar autorização/TaskQueue/scheduler/polling; sem funcionalidades novas; sem commit/push; sem produção.