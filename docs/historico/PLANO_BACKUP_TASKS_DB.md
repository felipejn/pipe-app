# Plano Técnico — Backup Automático de `tasks.db` (v2 — Corrigido)

**Data:** 2026-12-08  
**Contexto:** Auditoria pós-deploy Blocos 3/4 — Lacuna "Backup de `tasks.db` não automatizado"  
**Direção arquitetural aprovada:**
- Nova tarefa independente `backup_tasks_db`
- Horário diário 03:30 Europe/Lisbon
- Retenção GFS 7/4/6
- Reutilização do `backup_service`
- Sem nova tabela na BD

---

## 1. Análise da Implementação Atual (Resumo)

### `backup_service.py` — Já é genérico mas com hardcoding de `pipe-`
- `criar_backup(origem, destino_dir)` e `executar_backup(origem, destino_dir)` aceitam parâmetros explícitos ✅
- `origem_padrao()` resolve `pipe.db` via `SQLALCHEMY_DATABASE_URI` ou `PIPE_BACKUP_DB_PATH`
- `destino_padrao()` resolve diretório via `PIPE_BACKUP_DIR` ou `instance/backups`
- **Limitação:** `PADRAO_FICHEIRO = ^pipe-\d{8}T\d{6}Z-[0-9a-f]{8}\.db$` e `nome_valido()` hardcoded para prefixo `pipe-` ❌
- `aplicar_retencao()` usa `nome_valido()` para filtrar ficheiros ❌

### `backup_bd.py` — Job hardcoded para `pipe.db`
- Usa `backup_service.origem_padrao()` e `backup_service.destino_padrao()`
- Regista em `BackupRegisto` com `ficheiro=nome` (ex: `pipe-20261207T030000Z-abc123.db`)
- Retenção GFS via `_registos_validos()` filtrando `valido=True`

### `BackupRegisto` — Tabela única para ambas as BDs
- Colunas: `ficheiro`, `caminho`, `sha256`, `tabelas_json`, `estado_criacao`, `integridade`, `restauro`, `retencao`, `valido`, `eliminado_em`
- **Não distingue a origem** — apenas pelo prefixo do nome do ficheiro

### Volumes Docker (docker-compose.yml)
| Serviço | Host | Container | Uso |
|---------|------|-----------|-----|
| `pipe` (web) | `/opt/pipe/instance` | `/app/instance` | BDs funcionais (`pipe.db`, `tasks.db`) |
| `pipe-worker` | `/opt/pipe/backups` | `/app/backups` | **Backups (apenas worker)** |
| `pipe-worker` | `/opt/pipe/instance` | `/app/instance` | BDs funcionais (leitura) |

**Conclusão:** O diretório de backups persistente no host é `/opt/pipe/backups`, montado em `/app/backups` **apenas no worker**. O diretório `/app/instance/backups` não é partilhado nem persistente para backups.

---

## 2. Correções ao Plano Anterior

### 2.1 Nomenclatura — Eliminar dependência exclusiva de `pipe-`

**Alterações em `backup_service.py`:**

```python
# Linha ~33: Adicionar padrão genérico e manter pipe- para compatibilidade
PADRAO_FICHEIRO = re.compile(r'^pipe-\d{8}T\d{6}Z-[0-9a-f]{8}\.db$')
PADRAO_FICHEIRO_TASKS = re.compile(r'^tasks-\d{8}T\d{6}Z-[0-9a-f]{8}\.db$')
# Padrão unificado para validação genérica (qualquer prefixo válido)
PADRAO_FICHEIRO_GENERICO = re.compile(r'^[a-z]+-\d{8}T\d{6}Z-[0-9a-f]{8}\.db$')

# Substituir nome_valido() por versão parametrizada
def nome_valido(nome: str, padrao: re.Pattern = None) -> bool:
    """Valida nome contra padrão; usa PADRAO_FICHEIRO_GENERICO se nenhum fornecido."""
    padrao = padrao or PADRAO_FICHEIRO_GENERICO
    return bool(padrao.match(nome or ''))

# Manter compatibilidade
def nome_valido_pipe(nome: str) -> bool:
    return nome_valido(nome, PADRAO_FICHEIRO)

def nome_valido_tasks(nome: str) -> bool:
    return nome_valido(nome, PADRAO_FICHEIRO_TASKS)
```

**Em `aplicar_retencao()`:** Substituir `nome_valido(nome)` por `nome_valido(nome)` (usa genérico) — assim aceita tanto `pipe-*` como `tasks-*`.

