# PIPE — Plano da Tarefa 4.3: Criação e edição de produtos

**Data da análise:** 2026-12-10  
**Estado:** planeamento; nenhuma implementação iniciada.

## 1. Resumo executivo

O checkout contém actualmente as fundações e serviços do Inventário, o `ProdutoForm`, a gestão de categorias e a listagem/pesquisa de produtos. Os serviços públicos `criar_produto()` e `editar_produto()` cobrem a escrita de dados de produto com validação e isolamento por utilizador. A listagem fornece uma entrada adequada para criar produtos e abrir os detalhes.

Há uma lacuna concreta para a leitura individual: **não existe uma função pública `obter_produto()`**. A rota de detalhe/edição não deve consultar modelos directamente nem carregar todos os produtos para procurar um ID. O plano propõe acrescentar ao serviço uma função de leitura curta que reutilize `_produto()` e devolva `ProdutoDTO`, acompanhada de testes. Esta adição é necessária para cumprir o objectivo sem duplicar acesso à persistência nas rotas.

O SKU pertence à variante, não ao produto: `ProdutoForm` não tem campo SKU e `criar_produto()` não recebe SKU. A geração automática/manual existe em `criar_variante()` e não deve ser introduzida no formulário ou nas rotas desta tarefa. A criação de variantes/SKU fica para a tarefa respectiva.

## 2. Estado actual confirmado

- Raiz: `/home/felipejn/pipe`; branch `main`, commit `19b90c3`, alinhada com `origin/main` (0 commits à frente e 0 atrás no início da análise).
- O worktree já tinha alterações locais e ficheiros não rastreados antes desta análise, incluindo `app/inventario/services.py`, `app/inventario/routes.py`, `app/inventario/__init__.py`, `app/__init__.py`, `app/modulos/config.py`, `app/static/css/pipe.css`, testes e relatórios das tarefas anteriores. Foram preservados.
- `Estado_Atual.md` foi consultado; `CHANGELOG.md` não existe na raiz. O estado registado nesse ficheiro ainda descreve o Inventário como sem rotas/templates, o que diverge do checkout actual. Para este plano prevalece o código lido no disco, não essa descrição antiga.
- `app/inventario/__init__.py` define o Blueprint `/inventario` e um `before_request` que exige módulo activo para utilizadores autenticados. As rotas existentes também usam `@login_required`.
- `app/__init__.py` inicializa CSRF global e regista o Blueprint; o limiter é inicializado pela factory. A rota de listagem e as rotas de categorias usam `@limiter.limit('10/minute', methods=['POST'])` nas escritas.
- `app/inventario/routes.py` contém `inventario.index`, que encaminha para Produtos, a listagem, e operações CRUD de Categorias. Não contém ainda criação, detalhe ou edição de Produtos.
- `app/templates/inventario/produtos.html` lista produtos com filtros e inclui ligação para gestão de categorias, mas ainda não apresenta ligação de criação nem liga os nomes dos produtos a detalhe.
- Existem `categoria_form.html`, `categorias.html` e `_navegacao.html`; não existem ainda `produto_form.html` nem `produto_detalhe.html`.
- A secção CSS do Inventário em `app/static/css/pipe.css` já aplica estilos mobile-first, variáveis dos temas, controlos e botões com altura mínima de 44 px. A página nova deve reutilizar `pagina-modulos`, `pagina-cabecalho`, `formulario`, `campo-formulario`, `form-control`, `erro-campo`, `secao-acoes`, `btn-primario`, `btn-secundario` e a navegação existente.

## 3. Interfaces reais inspeccionadas

### Serviço

Assinaturas públicas relevantes em `app/inventario/services.py`:

```python
criar_produto(
    user_id, *, nome, categoria_id=None, descricao=None,
    custo_padrao=None, preco_padrao=None
) -> ProdutoDTO

editar_produto(user_id, produto_id, **campos) -> ProdutoDTO

listar_categorias(user_id) -> list[CategoriaDTO]
listar_produtos(user_id, *, incluir_arquivados=True) -> list[ProdutoDTO]
pesquisar_produtos(user_id, *, termo=None, categoria_id=None, estado='todos')
    -> list[ProdutoDTO]
```

