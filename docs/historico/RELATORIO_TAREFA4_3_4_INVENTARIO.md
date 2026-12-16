# Relatório — Tarefa 4.3.4: Integração final do Inventário

**Data:** 2026-12-11
**Branch:** `main`, sincronizada com `origin/main` após `git fetch` (`0` commits à frente e `0` atrás).
**Estado:** validação concluída; aguarda revisão. Não houve commit nem push.

## Resultado executivo

Os testes de rotas e a suite integrada do Inventário passaram. A suite completa terminou com **1.275 aprovados, 28 falhados e 1 ignorado**. As 28 falhas estão nos mesmos grupos indicados nos relatórios anteriores: 25 em Combustíveis, uma em Convites e duas em reservas de Tarefas. Os identificadores dos três últimos casos coincidem exatamente com o histórico. O relatório anterior não contém os nomes individuais dos 25 casos de Combustíveis, pelo que a comparação desses nomes não pode ser demonstrada apenas com o histórico disponível.

Não foi encontrado defeito de integração que exigisse alteração de código. Dois pontos de baixa gravidade permanecem para decisão: a rota não rejeita explicitamente parâmetros `termo` repetidos, ao contrário de categoria/estado; e a lista `estado=todos` não identifica visualmente os produtos arquivados. Não são bloqueadores de segurança ou integridade. Não foram alterados serviços, modelos ou formulários.

## Ficheiros analisados

Foram inspecionados os serviços, modelos e tipos do Inventário; formulários; Blueprint e rotas; os seis templates do módulo; regras Inventário no `pipe.css`; testes de serviços, formulários, modelos, integridade, decimais e rotas; `app/__init__.py`, `app/extensions.py`, `app/auth/__init__.py`, `config.py`, `tests/conftest.py` e `base.html`; e os relatórios 4.2.2, 4.2.3, 4.2.4 e 4.3.1–4.3.3.

O fluxo confirmado é:

- Listagem chama `pesquisar_produtos(current_user.id, ...)`; os serviços isolam a consulta por utilizador e validam a categoria.
- Criação usa `ProdutoForm` e `criar_produto()`. Categoria e campos opcionais podem ser nulos; os montantes permanecem `Decimal`.
- Detalhe usa `obter_produto(current_user.id, produto_id)`, que consulta por proprietário, oculta IDs alheios como `NaoEncontrado` e permite produtos arquivados.
- Edição usa `editar_produto()`: campo opcional omitido fica fora dos argumentos, campo vazio é enviado como `None`, e campo preenchido segue com valor validado. Produtos arquivados continuam editáveis.
- `login_required`, o `before_request` do Blueprint para módulo ativo, CSRF Flask-WTF e limite de 10 POST/minuto estão presentes. Erros de validação, ausência, conflito e integridade têm tratamento distinto.
- Templates usam autoescape Jinja; o detalhe formata diretamente `Decimal` com quatro casas para custo e duas para preço. A base apresenta flash e aplica temas claro/escuro via variáveis CSS existentes.

## Testes executados

| Comando | Resultado |
|---|---|
| `pytest -q tests/test_inventario_routes.py` | **59 passed**, 293 avisos, 7,20 s |
| `pytest -q tests/test_inventario_routes.py tests/test_inventario_services.py tests/test_inventario_forms.py tests/test_inventario_models.py tests/test_inventario_integridade.py tests/test_inventario_decimal.py` | **203 passed**, 936 avisos, 25,55 s |
| `pytest -q` | **1.275 passed, 28 failed, 1 skipped**, 3.354 avisos, 168,27 s; exit 1 pelas falhas abaixo |
| Reexecução curta das falhas conhecidas com `pytest -q --tb=no ...` | **28 failed, 6 passed**, 221 avisos, 4,18 s; reproduziu os mesmos 28 casos da suite completa |
| `PYTHONPYCACHEPREFIX=/tmp/pipe-pycache python3 -m py_compile app/inventario/routes.py tests/test_inventario_routes.py` | Passou, exit 0 |
| `git diff --check` | Passou, exit 0 |

