# PIPE — Revisão final do Bloco 4.0 (read-only)

**Data:** 2026-12-07
**Base:** `d7404e2` (Bloco 3, local, sem push)
**Modo:** exclusivamente read-only. Sem edições, sem testes, sem commit/push.

## 1. Estado Git

- **Branch:** `main`
- **HEAD:** `d7404e2796d5d2a252630c7e3a781b11d1445dec` (`d7404e2`)
- **`git status --short`:**
```
 M app/tasks/agendamento.py
 M app/tasks/models.py
 M tests/test_tasks_agendamento.py
 M tests/test_tasks_models.py
?? RELATORIO_BLOCO1_AGENDAMENTO.md
?? RELATORIO_BLOCO2_SCHEDULER.md
?? RELATORIO_BLOCO3_POLLING.md
?? RELATORIO_BLOCO4_0.md
?? RELATORIO_CORRECAO_FALLBACK_SCHEDULER.md
?? RELATORIO_REVISAO_BLOCO2.md
```
- **`origin/main`:** `cf3d451` → HEAD está **1 commit à frente** (Bloco 3).
- **Sem commit e sem push** (último commit `d7404e2`, anterior a esta implementação).

## 2. Diffs completos

### 2.1 `app/tasks/agendamento.py`
```diff
@@ -46,6 +46,7 @@ def configurar_agendamento(
     activa: Any = _NAO_ENVIADO,
     timeout_s: Any = _NAO_ENVIADO,
     tentativas_max: Any = _NAO_ENVIADO,
+    versao_esperada: Any = _NAO_ENVIADO,
     responsavel: str = None,
     origem: str = 'manual',
     motivo: str = None,
@@ -55,6 +56,10 @@ def configurar_agendamento(
     Valida `task_id` contra o registry e `agendamento_dict` através de
     `agendamento_de_dict()`, depois delega a escrita a `configurar_config()`.
 
+    `versao_esperada` (opcional) activa o controlo de concorrencia otimista:
+    quando fornecido, a escrita so vence se a versao persistida corresponder,
+    evitando lost updates de formularios desatualizados.
+
     Abre a sua própria sessão, faz `commit` em sucesso, `rollback` em
     exceção e fecha a sessão em `finally`.
 
@@ -84,6 +89,7 @@ def configurar_agendamento(
             activa=activa,
             timeout_s=timeout_s,
             tentativas_max=tentativas_max,
+            versao_esperada=versao_esperada,
             responsavel=responsavel,
             origem=origem,
             motivo=motivo,
@@ -102,6 +108,7 @@ def repor_configuracao(
     responsavel: str = None,
     origem: str = 'manual',
     motivo: str = None,
+    versao_esperada: Any = _NAO_ENVIADO,
 ) -> tuple:
@@ -109,6 +116,8 @@ def repor_configuracao(
     `tentativas_max=None`, recuperando os valores originais do registry.
     Tudo via `configurar_config()`, preservando versionamento e auditoria.
 
+    `versao_esperada` (opcional) activa o controlo de concorrencia otimista.
+
@@ -129,6 +138,7 @@ def repor_configuracao(
             activa=spec.activa,         # recupera valor do registry
             timeout_s=None,             # limpa override
             tentativas_max=None,        # limpa override
+            versao_esperada=versao_esperada,
             responsavel=responsavel,
             origem=origem,
             motivo=motivo,
```