Não há `obter_produto()`. `_produto(sessao, user_id, produto_id)` já consulta usando simultaneamente o ID e `user_id`, e lança `NaoEncontrado` para registo inexistente ou alheio; é um helper interno, não uma interface que a rota deva chamar.

`criar_produto()` valida o utilizador, normaliza/valida o nome até 200 caracteres, valida a categoria no mesmo utilizador, e aceita descrição, custo e preço opcionais. Custos aceitam `Decimal`/inteiro/string decimal até 4 casas; preços até 2. Float, valores negativos, valores não finitos e precisão excedida são rejeitados por `ValidacaoInventario`.

`editar_produto()` aceita somente `nome`, `categoria_id`, `descricao`, `custo_padrao` e `preco_padrao`. Só aplica as chaves fornecidas. Uma chave omitida preserva o valor actual; uma chave opcional enviada como `None` limpa-o. A categoria é verificada pelo serviço. O serviço não define uma proibição de editar produtos arquivados.

Excepções públicas relevantes: `ValidacaoInventario`, `NaoEncontrado`, `ConflitoConcorrencia` e `IntegridadeInventario`. Não há regra de unicidade de nome de produto no contrato actual.

### Formulário e dados

`ProdutoForm` em `app/inventario/forms.py` contém:

| Campo | Tipo/validação existente | Contrato de serviço |
|---|---|---|
| `nome` | `StringField`, obrigatório, 1–200 caracteres, `strip`/vazio normalizado | `nome` |
| `categoria_id` | `IntegerField`, opcional, mínimo 1 | `categoria_id` (`None` remove associação) |
| `descricao` | `TextAreaField`, opcional, máximo 2.000 caracteres, vazio normalizado | `descricao` (`None` limpa) |
| `custo_padrao` | `DecimalField(places=4)`, opcional, não negativo, precisão validada sem arredondamento | `custo_padrao` como `Decimal | None` |
| `preco_padrao` | `DecimalField(places=2)`, opcional, não negativo, precisão validada sem arredondamento | `preco_padrao` como `Decimal | None` |

O formulário herda de `FlaskForm`, pelo que já usa CSRF. Não valida propriedade de categoria; essa validação permanece no serviço. Os nomes dos campos coincidem com os argumentos de `criar_produto()`/`editar_produto()`, sem mapeamento de nomes necessário.

`ProdutoDTO` é imutável e contém `id`, `user_id`, `categoria_id`, `nome`, `descricao`, `custo_padrao`, `preco_padrao`, `ativo` e `arquivado`. Custos/preços mantêm-se `Decimal | None`.

### SKU

SKU é campo de `InventarioVariante`, não de `InventarioProduto`. `ProdutoForm` não contém SKU, `criar_produto()` não o aceita e os serviços de SKU são `criar_variante()`/`criar_variantes_lote()`. O SKU automático reservado é, portanto, criado na fase de variante. Esta tarefa não deve inventar campo, preview, reserva ou consumo de sequência ao criar/editar um produto.

## 4. Proposta de rotas, serviços e templates

Manter o Blueprint e a convenção actual. Todas as rotas mantêm `@login_required`; o `before_request` continua a recusar com 403 utilizadores autenticados sem módulo activo. Todas as chamadas usam `current_user.id` e nenhuma rota consulta ou altera modelos directamente.

| Endpoint proposto | Método e caminho | Responsabilidade |
|---|---|---|
| `inventario.produto_novo` | GET/POST `/inventario/produtos/novo` | Renderiza `ProdutoForm`; POST válido chama `criar_produto(current_user.id, ...)`; sucesso faz flash e redirect para detalhe. |
| `inventario.produto_detalhe` | GET `/inventario/produtos/<int:produto_id>` | Chama `obter_produto(current_user.id, produto_id)`; mostra campos do produto e acção de edição. Produto inexistente/alheio → 404. |
| `inventario.produto_editar` | GET/POST `/inventario/produtos/<int:produto_id>/editar` | Carrega via `obter_produto`; pré-preenche `ProdutoForm`; POST válido mapeia apenas chaves submetidas para `editar_produto`. |

