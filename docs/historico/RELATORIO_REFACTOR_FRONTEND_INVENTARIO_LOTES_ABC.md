# Relatório final — refactor do frontend do Inventário (Lotes A, B e C)

**Data:** 2026-12-15
**Branch:** `refactor/inventario-frontend`
**Base:** `a087374 chore(inventario): versiona templates e testes de início, stock, operações e correção`
**Último commit:** `4e7eb31 lote C: bloqueia entrega sem stock e unifica estados de stock`
**Estado remoto:** a branch não tem upstream configurado; não foi possível confirmar diferença face a um remoto. **Não foi efectuado push, merge nem deploy.**

## 1. Resumo por lote

### Lote A — base de controlos, formatação, navegação e cache

- Base visual dos controlos do Inventário com alvos de toque de pelo menos 44 px, foco visível, estados desactivados coerentes e tokens dos temas.
- Formatação numérica PT-PT centralizada:
  - `_fmt_quantidade` / filtro `quantidade`: texto apresentado com vírgula decimal e sem zeros finais supérfluos (`2,5`, `5`).
  - `_fmt_quantidade_input`: valores para `input` com ponto decimal (`2.5`, `5`).
  - `_fmt_valor` / filtro `valor`: custos e preços com vírgula e número fixo de casas (4 para custo, 2 para preço).
- Formatação aplicada em `_componentes.html`, `variantes.html`, `movimentos.html`, `produto_detalhe.html`, `operacao_confirmar.html`, `operacao_form.html` e `correcao_form.html`.
- Corrigida a regressão em `_navegacao.html`: o link Início mantém a classe condicional `activo` e `aria-current="page"`, incluindo no ecrã inicial.
- Cache-buster CSS e nome de cache do service worker actualizados.

### Lote B — variantes em mobile e navegação inferior

- Listagem de variantes mantém a tabela em desktop e apresenta cartões em mobile (<=699 px), com nome/opções, SKU secundário sem quebra, estado, stock destacado, custos/preços condicionais e acções acessíveis.
- Atributos vazios omitidos nos cartões mobile.
- Navegação desktop preservada, com Categorias na área de Configuração.
- Navegação inferior mobile compacta com Início, Stock, Histórico e Produtos, estado activo/`aria-current` incluindo no Início e `env(safe-area-inset-bottom)`.
- Novo teste estrutural `tests/test_inventario_mobile.py`.

### Lote C — entrega sem stock e coerência de estados

- Servidor bloqueia a entrada no formulário de entrega e os POSTs de entrega/confirmação quando o stock é zero, com flash explicativo e redireccionamento para a pesquisa de entrega, sem gravar movimentos.
- Receber continua permitido com stock zero.
- Lista de Stock mostra “Sem stock — recebe primeiro”, botão Entregar desactivado com `disabled` e `aria-disabled="true"`, e remove a ligação de entrega para artigos esgotados.
- Pesquisa de Entregar mostra o artigo esgotado como estado bloqueado sem link, com a razão “não é possível entregar”; pesquisa de Receber mantém o link e mostra “Sem stock”.
- Cartão/aviso “em falta” do Início abre Stock filtrado por esgotados (`/inventario/stock?filtro=esgotados`); “quase a acabar” abre o filtro `baixo`.
- Contagem “em falta” do Início confirmada como coerente com o total do filtro de esgotados.
- Estados esgotados passaram a usar tokens de tema, sem opacidade global nem cor fixa `#000`.
- Novo teste `tests/test_inventario_sem_stock.py` e actualização de `tests/test_inventario_stock.py`.

## 2. Commits locais

| Commit | Descrição | Ficheiros | Alterações |
|---|---|---|---:|
| `42e85af` | lote A (parcial): base de controlos, formatação, navegação e cache | 7 | +107 / -5 |
| `64785f8` | lote A: formatação numérica PT-PT centralizada e testes | 11 | +55 / -34 |
| `b0d0e6f` | lote B: cartões mobile de variantes e navegação inferior acessível | 6 | +382 / -25 |
| `4e7eb31` | lote C: bloqueia entrega sem stock e unifica estados de stock | 9 | +222 / -18 |

### Diffstat acumulado (`a087374..HEAD`)

