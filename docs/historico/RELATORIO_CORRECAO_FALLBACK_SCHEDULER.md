# PIPE — Relatório da correção: fallback de agendamento inválido

**Data:** 2026-12-06
**Base:** `0ab0f40` (Bloco 2 por submeter)
**Âmbito:** `app/tasks/scheduler.py` (`_registar_job`) e `tests/test_tasks_scheduler_reconfigurar.py`.

## Ficheiros alterados

| Ficheiro | Estado |
| --- | --- |
| `app/tasks/scheduler.py` | Modificado (`_registar_job`) |
| `tests/test_tasks_scheduler_reconfigurar.py` | Modificado (+6 testes) |
| `RELATORIO_CORRECAO_FALLBACK_SCHEDULER.md` | Criado (relatório) |

## Comportamento implementado

Em `_registar_job()` (`app/tasks/scheduler.py`):

- A verificação `activa=False` continua a ocorrer **antes** da conversão do override (linhas 82-85).
- O agendamento original (`spec.agendamento`) mantém-se como valor inicial (linha 87).
- Se a conversão do override falhar (`TypeError`/`ValueError`, que inclui `ErroAgendamento` e `JSONDecodeError`):
  - regista o erro com `logger.exception` e o `task_id`;
  - indica que o override foi ignorado e que se usará o agendamento original (se existir);
  - repõe `agendamento = spec.agendamento`;
  - prossegue o fluxo normal de registo.
- Se o agendamento original for `None`, não cria job (linhas 97-99).
- Override válido mantém o comportamento atual.
- `recarregar_tudo()` reutiliza `_registar_job()`, pelo que beneficia da mesma regra; com `replace_existing=True`, um override que passe de válido a inválido faz o job personalizado ser substituído pelo agendamento original.

## Testes acrescentados (6)

1. `test_fallback_override_invalido_no_arranque` — fallback para o original no arranque.
2. `test_fallback_override_invalido_em_runtime` — override válido → inválido; `recarregar_tudo()` substitui pelo original.
3. `test_desativada_com_override_invalido_continua_sem_job` — `activa=False` + override inválido → sem job.
4. `test_override_valido_continua_a_funcionar` — override válido usa o override.
5. `test_original_inexistente_nao_cria_job` — override inválido + `spec.agendamento=None` → sem job.
6. `test_log_regista_tarefa_e_indicacao_de_fallback` — log contém `task_id`, "override" e "original".

## Testes executados e resultados reais

| Comando | Resultado |
| --- | --- |
| `python3 -m pytest tests/test_tasks_scheduler_reconfigurar.py -q` | **18 passed** |
| `python3 -m pytest tests/test_tasks_runtime.py tests/test_tasks_schedules.py tests/test_tasks_registry.py tests/test_tasks_models.py tests/test_tasks_agendamento.py -q` | **115 passed** |
| `git diff --check` | Limpo |

## Riscos / notas

- O fallback mantém a tarefa a correr, mas o override inválido só fica visível no log (ERROR + traceback); não há sinal persistente.
- `para_trigger()` continua não protegido (fora do âmbito); falha aí propaga-se (crash visível), improvável após validação de `agendamento_de_dict()`.
- Sem alterações a persistência, modelos, esquema, worker, polling, executor ou autorização.

## Restrições respeitadas

- Não foram modificados `worker.py`, `polling.py`, `executor.py` ou autorização.
- Não foram alteradas persistência, modelos ou esquema.
- Não foram alteradas rotas ou templates.
- Não foram executados comandos Docker; produção intacta; contentores não reiniciados.
- `PIPE_TASKS_ARMADO` inalterado; nenhuma tarefa ativada.
- Sem commit e sem push.