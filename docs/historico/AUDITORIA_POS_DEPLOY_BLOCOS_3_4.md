# Relatório de Auditoria Operacional Pós-Deploy — Blocos 3 e 4 (Home Server)

**Data:** 2026-12-07 23:30 UTC
**Deploy verificado:** Commit `5a45df4` (regularização de `models.py` + `docker-compose.yml`)
**Serviços ativos:** `pipe` (web, `pipe:web`), `pipe-worker` (worker, `pipe:worker`)
**Modo:** `PIPE_TASKS_ARMADO=0` (apenas categoria `sistema` executa)

---

## 1. ✅ O que está Confirmado

| Área | Evidência |
|------|-----------|
| **Backups automáticos** | Job `backup_bd` agendado diário 03:00 Europe/Lisbon; 6 execuções com `estado=sucesso` desde 2026-12-02; integridade `ok`, SHA-256 válido, restauro testado (`28 tabelas`) em cada execução. |
| **Cópia consistente** | Usa `sqlite3.Connection.backup()` com origem `mode=ro`; `PRAGMA integrity_check` + SHA-256 + teste de restauro em diretório temporário antes de promover. |
| **Retenção GFS** | `LimitesRetencao(diarios=14, semanas=8, meses=12)` aplicada após cada backup; apenas ficheiros registados, válidos e com SHA conferido são elegíveis; `dry_run` confirma 0 a eliminar nas janelas atuais. |
| **Restart de containers** | `restart: unless-stopped` em ambos os serviços; `init: true`; worker reinicializa scheduler, PollerConfig (15s), PollerPedidos (5s), heartbeat (15s) em `iniciar_servicos()`. |
| **Scheduler recovery** | Logs mostram `Scheduler started` às 22:33:11; 4 jobs carregados (`backup_bd`, `combustiveis`, `euromilhoes`, `pipeline_manha`); `next_run_time` calculados corretamente (próxima execução 2026-12-08). |
| **PollerConfig operacional** | Detectou 2 alterações em `task_config` (`combustiveis` semanal→diário→semanal) e recarregou scheduler: logs `Added job "Combustíveis"` às 22:35:11 e 22:35:56; zero execuções (ARMADO=0 + categoria `negocio`). |
| **Timezone Europe/Lisbon** | `FUSO_PADRAO = ZoneInfo('Europe/Lisbon')` em `schedules.py`; todos `CronTrigger`/`IntervalTrigger` usam este fuso; retenção de backups calcula janelas diárias/semanais/mensais em hora local Lisboa (DST automático via `zoneinfo`). |
| **Registo de falhas** | `TaskRun.estado='falha'` + `erro`; `TaskPedido.estado='falhou'` + `erro`; `BackupRegisto.estado_criacao='falha'` + `integridade='falha'` + `erro`; `TaskQueueAudit` imutável para todas as mudanças de estado. |
| **Heartbeat do worker** | Atualizado a cada 15s; último registo `worker-d46a738617bd487b` às 22:57:42 (worker atual ativo). |

---

## 2. ❓ O que Não Está Confirmado / Lacunas

| Item | Estado | Detalhe |
|------|--------|---------|
| **Procedimento de restauro documentado** | ❌ Ausente | O serviço tem `backup_service.testar_restauro()` e `verificar_existente(testar_restauro_=True)`, e o CLI `scripts/backup_bd.py --verificar`, mas **não existe runbook operacional** (passos manuais, validação pós-restauro,切换 de BD funcional, rollback de `instance/pipe.db`). |
| **Monitorização/alerting de falhas** | ❌ Ausente | Falhas ficam registadas nas tabelas (`TaskRun`, `TaskPedido`, `BackupRegisto`, `TaskQueueAudit`), mas **não há mecanismo de notificação** (email, Telegram, log aggregator, health-check endpoint) para falhas de tarefas de negócio ou de sistema. Apenas `euromilhoes` e `notificacoes` enviam notificações de negócio. |
| **Limpeza de ficheiros legacy em `/app/backups`** | ❌ Parcial | 14 ficheiros fora do padrão (`pipe-*.db`, `pipe-before-migrations-*`, `pipe-pre-recriacao-*`, `pipe-vazio-inicial.db`, `pipe.db-*`, `tasks-*.db*`, `tasks.db-*`) são **ignorados pela retenção** (não eliminados, não contados), mas ocupam espaço e poluem listagem. |
| **Heartbeats órfãos** | ⚠️ Parcial | 6 `worker_id` distintos em `task_heartbeat`; apenas o último corresponde ao worker atual. Não há TTL/limpeza automática de heartbeats antigos. |
| **Scheduler.running = False em instância nova** | ✅ Comportamento esperado | Ao criar `SchedulerTarefas` fora do worker, `scheduler.running` é `False` até `iniciar()`; o worker real está `running=True` (logs confirmam). |
| **Backup de `tasks.db`** | ⚠️ Não automatizado | Backups diários cobrem apenas `pipe.db` (BD funcional). `tasks.db` (BD de tarefas) tem backups esporádicos manuais (`tasks-20261207T223035Z-pre-deploy.db`), mas **não há job agendado** para ela. |

