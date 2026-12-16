# PIPE — Relatório do Bloco 2: Scheduler dinâmico

**Data:** 2026-12-06
**Branch:** `main`
**Commit base:** `0ab0f40`

## Alterações realizadas

Implementada a reconfiguração dinâmica de jobs do APScheduler em `SchedulerTarefas`, sem alterar o ciclo de vida, o executor ou a persistência.

1. `reconfigurar(task_id, agendamento=None, activa=True, timeout_s=None, tentativas_max=None)`
   - `activa=False`: remove o job, se existir.
   - `activa=True` com agendamento personalizado (dict ou `Agendamento`): substitui o job.
   - `activa=True` com `agendamento=None`: repõe o `TaskSpec.agendamento` do registry.
   - Constrói e valida o trigger **antes** de tocar no job existente; configuração inválida mantém o job anterior intacto.
   - Preserva `coalesce=True`, `max_instances=1`, `misfire_grace_time=60`, `id=task:{task_id}` e os `kwargs` de `timeout_s`/`tentativas_max`.
   - Não persiste em `task_config` (a persistência continua a ser responsabilidade de `app.tasks.agendamento`).

2. `obter_proxima_execucao(task_id)`
   - Devolve `next_run_time` do job existente; `None` se não existir.

3. `recarregar_tudo()`
   - Reaplica as configurações persistidas de todas as tarefas.
   - Remove jobs de tarefas que já não estejam registadas.
   - Reutiliza `_registar_job()` (idempotente, com `replace_existing=True`), evitando duplicação.

Refactorização: extraídos `_carregar_configs()`, `_converter_agendamento()`, `_remover_job()` e `_registar_job()`, comuns a `carregar()`, `reconfigurar()` e `recarregar_tudo()`.

## Ficheiros modificados/criados

| Ficheiro | Estado |
| --- | --- |
| `app/tasks/scheduler.py` | Modificado (162 inserções, 41 remoções) |
| `tests/test_tasks_scheduler_reconfigurar.py` | Criado (12 testes) |

## Decisões técnicas

- **Validação antes da mutação:** `para_trigger()` é chamado antes de `add_job`/`remove_job`, garantindo que um agendamento inválido não deixa o scheduler em estado inconsistente.
- **`replace_existing=True` em runtime:** o teste arranca o scheduler (`iniciar()`), pois o APScheduler só aplica `replace_existing` com o scheduler em execução; parado, os jobs ficam apenas pendentes e duplicariam.
- **Execuções em curso:** `remove_job`/`replace_existing` não cancelam a função já em execução; o teste `test_reconfigurar_nao_cancela_execucao_em_curso` confirma que a execução iniciada termina.
- **Reposição vs. desativação:** `agendamento=None` com `activa=True` recupera o agendamento do registry; `activa=False` remove o job — não há confusão entre ausência de override e tarefa desativada.
- **Config persistido inválido:** `_registar_job()` regista o erro e mantém o job existente (não remove), evitando perda de agendamento por dados corrompidos.
- **Sem duplicação:** `recarregar_tudo()` remove jobs órfãos e re-regista com `replace_existing=True`.

## Testes executados e resultados reais

| Comando | Resultado |
| --- | --- |
| `python3 -m pytest tests/test_tasks_scheduler_reconfigurar.py -q` | **12 passed** |
| `python3 -m pytest tests/test_tasks_runtime.py tests/test_tasks_schedules.py tests/test_tasks_registry.py tests/test_tasks_models.py tests/test_tasks_agendamento.py -q` | **115 passed** |
| `git diff --check` | Limpo |

Cobertura dos 12 testes: adição, substituição, remoção, reposição do agendamento original, próxima execução (existente/ausente/removido), agendamento inválido sem alterar o job, preservação de opções/kwargs, execução em curso após remoção, recarregamento sem duplicação, remoção de jobs não registados e aplicação de override persistido.

## Limitações ou problemas encontrados

- A suite completa não foi executada (âmbito aprovado: apenas testes relevantes do scheduler/tarefas).
- Avisos de depreciação do SQLAlchemy e cache do pytest sem permissões de escrita (ambiente), sem impacto.
- `replace_existing` não deduplica com o scheduler parado; mitigado arrancando o scheduler nos testes (comportamento real de runtime).

## Confirmação das restrições respeitadas

- Não foram alterados `worker.py`, `polling.py`, `executor.py` ou mecanismos de autorização.
- Não foram alteradas rotas ou templates.
- Não foram criadas tabelas nem migrations.
- Não foram executados comandos Docker nem reiniciados serviços/contentores.
- Não foi alterada produção nem `PIPE_TASKS_ARMADO`.
- Nenhuma tarefa foi ativada.
- Não foi feito commit nem push.