**Em `_gerar_nome()`:** Adicionar parâmetro `prefixo='pipe'`:
```python
def _gerar_nome(agora=None, prefixo='pipe') -> str:
    stamp = _agora_utc(agora).strftime('%Y%m%dT%H%M%S')
    return f'{prefixo}-{stamp}Z-{uuid.uuid4().hex[:8]}.db'
```

**Em `criar_backup()`:** Passar prefixo baseado na origem ou parâmetro explícito.

---

### 2.2 Caminhos — Usar `/app/backups/tasks` (volume persistente do worker)

**Nova função `destino_tasks_padrao()`:**
```python
def destino_tasks_padrao() -> str:
    """Subdiretório tasks/ dentro do diretório de backups do worker."""
    base = destino_padrao()  # /app/backups (via PIPE_BACKUP_DIR)
    return os.path.join(base, 'tasks')
```

**Variáveis de ambiente (`.env.example`):**
```bash
# Backup de tasks.db — usa subdiretório do volume de backups existente
PIPE_BACKUP_TASKS_DIR=/app/backups/tasks
PIPE_BACKUP_TASKS_DB_PATH=/app/instance/tasks.db
PIPE_BACKUP_TASKS_DIARIOS=7
PIPE_BACKUP_TASKS_SEMANAS=4
PIPE_BACKUP_TASKS_MESES=6
```

> **Nota:** Não criar novo volume. Usar subdiretório do `/app/backups` já montado. No host: `/opt/pipe/backups/tasks/`.

---

### 2.3 Rollback — Simples, seguro, reversível

**Procedimento de rollback (apenas código + restart):**

```bash
# 1. Reverter código (git)
git revert <commit-do-plano>

# 2. Restart do worker para recarregar registry/scheduler sem o job
docker compose restart pipe-worker
```

**Não fazer:**
- ❌ Eliminar ficheiros de backup `tasks-*` (são inofensivos, retenção ignora)
- ❌ Eliminar registos `tasks-*` de `backup_registo` (são inofensivos, filtro `tasks-%` isola)
- ❌ Tentar remover job via scheduler instanciado à mão (race condition com worker ativo)

**Porquê:** O worker reinicia, carrega o registry atualizado (sem `backup_tasks_db`), o scheduler inicia sem esse job, o PollerConfig sincroniza. Estado limpo automático.

---

### 2.4 Testes — Completar matriz

| Teste | Descrição |
|-------|-----------|
| `test_nome_valido_generico_aceita_pipe_e_tasks` | `nome_valido('pipe-...')` e `nome_valido('tasks-...')` → `True` |
| `test_nome_valido_rejeita_invalido` | `backup-...`, `pipe-.db`, `tasks-` → `False` |
| `test_gerar_nome_prefixo_pipe` | `_gerar_nome(prefixo='pipe')` → `pipe-YYYYMMDDTHHMMSSZ-xxxxxxxx.db` |
| `test_gerar_nome_prefixo_tasks` | `_gerar_nome(prefixo='tasks')` → `tasks-YYYYMMDDTHHMMSSZ-xxxxxxxx.db` |
| `test_criar_backup_tasks_db_usa_prefixo_tasks` | `criar_backup(origem=..., prefixo='tasks')` gera nome `tasks-*` |
| `test_destino_tasks_padrao_respeita_env` | `PIPE_BACKUP_TASKS_DIR=/custom/path` → `destino_tasks_padrao()` retorna `/custom/path` |
| `test_destino_tasks_padrao_fallback` | Sem `PIPE_BACKUP_TASKS_DIR` → `destino_tasks_padrao()` retorna `destino_padrao()/tasks` |
| `test_aplicar_retencao_isolada_pipe` | Registos `pipe-*` + `tasks-*` → retenção `pipe` só vê `pipe-*` |
| `test_aplicar_retencao_isolada_tasks` | Registos `pipe-*` + `tasks-*` → retenção `tasks` só vê `tasks-*` |
| `test_backup_tasks_db_falha_origem_inexistente` | `tasks.db` apagado → `ErroBackup`, registo `estado_criacao=falha` |
| `test_backup_tasks_db_falha_integridade` | Mock `_integridade` retorna `False` → `ErroBackup`, sem registo válido |
| `test_backup_tasks_db_falha_restauro` | Mock `testar_restauro` retorna `False` → `sucesso=False`, registo `valido=False` |
| `test_backup_tasks_db_falha_retencao_nao_invalida_backup` | Exceção em `aplicar_retencao` → backup mantido, log de erro, registo `retencao=falha` |
| `test_backup_tasks_db_sqlite_wal` | `tasks.db` em WAL mode (`PRAGMA journal_mode=WAL`) → backup íntegro, restauro ok |
| `test_backup_tasks_db_job_descoberto_registry` | `registry.descobrir()` → `obter_task('backup_tasks_db')` existe, categoria `sistema` |
| `test_backup_tasks_db_job_carregado_scheduler` | `scheduler.carregar()` → job `task:backup_tasks_db` presente, trigger `cron[hour=3, minute=30]` |
| `test_backup_tasks_db_poller_config_sincroniza` | Alterar `task_config` para `backup_tasks_db` → PollerConfig recarrega scheduler |

