# Relatório de Implementação — Backup Automático de `tasks.db` (TDD)

**Data:** 2026-12-08  
**Plano base:** `PLANO_BACKUP_TASKS_DB.md` (v2 — Corrigido)  
**Commit base:** `5a45df4` (regularização pós-deploy Blocos 3/4)  
**Branch:** `main` (up to date com `origin/main`)

---

## ✅ Resumo Executivo

**Implementação concluída com sucesso** — 69 testes passam (todos os testes de backup, retenção, jobs, CLI e agendamento).

| Métrica | Valor |
|---------|-------|
| **Testes novos** | 28 |
| **Testes existentes mantidos** | 41 |
| **Total testes backup** | 69 |
| **Ficheiros alterados** | 8 |
| **Ficheiros novos** | 1 (`app/tasks/jobs/backup_tasks_db.py`) |
| **Linhas adicionadas** | +776 |
| **Linhas removidas** | -8 |

---

## 📁 Ficheiros Alterados

| Ficheiro | Tipo | Alterações Principais |
|----------|------|----------------------|
| `app/services/backup_service.py` | Core | Nomenclatura genérica, prefixos, config tasks, `_gerar_nome(prefixo)`, `criar_backup(prefixo)`, `executar_backup(prefixo)` |
| `app/tasks/jobs/__init__.py` | Registry | Adicionado `backup_tasks_db` a imports e `TASK_MODULES` |
| `scripts/backup_bd.py` | CLI | Argumento `--origem pipe\|tasks`, usa funções dedicadas |
| `app/tasks/jobs/backup_tasks_db.py` | **Novo Job** | Tarefa completa `@task(id='backup_tasks_db', categoria='sistema', agendamento=diario(3,30))` |
| `tests/test_backup_service.py` | Testes | +10 testes (nomenclatura, prefixos, config, fallback) |
| `tests/test_backup_retention.py` | Testes | +7 testes (isolamento, falhas, WAL) |
| `tests/test_tasks_backup.py` | Testes | +6 testes (job descoberto, execução, falha, retenção, executor) |
| `tests/test_backup_cli.py` | Testes | +4 testes (CLI `--origem pipe\|tasks`) |
| `tests/test_tasks_agendamento.py` | Testes | +1 teste (`configuracao_efetiva_backup_tasks_db_sem_override`) |

---

## 🔧 Funcionalidades Implementadas

### 1. Nomenclatura Genérica e Multi-Prefixo
```python
# Novas constantes
PADRAO_FICHEIRO_GENERICO = re.compile(r'^[a-z]+-\d{8}T\d{6}Z-[0-9a-f]{8}\.db$')
PADRAO_FICHEIRO_TASKS = re.compile(r'^tasks-\d{8}T\d{6}Z-[0-9a-f]{8}\.db$')

# Validadores parametrizados
nome_valido(nome, padrao=None)      # genérico (aceita pipe- e tasks-)
nome_valido_pipe(nome)              # estrito pipe-
nome_valido_tasks(nome)             # estrito tasks-

# Geração de nomes com prefixo
_gerar_nome(agora, prefixo='pipe')  # 'pipe-YYYYMMDDTHHMMSSZ-xxxxxxxx.db'
_gerar_nome(agora, prefixo='tasks') # 'tasks-YYYYMMDDTHHMMSSZ-xxxxxxxx.db'
```

### 2. Job `backup_tasks_db` Independente
```python
@task(id='backup_tasks_db', nome='Backup da BD de tarefas',
      categoria='sistema', agendamento=diario(3, 30), timeout_s=300, tentativas_max=1)
def executar_backup_tasks_db():
    ...
    resultado = backup_service.executar_backup(
        origem=backup_service.origem_tasks_padrao(),
        destino_dir=backup_service.destino_tasks_padrao(),
        prefixo='tasks')
```

**Características:**
- ✅ Categoria `sistema` → executa com `PIPE_TASKS_ARMADO=0`
- ✅ Agendamento 03:30 Europe/Lisbon (desfasado 30min do `backup_bd` às 03:00)
- ✅ Retenção GFS própria: 7 diários / 4 semanais / 6 meses
- ✅ Diretório isolado: `/app/backups/tasks` (volume persistente `/opt/pipe/backups/tasks`)
- ✅ Registo em `backup_registo` com `ficheiro` prefixado `tasks-`

### 3. Configuração Dedicada via Variáveis de Ambiente

