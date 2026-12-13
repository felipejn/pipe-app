# Relatório — Tarefa 6.2: Registo de movimentos de stock (Inventário)

**Estado:** implementado e validado.
**Etapa:** 6 — Gestão de movimentos de stock (Inventário), Tarefa 6.2.
**Sem alterações à produção, sem commit, sem push, sem deploy.**

---

## 1. Ficheiros alterados

| Ficheiro | Alteração |
|----------|-----------|
| `app/inventario/routes.py` | Import de `MovimentoForm`; nova rota `GET/POST /variantes/<int:variante_id>/movimentos` (endpoint `movimento_regista`). |
| `app/templates/inventario/movimento_form.html` | Novo template do formulário de registo de movimento. |
| `tests/test_inventario_movimentos_routes.py` | Novo ficheiro com 16 testes focados de rotas. |

Não foram alterados serviços, modelos, esquema, migrações nem CSS global.

---

## 2. Implementação realizada

### Rota única `movimento_regista` (`app/inventario/routes.py`)

Endpoint `GET/POST /variantes/<int:variante_id>/movimentos`:

- `@login_required`, proteção de módulo ativo (via `before_request` do blueprint), CSRF ativo, rate limit 10 pedidos POST por minuto (`@limiter.limit('10/minute', methods=['POST'])`), seguindo o padrão real do projeto.
- Valida existência e propriedade da variante via `_variante_ou_404` → 404 para variante inexistente ou alheia.
- Obtém o produto via `services.obter_produto`.
- **GET:** apresenta o formulário apenas se a variante e o produto estiverem activos. Variante arquivada/inactiva ou produto inactivo/arquivado → flash de aviso e redirect para `variantes_listagem`.
- **POST:** valida `MovimentoForm` e despacha por `form.tipo.data`:
  - `entrada` → `services.registar_entrada(...)`
  - `saida` → `services.registar_saida(...)`
  - `ajuste` → `services.registar_ajuste(..., sentido=form.sentido.data)`, respeitando o sentido.
- Tratamento de exceções conforme os padrões existentes:
  - `NaoEncontrado` → 404.
  - `ValidacaoInventario` → flash `erro` com a mensagem.
  - `StockInsuficiente` → flash `erro` com a mensagem (ex.: "A operação deixaria o stock negativo.").
  - `ConflitoConcorrencia` → flash "A base de dados está temporariamente ocupada. Tenta novamente."
  - `IntegridadeInventario` → log da exceção + flash genérico (sem expor detalhes internos).
- Submissões inválidas **não criam movimento** (validação do formulário impede a chamada ao serviço).
- Sucesso → flash "Movimento registado." e redirect para `variantes_listagem` (página já existente, não antecipa a T6.3).

### Template `movimento_form.html` (novo)

- Estende `base.html`, inclui `inventario/_navegacao.html`.
- Cabeçalho com nome do produto, SKU e tamanho/cor da variante para contextualizar.
- Formulário móvel-first (`formulario inventario-formulario`, `novalidate`) com `{{ form.hidden_tag() }}` (CSRF).
- Campos reais do `MovimentoForm`: tipo (select), sentido (select), quantidade (decimal, 3 casas), motivo (select), nota (textarea), data/hora do movimento (DateTimeLocalField).
- JS inline (padrão já usado no projeto) para mostrar o campo sentido apenas quando o tipo é `ajuste`; oculta e limpa o sentido em entrada/saída.
- Validação e mensagens de erro visíveis por campo (`erro-campo`, `aria_invalid`, `aria_describedby`).
- Botões "Registar movimento" (primário) e "Cancelar" (secundário) para a listagem de variantes.

---

## 3. Testes executados e resultados

### Novos testes (`tests/test_inventario_movimentos_routes.py`)

16 testes, todos aprovados:

- GET exige login (redirect) e módulo ativo (403).
- GET variante inexistente → 404; variante alheia → 404.
- GET variante arquivada → redirect com aviso (não apresenta formulário).
- GET produto inactivo → redirect com aviso.
- GET variante activa apresenta formulário com CSRF, SKU, tipo entrada/saída/ajuste.
- POST entrada → cria movimento, stock atualiza, redirect 302.
- POST saída → cria movimento, stock reduz, redirect 302.
- POST ajuste com sentido → cria movimento com sentido.
- POST ajuste sem sentido → não cria movimento, erro de validação apresentado.
- POST quantidade inválida (0) → não cria movimento.
- POST saída maior que stock → não cria movimento, erro "A operação deixaria o stock negativo.".
- POST sem CSRF token → 400, não cria movimento.
- Rate limit POST → 429 após o limite.
- POST em variante arquivada → não cria movimento (redirect com aviso).
- POST com produto inactivo/arquivado (variante activa) → não cria movimento (redirect com aviso). Rejeição garantida tanto pela rota como pelo serviço (`_validar_produto_activo`).

Resultado: `17 passed`.

### Suite do Inventário (regressão)

Execução de `tests/test_inventario_*.py`:

- `324 passed, 0 failed` (323 anteriores + 1 novo).
- Sem regressões introduzidas.

### Verificações estáticas

- `python3 -m py_compile app/inventario/routes.py tests/test_inventario_movimentos_routes.py` → OK.
- `git diff --check` → OK.

Avisos (warnings) são os pré-existentes do projeto (`datetime.utcnow()` deprecation, `Query.get()` legacy, cache de pytest sem permissão de escrita) — não introduzidos por esta tarefa.

---

## 4. Limitações ou problemas

- O histórico de movimentos (Tarefa 6.3) não foi implementado nesta tarefa, conforme o escopo. O redirect após sucesso aponta para a listagem de variantes já existente.
- Não se alterou o CSS global; o template reutiliza as classes existentes do design system (`formulario`, `campo-formulario`, `form-control`, `erro-campo`, `btn-primario`, `btn-secundario`, `secao-acoes`).
- Não se criou migração nem se alterou esquema: o modelo `InventarioMovimento` já existe na migration `99dac0140595`.

### Verificação pontual — rejeição de produto inactivo/arquivado

- Foi confirmado no código que `_registar_movimento` chama `_validar_produto_activo(produto)` antes de qualquer escrita, rejeitando com `ValidacaoInventario` quando `not produto.ativo or produto.arquivado`. Esta rejeição é garantida pelo serviço, **independentemente da rota**.
- A rota da Tarefa 6.2 também faz esta verificação antes de chamar o serviço (flash de aviso + redirect), mas o serviço por si só já bloqueia a operação.
- Foi adicionado o teste `test_post_produto_inactivo_nao_cria_movimento` que demonstra que o POST não cria movimento quando o produto está inactivo (mesmo com a variante activa).

---

## 5. Confirmações

- Não foram alterados serviços, modelos, esquema ou migrações.
- Não foi criado nem alterado CSS global sem necessidade justificada.
- Não foram aplicadas migrations em produção.
- Não foi feito deploy.
- Não foi feito commit nem push.
- Todas as alterações preexistentes foram preservadas.

---

**Aguardando revisão antes de iniciar a Tarefa 6.3.**