# PIPE — Plano de Implementação: Rotas e Interfaces de Categorias e Produtos

> **Para agentes de implementação:** usar `superpowers:executing-plans` ou `superpowers:subagent-driven-development`. Cada subtarefa termina com testes, relatório e revisão explícita antes de começar a seguinte.

**Objetivo:** disponibilizar gestão autenticada de categorias e produtos do Inventário através de rotas Flask e páginas integradas no PIPE.

**Arquitectura:** um Blueprint `inventario` organiza endpoints de categorias e produtos. As rotas validam formulários, obtêm a identidade de `current_user`, chamam serviços e traduzem resultados/excepções para respostas e mensagens; não consultam nem alteram modelos directamente. Para pesquisa e detalhe, acrescentam-se consultas públicas ao serviço, pois a interface actual não oferece essas operações de forma eficiente.

**Tecnologias:** Flask, Flask-Login, Flask-WTF/WTForms, Flask-Limiter, SQLAlchemy através de `app.inventario.services`, Jinja e o CSS existente em `app/static/css/pipe.css`.

**Especificação:** pedido “PIPE — Tarefa 4: Planeamento das rotas e interfaces de Categorias e Produtos”, de 2026-12-09; enquadramento geral em `docs/superpowers/plans/2026-12-08-inventario.md`.

## Restrições globais

- Todas as rotas exigem autenticação e módulo Inventário activo; usam exclusivamente `current_user.id` como `user_id`.
- Nunca aceitar `user_id` do URL, formulário ou query string.
- Não aceder aos modelos directamente nas rotas; escritas passam pelos serviços.
- Reutilizar `CategoriaForm` e `ProdutoForm`; manter `Decimal` e não converter moeda para `float`.
- Activar CSRF global já existente; todos os formulários POST incluem token.
- Limitar por rate limit as operações de escrita, seguindo `Flask-Limiter` e a chave por endereço IP já configurada.
- Não implementar variantes, movimentos, exportação CSV ou eliminação de produtos.
- Não executar migrations, nem usar a base de dados de produção.
- Preservar alterações preexistentes e não as incluir em commits sem autorização.

## Foco de revisão

- Um ID de produto/categoria de outro utilizador nunca revela dados: testar detalhe, edição e mutações com resposta 404.
- Utilizador autenticado sem módulo activo recebe 403 em qualquer rota directa, GET ou POST; anónimo continua a ser redireccionado para login.
- Um formulário adulterado não pode associar categoria alheia nem injectar `user_id`: testar criação/edição cross-user.
- Um filtro inválido não deve ser interpretado como “todos”: testar `categoria_id` e `estado` inválidos com resposta 400.
- Campos opcionais não enviados durante uma edição têm de permanecer intactos; campos enviados vazios podem ser limpos explicitamente: testar ambos.
- A reactivação de produto não reabre variantes arquivadas pelo serviço: testar e apresentar essa consequência na confirmação/mensagem.

---

## Arquitectura actual confirmada

- `create_app()` em `app/__init__.py` inicializa `db`, importa os modelos de Inventário, inicializa Flask-Login e CSRF, regista os blueprints e só depois chama `limiter.init_app(app)`. O Blueprint de Inventário ainda não é registado. `db.create_all()` só corre em `testing`.
- `app/inventario/__init__.py` contém apenas o docstring do pacote. Não há rotas nem templates do Inventário.
- `app/modulos/config.py` alimenta a Loja de Módulos e o dashboard. Inventário ainda não consta de `MODULOS_DISPONIVEIS`. A loja cria/activa ou desactiva `UserModulo`; `get_modulos_ativos(user_id)` devolve os slugs com `ativo=True`. Esse helper só é usado para Loja/dashboard e não protege URLs. Os módulos inspeccionados usam `@login_required`; não foi encontrado um guard de instalação/activação nas rotas. A navegação global oferece Home e Voltar, sem barra persistente de módulos.
- `app/templates/base.html` fornece o tema, meta CSRF, alertas flash e navegação global. Jinja escapa HTML por omissão. O design system já tem `.modulo-cabecalho`, `.cartao`, `.campo`, `.input`, `.erro-campo`, `.btn`, `.alerta`, `.nav-secundaria`, grelhas e regras responsivas em `pipe.css`; não há componentes próprios de Inventário.
- Flask-WTF protege globalmente os pedidos; os formulários do Inventário são `FlaskForm`. A configuração `testing` desliga CSRF por omissão, pelo que os testes de CSRF terão de o activar explicitamente. O limiter usa `get_remote_address`, limites por omissão vazios e armazenamento em memória.
- Os testes existentes usam `create_app('testing')`, SQLite em memória e fixtures locais. `tests/conftest.py` bloqueia `drop_all()` quando a URI não é de memória. Ainda não existem testes de rotas do Inventário.

