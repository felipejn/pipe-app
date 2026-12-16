# PIPE — Plano de Implementação: Tarefa 4.2 — Pesquisa e Listagem de Produtos

> **Para implementação:** executar apenas a Tarefa 4.2, por subtarefa e com revisão em cada gate. Usar `superpowers:executing-plans` ou `superpowers:subagent-driven-development`; não iniciar a Tarefa 4.3 sem aprovação explícita.

**Objectivo:** permitir ao utilizador autenticado consultar os seus produtos do Inventário, pesquisar por nome e filtrar por categoria e estado.

**Arquitectura:** acrescentar uma consulta de domínio `pesquisar_produtos()` em `app/inventario/services.py`, com todos os filtros aplicados na consulta SQL e isolamento por `user_id`. A rota GET `/inventario/produtos` obtém a identidade exclusivamente de `current_user.id`, valida os parâmetros, chama os serviços e renderiza cartões responsivos usando o design system actual.

**Tecnologias:** Flask, Flask-Login, SQLAlchemy, dataclasses DTO, Jinja e CSS existente em `app/static/css/pipe.css`.

**Especificação:** pedido “PIPE — Planeamento da Tarefa 4.2: Pesquisa e Listagem de Produtos”, de 2026-12-09; enquadramento geral em `docs/superpowers/plans/2026-12-08-inventario.md` e plano aprovado da Tarefa 4 em `docs/superpowers/plans/2026-12-09-inventario-tarefa4-rotas-produtos.md`.

## Restrições globais

- Esta tarefa só cobre pesquisa e listagem; não criar, editar, detalhar, arquivar ou reactivar produtos.
- Não implementar variantes, movimentos, exportação CSV, migrations ou alterações aos modelos/formulários.
- Todas as rotas mantêm `@login_required` e o guard de módulo activo existente no Blueprint.
- `current_user.id` é a única origem de `user_id`; não aceitar identidade pela query string.
- A consulta de produtos e categorias fica limitada ao utilizador no serviço.
- Não filtrar produtos em Python depois de carregar a lista completa.
- Não alterar o comportamento nem o contrato de `listar_produtos()`.
- Não introduzir dependências, CSS ou JavaScript sem bloqueio demonstrado.
- Usar `create_app('testing')`, SQLite isolada e fixtures/padrões já usados nos testes do Inventário; nunca usar a BD de produção.
- Preservar todas as alterações preexistentes; não remover nem incluir ficheiros alheios à Tarefa 4.2.

## Foco de revisão

- Categoria de outro utilizador nunca pode ser usada para filtrar nem revelar os produtos associados: serviço deve validar propriedade e rota deve traduzir `NaoEncontrado` em 404.
- Estado ou ID de categoria malformado não deve cair silenciosamente em `todos`: validar e responder 400, mantendo os restantes filtros nos controlos quando apropriado.
- `%`, `_` e `\\` no termo são caracteres literais da pesquisa e não curingas injectados pelo utilizador: testar pesquisa literal.
- Termo vazio ou composto apenas por espaços equivale a ausência de termo; não deve excluir produtos.
- `estado=activos` exige `ativo=True` e `arquivado=False`; `estado=arquivados` exige `arquivado=True`.
- Os resultados e as opções de categoria pertencem apenas a `current_user.id`, mesmo quando outro utilizador tem registos com nomes coincidentes.

---

## Estado actual confirmado no código