Os avisos são sobretudo depreciações existentes de `Query.get()` e `datetime.utcnow()`, adaptação de datetime SQLite e `PytestCacheWarning` por falta de permissão de escrita em `.pytest_cache`. O cache não foi alterado com sucesso. A compilação usou `/tmp/pipe-pycache`.

## Comparação individual das falhas

O resultado global mais recente anterior, em `RELATORIO_TAREFA4_2_4_INTEGRACAO.md`, era **1.236/28/1**. O pedido também menciona a referência mais antiga **1.072/28/1**. A sequência documentada foi 1.072 → 1.235 → 1.236 → 1.275 aprovados, mantendo 28 falhas e um skip. A suite integrada do Inventário passou de 164 testes no relatório 4.2.4 para 203 agora (+39), igual ao aumento de aprovados entre as duas execuções globais; esta correspondência explica a contagem, mas não substitui a comparação dos IDs de falha.

| Teste falhado nesta execução | Comparação com o relatório anterior |
|---|---|
| `tests/test_assistente_combustiveis.py::RegistoFerramentaTests::test_nao_e_bloqueada_em_modo_consulta` | A execução anterior identifica o mesmo ficheiro e contabiliza 25 falhas, mas não lista os node IDs; igualdade individual não verificável no documento. |
| `tests/test_assistente_combustiveis.py::SemConcelhosTests::test_concelhos_de_outro_utilizador_nao_sao_visiveis` | Idem: só ficheiro e contagem disponíveis no histórico. |
| `tests/test_assistente_combustiveis.py::FiltrosTests::test_combustivel_fora_do_universo_explica_os_disponiveis` | Idem. |
| `tests/test_assistente_combustiveis.py::FiltrosTests::test_filtro_de_combustivel_ignora_acentos_e_caixa` | Idem. |
| `tests/test_assistente_combustiveis.py::FiltrosTests::test_filtro_todos_equivale_a_sem_filtro` | Idem. |
| `tests/test_assistente_combustiveis.py::FiltrosTests::test_sem_argumentos_devolve_apenas_os_concelhos_do_utilizador` | Idem. |
| `tests/test_assistente_combustiveis.py::MaisBaratoTests::test_apenas_mais_barato_devolve_minimo_por_combustivel` | Idem. |
| `tests/test_assistente_combustiveis.py::LimiteTests::test_limite_abaixo_do_total_trunca_e_assinala` | Idem. |
| `tests/test_assistente_combustiveis.py::LimiteTests::test_limite_acima_do_maximo_e_limitado` | Idem. |
| `tests/test_assistente_combustiveis.py::LimiteTests::test_limite_invalido_cai_no_default` | Idem. |
| `tests/test_assistente_combustiveis.py::LimiteTests::test_limite_trunca_e_assinala` | Idem. |
| `tests/test_assistente_combustiveis.py::PostosObsoletosTests::test_posto_com_dados_dgeg_antigos_nao_aparece` | Idem. |
| `tests/test_assistente_combustiveis.py::FrescuraTests::test_falha_na_recolha_e_reportada_ao_modelo` | Idem. |
| `tests/test_assistente_combustiveis.py::FrescuraTests::test_recolha_acompanha_a_resposta` | Idem. |
| `tests/test_assistente_combustiveis.py::ResumoGeralTests::test_resumo_inclui_combustiveis_quando_ha_concelhos` | Idem. |
| `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_combina_com_apenas_mais_barato` | Idem. |
| `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_combina_com_filtro_de_combustivel` | Idem. |
| `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_despachante_aceita_o_filtro` | Idem. |
| `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_filtro_parcial_insensivel_a_acentos` | Idem. |
| `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_filtro_por_marca_ignora_acentos_e_caixa` | Idem. |
| `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_filtro_por_nome_do_posto` | Idem. |
| `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_payload_por_registo_e_enxuto` | Idem. |
| `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_posto_de_outro_concelho_nao_e_visivel` | Idem. |
| `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_posto_em_branco_nao_filtra` | Idem. |
| `tests/test_assistente_combustiveis.py::FiltroPostoTests::test_posto_inexistente_lista_os_disponiveis` | Idem. |
| `tests/test_convites_email.py::test_email_resumo_diario_usa_template_proprio_com_texto_escapado` | **Mesmo node ID** documentado como falha anterior. |
| `tests/test_tasks_reservation.py::test_concorrencia_dois_processos_apenas_um_adquire` | **Mesmo node ID** documentado como falha anterior. |
| `tests/test_tasks_reservation.py::test_concorrencia_tres_processos_apenas_um_adquire` | **Mesmo node ID** documentado como falha anterior. |

