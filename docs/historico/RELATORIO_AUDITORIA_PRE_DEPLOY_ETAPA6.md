# Relatório de Auditoria Pré-Deploy — Etapa 6 (PIPE — Inventário)

**Nota:** auditoria exclusivamente de leitura. Não executei deploy, migrations, backups, alterações de configuração, reinícios de contentores ou `git pull`. Nenhum ficheiro foi alterado nesta sessão.

---

## 1. Estado do Git

| Verificação | Resultado |
|---|---|
| Repositório / branch | `/home/felipejn/pipe`, branch `main` |
| Commits da Etapa 6 | `c40783e2f6292f8830f20e9fb8bcda7977fe9107` — `feat: adiciona gestão de movimentos de stock ao inventário` (7 ficheiros, 1507 inserções) |
| | `218c5d680395e2e2c8ff27f9a60590a969fd4579` — `docs: atualiza documentação com a Etapa 6 do Inventário` (8 ficheiros, 901 inserções, 12 remoções) |
| Presente em `origin/main` | Sim — `origin/main` = `218c5d680395e2e2c8ff27f9a60590a969fd4579`; `git diff HEAD origin/main` vazio (sincronizado) |
| Commit exato a instalar | `218c5d680395e2e2c8ff27f9a60590a969fd4579` (HEAD da branch `main`) |
| Alterações locais de código | Nenhuma (`git status --short` mostra apenas ficheiros untracked pré-existentes; `git diff HEAD` vazio) |

---

## 2. Ambiente de produção

### 2.1 Acesso ao servidor
- Hostname deste ambiente: `home-server`.
- **Não foi possível estabelecer SSH** (sem chave/credenciais disponíveis para `home-server`).
- A inspeção foi feita via **Docker CLI** e acesso ao **filesystem local** deste ambiente.

### 2.2 Caminhos
| Item | Caminho |
|---|---|
| Repositório (código-fonte) | `/home/felipejn/pipe` |
| Ficheiro Compose | `/home/felipejn/pipe/docker-compose.yml` (rastreado em git; corresponde aos contentores em execução) |
| `.env` (não rastreado, fornece segredos via `env_file`) | `/home/felipejn/pipe/.env` |
| Código dentro dos contentores | `/app` (WORKDIR do image) |
| BD funcional (bind) | `/opt/pipe/instance` → `/app/instance` (dentro do container) |
| BD de tarefas (bind) | `/opt/pipe/instance` → `/app/instance` (mesmo bind) |
| Directório de backups (bind no worker) | `/opt/pipe/backups` → `/app/backups` |
| BD funcional (host) | `/opt/pipe/instance/pipe.db` |
| BD de tarefas (host) | `/opt/pipe/instance/tasks.db` |
| Outros ficheiros em `/opt/pipe/instance` | `flask_session/` (sessões), `tasks.db-wal`, `tasks.db-shm`, `zoho_access_token.json` |

### 2.3 Contentores e serviços ativos
| Container | Image | Estado | Observações |
|---|---|---|---|
| `pipe` | `pipe:web` | Up (5 dias) | Web (Gunicorn); publica `127.0.0.1:8080 -> 8080`; restart `unless-stopped`; user `pipe` |
| `pipe-worker` | `pipe:worker` | Up (4 dias) | Worker (`python -m app.tasks.worker`); sem portos publicados; restart `unless-stopped`; mounts `/opt/pipe/backups` e `/opt/pipe/instance` |
| `portainer` | `portainer/portainer-ce:lts` | Up | UI em `0.0.0.0:8000`, `0.0.0.0:9000`, `0.0.0.0:9443` |
| `uptime-kuma` | `louislam/uptime-kuma:1` | Up (healthy) | `0.0.0.0:3001` |

Processos observados:
- Container `pipe`: PID 1 `docker-init -- gunicorn --bind 0.0.0.0:8080 --workers 1 --threads 2 --timeout 120 docker_wsgi:app`; gunicorn master + 1 worker.
- Container `pipe-worker`: PID 1 `docker-init -- python -m app.tasks.worker`; processo `python -m app.tasks.worker`.

