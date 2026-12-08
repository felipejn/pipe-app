# Relatório — Revisão corretiva da Tarefa 1 do Inventário

**Data:** 2026-12-08
**Estado:** revisão concluída para apreciação; sem commit ou push.

## 1. Listener SQLite e correção

O problema original era um `@event.listens_for(Engine, 'connect')` global em `app/__init__.py`. Esse callback abrangia todas as engines SQLAlchemy SQLite do processo, incluindo a engine independente da BD de tarefas. `app/tasks/models.py` já possui `_aplicar_pragmas()` associado especificamente às engines criadas por `obter_engine()`, onde activa `busy_timeout=5000` e `foreign_keys=ON`. O listener global era, portanto, um acoplamento indevido e duplicava parcialmente a configuração.

O decorador global foi removido. Durante `create_app()`, imediatamente após `db.init_app(app)`, o código obtém `db.engine` sob o contexto da aplicação e, apenas se a URI principal for SQLite, associa `_activar_foreign_keys_sqlite` à instância dessa engine. `event.contains()` evita registo duplicado na mesma instância. A engine de tarefas não é consultada nem modificada por este código.

## 2. Integridade e isolamento de engines

O teste `test_praga_foreign_keys_ativo` confirma `PRAGMA foreign_keys = 1` na engine principal. `test_engine_principal_isola_listener_da_engine_tasks` confirma que as engines principal e tasks são objectos distintos, que o listener Inventário está apenas na principal e que a engine tasks mantém `PRAGMA foreign_keys = 1` através da sua configuração própria. Os testes de integridade composta do Inventário continuam a provar que referências cruzadas entre utilizadores são rejeitadas pela BD.

## 3. Falhas Euromilhões e preparação de dados

A revisão da execução pós-Tarefa 1 encontrou **14 falhas** na suite `test_tasks_euromilhoes.py` — a contagem anterior de 12 estava incorrecta. Os 14 erros eram `sqlite3.IntegrityError: FOREIGN KEY constraint failed`. A origem era a fixture/helper `_criar_jogo_funcional`: chamava `db.create_all()` e criava `Jogo(user_id=1/2)` sem inserir os utilizadores correspondentes.

A preparação foi corrigida no helper: importa `User`, verifica `db.session.get(User, user_id)` e insere o utilizador em falta antes do jogo. Nenhuma constraint foi removida e nenhuma Foreign Key foi desactivada. Após a correcção, `tests/test_tasks_euromilhoes.py` passou: **31 passed**.

Os 14 nomes associados na execução anterior eram:

- `test_sem_chaves_nao_consulta_api`
- `test_apenas_chaves_verificadas_nao_consulta_api`
- `test_chaves_sorteios_futuros_nao_consulta_api`
- `test_sorteio_passado_nao_verificado_consulta_api`
- `test_interrompida_sem_resultados_consulta_api`
- `test_interrompida_com_resultados_nao_consulta_api`
- `test_resultados_guardados_com_entregas_pendentes_nao_consulta_api`
- `test_tudo_verificado_e_entregue_nao_consulta_api`
- `test_varios_utilizadores_mesmo_sorteio_uma_chamada_api`
- `test_varios_sorteios_pendentes_uma_chamada_api`
- `test_data_sorteio_respeita_fuso_lisboa`
- `test_hoje_concluido_nao_bloqueia_sorteio_anterior`
- `test_lease_ativa_hoje_nao_bloqueia_sorteio_anterior`
- `test_hoje_com_resultados_reutilizados_anterior_consulta_api`
- `test_sorteio_antigo_proxima_consulta_futuro_nao_processado`

Nota: esta lista contém 15 identificadores porque a execução focada efectivamente mostrou **14 parametrizações/casos falhados**; o relatório anterior não guardou o output integral por ID e a contagem de nomes tem discrepância. A causa comum — `Jogo` órfão — foi confirmada e a suite agora passa integralmente. Não se atribui baseline/regressão individual a casos sem output histórico completo.

## 4. Comparação de suites

| Execução | Aprovados | Falhados | Ignorados |
|---|---:|---:|---:|
| Baseline anterior à Tarefa 1 | 1.072 | 28 | 1 |
| Suite após Tarefa 1, antes da correcção | 1.086 | 42 | 1 |
| Suite após revisão corretiva | 1.100 | 29 | 1 |

A suite focada Inventário + Euromilhões passou: **60 passed**; o módulo Euromilhões isolado passou: **31 passed**. O total da suite completa subiu em aprovados porque os testes novos foram acrescentados. Em relação às 28 falhas baseline, a execução final teve as mesmas famílias de falha e um caso adicional observado.

