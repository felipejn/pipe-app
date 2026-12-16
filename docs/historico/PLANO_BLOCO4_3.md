# PIPE — Planeamento Bloco 4.3: Repor configuração original

**Data:** 2026-12-07  
**Base:** HEAD `d7404e2` + alterações locais aprovadas até ao Bloco 4.2 (incluindo o teste de configuração órfã).  
**Modo:** planeamento apenas. Não implementar código, não executar testes, não commit nem push.

---

## 1. Estado Git atual

- **Branch:** `main`
- **HEAD:** `d7404e2796d5d2a252630c7e3a781b11d1445dec`
- **`origin/main`:** `cf3d451` (HEAD 1 commit à frente — Bloco 3 não empurrado; nenhum dos Blocos 4.x foi commitado)
- **`git status --short` (alterações locais não commitadas):**

```
 M app/admin/tarefas_agendadas.py
 M app/tasks/agendamento.py
 M app/tasks/models.py
 M app/templates/admin/tarefas_agendadas/detalhe.html
 M app/templates/admin/tarefas_agendadas/index.html
 M tests/test_tarefas_agendadas.py
 M tests/test_tasks_agendamento.py
 M tests/test_tasks_models.py
```

Ficheiros untracked: relatórios/planos dos blocos anteriores (não incluídos em commit).

---

## 2. Ficheiros exatos que pretendo alterar

| Ficheiro | Alteração |
| --- | --- |
| `app/admin/tarefas_agendadas.py` | Importar `repor_configuracao` de `app.tasks.agendamento`; adicionar rota `POST /tarefas-agendadas/<task_id>/repor`. Nenhuma alteração a rotas existentes. |
| `tests/test_tarefas_agendadas.py` | Acrescentar testes do Bloco 4.3 (sem alterar testes existentes). |

**Não alterar:** `app/tasks/agendamento.py`, `app/tasks/models.py`, templates, scheduler, polling, worker, executor, autorização, `PIPE_TASKS_ARMADO`.

---

## 3. Rota POST proposta e respetivas proteções

**Rota:** `POST /admin/tarefas-agendadas/<task_id>/repor`

**Decoradores:** `@login_required` + `@admin_required` (mesma assinatura da rota `configurar` do Bloco 4.2).

**CSRF:** proteção global do Flask-WTF mantida (token obrigatório no `request.form`, igual ao Bloco 4.2). Não há isenção.

**Responsável:** `current_user.username` (mesmo identificador de auditoria do Bloco 4.2 e das rotas de autorização).

**Origem:** `'web'` (passado ao serviço).

**Persistência:** exclusivamente via `repor_configuracao(task_id, responsavel=..., origem='web', motivo=..., versao_esperada=...)`. A rota **não escreve diretamente** em `task_config`.

---

## 4. Fluxo completo da operação

1. Abrir sessão `models.obter_sessao()`.
2. `_carregar_registry()` → `specs = {task_id: TaskSpec}` (falhas de `registry.descobrir()` propagam; não se confunde com tarefa inexistente).
3. `spec = specs.get(task_id)`:
   - Se `spec is None` → flash de erro ("tarefa não registada no código atual"), redirect para `detalhe`, **sem escrita**.
4. `versao_raw = request.form.get('versao_esperada')` → `_parse_versao_esperada()` (mesmo helper do Bloco 4.2). Erro → flash + redirect, sem escrita.
5. `motivo = (request.form.get('motivo') or '').strip()` → **obrigatório**; vazio/ausente → flash "O motivo é obrigatório." + redirect, sem escrita.
6. Chamar `repor_configuracao(task_id=task_id, versao_esperada=versao_esperada, responsavel=current_user.username, origem='web', motivo=motivo)`.
   - `except ValueError` (conflito de versão, task_id inválido, etc.): o serviço já fez rollback; flash da mensagem de erro + redirect; config anterior intacta.
   - `except Exception` (erro inesperado): `sessao.rollback()` da rota + `raise` (propaga, não mascara).
7. Sucesso: `repor_configuracao` faz `commit` próprio. Rota faz flash "Configuração de agendamento reposta com sucesso." + redirect para `detalhe`.
8. `finally`: `sessao.close()`.

**Nota sobre redirect para detalhe de órfão:** no Bloco 4.2 o redirect para `detalhe` de um órfão sem TaskQueue resulta em 404. Para a reposição, como a tarefa tem de estar no registry (`spec is not None`), o `detalhe` existirá (a tarefa registada está no registry). Não se aplica a órfãos de registry.

---

## 5. Tratamento de `versao_esperada` e conflitos de concorrência

- A rota passa `versao_esperada` (validado por `_parse_versao_esperada`) diretamente para `repor_configuracao(..., versao_esperada=...)`.
- `repor_configuracao` delega a `configurar_config()`, que:
  - rejeita `versao_esperada` não int/negativo/booleano (já filtrado pela rota, mas revalidado no serviço);
  - executa `UPDATE task_config SET ... WHERE task_id = :task_id AND versao = :versao_cond` (atualização atómica no SQLite);
  - se `rowcount == 0` → `sessao.rollback()` + `ValueError` ("versao esperada nao corresponde a versao actual na BD").
