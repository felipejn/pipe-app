# Plano — Tarefa 4.3.4: Integração final do Inventário

**Data da análise:** 2026-12-10
**Raiz:** `/home/felipejn/pipe`
**Branch:** `main`, alinhada com `origin/main` no início da análise (`19b90c3`).

## Objetivo e âmbito

Validar conjuntamente a criação, consulta e edição de produtos, testar as camadas do Inventário e comparar a suite completa com os resultados documentados. Corrigir apenas defeitos de integração confirmados e dentro do âmbito que venha a ser aprovado. Esta entrega é apenas um plano: não houve alterações de código, testes, configuração, base de dados ou staging.

## Estado do Git e proveniência

O checkout está em `main...origin/main`; não há alterações staged. Existem alterações locais e muitos ficheiros não rastreados. Entre os elementos relacionados com o Inventário estão alterações em `app/__init__.py`, `app/inventario/__init__.py`, `app/inventario/services.py`, `app/modulos/config.py`, `app/static/css/pipe.css` e `tests/test_inventario_services.py`, além de `app/inventario/routes.py`, `tests/test_inventario_routes.py` e `app/templates/inventario/`. As rotas, testes de rotas e templates já eram não rastreados no início das tarefas de apresentação; a presença atual no worktree não permite atribuir todo o conteúdo a uma única subtarefa.

Também existem ficheiros não rastreados alheios ao âmbito: `docker-compose.yml.bak` é uma cópia de configuração; `inventario_agregado.txt` contém uma agregação textual de código; `scripts/backup_pre_deploy.py` e os documentos em `docs/historico/` são outros exemplos. São artefactos preexistentes, não foram criados por esta análise e devem permanecer intactos. Não se deve usar `git add -A`, limpar o worktree ou incluir estas alterações num commit.

## Estado atual confirmado

### Serviços e modelos

- `services.criar_produto(user_id, *, nome, categoria_id=None, descricao=None, custo_padrao=None, preco_padrao=None)` valida o nome, os valores monetários e a propriedade da categoria; grava numa operação de escrita e devolve `ProdutoDTO`.
- `services.obter_produto(user_id, produto_id)` valida o utilizador e usa `_produto()` para consultar por `id` e `user_id`. Inexistente e alheio resultam em `NaoEncontrado`, com a mesma mensagem. Não exclui produtos arquivados.
- `services.editar_produto(user_id, produto_id, **campos)` aceita `nome`, `categoria_id`, `descricao`, `custo_padrao` e `preco_padrao`. Só altera as chaves fornecidas; para os campos opcionais, `None` limpa o valor. A categoria é verificada para o mesmo utilizador.
- `services.pesquisar_produtos(user_id, *, termo=None, categoria_id=None, estado='todos')` aplica isolamento e filtros na consulta SQL, valida estado/categoria/termo e ordena por nome e ID. `listar_produtos()` mantém a sua assinatura e comportamento próprios.
- `ProdutoDTO` expõe `id`, `user_id`, `categoria_id`, `nome`, `descricao`, `custo_padrao`, `preco_padrao`, `ativo` e `arquivado`. Custos e preços são `Decimal`, persistidos através de `DecimalEscalado` em inteiros escalados.
- O modelo permite categoria nula, custo/preço nulos e descrição em texto; há FK composta da categoria ao utilizador e constraints de não negatividade nos valores monetários.

### Formulários, rotas e segurança

- `ProdutoForm` tem nome obrigatório, categoria inteira opcional, descrição opcional até 2.000 caracteres, custo `Decimal` até quatro casas e preço `Decimal` até duas casas, ambos opcionais e não negativos. Os campos não convertem valores monetários para `float`.
- `inventario.produto_novo` (GET/POST) carrega categorias próprias, chama `criar_produto(current_user.id, ...)` e, em sucesso, redireciona para `inventario.produto_detalhe`.
- `inventario.produto_detalhe` (GET) usa `obter_produto(current_user.id, produto_id)` e devolve 404 para produto inexistente/alheio. Produtos arquivados continuam consultáveis.
- `inventario.produto_editar` (GET/POST) obtém primeiro o produto isolado por utilizador. No POST, a rota inclui em `editar_produto()` apenas campos opcionais que existem em `request.form`: ausente preserva, vazio envia `None`, preenchido envia o valor validado. Produtos arquivados continuam editáveis.
- Todas as rotas do Blueprint passam pelo `before_request` que exige Inventário ativo; as vistas exigem `login_required`. POST de criação/edição usa o Flask-Limiter (`10/minute`) e os formulários incluem `hidden_tag()` para CSRF. `TestingConfig` usa SQLite em memória e desativa CSRF por padrão; os testes específicos voltam a ativá-lo.
- `NaoEncontrado` é convertido em 404; erros de validação são apresentados sem perder os dados submetidos; conflitos geram mensagem temporária sem repetição automática; falhas de integridade geram mensagem genérica e log técnico. Exceções inesperadas não são convertidas indiscriminadamente.

