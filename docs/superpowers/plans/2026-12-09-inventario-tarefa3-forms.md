# PIPE — Plano de Implementação: Formulários WTForms do Inventário

> **Para execução por agentes:** usar `superpowers:executing-plans` ou `superpowers:subagent-driven-development` para implementar o plano tarefa a tarefa. Os passos usam caixas de verificação (`- [ ]`).

**Objectivo:** Criar `app/inventario/forms.py` com os cinco formulários do Inventário, validando no servidor os dados e limites definidos sem substituir as validações dos serviços.

**Arquitectura:** Os formulários WTForms convertem dados HTTP em tipos adequados, sobretudo `Decimal`, e validam formato, obrigatoriedade, escolhas e precisão. Não fazem consultas à BD nem chamam serviços; propriedade, unicidade e regras de domínio continuam nos serviços. A protecção CSRF usa `FlaskForm` e a extensão global já inicializada pela aplicação.

**Tecnologias:** Flask-WTF 1.2.1, WTForms 3.1.2, `Decimal`, pytest e fixtures de aplicação de `tests/conftest.py`.

**Especificação:** `docs/superpowers/plans/2026-12-08-inventario.md` (regras de domínio e interface do Inventário), complementada pelo âmbito desta Tarefa 3 aprovado pelo utilizador. O código actual em `app/inventario/models.py`, `types.py` e `services.py` é a referência de implementação.

## Restrições globais

- Criar apenas `app/inventario/forms.py` e `tests/test_inventario_forms.py`.
- Não alterar serviços, modelos, migrations, rotas, templates, CSS, JavaScript nem configuração.
- Usar `FlaskForm`, preservando CSRF pelos mecanismos existentes.
- Usar `DecimalField` e manter os valores como `Decimal`; nunca converter valores monetários ou quantidades para `float`.
- Custos: máximo de 4 casas decimais; preços: máximo de 2; quantidades e stock mínimo: máximo de 3.
- Custos, preços e stock mínimo são não negativos; quantidade de movimento é estritamente positiva.
- `sentido` é obrigatório para `ajuste`; para `entrada` e `saida`, deve ser normalizado para `None`, mesmo que o cliente envie um valor.
- Motivos válidos: `compra`, `venda`, `producao`, `perda`, `contagem`, `outro`.
- Não duplicar nos formulários validações de domínio já efectuadas pelos serviços (por exemplo, categoria pertencente ao utilizador, SKU já usado, combinações de variante duplicadas ou saldo disponível).
- Os testes usam `create_app('testing')`, SQLite em memória e as fixtures/padrões existentes; nenhum teste usa a BD de produção.
- Não executar migrations, não iniciar a Tarefa 4, não fazer commit ou push como parte da implementação antes da aprovação do relatório final, conforme o fluxo do projecto.

## Foco de revisão

- Precisão decimal excessiva não pode ser arredondada silenciosamente por `DecimalField`; testar o limite exacto e uma casa a mais em cada escala.
- Valores `NaN`, infinitos, malformados, negativos e `float` directo não podem chegar aos serviços como valores válidos.
- Um `sentido` submetido em entrada/saída tem de ser ignorado, e não causar erro nem produzir um movimento incoerente.
- Campos opcionais vazios têm de resultar em `None` (ou no default documentado), preservando a herança de custo/preço e a variante base sem eixos.
- `FieldList` dos eixos deve transportar várias entradas sem converter listas para texto separado por vírgulas nem perder valores.
- CSRF estará desactivado por omissão em `TestingConfig`; o teste de CSRF tem de o activar explicitamente e distinguir token válido de ausente/inválido.

---

## Mapa de ficheiros e interfaces

### Ficheiros

- Criar `app/inventario/forms.py`: `CategoriaForm`, `ProdutoForm`, `VarianteForm`, `MovimentoForm` e `VarianteLoteForm`, todos derivados de `FlaskForm`.
- Criar `tests/test_inventario_forms.py`: testes de validação dos formulários sob `create_app('testing')`.