```text
 app/inventario/routes.py                         |  27 +++-
 app/static/css/pipe.css                          | 154 +++++++++++++++++-
 app/static/sw.js                                 |   2 +-
 app/templates/base.html                          |   2 +-
 app/templates/inventario/_componentes.html       |   2 +-
 app/templates/inventario/_navegacao.html         |  33 +++-
 app/templates/inventario/correcao_form.html      |   2 +-
 app/templates/inventario/inicio.html             |   6 +-
 app/templates/inventario/movimentos.html         |   4 +-
 app/templates/inventario/operacao_confirmar.html |   2 +-
 app/templates/inventario/operacao_form.html      |   2 +-
 app/templates/inventario/operacao_pesquisa.html  |  13 +-
 app/templates/inventario/produto_detalhe.html    |   4 +-
 app/templates/inventario/stock.html              |   4 +-
 app/templates/inventario/variantes.html         | 135 +++++++++++++---
 tests/test_inventario_mobile.py                  | 149 ++++++++++++++++++
 tests/test_inventario_movimentos_routes.py       |   8 +-
 tests/test_inventario_operacoes.py               |  43 +++++
 tests/test_inventario_routes.py                  |   2 +-
 tests/test_inventario_sem_stock.py               | 192 +++++++++++++++++++++++
 tests/test_inventario_stock.py                   |   9 +-
 tests/test_inventario_variantes.py               |  41 ++---
 22 files changed, 760 insertions(+), 76 deletions(-)
```

## 3. Resultados dos testes

Comando executado antes de cada commit local: `pytest -q tests/test_inventario*.py`.

| Momento | Resultado |
|---|---|
| Antes de `42e85af` | `418 passed, 3148 warnings in 57.98s` |
| Antes de `64785f8` | `419 passed, 3148 warnings in 57.54s` |
| Antes de `b0d0e6f` | `424 passed, 3168 warnings in 58.65s` |
| Antes de `4e7eb31` | `433 passed, 3252 warnings in 60.14s` |

Os avisos são de depreciação/legado já existentes (SQLAlchemy, `datetime.utcnow`, Flask-Login e cache do pytest). Não foram executados testes manuais em browser nem a suite completa de todo o projecto fora do módulo Inventário.

## 4. Tentativa de screenshots headless

Foi preparado um ambiente de inspecção local, mas não foi possível gerar screenshots:

- Não existem binários `chromium`, `chromium-browser`, `google-chrome`, `google-chrome-stable`, `firefox` nem `wkhtmltoimage`.
- Não estão instalados `playwright` nem `selenium` para Python.
- `npx` existe, mas não há `playwright` ou `puppeteer` disponíveis localmente (`npx --no-install` falhou).

**Limitação:** a validação visual em browser real a 380 px, a medição de contraste e a verificação de safe area/teclado ficaram por executar. A validação actual é estrutural (HTML/CSS/testes de rotas) e não substitui uma passagem visual manual. O relatório não afirma validação visual concluída.

## 5. Checklist de validação visual manual

Preparar dados: produto com variantes (com e sem tamanho/cor), artigo esgotado, artigo com stock baixo, artigo com stock normal, e testar os temas escuro e claro em 380×812 px e em desktop (>=1024 px).

