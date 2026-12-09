# Auditoria técnica — Tarefa 2: Serviços do Inventário

**Data:** 2026-12-08
**Âmbito:** leitura e análise do código existente. Sem correcções, migrations, acesso à BD de produção, commit ou push.

## Resumo executivo

A implementação cobre a maior parte das regras de domínio pedidas e a suite específica disponível passou: **57 testes**. O uso de sessões independentes, `BEGIN IMMEDIATE`, rollback e fecho é coerente no fluxo inspeccionado. A sequência SKU é transaccional e não recua após commits; stock é calculado com inteiros escalados e convertido em `Decimal`.

**Conclusão: aprovar com ressalvas.** Há uma divergência de comportamento no SKU reservado igual ao valor actual da sequência (cenário 5): o código aceita esse SKU manual, embora a regra descrita no relatório diga que números abaixo da sequência são rejeitados e que o valor em `proximo_numero` deve ser tratado como o próximo número automático. A leitura literal do plano geral também pede sequência não reutilizável e transacções atómicas, que estão cumpridas. A cobertura de alguns limites de SKU é insuficiente e os testes de concorrência não provam, por si sós, que `BEGIN IMMEDIATE` foi emitido antes da leitura. A reconciliação da suite completa permanece inconclusiva por falta de outputs brutos e contradições entre relatórios.

Não foram encontrados defeitos confirmados de stock negativo concorrente, consumo persistente de sequência em rollback, isolamento por utilizador ou gestão da sessão nos caminhos auditados.

## Estado do repositório e fontes

- Branch `main`, `HEAD` em `ca6e425`, igual a `origin/main` segundo `git rev-list --left-right --count HEAD...@{u}`: `0 0`. A referência remota local estava disponível; não foi feito fetch.
- Alterações locais não pertencentes à Tarefa 2 foram preservadas. `app/__init__.py` tem 10 linhas adicionadas no working tree e existem vários relatórios, planos e artefactos não rastreados relativos a tarefas anteriores. `services.py`, `tests/test_inventario_services.py` e `RELATORIO_TAREFA2_INVENTARIO.md` também são não rastreados e aparentam pertencer à Tarefa 2; não foram assumidos como aprovados ou commitados.
- `Estado_Atual.md` e `CHANGELOG.md` ainda documentam a fundação da Tarefa 1, não a implementação da Tarefa 2.
- `PLANO_TAREFA2_INVENTARIO.md` não existe. Foi consultado `docs/superpowers/plans/2026-12-08-inventario.md`, o plano geral do Inventário, incluindo as secções de transacções, SKU, stock e testes. O relatório da Tarefa 2 foi comparado com o código, sem ser tratado como evidência.
- Não havia `qurl.sh`/`qurl` no `PATH` nem no workspace.

## Ficheiros e funções analisados

- `app/inventario/services.py`: `_nova_sessao`, `_codigo_sqlite`, `_eh_bloqueio`, `_escrever`, `_ler`, validações, CRUD de categorias/produtos/variantes, `_normalizar_sku`, criação em lote, agregação de stock, registo de movimentos, herança de custo/preço e funções de imutabilidade.
- `app/inventario/models.py`: constraints, FKs compostas, índices únicos parciais e tipos escalados.
- `app/inventario/types.py`: `DecimalEscalado.process_bind_param` e `process_result_value`.
- `app/inventario/__init__.py`, `app/__init__.py` e a alteração local à configuração de engine.
- `tests/test_inventario_services.py`, `tests/test_inventario_models.py`, `tests/test_inventario_integridade.py`, `tests/test_inventario_decimal.py`.
- `RELATORIO_TAREFA2_INVENTARIO.md`, `RELATORIO_TAREFA1_INVENTARIO.md`, `RELATORIO_REVISAO_TAREFA1_INVENTARIO.md`, `Estado_Atual.md`, `CHANGELOG.md` e o plano geral acima.

## Pontos confirmados

### Transacções e concorrência

