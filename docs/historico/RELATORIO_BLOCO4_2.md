# PIPE — Relatório do Bloco 4.2: Guardar configuração do agendamento

**Data:** 2026-12-07
**Base:** `d7404e2` + alterações locais aprovadas dos Blocos 4.0 e 4.1 (incl. correção do registry)
**Âmbito:** `app/admin/tarefas_agendadas.py`, `tests/test_tarefas_agendadas.py`.

## Ficheiros alterados

| Ficheiro | Estado |
| --- | --- |
| `app/admin/tarefas_agendadas.py` | Modificado — import `configurar_agendamento`, helper `_parse_versao_esperada`, rota `POST /tarefas-agendadas/<task_id>/configurar` |
| `tests/test_tarefas_agendadas.py` | Modificado — +10 testes do Bloco 4.2 |

Sem alterações a templates, scheduler, polling, worker, executor, autorização, TaskQueue, esquema ou `PIPE_TASKS_ARMADO`.

## Implementação

**Rota** `POST /admin/tarefas-agendadas/<task_id>/configurar` com `@login_required` + `@admin_required`, proteção CSRF global mantida.

Fluxo:
1. `_carregar_registry()` — falhas de descoberta propagam (não são ocultadas).
2. `spec is None` (tarefa inexistente/órfã no registry) → flash + redirect, sem escrita. Distinta de falha de descoberta (sem `except` genérico que confunda as duas).
3. `versao_esperada`: validação explícita — aceita apenas int não negativo ou string só com dígitos; rejeita booleano, float, negativo, vazio, não-dígitos (incl. `1.5`).
4. `agendamento`: `json.loads`; erro de JSON ou não-dict → flash, sem escrita.
5. Persistência **exclusivamente** via `configurar_agendamento(task_id, agendamento_dict, versao_esperada, responsavel=current_user.username, origem='web', motivo=...)`. O serviço abre a sua própria sessão, faz commit em sucesso e rollback em exceção.
6. `except ValueError` (validação/conflito de versão, `ErroAgendamento`) → flash claro + redirect; config anterior intacta (rollback do serviço). Outros `Exception` propagam.
7. Sucesso → flash de confirmação + redirect para o detalhe.

## Testes acrescentados (10)

1. `test_configurar_agendamento_sucesso` — POST válido → 200 (detalhe), mensagem de sucesso, config persistida (versão 0).
2. `test_configurar_nao_admin_rejeitado` — não-admin → 403/302.
3. `test_configurar_rejeita_sem_csrf` — CSRF ativo, sem token → 400.
4. `test_configurar_versao_desatualizada_sem_alteracao` — versão 99 ≠ versão 0 → erro, config e auditoria inalteradas.
5. `test_configurar_versao_invalida` — `abc`, `-1`, `1.5`, `''` → erro, sem escrita.
6. `test_configurar_tarefa_inexistente_registry` — tarefa não no registry → rejeitada, sem escrita.
7. `test_configurar_agendamento_invalido` — JSON malformado / não-dict → erro, sem escrita.
8. `test_configurar_falha_inesperada_propaga` — serviço lança `RuntimeError` → exceção propagada.

## Resultados reais

| Comando | Resultado |
| --- | --- |
| `pytest tests/test_tarefas_agendadas.py tests/test_tasks_agendamento.py tests/test_tasks_models.py tests/test_tasks_authorization.py -q` | **134 passed** |
| `git diff --check` | Limpo |

## Restrições respeitadas

Sem alterações de esquema/migrations; sem Docker/produção; sem reiniciar contentores; `PIPE_TASKS_ARMADO` inalterado; tarefas não ativadas; sem commit/push; Blocos 4.3/4.4 não implementados.

## Decisões / notas

- A mensagem flash só é visível ao seguir o redirect (página de detalhe); os testes usam `follow_redirects=True` para validá-la.
- `current_user.username` é o identificador usado nos restantes registos de auditoria (confirmado em `app/auth/models.py`).
- A rota não escreve diretamente em `task_config`: toda a persistência passa por `configurar_agendamento()`.

Aguardo revisão técnica antes de avançar para o Bloco 4.3.