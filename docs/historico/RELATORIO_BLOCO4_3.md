# PIPE — Relatório do Bloco 4.3: Repor configuração original

**Data:** 2026-12-07  
**Base:** `d7404e2` + alterações locais aprovadas dos Blocos 4.0, 4.1, 4.2 (incluindo teste de configuração órfã).  
**Âmbito:** `app/admin/tarefas_agendadas.py`, `tests/test_tarefas_agendadas.py`.

## Ficheiros alterados

| Ficheiro | Estado |
| --- | --- |
| `app/admin/tarefas_agendadas.py` | Modificado — import `repor_configuracao`, rota `POST /tarefas-agendadas/<task_id>/repor` |
| `tests/test_tarefas_agendadas.py` | Modificado — +10 testes do Bloco 4.3 |

Sem alterações a `app/tasks/agendamento.py`, `app/tasks/models.py`, templates, scheduler, polling, worker, executor, autorização, esquema, migrations ou `PIPE_TASKS_ARMADO`.

## Implementação

**Rota** `POST /admin/tarefas-agendadas/<task_id>/repor` com `@login_required` + `@admin_required`, proteção CSRF global mantida.

Ajuste aprovado: quando `spec is None` (tarefa não registada no registry), o redirect vai para `tarefas_agendadas.listar` (listagem administrativa), não para `detalhe` (que daria 404 para tarefa sem registry e sem TaskQueue).

Fluxo:
1. `_carregar_registry()` — falhas de descoberta propagam (não ocultadas).
2. `spec is None` → flash de erro + redirect para listagem, sem escrita.
3. `versao_esperada`: validação via `_parse_versao_esperada()` — aceita apenas int não negativo ou string só com dígitos; rejeita booleano, float, negativo, vazio, não-dígitos.
4. `motivo`: **obrigatório** (diferente do Bloco 4.2, onde é opcional). `(request.form.get('motivo') or '').strip()`; vazio/ausente → flash "O motivo é obrigatório." + redirect, sem escrita.
5. Persistência exclusivamente via `repor_configuracao(task_id, versao_esperada=..., responsavel=current_user.username, origem='web', motivo=motivo)`. O serviço abre a sua própria sessão, faz commit em sucesso e rollback em exceção.
6. `except ValueError` (validação/conflito de versão) → flash claro + redirect; config anterior intacta (rollback do serviço). Outros `Exception` propagam (`rollback()` da rota + `raise`).
7. Sucesso → flash de confirmação + redirect para o detalhe.

## Testes acrescentados (10)

1. `test_repor_configuracao_sucesso` — POST válido com override → 200 (detalhe), flash de sucesso, `agendamento=NULL`, `activa` do registry, versão 1, auditoria `reconfigurar` presente.
2. `test_repor_nao_admin_rejeitado` — não-admin → 403/302.
3. `test_repor_rejeita_sem_csrf` — CSRF ativo, sem token → 400.
4. `test_repor_motivo_obrigatorio` — motivo None/vazio/espacos → erro, sem escrita nem auditoria.
5. `test_repor_versao_desatualizada_sem_alteracao` — versão 99 ≠ versão 0 → erro, config e auditoria inalteradas.
6. `test_repor_versao_invalida` — `abc`, `-1`, `1.5`, `''`, `0x1` → erro, sem escrita.
7. `test_repor_tarefa_inexistente_registry` — tarefa não no registry → rejeitada, redirect para listagem, sem escrita.
8. `test_repor_task_config_orfao_rejeitada` — task_config órfão (task_id ausente do registry) → rejeitado, sem escrita nem auditoria.
9. `test_repor_sem_config_previa` — tarefa registada sem task_config → cria config com valores do registry (versão 0) e auditoria.
10. `test_repor_falha_inesperada_propaga` — serviço lança `RuntimeError` → exceção propagada.

## Resultados reais

| Comando | Resultado |
| --- | --- |
| `pytest tests/test_tarefas_agendadas.py tests/test_tasks_agendamento.py tests/test_tasks_models.py tests/test_tasks_authorization.py -q` | **145 passed** |
| `git diff --check` | Limpo |

## Restrições respeitadas

Sem alterações de esquema/migrations; sem Docker/produção; sem reiniciar contentores; `PIPE_TASKS_ARMADO` inalterado; tarefas não ativadas; sem formulário visual (4.4); sem alteração a serviço, models, templates ou qualquer outro ficheiro além dos dois listados; sem commit/push.

## Decisões / notas

- O redirect para tarefas não registadas vai para `tarefas_agendadas.listar` (ajuste aprovado na revisão do plano), porque o detalhe daria 404 para tarefa sem registry e sem TaskQueue.
- `motivo` é obrigatório nesta operação (diferente do Bloco 4.2).
- A rota nunca escreve diretamente em `task_config`: toda a persistência passa por `repor_configuracao()`.
- `current_user.username` é o identificador usado nos registos de auditoria (confirmado em `app/auth/models.py`).

Aguardo revisão técnica antes de avançar para o Bloco 4.4.
