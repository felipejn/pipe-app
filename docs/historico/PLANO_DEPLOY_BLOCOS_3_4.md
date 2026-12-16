# Plano Operacional — Deploy Blocos 3 e 4.0–4.4 (Home Server Ubuntu)

**Data:** 2026-12-07  
**Autor:** Felipe Nascimento  
**Versão:** 4.0 (revisão final — referências Docker persistentes + validação funcional PollerConfig)  
**Estado:** Aguardando aprovação explícita

---

## 0. Resumo do Estado Atual

| Item | Valor Atual |
|------|-------------|
| **Diretório projeto** | `/home/felipejn/pipe` |
| **Branch Git** | `main` |
| **HEAD** | `12e5fb6c0cb42bdeb3e8796881fe9a5b1a02c639` |
| **origin/main** | `12e5fb6c0cb42bdeb3e8796881fe9a5b1a02c639` |
| **HEAD == origin/main** | ✅ **SIM** |
| **Working tree** | Limpa (apenas `.md` untracked) |
| **Container `pipe` (web)** | `pipe:latest` → **`3c036e8b1079`** (2026-12-06 03:26) |
| **Container `pipe-worker`** | `pipe:latest` → **`670175d7a4ed`** (2026-12-05 23:50) |

---

## 1. Solução Persistente para Referências de Imagem Docker

### 1.1 Problema
- `docker-compose.yml` define `image: pipe:latest` para **ambos** serviços.
- Build sobrescreve mutuamente; rollback independente impossível.
- Override temporário removido deixa divergência entre configuração e containers.

### 1.2 Solução: Modificar `docker-compose.yml` Localmente (Sem Commit)

Alterar as referências `image:` para tags distintas por serviço. O ficheiro **não será commitado** — permanece apenas no servidor.

```yaml
# docker-compose.yml — ALTERAÇÃO LOCAL (não versionada)
services:
  pipe:
    image: pipe:web           # ← TAG DEDICADA PARA WEB
    build:
      context: .
      dockerfile: Dockerfile
    # ... resto inalterado

  pipe-worker:
    image: pipe:worker        # ← TAG DEDICADA PARA WORKER
    # build NÃO especificado aqui — usa o do service 'pipe' via extends? Não.
    # Melhor: ambos definem build, mas com tags diferentes.
    build:
      context: .
      dockerfile: Dockerfile
    command: ["python", "-m", "app.tasks.worker"]
    # ... resto inalterado
```

> **Nota:** O `build:` é idêntico para ambos. O Docker Compose fará build uma vez e tagueará duas vezes (web + worker). Ou fazemos build manual e taggeamos.

### 1.3 Estratégia de Build e Tags por Deploy

Cada deploy gera uma **versão única** (timestamp) e atualiza as tags `web` e `worker` para apontar para essa versão. As versões anteriores ficam preservadas com timestamp.

| Tag | Papel | Atualização |
|-----|-------|-------------|
| `pipe:web` | Aponta para versão atual do web | `docker tag pipe:20261207T143000Z-deploy pipe:web` |
| `pipe:worker` | Aponta para versão atual do worker | `docker tag pipe:20261207T143000Z-deploy pipe:worker` |
| `pipe:20261207T143000Z-deploy` | Imagem versionada (imutável) | Build única |
| `pipe:web-20261207-pre-deploy` | Rollback web anterior | Preservada |
| `pipe:worker-20261207-pre-deploy` | Rollback worker anterior | Preservada |

### 1.4 Alteração Exata no `docker-compose.yml` (Aplicar Localmente)

```bash
cd /home/felipejn/pipe

# Backup do original (para restaurar se necessário)
cp docker-compose.yml docker-compose.yml.bak

# Aplicar alteração: image: pipe:web e image: pipe:worker
sed -i 's/^\( *image: pipe:\)latest$/\1web/; t; s/^\( *image: pipe:\)latest$/\1worker/' docker-compose.yml
# OU editar manualmente as duas ocorrências:
#   service pipe:    image: pipe:web
#   service pipe-worker: image: pipe:worker
```

**Verificar após edição:**
```bash
grep "image: pipe:" docker-compose.yml
# Esperado:
#     image: pipe:web
#     image: pipe:worker
```

> Esta alteração **não será commitada**. Permanece apenas no servidor home.

---

## 2. Backups Robustos (v3 — Exit Code Não-Zero)

### 2.1 Script `scripts/backup_pre_deploy.py`

