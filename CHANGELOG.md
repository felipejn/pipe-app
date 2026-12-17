# CHANGELOG — PIPE

Todas as mudanças notáveis deste projecto estão documentadas aqui. A fonte de verdade é o histórico Git (https://github.com/felipejn/pipe-app); as descrições de versão foram extraídas e condensadas de `Estado_Atual.md`, e as datas correspondem à data do commit no Git (a menos que indicado).

**Notas de deploy:** cada entrada indica o que fazer no PythonAnywhere. **Desde a v1.6.0**, alterações de esquema seguem o Flask-Migrate (alterar modelos → `flask db migrate` → rever → testar → backup → `flask db upgrade` → `flask db current`/`flask db check`); as entradas anteriores que indicam scripts manuais de migração são **históricas** — esses scripts estão obsoletos (o baseline `3b14f5bd26a5` cobre o esquema). Onde diz "Sem alteração de BD — no PA basta o push + Reload", o deploy consiste num push seguido de Reload da aplicação no PythonAnywhere.

---

> **Correcção:** a migration `99dac0140595` da fundação do Inventário já está aplicada em produção e é a revisão actual. As referências abaixo a “continua por aplicar em produção” descrevem o estado à data de cada versão e estão supersedidas por esta nota.

## [v1.8.71] — 2026-12-17
Correção de cor do texto no email do admin.

**Alterado**
- `app/templates/emails/email.html`: cor explícita `color:#1a1a1a` no `<h1>` assunto e no `<div>` corpo do bloco `email_admin`, para que a letra seja escura e legível em fundo branco nos clientes de email. Nenhum outro tipo de email alterado.

**Validação**
- Template compilado com Jinja2.

**Notas de deploy**
- Sem alteração de esquema nem migração. Template dentro da imagem Docker do serviço `pipe`.
- Home server: `git pull`; `docker compose up -d --build pipe` (apenas o serviço `pipe`).
- PythonAnywhere: `git pull` + Reload da aplicação web.

---

## [v1.8.70] — 2026-12-17
Consolidação de apresentação do envio de mensagens da admin.

**Alterado**
- `app/templates/admin/emails.html`: campos de formulário unificados em `.campo-grupo` + `<label for="...">` + `.input`; botões agrupados com `.btn.btn-primario`/`.btn.btn-secundario`; tabela do histórico com `<th scope="col">`; remoção do bloco `<style>` duplicado (classes `.admin-email-*` que não existiam em `pipe.css`).
- `app/templates/admin/email_reenviar.html`: passa a usar `.secao-cabecalho` > `.secao-titulo` (ícone + `h2` + descrição), padrão dos restantes cards da admin; substituição de `<dl>/<dt>/<dd>` por `.campo-grupo` com `<label>`; remoção do bloco `<style>` duplicado.

**Validação**
- `git diff --check` limpo. Templates compilados com Jinja2 e renderizados com contexto mock do Flask; todas as verificações de presença/ausência de classes e elementos passaram.

**Notas de deploy**
- Sem alteração de esquema nem migração. CSS/JS dentro da imagem Docker do serviço `pipe`.
- Home server: `git pull`; `docker compose up -d --build pipe` (apenas o serviço `pipe`).
- PythonAnywhere: `git pull` + Reload da aplicação web.

---

## [v1.8.69] — 2026-12-16
Refatoração de apresentação da interface de Tarefas Agendadas (listagem e detalhe).

**Alterado**
- `app/templates/admin/tarefas_agendadas/index.html`: nome legível da tarefa + identificador técnico secundário; categorias com acento (Sistema, Negócio, Notificações, fallback para o original); agendamento legível PT-PT (dias por extenso, intervalos só quando exatos, cron como fallback); próximo estado + data/hora separados; badges de autorização e estado operacional; avisos de sistema como badge + nota única por página; ações agrupadas sem sobreposição; `confirm()`, CSRF, `motivo` e `versao_esperada` inalterados.
- `app/templates/admin/tarefas_agendadas/detalhe.html`: título com nome legível; identificador técnico secundário (sem linhas redundantes); pares rótulo/valor consistentes (`.campo-info`); badges para autorização, estado operacional, estado do agendamento e Activa; versão discreta; blocos de ação separados (cada qual com seu motivo, texto do efeito e estilo coerente com a gravidade); formulários independentes mantidos; "Voltar à listagem" fora do bloco de ações; auditoria com colunas dimensionadas, textos longos a quebrar, estado vazio claro e badges de resultado.
- `app/static/css/pipe.css`: larguras de coluna da tabela (7 colunas, soma 100% — corrigiu sobreposição de cabeçalhos e ações); badges, `.btn-perigo`, `.campo-info-*`, `.bloco-acao`, `.navegacao-voltar`, `.nota-sistema-pagina`, `.proxima-data`; cartões empilhados em mobile (≤640 px); tabela de auditoria responsiva. Sem cores novas.
- `app/admin/tarefas_agendadas.py`: acrescento chaves de contexto somente-leitura (`agendamento_tipo`, `agendamento_parametros`) e filtro Jinja2 `zero2` (sem alterar chaves existentes nem rotas/serviços/modelos/contratos).
- `app/static/sw.js`: cache `pipe-v7` → `pipe-v8`; `app/templates/base.html`: cache-buster CSS `v=11` → `v=12`.

**Validação**
- `tests/test_tarefas_agendadas.py`: **69 passed, 0 failed** (63 originais + 6 novos de regressão). `git diff --check` limpo.
- Suíte completa: 1554 passed, 26 failed (preexistentes em `test_assistente_combustiveis.py` e `test_convites_email.py`), 1 skipped.

**Notas de deploy**
- Sem alteração de esquema nem migração. CSS e JS dentro da imagem Docker do serviço `pipe`.
- Home server: `git pull`; `docker compose up -d --build pipe` (apenas o serviço `pipe`; worker não precisa de rebuild).
- **Pendente:** validação visual real em browser (360/768/1280 px, tema claro e escuro).

## [v1.8.68] — 2026-12-16
Ativação das tasks programadas do Task Scheduler no home server.

**Adicionado**
- Tarefas de negócio e notificações activadas: `combustiveis` (categoria `negocio`), `euromilhoes` e `pipeline_manha` (categoria `notificacoes`).
- Barreira global `PIPE_TASKS_ARMADO` passada de `"0"` para `"1"` exclusivamente no serviço `pipe-worker` do `docker-compose.yml` (a aplicação web `pipe` mantém o default `"0"`).
- Autorização individual `task_queue.autorizacao` passada de `bloqueada` para `autorizada` para as três tarefas, via `app.tasks.authorization.autorizar_tarefa()` + commit na BD `instance/tasks.db`.
- Tarefas de sistema (`backup_bd` às 03:00, `backup_tasks_db` às 03:30) continuam a executar normalmente.

**Validação**
- Execução real dentro do container `pipe-worker`: `combustiveis`, `euromilhoes` e `pipeline_manha` com `estado='sucesso'` em `task_execution`.
- `backup_bd` e `backup_tasks_db` continuam a executar diariamente com integridade `ok`, restauro `ok` e `valido=1`.
- Testes do módulo `tasks`: **458 passed, 0 failed**. Suíte completa: **1546 passed, 28 failed** (preexistentes), 1 skipped. `git diff --check` limpo.

**Notas de deploy**
- Sem alteração de esquema nem migração. Alteração apenas no `docker-compose.yml` do home server (local, não rastreado) e registos na BD `tasks.db` (não rastreada).
- Backups pré-ativação guardados em `/home/felipejn/backup_ativacao_tasks/`.

## [v1.8.67] — 2026-12-16
Merge da funcionalidade "Arquivar, Reactivar e Eliminar produtos" do Inventário em `main`.

## [v1.8.66] — 2026-12-15
Remove autofoco do input de busca no Stock (não abre teclado no telemóvel ao carregar).

**Alterado**
- `app/templates/inventario/stock.html`: removido o atributo `autofocus` do `<input id="q">` da pesquisa de produtos, evitando que o teclado abra automaticamente em mobile.

**Validação**
- Suite do Inventário: **474 passed, 0 failed**; `git diff --check` limpo.

## [v1.8.65] — 2026-12-15
Arquivar, Reactivar e Eliminar produtos no módulo Inventário.

**Adicionado**
- Rotas `GET/POST /inventario/produtos/<id>/arquivar`, `/reactivar` e `/eliminar` com confirmação por página própria, CSRF, rate limit 10/min em POST e isolamento por utilizador (404 para produto alheio).
- `tem_movimentos_produto()` nos serviços; eliminar só aparece sem movimentos; confirmação de eliminação permanente.
- Arquivar permite stock > 0 e mostra o stock restante; variantes mantêm o estado (estado do produto governa, sem arquivo em massa).
- Listagem de produtos activa por defeito; arquivados só com filtro explícito e badge “Arquivado”.
- Badge “Arquivado” no Histórico Global; movimentos de produtos arquivados mantêm-se visíveis.
- Arquivados excluídos de Receber, Entregar, Stock (todos os filtros), contagens do Início e seleções do Histórico; movimentos bloqueados para produto arquivado.
- Variantes de produto arquivado em leitura (sem editar/arquivar/reactivar/registar movimento).
- Testes: `tests/test_inventario_produtos_arquivo.py`, `tests/test_inventario_produto_acoes_routes.py`, `tests/test_inventario_arquivados_exclusao.py` novos; actualizações em `tests/test_inventario_historico_global.py`, `tests/test_inventario_routes.py`, `tests/test_inventario_services.py` e `tests/test_inventario_variantes_form.py`.

**Validação**
- Suite do Inventário: **474 passed, 0 failed**; `git diff --check` limpo.

**Notas de deploy**
- Sem alterações de esquema nem migração.
- Home server: `docker tag pipe:web pipe:web-20261215-pre-deploy`; `git pull`; `docker compose up -d --build pipe`.
- Rollback: repor o commit anterior aprovado e reapontar a imagem anterior; `docker compose up -d --no-deps --force-recreate pipe`.
- PythonAnywhere: `git pull` + Reload da aplicação web.

## [v1.8.64] — 2026-12-15
Concluído o refactor do frontend do Inventário (Lotes A, B e C).

**Adicionado**
- Lote A: base visual dos controlos do Inventário com alvos de toque de pelo menos 44 px, foco visível e estados desactivados coerentes; formatação numérica PT-PT centralizada com `_fmt_quantidade`/filtro `quantidade` (vírgula decimal e sem zeros finais supérfluos), `_fmt_quantidade_input` (ponto decimal para `value` de inputs) e `_fmt_valor`/filtro `valor` (custos a 4 casas e preços a 2 casas com vírgula).
- Lote B: listagem de variantes com tabela em desktop (>=700 px) e cartões em mobile (<=699 px), omissão de atributos vazios, SKU secundário sem quebra e acções acessíveis; navegação inferior mobile compacta (Início, Stock, Histórico, Produtos) com estado activo/`aria-current` e `env(safe-area-inset-bottom)`, preservando a navegação desktop com Categorias em Configuração.
- Lote C: bloqueio de entrega sem stock no servidor e na UI, com razão explícita; lista de Stock e pesquisa de Entrega mostram “Sem stock”/estado bloqueado e desactivam a entrega; receber continua permitido; cartão “em falta” do Início abre `/inventario/stock?filtro=esgotados` e “quase a acabar” abre o filtro `baixo`; coerência entre contagem e filtro de esgotados.
- Testes estruturais/de regressão em `tests/test_inventario_mobile.py` e `tests/test_inventario_sem_stock.py` (novos), além de actualizações em `tests/test_inventario_operacoes.py`, `tests/test_inventario_variantes.py`, `tests/test_inventario_movimentos_routes.py`, `tests/test_inventario_routes.py` e `tests/test_inventario_stock.py`.

**Corrigido**
- Link Início da navegação mantém classe condicional `activo` e `aria-current="page"`, incluindo no ecrã inicial.
- Formulários de operação/correção deixam de converter ponto decimal em vírgula no `value` dos inputs; texto apresentado mantém vírgula PT-PT.
- Estados de stock esgotado passam a usar tokens de tema, sem opacidade global nem cor fixa.

**Validação**
- Suite do Inventário em worktree limpo do HEAD `4e7eb31`: **433 passed, 3251 warnings** (61,22 s), 0 failed.
- Verificação pré-deploy: branch local sem upstream, único remoto `origin`; Categorias alcançável em mobile por Início → Configuração → Gerir categorias e Produtos → Gerir categorias; barra inferior com reserva de `4.5rem + safe-area` no body; cache actual `?v=11`/`pipe-v7` superior ao anterior `?v=8`/`pipe-v4` de `a087374`.
- Validação visual em browser real a 380 px/contraste/safe area não executada por falta de browser headless; checklist manual incluído no relatório.
- Relatórios: `docs/historico/RELATORIO_REFACTOR_FRONTEND_INVENTARIO_LOTES_ABC.md` e `docs/historico/VERIFICACAO_PRE_DEPLOY_REFACTOR_INVENTARIO_4e7eb31.md`.

**Notas de deploy**
- Sem alterações de esquema, migrações, dependências ou `.env`.
- Branch `refactor/inventario-frontend` publicada no remoto `origin` (com upstream), não integrada em `main`; deploy não executado.
- Home server: antes de actualizar, preservar a imagem actual (`docker tag pipe:web pipe:web-<AAAAMMDD>-pre-deploy`); confirmar o clone/remoto no servidor, actualizar o checkout com `git pull` e reconstruir com `docker compose up -d --build pipe`; confirmar com `docker compose ps` e logs.
- Rollback: repor o commit anterior aprovado no checkout e reapontar a imagem anterior etiquetada (`docker tag pipe:web-<AAAAMMDD>-pre-deploy pipe:web`), recriando sem rebuild com `docker compose up -d --no-deps --force-recreate pipe`.
- PythonAnywhere (histórico): `git pull` + Reload da aplicação web; rollback repõe o commit anterior e faz novo Reload.

---

## Desenvolvimento do módulo Inventário — 2026-12-08

**Fundação de dados**
- Criados os modelos Categoria, Produto, Variante e Movimento, bem como a tabela técnica persistente da sequência de SKU.
- Integridade referencial e isolamento por utilizador com FKs compostas; índices únicos parciais cobrem as quatro combinações de tamanho/cor, incluindo valores NULL, e constraints validam os dados.
- Custos, preços, quantidades e stock mínimo são armazenados como inteiros escalados e expostos como `Decimal`; valores inválidos, floats e precisão excessiva são rejeitados.
- Migration criada e testada numa base de dados isolada; testes específicos cobrem modelos, integridade e decimais.
- Listener SQLite limitado à engine principal da aplicação; configuração própria da BD de tarefas preservada. Fixture de Euromilhões corrigida para criar os utilizadores referenciados.

## [v1.8.62] — 2026-12-13
Concluída a Etapa 6 do módulo Inventário: gestão de movimentos de stock.

**Adicionado**
- Rota única `GET/POST /inventario/variantes/<id>/movimentos` (`movimento_regista`) em `app/inventario/routes.py`, com `@login_required`, proteção por módulo ativo, rate limit 10/min em POST, validação de propriedade da variante e isolamento por utilizador (404 para alheios/inexistentes), despacho por `MovimentoForm.tipo` para entrada, saída e ajuste (sentido aumentar/diminuir).
- Rota `GET /inventario/variantes/<id>/movimentos/historico` em `app/inventario/routes.py`, com paginação, filtros por tipo, motivo e intervalo de datas, ordenação descendente por data, stock atual apresentado claramente distinguido do histórico.
- Função `listar_movimentos()` em `app/inventario/services.py`, com DTO `MovimentoDTO`, paginação, filtros, isolamento por utilizador e variantes arquivadas admissíveis na consulta.
- Template `movimento_form.html` (novo): formulário único com campo tipo (entrada/saída/ajuste), quantidade, motivo, nota e data do movimento, com sentido condicional para ajustes.
- Template `movimentos.html` (novo): lista de movimentos com paginação, filtros, stock atual destacado e separação clara entre stock atual e histórico.
- Coluna "Registar movimento" em `app/templates/inventario/variantes.html`, visível apenas quando variante e produto estão ambos activos; ações existentes (Editar/Arquivar/Reactivar) preservadas, "Registar movimento" é adicional, não substitutiva; link "Ver histórico" permanece para todas as variantes.
- Regras de validação: stock nunca negativo dentro de `BEGIN IMMEDIATE`, movimentos imutáveis (sem edição/eliminação via UI), rejeição de `StockInsuficiente`, `ConflitoConcorrencia` e restantes exceções sem movimentos parciais, bloqueio de registo para produtos e variantes arquivados.
- Testes em `tests/test_inventario_movimentos_services.py` e `tests/test_inventario_movimentos_routes.py` (novos).

**Validação**
- Suite do Inventário: 344 passed, 0 failed, sem regressões.
- Suite completa do projeto: 1418 passed, 26 failed (preexistentes: 25 em `test_assistente_combustiveis.py`, 1 em `test_convites_email.py`), 1 skipped.
- `python3 -m py_compile` e `git diff --check` sem erros.

**Notas de deploy**
- Não há alteração de esquema nem migração nova para a Etapa 6. A migration `99dac0140595` da fundação do Inventário continua por aplicar em produção.
- PythonAnywhere: `git pull` + Reload da aplicação web.
- Home server: `git pull` + `docker compose up -d --build pipe`.

---

## [v1.8.63] — 2026-12-14 (não publicado — implementação local na branch `feature/fase-4-1-historico-global`)
Concluída a Fase 4.1 do módulo Inventário: página de histórico global de movimentos.

**Adicionado**
- `HistoricoGlobalDTO` em `app/inventario/services.py` — DTO próprio (separado de `MovimentoDTO`, intacto) com id, data/hora, tipo, sentido, quantidade, motivo, nota e contexto do produto/variante (id, nome, SKU, tamanho, cor, unidade).
- `listar_movimentos_global()` em `app/inventario/services.py` — SELECT explícito de `InventarioMovimento`, `InventarioVariante` e `InventarioProduto` com JOINs, filtros por termo, produto, variante, tipo, motivo e intervalo de datas (`data_de` inclusivo, `data_ate` com limite superior exclusivo, +1 minuto para cobrir todo o minuto do `datetime-local`), paginação (máx. 100 registos/página), ordenação determinística (data descendente, depois ID descendente) e contagem total respeitando os filtros.
- `_to_historico_global_dto()` — constrói o DTO a partir do tuplo `(movimento, variante, produto)`.
- `listar_variantes_para_filtro()` em `app/inventario/services.py` — variantes activas e não arquivadas de produtos activos, ordenadas por produto e SKU, para o select de filtro.
- `HistoricoFiltrosForm` em `app/inventario/forms.py` — 9 campos (pesquisa, produto, variante, tipo, motivo, data de início, data de fim, página, por página) com validação de parâmetros.
- Rota `GET /inventario/historico` em `app/inventario/routes.py` — protegida por `@login_required` e pelo `before_request` do módulo inventário; integra o formulário, o serviço e os selects de filtro; trata parâmetros inválidos com flash de erro.
- Template `app/templates/inventario/historico.html` (novo) — pesquisa, filtros avançados colapsáveis, tabela de resultados, paginação preservando todos os filtros e estados vazios ("Sem movimentos" / "Sem resultados").
- `render_movimento_global_linha()` em `app/templates/inventario/_componentes.html` — macro de linha da tabela com data/hora, produto (liga ao histórico individual da variante), variante (SKU + tamanho/cor), tipo, sentido, quantidade formatada, motivo e nota.
- «Histórico» adicionado à navegação diária (`app/templates/inventario/_navegacao.html`) entre «Stock» e «Produtos», destacado quando activo.
- Testes em `tests/test_inventario_historico_global.py` (novo): 20 testes cobrindo autenticação, permissões, filtros, datas, paginação, ordenação, isolamento entre utilizadores, parâmetros inválidos, destaque da navegação, construção do DTO, contagem com filtros, isolamento de variante alheia, preservação de filtros na paginação e limite superior exclusivo de `data_ate`.

**Validação**
- 20 testes novos aprovados.
- Suite do Inventário: 415 passed, 0 failed (395 da base + 20 novos), sem regressões.
- `python3 -m py_compile` e `git diff --check` sem erros.

**Notas de deploy**
- Não há alteração de esquema nem migração nova para a Fase 4.1. A migration `99dac0140595` da fundação do Inventário **já está aplicada em produção no home server** e é a revisão actual.
- Implementação local na branch `feature/fase-4-1-historico-global`; sem commit, push, deploy nem migração executados até autorização explícita.
- Fase 4.2 ainda por planear.

---

## [v1.8.61] — 2026-12-12
Concluída a Etapa 5 do módulo Inventário: gestão de variantes e SKUs.

## [v1.8.60] — 2026-12-11
Concluída a Tarefa 4 do módulo Inventário: gestão de categorias e produtos.

**Adicionado**
- Blueprint do Inventário integrado na aplicação e na Loja de Módulos, com acesso condicionado à autenticação e ativação do módulo.
- Gestão de categorias e pesquisa/listagem de produtos por nome, categoria e estado, com isolamento por utilizador.
- Consulta individual e interfaces/rotas de criação e edição de produtos, reutilizando serviços e formulários existentes.
- Templates de categorias e produtos, navegação e estilos mobile-first compatíveis com os temas existentes.

**Notas de deploy**
- A migration da fundação do Inventário continua por aplicar em produção. Antes de disponibilizar o módulo, rever e aplicar a migration através do procedimento Flask-Migrate, com backup e verificações de esquema.
- Após a migration: PythonAnywhere — `git pull` + Reload; home server — `git pull` + `docker compose up -d --build pipe`.

## [v1.8.59] — 2026-12-09
Concluída a Tarefa 3 do módulo Inventário: formulários WTForms, sem rotas ou interface.

**Adicionado**
- `CategoriaForm`, `ProdutoForm`, `VarianteForm`, `MovimentoForm` e `VarianteLoteForm` em `app/inventario/forms.py`, com CSRF através de `FlaskForm`.
- Validação de nomes e limites de colunas; descrição do produto até 2.000 caracteres; custos, preços, stock mínimo e quantidades em `Decimal`, com precisão exacta e limites de sinal.
- Validação dos tipos, motivos e sentido condicional dos movimentos; `data_movimento` opcional com default UTC aplicado pelo serviço quando vazio.
- Formulário de lote com eixos de tamanho/cor em `FieldList`, até 10 valores por eixo (100 combinações), rejeitando excesso sem truncagem. SKU vazio fica `None` para criação automática; a futura rota de edição deve omitir a chave `sku` quando vazia para preservar o SKU existente.
- Testes em `tests/test_inventario_forms.py`, incluindo limites de texto, decimais, CSRF, data do movimento, SKU vazio e eixos de lote.

**Validação**
- Testes focados dos formulários: 71 passaram, 72 avisos.
- Suite integrada do Inventário (formulários, modelos, integridade, decimais e serviços): 128 passaram, 550 avisos.
- `python3 -m py_compile` e `git diff --check` sem erros. Os avisos são de APIs/dependências existentes (`Query.get()`, `datetime.utcnow()`) e cache pytest sem permissões de escrita.

**Notas de deploy**
- Sem alterações de esquema ou dependências; não executar migration.
- PythonAnywhere: `git pull` + Reload da aplicação web.
- Home server: `git pull` + `docker compose up -d --build pipe`.

## [v1.8.58] — 2026-12-09
Concluídas as Tarefas 1 e 2 do módulo Inventário: fundação de dados e camada de serviços, sem rotas ou interface.

**Adicionado**
- Serviços de domínio para criar, listar, editar, arquivar, reactivar e eliminar categorias, produtos e variantes, com isolamento por `user_id` e validação das relações.
- Geração de SKU `SPZ-` transaccional e persistente, criação de variantes em lote atómica e preservação da sequência após eliminações.
- Registo de entradas, saídas e ajustes de stock; agregações com inteiros escalados e `Decimal`; movimentos imutáveis e arquivo quando existe histórico.
- Timeout SQLite de cinco segundos na engine funcional principal, sem alterar a engine separada de tarefas.
- Relatórios técnicos da Tarefa 2 e da auditoria, incluindo limites de cobertura e reconciliação inconclusiva dos resultados históricos da suite completa.

**Validação**
- Testes focados do Inventário — 57 passaram (serviços, modelos, integridade e decimais); 479 avisos.
- A suite completa final comunicada no relatório da Tarefa 2 foi 1.129 aprovados, 28 falhados e 1 ignorado. A execução anterior registada na revisão da Tarefa 1 foi 1.100/29/1; sem outputs brutos, não é possível determinar a origem da diferença.
- Auditoria técnica aprovada com ressalvas: clarificar a aceitação de SKU manual igual a `proximo_numero` e ampliar testes de limites e concorrência.
- Sem alterações de esquema nesta tarefa; a migration `99dac0140595` continua por aplicar em produção.

**Notas de deploy**
- PythonAnywhere: `git pull` e Reload da aplicação web.
- Home server: `git pull` e `docker compose up -d --build pipe`.
- Não executar migration para esta entrega.

## [v1.8.57] — 2026-12-08
Correções de deploy no home server e job automático de backup da tasks.db.

**Adicionado**
- Backup automático da BD `tasks.db`: novo job independente `backup_tasks_db` (categoria `sistema`, diário às 03:30 em `Europe/Lisbon`) com retenção GFS própria (7 diários, 4 semanais, 6 meses), isolada da retenção de `pipe.db`.
- Nomenclatura de ficheiro genérica multi-prefixo (`pipe-*` e `tasks-*`), restringida por `PADRAO_FICHEIRO_GENERICO`.
- Configuração dedicada: `PIPE_BACKUP_TASKS_DB_PATH`, `PIPE_BACKUP_TASKS_DIR` e limites associados.
- CLI unificado em `scripts/backup_bd.py` com `--origem pipe|tasks`.
- Diretório isolado `/app/backups/tasks` (subdiretório do volume persistente), suporte a SQLite WAL.
- 69 testes novos; existentes continuam a passar.

**Alterado**
- `app/tasks/models.py`: acrescido `from __future__ import annotations` após o docstring do módulo (PEP 563), resolvendo `NameError` na referência avançada `TaskQueue` que impedia o arranque do worker na imagem rebuildada. `models.__doc__` preservado.
- `docker-compose.yml`: define imagens distintas `pipe:web` e `pipe:worker` por serviço, permitindo build/rollback independentes no home server. Não afeta o PythonAnywhere.

**Validação**
- 69 testes novos + existentes passam. Rollback simples: `git revert` + `docker compose restart pipe-worker`.

**Notas de deploy**
- No home server, `docker compose up -d --build pipe-worker` e confirmar com `docker compose ps` e `docker compose logs --tail=100 pipe-worker`. Sem alteração à BD funcional `pipe.db` nem ao PythonAnywhere.

---

## [v1.8.56] — 2026-12-07
Concluída a Fase 2 do PIPE (Blocos 4.0 a 4.4): gestão dinâmica de agendamentos com interface administrativa completa.

**Adicionado**
- Bloco 4.0: `versao_esperada` optimistic concurrency em `configurar_config()`, `configurar_agendamento()`, `repor_configuracao()`; sentinela `_NAO_ENVIADO`; guardião atómico na escrita; rollback completo incluindo auditoria em conflito; distinguir colisão de PK de outros `IntegrityError`.
- Bloco 4.1: listagem = união registry ∪ task_config ∪ TaskQueue (sem duplicados, órfãos preservados); detail funciona para tarefa registada sem TaskQueue; cálculo local da próxima execução (Europe/Lisbon); quatro estados desativada/sem_agendamento/invalida/agendada; sem novos POST endpoints. Correção: `_carregar_registry()` propaga falhas.
- Bloco 4.2: POST `/admin/tarefas-agendadas/<task_id>/configurar` reutilizando blueprint existente; `@login_required` + `@admin_required`; CSRF global; validar `versao_esperada` como inteiro não negativo (rejeitar booleans, floats, negativos, vazio, não-dígitos); passar versão para `configurar_agendamento(..., versao_esperada=...)`; persistir exclusivamente via serviço; `ValueError` não perde config anterior; `motivo` opcional.
- Bloco 4.3: POST `/admin/tarefas-agendadas/<task_id>/repor`; `@login_required` + `@admin_required`; CSRF global; `versao_esperada` via `_parse_versao_esperada()`; `motivo` obrigatório (non-empty após `strip()`); persistir exclusivamente via `repor_configuracao()`; passar `current_user.username`, `origem='web'`, `motivo`, versão; `ValueError` → flash+redirect (config intacta); erros inesperados → rollback+raise; sucesso → flash+redirect para detalhe; tarefas não no registry → redirect para listar; `_garante_registro_task_queue()` cria linha com `autorizacao='bloqueada'`/`estado_operacional='ocioso'` se faltar, nunca altera existentes.
- Bloco 4.4: interface de gestão dinâmica de agendamentos; rota GET/POST `/configurar`; formulário com dois formulários HTML independentes (Guardar POST `/configurar` motivo opcional; Repor POST `/repor` motivo obrigatório); CSRF e `versao_esperada` próprios em cada; select de tipo sem predefinição quando não existe agendamento; campos dinâmicos por tipo via JS; erros de validação/conflito renderizam diretamente o template (sem redirect) preservando valores submetidos; conflito atualiza `versao_esperada` para a persistida e exige nova submissão explícita; `backup_bd` configurável sem alterar regras de execução/autorização; correção `ErroRegisto` antes de `ValueError` para não ser interpretado como conflito de versão.
- Novo template `app/templates/admin/tarefas_agendadas/configurar.html`.

**Validação**
- `tests/test_tarefas_agendadas.py`, `tests/test_tasks_agendamento.py`, `tests/test_tasks_models.py`: 136 passados (Blocos 4.0–4.4). 145 regressão combinada passados. `git diff --check` limpo.

**Notas de deploy**
- No PythonAnywhere, `git pull` + Reload da aplicação web.
- No home server, `git pull` + `docker compose up -d --build pipe` (CSS novo em `configurar.html`).
- Sem alterações de BD, migrações ou dependências. `PIPE_TASKS_ARMADO` inalterado.

---

## [v1.8.55] — 2026-12-06
Corrige sobreposição dos controlos na listagem de Tarefas Agendadas.

**Corrigido**
- A célula de acções da TaskQueue deixa de usar `flex` no elemento `<td>`; ligações e formulários são apresentados em sequência e os textos longos podem quebrar linha.
- Removidas regras responsivas duplicadas e fora do respectivo `@media`.

**Validação**
- `tests/test_tarefas_agendadas.py`: 22 passaram. `git diff --check` limpo. Avisos de depreciação existentes; o pytest não conseguiu escrever na cache local.

**Notas de deploy**
- Sem alterações de BD ou dependências. No home server, executar `git pull` e `docker compose up -d --build pipe`; confirmar com `docker compose ps` e consultar os logs de `pipe`.

---

## [v1.8.54] — 2026-12-02
Concluída a Etapa B do plano de ativação: backup automático ativado e validado no home server.

**Alterado**
- `app/tasks/executor.py` (commit 4c840fb, Etapa A): exceção de categoria `sistema` no bloqueio de `PIPE_TASKS_ARMADO=0`.
- Imagem Docker `pipe:latest` reconstruída e contentor `pipe-worker` recriado com a nova imagem. O contentor `pipe` (aplicação web) não foi reiniciado.
- Primeiro backup real executado através do `Executor.executar("backup_bd")`: `pipe-20261202T205333Z-f3d9541d.db` (987 136 bytes) em `/opt/pipe/backups/`. `integrity_check: ok`, SHA-256 validado, restauro testado com sucesso, registado em `backup_registo` com `estado_criacao=sucesso`, `valido=1`.

**Validação**
- Ficheiro de backup com nomenclatura estrita `pipe-YYYYmmddTHHMMSSZ-<hex8>.db`.
- `PRAGMA integrity_check` devolve `ok`. SHA-256: `6ed83dd34bceae546ca9d124f96d58f4f546e0aef5b45c505ba6ed23e9e489b4`.
- Registo em `backup_registo`: `estado_criacao=sucesso`, `integridade=ok`, `restauro=ok`, `valido=1`, `retencao=executada`.
- Backups antigos preservados (3 ignorados, 0 eliminados). Nenhuma migração executada.

**Notas de deploy**
- `PIPE_TASKS_ARMADO` mantido a `"0"`. Apenas a categoria `sistema` executa; `negocio` e `notificacoes` continuam bloqueadas.
- Sem alteração a `docker-compose.yml`, `.env`, `Dockerfile` nem configurações do Ubuntu.
- No home server, aplicar `docker build -t pipe:latest .` e `docker compose up -d --no-deps --force-recreate pipe-worker` para atualizar o worker.

## [v1.8.53] — 2026-12-02
Execução independente de tarefas de sistema com PIPE_TASKS_ARMADO=0.

**Alterado**
- `app/tasks/executor.py`: `Executor.executar()` obtém o `spec` da tarefa antes da verificação de armamento e exime a categoria `sistema` do bloqueio; `negocio` e `notificacoes` continuam bloqueadas quando `PIPE_TASKS_ARMADO=0`. Com `PIPE_TASKS_ARMADO=1`, todas as categorias executam (comportamento inalterado).

**Validação**
- 7 testes novos em `tests/test_tasks_executor.py` (barreira de segurança por categoria) e 1 teste atualizado em `tests/test_tasks_backup.py`.
- Suite completa de `tests/test_tasks_*.py`: 148 passaram, sem regressões. `git diff --check` limpo.
- Executado sem tocar em bases de dados de produção, contentores, serviços nem variáveis de ambiente.

**Notas de deploy**
- Sem alteração de BD nem de dependências. `PIPE_TASKS_ARMADO` mantém-se a `"0"`; não é necessário alterar `docker-compose.yml` nem `.env`. No PythonAnywhere, após push, `git pull` basta.

## [v1.8.52] — 2026-12-02
Otimização da tarefa Euromilhões: validação prévia local para evitar chamadas desnecessárias à API externa, recuperação de sorteios anteriores pendentes e reutilização de resultados guardados.

**Alterado**
- `app/tasks/jobs/euromilhoes.py`: acrescidas funções `_existe_trabalho_pendente()` e `_datas_sorteio_pendentes()` que cruzam `Jogo.data_sorteio <= hoje` (BD funcional) com `EuromilhoesSorteio` (tasks.db) antes de qualquer chamada à API. `executar_euromilhoes()` passa a avaliar cada sorteio independentemente, de modo que um sorteio de hoje concluído, com lease ativa ou com `proxima_consulta` no futuro não bloqueie o processamento de sorteios anteriores pendentes. Resultados guardados são reutilizados sem nova consulta à API. Quando pelo menos um sorteio necessita de resultados, `obter_todos_sorteios()` é chamado uma única vez.
- `tests/test_tasks_euromilhoes.py`: 15 testes novos cobrindo os 11 cenários de validação prévia mais 4 cenários de independência entre datas de sorteio.

**Validação**
- Testes de `tests/test_tasks_euromilhoes.py`: 31 passaram (16 existentes + 15 novos).
- Testes de infraestrutura de tasks (`test_tasks_models.py`, `test_tasks_executor.py`, `test_tasks_pedidos.py`, `test_tasks_registry.py`, `test_tasks_runtime.py`, `test_tasks_schedules.py`): 101 passaram.
- Suite completa: 670 passaram, 26 falharam e 3 ignorados — as 26 falhas são preexistentes (25 em `test_assistente_combustiveis.py` e 1 em `test_convites_email.py`), sem regressões novas. `git diff --check` limpo.
- Executado em contentor sobre cópia temporária sem `.env`, `instance` ou BD de produção. Chamadas externas e notificações mockadas. Não foram executadas tarefas reais nem enviadas notificações.

**Notas de deploy**
- Sem alteração à BD funcional `pipe.db`; não há novas tabelas nem migrações. No PythonAnywhere, após push, `git pull` basta. O worker mantém-se desarmado por padrão (`PIPE_TASKS_ARMADO=0`).

---

## [v1.8.50] — 2026-12-02
Concluída a Etapa 4: backups consistentes, verificados e com retenção da BD funcional, mantendo o worker desarmado e o PythonAnywhere como único executor real.

**Adicionado**
- `app/services/backup_service.py`: cópia com `sqlite3.Connection.backup()` e origem aberta em `mode=ro`, sem `shutil.copy2` sobre a BD activa e sem mudar `journal_mode`. Lock exclusivo por diretório, temporário `0640` promovido atomicamente (`os.link`) apenas depois de `PRAGMA integrity_check` e SHA-256; qualquer falha remove o temporário e nunca deixa um backup parcial válido. Nomes estritos `pipe-YYYYmmddTHHMMSSZ-<hex8>.db`.
- Teste de restauro em cada backup diário: o ficheiro é materializado como BD independente num diretório temporário, reaberto em leitura, validado por `integrity_check`/SHA e confrontado com as tabelas esperadas; a área temporária é sempre removida. Não corre migrações nem arranca a aplicação.
- Retenção GFS de 14 diários, 8 semanas e 12 meses, independente da criação, com `dry_run`. Só considera registos válidos com ficheiro presente e SHA confirmado, preserva sempre o backup mais recente e nunca elimina ficheiros sem registo, fora do padrão, inválidos ou com SHA divergente.
- Tarefa `backup_bd` (`app/tasks/jobs/backup_bd.py`): diária às 03:00 em `Europe/Lisbon`, categoria `sistema`, timeout de 600 s e uma tentativa. Regista o resultado completo na nova tabela `backup_registo` em `tasks.db` (o limite de 2000 caracteres de `task_execution.mensagem` não serve para diagnóstico) e só aplica a retenção depois de um backup válido; uma falha de retenção fica registada sem invalidar o backup.
- `scripts/backup_bd.py` mantém o comando e o destino legado (`instance/backups`), passa a delegar no serviço, ganha `--verificar`/`--sem-restauro` e códigos de saída, e nunca elimina ficheiros nem escreve em `tasks.db`.
- `config.py` e `.env.example`: `PIPE_BACKUP_DIR`, `PIPE_BACKUP_DB_PATH`, `PIPE_BACKUP_DIARIOS/SEMANAS/MESES`, `PIPE_BACKUP_ESPACO_MINIMO_MB` e `PIPE_BACKUP_TIMEOUT_S`; nos testes, o destino é um diretório temporário.
- 47 testes novos: serviço, restauro, retenção, CLI de compatibilidade e integração com registry/executor/esquema.

**Validação**
- Testes focados: 47 passaram. Suite completa: 647 passaram, 25 falharam e 3 foram ignorados, contra o baseline de 600/25/3; as 25 falhas são as conhecidas de `tests/test_assistente_combustiveis.py`, sem regressões novas. `git diff --check` limpo.
- Execução em contentor sobre cópia temporária sem `.env`, `instance` ou BD de produção, com chave fictícia para Meteorologia. `pipe.db` mantém 958 464 bytes, integridade `ok` e 28 tabelas; `tasks.db` não foi criado; os dois backups antigos de `/opt/pipe/backups` ficaram intactos. Não se executaram backups nem restauros reais e o worker não foi activado.

**Notas de deploy**
- No PythonAnywhere, após push, `git pull` basta: não há migração nem alteração à BD funcional, e as tabelas novas são criadas em `tasks.db` na primeira utilização. A scheduled task mantém-se como está.
- No home server, a configuração Compose local (não rastreada) passou a montar `/opt/pipe/backups:/app/backups` e a definir `PIPE_BACKUP_DIR=/app/backups` no `pipe-worker`. Aplicar com `docker compose up -d --build pipe-worker` e confirmar com `docker compose ps` e `docker compose logs --tail=100 pipe-worker`. `PIPE_TASKS_ARMADO=0` mantém-se e não houve deploy nem corte operacional.
- Fica por planear uma segunda cópia cifrada fora do home server (por exemplo `restic` para armazenamento S3-compatible, com retenção e prova de restauro periódica).

---

## [v1.8.49] — 2026-12-01
Concluída a Etapa 3 do sistema modular de tarefas, mantendo o worker desarmado e o PythonAnywhere como único executor real.

**Adicionado**
- Jobs `euromilhoes`, `combustiveis` e `pipeline_manha`, com agendamentos em `Europe/Lisbon`. A pipeline serial preserva a ordem Resumo Diário → Tarefas → Calendário, a passagem de `recebidos` e o registo de falhas parciais.
- Estado do sorteio e entregas individuais por utilizador/canal nas tabelas `euromilhoes_sorteios` e `euromilhoes_entregas`, exclusivamente em `tasks.db`. A consulta repete-se a cada 15 minutos entre 07:00 e 19:00; as entregas têm lease concorrente, retoma após reinício e máximo de três tentativas com intervalos de 5 e 30 minutos.
- Rotinas de avisos de Tarefas e Calendário extraídas para `app/tasks/jobs/notificacoes.py`; `scripts/pipe_tasks.py` mantém ponto de entrada, parâmetros e wrappers compatíveis.
- Contexto Flask propagado à thread do executor e descoberta do registry resiliente a reposições do registo.

**Validação**
- Testes focados de jobs, runtime, registry e compatibilidade legada: 64 passaram. Suite completa: 600 passaram, 25 falharam e 3 foram ignorados. As 25 falhas são as conhecidas de `tests/test_assistente_combustiveis.py`, sem regressões novas.
- Concorrência da lease, retoma de lease expirada, retries por canal, canais confirmados, falha após aceitação externa e antes da confirmação local, janela de resultados e pipeline parcial cobertos por testes. `compileall` e `git diff --check` limpos.
- Testes executados em contentor numa cópia temporária sem `.env`, `instance` ou BD de produção; chamadas externas e notificações mockadas. Não foram executadas tarefas reais.

**Notas de deploy**
- Sem migração ou alteração à BD funcional `pipe.db`; as novas tabelas são criadas na BD própria `tasks.db`. No PythonAnywhere, após push, `git pull` basta para o script agendado usar os módulos novos; não alterar nem desactivar a scheduled task. Não foi feito deploy nem corte operacional.
- Para uma futura instalação do worker no home server, a configuração Compose local terá de incluir os serviços `pipe` e `pipe-worker`; executar `docker compose up -d --build pipe pipe-worker` e verificar `docker compose ps` e `docker compose logs --tail=100 pipe-worker`. Manter `PIPE_TASKS_ARMADO=0` até aprovação do procedimento de corte.

---

## [v1.8.48] — 2026-12-01
Implementada a Etapa 2 do sistema modular de tarefas: scheduler, worker independente e polling, mantidos desarmados.

**Adicionado**
- `app/tasks/scheduler.py`: `BlockingScheduler` APScheduler 3.x em `Europe/Lisbon`, agendamentos do registry e de `task_config`, com coalescência, uma instância por tarefa e tolerância explícita a atrasos.
- `app/tasks/polling.py`: consulta periódica da fila, claim atómico pelo executor e recuperação de pedidos com lease expirada. Pedidos permanecem pendentes se o executor estiver desarmado; contenção local não os marca como falhados.
- `app/tasks/worker.py`: processo `python -m app.tasks.worker`, heartbeat e encerramento controlado por sinais, fora do Gunicorn. O arranque evita o seed da BD funcional.
- `PIPE_TASKS_ARMADO=0` em `config.py` e `.env.example`; o worker fixa esse valor nesta etapa e o executor bloqueia a execução no ponto de entrada.
- Serviço `pipe-worker` acrescentado ao Compose local, com imagem partilhada, `.env`, volume `instance` partilhado, limites de recursos, reinício automático e sem portas.
- 12 testes de runtime para scheduler, polling, armamento, recuperação, heartbeat e encerramento.

**Validação**
- Testes de runtime: 12 passaram. Suite completa: 583 passaram, 25 falharam e 3 foram ignorados. Mantêm-se as 25 falhas conhecidas de `test_assistente_combustiveis.py`; a falha de Convites da baseline não se reproduziu.
- Testes executados numa cópia isolada sem `.env` nem `instance` real, com BD temporária; nenhuma tarefa de negócio foi executada. `git diff --check`, sintaxe Python e validação YAML do Compose passaram.
- Revisão de código sem problemas críticos ou importantes pendentes. Não houve migração ou alteração à BD funcional.

**Notas de deploy**
- O `docker-compose.yml` é local e não rastreado; a definição `pipe-worker` fica fora do commit e tem de estar presente na configuração Compose do servidor. Depois do `git pull`, executar `docker compose up -d --build pipe pipe-worker`; confirmar com `docker compose ps` e `docker compose logs --tail=100 pipe-worker`. `git pull` sozinho não basta. Manter `PIPE_TASKS_ARMADO=0`; a scheduled task do PythonAnywhere continua responsável pelas tarefas reais.

## [v1.8.47] — 2026-12-01
Criado o núcleo do sistema modular de tarefas agendadas (Etapa 1 de 3), ainda sem ligação à aplicação web nem ao `scripts/pipe_tasks.py`.

**Adicionado**
- Pacote `app/tasks/`: registo de tarefas por decorador `@task`, agendamentos `diario/semanal/mensal/intervalo/cron` validados pelo `CronTrigger` do APScheduler 3.11 (fuso `Europe/Lisbon`), persistência própria e executor.
- BD própria `instance/tasks.db`, independente da funcional: histórico de execuções (`task_execution`), configuração por tarefa (`task_config`), pedidos manuais (`task_pedido`) e heartbeat (`task_heartbeat`). Em ficheiros novos nasce em WAL com `busy_timeout=5000`; a `pipe.db` não é alterada.
- Executor com tentativas, timeout sem sobreposição (uma tentativa ainda activa impede retry e a execução fica `bloqueada`), reserva da chave de idempotência antes do corpo correr, claim atómico de pedidos com lease, recuperação de pedidos abandonados (até 3 tentativas) e reconciliação de execuções órfãs no arranque.
- `TASKS_DATABASE_URI` em `config.py` (produção `instance/tasks.db`, testes em memória); `APScheduler>=3.11,<4` em `requirements.txt`; novo `requirements-dev.txt` (só `pytest`, fora da imagem de produção).

**Validação**
- 77 testes novos (`tests/test_tasks_*.py`) aprovados a partir de TDD. Suite completa: 570 passaram, 26 falharam e 3 ignorados — as mesmas 26 falhas pré-existentes (25 em `test_assistente_combustiveis.py` e 1 em `test_convites_email.py`), sem regressões.
- Execução em contentor `python:3.12-slim` (o host não tem pip/venv). Nenhum teste criou ficheiros em `instance/`; a BD funcional ficou intocada.

**Notas de deploy**
- Sem migração da BD funcional. No servidor Ubuntu / PythonAnywhere: `git pull`, `pip install -r requirements.txt` (nova dependência APScheduler) e Reload — não instalar `requirements-dev.txt` em produção. Nada muda operacionalmente até a Etapa 2 ligar o scheduler; `scripts/pipe_tasks.py` continua a ser a única scheduled task.
- A activação de WAL em `pipe.db` não faz parte desta versão; quando necessária, será uma operação controlada com backup e verificação prévios.

---

## [v1.8.46] — 2026-12-01
Corrigidos os URLs API do módulo Passwords/Cofre, eliminando a barra duplicada antes de `/api/`.

**Corrigido**
- Os pedidos do gerador, do estado e operações do cofre, da listagem e da importação CSV usam os URLs gerados directamente pelas rotas Flask. As operações de edição e eliminação mantêm o ID dinâmico.
- Adicionado teste de regressão da página renderizada para os endpoints API e para a ausência de `/passwords//api/`.

**Validação**
- Verificação estática do template e `git diff --check` sem erros.
- Os testes pytest e a importação da aplicação não foram executados porque este ambiente não tem `pytest` nem Flask instalados.

**Notas de deploy**
- Sem alterações de BD ou dependências. No servidor Ubuntu, executar `git pull` e `docker compose up -d --build pipe` para reconstruir e actualizar o contentor; depois confirmar `/passwords/` através do URL de produção. Não foi feito deploy neste trabalho.

---

## [v1.8.45] — 2026-11-30
O Resumo Diário volta a ser redigido por LLM após a retirada dos modelos gratuitos configurados no OpenRouter.

**Corrigido**
- Todos os seis IDs da fila devolviam HTTP 404 — o período gratuito do `minimax/minimax-m3.1-flash:free` terminou em 22/10/2026 e os restantes modelos foram retirados —, pelo que o Resumo Diário caía sempre no texto determinístico com `motivo=falha`.
- O limite de 1000 tokens de saída deixava `content` vazio nos modelos de raciocínio actuais, que gastam o orçamento em `reasoning`; o valor por omissão passa a 3000 (`OPENROUTER_MAX_TOKENS`).

**Alterado**
- Fila renovada: `baidu/ernie-5.5-flash-preview:free` como principal, `nvidia/nemotron-3.5-super-vl:free` e `nvidia/nemotron-3-ultra-550b-a55b:free` como fallbacks e `openrouter/free` no fim, como router automático de modelos gratuitos — uma futura retirada de IDs não deixa a aplicação sem LLM.
- O orçamento da pré-visualização do Resumo Diário passa de 10 para 20 s (`RESUMO_LLM_ORCAMENTO_WEB`), deixando margem para uma correcção numérica; a task mantém 30 s.

**Validação**
- Testes focados do cliente e do Resumo Diário: 133 passaram. Suite completa: 495 passaram, 1 ignorado e 33 subtestes passaram; 25 falhas pré-existentes em `tests/test_assistente_combustiveis.py` por falta de preços activos nas fixtures.
- Simulações reais contra o OpenRouter: duas execuções `--simular-resumo` e duas pré-visualizações produziram texto por LLM, incluindo fallback entre modelos e correcção numérica. `compileall` e `git diff --check` limpos. Não foi validado no PythonAnywhere.

**Notas de deploy**
- Sem alterações de BD ou dependências. No PythonAnywhere, actualizar `OPENROUTER_MODEL=baidu/ernie-5.5-flash-preview:free`, `OPENROUTER_MAX_TOKENS=3000` e `RESUMO_LLM_ORCAMENTO_WEB=20` no `.env`/ambiente, fazer `git pull` e Reload. Confirmar no log da task `Texto redigido por LLM (modelo=...)`.

---

## [v1.8.44] — 2026-11-25
Emails administrativos usam o layout comum dos emails do PIPE.

**Alterado**
- Integrado o email pontual da administração no compositor comum: envia HTML com o mesmo cabeçalho e estrutura dos restantes emails e inclui alternativa em texto simples.
- Assunto e corpo escritos pelo admin são preservados; o HTML escapa o conteúdo, mantém as quebras de linha e usa um rodapé próprio da administração.

**Validação**
- Testes focados de emails administrativos e convites: 33 passaram. Suite completa: 486 passaram, 1 ignorado e 32 falharam em testes existentes de Combustíveis e Meteorologia; 33 subtestes passaram.
- `compileall` e `git diff --check` sem erros. Não foi feito envio real de teste nem validação visual em clientes de email.

**Notas de deploy**
- Sem nova migração de base de dados ou dependências. No PythonAnywhere, fazer `git pull` e Reload. A migração `b87e31c4f026` da v1.8.43 continua necessária para instalações que ainda não a aplicaram.

---

## [v1.8.43] — 2026-11-24
Envio pontual de emails a utilizadores pela administração, através da API Zoho Mail existente, com registo de tentativas e reenvio manual confirmado.

**Alterado**
- Adicionada a página administrativa de composição e histórico; cada envio tem um único utilizador destinatário.
- As tentativas ficam registadas antes do pedido à API e apresentam falha, resultado incerto ou aceitação pelo Zoho. A interface esclarece que aceitação não confirma entrega e alerta para duplicados em reenvios.
- Aplicado limite global de cinco tentativas por hora nesta ferramenta; não há reenvio automático.
- Criada a migração `b87e31c4f026` para o histórico de emails administrativos.

**Validação**
- Testes focados de emails administrativos e convites: 32 passaram. Suite completa: 485 passaram, 1 ignorado e 32 falharam em testes existentes de Combustíveis e Meteorologia; 33 subtestes passaram.
- Migração verificada isoladamente em SQLite; `compileall` e `git diff --check` sem erros.

**Notas de deploy**
- Fazer backup da base de dados; no PythonAnywhere, fazer `git pull`, activar o ambiente virtual, executar `flask db upgrade` e `flask db current` (deverá indicar `b87e31c4f026`) e fazer Reload.

---

## [v1.8.42] — 2026-11-19
Migrada a Meteorologia para OpenWeather com os endpoints gratuitos de condições actuais e previsão de cinco dias em intervalos de três horas.

**Alterado**
- Geocoding OpenWeather; payload meteorológico normalizado mantido para o módulo, Assistente e Resumo Diário. A previsão diária agrega máximas/mínimas estimadas a partir dos pontos de três horas, probabilidade máxima e precipitação acumulada; a interface e o Assistente indicam o limite de cinco dias.
- Temperaturas actuais, sensação térmica, mínimas/máximas e vento são apresentados arredondados a números inteiros; mínima antes da máxima.
- README actualizado com o requisito `OPENWEATHER_API_KEY` e os passos de deploy.

**Validação**
- Testes focados de Meteorologia, Assistente, prompts e Resumo Diário: 75 passaram e 8 subtestes passaram. Suite completa: 478 passaram, 1 ignorado e 33 subtestes passaram; 25 falhas conhecidas em `tests/test_assistente_combustiveis.py` por falta de preços nas fixtures.
- `python -m compileall -q app config.py` e `git diff --check` sem erros. A API real não foi chamada; respostas OpenWeather foram simuladas.

**Notas de deploy**
- Sem alterações de BD ou dependências. No PythonAnywhere, configurar `OPENWEATHER_API_KEY` no ambiente da aplicação, fazer `git pull` e Reload.

---

## [v1.8.41] — 2026-11-17
Os cartões meteorológicos diários apresentam o volume previsto de precipitação acumulado.

**Alterado**
- A previsão pede e normaliza a precipitação acumulada diária da Open-Meteo; os cartões dos próximos 7 dias mostram o valor em milímetros, com uma casa decimal. Cache antiga sem este campo apresenta um traço.

**Validação**
- `tests/test_meteorologia.py` passou. Suite completa: 475 passaram, 1 ignorado e 33 subtestes passaram; 25 falhas conhecidas em `tests/test_assistente_combustiveis.py` por falta de preços nas fixtures.
- `git diff --check` limpo.

**Notas de deploy**
- Sem alterações de BD ou dependências. Em PythonAnywhere, executar `git pull` e Reload.

---

## [v1.8.40] — 2026-11-17
Os cartões meteorológicos horários apresentam o volume previsto de precipitação.

**Alterado**
- A previsão inclui precipitação horária em milímetros e os cartões das próximas 24 horas mostram o respectivo valor; cache antiga sem este campo apresenta um traço.

**Validação**
- `tests/test_meteorologia.py`: 43 passaram. Suite completa: 475 passaram, 1 ignorado e 33 subtestes passaram; 25 falhas conhecidas em `tests/test_assistente_combustiveis.py` por falta de preços nas fixtures.
- `git diff --check` limpo.

**Notas de deploy**
- Sem alterações de BD ou dependências. Em PythonAnywhere, executar `git pull` e Reload.

---

## [v1.8.39] — 2026-11-16
Adicionado fallback por email para o Resumo Diário e teste de envio por email na página do módulo.

**Alterado**
- O Telegram continua a ser tentado primeiro. Quando está inactivo, sem chat_id ou falha, o email recebe o resumo se estiver activo; um envio Telegram bem-sucedido não gera duplicado.
- Criado template próprio de email do Resumo Diário, em HTML e texto simples. A página do módulo permite testar o envio por email; os botões identificam os respectivos canais e o email abre a página inicial do PIPE.

**Validação**
- Suite focada de emails e Resumo Diário: 124 passaram; após os ajustes finais de rótulo e ligação, 2 testes directamente afectados passaram.
- Suite completa: 473 passaram, 1 ignorado e 33 subtestes passaram; 25 falhas conhecidas em `tests/test_assistente_combustiveis.py` por fixtures de preços activos.
- `git diff --check` e compilação Python limpos.

**Notas de deploy**
- Sem alterações de BD ou dependências. Em PythonAnywhere, executar `git pull` e Reload.

---

## [v1.8.38] — 2026-11-12
Corrigida a extensão visual dos eventos multidiários na vista mensal do Calendário.

**Corrigido**
- Eventos que atravessam vários dias passam a surgir em cada dia abrangido, com segmentos visuais de início, continuação e fim; os segmentos sem título mantêm a altura das restantes pílulas.

**Validação**
- `tests/test_calendario_js.py`: 1 teste passou. Suite completa: 461 passaram, 1 ignorado e 33 subtestes passaram; 25 falhas conhecidas em `tests/test_assistente_combustiveis.py` por falta de preços activos nas fixtures.
- `git diff --check` limpo.

**Notas de deploy**
- Sem alterações de BD ou dependências. Em PythonAnywhere, executar `git pull` e Reload.

---

## [v1.8.37] — 2026-11-04
Criado o módulo Poupa Mais para estimar os benefícios dos abastecimentos BP e Pingo Doce.

**Alterado**
- A Loja de Módulos passa a disponibilizar Poupa Mais, que reutiliza as preferências e preços recentes de Combustíveis e permite preço manual quando não existe registo.
- O simulador calcula benefícios BP e saldo futuro Pingo Doce sem guardar as simulações; mantém a escolha do posto na sessão e mostra o custo efectivo após desconto.

**Validação**
- `tests/test_poupa_mais.py`: 21 testes aprovados. Suite restante, excluindo `tests/test_assistente_combustiveis.py`: 454 testes aprovados, 1 ignorado e 33 subtestes aprovados. O ficheiro excluído mantém 25 falhas conhecidas por falta de preços activos nas fixtures.
- `git diff --check` limpo.

**Notas de deploy**
- Sem alterações de BD ou dependências. Em PythonAnywhere, executar `git pull` e Reload.

---

## [v1.8.36] — 2026-11-04
O Resumo Diário identifica a localidade da previsão e tenta corrigir respostas rejeitadas por divergências numéricas antes de recorrer ao texto determinístico.

**Alterado**
- O nome da localidade meteorológica é incluído nos dados do resumo; respostas que atribuam o tempo a Lisboa quando a localização configurada é diferente são rejeitadas.
- Até duas tentativas adicionais, com instrução dinâmica baseada no erro numérico e nos dados originais.
- As tentativas partilham o orçamento de tempo configurado; falhas não numéricas mantêm o fallback imediato.

**Validação**
- Testes do Resumo Diário: 94 passaram. Suite completa: 439 passaram, 1 ignorado e 33 subtestes passaram; 25 falhas conhecidas em `tests/test_assistente_combustiveis.py` por falta de preços activos nas fixtures.
- `git diff --check` limpo.

**Notas de deploy**
- Sem alterações de BD ou dependências. Em PythonAnywhere, executar `git pull` e Reload.

---

## [v1.8.34] — 2026-10-22
Corrigida a apresentação da janela de leitura das notas em ecrãs estreitos.

**Corrigido**
- Em ecrãs com largura até 520px, a janela de leitura mantinha a ancagem de centragem (`margin: auto`) e não era apresentada como bottom-sheet: faltava anular a ancagem vertical (`top: auto; bottom: 0`).

**Validação**
- `tests/test_notas_visualizacao.py` — 6 testes aprovados; `git diff --check` sem erros.

**Notas de deploy**
- Sem alterações de base de dados ou dependências. Em PythonAnywhere, executar `git pull` e Reload.

---

## [v1.8.33] — 2026-10-22
Corrigida a centragem da janela de leitura das notas no PythonAnywhere.

**Corrigido**
- A janela de leitura das notas não ficava centrada após o deploy (o CSS antigo estava em cache nos browsers e no Service Worker).

**Alterado**
- Cache-buster do CSS de `?v=7` para `?v=8` em `app/templates/base.html`.
- Versão do Service Worker de `pipe-v3` para `pipe-v4` em `app/static/sw.js`, forçando a reinstalação e a limpeza do cache antigo nos clientes.

**Validação**
- `tests/test_notas_visualizacao.py` — 6 testes aprovados; `git diff --check` sem erros.

**Notas de deploy**
- Sem alterações de base de dados ou dependências. Em PythonAnywhere, executar `git pull` e Reload.

## [v1.8.32] — 2026-10-22
Notas passam a abrir numa janela optimizada para leitura.

**Alterado**
- Clicar num cartão abre o detalhe completo da nota, com etiquetas e todos os itens da checklist; a edição fica numa acção explícita.
- A janela permite marcar checklists conforme as permissões da partilha e actualiza também o cartão da grelha. Os dados da nota são servidos sem cache.
- Sem alterações de base de dados ou dependências.

**Validação**
- `pytest tests/test_notas_visualizacao.py tests/test_partilha.py -q`: 26 testes aprovados.
- Suite restante, excluindo `tests/test_assistente_combustiveis.py` e `tests/test_criar_admin.py`: 419 testes aprovados, 1 ignorado e 33 subtestes aprovados. A suite completa encontra uma falha conhecida em Combustíveis por ausência de preços activos na fixture.
- Sintaxe JavaScript, compilação Python e `git diff --check` sem erros. Sem verificação visual interactiva por falta de navegador.

**Notas de deploy**
- Sem alterações de base de dados ou dependências. Em PythonAnywhere, executar `git pull` e Reload.

---

## [v1.8.31] — 2026-10-21
Corrige a eliminação de utilizadores com partilhas associadas.

**Alterado**
- A administração apaga as partilhas criadas e recebidas pelo utilizador antes de eliminar a conta. Os recursos que pertencem a outros utilizadores mantêm-se.
- Sem alterações de base de dados ou dependências.

**Validação**
- `pytest tests/test_partilha.py -q`: 20 testes aprovados; `git diff --check` sem erros.
- `tests/test_convites_email.py` e a suite completa não foram validados devido a erros de acesso às pastas temporárias no ambiente.

**Notas de deploy**
- Sem alterações de base de dados ou dependências. Em PythonAnywhere, executar `git pull` e Reload.

---

## [v1.8.30] — 2026-10-21
Define o MiniMax como modelo principal do Assistente IA.

**Alterado**
- `minimax/minimax-m3.1-flash:free` passa a ser o modelo por omissão; Cohere e os restantes modelos anteriores são mantidos como fallbacks.
- Actualizado `.env.example` e coberta por teste a ordem do modelo principal e dos fallbacks.

**Validação**
- `pytest tests/test_assistente_cliente.py -q`: 25 testes aprovados; `git diff --check` sem erros.

**Notas de deploy**
- Sem alterações de base de dados ou dependências. No PythonAnywhere, actualizar `OPENROUTER_MODEL=minimax/minimax-m3.1-flash:free`, executar `git pull` e Reload.

---

## [v1.8.29] — 2026-10-21

### Alterado

- Emails de partilha integrados no design padrão do PIPE, com assunto sem sufixo redundante, permissão em português e ligação para gerir convites.
- A página de gestão apresenta «Leitura» e «Edição»; os testes de partilha bloqueiam envios pelo canal Zoho real.

### Validação

- `pytest tests/test_partilha.py tests/test_convites_email.py -q`: 35 testes aprovados; `git diff --check` sem erros. A suite completa não foi executada.

### Notas de deploy

- Sem alterações de base de dados ou dependências. Em PythonAnywhere, executar `git pull` e Reload.

## [v1.8.28] — 2026-10-21

### Alterado

- Melhorada a página de gestão de partilhas, com texto de orientação mais directo, estados das partilhas enviadas e acções adaptadas a ecrãs estreitos.
- Cada lista carrega de forma independente e apresenta a sua própria opção de nova tentativa quando ocorre uma falha.

### Validação

- `pytest tests/test_partilha.py -q`: 17 testes aprovados.
- Suite abrangente: 409 testes aprovados, 1 ignorado e 33 subtestes aprovados; excluídos os testes conhecidos dependentes de janela de dados externos e API.
- Verificação visual em Chrome nas vistas desktop e móvel; `git diff --check` sem erros.

### Notas de deploy

- Sem alterações de base de dados ou dependências. Em PythonAnywhere, executar `git pull` e Reload.

## [v1.8.27] — 2026-10-20
Reforça a resiliência da recolha do módulo Combustíveis.

**Alterado**
- Pedidos HTTP repetem falhas de ligação/timeout e respostas 429/5xx; páginas com JSON inválido são pedidas novamente até ao limite de tentativas.
- Erros de estrutura ou processamento ficam isolados por combustível e as escritas parciais desse combustível são revertidas. Uma falha no commit provoca rollback e fica registada no estado se a base de dados estiver disponível.
- Sem alteração de BD ou dependências.

**Validação**
- `test_combustiveis_resiliencia.py`, `test_combustiveis_seed.py` e `test_combustiveis_dedup.py`: **22 passaram**.
- Compilação Python e `git diff --check` limpos. A suite completa foi interrompida após ficar sem progresso; `test_assistente_combustiveis.py` tem falhas conhecidas por fixtures de preços fora da janela activa.

**Notas de deploy**
- Sem alteração de BD ou dependências. PythonAnywhere: push + Reload.

---

## [v1.8.26] — 2026-10-19
README redesenhado em inglês para a página do GitHub, orientado a recrutadores.

**Alterado** (`README.md`, apenas documental)
- Reescrita completa (206 → 263 linhas) em inglês: hero com badges (versão, Python, Flask, testes, deploy) e links directos (demo, changelog, estado, guia da extensão), índice de âncoras, overview e highlights com números do projecto.
- Tabela dos **12 módulos** (antes 8 — faltavam Calendário, Combustíveis, Meteorologia, Resumo Diário, Partilha e Loja de Módulos) + spotlight do Cofre (AES-256-GCM, PBKDF2 600k, chave só server-side), do Assistente IA (19 ferramentas, guardrails, fuso Lisboa), da Meteorologia com cache e da partilha por e-mail com anonimato.
- Tabela de segurança, stack **actualizada** (Flask 3.1.3, Flask-Migrate, Flask-Session, flask-cors), diagrama de arquitectura, secção de testes com a guarda do `conftest`, quickstart e tabela de variáveis de ambiente (só `SECRET_KEY` obrigatória), deploy em 3 passos e tabela de links à documentação.
- Removidos o «versão 1.0» desactualizado, o placeholder de screenshot e as referências obsoletas; corrigido «SMTP» para envio por API (Zoho Mail OAuth 2.0); nota de licença: não existe `LICENSE` no repositório (all rights reserved por omissão).

**Validação**
- `pytest --collect-only -q`: **434 testes recolhidos**. Suite em sandbox (`--basetemp` local, sem rede): **396 passaram, 0 falharam, 33 subtests** em 66 s — excluídos `test_assistente_combustiveis.py` (falhas conhecidas, fixtures de preços fora da janela) e `test_criar_admin.py` (dependente da API Aberta).
- Subconjuntos focados (partilha, notificações Telegram, resumo diário, segurança, convites, extensão): **64 passaram**.
- `git diff --check` limpo; links internos do README (`CHANGELOG.md`, `Estado_Atual.md`, `docs/guia-extensao-chrome.md`, `chrome-extension/README.md`) verificados.

**Notas de deploy**
- Sem alteração de código da aplicação, de BD ou de dependências. **`git pull` é suficiente** (o README só é lido no GitHub; sem Reload, sem `flask db upgrade`).

---

## [v1.8.25] — 2026-10-19
Personaliza o Resumo Diário e torna a mensagem Telegram mais natural.

**Alterado**
- O Resumo Diário usa o primeiro nome do utilizador na saudação determinística e dá esse nome ao modelo para uma abertura natural e variada.
- O prompt especifica português europeu (PT-PT), tratamento por «tu» e um tom caloroso, leve e conversacional. O modelo recebe a hora local de Lisboa para escolher uma saudação coerente; respostas com brasileirismos conhecidos são rejeitadas e recorrem ao texto determinístico.
- As mensagens do Resumo Diário no Telegram, manuais e automáticas, deixam de apresentar o assunto «Resumo Diário» como cabeçalho.

**Validação**
- Testes do Resumo Diário (`test_resumo_diario.py`, `test_resumo_diario_fase2.py`, `test_resumo_diario_fase4.py`): **65 passaram**.
- Testes focados do Resumo Diário e Telegram, incluindo `test_notifications_telegram.py`: **91 passaram**.
- `git diff --check` limpo.

**Notas de deploy**
- **Sem alteração de BD.** PythonAnywhere: push + Reload.

---

## [v1.8.24] — 2026-10-19
Adiciona instruções persistentes para o Codex no repositório.

**Adicionado**
- `AGENTS.md` na raiz, com regras de idioma, aprovação de planos e relatórios, validação, actualização de contexto, commits, push, protecção de alterações locais e instruções de deploy.

**Validação**
- `git diff --check` limpo; testes de aplicação não aplicáveis a uma alteração apenas documental.

**Notas de deploy**
- Sem alteração da aplicação ou da base de dados. Para obter as instruções noutro dispositivo, actualizar/clonar o repositório com `git pull`.

---

## [v1.8.23] — 2026-10-19
Partilha de tarefas, notas e compromissos entre utilizadores (anonimato preservado — email/login como identificador; sem lista de utilizadores).

**Adicionado**
- `app/partilha/` — módulo completo: `models.py` (`PartilhaRecurso`), `utils.py` (`obter_recurso_ou_404`, `pode_aceder_recurso`), `routes.py` (endpoints `/partilha/<tipo>/<id>`, `/partilha/<id>/aceitar`, `/partilha/minhas`, `/partilha/criadas`, `/partilha/<id>` DELETE), `__init__.py` (blueprint `partilha_bp` com `url_prefix='/partilha'`).
- `tests/test_partilha.py` — 11 casos de teste (criar, aceitar, acesso, negação a não-partilhados, edição vs leitura, listar partilhados, remoção, auto-partilha, email inexistente/vazio).
- Migração Alembic `c43fd13b2c0b` (`adiciona_tabela_partilha_recurso`) — tabela `partilha_recurso` com FKs, `UniqueConstraint(tipo_recurso, recurso_id, utilizador_id)`, `CheckConstraint` para `nivel` e `estado`, `ON DELETE CASCADE`.

**Alterado**
- `app/tarefas/routes.py`, `app/notas/routes.py`, `app/calendario/routes.py` — substituído `_obter_tarefa_ou_404` (e equivalentes) por `obter_recurso_ou_404()` que verifica dono OU partilha aceita com nível adequado.
- `app/__init__.py` — registado `partilha_bp`; adicionada importação `PartilhaRecurso` ao bloco `TESTING`.

**Nota de deploy**: `flask db upgrade` (migração `c43fd13b2c0b`) antes do reload.

---

## [v1.8.22] — 2026-10-18
Remove os scripts históricos do Mailjet e alinha a documentação actual com o Zoho Mail.

**Removido**
- `scripts/verificar_mailjet.py` — diagnóstico da API Mailjet, obsoleto desde a v1.8.15 e incompatível com a coluna actual `email_message_id`.
- `scripts/migrar_convites_mailjet.py` — migração manual obsoleta desde a v1.6.0, substituída pelo Flask-Migrate.
- Mantêm-se como referência histórica os briefings em `docs/historico/`, os registos do CHANGELOG e as migrations; nenhum destes determina a remoção dos ficheiros históricos.

**Alterado**
- `README.md` deixa de apresentar o Mailjet no canal de convites/notificações e substitui as variáveis `MAILJET_*` pelas variáveis `ZOHO_CLIENT_ID`, `ZOHO_CLIENT_SECRET`, `ZOHO_REFRESH_TOKEN`, `ZOHO_ACCOUNT_ID`, `ZOHO_FROM_EMAIL` e `ZOHO_DC`.
- `Estado_Atual.md` deixa de listar os scripts removidos na árvore de scripts, preservando os avisos históricos sobre a migração Mailjet → Zoho.

**Validação**
- `pytest -q --basetemp=.pytest-tmp-mailjet tests/test_convites_email.py`: **17 testes passaram**, 34 avisos preexistentes.
- `git diff --check` limpo; pesquisa de `Mailjet` no `README.md` sem resultados.

**Notas de deploy**
- **Sem alteração de BD.** PythonAnywhere: `git pull` → `pip install -r requirements.txt` → Reload.

---

## [v1.8.21] — 2026-10-18
Resiliência da Meteorologia: cache da última previsão quando a API está em baixo.

**Adicionado** (`app/meteorologia/`; **com alteração de BD** — migração `a91e7c30d4b2`)
- **Tabela `meteorologia_previsao_cache`** — uma linha por coordenadas arredondadas (~1 km), `payload` em JSON e `obtida_em` indexado; limpeza oportuna de linhas com mais de 30 dias.
- **`services.obter_previsao`** — com a API em baixo, serve a última previsão guardada até `IDADE_MAXIMA_CACHE_HORAS` (24 h) com `de_cache=True` e `obtida_em`; sem cache válida, devolve `None` (comportamento anterior). Gravação/leitura best-effort com `begin_nested` + `IntegrityError` (recupera de corrida) e `rollback` em falha — nunca afecta o resultado nem envenena a sessão. Falha na gravação não impede a devolução do payload fresco.
- **Módulo Meteorologia (rota `index`)** — com dados de cache, mostra aviso «API em baixo — a mostrar dados guardados de …» e intitula a secção «Horas guardadas» (em vez de «Próximas 24 horas») para não rotular horas passadas como futuras; `previsao_indisponivel` fica só para sem cache/expirada.
- **Assistente** — `get_meteorologia` (`meta.de_cache`) orienta o modelo a avisar da frescura; o invariante ≤ 2000 chars serializados continua a passar.
- **Resumo Diário** — beneficia automaticamente da cache (o `obter_previsao` é partilhado).

**Testes** (`tests/test_meteorologia.py` — nova classe `TestCachePrevisao`)
- API em baixo serve cache com `de_cache` e `obtida_em`; sem cache → `None`; cache expirada (>24 h) → `None`; regravação sem duplicados; sem app context nunca rebenta; rota `index` mostra aviso e «Horas guardadas».

**Validação**
- Meteorologia: **42 passaram**; Assistente + Resumo Diário: **22 passaram**; `git diff --check` limpo.

**Notas de deploy**
- **Com alteração de BD.** PythonAnywhere: `git pull` → `pip install -r requirements.txt` → `flask db upgrade` (aplica `a91e7c30d4b2`) → `flask db check` → Reload.

---

## [v1.8.20] — 2026-10-18
Validações de produção concluídas; falta apenas o teste ponta a ponta da extensão Chrome do Cofre.

**Validado em produção**
- Segurança e autenticação, incluindo 2FA/TOTP, cookies e cabeçalhos HTTPS.
- Importação de CSV e conversão de imagens; logs de arranque sem erros.
- Meteorologia, pré-visualização do Resumo Diário, notificações do Calendário e dashboard.
- A migration de Meteorologia foi aplicada e confirmada.

**Pendente**
- Teste ponta a ponta da extensão Chrome: login, desbloqueio do Cofre, preenchimento num site, CORS, ausência da chave nos cookies e expiração da captura pendente após 15 minutos.

**Validação**
- Confirmação manual do utilizador em produção.

**Notas de deploy**
- Sem alteração de BD nesta versão. Não requer nova migration.

---

## [v1.8.19] — 2026-10-18
O Assistente passa a mostrar tarefas em aberto por omissão.

**Alterado** (`app/assistente/`; sem alteração de BD)
- A ferramenta `get_tarefas` filtra tarefas concluídas por omissão; o utilizador pode pedir explicitamente tarefas concluídas ou todas.
- A agenda semanal passa a apresentar apenas tarefas em aberto e o respectivo total.
- Testes de regressão cobrem o filtro predefinido e os pedidos explícitos por todas as tarefas.

**Validação**
- **37 testes passaram**, 6 subtests; `git diff --check` limpo.

**Notas de deploy**
- Sem alteração de BD. No PythonAnywhere: actualizar o código e fazer Reload.

---

## [v1.8.18] — 2026-10-18
Agenda semanal fiável no Assistente IA e avaliação explícita do orçamento de contexto.

**Alterado** (`app/assistente/`, `app/calendario/routes.py`; **sem alteração de BD**)
- Consultas semanais reconhecidas são respondidas directamente pelos dados, com intervalo, dia da semana, compromissos e tarefas com prazo; as contagens distinguem a semana do total geral.
- `get_tarefas` e `get_eventos` aceitam `esta_semana` e intervalos explícitos; filtros de eventos incluem sobreposições com os limites do intervalo.
- Resultados de ferramentas indicam total e truncagem. O histórico e cada mensagem têm limites; mensagens acima de 3.000 caracteres são rejeitadas.
- Eventos ISO com offset são convertidos para hora de Lisboa ao criar/editar pelo Assistente e pela API do Calendário.
- O cliente regista o tamanho da entrada e os tokens de uso devolvidos pelo provider sem registar prompts; rejeições de contexto recebem erro específico. Como o limite varia por modelo e a contagem exacta depende do tokenizer/provider, não há preflight exacto local.

**Validação**
- Testes focados do Assistente: **61 passaram**, 6 subtests; selecção do Assistente: **95 passaram**, 33 subtests.
- Suite completa: **387 passaram, 1 ignorado, 25 falharam**; as falhas estão em `tests/test_assistente_combustiveis.py`, por fixtures de preços com mais de 30 dias. `git diff --check` limpo.

**Notas de deploy**
- Sem alteração de BD. No PythonAnywhere: actualizar o código e fazer Reload.

---

## [v1.8.17] — 2026-10-18
O email de teste das notificações deixa de incluir o botão antigo para consultar resultados do Euromilhões.

**Corrigido** (`app/templates/emails/email.html`; sem alteração de BD)
- Removido o botão «Ver resultados» do email enviado ao testar a configuração de notificações por email.
- Acrescentado teste de regressão para confirmar que o email de teste não contém o link nem o botão do Euromilhões.

**Validação**
- Testado e aprovado pelo utilizador; `git diff --check` limpo. A execução automatizada não foi possível porque o Python configurado em `.venv` não conseguiu iniciar.

**Notas de deploy**
- Sem alteração de BD. No PythonAnywhere: actualizar o código e fazer Reload.

---

## [v1.8.16] — 2026-10-18
O Assistente IA pode editar tarefas existentes e actualiza compromissos com validações mais claras.

**Alterado** (`app/assistente/`; **sem alteração de BD**)
- Nova ferramenta de escrita `atualizar_tarefa`: altera texto, prioridade, prazo, lista, notas e etiquetas; preserva campos omitidos, permite limpar prazo/notas/etiquetas explicitamente, valida todos os argumentos antes de gravar e só aceita listas do próprio utilizador.
- Instruções do modo de escrita orientam o Assistente a consultar primeiro tarefas/eventos, identificar o registo pelo ID exacto, pedir clarificação perante ambiguidades e só confirmar após sucesso.
- `atualizar_evento` passa a distinguir campos omitidos de valores explícitos, valida os campos alterados e converte datas ISO 8601 com fuso para hora de Lisboa.

**Validação**
- Testes focados (`test_assistente_edicao.py`, `test_assistente_registo.py`): **22 passaram, 25 subtests passaram**; `git diff --check` limpo.
- Suite completa: **371 passaram, 1 ignorado, 25 falharam**, todas em `tests/test_assistente_combustiveis.py`; 33 subtests passaram. Os testes focados da edição passaram. Não foi possível actualizar `origin/main` devido a falta de permissão de escrita em `.git/FETCH_HEAD`; comparação local indicava `0 0`.

**Notas de deploy**
- Sem alteração de BD. No PythonAnywhere: actualizar o código e fazer Reload.

---

## [v1.8.15] — 2026-10-18
Substitui o Mailjet pelo Zoho Mail através da API REST com OAuth 2.0.

**Alterado** (`EmailChannel`, configurações, autenticação, notificações, convites; migration `fd5793bc73bf`)
- O canal de email renova e guarda em `instance/` o access token Zoho, valida HTTP e `status.code` no corpo e repete uma vez após rejeição do token. Falhas são registadas sem credenciais ou conteúdo das mensagens.
- `ZOHO_FROM_EMAIL` é enviado sem transformação em `fromAddress`; pode incluir o nome apresentado no formato `PIPE <endereço@domínio>`.
- Convites guardam apenas o resultado do envio (`enviado`/`falhou`) e o `messageId` opcional. Removidos a consulta de estado Mailjet e o respectivo endpoint/botão.
- `scripts/verificar_mailjet.py` e `scripts/migrar_convites_mailjet.py` são históricos e obsoletos; permanecem inalterados.

**Validação**
- Testes mockados do Zoho e dos convites: **16 passaram**. Migration aplicada numa BD SQLite temporária vazia; `flask db check` confirmou que não há operações pendentes.
- Suite completa: **371 passaram, 1 ignorado e 25 falharam**; as falhas estão em `tests/test_assistente_combustiveis.py`, fora do âmbito do canal de email. `git diff --check` limpo.

**Notas de deploy**
- Depois do backup da BD (`python scripts/backup_bd.py`), executar `flask db upgrade` para aplicar `fd5793bc73bf` e fazer Reload no PythonAnywhere.
- Configurar no `.env`/PythonAnywhere `ZOHO_CLIENT_ID`, `ZOHO_CLIENT_SECRET`, `ZOHO_REFRESH_TOKEN`, `ZOHO_ACCOUNT_ID`, `ZOHO_FROM_EMAIL` e `ZOHO_DC=eu`. `ZOHO_FROM_EMAIL` deve usar o endereço da conta autenticada; para definir o nome apresentado, usar `PIPE <endereço@domínio>`.

---

## [v1.8.13] — 2026-10-18
O Assistente IA recebe o nome completo do utilizador e usa-o de forma adequada.

**Alterado** (`app/assistente/`; **sem alteração de BD**)
- Cada pedido ao modelo inclui o nome completo do perfil autenticado. A instrução concisa indica que deve usar o primeiro nome por padrão e o nome completo apenas quando relevante ou solicitado.

**Validação**
- Testes do assistente: **100 passaram**, 26 subtests; `git diff --check` limpo.
- Suite completa: **379 passaram, 1 ignorado**, 26 subtests; 1 falha não relacionada em `tests/test_dashboard.py::TestCalendarioProvider::test_com_eventos_devolve_ok` (esperava pelo menos um evento "hoje", obteve zero).
- Sem alteração de BD. No PythonAnywhere: push + Reload.

## [v1.8.12] — 2026-10-17
Correcções ao processo de primeira instalação.

**Alterado** (`scripts/criar_admin.py`, README; **sem alteração de BD**)
- O README aplica agora as migrações (`flask --app run db upgrade`) antes da criação do primeiro administrador.
- O script pede nome próprio e apelido e grava-os na conta nova; normaliza o email para minúsculas.
- Se o username já existir, promove a conta a administradora e preenche apenas os nomes em falta, sem alterar email ou palavra-passe existentes.

**Validação**
- Suite completa: **379 passaram, 1 ignorado**, 26 subtests; `git diff --check` limpo.
- Sem alteração de BD. Na primeira instalação, executar `flask --app run db upgrade` antes de `python scripts/criar_admin.py`.

---

## [v1.8.11] — 2026-10-17
Login por email e perfil com nome próprio e apelido.

**Alterado** (`app/auth/`, templates de autenticação e apresentação, notificações; migration `d7a4c91e2f60`)
- O login e a recuperação de password normalizam o email; o registo por convite recolhe nome próprio e apelido. O `username` existente mantém-se como identificador interno e é gerado a partir do email para novas contas.
- Perfil permite editar os dados pessoais. Dashboard, assistente e emails usam o nome próprio; contas antigas sem nome continuam suportadas com fallback para `username`.
- Migration aditiva acrescenta `nome` e `apelido` opcionais à tabela `utilizadores`, preservando os dados existentes.

**Validação**
- Suite completa: **379 passaram, 1 ignorado**, 26 subtests; `git diff --check` limpo.
- A migration `d7a4c91e2f60` foi aplicada à BD SQLite configurada localmente. No PythonAnywhere: fazer pull, executar `flask db upgrade`, confirmar `flask db current` em `d7a4c91e2f60` e fazer Reload.

## [v1.8.10] — 2026-10-17
Refactor dos emails enviados pelo PIPE — conteúdo próprio por fluxo, layout HTML comum e alternativa em texto simples.

**Alterado** (`app/notifications/`, templates de email, autenticação, notificações e tarefas agendadas; **sem alteração de BD**)
- `EmailChannel` envia `HTMLPart` e `TextPart` pelo Mailjet e identifica o remetente como PIPE; o envio legado de texto simples continua suportado.
- Novo compositor e layout responsivo reutilizável para convite, recuperação de palavra-passe, código 2FA, teste de email e notificações de Euromilhões, tarefas e Calendário. Os assuntos e chamadas à acção são próprios de cada fluxo; dados dinâmicos passam pelo escaping do Jinja.
- O serviço de notificações aceita um template/contexto específico de email, mantendo o assunto e o corpo Telegram existentes.
- `PIPE_PUBLIC_URL` define a origem dos links dos emails disparados por tarefas agendadas sem pedido HTTP; por omissão usa `https://home-server.tail28173e.ts.net`.

**Validação**
- 76 testes relevantes passaram (`test_convites_email.py`, `test_pipe_tasks.py`, `test_security_hardening.py`, `test_notifications_telegram.py`); os sete tipos de email foram renderizados fora de um pedido web; `compileall` e `git diff --check` sem erros.
- Sem alteração de BD. No PythonAnywhere: garantir `PIPE_PUBLIC_URL` se o domínio diferir do valor predefinido, fazer push e Reload.

## [v1.8.9] — 2026-10-17
Endurecimento de segurança, limites de recursos e privacidade da extensão Chrome.

**Corrigido e reforçado**
- **Autenticação e sessões** — removida a chave secreta predefinida; produção não arranca sem `SECRET_KEY`. Contas inactivas são rejeitadas, o fluxo TOTP autentica correctamente, o código 2FA usa aleatoriedade criptográfica e o envio/reenvio está limitado. A opção «manter sessão» e o destino após login são preservados com validação de redireccionamento.
- **Cabeçalhos e configuração** — adicionados CSP e HSTS em contexto de cookies seguros; configurado HTTPS como esquema preferido em produção e duração explícita do cookie de sessão.
- **Limites de recursos** — limites de tamanho para pedidos, ficheiros e CSV, número máximo de linhas importadas e limite de píxeis nas conversões de imagem.
- **Extensão Chrome** — captura pendente expira após 15 minutos; a interface explica permissões, armazenamento local e quando os dados são enviados. Versão da extensão: 1.0.2.
- **Dependências** — actualizadas versões directas em `requirements.txt`; `pip-audit` não encontrou vulnerabilidades conhecidas nas dependências declaradas.
- **Regressões** — testes de segurança, autenticação, conversão/importação e extensão; teste meteorológico deixou de depender de serviço remoto.

**Validação**
- Suite completa, já com os commits entretanto recebidos de `origin/main`: **377 passaram, 1 ignorado**, mais **26 subtests**, em 53,93 s. `git diff --check` sem problemas.
- Sem alterações de esquema/BD. Antes do deploy, confirmar que `SECRET_KEY` está definida no ambiente de produção; instalar dependências, actualizar e fazer Reload.

---

## [v1.8.8] — 2026-10-16
Resumo Diário — origem/modelo no preview agora mostra o nome real do modelo, não 'LLM' hardcoded; 'determinístico' mantido como fallback.

**Contexto**
- A pré-visualização do Resumo Diário no `/resumo-diario/definicoes` devolvia sempre "· Origem: LLM" quando o texto era gerado pelo LLM, mesmo quando um modelo diferente (ex.: "nvidia/nemotron-3.5-super-vl:free") gerava o texto. Isto confundia os utilizadores porque não conseguiam ver qual modelo estava realmente a funcionar. A solução foi usar o nome real do modelo quando disponível e manter o rótulo determinístico apenas como fallback.

**Alterado** (`app/templates/resumo_diario/definicoes.html`, **sem alteração de BD**)
- Template JS: lógica de sufixo do estado de acção — mudada de `resultado.dados.origem === 'llm'` para `resultado.dados.origem === 'deterministico'`:

```javascript
var sufixo = '';
if (Object.prototype.hasOwnProperty.call(resultado.dados, 'origem')) {
  sufixo = ' · Origem: ' +
    (resultado.dados.origem === 'deterministico'
      ? 'determinístico' +
        (resultado.dados.motivo ? ' (' + resultado.dados.motivo + ')' : '')
      : resultado.dados.origem);
}
```

**Adicionado** (`app/resumo_diario/services.py`, **sem alteração de BD**)
- Lançamento de `ModeloUsadoError` (herda de `Exception`): lançado quando um modelo é usado (origem != deterministico) na simulação do `enviar_resumos_diarios`. Garante que a simulação mostra o nome real do modelo, mesmo quando o texto é determinístico (por exemplo, sem secções).

**Adicionado** (`app/resumo_diario/redacao.py`, **sem alteração de BD**)
- Retorno da função `redigir()`: corrigido para devolver `modelo or 'llm'` como origem (em vez do literal 'llm'). Passa o nome real do modelo (ex.: 'nvidia/nemotron-3.5-super-vl:free') para o frontend; usa 'llm' quando não há nome de modelo.

**Testes** — novo `tests/test_resumo_diario_fase4.py::test_origem_retorna_modelo`, `tests/test_resumo_diario_fase4.py::test_simulacao_mostrar_modelo_usado`, `tests/test_resumo_diario_fase4.py::test_log_origem_regista_o_nome_do_modelo`, mais `tests/test_resumo_diario_fase4.py::test_origem_com_'modelo'` actualizado e `tests/test_resumo_diario_fase4.py::test_origem_com_'modelo-teste'` actualizado.

---

## [v1.8.7] — 2026-10-16
Assistente IA — correcção do fuso horário no contexto temporal enviado ao modelo.

**Problema**
- `_contexto_temporal()` em `contexto.py` usava `datetime.now()` sem timezone. No PythonAnywhere (servidor UTC), isto devolvia a hora UTC — não a de Portugal. Quando o utilizador pedia uma tarefa para "amanhã" em certos horários, o modelo recebia o dia errado e resolvia a data incorrectamente (para o dia actual ou anterior).

**Correcção** (`app/assistente/contexto.py`, **sem alteração de BD**)
- Importado `zoneinfo.ZoneInfo` e definido `_FUSO_HORARIO = ZoneInfo('Europe/Lisbon')` (consistente com `resumo_diario/services.py`).
- `_contexto_temporal()` passa a usar `datetime.now(_FUSO_HORARIO)` em vez de `datetime.now()`.

**Testes** — 359 passam, 0 falhas.

---

## [v1.8.6] — 2026-10-14
Definições — o conselho do «Testar Telegram» passa a depender do tipo de erro.

**Contexto**
- Depois de revogar o token do bot no BotFather e de criar um novo, o teste em `/settings/notificacoes` devolveu `HTTP 401 — Unauthorized` **acompanhado de «Confirma que o chat_id está correcto»**. O conselho era fixo e apontava para o que estava bem: num 401 o problema é o `TELEGRAM_BOT_TOKEN` no `.env`, nunca o `chat_id`. Mandar verificar o `chat_id` é um beco sem saída e foi o que atrasou o diagnóstico.
- **Causa real do 401:** `config.py` faz `load_dotenv()` **no import do módulo**, uma única vez — o valor que a app web usa é o que estava no `.env` quando o worker arrancou. Substituir o token no `.env` sem fazer **Reload** no PythonAnywhere deixa a app a usar o token antigo (já revogado), que a API rejeita com 401. Com Reload, resolveu.

**Alterado** (`app/settings/routes.py`, **sem alteração de BD**)
- Novo `_conselho_telegram(motivo)` — traduz o motivo da falha na acção concreta, em vez do conselho único:

| Motivo | Conselho |
|---|---|
| `401` / `Unauthorized` | Corrige `TELEGRAM_BOT_TOKEN` no `.env` e faz **Reload** |
| `ProxyError` / erro de rede | Falha de rede do servidor (proxy) — não é o `chat_id` |
| `403` / `blocked` | Envia primeiro uma mensagem ao bot para ele poder responder |
| `chat not found` / `400` | Confirma o `chat_id` |
| resto | Confirma a configuração do Telegram no servidor |

- O flash continua a mostrar o motivo exacto (`HTTP <código> — <description>`) e passa a acrescentar o conselho correspondente.

**Testes** — 2 novos em `tests/test_notifications_telegram.py`: `test_flash_do_teste_aconselha_conforme_o_tipo_de_erro` (401 → token/Reload; proxy → explicitamente *não* o chat_id; 403 → retomar conversa; 400 → chat_id) e `test_flash_de_erro_inclui_o_motivo_real`. Suite do ficheiro: **26 testes**.

**Notas de deploy**
- **Sem alteração de BD** — no PythonAnywhere: `git pull` → **Reload**.
- **Armadilha registada:** alterar `TELEGRAM_BOT_TOKEN` (ou qualquer variável do `.env`) **exige Reload** — o `load_dotenv()` do `config.py` corre no arranque do processo. Sem Reload, a app continua com o valor antigo e a API devolve `401`.

---

## [v1.8.5] — 2026-10-14
Notificações — motivo da falha do Telegram no log + retry em falhas transitórias.

**Contexto**
- Em 14/10/2026 a scheduled task não entregou o Resumo Diário. O log dizia apenas `[Resumo Diário] Falha de envio para felipejn: telegram=False` e, nos avisos de tarefas, `telegram=False email=True` — o mesmo dia, o mesmo utilizador, enquanto os **envios manuais** (Definições → Testar canais, e o envio manual do Resumo Diário) funcionavam minutos depois.
- **Diagnóstico:** o valor era `False`, não `None`. `None` significa canal não inicializado ou utilizador sem `chat_id` (o serviço nem chama a API); `False` significa que **a API foi chamada e falhou**. Como os testes manuais provavam que token, `chat_id` e escape HTML estavam bons, a causa residual era **falha transitória de rede/API na janela das 07:00** — timeout ou 5xx — que atingiu as duas notificações do mesmo processo.
- **A verdadeira falha era de diagnóstico:** `TelegramChannel.enviar()` fazia `return resposta.status_code == 200` e `except requests.RequestException: return False`, deitando fora o HTTP **e** a `description` da Bot API. Sem motivo no log não havia como distinguir um timeout de um token revogado. O `EmailChannel` já guardava o motivo em `ultimo_resultado` (usado no `/admin/convites`); o Telegram nunca teve equivalente.

**Alterado** (`app/notifications/channels/telegram.py`, `app/notifications/service.py`, `scripts/pipe_tasks.py`, `app/settings/routes.py`, **sem alteração de BD**)
- **Canal Telegram — motivo da falha (`ultimo_resultado`)** — novo atributo no mesmo contrato do `EmailChannel`: `{'sucesso', 'message_id', 'erro'}`. Falhas passam a trazer `HTTP <error_code> — <description>` (ex.: `HTTP 403 — Forbidden: bot was blocked by the user`), erros de rede trazem `Erro de rede: …`, destinatário sem `chat_id` traz `Destinatário sem chat_id de Telegram.`; sucesso guarda o `message_id`. O valor de retorno continua `bool`, compatível com todos os chamadores (2FA, definições, resumo diário, testes). Cada falha é registada com `logger.error`.
- **HTTP 200 com corpo de erro também é falha** — a Bot API responde `{"ok": false, "error_code": …, "description": …}`; o canal valida o `ok` do corpo em vez de confiar só no status (mesma lição do incidente v1.4.4 da OpenRouter). **`description` vive no TOPO do corpo**, ao contrário da OpenRouter, que a aninha em `error` — as duas formas são aceites; isto foi apanhado pelos testes novos.
- **Retry só em falhas transitórias** — erros de rede, 408/425/429/500/502/503/504 repetem uma vez (2 s de espera); 4xx permanentes (400/401/403/404/409) falham de imediato, sem insistir nem disfarçar a causa. É o cenário da task das 07:00: um timeout já não perde o dia.
- **Serviço de notificações** — novo `ultimo_erro(canal='telegram')` e `_registar_falhas()`, que registam no log os canais que devolveram `False` (com motivo). `False` e `None` deixam de ser o mesmo silêncio: `None` é cenário esperado (canal não activo), `False` é falha a reportar.
- **Log da scheduled task** — novo `_descrever(resultado, canal)` traduz o resultado de cada canal: `ok` / `não activo` / `FALHOU (<motivo>)`. Aplicado às linhas de Euromilhões, Tarefas e Calendário. O Resumo Diário distingue `None` («Telegram não configurado») de `False` (com motivo).
- **`scripts/pipe_tasks.py`** — `User.query.get(user_id)` → `db.session.get(User, user_id)` nos dois laços (Tarefas e Calendário): eliminado o `LegacyAPIWarning` do SQLAlchemy que aparecia em todas as corridas.
- **Definições (`/settings/notificacoes`)** — o botão «Testar Telegram» passa a mostrar o motivo real da falha em vez de «Erro ao enviar.» genérico.

**Adicionado** (`scripts/verificar_telegram.py`, novo)
- Diagnóstico de ponta a ponta do canal, nas convenções de `verificar_mailjet.py`: `getMe` (o token é válido e identifica o bot), `getChat` por `chat_id` de cada utilizador da BD (apanha «bot was blocked» e «chat not found» — os dois casos permanentes que também davam `False` sem explicação) e `--enviar-teste` (sendMessage real, com o `message_id` ou o motivo). Aceita `--chat <id>` para isolar um utilizador. Lê `TELEGRAM_BOT_TOKEN` do `.env`.
- **Testes** — novo `tests/test_notifications_telegram.py` (**24 testes**): sucesso guarda `message_id`; falhas permanentes registam código + descrição; 200 com `ok: false` é falha; corpo não-JSON assume o status HTTP; duplos que devolvem só o status continuam a passar; erro de rede regista o motivo e repete; sem `chat_id` não chama a API; retry até passar em 503; todos os status transitórios repetem e os permanentes não repetem; `description` no topo do corpo (formato real da Bot API); escape HTML preservado. Mais 2 em `tests/test_resumo_diario_fase3.py` (`test_falha_de_envio_regista_o_motivo_no_log`) e 2 em `tests/test_pipe_tasks.py` (`test_tarefas_log_mostra_o_motivo_da_falha_do_telegram`, `test_descrever_distingue_nao_activo_de_falha`).

**Notas de deploy**
- **Sem alteração de BD** — no PythonAnywhere: `git pull` → **Reload**. Validação: `flask db check` (limpo) e `pytest -q tests/test_notifications_telegram.py tests/test_resumo_diario*.py tests/test_pipe_tasks.py`.
- **Diagnóstico pós-deploy:** `python scripts/verificar_telegram.py` (e `--enviar-teste` para confirmar a entrega). Responde token/chats sem depender do log da task.
- **Ressalva:** o retry cobre falhas transitórias, não permanentes. Um token revogado ou um bot bloqueado continuam a exigir `verificar_telegram.py` e correcção manual (novo token no BotFather, ou o utilizador retomar a conversa com o bot).

---

## [v1.8.4] — 2026-10-14
Resumo Diário — saudação variada: remoção de exemplos-âncora no prompt.

**Alterado**
- **Prompt do LLM (`app/resumo_diario/redacao.py`)** — a instrução de saudação deixou de incluir exemplos concretos («Cá estamos noutra segunda!», «Bom dia!», «Olá!») que o modelo copiava. A nova instrução é aberta: «não sigas sempre o mesmo formato». Mantém a restrição de não inventar dia errado. **Sem alteração de BD.**
- **Testes** — `tests/test_resumo_diario_fase4.py::test_prompt_incentiva_saudacao_variada` actualizado para a nova string.

**Notas de deploy**
- **Sem alteração de BD** — no PythonAnywhere: `git pull` → **Reload**. Validação: `pytest -q tests/test_resumo_diario*.py tests/test_pipe_tasks.py`.

---

## [v1.8.3] — 2026-10-12
Resumo Diário — cobertura condicional no prompt + anti-metalinguagem + validação de títulos por palavras-chave.

**Contexto**
- Um diagnóstico com **LLM real** (`cohere/north-mini-code:free`) sobre 3 cenários revelou dois problemas que o plano v1.8.2 não cobria: (1) com input só-com-evento, o LLM enchia o texto de ausências («Meteorologia: não há dados disponíveis… Eventos: não há… Tarefas: não há…») por causa da regra incondicional «Não omitas nada» — fuga de linguagem do prompt, erro nosso; (2) respostas de **qualidade excelente** (o cenário completo, com meteorologia + evento + tarefa + combustível) eram **rejeitadas** por `título em falta`, porque a validação exigia o título literal («Comprar pão») e o LLM reescreve naturalmente («comprar pão», «uma reunião com a Filipa Quintas»). Este segundo ponto era a causa principal de o LLM «não estar a funcionar» em produção: o texto bom caía sempre no determinístico.

**Alterado** (`app/resumo_diario/redacao.py`, **sem alteração de BD**)
- **Prompt — cobertura condicional (`MENSAGEM_SISTEMA`)** — a regra incondicional «Não omitas nada: meteorologia, eventos, tarefas e combustíveis têm todos de aparecer» foi substituída por duas: «Todos os tópicos PRESENTES nos dados têm de aparecer; se um tópico não está nos dados, não o menciones» e «Nunca escrevas frases sobre o que falta («não há…», «sem…», «não foi fornecido») nem uses as palavras «dados», «secção» ou «resumo»».
- **Validação — anti-metalinguagem (`validar_resposta`)** — nova verificação `_tem_metalinguagem()` (depois de markdown): rejeita a resposta com motivo `metalinguagem` se contiver «sem dados», «fornecid-» (fornecido/fornecida), «secção/seção» ou «tópico». **Versão estreita:** negações legítimas («não há chuva», «sem vento») não casam. **Títulos isentos:** palavras como «dados»/«secção» vindas de um título do utilizador («Limpar base de dados», «Rever secção de código») não disparam o fallback.
- **Validação — títulos por palavras-chave** — deixou de exigir o título literal; uma tarefa/evento conta como presente se a **maioria (≥50%) das suas palavras-chave** sobreviver à redacção (stopwords PT — de, com, o, ao… — não contam; mínimo 1 palavra). Tolera a condensação/flexão que o LLM faz em nomes longos («Revisar… e enviar ao supervisor» ≡ «rever… e enviá-lo ao supervisor»; substantivos sobrevivem, verbos flexionam), mas continua a detectar uma tarefa **omitida por completo** (nenhuma palavra-chave sobrevive). Título só com stopwords exige a ocorrência literal como salvaguarda.
- **Prompt — data do resumo no prompt (v1.8.3)** — o prompt ao LLM passou a incluir a data/dia da semana do resumo (`_contexto_data(data)`, mesmo padrão pt-PT do Assistente IA, sem `strftime('%A')`): «Hoje é segunda-feira, 12/10/2026.» Usa a `data` do resumo (respeita simulação/`--data`), não `datetime.now()`. O exemplo do cumprimento deixou de fixar «sexta-feira» (ancorava o modelo a repetir esse dia). **Sem alteração de BD.**
- **Validação — dia da semana (`validar_resposta`)** — nova garantia: se o LLM mencionar um dia da semana que não é nenhum dos cobertos pelo resumo (hoje/amanhã/fim-de-semana via `_datas_cobertos`), cai no determinístico com motivo `dia da semana errado`. Evita que o modelo ignore a data injectada e cumprimente com o dia errado.
- **Prompt — saudação variada (v1.8.3)** — a instrução passou a pedir aberturas variadas de dia para dia (por vezes com o dia da semana, por vezes sem: «Bom dia!», «Olá!», «Cá estamos noutra segunda!») em vez do fixo «Bom dia, [dia]» que soava robótico. A validação do dia mantém-se: um texto sem dia da semana passa; só um dia errado cai no determinístico. **Sem alteração de BD.**
- **Testes** — `tests/test_resumo_diario_fase4.py` passou de 24 para **38 testes**: `test_prompt_inclui_data_do_resumo_e_dia_da_semana` e `test_data_do_resumo_usa_a_data_passada_nao_a_de_hoje` (a data injectada é a do resumo), `test_dia_da_semana_errado_cai_no_deterministico`, `test_dia_da_semana_correcto_passa` e `test_sem_dia_da_semana_no_texto_passa` (sem dia passa), `test_prompt_incentiva_saudacao_variada` (aberturas variadas), mais os de cobertura condicional, anti-metalinguagem e títulos por maioria de palavras-chave (`test_titulo_reescrito_em_prosa_passa`, `test_titulo_longo_condensado_passa`, `test_titulo_realmente_ausente_cai`, `test_tarefa_inteira_omitida_cai`, `test_metalinguagem_cai_no_deterministico`, `test_negacao_legitima_passa`, `test_titulo_com_palavra_da_denylist_e_isento`, `test_titulo_com_sec_ou_topico_e_isento`).
- **Validação com LLM real** — os cenários do diagnóstico (`tests/temp_modelos/`, untracked) e os **casos reais reportados** (3 tarefas longas em atraso + meteorologia, dia da semana correcto e saudações variadas) passam com **origem LLM**: o resumo de segunda já abriu de formas distintas («Bom dia segunda-feira!», «Cá estamos noutra segunda!»), mantém tarefas/datas/PT-PT e nunca larga dia errado (cairia no determinístico). Suite integral do projecto: **330 passed** (+ 26 subtests), sem regressões.

**Notas de deploy**
- **Sem alteração de BD** — no PythonAnywhere: `git pull` → **Reload**. Validação: `flask db check` (limpo) e `pytest -q tests/test_resumo_diario*.py tests/test_pipe_tasks.py`.

---

## [v1.8.2] — 2026-10-12
Resumo Diário — validação de completude: o LLM não pode largar secções.

**Contexto**
- Um teste de pré-visualização devolveu só o evento («Bom dia! Amanhã às 14:00 tens Reunião - Filipa Quintas») **sem a meteorologia**, com origem LLM. Reprodução local confirmou a causa: a validação só verificava que os números da *resposta* existiam nos dados (nada inventado) — **não verificava o sentido inverso** (números dos dados sobreviverem). O LLM podia largar a meteorologia inteira e passar.

**Alterado**
- **Validação de completude em `app/resumo_diario/redacao.py`** — depois das verificações existentes (vazia, limite, URLs, HTML, markdown, números inventados, títulos), nova verificação: **todo o número dos dados tem de aparecer na resposta**, senão cai no determinístico com motivo `número em falta (X)`. Formas alternativas legítimas contam via `numeros_normalizados()`: nomes de mês («8 de outubro» ≡ «08/10») e «14h» ≡ «14:00». **Sem alteração de BD.**
- **Prompt** — nova regra «Não omitas nada: meteorologia, eventos, tarefas e combustíveis têm todos de aparecer»; regra do extenso precisada (contagens por extenso OK; percentagens, temperaturas, horas e preços ficam em números).
- **Observabilidade em `app/resumo_diario/services.py`** — `_meteorologia_por_data()` regista `logging.warning` quando a API Open-Meteo falha ou devolve sem dados (antes: silêncio total, impossível distinguir «API falhou» de «LLM largou»).
- **Testes** — `tests/test_resumo_diario_fase4.py` passou de 22 para **24 testes**: `test_numeros_pt_datas_e_dias_da_semana_aceites` actualizado (recolha agora tem de sobreviver — completude), novos `test_completude_numeros_meteorologia_nao_pode_desaparecer` (regressão exacta do caso reportado) e `test_completude_formas_alternativas_contam`, mais asserção da nova regra no teste do prompt. Suite do módulo: **69 testes de resumo** (8+16+8+13+24) **todos a passar**, mais 20 de `pipe_tasks`.
- **Validação com LLM real** — 5 execuções locais com dados reais: 1 sucesso LLM (texto com meteorologia, ambos os títulos, ambas as datas — tom de assistente), 2 fallbacks por `título em falta`, 2 por `número inventado` (40, 1.749). A nova completude nunca disparou em falso; modelos gratuitos continuam instáveis (respostas vazias), o fallback cobre sempre.

**Notas de deploy**
- **Sem alteração de BD** — no PythonAnywhere: `git pull` → **Reload**. Validação: `flask db check` (limpo) e `pytest -q tests/test_resumo_diario*.py` (69 testes).

---

## [v1.8.1] — 2026-10-11
Resumo Diário — tom do LLM reescrito como assistente pessoal real.

**Alterado**
- **System prompt do Resumo Diário (fase 4)** — `MENSAGEM_SISTEMA` em `app/resumo_diario/redacao.py` reescrito para soar a assistente pessoal real, não a resumo gerado por máquina: cumprimento pelo nome do dia («Bom dia, sexta-feira!»), linguagem natural e descontraída («bora», «dá para», «não te esqueças»), transições suaves entre tópicos, sem rótulos secção («Meteorologia:», «Tarefas:»). Todas as regras de segurança (números exactos, títulos preservados, sem markdown/HTML/URLs, fallback determinístico) mantêm-se intactas. **Sem alteração de BD.**
- **Testes** — `tests/test_resumo_diario_fase4.py::test_prompt_inclui_regras_dados_e_prazo_de_task` actualizado para verificar as novas strings do prompt (`tratados como texto simples`, `linguagem simples e direta`, `rótulos de secção`). Suite total: **67 testes de resumo** (8+16+8+13+22) a passar.

**Notas de deploy**
- **Sem alteração de BD** — no PythonAnywhere: `git pull` → **Reload** da aplicação. Validação: `flask db check` (limpo) e `pytest -q tests/test_resumo_diario*.py` (67 testes).

---

## [v1.8.0] — 2026-10-08
Resumo Diário — módulo completo, incluindo envio automático diário por Telegram e substituição dos avisos de tarefas e calendário para quem recebeu o resumo.

**Adicionado**
- **Resumo Diário completo** — geração determinística e configuração por utilizador, pré-visualização e envio manual, mais envio automático elegível por Telegram. A task diária executa combustíveis, resumo, avisos de tarefas e calendário nessa ordem; quem recebeu o resumo não recebe os dois avisos antigos nesse dia. Falhas do resumo preservam os avisos existentes.
- **Tabela e migrations** — `resumo_diario_configuracoes`, uma linha por utilizador com constraint única, criada pela revisão `3058f716df40` (`c420a200f2f2` → `3058f716df40`); `8f3b90a1c2d4` acrescenta `ultimo_envio`. A baseline e as migrations anteriores mantêm-se inalteradas.
- Migration `8f3b90a1c2d4`: acrescenta apenas a data do último envio bem-sucedido à configuração.
- **Testes** — `tests/test_resumo_diario.py` (8) e `tests/test_resumo_diario_fase2.py` (16). Suite total: **259 testes** (eram 243), mais 26 subtests.
- **Fase 3** — `tests/test_resumo_diario_fase3.py` (8 testes) e três casos em `tests/test_pipe_tasks.py` cobrem elegibilidade, sucesso/falha, token/chat em falta, reexecução, simulação, isolamento e precedência da task. Total: 270 testes recolhidos. Os 48 testes de resumo e tasks passaram com Python 3.14 e shim de Pillow. A cadeia completa de migrations foi aplicada numa SQLite `:memory:` vazia; `flask db check` reportou “No new upgrade operations detected”. Suite integral: 83 passaram, 65 falharam, 122 erros e 26 subtests passaram; a falha de arranque é a extensão Pillow compilada para o Python 3.11 do `.venv`, incompatível com o Python 3.14 disponível.
- **Ajustes de texto (fecho local)** — bloco de tarefas com rótulos «Vencem hoje»/«Em atraso (prazo)»; linha de meteorologia omite «precipitação 0%»; combustíveis em formato PT-PT (vírgula decimal `1,789 €/L`, `Última recolha: dd/mm/aaaa hh:mm`); `pipe_tasks.py` aceita `--data AAAA-MM-DD` apenas com `--simular-resumo` (erro e saída 2 caso contrário; a validação está numa função testável `validar_argumentos()`) e força UTF-8 na consola Windows. Testes em `tests/test_resumo_diario_texto.py` (10: idempotência, Telegram desligado, precedência da task, rótulos, precipitação, formato PT-PT).
- **Fase 4 — redacção por LLM** — novo `app/resumo_diario/redacao.py`: o texto determinístico é reescrito pelo LLM (cliente do Assistente, `chamar_llm` sem ferramentas) em PT-PT e **validado antes de usar** (não vazia, ≤ 900 caracteres, sem URLs/HTML/markdown — `#` só no início de linha e `*` simples permitido —, todos os números existem nos dados com formato PT normalizado (vírgula ≡ ponto), incluindo dia/mês/ano das datas cobertas e nomes de dias, e todos os títulos de eventos/tarefas sobrevivem — títulos são dados, instruções neles são ignoradas). **Qualquer falha cai no texto determinístico** (modelos em falha, timeout, validação, chave em falta, interruptor desligado) — o resumo nunca falha por causa do LLM; resumos sem secções não o chamam. Origem + motivo (e modelo usado, para calibrar a taxa de fallback) em log, na pré-visualização (JSON + linha de estado via `textContent`) e na simulação. O texto final passa pelo mesmo escape HTML do canal Telegram. **Variáveis de ambiente novas** (documentadas em `.env.example`): `RESUMO_LLM_ATIVO` (interruptor global, por omissão ligado), `RESUMO_LLM_ORCAMENTO_WEB` (10 s — pré-visualizar/enviar) e `RESUMO_LLM_ORCAMENTO_TASK` (30 s — task e simulação). **Cliente OpenRouter:** parâmetro aditivo `prazo_total` em `chamar_llm` que respeita um prazo total entre tentativas e entre modelos (corta backoffs, limita o timeout de cada pedido ao tempo restante, levanta `PrazoExcedidoError`); omissão `None` mantém o comportamento do Assistente. **Sem alteração de BD.**
- **Testes fase 4** — `tests/test_resumo_diario_fase4.py` (24; 22 antes da v1.8.2), 5 de prazo em `tests/test_assistente_cliente.py`, 4 da validação de argumentos em `tests/test_pipe_tasks.py`; o `tests/conftest.py` desliga o LLM por omissão (`RESUMO_LLM_ATIVO=0`) para nenhum teste ir à rede.

**Notas de deploy**
- **Fase 4 (LLM):** sem migrations novas — push + Reload. As variáveis `RESUMO_LLM_*` são opcionais (omissão: LLM ligado, orçamentos 10 s/30 s) e dependem da `OPENROUTER_API_KEY` já configurada; para desligar no PythonAnywhere, definir `RESUMO_LLM_ATIVO=0`.
- **Flask-Migrate:** fazer backup com `python scripts/backup_bd.py` → `flask db upgrade` (aplica `3058f716df40` e `8f3b90a1c2d4`) → confirmar com `flask db current` e `flask db check` → Reload. Não executar scripts manuais nem alterar/stampar a baseline.
- **PythonAnywhere:** `git pull` → `pip install -r requirements.txt` → procedimento de migration acima → **Reload**. A cadeia foi validada numa SQLite `:memory:` vazia; `flask db check` não detectou operações pendentes. O ambiente local não permitiu validar a suite integral após a actualização.

---

## [v1.7.6] — 2026-10-08
Loja de Módulos — correcção de autorização no endpoint de activação.

**Corrigido**
- **Correcção de segurança — Loja de Módulos:** o endpoint `POST /modulos/api/toggle` deixou de confiar no `user_id` enviado pelo browser e usa `current_user.id`. Um utilizador autenticado já não pode activar ou desactivar módulos de outra conta. Incluído teste de regressão `tests/test_modulos_security.py`. **Sem alteração de BD.**

**Notas de deploy**
- **Sem alteração de BD** — no PythonAnywhere basta `git pull` e Reload da aplicação.
- Suite total após esta correcção: **243 testes** (eram 242), mais 26 subtests.

---

## [v1.7.5] — 2026-10-08
Assistente IA — anti-alucinação de meteorologia + validação em produção.

**Corrigido**
- **Assistente IA — anti-alucinação de meteorologia:** em 08/10/2026 o modelo respondeu com tabelas de temperaturas inventadas sem chamar `get_meteorologia` e inventou um falso limite ("previsão apenas até 14/10"), corrigindo só após o utilizador confrontar. Endurecidos `SYSTEM_PROMPT_LEITURA` e `SYSTEM_PROMPT_ESCRITA` (`app/assistente/contexto.py`): qualquer pergunta sobre tempo obriga a chamar primeiro a ferramenta, proibido apresentar valores sem resultado da ferramenta no turno, obrigatório citar local + fonte (Open-Meteo) + `meta.atualizada_em`, horizonte de 7 dias rolantes sem limite fixo inventado; a excepção de "pergunta simples" já não dispensa a ferramenta do tempo. Descrição de `get_meteorologia` (`app/assistente/ferramentas.py`) agora imperativa (OBRIGATÓRIO chamar antes de responder; nunca estimar). **Sem alteração de BD**.
- **Testes**: novo `tests/test_assistente_prompt_meteorologia.py` (6 testes + 8 subtests, asserções puras sobre strings sem BD/HTTP). Suite total: **234 testes** (eram 228).

**Notas de deploy**
- **Sem alteração de BD.**
- **PythonAnywhere:** `git pull` → `pip install -r requirements.txt` → **Reload** da aplicação. Validar `flask db check` (limpo) e a suite `pytest -q` (234 testes).

---

## [v1.7.4] — 2026-10-08
Assistente IA — reposição de `criar_tarefa` no `REGISTO_FERRAMENTAS` + teste de invariante registo↔definições.

**Corrigido**
- **Assistente IA** — reposta a entrada `'criar_tarefa': 'criar_tarefa'` em `REGISTO_FERRAMENTAS` (`app/assistente/ferramentas.py`). Tinha sido removida por engano no commit `0072033` (v1.7.2 — `get_meteorologia` substituiu a linha em vez de se somar a ela): a ferramenta continuava anunciada ao LLM (`DEFINICOES_FERRAMENTAS_ESCRITA_EXTRA`), mas o despachante `executar_ferramenta()` devolvia `{'erro': 'Ferramenta desconhecida: criar_tarefa'}`. O assistente reportava honestamente a falha («não foi possível criar… pede apoio técnico») em vez de fingir sucesso. **Sem alteração de BD**.
- **Testes**: novo `tests/test_assistente_registo.py` (8 testes, `unittest.TestCase` + `create_app('testing')`). Cinco testes de invariante que cruzam as três estruturas nos dois sentidos — toda a definição anunciada ao LLM tem registo, todo o registo tem definição, todo o registo aponta para função existente e chamável, `FERRAMENTAS_ESCRITA` coincide com as definições extra, sem nomes repetidos entre leitura/escrita — mais três de regressão (`criar_tarefa` registada; executa em modo escrita e cria na BD; bloqueada em modo leitura). Qualquer futura adição/remoção inconsistente falha aqui. Suite total: **228 testes** (eram 220).

**Notas de deploy**
- **Sem alteração de BD.**
- **PythonAnywhere:** `git pull` → `pip install -r requirements.txt` → **Reload** da aplicação. Validar `flask db check` (limpo) e a suite `pytest -q` (228 testes).

---

## [v1.7.3] — 2026-10-08
Seed de listas/concelhos + recolha inicial no `criar_admin.py`.

**Adicionado**
- **Seed de admin** — `app/combustiveis/seed.py` com `semear_concelhos_predefinidos` (constante `CONCELHOS_PREDEFINIDAS`: Braga, Vila Verde, Amares). `scripts/criar_admin.py` agora, após criar o admin (ou detectar que existe), aplica seed de listas de tarefas + concelhos + recolha inicial de postos (API Aberta, se tabela vazia e `APIABERTA_API_KEY` definida). Recolha envolvida em try/except — nunca falha a criação do admin; salta com aviso se sem chave; não recolhe se já existem postos. Ambas as funções de seed são idempotentes (nunca duplicam nem sobrescrevem).
- **Testes**: novos `tests/test_criar_admin.py` (7 testes) e `tests/test_combustiveis_seed.py` (3 testes). Suite total: **220 testes** (eram 210).

**Notas de deploy**
- **Sem alteração de BD.**
- **PythonAnywhere:** `git pull` → `pip install -r requirements.txt` → **Reload** da aplicação. Validar `flask db check` (limpo) e a suite `pytest -q` (220 testes).

---

## [v1.7.2] — 2026-10-07
Assistente IA — ferramenta de leitura `get_meteorologia` (previsão Open-Meteo da localização guardada).

**Adicionado**
- **Assistente IA** — nova ferramenta de leitura `get_meteorologia(user_id, detalhado=False)` em `app/assistente/ferramentas.py`. Consulta a previsão meteorológica (atual + 7 dias) da localização que o utilizador guardou no módulo Meteorologia (Etapa A). Via única: query à `LocalizacaoMeteorologia` do utilizador + `obter_previsao(latitude, longitude)` do serviço. Payload compacto (`local`, `atual`, `diaria`×7, `meta`) e detalhado (`horaria` reduzida — 12 itens de 2 em 2 h — sem `diaria`). Mensagens de erro em PT-PT formal, conciso, sem exclamações, com `→` para UI (ex: "Defina primeiro a localização em Meteorologia → Definir localização e volte a perguntar."). Registada em `DEFINICOES_FERRAMENTAS_LEITURA` e `REGISTO_FERRAMENTAS` (8.ª ferramenta de leitura). **Sem alteração de BD**.
- **System prompts** actualizados em `app/assistente/contexto.py`: `SYSTEM_PROMPT_LEITURA` e `SYSTEM_PROMPT_ESCRITA` incluem meteorologia nas capacidades; regra explícita de que a ferramenta devolve **só a localização guardada** (para outra localidade, o modelo encaminha para o módulo sem reutilizar os dados).
- **Testes**: novo `tests/test_assistente_meteorologia.py` (14 testes, `unittest.TestCase` + `create_app('testing')` + `unittest.mock.patch('app.meteorologia.services.requests.get')`). Cobrem: registo/definição, sem localização, API indisponível, payload compacto com chaves esperadas, detalhado sem `diaria` e com `horaria` reduzida, isolamento entre utilizadores, tamanho do JSON SERIALIZADO (`_serializar_resultado_tool`) ≤ 2000 chars em compacto (7 dias), detalhado e pior-caso (nome de local no teto de 120 chars). Suite total: **210 testes** (eram 196).

**Notas de deploy**
- **Sem alteração de BD** — a ferramenta lê a tabela `meteorologia_localizacao` (já criada pela migration `c420a200f2f2` do módulo Meteorologia).
- **PythonAnywhere:** `git pull` → `pip install -r requirements.txt` → **Reload** da aplicação. Validar `flask db check` (limpo) e a suite `pytest -q` (210 testes).

---

## [v1.7.1] — 2026-10-07
Dashboard — badge de estado removido dos cards.

**Alterado**

- **Dashboard** — o badge de estado (`ok` / `nao_configurado` / `indisponivel`) deixou de ser exibido nos cards de resumo (`app/templates/dashboard.html`). Quando o módulo tem dados, apenas as contagens aparecem (ex: "3 Pendentes", "12 Total"); quando não tem dados, o card fica só com ícone + nome. A mudança foi feita por considerar o estado **redundante**: a própria presença das contagens confirma que o módulo está activo e a fornecer informação. A lógica dos providers (`app/tarefas/dashboard.py`, `app/calendario/dashboard.py`) e o contrato (`app/dashboard/base.py`) mantêm-se intactos — o `estado` continua a ser calculado internamente (SQL por utilizador, `try/except` que transforma falhas em `indisponivel`), e os 14 testes `tests/test_dashboard.py` continuam a passar. CSS removida: `.card-status`, `.status--ok/--nao_configurado/--indisponivel`, `.card-sin-dados` em `pipe.css`.

**Notas de deploy**

- Sem alteração de BD nem de JS — no PythonAnywhere: push + Reload.

---

## [v1.7.0] — 2026-10-07
Dashboard — resumos por provider + módulo Meteorologia (previsão do tempo).

**Adicionado**

- **Dashboard com resumos por provider (v1.7.0):** evolução da dashboard (`/`, `app/templates/dashboard.html`) de um catálogo de links estáticos para um painel que apresenta, para cada módulo ativo, um resumo dos seus dados. Nova camada `app/dashboard/` com contrato (`base.py`: `Estado`, `Metrica`, `DashboardProvider`), registry explícito (`registry.py` com `carregar_providers()` chamado em `create_app`) e providers para **Tarefas** (`app/tarefas/dashboard.py`: total / pendentes / em atraso / concluídas_hoje) e **Calendário** (`app/calendario/dashboard.py`: hoje / próximos 7 dias / total). Template em layout híbrido com fallback clássico automático (`resumos is none` ou módulo sem provider) — regressão zero. SQLs reutilizadas das rotas existentes e de `get_resumo_geral` do Assistente IA, sempre filtradas por `user_id`, sem chamadas HTTP externas na renderização síncrona de `/`. CSS: `.cartao-modulo--resumo`, `.card-status`, `.status--ok/--nao_configurado/--indisponivel`, `.card-metricas`, `.metrica`, `.card-sin-dados` em `pipe.css`.
- **Módulo Meteorologia** (previsão do tempo): novo módulo `app/meteorologia/` com Etapa A (localização) e Etapa B (previsão) completos. Modelo `LocalizacaoMeteorologia` (`meteorologia_localizacao`: `user_id` único, `nome`, `latitude`, `longitude`, `pais`, `regiao`, `timezone`, `atualizada_em`) — 1 localização por utilizador. Serviços em `services.py` (Open-Meteo Geocoding + Forecast, sem chave API, `timeout=8`, `User-Agent` próprio) — `pesquisar_locais`, `guardar_localizacao`, `obter_previsao`, `obter_previsao_utilizador`, mapeamento WMO + emoji + vento cardinal. Payload devolve `atual` (12 campos: temperatura, sensação térmica, humidade, precipitação, probabilidade, WMO, vento, UV, máx/mín do dia), `horaria` (24h) e `diaria` (7 dias). Rotas: `GET /meteorologia/`, `GET /meteorologia/localizacao`, `GET /meteorologia/api/pesquisar?q=` (30/min), `POST /meteorologia/api/localizacao` (10/min). Regras de resiliência: API indisponível → mensagem amigável (200, nunca 500); campos ausentes → "—"; sem localização → estado vazio com botão "Definir localização". Registado em `MODULOS_DISPONIVEIS` (`'meteorologia'`, ícone 🌤️). Migração `c420a200f2f2` (baseline `3b14f5bd26a5` → `c420a200f2f2`). Template server-side puro (Jinja), sem JS na previsão; AJAX só da pesquisa/gravação de localização. Design no padrão PIPE (tokens claro/escuro, cards, botões).
- Testes: novo `tests/test_dashboard.py` (14) + novo `tests/test_meteorologia.py` (36).

**Testes:** nova suite `tests/test_dashboard.py` (14 testes: registry, providers, isolamento de utilizador, fallback clássico, **test que `/` não faz HTTP externo**) + `tests/test_meteorologia.py` (36 testes: Etapa A — login obrigatório, pesquisa, gravação, isolamento; Etapa B — estado vazio, previsão realista, API em baixo 200, campos em falta, isolamento); suite total: **182 testes** (eram 146).

**Notas de deploy**

- **Sem alteração de BD para o dashboard** — no PythonAnywhere: push + Reload.
- **Alteração de BD — obrigatório no PythonAnywhere:** `flask db upgrade` (aplica a nova migration `c420a200f2f2_adiciona_meteorologia_localizacao.py` — cria `meteorologia_localizacao`) → confirm `flask db current`/`flask db check` → **Reload**. Confirmar hosts Open-Meteo (`open-meteo.com`) com `curl` no terminal do PA antes do deploy (whitelist de endpoints públicos).
- A baseline `3b14f5bd26a5` é imutável; esta é a primeira nova revision a partir dela.
- Validação: todos os 182 testes a passar; renderização de `GET /` com resumos de Tarefas/Calendário; `GET /meteorologia/` com e sem localização; smoke real da previsão Open-Meteo.

---

## [v1.6.0] — 2026-10-06
Flask-Migrate — adoção do versionamento de esquema com revisão única de baseline.

**Adicionado**
- Extensão Flask-Migrate: `migrate = Migrate()` em `app/extensions.py`, `migrate.init_app(app, db, render_as_batch=True)` em `app/__init__.py` (linha 54) e `Flask-Migrate` no `requirements.txt`.
- Pasta `migrations/` com **uma única revisão** de baseline `3b14f5bd26a5` (`down_revision = None`) — `op.create_table` para as 22 tabelas do modelo (inclui `ativo`/`ciclos_ausente`, `mailjet_message_id`/`email_estado`/`email_verificado_em`, `evento`, `cofre_configs`/`cofre_passwords`), sem `if_not_exists` nem condicionais. Validado de ponta a ponta numa BD vazia: `flask db upgrade` sem erros, `flask db check` → "No new upgrade operations detected.".
- `db.create_all()` passou a correr **só** em ambiente de testes (`TestingConfig.TESTING`); o seed de `EstadoAtualizacaoCombustiveis` usa `sqlalchemy.inspect` dentro de `try/except` com rollback e log.
- Teste `test_calendario_avisa_no_dia` deixa de depender da hora do dia (subclasse `_DatetimeFixo` fixada às 09:00 de `hoje`, evento às 15:00, com verificação do assunto/corpo "hoje"). Suite: 146 testes.

**Corrigido**
- `User.is_admin` alinhado com a BD de produção: `nullable=False` com `server_default=0` — a correcção está **integrada na baseline** `3b14f5bd26a5` (commit `daf9ab0`).

**Notas de deploy**
- **Adopção inicial da baseline — executada em 2026-10-06:** no PythonAnywhere, `flask db check` (limpo) → `flask db stamp 3b14f5bd26a5`. A baseline **não** foi executada sobre os dados existentes (a produção já continha o esquema completo); o `stamp` apenas registou a revisão correspondente.
- **Futuras alterações de esquema:** alterar modelos → `flask db migrate` → rever a migration → testar → `python scripts/backup_bd.py` → `flask db upgrade` → `flask db current` / `flask db check`. O `stamp` **não** é o procedimento normal para migrations futuras; a baseline `3b14f5bd26a5` é imutável (alterações criam novas revisions).

---

## [v1.5.10] — 2026-10-02
Combustíveis — heurística de deduplicação de postos pela chave conservadora nome+morada+concelho.

**Adicionado**
- Nova função `combustiveis/services.py::obter_ids_duplicados()` — identifica postos que são o **mesmo posto físico** devolvido pela API Aberta sob IDs diferentes (re-atribuição DGEG), com chave conservadora `nome+morada+concelho` normalizados (`casefold` + colapso de espaços) e um vencedor por grupo (activo > posto com preços > recolha mais recente > ID mais baixo).

**Corrigido**
- A exclusão de duplicados passou a ser só no ambiente de leitura (`obter_precos_para_concelhos`, `obter_tipos_combustivel_disponiveis`, contagem `total_postos` do dashboard), complementando `obter_ids_postos_obsoletos()` (dados congelados), sem alteração de BD e reversível sem perda de histórico.

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload.
- Os "Santos da Cunha 6 - Logística e Transportes, Lda." (IDs `65182`/`65183`/`65184`/`65771`) são **4 estações físicas distintas** do mesmo operador — confirmadas no site do operador — e não são fundidas.
- O par `66475` "E.S. FERREIROS" / `95233` "Posto Ferreiros- ESO305" já estava coberto pelo blocklist `NOMES_IGNORADOS`.
- Uma heurística por *morada+concelho* (como sugeria a pendência original) teria fundido erroneamente estações gémeas reais: "Ilídio Mota - Palmeira 1/2", "CEPSA ÓRFÃOS - I/II" e "REPSOL - BRAGA - PISCINAS I/II". Por isso a chave exige os **três** campos.
- Verificação nos 75 postos reais: 0 duplicados detectados; `sha256` da BD inalterado.
- Novos testes: `tests/test_combustiveis_dedup.py` (11 testes). Suite total: 146 testes pytest.

---

## [v1.5.9.1] — 2026-10-01
Ajuste visual — Assistente IA: cores e contraste dos balões de conversa (claro e escuro).

**Adicionado**
- Novos tokens semânticos no `app/static/css/pipe.css`: `--cor-balao-assistente` (escuro `#2b3149`, claro `#eff2f8`) + `--cor-balao-assistente-borda` (escuro: tinte âmbar `rgba(245,158,11,0.45)`, claro `#c9cdd8`), faixa lateral âmbar de 3px (`border-left`) e relevo subtil (`box-shadow`).
- Tema claro: overrides `[data-theme="light"]` para os balões.
- O balão do utilizador mantém-se âmbar (`#f59e0b`), o assistente não partilha mais `--cor-superficie-2` e fica invisível sobre a superfície do chat.

**Alterado**
- Cache-buster em `app/templates/base.html` passou de `?v=6` para `?v=7`.

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload (alteração só no `pipe.css`).
- Validação: CSS com profundidade de chaves equilibrada + **53 testes pytest do Assistente IA** a passar, sem regressão.

---

## [v1.5.9] — 2026-10-01
Calendário — janela de detalhe do evento (read-only) ao clicar no evento.

**Adicionado**
- Novo modal read-only `#modal-detalhe` (`app/templates/calendario/index.html`): barra de cor, título, data pt-PT (duas datas se multi-dia), intervalo `HH:MM – HH:MM` ou "Dia inteiro", localização, descrição e badge de notificação; botões **Editar** (fecha o detalhe e abre o modal de edição), **Apagar** (`confirm` + `DELETE`) e **Fechar**.
- Funções inline: `abrirDetalhe()`, `editarEDetalhe()`, `apagarEDetalhe()`, `fecharDetalhe()`/`fecharDetalheOverlay()`, `formatarDataDetalhe()`, `formatarHoraDetalhe()`.
- Gatilho trocado: clicar na pílula (vista Mensal) ou linha (vista Agenda) abre o detalhe; os botões rápidos ✏️/🗑️ mantêm-se com `event.stopPropagation()`.
- CSS `.detalhe-*` no tema escuro + overrides `[data-theme="light"]` (paleta Google Calendar).

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload (sem bump do cache-buster — alterações só no `<style>`/`<script>` inline do template; os dados vêm da API `GET /calendario/api/eventos` já existente).
- Validação: 135 testes pytest a passar + renderização de `GET /calendario/` com os marcadores do modal presentes + `node --check` no JS inline (exit 0).

---

## [v1.5.8] — 2026-10-01
Notificações — avisos de tarefas no dia do prazo + lembretes de eventos no calendário (`pipe_tasks.py`).

**Adicionado**
- `tarefa_tarefas()`: avisar também **no dia do prazo** (`data_limite <= hoje`) e em todos os dias de atraso até concluir (1 mensagem por utilizador: secções "Vencem hoje" / "Em atraso", `tipo='tarefa_lembrete'`).
- Nova `tarefa_calendario()`: lembretes de eventos **no dia anterior** ("Amanhã") e **no dia** ("Hoje"), agrupados por utilizador (`tipo='evento_lembrete'`), ignorando eventos já iniciados e respeitando o toggle `notificar`.

**Alterado**
- Campo único `Evento.notificado_em` cobre os dois avisos: véspera grava D−1, dia do evento grava D — **sem migração de BD**.
- `app = create_app()` movido para dentro de `if __name__ == '__main__'` (importar o script não cria mais a app com a BD real).
- Hora da scheduled task corrigida para **07:00** em todo o lado (docstring e `Estado_Atual.md` diziam 23:00/08:00).

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload.
- Novo `tests/test_pipe_tasks.py` (13 testes, `notification_service.send` mockado).

---

## [v1.5.7] — 2026-10-01
Tarefas — listas predefinidas no registo de contas novas.

**Adicionado**
- Novo ficheiro `app/tarefas/seed.py` com a constante `LISTAS_PREDEFINIDAS` (Pessoal 📌, Casa 🏠, Trabalho 💼, Compras 🛒 — ordem 0–3, emoji em `String(8)`) e a função `semear_listas_predefinidas(user_id)`.
- A função é chamada por `registo_com_convite` (`app/auth/routes.py`) logo após o `flush()` do utilizador — num único commit, tudo ou nada. É idempotente: só semeia se o utilizador não tiver **nenhuma** lista (nunca apaga nem duplica).

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload.
- Só afecta contas novas; contas existentes mantêm as listas (decisão: semear apenas no registo).
- Novo `tests/test_tarefas_listas_predefinidas.py` (registo ponta a ponta via convite + não-alteração de listas existentes + idempotência). Suite total: 122 testes.

---

## [v1.5.6] — 2026-10-01
Calendário e Tarefas — ajustes de frontend: vista mensal por defeito, modo claro estilo Google Calendar, concluídas ocultas.

**Alterado**
- **Calendário — vista Mensal por defeito:** tab «Mensal» activa, `#vista-agenda` oculto, `vistaActual = 'mensal'`, init a chamar `mudarVista('mensal')`.
- **Calendário — modo claro estilo Google Calendar:** nova secção prefixada `[data-theme="light"]` no template (superfícies brancas, bordas `#dadce0`, texto `#3c4043`/`#70757a`, hover `#f1f3f4`, overlay `rgba(32,33,36,0.55)`), mantendo acentos âmbar PIPE; anel do selector de cor passa de branco para âmbar.
- **Calendário — cores:** 11 overrides `[data-theme="light"] .cal-pilula.evento-<cor>` no `pipe.css` (fundo tintado + texto escuro, pares estilo Google/Material), aplicados apenas às pílulas; botão Apagar do modal em vermelho Google `#c5221f`.
- **Tarefas — concluídas ocultas:** `#lista-concluidas` arranca com `display:none` e botão "▸ mostrar", aberto apenas quando `filtro == 'concluidas'`; `filtrarTarefas()` ganha `FILTRO_ACTUAL` via `tojson`.

**Alterado**
- Cache-buster em `base.html` de `?v=5` para `?v=6`.
- Modo escuro intocado.

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload (service worker network-first para CSS/HTML).
- Validação: 119 testes pytest + smoke de 22 verificações com `create_app('testing')`.

---

## [v1.5.5] — 2026-09-30
Assistente IA — filtro por posto em `get_combustiveis` e entrega de resultados grandes.

**Adicionado**
- Novo argumento `posto` em `get_combustiveis` (`app/assistente/ferramentas.py`): compara com **nome e marca**, insensível a acentos/maiúsculas; aplica-se antes de `apenas_mais_barato`; error orientador com até 15 postos sugeridos (`LIMIAR_POSTOS_SUGERIDOS = 15`) quando não encontra.
- `get_resumo_geral` alarga (concelhos de combustíveis, nº de postos com preço, mais barato por combustível ou nota de que falta configurar).

**Corrigido**
- Serialização de resultados degradável progressivamente (`LIMITES_ITENS_DEGRADACAO` = 10 → 8 → 5 → 3 → 1 itens) em vez de descartar o resultado inteiro quando excede o tecto `LIMITE_CHARS_TOOL_RESULT` (2000).
- Payload de `get_combustiveis` sem `morada`/`data_recolha` por registo (frescura global em `recolha`; DGEG em `data_dgeg`): 14 registos = 2 294 chars, lista do concelho chega com 8 de 14 registos sem aviso.

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload.
- Validação: 119 testes pytest (novo `tests/test_assistente_contexto_truncagem.py` + 11 casos de `posto`) + smoke real contra a BD (75 postos): "Pingo Doce de Vila Verde" + gasóleo → `PD VILA VERDE` a 2,129 €/L; sem filtros, 213 registos em 1 759 chars (antes: aviso, zero dados).

---

## [v1.5.4] — 2026-09-30
Cofre — distribuição da extensão Chrome a partir do próprio PIPE.

**Adicionado**
- Rotas `GET /passwords/extensao/download` (ambos `@login_required`, `app/passwords/routes.py`): gera ZIP em memória da pasta `chrome-extension/` (nome `pipe-cofre-extensao-<versão>.zip`, prefixo `chrome-extension/` em cada entrada) e página do guia em HTML (`app/templates/passwords/guia_extensao.html`, conversão de `docs/guia-extensao-chrome.md`).
- Bloco CSS escopado `.guia-extensao`/`.guia-nota` no `pipe.css` e entrada na página `/passwords/` com os botões de download e guia.
- Novo `tests/test_extensao_distribuicao.py` (8 testes: conteúdo do ZIP, manifest MV3, exigência de sessão, guia, entry point).

**Corrigido**
- Constantes do Assistente IA (`MODELO_DEFAULT`/`_MODELOS_FALLBACK_BRUTOS` em `tests/test_assistente_cliente.py`) actualizadas para a fila da v1.5.3 — correção pré-existente do commit `ecf154d`.

**Alterado**
- Cache-buster em `base.html` de `?v=4` para `?v=5` (lição da v1.4.14 — nginx do PA cacheia estáticos).

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload (a pasta `chrome-extension/` já vem no repositório).
- Suite total: 98 testes pytest (eram 90).

---

## [v1.5.3] — 2026-09-29
Assistente IA — fila de modelos reordenada.

**Alterado**
- Modelo principal: `inclusionai/ling-3.0-flash-sante:free` (default em `app/assistente/cliente.py` e via `OPENROUTER_MODEL` no `.env`).
- Removidos `nex-agi/nex-n2.5-mini:free` e `inclusionai/ling-3.0-flash-fin:free`; adicionado `poolside/laguna-s-2.1:free` como 2.º fallback.
- Nova ordem: `ling-3.0-flash-sante` → `poolside/laguna-s-2.1` → `liquid/lfm-2.5-2.6b` → `nvidia/nemotron-3-super-120b` → `nvidia/nemotron-3-ultra-550b`.
- `dots-studio/dots-3-note-preview:free` testado (erro de tool calls 4.75%, structured outputs 25.08%) e descartado.

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload.

---

## [v1.5.2] — 2026-09-25
Convites — confirmação de entrega dos emails no Mailjet + verificação no painel.

**Adicionado**
- `EmailChannel.enviar()` guarda o resultado em `self.ultimo_resultado` (`MessageID` + motivo de falha; retorno bool mantém-se); ganha `consultar_estado(message_id)` (consulta `/REST/messagehistory/{id}` + `/REST/message/{id}`, com estado, cronologia de eventos e motivo do bounce).
- Modelo `Convite`: 3 colunas novas (`mailjet_message_id`, `email_estado`, `email_verificado_em`) + método `estado_email()`.
- Novo endpoint `GET /admin/convites/<id>/estado-email` (400 sem ID, 502 se o Mailjet falhar, nunca destrói estado anterior; guarda `email_verificado_em`); a tabela `/admin/convites` ganha coluna "Email (Mailjet)" com badge + botão 🔄 (hover com cronologia + motivo).
- Script `scripts/verificar_mailjet.py --ligar-convites` liga convites antigos sem ID (pareamento por email + proximidade ≤ 2h) — os 2 convites existentes já estão ligados (`gardengate` → `1152921544892419067`, `yahoo` → `288230416497838458`, ambos `sent`).
- Scripts de migração/diagnóstico com stdout UTF-8 corrigidos (bug do Windows cp1252) e `try/except` de rede em `_email_do_contacto`.

**Corrigido**
- Causa raiz da deliverability: `MAILJET_FROM_EMAIL=pipe.notificacoes@outlook.com` não estava alinhado com SPF/DKIM → DMARC falha → Gmail rejeita (`550 5.7.40`) e o resto vai para spam. **Resolvido** fora do CHANGELOG: domínio próprio autenticado no Mailjet + `MAILJET_FROM_EMAIL=pipe@<domínio-próprio>` — os emails de convite já não caem em spam.

**Notas de deploy**
- **Alteração de BD — obrigatório no PythonAnywhere após o deploy:** `python scripts/migrar_convites_mailjet.py` (adiciona as 3 colunas em `convites`; idempotente — o `create_all()` não faz `ALTER TABLE`, e sem as colunas as queries ao modelo rebentam com `no such column`).
- Novo `tests/test_convites_email.py` (+14 testes: canal, geração, endpoint, renderização da página, caminhos de falha). Suite total: 90 testes pytest + `node --check` no JS extraído do template.

---

## [v1.5.1] — 2026-09-24
Extensão Chrome do Cofre — quatro correções de captura/409/alerts.

**Corrigido**
- **Captura presa em todos os separadores:** `pendingCapture` passou a ser limitado ao site de origem (comparação por domínio via `dominioDeUrl()`) com TTL de 15 min (`COFRE_SESSION_TIMEOUT`); noutros sites aparece só como nota informativa com opção de descartar.
- **O PIPE era capturado:** `content.js` agora ignora a origem configurada (`pipeOrigin`), a produção e as rotas `/auth`|`/passwords` do servidor local (`localhost`/`127.0.0.1`, qualquer porta).
- **«Guardar» falhava sem saída:** 409 passa a devolver `id`/`dominio`/`username` → popup oferece "Actualizar entrada" (PUT) em vez de erro.
- **`alert()` no popup:** todos substituídos por mensagens inline em `#mensagem`; botão 📋 copiar corrigido (`onclick` inline bloqueado pela CSP MV3 → listeners por JS); botão de refresh renomeado para "↻ Actualizar lista"; links de login seguem `pipeOrigin` configurado; `background.js` propaga `status`/`dados` dos erros.

**Alterado**
- `manifest.json` → versão **1.0.1**; ícones `icon48.png`/`icon128.png` incluídos (gerados por `scripts/gerar_icones_extensao.py`).
- Novo teste de regressão `tests/test_cofre.py::test_duplicado_devolve_id_e_actualiza_pela_extensao` + `tests/test_extensao_js.py` (harness Node: 22 verificações sobre content script e funções puras do popup).

**Notas de deploy**
- **Sem alteração de BD** (apenas um campo novo no JSON do 409). No PythonAnywhere: push + Reload.
- Suite total: 76 testes pytest (eram 74).

---

## [v1.5.0] — 2026-09-24
Cofre de Passwords com extensão Chrome MV3.

**Adicionado**
- Módulo Passwords deixou de ser stateless: novas tabelas `cofre_configs` + `cofre_passwords`; novo `app/passwords/crypto.py` (AES-256-GCM, chave de 32 bytes derivada por PBKDF2-SHA256 com `COFRE_KDF_ITERATIONS = 600 000`, verificação da password mestra por bcrypt).
- Chave cifrada só em Flask-Session server-side (`SESSION_TYPE='filesystem'`, `instance/flask_session/`), expira em `COFRE_SESSION_TIMEOUT = 900 s`; expira apenas as chaves do cofre (`session.pop`), sem deslogar o utilizador.
- API `/passwords/api/cofre/*` (estado, activar, desbloquear, bloquear, alterar-password, CRUD, importar-CSV do Chrome), sempre filtrada por `user_id` (anti-IDOR) + deduplicação por domínio normalizado (`extrair_dominio()`, única fonte de verdade).
- Novo `GET /passwords/api/csrf-token` (token **assinado**, `generate_csrf()`) para o JS do cofre e a extensão; `base.html` expõe o token por `<meta name="csrf-token">`.
- Segurança cross-site: CORS restrito por `COFRE_CORS_ORIGINS` (`chrome-extension://<ID>`), `SESSION_COOKIE_SAMESITE='None'` + `Secure=True` em produção (`Lax` em desenvolvimento).
- Extensão Chrome MV3 em `chrome-extension/` (manifest, service worker, popup, content script com heurística de captura só em forms de login; origem configurável em `chrome.storage.local.pipeOrigin`, default PythonAnywhere).

**Corrigido**
- Regressão de BD: um `pytest` apagou `instance/pipe.db` (`test_cofre.py` reescrevia `SQLALCHEMY_DATABASE_URI` depois de `create_app()` — engine fixado em `db.init_app()`; `drop_all()` apagou 21 tabelas). Correções: `TestingConfig` define tudo o que é lido em `create_app()` (SQLite em memória + `SESSION_FILE_DIR` temporário), `tests/conftest.py` bloqueia `db.drop_all()` com BD de ficheiro, regressão em `tests/test_isolamento_bd.py`, `scripts/criar_admin.py` passa a criar com `is_admin=True` (sem isso ficava-se sem acesso), novo `scripts/backup_bd.py` (mantém as últimas 10 cópias em `instance/backups/`). `sha256` da BD verificado inalterado em corridas completas.

**Notas de deploy**
- **Alteração de BD — obrigatório no PythonAnywhere:** `pip install -r requirements.txt` (Flask-Session, flask-cors, cryptography, bcrypt) + `db.create_all()` (cria `cofre_configs`/`cofre_passwords` no primeiro reload) + `COFRE_CORS_ORIGINS` no `.env` + Reload. Confirmar `SESSION_COOKIE_SAMESITE=None` em produção.
- Novo `tests/test_cofre.py` (31 testes — ciclo completo: activar, desbloquear, CRUD, alterar-password, dedup, bloqueio por inactividade, isolamento) + plano de correcção em `docs/plano-cofre-passwords.md`. Suite total: 74 testes pytest (eram 42).

---

## [v1.4.15] — 2026-09-23
Assistente IA — limites de caracteres no histórico de sessão.

**Adicionado**
- `MAX_CHARS_POR_MENSAGEM = 3000` (cada mensagem truncada) e `MAX_CHARS_HISTORICO_TOTAL = 8000` (orçamento total do histórico em sessão, com remoção automática das mensagens antigas); `max_tokens: 1000` no payload da OpenRouter.
- Funções auxiliares em `assistente/contexto.py`: `_truncar_listas()` (corte estrutural de listas, evita JSON inválido), `_serializar_resultado_tool()` (tecto final de 2000 chars no JSON das tool results), `_limpar_historico()` (3 cortes sucessivos: por mensagem, remoção de antigas, orçamento total) e `_tamanho_historico()`.

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload.
- O corte só afeta o que fica guardado para pedidos seguintes, nunca a resposta actual.

---

## [v1.4.14 (fix)] — 2026-09-21
Caching estático — correção do cache-buster no PythonAnywhere.

**Corrigido**
- O nginx do PythonAnywhere cacheia ficheiros estáticos ignorando query params; o `pipe.css` com as regras de tabelas Markdown foi actualizado mas o `base.html` ainda usava `?v=3` → a produção carregava o CSS antigo sem as regras. Incrementado para `?v=4` no `<link>` do CSS e no `<script>` do JS.
- Commit `70a8d12`. Lição: bumpar o cache-buster **e** verificar em produção (o service worker também precisa de bump).

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload.

---

## [v1.4.13] — 2026-09-21
Assistente IA — renderização de **tabelas** Markdown no chat.

**Adicionado**
- Função `processarTabela()` inline em `app/templates/assistente/index.html` (~40 linhas de regex vanilla): detecta blocos Markdown (`| cabeçalho |`, `|---|`, `| dados |`) e converte em `<table>` com `<thead>`/`<tbody>`.
- Regras CSS em `app/static/css/pipe.css` para `.chat-bubble table`, `th`, `td`, `tr:hover` — respeitam tokens claro/escuro.
- O parsing de tabelas ocorre **antes** do de parágrafos, capturando primeiro os blocos de tabela.

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload.

---

## [v1.4.12] — 2026-09-21
Assistente IA + Combustíveis — ferramenta `get_combustiveis` e boas-vindas curtas.

**Adicionado**
- Nova ferramenta de leitura `get_combustiveis(user_id, tipo_combustivel=None, concelho=None, apenas_mais_barato=False, limite=20)` (`app/assistente/ferramentas.py`): delega em `combustiveis_services.obter_precos_para_concelhos` (herda exclusão de postos arquivados/obsoletos e `NOMES_IGNORADOS); normalização de acentos via `_normalizar_texto()` (NFD + remoção de diacríticos) para match de concelhos e combustíveis; resposta inclui sempre `recolha` (`ultima_atualizacao`, `ultima_execucao_sucesso`, `mensagem_erro`).
- `get_resumo_geral` alarga (concelhos, nº de postos com preço, mais barato).
- System prompts (`SYSTEM_PROMPT_LEITURA`/`SYSTEM_PROMPT_ESCRITA`) mencionam combustíveis (regra: nunca inventar postos/preços/concelhos, €/L com 3 casas, citar data da recolha).

**Alterado**
- Boas-vindas do chat de 9 linhas para 3 (saudação + estado do modo + "Em que posso ajudar?"); capacidades移 para o subtítulo do cabeçalho.

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload.
- Validação: `tests/test_assistente_combustiveis.py` (20 testes, 42 no total); smoke directo contra BD real (Vila Verde, mais barato `PD VILA VERDE` a 2,113 €/L) + smoke ponta a ponta contra a OpenRouter ("Onde está o gasóleo mais barato?" → tool call correcta; "preço em Lisboa?" → encaminha para Definições).
- **Combustíveis fase 1.3.x:** este é o ponto em que o módulo é integrado no Assistente IA (o módulo foi introduzido na v1.4.2).

---

## [v1.4.11] — 2026-09-21
Assistente IA — renderização de **Markdown** no chat.

**Adicionado**
- Função `markdownToHtml()` inline em `app/templates/assistente/index.html` (~60 linhas de regex vanilla): converte `**negrito**`, `*itálico*`, `# headers`, `- listas`, ```blocos de código```, ``inline``, `> citações`, links em HTML, aplicado a `wrapper.innerHTML`.
- Fluxo: `escaparHtml(texto)` (XSS) → `markdownToHtml()` (sintaxe).
- Regras CSS em `pipe.css` para `.chat-bubble strong`, `em`, `code`, `pre`, `ul`, `li`, `blockquote`, `h3/h4/h5`, `a` — tokens claro/escuro.

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload.

---

## [v1.4.10] — 2026-09-18
Combustíveis — regra geral de obsolescência (30 dias) + inclusão do DJB no blocklist.

**Adicionado**
- Constante `MAX_DIAS_PRECO_ATIVO = 30` e helper `obter_ids_postos_obsoletos()` — exclui no ambiente de leitura (`obter_precos_para_concelhos`, `obter_tipos_combustivel_disponiveis`, contagem `total_postos` do dashboard) postos cuja actualização DGEG tem mais de 30 dias ou cujo nome está bloqueado.

**Corrigido**
- `DJB COMBUSTIVEIS` (id 69288, dados de Abr/2026) incluído em `services.NOMES_IGNORADOS`; `scripts/remover_postos_ignorados.py` agora também limpa o DJB.
- Abordagem por ignorar (não arquivar), intencional: estes postos voltam em todas as recolhas (`ciclos_ausente=0`), o arquivamento automático não os apanha e um `ativo=False` seria revertido; a regra também cobre casos futuros sem lista manual, é reversível e preserva o histórico.

**Notas de deploy**
- **Alteração de BD — obrigatório no PythonAnywhere após o deploy, antes de abrir o dashboard:** `python scripts/remover_postos_ignorados.py` (idempotente; pode correr antes ou depois do reset).
- Validação: recolha forçada confirma 76 → 75 postos, sem regressão dos nomes bloqueados nem dos 4 homólogos frescos; mínimo gasolina 95 passa de 1,935 € (DJB) para 1,959 € (PLENERGY - BRAGA I); deteta um posto falso com dados de 8 meses; rollback confirma BD inalterada. 22 testes pytest.

---

## [v1.4.9] — 2026-09-18
Combustíveis — blocklist de postos obsoletos (fase 1.3.3) e limpeza na BD.

**Adicionado**
- Constante `NOMES_IGNORADOS` em `services.py` (E.S. FERREIROS, E.S. BRAGA PISCINAS I, E.S. BRAGA PISCINAS II, BP Braga João 21) + auxiliar `_nome_ignorado()` (comparação normalizada, insensível a caixa e espaços nas pontas).

**Corrigido**
- O filtro é a **primeira instrução** do ciclo de registos — os postos da lista nunca são criados, actualizados nem reactivados; se já existirem na BD, não contando como vistos, o arquivamento automático esconde-os ao 2.º ciclo (auto-curativo).
- Limpeza: `scripts/remover_postos_ignorados.py` (apaga os postos ignorados e o respectivo histórico por causa da FK; idempotente) — 80 → 76 postos, 12 registos de preço.

**Notas de deploy**
- **Sem alteração de BD** (a limpeza é um script de manutenção, não uma migração de esquema). No PythonAnywhere: `python scripts/remover_postos_ignorados.py`.
- Validação: recolha forçada após a limpeza confirma 76 → 76; card de gasóleo simples corrigido de 1,919 € (falso, Jul/2026) para 2,049 € (hoje). "DJB COMBUSTIVEIS" mantido por decisão explícita (não é duplicado; lidera o card de gasolina 95 com dados de Abril/2026 — polui o card e deve ser removido manualmente se necessário). 22 testes pytest.

---

## [v1.4.8] — 2026-09-18
Combustíveis — arquivamento automático de postos ausentes (fase 1.3.2) + reinício das tabelas.

**Adicionado**
- Novos campos `Posto.ativo` (Boolean, default `True`) e `Posto.ciclos_ausente` (Integer, default 0); constante `LIMIAR_CICLOS_AUSENTE = 2`.
- Cada recolha incrementa `ciclos_ausente` dos activos que não vieram na resposta; ao atingir 2 o posto vai para `ativo=False`. Reactivação automática ao reaparecer (`ativo=True`, `ciclos_ausente=0`).
- Arquivamento condicionado a recolhas sem erros (`len(erros) == 0`); filtro `Posto.ativo == True` em `obter_precos_para_concelhos` e na contagem do dashboard; chave `postos_arquivados` no retorno e no flash (com concordância singular/plural).

**Alterado**
- Reinício completo das tabelas de postos e histórico com `scripts/reset_postos_combustiveis.py` — preservando as definições do utilizador (95 → 80 postos).

**Notas de deploy**
- **Alteração de BD — obrigatório no PythonAnywhere após o deploy, antes de abrir o dashboard:** `python scripts/reset_postos_combustiveis.py` (drop das tabelas `combustiveis_precos_historico` + `combustiveis_postos` + `db.create_all()` + repovoamento imediato; cria as colunas `ativo`/`ciclos_ausente` que o `create_all()` sozinho não acrescenta; não toca em `combustiveis_utilizador_concelho` nem em `combustiveis_utilizador_combustivel`).
- Validação: 22 testes pytest + testes manuais (arquivamento ao 2.º ciclo, reactivação, 2.ª recolha sem subir contadores, render do dashboard e flash).

---

## [v1.4.7] — 2026-09-18
Assistente IA — ferramenta `get_cambio` com taxas em tempo real.

**Adicionado**
- Nova ferramenta de leitura `get_cambio(user_id, origem, destino, valor)` (`app/assistente/ferramentas.py`): converte entre moedas com taxas Wise v3 + fallback ExchangeRate-API (stateless, validação case-insensitive contra `MOEDAS`, `valor > 0`, erros em PT-PT).

**Alterado**
- Refactor do módulo Câmbio: lógica extraída de `routes.py` para o serviço partilhado `app/cambio/service.py` (`MOEDAS` + `obter_taxa()`); rota `/cambio/api/convert` sem alteração de comportamento; prompts e chat actualizados a mencionar câmbios.

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload.
- Validação: 22 testes pytest + smoke real via `executar_ferramenta('get_cambio', EUR→USD)` → resultado 3.92, taxa 0.784; casos de erro (moeda inválida, valor ≤ 0/não numérico, serviço indisponível) devolvem `{'erro': ...}`.

---

## [v1.4.6] — 2026-09-18
Assistente IA — correção da lentidão (modelos agentic-only e ID inválido).

**Corrigido**
- Causa raiz: `OPENROUTER_MODEL` em `.env` apontava para `thinkingmachines/inkling-small:free` (restrito a *agentic harnesses*, HTTP 403 em aplicações comuns); cada pergunta perdia tempo nessa falha antes de cair no fallback.
- `.env` e `.env.example` e o default em `app/assistente/cliente.py` actualizados para `inclusionai/ling-3.0-flash-fin:free` (os dois coerentes).
- Removidos `thinkingmachines/*` de `_MODELOS_FALLBACK`; ID inválido `liquid/lfm2.5-2.6b:free` corrigido para `liquid/lfm-2.5-2.6b:free` (hífen em falta).

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload.
- IDs confirmados no catálogo do OpenRouter (`/api/v1/models`) e por smoke test real (resposta em 0.9s com tool call, PT-PT). 22 testes unitários a passar.
- Pós-deploy: `ling-3.0-flash-fin` sofre limites intermitentes por upstream (HTTP 429) — o fallback assume automaticamente, comportamento esperado, sem perda de resposta. Descartado desactivar o *reasoning* globalmente (o `liquid/lfm-2.5-2.6b` exige-o por HTTP 400).

---

## [v1.4.5] — 2026-09-17
Assistente IA — ferramenta `get_eventos` e auditoria de ficheiros.

**Adicionado**
- Quinta ferramenta de leitura `get_eventos(user_id, data=None, futuros=False)` (`app/assistente/ferramentas.py`): preenche a lacuna do Calendário (query filtrada por `user_id`, data específica `AAAA-MM-DD`, eventos futuros).
- Indicador visual do modelo utilizado no chat (`<small class="chat-modelo">`).

**Corrigido**
- Import `from datetime import date, datetime, timedelta` (correcção de import).
- Auditoria de ficheiros: removidos código morto/residual (`app/static/js/passwords.js`, scripts de depuração de rede da OpenRouter) e briefings antigos movidos para `docs/historico/`.

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload.
- Validação: 22 testes pytest.

---

## [v1.4.4] — 2026-09-17
Assistente IA — correção de bug crítico do fallback.

**Corrigido**
- Sintoma: `processar_mensagem_assistente('cria um evento para amanhã: "Cortar cabelo" às 9 horas')` devolvia "Não consegui gerar uma resposta".
- Causa: o OpenRouter devolve **HTTP 200 com corpo `{"error": ...}`** quando o provider upstream falha; o código original só chamava `raise_for_status()` (200 passava como sucesso) e a chamada estava **fora do `try`**, abortando a cadeia de fallback.
- Correção em `app/assistente/cliente.py`: classes `RateLimitError` e `ServicoIndisponivelError`, constante `_MODELOS_FALLBACK`, função `_classificar_resposta()` que valida HTTP e corpo (distinguindo `rate_limit` / `modelo_indisponivel` / `servico` / `ok`), `chamar_llm()` com fallback imediato em qualquer falha de provider e backoff apenas para exceções de rede.
- Reforço em `app/assistente/contexto.py`: parsing defensivo de `choices` (verificação de tipo), `tool_calls` com validação de tipo, `content` vazio aceite, `argumentos` aceita `str` ou `dict`, `ServicoIndisponivelError` tratado no ciclo.

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload.
- Validação: 21 testes unitários offline; smoke test real contra OpenRouter com `cohere/north-mini-code:free` criou evento com sucesso (ID 4).

---

## [v1.4.3] — 2026-09-16
Caching — fix pós-deploy (Service Worker + cache HTTP + cache-buster).

**Corrigido**
- CSS e alternância de tema não chegavam aos utilizadores após deploy (SW `pipe-v2` e cache HTTP de 12h serviam ficheiros antigos). Três alterações:
  1. `app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0` em `app/__init__.py` (desactiva cache HTTP de estáticos).
  2. Service Worker `pipe-v2` → `pipe-v3` (`activate` handler já tinha `skipWaiting()` + `clients.claim()`).
  3. Cache-busting `?v=3` no link do CSS em `app/templates/base.html` (+ `?v=3` no JS, commit `8ccf4c9`).

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload.

---

## [v1.4.2] — 2026-09-16
Calendário + Combustíveis (fase 1.3.x) + paleta Keep no notas + contraste.

**Adicionado**
- **Calendário (v1.2):** vistas Agenda + Mensal, CRUD completo via API (`/calendario/api/eventos`), modal único de criar/editar, paleta de 11 cores, integração na Loja de Módulos (`app/calendario/`, `app/templates/calendario/`, `tests/test_calendario.py` implícito).
- **Combustíveis (fase 1.3.x):** recolha via **API Aberta** (`api.apiaberta.pt/v1/fuel/stations`, autenticada com `X-API-Key`) para Braga/Vila Verde/Amares; dashboard filtrado; definições de concelhos+combustíveis; tarefa agendada `tarefa_combustiveis` (terças) em `scripts/pipe_tasks.py`; primeira recolha completa com 95 postos.
- **Notas:** paleta Google Keep — 8 cores vibrantes aplicáveis em tema claro e escuro.

**Corrigido**
- **Combustíveis (fase 1.3.1):** bug de paginação corrigido (`return` dentro do `while` em `_paginar_fuel` devolvendo apenas a página 1 — só 4 de 95 postos); `return` ao nível da função + guarda `PAGINAS_MAX = 60`; filtro `district=Braga` (a API não honra `municipality`/`concelho`); deduplicação de histórico (só grava quando `preco` ou `data_atualizacao_dgeg` mudam); retorno honesto ("X postos verificados, Y registos novos" vs "sem alterações"); `ultima_atualizacao` marcada só em sucesso (retry no mesmo dia); rate limit 6/hora em `POST /combustiveis/atualizar`.
- **Notas (fix de contraste, v1.4.2):** texto forçado a preto em cartões coloridos via `.nota-com-cor` + fallback `var(--nota-texto, var(--cor-texto))` nas classes do editor (`NotaEditartitulo`, `nota-editar-textarea`, `checklist-editar-input`) em ambos os temas.

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload.
- `Estado_Atual.md` agrupa Calendário + Combustíveis + paleta Keep + contraste na v1.4.2 (a fase 1.3.1 dos Combustíveis entra aqui).

---

## [v1.4.1] — 2026-09-16
Notas — paleta de cores Google Keep.

**Alterado**
- Módulo Notas: cores escuras substituídas pela paleta Google Keep (8 cores: `#F28B82`, `#FBBC05`, `#FFF475`, `#CCFF90`, `#CBF0F8`, `#D7AEFB`, `#E8EAED`) — aplicáveis em tema claro e escuro.

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload (`Nota.CORES`, `_cartao.html`, `index.html` actualizados; `editar.html` reutiliza a mesma fonte via `tojson`).

---

## [v1.4.0] — 2026-09-16
Tema claro/escuro concluído e navegação secundária.

**Adicionado**
- Tema claro/escuro: tokens semânticos em `:root` (~23 cores fixas substituídas por variáveis) + sobreposição via `[data-theme="light"]`; alternador 🌙/☀️ em `.navbar-utilizador` (`pipe.js`, IIFE com guarda), persistido em `localStorage['pipe-tema']` (default `dark`); anti-FOUC no `<head>` do `base.html`; service worker network-first para CSS/JS/HTML (cache `pipe-v2`).
- Navegação secundária "Voltar / Home" em `base.html` (todas as páginas excepto dashboard; `javascript:history.back()` + `url_for('dashboard')`).
- PWA: `manifest.json`, `sw.js` (network-first com cache `pipe-v2`, cache-first offline), ícones `icons/icon-192.png`/`icon-512.png`, `theme-color` âmbar, modo standalone iOS.

**Notas de deploy**
- **Sem alteração de BD.** No PythonAnywhere: push + Reload + recarregar a página 2 vezes no browser para o service worker novo activar.
- Validação: tema e ícone alternam; escolha persiste após reload; anti-FOUC sem flash; 22 testes pytest.

---

## Histórico anterior (antes de 2026-09-16) — referências Git

A `Estado_Atual.md` não descreve versões "v1.x" para este período; ficam registados os marcos mais relevantes extraídos directamente do Git:

- **2026-03-13 — Scaffold (`ce025d2`):** módulo Euromilhões.
- **2026-03-13 a 2026-03-18 — Módulos básicos:** Tarefas (`app/tarefas/`), Notícias (`app/notes/` — depois Notas), ficheiros PWA (`5c09d27`), PWA Ponto (`3510510`).
- **2026-03-14 a 2026-03-17 — Auth & admin:** sistema de notificações (Telegram + SendGrid), 2FA (Telegram, Email, TOTP via `pyotp`), recuperação de password por email, área admin com gestão de utilizadores, campo `is_admin`, área admin com gestão de utilizadores, campo `is_admin`, área admin com gestão de utilizadores, campo `is_admin`, área admin com gestão de utilizadores, campo `is_admin`.
- **2026-03-24 a 2026-04-06 — Módulos de utilidade:** Passwords (`app/passwords/`), Cores Flutter (091fb028), Conversões HEIC→JPG, Câmbio (EWRATE-API → Wise API v3 com fallback), Loja de Módulos (`app/modulos/`).
- **2026-04-06 — v1.0 (`c32a2a5`):** rate limiting (`Flask-Limiter`), security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`), login event logging (`app.logger.warning`).
- **2026-04-07 — Assistente IA (`5e12780`):** chat com OpenRouter + tool use.
- **2026-04-07 — Sistema de convites (`6bbc5e8`):** registo restrito por token de convite (7 dias).
- **2026-04-15 — Loja de Módulos (`ab7777c`).**
- **2026-04-16 — v1.2 (Calendário):** 7f6e871, 2026-04-16.

---

## Incidentes e lições aprendidas

1. **2026-09-23 — BD local apagada por uma corrida de `pytest` (regredido na v1.5.0).**
   - **Causa:** `tests/test_cofre.py` criava a app com a config de produção e chamava `db.drop_all()`; reescrever `SQLALCHEMY_DATABASE_URI` **depois** de `create_app()` não tem efeito, porque o engine é fixado em `db.init_app()` — o `drop_all()` correu contra `instance/pipe.db` e apagou as 21 tabelas.
   - **Correcção:** `create_app('testing')` (SQLite em memória + sessões em pasta temporária), `tests/conftest.py` bloqueia `db.drop_all()` com BD de ficheiro, regressão em `tests/test_isolamento_bd.py`, `scripts/criar_admin.py` passa a criar o administrador com `is_admin=True`, novo `scripts/backup_bd.py`.
   - **Lições:** nunca testar contra uma BD de ficheiro real; garantir que `SQLALCHEMY_DATABASE_URI` está configurado **antes** da inicialização da app; verificar `sha256` da BD antes/depois de corridas completas.

2. **v1.4.4 — OpenRouter devolve HTTP 200 com corpo de erro.**
   - **Causa:** quando o provider upstream falha, o OpenRouter devolve `HTTP 200` + `{"error": ...}`; o código só chamava `raise_for_status()` (200 passa como sucesso) e essa chamada estava fora do `try`, abortando a cadeia de fallback com a mensagem genérica "Não consegui gerar uma resposta".
   - **Correcção:** validação conjunta do HTTP e do corpo (`_classificar_resposta` — `rate_limit` / `modelo_indisponivel` / `servico` / `ok`), fallback imediato a qualquer falha de provider, exceções de rede com backoff, parsing defensivo no `contexto.py`.
   - **Lições:** um 200 não é sucesso quando o body contém erro; tratar sempre o corpo da resposta; nunca colocar a chamada de rede fora do `try` que envolve os fallbacks.

3. **v1.4.14 — cache do nginx do PythonAnywhere ignora query params.**
   - **Causa:** o nginx do PA cacheia ficheiros estáticos e ignora query strings; o `pipe.css` actualizado ficou inacessível porque o `base.html` ainda usava `?v=3`.
   - **Correcção:** incrementar o cache-buster para `?v=4` no link CSS **e** no script JS.
   - **Lições:** quando se altera CSS/JS estáticos, bumpar o cache-buster em **todos** os locais (`base.html`); testar em produção após o deploy; o service worker também precisa de bump (pipe-v2 → pipe-v3 na v1.4.3).

4. **`db.create_all()` não faz `ALTER TABLE`.**
   - **Facto:** o `create_all()` do SQLAlchemy cria tabelas inexistentes, mas não acrescenta colunas a tabelas existentes.
   - **Impacto:** as colunas `mailjet_message_id`, `email_estado`, `email_verificado_em` (v1.5.2) e `ativo`, `ciclos_ausente` (v1.3.2/v1.4.8) não apareceriam numa BD já criada — as queries ao modelo rebentariam com `no such column`.
   - **Solução:** scripts de migração explícitos e idempotentes (`scripts/migrar_convites_mailjet.py`, `scripts/reset_postos_combustiveis.py`, `scripts/remover_postos_ignorados.py`) executados manualmente no PA após o deploy.
   - **Lições:** para BDs em produção, nunca confiar no `create_all()` para evoluir o esquema; na época usaram-se scripts de migração explícitos — desde a **v1.6.0** o esquema evolui com **Flask-Migrate** (baseline `3b14f5bd26a5`, imutável; os scripts manuais são históricos).

---

## Verificação — versões incluídas

Todas as entradas "Versão vX" da `Estado_Atual.md` têm entrada correspondente no CHANGELOG. Mapeamento:

| Versão do documento | Entrada no CHANGELOG | Notas |
|---|---|---|
| v1.7.0 | v1.7.0 — 2026-10-07 | ✅ dashboard resumos por provider (Tarefas + Calendário) + módulo Meteorologia |
| v1.6.0 | v1.6.0 — 2026-10-06 | ✅ Flask-Migrate — baseline `3b14f5bd26a5` (stamped no PA) |
| v1.5.9.1 | v1.5.9.1 — 2026-10-01 | ✅ balões alta contraste (`--cor-balao-assistente*`, `?v=7`) |
| v1.5.10 | v1.5.10 — 2026-10-02 | ✅ dedup postos (`obter_ids_duplicados`) |
| v1.5.9 | v1.5.9 — 2026-10-01 | ✅ detalhe read-only Calendário |
| v1.5.8 | v1.5.8 — 2026-10-01 | ✅ tarefas dia prazo + calendário lembretes |
| v1.5.7 | v1.5.7 — 2026-10-01 | ✅ listas predefinidas |
| v1.5.6 | v1.5.6 — 2026-10-01 | ✅ mensal defeito, modo claro GC, concluídas ocultas |
| v1.5.5 | v1.5.5 — 2026-09-30 | ✅ filtro posto + resultados degradáveis |
| v1.5.4 | v1.5.4 — 2026-09-30 | ✅ ZIP/guia da extensão |
| v1.5.3 | v1.5.3 — 2026-09-29 | ✅ fila de modelos |
| v1.5.2 | v1.5.2 — 2026-09-25 | ✅ Mailjet + colunas (ALTER BD) |
| v1.5.1 | v1.5.1 — 2026-09-24 | ✅ captura/409/alerts |
| v1.5.0 | v1.5.0 — 2026-09-24 | ✅ cofre + extensão (ALTER BD) |
| v1.4.15 | v1.4.15 — 2026-09-23 | ✅ limites de caracteres (**duplicação removida**: a entrada duplicada da `Estado_Atual.md` aparece uma única vez) |
| v1.4.14 | v1.4.14 (fix) — 2026-09-21 | ✅ cache-buster `?v=4` |
| v1.4.13 | v1.4.13 — 2026-09-21 | ✅ tabelas Markdown |
| v1.4.12 | v1.4.12 — 2026-09-21 | ✅ `get_combustiveis` |
| v1.4.11 | v1.4.11 — 2026-09-21 | ✅ Markdown (`markdownToHtml`) |
| v1.4.10 | v1.4.10 — 2026-09-18 | ✅ obsolescência 30 dias (Combustíveis) |
| v1.4.9 | v1.4.9 — 2026-09-18 | ✅ blocklist (Combustíveis 1.3.3) |
| v1.4.8 | v1.4.8 — 2026-09-18 | ✅ arquivamento automático (Combustíveis 1.3.2) |
| v1.4.7 | v1.4.7 — 2026-09-18 | ✅ `get_cambio` |
| v1.4.6 | v1.4.6 — 2026-09-18 | ✅ fix lentidão |
| v1.4.5 | v1.4.5 — 2026-09-17 | ✅ `get_eventos` |
| v1.4.4 | v1.4.4 — 2026-09-17 | ✅ bug crítico fallback |
| v1.4.3 | v1.4.3 — 2026-09-16 | ✅ fix cache |
| v1.4.2 | v1.4.2 — 2026-09-16 | ✅ Calendário + Combustíveis 1.3.x + paleta Keep + contraste |
| v1.4.1 | v1.4.1 — 2026-09-16 | ✅ paleta Keep |
| v1.4.0 | v1.4.0 — 2026-09-16 | ✅ tema claro/escuro |

**Total: 30 versões incluídas (v1.4.0 a v1.7.0), todas com entrada.**

**Resoluções de inconsistências aplicadas:**
- **(a)** A v1.4.10 pertence à **obsolescência de postos** (commit `c0f20b8`, 2026-09-18); a **renderização Markdown** (plain) pertence à v1.4.11 (`f6575d2`); as **tabelas Markdown** pertencem à v1.4.13 (`ab83a6a`) — confirmado pelo histórico Git, igual ao documento.
- **(b)** A v1.4.15 está duplicada na `Estado_Atual.md`; aparece **uma única vez** (commit `34ff462`).
- **(c)** As fases dos Combustíveis mapeadas para o número do projeto: **v1.3** (implementação + API Aberta) → v1.4.2; **v1.3.1** (bug paginação, blocklist, dedup, rate limit) → v1.4.2; **v1.3.2** (arquivamento automático, colunas `ativo`/`ciclos_ausente`) → v1.4.8; **v1.3.3** (blocklist `NOMES_IGNORADOS`) → v1.4.9. Identificadas como "Combustíveis fase 1.3.x" dentro de cada entrada.
- **(d)** Versões ordenadas **da mais recente para a mais antiga** por data de commit.
- **(e)** Última versão real confirmada pelo Git: **v1.7.0** (2026-10-07 — dashboard resumos por provider em `fe50dc2`/`838e558` + CSS em `fe50dc2`, módulo Meteorologia em `5dfb48b` com migration `c420a200f2f2`); a v1.6.0 (`741706c`/`501b7c9`, 2026-10-06 — Flask-Migrate) foi a versão imediatamente anterior.

**Versões do documento SEM entrada directa:** v1.2 (Calendário) e v1.3 (Combustíveis) — não são secções "Versão vX" autónomas na `Estado_Atual.md`, foram integradas como "fase 1.3.x" dentro da v1.4.2 e referidas no Histórico anterior. Nenhuma informação foi omitida.
--- v1.8.23 fix --- z-index 1001; btn secundario consistente; modal por cima do overlay do calendario.
