# PIPE — Teste pontual adicional Bloco 4.2: registo órfão em task_config

**Data:** 2026-12-07
**Base:** `d7404e2` + alterações locais aprovadas dos Blocos 4.0, 4.1 e 4.2
**Ficheiro alterado:** `tests/test_tarefas_agendadas.py` (+1 teste)

## Teste acrescentado

`test_configurar_tarefa_orfao_task_config_rejeitada`:

1. Cria uma configuração `task_config` para um `task_id` (`t42_orfao_tc`) **ausente do registry** e da TaskQueue (`_inserir_config`).
2. Submete `POST /admin/tarefas-agendadas/t42_orfao_tc/configurar` com CSRF ativo.
3. Confirma rejeição: resposta 302 (redirect) + flash de erro `'não registada no código atual'` na sessão.
4. Confirma ausência de escrita/auditoria: a linha original em `task_config` mantém-se inalterada (`versao == 0`, agendamento original) e não existe entrada `TaskQueueAudit` com `acao='reconfigurar'` para esse `task_id`.

Não altera a rota nem qualquer outro código de produção; não altera os restantes testes.

## Resultados reais

| Comando | Resultado |
| --- | --- |
| `pytest tests/test_tarefas_agendadas.py -q` | **40 passed** |
| `git diff --check` | Limpo |

## Restrições

Sem alteração à rota nem a código de produção; sem alterar restantes testes; sem commit/push; sem Docker/produção; `PIPE_TASKS_ARMADO` inalterado.