- A Tarefa 4.1 está presente localmente: `app/inventario/__init__.py` define o Blueprint `inventario`, prefixo `/inventario`, e o `before_request` verifica `get_modulos_ativos(current_user.id)` para todos os pedidos autenticados. As views actuais mantêm `@login_required`; sem módulo activo o guard responde 403.
- `app/inventario/routes.py` implementa categorias. `inventario.index` redirecciona actualmente para `inventario.categorias`; esta tarefa altera apenas o destino para `inventario.produtos`, preservando o endpoint `inventario.index` usado pela Loja e pelo dashboard. A gestão de categorias continua acessível pela navegação do módulo.
- `app/inventario/services.py` tem `listar_categorias(user_id)` e `listar_produtos(user_id, *, incluir_arquivados=True)`. Não existem `pesquisar_produtos()` nem `obter_produto()`; `obter_produto()` não é necessário nesta tarefa.
- `listar_produtos()` valida `user_id`, consulta por `InventarioProduto.user_id`, ordena por `nome, id`, e quando `incluir_arquivados=False` restringe a activos e não arquivados. O seu contrato e comportamento serão preservados.
- `ProdutoDTO` é dataclass imutável com `id`, `user_id`, `categoria_id`, `nome`, `descricao`, `custo_padrao`, `preco_padrao`, `ativo` e `arquivado`. Custos e preços são `Decimal | None`; a listagem 4.2 não os converte para `float`.
- `InventarioProduto` tem `nome`, `categoria_id`, `ativo` e `arquivado`; `categoria_id` é opcional e a relação persistente inclui `user_id`. `InventarioCategoria` também inclui `user_id`.
- `services._categoria(sessao, user_id, categoria_id)` consulta simultaneamente ID e proprietário e lança `NaoEncontrado` para categoria inexistente ou alheia. A nova pesquisa reutilizará este mecanismo quando o filtro de categoria estiver definido.
- `app/templates/inventario/categorias.html` usa `base.html`, `pagina-modulos`, `modulos-grid`, `cartao-modulo` e o include `_navegacao.html`. A navegação actual só apresenta Categorias.
- `pipe.css` já fornece tema por variáveis, `.cartao`, `.input`, `.btn`, `.modulos-grid`, `.cartao-modulo`, `.estado-vazio` e regras responsivas. O módulo Tarefas tem padrões estabelecidos de pesquisa GET e estado vazio. A listagem deverá reutilizar estes componentes sem criar um sistema visual paralelo.
- Os testes actuais de rotas estão em `tests/test_inventario_routes.py`; usam `create_app('testing')`, `db.create_all()`, clientes Flask e utilizadores com `UserModulo`. Os serviços são exercitados em `tests/test_inventario_services.py` com fixture `create_app('testing')` e SQLite em memória.
- O repositório está em `main`, alinhado com `origin/main` no commit `19b90c3`. Existem alterações locais e ficheiros não rastreados da Tarefa 4.1 e de trabalho anterior. Devem ser preservados; o ficheiro deste plano é o único artefacto novo desta fase de planeamento.

## Interfaces e contrato propostos

Adicionar em `app/inventario/services.py`:

```python
def pesquisar_produtos(
    user_id, *, termo=None, categoria_id=None, estado='todos'
) -> list[ProdutoDTO]:
    ...
```

Comportamento exacto:

1. Validar `user_id` pelo helper existente `_id_utilizador()`.
2. Aceitar apenas `estado` em `{'todos', 'activos', 'arquivados'}`; valor inválido lança `ValidacaoInventario`.
3. Se `categoria_id` for fornecido, validar que é inteiro positivo (rejeitar `bool`) e chamar `_categoria(sessao, user_id, categoria_id)`. Categoria inexistente ou pertencente a outro utilizador lança `NaoEncontrado`.
4. Iniciar a consulta com `InventarioProduto.user_id == user_id` em todos os casos.
5. Normalizar `termo`: exigir texto ou `None`; aplicar `strip()`; `None` ou string vazia após `strip()` não adiciona condição. O serviço não converte tipos inesperados em texto.
6. Para termo não vazio, aplicar pesquisa parcial ao campo real `InventarioProduto.nome` na base de dados. Escapar os caracteres especiais de `LIKE` para que `%`, `_` e a barra de escape no termo sejam procurados literalmente, não interpretados como padrões. A pesquisa é por substring; preservar o comportamento de sensibilidade a maiúsculas/minúsculas do mecanismo SQLite/SQLAlchemy usado pelo projecto, sem prometer correspondência Unicode que SQLite não oferece de forma uniforme.
7. `estado='todos'`: sem predicado de estado. `estado='activos'`: `ativo IS TRUE AND arquivado IS FALSE`. `estado='arquivados'`: `arquivado IS TRUE` (inclui registos cujo estado `ativo` legado eventualmente esteja inconsistente; o indicador de arquivo é a regra funcional explícita).
8. Ordenar em SQL por `InventarioProduto.nome, InventarioProduto.id` e converter os modelos resultantes para `ProdutoDTO` através de `_dto_produto()`.
9. Usar `_ler()`/sessão de leitura independente como as restantes consultas; não fazer commit, escrever ou carregar produtos para filtrar em Python.

