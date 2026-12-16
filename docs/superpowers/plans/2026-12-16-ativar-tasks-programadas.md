# Ativar tasks programadas — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ativar as tasks de negócio e notificações do PIPE (`combustiveis`, `euromilhoes`, `pipeline_manha`) que estão desactivadas por `PIPE_TASKS_ARMADO=0` e por `autorizacao='bloqueada'` na `task_queue`, mantendo as tasks de sistema (`backup_bd`, `backup_tasks_db`) a funcionar.

**Architecture:** Duas barreiras impedem a execução: (1) a barreira global `PIPE_TASKS_ARMADO` (executor.py `_armado()` só autoriza negócio quando o valor é `"1"`); (2) a autorização individual `task_queue.autorizacao` (só `'autorizada'` avança). O plano sobe a barreira global para `"1"` no worker e autoriza individualmente cada tarefa via `app.tasks.authorization.autorizar_tarefa`. Não há alteração de código de produção — apenas variável de ambiente, contentor e registos na BD `tasks.db`.

**Tech Stack:** Docker Compose, `python -m app.tasks.worker`, APScheduler, SQLite `instance/tasks.db`, `app/tasks/authorization.py`.

**Spec:** Estado_Atual.md, auditoria de tasks (sessão actual), app/tasks/authorization.py, app/tasks/executor.py, docker-compose.yml.

## Global Constraints

- `PIPE_TASKS_ARMADO` deve ser exactamente o literal `"1"` para autorizar negócio (executor.py:76-83).
- Não alterar `app/tasks/`, `app/admin/`, `config.py`, `.env.example`, `.env` (salvo o docker-compose do worker).
- O `docker-compose.yml` do servidor é local e não rastreado: editar directamente no servidor e aplicar com `docker compose up -d --build pipe-worker`.
- Não executar migration: as tabelas de tasks já existem (criadas por `criar_esquema()`).
- Manter `backup_bd` e `backup_tasks_db` a funcionar (categoria sistema, já executam com `ARMADO=0`).
- PT-PT em mensagens, comentários e documentação.

## Review Focus

- `PIPE_TASKS_ARMADO=1` no contentor `pipe-worker` em runtime (`docker inspect`).
- `task_queue.autorizacao='autorizada'` para `combustiveis`, `euromilhoes`, `pipeline_manha`.
- `task_execution` regista `sucesso` nas próximas janelas agendadas (ou em execução forçada de validação).
- `backup_bd`/`backup_tasks_db` continuam a executar diariamente (03:00 / 03:30) sem regressão.
- Nenhuma escrita em `pipe.db` (BD funcional) por este plano.

---

### Task 1: Backup pré-ativação

**Files:**
- Test: nenhum (operação de servidor)

- [ ] **Step 1: Fazer backup de `tasks.db`, `pipe.db`, `docker-compose.yml` e `.env`**

Run:
```bash
cp /opt/pipe/instance/tasks.db /tmp/opencode/tasks.db.antes-ativacao-$(date +%Y%m%d%H%M%S)
cp /opt/pipe/instance/pipe.db /tmp/opencode/pipe.db.antes-ativacao-$(date +%Y%m%d%H%M%S)
cp /home/felipejn/pipe/docker-compose.yml /tmp/opencode/docker-compose.yml.antes-ativacao
cp /home/felipejn/pipe/.env /tmp/opencode/.env.antes-ativacao 2>/dev/null || true
ls -la /tmp/opencode/*antes-ativacao*
```
Expected: 4 ficheiros copiados (3 se `.env` não existir no servidor).

---

### Task 2: Subir barreira global `PIPE_TASKS_ARMADO=1` no worker

**Files:**
- Modify: `/home/felipejn/pipe/docker-compose.yml` linha 46 (`PIPE_TASKS_ARMADO: "0"` → `"1"`)

- [ ] **Step 1: Alterar `PIPE_TASKS_ARMADO` para `"1"` no serviço `pipe-worker`**

```bash
cd /home/felipejn/pipe
sed -i 's/PIPE_TASKS_ARMADO: "0"/PIPE_TASKS_ARMADO: "1"/' docker-compose.yml
grep PIPE_TASKS_ARMADO docker-compose.yml
```
Expected: `PIPE_TASKS_ARMADO: "1"` aparece apenas no serviço `pipe-worker`.

- [ ] **Step 2: Verificar que a web não tem a variável (usa default 0 — inofensivo)**

Run: `grep -n PIPE_TASKS_ARMADO docker-compose.yml` — deve aparecer uma única vez (worker).

---

### Task 3: Rebuild e recriar o contentor `pipe-worker`

**Files:** nenhum

- [ ] **Step 1: Rebuild da imagem e recriar apenas o contentor worker**

Run:
```bash
cd /home/felipejn/pipe
docker compose up -d --build pipe-worker
docker compose ps
```
Expected: `pipe-worker` em `Up`, `pipe` inalterado (mesmo ID/contentor).

- [ ] **Step 2: Confirmar `PIPE_TASKS_ARMADO=1` em runtime**