## Contratos de serviço confirmados

Interfaces públicas actuais relevantes em `app/inventario/services.py`:

```python
criar_categoria(user_id, nome) -> CategoriaDTO
alterar_categoria(user_id, categoria_id, nome) -> CategoriaDTO
listar_categorias(user_id) -> list[CategoriaDTO]
eliminar_categoria(user_id, categoria_id) -> ResultadoEliminacao

criar_produto(user_id, *, nome, categoria_id=None, descricao=None,
              custo_padrao=None, preco_padrao=None) -> ProdutoDTO
editar_produto(user_id, produto_id, **campos) -> ProdutoDTO
listar_produtos(user_id, *, incluir_arquivados=True) -> list[ProdutoDTO]
arquivar_produto(user_id, produto_id) -> ProdutoDTO
reactivar_produto(user_id, produto_id) -> ProdutoDTO
eliminar_produto(user_id, produto_id) -> ResultadoEliminacao  # fora desta tarefa
```

- `criar_categoria`/`alterar_categoria` normalizam e validam nome e rejeitam duplicados por `casefold()` dentro do mesmo utilizador. `eliminar_categoria` lança `RecursoEmUso` se existir qualquer produto associado, incluindo arquivado.
- `criar_produto` aceita categoria opcional, verifica que pertence ao utilizador e valida custos/preços não negativos com escalas 4/2. `editar_produto` aceita apenas `nome`, `categoria_id`, `descricao`, `custo_padrao`, `preco_padrao`; só altera chaves fornecidas. `None` limpa os opcionais correspondentes. A propriedade da categoria é validada pelo serviço.
- `listar_produtos(..., incluir_arquivados=False)` devolve apenas produtos activos e não arquivados; `True` (omissão) devolve ambos. Não existe consulta por nome, categoria, estado isolado, paginação ou obtenção individual. Fazer a pesquisa no controlador implicaria carregar e filtrar todos os DTOs em Python.
- `arquivar_produto` marca produto como inactivo/arquivado e arquiva as variantes ainda activas. `reactivar_produto` reactiva só o produto; não reactiva variantes. `eliminar_produto` elimina sem histórico ou arquiva com histórico, mas não será exposto nesta tarefa.
- DTOs são dataclasses imutáveis e os preços/custos são `Decimal | None`. Excepções públicas: `ValidacaoInventario`, `NaoEncontrado`, `RecursoEmUso`, `ConflitoConcorrencia`, `IntegridadeInventario`.

## Activação e autorização de acesso

- **Confirmado:** a activação existente é persistida em `UserModulo(user_id, modulo_slug, ativo)`. A Loja mostra todos os slugs de `MODULOS_DISPONIVEIS` e apresenta “Instalar”/“Instalado” conforme `get_modulos_ativos`; o toggle cria a linha activa ou actualiza `ativo`. O dashboard filtra os slugs activos contra `MODULOS_DISPONIVEIS` e renderiza cada cartão com o endpoint configurado.
- **Confirmado:** não existe guard de activação comum nas rotas. Adicionar apenas o cartão e `@login_required` não impede acesso por URL directa. O padrão actual para autenticação é redireccionar anónimos para login; para autorização, `app/admin/decorators.py` usa `abort(403)`.
- **Proposta mínima:** em `app/inventario/__init__.py`, instalar um único `@bp.before_request` que, quando `current_user.is_authenticated`, consulte `get_modulos_ativos(current_user.id)` e faça `abort(403)` se `inventario` não estiver activo. O hook aplica-se a todas as views GET/POST presentes e futuras do Blueprint; cada view mantém também `@login_required`, pelo que o hook ignora anónimos e Flask-Login continua a redireccioná-los. A autorização reutiliza `UserModulo` e o helper existente, sem criar permissões paralelas nem alterar os outros módulos.
- **Resposta esperada:** anónimo → redirect para login; autenticado sem linha activa ou com `ativo=False` → HTTP 403, como no controlo de acesso do admin; autenticado com `inventario` activo → rota normal, sempre limitada a `current_user.id`. Não redireccionar à Loja automaticamente.
- **Ficheiros afectados:** `app/inventario/__init__.py` (hook), `app/inventario/routes.py` (`login_required` em cada view), `app/__init__.py` (registo), `app/modulos/config.py` (catálogo/endpoint) e `tests/test_inventario_routes.py` (estados activo/inactivo/ausente e isolamento). `app/modulos/models.py` não precisa de alteração.