```bash
cat > /home/felipejn/pipe/scripts/backup_pre_deploy.py << 'PYEOF'
#!/usr/bin/env python3
"""Backup consistente — falha se qualquer validação falhar."""
import sqlite3, hashlib, os, sys
from datetime import datetime

TS = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
DEST_DIR = "/opt/pipe/backups"
os.makedirs(DEST_DIR, exist_ok=True)

def backup_db(src_path, dst_name):
    if not os.path.exists(src_path):
        raise FileNotFoundError(f"Origem não existe: {src_path}")
    if os.path.getsize(src_path) == 0:
        raise ValueError(f"Origem vazia: {src_path}")
    dst_path = os.path.join(DEST_DIR, dst_name)
    src = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
    dst = sqlite3.connect(dst_path)
    try:
        src.backup(dst)
    finally:
        dst.close(); src.close()
    if os.path.getsize(dst_path) == 0:
        raise ValueError(f"Backup vazio: {dst_path}")
    ro = sqlite3.connect(f"file:{dst_path}?mode=ro", uri=True)
    cur = ro.cursor()
    cur.execute("PRAGMA integrity_check")
    integrity = cur.fetchone()[0]
    ro.close()
    if integrity != "ok":
        raise RuntimeError(f"Integridade falhou: {integrity}")
    with open(dst_path, "rb") as f:
        sha256 = hashlib.sha256(f.read()).hexdigest()
    return {"file": dst_path, "size": os.path.getsize(dst_path), "integrity": integrity, "sha256": sha256}

def main():
    results = []
    for src, name in [
        ("/opt/pipe/instance/pipe.db", f"pipe-{TS}-pre-deploy.db"),
        ("/opt/pipe/instance/tasks.db", f"tasks-{TS}-pre-deploy.db"),
    ]:
        try:
            r = backup_db(src, name)
            results.append(r)
            print(f"✅ {r['file']}: {r['size']} bytes, integrity={r['integrity']}, sha256={r['sha256']}")
        except Exception as e:
            print(f"❌ FALHA em {src}: {e}", file=sys.stderr)
            return 1
    if len(results) != 2:
        print("❌ Nem todos os backups criados", file=sys.stderr)
        return 1
    print("=== BACKUP PRÉ-DEPLOY OK ===")
    return 0

if __name__ == "__main__":
    sys.exit(main())
PYEOF
chmod +x /home/felipejn/pipe/scripts/backup_pre_deploy.py
```

### 2.2 Execução
```bash
cd /home/felipejn/pipe
python3 scripts/backup_pre_deploy.py
# Exit code 0 = continuar; != 0 = ABORTAR
```

---

## 3. Confirmação `HEAD == origin/main` e `PIPE_TASKS_ARMADO=0`

```bash
cd /home/felipejn/pipe
git rev-parse HEAD && git rev-parse origin/main
# Ambos: 12e5fb6c0cb42bdeb3e8796881fe9a5b1a02c639
git status  # limpa

# PIPE_TASKS_ARMADO no compose
docker compose config --format json | python3 -c "
import json, sys
d = json.load(sys.stdin)
for n, s in d['services'].items():
    print(f'{n}: PIPE_TASKS_ARMADO = {repr(s.get(\"environment\",{}).get(\"PIPE_TASKS_ARMADO\"))}')"
# pipe: None  |  pipe-worker: '0'
```

---

## 4. Build com Tags Versionadas + Atualização de Tags `web`/`worker`

```bash
cd /home/felipejn/pipe
DEPLOY_TS=$(date -u +%Y%m%dT%H%M%SZ)

# 1. Tags de preservação (rollback imediato)
docker tag 3c036e8b1079 pipe:web-20261207-pre-deploy
docker tag 670175d7a4ed pipe:worker-20261207-pre-deploy

# 2. Build ÚNICA com tag versionada
docker build -t pipe:${DEPLOY_TS}-deploy .

# 3. Atualizar tags web/worker para nova versão
docker tag pipe:${DEPLOY_TS}-deploy pipe:web
docker tag pipe:${DEPLOY_TS}-deploy pipe:worker

# 4. Verificar
docker images pipe --format "table {{.Repository}}\t{{.Tag}}\t{{.ID}}"
# Deve mostrar: web, worker, ${DEPLOY_TS}-deploy, web-20261207-pre-deploy, worker-20261207-pre-deploy
```

---

## 5. Deploy — Worker PRIMEIRO, Web DEPOIS

