# PIPE — Plano da Fase 3 do redesign do Inventário: Stock global e correção de quantidades

**Data:** 2026-12-13
**Estado:** **APROVADO** (incluindo a revisão técnica da Tarefa 3.5 — comparação e gravação atómicas no serviço). Implementação **não iniciada**: aguarda ordem explícita de arranque.
**Restrições:** sem alterações ao esquema da base de dados, sem migrations, sem alterações a `models.py`; única alteração a `services.py` é a adição mínima justificada na T3.5 (revista); sem funcionalidades fora desta fase, sem commit/push/deploy nesta fase.

## Princípio geral

Tudo se constrói sobre o que já existe e está testado:

- Pesquisa/isolamento: `listar_produtos`, `listar_variantes`, `obter_stocks_variantes` (em lote, sem N+1).
- Estados: `listar_esgotadas` (stock = 0) e `listar_stock_baixo` (stock > 0 e ≤ stock mínimo).
- Correcção: `registar_ajuste(..., sentido, motivo='contagem')` — o serviço já valida stock nunca negativo dentro de `BEGIN IMMEDIATE` e os movimentos são imutáveis.
- **Alteração mínima a `services.py` (justificada na T3.5):** uma nova função `corrigir_stock_para()` que compara o stock esperado e grava o ajuste **na mesma transacção**. Sem ela, a comparação feita na rota e a chamada a `registar_ajuste()` (que abre a sua própria transacção) deixam uma janela entre verificar e gravar onde outra operação pode alterar o stock — exactamente o defeito apontado na revisão. Nenhuma alteração de esquema; `registar_ajuste` público fica intocado.
- O helper de pesquisa da Fase 2 (`_pesquisa_operacao`, em `app/inventario/routes.py`) é extraído para uma função partilhada, para Receber/Entregar e Stock pesquisarem exactamente da mesma maneira (nome, código, tamanho, cor; sem acentos/pontuação).

Sem justificação técnica para migration: filtros e correcção são apenas leituras compostas e um `registar_ajuste` existente.

---

## Tarefa 3.1 — Pesquisa partilhada + rota de stock (leitura)

**Ficheiros:** `app/inventario/routes.py` (só este, nesta tarefa).

- Extrair de `_pesquisa_operacao` uma função `_opcoes_correspondentes(termo)` → lista de `(produto, variante, stock)` activos do utilizador, filtrada por nome/código/tamanho/cor com a normalização actual. Receber/Entregar passam a usá-la (os testes da Fase 2 são a rede de segurança desta refatoração interna).
- Nova rota `GET /inventario/stock` (login + módulo activo, como as restantes) com `?q=` e `?filtro=`, devolvendo para cada opção: nome do produto, opção (tamanho · cor), quantidade formatada, unidade e estado em palavras.

**Critérios de aceitação**

- `/inventario/stock` responde 200 a utilizador com módulo; 302→login a anónimo; 403 sem módulo activo.
- Pesquisa sem `q` mostra todas as opções activas; com `q`, só as correspondentes; opções de outros utilizadores e arquivadas nunca aparecem.
- A quantidade vem de `obter_stocks_variantes` em lote (uma consulta para a lista).

## Tarefa 3.2 — Filtros simples e estados

**Ficheiros:** `app/inventario/routes.py`, `app/templates/inventario/stock.html` *(novo)*, `app/static/css/pipe.css`.

- Filtros por chips/links GET: **Todos · Com stock · Stock baixo · Esgotados**, codificados `todos|com-stock|baixo|esgotados`; valor inválido → 400 (padrão já usado nas listagens).
- Semântica (a mesma dos serviços): *Esgotados* stock = 0; *Stock baixo* 0 < stock ≤ stock mínimo; *Com stock* stock > 0 (inclui baixos); *Todos* sem filtro. Nota de borda: com stock mínimo = 0 nada é “baixo” — comportamento actual dos serviços, mantido.
- Cada linha mostra a quantidade em grande e o estado: “Temos 12”, “Quase a acabar (2)”, “Em falta”.
- Ordenação: produto (A–Z), depois opção — determinística entre páginas.

**Critérios de aceitação**

- Contagens de cada filtro correctas num cenário misto (normal/baixo/esgotado/mínimo 0) criado via serviços nos testes.
- `filtro` inválido → 400; filtros e `q` combinam (pesquisa dentro do filtro).

