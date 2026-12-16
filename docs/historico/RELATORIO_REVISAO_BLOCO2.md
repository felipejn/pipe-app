# PIPE — Relatório de revisão do Bloco 2 (auditoria read-only)

**Data:** 2026-12-06
**Âmbito:** comportamento do scheduler perante `task_config` com agendamento inválido no arranque e em runtime.
**Modo:** exclusivamente read-only. Nenhum ficheiro alterado.

## 1. Fluxo efetivo de arranque

1. `WorkerTarefas.inicializar()` — `app/tasks/worker.py:30-45`:
   - cria o esquema (`:37`), o `Executor` (`:38`), descobre tarefas (`registry.descobrir()`, `:39`), reconcilia órfãos (`:40`);
   - constrói `SchedulerTarefas` (`:41`) e chama `self.scheduler.carregar()` (`:42`).
2. `WorkerTarefas.iniciar_servicos()` — `worker.py:54-62`: inicia o poller (`:57`) e depois `self.scheduler.iniciar()` (`:59`).
3. `SchedulerTarefas.iniciar()` — `scheduler.py:216-241`: volta a chamar `carregar()` (`:219`), mas `_carregado` já é `True`, pelo que retorna imediatamente (`:122-123`). Não há duplo registo.
4. `SchedulerTarefas.carregar()` — `scheduler.py:120-128`:
   - lê os overrides com `_carregar_configs()` (`:125`, definido em `:50-57`);
   - para cada `spec` do registry chama `_registar_job(spec, configs.get(spec.id))` (`:126-127`).

## 2. Aplicação das configurações persistidas em `_registar_job()`

`scheduler.py:75-118`:

- `:82` — `activa` vem de `config.activa` se existir override, caso contrário de `spec.activa`.
- `:83-85` — se `activa=False`, remove o job e retorna.
- `:87` — `agendamento` começa por ser o `spec.agendamento` (original do registry).
- `:88-95` — se existe override (`config.agendamento`), tenta `agendamento_de_dict(json.loads(...))`:
  - em caso de `(TypeError, ValueError)` — que inclui `json.JSONDecodeError` e `ErroAgendamento` (subclasse de `ValueError`, `schedules.py:30`) — faz `logger.exception(...)` (`:93-94`) e **retorna** (`:95`).
- `:97-99` — se o agendamento efetivo for `None`, remove o job e retorna.
- `:102` — `para_trigger(agendamento, fuso=FUSO_PADRAO)`; **não** está protegido por `try/except` nesta função.
- `:103-118` — `add_job(..., replace_existing=True)`.

## 3. Comportamento em arranque inicial

**Caso A — override inválido (JSON malformado ou parâmetros inválidos):**
- A falha é capturada em `:92`; o job **não é registado**.
- **Não** há fallback para o `TaskSpec.agendamento`: a função retorna em `:95` antes de `:97`.
- O job anterior (se existisse) **não é removido** — o retorno ocorre antes de qualquer `remove_job`/`add_job`.
- O erro é registado com `logger.exception` (nível ERROR, com traceback) em `:93-94`.

**Caso B — `para_trigger()` falha (improvável, mas possível):**
- Não é capturado em `_registar_job`; propaga-se para `carregar()` → `inicializar()` → `WorkerTarefas.executar()` (`worker.py:87-93`).
- O worker **termina com traceback** (não é silencioso). O `finally` executa `encerrar()` (`worker.py:92-93`).
- Nota: `agendamento_de_dict()` já valida o agendamento (incluindo `CronTrigger.from_crontab` para `cron`, `schedules.py:98-115`), pelo que a probabilidade de `para_trigger` falhar após validação é baixa.

**Caso C — `_converter_agendamento()`:**
- Só é usado por `reconfigurar()` (`scheduler.py:151`), **não** por `carregar()`. No arranque a conversão é feita diretamente por `agendamento_de_dict()` (`:90`).

## 4. Visibilidade do erro

- O caminho de override inválido usa `logger.exception` (ERROR + traceback) — visível com a configuração por omissão do worker (`logging.basicConfig(level=LOG_LEVEL or 'INFO')`, `worker.py:96-99`).
- Se `LOG_LEVEL` for definido para `CRITICAL`, a mensagem seria suprimida; com o default `INFO` é visível.
- Não existe métrica, alerta ou estado persistente que sinalize a tarefa afetada; a única evidência é a linha de log.

## 5. Comportamento em `recarregar_tudo()` (runtime)

`scheduler.py:184-203`:
- Remove jobs de tarefas fora do registry (`:195-200`).
- Re-regista cada `spec` com `_registar_job()` (`:202-203`), pelo que o comportamento é **idêntico** ao do arranque:
  - override inválido → `logger.exception` e retorno, **sem fallback**;
  - o job existente **permanece intacto** (não é removido), pois o retorno em `:95` é anterior a qualquer remoção;
  - `para_trigger` não protegido → propaga-se (em runtime, `recarregar_tudo` é chamado por quem o invocar; não há try/except no scheduler).

## 6. Avaliação do risco operacional

- **Risco real de execução silenciosa em falta:** uma tarefa com override inválido fica **sem job agendado** no arranque, sem fallback para o agendamento original. A única pista é um log ERROR. Em produção, se os logs não forem monitorizados, a tarefa pode simplesmente deixar de correr.
- **Não há inconsistência do scheduler:** o scheduler não fica meio-registado; ou regista o job válido, ou não regista e loga. O `para_trigger` não protegido é a única via de falha "dura" (crash), que é visível.
- **Sem duplicação nem jobs órfãos:** `recarregar_tudo` remove jobs de tarefas não registadas e re-regista com `replace_existing=True`.
- **Impacto limitado:** o override inválido resulta de corrupção/edição manual; não é um estado normal.

## 7. Recomendação

Recomendo **implementar fallback para o `TaskSpec.agendamento`** quando o override persistido for inválido, em vez de manter o comportamento actual, pelos seguintes motivos:

1. **Disponibilidade:** uma configuração inválida não deve silenciar uma tarefa que tem agendamento original válido.
2. **Consistência com a intenção:** o override é uma tentativa de alteração; se é inutilizável, o agendamento original é a melhor aproximação segura.
3. **Visibilidade reforçada:** manter `logger.exception`/WARNING a indicar que o override foi ignorado e qual o agendamento reposto.

Implementação sugerida (mínima, em `_registar_job`, `scheduler.py:88-95`): em caso de falha de conversão, registar o erro e **não** retornar; deixar `agendamento` com o valor de `spec.agendamento` (já atribuído em `:87`) e prosseguir para `:97`. Se `spec.agendamento` também for `None`, o job é removido/ausente (comportamento actual).

Alternativa a considerar se a prioridade for **não mascarar** o problema: manter o comportamento actual, mas acrescentar um sinal persistente (ex.: estado na BD ou contador) para que a tarefa sem job seja detectável sem depender de logs.

**Nota de âmbito:** esta auditoria não alterou ficheiros. A recomendação acima é uma proposta; a sua implementação carece de aprovação explícita e de plano próprio.