---

### 2.5 Confirmação de Integração (Registry / Scheduler / PollerConfig)

**Registry:** O decorator `@task(id='backup_tasks_db', ...)` em `backup_tasks_db.py` é descoberto por `registry.descobrir()` via `TASK_MODULES` em `__init__.py`.

**Scheduler:** `SchedulerTarefas.carregar()` itera `registry.listar_tarefas()`, cria jobs para todas com `categoria='sistema'` (ignorando `PIPE_TASKS_ARMADO`). Job ID: `task:backup_tasks_db`.

**PollerConfig:** Em `PollerConfig._ler_snapshot()`, lê `TaskConfig` para `backup_tasks_db` (se houver override). `verificar()` compara fingerprint e chama `scheduler.recarregar_tudo()` se diferir. O job é recarregado com novo agendamento.

**Verificação manual pós-deploy:**
```bash
# 1. Job aparece nos logs do worker
docker logs pipe-worker | grep "Added job.*Backup da BD de tarefas"

# 2. Próxima execução agendada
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

# 3. PollerConfig ativo
docker logs pipe-worker | grep "pipe-task-config-polling"
```

---

## 3. Ficheiros a Criar/Alterar (Versão Final)

| Ficheiro | Ação | Principais Alterações |
|----------|------|----------------------|
| `app/services/backup_service.py` | **Alterar** | `PADRAO_FICHEIRO_GENERICO`, `nome_valido(parametrizada)`, `_gerar_nome(prefixo)`, `origem_tasks_padrao()`, `destino_tasks_padrao()`, `limites_tasks_padrao()`, `nome_valido_tasks()` |
| `app/tasks/jobs/backup_tasks_db.py` | **Criar** | Nova tarefa `@task(id='backup_tasks_db', categoria='sistema', agendamento=diario(3,30))` com `_registos_validos_tasks()` filtrando `ficheiro.like('tasks-%')` |
| `app/tasks/jobs/__init__.py` | **Alterar** | Adicionar `backup_tasks_db` a imports e `TASK_MODULES` |
| `scripts/backup_bd.py` | **Alterar** (opcional) | Argumento `--origem {pipe,tasks}` usa funções dedicadas |
| `tests/test_backup_service.py` | **Alterar** | Testes de nomenclatura genérica, prefixos, isolamento retenção, WAL |
| `tests/test_tasks_agendamento.py` | **Alterar** | Teste `configuracao_efetiva('backup_tasks_db')` |

---

## 4. Alterações em `backup_service.py` (Detalhado)

### Novas constantes (após linha 33)
```python
PADRAO_FICHEIRO = re.compile(r'^pipe-\d{8}T\d{6}Z-[0-9a-f]{8}\.db$')
PADRAO_FICHEIRO_TASKS = re.compile(r'^tasks-\d{8}T\d{6}Z-[0-9a-f]{8}\.db$')
PADRAO_FICHEIRO_GENERICO = re.compile(r'^[a-z]+-\d{8}T\d{6}Z-[0-9a-f]{8}\.db$')
```

### `nome_valido()` parametrizada (substitui a original ~linha 178)
```python
def nome_valido(nome: str, padrao: re.Pattern = None) -> bool:
    """Valida nome contra padrão; usa PADRAO_FICHEIRO_GENERICO se nenhum fornecido."""
    padrao = padrao or PADRAO_FICHEIRO_GENERICO
    return bool(padrao.match(nome or ''))


def nome_valido_pipe(nome: str) -> bool:
    return nome_valido(nome, PADRAO_FICHEIRO)


def nome_valido_tasks(nome: str) -> bool:
    return nome_valido(nome, PADRAO_FICHEIRO_TASKS)
```

