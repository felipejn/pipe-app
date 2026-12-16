# Plano — Etapa 5: Gestão de Variantes e SKUs (Inventário)

**Estado:** planeamento (não implementado).  
**Pré-requisito:** nenhum para iniciar a implementação. A migration `99dac0140595` (fundação do Inventário) **não** precisa estar aplicada em produção para desenvolver nem para testar: os testes usam base de dados isolada (`create_app('testing')`). A aplicação da migration em produção fica para o procedimento de deploy documentado em `Estado_Atual.md`.  
**Restrição desta fase:** apenas analisar e apresentar o plano. Não alterar ficheiros de código. Não fazer commit, push nem deploy.

---

## Objetivo

Disponibilizar na interface do Inventário a gestão completa de variantes por produto:

- Listagem de variantes por produto.
- Criação e edição individual.
- Geração automática e introdução manual de SKU.
- Criação em lote por combinação de tamanhos e cores.
- Consulta e arquivamento.
- Apresentação de stock, custo e preço efetivo, identificando valores herdados.

---

## Regras de implementação (restrições do projeto)

- **Não duplicar regras de negócio nas rotas:** as rotas apenas orquestram serviços existentes (`app/inventario/services.py`) e formulários existentes (`VarianteForm`, `VarianteLoteForm`). Validações de domínio ficam nos serviços.
- **Mobile-first** e tokens/componentes do `pipe.css` (classes `inventario-*` já existentes). Sem novas dependências.
- **Sem alterações de esquema:** não há novos modelos; a migration `99dac0140595` já cobre o esquema.
- **Autenticação/módulo:** todas as rotas usam `@login_required`; o `before_request` do blueprint já exige o módulo `inventario` ativo.
- **Erros:** padrão já usado (`NaoEncontrado` → 404, `ValidacaoInventario` → flash `erro`, `ConflitoConcorrencia` → flash ocupado, `IntegridadeInventario` → log + flash genérico).
- **Sem commit/push/deploy nesta fase.**

Serviços já existentes (reutilizar, não reimplementar) — assinaturas confirmadas face ao código atual:

| Serviço | Assinatura | Devolve |
|---------|-----------|---------|
| `criar_variante` | `(user_id, produto_id, *, sku=None, tamanho=None, cor=None, custo=None, preco=None, stock_minimo=Decimal('0'), unidade='un')` | `VarianteDTO` |
| `listar_variantes` | `(user_id, produto_id=None, *, incluir_arquivadas=True)` | `list[VarianteDTO]` |
| `editar_variante` | `(user_id, variante_id, **campos)` (campos: sku, tamanho, cor, custo, preco, stock_minimo, unidade) | `VarianteDTO` |
| `eliminar_variante` | `(user_id, variante_id)` | `ResultadoEliminacao(eliminado, arquivado, id)` |
| `reactivar_variante` | `(user_id, variante_id)` | `VarianteDTO` |
| `criar_variantes_lote` | `(user_id, produto_id, *, tamanhos=None, cores=None, stock_minimo=Decimal('0'), unidade='un', custo=None, preco=None)` | `list[VarianteDTO]` |
| `obter_stock_variante` | `(user_id, variante_id)` | `Decimal` |
| `obter_stocks_variantes` | `(user_id, variante_ids)` | `dict[int, Decimal]` (consulta em lote) |
| `obter_estado_stock` | `(user_id, variante_id)` | `'esgotado' / 'stock_baixo' / 'normal'` |
| `custo_efectivo` | `(user_id, variante_id)` | `ValorEfectivo(valor, origem)` |
| `preco_efectivo` | `(user_id, variante_id)` | `ValorEfectivo(valor, origem)` |
| `obter_produto` | `(user_id, produto_id)` | `ProdutoDTO` (inclui `custo_padrao`, `preco_padrao`) |

Cada serviço abre a sua própria sessão. Na listagem, **não** chamar serviços individuais por variante (evitar N+1): usar `obter_stocks_variantes` uma vez para todas as variantes + `obter_produto` uma vez para o produto, e calcular estado de stock/herança na rota com base nos DTOs já obtidos.