```bash
# Worker primeiro (evita janela sem polling de config)
docker compose up -d --no-deps --force-recreate pipe-worker
sleep 15

# Verificar worker
docker compose ps pipe-worker
docker inspect pipe-worker --format '{{.Config.Image}}'  # deve ser pipe:worker
docker exec pipe-worker grep -n "class PollerConfig" /app/app/tasks/polling.py  # linha 83
docker logs pipe-worker --tail 30  # sem erros, scheduler started

# Web depois
docker compose up -d --no-deps --force-recreate pipe
sleep 5

# Verificar web
docker compose ps pipe
docker inspect pipe --format '{{.Config.Image}}'  # deve ser pipe:web
docker logs pipe --tail 20  # gunicorn started
```

---

## 6. Validação Funcional do PollerConfig (Obrigatória)

**Princípio:** Testar sincronização real alterando agendamento de tarefa de **negócio/notificação** (não sistema), com `PIPE_TASKS_ARMADO=0`.

### 6.1 Escolher Tarefa de Teste
- `combustiveis` (categoria `negocio`) — agendamento semanal terças 07:00
- `euromilhoes` (categoria `notificacoes`) — cron `*/5 7-19 * * tue,fri`
- `pipeline_manha` (categoria `notificacoes`) — diário 07:00

**Usar `combustiveis`** (simples, semanal → diário).

### 6.2 Procedimento de Teste

```bash
# 1. Verificar agendamento atual via UI ou API
#    GET /admin/tarefas-agendadas/combustiveis/ → detalhe mostra tipo=semanal, dias=['ter'], hora=07:00

# 2. Alterar via UI (formulário Configurar):
#    - Tipo: diário
#    - Hora: 08:30 (diferente do original)
#    - Motivo: "Teste PollerConfig deploy"
#    - Guardar

# 3. Verificar task_config atualizado
docker exec pipe-worker python3 -c "
import sys; sys.path.insert(0, '/app')
from app import create_app
from app.tasks.models import obter_sessao, TaskConfig
app = create_app()
with app.app_context():
    with obter_sessao(app.config['TASKS_DATABASE_URI']) as s:
        cfg = s.query(TaskConfig).filter_by(task_id='combustiveis').first()
        print(f'task_id={cfg.task_id}, versao={cfg.versao}, agendamento={cfg.agendamento}, activa={cfg.activa}')
"
# Esperado: versao incrementada, agendamento tipo=diario, hora=08:30

# 4. Aguardar polling (intervalo_config_s=15s) + margem
sleep 25

# 5. Verificar scheduler recarregou (logs worker)
docker logs pipe-worker --since 1m --tail 50 | grep -iE "recarregar_tudo|verificar|sincronizar|scheduler" || echo "Verificar logs completos"
# Procurar: ciclo de verificar() executado sem erro

# 6. Confirmar que tarefa NÃO executou (ARMADO=0, categoria negocio)
docker logs pipe-worker --since 1m --tail 100 | grep -i "combustiveis" | grep -iE "execut|ignorada|bloqueada" || echo "OK: sem execução"

# 7. Restaurar agendamento original via UI
#    - Tipo: semanal
#    - Dias: [ter]
#    - Hora: 07:00
#    - Motivo: "Restauração pós-teste PollerConfig"
#    - Guardar

# 8. Verificar task_config restaurado
docker exec pipe-worker python3 -c "
import sys; sys.path.insert(0, '/app')
from app import create_app
from app.tasks.models import obter_sessao, TaskConfig
app = create_app()
with app.app_context():
    with obter_sessao(app.config['TASKS_DATABASE_URI']) as s:
        cfg = s.query(TaskConfig).filter_by(task_id='combustiveis').first()
        print(f'versao={cfg.versao}, agendamento={cfg.agendamento}')
"

# 9. Aguardar polling + verificar sincronização
sleep 25
docker logs pipe-worker --since 1m --tail 20 | grep -iE "verificar|recarregar" || echo "OK"
```

### 6.3 Critérios de Sucesso do Teste Funcional

| Passo | Critério |
|-------|----------|
| 2. UI Guardar | Flash sucesso, versao incrementada |
| 3. task_config | `agendamento` reflete novo tipo/hora, `versao` > anterior |
| 5. Scheduler | Logs mostram ciclo `verificar()` sem `Falha no ciclo` |
| 6. Não execução | Zero logs de execução de `combustiveis` |
| 7-8. Restauração | `agendamento` volta a semanal/ter/07:00, `versao` incrementada |
| 9. Re-sync | Ciclo `verificar()` detecta mudança e recarrega sem erro |

> **Se qualquer critério falhar → ROLLBACK IMEDIATO.**

---

## 7. Verificações Pós-Deploy Completas