### `_gerar_nome()` com prefixo (após linha 191)
```python
def _gerar_nome(agora=None, prefixo='pipe') -> str:
    stamp = _agora_utc(agora).strftime('%Y%m%dT%H%M%S')
    return f'{prefixo}-{stamp}Z-{uuid.uuid4().hex[:8]}.db'
```

### `criar_backup()` aceita prefixo (linha ~380)
```python
def criar_backup(origem: str = None, destino_dir: str = None,
                 agora: datetime = None, prefixo: str = 'pipe') -> ResultadoBackup:
    ...
    nome = _gerar_nome(agora, prefixo)
    ...
```

### `executar_backup()` encaminha prefixo (linha ~504)
```python
def executar_backup(origem: str = None, destino_dir: str = None,
                    testar_restauro_: bool = True,
                    agora: datetime = None, prefixo: str = 'pipe') -> ResultadoBackup:
    """Cria o backup, verifica integridade/SHA e testa o restauro."""
    inicio = time.monotonic()
    resultado = criar_backup(origem=origem, destino_dir=destino_dir,
                             agora=agora, prefixo=prefixo)
    if testar_restauro_:
        restauro = testar_restauro(
            resultado.caminho, sha256=resultado.sha256,
            tabelas_esperadas=resultado.tabelas)
        resultado.restauro = 'ok' if restauro.ok else 'falha'
        resultado.restauro_detalhe = restauro.detalhe
        if not restauro.ok:
            resultado.sucesso = False
    resultado.duracao_ms = int((time.monotonic() - inicio) * 1000)
    return resultado
```

> **Compatibilidade:** Parâmetro `prefixo` com default `'pipe'` mantém comportamento atual para todos os chamadores existentes (`backup_bd.py`, `scripts/backup_bd.py`, testes).

### Novas funções de configuração tasks (após `limites_padrao()`)
```python
def origem_tasks_padrao() -> str:
    caminho = _config('PIPE_BACKUP_TASKS_DB_PATH', None)
    if caminho:
        return os.path.abspath(str(caminho))
    uri = _config('TASKS_DATABASE_URI', None)
    if uri:
        try:
            from sqlalchemy.engine import make_url
            url = make_url(str(uri))
        except Exception as erro:
            raise ErroBackup(f'URI de tasks.db inválida: {erro}') from None
        if url.drivername.split('+', 1)[0] != 'sqlite':
            raise ErroBackup(f'Apenas SQLite suportado (URI: {uri!r}).')
        caminho_bd = url.database
        em_memoria = (not caminho_bd or caminho_bd == ':memory:'
                      or dict(url.query).get('mode') == 'memory')
        if em_memoria:
            raise ErroBackup('tasks.db em memória não pode ser copiada.')
        return os.path.abspath(caminho_bd)
    from config import BASE_DIR
    return os.path.join(BASE_DIR, 'instance', 'tasks.db')


def destino_tasks_padrao() -> str:
    """Respeita PIPE_BACKUP_TASKS_DIR; fallback para destino_padrao()/tasks."""
    caminho = _config('PIPE_BACKUP_TASKS_DIR', None)
    if caminho:
        return os.path.abspath(str(caminho))
    base = destino_padrao()  # /app/backups (via PIPE_BACKUP_DIR)
    return os.path.join(base, 'tasks')


def limites_tasks_padrao() -> LimitesRetencao:
    def inteiro(chave, omissao):
        valor = _config(chave, omissao, int)
        return valor if isinstance(valor, int) and valor >= 1 else omissao
    return LimitesRetencao(
        diarios=inteiro('PIPE_BACKUP_TASKS_DIARIOS', 7),
        semanas=inteiro('PIPE_BACKUP_TASKS_SEMANAS', 4),
        meses=inteiro('PIPE_BACKUP_TASKS_MESES', 6),
    )
```

> `aplicar_retencao()` **não muda** — já aceita `limites` e `registos` como parâmetros.

---

## 5. Novo Ficheiro: `app/tasks/jobs/backup_tasks_db.py`

