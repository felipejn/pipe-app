# PIPE — Estado Actual do Projecto — v1.8.64

> **Correcção (redesign do Inventário, Fase 1):** a migration `99dac0140595` da fundação do Inventário **já está aplicada em produção e é a revisão actual**. Todas as menções abaixo e em relatórios anteriores a “continua por aplicar em produção” estão supersedidas por esta nota; as entradas históricas mantêm-se como registo do que era verdade à data.

## Correção de cor do texto no email do admin (2026-12-17)

**Concluído**
- `app/templates/emails/email.html`: adicionada cor explícita `color:#1a1a1a` ao `<h1>` assunto e ao `<div>` corpo do bloco `email_admin`, para que a letra do corpo da mensagem seja escura e legível em fundo branco nos clientes de email, consistente com os outros emails (código de acesso, convite, recuperação, etc.). Zero alteração nos outros tipos de email.

**Validação**
- Template compilado com Jinja2; confirmação de presença de `color:#1a1a1a` no bloco `email_admin`.

---

## Correção de apresentação: envio de mensagens da admin (2026-12-17)

**Concluído**
- Consolidação de apresentação dos templates `app/templates/admin/emails.html` e `app/templates/admin/email_reenviar.html` (envio de emails pontuais a utilizadores pela administração), alinhando-os com o design system dos restantes templates da admin. Zero alteração a backend, rotas, serviços, modelos ou CSS global.
- `email_reenviar.html`: passa a usar `.secao-cabecalho` > `.secao-titulo` (ícone + `h2` + descrição), padrão dos restantes cards da admin; substituição de `<dl>/<dt>/<dd>` por `.campo-grupo` com `<label>`, coerente com a restante admin.
- `emails.html` e `email_reenviar.html`: campos de formulário unificados em `.campo-grupo` + `<label for="...">` + `.input`; botões agrupados com `.btn.btn-primario`/`.btn.btn-secundario`; tabela do histórico com `<th scope="col">`; remoção dos blocos `<style>` duplicados e divergentes (classes `.admin-email-*` que não existiam em `pipe.css`).
- Nenhuma classe nova de CSS nem alteração a `app/static/css/pipe.css`; nenhuma alteração a outros templates da admin.

**Validação**
- `git diff --check` limpo.
- Templates compilados com Jinja2 e renderizados com contexto mock do Flask; todas as verificações de presença/ausência de classes e elementos passaram.
- Suíte de testes (`pytest -q`) não executada neste ambiente (sem Flask/pytest instalados); fica para o home server/PythonAnywhere após o push. As 26 falhas preexistentes (`test_assistente_combustiveis.py`, `test_convites_email.py`) são conhecidas e não relacionadas.

**Estado de publicação e deploy**
- Alterações locais, não publicadas (pendentes de commit e push).
- Sem alteração de esquema nem migração.
- Home server: `git pull`; `docker compose up -d --build pipe` (apenas o serviço `pipe`; CSS/JS dentro da imagem). Não há cache-buster de CSS a alterar (sem novas regras de CSS).
- PythonAnywhere: `git pull` + Reload da aplicação web.

---

## Refatoração de apresentação: Tarefas Agendadas (listagem e detalhe) (2026-12-16)

**Concluído**
- Refatoração de apresentação (apenas templates, CSS e JS de apresentação) das páginas `/admin/tarefas-agendadas` (listagem) e `/admin/tarefas-agendadas/<task_id>` (detalhe). Zero alteração a backend, rotas, serviços, modelos, permissões ou contratos de formulário (CSRF, campos ocultos, `versao_esperada`, motivos obrigatórios, nomes de campos, métodos HTTP, destinos).
- Listagem: cada linha identifica a tarefa pelo nome legível + identificador técnico secundário; categorias mapeadas com acento (Sistema, Negócio, Notificações, fallback para o original); agendamento legível em PT-PT (dias por extenso, intervalos só quando exatos, cron como fallback); próximo estado + data/hora separados; badges de autorização e estado operacional coerentes nos dois temas; avisos de tarefa do sistema como badge + nota única por página (não repetida por linha); ações agrupadas sem sobreposição nem quebras indevidas, área de toque adequada; `confirm()` preservado; CSRF, campos `motivo` e `versao_esperada` inalterados.
- Detalhe: título com o nome legível; identificador técnico apresentado de forma secundária (sem linhas redundantes "Tarefa"/"Nome"); pares rótulo/valor consistentes (`.campo-info`) com separadores uniformes; badges para autorização, estado operacional, estado do agendamento e Activa; versão apresentada de forma discreta; secção "Alterar autorização" com blocos claramente separados por ação (cada qual com seu campo motivo, texto curto a explicar o efeito e estilo coerente com a gravidade); formulários continuam independentes (não fundidos, campo de motivo não partilhado); "Voltar à listagem" fora do bloco de ações destrutivas, com espaçamento próprio; histórico de auditoria com colunas dimensionadas, textos longos a quebrar sem partir o layout, estado vazio claro, resultado/estados como badges.
- CSS (`app/static/css/pipe.css`): corrigidas larguras de coluna da tabela (7 colunas, soma 100% — corrigiu a sobreposição de cabeçalhos e ações); badges, `.btn-perigo`, `.campo-info-*`, `.bloco-acao`, `.navegacao-voltar`, `.nota-sistema-pagina`, `.proxima-data`; cartões empilhados em mobile (≤640 px) reutilizando o padrão existente; tabela de auditoria responsiva. Sem cores novas; apenas custom properties existentes.
- `app/admin/tarefas_agendadas.py`: acrescento apenas chaves de contexto somente-leitura (`agendamento_tipo`, `agendamento_parametros`) nas views `listar` e `detalhe`; filtro Jinja2 `zero2` para formatação com 2 dígitos. Nenhuma chave existente alterada ou removida; nada muda em serviços, modelos, rotas, permissões ou contratos.
- `app/static/sw.js`: cache `pipe-v7` → `pipe-v8`; `app/templates/base.html`: cache-buster CSS `?v=11` → `?v=12`.
- Página de configuração (`/configurar`) não alterada neste passo; não introduzidos conflitos de grafia com ela (mantido "efetiva" onde já existe; novo texto evita "efetiva", usando "em vigor").

**Validação**
- `tests/test_tarefas_agendadas.py`: **69 passed, 0 failed** (63 originais + 6 novos de regressão: nome legível na listagem, categoria acentuada, badges de estado, nome legível no título do detalhe, CSRF+motivo nos formulários de detalhe, versão discreta).
- `git diff --check` limpo.
- Suíte completa do projecto: 1554 passed, 26 failed (preexistentes em `test_assistente_combustiveis.py` e `test_convites_email.py`, verificadas com `git stash` no commit base; não relacionadas a este trabalho), 1 skipped.
- Inspeção de HTML gerado com fixtures (tarefa de sistema, histórico vazio, histórico com motivos longos): todos os elementos-chave validados.

**Estado de publicação e deploy**
- Alterações locais, não publicadas (pendentes de commit e push).
- Sem alteração de esquema nem migração.
- Home server: `git pull`; `docker compose up -d --build pipe` (apenas o serviço `pipe`; o worker não precisa de rebuild). O cache-buster do CSS (`v=12`) e a nova versão do service worker (`pipe-v8`) garantem que os clientes recebem os novos ficheiros.
- **Pendente:** validação visual real em browser (360/768/1280 px, tema claro e escuro) com dados reais no home server — não executada por ausência de browser headless neste ambiente.

---

## Ativação das tasks programadas do Task Scheduler (2026-12-16)

**Concluído**
- Ativação das tasks de negócio e notificações do Task Scheduler que estavam desactivadas: `combustiveis` (categoria `negocio`), `euromilhoes` e `pipeline_manha` (categoria `notificacoes`).
- Duas barreiras levantadas:
  1. Barreira global `PIPE_TASKS_ARMADO`: passado de `"0"` para `"1"` exclusivamente no serviço `pipe-worker` do `docker-compose.yml` (a aplicação web `pipe` mantém o default `"0"`, inofensivo). O executor só autoriza código de negócio com o literal `"1"`.
  2. Autorização individual `task_queue.autorizacao`: passada de `bloqueada` para `autorizada` para as três tarefas, via `app.tasks.authorization.autorizar_tarefa()` + commit na BD `instance/tasks.db`.
- Tarefas de sistema (`backup_bd` às 03:00, `backup_tasks_db` às 03:30) continuam a executar normalmente (categoria `sistema`, eximida da barreira global).
- Contentor `pipe-worker` recriado com `docker compose up -d --build pipe-worker`; `PIPE_TASKS_ARMADO=1` confirmado em runtime via `docker inspect`.

**Validação**
- Execução real dentro do container `pipe-worker` (PIPE_TASKS_ARMADO=1): `combustiveis` → sucesso (recolha ignorada, não é terça); `euromilhoes` → sucesso (não é dia de sorteio); `pipeline_manha` → sucesso (pipeline concluída, 1 resumo enviado). Registadas em `task_execution` com `estado='sucesso'`.
- `backup_bd` e `backup_tasks_db` continuam a executar diariamente (03:00 / 03:30) com integridade `ok`, restauro `ok` e `valido=1` em `backup_registo`.
- Testes do módulo `tasks`: **458 passed, 0 failed**. Suíte completa: **1546 passed, 28 failed** (preexistentes: 25 em `test_assistente_combustiveis.py`, 1 em `test_convites_email.py`), 1 skipped; as 2 falhas em `test_tasks_executor.py` passam isoladamente (flaky de timing, já documentadas).
- `git diff --check` limpo.

**Estado de publicação**
- Alteração apenas no `docker-compose.yml` do home server (local, não rastreado) e registos na BD `tasks.db` (não rastreada). Sem alteração de esquema nem migração.
- Backups pré-ativação guardados em `/home/felipejn/backup_ativacao_tasks/`: `tasks.db`, `pipe.db`, `docker-compose.yml`, `.env` (cópia de 2026-12-16 20:35).

---

## Módulo Inventário — Arquivar, Reactivar e Eliminar produtos (2026-12-15)

**Concluído**
- Arquivar, reactivar e eliminar produtos no módulo Inventário, com arquivados ocultos das pesquisas e listas do dia a dia.
- Rotas `GET/POST /inventario/produtos/<id>/arquivar`, `/reactivar` e `/eliminar` com confirmação por página própria (sem `confirm()` nativo), CSRF, rate limit 10/min em POST e isolamento por utilizador (404 para produto alheio).
- Arquivar permite stock > 0 e mostra o stock restante na confirmação; o estado das variantes é preservado (não há arquivo em massa — o estado do produto governa).
- `tem_movimentos_produto()` para a UI decidir entre Arquivar e Eliminar; eliminar só aparece sem movimentos, com confirmação de eliminação permanente.
- Listagem de produtos mostra apenas activos por defeito; arquivados só com filtro explícito e badge “Arquivado” visível.
- Badge “Arquivado” no Histórico Global; movimentos de produtos arquivados mantêm-se visíveis; seleções de produto/variante omitem arquivados.
- Arquivados excluídos de Receber, Entregar, Stock (todos os filtros), contagens do Início e seleções do Histórico; movimentos bloqueados para produto arquivado (UI e serviço).
- Variantes de produto arquivado ficam em leitura (sem editar/arquivar/reactivar/registar movimento).
- Nenhuma alteração de esquema nem migração.

**Testes**
- Suite do Inventário: **474 passed, 0 failed**; `git diff --check` limpo.
- Novos testes em `tests/test_inventario_produtos_arquivo.py`, `tests/test_inventario_produto_acoes_routes.py`, `tests/test_inventario_arquivados_exclusao.py` e actualizações em `tests/test_inventario_historico_global.py`, `tests/test_inventario_routes.py`, `tests/test_inventario_services.py`, `tests/test_inventario_variantes_form.py`.
- Remoção do `autofocus` do input de busca do Stock (`app/templates/inventario/stock.html`), para não abrir o teclado automaticamente no telemóvel ao carregar a página.

**Estado de publicação**
- Merge em `main` concluído e publicado em `origin/main` (2026-12-16); a branch `feature/inventario-arquivar-produtos` foi integrada.
- Não há alteração de esquema nem migração.
- **Deploy executado (2026-12-15):** imagem `pipe:web-20261215-pre-deploy` etiquetada antes do build; `docker compose up -d --build pipe` executado com sucesso; contentor `pipe` em `Up` na porta `127.0.0.1:8080`; gunicorn 23.0.0 iniciado sem erros; `import app` verificado; `curl http://127.0.0.1:8080/` responde HTTP 302 (redirect para login, comportamento esperado).
- **Rollback:** repor o commit anterior aprovado no checkout e reapontar a imagem anterior etiquetada (`docker tag pipe:web-20261215-pre-deploy pipe:web`), recriando sem rebuild com `docker compose up -d --no-deps --force-recreate pipe`. Não há migrações a reverter.

---

## Módulo Inventário — refactor do frontend (Lotes A, B e C) (2026-12-15)

**Concluído**
- **Lote A** — base visual dos controlos do Inventário com alvos de toque de pelo menos 44 px, foco visível e estados desactivados coerentes; formatação numérica PT-PT centralizada (`_fmt_quantidade`/filtro `quantidade` com vírgula decimal e sem zeros finais supérfluos; `_fmt_quantidade_input` com ponto decimal para `value` de inputs; `_fmt_valor`/filtro `valor` com vírgula e casas fixas para custos e preços); link Início com `activo` e `aria-current="page"` preservado, incluindo no ecrã inicial; cache-buster CSS e cache do service worker actualizados.
- **Lote B** — variantes com tabela em desktop (>=700 px) e cartões em mobile (<=699 px), com nome/opções, SKU secundário sem quebra, estado, stock destacado e acções acessíveis; atributos vazios omitidos nos cartões; navegação desktop preservada com Categorias em Configuração; navegação inferior mobile compacta (Início, Stock, Histórico, Produtos) com estado activo/`aria-current` e `env(safe-area-inset-bottom)`.
- **Lote C** — bloqueio de entrega sem stock no servidor e na UI, com razão explícita; receber continua permitido; lista de Stock e pesquisa de Entrega mostram “Sem stock”/estado bloqueado e desactivam a entrega; cartão “em falta” do Início abre Stock filtrado por esgotados; “quase a acabar” abre o filtro `baixo`; coerência entre contagem e filtro; estados de stock com tokens de tema, sem opacidade global nem cor fixa.
- Commits da branch `refactor/inventario-frontend`: `42e85af` (Lote A parcial), `64785f8` (Lote A), `b0d0e6f` (Lote B), `4e7eb31` (Lote C).
- Relatório em `docs/historico/RELATORIO_REFACTOR_FRONTEND_INVENTARIO_LOTES_ABC.md`; verificação pré-deploy em `docs/historico/VERIFICACAO_PRE_DEPLOY_REFACTOR_INVENTARIO_4e7eb31.md`.

**Testes**
- Suite do Inventário em worktree limpo do HEAD `4e7eb31`: **433 passed, 3251 warnings** (61,22 s), 0 failed. Foram acrescentados/actualizados testes de formatação, mobile, bloqueio de entrega sem stock e coerência de estados; `git diff --check` limpo.
- A verificação pré-deploy confirmou ainda: Categorias alcançável em mobile por Início → Configuração → Gerir categorias e Produtos → Gerir categorias; barra inferior com reserva de `4.5rem + safe-area` no body; cache actual `v=11`/`pipe-v7` superior a `v=8`/`pipe-v4` de `a087374`.
- Validação visual em browser real (380 px, contraste e safe area) não foi executada por ausência de browser headless; checklist manual incluído no relatório.

**Estado de publicação e deploy**
- Branch `refactor/inventario-frontend` publicada no remoto `origin` (com upstream); não integrada em `main`; sem deploy nem migração executados.
- Sem alterações de esquema, migrações, dependências ou `.env`. A produção activa continua no home server; PythonAnywhere mantém-se histórico (`git pull` + Reload).
- **Home server:** antes de actualizar, preservar a imagem actual com `docker tag pipe:web pipe:web-<AAAAMMDD>-pre-deploy`; confirmar o clone/remoto no servidor, actualizar o checkout com `git pull` e reconstruir com `docker compose up -d --build pipe`; confirmar com `docker compose ps` e logs.
- **Rollback:** repor o commit anterior aprovado no checkout e reapontar a imagem anterior etiquetada (`docker tag pipe:web-<AAAAMMDD>-pre-deploy pipe:web`), recriando sem rebuild com `docker compose up -d --no-deps --force-recreate pipe`. Não há migrações a reverter.

---

## Módulo Inventário — Fase 4.1: Histórico Global de movimentos (2026-12-14)

**Concluído (implementação local, não publicado)**
- Fase 4.1 do módulo Inventário: página `/inventario/historico` que apresenta todos os movimentos de stock do utilizador autenticado, independentemente do produto ou variante, com pesquisa, filtros, ordenação e paginação.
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

**Testes**
- 20 testes novos aprovados.
- Suite do Inventário: **415 passed, 0 failed** (395 da base + 20 novos), sem regressões.

**Estado de publicação**
- Implementação local na branch `feature/fase-4-1-historico-global`; sem commit, push, deploy nem migração executados até autorização explícita.
- Não há alteração de esquema nem migração nova para a Fase 4.1. A migration `99dac0140595` da fundação do Inventário **já está aplicada em produção no home server** e é a revisão actual.
- Fase 4.2 ainda por planear.