### Contratos dos formulários

- Comprimentos confirmados em `app/inventario/models.py`: categoria `nome` 100; produto `nome` 200; variante `sku` 40, `tamanho` 50, `cor` 50 e `unidade` 10. Os limites dos formulários devem coincidir com estes limites SQLAlchemy: nenhum valor de texto com mais caracteres pode validar. Os valores 64/128/32/32/8 indicados na revisão não correspondem às colunas actuais no disco.
- `CategoriaForm`: `nome` obrigatório, texto limpo, comprimento entre 1 e 100 caracteres. A duplicação sem distinção entre maiúsculas/minúsculas fica no serviço `criar_categoria`/`editar_categoria`.
- `ProdutoForm`: `nome` obrigatório (1–200), `categoria_id` inteiro opcional e positivo quando preenchido, `descricao` opcional, `custo_padrao` opcional com escala 4 e `preco_padrao` opcional com escala 2. A propriedade da categoria é validada pelo serviço.
- `VarianteForm`: `sku` opcional (máximo 40; vazio convertido para `None`), `tamanho` e `cor` opcionais (máximo 50 cada), `custo` opcional com escala 4, `preco` opcional com escala 2, `stock_minimo` não negativo com escala 3 e default `Decimal('0.000')`, `unidade` obrigatória (1–10; default `un`). O `produto_id` é contexto da rota e não integra o formulário.
- Na criação de variante, SKU vazio (`None`) é passado a `criar_variante(..., sku=None)` para geração automática. Na edição, SKU vazio **não** é passado a `editar_variante`: omitir a chave `sku` em `**campos` preserva o SKU actual. Só um SKU não vazio submetido é passado como alteração. Isto evita que o tratamento de `None` em `_normalizar_sku` gere um novo SKU e avance a sequência.
- `MovimentoForm`: `tipo` obrigatório (`entrada`, `saida`, `ajuste`), `sentido` opcional (`aumentar`, `diminuir`) com validação condicional, `quantidade` obrigatória e positiva com escala 3, `motivo` obrigatório com as seis escolhas permitidas, `nota` opcional e `data_movimento` opcional como `DateTimeLocalField(format='%Y-%m-%dT%H:%M')`. A coluna actual é `DateTime`, não nula, com default `datetime.utcnow`; os três serviços de registo aceitam `data_movimento=None` e usam `datetime.utcnow()` quando omitida. Portanto, o formulário mantém `None` quando vazia e a rota passa `data_movimento=form.data_movimento.data` ao serviço, que aplica o default UTC actual. Uma data submetida é um `datetime` sem fuso e é passada sem conversão, conforme o contrato actual. `data_criacao` é outro campo, preenchido pelo modelo, e não faz parte deste formulário. O `variante_id` é contexto da rota. Entrada/saída normalizam `sentido.data` para `None`.
- `VarianteLoteForm`: `tamanhos` e `cores` como `FieldList(StringField(...), min_entries=0)`, com entradas até 50 caracteres e no máximo 10 valores por eixo (até 100 combinações no produto cartesiano); sem entradas, cada eixo é convertido para `None` ao mapear para a interface de serviço, que cria a variante base por omissão. O serviço actual valida listas não vazias e duplicados, mas **não** limita o número de elementos nem o total de variantes. O formulário deve rejeitar explicitamente mais de 10 entradas por eixo e não depender de truncagem por `FieldList(max_entries=...)`. Custos, preços, stock mínimo e unidade seguem as escalas e defaults de `VarianteForm`. O mapeamento conserva listas (`list[str | None]`) e não cria uma representação CSV.
- Os nomes monetários do formulário seguem directamente os modelos e serviços existentes: `preco_padrao` em produto e `preco` em variante. As funções públicas são `criar_produto(..., preco_padrao=...)`, `editar_produto(..., **campos)` (aceita a chave `preco_padrao`), `criar_variante(..., preco=...)` e `editar_variante(..., **campos)` (aceita a chave `preco`). Não existe `preco_venda_padrao` nem `preco_venda` no contrato actual, pelo que não se introduz mapeamento de preço.
- Exemplo de mapeamento futuro: `services.criar_produto(user_id, nome=form.nome.data, categoria_id=form.categoria_id.data, descricao=form.descricao.data, custo_padrao=form.custo_padrao.data, preco_padrao=form.preco_padrao.data)`. Para edição de variante, construir `campos = {'custo': form.custo.data, 'preco': form.preco.data, ...}` e acrescentar `campos['sku'] = form.sku.data` apenas quando `form.sku.data` não for vazio; depois chamar `services.editar_variante(user_id, variante_id, **campos)`.
- Campos decimais usarão `DecimalField(places=...)` para apresentação, mais validadores que confirmam `Decimal.is_finite()`, não negatividade quando aplicável e que o valor já está exactamente na escala permitida. `places` no WTForms não rejeita nem arredonda o valor submetido; a validação de precisão não pode quantizar/substituir o dado.
- Os formulários não obtêm nem pré-preenchem o próximo SKU: `services.py` não expõe uma operação pública de preview. Não chamar funções privadas nem consumir um número reservado para mera apresentação. A geração automática já ocorre em `criar_variante(..., sku=None)` e `criar_variantes_lote(...)`.