### Decisão de consulta necessária para pesquisa e detalhe

Para não duplicar consultas de domínio nas rotas nem materializar inventários completos, esta proposta acrescenta em `services.py`:

```python
obter_produto(user_id: int, produto_id: int) -> ProdutoDTO
pesquisar_produtos(
    user_id: int, *, termo: str | None = None,
    categoria_id: int | None = None, estado: str = 'todos'
) -> list[ProdutoDTO]
```

`obter_produto` reutiliza `_produto(sessao, user_id, produto_id)`, que consulta simultaneamente por `id` e `user_id`, e lança `NaoEncontrado` quando não há correspondência. `pesquisar_produtos` valida `estado` em `todos|activos|arquivados`, normaliza `termo` com `strip()` e aplica pesquisa parcial no campo real `InventarioProduto.nome` via `icontains(..., autoescape=True)`. A consulta começa sempre com `InventarioProduto.user_id == user_id`; categoria aplica `InventarioProduto.categoria_id == categoria_id`; estado `activos` aplica `ativo IS TRUE` e `arquivado IS FALSE`, e `arquivados` aplica `arquivado IS TRUE`. Se `categoria_id` for fornecido, o serviço chama `_categoria(sessao, user_id, categoria_id)` antes da pesquisa: ID inexistente ou de outro utilizador lança `NaoEncontrado`, convertido pela rota em 404. Os resultados continuam DTOs ordenados por nome e ID. `listar_produtos` mantém assinatura, filtros e ordenação existentes, sem alterações; as novas consultas são aditivas. O `icontains` respeita o suporte de case-insensitivity do SQLite, que não faz case-fold Unicode completo.

**Decisão proposta:** incluir apenas estes dois métodos aditivos de leitura no âmbito da Tarefa 4, sujeitos a testes focados do serviço na subtarefa de pesquisa. Não alterar `listar_produtos` nem acrescentar paginação nesta tarefa.

## Arquitectura proposta

- Declarar em `app/inventario/__init__.py` o Blueprint `bp = Blueprint('inventario', __name__, url_prefix='/inventario')`, instalar o hook de activação acima e importar `routes` segundo os padrões de `app/partilha`/`app/poupa_mais`.
- Registar `bp` em `create_app()` depois de `db.init_app()`/import dos modelos e antes de `limiter.init_app(app)`, tal como os restantes blueprints. É compatível com a factory: `app.inventario` já é importado depois de `db.init_app()` e todos os blueprints são registados antes de inicializar o limiter.
- Acrescentar `inventario` a `MODULOS_DISPONIVEIS` com endpoint estável `inventario.index`. A Loja usa esse endpoint como entrada e o dashboard usa-o para o cartão. A rota índice é criada na subtarefa 4.1 e encaminha para Categorias enquanto Produtos ainda não existe; na 4.2 muda apenas o destino para Produtos, sem editar novamente o catálogo. Não é preciso alternar o endpoint da Loja.
- Proteger todas as views por `@login_required` e pelo hook de activação do Blueprint. A Loja controla visibilidade/instalação; o hook, não a visibilidade do cartão, recusa URLs directas quando o módulo está inactivo; os serviços mantêm o isolamento dos dados por utilizador.
- Separar páginas de categorias e produtos. Criar/editar usam páginas simples, sem modal nem dependência JS. Listagens incluem pesquisa/filtros; detalhe de produto mostra categoria, descrição, custo e preço padrão. Confirmações de eliminação/arquivo usam `confirm()` nativo no formulário POST, com CSRF; sem nova biblioteca.
- Criar templates em `app/templates/inventario/`. Reutilizar classes e tokens existentes; criar CSS apenas se a validação visual identificar uma necessidade que não possa ser expressa pelos componentes actuais. Não criar JavaScript próprio nesta tarefa.