---

## Módulo Inventário — gestão de movimentos de stock (2026-12-13)

**Concluído**
- Etapa 6 aprovada: registo e consulta de movimentos de stock no Inventário, com proteção por módulo ativo, isolamento por utilizador e validação de negócio nos serviços.
- Tarefa 6.1 — Serviço de listagem de movimentos: `listar_movimentos()` com paginação, filtros por tipo, motivo e intervalo de datas (limites inclusivos, `data_de` > `data_ate` rejeitado), DTO com campos completos (id, tipo, sentido, quantidade, motivo, nota, datas), isolamento por utilizador e variantes arquivadas admissíveis na consulta.
- Tarefa 6.2 — Registo de movimentos: rota única `GET/POST /inventario/variantes/<id>/movimentos` (`movimento_regista`) + template `movimento_form.html`, despacho por `MovimentoForm.tipo` para entrada, saída e ajuste (sentido aumentar/diminuir), validação de stock nunca negativo dentro de `BEGIN IMMEDIATE`, tratamento de `StockInsuficiente`, `ConflitoConcorrencia` e restantes exceções sem movimentos parciais.
- Tarefa 6.3 — Histórico de movimentos: rota `GET /inventario/variantes/<id>/movimentos/historico` + template `movimentos.html`, histórico com paginação, filtros, ordenação por data descendente, stock atual apresentado claramente distinguido do histórico (não há cálculo de stock por movimento), histórico acessível também para variantes arquivadas.
- Tarefa 6.4 — Integração na listagem de variantes: coluna "Registar movimento" na tabela de variantes, visível apenas quando variante e produto estão ambos activos; ações existentes (Editar/Arquivar/Reactivar) preservadas, "Registar movimento" é adicional, não substitutiva; link "Ver histórico" permanece para todas as variantes.
- Tarefa 6.5 — Validação integrada: coerência entre stock atual e soma dos movimentos, histórico com produto arquivado e variante ativa, isolamento entre utilizadores, CSRF e rate limit, 404 para alheios, rejeição de tipo inválido e submissões inválidas sem criar movimento.
- Testes: 344 testes do Inventário aprovados, 0 falhas, sem regressões. Suite completa do projeto: 1418 aprovados, 26 falhas preexistentes (25 em `test_assistente_combustiveis.py`, 1 em `test_convites_email.py`) e 1 ignorado.
- Ficheiros alterados: `app/inventario/routes.py`, `app/inventario/services.py`, `app/templates/inventario/variantes.html` (modificados); `app/templates/inventario/movimento_form.html`, `app/templates/inventario/movimentos.html`, `tests/test_inventario_movimentos_routes.py`, `tests/test_inventario_movimentos_services.py` (novos).

**Deploy**
- Não há alteração de esquema nem migração nova para a Etapa 6. A migration `99dac0140595` da fundação do Inventário continua por aplicar em produção.
- PythonAnywhere: `git pull` + Reload da aplicação web.
- Home server: `git pull` + `docker compose up -d --build pipe`.

**Não foi feito:** commit, push, migration ou deploy nesta sessão — pendentes.

---

## Módulo Inventário — gestão de variantes e SKUs (2026-12-12)

**Concluído**
- Etapa 5 aprovada: rotas, templates, testes e apresentação de variantes e SKUs do Inventário, com proteção por módulo ativo e isolamento por utilizador.
- Tarefa 5.1 — Listagem de variantes por produto: rota `variantes_listagem`, template `variantes.html`, tabela com SKU, tamanho, cor, stock, estado, custo efetivo, preço efetivo, ações e navegação ativa.
- Tarefa 5.2 — Criação e edição individual de variantes: rotas `variante_nova` e `variante_editar`, template partilhado `variante_form.html`, SKU automático (`SPZ-000001`, …) ou manual, campos opcionais preservam ou limpam valores.
- Tarefa 5.3 — Validação e apresentação do SKU: prefixo `SPZ-` com mínimo de 6 dígitos, máximo de 40 caracteres, geração automática sequencial por utilizador, rejeição de duplicados, ajuda visual no formulário.
- Tarefa 5.4 — Criação em lote: rota `variantes_lote`, template `variantes_lote.html`, eixos de tamanho/cor (máx. 10 valores cada, até 100 combinações), eixos vazios → `None`, valores duplicados rejeitados, custo/preço/stock mínimo/unidade comuns, SKU gerado pelo serviço, operação atómica.
- Tarefa 5.5 — Arquivar e reativar variantes: rotas `variante_arquivar` e `variante_reactivar` (POST, CSRF), `eliminar_variante()` elimina sem histórico e arquiva preservando movimentos, `reactivar_variante()` bloqueado se produto arquivado, ações na listagem respeitando o estado.
- Tarefa 5.6 — Stock, custo e preço efetivos: confirmação de apresentação sem N+1 (stock via `obter_stocks_variantes()` em lote), formatação decimal fixa (stock 3 casas, custo 4, preço 2), valores como `0`, `12.5`, `1234.5678`, variantes arquivadas apresentam dados corretamente.
- Testes: suite completa do Inventário — 289 passed, sem regressões; `git diff --check` limpo.

**Deploy**
- Não há alteração de esquema nem migração nova para a Etapa 5. A migration `99dac0140595` da fundação do Inventário continua por aplicar em produção.
- PythonAnywhere: `git pull` + Reload da aplicação web.
- Home server: `git pull` + `docker compose up -d --build pipe`.

**Não foi feito:** commit, push, migration ou deploy nesta sessão — pendentes.

---\n\n## Módulo Inventário — gestão de categorias e produtos (2026-12-11)

**Concluído**
- Tarefa 4 aprovada: Blueprint protegido por autenticação e ativação do módulo; gestão de categorias e listagem/pesquisa de produtos isoladas por utilizador.
- Pesquisa por nome, categoria e estado (`todos`, `activos`, `arquivados`), com filtros validados, ordenação determinística e indicação de produtos arquivados.
- Consulta individual e rotas de criação, detalhe e edição de produtos, integradas com os serviços e formulários existentes; campos opcionais preservam ou limpam valores segundo a presença no pedido.
- Templates de categorias e produtos, navegação e apresentação mobile-first com suporte aos temas existentes.
- Testes de serviços, rotas e apresentação acrescentados. A migration da fundação do Inventário foi validada em ambiente isolado e continua por aplicar em produção.

**Deploy**
- A aplicação necessita da migration do Inventário antes de utilizar o módulo numa base de dados que ainda não tenha o esquema correspondente. Rever e aplicar a migration através do procedimento Flask-Migrate documentado, com backup e validação; depois, PythonAnywhere requer Reload. No home server, reconstruir e actualizar o serviço `pipe` com `docker compose up -d --build pipe`.

## Versão v1.8.61 — 2026-12-12

- Concluída e aprovada a Etapa 5 do Inventário: gestão de variantes e SKUs (listagem, criação/edição individual, SKU automático e manual, criação em lote por tamanho×cor, arquivo e reativação, stock/custo/preço efetivos com indicação de herança).
- Acrescentados rotas, templates (`variantes.html`, `variante_form.html`, `variantes_lote.html`), navegação e estilos mobile-first com suporte aos temas existentes.
- Testes de rotas, apresentação e desempenho sem N+1 acrescentados; suite do Inventário: 289 passed, sem regressões; `git diff --check` limpo.
- Sem alteração de esquema nem migração nova. A migration `99dac0140595` da fundação do Inventário continua por aplicar em produção.

## Versão v1.8.60 — 2026-12-11

- Concluída e aprovada a Tarefa 4 do Inventário: categorias, pesquisa/listagem, detalhe, criação e edição de produtos, com proteção por módulo ativo e isolamento por utilizador.
- Acrescentados templates e navegação coerentes com o design system, com layout mobile-first e suporte aos temas claro e escuro.
- A migration do Inventário continua por aplicar em produção. Seguir o procedimento Flask-Migrate com backup antes de disponibilizar o módulo; depois, PythonAnywhere requer Reload e o home server requer `docker compose up -d --build pipe`.

## Módulo Inventário — fundação, serviços e formulários (2026-12-09)

**Concluído**
- Tarefa 1: modelos Categoria, Produto, Variante e Movimento, tabela de sequência SKU e migration `99dac0140595`, validada em base isolada; não aplicada à BD de produção.
- Tarefa 2: serviços de categorias, produtos e variantes; geração transaccional de SKU; operações de stock, movimentos imutáveis, arquivo e herança de custo/preço.
- Tarefa 3: formulários WTForms `CategoriaForm`, `ProdutoForm`, `VarianteForm`, `MovimentoForm` e `VarianteLoteForm`; validação de limites, escolhas, CSRF, decimais e data do movimento. Descrição do produto limitada a 2.000 caracteres; lotes limitados a 10 valores por eixo (máximo 100 combinações).
- Escritas usam sessões SQLAlchemy independentes, `BEGIN IMMEDIATE`, um commit e rollback em caso de erro. Timeout SQLite de cinco segundos aplicado apenas à engine principal.
- Valores decimais persistidos como inteiros escalados e expostos como `Decimal`; integridade por utilizador reforçada por validações, FKs compostas e índices únicos parciais.
- Auditoria técnica da Tarefa 2 aprovada com ressalvas: clarificar a aceitação de SKU manual igual a `proximo_numero`; reforçar a cobertura dos limites de SKU e das garantias transaccionais/concorrentes.

**Por implementar**
- Rotas, templates e interface do Inventário.
- Exportação CSV, histórico paginado e restante âmbito das tarefas seguintes do plano.

**Validação conhecida**
- Testes dos formulários: 71 passaram; 72 avisos.
- Suite integrada do Inventário (formulários, modelos, integridade, decimais e serviços): 128 passaram; 550 avisos.
- O relatório da Tarefa 2 regista suite completa final 1.129 aprovados, 28 falhados e 1 ignorado. Os relatórios anteriores da Tarefa 1 registam 1.100/29/1, pelo que a diferença e a identidade das falhas completas permanecem inconclusivas sem outputs brutos comparáveis.
- A auditoria não encontrou falhas confirmadas de stock negativo concorrente, reutilização persistente de SKU, isolamento por utilizador ou gestão das sessões.
- `test_tasks_executor.py::test_timeout_na_ultima_tentativa_e_falha` falhou numa execução anterior e passou em três execuções isoladas; causa não determinada.
- A migration do Inventário continua por aplicar em produção.

## Versão v1.8.59 — 2026-12-09

- Concluída e aprovada a Tarefa 3 do Inventário: formulários WTForms para categorias, produtos, variantes, movimentos e criação em lote. Validação mantém custos, preços e quantidades em `Decimal`, verifica precisão/sinal, choices e sentido condicional; `data_movimento` é opcional e delega o default UTC no serviço.
- Descrição do produto limitada a 2.000 caracteres. O lote aceita no máximo 10 tamanhos e 10 cores (até 100 combinações). SKU vazio permite geração automática na criação; a futura rota de edição deve omitir a chave `sku` quando vazia para preservar o SKU actual.
- Testes focados dos formulários: 71 passaram, 72 avisos. Suite integrada do Inventário: 128 passaram, 550 avisos. A revisão independente não encontrou defeitos funcionais confirmados; as lacunas de cobertura identificadas foram complementadas.
- Não foram criadas rotas, templates, interface ou alterações de esquema. Sem migration ou dependências novas. Deploy de código: PythonAnywhere `git pull` + Reload; home server `git pull` + `docker compose up -d --build pipe`.

## Versão v1.8.58 — 2026-12-09

- Concluídas as Tarefas 1 e 2 do módulo Inventário: fundação de dados e serviços de domínio para categorias, produtos, variantes, SKU, stock e movimentos. A migration `99dac0140595` foi validada apenas em ambiente isolado e continua por aplicar em produção.
- A auditoria técnica da Tarefa 2 foi aprovada com ressalvas. A implementação usa sessões independentes e `BEGIN IMMEDIATE`; stock usa inteiros escalados e `Decimal`; os 57 testes focados passaram. Clarificar a política para SKU manual igual a `proximo_numero` e reforçar testes de limites e concorrência.
- Suite completa reportada pela Tarefa 2: 1.129 aprovados, 28 falhados, 1 ignorado. A execução anterior registada na revisão da Tarefa 1 foi 1.100/29/1; sem outputs brutos, a diferença não pode ser atribuída com segurança.
- Não foram implementadas rotas, formulários ou interface. No PythonAnywhere, deploy de código requer `git pull` e Reload da aplicação web. No home server, requer `git pull` e `docker compose up -d --build pipe`. Sem migration para a Tarefa 2.

## Versão v1.8.57 — 2026-12-08

- Correções de deploy no home server: `app/tasks/models.py` ganha `from __future__ import annotations` após o docstring do módulo (PEP 563), resolvendo `NameError` na referência avançada `TaskQueue` que impedia o arranque do worker na imagem rebuildada; `docker-compose.yml` define imagens distintas `pipe:web` e `pipe:worker` por serviço, permitindo build/rollback independentes no home server (não afeta o PythonAnywhere).
- Novo job independente `backup_tasks_db` (categoria `sistema`, diário às 03:30 em `Europe/Lisbon`) com retenção GFS própria (7 diários, 4 semanais, 6 meses), isolada da retenção de `pipe.db`; nomenclatura genérica multi-prefixo `pipe-*` e `tasks-*` restringida por `PADRAO_FICHEIRO_GENERICO`; configuração dedicada `PIPE_BACKUP_TASKS_*`; CLI unificado `scripts/backup_bd.py --origem pipe|tasks`; diretório isolado `/app/backups/tasks` com suporte a SQLite WAL. 69 testes novos, existentes continuam a passar.

## Versão v1.8.56 — 2026-12-07

- Concluída a Fase 2 do PIPE (Blocos 4.0 a 4.4): gestão dinâmica de agendamentos com interface administrativa completa.
- **Bloco 4.0**: `versao_esperada` optimistic concurrency em `configurar_config()`, `configurar_agendamento()`, `repor_configuracao()`; sentinela `_NAO_ENVIADO`; guardião atómico na escrita; rollback completo incluindo auditoria em conflito; distinguir colisão de PK de outros `IntegrityError`.
- **Bloco 4.1**: listagem = união registry ∪ task_config ∪ TaskQueue (sem duplicados, órfãos preservados); detail funciona para tarefa registada sem TaskQueue; cálculo local da próxima execução (Europe/Lisbon); quatro estados desativada/sem_agendamento/invalida/agendada; sem novos POST endpoints. Correção: `_carregar_registry()` propaga falhas.
- **Bloco 4.2**: POST `/admin/tarefas-agendadas/<task_id>/configurar` reutilizando blueprint existente; `@login_required` + `@admin_required`; CSRF global; validar `versao_esperada` como inteiro não negativo (rejeitar booleans, floats, negativos, vazio, não-dígitos); passar versão para `configurar_agendamento(..., versao_esperada=...)`; persistir exclusivamente via serviço; `ValueError` não perde config anterior; `motivo` opcional.
- **Bloco 4.3**: POST `/admin/tarefas-agendadas/<task_id>/repor`; `@login_required` + `@admin_required`; CSRF global; `versao_esperada` via `_parse_versao_esperada()`; `motivo` obrigatório (non-empty após `strip()`); persistir exclusivamente via `repor_configuracao()`; passar `current_user.username`, `origem='web'`, `motivo`, versão; `ValueError` → flash+redirect (config intacta); erros inesperados → rollback+raise; sucesso → flash+redirect para detalhe; tarefas não no registry → redirect para listar; `_garante_registro_task_queue()` cria linha com `autorizacao='bloqueada'`/`estado_operacional='ocioso'` se faltar, nunca altera existentes.
- **Bloco 4.4**: interface de gestão dinâmica de agendamentos; rota GET/POST `/configurar`; formulário com dois formulários HTML independentes (Guardar POST `/configurar` motivo opcional; Repor POST `/repor` motivo obrigatório); CSRF e `versao_esperada` próprios em cada; select de tipo sem predefinição quando não existe agendamento; campos dinâmicos por tipo via JS; erros de validação/conflito renderizam diretamente o template (sem redirect) preservando valores submetidos; conflito atualiza `versao_esperada` para a persistida e exige nova submissão explícita; `backup_bd` configurável sem alterar regras de execução/autorização; correção `ErroRegisto` antes de `ValueError` para não ser interpretado como conflito de versão.
- Testes: 136 passados (Blocos 4.0–4.4); 145 regressão combinada passados; `git diff --check` limpo.
- Deploy: no PythonAnywhere, `git pull` + Reload da aplicação web; no home server, `git pull` + `docker compose up -d --build pipe` (CSS novo em `configurar.html`).

## Versão v1.8.55 — 2026-12-06

- Corrigida a sobreposição de controlos na listagem de Tarefas Agendadas: a célula de acções mantém o comportamento de tabela, formulários e ligações ficam empilhados e textos longos podem quebrar linha. Removidas regras responsivas duplicadas e fora do respectivo `@media`.
- Validação: `tests/test_tarefas_agendadas.py` — 22 passaram; `git diff --check` limpo. Avisos de depreciação existentes e cache do pytest sem permissões de escrita.
- Sem alterações de lógica, BD ou dependências. No home server, executar `git pull` e `docker compose up -d --build pipe`; depois confirmar com `docker compose ps` e consultar os logs de `pipe`. A aplicação corre no contentor, pelo que a reconstrução é necessária para incluir o CSS actualizado.

