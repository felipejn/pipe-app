# Plano — Etapa 6: Gestão de Movimentos de Stock (Inventário)

**Estado:** planeamento (não implementado).
**Pré-requisito:** nenhum para iniciar a implementação. A migration `99dac0140595` (fundação do Inventário) já cobre o esquema de `inventario_movimento` e não precisa estar aplicada em produção para desenvolver nem testar: os testes usam base de dados isolada (`create_app('testing')`). A aplicação da migration em produção fica para o procedimento de deploy documentado em `Estado_Atual.md`.
**Restrição desta fase:** apenas analisar e apresentar o plano. Não alterar ficheiros de código. Não criar migrações. Não fazer commit, push nem deploy.

---

## 1. Objetivo

Disponibilizar na interface do Inventário a gestão de movimentos de stock por variante, cobrindo a hipótese inicial da Etapa 6:

- Registo de entradas, saídas e ajustes de stock através de **uma única rota GET/POST**, usando `MovimentoForm.tipo` para encaminhar para `registar_entrada`, `registar_saida` ou `registar_ajuste`.
- Histórico de movimentos por variante, com paginação e filtros.
- Consulta de movimentos e respetivos detalhes.

Com ênfase na **consistência do stock**, **concorrência**, **histórico imutável** e **isolamento por utilizador**, mantendo a arquitetura existente (regras de negócio nos serviços, não nas rotas; mobile-first; isolamento por `user_id`; `BEGIN IMMEDIATE` nas escritas).

---

## 2. Análise do estado atual

### 2.1 Funcionalidades já implementadas

Concluídas até à Etapa 5 (variantes e SKUs), aprovadas:

- Modelos: `InventarioCategoria`, `InventarioProduto`, `InventarioVariante`, `InventarioMovimento`, `InventarioSkuSequencia` (ficheiro `app/inventario/models.py`, migration `99dac0140595`).
- Serviços de domínio: categorias, produtos, variantes, SKU automático, criação em lote atómica, arquivo/reativação.
- Serviços de stock e movimentos **já implementados** em `app/inventario/services.py`:
  - `registar_entrada(user_id, variante_id, quantidade, *, motivo, nota, data_movimento)`
  - `registar_saida(user_id, variante_id, quantidade, *, motivo, nota, data_movimento)`
  - `registar_ajuste(user_id, variante_id, quantidade, *, sentido, motivo, nota, data_movimento)`
  - `obter_stock_variante(user_id, variante_id)` e `obter_stocks_variantes(user_id, variante_ids)` (consulta em lote, sem N+1)
  - `obter_stock_produto` / `obter_stocks_produtos`
  - `obter_estado_stock(user_id, variante_id)` (`esgotado` / `stock_baixo` / `normal`)
  - `listar_stock_baixo(user_id)` e `listar_esgotadas(user_id)`
  - `custo_efectivo` / `preco_efectivo` (com origem `variante` / `produto` / `None`)
  - `MovimentoDTO` (id, user_id, variante_id, tipo, sentido, quantidade, motivo, nota, data_movimento, data_criacao)
  - `editar_movimento` / `eliminar_movimento` lançam `MovimentoImutavel` (histórico imutável; correção = movimento compensatório)
  - Validação de stock insuficiente (`StockInsuficiente`), tipo/sentido coerentes, motivo válido, quantidade positiva.
- Formulário: `MovimentoForm` em `app/inventario/forms.py` (tipo, sentido condicional, quantidade 3 casas, motivo, nota, data_movimento opcional). Em `validate_sentido`, tipo `entrada`/`saida` normaliza o sentido para `None`; tipo `ajuste` exige `aumentar` ou `diminuir`.
- Rotas e templates de categorias, produtos, variantes (listagem, criação/edição, lote, arquivo/reativação).
- Testes: suite do Inventário com 289 passed, sem regressões.

### 2.2 Funcionalidades ainda em falta (âmbito da Etapa 6)