## Tarefa 3.3 — Acções directas a partir do stock

**Ficheiros:** `app/templates/inventario/stock.html`, `app/templates/inventario/_navegacao.html`, `app/templates/inventario/inicio.html`, `app/static/css/pipe.css`.

- Cada linha tem **Receber · Entregar · Corrigir quantidade** (52px, empilhados no telemóvel, em linha no desktop).
- Sem stock: o botão Entregar é omitido (não há o que entregar); Receber e Corrigir mantêm-se.
- Cartão “Consultar stock” do início passa a apontar para `/inventario/stock`; navegação diária ganha “Stock” entre Início e Produtos, com secção activa correcta também a partir das páginas de operação/correcção.

**Critérios de aceitação**

- Os três destinos existem e abrem as páginas certas da Fase 2 / nova correcção.
- Linha esgotada não mostra Entregar; navegação marca “Stock” como activa em `/inventario/stock`.

## Tarefa 3.4 — Corrigir: ecrã “Quantas unidades contaste?”

**Ficheiros:** `app/inventario/routes.py`, `app/templates/inventario/correcao_form.html` *(novo)*, `app/inventario/forms.py`, `app/static/css/pipe.css`.

- `GET /inventario/corrigir/<variante_id>`: mostra artigo e “Temos registado **X**”; pergunta única **«Quantas unidades contaste?»** com campo grande e botões −/+ (reutiliza os controlos da Fase 2), permitindo **0** (3 casas decimais, ≥ 0 — novo `CorrecaoForm` em `forms.py` com o validador decimal existente, mas aceitando zero). Artigo arquivado/alheio: mesmo tratamento da Fase 2 (aviso + redirect / 404).
- Submeter (passo 1, sem gravar) mostra a confirmação calculada — **apresentação apenas**; estes valores não são confiados ao gravar:
  - contaste **>** registado → “Faltam registar **+N**. Passamos a ter Y.”
  - contaste **<** registado → “Sobram registadas **N**. Passamos a ter Y.”
  - contaste **=** registado → sem token de confirmação nem gravação: mensagem imediata “Já estava correcto — nada foi alterado.”
- Emissão da confirmação (requisito 3 da revisão): o passo 1 **não** devolve campos editáveis com stock/contagem. Emite um único campo oculto `token`, assinado com a chave da aplicação (`itsdangerous.TimestampSigner`, já disponível via Flask; validade 600s), contendo `{utilizador, variante, stock_esperado, quantidade_contada, iat}`. O ecrã de confirmação identifica inequivocamente o stock de referência: “Tínhamos registado **X** quando preparaste esta correcção. Contaste **Y**.” Valores antigos, expirados ou manipulados no cliente não são aceites no passo 2.

**Critérios de aceitação**

- Nenhum movimento é criado no passo 1 (verificado por `obter_stock_variante`/`listar_movimentos` nos testes).
- Quantidade negativa, vazia ou não numérica é recusada com erro junto ao campo; 0 é aceite.

## Tarefa 3.5 — Gravar a correcção: comparação e gravação atómicas (REVISTA)

**Ficheiros:** `app/inventario/services.py` *(alteração mínima, ver justificativa)*, `app/inventario/routes.py`, `app/templates/inventario/correcao_confirmar.html`, `app/templates/inventario/correcao_resultado.html` *(novos)*, `tests/test_inventario_correcao.py`.

### Justificação da alteração a `services.py`

Ler o stock na rota e chamar depois `registar_ajuste()` são **duas transacções separadas**: entre a leitura e a gravação, outra operação pode alterar o stock e o ajuste calculado produzir um stock final diferente do contado (requisito 4). A única forma de fechar essa janela sem alterar o esquema é a comparação `stock_actual == stock_esperado` acontecer **dentro da mesma transacção** que grava o movimento. Para isso:

- Nova excepção `StockAlterado(ErroInventario)` — o stock mudou face ao da pré-visualização.
- Nova função pública `corrigir_stock_para(user_id, variante_id, quantidade_contada, stock_esperado)` executada via `_escrever()` existente (sessão própria + `BEGIN IMMEDIATE` + commit único/rollback). Dentro dessa transacção, por esta ordem:
  1. resolve variante/produto do utilizador (isolamento e 404 como nas restantes funções);
  2. lê o stock **da mesma sessão** com `_stock_variantes(sessao, ...)` — precedido do ponto de sincronização já existente `_esperar_antes_da_consulta_stock()`, para os testes de corrida determinísticos;
  3. se `stock_actual != stock_esperado` → levanta `StockAlterado` **sem escrever nada** (o `_escrever` faz rollback);
  4. calcula `diferença = contada − stock_actual`; se zero, devolve resultado sem movimento (defesa em profundidade — a rota nem emite token neste caso);
  5. grava o ajuste na **mesma sessão** através do núcleo privado `_registar_movimento` (`tipo=ajuste`, `sentido` conforme o sinal, `quantidade=|diferença|`, `motivo='contagem'`) — nunca chama o `registar_ajuste` público, que abriria outra transacção;
  6. devolve um pequeno DTO `ResultadoCorrecao(stock_anterior, quantidade_contada, movimento)` para o ecrã de resultado.
- `registar_ajuste`, `_registar_movimento` e todas as outras funções públicas mantêm-se **intocados**; nenhuma coluna/constraint é alterada (sem migration).

Como o `BEGIN IMMEDIATE` serializa as escritas SQLite, duas correcções/movimentos concorrentes não se intercalam dentro da comparação+gravação: o segundo a entrar lê o stock já actualizado pelo primeiro, falha a comparação e é rejeitado — nunca produz um stock final intermédio errado (requisito 4).

### Rota de confirmação

- `POST /inventario/corrigir/<id>/confirmar` (CSRF + rate-limit 10/min) recebe **apenas o `token`**. A rota verifica a assinatura e a validade (600s) com `TimestampSigner`, confirma utilizador/variante do payload e só então chama `corrigir_stock_para(user_id, variante_id, contada_do_token, esperado_do_token)`. Nenhum valor de stock/contagem vindo do cliente para além do token assinado é aceite (requisito 3); token inválido/expirado ⇒ aviso simples e regresso ao formulário.
- `StockAlterado` ⇒ **nenhum ajuste gravado**: a rota mostra uma **nova pré-visualização** (stock actual relido, nova diferença, novo token) exigindo nova confirmação (requisito 2). Se entretanto o stock passou a igualar a contagem, a nova pré-visualização é o caso “já estava correcto”, também sem movimento.
- `StockInsuficiente`/`ConflitoConcorrencia`/`ValidacaoInventario` ⇒ mensagem simples, regresso ao formulário; nunca 500 nem stock negativo.
- Resultado: “Corrigido: contaste Y, tínhamos X. Agora temos Y.” (valores do DTO do serviço, não do cliente) + **Voltar ao stock** / **Corrigir outro artigo**. O histórico mostra o ajuste com motivo Contagem, sem editar o passado.

**Critérios de aceitação**

- Após gravar, `obter_stock_variante` == quantidade contada nos três casos (+, −, contagem 0 desde stock positivo).
- O movimento criado é `tipo=ajuste`, `motivo=contagem`, `sentido` correcto, quantidade = |diferença| (verificado via `listar_movimentos`); em igualdade, nenhum movimento.
- Chamada directa ao serviço com `stock_esperado` desactualizado levanta `StockAlterado` e não escreve movimento nem altera o stock.
- Token adulterado, expirado, de outro utilizador ou com variante trocada é recusado sem gravar.
- **Concorrência entre a última verificação e a gravação (requisito 5):** teste com base em ficheiro e duas threads (padrão de `test_saida_concorrente_serializa_e_consulta_saldo_actualizado`): duas correcções concorrentes com o mesmo `stock_esperado` e contagens diferentes ⇒ exactamente uma grava, a outra levanta `StockAlterado`, há **um único** movimento de ajuste e o stock final é exactamente a contagem da vencedora. Complemento determinístico: alterar o stock entre o passo 1 (token) e o confirmar ⇒ resposta é nova pré-visualização, zero movimentos novos; confirmar essa acerta no valor contado.

## Tarefa 3.6 — Testes, suite completa e fecho

**Ficheiros:** `tests/test_inventario_stock.py` *(novo)*, `tests/test_inventario_correcao.py` *(novo; rotas + serviço atómico, incluindo o teste concorrente com base em ficheiro)*; actualização de `Estado_Atual.md`/`CHANGELOG.md` apenas após aprovação do relatório (regra do projecto).