## Versão v1.8.50 — 2026-12-02

- Concluída a Etapa 4: `app/services/backup_service.py` cria cópias consistentes da BD funcional com `sqlite3.Connection.backup()` e origem em `mode=ro`, sem `shutil.copy2` sobre a BD activa e sem alterar `journal_mode`. O ficheiro final só é promovido, com `os.link`, depois de `PRAGMA integrity_check` e SHA-256; qualquer falha remove o temporário e nunca deixa um backup parcial válido. Nomes estritos `pipe-YYYYmmddTHHMMSSZ-<hex8>.db`, lock exclusivo, temporários `0640` e verificação de espaço.
- Cada backup diário é testado por restauro: materializado como BD independente num diretório temporário, reaberto em leitura, validado por `integrity_check`/SHA e confrontado com as tabelas esperadas. Valida o ficheiro, não migrações nem o arranque da aplicação.
- Retenção GFS de 14 diários, 8 semanas e 12 meses, com `dry_run`: só considera registos válidos com ficheiro presente e SHA confirmado, preserva sempre o mais recente e nunca elimina ficheiros sem registo, fora do padrão, inválidos ou com SHA divergente. Os ficheiros antigos de `/opt/pipe/backups` ficam fora do sistema.
- A tarefa `backup_bd` corre diariamente às 03:00 em `Europe/Lisbon`, categoria `sistema`, timeout de 600 s e uma tentativa. Regista o resultado completo na nova tabela `backup_registo` em `tasks.db` e só aplica a retenção depois de um backup válido; uma falha de retenção não invalida o backup. `scripts/backup_bd.py` mantém o comando e o destino legado, delega no serviço, ganha `--verificar` e nunca elimina ficheiros.
- `config.py` e `.env.example` ganham `PIPE_BACKUP_*`; nos testes, o destino é temporário. Testes focados — 47 passaram. Suite completa — 647 passaram, 25 falharam e 3 foram ignorados (baseline 600/25/3); as 25 falhas são as conhecidas em `test_assistente_combustiveis.py`, sem novas. Execução em contentor sem `.env`, `instance` ou BD de produção e com chave fictícia para Meteorologia. `git diff --check` limpo.
- Persistência nova apenas em `tasks.db`; `pipe.db` mantém 958 464 bytes, integridade `ok` e 28 tabelas, e `tasks.db` não foi criado. `PIPE_TASKS_ARMADO=0`; não se executaram backups ou restauros reais, o worker não foi activado e não houve corte operacional. PythonAnywhere continua como executor real: após o push, `git pull` basta, sem migração.
- Corrigido o controlo de ativação do worker: `app/tasks/worker.py` deixa de impor `PIPE_TASKS_ARMADO='0'` antes de `create_app()` e após a criação/injeção da aplicação, passando a respeitar o valor recebido do ambiente. O worker continua desarmado por padrão (`PIPE_TASKS_ARMADO=0`) e apenas `PIPE_TASKS_ARMADO=1` permite a execução de tarefas. O mecanismo de segurança do executor (`Executor._armado()`) foi preservado inalterado. 24 testes de `tests/test_tasks_runtime.py` passaram (incluindo 6 casos parametrizados de valores inválidos). Não foi criado nem iniciado o contentor `pipe-worker`.
- No home server, a configuração Compose local (não rastreada) passou a montar `/opt/pipe/backups:/app/backups` e a definir `PIPE_BACKUP_DIR=/app/backups` no `pipe-worker`; aplicar com `docker compose up -d --build pipe-worker` e confirmar com `docker compose ps` e `docker compose logs --tail=100 pipe-worker`, mantendo o worker desarmado. Fica por planear uma segunda cópia cifrada fora do home server (por exemplo `restic` para armazenamento S3-compatible, com retenção e prova de restauro periódica).

- Concluída a Etapa 3: jobs de Euromilhões, Combustíveis e `pipeline_manha` registados no scheduler. A pipeline executa Resumo Diário → avisos de Tarefas → Calendário, passando `recebidos` e continuando após falhas parciais. As rotinas de Tarefas e Calendário foram extraídas para `app/tasks/jobs/notificacoes.py`; `scripts/pipe_tasks.py` mantém as funções e opções CLI legadas como wrappers compatíveis com o PythonAnywhere.
- O Euromilhões usa `euromilhoes_sorteios` e `euromilhoes_entregas` exclusivamente em `tasks.db`. Consulta a API de 15 em 15 minutos entre as 07:00 e as 19:00 em dias de sorteio; estado e resultados persistem para retoma. A lease atómica impede processamento concorrente. As entregas são controladas por utilizador e canal, com três tentativas no máximo e esperas de 5 e 30 minutos; canais confirmados não são repetidos. Uma falha entre aceitação externa e confirmação local deixa resultado incerto e pode duplicar a mensagem, pois os canais actuais não oferecem chave de idempotência confirmada.
- O executor propaga o contexto Flask às threads de execução e o registry volta a descobrir jobs depois de uma reposição do registo.
- Testes focados — 64 passaram. Suite completa — 600 passaram, 25 falharam e 3 foram ignorados; as 25 falhas são as conhecidas em `test_assistente_combustiveis.py`, sem novas falhas. `compileall` e `git diff --check` limpos. Testes numa cópia temporária sem `.env`, `instance` ou BD de produção, com mocks e chave fictícia para Meteorologia.
- Persistência nova apenas em `tasks.db`; sem migração ou alteração à estrutura/dados de `pipe.db`. `PIPE_TASKS_ARMADO=0`; não se executaram tarefas reais, recolhas ou notificações e não houve corte operacional. PythonAnywhere continua como executor real. No PythonAnywhere, após o push, `git pull` actualiza o script e os módulos chamados; não é necessária migração nem alteração da scheduled task. Para disponibilizar o worker numa fase posterior, a configuração Compose local do servidor terá de incluir os serviços e executar `docker compose up -d --build pipe pipe-worker`; confirmar com `docker compose ps` e `docker compose logs --tail=100 pipe-worker`. Manter desarmado até ao procedimento de corte aprovado.

## Versão v1.8.52 — 2026-12-02

- Alteração mínima no executor (`app/tasks/executor.py`): com `PIPE_TASKS_ARMADO=0`, tarefas da categoria `sistema` (como `backup_bd`) passam a executar; as categorias `negocio` e `notificacoes` continuam bloqueadas. A decisão utiliza `spec.categoria` do registo da tarefa, sem exceções por nome de tarefa. Locks, timeouts, idempotência, registos de execução e tratamento de erros são preservados integralmente.
- Acrescentados 7 testes de barreira de segurança em `tests/test_tasks_executor.py` (sistema executa desarmado; negocio e notificacoes ignoradas desarmado; todas executam armado; tarefa desconhecida continua erro; lock funciona desarmado) e atualizado `tests/test_tasks_backup.py` (backup executado desarmado por categoria sistema).
- Validação: 148 testes de `tests/test_tasks_*.py` passaram, sem regressões. Nenhuma base de dados de produção, contentor ou serviço foi alterado. `PIPE_TASKS_ARMADO` mantido a `"0"` em `docker-compose.yml` e `config.py`. Nenhum commit nem push ainda.

## Versão v1.8.54 — 2026-12-02

- Concluída a Etapa B do plano de ativação: reconstrução da imagem Docker e recriação exclusiva do contentor `pipe-worker` com o código alterado (exceção de categoria `sistema` no executor). A aplicação web `pipe` não foi reiniciada (mesmo ID do contentor).
- Primeiro backup real executado com sucesso através do mecanismo oficial do PIPE (`Executor.executar("backup_bd")`), preservando executor, locks, idempotência, timeout, registo de execução, registo em `backup_registo`, verificações de integridade e SHA-256, e retenção GFS.
- Ficheiro de backup criado: `pipe-20261202T205333Z-f3d9541d.db` (987 136 bytes) em `/opt/pipe/backups/`. `PRAGMA integrity_check: ok`. SHA-256: `6ed83dd34bceae546ca9d124f96d58f4f546e0aef5b45c505ba6ed23e9e489b4`. Teste de restauro: `ok`. Registo em `backup_registo`: `estado_criacao=sucesso`, `integridade=ok`, `restauro=ok`, `valido=1`.
- `PIPE_TASKS_ARMADO` mantido a `"0"`. Apenas a categoria `sistema` executa; `negocio` e `notificacoes` continuam bloqueadas. Nenhuma tarefa de negócio foi executada.
- Nenhuma alteração a `docker-compose.yml`, `.env`, `Dockerfile` nem configurações do Ubuntu. Nenhum backup antigo apagado. Nenhuma migração executada.

## Versão v1.8.51 — 2026-12-02

- Otimização da tarefa Euromilhões (`app/tasks/jobs/euromilhoes.py`): acrescida validação prévia local (`_existe_trabalho_pendente` e `_datas_sorteio_pendentes`) que cruza `Jogo.data_sorteio <= hoje` (BD funcional) com `EuromilhoesSorteio` (tasks.db) antes de qualquer chamada à API externa. A tarefa deixa de consultar a API quando não existem chaves submetidas, quando só existem sorteios futuros ou quando todos os sorteios relevantes já estão verificados e entregues.
- Recuperação de sorteios anteriores pendentes: o job processa cada sorteio com `data_sorteio <= hoje` independentemente, de modo que um sorteio de hoje concluído, com lease ativa ou com `proxima_consulta` no futuro não bloqueie o processamento de sorteios anteriores ainda não verificados.
- Reutilização de resultados guardados: sorteios que já têm `resultados_json` em `tasks.db` retomam apenas as entregas pendentes, sem nova consulta à API.
- Chamada única à API: quando pelo menos um sorteio necessita de resultados, `obter_todos_sorteios()` é consultado uma única vez e os resultados são distribuídos por cada sorteio pendente.
- Processamento isolado por sorteio: uma falha no processamento de um sorteio não impede o processamento dos restantes.
- Nenhuma alteração a notificações, Executor, leases, idempotência, estados existentes, fuso `Europe/Lisbon` ou configuração do Scheduler. Não foram criados novos estados.
- 15 testes novos em `tests/test_tasks_euromilhoes.py` cobrrendo: ausência de chaves, apenas chaves verificadas, sorteios futuros, sorteio passado não verificado, interrupção sem resultados, interrupção com resultados, resultados com entregas pendentes, tudo verificado e entregue, vários utilizadores no mesmo sorteio, vários sorteios pendentes, fuso Lisboa, hoje concluído sem bloquear anterior, lease ativa hoje sem bloquear anterior, hoje com resultados reutilizados e sorteio antigo com `proxima_consulta` no futuro.
- 31 testes de Euromilhões passaram, 101 testes de infraestrutura de tasks passaram. Suite completa: 670 passaram, 26 falharam (preexistentes em `test_assistente_combustiveis.py` e `test_convites_email.py`, sem regressões novas). Nenhuma tarefa real, notificação ou chamada à API real foi executada. `PIPE_TASKS_ARMADO=0` mantido.

## Versão v1.8.48 — 2026-12-01

- Concluída a Etapa 2 da infraestrutura de tarefas: scheduler `BlockingScheduler` do APScheduler 3.x em `Europe/Lisbon`, polling da fila manual e worker independente do Gunicorn, com heartbeat e encerramento por `SIGTERM`/`SIGINT`.
- O scheduler carrega os agendamentos do registry e overrides em `task_config`, com `coalesce=True`, `max_instances=1` e `misfire_grace_time=60`. O polling usa o claim atómico e a recuperação de leases da Etapa 1. Disputas locais devolvem o pedido à fila sem consumir tentativa.
- `PIPE_TASKS_ARMADO=0` é o valor inicial e obrigatório do worker nesta etapa. A verificação está no executor: agendamentos não executam tarefas de negócio e pedidos manuais ficam pendentes, sem claim. A inicialização do worker também evita o seed na BD funcional.
- Acrescentados 12 testes de runtime com `create_app('testing')` e `tasks.db` isolada. Validação: testes do runtime — 12 passaram; suite completa — 583 passaram, 25 falharam e 3 foram ignorados. As 25 falhas são as conhecidas em `test_assistente_combustiveis.py`; a falha histórica de Convites não se reproduziu. Contentor de testes sem `.env` nem `instance` reais; `git diff --check` e YAML do Compose válidos.
- Sem migração ou escrita na BD funcional; não foram migradas nem executadas tarefas de negócio. O `docker-compose.yml` do ambiente continua local e não rastreado, pelo que a definição de `pipe-worker` não faz parte deste commit. No servidor, actualizar essa configuração local e executar `docker compose up -d --build pipe pipe-worker`; confirmar os dois serviços com `docker compose ps` e verificar `docker compose logs --tail=100 pipe-worker`. O worker mantém-se desarmado.

## Versão v1.8.47 — 2026-12-01

- Criado o núcleo do sistema modular de tarefas agendadas (`app/tasks/`), sem ligação à aplicação web nem ao `scripts/pipe_tasks.py` (Etapa 1 de 3): registo de tarefas por decorador, agendamentos `diario/semanal/mensal/intervalo/cron` validados pelo `CronTrigger` do APScheduler 3.11, persistência própria e executor.
- A BD do scheduler é separada da funcional: `instance/tasks.db` com engine SQLAlchemy própria guarda histórico (`task_execution`), configuração (`task_config`), pedidos manuais (`task_pedido`) e heartbeat (`task_heartbeat`). A chave de idempotência é reservada antes do corpo da tarefa correr; um timeout nunca inicia retry com a tentativa anterior activa (fica `bloqueada`). Pedidos manuais têm claim atómico com lease e recuperação de abandonados; execuções órfãs passam a `interrompida` no arranque.
- `config.py` ganha `TASKS_DATABASE_URI` (produção `instance/tasks.db`, testes em memória); `requirements.txt` passa a incluir `APScheduler>=3.11,<4`; criado `requirements-dev.txt` (só pytest, fora da imagem de produção).
- Validação: 77 testes novos em `tests/test_tasks_*.py`, todos aprovados (TDD). Suite completa — 570 passaram, 26 falharam e 3 ignorados, com as mesmas 26 falhas pré-existentes (25 em `test_assistente_combustiveis.py` e 1 em `test_convites_email.py`), sem regressões. Testes corridos em contentor `python:3.12-slim` (o host não tem pip/venv); nenhum ficheiro criado em `instance/`.
- Sem migração nem alteração à BD funcional. No deploy: `git pull`, `pip install -r requirements.txt` (nova dependência APScheduler) e Reload; operacionalmente nada muda até a Etapa 2 ligar o scheduler.

## Versão v1.8.46 — 2026-12-01

- Corrigidos os URLs das chamadas API no módulo Passwords/Cofre: o template usa agora `url_for()` para os endpoints registados, sem concatenar `/api/` ao caminho terminado em `/` da página. Mantidos CSRF, sessão, gerador, operações do cofre, importação CSV e extensão.
- Adicionado teste de regressão que valida os URLs no HTML renderizado e impede a ocorrência de `/passwords//api/`.
- Validação estática do template e `git diff --check` sem erros. Os testes pytest e a importação da aplicação não puderam ser executados: o ambiente não tem `pytest` nem Flask instalados.
- Sem alterações de base de dados ou dependências. No servidor Ubuntu, executar `git pull` e `docker compose up -d --build pipe` para reconstruir e actualizar o contentor da aplicação; depois confirmar o serviço em `https://home-server.tail28173e.ts.net/passwords/`.

## Versão v1.8.45 — 2026-11-30

- Renovada a fila de modelos gratuitos do OpenRouter: `baidu/ernie-5.5-flash-preview:free` como principal, `nvidia/nemotron-3.5-super-vl:free` e `nvidia/nemotron-3-ultra-550b-a55b:free` como alternativas e `openrouter/free` no fim, como router automático. O Resumo Diário voltou a ser redigido por LLM; todos os IDs anteriores devolviam 404 — o período gratuito do MiniMax terminou em 22/10/2026 e os restantes modelos foram retirados do catálogo.
- O limite de saída por omissão sobe de 1000 para 3000 tokens (`OPENROUTER_MAX_TOKENS`): os modelos gratuitos actuais são de raciocínio e gastavam o orçamento antes de produzir `content`, deixando a resposta vazia.
- O orçamento da pré-visualização do Resumo Diário sobe de 10 para 20 s (`RESUMO_LLM_ORCAMENTO_WEB`), para caber a chamada e uma correcção numérica; a task mantém 30 s.
- Validação: testes focados do cliente e do Resumo Diário — 133 passaram; suite completa — 495 passaram, 1 ignorado e 33 subtestes passaram; 25 falhas pré-existentes em `tests/test_assistente_combustiveis.py` por falta de preços activos nas fixtures. Simulações reais contra o OpenRouter (task e web) produziram texto por LLM; `compileall` e `git diff --check` limpos.
- Sem alterações de base de dados ou dependências. No PythonAnywhere, actualizar `OPENROUTER_MODEL=baidu/ernie-5.5-flash-preview:free`, `OPENROUTER_MAX_TOKENS=3000` e `RESUMO_LLM_ORCAMENTO_WEB=20` no `.env`/ambiente, executar `git pull` e Reload; confirmar no log da task `Texto redigido por LLM`.