- [ ] **Início:** link Início com classe `activo` e `aria-current="page"` no ecrã inicial.
- [ ] **Início:** aviso “em falta” abre `/inventario/stock?filtro=esgotados`; “quase a acabar” abre `filtro=baixo`; contagem coincide com a lista filtrada.
- [ ] **Início:** atalhos de configuração com contraste adequado e alvo de toque >=44 px.
- [ ] **Navegação desktop:** Início, Stock, Histórico, Produtos e Configuração > Categorias; item activo correcto em cada página.
- [ ] **Navegação mobile (<=699 px):** barra inferior fixa com 4 links (Início, Stock, Histórico, Produtos), estado activo em todas as páginas incluindo Início, foco de teclado visível, sem sobrepor conteúdo e respeitando a safe area inferior.
- [ ] **Variantes desktop (>=700 px):** tabela visível, cartões ocultos; SKU sem quebra; stock com vírgula e sem zeros finais (`12,5 un`, `5 un`); custo 4 casas e preço 2 casas com vírgula.
- [ ] **Variantes mobile (<=699 px):** tabela oculta, cartões visíveis; atributos vazios omitidos; nome/estado/stock destacados; acções com alvo >=44 px e sem overflow horizontal a 380 px.
- [ ] **Formulários:** campos/selects/botões coerentes, foco visível, `disabled` legível, erros com `aria-invalid`/mensagens associadas.
- [ ] **Quantidades:** texto `2,5` e `5`; `value` de inputs com ponto (`2.5`, `5`); confirmação preserva o valor sem o converter para vírgula.
- [ ] **Stock esgotado:** lista mostra “Sem stock — recebe primeiro”, botão Entregar desactivado com `aria-disabled="true"` e sem ligação ao formulário.
- [ ] **Pesquisa Entregar:** artigo esgotado sem link e com razão “não é possível entregar”; pesquisa Receber mantém link e mostra “Sem stock”.
- [ ] **Bloqueio servidor:** abrir `/inventario/entregar/<id>` de artigo esgotado redirecciona para a pesquisa com flash útil; POST de entrega/confirmação não grava movimento; receber continua permitido.
- [ ] **Temas/contraste:** estados esgotado/baixo/normal legíveis nos temas claro e escuro, sem opacidade global em esgotado nem cor fixa branca/preto.
- [ ] **PWA/cache:** CSS com `?v=11` e service worker `pipe-v7`; após deploy, recarregar a aplicação e confirmar que não fica CSS antigo em cache.

## 6. Instruções de deploy e rollback

Este trabalho está apenas em commits locais na branch `refactor/inventario-frontend`. Para disponibilizar em produção, é necessário primeiro integrar/publicar a branch no ramo usado pelo deploy, conforme o procedimento aprovado. Não há alterações de esquema, migrações, dependências nem ficheiros `.env`. A produção activa é o home server (Ubuntu + Docker Compose); PythonAnywhere mantém-se apenas como histórico.

### Home server

1. Antes de actualizar, preservar a imagem web actual com uma etiqueta de rollback:
   ```bash
   docker image tag pipe:web pipe:web-<AAAAMMDD>-pre-deploy
   ```
2. Confirmar o checkout e actualizar o código no ramo/branch aprovado (`git log -1 --oneline` e `git pull`, ou `git fetch`/checkout conforme o ramo usado pelo servidor).
3. Reconstruir e arrancar o serviço:
   ```bash
   docker compose up -d --build pipe
   ```
4. Confirmar `docker compose ps` e consultar `docker compose logs --tail=100 pipe`.

`git pull` não é suficiente no home server porque os templates e o CSS são servidos a partir da imagem do contentor; é necessário rebuild.

### Rollback — home server

O rollback não se limita a repor o commit: é necessário repor também a **imagem anterior etiquetada** antes de recriar o contentor.

1. Repor no checkout do servidor o commit anterior aprovado (por exemplo, `a087374` para este refactor) ou fazer revert do commit de deploy no ramo de produção.
2. Reapontar a etiqueta `pipe:web` para a imagem anterior preservada antes do deploy:
   ```bash
   docker tag pipe:web-<AAAAMMDD>-pre-deploy pipe:web
   ```
3. Recriar o contentor a partir da imagem anterior, sem rebuild:
   ```bash
   docker compose up -d --no-deps --force-recreate pipe
   ```
4. Confirmar `docker compose ps`, consultar os logs e validar o comportamento. Manter as etiquetas `pre-deploy` para permitir rollbacks adicionais.

Convenção de exemplo já usada em deploys anteriores deste projecto: `pipe:web-20261207-pre-deploy` repronta para `pipe:web` com `docker tag` e recriação com `docker compose up -d --no-deps --force-recreate pipe`. Não há migrações a reverter.

### PythonAnywhere (histórico)

Depois de a alteração estar disponível no remoto, executar `git pull` e fazer **Reload** da aplicação web. `git pull` sozinho não recarrega o processo. Em rollback, repor o commit anterior no checkout/remoto e fazer novo Reload.

## 7. Trabalho preservado fora dos commits

Os planos/relatórios pré-existentes e restantes ficheiros não rastreados do repositório foram preservados e não incluídos nos commits dos Lotes A, B e C.