- Cada operação pública de escrita delega em `_escrever` (`services.py:156-184`), que cria uma instância nova de `Session(bind=db.engine, expire_on_commit=False)` (`:133-135`). Não usa a `db.session` scoped do request.
- `sessao.execute(text('BEGIN IMMEDIATE'))` é a primeira operação na sessão (`:162`); `_escrever` não faz leituras antes dela. A execução pelo dialect SQLite do SQL explícito inicia a transacção física; a sessão SQLAlchemy fica em autobegin lógico e consegue fazer commit/rollback sem abrir uma segunda transacção. Os testes focados exercitam escrita normal e bloqueio.
- Há um único `sessao.commit()` no caminho de sucesso (`:164`). `OperationalError`, `IntegrityError` e restantes excepções fazem rollback; `sessao.close()` está em `finally`. Não foram encontrados commits/rollbacks nas operações internas. `criar_variantes_lote` chama `_criar_variante` repetidamente dentro da mesma sessão.
- O timeout de cinco segundos é definido antes de `db.init_app()` apenas quando a URI funcional é SQLite (`app/__init__.py:66-82`). A engine de tarefas é criada separadamente. O teste verifica o timeout da engine principal e que a engine de tarefas mantém as suas próprias PRAGMAs.
- `_codigo_sqlite` percorre erro, `orig` e `__cause__` e mascara o byte primário de códigos estendidos (`services.py:138-145`), identificando `SQLITE_BUSY` e `SQLITE_LOCKED`; há fallback pelas mensagens “database is locked/busy”. Ambos os tipos de erro do SQLAlchemy são convertidos em `ConflitoConcorrencia` quando aplicável.
- **Limite de prova:** o teste de timeout verifica um `SQLITE_BUSY` bloqueando outra ligação e obtém a excepção de domínio. Não existe teste direccionado ao ramo `SQLITE_LOCKED` nem a códigos estendidos. A inspecção do fluxo sustenta a lógica, mas estes códigos não foram injectados individualmente.

### SKU

- A primeira geração é `SPZ-000001`; cada chamada automática incrementa a linha de sequência dentro da transacção e a criação concorrente fica serializada por `BEGIN IMMEDIATE` (`services.py:454-462`).
- SKU manual com prefixo reservado é normalizado para maiúsculas, convertido para inteiro e canonizado para pelo menos seis algarismos (`:465-484`). Assim, minúsculas e zeros excedentes não contornam a comparação da sequência.
- SKU reservado com menos de seis algarismos é rejeitado pelo regex; zero é rejeitado; SKU manual fora de `SPZ-` é permitido, normalizado para maiúsculas e sujeito a unicidade por utilizador.
- A edição do SKU próprio retorna antes de consultar/incrementar a sequência (`:474-475`), e a verificação de colisão exclui a própria variante (`:583-588`). Colisões com outra variante são rejeitadas.
- A sequência não é apagada ao eliminar variantes. Falhas durante a criação de variante ou lote são revertidas pelo wrapper, incluindo alteração da sequência; o teste de lote confirma este rollback. Uma reserva confirmada não volta a ser emitida após eliminar a variante.
- As duas chamadas de criação concorrente usam um SQLite de ficheiro e funções que abrem sessões independentes. O teste de saídas também usa duas threads e verifica saldo/movimentos após ambas.

### Stock e movimentos

- Entradas, saídas e ajustes são validados em `_registar_movimento` (`services.py:776-800`). Quantidades passam por `_decimal(..., positivo=True)`, ajustes exigem `aumentar`/`diminuir`, e movimentos normais rejeitam sentido.
- Saldo é calculado com `CAST(quantidade AS INTEGER)`, `CASE` por tipo/sentido e `SUM`, convertendo o total inteiro uma única vez para `Decimal(...).scaleb(-3)` (`:667-685`). Não há `float` nem dados monetários no cálculo.
- Saída e ajuste descendente calculam saldo e inserem movimento dentro da mesma transacção de escrita (`:790-799`). Com `BEGIN IMMEDIATE`, duas saídas não podem validar o mesmo saldo obsoleto; o teste concorrente usa ficheiro SQLite e observa uma operação aceite e outra rejeitada, com saldo final correcto.
- Não existem operações de edição/eliminação de movimentos na API: ambas lançam `MovimentoImutavel` (`:847-852`). Movimentos são mantidos ao arquivar/eliminar produto ou variante com histórico.
- Gestão de stock exige produto e variante activos. Consultas de stock agregado incluem histórico por IDs pertencentes ao utilizador; listas de baixo/esgotado filtram variantes e produtos activos.

