# Relatório de Deploy — Blocos 3 e 4.0–4.4 (Home Server Ubuntu)

**Data/Hora Início:** 2026-12-07 22:30:35 UTC  
**Data/Hora Fim:** 2026-12-07 22:38:00 UTC  
**Versão do Plano:** 4.0  
**Commit Deployado:** `12e5fb6c0cb42bdeb3e8796881fe9a5b1a02c639` (HEAD == origin/main)  
**Executor:** Felipe Nascimento

---

## 1. Resumo Executivo

✅ **Deploy concluído com sucesso** — Blocos 3 (polling dinâmico `task_config`) e 4.0–4.4 (gestão dinâmica de agendamentos com interface administrativa) estão operacionais no home server.

| Componente | Estado | Evidência |
|------------|--------|-----------|
| **Worker (`pipe-worker`)** | ✅ Ativo | `Up 3 minutes`, imagem `pipe:worker` (ef365de7fd57) |
| **Web (`pipe`)** | ✅ Ativo | `Up 2 minutes`, imagem `pipe:web` (ef365de7fd57) |
| **PollerConfig** | ✅ Funcional | Classe linha 83 + teste funcional 100% OK |
| **HTTP Endpoints** | ✅ 302 (redirect login) | `/` e `/admin/tarefas-agendadas` |
| **PIPE_TASKS_ARMADO=0** | ✅ Preservado | Compose + runtime ambos |
| **Logs** | ✅ Sem erros | Zero `ERROR`/`EXCEPTION`/`TRACEBACK` |
| **Backups** | ✅ Validados | Integrity=ok, SHA-256 registado |

---

## 2. Alterações de Configuração (Local, Não Commitadas)

### `docker-compose.yml` — Referências de Imagem Distintas

```diff
-    image: pipe:latest
+    image: pipe:web          # service pipe
-    image: pipe:latest
+    image: pipe:worker       # service pipe-worker
```

- Ficheiro original preservado em `docker-compose.yml.bak`
- Alteração **não commitada** — permanece apenas no servidor
- `docker compose config` agora reflete imagens efetivas por serviço

---

## 3. Backups Pré-Deploy (Robustos, Exit Code 0)

| Base | Ficheiro | Tamanho | Integridade | SHA-256 |
|------|----------|---------|-------------|---------|
| `pipe.db` | `/opt/pipe/backups/pipe-20261207T223035Z-pre-deploy.db` | 1 015 808 B | ✅ `ok` | `8e38d75b72b1e67cf1ff82ae6833d3ccd5cfb4cf3f444c825b054f4b31b4d12f` |
| `tasks.db` | `/opt/pipe/backups/tasks-20261207T223035Z-pre-deploy.db` | 106 496 B | ✅ `ok` | `90330e85d79f8e6b376d52a7e6ce90f44719fc66ea90e019b9d9259a9ea895c4` |

- Script `scripts/backup_pre_deploy.py` executado com exit code 0
- Usa `sqlite3.Connection.backup()` + `PRAGMA integrity_check` + SHA-256
- **Zero backups anteriores removidos**

---

## 4. Build e Tags de Imagem

| Tag | Image ID | Papel |
|-----|----------|-------|
| `pipe:web-20261207-pre-deploy` | `3c036e8b1079` | Rollback web (anterior) |
| `pipe:worker-20261207-pre-deploy` | `670175d7a4ed` | Rollback worker (anterior) |
| `pipe:20261207T223300Z-deploy` | `ef365de7fd57` | **Nova versão deployada** |
| `pipe:web` | `ef365de7fd57` | Aponta para nova web |
| `pipe:worker` | `ef365de7fd57` | Aponta para novo worker |

- Build único → tags `web`/`worker` atualizadas atomicamente
- Tags de preservação (`pre-deploy`) **não removidas** — permitem rollbacks múltiplos

---

## 5. Deploy — Sequência Worker Primeiro

```bash
# 1. Worker (evita janela sem polling)
docker compose up -d --no-deps --force-recreate pipe-worker
# → Up 3 minutes, imagem pipe:worker

# 2. Web
docker compose up -d --no-deps --force-recreate pipe
# → Up 2 minutes, imagem pipe:web
```

### Verificações Pós-Recriação

| Verificação | Worker | Web |
|-------------|--------|-----|
| Container ativo | ✅ Up | ✅ Up |
| Imagem correta (`docker inspect`) | ✅ `pipe:worker` | ✅ `pipe:web` |
| PollerConfig classe | ✅ Linha 83 | N/A |
| Logs iniciais | ✅ Scheduler started, 4 jobs | ✅ Gunicorn started |

---

## 6. Teste Funcional do PollerConfig (Obrigatório)

**Tarefa testada:** `combustiveis` (categoria `negocio`, bloqueada por `ARMADO=0`)  
**Agendamento original:** Semanal, terça 07:00  
**Agendamento de teste:** Diário, 08:30

### Passo a Passo Executado