```python
"""Backup diário da BD de tarefas (tasks.db), integrado no sistema de tarefas.

Cópia consistente com integridade, SHA-256, teste de restauro e retenção GFS.
Executa no worker, categoria 'sistema' (não bloqueada por PIPE_TASKS_ARMADO=0).
"""
import json
import logging
import time
from datetime import timezone

from app.services import backup_service
from app.tasks import diario, models, task

logger = logging.getLogger(__name__)


@task(id='backup_tasks_db', nome='Backup da BD de tarefas',
      descricao=('Cópia consistente de tasks.db, com integridade, SHA-256, '
                 'teste de restauro e retenção GFS.'),
      categoria='sistema', agendamento=diario(3, 30), timeout_s=300,
      tentativas_max=1)
def executar_backup_tasks_db():
    """Cria e valida o backup; só depois aplica a retenção."""
    inicio = time.monotonic()
    destino = backup_service.destino_tasks_padrao()

    try:
        resultado = backup_service.executar_backup(
            origem=backup_service.origem_tasks_padrao(),
            destino_dir=destino,
            prefixo='tasks')  # <- NOVO: prefixo explícito
    except Exception as erro:
        duracao_ms = int((time.monotonic() - inicio) * 1000)
        _registar_falha(erro, duracao_ms)
        raise

    valido = (resultado.sucesso and resultado.integridade == 'ok'
              and resultado.restauro == 'ok')
    registo_id = _registar_resultado(resultado, valido)

    if not resultado.sucesso:
        raise backup_service.ErroBackup(
            resultado.erro
            or f'Backup {resultado.nome} não passou o teste de restauro.')

    retencao, retencao_detalhe = _executar_retencao(destino)
    _actualizar_retencao(registo_id, retencao, retencao_detalhe)

    resumo = (
        f'Backup {resultado.nome} ({resultado.tamanho_bytes} bytes): '
        f'integridade={resultado.integridade}, '
        f'restauro={resultado.restauro}, retenção={retencao} '
        f'({retencao_detalhe}).')
    return resumo


def _registar_resultado(resultado, valido: bool) -> int:
    with models.obter_sessao() as sessao:
        registo = models.registar_backup(
            sessao,
            origem='agendada',
            ficheiro=resultado.nome,
            caminho=resultado.caminho,
            tamanho_bytes=resultado.tamanho_bytes,
            sha256=resultado.sha256,
            tabelas_json=json.dumps(resultado.tabelas, ensure_ascii=False),
            estado_criacao='sucesso' if resultado.sucesso else 'falha',
            integridade=resultado.integridade,
            integridade_detalhe=resultado.integridade_detalhe,
            restauro=resultado.restauro,
            restauro_detalhe=resultado.restauro_detalhe,
            erro=resultado.erro,
            duracao_ms=resultado.duracao_ms,
            valido=valido,
        )
        sessao.commit()
        return registo.id


def _registar_falha(erro: Exception, duracao_ms: int) -> None:
    try:
        with models.obter_sessao() as sessao:
            models.registar_backup(
                sessao,
                origem='agendada',
                estado_criacao='falha',
                integridade='nao_verificada',
                restauro='nao_testado',
                erro=f'{type(erro).__name__}: {erro}',
                duracao_ms=duracao_ms,
                valido=False,
            )
            sessao.commit()
    except Exception:
        logger.exception('Não foi possível registar a falha do backup')


def _registos_validos_tasks():
    """Filtra registos válidos com prefixo tasks-."""
    with models.obter_sessao() as sessao:
        linhas = sessao.query(models.BackupRegisto).filter(
            models.BackupRegisto.estado_criacao == 'sucesso',
            models.BackupRegisto.valido.is_(True),
            models.BackupRegisto.eliminado_em.is_(None),
            models.BackupRegisto.ficheiro.like('tasks-%'),
        ).all()
        registos = []
        for linha in linhas:
            if not linha.ficheiro or not linha.sha256:
                continue
            criado = linha.criado_em
            if criado.tzinfo is None:
                criado = criado.replace(tzinfo=timezone.utc)
            registos.append(backup_service.RegistoBackup(
                nome=linha.ficheiro, criado_em=criado,
                sha256=linha.sha256, valido=True))
        return registos


def _executar_retencao(destino: str) -> tuple:
    try:
        plano = backup_service.aplicar_retencao(
            destino, _registos_validos_tasks(),
            limites=backup_service.limites_tasks_padrao())
    except Exception as erro:
        logger.exception('Falha na retenção de backups tasks.db')
        return 'falha', f'{type(erro).__name__}: {erro}'

    if plano.eliminados:
        _marcar_eliminados(plano)

    detalhe = (f'{len(plano.manter)} mantidos, '
               f'{len(plano.eliminados)} eliminados')
    if plano.ignorados:
        detalhe += f', {len(plano.ignorados)} ignorados'
    if plano.erros:
        detalhe += '; erros: ' + ' | '.join(plano.erros)
        return 'falha', detalhe
    return 'executada', detalhe


def _marcar_eliminados(plano) -> None:
    motivos = {movimento.nome: movimento.motivo
               for movimento in plano.eliminar}
    with models.obter_sessao() as sessao:
        for nome in plano.eliminados:
            linha = sessao.query(models.BackupRegisto).filter(
                models.BackupRegisto.ficheiro == nome,
                models.BackupRegisto.eliminado_em.is_(None),
            ).first()
            if linha is not None:
                linha.eliminado_em = models.agora()
                linha.retencao_motivo = motivos.get(nome)
        sessao.commit()


def _actualizar_retencao(registo_id: int, estado: str, detalhe: str) -> None:
    with models.obter_sessao() as sessao:
        registo = sessao.get(models.BackupRegisto, registo_id)
        if registo is not None:
            registo.retencao = estado
            registo.retencao_detalhe = detalhe
            sessao.commit()
```