- Na rota, `except ValueError` → flash do erro + redirect; nenhuma escrita nem auditoria parcial fica (rollback do serviço).
- Conflitos de PK na criação são distinguidos de outros `IntegrityError` (já tratados em `configurar_config` / `_eh_colisao_chave_task_config`).

---

## 6. Validação do motivo (obrigatório nesta operação)

```python
motivo = (request.form.get('motivo') or '').strip()
if not motivo:
    flash('O motivo é obrigatório.', 'erro')
    return redirect(url_for('tarefas_agendadas.detalhe', task_id=task_id))
```

- Ao contrário do Bloco 4.2 (`motivo` opcional, `or None`), aqui o motivo **é obrigatório** e não vazio após `strip()`.
- O motivo não vazio é passado ao serviço, que o grava na auditoria (`TaskQueueAudit.motivo`).

---

## 7. Tratamento de tarefas inexistentes e registos órfãos

| Situação | Comportamento |
| --- | --- |
| `task_id` ausente do registry (não registada) | `_carregar_registry()` devolve `spec is None` → flash de erro + redirect, sem escrita. |
| `task_id` no registry mas sem linha em `task_config` | `repor_configuracao` cria linha com valores do registry (`agendamento=None`, `activa=spec.activa`, `timeout_s=None`, `tentativas_max=None`, `versao=0`). É uma "reposição" idempotente que grava auditoria. |
| `task_id` com override em `task_config` | Limpa os overrides e recupera valores originais do `TaskSpec`; auditoria `acao='reconfigurar'`. |
| Registo órfão de `task_config` (task_id não está no registry) | Rejeitado na etapa `spec is None` — a rota nunca chega a chamar o serviço. Não é tratada como tarefa válida. |

Não há distinção entre "falha de descoberta do registry" e "tarefa inexistente": a primeira propaga exceção, a segunda é flash + redirect.

---

## 8. Mensagens de sucesso e erro

| Contexto | Mensagem | Categoria |
| --- | --- | --- |
| Sucesso | `Configuração de agendamento reposta com sucesso.` | `sucesso` |
| task_id não registada | `Tarefa não registada no código atual: não é possível repor a configuração.` | `erro` |
| Motivo em falta | `O motivo é obrigatório.` | `erro` |
| `versao_esperada` inválida | (mensagem de `_parse_versao_esperada`) | `erro` |
| Conflito de versão | (mensagem do `ValueError` do serviço) | `erro` |
| Erro inesperado | propagação (sem flash) | — |

---

## 9. Testes previstos

Acrescentar a `tests/test_tarefas_agendadas.py` (sem alterar testes existentes):

1. `test_repor_configuracao_sucesso` — tarefa registada com override em `task_config`; POST válido com `versao_esperada` e `motivo` → 302, flash de sucesso, `agendamento=NULL`, `activa` do registry, `versao` incrementada, auditoria `acao='reconfigurar'` presente.
2. `test_repor_nao_admin_rejeitado` — não-admin → 403/302 (rejeição).
3. `test_repor_rejeita_sem_csrf` — CSRF ativo, sem token → 400.
4. `test_repor_motivo_obrigatorio` — POST sem motivo / motivo vazio → flash "O motivo é obrigatório", sem escrita (config inalterada, sem auditoria).
5. `test_repor_versao_desatualizada_sem_alteracao` — `versao_esperada` desatualizada → erro, config e auditoria inalteradas.
6. `test_repor_versao_invalida` — `abc`, `-1`, `1.5`, `''` → erro, sem escrita.
7. `test_repor_tarefa_inexistente_registry` — task_id não no registry → rejeitada, sem escrita.
8. `test_repor_task_config_orfao_rejeitada` — `task_config` órfão (task_id ausente do registry) submetido via POST → rejeitado, sem escrita nem auditoria.
9. `test_repor_sem_config_previa` — tarefa registada sem linha em `task_config` → cria config com valores do registry (versão 0) e auditoria.
10. `test_repor_falha_inesperada_propaga` — serviço lança `RuntimeError` → exceção propagada (não convertida em flash).

**Execução prevista após implementação:** `pytest tests/test_tarefas_agendadas.py` e `git diff --check`.

---

## 10. Restrições respeitadas

- Sem alterações de esquema ou migrations.
- Sem Docker ou produção.
- Sem commit nem push (plano apenas).
- Não implementar o formulário visual (Bloco 4.4).
- Não alterar autorização individual, executor, scheduler ou polling.
- Não alterar `PIPE_TASKS_ARMADO`.
- Não ativar tarefas.

---

## 11. Entregável

Ficheiro: `PLANO_BLOCO4_3.md` (untracked, não incluído em commit).  
Link qurl: a gerar após escrita do ficheiro.

Aguardo aprovação do plano antes de implementar o Bloco 4.3.