Formulários já existentes (reutilizar, não reimplementar):

- `VarianteForm` (sku, tamanho, cor, custo, preço, stock mínimo, unidade)
- `VarianteLoteForm` (FieldList `tamanhos` e `cores`, max 10 valores por eixo, custo/preço/stock mínimo/unidade comuns)

Padrões de UI já existentes a seguir:

- `base.html`, `pipe.css` (classes `formulario`, `campo-formulario`, `form-control`, `erro-campo`, `btn-primario`, `btn-secundario`, `secao-acoes`, `cartao-modulo`, `modulos-grid`)
- Templates existentes do Inventário (`produtos.html`, `produto_detalhe.html`, `produto_form.html`, `_navegacao.html`, `categorias.html`, `categoria_form.html`)
- Flash com categorias `sucesso`/`erro`; CSRF via `csrf_token()`.

---

## Tarefa 5.1 — Listagem de variantes por produto

**Objetivo:** ver as variantes de um produto, com SKU, tamanho, cor, stock, estado e acções.

**Ficheiros:**

- `app/inventario/routes.py`: nova rota `GET /produtos/<int:produto_id>/variantes` (endpoint `variantes_listagem`) + helper de enriquecimento em lote (stock, estado de stock, custo/preço efetivo com origem).
- `app/templates/inventario/variantes.html`: novo template (estende `base.html`, inclui `_navegacao.html`).
- `app/templates/inventario/_navegacao.html`: destacar "Produtos" também quando a endpoint for a listagem de variantes.
- `app/templates/inventario/produto_detalhe.html`: adicionar ligação "Gerir variantes".

**Critérios de aceitação:**

- Acesso sem login redireciona para login; sem módulo ativo → 403; produto inexistente/alheio → 404.
- Mostra variantes activas por padrão; opção de ver arquivadas (filtro de estado reutilizando o padrão dos produtos).
- Enriquecimento em lote (sem N+1): `obter_stocks_variantes` uma vez para todas as variantes + `obter_produto` uma vez para o produto; estado de stock calculado na rota a partir do stock e do `stock_minimo` da variante; custo/preço efetivo com rótulo de origem ("Próprio" / "Herdado do produto" / "Não definido").
- Cada linha/card exibe: SKU, tamanho, cor, quantidade de stock, estado de stock, custo efetivo e preço efetivo.
- **Ligações de ação (editar/arquivar/reactivar) só aparecem quando os respetivos endpoints foram implementados** (tarefas 5.2 e 5.5). A listagem não inclui ligações para rotas inexistentes.
- Isolamento por utilizador: só variantes do próprio produto/utilizador.

**Testes:** `tests/test_inventario_variantes.py` — login, 403, 404 produto alheio/inexistente, renderização de variantes, filtro estado, isolamento, isolamento de produtos, ligação de navegação, ausência de ligações de ação antes de existirem os endpoints.

---

## Tarefa 5.2 — Criação e edição individual de variante

**Objetivo:** criar uma variante nova e editar uma existente (tamanho, cor, custo, preço, stock mínimo, unidade).

**Ficheiros:**

- `app/inventario/routes.py`: `GET/POST /produtos/<int:produto_id>/variantes/nova` (`variante_nova`) e `GET/POST /variantes/<int:variante_id>/editar` (`variante_editar`).
- `app/templates/inventario/variante_form.html`: template partilhado para novo e editar, usando `VarianteForm`.

**Critérios de aceitação:**

- Formulário mobile-first com campos do `VarianteForm` (sku opcional, tamanho, cor, custo 4 casas, preço 2 casas, stock mínimo 3 casas, unidade).
- Criação valida combo duplicada de tamanho/cor via serviço; flash de sucesso e redireção para a listagem de variantes do produto.
- Edição préenche o formulário com os valores atuais; campos opcionais omitidos no pedido preservam os valores existentes (padrão já usado em `produto_editar`).
- Edição de variante arquivada rejeitada pelo serviço (flash `erro`).
- 404 para produto/variante inexistentes ou alheios; erros de domínio exibidos no formulário sem expor detalhes internos.
- Na edição, omitir a chave `sku` quando vazia (preserva o SKU atual); na criação, enviar `sku=None` quando vazio para acionar a geração automática (tarefa 5.3).