### Templates e CSS

- `produtos.html` liga à criação, detalhe e edição e transporta os filtros nos links. `produto_form.html` partilha a criação/edição, inclui CSRF e erros junto dos campos. `produto_detalhe.html` apresenta categoria ou “Sem categoria”, descrição opcional, valores Decimal formatados a quatro/duas casas e estado do produto.
- `_navegacao.html` marca Produtos ativo nas vistas de produtos. `base.html` apresenta mensagens flash e define o tema por `data-theme`; as regras Inventário usam variáveis CSS existentes e breakpoints `min-width`.
- Jinja mantém autoescape e os templates não usam `safe` para conteúdo do utilizador.

## Fluxos e riscos da integração

| Fluxo | Estado observado | Risco a validar |
|---|---|---|
| Listagem → novo → POST válido → detalhe | A rota usa o serviço e redireciona para detalhe; filtros conhecidos são copiados para o URL. | Confirmar renderização pós-redirect e preservação dos filtros quando vazios, codificados ou repetidos. |
| Criação com/sem categoria e opcionais vazios | Formulário permite categoria e decimais opcionais; serviço aceita `None`. | Cobertura de ponta a ponta da gravação dos `None` e `Decimal` no DTO. |
| Detalhe próprio/alheio/arquivado | Serviço consulta por `user_id`; alheio/inexistente dão 404; arquivado não é filtrado. | Confirmar que GET renderiza o estado e categoria corretos sem consultas por produto. |
| Edição ausente/vazio/preenchido | Rota distingue presença das chaves HTML; serviço só altera campos recebidos. | O formulário HTML normal envia opcionais vazios; testar explicitamente também campo realmente omitido. |
| Erros de validação/domínio | O formulário preserva submissão e mostra flash; conflitos e integridade têm mensagens separadas. | Confirmar renderização real após cada exceção e ausência de exposição do detalhe técnico. |
| Autenticação, ativação, CSRF | Decoradores e hook do Blueprint já existem; cobertura ativa liga CSRF. | Reexecutar GET/POST sem sessão, módulo desligado e POST sem token; confirmar nenhuma mutação. |
| Navegação e filtros | Os templates mantêm filtros em detalhe/edição e redirect pós-gravação. | Query com `termo` repetido é lida por `request.args.get()` (primeiro valor); categoria/estado repetidos são explicitamente rejeitados. Especificar e testar comportamento uniforme. |
| Estado na listagem | `estado=todos` inclui arquivados; cartão lista nome/categoria e ações sem rótulo de estado. | Possível ambiguidade visual: produto arquivado pode surgir misturado com ativos sem indicação. Confirmar se é aceitável para este gate; se não, classificar como ajuste visual de baixa gravidade e obter aprovação de âmbito. |

Não foi confirmado defeito crítico ou alto de segurança/integridade. Os dois últimos pontos são inconsistências/questões de experiência de baixa gravidade, não bloqueiam consultas, gravações ou isolamento.

## Plano de validação proposto

Executar sem migrations, sempre com as fixtures/configuração `testing` e SQLite em memória:

1. **Rotas e renderização:**

   ```bash
   pytest -q tests/test_inventario_routes.py
   ```

   Abrange listagem, criação, detalhe, edição, filtros, navegação, categorias, autenticação, módulo ativo, CSRF, erros, escaping e preservação de filtros.

2. **Suite integrada do Inventário:**

   ```bash
   pytest -q tests/test_inventario_routes.py tests/test_inventario_services.py tests/test_inventario_forms.py tests/test_inventario_models.py tests/test_inventario_integridade.py tests/test_inventario_decimal.py
   ```

   Verifica a integração web → serviços → modelos/DTOs e mantém cobertos os contratos e integridade existentes.

3. **Suite completa:**

   ```bash
   pytest -q
   ```

   Registar contagem total, nomes completos das falhas, skips e avisos. Se falhar, comparar os testes concretos (não apenas contagens) com a referência documentada e executar isoladamente os casos suspeitos quando necessário.

4. **Verificações estáticas do gate, se houver alterações:**

   ```bash
   PYTHONPYCACHEPREFIX=/tmp/pipe-pycache python3 -m py_compile app/inventario/routes.py tests/test_inventario_routes.py
   git diff --check
   ```

   Para ficheiros novos/não rastreados, inspecionar diretamente e verificar whitespace com `git diff --no-index --check /dev/null <ficheiro>`; `git diff` normal não os mostra.

