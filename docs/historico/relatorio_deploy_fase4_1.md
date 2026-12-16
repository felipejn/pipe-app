# Relatório de Deploy — Fase 4.1 do Inventário (Histórico Global)

**Data:** 2026-12-14  
**Ambiente:** Home server (Ubuntu Server, Docker Compose) — produção actual  
**Branch:** `feature/fase-4-1-historico-global`  
**Commit publicado:** `1c03928` (push concluído para `origin`)  
**Estado:** Deploy executado com sucesso

---

## 1. Verificações Pré-Deploy

| Item | Valor | Status |
|------|-------|--------|
| Branch local | `feature/fase-4-1-historico-global` | ✅ |
| Commit local | `1c03928` | ✅ (igual ao esperado) |
| Commit remoto | `1c03928` | ✅ (sincronizado com origin) |
| `git status` | Apenas ficheiros não rastreados (??), nenhum rastreado modificado | ✅ |

Os ficheiros não rastreados são planos e relatórios pré-existentes da Fase 2 — preservados, não afetam o deploy.

---

## 2. Backup Pré-Deploy

| Item | Detalhe | Status |
|------|---------|--------|
| Diretório | `/opt/pipe/backups/pre-deploy-fase4-1-20261214T173041Z/` | ✅ |
| pipe.db | 1.130.496 bytes, integridade = ok | ✅ |
| tasks.db | 131.072 bytes, integridade = ok | ✅ |
| Método | `sqlite3.Connection.backup()` (respeita WAL) | ✅ |

---

## 3. Deploy Executado

### Comandos executados

```bash
git pull origin feature/fase-4-1-historico-global
# Resultado: Already up to date (commit 1c03928 já no remoto)

docker compose up -d --build pipe pipe-worker
# Resultado: Imagem pipe:web reconstruída, containers pipe e pipe-worker iniciados
```

### Não executado (conforme restrições)

- ❌ `flask db upgrade` — não executado
- ❌ Migrações ou alterações ao esquema — não executadas
- ❌ Merge para `main` — não executado
- ❌ Alteração de configurações ou segredos — não alterados

---

## 4. Verificações Pós-Deploy

### Serviços Docker

| Serviço | Imagem | Estado | Porta |
|---------|--------|--------|-------|
| `pipe` | `pipe:web` | Up (recém-criado) | 127.0.0.1:8080->8080/tcp |
| `pipe-worker` | `pipe:worker` | Up | 8080/tcp |

### Logs

- **pipe:** gunicorn 23.0.0 iniciado, ouvindo em 0.0.0.0:8080, worker gthread com pid 8. Sem erros.
- **pipe-worker:** Scheduler APScheduler rodando com todos os jobs (Combustíveis, Euromilhões, Pipeline da manhã, Backup da BD, Backup da BD de tarefas). Sem erros.

### Teste HTTP local

| URL | Código HTTP | Comportamento |
|-----|-------------|---------------|
| `/inventario/historico` (sem auth) | 302 | Redirect para `/auth/login?next=%2Finventario%2Fhistorico` — esperado |
| `/inventario/` (sem auth) | 302 | Redirect para `/auth/login?next=%2Finventario%2F` — esperado |

### Base de dados e Alembic

| Verificação | Resultado | Status |
|-------------|-----------|--------|
| `flask db current` | `99dac0140595 (head)` | ✅ Inalterada |
| `flask db check` | No new upgrade operations detected | ✅ |
| `PIPE_TASKS_ARMADO` (worker) | `0` | ✅ Inalterado |

---

## 5. Resumo Executivo

| Item | Resultado |
|------|-----------|
| Suíte completa de testes (pré-deploy) | 1488 passed, 27 failed (todas preexistentes), 1 skipped |
| Testes Inventário (Fase 4.1) | 415 passed, 0 failed |
| Serviços Docker rebuild | `pipe` e `pipe-worker` |
| Imagens Docker ativas | `pipe:web` (nova), `pipe:worker` (existente) |
| Migração BD | Nenhuma executada |
| Revisão Alembic | `99dac0140595` (inalterada) |
| Worker armado | Não (`PIPE_TASKS_ARMADO=0`) |
| Push concluído | ✅ `feature/fase-4-1-historico-global` → `origin` |
| Backup pré-deploy | ✅ `/opt/pipe/backups/pre-deploy-fase4-1-20261214T173041Z/` |

---

## 6. Próximos Passos (pendentes de revisão)

- Aguardar revisão do deploy antes de iniciar a Fase 4.2.
- Não executar nenhuma fase seguinte sem autorização explícita.