A camada de **serviços de escrita e leitura de stock** existe. O que falta é a **camada web e o serviço de leitura listada**:

1. **Serviço de listagem de movimentos por variante** — não existe `listar_movimentos(user_id, variante_id, ...)` nem paginação/filtros de histórico.
2. **Rota única de registo de movimento** — não existe endpoint GET/POST que use `MovimentoForm.tipo` para despachar para `registar_entrada`, `registar_saida` ou `registar_ajuste`.
3. **Template de registo de movimento** — não existe formulário UI ligado a `MovimentoForm`.
4. **Rota e template de histórico de movimentos** — não existe listagem paginada de movimentos de uma variante com detalhes (tipo, quantidade, motivo, nota, data) nem apresentação do stock atual da variante.
5. **Integração UI** — não existem botões/links de "Registar movimento" nem "Ver histórico", com a distinção: variantes arquivadas permitem consultar histórico, mas não registar movimentos.
6. **Testes de rotas e apresentação** dos movimentos — não existem testes de endpoints web, paginação, datas, variantes arquivadas, tipo inválido nem submissões inválidas sem criação de movimentos.

Não é necessário criar migração nem novo modelo: `InventarioMovimento` já existe na migration da fundação.

### 2.3 Serviços e modelos a reutilizar (não reimplementar)

| Serviço / modelo | Assinatura / uso | Reutilização na Etapa 6 |
|---|---|---|
| `services.registar_entrada` | `(user_id, variante_id, quantidade, *, motivo, nota, data_movimento)` → `MovimentoDTO` | Registo de entradas na rota única |
| `services.registar_saida` | `(user_id, variante_id, quantidade, *, motivo, nota, data_movimento)` → `MovimentoDTO` | Registo de saídas na rota única |
| `services.registar_ajuste` | `(user_id, variante_id, quantidade, *, sentido, motivo, nota, data_movimento)` → `MovimentoDTO` | Registo de ajustes na rota única |
| `services.obter_stocks_variantes` | `(user_id, variante_ids)` → `dict[int, Decimal]` | Stock atual no histórico/detalhe |
| `services.obter_stock_variante` | `(user_id, variante_id)` → `Decimal` | Stock unitário, apresentado no histórico |
| `services.obter_estado_stock` | `(user_id, variante_id)` → `'esgotado'/'stock_baixo'/'normal'` | Estado de stock na UI |
| `services.custo_efectivo` / `services.preco_efectivo` | `(user_id, variante_id)` → `ValorEfectivo` | Detalhe da variante |
| `services.listar_variantes` | `(user_id, produto_id=None, *, incluir_arquivadas=True)` → `list[VarianteDTO]` | Isolamento e existência da variante (inclui arquivadas) |
| `services.obter_produto` | `(user_id, produto_id)` → `ProdutoDTO` | Detalhe do produto |
| `services.NaoEncontrado`, `ValidacaoInventario`, `StockInsuficiente`, `ConflitoConcorrencia`, `IntegridadeInventario`, `MovimentoImutavel` | Exceções de domínio | Tratamento de erros nas rotas |
| `InventarioMovimento`, `InventarioVariante`, `InventarioProduto` | Modelos SQLAlchemy | Leitura de histórico via serviço novo |
| `MovimentoForm` | WTForms (tipo, sentido, quantidade, motivo, nota, data_movimento) | Formulário de registo na UI |
| `services._escrever` / `services._ler` | Sessões independentes, `BEGIN IMMEDIATE`, rollback | Padrão de transação do novo serviço de listagem |

### 2.4 Regras de negócio e limitações existentes

