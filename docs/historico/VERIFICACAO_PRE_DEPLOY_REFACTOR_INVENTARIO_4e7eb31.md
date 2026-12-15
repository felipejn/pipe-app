# Verificação pré-deploy do refactor do Inventário — HEAD `4e7eb31`

**Data:** 2026-12-15
**HEAD verificado:** `4e7eb31482bde8fa5d66122adaac4d1bd007fcdc` (`4e7eb31 lote C: bloqueia entrega sem stock e unifica estados de stock`)
**Branch:** `refactor/inventario-frontend`
**Alterações de código:** nenhumas nesta verificação.

## 1. Testes no worktree limpo do HEAD

Foi criado o worktree detached `/tmp/pipe-verify-4e7eb31` a partir de `4e7eb31`; `git status --short` estava vazio antes da execução.

Comando executado:

```text
pytest -q tests/test_inventario*.py
```

Resultado:

```text
433 passed, 3251 warnings in 61.22s (0:01:01)
```

Sem falhas. Os avisos são de depreciação/legado já existentes.

## 2. Alcance da página de Categorias em mobile (<=699 px)

A barra desktop `.inv-nav` fica oculta em `@media (max-width: 699px)` e a barra inferior `.inv-nav-mobile` tem apenas Início, Stock, Histórico e Produtos (não inclui Categorias directamente). Ainda assim, a página de Categorias é alcançável em mobile por dois caminhos visíveis:

1. **Início → Configuração → “Gerir categorias” → `/inventario/categorias`**
   Em `app/templates/inventario/inicio.html`, a secção `Configuração` contém `.inv-config-acoes` com o link `Gerir categorias` para `url_for('inventario.categorias')`. Esta secção não é ocultada por nenhuma regra mobile.
2. **Produtos → “Gerir categorias” → `/inventario/categorias`**
   Em `app/templates/inventario/produtos.html`, o cabeçalho `.inventario-cabecalho-acoes` contém o link `Gerir categorias` para `inventario.categorias`; na ausência de produtos existe ainda o link `Começar por gerir categorias`. Nenhuma regra CSS oculta estes links em mobile e `.inventario-link-categorias` tem alvo mínimo de 44 px.

A própria página `/inventario/categorias` inclui `_navegacao.html`, pelo que mantém a barra inferior mobile para navegação de regresso.

## 3. Reserva de espaço para a barra inferior e formulários no fundo

Em `app/static/css/pipe.css`, dentro de `@media (max-width: 699px)`:

- `.inv-nav-mobile` é `position: fixed; bottom: 0; z-index: 100;` e tem `padding: 0.35rem 0.5rem calc(0.35rem + env(safe-area-inset-bottom));` e `border-top: 1px solid ...`.
- Cada link `.inv-nav-mobile-link` tem `min-height: 48px`.
- `body:has(.inv-nav-mobile)` tem `padding-bottom: calc(4.5rem + env(safe-area-inset-bottom));`.

Cálculo estático da altura da barra: 48 px de link + 2 × 0,35 rem (11,2 px) de padding vertical + 1 px de border-top ≈ **60,2 px** + safe area inferior. O `padding-bottom` do body é 4,5 rem = **72 px** + safe area inferior, deixando cerca de **11,8 px** de folga acima da barra (a mesma `env(safe-area-inset-bottom)` é somada aos dois lados, pelo que a folga se mantém).

Todos os templates do Inventário incluem `inventario/_navegacao.html`, portanto o selector `body:has(.inv-nav-mobile)` aplica-se às páginas do módulo em mobile. Os formulários de operação (`operacao_form.html`), correção (`correcao_form.html`) e variantes (`variante_form.html`/`variantes_lote.html`, além das acções dos cartões em `variantes.html`) têm as acções no fluxo normal do documento (`.inventario-formulario-acoes` / `.inv-variante-acoes`), sem `position: fixed` ou `sticky`; o padding inferior do body garante espaço de scroll suficiente para que os botões no fundo passem acima da barra fixa. Não foi feita validação visual em browser (sem browser headless neste ambiente); a garantia é estática via CSS. Nota: `body:has(...)` requer suporte a `:has()` no browser.