### CRUD e regras de negócio

- Leituras e escritas filtram por `user_id`; relações são verificadas por `_categoria`, `_produto`, `_variante`, e as FKs compostas dos modelos reforçam a propriedade cruzada na BD.
- Categorias duplicadas são verificadas com `casefold()` por utilizador (`services.py:264-270`); produto/categoria relacionados são validados antes da escrita.
- Combinações tamanho/cor verificam explicitamente `IS NULL` e há índices parciais persistentes cobrindo as quatro combinações de NULL (`models.py`).
- Variantes sem histórico são eliminadas; com histórico são arquivadas. Produto sem histórico elimina variantes e produto; com histórico arquiva produto e variantes activas. A reactivação individual exige produto activo.
- Custo/preço da variante permanecem `None` quando herdados; `custo_efectivo`/`preco_efectivo` devolvem valor e origem (`services.py:833-844`). A herança é dinâmica, por consulta ao produto.
- Valores financeiros/quantidades rejeitam `float`, `bool`, não finitos, precisão excessiva e negativos; o tipo persiste inteiros escalados. Há validação no serviço e constraints na BD.

## Problemas encontrados

### Médio — SKU reservado igual ao próximo número é aceite manualmente

Em `_normalizar_sku` (`app/inventario/services.py:476-484`), a condição rejeita `numero == 0` ou `numero < proximo`, mas aceita `numero == proximo` e avança a sequência. Isto não provoca reutilização: reserva o próximo número válido, tal como faria a geração automática. Contudo, a regra solicitada para auditoria distingue o “SKU manual reservado igual à sequência” e o relatório afirma que a rejeição se aplica a números inferiores à sequência, sem especificar igualdade. O plano descreve a sequência como o próximo número e não define explicitamente se a igualdade manual é permitida. Portanto, é uma divergência/decisão de negócio que precisa de ser explicitada, não uma quebra de unicidade nem risco de reuso. O teste actual não cobre este limite.

## Cenários solicitados sem cobertura adequada

- **SKU:** teste cobre primeiro SKU e salto manual para 10, mas não geração de vários automáticos consecutivos sem salto; não cobre explicitamente SKU reservado com zeros excedentes, com menos de seis algarismos, SKU reservado igual à sequência, edição mantendo SKU reservado próprio ou colisão por edição. Há teste de SKU manual único e da protecção contra número inferior/zero.
- **Concorrência de SKU:** `test_sku_automatico_concorrente_nao_duplica` usa tamanhos `P` e `M`, portanto não cai em colisão de combinação; usa sessão de serviço independente por thread e BD em ficheiro. Porém, não sincroniza as threads antes da chamada nem detecta a ausência de `BEGIN IMMEDIATE` de forma determinística: uma implementação serializada por outra razão também passaria. O código actual tem `BEGIN IMMEDIATE`, confirmado por leitura; o teste não é uma prova isolada dessa propriedade.
- **Concorrência de stock:** também usa ficheiro e contexto de aplicação por thread. O `sleep` antes da consulta força sobreposição, mas falta uma barreira explícita para assegurar que ambas chegaram ao ponto crítico. Pode passar com outra serialização correcta; não confirma a instrução SQL em si.
- **Atomicidade:** lote falha por combinação duplicada e testa rollback de sequência; não injeta falha de commit/constraint após várias inserções nem verifica rollback para cada classe de excepção.
- **Movimentos arquivados:** testes cobrem histórico mantido após arquivo; falta verificar directamente todas as tentativas de movimento sobre variante arquivada e consultas históricas depois do arquivo.
- **Validação decimal:** há testes de ida/volta, float, precisão e negativo nos tipos, e validações de serviço para alguns campos. Não há matriz completa de tipos inválidos/limites para cada campo público, incluindo `NaN`/infinito como `Decimal` e datas/nota com tipos inválidos.
- `tests/test_inventario_services.py` não testa directamente que cada mutação usa sessão distinta, exactamente um commit, rollback por qualquer excepção ou fecho de sessão; estes pontos foram confirmados por leitura do wrapper.

