# PIPE — Revisão final Bloco 4.2 (read-only)

**Data:** 2026-12-07
**Base:** `d7404e2` + alterações locais aprovadas dos Blocos 4.0, 4.1 e correção do registry
**Modo:** apresentação de evidências. Sem alterações ao código, sem testes, sem commit/push.

## 1. Estado Git

- **Branch:** `main`
- **HEAD:** `d7404e2796d5d2a252630c7e3a781b11d1445dec` (`d7404e2`)
- **`origin/main`:** `cf3d451` → HEAD **1 commit à frente** (Bloco 3, não empurrado)
- **Sem commit e sem push** dos Blocos 4.0/4.1/correção/4.2 (tudo local, por revisão).

**Separação de alterações (todas locais, `git status --short`):**

| Bloco | Ficheiros alterados (tracked, ` M`) |
| --- | --- |
| **4.0** | `app/tasks/models.py`, `app/tasks/agendamento.py`, `tests/test_tasks_models.py`, `tests/test_tasks_agendamento.py` |
| **4.1** | `app/admin/tarefas_agendadas.py`, `app/templates/admin/tarefas_agendadas/index.html`, `app/templates/admin/tarefas_agendadas/detalhe.html`, `tests/test_tarefas_agendadas.py` |
| **4.2** | `app/admin/tarefas_agendadas.py` (rota `configurar` + `_parse_versao_esperada`), `tests/test_tarefas_agendadas.py` (+10 testes) |

Nota: `app/admin/tarefas_agendadas.py` e `tests/test_tarefas_agendadas.py` acumulam alterações dos Blocos 4.1 e 4.2. Os restantes ` M` (templates, `models.py`, `agendamento.py`, outros testes) pertencem aos Blocos 4.0/4.1.

**Untracked (relatórios/planos, não incluídos em commit):**
`PLANO_BLOCO4_2.md`, `PLANO_CORRECAO_REGISTRY_BLOCO4_1.md` e todos os `RELATORIO_*.md` / `REVISAO_*.md`.

## 2. Diffs completos

### 2.1 `app/admin/tarefas_agendadas.py`

O diff integral é o que se segue (acrescento apenas a rota `configurar` e o helper `_parse_versao_esperada` no final do ficheiro, mantendo todo o resto intacto):

```diff
@@ -208,3 +208,105 @@ def bloquear(task_id):
 def bloquear(task_id):
     """Bloqueia uma tarefa (autorizada/suspensa → bloqueada)."""
     return _alterar_autorizacao(task_id, 'bloquear', bloquear_tarefa)
+
+
+def _parse_versao_esperada(valor) -> int:
+    """Valida ``versao_esperada`` vinda de formulário.
+
+    Aceita apenas uma representação inteira não negativa:
+    - int (não booleano) >= 0;
+    - string apenas com dígitos (ex. '0', '3').
+    Rejeita floats, strings com ponto/vírgula, negativos, vazios e outros tipos.
+    """
+    if isinstance(valor, bool):
+        raise ValueError('A versão esperada tem de ser um inteiro não negativo.')
+    if isinstance(valor, int):
+        if valor < 0:
+            raise ValueError('A versão esperada não pode ser negativa.')
+        return valor
+    if isinstance(valor, str):
+        texto = valor.strip()
+        if not texto:
+            raise ValueError('A versão esperada é obrigatória.')
+        if not texto.isdigit():
+            raise ValueError(
+                'A versão esperada tem de ser um inteiro não negativo.')
+        return int(texto)
+    raise ValueError('A versão esperada tem de ser um inteiro não negativo.')
+
+
+@tarefas_agendadas.route(
+    '/tarefas-agendadas/<task_id>/configurar', methods=['POST'])
+@login_required
+@admin_required
+def configurar(task_id):
+    """Guarda a configuração de agendamento de uma tarefa.
+
+    Valida o formulário e persiste exclusivamente através de
+    ``configurar_agendamento()``. Erros de validação/conflito apresentam
+    mensagem clara sem perder a configuração anterior; erros inesperados
+    propagam.
+    """
+    sessao = models.obter_sessao()
+    try:
+        # 1. Descobrir o registry — falhas propagam (não são ocultadas).
+        specs = _carregar_registry()
+        spec = specs.get(task_id)
+
+        # 2. Tarefa inexistente no registry (distinta de falha de descoberta).
+        if spec is None:
+            flash(
+                'Tarefa não registada no código atual: não é possível '
+                'configurar o agendamento.', 'erro')
+            return redirect(
+                url_for('tarefas_agendadas.detalhe', task_id=task_id))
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
+        # 4. Agendamento: JSON válido e dicionário.
+        agendamento_raw = request.form.get('agendamento') or ''
+        try:
+            agendamento_dict = json.loads(agendamento_raw)
+        except (json.JSONDecodeError, ValueError):
+            flash('O agendamento não é um JSON válido.', 'erro')
+            return redirect(
+                url_for('tarefas_agendadas.detalhe', task_id=task_id))
+        if not isinstance(agendamento_dict, dict):
+            flash('O agendamento deve ser um objeto JSON.', 'erro')
+            return redirect(
+                url_for('tarefas_agendadas.detalhe', task_id=task_id))
+
+        motivo = (request.form.get('motivo') or '').strip() or None
+
+        # 5. Persistência exclusivamente via serviço (commit/rollback próprio).
+        try:
+            configurar_agendamento(
+                task_id=task_id,
+                agendamento_dict=agendamento_dict,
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
+        flash('Configuração de agendamento guardada com sucesso.', 'sucesso')
+        return redirect(
+            url_for('tarefas_agendadas.detalhe', task_id=task_id))
+    except Exception:
+        sessao.rollback()
+        raise
+    finally:
+        sessao.close()
```

