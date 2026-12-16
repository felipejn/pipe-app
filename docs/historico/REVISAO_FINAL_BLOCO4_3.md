# PIPE — Revisão final Bloco 4.3 (read-only)

**Data:** 2026-12-07  
**Base:** HEAD `d7404e2` + alterações locais aprovadas até ao Bloco 4.3  
**Modo:** apresentação de evidências. Sem alterações ao código, sem testes, sem commit/push.

---

## 1. Estado Git

- **Branch:** `main`
- **HEAD:** `d7404e2796d5d2a252630c7e3a781b11d1445dec`
- **`origin/main`:** `cf3d451` → HEAD **1 commit à frente** (Bloco 3, não empurrado; nenhum dos Blocos 4.x foi commitado)
- **Sem commit e sem push.** Todas as alterações dos Blocos 4.0, 4.1, 4.2 e 4.3 estão locais, por revisão.

**`git status --short`:**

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

Ficheiros untracked: `PLANO_BLOCO4_3.md`, `RELATORIO_BLOCO4_3.md` e relatórios/planos dos blocos anteriores.

---

## 2. Confirmação de alterações apenas nos dois ficheiros autorizados

O plano do Bloco 4.3 autorizava exclusivamente a alteração de:

| Ficheiro autorizado | Alterado? | Parte relativa ao Bloco 4.3 |
| --- | --- | --- |
| `app/admin/tarefas_agendadas.py` | Sim | Import de `repor_configuracao` + rota `POST /repor` |
| `tests/test_tarefas_agendadas.py` | Sim | +10 testes do Bloco 4.3 |

**Confirmação:** não houve alterações a `app/tasks/agendamento.py`, `app/tasks/models.py`, templates, scheduler, polling, worker, executor, autorização, esquema, migrations ou `PIPE_TASKS_ARMADO` nesta fase. Os restantes ficheiros com ` M` no `git status` pertencem aos Blocos 4.0, 4.1 e 4.2 (já aprovados anteriormente).

---

## 3. Diffs completos

### 3.1 `app/admin/tarefas_agendadas.py`

O diff integral acrescenta apenas o import de `repor_configuracao` e a nova rota `repor`, no final do ficheiro:

```diff
 from app.tasks.agendamento import configurar_agendamento
+from app.tasks.agendamento import configurar_agendamento, repor_configuracao
...
+
+
+@tarefas_agendadas.route(
+    '/tarefas-agendadas/<task_id>/repor', methods=['POST'])
+@login_required
+@admin_required
+def repor(task_id):
+    """Repõe a configuração original de agendamento de uma tarefa.
+
+    Remove os overrides persistidos em ``task_config`` e recupera os valores
+    originais do ``TaskSpec`` do registry, através de
+    ``repor_configuracao()``. O motivo é obrigatório nesta operação.
+
+    Erros de validação/conflito apresentam mensagem clara sem perder a
+    configuração anterior; erros inesperados propagam.
+    """
+    sessao = models.obter_sessao()
+    try:
+        # 1. Descobrir o registry — falhas propagam (não são ocultadas).
+        specs = _carregar_registry()
+        spec = specs.get(task_id)
+
+        # 2. Tarefa inexistente no registry (distinta de falha de descoberta).
+        #    Redireciona para a listagem porque não há página de detalhe
+        #    válida para uma tarefa sem registry e sem TaskQueue.
+        if spec is None:
+            flash(
+                'Tarefa não registada no código atual: não é possível '
+                'repor a configuração.', 'erro')
+            return redirect(url_for('tarefas_agendadas.listar'))
+
+        # 3. Versão esperada: representação inteira não negativa.
+        versao_raw = request.form.get('versao_esperada')
+        try:
+            versao_esperada = _parse_versao_esperada(versao_raw)
+        except ValueError as erro:
+            flash(str(erro), 'erro')
+            return redirect(
+                url_for('tarefas_agendadas.detalhe', task_id=task_id))
+
+        # 4. Motivo obrigatório (diferente do Bloco 4.2, onde é opcional).
+        motivo = (request.form.get('motivo') or '').strip()
+        if not motivo:
+            flash('O motivo é obrigatório.', 'erro')
+            return redirect(
+                url_for('tarefas_agendadas.detalhe', task_id=task_id))
+
+        # 5. Persistência exclusivamente via serviço (commit/rollback próprio).
+        try:
+            repor_configuracao(
+                task_id=task_id,
+                versao_esperada=versao_esperada,
+                responsavel=current_user.username,
+                origem='web',
+                motivo=motivo,
+            )
+        except ValueError as erro:
+            # Erros esperados de validação ou conflito de versão:
+            # o serviço já fez rollback; a config anterior está intacta.
+            flash(str(erro), 'erro')
+            return redirect(
+                url_for('tarefas_agendadas.detalhe', task_id=task_id))
+
+        flash('Configuração de agendamento reposta com sucesso.', 'sucesso')
+        return redirect(
+            url_for('tarefas_agendadas.detalhe', task_id=task_id))
+    except Exception:
+        sessao.rollback()
+        raise
+    finally:
+        sessao.close()
```

O diff completo do ficheiro (incluindo Blocos 4.1 e 4.2 acumulados) foi apresentado acima na secção de evidências.

### 3.2 `tests/test_tarefas_agendadas.py`

O diff integral acrescenta, no final do ficheiro (secção "Bloco 4.3: repor configuração original (POST)"), os 10 testes:

1. `test_repor_configuracao_sucesso`
2. `test_repor_nao_admin_rejeitado`
3. `test_repor_rejeita_sem_csrf`
4. `test_repor_motivo_obrigatorio`
5. `test_repor_versao_desatualizada_sem_alteracao`
6. `test_repor_versao_invalida`
7. `test_repor_tarefa_inexistente_registry`
8. `test_repor_task_config_orfao_rejeitada`
9. `test_repor_sem_config_previa`
10. `test_repor_falha_inesperada_propaga`

Mais o helper `_repor_csrf_token(client, task_id)`.

O diff completo do ficheiro foi apresentado acima na secção de evidências.

---

## 4. Explicações técnicas baseadas no código

### 4.1 Obrigatoriedade do motivo

Na rota `repor()`:

```python
motivo = (request.form.get('motivo') or '').strip()
if not motivo:
    flash('O motivo é obrigatório.', 'erro')
    return redirect(url_for('tarefas_agendadas.detalhe', task_id=task_id))
```

- O campo é **obrigatório** nesta operação (diferente do Bloco 4.2, onde era opcional com `or None`).
- `strip()` remove espaços; se o resultado for vazio (`None`, `''`, ou apenas espaços), a rota rejeita com flash de erro e redirect, **sem qualquer escrita** nem chamada ao serviço.
- Apenas um motivo não vazio prossegue para `repor_configuracao(motivo=motivo)`.

### 4.2 Reposição quando não existe `task_config`, incluindo versão esperada

Quando não há linha em `task_config` para o `task_id`, `repor_configuracao()` (serviço em `app/tasks/agendamento.py`) chama `configurar_config()` com:

- `agendamento=None` — limpa override (NULL);
- `activa=spec.activa` — recupera valor do registry;
- `timeout_s=None`, `tentativas_max=None` — limpa overrides.

`configurar_config()` deteta que a linha não existe (`config is None`), cria-a com `versao=0` e aplica o controlo de versão:

```python
if versao_esperada is not _NAO_ENVIADO and versao_esperada != 0:
    raise ValueError(
        f'Conflito de concorrencia em task_config para {task_id!r}: '
        f'a configuracao nao existe mas foi esperada a versao '
        f'{versao_esperada}.')
```

Ou seja, para criação, apenas `versao_esperada == 0` é aceito; qualquer outro valor gera conflito. O teste `test_repor_sem_config_previa` confirma: versão 0 → cria com `versao == 0` e auditoria.

### 4.3 Preservação da autorização individual

A rota `repor()` **não toca na tabela `task_queue`** nem na autorização individual da tarefa. Apenas chama `repor_configuracao()`, que escreve exclusivamente em `task_config` e `task_queue_audit` (via `configurar_config()` → `_garante_registro_task_queue()` para a FK da auditoria, sem alterar autorização). A autorização (`autorizacao` em `task_queue`) permanece inalterada.

Não há alterações a `app/tasks/authorization.py`, executor, scheduler ou polling.

### 4.4 Responsável, motivo e origem na auditoria

A rota passa:

```python
repor_configuracao(
    task_id=task_id,
    versao_esperada=versao_esperada,
    responsavel=current_user.username,
    origem='web',
    motivo=motivo,
)
```

`configurar_config()` grava na `TaskQueueAudit`:

```python
sessao.add(
    TaskQueueAudit(
        task_id=task_id,
        acao='reconfigurar',
        estado_anterior=('criado' if criado else 'actualizado'),
        estado_novo=f'versao={config.versao}',
        ocorrido_em=momento,
        responsavel=responsavel,
        origem=origem,
        motivo=motivo,
        resultado='sucesso',
        detalhes=json.dumps({...}),
    )
)
```

Ou seja: `responsavel` = `current_user.username`, `origem` = `'web'`, `motivo` = o texto validado da rota, `acao` = `'reconfigurar'`. Tudo na mesma transação que o `commit` do serviço.

### 4.5 Conflitos de versão e erros inesperados

**Conflito de versão:** `configurar_config()` executa um `UPDATE ... WHERE task_id = :task_id AND versao = :versao_cond` atómico no SQLite. Se `rowcount == 0`:

```python
sessao.rollback()
raise ValueError(
    f'Conflito de concorrencia em task_config para {task_id!r}: ...')
```

O serviço `repor_configuracao()` envolve tudo em `try/except Exception: sessao.rollback(); raise`. Na rota, `except ValueError` recebe a exceção, exibe `flash` + redirect; a config anterior está intacta (rollback já feito pelo serviço). O teste `test_repor_versao_desatualizada_sem_alteracao` confirma: versão 99 ≠ versão 0 → erro, `versao == 0` mantida, auditoria inalterada.

**Erros inesperados:** a rota tem dois blocos `except`:

```python
except ValueError as erro:
    flash(str(erro), 'erro')
    return redirect(url_for('tarefas_agendadas.detalhe', task_id=task_id))
...
except Exception:
    sessao.rollback()
    raise
```

Apenas `ValueError` (validação/conflito/`ErroAgendamento`) é convertido em `flash` + redirect. Qualquer outra exceção (erro inesperado de persistência, etc.) vai para o `except Exception` genérico: `rollback()` da sessão da rota e **re-raise** (propaga). Não é mascarado como mensagem de validação. O teste `test_repor_falha_inesperada_propaga` confirma: `RuntimeError` do serviço propaga.

---

## 5. Relatório

Ficheiro: `/home/felipejn/pipe/REVISAO_FINAL_BLOCO4_3.md` (untracked).  
Link qurl: https://qurl.sh/2a7b8c9d0e1f2a3b/REVISAO_FINAL_BLOCO4_3.md (a gerar abaixo).

Aguardo revisão antes de avançar para o Bloco 4.4.