`listar_produtos(user_id, *, incluir_arquivados=True)` permanece inalterado para consumidores actuais e futuros. A rota usa `listar_categorias(current_user.id)` para montar o filtro; essa função já aplica isolamento por proprietário e ordena por nome/ID.

### Parâmetros HTTP da rota

- `GET /inventario/produtos`, endpoint `inventario.produtos`, autenticado e sujeito ao `before_request` do Blueprint.
- `termo`: texto opcional; rota remove espaços exteriores para preservar o valor apresentado de forma normalizada. Não confiar em `user_id` nem em quaisquer parâmetros de proprietário.
- `categoria_id`: vazio significa sem filtro; caso contrário aceitar apenas uma representação decimal de inteiro positivo. Valor malformado/zero/negativo → HTTP 400. ID positivo inexistente ou alheio → serviço lança `NaoEncontrado`, rota responde 404.
- `estado`: valores permitidos `todos`, `activos`, `arquivados`; omissão usa `todos`; valor explícito inválido → HTTP 400. A rota valida para resposta previsível e o serviço mantém validação de domínio como defesa independente.
- A rota chama `pesquisar_produtos(current_user.id, termo=..., categoria_id=..., estado=...)` e `listar_categorias(current_user.id)`. Não consulta modelos nem filtra listas em Python.
- A rota fornece `produtos`, `categorias`, filtros normalizados, total (`len(produtos)`) e indicador de filtros activos ao template.
- Não há operação de escrita nesta tarefa; não se adiciona rate limit de escrita. CSRF continua globalmente activo e não é necessário token num GET.

## Organização de ficheiros

**Modificar**

- `app/inventario/services.py` — acrescentar `pesquisar_produtos()` sem alterar `listar_produtos()`.
- `app/inventario/routes.py` — mudar o redirect de `index()` para Produtos e acrescentar a view GET da listagem.
- `app/templates/inventario/_navegacao.html` — ligar Produtos e Categorias, marcando a secção actual de forma coerente com o template existente.

**Criar**

- `app/templates/inventario/produtos.html` — filtros, contagem, cartões e estados vazios.
- `tests/test_inventario_services.py` — casos unitários/de integração do novo contrato de pesquisa.
- `tests/test_inventario_routes.py` — cobertura da nova view, parâmetros, navegação e acesso.
- `RELATORIO_TAREFA4_2_INVENTARIO.md` — relatório de implementação e validação para revisão do gate.

**Não alterar** modelos, formulários, migrations, `app/__init__.py`, `app/modulos/config.py`, CSS ou JavaScript, salvo se a análise de implementação revelar um bloqueio real; nesse caso parar e reportar antes de expandir o âmbito.

## Interface proposta

- Página com título “Produtos”, navegação interna Produtos/Categorias e ligação para a gestão de categorias.
- Filtros num formulário GET: pesquisa por nome (`termo`), categoria (incluindo opção “Todas”), estado (“Todos”, “Activos”, “Arquivados”), botão “Aplicar filtros” e ligação “Limpar filtros” para `/inventario/produtos` sem query string.
- A selecção actual permanece nos controlos após submissão. Os valores são renderizados por Jinja com autoescape; não usar `safe` nem interpolar HTML com conteúdo de produto.
- Mostrar contagem como “N produtos”/“N produtos encontrados” e diferenciar: inventário vazio sem filtros; nenhum resultado para os filtros/pesquisa actuais; resultados existentes.
- Produto em cartão simples com nome e categoria (ou indicação “Sem categoria”). Não apresentar acções de detalhe, edição ou arquivo que ainda não existam. O botão “Adicionar produto” fica omitido nesta tarefa; será incluído com destino real na Tarefa 4.3.
- Mobile-first: formulário e controlos a 100% da largura em ecrãs estreitos, botões com área de toque adequada e cartões em coluna. Em ecrãs maiores, reutilizar `.modulos-grid`/`.cartao-modulo` para aproveitar largura. Não introduzir tabelas largas.
- Reutilizar `base.html`, tokens do tema e componentes já definidos em `pipe.css`. Não acrescentar CSS nem JS se a composição das classes existentes for suficiente; documentar eventual necessidade antes de alterar CSS.

