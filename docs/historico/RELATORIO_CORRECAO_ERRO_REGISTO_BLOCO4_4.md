# PIPE — Relatório: Correcção ErroRegisto vs Conflito de Versão (Bloco 4.4)

**Data:** 2026-12-07  
**HEAD:** `d7404e2796d5d2a252630c7e3a781b11d1445dec` (branch `main`)  
**Modo:** correcção aplicada, sem commit, sem push, sem deploy, sem Docker.

---

## O que foi corrigido

Na rota POST `/admin/tarefas-agendadas/<task_id>/configurar`, o bloco `except ErroRegisto` foi adicionado **antes** do `except ValueError`. Assim, um `ErroRegisto` (tarefa inexistente no registry, condição de corrida) nunca é interpretado incorretamente como "conflito de versão".

Antes:
```python
except ErroAgendamento as erro:
    ... conflito=False ...
except ValueError as erro:
    # Conflito de versão: atualizar versão esperada para a persistida.
    ...
```

Depois:
```python
except ErroAgendamento as erro:
    ... conflito=False ...
except ErroRegisto as erro:
    # Tarefa não registada no registry (condição de corrida): não é conflito
    # de versão. Preservar versão original e não atualizar a versão esperada.
    ... conflito=False, versao_esperada=versao_esperada ...
except ValueError as erro:
    # Conflito de versão: atualizar versão esperada para a persistida.
    ...
```

## Teste acrescentado

`test_configurar_erro_registo_nao_entra_em_conflito`:
- Faz patch de `configurar_agendamento` para lançar `ErroRegisto`.
- Verifica que a resposta é HTTP 200 (render direto).
- Verifica que **não** aparece "Conflito de versão".
- Verifica que `versao_esperada` permanece `"0"` (não atualizada).
- Verifica que a config persistida está inalterada (versão 0, hora 7).

## Resultados dos testes

| Comando | Resultado |
|---------|-----------|
| `pytest tests/test_tarefas_agendadas.py -q` | **63 passed** |
| `pytest tests/test_tarefas_agendadas.py tests/test_tasks_agendamento.py tests/test_tasks_models.py tests/test_tasks_authorization.py -q` | **158 passed** |
| `git diff --check` | Limpo |

## Ficheiros alterados

- `app/admin/tarefas_agendadas.py` — adição do `except ErroRegisto`.
- `tests/test_tarefas_agendadas.py` — +1 teste.

Sem alterações a serviços, modelos, formulários ou qualquer outra funcionalidade. Sem alteração a `PIPE_TASKS_ARMADO` nem autorizações.

**Não commitado, não empurrado.**