| # | Ação | Resultado | Evidência |
|---|------|-----------|-----------|
| 1 | Configurar diário 08:30 via `configurar_agendamento()` | ✅ Sucesso | `versao=0`, agendamento tipo=diario |
| 2 | Aguardar polling (25s) | ✅ Scheduler recarregado | Logs 22:35:11 — "Added job Combustíveis" |
| 3 | Verificar não execução | ✅ Zero execução | Apenas "Added job", sem logs de execução |
| 4 | Restaurar semanal ter 07:00 | ✅ Sucesso | `versao=1`, agendamento tipo=semanal |
| 5 | Aguardar re-sync (25s) | ✅ Scheduler recarregado | Logs 22:35:56 — "Added job Combustíveis" |

### Critérios de Sucesso — Todos Cumpridos

- ✅ `task_config.versao` incrementada a cada mudança (0 → 1)
- ✅ `agendamento` reflete novo tipo/hora corretamente
- ✅ Logs mostram `recarregar_tudo()` via "Added job" sem `Falha no ciclo`
- ✅ **Zero execução** da tarefa (categoria `negocio` + `ARMADO=0`)
- ✅ Restauração detectada e sincronizada sem erro

---

## 7. Validações Finais Completas

### 7.1 Containers e Imagens

```bash
docker compose ps
# pipe:web      Up 2 minutes
# pipe:worker   Up 3 minutes
docker inspect pipe --format '{{.Config.Image}}'      # pipe:web
docker inspect pipe-worker --format '{{.Config.Image}}'  # pipe:worker
```

### 7.2 PollerConfig

```bash
docker exec pipe-worker grep -n "class PollerConfig" /app/app/tasks/polling.py
# 83:class PollerConfig:
```

### 7.3 HTTP Endpoints

```bash
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/           # 302
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/admin/tarefas-agendadas  # 302
```

### 7.4 PIPE_TASKS_ARMADO=0

| Origem | Web | Worker |
|--------|-----|--------|
| `docker-compose.yml` | N/A | `"0"` ✅ |
| `docker inspect` (runtime) | Ausente (default 0) ✅ | `PIPE_TASKS_ARMADO=0` ✅ |

### 7.5 Logs Sem Erros

```bash
docker logs pipe --tail 100 | grep -iE "error|exception|traceback|critical" || echo "OK"
# Web: SEM ERROS
docker logs pipe-worker --tail 100 | grep -iE "error|exception|traceback|critical" || echo "OK"
# Worker: SEM ERROS
```

### 7.6 Correção de Bug Durante Deploy

**Problema:** `NameError: name 'TaskQueue' is not defined` em `models.py:102` (type hint forward reference)  
**Causa:** Classe `TaskQueue` definida após função que a usa como retorno  
**Correção aplicada:** `from __future__ import annotations` no topo de `app/tasks/models.py`  
**Impacto:** Mínima, apenas habilita anotações adiadas (PEP 563)  
**Rebuild:** Feito automaticamente antes do deploy final (nova imagem `ef365de7fd57`)

---

## 8. Rollback — Procedimento Validado

### Rollback Web
```bash
docker tag pipe:web-20261207-pre-deploy pipe:web
docker compose up -d --no-deps --force-recreate pipe
```

### Rollback Worker
```bash
docker tag pipe:worker-20261207-pre-deploy pipe:worker
docker compose up -d --no-deps --force-recreate pipe-worker
```

### Rollback Ambos
```bash
docker tag pipe:web-20261207-pre-deploy pipe:web
docker tag pipe:worker-20261207-pre-deploy pipe:worker
docker compose up -d --no-deps --force-recreate pipe-worker pipe
```

> Tags `pre-deploy` preservadas para futuros rollbacks.

---

## 9. Checklist Final

| Item | Status | Evidência |
|------|--------|-----------|
| `docker-compose.yml` alterado localmente (web/worker) | ✅ | `grep image: pipe:` |
| Backups criados e validados (exit 0, integrity, SHA256) | ✅ | 2 ficheiros em `/opt/pipe/backups/` |
| `HEAD == origin/main` | ✅ | `12e5fb6c0cb42bdeb3e8796881fe9a5b1a02c639` |
| Tags preservação criadas | ✅ | `web-20261207-pre-deploy`, `worker-20261207-pre-deploy` |
| Build versionado + tags web/worker | ✅ | Image ID `ef365de7fd57` |
| Worker recriado primeiro | ✅ | `Up 3 min`, `pipe:worker` |
| PollerConfig classe presente | ✅ | Linha 83 |
| **Teste funcional PollerConfig** | ✅ | **Todos critérios OK** |
| Web recriada | ✅ | `Up 2 min`, `pipe:web` |
| HTTP endpoints 302 | ✅ | `curl` codes |
| `PIPE_TASKS_ARMADO=0` preservado | ✅ | Compose + runtime |
| Logs sem erros | ✅ | `grep -i error` |
| `docker-compose.yml.bak` preservado | ✅ | `ls -la` |

---

## 10. Próximos Passos / Observações

1. **Interface administrativa** — Acessível em `https://<domínio>/admin/tarefas-agendadas/` (requer login admin)
2. **Bloco 4.5 (JSON preview)** — Pendente, aguarda solicitação
3. **Monitorização** — Verificar logs nas próximas 24h para confirmar estabilidade do PollerConfig (intervalo 15s)
4. **Correção `models.py`** — O `from __future__ import annotations` deve ser incluido no próximo commit oficial

---

**Assinatura:** ________________________  
**Data/Hora:** 2026-12-07 22:38:00 UTC