# Auditoria do frontend — Inventário PIPE

**Âmbito:** leitura do estado local da branch `feature/fase-4-1-historico-global` (15-12-2026). Sem alterações de código prévias a este relatório. Há muitos ficheiros locais não rastreados; foram preservados. A branch não tem upstream configurado; `origin/main` foi a referência comparável e a branch está dois commits à frente. Auditoria estática dos templates, rotas e CSS; não foi feita validação visual em browser a 380 px nem medição de contraste por ferramenta.

## 1. Ecrãs e rotas

As rotas partilham `/inventario` como prefixo. Algumas páginas são partilhadas para criar/editar ou para entrada/saída.

| Ecrã/template | Rota(s) | Função |
|---|---|---|
| `inicio.html` | `/` | Painel de tarefas, alertas de stock e atalhos de configuração. |
| `stock.html` | `/stock` | Pesquisa, filtros e lista global de variantes com ações receber/entregar/corrigir. |
| `operacao_pesquisa.html` | `/receber`, `/entregar` | Procura de artigo para entrada ou saída. |
| `operacao_form.html` | `/receber/<variante_id>`, `/entregar/<variante_id>` | Quantidade, motivo, nota opcional e stock atual. |
| `operacao_confirmar.html` | POST `/receber/<id>` ou `/entregar/<id>` | Confirma a quantidade e stock resultante antes de gravar. |
| `operacao_resultado.html` | `/operacao/<variante_id>/resultado` | Resultado após registo. |
| `correcao_form.html` | GET/POST `/corrigir/<id>` | Introduz contagem física para ajuste. |
| `correcao_igual.html` | mesma rota | Informa que a contagem coincide com o stock registado. |
| `correcao_confirmar.html` | POST `/corrigir/<id>/confirmar` | Confirma o ajuste. |
| `correcao_resultado.html` | POST da confirmação | Resultado do ajuste. |
| `produtos.html` | `/produtos` | Pesquisa/listagem de produtos e filtros de estado/categoria. |
| `produto_detalhe.html` | `/produtos/<id>` | Dados do produto e acesso às variantes. |
| `produto_form.html` | `/produtos/novo`, `/produtos/<id>/editar` | Criação/edição de produto. |
| `variantes.html` | `/produtos/<id>/variantes` | Variantes, SKU, stock, custo/preço efetivos, estado e ações. |
| `variante_form.html` | `/produtos/<id>/variantes/nova`, `/variantes/<id>/editar` | Criação/edição individual. |
| `variantes_lote.html` | `/produtos/<id>/variantes/lote` | Geração de combinações tamanho × cor. |
| `movimento_form.html` | GET/POST `/variantes/<id>/movimentos` | Registo de movimento na rota nova, entrada/saída/ajuste. |
| `movimentos.html` | `/variantes/<id>/movimentos/historico` | Histórico da variante, filtros e paginação. |
| `historico.html` | `/historico` | Histórico global de movimentos, filtros e paginação. |
| `categorias.html` | `/categorias` | Listagem e gestão de categorias. |
| `categoria_form.html` | `/categorias/nova`, `/categorias/<id>/editar` | Criação/edição de categoria. |
| `_navegacao.html`, `_componentes.html` | includes/macros, sem rota | Navegação e macros reutilizáveis. |

As rotas de arquivo/reativação de variantes e eliminação de categorias são POST de acção, não ecrãs independentes.

## 2. Reutilização e duplicação

- O PIPE já oferece tokens CSS como `--cor-fundo`, `--cor-superficie`, `--cor-superficie-2`, `--cor-texto`, `--cor-texto-suave`, `--cor-borda`, `--cor-primaria`, estados semânticos e raios; também classes gerais `btn-primario`, `btn-secundario`, `btn-filtro`, `cartao-modulo`, `cartao`, `formulario`, `campo-formulario` e `secao-acoes`.
- O Inventário reutiliza `base.html`, tokens e classes globais, e acrescenta `_navegacao.html` e macros `cartao_tarefa`, `estado_vazio`, `avatar_produto` e linha do histórico em `_componentes.html`.
- `pipe.css` concentra um bloco extenso de regras `.inventario-*`, `.inv-*`. Há sobreposição semântica com classes gerais (cartões, botões, formulários) e estilos específicos repetidos por família de ecrã. A listagem de variantes/histórico usa tabelas; a página global de stock usa cartões/lista para melhor adaptação mobile.
- Duas abordagens de movimentos convivem: fluxo antigo de pesquisa → formulário → confirmação → resultado (`operacao_*`) e fluxo novo por variante (`movimento_form.html`). Isto duplica caminhos e conceitos, embora sirva entradas distintas.
- O “Ver histórico” no painel inicial encaminha para `/produtos`, enquanto existe `/historico` global; rótulo e destino não coincidem.

## 3. UI/UX por dimensão

**Mobile (~380 px):** a tabela de variantes e a tabela de histórico global têm muitas colunas e dependem de wrapper/scroll horizontal, reduzindo leitura e descoberta de ações. Filtros e navegação quebram em várias linhas. Stock global já empilha cartões abaixo de 520 px; ações mantêm mínimo 44 px. Pesquisa e quantidade têm 52 px, escolha de motivo 52 px. A lista de produtos em cartões é mais adaptável. Formulários longos exigem bastante scroll; lote é particularmente extenso.

**Desktop:** tabelas de variantes/histórico aproveitam a largura, mas acumulam dados e ações numa linha; a hierarquia entre dados primários (nome/stock) e metadados (SKU/custo/preço) é fraca. A página inicial distribui quatro tarefas sem destaque suficiente para a ação mais frequente.

