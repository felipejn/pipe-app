# Relatório — Bloco 1: Serviço de agendamento (Fase 2)

**Repositório:** `/home/felipejn/pipe`  
**Branch:** `main` — commit base `d345c10`  
**Data:** 2026-12-06  
**Estado:** implementação concluída, sem commit nem push (à espera de revisão)

---

## 1. Implementação realizada

Foram criados dois ficheiros, sem alterar qualquer código existente:

| Ficheiro | Descrição |
|----------|-----------|
| `app/tasks/agendamento.py` | Serviço de gestão dinâmica de agendamentos |
| `tests/test_tasks_agendamento.py` | Testes do serviço (20 casos) |

### Funções implementadas

| Função | Assinatura | Responsabilidade |
|--------|-----------|------------------|
| `obter_config_tarefa(sessao, task_id)` | `(Session, str) -> TaskConfig or None` | Lê `TaskConfig` de `task_config`. Sessão do chamador. |
| `configurar_agendamento(*, ...)` | `(task_id, agendamento_dict, activa, timeout_s, tentativas_max, responsavel, origem, motivo) -> (TaskConfig, bool)` | Valida `task_id` no registry + `agendamento_dict` via `agendamento_de_dict()`. Chama `configurar_config()`. Sessão própria com commit/rollback/close. |
| `repor_configuracao(*, ...)` | `(task_id, responsavel, origem, motivo) -> (TaskConfig, bool)` | Remove override (`agendamento=NULL`, `activa` do `TaskSpec`, `timeout_s=None`, `tentativas_max=None`) via `configurar_config()`. Sessão própria. |
| `configuracao_efetiva(task_id)` | `(str) -> dict` | Devolve agendamento efetivo: override personalizado, `TaskSpec.agendamento` do registry, ou valores por defeito. Sessão própria (leitura). |
| `listar_configuracoes(sessao)` | `(Session) -> list[dict]` | Lista todas as tarefas do registry **e** os registos órfãos de `task_config` (task_id ausente do registry), com estado efetivo. Sessão do chamador (leitura). |

---

## 2. Decisões técnicas

### Ciclo de vida da sessão SQLAlchemy

- `configurar_agendamento`, `repor_configuracao` e `configuracao_efetiva` abrem a **própria sessão** via `models.obter_sessao()`.
- **Commit:** o serviço faz `sessao.commit()` em sucesso (funções que escrevem).
- **Rollback:** o serviço faz `sessao.rollback()` em exceção.
- **Fecho:** `sessao.close()` num bloco `finally`, sempre executado.
- `configurar_config()` permanece **inalterada**: não faz commit (apenas `flush` + `expire`).
- `listar_configuracoes()` recebe sessão do chamador, apenas leitura, não fecha nem faz commit.

Este padrão é compatível com `obter_sessao()` (`models.py:428` — `sessionmaker(..., expire_on_commit=False)`, sessão sem transação SQLite prévia) e com os padrões existentes em `app/admin/tarefas_agendadas.py` e `app/tasks/jobs/backup_bd.py`.

### Serialização de agendamentos

- Entrada: `agendamento_dict` (dict) → `agendamento_de_dict()` valida → `Agendamento` → `agendamento_para_dict()` → `json.dumps()` → string JSON armazenada em `TaskConfig.agendamento` (coluna `Text`).
- Leitura: `json.loads(config.agendamento)` → dict.
- Validação de `task_id`: `registry.obter_task()` levanta `ErroRegisto` para IDs desconhecidos.

### Preservação de versionamento e auditoria (Fase 1)

Toda a escrita passa por `configurar_config()`, que:
- Incrementa `versao` apenas em alterações efetivas.
- Grava auditoria em `TaskQueueAudit` na mesma sessão (sem commit).
- Faz `rollback` integral se a auditoria falhar.
- Usa `UPDATE ... WHERE versao = :versao_lida` para prevenir lost updates.
- O serviço `agendamento.py` não duplica esta lógica.

---

## 3. Testes executados e resultados

### `tests/test_tasks_agendamento.py` — 20 testes, todos a passar

