# PIPE — Plano do Bloco 4.2: Guardar configuração do agendamento

**Data:** 2026-12-07
**Base:** `d7404e2` + alterações locais aprovadas dos Blocos 4.0 e 4.1 (incl. correção do registry)
**Fase:** planeamento. Sem implementação.

## Estado Git

- **Branch:** `main`
- **HEAD:** `d7404e2` (`d7404e2796d5d2a252630c7e3a781b11d1445dec`)
- **`origin/main`:** `cf3d451` (HEAD 1 commit à frente — Bloco 3, não empurrado)
- **Sem commit/push** dos Blocos 4.0/4.1/correção (tudo local, por rever).

**Limitação:** o ficheiro `PLANO_BLOCO4_AGENDAMENTOS_UI.md` não existe no repositório nem no sistema (apenas `PLANO_CORRECAO_REGISTRY_BLOCO4_1.md`). O plano baseia-se nos requisitos detalhados fornecidos.

## Objetivo

Implementar o endpoint POST que recebe e valida uma configuração de agendamento e a persiste através do serviço `configurar_agendamento()`.

## Ficheiros exatos a alterar

1. `app/admin/tarefas_agendadas.py` — nova rota POST `configurar()` + validações.
2. `tests/test_tarefas_agendadas.py` — testes do Bloco 4.2.

Sem alterações a `scheduler.py`, `polling.py`, `worker.py`, executor, autorização, `TaskQueue`, esquema ou templates (o formulário é 4.4).

## Abordagem

- **Blueprint existente** (`tarefas_agendadas`), nova rota `POST /admin/tarefas-agendadas/<task_id>/configurar`, com `@login_required` + `@admin_required`.
- **CSRF:** mantém-se a proteção global `CSRFProtect` (já ativa em `app/__init__.py`); o formulário (4.4) incluirá `csrf_token`. Nada a alterar na configuração.
- **Fluxo da rota:**
  1. `_carregar_registry()` — falhas propagam (500); **tarefa ausente do registry** (`spec is None`) → flash + redirect (distinção do ponto 9).
  2. Órfãos (`spec is None`) e inexistentes → rejeitados, sem escrita.
  3. `versao_esperada` do formulário → `int()`, rejeitar se não-inteiro ou `< 0`.
  4. `agendamento` (JSON do formulário) → `json.loads`; erro de JSON ou não-dict → flash "inválido".
  5. Persistência **exclusivamente** via `configurar_agendamento(task_id=..., agendamento_dict=..., versao_esperada=..., responsavel=current_user.username, origem='web', motivo=...)` (o serviço abre a sua própria sessão, faz commit/rollback).
  6. `except ValueError` (validação/conflito de versão, incl. `ErroAgendamento`) → flash claro + redirect, **sem perda da config anterior** (o serviço faz rollback); outros `Exception` → propagam.
  7. Sucesso → flash de confirmação + redirect para `detalhe`.
- **Conflito de versão:** `versao_esperada` é validada atomicamente no `configurar_config` (UPDATE ... WHERE versao=...); conflito → `ValueError` → flash, config e auditoria intactas.

## Testes previstos (`tests/test_tarefas_agendadas.py`)

1. POST autorizado válido → 302 + config persistida + auditoria.
2. Não-admin → 403.
3. CSRF (com `WTF_CSRF_ENABLED=True`) sem token → 400.
4. Versão desatualizada → erro, config e auditoria inalteradas.
5. Versão inválida (`abc` / `-1`) → erro, sem escrita.
6. Tarefa inexistente e órfã → rejeitadas, sem escrita.
7. Agendamento inválido (JSON malformado / dict inválido) → erro, sem escrita.
8. Sucesso → redirect + mensagem.
9. Falha inesperada (patch ao serviço a lançar) → propaga, sem config parcial.

Execução: testes específicos + regressões administrativas relevantes + `git diff --check`.

## Restrições

- Sem alterações de esquema ou migrations.
- Sem Docker ou produção; sem reiniciar contentores.
- Não alterar `PIPE_TASKS_ARMADO`, autorização individual ou executor.
- Não ativar tarefas.
- Não implementar Blocos 4.3 (reposição) ou 4.4 (formulário).
- Sem commit/push.