- **Imutabilidade de movimentos:** `editar_movimento` / `eliminar_movimento` lançam `MovimentoImutavel`. Correção só por movimento compensatório (ex.: ajuste em sentido inverso). Não existe serviço de eliminação/correção de movimentos nesta etapa.
- **Stock nunca negativo:** saídas e ajustes `diminuir` são rejeitados com `StockInsuficiente` se a quantidade exceder o stock atual, dentro de transação `BEGIN IMMEDIATE`.
- **Concorrência:** escritas usam sessão independente, `BEGIN IMMEDIATE`, um único commit; timeout SQLite de 5 s na engine principal; `ConflitoConcorrencia` em bloqueio prolongado.
- **Isolamento por utilizador:** todas as queries filtram por `user_id`; variantes/movimentos alheios → `NaoEncontrado` → 404.
- **Produto ativo obrigatório:** `_registar_movimento` valida que o produto e a variante estão activos (`_validar_produto_activo`); variante arquivada não aceita movimentos.
- **Tipo/sentido coerentes:** `entrada`/`saida` não levam sentido; `ajuste` exige `aumentar` ou `diminuir` (validação já no serviço e no `MovimentoForm.validate_sentido`).
- **Motivo restrito:** `compra`, `venda`, `producao`, `perda`, `contagem`, `outro`.
- **Quantidade:** sempre positiva, 3 casas decimais máximas.
- **Data do movimento:** opcional; default UTC aplicado pelo serviço quando vazia (`DateTimeLocalField` no formulário).
- **SKU e variante:** o movimento está ligado a uma variante (`variante_id`), não ao produto diretamente.
- **Rate limit:** 10/min em POST das rotas existentes (padrão a seguir na nova rota de escrita).
- **Nenhum índice adicional nem nova coluna necessária:** `inventario_movimento` já tem `data_movimento` indexado e `variante_id`.
- **Sem suporte a stock histórico:** o modelo `InventarioMovimento` não guarda o stock resultante após cada movimento; não se deve calcular nem apresentar "stock após cada movimento" sem esse suporte.

### 2.5 Dependências entre funcionalidades

- O registo de movimento depende da variante existir, ser do utilizador, e o produto/variante estarem activos (serviço já valida).
- O histórico de movimentos depende da listagem de variantes já existente (Etapa 5) para chegar à variante, incluindo variantes arquivadas.
- O stock apresentado no histórico reutiliza `obter_stocks_variantes` / `obter_stock_variante` (já existentes).
- Não há dependência de novas migrações nem de novos modelos.

---

## 3. Estrutura da Etapa 6 (tarefas numeradas)

Cada tarefa é pequena, testável e independe de implementação anterior da mesma etapa (salvo as dependências indicadas). Não há alteração de esquema nem migração.

### Tarefa 6.1 — Serviço de listagem de movimentos por variante

**Objetivo:** disponibilizar leitura paginada e filtrada do histórico de movimentos de uma variante, com isolamento por utilizador e stock atual claramente identificado.

**Ficheiros previstos para alteração:**
- `app/inventario/services.py`: adicionar `listar_movimentos(user_id, variante_id, *, tipo=None, motivo=None, data_de=None, data_ate=None, pagina=1, por_pagina=25)`.

**Serviços e modelos a reutilizar:** `InventarioMovimento`, `InventarioVariante`, `_variante` (isolamento), `_ler`, `MovimentoDTO`, `obter_stock_variante`.

**Regras de negócio — paginação e filtros:**
- Validar utilizador (`_id_utilizador`).
- Validar existência e propriedade da variante (`NaoEncontrado` se inexistente/alheia). Variantes arquivadas **podem** consultar histórico.
- `pagina`: mínimo 1. Valor inválido (não inteiro ou < 1) → erro de validação (400 na rota).
- `por_pagina`: padrão 25; máximo 100. Valor > 100 é limitado a 100 (ou rejeitado; adotar limitação silenciosa ao máximo para evitar erros de utilizador). Valor não inteiro ou <= 0 → erro de validação (400).
- Filtro `tipo`: deve ser um de `entrada`, `saida`, `ajuste`; caso contrário → erro de validação (400).
- Filtro `motivo`: deve ser um de `_MOTIVOS` (`compra`, `venda`, `producao`, `perda`, `contagem`, `outro`); caso contrário → erro de validação (400).
- Filtros de data `data_de` / `data_ate`: devem ser datas/horários válidos. Se ambos presentes, `data_de` deve ser <= `data_ate`; caso contrário → erro de validação (400). Limites inclusivos: movimentos com `data_movimento >= data_de` e `data_movimento <= data_ate`.
- Ordenação determinística: `data_movimento DESC, id DESC`.
- Devolver estrutura com itens (`MovimentoDTO`), total, pagina, por_pagina, total_paginas.
- O stock atual da variante é obtido à parte (`obter_stock_variante`) e apresentado claramente identificado como "stock atual". Não se calcula nem apresenta stock após cada movimento (o modelo não o suporta).
- Não permitir edição nem eliminação via este serviço (imutabilidade já garantida pelos serviços existentes).

