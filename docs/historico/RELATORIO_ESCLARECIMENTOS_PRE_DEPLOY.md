# Relatório de Esclarecimentos Pré-Deploy — Etapa 6 (PIPE — Inventário)

**Nota:** Este relatório é exclusivamente de inspeção e leitura. Não foi alterado qualquer ficheiro, não foram executados comandos de build, migration ou backup, não foram parados nem reiniciados contentores, não foram alteradas imagens nem bases de dados, e não foi feito commit ou push.

---

## 1. Comando Flask para carregar a aplicação de produção

### Confirmação do comando

O comando correto para carregar a aplicação de produção é:

```bash
docker exec pipe flask --app docker_wsgi:app routes
```

Este comando foi executado (apenas leitura de rotas) e o Flask CLI carregou a aplicação com sucesso, listando todas as rotas registadas (ex: `/auth/login`, `/inventario/...`, `/admin/...`). Não foi executado qualquer comando de `db upgrade`.

### Base de dados efetiva (configuração de produção, leitura apenas)

```python
SQLALCHEMY_DATABASE_URI = sqlite:////app/instance/pipe.db
TASKS_DATABASE_URI = sqlite:////app/instance/tasks.db
```

Dentro do contentor, `BASE_DIR = /app`, pelo qual a base funcional efetiva é `/app/instance/pipe.db`, correspondente via volume ao `/opt/pipe/instance/pipe.db` no host.

---

## 2. Diferença entre imagens e preservação para rollback

### Imagem da tag `pipe:web` (registada no Docker)

```
ID: sha256:d2d8e8913864423af0888fbacee92d2aa2700f2a6595161638fb349b2484a0a8
Tags: [pipe:web, pipe:worker]
```

### Imagem do contentor `pipe` em execução

```
Nome: /pipe
Imagem configurada: pipe:web
ID da imagem em uso: sha256:ef365de7fd573bed7bd28cce0ebd1523b3e3c48f9a06b37eb1f13da08049e645
```

### Imagem do contentor `pipe-worker`

```
Nome: /pipe-worker
Imagem configurada: pipe:worker
ID da imagem em uso: sha256:d2d8e8913864423af0888fbacee92d2aa2700f2a6595161638fb349b2484a0a8
```

### Observação importante

O contentor `pipe` em execução usa a imagem `sha256:ef365de7...`, que é **diferente** da tag `pipe:web` atualmente registada (`sha256:d2d8e89...`). Isto significa que o contentor web em execução foi levantado a partir de uma imagem mais antiga do que a tag atual. O worker, pelo contrário, usa a imagem atual da tag.

### Imagens a preservar para rollback

Para permitir rollback do código sem reconstrução, devem ser preservadas:

1. `sha256:d2d8e8913864...` — tag atual `pipe:web` / `pipe:worker` (código da Etapa 6, pronto para deploy)
2. `sha256:ef365de7fd57...` — imagem atualmente em execução no contentor `pipe` (versão pré-Etapa 6, para retorno rápido)

Ambas as imagens devem ser mantidas no registo local do Docker até o deploy ser validado com sucesso.

---

## 3. Procedimento de backup corrigido (comandos funcionais, não executados)

### Problema identificado

O problema do heredoc anterior é que variáveis da shell como `$BACKUP_DIR` e `$TS` não são expandidas dentro do bloco Python quando o heredoc está entre aspas simples (`'PYEOF'`). A solução é passar os valores ao Python via variáveis de ambiente.

### Comandos corrigidos (apresentados, não executados)

```bash
# 0. Diretório
cd /home/felipejn/pipe

# 1. Parar ambos os contentores (apenas quando autorizado)
docker compose stop pipe pipe-worker
docker compose ps   # ambos devem mostrar Exited

# 2. Definir timestamp e diretório de backup
TS=$(date -u +%Y%m%dT%H%M%SZ)
BACKUP_DIR="/opt/pipe/backups/pre-deploy-etapa6-final-$TS"
mkdir -p "$BACKUP_DIR"

# 3. Backup via sqlite3.Connection.backup() (variáveis passadas via ambiente)
TS="$TS" BACKUP_DIR="$BACKUP_DIR" python3 - <<'PYEOF'
import sqlite3, os
ts = os.environ['TS']
backup_dir = os.environ['BACKUP_DIR']
pairs = [
    ("/opt/pipe/instance/pipe.db", f"{backup_dir}/pipe-{ts}.db"),
    ("/opt/pipe/instance/tasks.db", f"{backup_dir}/tasks-{ts}.db"),
]
for src, dst in pairs:
    src_con = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    dst_con = sqlite3.connect(dst)
    src_con.backup(dst_con)
    dst_con.close()
    src_con.close()
    print(f"Backup criado: {dst} ({os.path.getsize(dst)} bytes)")
PYEOF

# 4. Validar backups (leitura apenas)
TS="$TS" BACKUP_DIR="$BACKUP_DIR" python3 - <<'PYEOF'
import sqlite3, os
ts = os.environ['TS']
backup_dir = os.environ['BACKUP_DIR']
for name in ["pipe", "tasks"]:
    f = f"{backup_dir}/{name}-{ts}.db"
    con = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
    ic = con.execute("PRAGMA integrity_check").fetchone()[0]
    qc = con.execute("PRAGMA quick_check").fetchone()[0]
    con.close()
    print(f"{f}: {os.path.getsize(f)} bytes | integrity_check={ic} | quick_check={qc}")
PYEOF
```

### Diferença chave

- As variáveis `TS` e `BACKUP_DIR` são exportadas para o ambiente do Python via `TS="$TS" BACKUP_DIR="$BACKUP_DIR" python3`.
- Dentro do Python, acedem-se através de `os.environ['TS']` e `os.environ['BACKUP_DIR']`, garantindo expansão correta independentemente do tipo de heredoc.

---

**Aguardo a sua aprovação para avançar para a Etapa 2 (parar serviços e executar o backup final corrigido).** Nenhuma alteração foi feita nesta sessão.