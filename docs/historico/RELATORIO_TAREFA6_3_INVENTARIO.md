# Relatório — Tarefa 6.3: Histórico de movimentos (Inventário)

**Estado:** implementado e validado.
**Etapa:** 6 — Gestão de movimentos de stock (Inventário), Tarefa 6.3.
**Sem alterações à produção, sem commit, sem push, sem deploy.**

---

## 1. Ficheiros alterados

| Ficheiro | Alteração |
|----------|-----------|
| `app/inventario/routes.py` | Nova rota `GET /variantes/<int:variante_id>/movimentos/historico` (endpoint `movimentos_historico`). |
| `app/templates/inventario/movimentos.html` | Novo template de histórico com paginação, filtros e stock atual. |
| `app/templates/inventario/variantes.html` | Link "Ver histórico" adicionado para todas as variantes (incluindo arquivadas). |
| `tests/test_inventario_movimentos_routes.py` | 15 novos testes focados de rotas do histórico. |

Não foram alterados serviços, modelos, esquema nem migrações. Não foi alterado CSS global.

---

## 2. Implementação realizada

### Rota `movimentos_historico` (`app/inventario/routes.py`)

Endpoint `GET /variantes/<int:variante_id>/movimentos/historico`:

- `@login_required`, proteção de módulo ativo (via `before_request` do blueprint).
- Valida existência e propriedade da variante via `_variante_ou_404` → 404 para variante inexistente ou alheia.
- Permite consultar histórico de variantes arquivadas.
- Parâmetros GET: `tipo`, `motivo`, `data_de`, `data_ate`, `pagina`, `por_pagina`.
- Usa `services.listar_movimentos(...)` para obter os movimentos, sem duplicar filtros ou regras de negócio na rota.
- Validação segura de paginação (`pagina` ≥ 1, `por_pagina` entre 1 e 100).
- Validação de datas delegada ao serviço (`listar_movimentos` já valida formato e intervalo invertido).
- Tratamento de erros sem erro 500:
  - `NaoEncontrado` → 404.
  - `ValidacaoInventario` → flash de erro + redirect preservando filtros.
  - `ConflitoConcorrencia` → flash de erro + redirect.
  - `IntegridadeInventario` → log + flash genérico + redirect.
- Mostra filtros aplicados (selects e inputs preenchidos com os valores atuais).
- Permite limpar filtros (link "Limpar filtros" sem parâmetros).
- Paginação com links "Anterior"/"Seguinte", preservando todos os filtros na URL.
- Mostra stock atual da variante de forma explícita e separada (via `obter_stock_variante` e `obter_estado_stock`).
- Não calcula nem apresenta stock após cada movimento.

### Template `movimentos.html` (novo)

- Estende `base.html`, inclui `inventario/_navegacao.html`.
- Cabeçalho com nome do produto, SKU e tamanho/cor da variante.
- Secção "Stock atual" com valor e estado (esgotado / stock baixo / normal), claramente identificada e separada do histórico.
- Formulário de filtros (tipo, motivo, data de início, data de fim) com botão "Filtrar" e link "Limpar filtros".
- Tabela de movimentos com colunas: Data/Hora, Tipo, Sentido, Quantidade, Motivo, Nota.
- Paginação com navegação entre páginas, preservando filtros.
- Estados vazios: "Ainda não há movimentos" ou "Sem resultados".

### Link na listagem de variantes (`variantes.html`)

- Nova coluna "Histórico" com link "Ver histórico" para todas as variantes (activas e arquivadas).

---

## 3. Testes executados e resultados

### Novos testes (`tests/test_inventario_movimentos_routes.py`)

15 testes novos, todos aprovados:

- GET histórico exige login (redirect) e módulo ativo (403).
- GET histórico variante inexistente → 404; variante alheia → 404.
- GET histórico de variante activa apresenta movimentos e stock atual.
- GET histórico de variante sem movimentos → estado vazio.
- GET histórico de variante arquivada → histórico OK.
- Filtros de tipo, motivo e datas (verificação por número de linhas na tabela).
- Data inválida → redirect com flash de erro.
- Intervalo de datas invertido → redirect com flash de erro.
- Paginação preserva filtros nos links.
- Link "Ver histórico" presente na listagem de variantes.

Resultado: `15 passed` (total de 31 testes no ficheiro).

### Suite do Inventário (regressão)

Execução de `tests/test_inventario_*.py`:

- `338 passed, 0 failed` (323 anteriores + 15 novos).
- Sem regressões introduzidas.

### Verificações estáticas

- `python3 -m py_compile app/inventario/routes.py tests/test_inventario_movimentos_routes.py` → OK.
- `git diff --check` → OK.

Avisos (warnings) são os pré-existentes do projeto — não introduzidos por esta tarefa.

---

## 4. Limitações ou problemas

- O registo de movimentos (T6.2) e a integração de botões na listagem (T6.4/T6.5) não fazem parte desta tarefa.
- Não se alterou o CSS global; o template reutiliza as classes existentes do design system.
- Não se criou migração nem se alterou esquema: o modelo `InventarioMovimento` já existe na migration `99dac0140595`.

---

## 5. Confirmações

- Não foram alterados serviços, modelos, esquema ou migrações.
- Não foi criado nem alterado CSS global sem necessidade justificada.
- Não foram aplicadas migrations em produção.
- Não foi feito deploy.
- Não foi feito commit nem push.
- Todas as alterações preexistentes foram preservadas.

---

**Aguardando revisão antes de iniciar a Tarefa 6.4.**