**Testes necessários:**
- `tests/test_inventario_movimentos_services.py` (novo): listagem por variante, filtro tipo, filtro motivo, filtro intervalo de datas, paginação (página 1, última, fora de intervalo), `por_pagina` limitado ao máximo, ordem desc, limites de data inclusivos, variante inexistente → `NaoEncontrado`, variante alheia → `NaoEncontrado`, variante arquivada → lista OK, sem movimentos → lista vazia.

**Critérios de aceitação:**
- Devolve apenas movimentos da variante do utilizador autenticado.
- Filtros aplicados na BD (sem carregar tudo em memória).
- Paginação correta, página mínima 1, limite máximo por página respetado, ordem determinística.
- Filtros inválidos (tipo, motivo, datas) rejeitados com erro de validação.
- Stock atual apresentado como tal, sem inventar stock histórico por movimento.

**Riscos e dependências:** depende da existência da variante (Etapa 5). Sem risco de esquema.

---

### Tarefa 6.2 — Rota única GET/POST de registo de movimento

**Objetivo:** expor um único endpoint web para apresentar o formulário (GET) e registar entrada, saída ou ajuste de stock de uma variante (POST), usando `MovimentoForm.tipo` para encaminhar para o serviço correto. Elimina a ambiguidade de ter três rotas POST separadas.

**Ficheiros previstos para alteração:**
- `app/inventario/routes.py`: adicionar rota `GET/POST /variantes/<int:variante_id>/movimentos` (endpoint `movimento_regista`).
- `app/templates/inventario/movimento_form.html` (novo): formulário mobile-first com `MovimentoForm`, apresentado no GET e usado no POST da rota única.

**Serviços e modelos a reutilizar:** `services.registar_entrada`, `services.registar_saida`, `services.registar_ajuste`, `services.listar_variantes` (isolamento/404), `services.obter_produto`, exceções `NaoEncontrado`, `ValidacaoInventario`, `StockInsuficiente`, `ConflitoConcorrencia`, `IntegridadeInventario`.

**Regras de negócio:**
- Todas as rotas `@login_required`, proteção por módulo ativo (já no `before_request` do blueprint), rate limit 10/min em POST.
- O GET apresenta o formulário de registo preenchido com `MovimentoForm`; o POST valida e despacha por `tipo`. O formulário fica funcional nesta tarefa.
- Variante alheia/inexistente → 404.
- **Variante arquivada ou produto inactivo:** GET não apresenta formulário de registo (mensagem informativa ou redireção com aviso); POST rejeitado pelo serviço (`_validar_produto_activo` e verificação de variante activa) → flash de erro. Histórico permanece consultável (Tarefa 6.3).
- `entrada`/`saida`: ignorar sentido enviado; normalizar para `None` (o `MovimentoForm.validate_sentido` já o faz).
- `ajuste`: exigir sentido `aumentar`/`diminuir`.
- Quantidade positiva, até 3 casas; motivo obrigatório na lista válida.
- Saída / ajuste diminuir: `StockInsuficiente` → flash de erro amigável.
- Sucesso: flash e redireção para o histórico de movimentos da variante (ou listagem de variantes do produto).
- Erros de domínio: flash `erro` sem expor detalhes internos; `ConflitoConcorrencia` → flash ocupado; `IntegridadeInventario` → log + flash genérico.
- Submissões inválidas (quantidade <= 0, motivo inválido, falta sentido em ajuste, tipo inválido) **não criam movimento** (verificar `InventarioMovimento.count() == 0` nos testes).