## Versão v1.8.44 — 2026-11-25

- Os emails pontuais da administração usam agora o compositor comum do PIPE, com o mesmo layout HTML dos restantes emails e alternativa em texto simples. O assunto e o corpo escritos pelo admin são preservados; o HTML escapa o conteúdo, mantém as quebras de linha e identifica o envio da administração no rodapé.
- Validação focada de emails administrativos e convites: 33 passaram. Suite completa: 486 passaram, 1 ignorado e 32 falharam em testes existentes de Combustíveis e Meteorologia; 33 subtestes passaram. `compileall` e `git diff --check` limpos.
- Sem nova migração de base de dados ou dependências. No PythonAnywhere, fazer `git pull` e Reload; a migração `b87e31c4f026` da v1.8.43 continua necessária para instalações que ainda não a aplicaram.

## Versão v1.8.43 — 2026-11-24

- A administração pode enviar emails pontuais a um utilizador activo por vez através da API actual do Zoho Mail. O histórico regista o estado de cada tentativa e permite reenviar com confirmação explícita.
- Os estados distinguem falha, resultado incerto e aceitação pela API; aceitação não confirma entrega. O envio está limitado globalmente a cinco tentativas por hora nesta ferramenta, sem reenvio automático.
- Validação focada de email administrativo e convites: 32 passaram. Suite completa: 485 passaram, 1 ignorado e 32 falharam em testes existentes de Combustíveis e Meteorologia; 33 subtestes passaram. Migração verificada isoladamente em SQLite; `compileall` e `git diff --check` limpos.
- No PythonAnywhere, fazer backup da base de dados, `git pull`, activar o ambiente virtual, executar `flask db upgrade` e `flask db current`, confirmar a revisão `b87e31c4f026` e fazer Reload.

## Versão v1.8.42 — 2026-11-19

- Migrada a Meteorologia para OpenWeather: pesquisa geográfica, condições actuais e previsão gratuita de cinco dias em intervalos de três horas; a previsão diária agrega temperaturas, probabilidade e precipitação. Assistente e Resumo Diário mantêm o payload normalizado; os cartões indicam até cinco dias.
- As temperaturas do cartão actual e a velocidade do vento são apresentadas como inteiros; mínima diária surge antes da máxima.
- Validação focada: Meteorologia, Assistente, prompts e Resumo Diário — 75 passaram e 8 subtestes passaram. Suite completa — 478 passaram, 1 ignorado e 33 subtestes passaram; 25 falhas conhecidas em `tests/test_assistente_combustiveis.py` por ausência de preços nas fixtures. `compileall` e `git diff --check` limpos.
- Sem alterações de base de dados ou dependências. No PythonAnywhere, configurar `OPENWEATHER_API_KEY` no ambiente da aplicação e executar `git pull` e Reload.

## Versão v1.8.41 — 2026-11-17

- Os cartões dos próximos 7 dias apresentam também o volume previsto de precipitação acumulado por dia, em milímetros; previsões antigas em cache sem este campo mostram um traço.
- Validação: `tests/test_meteorologia.py` passou; suite completa — 475 passaram, 1 ignorado e 33 subtestes passaram; 25 falhas conhecidas em `tests/test_assistente_combustiveis.py` por falta de preços nas fixtures; `git diff --check` limpo.
- Sem alterações de base de dados ou dependências. Em PythonAnywhere, executar `git pull` e Reload.

## Versão v1.8.40 — 2026-11-17

## Versão v1.8.40 — 2026-11-17

- Os cartões das próximas 24 horas apresentam também o volume previsto de precipitação por hora, em milímetros; previsões antigas em cache sem este campo mostram um traço.
- Validação: `tests/test_meteorologia.py` — 43 passaram; suite completa — 475 passaram, 1 ignorado e 33 subtestes passaram; 25 falhas conhecidas em `tests/test_assistente_combustiveis.py` por falta de preços nas fixtures; `git diff --check` limpo.
- Sem alterações de base de dados ou dependências. Em PythonAnywhere, executar `git pull` e Reload.

## Versão v1.8.39 — 2026-11-16

## Versão v1.8.39 — 2026-11-16

- O Resumo Diário usa o Telegram como canal principal e envia por email quando o Telegram não está activo, não tem chat_id ou falha, desde que o utilizador tenha o email activo. O dia só fica registado após sucesso num dos canais e o email não duplica um envio Telegram bem-sucedido.
- Criado um template próprio de email para o Resumo Diário, em HTML e texto simples, e uma acção na página do módulo para testar o envio por email. Os botões identificam explicitamente Telegram e email; a ligação do email abre a página inicial do PIPE.
- Validação: suite focada de emails e Resumo Diário — 124 passaram; após os ajustes finais de rótulo e ligação, 2 testes directamente afectados passaram; `git diff --check` e compilação Python limpos. Suite completa — 473 passaram, 1 ignorado e 33 subtestes passaram; 25 falhas conhecidas em `tests/test_assistente_combustiveis.py` por fixtures de preços activos.
- Sem alterações de base de dados ou dependências. Em PythonAnywhere, executar `git pull` e Reload.

## Versão v1.8.38 — 2026-11-12

- Corrigida a vista mensal do Calendário para representar eventos multidiários em todos os dias abrangidos, com segmentos de início, continuação e fim; a altura mínima mantém visíveis os segmentos sem título.
- Validação: `tests/test_calendario_js.py` — 1 teste passou; suite completa — 461 passaram, 1 ignorado e 33 subtestes passaram; 25 falhas conhecidas em `tests/test_assistente_combustiveis.py` por falta de preços activos nas fixtures; `git diff --check` limpo.
- Sem alterações de base de dados ou dependências. Em PythonAnywhere, executar `git pull` e Reload.

## Versão v1.8.37 — 2026-11-04

- Criado o módulo Poupa Mais, com postos BP/Pingo Doce filtrados pelas preferências de Combustíveis, preço actualizado ou manual e simulação dos benefícios sem guardar histórico.
- O formulário mantém o posto seleccionado na sessão; apresenta litros estimados, montante após desconto BP e preço efectivo por litro, separando o saldo futuro Pingo Doce.
- Validação: `tests/test_poupa_mais.py` — 21 passaram; suite restante, excluindo `tests/test_assistente_combustiveis.py` — 454 passaram, 1 ignorado e 33 subtestes passaram; 25 falhas conhecidas nesse ficheiro por falta de preços activos nas fixtures; `git diff --check` limpo.
- Sem alterações de base de dados ou dependências. Em PythonAnywhere, executar `git pull` e Reload.

## Versão v1.8.36 — 2026-11-04

- O Resumo Diário identifica a localidade meteorológica no texto e nos dados enviados ao modelo; respostas que atribuam o tempo a Lisboa quando a localização configurada é outra são rejeitadas.
- Quando a validação detecta números inventados ou em falta, o Resumo Diário tenta até duas correcções orientadas pelo erro. Cada resposta é validada e as tentativas partilham o orçamento de tempo; outras falhas mantêm o fallback determinístico.
- Validação: testes do Resumo Diário — 94 passaram; suite completa — 439 passaram, 1 ignorado e 33 subtestes passaram; 25 falhas preexistentes em `tests/test_assistente_combustiveis.py` por falta de preços activos nas fixtures; `git diff --check` limpo.
- Sem alterações de base de dados ou dependências. Em PythonAnywhere, fazer `git pull` e Reload.

## Versão v1.8.34 — 2026-10-22

- Corrigida a apresentação da janela de leitura das notas em ecrãs estreitos no PythonAnywhere: a media query mobile (`max-width: 520px`) não anulava a ancagem de centragem, deixando a janela centrada em vez de bottom-sheet.
- Validação: `tests/test_notas_visualizacao.py` — 6 testes aprovados; `git diff --check` sem erros.
- Sem alterações de base de dados ou dependências. Em PythonAnywhere, actualizar com `git pull` e executar Reload.

## Versão v1.8.33 — 2026-10-22

- Corrigida a centragem da janela de leitura das notas no PythonAnywhere: o CSS (`pipe.css`) era servido em cache com a versão antiga e o Service Worker mantinha o ficheiro anterior, deixando a janela sem as regras de centragem.
- Alterado o cache-buster do CSS de `?v=7` para `?v=8` em `base.html` e a versão do Service Worker de `pipe-v3` para `pipe-v4` (`sw.js`), forçando a busca da nova versão nos clientes.
- Validação: `tests/test_notas_visualizacao.py` — 6 testes aprovados; `git diff --check` sem erros.
- Sem alterações de base de dados ou dependências. Em PythonAnywhere, actualizar com `git pull` e executar Reload.

## Versão v1.8.32 — 2026-10-22

- Na grelha de notas, clicar num cartão abre uma janela de leitura com o conteúdo completo, etiquetas e todos os itens da checklist; a edição fica numa acção explícita.
- Checklists podem ser marcadas na janela por donos e utilizadores com permissão de edição. O acesso de leitura partilhado mantém-se sem escrita; os dados da nota são servidos sem cache.
- Validação: `tests/test_notas_visualizacao.py` + `tests/test_partilha.py` — 26 testes aprovados; suite restante, excluindo `tests/test_assistente_combustiveis.py` e `tests/test_criar_admin.py` — 419 testes aprovados, 1 ignorado e 33 subtestes aprovados; sintaxe JavaScript, compilação Python e `git diff --check` sem erros. O primeiro teste da suite completa falha por não haver preços activos na fixture de Combustíveis; não houve validação visual interactiva por falta de navegador.
- Sem alterações de base de dados ou dependências. Em PythonAnywhere, actualizar com `git pull` e executar Reload.

## Versão v1.8.31 — 2026-10-21

- A eliminação de um utilizador na administração remove primeiro as partilhas criadas e recebidas, evitando violação da restrição `NOT NULL` em `partilha_recurso.dono_id`; recursos de outros utilizadores são preservados.
- Validação: `tests/test_partilha.py` — 20 testes aprovados; `git diff --check` sem erros. `tests/test_convites_email.py` e a suite completa ficaram por validar devido a erros de acesso às pastas temporárias no ambiente.
- Sem alterações de base de dados ou dependências. Em PythonAnywhere, actualizar com `git pull` e executar Reload.

## Versão v1.8.30 — 2026-10-21

- O Assistente IA usa `minimax/minimax-m3.1-flash:free` por omissão; Cohere e os restantes modelos actuais mantêm-se como fallbacks.
- Validação: `pytest tests/test_assistente_cliente.py -q` — 25 testes aprovados; `git diff --check` sem erros.
- Sem alterações de base de dados ou dependências. No PythonAnywhere, actualizar `OPENROUTER_MODEL` para o MiniMax, fazer `git pull` e executar Reload.

## Versão v1.8.29 — 2026-10-21

- Emails de partilha usam o design padrão do PIPE, com assunto conciso, permissão traduzida e ligação para gerir convites.
- A página de gestão apresenta «Leitura» e «Edição» em vez dos identificadores internos; os testes de partilha bloqueiam envios reais pelo Zoho.
- Validação: `pytest tests/test_partilha.py tests/test_convites_email.py -q` — 35 testes aprovados; `git diff --check` sem erros. A suite completa não foi executada.
- Sem alterações de base de dados ou dependências. Em PythonAnywhere, actualizar com `git pull` e executar Reload.

## Versão v1.8.28 — 2026-10-21

- Melhorada a página de gestão de partilhas: texto introdutório mais claro, estados visuais explícitos e acções responsivas em ecrãs estreitos.
- O carregamento das listas é independente; uma falha numa secção apresenta erro e opção de nova tentativa sem bloquear as restantes.
- Validação: `pytest tests/test_partilha.py -q` (17 testes); suite abrangente (409 testes, 1 ignorado e 33 subtestes), excluindo os testes conhecidos dependentes de janela de dados externos e API; `git diff --check` sem erros.
- Verificação visual em Chrome, em vistas desktop e móvel; a navegação global continua cortada no ecrã estreito e não foi alterada nesta revisão.
- Sem alterações de base de dados ou dependências. Em PythonAnywhere, actualizar com `git pull` e executar Reload.

## Versão v1.8.27 — 2026-10-20

- Reforçada a resiliência da recolha de combustíveis: pedidos repetidos em falhas de ligação/timeout e respostas HTTP 429/5xx; páginas com JSON inválido também são repetidas.
- Falhas de estrutura ou processamento ficam isoladas por combustível, sem manter escritas parciais; falhas no commit fazem rollback e são registadas no estado quando a base de dados continua disponível.
- Sem alteração de BD ou dependências.
- Validação: testes de resiliência, seed e deduplicação — **22 passaram**; compilação Python e `git diff --check` limpos. A suite completa não terminou dentro do tempo disponível; `tests/test_assistente_combustiveis.py` mantém falhas conhecidas devido a fixtures fora da janela de preços activos.

## Versão v1.8.26 — 2026-10-19

- `README.md` do GitHub reescrito em inglês, orientado a recrutadores: hero com badges (versão, Python, Flask, 434 testes, deploy), índice de âncoras, overview/highlights, tabela com os 12 módulos (antes só 8), spotlights do Cofre, Assistente IA, Meteorologia e Partilha, tabela de segurança, stack actualizada (Flask 3.1.3, Flask-Migrate, Flask-Session), diagrama de arquitectura, testes, quickstart completo com variáveis de ambiente, deploy em 3 passos, links à documentação e nota de licença (sem `LICENSE` no repositório).
- Substituídos o «versão 1.0» desactualizado, o placeholder de screenshot e as referências obsoletas; corrigido «SMTP» para envio por API (Zoho Mail OAuth 2.0).
- Sem alteração de código nem de BD.
- Validação: `pytest --collect-only -q` — **434 testes recolhidos**; suite em sandbox com `--basetemp` local — **396 passaram, 33 subtests** (excluídos `tests/test_assistente_combustiveis.py`, falhas conhecidas por fixtures de preços, e `tests/test_criar_admin.py`, dependente da API Aberta); subconjuntos focados (partilha, notificações Telegram, resumo diário, segurança, convites) — **64 passaram**; `git diff --check` limpo; links internos do README verificados.

## Versão v1.8.25 — 2026-10-19

- O Resumo Diário usa o primeiro nome do utilizador na saudação; o modelo recebe instruções explícitas de português europeu, tom caloroso e conversacional, e hora local de Lisboa para escolher uma saudação coerente.
- As mensagens do Resumo Diário no Telegram são enviadas sem cabeçalho/assunto, tanto manualmente como na tarefa automática.
- Sem alteração de BD.
- Validação: `tests/test_resumo_diario.py`, `tests/test_resumo_diario_fase2.py` e `tests/test_resumo_diario_fase4.py` — 65 testes passaram; em conjunto com `tests/test_notifications_telegram.py` — 91 testes passaram; `git diff --check` limpo.

## Versão v1.8.24 — 2026-10-19

- Adicionado `AGENTS.md` à raiz do repositório com instruções persistentes para o Codex: comunicação e documentação em PT-PT, aprovação prévia do plano, validação e aprovação após implementação, documentação/commit/push após aprovação, salvaguarda de alterações locais e segredos, e indicação dos passos de deploy.
- Sem alteração funcional da aplicação ou da base de dados.
- Validação: `git diff --check`; testes de aplicação não aplicáveis a uma alteração apenas documental.

## Versão v1.8.23 — 2026-10-19

- **Partilha de recursos:** implementação completa da funcionalidade de partilha de tarefas (`tarefa`), notas (`nota`) e compromissos (`evento`) entre utilizadores, preservando anonimato (partilha feita via email/login, sem lista de utilizadores).
- Novo módulo `app/partilha/` com modelo `PartilhaRecurso` (tabela `partilha_recurso`), helpers de autorização (`obter_recurso_ou_404`, `pode_aceder_recurso`), blueprint com endpoints `/partilha/<tipo>/<id>`, `/partilha/<id>/aceitar`, `/partilha/minhas`, `/partilha/criadas`, `/partilha/<id>` (DELETE).
- Rotas existentes de tarefas (`tarefas/routes.py`), notas (`notas/routes.py`) e calendário (`calendario/routes.py`) atualizadas para aceitar acesso por dono ou partilha aceita (nível mínimo `edicao` para escrita).
- Migração Alembic `c43fd13b2c0b` (`adiciona_tabela_partilha_recurso`).
- Testes `tests/test_partilha.py`: **11 testes passaram** (criar, aceitar, acesso, negação, nível edição, listar partilhados, remover, auto-partilha, email inexistente, email vazio).
- **Com alteração de BD.**
- **Validação:** `tests/test_partilha.py` — 11/11; `tests/test_partilha.py` + `tests/test_tarefas.py` + `tests/test_notas.py` — sem regressões; `git diff --check` limpo.

## Versão v1.8.22 — 2026-10-18

- Removidos os scripts históricos `scripts/verificar_mailjet.py` e `scripts/migrar_convites_mailjet.py`, deixando de existir ferramentas obsoletas que chamavam a API Mailjet ou recriavam colunas antigas.
- O `README.md` apresenta agora o Zoho Mail como canal de email e documenta as variáveis `ZOHO_*` em vez das antigas `MAILJET_*`.
- Mantêm-se os briefings em `docs/historico/`, os registos do CHANGELOG, os avisos históricos de `Estado_Atual.md` e as migrations como referência da migração Mailjet → Zoho.
- **Sem alteração de BD.**
- **Validação:** `tests/test_convites_email.py` — **17 testes passaram**; `git diff --check` limpo; sem referências a `Mailjet` no `README.md`.