Run:
```bash
docker inspect pipe-worker --format '{{range .Config.Env}}{{println .}}{{end}}' | grep PIPE_TASKS_ARMADO
```
Expected: `PIPE_TASKS_ARMADO=1`.

---

### Task 4: Autorizar individualmente as três tarefas de negócio/notificações

**Files:**
- Create: `/tmp/opencode/autorizar_tasks.py` (script temporário, não commitado)

- [ ] **Step 1: Criar script que autoriza `combustiveis`, `euromilhoes`, `pipeline_manha`**

O script usa `app.tasks.authorization.autorizar_tarefa` com sessão de `tasks.db` e faz `commit`. Tarefas já autorizadas são idempotentes (não geram auditoria).

```python
import os, sys
sys.path.insert(0, '/home/felipejn/pipe')
from app import create_app
from app.tasks import models
from app.tasks.authorization import autorizar_tarefa

app = create_app()
with app.app_context():
    sessao = models.obter_sessao()
    try:
        for task_id in ('combustiveis', 'euromilhoes', 'pipeline_manha'):
            alterado = autorizar_tarefa(
                sessao, task_id=task_id,
                responsavel='admin-ativacao-tasks',
                origem='manual',
                motivo='Ativacao de task programada: PIPE_TASKS_ARMADO=1.',
            )
            print(f'{task_id}: autorizado={alterado}')
        sessao.commit()
        print('Commit efectuado.')
    except Exception:
        sessao.rollback()
        raise
    finally:
        sessao.close()
```

- [ ] **Step 2: Executar o script e confirmar autorização**

Run:
```bash
cd /home/felipejn/pipe
python /tmp/opencode/autorizar_tasks.py
```
Expected: `combustiveis: autorizado=True`, `euromilhoes: autorizado=True`, `pipeline_manha: autorizado=True` (ou `False` se já estivessem autorizadas).

- [ ] **Step 3: Confirmar na BD `task_queue`**

Run:
```bash
python3 -c "
import sqlite3
c=sqlite3.connect('/opt/pipe/instance/tasks.db')
for r in c.execute(\"SELECT task_id, autorizacao FROM task_queue WHERE task_id IN ('combustiveis','euromilhoes','pipeline_manha') ORDER BY task_id\"):
    print(r)
"
```
Expected: `('combustiveis', 'autorizada')`, `('euromilhoes', 'autorizada')`, `('pipeline_manha', 'autorizada')`.

---

### Task 5: Validar execução das tarefas

**Files:** nenhum

- [ ] **Step 1: Forçar execução manual de cada tarefa para validar (sem esperar a janela agendada)**

Criar um script que use `Executor.executar(task_id)` para cada tarefa e imprima o estado. Nota: `euromilhoes` só processa sorteios <= hoje e pode retornar 'Não há sorteios pendentes' (sucesso sem trabalho); `combustiveis` só executa às terças (hoje é quarta) — pode retornar ignorado pelo serviço; `pipeline_manha` executa resumo+tarefas+calendário.

Run:
```bash
python3 -c "
import sys; sys.path.insert(0, '/home/felipejn/pipe')
from app import create_app
from app.tasks import models, registry
from app.tasks.executor import Executor
from app.tasks.jobs import backup_bd, backup_tasks_db, combustiveis, euromilhoes, pipeline_manha  # noqa
registry.descobrir()
app = create_app()
with app.app_context():
    ex = Executor(models.uri_padrao())
    for tid in ('combustiveis','euromilhoes','pipeline_manha'):
        r = ex.executar(tid, origem='manual-validacao')
        print(tid, r.estado, '|', r.erro or r.mensagem)
"
```
Expected: estado `sucesso` ou `ignorada` com razão legítima (não `bloqueada` nem erro de autorização).

- [ ] **Step 2: Confirmar `task_execution` com as novas execuções**

Run: consultar `task_execution` ordenado por `inicio DESC` e verificar entradas recentes para as três tarefas com `estado='sucesso'`.

---

### Task 6: Verificação final e rollback opcional

- [ ] **Step 1: Verificar que `backup_bd` e `backup_tasks_db` continuam a executar (próximas janelas 03:00 / 03:30 ou últimos registos)**

Run: consultar `task_execution` e `backup_registo`; confirmar entradas recentes com `estado='sucesso'` e `valido=1`.

- [ ] **Step 2: Rollback (apenas se algo falhar)**

```bash
# reverter docker-compose
sed -i 's/PIPE_TASKS_ARMADO: "1"/PIPE_TASKS_ARMADO: "0"/' docker-compose.yml
docker compose up -d --build pipe-worker
# reverter autorizacao na task_queue via script inverso (autorizar_tarefa é idempotente; para bloquear usar app.tasks.authorization.bloquear_tarefa)
```

---

**Nota de execução:** recomendado **Native** — são 6 tarefas operacionais com ordem estrita sobre o servidor de produção; um subagent por tarefa adiciona contexto sem benefício para comandos de `docker` e `sqlite3`.

Plan complete and saved to `docs/superpowers/plans/2026-12-16-ativar-tasks-programadas.md`. Please review the plan. Does it capture what you want, and which execution approach should we use (Native — I implement myself in this session, or Subagent-driven)?