### Desfasamento de numeração no plano geral

A tabela de fases de `docs/superpowers/plans/2026-12-08-inventario.md` chama “Forms (WTForms)” à Tarefa 2 e “Services Core” à Tarefa 3. A sequência efectivamente concluída e aprovada no projecto identifica a Tarefa 2 como Serviços; este plano segue o pedido actual e identifica os formulários como Tarefa 3. O âmbito técnico (formulários dependem dos modelos e antecedem rotas) mantém-se, sem alterar o histórico aprovado.

## Tarefa 1: Categorias e produtos

**Ficheiros:**

- Criar `tests/test_inventario_forms.py`.
- Criar `app/inventario/forms.py`.

**Interfaces:**

- `CategoriaForm(FlaskForm)`: `nome: StringField`.
- `ProdutoForm(FlaskForm)`: `nome`, `categoria_id`, `descricao`, `custo_padrao`, `preco_padrao`.
- Não consultar `InventarioCategoria` nem chamar `services.py` durante `validate()`.

- [ ] **Passo 1: escrever testes falhados para categoria e produto.** Cobrir campo obrigatório e espaços em branco; nomes de categoria e produto com exactamente 100/200 caracteres e com 101/201 (aceitar/rejeitar, respectivamente); categoria opcional e inválida como inteiro; descrição opcional; valores decimais vazios, válidos, malformados, `NaN`, infinitos, negativos, no limite exacto de casas e com uma casa adicional para custo (4) e preço (2). Confirmar que os campos monetários válidos são instâncias de `Decimal`.
- [ ] **Passo 2: executar os testes focados e confirmar falha inicial.**

  Executar: `pytest -q tests/test_inventario_forms.py`

  Esperado antes da implementação: falha por ausência de `forms.py`/classes.
- [ ] **Passo 3: implementar validadores decimais privados e `CategoriaForm`/`ProdutoForm` em `app/inventario/forms.py`.** Os validadores devem rejeitar escalas excessivas sem arredondamento, não finitos e valores negativos; `Optional()` deve preservar `None`. Nomes devem ser limpos antes de verificar comprimento e obrigatoriedade.
- [ ] **Passo 4: executar os testes de categoria e produto.**

  Executar: `pytest -q tests/test_inventario_forms.py -k 'categoria or produto'`

  Esperado: PASS, sem conversão para `float`.

## Tarefa 2: Variante individual e lote

**Ficheiros:**