## Plano de trabalho por gates

### 4.2.1 — Serviço de pesquisa e testes

**Ficheiros:** `app/inventario/services.py`, `tests/test_inventario_services.py`.

- Escrever primeiro testes contra o contrato acima.
- Cobrir sem filtros, substring, nenhum resultado, termo com espaços, curingas literais (`%`, `_`, `\\`), categoria própria, categoria inexistente, categoria alheia, os três estados, estado inválido, isolamento por utilizador e ordenação nome/ID.
- Verificar que `listar_produtos()` continua a devolver os mesmos resultados/ordenação para ambos os valores de `incluir_arquivados`.
- Implementar a consulta SQL com `user_id` obrigatório, predicados opcionais e `ORDER BY`; converter para DTO após a consulta.
- Executar `pytest -q tests/test_inventario_services.py` e registar o resultado no relatório do gate.
- Parar para revisão antes de iniciar 4.2.2.

### 4.2.2 — Rota e integração dos filtros

**Ficheiros:** `app/inventario/routes.py`, `tests/test_inventario_routes.py`.

- Acrescentar GET `/produtos`, `@login_required`, guard já fornecido pelo Blueprint e `current_user.id` em todas as chamadas de serviço.
- Validar `categoria_id` e `estado` antes da consulta; traduzir `ValidacaoInventario` para 400 e `NaoEncontrado` para 404, sem esconder erros inesperados.
- Carregar apenas categorias próprias via `listar_categorias(current_user.id)`.
- Alterar `index()` para redireccionar a `inventario.produtos`, preservando endpoint e URL base estáveis para Loja/dashboard.
- Testar anónimo → login; módulo desactivado → 403; módulo activo → listagem; parâmetros válidos/invalidos; filtros aplicados e mantidos; categoria alheia/inexistente; isolamento entre utilizadores; redirect do índice; categorias apenas próprias; permissões intactas.
- Executar `pytest -q tests/test_inventario_routes.py` e registar resultado.
- Parar para revisão antes de iniciar 4.2.3.

### 4.2.3 — Template de listagem

**Ficheiros:** `app/templates/inventario/produtos.html`, `app/templates/inventario/_navegacao.html`, `tests/test_inventario_routes.py`.

- Implementar filtros GET, estado seleccionado, limpeza de filtros, contagem, cartões de produto e mensagens para inventário vazio/pesquisa sem resultados.
- Ligar Categorias e Produtos na navegação interna; não alterar rotas de categoria.
- Não criar botão para endpoint ainda inexistente; manter ligação de Categorias funcional.
- Reutilizar cartões, inputs, botões e estados vazios existentes; confirmar visualmente em viewport pequeno e largo, sem dependências nem reformulação geral.
- Testar HTML sem resultados e com resultados, retenção dos valores de filtro, escape de nomes, links de navegação e ausência de links para rotas ainda não implementadas.
- Parar para revisão antes de iniciar 4.2.4.

### 4.2.4 — Integração e validação final

**Ficheiros:** conjunto da Tarefa 4.2 e `RELATORIO_TAREFA4_2_INVENTARIO.md`.

- Executar testes focados de serviço e rotas; depois suite integrada do Inventário (`tests/test_inventario_services.py`, `tests/test_inventario_routes.py`, `tests/test_inventario_forms.py`, `tests/test_inventario_models.py`, `tests/test_inventario_integridade.py`, `tests/test_inventario_decimal.py`).
- Executar `python3 -m py_compile` nos Python alterados e `git diff --check`.
- Rever manualmente o diff, estado do Git, isolamento, estados vazios, navegação e renderização responsiva. Não executar migrations, não aceder à BD de produção, não fazer deploy, commit ou push.
- Relatar testes, avisos e falhas preexistentes comparando com a baseline disponível; não atribuir falhas sem evidência.
- Parar após entregar o relatório para revisão. Não avançar para 4.3 automaticamente.