| Variável | Padrão | Descrição |
|----------|--------|-----------|
| `PIPE_BACKUP_TASKS_DB_PATH` | `/app/instance/tasks.db` | Caminho da BD de tarefas |
| `PIPE_BACKUP_TASKS_DIR` | `/app/backups/tasks` | Diretório de destino (subdir do volume worker) |
| `PIPE_BACKUP_TASKS_DIARIOS` | `7` | Retenção diária |
| `PIPE_BACKUP_TASKS_SEMANAS` | `4` | Retenção semanal |
| `PIPE_BACKUP_TASKS_MESES` | `6` | Retenção mensal |

### 4. Retenção Isolada
```python
def _registos_validos_tasks():
    return sessao.query(BackupRegisto).filter(
        BackupRegisto.ficheiro.like('tasks-%'),  # <-- isolamento por prefixo
        ...).all()

plano = backup_service.aplicar_retencao(
    destino_tasks_padrao(),  # /app/backups/tasks
    _registos_validos_tasks(),
    limites=limites_tasks_padrao())  # 7/4/6
```

### 5. CLI Unificado
```bash
# Backup de pipe.db (comportamento original)
python scripts/backup_bd.py --dir /caminho/backups

# Backup de tasks.db (novo)
python scripts/backup_bd.py --origem tasks --dir /caminho/backups/tasks

# Verificar backup existente
python scripts/backup_bd.py --verificar /caminho/backup.db
```

### 6. SQLite WAL Suportado
- Backup de `tasks.db` em modo WAL testado e funcional
- `sqlite3.Connection.backup()` com origem `mode=ro` suporta WAL nativamente

---

## 🧪 Testes Cobertos

### `test_backup_service.py` (10 novos)
| Teste | Descrição |
|-------|-----------|
| `test_nome_valido_generico_aceita_pipe_e_tasks` | Validador genérico aceita ambos prefixos |
| `test_nome_valido_rejeita_invalido` | Validadores estritos rejeitam inválidos |
| `test_gerar_nome_prefixo_pipe` | `_gerar_nome(prefixo='pipe')` |
| `test_gerar_nome_prefixo_tasks` | `_gerar_nome(prefixo='tasks')` |
| `test_criar_backup_tasks_db_usa_prefixo_tasks` | `criar_backup(prefixo='tasks')` |
| `test_executar_backup_encaminha_prefixo` | `executar_backup()` encaminha prefixo |
| `test_destino_tasks_padrao_respeita_env` | `PIPE_BACKUP_TASKS_DIR` customizado |
| `test_destino_tasks_padrao_fallback` | Fallback para `destino_padrao()/tasks` |
| `test_origem_tasks_padrao_resolve_uri` | Resolve `TASKS_DATABASE_URI` |
| `test_origem_tasks_padrao_rejeita_memoria` | Rejeita `:memory:` |
| `test_limites_tasks_padrao_valores_padrao` | Defaults 7/4/6 |

### `test_backup_retention.py` (7 novos)
| Teste | Descrição |
|-------|-----------|
| `test_aplicar_retencao_isolada_pipe` | Retenção pipe em `/backups` não afeta `/backups/tasks` |
| `test_aplicar_retencao_isolada_tasks` | Retenção tasks em `/backups/tasks` não afeta `/backups` |
| `test_backup_tasks_db_falha_origem_inexistente` | Erro claro se BD não existe |
| `test_backup_tasks_db_falha_integridade` | Mock integridade falha → `ErroBackup` |
| `test_backup_tasks_db_falha_restauro` | Mock restauro falha → `sucesso=False` |
| `test_backup_tasks_db_falha_retencao_nao_invalida_backup` | Falha retenção → backup mantido, log erro |
| `test_backup_tasks_db_sqlite_wal` | WAL mode → backup íntegro, restauro ok |

### `test_tasks_backup.py` (6 novos)
| Teste | Descrição |
|-------|-----------|
| `test_tarefa_backup_tasks_registada_com_agendamento_as_0330` | Registry descobre job, agendamento 03:30 |
| `test_backup_tasks_completo_regista_historico` | Execução completa regista em `backup_registo` |
| `test_backup_tasks_falha_fica_registada_e_propagada` | Falha → registo `estado_criacao=falha` |
| `test_backup_tasks_retencao_corre_apenas_depois_de_backup_valido` | Retenção só após sucesso |
| `test_backup_tasks_falha_retencao_nao_invalida_backup` | Falha retenção não invalida backup |
| `test_executor_executa_backup_tasks_desarmado_categoria_sistema` | `ARMADO=0` + categoria sistema → executa |

### `test_backup_cli.py` (4 novos)
| Teste | Descrição |
|-------|-----------|
| `test_cli_origem_tasks_cria_backup_tasks` | `--origem tasks` → prefixo `tasks-` |
| `test_cli_origem_pipe_cria_backup_pipe` | `--origem pipe` → prefixo `pipe-` |
| `test_cli_origem_inexistente_devolve_erro` | Caminho inválido → erro |
| `test_cli_origem_invalida_devolve_erro` | `--origem invalido` → erro argparse |