```bash
# 1. Containers ativos com tags corretas
docker compose ps
docker inspect pipe --format '{{.Config.Image}}'      # pipe:web
docker inspect pipe-worker --format '{{.Config.Image}}'  # pipe:worker

# 2. PollerConfig classe + logs limpos
docker exec pipe-worker grep -n "class PollerConfig" /app/app/tasks/polling.py
docker logs pipe-worker --tail 100 | grep -iE "error|exception|traceback" | grep -iE "polling|config" || echo "OK"

# 3. HTTP endpoints
curl -s -o /dev/null -w "Web: %{http_code}\n" http://127.0.0.1:8080/
curl -s -o /dev/null -w "Admin: %{http_code}\n" http://127.0.0.1:8080/admin/tarefas-agendadas/

# 4. PIPE_TASKS_ARMADO=0
grep PIPE_TASKS_ARMADO docker-compose.yml  # worker: "0"
docker inspect pipe --format '{{range .Config.Env}}{{println .}}{{end}}' | grep PIPE_TASKS_ARMADO || echo "web: ausente (default 0)"
docker inspect pipe-worker --format '{{range .Config.Env}}{{println .}}{{end}}' | grep PIPE_TASKS_ARMADO  # =0

# 5. Logs gerais sem erros
docker logs pipe --tail 100 2>&1 | grep -iE "error|exception|traceback|critical" || echo "Web OK"
docker logs pipe-worker --tail 100 2>&1 | grep -iE "error|exception|traceback|critical" || echo "Worker OK"

# 6. Interface admin (manual browser)
#    https://<domínio>/admin/tarefas-agendadas/ → listar, detalhar, configurar
```

---

## 8. Rollback Independente por Serviço

### 8.1 Rollback Web
```bash
docker tag pipe:web-20261207-pre-deploy pipe:web
docker compose up -d --no-deps --force-recreate pipe
```

### 8.2 Rollback Worker
```bash
docker tag pipe:worker-20261207-pre-deploy pipe:worker
docker compose up -d --no-deps --force-recreate pipe-worker
```

### 8.3 Rollback Ambos
```bash
docker tag pipe:web-20261207-pre-deploy pipe:web
docker tag pipe:worker-20261207-pre-deploy pipe:worker
docker compose up -d --no-deps --force-recreate pipe-worker pipe
```

> Tags `pre-deploy` **nunca removidas**. Permitem rollbacks múltiplos.

---

## 9. Checklist de Aprovação (Pré-Deploy)

- [ ] `docker-compose.yml` alterado localmente: `image: pipe:web` + `image: pipe:worker`
- [ ] Backup script exit 0 (ambos BD, integrity=ok, SHA-256, size>0)
- [ ] `HEAD == origin/main` = `12e5fb6c0cb42bdeb3e8796881fe9a5b1a02c639`
- [ ] Working tree limpa (exceto `.md` untracked + `docker-compose.yml` local modificado)
- [ ] `PIPE_TASKS_ARMADO=0` confirmado (compose worker, default web)
- [ ] Tags preservação criadas: `web-20261207-pre-deploy`, `worker-20261207-pre-deploy`
- [ ] Build versionado concluído, tags `web`/`worker` atualizadas
- [ ] Teste funcional PollerConfig compreendido (tarefa `combustiveis`)
- [ ] Rollback compreendido por serviço
- [ ] Nenhuma migration, nenhuma alteração BD/config/ARMADO

---

## 10. Comandos Consolidados (Execução Após Aprovação)