| Teste | Resultado |
|-------|-----------|
| `test_obter_config_tarefa_devolve_none_quando_nao_existe` | PASS |
| `test_obter_config_tarefa_devolve_config_existente` | PASS |
| `test_configurar_agendamento_valido_cria_versao_zero` | PASS |
| `test_configurar_agendamento_atualiza_e_incrementa_versao` | PASS |
| `test_configurar_agendamento_task_id_inexistente_lanca_erro_registo` | PASS |
| `test_configurar_agendamento_agendamento_invalido_lanca_erro_agendamento` | PASS |
| `test_configurar_agendamento_sessao_fechada_apos_excecao` | PASS |
| `test_repor_configuracao_remove_override_e_recupera_spec` | PASS |
| `test_repor_configuracao_task_id_inexistente_lanca_erro_registo` | PASS |
| `test_repor_configuracao_sem_override_nao_altera` | PASS |
| `test_configuracao_efetiva_sem_override_devolve_spec` | PASS |
| `test_configuracao_efetiva_com_override_devolve_personalizado` | PASS |
| `test_configuracao_efetiva_tarefa_desativada_indica_activa_false` | PASS |
| `test_configuracao_efetiva_task_id_inexistente_lanca_erro_registo` | PASS |
| `test_configurar_agendamento_versao_incrementa_sequencial` | PASS |
| `test_configurar_agendamento_propaga_value_error_configurar_config` | PASS |
| `test_listar_configuracoes_devolve_todas_as_tarefas` | PASS |
| `test_listar_configuracoes_inclui_override` | PASS |
| `test_listar_configuracoes_inclui_registo_orfao` | PASS |
| `test_listar_configuracoes_nao_duplica_tarefa_registada` | PASS |

### `tests/test_tasks_models.py` — 37 testes de regressão, todos a passar

Todos os 37 testes existentes da Fase 1 continuam a passar (sem regressões).

### `git diff --check`

Passou sem erros (exit code 0).

---

## 4. Limitações ou problemas encontrados

1. **Teste de concorrência via threads:** O teste original de "duas alterações concorrentes" não funciona através do serviço porque `configurar_agendamento` abre sessão própria e lê sempre a versão atual da BD, não permitindo criar um cenário de versão desatualizada. A proteção contra lost update está em `configurar_config()` (já testada com threads em `test_tasks_models.py::test_configurar_config_concorrencia_sem_lost_update_concorrente`). Substituído por teste de incremento sequencial de versão + teste de propagação de `ValueError` via mock.

2. **Suite completa de testes:** A execução de `pytest tests/` mostrou falhas em vários ficheiros de teste. Estas falhas são pré-existentes (não foram causadas pelas alterações do Bloco 1, que apenas adiciona ficheiros novos sem modificar existentes). Não foram investigadas pois estão fora do âmbito do Bloco 1.

---

## 4-A. Correção final — registos órfãos em `listar_configuracoes()`

**Problema:** a versão inicial de `listar_configuracoes()` iterava apenas `registry.listar_tasks()`, ignorando registos de `task_config` cujo `task_id` já não existe no registry.

**Correção aplicada (apenas em `app/tasks/agendamento.py`):**
- Importado `select` (`from sqlalchemy import select`).
- Após o ciclo sobre o registry, calcula `task_ids_registry = {spec.id for spec in tarefas}` e consulta `select(models.TaskConfig).where(~models.TaskConfig.task_id.in_(task_ids_registry))`.
- Guarda para `task_ids_registry` vazio (nessa situação seleciona todos os `task_config`).
- Cada órfão é anexado com o mesmo contrato dos restantes itens (`nome='Não registada no código atual'`, `categoria=''`, `tem_config=True`, `fonte` derivada de `agendamento`).

**Testes acrescentados (em `tests/test_tasks_agendamento.py`):**
- `test_listar_configuracoes_inclui_registo_orfao` — cria um `task_config` órfão via `models.guardar_config()` (que não valida o registry) e confirma que aparece na listagem com os dados corretos.
- `test_listar_configuracoes_nao_duplica_tarefa_registada` — tarefa presente no registry e em `task_config` aparece uma só vez.

**Resultado final da verificação:**
- `pytest tests/test_tasks_agendamento.py tests/test_tasks_models.py` → **57 passed** (20 + 37), 0 falhas.
- `git diff --check` → limpo (exit 0).
- Suite completa **não** reexecutada, conforme instruções.

---

## 5. Confirmação das restrições respeitadas

| Restrição | Status |
|-----------|--------|
| Não alterar `scheduler.py`, `worker.py`, `polling.py` | Respeitado |
| Não alterar rotas, templates ou outros módulos | Respeitado |
| Não criar tabelas nem migrations | Respeitado |
| Não executar comandos Docker | Respeitado |
| Não reiniciar serviços ou contentores | Respeitado |
| Não alterar produção | Respeitado |
| Não alterar `PIPE_TASKS_ARMADO` | Respeitado |
| Não ativar tarefas | Respeitado |
| Não fazer commit nem push | Respeitado (pendente de revisão) |
| `configurar_config()` inalterada | Respeitado |
| Apenas `app/tasks/agendamento.py` e `tests/test_tasks_agendamento.py` alterados/criados | Respeitado |

---

## 6. Próximos passos

Aguardar revisão do relatório antes de avançar para o Bloco 2 (`SchedulerTarefas` em `app/tasks/scheduler.py`). Após aprovação, fazer commit e push dos dois ficheiros novos.