### Baseline comparável

- O número fornecido no pedido (1.072 passaram, 28 falharam e 1 ignorado) é anterior aos relatórios atuais do repositório.
- O resultado global mais recente encontrado em `RELATORIO_TAREFA4_2_4_INTEGRACAO.md` e nos relatórios 4.2.2/4.2.3 é **1.236 passaram, 28 falharam e 1 ignorado**. As falhas então identificadas foram 25 em `tests/test_assistente_combustiveis.py`, `tests/test_convites_email.py::test_email_resumo_diario_usa_template_proprio_com_texto_escapado` e dois testes de concorrência em `tests/test_tasks_reservation.py` (`test_concorrencia_dois_processos_apenas_um_adquire` e `test_concorrencia_tres_processos_apenas_um_adquire`).
- A Tarefa 4.3.3 registou 59 testes de rotas e 203 testes integrados do Inventário aprovados, mas não executou a suite global. A baseline de 1.236/28/1 é, portanto, a referência escrita mais recente, não uma afirmação sobre o estado atual. A execução proposta deve confirmar nomes e causas antes de chamar falhas de preexistentes; novas falhas ou falhas alteradas devem ser investigadas.

## Validação visual segura

Não há evidência de inspeção em browser nas tarefas anteriores; houve testes Flask que renderizam os templates e inspeção do HTML/CSS. Para a validação visual futura, iniciar apenas uma instância de desenvolvimento isolada com `create_app('testing')`, SQLite em memória e utilizador/categoria/produtos sintéticos. Não usar `default`/`production`, `instance/pipe.db`, dados reais ou contentor de produção. Expor a instância apenas localmente numa porta livre e verificar 360, 390–430, 768 e 1280 px em tema claro e escuro, incluindo mensagens de erro, lista vazia e produto arquivado. Parar o servidor ao terminar. Se não houver browser disponível, declarar a limitação e limitar a evidência à renderização Flask e leitura CSS; não declarar inspeção visual.

## Ficheiros que poderão necessitar de alteração

Não se prevê alteração se a validação não revelar defeitos. Se houver um problema reproduzível e dentro do âmbito, os candidatos mínimos são:

- `tests/test_inventario_routes.py` — completar os casos de integração descobertos (incluindo query repetida e estado de arquivo na listagem).
- `app/inventario/routes.py` — apenas se o contrato de normalização/validação da query precisar de correção confirmada.
- `app/templates/inventario/produtos.html` e, apenas se necessário, `app/static/css/pipe.css` — apenas se a revisão decidir que o estado arquivado precisa de marcação na listagem.
- `RELATORIO_TAREFA4_3_4_INVENTARIO.md` — relatório da execução final, separado deste plano.

Serviços, modelos, formulários e migrations não devem ser alterados: os contratos existentes suportam os fluxos observados. Se surgir defeito que exija essa camada, parar e pedir aprovação antes de ampliar o âmbito.

## Critérios objetivos de conclusão

- Todos os fluxos próprios, inexistentes e alheios têm respostas e efeitos persistidos esperados; os IDs alheios resultam em 404 sem mutação.
- Criação/edição preservam a semântica de categoria e campos opcionais ausentes, vazios e preenchidos; os valores monetários permanecem `Decimal`.
- Autenticação, módulo ativo, CSRF, rate limit e mensagens de erro permanecem aplicados.
- Templates renderizam os contextos esperados, escapam conteúdo, mantêm links/endpoints e indicam categoria/estado corretamente.
- A suite de rotas e a suite integrada passam; a suite completa é executada e cada falha é comparada por teste com o histórico conhecido.
- Validação visual é realizada numa instância de teste isolada ou a limitação é registada sem alegar verificação em browser.
- O relatório final regista comandos, resultados reais, comparação de baseline, limitações e estado Git. Nenhuma alteração é staged, commitada ou enviada.

## Decisões pendentes para a execução

1. Confirmar se a listagem `estado=todos` deve identificar visualmente os produtos arquivados; é uma decisão de apresentação, não uma exigência de serviço.
2. Confirmar política para `termo` repetido. A rota atualmente usa o primeiro valor, enquanto repetições de categoria/estado dão HTTP 400.
3. Confirmar disponibilidade de browser local para inspeção visual; não é necessário acesso a serviços externos nem a produção.

**Paragem:** este documento não autoriza implementação. A execução da Tarefa 4.3.4 deve aguardar revisão e aprovação explícita.