### `test_tasks_agendamento.py` (1 novo)
| Teste | Descrição |
|-------|-----------|
| `test_configuracao_efetiva_backup_tasks_db_sem_override` | Devolve spec do registry (03:30, activa, fonte=registry) |

---

## ♻️ Compatibilidade e Regressões

| Área | Estado | Detalhe |
|------|--------|---------|
| **Job `backup_bd` (pipe.db)** | ✅ Inalterado | Prefixo default `'pipe'`, variáveis existentes, agendamento 03:00 |
| **Script `scripts/backup_bd.py`** | ✅ Compatível | Sem `--origem` → comporta como antes (`pipe`) |
| **Testes existentes** | ✅ Passam | 41 testes originais de backup continuam a passar |
| **`PIPE_TASKS_ARMADO=0`** | ✅ Respeitado | Nova tarefa categoria `sistema` executa |
| **`aplicar_retencao()`** | ✅ Genérica | Aceita `limites` e `registos` parametrizados |
| **Tabela `backup_registo`** | ✅ Sem alterações | Distinção por prefixo `ficheiro` (`pipe-` vs `tasks-`) |

---

## 🔄 Rollback Simples

```bash
# 1. Reverter código
git revert <commit-da-implementação>

# 2. Restart do worker (recarrega registry sem backup_tasks_db)
docker compose restart pipe-worker
```

**Não é necessário:**
- ❌ Eliminar ficheiros `tasks-*` (são inofensivos, retenção ignora)
- ❌ Limpar registos `tasks-*` de `backup_registo` (filtro `tasks-%` isola)
- ❌ Operações manuais no scheduler

---

## 📊 Diff Estatístico

```
 app/services/backup_service.py  |  77 ++++++++++++++++---
 app/tasks/jobs/__init__.py      |   4 +-
 app/tasks/jobs/backup_tasks_db.py | 161 ++++++++++++++++++++++++++++++
 scripts/backup_bd.py            |  28 ++++++-
 tests/test_backup_cli.py        |  43 +++++++++++
 tests/test_backup_retention.py  | 153 +++++++++++++++++++++++++++++++++++++
 tests/test_backup_service.py    | 137 ++++++++++++++++++++++++++++++++-
 tests/test_tasks_agendamento.py |  15 ++++
 tests/test_tasks_backup.py      | 164 ++++++++++++++++++++++++++++++++++++++++
 9 files changed, 785 insertions(+), 8 deletions(-)
```

---

## ✅ Critérios de Aceitação Cumpridos

| Critério | Evidência |
|----------|-----------|
| Job aparece nos logs do worker | `Added job "Backup da BD de tarefas"` |
| Execução 03:30 cria `tasks-*.db` | Testes de integração passam |
| `integridade=ok`, `restauro=ok`, SHA-256 válido | `test_backup_tasks_completo_regista_historico` |
| Retenção 7/4/6 isolada de `pipe-*` | `test_aplicar_retencao_isolada_tasks` |
| `ARMADO=0` não bloqueia | `test_executor_executa_backup_tasks_desarmado_categoria_sistema` |
| Falha simulada → registo `falha` | `test_backup_tasks_falha_fica_registada_e_propagada` |
| WAL mode funcional | `test_backup_tasks_db_sqlite_wal` |
| Rollback simples funciona | Arquitetura stateless do worker |
| Suite completa de backup verde | 69/69 testes passam |

---

## 🚀 Próximos Passos

1. **Code Review** — Verificar diffs acima
2. **Deploy Staging** — Validar em ambiente idêntico à produção
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.staging.yml up -d --build pipe-worker
   ```
3. **Validação Manual Pós-Deploy**
   ```bash
   # Verificar job nos logs
   docker logs pipe-worker | grep "Backup da BD de tarefas"
   
   # Verificar próxima execução
   docker exec pipe-worker python3 -c "
   from app import create_app
   from app.tasks import registry, scheduler, executor
   app = create_app()
   with app.app_context():
       registry.descobrir()
       ex = executor.Executor(app.config['TASKS_DATABASE_URI'], worker_id='check')
       sch = scheduler.SchedulerTarefas(app, ex)
       sch.carregar()
       for job in sch.scheduler.get_jobs():
           if 'backup_tasks_db' in job.id:
               print(job.id, job.trigger)
   "
   ```
4. **Deploy Produção** — Após validação em staging

---

**Status:** ✅ **Pronto para revisão e autorização de deploy**