---

## 6. Lista de Alterações Relativamente à Versão Anterior

| Área | Versão Anterior (v1) | Versão Corrigida (v2) |
|------|---------------------|----------------------|
| **Nomenclatura** | `nome_valido()` hardcoded `pipe-`; `aplicar_retencao` usa `nome_valido()` → rejeita `tasks-*` | `PADRAO_FICHEIRO_GENERICO`, `nome_valido(padrao)`, `_gerar_nome(prefixo)`, `criar_backup(prefixo)` — suporta múltiplos prefixos |
| **Caminhos** | `destino_tasks_padrao()` → `instance/backups/tasks` (não persistente no worker) | `destino_tasks_padrao()` → `destino_padrao() + '/tasks'` = `/app/backups/tasks` (volume persistente `/opt/pipe/backups/tasks`) |
| **Rollback** | Eliminar ficheiros `tasks-*`, registos `tasks-*`, remover job via scheduler instanciado | **Apenas** `git revert` + `docker compose restart pipe-worker` — worker recarrega registry limpo |
| **Testes** | Lista básica (10 testes) | **+6 testes**: nomenclatura genérica, isolamento retenção bi-direcional, falhas backup/restauro/retenção, SQLite WAL, integração registry/scheduler/PollerConfig |
| **Integração** | Menção genérica | Verificação concreta: job ID `task:backup_tasks_db`, trigger `cron[hour=3,minute=30]`, PollerConfig thread `pipe-task-config-polling` |
| **CLI** | Não mencionado | Opcional: `--origem {pipe,tasks}` em `scripts/backup_bd.py` |
| **Variáveis env** | `PIPE_BACKUP_TASKS_DIR=instance/backups/tasks` | `PIPE_BACKUP_TASKS_DIR=/app/backups/tasks` (alinhado com volume worker) |

---

## 7. Critérios de Aceitação (Finais)

1. ✅ Job `backup_tasks_db` aparece em logs: `"Added job \"Backup da BD de tarefas\""`
2. ✅ Execução 03:30 Europe/Lisbon cria `tasks-YYYYMMDDTHHMMSSZ-XXXXXXXX.db` em `/app/backups/tasks/` (host: `/opt/pipe/backups/tasks/`)
3. ✅ `integridade=ok`, `restauro=ok`, SHA-256 válido, registo `valido=True`
4. ✅ Retenção GFS (7/4/6) aplicada **independentemente** de `pipe-*` (filtro `tasks-%`)
5. ✅ `PIPE_TASKS_ARMADO=0` não bloqueia (categoria `sistema`)
6. ✅ Falha simulada → registo `estado_criacao=falha`, erro gravado, backup não promovido
7. ✅ `tasks.db` em WAL mode → backup íntegro, restauro ok
8. ✅ Rollback: `git revert` + `docker compose restart pipe-worker` → job desaparece, sem órfãos
9. ✅ Suite completa `pytest tests/` verde (136 + novos testes)

---

## 8. Próximos Passos

1. Aprovar este plano corrigido (v2)
2. Invocar `superpowers:writing-plans` para plano de implementação detalhado (TDD)
3. Implementar testes primeiro → código
4. Code review
5. Deploy staging → validação → produção