**Testes:** GET/POST criação, edição com preservação, edição com alteração, combo duplicada, variante alheia → 404, erro de domínio com flash e valores preservados, CSRF obrigatório, edição sem SKU preserva o atual.

---

## Tarefa 5.3 — SKU: geração automática e introdução manual

**Objetivo:** o SKU pode ser gerado automaticamente (`SPZ-000001`, …) quando deixado em branco, ou introduzido manualmente.

**Ficheiros:**

- `app/inventario/routes.py`: nas rotas de 5.2, omitir a chave `sku` quando vazia na edição (preserva o SKU atual); na criação, enviar `sku=None` quando vazio para acionar a geração automática.
- `app/templates/inventario/variante_form.html`: campo SKU com indicação visual de "gerado automaticamente se deixado em branco".
- `app/static/css/pipe.css`: eventual classe pequena de ajuda (sem quebrar o design system).

**Critérios de aceitação:**

- Criação sem SKU → serviço gera `SPZ-000001` (e seguinte na sequência do utilizador).
- Criação com SKU manual → preservado tal como submetido (normalização existente: `upper`, prefixo `SPZ-` com ≥ 6 dígitos).
- SKU duplicado → rejeitado pelo serviço com flash `erro`.
- Edição com SKU em branco → SKU atual preservado (não gera um novo).
- A listagem e o detalhe mostram o SKU de cada variante.

**Testes:** SKU automático na criação (sequência), SKU manual preservado, SKU duplicado rejeitado, edição sem SKU preserva o atual, SPZ- com menos de 6 dígitos rejeitado, SKU > 40 caracteres rejeitado.

---

## Tarefa 5.4 — Criação em lote por combinação de tamanhos e cores

**Objetivo:** criar várias variantes de uma vez, combinando eixos de tamanhos e cores.

**Ficheiros:**

- `app/inventario/routes.py`: `GET/POST /produtos/<int:produto_id>/variantes/lote` (`variante_lote`).
- `app/templates/inventario/variante_lote.html`: template com `VarianteLoteForm` (FieldList `tamanhos` e `cores`, max 10 valores por eixo → até 100 combinações).

**Critérios de aceitação:**

- Formulário com eixos dinâmicos de tamanho e cor (até 10 cada); custo, preço, stock mínimo e unidade comuns a todas as combinações.
- **Contrato do `VarianteLoteForm` preservado:** eixos vazios são convertidos para `None` antes de chamar o serviço (o serviço já trata `None` como `[None]`), permitindo variantes sem tamanho e/ou cor. Não se rejeita automaticamente um eixo vazio.
- Cada combinação gera uma variante com SKU automático sequencial.
- Rejeita valores duplicados num eixo ou mais de 10 valores por eixo (validação existente do formulário/serviço).
- Criação atómica: ou todas as variantes são criadas ou nenhuma (transação do serviço).
- Flash com o número de variantes criadas; redireção para a listagem de variantes do produto.

**Testes:** lote 2×3 cria 6 variantes com SKUs sequenciais; valores comuns aplicados a todas; eixo vazio convertido para `None` (variante sem tamanho e/ou cor); >10 valores rejeitado; duplicados num eixo rejeitados; produto inexistente → 404; CSRF.

---

## Tarefa 5.5 — Consulta e arquivamento

**Objetivo:** arquivar variantes (quando têm histórico de movimentos) ou eliminá-las (sem histórico), e reactivar arquivadas.

**Ficheiros:**

