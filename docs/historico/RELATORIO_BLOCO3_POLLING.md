# PIPE — Relatório do Bloco 3: Polling dinâmico de `task_config`

**Data:** 2026-12-06
**Base:** `cf3d451`
**Âmbito:** `app/tasks/polling.py`, `app/tasks/worker.py`, `tests/test_tasks_polling_config.py`, `tests/test_tasks_runtime.py`.

## Ficheiros alterados

| Ficheiro | Estado |
| --- | --- |
| `app/tasks/polling.py` | Modificado — nova classe `PollerConfig` (+114 linhas) |
| `app/tasks/worker.py` | Modificado — ciclo de vida do poller (+13/−2) |
| `tests/test_tasks_polling_config.py` | Criado — 17 testes |
| `tests/test_tasks_runtime.py` | Modificado — 1 teste de integração (+16) |

Sem alterações a `scheduler.py`, `models.py`, `agendamento.py`, `executor.py`,
autorização, persistência, rotas ou templates. Sem tabelas nem migrations.

## Comportamento implementado

### `PollerConfig` (`app/tasks/polling.py`)
- **Intervalo default 15 s** (`intervalo_s`), thread dedicada `pipe-task-config-polling`.
- **Snapshot por fingerprint:** `{task_id: (versao, agendamento, activa, timeout_s,
  tentativas_max)}`. Não inclui `atualizado_em` (não depende de timestamps).
- **Deteção:** criação (chave nova), atualização (fingerprint difere), remoção (chave
  ausente) e recriação delete+create com `versao` reiniciada (fingerprint difere).
- **Sincronização inicial:** `sincronizar_inicial()` lê o snapshot **antes** do reload,
  executa `recarregar_tudo()` e só marca `_sincronizado = True` no sucesso, guardando o
  snapshot lido. Garante convergência sem janela de perda.
- **Falha inicial:** não marca sincronização, não guarda snapshot, propaga para o ciclo
  (que registra e retenta).
- **Sem reload sem alterações:** `verificar()` só chama `recarregar_tudo()` se o
  fingerprint difere.
- **Sessões curtas:** `_ler_snapshot()` abre sessão própria via `models.obter_sessao()`
  e fecha-a antes de qualquer reload (sem transação aberta durante o reload).
- **Erros temporários:** o ciclo captura `Exception`, registra com `logger.exception` e
  mantém o worker operacional.
- **Sem threads duplicadas:** `iniciar()` é idempotente (`ativo`).
- **Encerramento seguro (2 fases):** `encerrar()` faz `_parar.set()` →
  `join(timeout=join_timeout_s)` → se ainda viva, `logger.warning` + `join()` final.
  Nunca regressa com a thread viva.

### `WorkerTarefas` (`app/tasks/worker.py`)
- Novo parâmetro `intervalo_config_s=15.0`; `self.poller_config`.
- `inicializar()`: cria `PollerConfig` após `scheduler.carregar()`.
- `iniciar_servicos()`: inicia `poller_config` **depois** de `scheduler.iniciar()`.
- `encerrar()`: `poller_config.encerrar()` **antes** de `scheduler.encerrar()` — o
  scheduler só é encerrado com o poller morto (sem corridas).

### Segurança
O poller apenas lê `task_config` e solicita `scheduler.recarregar_tudo()`. Não executa
tarefas, não altera autorizações, `PIPE_TASKS_ARMADO`, categorias ou permissões; não
contorna o executor.

## Testes (17 + 1)

`tests/test_tasks_polling_config.py`:
1. `test_sincronizacao_inicial_faz_reload`
2. `test_sincronizacao_inicial_marca_snapshot_no_sucesso`
3. `test_falha_reload_inicial_nao_marca_e_retenta`
4. `test_falha_leitura_inicial_nao_marca_e_retenta`
5. `test_convergencia_alteracao_entre_carregar_e_snapshot`
6. `test_deteccao_criacao_de_config`
7. `test_deteccao_atualizacao_de_versao`
8. `test_deteccao_remocao_de_config`
9. `test_sem_alteracoes_nao_chama_recarregar`
10. `test_tabela_vazia_sem_alteracoes`
11. `test_erro_temporario_de_bd_nao_termina_worker`
12. `test_encerramento_junta_thread`
13. `test_nao_duplica_threads`
14. `test_nao_cancela_execucao_em_curso`
15. `test_recarregar_tudo_aplicado_com_scheduler_real`
16. `test_recriacao_mesma_versao_conteudo_diferente_detetada`
17. `test_encerramento_durante_reload_termina_antes_do_scheduler`

`tests/test_tasks_runtime.py`:
- `test_worker_encerra_poller_config_ao_terminar`.

## Resultados reais

| Comando | Resultado |
| --- | --- |
| `python3 -m pytest tests/test_tasks_polling_config.py -q` | **17 passed** |
| `python3 -m pytest tests/test_tasks_runtime.py tests/test_tasks_scheduler_reconfigurar.py tests/test_tasks_agendamento.py tests/test_tasks_models.py -q` | **100 passed** |
| `git diff --check` | Limpo |

## Notas / riscos

- A deteção por fingerprint não exige incremento de `versao`, cobrindo também alterações
  feitas por `guardar_config()` (legado) e recriações com `versao` reiniciada.
- O `join` final do encerramento é limitado na prática (reload limitado por
  `busy_timeout=5000` e operações em memória), mas a segurança tem prioridade: nunca se
  regressa com a thread viva.
- Sem impacto em BD/estado (apenas leituras + jobs APScheduler).

## Restrições respeitadas

Sem modificar `scheduler.py`/`models.py`/`agendamento.py`/`executor.py`; sem alterar
autorização/persistência; sem tabelas/migrations; sem rotas/templates; sem Docker; sem
reiniciar contentores; produção intacta; sem commit/push; `PIPE_TASKS_ARMADO` inalterado;
nenhuma tarefa ativada.