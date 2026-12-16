# Relatório da Etapa 1 — Verificações Pré-Deploy (PIPE — Inventário)

**Nota:** Este relatório é exclusivamente de inspeção e leitura. Não foi alterado qualquer ficheiro, não foram executados comandos de build, migration ou backup, não foram parados nem reiniciados contentores, não foram alteradas imagens nem bases de dados, e não foi feito commit ou push.

---

## 1. Conteúdo do `.dockerignore`

Ficheiro: `/home/felipejn/pipe/.dockerignore`

```
.git
.github
.vscode
.env
.env.*
!.env.example
.venv
venv
__pycache__
*.py[cod]
.pytest_cache
.remember
instance/
tests/
docs/
.claude/
.openclaude-profile.json
```

### Confirmação de exclusões do contexto de build Docker

| Item | Excluído? | Observação |
|------|-----------|------------|
| `.env` | ✅ Sim | Linha `.env` e `.env.*` (exceto `.env.example`) |
| `instance/` | ✅ Sim | Linha `instance/` |
| `backups/` | Não listado | Não existe diretório `backups/` na raiz do repositório (os backups estão em `/opt/pipe/backups`, fora do contexto de build) |
| `.git/` | ✅ Sim | Linha `.git` |
| `__pycache__/` | ✅ Sim | Linha `__pycache__` e `*.py[cod]` |
| Ficheiros sensíveis | ✅ Sim | `.env`, `.claude/`, `.vscode/`, `.git/` estão excluídos |

**Conclusão:** O contexto de build Docker não inclui segredos nem dados locais. As bases de dados são fornecidas apenas via volume montado (`/opt/pipe/instance:/app/instance`).

---

## 2. Módulos `run.py` e `docker_wsgi.py`

### `run.py` (desenvolvimento/local)

```python
import os
from dotenv import load_dotenv
from app import create_app

load_dotenv()
app = create_app(os.environ.get('FLASK_ENV', 'default'))
```

- Carrega o `.env` via `python-dotenv`.
- A configuração depende da variável de ambiente `FLASK_ENV` (valor padrão: `'default'` → `Config` base).
- Não garante produção por si só.

### `docker_wsgi.py` (produção no contentor)

```python
from app import create_app

app = create_app('production')
```

- Carrega **inequivocamente** `ProductionConfig`.
- Dentro do contentor, `BASE_DIR = /app`, então `SQLALCHEMY_DATABASE_URI` resolve para `sqlite:////app/instance/pipe.db` (que, via volume, é `/opt/pipe/instance/pipe.db` no host).

---

## 3. Comando Flask que carrega a aplicação de produção

O comando recomendado para a migration é:

```bash
docker exec pipe flask --app run db upgrade
```

- `--app run` aponta para `docker_wsgi:app`, que instancia `create_app('production')`.
- Dentro do contentor, `BASE_DIR = /app`, pela qual a base efetiva é `/app/instance/pipe.db` (bind de `/opt/pipe/instance`).
- O `migrations/env.py` usa `current_app`, pelo que requer o contexto da app criado por `flask --app run`.

---

## 4. Configuração de volumes e variáveis de ambiente do serviço `pipe`

Do `docker-compose.yml`:

| Campo | Valor |
|-------|-------|
| `image` | `pipe:web` |
| `build` | `context: .`, `dockerfile: Dockerfile` |
| `container_name` | `pipe` |
| `env_file` | `.env` |
| `environment` | `PIPE_PUBLIC_URL=https://home-server.tail28173e.ts.net` |
| `ports` | `127.0.0.1:8080:8080` |
| `volumes` | `/opt/pipe/instance:/app/instance` |
| `restart` | `unless-stopped` |
| `init` | `true` |

Todas as variáveis do `.env` são injetadas via `env_file`.

---

## 5. IDs das imagens atualmente associadas

| Imagem | ID completo | ID curto |
|--------|-------------|----------|
| `pipe:web` | `ddd4e5efa95d72224c7fd201c5cdfe5171df0def67d0fab41c66e50d18c526f7` | `ddd4e5ef` |
| `pipe:worker` | `786b68e7b654ea92d29fd711ceeb180b670580a8624b5d527655a63dd4d2d243` | `786b68e7` |

*(Fonte: `docker inspect -f '{{.Config.Image}} {{.Id}}'`)*

---

## 6. Estado atual dos contentores e versão Alembic

| Contentor | Estado | Imagem |
|-----------|--------|--------|
| `pipe` | `Up 5 days` | `ef365de7fd57` (porto `127.0.0.1:8080->8080`) |
| `pipe-worker` | `Exited (0) 26 minutes ago` | `pipe:worker` |

**Versão Alembic da base de produção (`/opt/pipe/instance/pipe.db`):**

```
[('b87e31c4f026',)]
```

A migration pendente é a `99dac0140595` (head da cadeia).

---

## 7. Problemas observados

1. **`backups/` não está listado em `.dockerignore`** — mas não existe diretório `backups/` na raiz do repositório (os backups estão em `/opt/pipe/backups`, fora do contexto de build), pelo que não há risco de inclusão acidental na imagem.
2. **O contentor `pipe` está em execução há 5 dias**, enquanto a imagem `pipe:web` tem 4 dias — o contentor em execução pode estar a usar uma imagem anterior à tag `pipe:web` atualmente listada. Isso não impede o deploy, mas convém ter em conta no rollback.

---

## 8. Comandos recomendados para a Etapa 2 (Parar serviços e backup final)

```bash
# 0. Diretório
cd /home/felipejn/pipe

# 1. Parar ambos os contentores
docker compose stop pipe pipe-worker
docker compose ps   # ambos devem mostrar Exited

# 2. Backup final com ambos parados (API sqlite3.Connection.backup())
TS=$(date -u +%Y%m%dT%H%M%SZ)
BACKUP_DIR="/opt/pipe/backups/pre-deploy-etapa6-final-$TS"
mkdir -p "$BACKUP_DIR"

python3 - <<'PYEOF'
import sqlite3, os
SRC_PIPE="/opt/pipe/instance/pipe.db"
SRC_TASKS="/opt/pipe/instance/tasks.db"
DST_PIPE="$BACKUP_DIR/pipe-$TS.db"
DST_TASKS="$BACKUP_DIR/tasks-$TS.db"
for src,dst in [(SRC_PIPE,DST_PIPE),(SRC_TASKS,DST_TASKS)]:
    s=sqlite3.connect(f"file:{src}?mode=ro",uri=True)
    d=sqlite3.connect(dst)
    s.backup(d)
    d.close()
    s.close()
PYEOF

# 3. Validar backups
python3 - <<'PYEOF'
import sqlite3, os
BACKUP_DIR="$BACKUP_DIR"
TS="$TS"
for name in ["pipe", "tasks"]:
    f = f"{BACKUP_DIR}/{name}-{TS}.db"
    con = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
    print(f, os.path.getsize(f), "bytes")
    print("  integrity_check:", con.execute("PRAGMA integrity_check").fetchone()[0])
    print("  quick_check:", con.execute("PRAGMA quick_check").fetchone()[0])
    con.close()
PYEOF
```

---

**Aguardo a sua aprovação para avançar para a Etapa 2.** Nenhuma alteração foi feita nesta sessão.