**Testes necessários:**
- `tests/test_inventario_movimentos_routes.py` (novo): GET formulário para variante activa, GET sem formulário para variante arquivada, POST entrada/saída/ajuste sucesso, redução de stock, saída maior que stock → `StockInsuficiente` + flash, ajuste sem sentido → erro, tipo inválido → não cria movimento, submissão inválida (quantidade <= 0, motivo inválido) → não cria movimento, variante alheia → 404, produto inactivo → erro, variante arquivada POST → não cria movimento, CSRF obrigatório, rate limit.

**Critérios de aceitação:**
- Registo atómico: ou o movimento é criado e o stock atualiza, ou nada fica gravado (rollback em erro).
- Stock nunca fica negativo após saída/ajuste diminuir.
- Uma única rota lida com entrada, saída e ajuste, despachando por `MovimentoForm.tipo`.
- Redireção correta após sucesso com flash.
- 404 para variantes alheias/inexistentes.
- Nenhum movimento criado em submissão inválida.

**Riscos e dependências:** depende dos serviços de registo (já existentes). Concorrência já mitigada por `BEGIN IMMEDIATE` nos serviços.

---

### Tarefa 6.3 — Rota e template de histórico de movimentos por variante

**Objetivo:** listar o histórico de movimentos de uma variante com paginação, filtros e detalhes, reutilizando o serviço da Tarefa 6.1, apresentando o stock atual claramente identificado.

**Ficheiros previstos para alteração:**
- `app/inventario/routes.py`: adicionar rota `GET /variantes/<int:variante_id>/movimentos/historico` (endpoint `movimentos_historico`) com query params `tipo`, `motivo`, `data_de`, `data_ate`, `pagina`, `por_pagina`.
- `app/templates/inventario/movimentos.html` (novo): tabela de histórico com tipo, quantidade, motivo, nota, data movimento, data criação, e stock atual da variante (identificado como tal, sem stock por movimento).
- `app/templates/inventario/variantes.html`: adicionar link "Ver histórico" por variante (incluindo arquivadas).

**Serviços e modelos a reutilizar:** `services.listar_movimentos` (Tarefa 6.1), `services.obter_stock_variante` (stock atual da variante), `services.obter_estado_stock`.

**Regras de negócio:**
- Isolamento por utilizador: variante alheia → 404. Variantes arquivadas podem consultar histórico.
- Filtros validados (tipo/motivo na lista, datas em ordem correta, limites inclusivos).
- Paginação determinística.
- Sem N+1: ler movimentos de uma variante de uma vez (uma consulta).

**Testes necessários:**
- `tests/test_inventario_movimentos_routes.py`: renderização do histórico, filtros tipo/motivo/data, paginação, variante alheia → 404, variante arquivada → histórico OK, variante sem movimentos → estado vazio, stock atual apresentado no template.

**Critérios de aceitação:**
- Mostra todos os movimentos da variante do utilizador, ordenados por data desc.
- Filtros refletidos na URL e no resultado.
- Paginação funcional com links de página.
- Stock atual da variante apresentado claramente identificado (sem stock histórico por movimento).
- Link de histórico disponível para variantes activas e arquivadas do utilizador.

**Riscos e dependências:** depende da Tarefa 6.1.

---

### Tarefa 6.4 — Integração UI: botão de registo de movimento na listagem de variantes

**Objetivo:** expor a ação de registo de movimento na listagem de variantes, adicionando o botão "Registar movimento". O link "Ver histórico" fica definido na Tarefa 6.3 e não é repetido aqui.