## Rotas propostas

Todas sob `/inventario`, com `@login_required` e guard do Blueprint; endpoints indicados para `url_for` e o registo da Loja:

| Endpoint | Método | Caminho | Serviço/resultado |
|---|---|---|---|
| `inventario.index` | GET | `/` | Entrada estável do módulo; redirecciona para Categorias na 4.1 e para Produtos a partir da 4.2. |
| `inventario.categorias` | GET | `/categorias` | `listar_categorias(current_user.id)`; lista, formulário/link para nova categoria e acções editar/apagar. |
| `inventario.categoria_nova` | GET, POST | `/categorias/nova` | `CategoriaForm`; POST chama `criar_categoria`; sucesso redirecciona para categorias. |
| `inventario.categoria_editar` | GET, POST | `/categorias/<int:categoria_id>/editar` | Localiza o ID em `listar_categorias(current_user.id)`; POST chama `alterar_categoria`. ID alheio/inexistente dá 404. |
| `inventario.categoria_eliminar` | POST | `/categorias/<int:categoria_id>/eliminar` | Chama `eliminar_categoria`; `RecursoEmUso` gera flash compreensível e redirecciona; CSRF e limiter. |
| `inventario.produtos` | GET | `/produtos` | Lê `q`, `categoria_id`, `estado`; `pesquisar_produtos` e `listar_categorias`; renderiza lista e estado vazio. |
| `inventario.produto_novo` | GET, POST | `/produtos/novo` | `ProdutoForm`; POST chama `criar_produto`; categoria vazia passa `None`. |
| `inventario.produto_editar` | GET, POST | `/produtos/<int:produto_id>/editar` | `obter_produto`; POST chama `editar_produto` apenas com campos enviados. |
| `inventario.produto_detalhe` | GET | `/produtos/<int:produto_id>` | `obter_produto` + categoria própria quando `categoria_id` não é nulo; 404 para produto alheio. |
| `inventario.produto_arquivar` | POST | `/produtos/<int:produto_id>/arquivar` | `arquivar_produto`; confirmação e mensagem que inclui o arquivo das variantes activas. |
| `inventario.produto_reactivar` | POST | `/produtos/<int:produto_id>/reactivar` | `reactivar_produto`; esclarecer que variantes previamente arquivadas continuam arquivadas. |

Não criar endpoint de eliminação de produto. IDs de caminho usam conversor inteiro do Flask; IDs em query/form são validados. Parâmetros de filtro malformados ou estado fora dos três valores aceites resultam em 400; categoria de outro utilizador resulta em 404.

## Mapeamento de formulários e fluxo

- `CategoriaForm.nome` passa directamente para `criar_categoria(current_user.id, form.nome.data)` ou `alterar_categoria(current_user.id, categoria_id, form.nome.data)`.
- `ProdutoForm` já usa nomes compatíveis: `nome`, `categoria_id`, `descricao`, `custo_padrao`, `preco_padrao`. Enviar `form.custo_padrao.data` e `form.preco_padrao.data` directamente como `Decimal | None`; nunca usar `float()` nem renomear para `preco_venda_padrao`.
- Criação mapeia categoria vazia a `None`; IDs inválidos falham WTForms e IDs inexistentes/alheios são rejeitados pelo serviço como `NaoEncontrado`.
- Edição pré-preenche os campos com o DTO. O handler constrói o `**campos` apenas com chaves presentes em `request.form`: ausência de uma chave opcional preserva o valor no serviço; chave presente mas vazia passa `None` e permite limpar intencionalmente. O teste cobre ambos os casos. Nome continua obrigatório.
- Em todas as mutações, capturar apenas excepções esperadas: `NaoEncontrado` → 404; `ValidacaoInventario` → mensagem de validação/duplicação; `RecursoEmUso` → mensagem de categoria associada; `ConflitoConcorrencia` → mensagem de tentar novamente; `IntegridadeInventario` → mensagem genérica e log interno, sem expor SQL. Em erro de formulário, renderizar a página com os erros junto dos campos.

## Segurança e integridade

