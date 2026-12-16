# Relatório — Tarefa 5.2: Criação e Edição Individual de Variantes

**Estado:** implementado e validado.  
**Âmbito:** rotas GET/POST para criar e editar variantes, template partilhado `variante_form.html`, ligações na listagem.  
**Não implementado nesta tarefa:** criação em lote (5.4) e arquivo/reactivação (5.5).

---

## Ficheiros alterados

| Ficheiro | Alteração |
|----------|-----------|
| `app/inventario/routes.py` | Adicionada `VarianteForm` às importações; novas rotas `variante_nova` (`GET/POST /produtos/<int:produto_id>/variantes/nova`) e `variante_editar` (`GET/POST /variantes/<int:variante_id>/editar`). |
| `app/templates/inventario/variante_form.html` | Novo template partilhado para criar e editar, mobile-first, seguindo o padrão de `produto_form.html`. |
| `app/templates/inventario/variantes.html` | Adicionado botão "Nova variante" no cabeçalho e coluna "Ações" com ligação "Editar" em cada linha da tabela. |
| `tests/test_inventario_variantes_form.py` | Novo ficheiro de testes (23 testes). |
| `tests/test_inventario_variantes.py` | Ajustado teste de ligações (edição agora existe; arquivo/reactivação ainda não). |

---

## Detalhe da implementação

### Rota `variante_nova` (`GET/POST /produtos/<int:produto_id>/variantes/nova`)

- `@login_required` + `before_request` do blueprint (módulo `inventario` ativo) + rate limit 10/min em POST.
- Valida o produto com `services.obter_produto(current_user.id, produto_id)` → 404 se inexistente ou alheio.
- GET: renderiza `variante_form.html` com formulário vazio.
- POST: valida `VarianteForm`; constrói `campos` para o serviço:
  - `sku`: enviado apenas se preenchido; se vazio, omite a chave → `criar_variante` gera SKU automático (`SPZ-000001`, …).
  - Campos opcionais (`tamanho`, `cor`, `custo`, `preco`, `stock_minimo`, `unidade`): incluídos apenas se presentes em `request.form` (padrão existente em `produto_editar`).
- Erros: `NaoEncontrado` → 404; `ValidacaoInventario` → flash `erro`; `ConflitoConcorrencia` → flash ocupado; `IntegridadeInventario` → log + flash genérico.
- Sucesso: flash `sucesso` e redireção para a listagem de variantes do produto.

### Rota `variante_editar` (`GET/POST /variantes/<int:variante_id>/editar`)

- `@login_required` + rate limit 10/min em POST.
- Busca a variante via `services.listar_variantes(current_user.id, produto_id=None, incluir_arquivadas=True)` → 404 se não encontrada ou alheia.
- Obtém o produto com `services.obter_produto(current_user.id, variante.produto_id)` → 404 se alheio.
- GET: preenche `VarianteForm` com os valores atuais da variante (`sku`, `tamanho`, `cor`, `custo`, `preco`, `stock_minimo`, `unidade`).
- POST: constrói `campos` idêntico à criação; `sku` omitido se vazio → preserva o SKU atual (serviço `_normalizar_sku` com `sku_actual`).
- `editar_variante` rejeita variantes arquivadas (`ValidacaoInventario`) → flash `erro`.
- Erros e sucesso seguem o mesmo padrão da criação.

### Template `variante_form.html`

- Estende `base.html`, inclui `_navegacao.html`.
- Campos: SKU (com dica de geração automática), tamanho, cor, custo (4 casas), preço (2 casas), stock mínimo (3 casas), unidade.
- Validação com `aria-invalid`, `erro-campo`, flash messages.
- Botões: guardar/cancelar, mobile-first com classes `inventario-formulario`.

### Template `variantes.html` (ajustado)

- Cabeçalho: botão "Nova variante" (`variante_nova`) + "Voltar ao produto".
- Tabela: coluna "Ações" com ligação "Editar" (`variante_editar`) por variante.
- Não apresenta ligações para arquivo/reactivação (endpoints ainda inexistentes — Tarefa 5.5).

---

## Testes (`tests/test_inventario_variantes_form.py`)

23 testes, todos a passar:

**Nota:** são 21 funções de teste, das quais duas são parametrizadas (`test_criacao_exige_modulo_activo` e `test_edicao_exige_modulo_activo`, cada uma com os valores `None` e `False`), somando 23 casos no total.

| Teste | O que valida |
|-------|-------------|
| `test_criacao_exige_login` | Sem login → redirect para login. |
| `test_criacao_exige_modulo_activo` | Módulo inativo → 403. |
| `test_criacao_produto_inexistente_devolve_404` | Produto inexistente → 404. |
| `test_criacao_produto_alheio_devolve_404` | Produto alheio → 404. |
| `test_criacao_get_renderiza_formulario` | GET renderiza formulário com todos os campos. |
| `test_criacao_sku_vazio_gera_automaticamente` | SKU vazio → geração automática `SPZ-…`. |
| `test_criacao_sku_manual_preservado` | SKU manual → preservado. |
| `test_criacao_sku_duplicado_rejeitado` | SKU duplicado → flash de erro. |
| `test_criacao_combo_duplicada_rejeitada` | Combo tamanho/cor duplicada → flash de erro. |
| `test_criacao_campos_opcionais_omitidos` | Opcionais omitidos → valores default/None. |
| `test_edicao_exige_login` | Sem login → redirect. |
| `test_edicao_exige_modulo_activo` | Módulo inativo → 403. |
| `test_edicao_variante_inexistente_devolve_404` | Variante inexistente → 404. |
| `test_edicao_variante_alheia_devolve_404` | Variante alheia → 404 (GET e POST). |
| `test_edicao_get_preenche_formulario` | GET preenche com valores atuais. |
| `test_edicao_actualiza_campos` | POST atualiza todos os campos. |
| `test_edicao_sku_vazio_preserva_sku_atual` | SKU vazio na edição → preserva SKU atual. |
| `test_edicao_campos_opcionais_omitidos_preservam_valores` | Opcionais omitidos preservam; enviados vazios limpam. |
| `test_edicao_variante_arquivada_rejeitada` | Variante arquivada → erro de domínio. |
| `test_post_criacao_exige_csrf` | POST sem CSRF → 400. |
| `test_post_edicao_exige_csrf` | POST sem CSRF → 400. |

---

## Resultados de validação

- `python3 -m py_compile app/inventario/routes.py` — OK.
- `git diff --check` — limpo.
- `pytest tests/test_inventario_variantes_form.py -q` — **23 passed**.
- `pytest tests/test_inventario_*.py -q` (suite do Inventário) — **243 passed**, sem regressões.

---

## Limitações / por validar

- A edição usa `listar_variantes` com `produto_id=None` para encontrar a variante (lista todas as variantes do utilizador). Não há serviço `obter_variante` individual nos serviços existentes. Esta abordagem é funcional mas não ótima para utilizadores com muitas variantes.
- A migration `99dac0140595` não está aplicada em produção; não é pré-requisito para testes (BD isolada). Fica para o deploy.
- Não houve validação visual interativa (sem navegador disponível no ambiente).
- Criação em lote (5.4) e arquivo/reactivação (5.5) ainda não implementados.

---

## Publicação

Envio para qurl.sh com `curl -T` e apresento o link direto abaixo.