## Versão v1.8.21 — 2026-10-18

- **Resiliência da Meteorologia:** quando a API Open-Meteo está em baixo, o módulo, o Assistente e o Resumo Diário servem a última previsão com sucesso guardada (até 24 h), marcada como `de_cache`; a UI mostra aviso e intitula a secção «Horas guardadas» para não rotular horas passadas como futuras. Sem cache válida, mantém-se o comportamento de indisponível.
- Nova tabela `meteorologia_previsao_cache` (uma linha por coordenadas ~1 km, payload JSON, `obtida_em` indexado). Migração `a91e7c30d4b2` (down: `fd5793bc73bf`).
- **Com alteração de BD.**
- **Validação:** testes focados da Meteorologia: 42 passaram; Assistente + Resumo Diário: 22 passaram; `git diff --check` limpo. Suite completa ver no CHANGELOG.

## Versão v1.8.20 — 2026-10-18

- Validações de produção concluídas para segurança, autenticação, 2FA, notificações, Meteorologia, Resumo Diário, Calendário e restantes itens de deploy documentados.
- Mantém-se pendente apenas o teste ponta a ponta da extensão Chrome do Cofre, incluindo CORS, preenchimento de credenciais, ausência da chave nos cookies e expiração da captura pendente.
- **Sem alteração de BD.**
- **Validação:** confirmação manual do utilizador em produção.

## Versão v1.8.19 — 2026-10-18

- O Assistente apresenta apenas tarefas em aberto por omissão, incluindo nas agendas semanais; pedidos explícitos por tarefas concluídas ou por todas as tarefas continuam disponíveis.
- **Sem alteração de BD.**
- **Validação:** 37 testes focados passaram, 6 subtestes passaram; `git diff --check` limpo.


## Versão v1.8.18 — 2026-10-18

- O Assistente apresenta compromissos e tarefas da semana com datas, dias da semana, estados e totais calculados directamente dos dados; respostas de agenda reconhecidas são determinísticas e não dependem do modelo para calcular contagens ou dias.
- As ferramentas de leitura de tarefas e eventos aceitam filtros semanais e intervalos explícitos; resultados truncados preservam metadados de total e incompletude.
- Datas ISO com fuso são normalizadas para Europe/Lisbon ao criar/editar eventos pelo Assistente e pela API do Calendário.
- Mensagens do Assistente acima de 3.000 caracteres são rejeitadas. O cliente regista bytes da entrada e tokens reportados pelo OpenRouter após respostas bem-sucedidas e apresenta erro específico quando os modelos rejeitam o contexto. A contagem exacta prévia varia por modelo e não é conhecida localmente.
- **Sem alteração de BD.**
- **Validação:** testes focados do Assistente: 61 passaram, 6 subtestes passaram; selecção do Assistente: 95 passaram, 33 subtestes passaram. Suite completa: 387 passaram, 1 ignorado, 25 falharam em `tests/test_assistente_combustiveis.py` devido a fixtures de preços fora da janela activa de 30 dias. `git diff --check` limpo.


## Versão v1.8.17 — 2026-10-18

- Removido do email de teste de notificações o botão «Ver resultados» do Euromilhões, que já não se relaciona com a configuração geral de email.
- **Sem alteração de BD.**
- **Validação:** teste do utilizador aprovado; teste de regressão acrescentado para garantir que o email não inclui o link ou botão do Euromilhões.

## O que é o PIPE

Plataforma Inteligente Pessoal e Expansível — aplicação web Flask modular.
O nome é simultaneamente um acrónimo e o apelido do utilizador (Felipe = Pipe).
O módulo Euromilhões é o primeiro módulo, o módulo Tarefas é o segundo, o módulo Notas é o terceiro, o módulo Passwords é o quarto. O módulo Loja de Módulos é o sistema de personalização. O módulo Calendário é o oitavo módulo. O módulo Combustíveis é o nono módulo. O módulo Meteorologia é o décimo primeiro e o Resumo Diário é o décimo segundo. A arquitectura suporta adição de novos módulos com a mesma identidade visual.

---

## Estrutura do projecto

```
pipe-app/
├── app/
│   ├── __init__.py          # create_app, app factory + security headers
│   ├── extensions.py        # Limiter (Flask-Limiter, X-Forwarded-For para PA)
│   ├── static/
│   │   ├── css/pipe.css     # design system (tema escuro + tema claro via tokens semânticos) + cores de eventos do Calendário + navegação secundária
│   │   ├── icons/           # icon-192.png, icon-512.png (PWA)
│   │   ├── manifest.json    # PWA — manifest
│   │   ├── sw.js            # PWA — service worker (network-first para CSS/JS/HTML, cache pipe-v7)
│   │   └── js/
│   │       └── pipe.js      # JS base (alertas + alternância de tema claro/escuro)
│   ├── templates/
│   │   ├── base.html        # navbar + alternador de tema 🌙/☀️ + anti-FOUC + barra secundária «Voltar/Home» (oculta no dashboard) + meta `csrf-token` (cofre/extensão)
│   │   ├── dashboard.html   # dashboard — grelha híbrida de cards com resumos por provider (Tarefas + Calendário); fallback clássico automático se não houver provider
│   │   ├── emails/          # layout responsivo e templates HTML + texto simples dos emails PIPE
│   │   ├── assistente/
│   │   │   └── index.html   # interface de chat do Assistente IA
│   │   ├── auth/            # login, registo (por convite), 2FA, reset password
│   │   ├── euromilhoes/     # registo de jogos e comparação com sorteios
│   │   ├── meteorologia/    # Previsão do tempo (Etapa A: localização; Etapa B: previsão Open-Meteo)
│   │   │   ├── index.html   # vista de previsão: local, temperatura, sensação, 24h + 7 dias
│   │   │   └── localizacao.html  # pesquisa e confirmação da localização geográfica
│   │   ├── resumo_diario/   # resumo determinístico, configuração e envio manual por Telegram/email
│   │   │   └── definicoes.html  # opções, pré-visualização e envio
│   │   ├── tarefas/
│   │   │   ├── index.html   # vistas lista/detalhe + sidebar de tags
│   │   │   └── partials/    # items, form, sidebar
│   │   ├── notas/           # grelha de cartões, etiquetas, checklist
│   │   ├── passwords/       # gerador + cofre (desbloqueio) + exportação
│   │   ├── conversoes/      # conversor de ficheiros (HEIC→JPG, PNG/JPG→ICO)
│   │   ├── cambio/          # conversor de moedas (Wise v3 + fallback)
│   │   ├── cores/           # conversor HEX↔RGB↔HSL para Flutter
│   │   ├── modulos/
│   │   │   └── loja.html    # Loja de Módulos — ativar/desativar módulos
│   │   └── calendario/      # vista mensal + vista de agenda
│   ├── auth/                # Blueprint Auth
│   │   ├── __init__.py
│   │   ├── forms.py         # LoginForm, RegistoForm, 2FA, reset
│   │   ├── models.py        # User + Convite
│   │   └── routes.py        # /auth/*
│   ├── euromilhoes/         # Blueprint Euromilhões
│   │   ├── __init__.py
│   │   ├── models.py        # Jogo
│   │   └── routes.py        # /euromilhoes/
│   ├── tarefas/             # Blueprint Tarefas
│   │   ├── __init__.py
│   │   ├── models.py        # Lista, Tarefa, TagTarefa
│   │   ├── forms.py         # ListaForm, TarefaForm
│   │   ├── seed.py          # semear_listas_predefinidas (v1.5.7)
│   │   └── routes.py        # /tarefas/
│   ├── tasks/               # Núcleo do Task Scheduler (v1.8.47 — Etapa 1, sem rotas)
│   │   ├── __init__.py      # API pública do pacote
│   │   ├── registry.py      # @task + registo/descoberta de tarefas
│   │   ├── schedules.py     # diario/semanal/mensal/intervalo/cron (CronTrigger do APScheduler)
│   │   ├── models.py        # BD própria instance/tasks.db (execução, config, pedido, heartbeat)
│   │   └── executor.py      # execução, retry/timeout, idempotência e pedidos manuais
│   ├── notas/               # Blueprint Notas
│   │   ├── __init__.py
│   │   ├── models.py        # Nota, ItemChecklist, EtiquetaNota
│   │   └── routes.py        # /notas/
│   ├── passwords/           # Blueprint Passwords (gerador + cofre)
│   │   ├── __init__.py
│   │   ├── crypto.py        # AES-256-GCM + PBKDF2-SHA256 (600 000 it.) + bcrypt da password mestra
│   │   ├── models.py        # CofreConfig, CofrePassword + extrair_dominio() (dedup por domínio)
│   │   ├── wordlist.py      # lista PT ~200 palavras para passphrases
│   │   ├── generator.py     # geração com secrets + cálculo de força por entropia
│   │   └── routes.py        # /passwords/ + /passwords/api/cofre/* + /passwords/api/csrf-token
│   ├── cambio/              # Blueprint Câmbio
│   │   ├── __init__.py
│   │   ├── service.py       # MOEDAS + obter_taxa (Wise v3 + fallback, partilhado com Assistente IA)
│   │   └── routes.py        # /cambio/ — stateless, delega no service.py
│   ├── cores/               # Blueprint Cores Flutter
│   │   ├── __init__.py
│   │   └── routes.py        # /cores/ — stateless, HEX/RGB/HSL/CMYK para Flutter
│   ├── conversoes/          # Blueprint Conversões
│   │   ├── __init__.py
│   │   ├── models.py        # modelo Conversao (histórico, sem ficheiros)
│   │   └── routes.py        # /conversoes/ — HEIC→JPG + PNG/JPG→ICO
│   ├── assistente/          # Blueprint Assistente IA
│   │   ├── __init__.py
│   │   ├── cliente.py       # OpenRouter API, retry + fallback entre modelos
│   │   ├── contexto.py      # orquestração do fluxo, histórico em sessão, tool use
│   │   ├── ferramentas.py   # 8 ferramentas de leitura + 10 de escrita
│   │   └── routes.py        # /assistente/ + /assistente/api/*
│   ├── modulos/             # Blueprint Loja de Módulos
│   │   ├── __init__.py
│   │   ├── models.py        # UserModulo
│   │   ├── routes.py        # /modulos/loja
│   │   └── config.py        # MODULOS_DISPONIVEIS (12 módulos: Resumo Diário adicionado na v1.8.0)
│   ├── resumo_diario/       # Blueprint Resumo Diário, serviços e configuração por utilizador
│   │   ├── models.py        # ConfiguracaoResumoDiario (`resumo_diario_configuracoes`)
│   │   ├── routes.py        # definições, pré-visualização e envio manual
│   │   └── services.py      # recolha e composição determinística do resumo
│   ├── dashboard/           # Camada de resumos por provider (v1.7.0)
│   │   ├── base.py          # Contrato: `Estado`, `Metrica`, `DashboardProvider` (ABC)
│   │   ├── registry.py      # Registry explícito de providers + `carregar_providers()` em `create_app()`
│   │   ├── calendario.py    # (registo) -> provider em `app/calendario/dashboard.py`
│   │   └── tarefas.py       # (registo) -> provider em `app/tarefas/dashboard.py`
│   ├── calendario/          # Blueprint Calendário
│   │   ├── __init__.py
│   │   ├── models.py        # Evento
│   │   └── routes.py        # /calendario/ + /calendario/api/eventos
│   ├── combustiveis/        # Blueprint Combustíveis
│   │   ├── __init__.py
│   │   ├── models.py        # 5 tabelas (postos, preços, utilizador_concelho, utilizador_combustivel, estado_atualizacao)
│   │   ├── routes.py        # /combustiveis/ (dashboard, concelhos, tipos de combustível, actualização)
│   │   ├── services.py      # API Aberta (api.apiaberta.pt), obsolescência de postos, dedup
│   │   └── seed.py          # semear_concelhos_predefinidos (Braga, Vila Verde, Amares) — seed no criar_admin.py
│   ├── notifications/       # Sistema de notificações
│   │   ├── __init__.py
│   │   ├── models.py        # UserNotificationPreferences
│   │   ├── service.py       # orquestração de canais (Telegram + Email) + `ultimo_erro()`
│   │   └── channels/        # TelegramChannel (motivo + retry transitório), EmailChannel
│   └── admin/               # Blueprint de administração
│       ├── __init__.py
│       ├── decorators.py    # @admin_required
│       └── routes.py        # /admin/ — gestão de convites
├── chrome-extension/        # extensão Chrome MV3 do Cofre (com ícones)
│   ├── manifest.json        # MV3 — activeTab, storage, tabs; host_permissions <all_urls>
│   ├── background.js        # service worker — API do PIPE + captura (origem configurável)
│   ├── popup.html / popup.js # popup — estado, desbloquear, listar/copiar/actualizar
│   ├── content.js           # content script — captura apenas em forms de login (ignora o PIPE)
│   ├── icon48.png / icon128.png # ícones gerados por scripts/gerar_icones_extensao.py
│   └── README.md            # instalação, permissões e fluxo de uso
├── docs/
│   ├── guia-extensao-chrome.md    # guia passo a passo da extensão (instalar e usar)
│   └── historico/           # briefings e relatórios antigos
│       └── plano-cofre-passwords.md  # plano de correcção do Cofre
├── scripts/
│   ├── __init__.py                # package marker (permite import em testes)
│   ├── criar_admin.py            # cria admin + seed de listas/concelhos/recolha de postos
│   ├── promover_admin.py
│   ├── pipe_tasks.py            # única scheduled task do PythonAnywhere
│   ├── popular_combustiveis.py  # recolha manual de combustíveis (helper)
│   ├── remover_postos_ignorados.py  # limpeza dos postos em services.NOMES_IGNORADOS
│   ├── reset_postos_combustiveis.py  # reset das tabelas de postos/histórico (combustíveis)
│   ├── testar_assistente.py     # smoke test do Assistente IA contra a OpenRouter
│   ├── backup_bd.py             # cópia de segurança de instance/pipe.db (mantém as últimas 10)
│   ├── gerar_icones_extensao.py # gera icon48/icon128 da extensão Chrome (Pillow, sem Flask)
│   ├── verificar_telegram.py    # diagnóstico do canal Telegram: getMe + getChat + `--enviar-teste`
│   └── smoke_combustiveis.py    # smoke test da ferramenta get_combustiveis (Assistente IA)
├── tests/
│   ├── conftest.py              # guarda-civil: bloqueia `db.drop_all()` com BD de ficheiro (obrigatório create_app('testing'))
│   ├── conftest_utils.py        # helpers de fixture de app
│   ├── test_cofre.py            # 32 testes
│   ├── test_convites_email.py   # 14 testes
│   ├── test_pipe_tasks.py       # 16 testes (tarefas, calendário e integração do resumo)
│   ├── test_tarefas_listas_predefinidas.py  # 3 testes
│   ├── test_extensao_js.py      # 1 teste
│   ├── test_extensao_distribuicao.py  # 8 testes
│   ├── test_isolamento_bd.py    # 1 teste
│   ├── test_assistente_cliente.py     # 13 testes
│   ├── test_assistente_combustiveis.py# 31 testes
│   ├── test_assistente_contexto.py    # 9 testes
│   ├── test_assistente_contexto_truncagem.py # 10 testes
│   ├── test_assistente_meteorologia.py  # 14 testes (ferramenta get_meteorologia)
│   ├── test_assistente_registo.py       # 8 testes (invariante registo↔definições + regressão criar_tarefa)
│   ├── test_combustiveis_dedup.py     # 11 testes
│   ├── test_combustiveis_seed.py      # 3 testes (seed de concelhos predefinidos)
│   ├── test_criar_admin.py            # 7 testes (criar admin + seed + recolha inicial)
│   ├── test_modulos_security.py       # 1 teste (isolamento da activação de módulos)
│   ├── test_resumo_diario.py          # 8 testes (serviço, isolamento, datas e limite de texto)
│   ├── test_resumo_diario_fase2.py     # 16 testes (configuração, rotas, Telegram e rate limits)
│   ├── test_resumo_diario_fase3.py     # 8 testes (elegibilidade, envio automático, simulação e datas)
│   ├── test_tasks_registry.py          # 13 testes (registo e descoberta de tarefas)
│   ├── test_tasks_schedules.py         # 21 testes (agendamentos e CronTrigger do APScheduler)
│   ├── test_tasks_models.py            # 18 testes (persistência em tasks.db)
│   ├── test_tasks_executor.py          # 14 testes (executor, timeout e idempotência)
│   ├── test_tasks_pedidos.py           # 11 testes (pedidos manuais e recuperação)
│   └── smoke/                 # smoke tests (ex.: test smoke api de conversoes)
├── migrations/             # Flask-Migrate — baseline + revisões incrementais
│   └── versions/           # baseline 3b14f5bd26a5; c420a200f2f2 (Meteorologia); 3058f716df40 + 8f3b90a1c2d4 (Resumo Diário)
├── .env.example
├── requirements.txt
├── requirements-dev.txt    # só testes (pytest) — não entra na imagem de produção
└── README.md

```

---

## Módulos

### Módulo Auth (`app/auth/`)

