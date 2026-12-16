# Relatório — Tarefa 5.1: Listagem de Variantes porProduto

**Estado:** implementado e validado.  
**Âmbito:** apenas listagem, navegação e testes. Sem criação, edição nem arquivo (Tarefas 5.2–5.5 pendentes).

---

## Ficheiros alterados

| Ficheiro | Alteração |
|----------|-----------|
| `app/inventario/routes.py` | Adicionada `from decimal import Decimal`; nova rota `GET /produtos/<int:produto_id>/variantes` (endpoint `variantes_listagem`). |
| `app/templates/inventario/variantes.html` | Novo template: listagem de variantes com tabela (SKU, tamanho, cor, stock, estado, custo efetivo, preço efetivo + origem), filtro de estado, estados vazio/sem resultados. |
| `app/templates/inventario/_navegacao.html` | "Produtos" destacado também quando `request.endpoint == 'inventario.variantes_listagem'`. |
| `app/templates/inventario/produto_detalhe.html` | Adicionada ligação "Gerir variantes" para `inventario.variantes_listagem` (primeira da lista de ações). |
| `app/static/css/pipe.css` | Regras para `.inventario-variantes-tabela-wrap`, `.inventario-variantes-tabela`, `.inventario-estado-stock` (esgotado/stock_baixo/normal) e `.inventario-origem-valor`. |
| `tests/test_inventario_variantes.py` | Novo ficheiro de testes (12 testes). |

---

## Detalhe da implementação

### Rota `variantes_listagem`

- `@login_required` + `before_request` do blueprint (módulo `inventario` ativo).
- Valida o produto com `services.obter_produto(current_user.id, produto_id)` → 404 se inexistente ou alheio.
- Lista variantes com `services.listar_variantes(user_id, produto_id=..., incluir_arquivadas=True)`.
- Filtro de estado por query param `estado` (`todos`/`activos`/`arquivados`), inválido → 400.
- **Sem N+1:**
  - `services.obter_stocks_variantes(user_id, variante_ids)` — uma consulta para todas as variantes.
  - `services.obter_produto` — uma consulta para o produto (já feita na validação).
  - Custo/preço efetivo calculados na rota a partir dos DTOs já obtidos:
    - Variante tem valor → "Próprio".
    - Senão, produto tem valor → "Herdado do produto".
    - Senão → "Não definido".
  - Estado de stock calculado na rota a partir do stock e `stock_minimo` da variante: `0` → esgotado; `<= stock_minimo` → stock baixo; senão normal.
- **Não** apresenta ligações para editar/arquivar/reactivar (endpoints ainda inexistentes — Tarefas 5.2 e 5.5).

### Template

- Tabela responsiva com scroll horizontal em ecrãs estreitos.
- Badge de estado de stock com cor semântica (esgotado/baixo/normal).
- Rótulo de origem do custo e preço (Próprio / Herdado / —).
- Filtro de estado preservado na URL ao submeter.
- Ligação "Voltar ao produto" para `produto_detalhe`.

---

## Testes (`tests/test_inventario_variantes.py`)

12 testes, todos a passar:

| Teste | O que valida |
|-------|-------------|
| `test_listagem_variantes_exige_login` | Sem login → redirect para login. |
| `test_listagem_variantes_exige_modulo_activo` | Módulo inativo → 403. |
| `test_listagem_variantes_produto_inexistente_devolve_404` | Produto inexistente → 404. |
| `test_listagem_variantes_produto_alheio_devolve_404` | Produto de outro utilizador → 404. |
| `test_listagem_variantes_sem_variantes_mostra_estado_vazio` | Produto sem variantes → mensagem de vazio. |
| `test_listagem_variantes_apresenta_dados` | Renderiza SKU, tamanho, cor, unidade, custo/preço próprio e herdado, rótulo "Próprio"/"Herdado". |
| `test_listagem_variantes_estado_activos_e_arquivados` | Filtro `todos`/`activos`/`arquivados` isola corretamente. |
| `test_listagem_variantes_estado_invalido_devolve_400` | Estado inválido → 400. |
| `test_listagem_variantes_isolamento_por_utilizador` | Só variantes do próprio utilizador/produto. |
| `test_listagem_variantes_stock_esgotado_baixo_normal` | Estados de stock: esgotado, stock baixo, normal. |
| `test_listagem_variantes_origem_custo_e_preco` | Custo/preço: próprio, herdado do produto, não definido. |
| `test_listagem_variantes_nao_apresenta_ligacoes_a_endpoints_inexistentes` | Sem ligações a editar/arquivar/reactivar (endpoints ainda inexistentes). |

**Nota:** o total de 13 casos resulta de 12 funções de teste, das quais `test_listagem_variantes_exige_modulo_activo` é parametrizada com os valores `None` e `False` (2 casos), somando 13 casos no total.

---

## Resultados de validação

- `python3 -m py_compile app/inventario/routes.py` — OK.
- `git diff --check` — limpo.
- `pytest tests/test_inventario_variantes.py -q` — **13 passed**.
- `pytest tests/test_inventario_*.py -q` (suite do Inventário) — **220 passed**, sem regressões.

---

## Limitações / por validar

- A migration `99dac0140595` (fundação do Inventário) **não está aplicada em produção** e não é pré-requisito para esta tarefa (testes usam BD isolada). Fica para o procedimento de deploy documentado em `Estado_Atual.md`.
- Não foram implementadas ainda: criação/edição de variante (5.2), SKU automático/manual (5.3), lote (5.4), arquivo/reactivar (5.5). A listagem não apresenta ligações para essas ações por estarem por implementar.
- Não houve validação visual interativa (sem navegador disponível no ambiente).

---

## Publicação

Tentativa de upload para qurl.sh com `curl -T`.