### 2.4 Configuração (Gunicorn e worker)
- **Gunicorn (web)**: `gunicorn --bind 0.0.0.0:8080 --workers 1 --threads 2 --timeout 120 docker_wsgi:app` (definido no `Dockerfile`/`CMD`).
- **Worker**: comando `python -m app.tasks.worker`; variáveis de ambiente do worker: `PIPE_TASKS_ARMADO=0`, `PIP_TASKS_WORKER_PROCESS=1`, `PIPE_BACKUP_DIR=/app/backups`.
- **Variáveis de ambiente relevantes** (nomes apenas; valores não revelados): nos dois contentores — `FLASK_ENV`, `PIPE_PUBLIC_URL`, `COFRA_CORS_ORIGINS`, `APIABERTA_API_KEY`, `OPENROUTER_API_KEY`, `OPENROUTER_MAX_TOKENS`, `OPENROUTER_MODEL`, `OPENWEATHER_API_KEY`, `RESUMO_LLM_ATIVO`, `SECRET_KEY`, `TELEGRAM_BOT_TOKEN`, `WISE_API_KEY`, `ZOHO_*`. No worker adicionalmente — `PIPE_BACKUP_DIR`, `PIPE_TASKS_ARMADO`, `PIP_TASKS_WORKER_PROCESS`.

### 2.5 Bases de dados
| Base | Caminho (host) | Caminho (dentro do container) | journal_mode | Observações |
|---|---|---|---|---|
| `pipe.db` | `/opt/pipe/instance/pipe.db` | `/app/instance/pipe.db` | `delete` | Sem `-wal`/`-shm`; `integrity_check: ok` |
| `tasks.db` | `/opt/pipe/instance/tasks.db` | `/app/instance/tasks.db` | `wal` | Tem `tasks.db-wal` (~4 MB) e `tasks.db-shm` |
| BD de tarefas | não existe migração Alembic | — | — | Tabelas: `task_config`, `task_execution`, `task_heartbeat`, `task_pedido`, `task_queue`, `task_queue_audit`, `backup_registo`, `euromilhoes_*` |

Permissões: `pipe.db` (640, dono `felipejn`), `tasks.db`/`-wal`/`-shm` (644). O user do contentor é `pipe` (uid 1000), igual ao uid de `felipejn` (1000), pelo que o acesso está disponível.

---

## 3. Auditoria da migration

| Item | Resultado |
|---|---|
| Migration `99dac0140595` existe em código | Sim — `migrations/versions/99dac0140595_adiciona_modelos_de_inventario.py` (revision `99dac0140595`, `down_revision = b87e31c4f026`) |
| Última revision registada na BD de produção | `b87e31c4f026` (tabela `alembic_version`) |
| Cadeia de revisões (raiz → head) | `3b14f5bd26a5` (baseline) → `c420a200f2f2` → `3058f716df40` → `8f3b90a1c2d4` → `d7a4c91e2f60` → `fd5793bc73bf` → `a91e7c30d4b2` → `c43fd13b2c0b` → `b87e31c4f026` → `99dac0140595` |
| Migrations posteriores à `b87e31c4f026` | Apenas `99dac0140595` (é o head; não há revisões depois) |
| Migration pendente? | **Sim — apenas `99dac0140595`** |
| Alterações que a `99dac0140595` vai fazer | Cria 5 tabelas novas: `inventario_categoria`, `inventario_sku_sequencia`, `inventario_produto`, `inventario_variante`, `inventario_movimento` (com FKs compostas, unique constraints, check constraints e índices/parciais). Inclui `downgrade()` que as remove. |
| Tabelas `inventario_*` já presentes na BD de produção | Não (a BD ainda não tem o esquema do Inventário) |
| Risco de perda de dados | Baixo (apenas `create_table`); é pré-requisito para o módulo Inventário funcionar em produção |

---

## 4. Estratégia de backup (análise; não executada)

- **Bases a cobrir:** `pipe.db` e `tasks.db` (ambas em `/opt/pipe/instance`).
- **Mecanismo adequado:** API de backup SQLite (`sqlite3.Connection.backup()`), como já usado pelos jobs `backup_bd` (pipe.db) e `backup_tasks_db` (tasks.db). Para `tasks.db` (journal_mode=WAL) **copiar só o ficheiro `.db` não é suficiente** — é preciso incluir o WAL (ou usar a API de backup). Para `pipe.db` (journal_mode=delete) a cópia de ficheiro é suficiente se não houver escritor ativo, mas a API de backup é a prática recomendada.
- **Local de destino:** `/opt/pipe/backups` (montado em `/app/backups` no worker). Já existem: `pipe-*.db` (diários, ex.: `pipe-20261212T030000Z-99af678e.db`) e `tasks-*.db` em `/opt/pipe/backups/tasks/` (diários às 03:30). Há também ficheiros legacy fora do padrão (não eliminados pela retenção).
- **Validação recomendada:** `PRAGMA integrity_check` / `quick_check`, SHA-256 do ficheiro, e teste de restauro num diretório temporário (`sqlite3` restore) antes de promover.
- **Espaço disponível:** ~116 GB (≈90 GB livres) — suficiente.
- **Observação:** existe lacuna documentada de runbook de restauro (ver `docs/historico/AUDITORIA_POS_DEPLOY_BLOCOS_3_4.md`).