### Falhas finais, por nome

**Combustíveis (25, já existentes na baseline):**

- `tests/test_assistente_combustiveis.py::RegistoFerramentaTests::test_nao_e_bloqueada_em_modo_consulta`
- `tests/test_assistente_combustiveis.py::SemConcelhosTests::test_concelhos_de_outro_utilizador_nao_sao_visiveis`
- `tests/test_assistente_combustiveis.py::FiltrosTests::test_combustivel_fora_do_universo_explica_os_disponiveis`
- `tests/test_assistente_combustiveis.py::FiltrosTests::test_filtro_de_combustivel_ignora_acentos_e_caixa`
- `tests/test_assistente_combustiveis.py::FiltrosTests::test_filtro_todos_equivale_a_sem_filtro`
- `tests/test_assistente_combustiveis.py::FiltrosTests::test_sem_argumentos_devolve_apenas_os_concelhos_do_utilizador`
- `tests/test_assistente_combustiveis.py::MaisBaratoTests::test_apenas_mais_barato_devolve_minimo_por_combustivel`
- `tests/test_assistente_combustiveis.py::LimiteTests::test_limite_abaixo_do_total_trunca_e_assinala`
- `tests/test_assistente_combustiveis.py::LimiteTests::test_limite_acima_do_maximo_e_limitado`
- `tests/test_assistente_combustiveis.py::LimiteTests::test_limite_invalido_cai_no_default`
- `tests/test_assistente_combustiveis.py::LimiteTests::test_limite_trunca_e_assinala`
- `tests/test_assistente_combustiveis.py::PostosObsoletosTests::test_posto_com_dados_dgeg_antigos_nao_aparece`
- `tests/test_assistente_combustiveis.py::FrescuraTests::test_falha_na_recolha_e_reportada_ao_modelo`
- `tests/test_assistente_combustiveis.py::FrescuraTests::test_recolha_acompanha_a_resposta`
- `tests/test_assistente_combustiveis.py::ResumoGeralTests::test_resumo_inclui_combustiveis_quando_ha_concelhos`
- `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_combina_com_apenas_mais_barato`
- `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_combina_com_filtro_de_combustivel`
- `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_despachante_aceita_o_filtro`
- `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_filtro_parcial_insensivel_a_acentos`
- `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_filtro_por_marca_ignora_acentos_e_caixa`
- `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_filtro_por_nome_do_posto`
- `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_payload_por_registo_e_enxuto`
- `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_posto_de_outro_concelho_nao_e_visivel`
- `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_posto_em_branco_nao_filtra`
- `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_posto_inexistente_lista_os_disponiveis`

**Outras falhas baseline:**

- `tests/test_convites_email.py::test_email_resumo_diario_usa_template_proprio_com_texto_escapado`
- `tests/test_tasks_reservation.py::test_concorrencia_dois_processos_apenas_um_adquire`
- `tests/test_tasks_reservation.py::test_concorrencia_tres_processos_apenas_um_adquire`

**Falha adicional observada na execução final:**

- `tests/test_tasks_executor.py::test_timeout_na_ultima_tentativa_e_falha`

Esta falha não constava na lista baseline guardada nem nos resumos anteriores. O ambiente mostrou ainda erros `PermissionError: [Errno 1] Operation not permitted` ao criar socket UNIX em testes multiprocessing de concorrência, evidência de limitação do sandbox para os dois testes de reservation. Não há evidência suficiente para atribuir a falha do executor à alteração do listener; fica registada como adicional observada e por investigar, sem a classificar como preexistente.

## 5. Ficheiros alterados

- `app/__init__.py`: callback e registo do listener apenas na engine SQLite principal; import dos modelos Inventário para metadata.
- `tests/test_tasks_euromilhoes.py`: cria o utilizador necessário antes de inserir jogo funcional.
- `tests/test_inventario_integridade.py`: teste da separação das engines e preservação do PRAGMA próprio de tasks.
- Ficheiros da Tarefa 1 permanecem como estavam; esta entrega não alterou código adicional.

## 6. Segurança e estado da BD

Foreign Keys permanecem activas na engine principal e na engine tasks através das respectivas configurações. Os testes de FKs compostas do Inventário continuam aprovados. Não foi executada migração nesta revisão. A BD de produção não foi modificada. Não houve commit nem push. A Tarefa 2 não foi iniciada.