- Decorar cada view, incluindo GET de detalhe/edição, com `@login_required`; usar `current_user.id` em todas as chamadas de serviço.
- Aplicar o hook `bp.before_request` para recusar com 403 utilizadores autenticados sem slug `inventario` activo; testar o guard em listagem, detalhe e POST. O hook não substitui `@login_required`.
- Não aceitar nem encaminhar `user_id` de dados externos. Os serviços voltam a validar propriedade; rotas convertem `NaoEncontrado` em 404, evitando confirmar existência de recursos de terceiros.
- Validar `categoria_id` de filtro como inteiro positivo, comprovar propriedade com o serviço e validar `estado` contra `todos|activos|arquivados`. IDs do formulário mantêm os validadores WTForms e a validação de propriedade no serviço.
- Todas as operações POST usam Flask-WTF e CSRF global, incluindo apagar e arquivo. Aplicar `@limiter.limit('10/minute', methods=['POST'])` em cada endpoint de escrita, compatível com os limites existentes; as chaves são por IP, segundo `app/extensions.py`.
- Usar `form.hidden_tag()` nos formulários WTForms e campo oculto `csrf_token` nas acções POST manuais. Não marcar dados de utilizador com `safe`; confiar no escape normal de Jinja.
- Rotas não importam nem consultam `InventarioCategoria`/`InventarioProduto`; escrita exclusivamente pelas funções públicas de `services.py`.

## Templates e experiência

Criar:

- `app/templates/inventario/categorias.html` — categorias, acções e estado vazio.
- `app/templates/inventario/categoria_form.html` — criar/editar e erros por campo.
- `app/templates/inventario/produtos.html` — pesquisa, filtros categoria/estado, lista responsiva em cartões/linhas, acções e estado vazio orientado.
- `app/templates/inventario/produto_form.html` — formulário partilhado entre novo/editar, campos monetários com precisão e opção “Sem categoria”.
- `app/templates/inventario/produto_detalhe.html` — categoria, descrição, custo/preço padrão e estado; ligações para editar/voltar e formulários de arquivo/reactivação.
- `app/templates/inventario/_navegacao.html` — ligações locais Produtos/Categorias incluídas nas páginas do módulo.

Utilizar `base.html`, títulos e rótulos em PT-PT, erros próximos dos campos, alertas flash existentes e confirmações nativas antes de apagar/arquivar. Listas não devem depender só de tabela larga: validar leitura em 320 px, tablet e desktop. Não incluir variantes, stock ou movimentos em detalhe nesta tarefa.

## Matriz de testes

Novo ficheiro: `tests/test_inventario_routes.py`, com fixtures `create_app('testing')`, `db` e SQLite em memória; criar utilizadores e autenticar através da sessão de teste como nos módulos existentes.

| Área | Cenários e resultado esperado |
|---|---|
| Autenticação/activação | Anónimo em cada GET e POST redirecciona para login; utilizador autenticado sem linha `UserModulo` activa recebe 403 na listagem; `ativo=False` também recebe 403. |
| Categorias — leitura | Lista apenas categorias do utilizador autenticado; ordenação/estado vazio; página de edição de ID próprio; ID alheio ou inexistente → 404. |
| Categorias — criação/edição | Criação válida; nome vazio inválido; duplicado por capitalização mostra erro; edição mantém nome e não duplica; serviço recebe `current_user.id`. |
| Categorias — eliminação | Categoria sem produtos eliminada; associada a produto activo ou arquivado permanece e mostra mensagem clara; POST cross-user → 404. |
| Produtos — lista | Lista por nome; pesquisa parcial; filtros todos/activos/arquivados e categoria; combinação de filtros; categoria cross-user → 404; categoria malformada e estado inválido → 400; estado vazio mostra orientação. |
| Produtos — criação | Válida com categoria própria, sem categoria e com campos opcionais vazios; custo/preço chegam como `Decimal`; inválidos do form não chamam serviço; categoria alheia/inexistente → 404. |
| Produtos — edição | GET e POST próprios; nome/descrição/preços/categoria actualizados; opcionais ausentes preservados, campos opcionais enviados vazios limpos; ID de produto alheio → 404; categoria alheia → 404. |
| Produto — detalhe | Mostra nome, categoria, descrição e custo/preço; produto sem categoria e valores opcionais nulos; ID alheio → 404; conteúdo HTML submetido aparece escapado. |
| Controlo de módulo | Utilizador autenticado sem Inventário tenta listagem directa → 403; sem módulo tenta detalhe de produto → 403 antes de revelar se existe; sem módulo tenta POST de criação/arquivo com CSRF válido obtido noutra página autenticada → 403 e nenhum dado muda; utilizador com módulo activo acede à listagem/detalhe e pode operar normalmente. |
| Arquivo/reactivação | POST arquiva/reactiva produto via serviço; método GET não altera estado; confirmação presente; mensagem reflecte estado; reactiva produto sem reactivar variantes previamente arquivadas. |
| Segurança | IDs inválidos; ausência/adulteração de CSRF em cada classe de escrita; CSRF válido; nenhuma escrita aceita outro `user_id`; rate limit devolve 429 no limite configurado; com módulo activo, utilizador A não lê nem altera recursos de B (404). |
| Integração de serviços | Testar `obter_produto`, filtros e ordem de `pesquisar_produtos`, isolamento por utilizador, 404 por ID alheio e estados; manter `listar_produtos` compatível. |
| Interface | Verificação visual/responsiva em 320 px, 768 px e desktop; contraste nos dois temas, erros legíveis, botões de toque utilizáveis e estado vazio. |

