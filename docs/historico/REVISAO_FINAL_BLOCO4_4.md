# PIPE — Revisão técnica final Bloco 4.4 (read-only)

**Data:** 2026-12-07  
**HEAD:** `d7404e2796d5d2a252630c7e3a781b11d1445dec` (branch `main`)  
**Modo:** leitura apenas. Sem alterações a ficheiros, sem commit, sem push, sem deploy, sem Docker.

---

## 1. Distinguir conflitos de versão

### Percurso completo até `configurar_config()`

Rota POST `/configurar` → `configurar_agendamento()` → `models.configurar_config()`.

Exceções por camada:
- Rota (`_parse_versao_esperada`): `ValueError` — versão inválida do formulário.
- `configurar_agendamento`: `ErroRegisto` (task_id inexistente), `ErroAgendamento` (agendamento inválido).
- `configurar_config`: `ValueError` (versão inválida, criação com versão ≠ 0, conflito de atualização, colisão de PK), `ErroRegisto`, `RuntimeError` (sessão em transação).

Na rota, o tratamento distingue `ErroAgendamento` (validação, preserva versão original) de `ValueError` genérico (conflito, atualiza `versao_esperada` para a versão persistida). **Ressalva:** `ErroRegisto` é subclasse de `ValueError`; numa condição de corrida teórica seria classificado como conflito. A alteração mínima seria adicionar `except ErroRegisto` antes do `except ValueError`.

Após conflito: a rota chama `configuracao_efetiva(task_id)` e passa `efetiva['versao']` para o hidden `versao_esperada`. Renderiza diretamente o template (HTTP 200, sem redirect, sem commit). O utilizador deve submeter novamente explicitamente.

---

## 2. Formulários e preservação de dados

Dois formulários independentes em `configurar.html`:
- **Guardar:** POST `/configurar`, `csrf_token` próprio, `versao_esperada` própria, `motivo` opcional.
- **Repor:** POST `/repor`, `csrf_token` próprio, `versao_esperada` própria, `motivo` obrigatório.

Não estão aninhados. O Repor submete apenas `csrf_token`, `versao_esperada` e `motivo`.

JS monta o JSON para `diario`, `semanal`, `mensal`, `intervalo`, `cron` e coloca no hidden `agendamento`. Quando não existe agendamento, nenhum tipo é pré-selecionado e o JS impede o submit.

Erros de validação preservam versão original e dados submetidos. Conflitos preservam dados tentados e atualizam apenas `versao_esperada`. Config persistida nunca alterada em erro (rollback do serviço).

---

## 3. Segurança e integração

- `@login_required` + `@admin_required` na rota. CSRF ativo sem isenção.
- `backup_bd` (categoria sistema) configurável; nenhuma alteração a regras de execução/autorização.
- Nenhuma alteração a executor, scheduler, polling, worker ou `PIPE_TASKS_ARMADO`.
- Reposição via `repor_configuracao()` com auditoria `acao='reconfigurar'`.

---

## 4. Evidências

Ficheiros alterados:
- ` M app/admin/tarefas_agendadas.py`
- ` M app/templates/admin/tarefas_agendadas/detalhe.html`
- ` M tests/test_tarefas_agendadas.py`
- `?? app/templates/admin/tarefas_agendadas/configurar.html`

Resultados: 157 passed, `git diff --check` limpo.

### Conclusão

**Aprovado com ressalvas menores.** A única ressalva é a classificação teórica de `ErroRegisto` como conflito de versão (condição de corrida improvável), corrigível com `except ErroRegisto` antes do `except ValueError`.

Não houve alterações a ficheiros, commit, push, deploy ou comandos Docker durante esta revisão.
