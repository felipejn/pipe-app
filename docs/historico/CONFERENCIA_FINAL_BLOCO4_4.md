# PIPE — Conferência final Bloco 4.4 (read-only)

**Data:** 2026-12-07  
**HEAD:** `d7404e2796d5d2a252630c7e3a781b11d1445dec` (branch `main`)  
**`origin/main`:** `cf3d451` → 1 commit à frente (Bloco 3, não empurrado)  
**Modo:** leitura apenas. Sem alterações, sem commit, sem push, sem deploy.

---

## Estado Git

```
 M app/admin/tarefas_agendadas.py
 M app/tasks/agendamento.py
 M app/tasks/models.py
 M app/templates/admin/tarefas_agendadas/detalhe.html
 M app/templates/admin/tarefas_agendadas/index.html
 M tests/test_tarefas_agendadas.py
 M tests/test_tasks_agendamento.py
 M tests/test_tasks_models.py
?? app/templates/admin/tarefas_agendadas/configurar.html
```

Ficheiros `.md` untracked: relatórios e planos dos blocos 1–4.4.

## Diff integral

O diff completo de `app/admin/tarefas_agendadas.py` e `tests/test_tarefas_agendadas.py` foi apresentado na conferência anterior. Inclui:

- **Bloco 4.0:** `versao_esperada`, sentinela `_NAO_ENVIADO`, guarda atómico, rollback completo.
- **Bloco 4.1:** listagem união registry ∪ task_config ∪ TaskQueue, detalhe, `_carregar_registry()` com propagação de falhas.
- **Bloco 4.2:** rota `POST /configurar`, `_parse_versao_esperada()`, teste órfão `task_config`.
- **Bloco 4.3:** rota `POST /repor`, motivo obrigatório, redirect para listagem em órfão.
- **Bloco 4.4:** rota `GET/POST /configurar`, template `configurar.html` com dois formulários independentes (Guardar/Repor), campos dinâmicos por tipo, correcção `ErroRegisto` antes de `ValueError`.

## Resultados

| Comando | Resultado |
|---------|-----------|
| `pytest tests/test_tarefas_agendadas.py tests/test_tasks_agendamento.py tests/test_tasks_models.py tests/test_tasks_authorization.py -q` | **158 passed** |
| `git diff --check` | Limpo |

## Confirmação de escopo

Não há alterações a executor, scheduler, polling, worker, autorização individual ou `PIPE_TASKS_ARMADO`.

**Não commitado, não empurrado.**