### 2.2 `app/tasks/models.py`
```diff
@@ -88,6 +88,17 @@ def agora() -> datetime:
 _NAO_ENVIADO = object()
 
 
+def _eh_colisao_chave_task_config(erro: IntegrityError) -> bool:
+    """True apenas para colisao de chave primaria/unica em task_config.task_id."""
+    msg = str(erro).lower()
+    return 'task_config.task_id' in msg and (
+        'unique' in msg or 'primary key' in msg)
+
+
 def _garante_registro_task_queue(sessao: Session, task_id: str) -> TaskQueue:
@@ -1000,6 +1011,7 @@ def configurar_config(
     activa: Any = _NAO_ENVIADO,
     timeout_s: Any = _NAO_ENVIADO,
     tentativas_max: Any = _NAO_ENVIADO,
+    versao_esperada: Any = _NAO_ENVIADO,
     agora: datetime = None,
@@ -1026,6 +1038,24 @@ def configurar_config(
     """
     momento = agora or _agora_actual()
 
+    if versao_esperada is not _NAO_ENVIADO:
+        if (not isinstance(versao_esperada, int)
+                or isinstance(versao_esperada, bool)
+                or versao_esperada < 0):
+            raise ValueError(
+                'versao_esperada tem de ser um inteiro nao negativo '
+                f'(recebido: {versao_esperada!r}).')
+
@@ -1060,6 +1090,12 @@ def configurar_config(
         config = sessao.get(TaskConfig, task_id)
         if config is None:
+            if versao_esperada is not _NAO_ENVIADO and versao_esperada != 0:
+                raise ValueError(
+                    f'Conflito de concorrencia em task_config para {task_id!r}: '
+                    f'a configuracao nao existe mas foi esperada a versao '
+                    f'{versao_esperada}.')
             config = TaskConfig(...)
             sessao.add(config)
-            sessao.flush()
+            try:
+                sessao.flush()
+            except IntegrityError as erro:
+                sessao.rollback()
+                if _eh_colisao_chave_task_config(erro):
+                    raise ValueError(
+                        f'Conflito de concorrencia em task_config para '
+                        f'{task_id!r}: a configuracao foi criada por outra '
+                        f'transacao.') from None
+                raise
             criado = True
@@ -1121,6 +1166,10 @@ def configurar_config(
         if not criado:
+            versao_cond = (versao_lida if versao_esperada is _NAO_ENVIADO
+                           else versao_esperada)
             resultado = sessao.execute(
                 text('UPDATE task_config SET ... '
-                     'WHERE task_id = :task_id AND versao = :versao_lida'),
+                     'WHERE task_id = :task_id AND versao = :versao_cond'),
                 {..., 'versao_cond': versao_cond})
             if resultado.rowcount == 0:
                 sessao.rollback()
                 raise ValueError(...)
-            config.versao = versao_lida + 1
+            config.versao = versao_cond + 1
```

### 2.3 `tests/test_tasks_models.py` (+9 testes)
`test_configurar_config_versao_esperada_correta`, `..._desatualizada`,
`..._criacao_versao_esperada_zero`, `..._criacao_versao_esperada_nao_zero`,
`..._criacao_concorrente_colisao_pk`, `..._integridade_outra_repropaga`,
`..._versao_esperada_invalida` (parametrizado), `..._sem_versao_esperada_compatibilidade`.

### 2.4 `tests/test_tasks_agendamento.py` (+5 testes)
`test_configurar_agendamento_versao_esperada_correta`, `..._desatualizada`,
`test_repor_configuracao_versao_esperada_correta`, `..._desatualizada`,
`test_configurar_agendamento_sem_versao_esperada_compatibilidade`.

## 3. Explicações

### 3.1 `_eh_colisao_chave_task_config()`
```python
msg = str(erro).lower()
return 'task_config.task_id' in msg and ('unique' in msg or 'primary key' in msg)
```
Só o padrão do SQLite `UNIQUE constraint failed: task_config.task_id` (PK/único) é convertido em conflito. Outros `IntegrityError` (CHECK, FK, NOT NULL) não coincidem e são re-levantados.

### 3.2 Rollback integral (config + auditoria)
Config e auditoria (`TaskQueueAudit`) são escritas na mesma sessão/transação. Em conflito (`rowcount == 0`) ou colisão de PK, `sessao.rollback()` desfaz tudo (a auditoria ainda não tinha flush). Os serviços têm `except: rollback; raise` e `finally: close`.

### 3.3 Duas sessões em simultâneo
- **Actualização:** ambas lêem `N`; `UPDATE ... WHERE versao = N`; a primeira confirma (`N+1`), a segunda `rowcount == 0` → `ValueError` + rollback. Só uma vence.
- **Criação:** ambas vêem linha ausente; a segunda colide na PK → `ValueError` + rollback, sem auditoria parcial. (Lock em falta → `OperationalError` transitório, também com rollback.)

## 4. Resultados reais (executados na implementação)
- `pytest tests/test_tasks_models.py tests/test_tasks_agendamento.py -q` → **73 passed**
- Regressão (`runtime`, `scheduler_reconfigurar`, `queue`, `authorization`) → **85 passed**
- `git diff --check` → limpo