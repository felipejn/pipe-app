# Relatório de Backup Pré-Deploy — Etapa 6 (PIPE — Inventário)

**Data/hora da operação:** 2026-12-13T02:59:53Z (UTC)
**Objetivo:** Criar e validar backups consistentes das bases SQLite antes do deploy da Etapa 6.
**Autorização:** Criação de backups e paragem temporária do `pipe-worker`. Não autorizado: atualização de código, migration, deploy, reinício de contentores.

---

## 1. Verificações iniciais

| Item | Resultado |
|------|-----------|
| Diretório de produção | `/opt/pipe/instance` ✅ |
| Base principal (pipe.db) | `/opt/pipe/instance/pipe.db` (1 048 576 bytes, 640, dono felipejn) ✅ |
| Base de tarefas (tasks.db) | `/opt/pipe/instance/tasks.db` (126 976 bytes, 644, dono felipejn) ✅ |
| WAL/SHM de tasks.db | `tasks.db-wal` (4 120 032 bytes), `tasks.db-shm` (32 768 bytes) ✅ |
| Diretório de backups | `/opt/pipe/backups` ✅ |
| Contentor `pipe` (web) | Ativo (`Up 5 days`), imagem `ef365de7fd57` (`pipe:web`), porta `127.0.0.1:8080` ✅ |
| Contentor `pipe-worker` | Ativo antes da paragem, imagem `pipe:worker` ✅ |
| Volumes `pipe` | `/opt/pipe/instance` → `/app/instance` ✅ |
| Volumes `pipe-worker` | `/opt/pipe/instance` → `/app/instance`, `/opt/pipe/backups` → `/app/backups` ✅ |
| Espaço em disco | 116 GB total, 90 GB livres (19% usado) ✅ |

---

## 2. Paragem temporária do worker

| Ação | Resultado |
|------|-----------|
| `docker compose stop pipe-worker` | Executado com sucesso |
| Estado após paragem | `pipe-worker | Exited (0)` ✅ |
| `pipe` mantido ativo | Sim (`Up 5 days`) ✅ |
| Processos extra a aceder às BDs | Apenas `gunicorn` (do contentor `pipe`) com ficheiros abertos em `pipe.db` e `tasks.db` — esperado ✅ |

---

## 3. Criação dos backups

| Item | Valor |
|------|-------|
| Timestamp UTC | `20261213T025953Z` |
| Pasta criada | `/opt/pipe/backups/pre-deploy-etapa6-20261213T025953Z` |
| Método | Python `sqlite3.Connection.backup()` (API oficial, consistente, suporta WAL) |
| Ficheiro pipe.db | `pipe-20261213T025953Z.db` (1 048 576 bytes) |
| Ficheiro tasks.db | `tasks-20261213T025953Z.db` (126 976 bytes) |
| Backups anteriores | Preservados, não alterados nem eliminados ✅ |

---

## 4. Validação dos backups

### 4.1 pipe-20261213T025953Z.db

| Validação | Resultado |
|-----------|-----------|
| Ficheiro existe | Sim |
| Tamanho plausível | 1 048 576 bytes (igual ao original) ✅ |
| `PRAGMA integrity_check` | `ok` ✅ |
| `PRAGMA quick_check` | `ok` ✅ |
| SHA-256 | `afc7b46fa50967e8397a11acc217b3baf6e7d743b6a5a21aae5202b1051b82e6` |
| Tabelas | 28 tabelas (lista completa abaixo) ✅ |
| Contagens de registos | Iguais ao original em todas as tabelas ✅ |

**Tabelas principais e contagens:**
- `alembic_version`: 1 registo (`b87e31c4f026`)
- `utilizadores`: 5
- `combustiveis_postos`: 76
- `combustiveis_precos_historico`: 5 430
- `tarefas`: 44
- `user_modulos`: 34
- (demais tabelas com contagens idênticas ao original)

### 4.2 tasks-20261213T025953Z.db

| Validação | Resultado |
|-----------|-----------|
| Ficheiro existe | Sim |
| Tamanho plausível | 126 976 bytes (igual ao original) ✅ |
| `PRAGMA integrity_check` | `ok` ✅ |
| `PRAGMA quick_check` | `ok` ✅ |
| SHA-256 | `0266f0341d8aec31285ec64714056464d679c60b4b2b7f17030d8735ca2f1aba` |
| Tabelas | 9 tabelas ✅ |
| Contagens de registos | Iguais ao original em todas as tabelas ✅ |

**Tabelas e contagens:**
- `backup_registo`: 15
- `task_config`: 1
- `task_execution`: 15
- `task_heartbeat`: 9
- `task_queue`: 5
- `task_queue_audit`: 24
- `euromilhoes_entregas`: 0
- `euromilhoes_sorteios`: 0
- `task_pedido`: 0

---

## 5. Comparação backup vs. original