- Registo por convite apenas — `Convite` com token único, validade de 7 dias e contador de usos (`convites_usados`)
- Login por email com `@login_required` (Flask-Login); `username` mantém-se como identificador interno de compatibilidade
- Perfil guarda nome próprio e apelido (`utilizadores.nome`, `utilizadores.apelido`); campos opcionais para contas antigas e pedidos no registo por convite
- Saudações do dashboard, Assistente e comunicações usam o nome próprio, com fallback para contas antigas
- 2FA: **Telegram, Email e TOTP** — métodos configuráveis e simultâneos (`UserNotificationPreferences`, `pyotp` + `qrcode`)
- Reset de password por email
- Rotas: `/auth/login`, `/auth/register`, `/auth/2fa/*`, `/auth/reset/*`
- Rotas críticas protegidas por rate limiting (`Flask-Limiter`); falhas de login registadas com `app.logger.warning` (email + IP)

### Módulo Euromilhões (`app/euromilhoes/`)

- Modelo `Jogo` — `jogos_euromilhoes` (numeros, estrelas, data_sorteio, filtrado por `user_id`)
- Interface de registo de combinações e visualização do histórico; cálculo do próximo sorteio

### Módulo Tarefas (`app/tarefas/`)

- Modelos: `Lista`, `Tarefa`, `TagTarefa`
- Formulários Flask-WTF (`ListaForm`, `TarefaForm`); semente de listas predefinidas (`tarefas.seed`)
- Vistas de lista e de detalhe com busca e filtros por etiquetas; apoio ao teclado (atalhos de navegação)
- Notificações: no dia do prazo e em todos os dias de atraso até conclusão

### Módulo Loja de Módulos (`app/modulos/`)

- Modelo `UserModulo` (`user_modulos`) — ativação/desativação de módulos por utilizador
- `MODULOS_DISPONIVEIS` em `app/modulos/config.py` com 12 módulos (inclui Meteorologia e Resumo Diário)
- Rotas: `/modulos/loja` (loja), `/modulos/api/toggle` (AJAX `POST` com `request.get_json()`); a identidade vem de `current_user.id`, nunca do `user_id` do browser (correcção de segurança v1.7.6, sem alteração de BD)

### Módulo Notas (`app/notas/`)

- Modelos: `Nota`, `ItemChecklist`, `EtiquetaNota`
- Cartões com 8 cores (paleta do Google Keep), fixar/arquivar, busca em tempo real, checklist inline e etiquetas

### Módulo Passwords (`app/passwords/`)

- **Gerador (stateless):** modos Password (8–64 chars), Passphrase (3–10 palavras PT), PIN (4–12 dígitos); barra de força por entropia; cópia para a área de transferência
- **Cofre (com BD — `cofre_configs`, `cofre_passwords`):** AES-256-GCM com chave derivada por PBKDF2-SHA256 (`COFRE_KDF_ITERATIONS`, 600 000) da password mestra (verificação por bcrypt); a chave existe apenas em sessão server-side (Flask-Session filesystem em `instance/flask_session/`) e nunca no cookie; expira ao fim de `COFRE_SESSION_TIMEOUT` (900 s), bloqueando apenas o cofre — a sessão de login mantém-se; entradas deduplicadas por domínio normalizado (`extrair_dominio()`, única fonte de verdade) + username; importação de CSV do Chrome; todas as queries filtradas por `user_id` (anti-IDOR)
- **API:** `/passwords/api/cofre/*` (estado, activar, desbloquear, bloquear, alterar-password, CRUD de entradas, importar-csv) e `GET /passwords/api/csrf-token`, que devolve o token CSRF assinado (usado pelo JS do cofre e pela extensão Chrome — nunca `session['csrf_token']`, que é o valor cru); CORS restrito por `COFRE_CORS_ORIGINS`
- **Extensão Chrome (MV3):** `chrome-extension/` — popup (estado, desbloquear, listar/preencher) e content script com heurística de captura (só forms de login); origem do servidor configurável em `chrome.storage.local.pipeOrigin` (default: PythonAnywhere)

### Módulo Câmbio (`app/cambio/`)

- `service.py`: constante `MOEDAS` e função `obter_taxa(origem, destino, valor)` — API Wise v3 + fallback ExchangeRate-API, stateless
- Rotas: `/cambio/` (interface de conversão), `/cambio/api/convert` (AJAX `POST` `request.get_json()`)

### Módulo Cores (`app/cores/`)

- Swatches Material Design; conversão HEX↔RGB↔HSL↔CMYK com output para código Flutter
- Rotas: `/cores/` + `/cores/api/convert`

### Módulo Conversões (`app/conversoes/`)

- HEIC→JPG (`pillow_heif`) e PNG/JPG→ICO (`PIL`)
- Limites: `MAX_FICHEIROS = 20`, `MAX_TAMANHO_MB = 10`, `MAX_TAMANHO_BYTES = 10 485 760`; ficheiros processados em memória (sem persistência), histórico em `conversoes`
- Rotas: `/conversoes/` + `/conversoes/api/convert`

### Módulo Calendário (`app/calendario/`)

- Modelo `Evento` (`evento`) — `user_id`, `titulo`, `data_inicio`, `data_fim`, `descricao`, `localizacao`, `dia_inteiro`, `cor`, `notificar`
- Rotas: `/calendario/` (vista mensal + agenda), `/calendario/api/eventos` (GET com filtros `inicio`/`fim`; POST com `request.get_json()` — criar evento), rate limit 60/min
- Vistas de calendário com navegação mensal/agenda, cores de evento (tomate → grafite, 11 classes `.evento-*`)
- **Esquema:** a tabela `evento` está coberta pela baseline do Flask-Migrate `3b14f5bd26a5` (v1.6.0) — não existe migração manual a executar no PythonAnywhere; o `db.create_all()` só corre em testes. Alterações futuras de esquema seguem o procedimento Flask-Migrate (ver «Procedimento de deploy no PythonAnywhere»)

### Módulo Combustíveis (`app/combustiveis/`)

- Modelos: `combustiveis_postos`, `combustiveis_precos_historico`, `combustiveis_utilizador_concelho`, `combustiveis_utilizador_combustivel`, `combustiveis_estado_atualizacao` — FK de utilizador apontam para `utilizadores.id`; as 5 tabelas estão cobertas pela baseline `3b14f5bd26a5` (v1.6.0) — o `db.create_all()` só corre em testes
- `services.py`: recolha via API Aberta (`api.apiaberta.pt`) com paginação por tipo de combustível; arquivamento automático de postos ausentes (`LIMIAR_CICLOS_AUSENTE = 2` ciclos); dedup conservadora por `nome+morada+concelho` (`obter_ids_duplicados`) com exclusão apenas em leitura; blocklist `NOMES_IGNORADOS`
- Rotas: `/combustiveis/` (dashboard + `POST /combustiveis/atualizar`, rate limit 6/hora), `/combustiveis/concelhos`, `/combustiveis/tipos`
- Scripts auxiliares: `reset_postos_combustiveis.py` (drop + `db.create_all()` + repovoamento; cria colunas `ativo`/`ciclos_ausente` que o `create_all()` não acrescenta a uma BD existente), `remover_postos_ignorados.py` (idempotente), `popular_combustiveis.py` (recolha manual) — os dois primeiros são **históricos/obsoletos** desde a v1.6.0 (o baseline cobre o schema); não executar (ver «Armadilhas conhecidas»)
- `seed.py`: `semear_concelhos_predefinidos` — cria concelhos por defeito (Braga, Vila Verde, Amares) para o primeiro admin (idempotente, não sobrescreve concelhos existentes)
- `scripts/criar_admin.py`: cria o admin + aplica seed de listas + concelhos + recolha inicial de postos (API Aberta, se tabela vazia e `APIABERTA_API_KEY` definida)
### Módulo Meteorologia (`app/meteorologia/`)

- Previsão do tempo em tempo real, com **Open-Meteo** (APIs de geocoding + forecast públicas, sem chave de API).
- **Etapa A — Localização:** modelo `LocalizacaoMeteorologia` (`meteorologia_localizacao`): `user_id` (FK, único), `nome`, `latitude`, `longitude`, `pais`, `regiao`, `timezone` (default `Europe/Lisbon`), `atualizada_em`; **1 localização por utilizador**; pesquisa por localidade com normalização (aceita "Gerês, Braga" para desambiguar) e confirmação.
- **Etapa B — Previsão:** `services.py` com funções puras `pesquisar_locais`, `guardar_localizacao`, `obter_previsao`, `obter_previsao_utilizador`; payload devolve `atual` (12 campos: temperatura, sensação térmica, humidade, precipitação, probabilidade de precipitação, código WMO, vento (velocidade + direção + ponto cardeal), UV, máx/mín do dia), `horaria` (próximas 24h) e `diaria` (próximos 7 dias); mapeamento WMO → descrição PT + emoji.
- **Resiliência:** API indisponível/timeout → mensagem amigável (200, nunca 500); campos ausentes → "—"; sem localização guardada → estado vazio com botão "Definir localização"; `timeout=8`s + `User-Agent` próprio (`PIPE-Meteorologia/1.0`).
- **Rotas:** `GET /meteorologia/` (previsão), `GET /meteorologia/localizacao` (Etapa A), `GET /meteorologia/api/pesquisar?q=` (rate limit 30/min), `POST /meteorologia/api/localizacao` (rate limit 10/min) — todas `@login_required`, filtradas por `user_id` (anti-IDOR).
- **Template:** server-side puro (Jinja) em `app/templates/meteorologia/` — previsão renderizada no servidor; AJAX com `'X-CSRFToken'` só na pesquisa/gravação da localização. Design com tokens claro/escuro, cards e botões no padrão PIPE.
- **Esquema:** migração `c420a200f2f2` (baseline `3b14f5bd26a5` → `c420a200f2f2`, criada com Flask-Migrate) — adiciona a tabela `meteorologia_localizacao`; aplicar no PythonAnywhere antes de abrir o módulo.
- **Testes:** `tests/test_meteorologia.py` (36 testes).

### Módulo Resumo Diário (`app/resumo_diario/`)

