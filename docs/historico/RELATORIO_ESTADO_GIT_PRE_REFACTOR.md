# Estado do Git antes do refactor do Inventário

**Branch actual:** `feature/fase-4-1-historico-global` (HEAD `1c03928`). Não tem upstream configurado.

## Ficheiros locais não rastreados

O `git status` reportou 95 ficheiros não rastreados. Foram preservados. Incluem:

- Templates do Inventário para início, stock, correcção e operação;
- Testes locais de início, stock, operações e correcção;
- Planos e relatórios das tarefas do Inventário;
- Relatórios e planos históricos em `docs/historico/` e `docs/superpowers/plans/`;
- `docker-compose.yml.bak`, `inventario_agregado.txt` e `scripts/backup_pre_deploy.py`;
- O relatório de auditoria frontend e o plano de refactor.

A listagem integral mantém-se disponível no `git status --short` local.

## Commits da Fase 4.1 face a `origin/main`

- `9360524 feat: adiciona historial global de movimentos ao inventário (Fase 4.1)`
- `1c03928 docs: atualiza Estado_Atual.md e CHANGELOG com a Fase 4.1 do Inventário`

A comparação local mostra estes dois commits à frente de `origin/main`. O estado local também associa ambos à referência `origin/feature/fase-4-1-historico-global`, mas a branch actual não tem upstream configurado.

## Limitação de verificação remota

`git fetch origin` falhou ao tentar escrever em `.git/FETCH_HEAD` por falta de permissão de escrita. Assim, não foi possível confirmar se a referência remota está actualizada.

## Implementação

Não foi alterado código. Aguarda-se decisão sobre a branch de origem para o refactor, preservando a Fase 4.1 e os 95 ficheiros não rastreados. Nenhum commit ou push foi feito.
