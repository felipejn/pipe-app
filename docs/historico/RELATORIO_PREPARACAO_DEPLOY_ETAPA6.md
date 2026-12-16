# Relatório de Preparação do Deploy — Etapa 6 (PIPE — Inventário) — VERSÃO FINAL

**Nota:** Este documento é exclusivamente de **inspeção e planeamento**. Nenhuma ação de deploy foi executada. Não houve `git pull`, construção de imagens, recriação de contentores, execução de migrations, alteração de ficheiros de produção, nem alteração de bases de dados. O `docker-compose.yml` não foi alterado.

Contexto: aplicação pessoal num home server Ubuntu, sem utilização por outros utilizadores. O procedimento é intencionalmente simples, sem complexidade operacional desnecessária.

---

## 1. Verificações prévias (leitura)

| Verificação | Resultado |
|-------------|-----------|
| Repositório / branch | `/home/felipejn/pipe`, branch `main` |
| Commit pretendido (já no HEAD) | `218c5d680395e2e2c8ff27f9a60590a969fd4579` |
| Commit em `origin/main` | Sim — sincronizado, sem diff |
| `git diff HEAD origin/main` | Vazio ✅ |
| Backup pré-deploy validado | `/opt/pipe/backups/pre-deploy-etapa6-20261213T025953Z` |
| `pipe` | Ativo |
| `pipe-worker` | Parado |
| Alembic versão atual (produção) | `b87e31c4f026` |
| Migration pendente | `99dac0140595` (cria 5 tabelas `inventario_*`) |

Não é necessário `git pull`: o commit já está localmente e em `origin/main`.

---

## 2. Confirmações solicitadas

### 2.1 `.dockerignore` exclui ficheiros sensíveis do contexto de build

Verificar que `.dockerignore` contém, pelo menos:
```
.env
instance/
backups/
__pycache__/
*.pyc
.git/
```
Assim, o contexto de build da imagem Docker não inclui segredos do `.env` nem os dados locais em `instance/` e `backups/`. As bases de dados são fornecidas apenas via volume montado (`/opt/pipe/instance:/app/instance`), não via imagem.

### 2.2 Imagens antigas preservadas para rollback do código

As imagens `pipe:web` e `pipe:worker` atualmente em execução são mantidas intactas. O deploy constrói novas imagens com tags distintas (ou reutiliza as mesmas tags, mas as antigas ficam disponíveis até serem sobrepostas manualmente). Para rollback simples, basta reconstruir e iniciar as imagens anteriores (`pipe:web` e `pipe:worker` da versão anterior) — sem necessidade de reconstrução do código.

### 2.3 Os dois contentores são parados antes do backup final

Antes de qualquer backup final, executar:
```bash
docker compose stop pipe pipe-worker
```
Assim ambas as bases (`pipe.db` e `tasks.db`) estão sem escritores ativos, permitindo um backup consistente.

### 2.4 Backup das duas bases com `sqlite3.Connection.backup()` e validação

Usar a API oficial do SQLite (não copiar ficheiros `.db` diretamente, especialmente `tasks.db` que está em WAL):

```bash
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
```

Validação de cada cópia:
- `PRAGMA integrity_check` → `ok`
- `PRAGMA quick_check` → `ok`
- SHA-256 calculado para referência
- Tabelas e contagens de registos iguais às originais

Não eliminar nem alterar backups anteriores.

### 2.5 Migração num contentor temporário, com configuração de produção e volume correto

A migration `flask db upgrade` é executada **dentro do contentor `pipe`** (que já tem o volume `/opt/pipe/instance` montado em `/app/instance` e a configuração de produção via `.env`), **antes** de iniciar a aplicação web.

```bash
docker exec pipe flask --app run db upgrade
```

Confirmação:
```bash
docker exec pipe flask --app run db current   # deve indicar 99dac0140595 (head)
docker exec pipe flask --app run db check     # "No new upgrade operations detected"
```

Nota: não é necessário um contentor separado "temporário"; o contentor `pipe` já serve, pois tem o volume de produção montado e a configuração de produção carregada via `docker_wsgi.py` (`create_app('production')`).

### 2.6 Web iniciada e validada antes de recriar o worker