Matriz de testes por tarefa (escritos antes do código, RED→GREEN como nas fases anteriores):

| Área | Casos |
|---|---|
| Permissões | anónimo→login (stock, corrigir); sem módulo→403; corrigir artigo alheio→404; pesquisa nunca expõe artigos alheios/arquivados |
| Filtros/estados | cada filtro com cenário normal/baixo/esgotado/mínimo 0; filtro inválido→400; `q`+filtro combinados; quantidade e estado visíveis no HTML |
| Cálculo da correcção | diferença positiva, negativa, igualdade (sem movimento), contagem 0, quantidades fraccionárias (3 casas) |
| Gravação/consistência | stock final == contagem; movimento `ajuste/contagem` com sentido e quantidade certos; soma de movimentos == stock (invariante existente) |
| Validação | quantidade vazia/negativa/não numérica não grava; artigo arquivado não corrige |
| Concorrência/atomicidade | `stock_esperado` desactualizado ⇒ `StockAlterado`, zero movimentos; duas correcções concorrentes (threads, BD ficheiro) com o mesmo esperado ⇒ uma grava, outra `StockAlterado`, stock final = contagem da vencedora; stock alterado entre preview e confirmar ⇒ nova pré-visualização sem gravar; token adulterado/expirado/alheio recusado |
| Regressão | suite completa do Inventário (366 actuais + novos) verde; `py_compile` + `git diff --check` |

**Critérios de aceitação da fase**

1. Stock global pesquisável por nome/código/tamanho/cor, com os 4 filtros e quantidade em destaque.
2. Receber/Entregar/Corrigir acessíveis em um toque a partir de cada linha.
3. Correcção responde à pergunta “Quantas unidades contaste?”, calcula a diferença sozinha e grava um ajuste `contagem` imutável — nunca edita movimentos.
4. Igualdade não cria movimento; negativos impossíveis; comparação do stock esperado e gravação do ajuste são atómicas na mesma transacção do serviço — stock alterado entre preview e confirmar produz nova pré-visualização sem gravar, e duas correcções concorrentes nunca deixam stock final diferente da contagem vencedora.
5. Zero migrations e zero alterações a `models.py`; única alteração a `services.py` é a adição justificada em 3.5 (`corrigir_stock_para` + `StockAlterado`), sem tocar nas funções existentes; suite do Inventário verde.

## Riscos e mitigações

- **Refactor da pesquisa da Fase 2** (T3.1): risco de regressão em Receber/Entregar — mitigado pelos 16 testes existentes, que correm antes/depois.
- **Corrida preview→confirmar** (a mais real): leitura+comparação+gravação dentro da mesma transacção `BEGIN IMMEDIATE` em `corrigir_stock_para` (T3.5) — a versão anterior (ler na rota, gravar depois em `registar_ajuste`) deixava a janela entre verificar e gravar e foi **revogada nesta revisão**; teste concorrente com threads cobre a alteração entre a última verificação e a gravação. Risco residual assumido: a serialização depende do bloqueio SQLite já usado em todo o módulo (timeout 5s → `ConflitoConcorrencia` com aviso simples).
- **Semântica de “stock baixo” com mínimo 0**: nada aparece como baixo — é o comportamento actual dos serviços; fica anotado no relatório, não se inventa um limiar novo sem decisão do utilizador.
- **Unidade ≠ “un”**: a pergunta mantém «Quantas unidades contaste?» e o ecrã acrescenta a unidade do artigo quando diferente, para não induzir erro em artigos a peso/litros.
- **Rollback**: tudo aditivo (rotas/templates novos + hrefs); reverter = repor dois hrefs e remover rotas novas, sem tocar em dados.

## Registo de aprovação

- Estrutura geral aprovada; revisão técnica exigida e incorporada na Tarefa 3.5 (atomicidade, token assinado, testes de concorrência entre a última verificação e a gravação) e nos consequentes ajustes às Tarefas 3.4/3.6, critérios da fase e riscos.
- Versão revista aprovada. Ficheiro actualizado e implementação em espera por ordem explícita.

## Ordem de execução proposta

3.1 → 3.2/3.3 → 3.4 → 3.5 → 3.6, cada uma com RED→GREEN e uma única análise intermédia no fim. Plano aprovado na íntegra (versão revista da T3.5 incluída); a implementação só começa com ordem explícita do utilizador.