O caminho `/produtos/novo` evita ambiguidade com `/produtos/<int:produto_id>`. Os endpoints ficam sob o mesmo guard de módulo. As rotas POST aplicam o padrão existente `@limiter.limit('10/minute', methods=['POST'])`, e os formulários incluem `form.hidden_tag()`.

Acrescentar em `services.py` uma interface pública de leitura:

```python
def obter_produto(user_id, produto_id) -> ProdutoDTO:
    # valida user_id; usa _ler e _produto(sessao, user_id, produto_id)
```

Esta é uma extensão mínima: reutiliza o helper de propriedade existente, abre sessão de leitura pela via existente e não altera `listar_produtos()` nem `pesquisar_produtos()`.

### Templates e fluxo

- **`produto_form.html` partilhado:** usar para criar e editar, recebendo `form`, `titulo`, `produto` opcional e endpoint de cancelamento. Campos: nome, categoria (opção “Sem categoria”), descrição, custo padrão e preço padrão. Apresentar erros junto de cada campo, labels associados, token CSRF e botões Guardar/Cancelar.
- **`produto_detalhe.html`:** mostrar nome, categoria ou “Sem categoria”, descrição quando presente, custo/preço padrão quando definidos e ligação Editar/voltar à listagem. A apresentação de valores monetários mantém o tipo `Decimal`; não converter para `float` para formatar.
- **Listagem existente:** acrescentar ligação “Adicionar produto” para `inventario.produto_novo` e tornar o nome do produto ligação ao detalhe. Alterar `_navegacao.html` para que novo/detalhe/edição contem como secção Produtos activa.
- **Responsividade:** composição em coluna em telemóvel e largura limitada/confortável em ecrãs maiores; usar os tokens, campos e botões existentes. Manter tema claro/escuro. Não introduzir CSS/JS sem necessidade comprovada.

## 5. Fluxos e regras de integração

### Criação

1. GET constrói `ProdutoForm` e carrega `listar_categorias(current_user.id)` para escolhas próprias.
2. A categoria opcional vazia mapeia para `None`; não se aceita `user_id` da submissão.
3. Após `validate_on_submit()`, enviar os cinco campos com nomes idênticos ao serviço. `DecimalField.data` continua `Decimal`; não fazer `float()` nem arredondamento na rota.
4. O serviço valida de novo todos os valores e a propriedade da categoria. ID bem formado, mas inexistente/alheio, é tratado como `NaoEncontrado` e convertido em 404; erro de domínio de valores é associado ao formulário/mensagem apropriada.
5. Sucesso: flash e redirect PRG para detalhe do produto criado.

### Leitura/edição

1. GET de detalhe/edição obtém o DTO através de `obter_produto(current_user.id, produto_id)`; `NaoEncontrado` → 404 sem revelar pertença.
2. GET de edição preenche o formulário a partir do DTO. A lista de categorias contém somente categorias do utilizador autenticado.
3. POST chama `validate_on_submit()` e `editar_produto(current_user.id, produto_id, **campos)`. O `user_id` nunca vem de URL/formulário.
4. O contrato real diferencia **chave omitida** (preserva o valor) de **chave presente com `None`** (limpa categoria, descrição, custo ou preço). A rota deve construir `campos` apenas a partir de chaves de campo realmente presentes em `request.form`; os campos opcionais vazios renderizados no formulário serão uma intenção explícita de limpar. O nome obrigatório é sempre mapeado. Cobrir separadamente omissão e vazio nos testes de integração.
5. Categoria de outro utilizador é rejeitada pelo serviço como `NaoEncontrado`; a rota responde 404. Falhas de validação do serviço são mostradas sem esconder nem converter erros inesperados em 400 genérico.
6. Sucesso: flash e redirect para detalhe. A opção proposta é permitir ver/editar um produto arquivado, pois o serviço actual não restringe essa operação; confirmar esta regra antes da implementação se a intenção funcional for torná-lo só de leitura.