Nos testes CSRF, ligar `app.config['WTF_CSRF_ENABLED'] = True`, obter token através de uma página renderizada/meta existente e testar token ausente, inválido e válido. Para provar o 403 do guard no POST, enviar token válido obtido, por exemplo, da Loja de Módulos; caso contrário o hook global CSRF rejeita o pedido antes do hook do Blueprint. Isolar o limiter/reset de estado entre testes para que a memória partilhada não introduza flakiness. Não usar base de dados de ficheiro.

## Subtarefas e gates de revisão

### Tarefa 4.1 — Blueprint, registo, controlo de módulo e Categorias

**Ficheiros:** modificar `app/inventario/__init__.py`, `app/__init__.py`, `app/modulos/config.py`; criar `app/inventario/routes.py`, `app/templates/inventario/categorias.html`, `categoria_form.html`, `_navegacao.html` e `tests/test_inventario_routes.py`.

- Declarar e registar o Blueprint, ligar o hook a `get_modulos_ativos` e acrescentar o slug com endpoint estável `inventario.index`; criar a rota índice a redireccionar para categorias e testar o caminho da Loja/dashboard.
- Implementar as quatro rotas de categorias propostas, utilizando serviços existentes, autenticação, guard, CSRF, limiter e tratamento de excepções.
- Escrever testes de anónimo→login; utilizador sem linha ou com `ativo=False`→403 na lista e POST; utilizador activo→acesso; listagem, criação/duplicado, edição, eliminação livre/em uso e isolamento entre utilizadores activos.
- Executar `pytest -q tests/test_inventario_routes.py`; apresentar relatório desta subtarefa e aguardar revisão antes da 4.2.

### Tarefa 4.2 — Consulta de produtos, pesquisa e filtros

**Ficheiros:** modificar `app/inventario/services.py`; completar `app/inventario/routes.py`; criar `app/templates/inventario/produtos.html`; modificar `tests/test_inventario_services.py` e `tests/test_inventario_routes.py`.

- Implementar `obter_produto` e `pesquisar_produtos` com isolamento SQL por utilizador e filtros em consulta; preservar `listar_produtos` sem alteração de contrato.
- Criar GET `/produtos` com validação dos filtros e consulta de categorias do utilizador; alterar o destino da rota índice para `inventario.produtos` e acrescentar Produtos à navegação local. `MODULOS_DISPONIVEIS['inventario']['url_endpoint']` permanece `inventario.index`.
- Testar pesquisa, os três estados, categoria, filtros combinados, parâmetros inválidos, isolamento, ordenação e resultados vazios.
- Executar testes de serviços e rotas; relatório e gate de revisão antes da 4.3.

### Tarefa 4.3 — Criar, editar e detalhe de produto

**Ficheiros:** modificar `app/inventario/routes.py`; criar `app/templates/inventario/produto_form.html` e `produto_detalhe.html`; modificar `tests/test_inventario_routes.py`.

- Implementar GET/POST de novo e editar, e GET de detalhe usando os contratos de serviços/formulários acima.
- Preservar opcionais omitidos e permitir limpeza explícita; passar `Decimal` sem conversão; mapear excepções e devolver 404 em IDs alheios.
- Testar criação válida/sem categoria/inválida, associação de categoria cross-user, edição/preservação/limpeza, detalhe, escape HTML e Decimal.
- Executar testes focados; relatório e gate antes da 4.4.