A execução curta confirmou que os 25 casos de Combustíveis voltam a falhar. O relatório anterior declara que eram os mesmos 25, mas não conserva a lista dos IDs; portanto, não posso provar documentalmente a identidade caso a caso desse grupo. Nenhuma falha ocorreu nos testes do Inventário. As falhas não foram corrigidas por estarem fora do âmbito.

## Pontos de integração registados

1. **Baixo — query `termo` repetida:** listagem usa `request.args.get('termo')`, enquanto parâmetros repetidos de categoria e estado são rejeitados com 400. Não foi reproduzido impacto em isolamento ou escrita. O comportamento deve ser uniformizado numa alteração futura se for requisito.
2. **Baixo — estado na listagem:** `estado=todos` inclui arquivados, mas o cartão não apresenta badge/estado. O detalhe identifica claramente o produto como arquivado. É uma questão de clareza visual, não de persistência.
3. **Validação visual limitada:** não há ferramenta de browser/Playwright disponível nesta sessão; não foi iniciada uma instância web nem feita inspeção em viewport. Os testes Flask renderizaram os templates. A inspeção visual continua a poder ser feita numa instância `testing` isolada, com SQLite em memória e dados sintéticos, em 360, 390–430, 768 e 1280 px e nos dois temas, sem tocar no contentor de produção.

## Ficheiros e estado do Git

**Alteração desta execução:** apenas este relatório foi criado: `RELATORIO_TAREFA4_3_4_INVENTARIO.md`. Nenhum ficheiro de código ou teste foi alterado. O plano `PLANO_TAREFA4_3_4_INVENTARIO.md` já existia antes desta execução e foi preservado.

**Alterações locais preexistentes ainda presentes (ficheiros rastreados modificados):**

- `app/__init__.py`
- `app/inventario/__init__.py`
- `app/inventario/services.py`
- `app/modulos/config.py`
- `app/static/css/pipe.css`
- `tests/test_inventario_services.py`

**Ficheiros preexistentes não rastreados ainda presentes:**