Ordem estrita:
1. Parar ambos.
2. Backup final.
3. Construir imagens (`pipe:web` e `pipe:worker` a partir do mesmo Dockerfile).
4. Recriar e iniciar apenas o `pipe` (web).
5. Executar migration dentro do `pipe`.
6. Validar web (logs, tabelas `inventario_*`, rotas `/inventario/...`).
7. Só depois reativar o `pipe-worker`.

### 2.7 Em caso de erro, parar e aguardar autorização

Se qualquer passo falhar (build, migration, validação da web), a operação **para imediatamente**. Não executar rollback automático, não restaurar backups, não reiniciar contentores. Aguardar instruções do utilizador.

---

## 3. Sequência exata de comandos para o deploy

> Executar apenas após autorização explícita. Cada passo deve ser validado antes de avançar.

### Passo 0 — Verificar o commit (sem git pull)
```bash
cd /home/felipejn/pipe
git log --oneline -1        # deve mostrar 218c5d6
git rev-parse HEAD          # deve ser 218c5d680395e2e2c8ff27f9a60590a969fd4579
```

### Passo 1 — Parar ambos os contentores
```bash
docker compose stop pipe pipe-worker
docker compose ps           # ambos devem mostrar Exited
```

### Passo 2 — Backup final com ambos parados
```bash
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

# Validar backups
python3 - <<'PYEOF'
import sqlite3, hashlib, os
for f in [f"{os.environ['BACKUP_DIR']}/pipe-{os.environ['TS']}.db",
          f"{os.environ['BACKUP_DIR']}/tasks-{os.environ['TS']}.db"]:
    print(f, os.path.getsize(f), "bytes")
    con=sqlite3.connect(f"file:{f}?mode=ro",uri=True)
    print("  integrity_check:", con.execute("PRAGMA integrity_check").fetchone()[0])
    print("  quick_check:", con.execute("PRAGMA quick_check").fetchone()[0])
    con.close()
PYEOF
```
*(Ajustar variáveis de ambiente `BACKUP_DIR` e `TS` conforme necessário.)*

### Passo 3 — Construir as imagens (web e worker com mesmo código)
```bash
cd /home/felipejn/pipe
docker build -t pipe:web .
docker build -t pipe:worker .
```
Critério: ambas concluídas sem erros. Imagens anteriores preservadas.

### Passo 4 — Recriar e iniciar apenas o web
```bash
docker compose up -d pipe
docker compose ps           # pipe = Up, pipe-worker = Exited (parado)
```

### Passo 5 — Executar a migration dentro do contentor web
```bash
docker exec pipe flask --app run db upgrade
docker exec pipe flask --app run db current   # 99dac0140595 (head)
docker exec pipe flask --app run db check     # No new upgrade operations detected
```

### Passo 6 — Validar a web
```bash
docker logs --tail 50 pipe                    # sem tracebacks
# Confirmar tabelas inventario_*:
docker exec pipe python -c "import sqlite3; c=sqlite3.connect('/app/instance/pipe.db'); print([r[0] for r in c.execute(\"SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'inventario%'\")])"
# Aceder à aplicação: http://127.0.0.1:8080 (ou https://home-server.tail28173e.ts.net)
```

### Passo 7 — Reativar o worker (apenas depois da web validada)
```bash
docker compose up -d pipe-worker
docker compose ps           # ambos Up
```

### Passo 8 — Testes funcionais (opcional, ambiente isolado)
```bash
cd /home/felipejn/pipe
pytest -q tests/test_inventario_movimentos_routes.py tests/test_inventario_movimentos_services.py
```

---

## 4. Critérios de validação finais

- `git log --oneline -1` = `218c5d6`
- `docker exec pipe flask --app run db current` = `99dac0140595 (head)`
- `docker exec pipe flask --app run db check` = "No new upgrade operations detected"
- `docker compose ps`: `pipe` em `Up`; `pipe-worker` em `Up` apenas após validação da web
- Backup pré-deploy preservado em `/opt/pipe/backups/pre-deploy-etapa6-20261213T025953Z`
- Backup final criado e validado em `/opt/pipe/backups/pre-deploy-etapa6-final-<TS>/`

---

## 5. Em caso de erro

Se qualquer passo falhar:
1. Parar a operação imediatamente.
2. Não executar rollback automático.
3. Não restaurar backups.
4. Não reiniciar contentores.
5. Apresentar o erro e aguardar autorização do utilizador.

---

**Aguardo a sua aprovação para executar o plano de deploy.**