- Modificar `app/inventario/forms.py`.
- Modificar `tests/test_inventario_forms.py`.

**Interfaces:**

- `VarianteForm(FlaskForm)`: `sku`, `tamanho`, `cor`, `custo`, `preco`, `stock_minimo`, `unidade`.
- `VarianteLoteForm(FlaskForm)`: `tamanhos` e `cores` (`FieldList`, até 10 entradas válidas cada), `custo`, `preco`, `stock_minimo`, `unidade`.
- A rota futura passa ao serviço os dados validados e trata campos vazios conforme os contratos acima; o formulário não atribui SKU.

- [ ] **Passo 1: escrever testes falhados para variante individual e lote.** Cobrir SKU com exactamente 40/41 caracteres, tamanho e cor com exactamente 50/51, unidade com exactamente 10/11, aceitando/rejeitando respectivamente; campos vazios/opcionais e SKU vazio convertido para `None`; tamanhos/cores do lote com exactamente 50/51 por entrada; até 10 entradas por eixo aceites e 11 rejeitadas, evitando ultrapassar 100 combinações; herança representada por custos/preços vazios (`None`); escalas monetárias e stock mínimo; valores no limite exacto de casas e uma casa adicional; negativos e `NaN`/infinitos. Cobrir duas ou mais entradas por eixo e eixos vazios que mapeiam para `None`, sem perder nem colapsar a lista.
- [ ] **Passo 2: executar os testes focados e confirmar falha inicial.**

  Executar: `pytest -q tests/test_inventario_forms.py -k 'variante or lote'`

  Esperado antes da implementação: falha por classes/campos ausentes.
- [ ] **Passo 3: implementar `VarianteForm` e `VarianteLoteForm`.** Aplicar os validadores de escala partilhados; definir comprimentos máximos exactamente conforme as colunas (`sku=40`, `tamanho=50`, `cor=50`, `unidade=10`); normalizar campos textuais vazios para `None`; não fazer validação de SKU existente nem de combinações produto/tamanho/cor, pois essas regras pertencem aos serviços.
- [ ] **Passo 4: executar os testes de variante e lote.**

  Executar: `pytest -q tests/test_inventario_forms.py -k 'variante or lote'`

  Esperado: PASS; as listas preservam os eixos ordenados recebidos e os decimais continuam `Decimal`.

## Tarefa 3: Movimentos, sentido condicional e CSRF

**Ficheiros:**

- Modificar `app/inventario/forms.py`.
- Modificar `tests/test_inventario_forms.py`.

**Interfaces:**

- `MovimentoForm(FlaskForm)`: `tipo`, `sentido`, `quantidade`, `motivo`, `nota`, `data_movimento`.
- O serviço futuro permanece responsável por validar estado da variante, disponibilidade de stock e persistência; o formulário só valida a estrutura da submissão.

- [ ] **Passo 1: escrever testes falhados para movimentos e CSRF.** Testar os três tipos permitidos e tipo inválido; `sentido` obrigatório para ajuste e escolhas válidas; sentido removido para entrada/saída mesmo quando foi submetido; quantidade obrigatória, positiva, finita e com escala máxima de 3, incluindo valor no limite e uma casa adicional, `NaN`, infinitos e valor negativo; seis motivos permitidos e motivo inválido; nota opcional; `data_movimento` válido convertido em `datetime`, formato inválido rejeitado e campo vazio convertido em `None`. Confirmar que o mapeamento passa esse `None` ao serviço, cujo comportamento esperado é aplicar `datetime.utcnow()`, sem confundir com `data_criacao`. Com `WTF_CSRF_ENABLED=True`, testar geração/aceitação de token e rejeição de token ausente ou inválido segundo o padrão Flask-WTF existente.
- [ ] **Passo 2: executar os testes focados e confirmar falha inicial.**

  Executar: `pytest -q tests/test_inventario_forms.py -k 'movimento or csrf'`

  Esperado antes da implementação: falha por classe/validação ausente.
