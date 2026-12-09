# Relatório técnico — PIPE Inventário, Tarefa 2

**Data:** 2026-12-08

**Âmbito:** camada de serviços e regras de negócio. Não foram criadas rotas, interface ou migrations.

## Implementação

Foi criada a camada independente de rotas em `app/inventario/services.py`. As funções públicas recebem sempre `user_id`, abrem uma sessão SQLAlchemy própria e devolvem DTOs imutáveis ou valores (`Decimal`/mapas de stock). As funções privadas recebem e reutilizam a sessão aberta pela operação pública. Os movimentos não têm operações de edição ou eliminação: essas chamadas lançam `MovimentoImutavel` e indicam que a correcção deve ser compensatória.

As excepções de domínio incluem `ValidacaoInventario`, `NaoEncontrado`, `RecursoEmUso`, `StockInsuficiente`, `ConflitoConcorrencia`, `IntegridadeInventario` e `MovimentoImutavel`. Erros SQLite de bloqueio são convertidos em `ConflitoConcorrencia`; as falhas de constraints são convertidas em `IntegridadeInventario`, sem depender do texto da mensagem da ORM.

### Categorias, produtos e variantes

- Categorias: criar, alterar, listar e eliminar; nomes são aparados, obrigatórios e duplicações por utilizador são detectadas sem distinção de maiúsculas/minúsculas. Uma categoria com produtos associados não é eliminada.
- Produtos: criar, editar, listar, arquivar, reactivar e eliminar. Referências de categoria e registos são sempre verificados com o `user_id` da operação. Custos e preços passam por validação decimal antes da escrita.
- Variantes: criar, editar e listar, com validação da propriedade do produto, SKU, valores monetários, stock mínimo e combinação produto/tamanho/cor, incluindo `NULL`.
- Uma variante sem movimentos pode ser eliminada. Com movimentos, é arquivada. Um produto sem histórico é eliminado juntamente com as suas variantes. Com histórico, é arquivado atomicamente com as variantes que ainda estavam activas.
- Reactivar um produto não reactiva as variantes. A reactivação individual exige que o produto esteja activo.

### SKU e lotes

Os SKUs automáticos usam `SPZ-000001` e são atribuídos dentro da mesma transacção que cria a variante. Todos os SKUs são aparados e convertidos para maiúsculas. O prefixo `SPZ-` é reservado independentemente da caixa: exige pelo menos seis algarismos, rejeita zero e rejeita números abaixo de `proximo_numero`. A entrada reservada é canonizada para remover zeros excedentes e, se avançar a sequência, a sequência passa atomicamente para número + 1. SKUs manuais fora do prefixo reservado continuam sujeitos a unicidade por utilizador.

A sequência nunca recua. Apagar variantes não apaga nem reduz a sequência; números reservados já consumidos não voltam a ser emitidos. A criação em lote valida os eixos, constrói o produto cartesiano e cria as variantes através da mesma sessão. Um erro a meio do lote reverte todas as variantes e reservas de SKU.

### Stock e concorrência

As mutações abrem uma sessão nova, enviam `BEGIN IMMEDIATE` antes da primeira leitura relevante, executam a operação e fazem um único commit. Qualquer excepção provoca rollback integral; a sessão é sempre fechada. Não há commits intermédios nem `SELECT FOR UPDATE`.

O timeout SQLite de cinco segundos foi configurado em `create_app()` através de `SQLALCHEMY_ENGINE_OPTIONS.connect_args.timeout`, exclusivamente para a engine principal Flask-SQLAlchemy. A engine separada de tarefas continua a ser criada e configurada por `app/tasks/models.py`; os testes confirmam engines distintas e as PRAGMAs próprias da engine de tarefas.

Uma saída ou ajuste descendente adquire o lock de escrita com `BEGIN IMMEDIATE` e só depois calcula o saldo. Assim, uma segunda operação concorrente espera pelo primeiro commit e consulta o saldo já actualizado. `SQLITE_BUSY`/`SQLITE_LOCKED` após o timeout é devolvido como `ConflitoConcorrencia`; não há retry automático. A validação do saldo e a inserção do movimento pertencem à mesma transacção.

O stock é calculado em grupo a partir das quantidades físicas inteiras: entradas e ajustes ascendentes somam; saídas e ajustes descendentes subtraem. Os resultados de `SUM` são convertidos uma única vez de milésimos inteiros para `Decimal`. Há consultas agregadas para várias variantes e produtos, além de listagens de stock baixo e esgotado.

## Ficheiros criados e modificados

**Criados:**

- `app/inventario/services.py`
- `tests/test_inventario_services.py`
- `RELATORIO_TAREFA2_INVENTARIO.md` (este relatório)