**Consistência e contraste:** o módulo segue tokens do tema e componentes gerais, mas a grande camada de estilos próprios e o vocabulário de botões variam entre ecrãs. Existe cor fixa `#000` para texto de stock baixo, que pode falhar no tema escuro dependendo do fundo `--cor-aviso-texto`; `opacity: .7` em stock esgotado reduz também contraste de todo o conteúdo. Estados coloridos devem ser verificados em ambos os temas e não depender apenas da cor.

**Vazios e erros:** há estados vazios para produtos, stock e histórico; mensagens distinguem pesquisa sem resultados. Formulários mostram erros WTForms localmente, mas os estados de erro de operação dependem de flash/retorno ao mesmo template. Recomenda-se mensagem persistente junto ao título e foco no primeiro campo inválido; não há evidência nesta leitura estática de um estado visual dedicado a falha de carregamento/serviço.

## 4. Fluxo de saída de uma unidade

Pelo fluxo diário apresentado no início: abertura do módulo → tocar “Entregar produtos” → pesquisa e submeter → escolher artigo → preencher quantidade e motivo → tocar “Continuar” → rever confirmação → tocar “Confirmar e gravar”. Contagem: **7 toques após abrir o módulo** (8 incluindo a abertura), mais digitação da pesquisa e escolha do motivo; são **3 páginas** depois do início (pesquisa, formulário, confirmação), seguindo para resultado.

Pelo caminho Stock: abrir Stock, localizar artigo, tocar “Entregar”, preencher, continuar e confirmar: cerca de **4 toques**, além de pesquisa, assumindo que o item já está visível. O fluxo `/variantes/<id>/movimentos` pode registar diretamente, mas não está destacado na navegação de tarefas.

Redução sugerida: um único fluxo de saída pesquisável com seleção de artigo, quantidade predefinida `1`, motivo predefinido configurável e gravação no mesmo formulário; confirmação apenas para quantidades/anomalias relevantes ou opção de desfazer. Tornar “Entregar” na lista de stock a entrada principal. Meta: 3 toques após identificar o artigo (selecionar, gravar; mais um para pesquisa se necessário).

## 5. Formatação numérica

- Stock/quantidade: geralmente três casas decimais. Algumas rotas usam `_fmt_quantidade` com normalização; variantes e movimentos individuais usam `'{:.3f}'`, podendo exibir zeros finais. No histórico global usa vírgula decimal; em páginas individuais há formatação sem substituição do ponto por vírgula. Inconsistência PT-PT.
- Custo: quatro casas decimais e sufixo `€` (ex.: `'{:.4f}'`). Preço: duas casas e `€`.
- Unidade: anexada ao stock/movimento, excepto `un` em várias listagens operacionais; histórico global inclui sempre a unidade. Separador de milhar não é aplicado de forma uniforme.

## 6. CSS/JS e dívida técnica

- CSS próprio volumoso acrescentado ao `pipe.css`, em fases, com blocos de regras inventário separados; deve ser consolidado por componentes e removidas regras comprovadamente sem uso após refactor.
- `#000` fixo no estado de stock baixo e opacidade global em esgotado são excepções aos tokens/contraste.
- Formatação numérica repetida diretamente em Jinja, com separadores decimais inconsistentes.
- JavaScript inline repete a lógica dos botões de incremento/decremento em `operacao_form.html` e `correcao_form.html`; merece função comum pequena no próprio JS vanilla já permitido.
- Macros cobrem cartões e vazios, mas não campos de formulário, badges de estado, formatos numéricos ou células/cartões adaptáveis de variante/movimento.
- A avaliação de regras mortas precisa de pesquisa de uso global e runtime; esta auditoria estática não declara seletores sem uso sem prova.

## 7. Redesenho priorizado por impacto/esforço

| Prioridade | Ecrãs | Alteração proposta | Impacto / esforço |
|---|---|---|---|
| 1 | Início, pesquisa, formulário, confirmação, resultado de movimentos | Unificar os dois percursos de movimento; pesquisa rápida e gravação curta, quantidade 1 por defeito, feedback imediato e desfazer. Confirmar só operações excepcionais. Corrigir link “Ver histórico”. | Muito alto / médio-alto |
| 2 | Variantes e histórico global/individual | Em mobile, trocar tabelas por cartões semânticos com nome, stock e ação primária; no desktop, preservar tabela compacta com colunas secundárias recolhidas/menos proeminentes. | Alto / médio |
| 3 | Stock | Promover “Entregar” e “Receber”, realçar quantidade/unidade e substituir opacidade por badge/texto de estado. Manter pesquisa e filtros acessíveis. | Alto / baixo-médio |
| 4 | Produto detalhe e variantes | Hierarquia clara: nome, estado, stock agregado e ação; separar custo/preço e SKU como metadados. | Médio-alto / baixo-médio |
| 5 | Formulários produto, variante e lote | Agrupar campos por tarefa, ajuda junto ao campo, ações fixas/visíveis no fim, erro com foco e retorno preservado; lote com pré-visualização legível das combinações. | Médio / médio |
| 6 | Categorias e formulários de categoria | Simplificar gestão para lista compacta e edição inline/modal apenas se padrão já existir; alvos de ação ≥44 px. | Médio-baixo / baixo |
| 7 | Sistema visual transversal | Consolidar CSS inventário, reutilizar classes globais, centralizar formato PT-PT e auditar contraste claro/escuro. Manter Flask/Jinja, JS vanilla e tokens atuais. | Médio / médio |

**Limitações:** avaliação qualitativa baseada no código, sem screenshots ou browser em viewport real. A contagem de toques assume utilização do atalho “Entregar produtos” e submissão manual da pesquisa.
