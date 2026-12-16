# PIPE — Relatório do Bloco 4.0: Concorrência com versão esperada

**Data:** 2026-12-07
**Base:** `d7404e2` (Bloco 3, local, sem push)
**Âmbito:** `app/tasks/models.py`, `app/tasks/agendamento.py`, `tests/test_tasks_models.py`, `tests/test_tasks_agendamento.py`.

## Ficheiros alterados

| Ficheiro | Estado |
| --- | --- |
| `app/tasks/models.py` | Modificado — `versao_esperada` em `configurar_config()` + helper `_eh_colisao_chave_task_config()` |
| `app/tasks/agendamento.py` | Modificado — `versao_esperada` em `configurar_agendamento()` e `repor_configuracao()` |
| `tests/test_tasks_models.py` | Modificado — +9 testes |
| `tests/test_tasks_agendamento.py` | Modificado — +5 testes |

Sem alterações a `TaskQueue`, `TaskQueueAudit`, executor, autorização, scheduler ou esquema.

## Comportamento implementado

### `models.configurar_config()`
- Novo parâmetro `versao_esperada: Any = _NAO_ENVIADO`.
- **Sentinela `_NAO_ENVIADO`:** argumento omitido → comportamento anterior (versão lida da BD).
- **Validação:** `versao_esperada` fornecido tem de ser inteiro não negativo (`bool` rejeitado); caso contrário `ValueError` (antes de qualquer acesso ao registry/BD).
- **Actualização:** `UPDATE ... WHERE task_id=:id AND versao=:versao_esperada`; `rowcount == 0` → `ValueError` + `rollback` (config + auditoria revertidas).
- **Criação (linha ausente):** só `versao_esperada == 0`; `!= 0` → `ValueError`. Colisão de PK na criação (concorrência) → `IntegrityError` convertido em `ValueError` **apenas** quando `_eh_colisao_chave_task_config()` (mensagem `task_config.task_id` + unique/primary key); outros `IntegrityError` são re-levantados.
- **Atomicidade:** qualquer conflito faz rollback integral (config + auditoria).

### `agendamento.configurar_agendamento()` / `repor_configuracao()`
- Novo parâmetro `versao_esperada: Any = _NAO_ENVIADO`, propagado a `configurar_config()`.
- Mantêm `commit` em sucesso, `rollback` em exceção, `close` em `finally`.

## Testes acrescentados (14)

`tests/test_tasks_models.py`:
1. `test_configurar_config_versao_esperada_correta`
2. `test_configurar_config_versao_esperada_desatualizada` (sem alterar config/auditoria)
3. `test_configurar_config_criacao_versao_esperada_zero`
4. `test_configurar_config_criacao_versao_esperada_nao_zero`
5. `test_configurar_config_criacao_concorrente_colisao_pk` (sem auditoria)
6. `test_configurar_config_integridade_outra_repropaga`
7. `test_configurar_config_versao_esperada_invalida` (parametrizado: -1, 1.5, '1', True)
8. `test_configurar_config_sem_versao_esperada_compatibilidade`

`tests/test_tasks_agendamento.py`:
9. `test_configurar_agendamento_versao_esperada_correta`
10. `test_configurar_agendamento_versao_esperada_desatualizada`
11. `test_repor_configuracao_versao_esperada_correta`
12. `test_repor_configuracao_versao_esperada_desatualizada`
13. `test_configurar_agendamento_sem_versao_esperada_compatibilidade`

## Resultados reais

| Comando | Resultado |
| --- | --- |
| `python3 -m pytest tests/test_tasks_models.py tests/test_tasks_agendamento.py -q` | **73 passed** |
| `python3 -m pytest tests/test_tasks_runtime.py tests/test_tasks_scheduler_reconfigurar.py tests/test_tasks_queue.py tests/test_tasks_authorization.py -q` | **85 passed** |
| `git diff --check` | Limpo |

## Limitações / notas

- A distinção de colisão de PK assenta na mensagem do `IntegrityError` do SQLite (`task_config.task_id` + unique/primary key); outros erros de integridade propagam.
- A protecção é atómica na operação de escrita; não altera o comportamento de chamadas antigas sem `versao_esperada`.
- Sem impacto em esquema/BD (apenas lógica de escrita).

## Restrições respeitadas

Sem alterar `TaskQueue`/`TaskQueueAudit`/executor/autorização/scheduler; sem esquema/migrations; sem Docker; produção intacta; sem commit/push; `PIPE_TASKS_ARMADO` inalterado; nenhuma tarefa ativada.