### Tratamento de excepções esperado

- `NaoEncontrado` → 404 em detalhe, edição e categoria referenciada.
- `ValidacaoInventario` → erro de formulário/flash adequado (por exemplo, categoria/valor inválido), mantendo os valores submetidos.
- `ConflitoConcorrencia` → mensagem de tentar novamente, sem afirmar sucesso.
- `IntegridadeInventario` → mensagem segura e log interno; não expor SQL nem traceback ao utilizador.
- Erros inesperados → propagar para o tratamento normal da aplicação; não os ocultar como falha de validação.

## 6. Segurança e acessibilidade

- `@login_required` em cada view; o guard do Blueprint permanece aplicado a GET e POST.
- `current_user.id` como único `user_id`; não aceitar identificador de utilizador externo.
- Serviço novo e serviços de escrita filtram por proprietário; recursos alheios e inexistentes dão o mesmo 404.
- Propriedade da categoria validada no serviço em criação e edição; opções de formulário limitadas com `listar_categorias(current_user.id)`.
- CSRF por Flask-WTF/Flask-WTF global; não desactivar em testes de POST protegidos.
- Limite de escrita conforme padrão das categorias existente.
- Jinja mantém autoescape; não usar `safe`. Campos com labels, erros junto ao campo, ordem de foco natural, foco visível e botões/links com área de toque mínima já adoptada (44 px).
- Custos e preços passam da forma para serviço em `Decimal`; nenhum cálculo/formatador deve converter para float.

## 7. Plano de implementação por gates

### 4.3.1 — Serviço de consulta individual

- **Objectivo:** adicionar `obter_produto(user_id, produto_id)` usando `_produto()` e DTO, sem alterar consultas existentes.
- **Ficheiros:** `app/inventario/services.py`, `tests/test_inventario_services.py`, relatório do gate.
- **Testes:** produto próprio devolve DTO completo; inexistente e produto de outro utilizador lançam `NaoEncontrado`; validação de `user_id`; confirmar `listar_produtos()`/`pesquisar_produtos()` inalterados.
- **Aceitação:** leitura isolada por owner na consulta, sem acesso ao modelo pelas rotas; testes de serviço passam.
- **Dependências:** Tarefas 1–4.2 aprovadas. Parar para revisão.

### 4.3.2 — Rotas de criação, detalhe e edição

- **Objectivo:** acrescentar GET/POST de criação, GET de detalhe e GET/POST de edição; integrar formulários e serviços.
- **Ficheiros:** `app/inventario/routes.py`, `tests/test_inventario_routes.py`, relatório do gate.
- **Testes:** autenticação; módulo ausente/inactivo/activo; criação válida, campos inválidos, categoria sem valor/própria/alheia/inexistente; DTO e redirect; GET/POST de detalhe/edição próprio; produto inexistente/alheio → 404; preservação por omissão e limpeza por vazio; erro de domínio; CSRF; limiter conforme fixture/padrão existente; `user_id` adulterado ignorado.
- **Aceitação:** rotas só orquestram; serviços fazem persistência e propriedade; nenhum acesso directo a modelos; campos Decimal permanecem Decimal; um gate termina antes do seguinte.
- **Dependências:** 4.3.1. Parar para revisão.

### 4.3.3 — Formulário e detalhe responsivos

- **Objectivo:** criar template partilhado de criação/edição e detalhe, ligar a listagem e destacar secção Produtos.
- **Ficheiros:** `app/templates/inventario/produto_form.html`, `app/templates/inventario/produto_detalhe.html`, `app/templates/inventario/produtos.html`, `app/templates/inventario/_navegacao.html`, testes de rotas/conteúdo e relatório.
- **Testes:** campos e erros visíveis, conteúdo Decimal e campos opcionais, autoescape, links para endpoints existentes, navegação activa em novo/detalhe/edição, CSRF no form e valores repostos após erro.
- **Aceitação:** tema claro/escuro via variáveis existentes, uso em ecrãs estreitos sem scroll horizontal e área de toque confortável; ausência de acções de variantes/stock/arquivo.
- **Dependências:** rotas 4.3.2 para renderização funcional. Parar para revisão.