## Diferenças face ao plano geral

- O plano geral prevê `_executar_com_lock_escrita` com `db.session`, rollback prévio e `begin()` antes do SQL. A implementação usa uma sessão ORM independente, recém-criada e sem leituras prévias, e executa directamente `BEGIN IMMEDIATE`. O padrão é diferente, mas adequado ao fluxo observado e evita estado de sessão HTTP anterior.
- O plano menciona `SELECT ... FOR UPDATE`; a implementação não usa essa cláusula. Em SQLite, o lock de escrita de `BEGIN IMMEDIATE` serializa os escritores antes das leituras, pelo que a propriedade é obtida sem essa cláusula.
- A matriz do plano geral previa serviços em tarefas posteriores (T3/T4), mas a divisão efectiva entregue inclui serviços core e lote na Tarefa 2. Não é uma divergência funcional contra o âmbito pedido nesta auditoria.
- CSV, preview público de SKU, rotas, formulários e interface são fases posteriores do plano e não são considerados omissões da Tarefa 2.

## Reconciliação dos resultados da suite

O relatório Tarefa 2 refere baseline **1.101/28/1** e final **1.129/28/1**. A revisão correctiva da Tarefa 1 regista, para a execução final anterior, **1.100/29/1**, incluindo uma falha adicional observada em `tests/test_tasks_executor.py::test_timeout_na_ultima_tentativa_e_falha`; também descreve limitações de socket nos testes de processos. A baseline de Tarefa 1 documentada noutro relatório era 1.072/28/1, após o que foram adicionados testes.

Não foram encontrados logs brutos, JUnit XML ou output integral da execução completa. Assim, não é possível determinar se a diferença 1.100→1.101 resulta de um teste novo, ambiente, execução flutuante ou correcção intermédia. O relatório Tarefa 2 afirma que as mesmas 28 falhas ocorreram na baseline e final, mas não reconcilia a falha adicional do executor documentada anteriormente. A lista das 28 falhas Tarefa 2 coincide com 25 de Combustíveis, uma de Convites e duas de reservation; não se pode confirmar que essas foram exactamente as 28 falhas de cada corrida sem os outputs. Não assumi que fossem todas iguais.

Foi executado nesta auditoria apenas:

```text
python3 -m pytest -q --disable-warnings \
  tests/test_inventario_services.py tests/test_inventario_models.py \
  tests/test_inventario_integridade.py tests/test_inventario_decimal.py
57 passed, 479 warnings in 11.61s
```

Não foi repetida a suite completa, porque o objectivo era auditar evidência existente e os relatórios anteriores não preservaram os logs necessários. Não foram executadas migrations nem acedida a BD de produção.

## Conclusão

**Aprovar com ressalvas.** A implementação transaccional, geração não reutilizável de SKU, cálculo de stock e regras CRUD verificadas são coerentes e os testes específicos passam. Antes da aprovação final da Tarefa 2, clarificar/documentar o comportamento intencional de SKU manual igual a `proximo_numero` e reconhecer as lacunas de cobertura identificadas. A divergência dos totais da suite completa deve permanecer marcada como inconclusiva até existir output bruto comparável; não há evidência suficiente para a atribuir a regressão da Tarefa 2.

Não foi feita qualquer correcção ou implementação nesta auditoria. `qurl.sh` não estava disponível, pelo que o relatório fica no repositório, sem URL público.
