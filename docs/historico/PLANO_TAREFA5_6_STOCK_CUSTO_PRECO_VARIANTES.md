# Plano — Tarefa 5.6: Stock, Custo e Preço Efetivos das Variantes

**Objetivo:** consolidar a apresentação de informação operacional na listagem de variantes (stock, estado, custo efetivo, preço efetivo), garantindo desempenho sem N+1, formatação correta e cobertura de testes.

**Estado atual (já implementado, Tarefas 5.1–5.5):**

- Rota `variantes_listagem` enriquece cada variante com:
  - stock via `obter_stocks_variantes()` (uma consulta para todas as variantes — sem N+1)
  - estado do stock: `esgotado` (0), `stock_baigo` (<= stock_minimo), `normal`
  - custo efetivo: `variante.custo` se definido, senão `produto.custo_padrao`, senão `None`
  - preço efetivo: `variante.preco` se definido, senão `produto.preco_padrao`, senão `None`
  - origem: `variante` / `produto` / `None`
- Template `variantes.html` apresenta:
  - stock com 3 casas decimais + unidade
  - custo com 4 casas decimais + €
  - preço com 2 casas decimais + €
  - etiqueta "Próprio" / "Herdado" / "—" com tooltip
  - variantes arquivadas mostram "Reactivar" em vez de "Editar"/"Arquivar"
- Serviços reutilizados: `obter_stocks_variantes()`, `custo_efectivo()`, `preco_efectivo()`, `obter_estado_stock()`, `listar_variantes()`

---

## Ficheiros a alterar

| Ficheiro | Alteração prevista |
|----------|-------------------|
| `tests/test_inventario_variantes.py` | Acrescentar testes de stock mínimo zero, precisão decimal/formatação, contagem de consultas (sem N+1), variantes arquivadas com stock/custo/preço. |
| `app/static/css/pipe.css` | Apenas se necessário para legibilidade em ecrãs pequenos (ajuste de tabela). Não é esperado alteração estrutural. |

**Não previstos:** alterações a `app/inventario/routes.py`, `app/inventario/services.py`, `app/inventario/models.py`, templates HTML — a lógica já está implementada e reutiliza serviços existentes.

---

## Serviços e funções a reutilizar

| Serviço/Função | Uso na listagem |
|----------------|-----------------|
| `services.listar_variantes(user_id, produto_id, incluir_arquivadas=True)` | Obtém todas as variantes do produto (incluindo arquivadas para o filtro "todos"). |
| `services.obter_stocks_variantes(user_id, variante_ids)` | Uma única consulta para o stock de todas as variantes (evita N+1). |
| `services.custo_efectivo(user_id, variante_id)` | Valor efetivo de custo + origem (variante/produto). |
| `services.preco_efectivo(user_id, variante_id)` | Valor efetivo de preço + origem (variante/produto). |
| `services.obter_estado_stock(user_id, variante_id)` | Estado: esgotado/stock_baixo/normal. |
| `services.obter_produto(user_id, produto_id)` | Valida isolamento e existência do produto (404 se alheio/inexistente). |

---

## Estratégia de testes

Testes a acrescentar em `tests/test_inventario_variantes.py`:

1. **Stock normal, baixo e esgotado** (já existe: `test_listagem_variantes_stock_esgotado_baixo_normal`) — manter.
2. **Stock mínimo igual a zero** — variante com `stock_minimo=0` e stock > 0 → estado `normal`; stock = 0 → `esgotado`.
3. **Custo e preço próprios** (já existe parcialmente: `test_listagem_variantes_apresenta_dados`, `test_listagem_variantes_origem_custo_e_preco`) — manter e reforçar com verificação de origem "Próprio".
4. **Custo e preço herdados** — variante sem custo/preço, produto com padrão → apresenta valores do produto com origem "Herdado".
5. **Valores não definidos** — variante e produto sem custo/preço → apresenta "Não definido".
6. **Precisão decimal e formatação** — stock 3 casas (`{:.3f}`), custo 4 casas (`{:.4f}`), preço 2 casas (`{:.2f}`), símbolo €. Testar valores como `0`, `12.5` e `1234.5678` para garantir casas decimais fixas (ex.: `0,000`, `12,5000`, `1234,5678` com separador de casas decimais correto e casas fixas, sem notação científica nem casas truncadas).
7. **Ausência de consultas N+1** — contar queries SQL durante o carregamento da listagem com diferentes quantidades de variantes (por exemplo, 1, 10 e 50 variantes no mesmo produto). O número de consultas deve ser constante e independente do número de variantes (idealmente ≤ 4: produto, variantes, stocks, e possivelmente validação de existência). Usar fixture de captura de queries do SQLAlchemy ou mecanismo equivalente (`assertNumQueries`-like). Verificar que não há uma consulta individual por variante.
8. **Variantes ativas e arquivadas** (já existe: `test_listagem_variantes_estado_activos_e_arquivados`) — manter, reforçando que arquivadas mostram stock/custo/preço corretamente.

---

## Desempenho — contagem de consultas

Para carregar a listagem de variantes de um produto são necessárias:

1. Consulta ao produto (`obter_produto`).
2. Consulta às variantes (`listar_variantes`).
3. Consulta aos stocks de todas as variantes de uma só vez (`obter_stocks_variantes` — usa `IN` com todos os IDs).

Total: **3 consultas** (ou 4 se incluir a validação de existência separada), independentemente do número de variantes. **Não** deve haver uma consulta por variante.

---

## Riscos e possíveis problemas

| Risco | Mitigação |
|-------|-----------|
| Consultas N+1 se `custo_efectivo`/`preco_efectivo` forem chamadas por variante na rota | A rota já calcula tudo em Python a partir dos objetos carregados; não chama serviços por variante. Manter assim. |
| Stock mínimo zero a ser tratado como "sem mínimo" | O serviço trata `stock_minimo=0` como valor válido; `stock <= 0` → esgotado apenas se stock for 0. |
| Variantes arquivadas não mostrarem stock/custo/preço | A rota inclui `incluir_arquivadas=True` e apresenta os dados independentemente do estado. |
| Formatação em contexto português | Usar `€` e casas decimais fixas; não usar separadores de milhares que dependam de locale. |

---

## Critérios objetivos de aceitação

- [ ] A listagem apresenta o stock de cada variante com 3 casas decimais e unidade.
- [ ] O estado do stock é "Esgotado" (stock = 0), "Stock Baixo" (stock <= stock_minimo e stock > 0) ou "Normal" (caso contrário).
- [ ] O custo efetivo apresenta o valor próprio da variante se definido, senão o padrão do produto, senão "Não definido".
- [ ] O preço efetivo apresenta o valor próprio da variante se definido, senão o padrão do produto, senão "Não definido".
- [ ] A origem é identificada: "Próprio" (variante) ou "Herdado" (produto), ou "—" (não definido).
- [ ] Custo com 4 casas decimais, preço com 2 casas decimais, stock com 3 casas decimais, incluindo valores como `0`, `12.5` e `1234.5678` (casas fixas, sem truncamento nem notação científica).
- [ ] O carregamento da listagem faz um número fixo e independente da quantidade de variantes (sem N+1), verificado com 1, 10 e 50 variantes.
- [ ] Variantes arquivadas apresentam stock/custo/preço corretamente e mostram a ação "Reactivar".
- [ ] Todos os testes existentes continuam a passar (sem regressões).
- [ ] `git diff --check` limpo; `py_compile` OK.
- [ ] Sem commit, push, migration ou deploy.

---

## Entrega

Guardar este plano em `PLANO_TAREFA5_6_STOCK_CUSTO_PRECO_VARIANTES.md` na pasta raiz do projeto `pipe`. Não implementar nada nesta etapa — apresentar para revisão e aguardar aprovação.