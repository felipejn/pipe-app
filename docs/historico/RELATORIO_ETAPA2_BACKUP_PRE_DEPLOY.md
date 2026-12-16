# Relatório da Etapa 2 — Preservação de Imagens e Backup Pré-Deploy (PIPE — Inventário)

**Data/hora da operação:** 2026-12-13T03:33:59Z (UTC)
**Nota:** Nenhum build, migration, reinício de contentor, alteração de base de dados ou eliminação de backup/imagem foi executado. Os contentores permanecem parados ao final desta etapa.

---

## Etapa 2A — Preservação de imagens antigas

### 1. Tag de preservação para a imagem do contentor `pipe`

| Campo | Valor |
|-------|-------|
| Tag criada | `pipe:web-pre-deploy-etapa6` |
| ID completo | `sha256:ef365de7fd573bed7bd28cce0ebd1523b3e3c48f9a06b37eb1f13da08049e645` |
| Tags associadas | `pipe:20261207T223300Z-deploy`, `pipe:web-pre-deploy-etapa6` |
| Origem | Imagem efetivamente utilizada pelo contentor `pipe` em execução |
| Confirmada? | ✅ Sim — aponta para o ID esperado |

### 2. Tag de preservação para a imagem do `pipe-worker`

| Campo | Valor |
|-------|-------|
| Tag criada | `pipe:worker-pre-deploy-etapa6` |
| ID completo | `sha256:d2d8e8913864423af0888fbacee92d2aa2700f2a6595161638fb349b2484a0a8` |
| Tags associadas | `pipe:web`, `pipe:worker`, `pipe:worker-pre-deploy-etapa6` |
| Origem | Imagem atual do serviço `pipe-worker` |
| Confirmada? | ✅ Sim — aponta para o ID esperado |

### 3. Imagens preservadas para rollback

| Imagem | ID completo | Uso no rollback |
|--------|-------------|-----------------|
| `pipe:web-pre-deploy-etapa6` | `sha256:ef365de7fd573bed7bd28cce0ebd1523b3e3c48f9a06b37eb1f13da08049e645` | Versão pré-Etapa 6 do contentor web (em execução antes da paragem) |
| `pipe:worker-pre-deploy-etapa6` | `sha256:d2d8e8913864423af0888fbacee92d2aa2700f2a6595161638fb349b2484a0a8` | Versão atual do worker |

Nenhuma imagem existente foi eliminada nem substituída.

---

## Etapa 2B — Paragem e backup final

### 1. Paragem dos contentores

| Contentor | Estado antes | Estado depois |
|-----------|-------------|---------------|
| `pipe` | `Up 5 days` | `Exited (0)` |
| `pipe-worker` | `Exited (0)` | `Exited (0)` |

Comando executado: `docker compose stop pipe pipe-worker`
Ambos confirmados parados via `docker ps -a`.

### 2. Backup criado

| Campo | Valor |
|-------|-------|
| Timestamp UTC | `20261213T033359Z` |
| Diretório de backup | `/opt/pipe/backups/pre-deploy-etapa6-final-20261213T033359Z/` |
| Método | `sqlite3.Connection.backup()` (API oficial, consistente, não cópia direta de ficheiros) |

### 3. Ficheiros de backup

| Ficheiro | Tamanho | SHA-256 |
|----------|---------|---------|
| `/opt/pipe/backups/pre-deploy-etapa6-final-20261213T033359Z/pipe-20261213T033359Z.db` | 1 048 576 bytes | `afc7b46fa50967e8397a11acc217b3baf6e7d743b6a5a21aae5202b1051b82e6` |
| `/opt/pipe/backups/pre-deploy-etapa6-final-20261213T033359Z/tasks-20261213T033359Z.db` | 126 976 bytes | `0266f0341d8aec31285ec64714056464d679c60b4b2b7f17030d8735ca2f1aba` |

### 4. Validação dos backups

| Verificação | pipe.db | tasks.db |
|-------------|---------|----------|
| `PRAGMA integrity_check` | `ok` ✅ | `ok` ✅ |
| `PRAGMA quick_check` | `ok` ✅ | `ok` ✅ |
| Tabelas | 28 | 9 |
| Contagens de registos | Iguais ao original ✅ | Iguais ao original ✅ |

### 5. Comparação backup vs original

| Métrica | pipe.db | tasks.db |
|---------|---------|----------|
| Número de tabelas | 28 = 28 ✅ | 9 = 9 ✅ |
| Lista de tabelas | Idêntica ✅ | Idêntica ✅ |
| Contagens por tabela | Todas idênticas ✅ | Todas idênticas ✅ |
| `integrity_check` | `ok` = `ok` ✅ | `ok` = `ok` ✅ |
| `quick_check` | `ok` = `ok` ✅ | `ok` = `ok` ✅ |

### 6. Bases de dados originais

Não foram alteradas nem substituídas. Permanecem em `/opt/pipe/instance/pipe.db` e `/opt/pipe/instance/tasks.db`.

---

## Estado final da Etapa 2

| Item | Estado |
|------|--------|
| Contentor `pipe` | Parado (`Exited`) |
| Contentor `pipe-worker` | Parado (`Exited`) |
| Imagens preservadas | 2 tags de preservação criadas |
| Backups criados | 2 ficheiros validados |
| Build executado? | Não |
| Migration executada? | Não |
| Contentores iniciados? | Não |
| Bases de dados alteradas? | Não |
| Backups ou imagens eliminados? | Não |

---

**Aguardo a sua aprovação para avançar para a Etapa 3 (build das imagens, atualização do código, aplicação da migration e reativação dos serviços).**