- [ ] **Passo 3: implementar `MovimentoForm` e a validação condicional de `sentido`.** Usar `DateTimeLocalField(format='%Y-%m-%dT%H:%M')` com `Optional()` e sem default no formulário; o vazio produz `None`, passado como `data_movimento` ao serviço, que usa a hora UTC actual. Usar choices estáticas correspondentes ao contrato actual dos serviços/modelo. Em `validate_sentido`, aceitar `None` apenas quando tipo é entrada/saída e limpar qualquer valor aí submetido; em ajuste, exigir uma das duas escolhas válidas.
- [ ] **Passo 4: executar os testes focados de movimento e CSRF.**

  Executar: `pytest -q tests/test_inventario_forms.py -k 'movimento or csrf'`

  Esperado: PASS; token activo é validado e os cenários inválidos não passam.

## Tarefa 4: Revisão integrada e verificação final

**Ficheiros:**

- Rever `app/inventario/forms.py` e `tests/test_inventario_forms.py`.

- [ ] **Passo 1: executar toda a cobertura nova e os testes existentes do Inventário.**

  Executar: `pytest -q tests/test_inventario_forms.py tests/test_inventario_models.py tests/test_inventario_integridade.py tests/test_inventario_decimal.py tests/test_inventario_services.py`

  Esperado: PASS; registar separadamente avisos e falhas preexistentes, se houver.
- [ ] **Passo 2: rever tipos, imports, CSRF e limites.** Confirmar que os cinco formulários derivam de `FlaskForm`; nenhum campo monetário/quantidade produz `float`; nenhuma regra de propriedade, unicidade ou stock foi duplicada; entradas decimais excessivas são rejeitadas e não arredondadas; e nenhum SKU é reservado para preview.
- [ ] **Passo 3: verificar `git diff --check` e o diff final.** Confirmar que só `app/inventario/forms.py` e `tests/test_inventario_forms.py` foram alterados durante a implementação, preservando todos os ficheiros locais preexistentes. Não incluir alterações do utilizador.
- [ ] **Passo 4: apresentar relatório de implementação e aguardar aprovação explícita.** Só depois da aprovação seguir o fluxo de documentação, commit e push definido em `AGENTS.md`.

## Cobertura de requisitos

- Obrigatoriedade e comprimentos: `CategoriaForm`, `ProdutoForm`, `VarianteForm` e cada entrada dos eixos do lote.
- Testar valores exactos e um carácter acima dos limites dos seis campos textuais limitados: categoria, produto, SKU, tamanho, cor e unidade; tamanho/cor são também verificados em cada entrada de lote.
- `data_movimento` é opcional no formulário, validada como data/hora local sem fuso; vazio delega o timestamp actual ao serviço. `data_criacao` permanece gerida pelo modelo.
- Valores monetários e quantidades: validadores `Decimal`, limites de sinal e precisão por escala.
- Tipo/sentido condicional, motivos permitidos e campos opcionais: `MovimentoForm`.
- Eixos de lote: `FieldList` independente para tamanhos e cores, até 10 valores em cada eixo e 100 combinações; o serviço só valida listas não vazias e duplicados, pelo que o limite é aplicado pelo formulário.
- CSRF: todos os formulários herdam de `FlaskForm`; teste explícito com CSRF activado apesar de `TestingConfig` o desactivar por omissão.
- SKU automático: nenhum preview nos formulários; serviço gera SKU quando chamado com `sku=None`.
- Propriedade e regras de negócio: mantidas nos serviços, sem acesso à BD durante validação do formulário.

## Fora do âmbito desta tarefa

- Rotas, templates, chamadas a serviços, pré-visualização de SKU, validação de propriedade via choices carregadas da BD, JavaScript para acrescentar eixos dinamicamente, migrations, exportação CSV e qualquer trabalho da Tarefa 4.