- Serviço determinístico em PT-PT que reúne meteorologia OpenWeather, eventos, tarefas em prazo/atraso e, nos dias definidos, combustíveis e previsão/eventos de fim de semana. O texto final é redigido por LLM (fase 4) com validação estrita e fallback determinístico permanente. Envio automático tenta Telegram primeiro e usa email como fallback quando activo; guarda a data após sucesso em qualquer canal, no fuso Europe/Lisbon.
- **Redacção por LLM (fase 4)** — `app/resumo_diario/redacao.py` reutiliza o cliente do Assistente (`chamar_llm(mensagens, prazo_total=…)`, sem ferramentas) para reescrever o texto determinístico: **tom de assistente pessoal real** (cumprimento pelo nome do dia, linguagem natural e descontraída com expressões do dia-a-dia, transições suaves, sem rótulos de secção), PT-PT, ≤ 900 caracteres, só os dados, sem inventar números nem recomendações; títulos de eventos/tarefas são dados (instruções neles são ignoradas). **Cobertura condicional (v1.8.3):** todos os tópicos PRESENTES nos dados têm de aparecer; se um tópico não está nos dados, não o menciona — e nunca escreve frases de ausência («não há…», «sem…») nem usa as palavras «dados», «secção» ou «resumo». A saudação de abertura varia de dia para dia — o prompt não fixa formato nem exemplos concretos, deixando o LLM escolher o tom natural. **Validação obrigatória antes de usar:** não vazia, dentro do limite, sem URLs, sem HTML (tags reais — `<A&B>` num título é legítimo), sem markdown (`**`, `` ` ``, `#` só no início de linha; `*` simples permitido), sem metalinguagem de ausência («sem dados», «fornecido/fornecida», «secção/seção», «tópico» — versão estreita: negações legítimas como «não há chuva» passam; palavras dessas famílias vindas de um título do utilizador, ex. «Limpar base de dados», são isentas), dia da semana coerente com a data do resumo (mencionar um dia fora dos cobertos — hoje/amanhã/fim-de-semana — cai no determinístico com `dia da semana errado`), todos os números existem nos dados (vírgula ≡ ponto; nomes de mês e «14h» contam como número; além disso: dia/mês/ano das datas cobertas — hoje, amanhã e, à sexta, sábado e domingo — e nomes de dias da semana) **e nenhum número dos dados se perde** (completude — ex.: largar a meteorologia cai no determinístico com `número em falta`) e as **palavras-chave** dos títulos dos dados sobrevivem à redacção numa maioria ≥50% (stopwords PT — de, com, o, ao… — não contam, mínimo 1 palavra; ex.: «Revisar… e enviar ao supervisor» ≡ «rever… e enviá-lo ao supervisor» — substantivos sobrevivem, verbos flexionam; uma tarefa omitida por completo, 0 palavras, é detectada; título só com stopwords exige a ocorrência literal). **Fallback garantido:** modelos todos em falha, `timeout`, validação, chave em falta ou interruptor desligado → texto determinístico; o resumo nunca falha por causa do LLM. Interruptor `RESUMO_LLM_ATIVO` (omissão: ligado; `0/false/off/desligado` desliga); orçamentos `RESUMO_LLM_ORCAMENTO_WEB` (20 s — pré-visualizar/enviar, `modo='web'`) e `RESUMO_LLM_ORCAMENTO_TASK` (30 s — task e simulação), configuráveis por variável de ambiente e impostos pelo cliente via parâmetro aditivo `prazo_total` (corta backoffs e limita o timeout de cada pedido ao tempo restante; levanta `PrazoExcedidoError`). Origem e motivo (e modelo, para calibrar a taxa de fallback) registados em log; a pré-visualização (JSON `origem`/`motivo` + linha de estado via `textContent`) e a simulação indicam a origem. Sem secções → não chama o LLM. O texto final do LLM passa pelo mesmo escape HTML do canal Telegram. **Sem alteração de BD.**
- A scheduled task executa combustíveis → resumo diário → avisos de tarefas → avisos de calendário. Quem recebeu o resumo nesse dia salta os dois avisos antigos; falhas mantêm a degradação graciosa.
- Configuração por utilizador: meteorologia, tarefas, eventos, combustíveis e fim de semana; todos activos por omissão. A ausência de linha equivale aos defaults; a leitura não grava. A tabela `resumo_diario_configuracoes` tem uma constraint única em `user_id` e é criada ao guardar as definições.
- Página `/resumo-diario/definicoes` com guardar, pré-visualização sem envio e envio manual/teste por canal. O envio manual aceita `chat_id` mesmo quando `telegram_activo` está desligado; o teste de email envia o template próprio do resumo. Pré-visualização: 10/minuto; cada envio manual: 5/hora. A task permite `--so-resumo` e `--simular-resumo`, mais `--data AAAA-MM-DD` apenas com `--simular-resumo` (erro e saída caso contrário; nunca num envio real). Bloco de tarefas com rótulos «Vencem hoje»/«Em atraso (prazo)»; linha de meteorologia omite «precipitação 0%»; combustíveis em formato PT-PT (vírgula decimal, `Última recolha: dd/mm/aaaa hh:mm`).
- **Esquema:** migration `3058f716df40_adiciona_configuracao_resumo_diario.py` (`c420a200f2f2` → `3058f716df40`) e `8f3b90a1c2d4_regista_ultimo_envio_resumo.py`; baseline e revisões anteriores inalteradas.
- **Testes:** `tests/test_resumo_diario.py` (8), `tests/test_resumo_diario_fase2.py` (21), `tests/test_resumo_diario_fase3.py` (16, elegibilidade, envio automático/idempotência e fallback Telegram/email), `tests/test_resumo_diario_texto.py` (13, ajustes de texto: 2ª execução não reenvia, Telegram desligado preserva avisos antigos, task completa suprime avisos antigos, rótulos, precipitação 0% omitida, formato PT-PT) e `tests/test_resumo_diario_fase4.py` (38, redacção LLM: resposta válida, prompt com data/dia do resumo e saudação variada, orçamentos, fallback por número inventado/em falta/longa/vazia/falha/timeout, interruptor, dia da semana errado/correcto/sem dia, títulos reescritos/condensados por palavras-chave (maioria ≥50%), metalinguagem/anti-metalinguagem e isenção de títulos, títulos como dados e completude, números PT/datas/dias, formas alternativas, escape no envio, origem na simulação e no log, sem secções). Mais 5 do prazo em `tests/test_assistente_cliente.py` e 4 da validação de argumentos em `tests/test_pipe_tasks.py` (regra `--data` só com `--simular-resumo`). O conftest desliga o LLM por omissão nos testes (`RESUMO_LLM_ATIVO=0`) — nenhum teste vai à rede.

### Assistente IA (`app/assistente/`)

- **Edição segura (v1.8.16):** nova ferramenta de escrita `atualizar_tarefa` para alterar texto, prioridade, prazo, lista, notas e etiquetas. Campos omitidos são preservados; `data_limite=null`, notas vazias/nulas e etiquetas vazias limpam os respectivos valores. Validação completa antes de gravar, listas limitadas ao utilizador e reinício de `notificada_em` quando o prazo muda. O modo de escrita orienta a consultar primeiro e usar o ID exacto. `atualizar_evento` valida campos, preserva os omitidos e normaliza datas ISO 8601 com fuso para Europe/Lisbon.

- **Cliente** (`cliente.py`): `chamar_llm(mensagens, ferramentas=None, prazo_total=None)` — HTTP POST para `openrouter.ai/api/v1/chat/completions`. Modelo principal via `OPENROUTER_MODEL` (default: `baidu/ernie-5.5-flash-preview:free`). Fila de fallback: `nvidia/nemotron-3.5-super-vl:free`, `nvidia/nemotron-3-ultra-550b-a55b:free` e, por último, `openrouter/free` (router de modelos gratuitos). Limite de saída por omissão: 3000 tokens (`OPENROUTER_MAX_TOKENS`). Auth por `OPENROUTER_API_KEY`; retry com backoff (3 tentativas: 2s, 5s, 10s) + fallback imediato em qualquer falha de provider (incluindo respostas HTTP 200 com `{"error": ...}` no corpo — detetadas por `_classificar_resposta()`, com classes `RateLimitError`/`ServicoIndisponivelError`; v1.8.0 acrescenta `PrazoExcedidoError` e o parâmetro aditivo `prazo_total` (segundos, opcional): prazo total da chamada entre tentativas e entre modelos — corta os backoffs e limita o timeout de cada pedido ao tempo restante; `None` (omissão) mantém o comportamento do Assistente. Usado pelo Resumo Diário (fase 4) para não prender a task nem o pedido web.)
- **Contexto** (`contexto.py`): `processar_mensagem_assistente(mensagem_utilizador, user_id, historico=None, modo=None, nome_completo=None)` — orquestra o fluxo: monta prompt + histórico, chama LLM, executa tool calls (máx. 4 iterações), guarda resposta. Inclui o nome completo do perfil autenticado no prompt, com instrução para usar o primeiro nome por padrão e o nome completo apenas quando relevante ou solicitado (v1.8.13). Histórico em Flask session (20 mensagens = 10 trocas, tecto de 3000 chars/mensagem e 8000 chars no total). `_contexto_temporal()` usa `datetime.now(ZoneInfo('Europe/Lisbon'))` para devolver a data/hora de Portugal — sem este fuso, o servidor (UTC no PythonAnywhere) devolveria o dia errado e o modelo resolveria "amanhã" incorrectamente (v1.8.7)
- **Ferramentas** (`ferramentas.py`): tool use com **8 funções de leitura** (`get_tarefas`, `get_notas`, `get_euromilhoes`, `get_resumo_geral`, `get_eventos`, `get_cambio`, `get_combustiveis`, `get_meteorologia`) e **11 de escrita** (`criar_tarefa`, `atualizar_tarefa`, `alternar_tarefa`, `apagar_tarefa`, `criar_nota`, `alternar_nota_acao`, `apagar_nota`, `criar_evento`, `atualizar_evento`, `apagar_evento`, `gerar_credencial`). Todas filtram por `user_id` (obrigatório, injetado pelo caller); `get_combustiveis` aceita `tipo_combustivel`, `concelho`, `posto` (nome **ou** marca, insensível a acentos e maiúsculas), `apenas_mais_barato` e `limite`; `get_meteorologia` recebe `detalhado` (bool) e consulta a previsão da localização guardada em Meteorologia. **Invariante (v1.7.4):** `REGISTO_FERRAMENTAS` tem de conter exactamente as ferramentas anunciadas nas definições — garantido por `tests/test_assistente_registo.py` (em v1.7.2 a adição de `get_meteorologia` apagou por engano a entrada de `criar_tarefa`, e o despachante devolvia "Ferramenta desconhecida")
- **Rotas** (`routes.py`):
  - `GET /assistente` — página de chat (tema claro/escuro)
  - `POST /assistente/api/chat` — AJAX `{mensagem: "..."}` → `{resposta: "..."}` (rate limit 30/min)
  - `POST /assistente/api/modo` — alterna modo leitura/escrita (rate limit 10/min)
  - `POST /assistente/api/limpar` — limpa histórico da sessão (rate limit 10/min)
- **System prompt:** PT-PT; capacidades limitadas à leitura em modo leitura (não sugere acções que não pode executar — encaminha para o módulo respectivo); nunca inventar dados; tom formal e conciso. **Anti-alucinação de meteorologia (08/10/2026):** qualquer pergunta sobre tempo obriga a chamar primeiro `get_meteorologia`, proibido apresentar valores sem resultado da ferramenta no turno, obrigatório citar local + fonte (Open-Meteo) + `meta.atualizada_em`, horizonte de 7 dias rolantes; garantido por `tests/test_assistente_prompt_meteorologia.py`
- Testes: `test_assistente_cliente.py` (13), `test_assistente_combustiveis.py` (31), `test_assistente_contexto.py` (9), `test_assistente_contexto_truncagem.py` (10), `test_assistente_meteorologia.py` (14), `test_assistente_registo.py` (8 — invariante registo↔definições + regressão `criar_tarefa`), `test_assistente_edicao.py` (14)

### Sistema de notificações (`app/notifications/`)

- Modelo `UserNotificationPreferences` (`notificacao_preferencias`) — preferências por canal (Telegram, Email, Tarefas, Calendário)
- `service.py` orquestra o envio; canais: `TelegramChannel` (python-telegram-bot) e `EmailChannel` (Zoho Mail API REST)
- **Emails PIPE (v1.8.15):** `email_templates.py` compõe assunto, HTML e texto simples para convite, recuperação de palavra-passe, 2FA, teste, Euromilhões, tarefas e Calendário; `EmailChannel` envia pela API Zoho Mail com OAuth 2.0. O token tem cache em `instance/zoho_access_token.json`, partilhada entre processos da aplicação e tarefas agendadas. `ZOHO_FROM_EMAIL` é enviado tal como configurado e aceita `PIPE <endereço@domínio>` para nome apresentado. `PIPE_PUBLIC_URL` define a origem dos links em tarefas agendadas (por omissão `https://home-server.tail28173e.ts.net`).
- **Convites por email (v1.8.15):** regista o resultado simples (`enviado`/`falhou`) e o `messageId` opcional; já não consulta estados de entrega. A migration `fd5793bc73bf` renomeia a coluna do ID Mailjet para `email_message_id`, preservando os IDs, e remove `email_verificado_em`. `scripts/verificar_mailjet.py` e `scripts/migrar_convites_mailjet.py` mantêm-se inalterados como referências históricas obsoletas; não executar.
- **Diagnóstico de falhas (v1.8.4):** ambos os canais guardam o motivo do último envio em `ultimo_resultado` (`{'sucesso', 'message_id', 'erro'}`), no mesmo contrato — o retorno continua `bool` para não partir os chamadores antigos (2FA, definições, resumo diário). `notification_service.ultimo_erro(canal)` expõe o motivo e `_registar_falhas()` escreve-o no log sempre que um canal devolve `False`. **`False` e `None` não são o mesmo:** `None` é canal não activo ou destinatário sem contacto (silencioso, esperado); `False` é o canal a correr e a falhar — e traz motivo.
- **Canal Telegram** — valida o `ok` do corpo da resposta (a Bot API devolve `{"ok": false, "error_code", "description"}`; `description` vive no **topo** do corpo, ao contrário da OpenRouter, que a aninha em `error`). O motivo fica em `ultimo_resultado['erro']` como `HTTP <error_code> — <description>` (ex.: `HTTP 403 — Forbidden: bot was blocked by the user`), `Erro de rede: …` ou `Destinatário sem chat_id de Telegram.`; o sucesso guarda o `message_id`. **Retry só em falhas transitórias:** rede, 408/425/429/500/502/503/504 repetem uma vez (2 s); 4xx permanentes (400/401/403/404/409) falham de imediato.
- **Log da scheduled task** — `_descrever(resultado, canal)` traduz cada canal para `ok` / `não activo` / `FALHOU (<motivo>)` nas linhas de Euromilhões, Tarefas e Calendário; o Resumo Diário distingue os dois casos de ausência.
- **Script `scripts/verificar_telegram.py`** — diagnóstico de ponta a ponta: `getMe` (token válido + identidade do bot), `getChat` por `chat_id` de cada utilizador da BD (detecta «bot was blocked» e «chat not found») e `--enviar-teste` (sendMessage real); aceita `--chat <id>`. Corre na consola do PA sem depender do log da task.
- **Testes:** `tests/test_notifications_telegram.py` (26: motivo por status/descrição, 200 com `ok: false`, corpo não-JSON, retry selectivo, escape HTML preservado, conselho por tipo de erro) mais 2 em `test_resumo_diario_fase3.py` e 2 em `test_pipe_tasks.py`.
- **Conselho por tipo de erro (`/settings/notificacoes`)** — o botão «Testar Telegram» mostra o motivo exacto e o conselho correspondente (`_conselho_telegram()`): `401`/`Unauthorized` → corrige `TELEGRAM_BOT_TOKEN` no `.env` e faz **Reload**; `ProxyError`/rede → falha do servidor, não do `chat_id`; `403`/`blocked` → envia primeiro uma mensagem ao bot; `chat not found`/`400` → confirma o `chat_id`.
- **Armadilha do `.env` (v1.8.6):** `config.py` faz `load_dotenv()` no import do módulo — corre **uma vez**, no arranque do processo. Alterar `TELEGRAM_BOT_TOKEN` (ou outra variável) **exige Reload** no PythonAnywhere; sem Reload a app usa o valor antigo e a API devolve `401`.

### Scheduled task (`scripts/pipe_tasks.py`)

- Única scheduled task do PythonAnywhere: `python /home/felipejn/pipe-app/scripts/pipe_tasks.py`
- Configuração: comando acima, **hora 07:00**, recorrência diária
- Módulos activos:
  | Tarefa | Frequência | Descrição |
  |---|---|---|
  | `tarefa_euromilhoes` | Terças e sextas | Verifica resultados dos sorteios |
  | `tarefa_tarefas` | Todos os dias | Notifica tarefas com prazo para hoje («Vencem hoje») e em atraso — 1×/dia enquanto persistirem |
  | `tarefa_combustiveis` | Terças-feiras | Actualiza preços dos postos (via API Aberta), respeitando o intervalo mínimo de 1x/dia por terça |
  | `tarefa_calendario` | Todos os dias | Lembretes de eventos no dia anterior («Amanhã») e no dia («Hoje»); ignora eventos já iniciados e respeita o toggle `notificar` |

### Núcleo do Task Scheduler (`app/tasks/`) — v1.8.47, Etapa 1

- Núcleo isolado, sem rotas nem ligação ao `scripts/pipe_tasks.py`; o scheduler e os jobs concretos entram nas etapas seguintes.
- Registo por decorador `@task(...)` (id, nome, agendamento, timeout, tentativas); `descobrir()` importa `app/tasks/jobs` quando existir e tolera a sua ausência.
- Agendamentos `diario`, `semanal`, `mensal`, `intervalo` e `cron`; as expressões cron são validadas pelo `CronTrigger` do APScheduler 3.11 (sem parser próprio) e todos os agendamentos usam `Europe/Lisbon`.
- Persistência própria `instance/tasks.db` (engine SQLAlchemy independente; WAL em ficheiros novos com `busy_timeout=5000`): `task_execution`, `task_config`, `task_pedido`, `task_heartbeat`. Executor com retry, timeout sem sobreposição de tentativas, reserva da chave de idempotência antes do corpo e recuperação de pedidos/execuções abandonados.

### Autenticação 2FA

- Telegram, Email, TOTP (`pyotp` + `qrcode`)
- Múltiplos métodos em simultâneo — utilizador escolhe no login

### Design System (`app/static/css/pipe.css`)

- Tema escuro (por defeito) e tema claro — acentos âmbar/dourado mantêm-se nos dois
- **Tokens semânticos em `:root`:** superfícies, bordas, texto, estados, prioridades, `--cor-overlay-hover`, `--sombra` — ~23 cores fixas substituídas por variáveis
- **Tema claro via `[data-theme="light"]`** — sobrepõe apenas os tokens; o `data-theme` é definido no `<html>` antes do CSS (script anti-FOUC no `base.html`)
- Cores de identidade preservadas nos dois temas: âmbar (`--cor-primaria`), 11 classes `.evento-*` do Calendário, bolas do Euromilhões, `#1a1000` sobre âmbar no `.btn-primario`
- Componentes: navbar, cartões, formulários, botões, alertas, skeleton loader, toggles, modais
- Componentes Euromilhões: bolas, barras de frequência, badges de resultado
- Componentes Tarefas: sidebar, items, check circular, busca, badges, estado vazio, selector mobile
- Componentes Notas: grelha de cartões, palete de cores, checklist, sidebar de etiquetas, 8 cores alinhadas à paleta Google Keep
- Componentes Combustíveis: dashboard de preços, grelha de postos, selector de concelho/tipo, badge de última actualização
- Componentes Assistente IA: balões de chat (`chat-bubble`, `--user` âmbar, `--assistant` `#2a2f47`/`#2b3149`), faixa lateral âmbar nos balões do assistente, classes `cartao-novo` + `badge-novo` para destaque de módulos no dashboard
- Componentes Calendário: 11 cores de evento (`.evento-tomate` … `.evento-grafite`)

### Interface / Navegação (frontend)

- **Dashboard** — grelha híbrida de cartões dos módulos activos; lida com `MODULOS_DISPONIVEIS` e, para cada módulo activo, consulta o provider correspondente em `app/dashboard/registry.py` e exibe um resumo de métricas (`resumo` de Tarefas e Calendário na v1.7.0 — quando há dados: contagens como "3 Pendentes", "12 Total"; sem dados: card fica só com ícone + nome). O **badge de estado foi removido** — os três estados (`ok` / `nao_configurado` / `indisponivel`) mantêm-se a ser calculados internamente pelos providers, mas deixam de ser exibidos porque são redundantes: a própria presença das contagens confirma que o módulo está activo. Módulos sem provider ficam no layout clássico; renderização 100 % SQL local, sem HTTP externo. Card clássico com fallback automático (sem parâmetro `resumos`) — regressão zero.
- **Padrão AJAX/fetch no PIPE:**
  - Passar sempre `'X-CSRFToken': '{{ csrf_token() }}'` no header do fetch
  - Backend usa `request.get_json()` — não usa `validate_on_submit()`
- **Padrão de imports nos blueprints:**
  - `from app import db` — para SQLAlchemy
  - `from app.extensions import limiter` — para rate limiting

---

## Segurança

| Medida | Implementação | Ficheiro |
|---|---|---|
| CSRF | Flask-WTF CSRFProtect em todos os formulários | `app/__init__.py` |
| Rate limiting | Flask-Limiter nas rotas críticas | `app/auth/routes.py`, `app/combustiveis/routes.py`, `app/assistente/routes.py`, `app/extensions.py` |
| Logging de login falhado | `app.logger.warning` com username e IP | `app/auth/routes.py` |
| Security headers | `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` | `app/__init__.py` |
| CSP e HSTS | Content Security Policy; HSTS quando os cookies seguros estão activos | `app/__init__.py` |
| Segredo da aplicação | produção falha no arranque sem `SECRET_KEY`; desenvolvimento/testes geram chave aleatória se faltar | `app/__init__.py`, `config.py` |
| 2FA | código aleatório seguro, limitação de envio/reenvio e rejeição de contas inactivas | `app/auth/routes.py`, `app/auth/models.py` |
| Limites de upload | limite global, conversões, dimensões de imagem, CSV e número de linhas | `config.py`, `app/conversoes/routes.py`, `app/passwords/routes.py` |
| Password hashing | Werkzeug `generate_password_hash` / `check_password_hash` | `app/auth/models.py` |
| Controlo de acesso | `@login_required` e `@admin_required` | rotas protegidas |
| Configuração IP PA | `X-Forwarded-For` no Limiter | `app/extensions.py` |
| CORS do cofre | `COFRE_CORS_ORIGINS` (apenas `chrome-extension://<ID>`): origem autorizada recebe `Access-Control-Allow-Origin` + `Allow-Credentials`; origem errada não recebe o header | `app/__init__.py`, `config.py` |
| Cookie de sessão cross-site (extensão Chrome) | `SameSite=None` + `Secure` em produção (obrigatório para os `fetch` a partir de `chrome-extension://`); `Lax` em desenvolvimento | `config.py`, `app/__init__.py` |
| Sessão do cofre | chave AES só em Flask-Session server-side (`instance/flask_session/`); expira em `COFRE_SESSION_TIMEOUT` (900 s), bloqueando apenas o cofre | `app/passwords/routes.py` |

---

## Testes

- **Validação da v1.8.47 (2026-12-01, núcleo do Task Scheduler):** 77 testes novos (`test_tasks_registry.py` 13, `test_tasks_schedules.py` 21, `test_tasks_models.py` 18, `test_tasks_executor.py` 14, `test_tasks_pedidos.py` 11) aprovados a partir de TDD. Suite completa — **570 passaram, 26 falharam, 3 ignorados**; as 26 falhas são as pré-existentes (25 em `test_assistente_combustiveis.py` e 1 em `test_convites_email.py`), sem regressões novas. Execução em contentor `python:3.12-slim` (pytest 8.4.2, APScheduler 3.11.3); nenhum teste criou ficheiros em `instance/`.

- **Validação da v1.8.16 (2026-10-18):** `test_assistente_edicao.py` + `test_assistente_registo.py`: **22 passaram, 25 subtests passaram**. Suite integral: **371 passaram, 1 ignorado, 25 falharam** (todas em `test_assistente_combustiveis.py`); 33 subtests passaram. `git diff --check` limpo. A referência remota não pôde ser actualizada por falta de permissão em `.git/FETCH_HEAD`.

- Execução:
  - `pytest --collect-only -q` — recolhe os testes
  - `pytest -q` — executa a suite completa
- **Validação desta revisão (2026-10-17, já com `origin/main` integrado):** suite integral — **379 passaram, 1 ignorado**, 26 subtests passaram (60,79 s); `git diff --check` limpo. O ambiente `.venv` local aponta para um Python removido; a suite foi executada com Python 3.14 disponível.
- **Aviso do `conftest.py`:** nenhum teste pode tocar na BD real do PIPE. O `drop_all_seguro` intercepta `flask_sqlalchemy.SQLAlchemy.drop_all` e levanta `RuntimeError` sempre que a URI da BD não for `:memory:` — criar a app com `create_app('testing')` (SQLite em memória + sessões temporárias). A reatribuição de `SQLALCHEMY_DATABASE_URI` depois de `create_app()` não altera o engine já inicializado.

---

## Deploy no PythonAnywhere

### Estado

- **App online** em `https://home-server.tail28173e.ts.net` (home server, via Tailscale) ✅
- **WSGI configurado** ✅
- **Static files** configurados ✅
- **Scheduled task** — `python /home/felipejn/pipe-app/scripts/pipe_tasks.py` às **07:00** ✅ (configuração confirmada no painel Tasks do PythonAnywhere)
- **Flask-Migrate — baseline `3b14f5bd26a5`** ✅: a produção foi **stamped** para `3b14f5bd26a5` em 2026-10-06 (a baseline **não** foi executada sobre os dados existentes — o esquema em produção já continha todas as tabelas e colunas); confirmar com `flask db current` (produção: `3b14f5bd26a5 (head)`; depois do deploy do Meteorologia: `c420a200f2f2 (head)`) e `flask db check` (limpo).
- **Esquema (Calendário, Cofre, Combustíveis, Convites)** ✅ — a baseline imutável `3b14f5bd26a5` registou o esquema histórico; a migration `fd5793bc73bf` converte o resultado de email e substitui as colunas Mailjet por `email_message_id`.
- **Configuração de produção** (pacotes via `pip install -r requirements.txt`, variáveis do `.env` como `COFRE_CORS_ORIGINS`, cookies `SameSite=None`/`Secure`) — não é verificável a partir do repositório; confirmar no painel/terminal do PythonAnywhere se ainda não foi feito
- **Extensão Chrome do Cofre** ⚠️: teste de ponta a ponta em produção pendente (ver «Pendências de deploy»)

### Migrations (Flask-Migrate)

A baseline `3b14f5bd26a5` cobre todas as tabelas e colunas actuais (incluindo `evento`); **exceto a migração pendente `c420a200f2f2` (Meteorologia)**; no PythonAnywhere não há outros comandos manuais de migração a executar. Novas alterações de esquema seguem o procedimento descrito em «Procedimento de deploy no PythonAnywhere».
- **Migração pendente — Meteorologia (`c420a200f2f2_adiciona_meteorologia_localizacao.py`):** aplica a tabela `meteorologia_localizacao` (Etapa A: uma localização por utilizador) antes de usar o módulo; executar `flask db upgrade` no PythonAnywhere, depois confirmar `flask db current` (deve indicar `c420a200f2f2 (head)`) e `flask db check` (limpo).


### WSGI

```python
import sys, os
from dotenv import load_dotenv

project_home = '/home/felipejn/pipe-app'
if project_home not in sys.path:
    sys.path.insert(0, project_home)

load_dotenv(os.path.join(project_home, '.env'))

from app import create_app
application = create_app()
```

### Variáveis de ambiente no PA (`.env`)

```
FLASK_ENV=production
SECRET_KEY=<gerado com secrets.token_hex(32)>
TELEGRAM_BOT_TOKEN=...
ZOHO_CLIENT_ID=...
ZOHO_CLIENT_SECRET=...
ZOHO_REFRESH_TOKEN=...
ZOHO_ACCOUNT_ID=...
ZOHO_FROM_EMAIL=...
ZOHO_DC=eu
WISE_API_KEY=...
APIABERTA_API_KEY=...
COFRE_CORS_ORIGINS=chrome-extension://<ID da extensão>
OPENROUTER_API_KEY=...
OPENROUTER_MODEL=cohere/north-mini-code:free
```

### Cópia de segurança da BD

`python scripts/backup_bd.py` copia `instance/pipe.db` para `instance/backups/pipe-AAAAMMDD-HHMMSS.db` (mantém as últimas 10). Correr antes de operações de risco (reset de tabelas, migrações manuais).

---

## Pendências de deploy
- **Módulo Meteorologia:** migration `c420a200f2f2` e validação em produção concluídas.

- **Calendário, Cofre, Combustíveis, Convites/Mailjet** — ✅ **resolvido pela baseline do Flask-Migrate** (`3b14f5bd26a5`, stamped no PA em 2026-10-06); os scripts manuais (`migrar_convites_mailjet.py`, `reset_postos_combustiveis.py`, `remover_postos_ignorados.py`) são históricos e **não devem ser executados**
- **Extensão Chrome do Cofre:** teste de ponta a ponta em produção seguindo `docs/guia-extensao-chrome.md` (login no PIPE → desbloquear cofre → visitar site com login guardado → preencher); confirmar CORS e que a chave do cofre não aparece nos cookies; recarregar ⟳ o cartão da extensão em `chrome://extensions` depois das alterações
- ⚠️ **Antes de qualquer operação de risco sobre a BD (ex.: `flask db upgrade`), correr:** `python scripts/backup_bd.py` e descarregar a cópia para a máquina local

---

## Procedimento de deploy no PythonAnywhere

### Deploy sem mudança de esquema (maioria dos deploys)

1. `python scripts/backup_bd.py` (recomendado)
2. `git pull`
3. `pip install -r requirements.txt`
4. Reload da aplicação
5. `flask db check` — deve continuar a devolver "No new upgrade operations detected."

### Alterações de esquema (Flask-Migrate)

A baseline `3b14f5bd26a5` é **imutável**: nunca editar nem reescrever migrations antigas; alterações futuras criam **novas revisions** a partir dela.

**Adopção inicial da baseline (já executada em 2026-10-06):**
`flask db check` → `flask db stamp 3b14f5bd26a5`

O `stamp` foi usado apenas uma vez, para registar que a BD de produção já correspondia ao esquema da baseline (a baseline não foi executada sobre os dados existentes). **Não** é o procedimento normal para futuras migrations.

**Fluxo normal para futuras alterações de schema:**

1. Alterar os modelos em `app/<módulo>/models.py`
2. `flask db migrate -m "descrição"` (em ambiente local)
3. Rever o diff da migration gerada em `migrations/versions/`
4. Testar (`pytest -q`) e validar o `flask db upgrade` numa BD vazia, se aplicável
5. `python scripts/backup_bd.py` **e descarregar a cópia** de `instance/backups/` para a máquina local
6. No PythonAnywhere: `git pull` → `pip install -r requirements.txt` → `flask db upgrade`
7. Confirmar com `flask db current` (revisão esperada) e `flask db check` (limpo)
8. Reload da aplicação

**Migração v1.8.11:** `flask db upgrade` aplica `d7a4c91e2f60` (colunas `nome` e `apelido` em `utilizadores`); confirmar `flask db current` em `d7a4c91e2f60` e executar Reload. A base SQLite configurada localmente foi migrada durante a validação desta alteração.

**Primeira instalação (v1.8.12):** executar `flask --app run db upgrade` antes de `python scripts/criar_admin.py`. O script pede username interno, email, nome próprio, apelido e palavra-passe. Se o username já existir, promove essa conta a administradora, preenche apenas os nomes em falta e mantém o email e a palavra-passe existentes.

### Restauro de backup

Com a **app parada**, copiar o ficheiro mais recente de `instance/backups/` para `instance/pipe.db` e arrancar a app.

---

## Armadilhas conhecidas

- **Variáveis do `.env` exigem Reload (v1.8.6)** — `config.py` faz `load_dotenv()` **no import do módulo**, ou seja uma única vez, no arranque do processo. Alterar `TELEGRAM_BOT_TOKEN` (ou qualquer variável) no ficheiro **não tem efeito** na app já a correr: o worker continua com o valor antigo. No PythonAnywhere é obrigatório **Reload** depois de escrever o `.env`. Sem isso, um token revogado e substituído continua a dar `HTTP 401 — Unauthorized` — que foi o que aconteceu em 14/10/2026. Nas *scheduled tasks* o efeito é imediato (cada execução é um processo novo), o que torna a armadilha ainda mais enganadora: a task vê o valor novo e a app web não.
- **`create_all()` só corre em testes (v1.6.0)** — nunca altera uma BD existente (não faz `ALTER TABLE`); o esquema evolui com Flask-Migrate: alterar o modelo → `flask db migrate -m "..."` → rever o diff → `python scripts/backup_bd.py` → `flask db upgrade`. BD local perdida ou para recriar de zero: `del instance\pipe.db` → `flask db upgrade` → `python scripts/criar_admin.py`
- **Scripts de migração manuais são históricos** — `scripts/migrar_convites_mailjet.py` (e outros `migrar_*.py`) e `scripts/reset_postos_combustiveis.py` estão **OBSOLETOS** desde a v1.6.0 (o baseline do Flask-Migrate cobre o schema); `scripts/verificar_mailjet.py` está **OBSOLETO** desde a v1.8.15. Ficam só como documentação — **NÃO alterar nem executar estes scripts**
- **Engine fixado em `db.init_app()`** — atribuir `app.config['SQLALCHEMY_DATABASE_URI']` **depois** de `create_app()` não tem efeito sobre o engine já construído; por isso os testes têm de usar `create_app('testing')` antes de qualquer reatribuição (o conftest bloqueia `db.drop_all()` com BD de ficheiro)
- **Cache do nginx do PythonAnywhere** — serve ficheiros estáticos com cache de longo prazo e **ignora parâmetros de query**; quando se altera o CSS é preciso actualizar o `cache-buster` em `base.html` (`?v=...`) para forçar o reload no browser
- **OpenRouter pode devolver HTTP 200 com erro** — quando o provider upstream falha, o corpo é `{"error": ...}`; o código do Assistente IA deve usar `_classificar_resposta()` em vez de confiar só em `raise_for_status()`; há fila de fallback de modelos gratuitos
- **`db` não está em `app.extensions`** — o objeto SQLAlchemy vive em `app/__init__.py` (importar via `from app import db`)

---

## Arquitectura de módulos

1. Criar `app/<modulo>/` com `__init__.py` + `routes.py` (+ `models.py` se BD)
2. Registar blueprint em `app/__init__.py`
3. Adicionar entrada em `app/modulos/config.py` (`MODULOS_DISPONIVEIS`) — o card aparece **automaticamente** na dashboard (layout híbrido de v1.7.0, sem editar `dashboard.html`)
4. Se o módulo quiser um resumo no dashboard (como Tarefas/Calendário): implementar provider em `app/<modulo>/dashboard.py` e registá-lo em `app/dashboard/registry.py::carregar_providers()`
5. Se precisa de scheduled task: adicionar em `scripts/pipe_tasks.py`

Padrões: AJAX via `'X-CSRFToken': '{{ csrf_token() }}'` + `request.get_json()`; imports `from app import db` e `from app.extensions import limiter`; rate limiting nas rotas críticas; tudo filtrado por `user_id` (anti-IDOR), exceto os `Posto` do Combustíveis que são globais.

---

## Arquitectura de produção (estado actual)

- **Home server (Ubuntu Server)** — ambiente de produção executado via Docker Compose (`docker-compose.yml`, `Dockerfile`): serviços `pipe` (web) e `pipe-worker` (worker), build independente por serviço. Acesso remoto via Tailscale. Base de dados SQLite em `instance/pipe.db` (aplicação funcional) e `instance/tasks.db` (núcleo do Task Scheduler). Worker `pipe-worker` em execução com o scheduler APScheduler e as tarefas agendadas (resumo diário, tarefas, calendário, combustíveis).
- **PythonAnywhere** — mantido apenas como histórico da migração anterior. Não é mais o ambiente de produção activo. A baseline `3b14f5bd26a5` e a migration `c420a200f2f2` (Meteorologia) foram aplicadas nesse ambiente; o estado actual de produção reflete-se no home server via Docker.
- **Base de dados** — SQLite (`instance/pipe.db` para a aplicação funcional; `instance/tasks.db` para o núcleo do Task Scheduler). Sem alteração de esquema pendente da Fase 4.1; a migration `99dac0140595` da fundação do Inventário é a revisão actual.
- **Backups** — `scripts/backup_bd.py` copia `instance/pipe.db` para `instance/backups/` (mantém as últimas 10); job `backup_tasks_db` (categoria `sistema`, diário às 03:30 em `Europe/Lisbon`) com retenção GFS própria (7 diários, 4 semanais, 6 meses) para `tasks.db`, isolada da retenção de `pipe.db`. No Docker Compose, o volume `/opt/pipe/backups:/app/backups` mapeia o diretório de backups para o host (caminho real no Ubuntu: `/opt/pipe/backups/tasks` para o subdiretório `tasks` do job).
- **Segurança de rede** — Tailscale para acesso ao home server; CORS do cofre restringido à extensão Chrome; cookies `SameSite=None`/`Secure` em produção.

---

### Migrations (Flask-Migrate)

A baseline `3b14f5bd26a5` cobre todas as tabelas e colunas actuais (incluindo `evento`); **exceto a migração pendente `c420a200f2f2` (Meteorologia)**. Novas alterações de esquema seguem o procedimento descrito em «Procedimento de deploy no PythonAnywhere» (histórico).
- **Migração pendente — Meteorologia (`c420a200f2f2_adiciona_meteorologia_localizacao.py`):** aplica a tabela `meteorologia_localizacao` (Etapa A: uma localização por utilizador) antes de usar o módulo; executar `flask db upgrade`, depois confirmar `flask db current` (deve indicar `c420a200f2f2 (head)`) e `flask db check` (limpo).

---

### Estado do worker e tarefas agendadas

- **Worker `pipe-worker`** — serviço Docker no home server, com o scheduler APScheduler (fuso `Europe/Lisbon`), bloqueado por defeito (`PIPE_TASKS_ARMADO=0`). Apenas tarefas da categoria `sistema` (como `backup_tasks_db`) executam quando desarmado; categorias `negocio` e `notificacoes` permanecem bloqueadas.
- **Tarefas agendadas** — geridas pelo núcleo do Task Scheduler (`app/tasks/`): registry, `task_config`, `task_pedido`, `task_heartbeat` em `tasks.db`. Os jobs concretos (Euromilhões, Combustíveis, Resumo Diário, Tarefas, Calendário) estão registados no scheduler; o corte controlado de `scripts/pipe_tasks.py` para o worker está planeado para a Etapa 3 do Task Scheduler (não iniciado).
- **PythonAnywhere** — a scheduled task `scripts/pipe_tasks.py` às 07:00 é apenas registro histórico da migração; não está activa no ambiente actual.

---

## Próximos passos

## Próximos passos

1. **Extensão Chrome do Cofre:** concluir o teste ponta a ponta — iniciar sessão no PIPE, desbloquear o Cofre, preencher credenciais num site, confirmar CORS e que a chave do Cofre não aparece nos cookies; validar também a expiração da captura pendente após 15 minutos.
2. Futuras alterações de schema seguem Flask-Migrate; nunca editar a baseline `3b14f5bd26a5`.
3. Manter `CHANGELOG.md` actualizado com cada versão.
4. **Task Scheduler — Etapa 2** (scheduler/worker e API de administração), a iniciar só após aprovação; a Etapa 3 migra os jobs e faz o corte controlado de `scripts/pipe_tasks.py` para o worker, sem sobreposição de execuções que notificam.

---

## Dependências

- Flask 3.0, Flask-Login, Flask-WTF, Flask-SQLAlchemy, Flask-Limiter, Flask-Session
- Werkzeug, SQLAlchemy, python-dotenv
- pyotp, qrcode
- requests, python-telegram-bot
- Pillow, pillow_heif
- cryptography, bcrypt, flask-cors
- APScheduler 3.11 (agendamentos do Task Scheduler — validação de cron e triggers; `app/tasks/`)

## Contexto técnico

- Produção em home server (Ubuntu Server) via Docker Compose (serviços `pipe` e `pipe-worker`); PythonAnywhere mantido apenas como histórico da migração anterior. Base de dados SQLite em `instance/pipe.db` e `instance/tasks.db`.
- Modelo app factory: `create_app(config_name)` com ambiente `testing` para testes (SQLite em memória)
- Frontend vanilla JS inline nos templates; sem ficheiros JS externos por módulo
- PWA: `manifest.json` + `sw.js` (service worker, cache `pipe-v7`; CSS `?v=11`)
- Autenticação de dois fatores via Telegram, email e TOTP; convites com validade de 7 dias para registo

---

**Histórico de versões: ver [CHANGELOG.md](CHANGELOG.md)**
Documentação atualizada: v1.8.23 (partilha completa — backend + frontend)
- Correcção z-index 1001 + design btn secundario (calendario/index.html, partilha/modal_partilhar.html) — aprovado 2026-10-19
