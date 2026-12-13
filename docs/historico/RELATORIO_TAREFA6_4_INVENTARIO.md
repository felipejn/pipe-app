# Relatório — Tarefa 6.4: Integração do registo de movimentos (Inventário)

**Estado:** implementado e validado.
**Etapa:** 6 — Gestão de movimentos de stock (Inventário), Tarefa 6.4.
**Sem alterações à produção, sem commit, sem push, sem deploy.**

---

## 1. Ficheiros alterados

| Ficheiro | Alteração |
|----------|-----------|
| `app/templates/inventario/variantes.html` | Adicionada coluna/ação "Registar movimento" na tabela de variantes, visível apenas quando variante e produto estão ambos activos. |
| `tests/test_inventario_movimentos_routes.py` | 5 novos testes de apresentação (integração UI). |

Não foram alterados serviços, modelos, formulários, esquema, migrações nem CSS global.

---

## 2. Implementação realizada

### Template `variantes.html`

- Nova coluna "Registar movimento" na tabela de variantes.
- A ação "Registar movimento" (link para `inventario.movimento_regista`) é apresentada **apenas quando**:
  - `produto.ativo` é True e `produto.arquivado` é False, **e**
  - `variante.ativo` é True e `variante.arquivada` é False.
- Para variantes arquivadas: não apresenta "Registar movimento" (apenas "Reactivar").
- Para produtos inativos/arquivados: não apresenta "Registar movimento".
- O link "Ver histórico" permanece disponível para **todas** as variantes (activas e arquivadas), sem alterações.
- As ações existentes (Editar/Arquivar ou Reactivar) são preservadas — "Registar movimento" é uma ação adicional, não substitutiva.
- Reutiliza classes CSS existentes (`btn-secundario`, `btn-pequeno`) — nenhuma alteração de CSS global.
- Não foram criadas novas rotas; usa a rota já existente `movimento_regista`.

---

## 3. Testes executados e resultados

### Novos testes (`tests/test_inventario_movimentos_routes.py`)

5 testes novos, todos aprovados:

- Variante activa + produto activo: ação "Registar movimento" visível, link aponta para a variante correta, link de histórico presente.
- Variante arquivada: ação "Registar movimento" ausente, link de histórico presente.
- Produto inativo: ação "Registar movimento" ausente, link de histórico presente.
- Link de registo de movimento aponta para a URL correta da variante.
- Link de histórico disponível em todos os casos.

Resultado: `5 passed` (total de 35 testes no ficheiro).

### Suite do Inventário (regressão)

Execução de `tests/test_inventario_*.py`:

- `342 passed, 0 failed`.
- Os 2 testes existentes que verificavam "Editar"/"Arquivar" continuam a passar (a ação "Registar movimento" é adicional, não substitutiva).
- Sem regressões introduzidas.

### Verificações estáticas

- `python3 -m py_compile app/inventario/routes.py tests/test_inventario_movimentos_routes.py` → OK.
- `git diff --check` → OK.

Avisos (warnings) são os pré-existentes do projeto — não introduzidos por esta tarefa.

---

## 4. Limitações ou problemas

- Não se alterou CSS global; o template reutiliza classes existentes do design system.
- Não se criou migração nem se alterou esquema.
- A Tarefa 6.5 (testes adicionais e relatório final) não foi iniciada, conforme o escopo.

---

## 5. Confirmações

- Não foram alterados serviços, modelos, formulários ou esquema.
- Não foi criado nem alterado CSS global sem necessidade justificada.
- Não foram aplicadas migrations em produção.
- Não foi feito deploy.
- Não foi feito commit nem push.
- Todas as alterações preexistentes foram preservadas.

---

**Aguardando revisão antes de iniciar a Tarefa 6.5.**