# PIPE — Relatório do Bloco 4.1: Listagem e detalhe da configuração de agendamentos

**Data:** 2026-12-07
**Base:** `d7404e2` + alterações locais aprovadas do Bloco 4.0
**Âmbito:** `app/admin/tarefas_agendadas.py`, `app/templates/admin/tarefas_agendadas/index.html`, `.../detalhe.html`, `tests/test_tarefas_agendadas.py`.

## Ficheiros alterados (4.1)

| Ficheiro | Estado |
| --- | --- |
| `app/admin/tarefas_agendadas.py` | Modificado — `listar()` (união) + `detalhe()` (sem TaskQueue) + helpers |
| `app/templates/admin/tarefas_agendadas/index.html` | Modificado — colunas Agendamento / Próxima execução (read-only) |
| `app/templates/admin/tarefas_agendadas/detalhe.html` | Modificado — guards `registo`, bloco Agendamento read-only |
| `tests/test_tarefas_agendadas.py` | Modificado — +7 testes |

Sem alterações a `scheduler.py`, `polling.py`, `worker.py`, `executor.py`, autorização, `TaskQueue`, `TaskQueueAudit` ou esquema. Sem endpoints POST novos.

## Comportamento implementado

### Contextos separados
- **Agendamento:** exige apenas tarefa no registry (`_carregar_registry()`).
- **Autorização:** continua a exigir linha na `TaskQueue` (rotas POST inalteradas, `_obter_contexto_tarefa`).

### `listar()` — união registry ∪ task_config ∪ TaskQueue
- Ids = `set(specs) | set(configs) | set(filas)`; itens por id (sem duplicados).
- Tarefas sem registry → `nome = 'Não registada no código atual'`, sem edição.
- Campos por item: `tem_registry`, `tem_task_queue`, `autorizacao`, `estado_operacional`, `tem_config`, `agendamento_resumo`, `origem`, `activa`, `versao`, `proxima_execucao`, `estado_proxima`.

### `detalhe()` — tarefa registada sem TaskQueue
- 404 só quando ausente do registry **e** da TaskQueue.
- `tem_registry` / `tem_task_queue` controlam a apresentação; ações de autorização só com `tem_task_queue and tem_registry and not eh_sistema`.
- Órfãos (TaskQueue sem registry) visíveis, read-only.

### `_agendamento_efetivo(config, spec)` — próxima execução local
- Cálculo **local** (sem worker) com `para_trigger(agg, FUSO_PADRAO)` + `get_next_fire_time(None, now(Europe/Lisbon))`.
- Quatro estados: `desativada` (activa=False) · `sem_agendamento` (sem override e `spec.agendamento=None`) · `invalida` (override inválido) · `agendada`.

## Testes acrescentados (7)
1. `test_listagem_uniao_sem_duplicados`
2. `test_listagem_tarefa_registada_sem_taskqueue`
3. `test_detalhe_tarefa_registada_sem_taskqueue` (sem ações de autorização)
4. `test_detalhe_registo_orphan_read_only`
5. `test_detalhe_estados_agendamento` (4 estados)
6. `test_detalhe_proxima_execucao_e_timezone` (Europe/Lisbon)
7. (reaproveita fixtures existentes)

## Resultados reais

| Comando | Resultado |
| --- | --- |
| `python3 -m pytest tests/test_tarefas_agendadas.py -q` | **28 passed** |
| `python3 -m pytest tests/test_tarefas_agendadas.py tests/test_tasks_agendamento.py tests/test_tasks_models.py tests/test_tasks_authorization.py -q` | **123 passed** |
| `git diff --check` | Limpo |

## Decisões / notas

- Ajustes de template **mínimos e read-only** (necessários para o detalhe funcionar sem TaskQueue e mostrar o estado do agendamento); o formulário de edição fica para 4.4.
- A listagem passa a incluir tarefas do registry sem TaskQueue e órfãos da TaskQueue.
- `PIPE_TASKS_ARMADO`, autorização e executor inalterados.

## Restrições respeitadas

Sem alterar esquema/migrations; sem Docker/produção; sem reiniciar contentores; `PIPE_TASKS_ARMADO` inalterado; tarefas não ativadas; sem commit/push; blocos 4.2/4.3/4.4 não implementados.