## Matriz de testes

| Área | Caso | Resultado esperado |
|---|---|---|
| Serviço | Sem filtros | Todos e apenas produtos do utilizador, ordenados por nome e ID |
| Serviço | Substring e termo com espaços | Correspondência parcial; espaços exteriores ignorados |
| Serviço | Sem correspondências | Lista vazia |
| Serviço | `%`, `_` e `\\` | Procurados literalmente, sem ampliar o padrão |
| Serviço | Categoria própria | Apenas produtos daquela categoria |
| Serviço | Categoria inexistente/alheia | `NaoEncontrado` |
| Serviço | `todos` | Activos e arquivados do proprietário |
| Serviço | `activos` | `ativo=True` e `arquivado=False` |
| Serviço | `arquivados` | `arquivado=True` |
| Serviço | Estado inválido | `ValidacaoInventario` |
| Serviço | User ID diferente | Nenhum produto de outro utilizador |
| Serviço | Nomes iguais | Ordem determinística por ID como segundo critério |
| Serviço | Compatibilidade `listar_produtos` | Contrato e comportamento anterior inalterados |
| Rota | Anónimo / sem módulo / módulo activo | Redirect login / 403 / 200 |
| Rota | Pesquisa, categoria e estado | Só os filtros enviados são aplicados |
| Rota | Estado ou ID malformado | 400, sem fallback silencioso |
| Rota | Categoria inexistente/alheia | 404; sem divulgação de produtos alheios |
| Rota | Categorias no select | Apenas categorias do utilizador autenticado |
| Rota/template | Valores dos controlos | Pesquisa e escolhas preservadas após GET |
| Template | Limpar filtros | URL base sem query string |
| Template | Zero produtos / zero resultados | Mensagens distintas e orientação adequada |
| Template | Conteúdo não confiável | Nome escapado pelo Jinja; nenhum uso de `safe` |
| Navegação | Endpoint índice | `inventario.index` redirecciona para Produtos |
| Interface | Ecrã pequeno e largo | Controlos fluidos, cartões sem scroll horizontal |

## Riscos, decisões e dependências

- A função de pesquisa ainda não existe e requer uma nova consulta de domínio; a sua assinatura foi alinhada com os nomes reais dos campos do modelo e não altera consumidores de `listar_produtos()`.
- A semântica Unicode de pesquisa sem distinção de maiúsculas depende do SQLite e não deve ser prometida sem suporte real do backend. O requisito mínimo desta tarefa é substring com curingas escapados; os testes devem fixar a semântica efectivamente implementada.
- A rota deve distinguir parâmetro malformado (400) de recurso ausente/alheio (404), enquanto o serviço continua dono da validação de domínio e propriedade.
- A listagem não introduz paginação, pois não foi pedida nem existe actualmente um padrão de paginação no Inventário. Se volume de dados tornar a consulta inadequada, discutir paginação antes de ampliar o escopo.
- A Tarefa 4.3 poderá reutilizar o endpoint estável `inventario.index` e os DTOs; esta tarefa não deve antecipar criação, detalhe ou acções de produto.
- Não há decisão pendente que bloqueie a implementação. A semântica de pesquisa insensível a maiúsculas para caracteres Unicode deve permanecer limitada ao comportamento garantido pelo backend e ser registada se houver divergência observada.

## Dependências entre tarefas

- 4.2.1 precede a rota, para que esta consuma uma interface de pesquisa pronta e testada.
- 4.2.2 depende do contrato do serviço e precede o template final.
- 4.2.3 depende dos nomes de filtros e contexto definidos pela rota.
- 4.2.4 integra apenas esta tarefa; não inclui criação, edição, detalhe ou arquivo da Tarefa 4.3/4.4.