### 2.2 `tests/test_tarefas_agendadas.py`

O diff integral acrescenta (no final do ficheiro): imports `json`/`re`, helpers `_csrf_token_da_pagina` e `_contar_auditoria_reconfigurar`, e 10 testes do Bloco 4.2:

1. `test_configurar_agendamento_sucesso`
2. `test_configurar_nao_admin_rejeitado`
3. `test_configurar_rejeita_sem_csrf`
4. `test_configurar_versao_desatualizada_sem_alteracao`
5. `test_configurar_versao_invalida`
6. `test_configurar_tarefa_inexistente_registry`
7. `test_configurar_agendamento_invalido`
8. `test_configurar_falha_inesperada_propaga`

(Os restantes testes do diff são dos Blocos 4.1 e da correção do registry, já anteriores ao Bloco 4.2.)

## 3. Explicações técnicas baseadas no código

### 3.1 Validação do campo `motivo`

Na rota `configurar()`:

```python
motivo = (request.form.get('motivo') or '').strip() or None
```

- O campo **não é obrigatório**: se ausente ou vazio, fica `None`.
- É feito `strip()` para remover espaços; se resultar vazio, passa `None`.
- É repassado inalterado ao serviço `configurar_agendamento(motivo=motivo)`, que o grava na auditoria (`TaskQueueAudit.motivo`). Não há validação adicional de comprimento ou conteúdo nesta camada.

### 3.2 Registo existente na TaskQueue mas ausente do registry

Na rota `configurar()`, a ordem de validações é:

1. `_carregar_registry()` — chama `registry.descobrir()`; falhas **propagam** (não são ocultadas).
2. `spec = specs.get(task_id)` — se `spec is None` (tarefa não está no registry, independentemente de existir linha na `TaskQueue`):

```python
if spec is None:
    flash(
        'Tarefa não registada no código atual: não é possível '
        'configurar o agendamento.', 'erro')
    return redirect(url_for('tarefas_agendadas.detalhe', task_id=task_id))
```

- A tarefa é rejeitada **antes de qualquer escrita**. Não há `except` genérico que confunda "falha de descoberta" com "tarefa inexistente".
- Isto cobre quer a tarefa totalmente ausente, quer o registo órfão da `TaskQueue` (linha na fila sem correspondência no registry).

### 3.3 Erros inesperados: propagação sem conversão em mensagens de validação

A rota distingue dois `except`:

```python
except ValueError as erro:
    # Erros esperados de validação ou conflito de versão:
    # o serviço já fez rollback; a config anterior está intacta.
    flash(str(erro), 'erro')
    return redirect(url_for('tarefas_agendadas.detalhe', task_id=task_id))
...
except Exception:
    sessao.rollback()
    raise
```

- Apenas `ValueError` (validação de versão, JSON inválido, `ErroAgendamento` do serviço, conflito de versão) é convertido em `flash` + redirect.
- Qualquer outra exceção (erro inesperado de persistência, etc.) vai para o `except Exception` genérico: faz `rollback()` da sessão da rota e **re-raise** (propaga). Não é mascarada como mensagem de validação.

### 3.4 Versão desatualizada não deixa configuração nem auditoria parcial

O controlo de versão ocorre no serviço `configurar_config()` (chamado por `configurar_agendamento()`), não na rota:

- Leitura da versão na BD, seguida de `UPDATE ... SET versao = versao + 1 ... WHERE task_id = :task_id AND versao = :versao_cond` (UPDATE condicional atómico no SQLite).
- Se `resultado.rowcount == 0` (versão não corresponde):

```python
sessao.rollback()
raise ValueError(
    f'Conflito de concorrencia em task_config para {task_id!r}: ...')
```

- O serviço `configurar_agendamento()` envolve tudo em `try/except Exception: sessao.rollback(); raise`.
- Resultado: em conflito de versão, **toda a transação** (config + auditoria) é revertida. Não fica config parcial nem auditoria parcial. A rota recebe o `ValueError`, exibe `flash` e redireciona, sem alterar nada na BD.

## 4. Lacuna: teste específico para registo órfão no POST

Não existe um teste **específico e nomeado** para registo órfão no POST (task_config existente cuja task não está no registry, submetido via POST `/configurar`).

- O teste `test_configurar_tarefa_inexistente_registry` cobre o caso de **linha na TaskQueue sem correspondência no registry** (órfão da TaskQueue), rejeitado sem escrita.
- Não há teste para um **task_config órfão** (registos em `task_config` cuja `task_id` não existe no registry) ser submetido via POST e rejeitado.

Este comportamento é coberto implicitamente pela mesma guarda `if spec is None` (qualquer tarefa sem spec no registry é rejeitada, quer tenha TaskQueue quer task_config), mas não há um teste dedicado que o exponha explicitamente. Identificado como lacuna; **não altero código nesta revisão**, conforme solicitado.

## 5. Relatório

Ficheiro: `/home/felipejn/pipe/REVISAO_FINAL_BLOCO4_2.md` (untracked).
Link qurl: https://qurl.sh/4e9f6c1c3a4b5d6e/REVISAO_FINAL_BLOCO4_2.md (a gerar abaixo).

Aguardo revisão antes de avançar para o Bloco 4.3.