```bash
set -e
cd /home/felipejn/pipe

# 0. ALTERAR docker-compose.yml LOCALMENTE (não commitado)
cp docker-compose.yml docker-compose.yml.bak
# Editar as duas linhas 'image: pipe:latest' → 'image: pipe:web' e 'image: pipe:worker'
sed -i '0,/image: pipe:latest/s//image: pipe:web/' docker-compose.yml
sed -i '0,/image: pipe:latest/s//image: pipe:worker/' docker-compose.yml
grep "image: pipe:" docker-compose.yml
# Deve mostrar: image: pipe:web  e  image: pipe:worker

# 1. VERIFICAÇÕES PRÉVIAS
git rev-parse HEAD && git rev-parse origin/main
git status

# 2. BACKUPS
python3 scripts/backup_pre_deploy.py
echo "Backup OK (exit $?)"

# 3. TAGS PRESERVAÇÃO
docker tag 3c036e8b1079 pipe:web-20261207-pre-deploy
docker tag 670175d7a4ed pipe:worker-20261207-pre-deploy

# 4. BUILD VERSIONADO + TAGS web/worker
DEPLOY_TS=$(date -u +%Y%m%dT%H%M%SZ)
docker build -t pipe:${DEPLOY_TS}-deploy .
docker tag pipe:${DEPLOY_TS}-deploy pipe:web
docker tag pipe:${DEPLOY_TS}-deploy pipe:worker
docker images pipe --format "table {{.Repository}}\t{{.Tag}}\t{{.ID}}"

# 5. DEPLOY WORKER PRIMEIRO
docker compose up -d --no-deps --force-recreate pipe-worker
sleep 15

# 6. VERIFICAR WORKER
docker compose ps pipe-worker
docker inspect pipe-worker --format '{{.Config.Image}}'
docker exec pipe-worker grep -n "class PollerConfig" /app/app/tasks/polling.py
docker logs pipe-worker --tail 30

# 7. DEPLOY WEB
docker compose up -d --no-deps --force-recreate pipe
sleep 5

# 8. VERIFICAR WEB
docker compose ps pipe
docker inspect pipe --format '{{.Config.Image}}'
docker logs pipe --tail 20

# 9. TESTE FUNCIONAL POLLERCONFIG (ver seção 6.2)
echo "=== EXECUTAR TESTE FUNCIONAL POLLERCONFIG AGORA ==="
echo "1. UI: alterar combustiveis para diário 08:30"
echo "2. Verificar task_config versao/agendamento"
echo "3. sleep 25; logs worker verificar()"
echo "4. Confirmar NÃO execução"
echo "5. UI: restaurar semanal ter 07:00"
echo "6. Verificar task_config restaurado"
echo "7. sleep 25; logs worker re-sync"
read -p "Teste concluído com sucesso? (s/N): " CONFIRM
[[ "$CONFIRM" == "s" ]] || { echo "FALHA NO TESTE — ROLLBACK"; exit 1; }

# 10. VALIDAÇÃO FINAL
docker compose ps
curl -s -o /dev/null -w "Web: %{http_code}\n" http://127.0.0.1:8080/
curl -s -o /dev/null -w "Admin: %{http_code}\n" http://127.0.0.1:8080/admin/tarefas-agendadas/
docker inspect pipe --format '{{range .Config.Env}}{{println .}}{{end}}' | grep PIPE_TASKS_ARMADO || echo "web: ARMADO ausente (OK)"
docker inspect pipe-worker --format '{{range .Config.Env}}{{println .}}{{end}}' | grep PIPE_TASKS_ARMADO
docker logs pipe --tail 100 2>&1 | grep -iE "error|exception|traceback|critical" || echo "Web OK"
docker logs pipe-worker --tail 100 2>&1 | grep -iE "error|exception|traceback|critical" || echo "Worker OK"

echo "=== DEPLOY CONCLUÍDO COM SUCESSO ==="
```

---

## 11. Relatório Final (Pós-Deploy)

| Verificação | Resultado | Evidência |
|-------------|-----------|-----------|
| `docker-compose.yml` alterado localmente | ☐ | `grep image: pipe:` → web/worker |
| Backup `pipe.db` (exit 0, integrity, SHA256) | ☐ | `ok` / `sha256:____` / `size:____` |
| Backup `tasks.db` (exit 0, integrity, SHA256) | ☐ | `ok` / `sha256:____` / `size:____` |
| `HEAD == origin/main` | ☐ | `12e5fb6...` |
| Tags preservação | ☐ | `web-20261207-pre-deploy`, `worker-20261207-pre-deploy` |
| Build versionado + tags web/worker | ☐ | Image ID: `______` |
| Worker recriado (image pipe:worker) | ☐ | `docker inspect` |
| `PollerConfig` classe presente | ☐ | Linha 83 |
| **Teste funcional PollerConfig** | ☐ | **Todos critérios 6.3 OK** |
| Web recriada (image pipe:web) | ☐ | `docker inspect` |
| HTTP endpoints 200/302 | ☐ | `curl` codes |
| `PIPE_TASKS_ARMADO=0` (compose + runtime) | ☐ | Verificado |
| Logs sem erros | ☐ | `grep -i error` |
| Interface admin funcional | ☐ | Browser manual |
| `docker-compose.yml.bak` preservado | ☐ | `ls -la` |

**Assinatura / Aprovação:** ________________________  
**Data/Hora Início:** ________________________  
**Data/Hora Fim:** ________________________

---

**⚠️ AGUARDANDO APROVAÇÃO EXPLÍCITA PARA EXECUTAR**

> Responda **"APROVADO"** para eu executar o plano acima, ou indique alterações.