**Ficheiros previstos para alteração:**
- `app/templates/inventario/variantes.html`: adicionar coluna/ação "Movimentos" com botão "Registar movimento" (apenas variantes activas de produtos activos). O link "Ver histórico" é criado na Tarefa 6.3 e não é repetido aqui.
- `app/static/css/pipe.css`: eventuais classes pequenas de ajuda (sem quebrar o design system).

**Serviços e modelos a reutilizar:** nenhum serviço novo (apenas enriquecimento do template com dados já obtidos).

**Regras de negócio:**
- Botão de registo só para variantes activas e não arquivadas de produtos activos.
- Nenhuma ligação a rotas inexistentes (o link de histórico pertence à Tarefa 6.3).

**Testes necessários:** testes de apresentação verificando presença do botão no HTML renderizado (variante activa vs arquivada).

**Critérios de aceitação:**
- Botão de registo de movimento aparece só em variantes activas de produtos activos.
- O link "Ver histórico" não é duplicado nesta tarefa (pertence à Tarefa 6.3).
- Nenhuma ligação a rotas inexistentes.

**Riscos e dependências:** depende da Tarefa 6.2 (rota e formulário de registo).

---

### Tarefa 6.5 — Testes, validação e relatório da Etapa 6

**Objetivo:** validar a implementação completa da Etapa 6 e detetar regressões.

**Ficheiros previstos para alteração:**
- `tests/test_inventario_movimentos_services.py` (novo, da Tarefa 6.1).
- `tests/test_inventario_movimentos_routes.py` (novo, das Tarefas 6.2–6.4).

**Testes necessários:**
- Serviços: listagem, filtros, paginação (página mínima 1, limite máximo), datas (limites inclusivos, `data_de` > `data_ate` rejeitado), tipo inválido, motivo inválido, isolamento, 404, variantes arquivadas.
- Rotas: registo entrada/saída/ajuste via rota única, stock insuficiente, ajuste sem sentido, tipo inválido não cria movimento, submissões inválidas não criam movimento (`InventarioMovimento.count() == 0`), CSRF, rate limit, 404 alheio, histórico renderizado, filtros e paginação, variantes arquivadas (histórico OK, registo rejeitado).
- Apresentação: botões de movimento conforme estado da variante, rótulos de estado de stock, stock atual no histórico.
- Suite completa do Inventário para regressão.

**Critérios de aceitação:**
- Novos testes passam.
- `tests/test_inventario_variantes.py` + `test_inventario_variantes_form.py` + `test_inventario_routes.py` + `test_inventario_services.py` continuam a passar (sem regressões).
- `python3 -m py_compile` e `git diff --check` limpos.

**Riscos e dependências:** depende de todas as tarefas anteriores da etapa.

---

## 4. Regras de negócio globais da Etapa 6

1. **Regras de negócio ficam nos serviços; as rotas apenas orquestram.** Nenhuma regra de stock, tipo/sentido, motivo ou imutabilidade duplicada nas rotas.
2. **Uma única rota de registo:** `GET/POST /variantes/<int:variante_id>/movimentos`, despachando por `MovimentoForm.tipo` para `registar_entrada`, `registar_saida` ou `registar_ajuste`.
3. **Histórico imutável:** movimentos não são editáveis nem elimináveis via UI. Correção apenas por movimento compensatório (serviços existentes já bloqueiam edição/eliminação).
4. **Stock nunca negativo:** saída e ajuste `diminuir` validados dentro de transação `BEGIN IMMEDIATE`; `StockInsuficiente` → flash de erro.
5. **Concorrência:** escritas usam sessão independente, `BEGIN IMMEDIATE`, um commit, timeout 5 s; `ConflitoConcorrencia` tratado nas rotas.
6. **Isolamento por utilizador:** todas as operações filtram por `user_id`; alheios → 404.
7. **Produto/variante activos para registo:** movimentos apenas em variantes activas de produtos activos. Variantes arquivadas permitem consultar histórico, mas não registar movimentos.
8. **Sem alteração de esquema:** `InventarioMovimento` já existe na migration `99dac0140595`.
9. **Sem stock histórico por movimento:** o modelo não guarda stock resultante após cada movimento; não se apresenta nem calcula esse valor.