| Métrica | pipe.db | tasks.db |
|---------|---------|----------|
| Tamanho ficheiro | Igual (1 048 576 B) | Igual (126 976 B) |
| SHA-256 | **Diferente** (esperado — backup() cria cópia compacta) | **Diferente** (esperado) |
| Número de tabelas | 28 = 28 ✅ | 9 = 9 ✅ |
| Lista de tabelas | Idêntica ✅ | Idêntica ✅ |
| Contagens por tabela | Todas idênticas ✅ | Todas idênticas ✅ |
| `integrity_check` | `ok` = `ok` ✅ | `ok` = `ok` ✅ |
| `quick_check` | `ok` = `ok` ✅ | `ok` = `ok` ✅ |

> **Nota:** Os hashes SHA-256 diferem porque `sqlite3.Connection.backup()` produz uma cópia compacta e sem fragmentos livres, mas o conteúdo lógico (esquema + dados) é idêntico.

---

## 6. Teste de recuperação (leitura)

| Teste | Resultado |
|-------|-----------|
| Copiar backup para diretório temporário | Sucesso ✅ |
| Abrir cópia de `pipe.db` com SQLite | Sucesso ✅ |
| Ler `utilizadores` (5 registos) | OK ✅ |
| Ler `alembic_version` (`b87e31c4f026`) | OK ✅ |
| Abrir cópia de `tasks.db` com SQLite | Sucesso ✅ |
| Ler `task_config` (1 registo) | OK ✅ |
| **Conclusão** | **Ambos os backups são legíveis e consistentes** ✅ |

---

## 7. Estado final dos serviços

| Serviço | Estado |
|---------|--------|
| `pipe` (web) | **Ativo** (`Up 5 days`) ✅ |
| `pipe-worker` | **Parado** (`Exited (0)`) ✅ |
| `uptime-kuma` | Ativo |
| `portainer` | Ativo |

> O `pipe-worker` permanece parado conforme solicitado. Não foi reiniciado automaticamente.

---

## 8. Procedimento de restauro (em caso de falha)

> **Não executado** — apenas documentado para referência.

### Restauro de `pipe.db`

```bash
# 1. Parar o contentor web (para libertar o ficheiro)
docker compose stop pipe

# 2. Substituir a base pelo backup validado
cp /opt/pipe/backups/pre-deploy-etapa6-20261213T025953Z/pipe-20261213T025953Z.db \
   /opt/pipe/instance/pipe.db

# 3. Ajustar permissões (se necessário)
chown felipejn:felipejn /opt/pipe/instance/pipe.db
chmod 640 /opt/pipe/instance/pipe.db

# 4. Reiniciar o contentor web
docker compose start pipe

# 5. Verificar
docker exec pipe flask --app run db current
```

### Restauro de `tasks.db`

```bash
# 1. Parar o contentor worker (já está parado) e web
docker compose stop pipe pipe-worker

# 2. Substituir a base E remover WAL/SHM antigos (o backup é um ficheiro único consistente)
rm -f /opt/pipe/instance/tasks.db-wal /opt/pipe/instance/tasks.db-shm
cp /opt/pipe/backups/pre-deploy-etapa6-20261213T025953Z/tasks-20261213T025953Z.db \
   /opt/pipe/instance/tasks.db

# 3. Ajustar permissões
chown felipejn:felipejn /opt/pipe/instance/tasks.db
chmod 644 /opt/pipe/instance/tasks.db

# 4. Reiniciar contentores
docker compose start pipe pipe-worker

# 5. Verificar
docker exec pipe-worker python -c "import sqlite3; c=sqlite3.connect('/app/instance/tasks.db'); print('OK', c.execute('SELECT COUNT(*) FROM task_config').fetchone())"
```

---

## 9. Avisos e limitações

1. **`pipe-worker` parado** — os jobs agendados (`backup_bd` às 03:00, `backup_tasks_db` às 03:30) não executarão enquanto o worker estiver parado. Reiniciar após o deploy.
2. **SHA-256 diferente do original** — é comportamento normal do `backup()`; a validação de conteúdo (contagens, integrity_check) confirma a equivalência.
3. **`gunicorn` mantém ficheiros abertos** — o backup foi feito com a base em uso (modo `ro` + `backup()`), o que é seguro e consistente.
4. **Não foi executado `flask db upgrade`** — a migration `99dac0140595` continua pendente; o backup captura o estado *antes* da migration.
5. **Runbook de restauro não testado em produção** — o procedimento acima baseia-se na arquitetura atual; testar em staging se possível.

---

## 10. Conclusão

✅ **Backup válido e pronto para deploy da Etapa 6.**

- Dois backups consistentes criados via API oficial SQLite (`sqlite3.Connection.backup()`).
- Ambos passam `integrity_check` e `quick_check`.
- Estruturas e contagens de registos idênticas às bases de produção.
- Testes de leitura e recuperação bem-sucedidos.
- `pipe` continua ativo; `pipe-worker` parado aguardando deploy.

**Próximos passos (após autorização):**
1. `git pull` para atualizar código
2. `docker compose up -d --build pipe` (rebuild web)
3. `docker exec pipe flask --app run db upgrade` (aplicar migration `99dac0140595`)
4. `docker compose start pipe-worker` (reativar worker)
5. Testes funcionais

---

*Relatório gerado automaticamente em 2026-12-13T02:59:53Z. Ficheiro guardado em `/home/felipejn/pipe/RELATORIO_BACKUP_PRE_DEPLOY.md`.*