- `PLANO_TAREFA4_3_4_INVENTARIO.md`, `PLANO_TAREFA4_3_INVENTARIO.md`
- `RELATORIO_CORRECAO_TAREFA4_2_3_INVENTARIO.md`, `RELATORIO_TAREFA4_1_INVENTARIO.md`, `RELATORIO_TAREFA4_2_1_INVENTARIO.md`, `RELATORIO_TAREFA4_2_2_INVENTARIO.md`, `RELATORIO_TAREFA4_2_3_INVENTARIO.md`, `RELATORIO_TAREFA4_2_4_INTEGRACAO.md`, `RELATORIO_TAREFA4_3_1_INVENTARIO.md`, `RELATORIO_TAREFA4_3_2_INVENTARIO.md`, `RELATORIO_TAREFA4_3_3_INVENTARIO.md`
- `app/inventario/routes.py`, `tests/test_inventario_routes.py`
- `app/templates/inventario/_navegacao.html`, `app/templates/inventario/categoria_form.html`, `app/templates/inventario/categorias.html`, `app/templates/inventario/produto_detalhe.html`, `app/templates/inventario/produto_form.html`, `app/templates/inventario/produtos.html`
- `docker-compose.yml.bak`, `inventario_agregado.txt`, `scripts/backup_pre_deploy.py`
- `docs/historico/AUDITORIA_POS_DEPLOY_BLOCOS_3_4.md`, `docs/historico/COMPARACAO_BASE_VS_IMPLEMENTACAO.md`, `docs/historico/CONFERENCIA_FINAL_BLOCO4_4.md`, `docs/historico/CORRECAO_TESTE_ORFAO_BLOCO4_2.md`, `docs/historico/ESCLARECIMENTO_BLOCO4_3_TASKQUEUE.md`, `docs/historico/PLANO_BACKUP_TASKS_DB.md`, `docs/historico/PLANO_BLOCO4_2.md`, `docs/historico/PLANO_BLOCO4_3.md`, `docs/historico/PLANO_BLOCO4_4.md`, `docs/historico/PLANO_CORRECAO_REGISTRY_BLOCO4_1.md`, `docs/historico/PLANO_DEPLOY_BLOCOS_3_4.md`, `docs/historico/RELATORIO_BLOCO1_AGENDAMENTO.md`, `docs/historico/RELATORIO_BLOCO2_SCHEDULER.md`, `docs/historico/RELATORIO_BLOCO3_POLLING.md`, `docs/historico/RELATORIO_BLOCO4_0.md`, `docs/historico/RELATORIO_BLOCO4_1.md`, `docs/historico/RELATORIO_BLOCO4_2.md`, `docs/historico/RELATORIO_BLOCO4_3.md`, `docs/historico/RELATORIO_BLOCO4_4.md`, `docs/historico/RELATORIO_CORRECAO_ERRO_REGISTO_BLOCO4_4.md`, `docs/historico/RELATORIO_CORRECAO_FALLBACK_SCHEDULER.md`, `docs/historico/RELATORIO_CORRECAO_REGISTRY_BLOCO4_1.md`, `docs/historico/RELATORIO_DEPLOY_BLOCOS_3_4.md`, `docs/historico/RELATORIO_FINAL_BACKUP_TASKS_DB.md`, `docs/historico/RELATORIO_IMPLEMENTACAO_BACKUP_TASKS_DB.md`, `docs/historico/RELATORIO_INSPECAO_INVENTARIO.md`, `docs/historico/RELATORIO_REVISAO_BLOCO2.md`, `docs/historico/REVISAO_BLOCO4_0.md`, `docs/historico/REVISAO_BLOCO4_0_PARTES_INTEGRAIS.md`, `docs/historico/REVISAO_BLOCO4_1.md`, `docs/historico/REVISAO_FINAL_BLOCO4_2.md`, `docs/historico/REVISAO_FINAL_BLOCO4_3.md`, `docs/historico/REVISAO_FINAL_BLOCO4_4.md`
- `docs/superpowers/plans/2026-12-08-inventario.md`, `docs/superpowers/plans/2026-12-09-inventario-tarefa3-forms.md`, `docs/superpowers/plans/2026-12-09-inventario-tarefa4-2-listagem-produtos.md`, `docs/superpowers/plans/2026-12-09-inventario-tarefa4-rotas-produtos.md`

O estado final não apresenta ficheiros staged. Não foram usados `git add -A`, comandos de limpeza ou reversão. Não foram executadas migrations, não foi tocada a BD de produção, não houve rebuild/restart/deploy de contentor, commit ou push.

## Disponibilização

O relatório foi carregado com sucesso via `curl -T`; o URL de partilha foi fornecido na entrega. O URL expira em sete dias ou após 100 downloads.

**Paragem:** aguardar revisão antes de qualquer decisão sobre commit da Tarefa 4.