---

## 5. Plano de deploy (passo a passo — comandos a executar apenas após autorização)

> Ordem conforme solicitado. Nada foi executado.

1. **Backup e validação** — criar backup consistente de `pipe.db` e `tasks.db` (API de backup SQLite, incluindo WAL para `tasks.db`); validar integridade (`PRAGMA integrity_check`) e SHA-256; guardar em `/opt/pipe/backups` (ou diretório temporário de manutenção).
2. **Atualização do código** — `cd /home/felipejn/pipe && git pull` (ou `git checkout 218c5d6` / `git pull origin main`). Confirmar `git log -1`.
3. **Rebuild dos contentores** — `docker compose up -d --build pipe` (serviço web). Para esta alteração, o rebuild do `pipe-worker` não é estritamente necessário (o código alterado é do módulo Inventário, usado pelo web), mas pode ser feito com `docker compose up -d --build pipe pipe-worker` se se desejar consistência total.
4. **Aplicação da migration (pendente)** — dentro do contentor web (o CLI `flask` está disponível): `docker exec pipe flask --app run db upgrade`. Confirmar com `docker exec pipe flask --app run db current` (deve indicar `99dac0140595 (head)`) e `flask db check`. Alternativa fora do container: `DATABASE_URL=sqlite:////opt/pipe/instance/pipe.db flask --app run db upgrade`.
5. **Reinício controlado dos serviços** — `docker compose restart pipe` (e `pipe-worker` se for reiniciado). Nota: o rebuild já recria os contentores; o restart controlado é recomendado após a migration.
6. **Verificação de logs e estado** — `docker compose ps`, `docker logs --tail 100 pipe`, `docker logs --tail 100 pipe-worker`.
7. **Testes funcionais** — acessar `http://127.0.0.1:8080` (ou `https://home-server.tail28173e.ts.net`) e verificar login, listagem de variantes e as novas páginas de movimentos (o schema da migration deve estar presente e o módulo Inventário utilizável).
8. **Rollback** — voltar ao commit anterior (`git pull` de um commit anterior ou `git reset --hard` no commit anterior, **apenas com autorização**), reconstruir os contentores, e restaurar as bases a partir do backup (substituir `pipe.db`/`tasks.db` e respeitar `-wal`/`-shm` para `tasks.db`).

**Consideração sobre o worker e tarefas:** `PIPE_TASKS_ARMADO=0` (módulo desarmado). Os jobs de sistema (`backup_bd` às 03:00, `backup_tasks_db` às 03:30) podem interferir; escolher a janela de manutenção fora dessas horas, ou pausar o `pipe-worker` durante a janela (`docker compose stop pipe-worker`), conforme decisão.

---

## 6. Riscos encontrados

1. **Migration `99dac0140595` pendente** — sem ela, o módulo Inventário (Etapas 4–6) não funciona em produção.
2. **`tasks.db` em WAL** — backups simples de ficheiro perderiam dados; é necessário usar a API de backup.
3. **Código dos contentores corrente não inclui a Etapa 5/6** — o módulo `inventario` não está presente em `/app/app` dentro dos contentores; o deploy é necessário para disponibilizar o código.
4. **Sem runbook de restauro** documentado (lacuna conhecida).
5. **Ficheiros legacy em `/opt/pipe/backups`** (fora do padrão) — ocupam espaço e podem causar confusão.
6. **Limitação de acesso:** não foi possível SSH ao servidor; a inspeção foi feita via Docker CLI/filesystem local.

---

## 7. Limitações da auditoria

- Acesso ao servidor apenas via Docker CLI e filesystem (sem SSH).
- Não executei `flask db upgrade`, backups, restart de contentores, nem alterações de qualquer tipo.
- A verificação de drift entre modelos e migrations (`flask db check`) não foi executada (não é uma operação de escrita, mas depende de contexto de app e foi deixada como passo do plano).

**Aguardo a sua revisão e autorização para avançar com o plano de deploy.**