---

## 5. Critérios de aceitação globais da Etapa 6

- É possível registar entrada, saída e ajuste de stock para uma variante através de uma única rota, com flash de sucesso e redireção.
- O stock nunca fica negativo; saída/ajuste a mais que o stock disponível gera erro amigável.
- O histórico de movimentos de uma variante é consultável (incluindo variantes arquivadas), com paginação e filtros (tipo, motivo, datas), e apresenta o stock atual claramente identificado.
- Movimentos são imutáveis (não há UI para editar/eliminar).
- Todas as rotas exigem login, módulo ativo, CSRF e isolamento por utilizador (404 para alheios).
- Rate limit 10/min em POST de escritas.
- Página mínima 1, limite máximo de resultados por página respeitado, filtros inválidos rejeitados, intervalo de datas com limites inclusivos e ordenação determinística.
- Submissões inválidas (tipo inválido, quantidade <= 0, motivo inválido, falta sentido em ajuste) não criam movimento.
- Apresentação mobile-first, coerente com `pipe.css` e os templates existentes.
- Novos testes passam; suite do Inventário sem regressões (289 passed + novos).
- `python3 -m py_compile` e `git diff --check` limpos.

---

## 6. Riscos e dependências

| Risco | Probabilidade | Impacto | Mitigação |
|---|---|---|---|
| Esquecer duplicar regra de negócio nas rotas (ex.: validação de stock) | Baixa | Médio | Regras ficam nos serviços; rotas só tratam flash/redirect. |
| Concorrência em saídas simultâneas | Baixa | Alto | Já mitigado por `BEGIN IMMEDIATE` nos serviços existentes; testes de corrida existentes cobrem. |
| N+1 ao enriquecer histórico com stock | Baixa | Baixo | Histórico lê movimentos de uma variante de uma vez; stock atual da variante consulta unitária. |
| Template sem botões para rotas ainda não implementadas | Baixa | Baixo | Critério de aceitação: nenhuma ligação a rotas inexistentes. |
| Dependência entre tarefas (6.1 → 6.3; 6.2 → 6.4; 6.3 → 6.5; 6.4 → 6.5) | Média | Médio | Executar tarefas por ordem; cada uma com testes próprios antes de seguir. |

Dependências: a Etapa 6 depende da Etapa 5 (variantes, listagem, isolamento) e dos serviços de movimento já existentes na fundação (Tarefa 2 da fundação). Não depende de nova migração.

---

## 7. Validação prevista (após aprovação da implementação)

1. `python3 -m pytest tests/test_inventario_movimentos_services.py -q`
2. `python3 -m pytest tests/test_inventario_movimentos_routes.py -q`
3. `python3 -m pytest tests/ -q` (suite completa para detetar regressões; falhas conhecidas pré-existentes de `test_assistente_combustiveis.py` são esperadas)
4. `python3 -m py_compile app/inventario/routes.py app/inventario/services.py` e `git diff --check`
5. Revisão dos templates renderizados (navegação, flash, CSRF, ausência de ligações a rotas inexistentes, botões condicionais por estado da variante, stock atual no histórico).

---

## 8. Notas

- Não há nova migração: `inventario_movimento` já existe na migration `99dac0140595` da fundação do Inventário, ainda por aplicar em produção (conforme `Estado_Atual.md`).
- A opção de uma única rota GET/POST (`movimento_regista`) substitui a hipótese inicial de três rotas POST separadas; o despacho faz-se por `MovimentoForm.tipo`.
- Não implementar código nesta fase. Apresentar o plano para revisão e aguardar aprovação antes de iniciar qualquer implementação.

---
*Fim do plano — PIPE Inventário Etapa 6 (revisto)*