---

## 3. ⚠️ Problemas Encontrados

| Prioridade | Problema | Impacto |
|------------|----------|---------|
| **ALTA** | Falta de procedimento de restauro documentado | Em cenário de desastre (corrupção `pipe.db`), equipa não tem runbook validado para restaurar a partir de backup verificado. |
| **ALTA** | Ausência de alerting para falhas de tarefas | Falhas em `backup_bd`, `euromilhoes`, `pipeline_manha` ou pedidos manuais ficam silenciosas até inspeção manual de logs/BD. |
| **MÉDIA** | Ficheiros legacy em `/app/backups` não removidos | 14 ficheiros fora do padrão (≈ 10 MB) não são limpos pela retenção; risco de confusão operacional e consumo de disco a longo prazo. |
| **MÉDIA** | `tasks.db` sem backup agendado | Perda de `task_execution`, `task_config`, `backup_registo`, `task_queue_audit` em falha de disco não tem recuperação automática. |
| **BAIXA** | Heartbeats órfãos acumulam em `task_heartbeat` | Não afeta funcionamento, mas suja diagnóstico de workers ativos. |

---

## 4. Recomendações Classificadas por Prioridade

### 🔴 Prioridade ALTA — Resolver antes do próximo deploy ou em produção

1. **Criar runbook de restauro (`docs/RESTAURO_BACKUP.md`)**
   - Passos: parar worker/web → verificar backup mais recente (`verificar_existente --sha256 --testar-restauro`) → copiar para `instance/pipe.db` → validar `integrity_check` → reiniciar serviços → validar aplicação.
   - Incluir cenário de falha de restauro (fallback para backup anterior).
   - Testar em ambiente de staging.

2. **Implementar alerting básico para falhas**
   - Opção A (mínima): Job `monitor_falhas` (categoria `sistema`, diário 06:00) que consulta `TaskRun.estado='falha'` nas últimas 24h + `BackupRegisto.estado_criacao='falha'` e envia notificação via `notification_service` (já usado por `euromilhoes`/`notificacoes`).
   - Opção B (robusta): Health-check endpoint `/health/tasks` que devolve contagem de falhas recentes + status do scheduler + heartbeat age; consumido por Prometheus/Grafana ou script cron externo.

### 🟡 Prioridade MÉDIA — Próxima iteração

3. **Limpeza de ficheiros legacy em `/app/backups`**
   - Executar uma vez: `backup_service.aplicar_retencao(..., dry_run=False)` após registar os 6 backups válidos em `tasks.db` (já registados) — os legacy serão mantidos como `ignorados` mas podem ser removidos manualmente com critério.
   - Adicionar job `limpeza_backups_legacy` (categoria `sistema`, único) para mover ficheiros fora do padrão para subdiretório `legacy/` ou eliminar após confirmação.

4. **Adicionar backup agendado de `tasks.db`**
   - Novo job `backup_tasks_db` (categoria `sistema`, diário 03:30) usando mesmo serviço `backup_service` com `origem_padrao()` apontando para `tasks.db` (ou `TASKS_DATABASE_URI`).
   - Destino separado (`/app/backups/tasks/`) ou mesmo diretório com prefixo `tasks-`.

5. **TTL para heartbeats**
   - Adicionar coluna `expira_em` ou job de limpeza diária que remove `Heartbeat` com `atualizado_em > 24h` (ou `PIPE_HEARTBEAT_TTL_H`).

### 🟢 Prioridade BAIXA — Dívida técnica

6. **Documentar timezone/DST no `CHANGELOG.md` ou `Estado_Atual.md`**
   - Confirmar que `ZoneInfo('Europe/Lisbon')` transita corretamente WET/WEST (março/outubro); testes de agendamento nas transições.

7. **Endpoint `/admin/backups` ou CLI para listar/validar backups**
   - Expor `backup_service.aplicar_retencao(dry_run=True)` e `verificar_existente()` via admin para inspeção operacional sem SSH.

---

## 5. Resumo de Conformidade

| Critério | Estado |
|----------|--------|
| Backups consistentes (sqlite3.backup + integrity + SHA-256) | ✅ |
| Retenção GFS funcional | ✅ |
| Restauro testado em cada backup | ✅ |
| Restart automático de containers | ✅ |
| Scheduler recovery após restart | ✅ |
| PollerConfig sincroniza `task_config` em runtime | ✅ |
| Timezone Europe/Lisbon + DST | ✅ |
| Registo de falhas completo | ✅ |
| **Procedimento de restauro documentado** | ❌ |
| **Alerting/monitorização de falhas** | ❌ |
| **Backup de `tasks.db`** | ❌ |

---

**Conclusão:** O deploy está **operacional e estável** para o modo atual (`ARMADO=0`). As lacunas identificadas são de **resiliência operacional** (restauro, alerting, backup da BD de tarefas) e não bloqueiam o funcionamento corrente. Recomenda-se endereçar as prioridades **ALTA** antes de ativar `PIPE_TASKS_ARMADO=1` ou colocar tarefas de negócio em execução automática.