**Modificado:**

- `app/__init__.py` — configuração de timeout de cinco segundos na engine SQLite principal.

Os restantes ficheiros não rastreados que já existiam no workspace foram preservados. Não foram alterados modelos, migrations, rotas ou lógica de negócio de outros módulos.

## Testes e validação

Ambiente observado: Flask 3.1.3, Flask-SQLAlchemy 3.1.1, SQLAlchemy 2.1.9, Flask-Migrate 4.1.0 e SQLite 3.46.1.

| Execução | Resultado |
|---|---:|
| Baseline, antes das alterações (`pytest -q --disable-warnings`) | 1.101 aprovados, 28 falhados, 1 ignorado |
| Inventário: serviços, modelos, integridade e decimais | 57 aprovados |
| Suite completa final (`pytest -q --disable-warnings`) | 1.129 aprovados, 28 falhados, 1 ignorado |
| Compilação (`python3 -m py_compile ...`) | Aprovada |
| `git diff --check` | Sem erros |

Os testes novos verificam CRUD e isolamento por utilizador, SKU automático/manual e normalização, os quatro casos de tamanho/cor com `NULL`, lote atómico e rollback da sequência, eliminações/arquivo/reactivação, entradas/saídas/ajustes, saldo negativo, imutabilidade do histórico, herança de custo/preço, escala Decimal das agregações, concorrência de saídas e concorrência de geração de SKU. As corridas usam threads e ficheiros SQLite temporários; o teste de timeout verifica `busy_timeout=5000` na engine principal e que a engine de tarefas é independente.

### Falhas conhecidas da suite completa

As mesmas 28 falhas ocorreram na baseline e na suite final; não são regressões da Tarefa 2:

- 25 em `tests/test_assistente_combustiveis.py`: `RegistoFerramentaTests.test_nao_e_bloqueada_em_modo_consulta`; `SemConcelhosTests.test_concelhos_de_outro_utilizador_nao_sao_visiveis`; `FiltrosTests.test_combustivel_fora_do_universo_explica_os_disponiveis`, `test_filtro_de_combustivel_ignora_acentos_e_caixa`, `test_filtro_todos_equivale_a_sem_filtro`, `test_sem_argumentos_devolve_apenas_os_concelhos_do_utilizador`; `MaisBaratoTests.test_apenas_mais_barato_devolve_minimo_por_combustivel`; `LimiteTests.test_limite_abaixo_do_total_trunca_e_assinala`, `test_limite_acima_do_maximo_e_limitado`, `test_limite_invalido_cai_no_default`, `test_limite_trunca_e_assinala`; `PostosObsoletosTests.test_posto_com_dados_dgeg_antigos_nao_aparece`; `FrescuraTests.test_falha_na_recolha_e_reportada_ao_modelo`, `test_recolha_acompanha_a_resposta`; `ResumoGeralTests.test_resumo_inclui_combustiveis_quando_ha_concelhos`; e `FiltroPostoTests.test_combina_com_apenas_mais_barato`, `test_combina_com_filtro_de_combustivel`, `test_despachante_aceita_o_filtro`, `test_filtro_parcial_insensivel_a_acentos`, `test_filtro_por_marca_ignora_acentos_e_caixa`, `test_filtro_por_nome_do_posto`, `test_payload_por_registo_e_enxuto`, `test_posto_de_outro_concelho_nao_e_visivel`, `test_posto_em_branco_nao_filtra`, `test_posto_inexistente_lista_os_disponiveis`.
- 1 em `tests/test_convites_email.py::test_email_resumo_diario_usa_template_proprio_com_texto_escapado`.
- 2 em `tests/test_tasks_reservation.py`: `test_concorrencia_dois_processos_apenas_um_adquire` e `test_concorrencia_tres_processos_apenas_um_adquire`; ambas falham ao iniciar `multiprocessing.Manager()` porque o ambiente bloqueia a criação do socket Unix do forkserver (`PermissionError: Operation not permitted`).

Uma execução completa intermédia teve uma falha adicional fora do Inventário que não se repetiu: o resultado final voltou às mesmas 28 falhas da baseline. Não a classifico como regressão confirmada.

## Segurança e limites

Todos os testes do Inventário usam `create_app('testing')`, SQLite em memória ou ficheiros sob o directório temporário do pytest. Não foram executadas migrations, não foi aberta nem alterada a BD de produção, e não houve commit nem push. A suite mantém avisos de depreciação/ambiente já existentes.

Não foram implementadas rotas, formulários, templates, interface, migrations ou funcionalidades da Tarefa 3.