### 4.3.4 — Integração e validação da tarefa

- **Objectivo:** validar o percurso listagem → criação → detalhe → edição e os casos de segurança/erro, sem ampliar funcionalidade.
- **Ficheiros:** testes existentes de Inventário e `RELATORIO_TAREFA4_3_INVENTARIO.md` (relatório de implementação separado do plano presente).
- **Testes:** rotas, serviços, formulários e suite integrada; suite total se o ambiente permitir; `py_compile` e `git diff --check`; comparação com baseline actual registada.
- **Aceitação:** sem regressões novas, fluxos e isolamento cobertos, limitações visuais descritas; relatório e pausa para aprovação. Não iniciar Tarefa 4.4.
- **Dependências:** gates 4.3.1–4.3.3 aprovados.

## 8. Matriz de testes proposta

| Camada | Cenário | Resultado esperado |
|---|---|---|
| Serviço novo | Consulta produto do utilizador | `ProdutoDTO` com todos os campos, incluindo `Decimal` |
| Serviço novo | ID inexistente/de outro utilizador | `NaoEncontrado`, sem distinção por existência alheia |
| Criação | Form válido e nome obrigatório | Serviço chamado com `current_user.id`, sucesso e redirect para detalhe |
| Criação | Sem categoria/descrição/custo/preço | Valores `None`, criação permitida |
| Criação | Categoria própria | ID aceite e persistido |
| Criação | Categoria ID inválido na forma | Form inválido, sem chamar serviço |
| Criação | Categoria inexistente/alheia | serviço rejeita; resposta 404 sem criar produto |
| Criação | Nome vazio/limite excedido | erro de forma; persistência não chamada |
| Criação | Decimal nos limites de 4/2 casas | `Decimal` chega ao serviço sem float |
| Criação | Decimal negativo, NaN/infinito ou precisão excessiva | erro de forma; nenhum produto criado |
| SKU | Criar produto | nenhum SKU enviado/consumido; SKU continua responsabilidade da variante |
| Edição | Alterar campos válidos | serviço recebe só campos mapeados; valores actualizados |
| Edição | Omitir campo opcional no POST | chave omitida, valor actual preservado |
| Edição | Campo opcional presente vazio | `None`, valor limpo segundo contrato explícito |
| Edição | Categoria alheia/inexistente | 404; produto não alterado |
| Edição | Produto inexistente/alheio em GET e POST | 404, sem divulgar dados |
| Acesso | Anónimo | redirect para login |
| Acesso | Autenticado sem módulo activo, GET/POST | 403 pelo guard do Blueprint |
| Acesso | Módulo activo | operação autorizada, limitada a `current_user.id` |
| Segurança | `user_id` manipulado no POST | ignorado; ID autenticado usado |
| CSRF | POST sem token em ambiente de teste com CSRF activo | rejeitado |
| Domínio | `ValidacaoInventario`, `ConflitoConcorrencia`, `IntegridadeInventario` | mensagem/estado apropriado, sem sucesso falso nem exposição SQL |
| Interface | Navegação, detalhe e autoescape | links válidos, secção Produtos activa, conteúdo escapado |

Os testes existentes de `ProdutoForm` já cobrem obrigatoriedade/nome, limites, categorias vazias/malformadas, descrição até 2.000 caracteres, decimais válidos e inválidos, não negativos, `NaN`/infinito, precisão, vazios opcionais e CSRF conforme os padrões de formulário. Os testes de serviço existentes cobrem criação/edição, herança de valores ao nível da variante e isolamento; evitar repetir a validação unitária quando a integração de rota for o objectivo. Os testes novos devem preencher a lacuna de leitura individual e provar encaminhamento e propriedade na camada HTTP.

## 9. Ficheiros previstos

**Modificar**