## 4. Cache-buster do CSS e cache do service worker

No commit `a087374`:

- `app/templates/base.html`: `pipe.css?v=8`
- `app/static/sw.js`: `const CACHE = 'pipe-v4';`

No HEAD `4e7eb31`:

- `app/templates/base.html`: `pipe.css?v=11`
- `app/static/sw.js`: `const CACHE = 'pipe-v7';`

Confirmação: **11 > 8** e **7 > 4**, portanto ambos os valores actuais são superiores aos de `a087374`. Sequência intermédia: `42e85af`/`64785f8` usaram `v=9`/`pipe-v5`; `b0d0e6f` usou `v=10`/`pipe-v6`; `4e7eb31` usa `v=11`/`pipe-v7`.

## 5. Correção das instruções de deploy/rollback no relatório

Foi actualizada a secção 6 de `docs/historico/RELATORIO_REFACTOR_FRONTEND_INVENTARIO_LOTES_ABC.md`:

- O deploy no home server passa a indicar a preservação prévia da imagem actual com uma etiqueta `pipe:web-<AAAAMMDD>-pre-deploy`.
- O rollback passa a exigir **os dois passos**: repor o commit anterior aprovado no checkout e reapontar `pipe:web` para a imagem anterior etiquetada com `docker tag pipe:web-<AAAAMMDD>-pre-deploy pipe:web`, seguida de `docker compose up -d --no-deps --force-recreate pipe` e confirmação com `docker compose ps`/logs.
- Inclui a convenção já documentada no projecto (`pipe:web-20261207-pre-deploy`), sem migrações a reverter.

## 6. Como a branch pode chegar ao home server

Configuração local verificada:

```text
origin  git@github-pipe:felipejn/pipe-app.git (fetch)
origin  git@github-pipe:felipejn/pipe-app.git (push)
```

- O único remoto configurado é `origin` (GitHub, via alias SSH local `github-pipe`).
- A branch `refactor/inventario-frontend` **não tem upstream/remote configurado** (`branch.refactor/inventario-frontend.remote` e `.merge` ausentes); apenas `main` segue `origin/main`.
- Não foi feito push.

Consequência: a branch não consegue chegar ao home server directamente a partir deste repositório local enquanto não for publicada/transferida. Com autorização para publicar, o caminho natural é:

1. Enviar a branch para `origin`: `git push -u origin refactor/inventario-frontend` (não executado).
2. No home server, dentro da pasta do projecto que faz o deploy, confirmar primeiro se é um clone/checkout Git e qual o remoto/branch que segue, com:
   ```bash
   git remote -v
   git status --short
   git branch -vv
   ```
3. Actualizar o checkout do servidor:
   - se o deploy seguir `main`, integrar a branch em `main`, publicar e no servidor fazer `git pull`; ou
   - se o servidor puder seguir a branch, fazer `git fetch origin` e `git checkout refactor/inventario-frontend` / `git pull --ff-only origin refactor/inventario-frontend`.
4. Depois seguir o procedimento da secção 5: etiquetar a imagem actual como `pre-deploy`, reconstruir com `docker compose up -d --build pipe` e validar.

**Sobre “a pasta do servidor é um clone?”:** a documentação do projecto (`Estado_Atual.md` e relatórios de deploy) indica que o home server actualiza o código com `git pull`, o que pressupõe que a pasta de deploy seja um clone/checkout Git com remoto para o GitHub. Contudo, este repositório local não tem qualquer remoto para o home server nem acesso directo à pasta do servidor; portanto **não é possível confirmar localmente** o caminho, o remoto configurado nem se a pasta do servidor é efectivamente um clone. Essa confirmação tem de ser feita no próprio servidor com os comandos acima. Se não for um clone, seria necessário clonar o repositório no servidor ou transferir a branch por outro método (por exemplo, `git bundle`/patch) antes do deploy.
