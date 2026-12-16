# PIPE — Esclarecimento Bloco 4.3: comportamento de `_garante_registro_task_queue()` e `task_queue`

**Data:** 2026-12-07  
**Modo:** read-only. Sem alterações ao código, sem testes, sem commit/push.

---

## 1. O que acontece quando `repor_configuracao()` é executado para uma tarefa sem registo em `task_queue`

O fluxo é:

1. `repor_configuracao()` (em `app/tasks/agendamento.py`, linhas 106–152) valida o `task_id` contra o registry e abre uma sessão.
2. Chama `models.configurar_config()` com `agendamento=None`, `activa=spec.activa`, `timeout_s=None`, `tentativas_max=None`.
3. Dentro de `configurar_config()` (em `app/tasks/models.py`, linha 1205–1206), após aplicar as alterações ao `TaskConfig`, é chamado:

```python
# Garantir registo em task_queue (necessario para FK da auditoria).
_garante_registro_task_queue(sessao, task_id)
```

4. `_garante_registro_task_queue()` (linhas 102–118) verifica se existe linha em `TaskQueue` para esse `task_id`:
   - Se **não existir**, cria uma nova linha com `task_id`, `autorizacao='bloqueada'`, `estado_operacional='ocioso'`, `reserva_versao=0`, e faz `flush()` (não `commit`; o commit pertence ao chamador, neste caso o serviço `repor_configuracao()`).
   - Se **já existir**, não altera nada (`sessao.get` devolve a linha existente e a função retorna sem modificar campos).

---

## 2. Valores iniciais de um registo `task_queue` criado por esta operação

Conforme o código de `_garante_registro_task_queue()`:

| Campo | Valor inicial |
| --- | --- |
| `task_id` | O `task_id` da tarefa |
| `autorizacao` | `'bloqueada'` |
| `estado_operacional` | `'ocioso'` |
| `reserva_versao` | `0` |
| Campos de reserva (`reservado_por`, etc.) | Não preenchidos (NULL, valor default da coluna) |
| `criado_em` / `atualizado_em` | `_agora_actual()` (defaults da coluna) |

**Confirmação:** a tarefa **não fica autorizada para execução**. A autorização é `'bloqueada'` (um dos valores de `ESTADOS_AUTORIZACAO = ('bloqueada', 'autorizada', 'suspensa')`), e o estado operacional é `'ocioso'` sem campos de reserva preenchidos. Não há ativação nem autorização de execução.

---

## 3. Alteração a registos preexistentes de `task_queue`

**Não altera.** `_garante_registro_task_queue()` é explícito:

```python
"""Nao altera registos existentes."""
```

- Se a linha já existe em `task_queue`, a função apenas a lê e retorna; não modifica `autorizacao`, `estado_operacional` nem qualquer outro campo.
- O único efeito em `task_queue` é a **criação de uma nova linha** quando não existia (com valores de bloqueio/ocioso acima), necessária para satisfazer a FK `task_queue_audit.task_id → task_queue.task_id`.
- Não há alteração à autorização individual nem ao estado operacional de qualquer registo preexistente.

---

## 4. Diff integral acumulado do Bloco 4.3 nos dois ficheiros autorizados

### 4.1 `app/admin/tarefas_agendadas.py`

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

### 4.2 `tests/test_tarefas_agendadas.py`

Acrescenta a secção "Bloco 4.3: repor configuração original (POST)" com o helper `_repor_csrf_token` e 10 testes:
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

### 4.3 Exceto relevante do serviço (`app/tasks/agendamento.py`)

```python
def repor_configuracao(
    task_id: str,
    responsavel: str = None,
    origem: str = 'manual',
    motivo: str = None,
    versao_esperada: Any = _NAO_ENVIADO,
) -> tuple:
    # Validar task_id e obter os valores originais do registry.
    try:
        spec = registry.obter_task(task_id)
    except ErroRegisto:
        raise

    sessao = models.obter_sessao()
    try:
        config, alterado = models.configurar_config(
            sessao,
            task_id=task_id,
            agendamento=None,           # limpa override (NULL)
            activa=spec.activa,         # recupera valor do registry
            timeout_s=None,             # limpa override
            tentativas_max=None,        # limpa override
            versao_esperada=versao_esperada,
            responsavel=responsavel,
            origem=origem,
            motivo=motivo,
        )
        sessao.commit()
        return config, alterado
    except Exception:
        sessao.rollback()
        raise
    finally:
        sessao.close()
```

### 4.4 Exceto relevante do helper (`app/tasks/models.py`)

```python
def _garante_registro_task_queue(sessao: Session, task_id: str) -> TaskQueue:
    """Garante registo em task_queue (necessario para FK de task_queue_audit).

    Nao altera registos existentes. Criados com autorizacao bloqueada e
    estado ocioso, sem campos de reserva (compatível com as CHECKs).
    """
    linha = sessao.get(TaskQueue, task_id)
    if linha is None:
        linha = TaskQueue(
            task_id=task_id,
            autorizacao='bloqueada',
            estado_operacional='ocioso',
            reserva_versao=0,
        )
        sessao.add(linha)
        sessao.flush()
    return linha
```

E a chamada dentro de `configurar_config()` (linha 1205–1206):

```python
        # Garantir registo em task_queue (necessario para FK da auditoria).
        _garante_registro_task_queue(sessao, task_id)
```

---

## 5. Resumo do comportamento

- Quando a tarefa **não tem registo em `task_queue`**, `_garante_registro_task_queue()` **cria uma nova linha** com `autorizacao='bloqueada'` e `estado_operacional='ocioso'`, necessária para a FK da auditoria. Essa linha é criada com `flush()` dentro da transação do serviço e commitada por `repor_configuracao()`.
- Quando a tarefa **já tem registo em `task_queue`**, a função **não altera nada**.
- Em nenhum caso a tarefa fica autorizada para execução (`autorizacao='bloqueada'`).
- Não há alteração a registos preexistentes de `task_queue` além da criação condicional descrita.
