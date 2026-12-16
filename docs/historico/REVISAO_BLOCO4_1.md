# PIPE — Revisão final do Bloco 4.1 (read-only)

**Data:** 2026-12-07
**Base:** `d7404e2` + alterações locais do Bloco 4.0
**Modo:** apresentação de evidências. Sem alterações ao código, sem testes, sem commit/push.

## 1. Estado Git

- **Branch:** `main`
- **HEAD:** `d7404e2796d5d2a252630c7e3a781b11d1445dec` (`d7404e2`)
- **`origin/main`:** `cf3d451` (HEAD 1 commit à frente — Bloco 3)
- **Sem commit e sem push.**

**Separação de alterações:**
- **Bloco 4.0** (local, aprovado): `app/tasks/models.py`, `app/tasks/agendamento.py`, `tests/test_tasks_models.py`, `tests/test_tasks_agendamento.py`.
- **Bloco 4.1** (local, por rever): `app/admin/tarefas_agendadas.py`, `app/templates/admin/tarefas_agendadas/index.html`, `app/templates/admin/tarefas_agendadas/detalhe.html`, `tests/test_tarefas_agendadas.py`.
- Restantes untracked: relatórios `.md`.

## 2. Diffs completos

### 2.1 `app/admin/tarefas_agendadas.py`
```diff
@@ -4,6 +4,9 @@ Fase 1 — consulta (GET).
 Fase 2 — gestão de autorizações (POST), reutilizando exclusivamente a lógica
 de transições existente em app/tasks/authorization.py.
 """
+import json
+from datetime import datetime
+
 from flask import Blueprint, render_template, abort, flash, redirect, url_for, request
@@ -16,9 +19,71 @@ from app.tasks.registry import ErroRegisto
+from app.tasks.schedules import (
+    FUSO_PADRAO,
+    agendamento_de_dict,
+    para_trigger,
+)
 
 tarefas_agendadas = Blueprint('tarefas_agendadas', __name__, url_prefix='/admin')
 
+_NOME_ORFAO = 'Não registada no código atual'
+
+def _carregar_registry() -> dict:
+    try:
+        registry.descobrir()
+    except Exception:
+        pass
+    return {spec.id: spec for spec in registry.listar_tasks()}
+
+def _resumo_agendamento(agg) -> str:
+    p = agg.parametros
+    if agg.tipo == 'diario': return f'Diário {p["hora"]:02d}:{p["minuto"]:02d}'
+    if agg.tipo == 'semanal': ...
+    if agg.tipo == 'mensal': ...
+    if agg.tipo == 'intervalo': ...
+    if agg.tipo == 'cron': ...
+    return agg.tipo
+
+def _agendamento_efetivo(config, spec):
+    activa = spec.activa if config is None else config.activa
+    if not activa:
+        return 'desativada', None, 'desativada'
+    if config is not None and config.agendamento:
+        try:
+            agg = agendamento_de_dict(json.loads(config.agendamento))
+        except (TypeError, ValueError):
+            return 'invalida', None, 'inválido'
+    else:
+        agg = spec.agendamento
+    if agg is None:
+        return 'sem_agendamento', None, 'sem agendamento'
+    try:
+        trigger = para_trigger(agg, fuso=FUSO_PADRAO)
+        proxima = trigger.get_next_fire_time(None, datetime.now(FUSO_PADRAO))
+    except Exception:
+        return 'invalida', None, 'inválido'
+    return 'agendada', proxima, _resumo_agendamento(agg)
```
`listar()` passa a união `set(specs) | set(configs) | set(filas)`; `detalhe()` passa a usar `spec`/`config`/`fila` com `tem_registry`/`tem_task_queue`, 404 só se ausente de ambos.

### 2.2 `app/templates/admin/tarefas_agendadas/index.html`
- Acrescenta colunas `<th>Agendamento</th>` e `<th>Próxima execução</th>`.
- Células: `item.agendamento_resumo`, `item.estado_proxima` + `item.proxima_execucao`; guards `{% if item.autorizacao %}` e `item.estado_operacional or '—'`.

### 2.3 `app/templates/admin/tarefas_agendadas/detalhe.html`
- Cabeçalho/table usam `task_id` (não `registo.task_id`).
- Bloco de autorização/estado guardado por `{% if tem_task_queue %}`; alerta de órfão `{% if not tem_registry %}`.
- Nova secção "Agendamento" read-only (`{% if tem_registry %}`): resumo, estado, próxima execução, versão, activa.
- Nota: termina sem newline final (cosmético).

### 2.4 `tests/test_tarefas_agendadas.py`
Acrescenta `_inserir_config`, `_registar_tarefa_4_1` e 6 testes: união sem duplicados, listagem com tarefa sem TaskQueue, detalhe sem TaskQueue (sem ações de autorização), órfão read-only, quatro estados, próxima execução + Europe/Lisbon.

## 3. Explicações técnicas

### 3.1 Configuração efetiva sem `task_config`
`_agendamento_efetivo(None, spec)`: `activa = spec.activa`; `agg = spec.agendamento`; se `None` → `sem_agendamento`; caso contrário calcula o trigger.

### 3.2 Override inválido e fallback
`json.loads` + `agendamento_de_dict` dentro de `try`; `except (TypeError, ValueError)` → `('invalida', None, 'inválido')`. **Não há fallback para `spec.agendamento` na UI** — o estado inválido é exposto (ao contrário do scheduler, que repõe o original no job).

### 3.3 Proteção de órfãos no backend
- `listar()`: `tem_registry=False` → `nome/categoria = _NOME_ORFAO`, sem campos editáveis.
- `detalhe()`: `tem_registry=False` → alerta; secção de autorização exige `tem_registry and tem_task_queue and not eh_sistema`.
- Rotas POST de autorização inalteradas (`_obter_contexto_tarefa` exige TaskQueue; `spec is None` rejeita).

### 3.4 Quatro estados e próxima execução
`desativada` (`activa=False`) · `sem_agendamento` · `invalida` (override inválido) · `agendada` (`para_trigger(agg, FUSO_PADRAO)` + `get_next_fire_time(None, now(Europe/Lisbon))`), cálculo local sem worker.

## 4. Nota
O `detalhe.html` termina sem newline final (cosmético). Sem alterações a `scheduler.py`/`polling.py`/`worker.py`/executor/autorização/TaskQueue/esquema.