### Tarefa 4.4 — Arquivar e reactivar produtos

**Ficheiros:** modificar `app/inventario/routes.py`, `app/templates/inventario/produto_detalhe.html` e `tests/test_inventario_routes.py`.

- Implementar apenas POST de arquivo e reactivação, ambos via serviços, com limiter, CSRF e confirmação.
- Comunicar que arquivo inclui variantes activas e que reactivação do produto não reabre variantes arquivadas.
- Testar métodos HTTP, confirmações, isolamento/404, alterações de estado e comportamento das variantes conforme o serviço.
- Executar testes de rotas e serviços; relatório e gate antes da 4.5.

### Tarefa 4.5 — Integração e validação visual

**Ficheiros:** ajustar templates/CSS existente apenas se necessário; completar `tests/test_inventario_routes.py`.

- Executar testes integrados `pytest -q tests/test_inventario_routes.py tests/test_inventario_forms.py tests/test_inventario_models.py tests/test_inventario_integridade.py tests/test_inventario_decimal.py tests/test_inventario_services.py` e, quando viável, a suite completa.
- Verificar responsividade, navegação, CSRF, flash, estados vazios, escapatória HTML e que nenhuma rota acede a modelos directamente.
- Registar resultados, avisos e falhas preexistentes sem os atribuir automaticamente à Tarefa 4; apresentar relatório e parar para aprovação.

## Ficheiros previstos

**Criar:**

- `app/inventario/routes.py`
- `app/templates/inventario/categorias.html`
- `app/templates/inventario/categoria_form.html`
- `app/templates/inventario/produtos.html`
- `app/templates/inventario/produto_form.html`
- `app/templates/inventario/produto_detalhe.html`
- `app/templates/inventario/_navegacao.html`
- `tests/test_inventario_routes.py`

**Modificar:**

- `app/inventario/__init__.py` — Blueprint/import de rotas.
- `app/inventario/services.py` — consultas públicas necessárias a detalhe e filtros.
- `app/__init__.py` — registo do Blueprint.
- `app/modulos/config.py` — disponibilizar módulo na loja/dashboard.
- `tests/test_inventario_services.py` — contratos novos de leitura.
- `tests/test_inventario_routes.py` — testes por subtarefa.
- `app/static/css/pipe.css` — só se a revisão visual provar que faltam componentes responsivos reutilizáveis.

Não modificar modelos, migrations, formulários ou tipos. Não criar dependências, CSS/JS paralelo nem operações web de eliminação de produto.

## Dependências, riscos e decisões antes da implementação

1. **Activação opt-in:** o Inventário será instalável sem activação automática para utilizadores existentes. O guard reutiliza o helper existente; confirmar que HTTP 403 é a resposta pretendida para utilizador autenticado sem módulo activo.
2. **Pesquisa parcial:** `icontains(..., autoescape=True)` evita que `%` e `_` submetidos sejam curingas. O backend actual é SQLite e o case-fold não cobre Unicode completo; confirmar se esta limitação é aceitável.
3. **Sem paginação:** a pesquisa filtra no SQL mas devolve todos os resultados correspondentes. Paginação não foi pedida e fica fora do plano.
4. **Categoria associada:** o serviço impede apagar se qualquer produto a referenciar, mesmo arquivado. A interface apresentará esse resultado em vez de oferecer arquivo ou reassociação implícita.
5. **Reactivação:** o serviço não reactiva variantes. A interface informará o utilizador; a reactivação individual de variantes pertence a tarefa posterior.

## Revisão de cobertura da especificação

- Categorias: listagem, criação, edição, eliminação condicionada e mensagem de recurso em uso estão na Tarefa 4.1.
- Produtos: listagem, pesquisa, categoria/estado, criação, edição, detalhe e apresentação de categoria/preços estão nas Tarefas 4.2–4.3.
- Arquivo/reactivação, regras de serviços e confirmações estão na Tarefa 4.4.
- Autenticação, isolamento, CSRF, limiter, escape e validação de parâmetros estão distribuídos pelas rotas e matriz de testes.
- Variantes, movimentos, CSV e eliminação de produtos estão explicitamente fora do âmbito.