- `app/inventario/routes.py`: `POST /variantes/<int:variante_id>/arquivar` (`variante_arquivar`) e `POST /variantes/<int:variante_id>/reactivar` (`variante_reactivar`).
- `app/templates/inventario/variantes.html`: botões de arquivar/reactivar (com confirmação via `onsubmit="return confirm(...)"`, padrão já usado em `categoria_eliminar`) e CSRF. Só renderizados porque estes endpoints agora existem.

**Critérios de aceitação:**

- Arquivar variante sem histórico → eliminada; com histórico → arquivada (serviço decide; a rota chama `eliminar_variante` e interpreta o `ResultadoEliminacao`).
- Reactivar variante arquivada de produto activo → restaurada; reactivar de produto arquivado/inactivo → erro.
- Arquivar/reactivar variante alheia → 404.
- Flash de sucesso adequado ao resultado; estado refletido imediatamente na listagem.
- Variante arquivada não pode ser editada (serviço já impede; rota apresenta erro se tentado).

**Testes:** arquivo sem histórico (eliminado), arquivo com histórico (arquivada), reactivação, reactivação com produto inactivo → erro, variante alheia → 404, flash correto, estado na listagem após arquivo.

---

## Tarefa 5.6 — Stock, custo e preço efetivo com indicação de herança

**Objetivo:** apresentar, para cada variante, o stock físico, o estado de stock, o custo efetivo e o preço efetivo, identificando claramente quando o valor é próprio da variante ou herdado do produto.

**Ficheiros:**

- `app/inventario/routes.py`: enriquecimento da listagem em lote com `obter_stocks_variantes` (uma consulta para todas as variantes) + `obter_produto` (uma consulta). Custo/preço efetivo calculados na rota a partir dos DTOs já obtidos: se `variante.custo`/`variante.preco` não é None → "Próprio"; senão se `produto.custo_padrao`/`produto.preco_padrao` não é None → "Herdado do produto"; senão → "Não definido". Não se chamam `custo_efectivo`/`preco_efectivo`/`obter_stock_variante`/`obter_estado_stock` por variante (evitar N+1 e não duplicar lógica de negócio nos serviços individuais, que permanecem para consulta unitária).
- `app/templates/inventario/variantes.html`: coluna de stock com badge de estado (`esgotado` / `stock_baixo` / `normal`), custo e preço efetivo com rótulo de origem.
- `app/static/css/pipe.css`: classes menores para badge de stock e etiqueta de origem (estilo dos existentes, sem alterar componentes globais).

**Critérios de aceitação:**

- Stock apresentado com 3 casas decimais; estado por cor/badge semântico.
- Custo/preço efetivo apresentados com 4/2 casas; rótulo de origem visível: "Próprio" (variante), "Herdado do produto" (produto), "Não definido" (nenhum dos dois).
- Quando variante define o próprio custo/preço, não mostra herança.
- Sem N+1: uma única consulta de stock para todas as variantes + uma consulta do produto.
- Testes de apresentação verificam a presença dos rótulos de origem no HTML renderizado.

**Testes:** variante com custo/preço próprio → rótulo "Próprio"; variante sem custo/preço, produto com → "Herdado do produto"; nem variante nem produto → "Não definido"; stock esgotado/baixo/normal com respetivos badges; ausência de N+1 (verificar número de consultas).

---

## Validação prevista (após aprovação da implementação)

1. `python3 -m pytest tests/test_inventario_variantes.py -q` (novos testes).
2. `python3 -m pytest tests/ -q` (suite completa para detetar regressões; as falhas conhecidas pré-existentes de `test_assistente_combustiveis.py` são esperadas).
3. `python3 -m py_compile app/inventario/routes.py` e `git diff --check`.
4. Revisão dos templates renderizados (navegação, flash, CSRF, ausência de ligações a rotas inexistentes).

---

## Notas

- A migration `99dac0140595` ainda não foi aplicada em produção; não é pré-requisito para implementação nem para testes (BD isolada). Fica para o deploy/produção, conforme `Estado_Atual.md`.
- Nenhum ficheiro de código será alterado até aprovação explícita deste plano.