- `app/inventario/services.py` — adicionar `obter_produto()`; preservar integralmente `listar_produtos()` e `pesquisar_produtos()`.
- `app/inventario/routes.py` — três endpoints de produto, escolhas próprias de categoria, erros e redirects.
- `app/templates/inventario/produtos.html` — botão/link de criação e nome ligado ao detalhe.
- `app/templates/inventario/_navegacao.html` — Produtos activo nos novos endpoints.
- `tests/test_inventario_services.py` — cobertura de `obter_produto()`.
- `tests/test_inventario_routes.py` — fluxos de criação/detalhe/edição e segurança.

**Criar**

- `app/templates/inventario/produto_form.html` — formulário partilhado.
- `app/templates/inventario/produto_detalhe.html` — consulta de dados de produto.
- Um relatório de implementação por gate, conforme a convenção do trabalho.

Não se prevê alterar modelos, tipos, formulários, migrations, Application Factory, activação do módulo, CSS ou JavaScript: os campos e classes necessários já existem. Se um bloqueio real exigir sair deste escopo, documentar e aguardar autorização.

## 10. Riscos e decisões

1. **Consulta individual ausente — dependência real.** A rota não deve usar `_produto()` privado, consultar ORM directamente ou carregar `listar_produtos()` inteiro. Acrescentar `obter_produto()` ao serviço é a alteração mínima coerente com a arquitectura.
2. **SKU — fora do modelo/form de produto.** O texto do pedido menciona SKU em criação, mas código e serviço colocam-no em variante. Plano assume que não se cria/consome SKU na Tarefa 4.3; implementação de SKU pertence à tarefa de variantes.
3. **Semântica de campos opcionais.** Serviço distingue chave ausente (preservar) de `None` (limpar); o POST HTML envia os controlos renderizados, mesmo vazios. O plano trata vazio como intenção de limpar e chave omitida como preservação, e requer testes para ambos.
4. **Produtos arquivados.** `editar_produto()` não restringe o estado. Proposta: detalhe e edição continuam disponíveis para produto próprio arquivado, coerente com o serviço e com o filtro “Arquivados”; se a intenção for bloquear edição, essa regra precisa de decisão antes da implementação.
5. **Categoria removida entre GET e POST.** A categoria é validada novamente pelo serviço. Erro esperado converte-se em 404, não numa associação inválida.
6. **Erros concorrentes/integração.** Escritas passam pelo mecanismo transaccional dos serviços; a rota não deve fazer retry nem gerir transacções. Excepções conhecidas têm mensagens seguras; erros inesperados seguem o tratamento normal.
7. **Validação visual.** O HTML/CSS pode ser coberto por testes e inspeção, mas uma afirmação de teste em browser só deve ser feita se a aplicação for efectivamente aberta em vários viewports.

## 11. Referências consultadas

- `app/inventario/models.py`, `types.py`, `services.py`, `forms.py`, `routes.py`, `__init__.py`.
- `app/templates/inventario/` e regras Inventário em `app/static/css/pipe.css`.
- `tests/test_inventario_forms.py`, `test_inventario_services.py`, `test_inventario_routes.py`, `test_inventario_models.py`, `test_inventario_integridade.py`, `test_inventario_decimal.py`.
- `RELATORIO_TAREFA4_1_INVENTARIO.md`, `RELATORIO_TAREFA4_2_1_INVENTARIO.md`, `RELATORIO_TAREFA4_2_2_INVENTARIO.md`, `RELATORIO_TAREFA4_2_3_INVENTARIO.md`, `RELATORIO_CORRECAO_TAREFA4_2_3_INVENTARIO.md`, `RELATORIO_TAREFA4_2_4_INTEGRACAO.md` e planos gerais em `docs/superpowers/plans/`.

## 12. Decisões propostas para revisão

- Confirmar que produto arquivado pode ser consultado e editado, conforme comportamento actual do serviço.
- Confirmar o entendimento de que SKU não faz parte da criação/edição de produto e permanece na futura gestão de variantes.
- Aprovar os gates 4.3.1–4.3.4 sequenciais, com paragem para revisão depois de cada um.

**Paragem:** este documento é apenas um plano. Nenhum código, teste, modelo, formulário, configuração, migration ou base de dados foi alterado. A implementação aguarda revisão e aprovação explícita.
