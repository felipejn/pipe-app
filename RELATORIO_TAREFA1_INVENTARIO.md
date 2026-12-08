# Relatório de implementação — Inventário, Tarefa 1

**Data:** 2026-12-08
**Âmbito:** fundação de dados, modelos, integridade, migração e testes.
**Estado:** implementação concluída para revisão; não houve commit nem push.

## Resultado

Criado o pacote `app/inventario/` com as quatro entidades funcionais e a tabela técnica da sequência SKU. As relações entre entidades usam FKs compostas com `user_id`, impedindo associação cruzada entre utilizadores na base de dados. A engine SQLite principal activa `PRAGMA foreign_keys=ON` em cada ligação.

Os custos são inteiros escalados por 10.000, os preços por 100 e quantidades/stock mínimo por 1.000. A camada Python expõe `Decimal`; o tipo rejeita `float`, booleanos, valores não finitos, precisão excessiva e negativos nos campos não negativos. As colunas físicas são `INTEGER`.

## Ficheiros criados

- `app/inventario/__init__.py`
- `app/inventario/models.py`
- `app/inventario/types.py`
- `migrations/versions/99dac0140595_adiciona_modelos_de_inventario.py`
- `tests/test_inventario_models.py`
- `tests/test_inventario_integridade.py`
- `tests/test_inventario_decimal.py`
- `RELATORIO_TAREFA1_INVENTARIO.md` (este relatório)

## Ficheiros existentes alterados

- `app/__init__.py`: listener SQLite para foreign keys e import da metadata dos modelos Inventário para migrações.

Os restantes ficheiros não versionados já existentes foram preservados. Não foram alterados serviços, rotas ou interface.

## Estrutura e integridade

Tabelas criadas: `inventario_categoria`, `inventario_produto`, `inventario_variante`, `inventario_movimento` e `inventario_sku_sequencia`.

- Categoria: unicidade de `(nome, user_id)` e chave única `(id, user_id)`.
- Produto: categoria opcional por FK composta `(categoria_id, user_id)`; custos/preços não negativos; chave `(id, user_id)`.
- Variante: SKU único por utilizador; FK composta para produto; custo/preço/stock mínimo não negativos. Quatro índices únicos parciais cobrem tamanho/cor preenchidos ou NULL, sempre por utilizador e produto.
- Movimento: FK composta para variante; quantidade positiva; tipo e motivo enumerados; sentido NULL em entrada/saída e obrigatório como aumentar/diminuir em ajuste.
- Sequência SKU: `user_id` como PK/FK e `CHECK (proximo_numero > 0)`.
- Não foram declaradas cascatas de eliminação.

## Migração

Revisão `99dac0140595`, dependente de `b87e31c4f026`; a baseline existente não foi alterada. O autogenerate foi feito apenas depois de confirmar `SQLALCHEMY_DATABASE_URI=sqlite:///:memory:` no modo de teste, e a migração foi executada numa BD isolada em `/tmp/pipe-inventario-migrate-GmOF4q.db`.

Resultado: upgrade para a nova revisão, downgrade para `b87e31c4f026`, novo upgrade e confirmação de `99dac0140595 (head)`, todos concluídos. A revisão foi revista manualmente para declarar colunas físicas `sa.Integer()` e incluir constraints/indexes e downgrade coerente.

## Precisão decimal

| Campo | Escala | Armazenamento |
|---|---:|---|
| custo / custo_padrao | 4 casas | inteiro × 10.000 |
| preco / preco_padrao | 2 casas | inteiro × 100 |
| quantidade / stock_minimo | 3 casas | inteiro × 1.000 |

Os testes confirmam valores recuperados exactamente, inteiro físico no SQLite (incluindo `1.2345` guardado como `12345`) e rejeição de floats sem conversão para Decimal.

## Testes

**Baseline anterior:** 1.072 passaram, 28 falharam, 1 ignorado. As falhas eram 25 em Combustíveis, uma em `test_convites_email` e duas em concorrência/processos por `PermissionError` ao abrir socket UNIX no sandbox.

**Novos testes:** `pytest -q tests/test_inventario_models.py tests/test_inventario_integridade.py tests/test_inventario_decimal.py` — **28 passaram**.

**Suite completa após alteração:** 1.086 passaram, 42 falharam, 1 ignorado. As 25 falhas de Combustíveis, a falha de Convites e as duas falhas de concorrência já existiam na baseline. As 14 adicionais são falhas de integridade: doze testes em `test_tasks_euromilhoes.py` inserem jogos com `user_id=1` sem inserir o utilizador correspondente, e duas falhas de concorrência mantêm a restrição de sockets do ambiente. A activação global de foreign keys torna inválidas essas linhas órfãs legadas. Não foram alterados testes ou módulos fora do âmbito para contornar a integridade solicitada.

`git diff --check` passou. A suite em Python 3.14.4 mostrou avisos existentes de `datetime.utcnow`, Query.get e cache do pytest sem permissões de escrita.

## Ambiente, segurança e limitações

- Versões instaladas: Flask 3.1.3, Flask-SQLAlchemy 3.1.1, SQLAlchemy 2.1.9 e Flask-Migrate 4.1.0; pytest 8.4.2.
- A branch indicada é `main` com upstream `origin/main`, mas não foi possível actualizar/verificar o remoto: `git fetch` falhou por `.git/FETCH_HEAD` só de leitura.
- Nenhuma migração foi executada na BD de produção; a configuração e o caminho usados para o ciclo foram explicitamente temporários.
- Não houve commit nem push.
- `qurl.sh`/`qurl` não estão instalados nem disponíveis no PATH; também não existe ferramenta de partilha equivalente nesta sessão. Assim, o relatório está guardado localmente, mas não foi possível gerar URL directo.
- Deploy requer `git pull` e execução da migração Flask-Migrate (`flask db upgrade`) no ambiente de deploy, após backup validado da BD; não basta `git pull`.

## Revisão pendente

As alterações estão prontas para revisão. Não foram actualizados `Estado_Atual.md` nem `CHANGELOG.md`, nem criado commit/push; aguardam a aprovação explícita do relatório conforme as instruções do repositório. A Tarefa 1 pára aqui.
