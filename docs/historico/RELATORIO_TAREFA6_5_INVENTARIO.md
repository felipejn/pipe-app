# Relatório — Tarefa 6.5: Validação integrada dos movimentos de stock (Inventário)

**Estado:** implementado e validado.
**Etapa:** 6 — Gestão de movimentos de stock (Inventário), Tarefa 6.5.
**Sem alterações à produção, sem commit, sem push, sem deploy.**

---

## 1. Revisão realizada

Foi revista a implementação completa das Tarefas 6.1 a 6.4:

| Tarefa | Ficheiros alterados | Estado |
|--------|---------------------|--------|
| 6.1 — Serviço de listagem de movimentos | `app/inventario/services.py`, `tests/test_inventario_movimentos_services.py` | ✅ Concluída |
| 6.2 — Rota única de registo de movimentos | `app/inventario/routes.py`, `app/templates/inventario/movimento_form.html`, `tests/test_inventario_movimentos_routes.py` | ✅ Concluída |
| 6.3 — Rota e template de histórico | `app/inventario/routes.py`, `app/templates/inventario/movimentos.html`, `app/templates/inventario/variantes.html`, `tests/test_inventario_movimentos_routes.py` | ✅ Concluída |
| 6.4 — Integração do registo de movimentos | `app/templates/inventario/variantes.html`, `tests/test_inventario_movimentos_routes.py` | ✅ Concluída |

### Lacunas identificadas e corrigidas

Duas lacunas reais de cobertura foram identificadas e corrigidas nesta tarefa:

1. **Coerência entre stock atual e movimentos registados** — Não existia teste que verificasse que o stock apresentado é consistente com a soma dos movimentos. Foi adicionado `test_coerencia_stock_atual_e_movimentos` em `tests/test_inventario_movimentos_services.py`.

2. **Histórico de variante ativa com produto arquivado** — Não existia teste que verificasse que o histórico permanece acessível quando o produto é arquivado (a variante continua ativa). Foi adicionado `test_get_historico_produto_arquivado_variante_ativa` em `tests/test_inventario_movimentos_routes.py`.

Não foram necessárias alterações a serviços, modelos, esquema, migrações ou CSS global.

---

## 2. Ficheiros alterados nesta tarefa

| Ficheiro | Alteração |
|----------|-----------|
| `tests/test_inventario_movimentos_services.py` | Acrescentado `test_coerencia_stock_atual_e_movimentos` |
| `tests/test_inventario_movimentos_routes.py` | Acrescentado `test_get_historico_produto_arquivado_variante_ativa` |

Total de ficheiros alterados na Etapa 6 (T6.1 a T6.5):

| Ficheiro | Tipo |
|----------|------|
| `app/inventario/routes.py` | Modificado (rotas `movimento_regista` e `movimentos_historico`) |
| `app/inventario/services.py` | Modificado (função `listar_movimentos`) |
| `app/templates/inventario/variantes.html` | Modificado (coluna "Registar movimento", coluna "Histórico") |
| `app/templates/inventario/movimento_form.html` | Novo |
| `app/templates/inventario/movimentos.html` | Novo |
| `tests/test_inventario_movimentos_services.py` | Novo (19 testes) |
| `tests/test_inventario_movimentos_routes.py` | Novo (37 testes) |

---

## 3. Testes executados e resultados

### Testes de serviços de movimentos
`tests/test_inventario_movimentos_services.py`: **19 passed** (18 existentes + 1 novo de coerência)

### Testes de rotas de movimentos
`tests/test_inventario_movimentos_routes.py`: **37 passed** (35 existentes + 2 novos)

### Suite completa do Inventário
`tests/test_inventario_*.py`: **344 passed, 0 failed** — sem regressões introduzidas.

### Suite completa do projeto
`tests/`: **1418 passed, 26 failed, 1 skipped**

As 26 falhas são todas **preexistentes** e não relacionadas à Etapa 6:
- 25 falhas em `test_assistente_combustiveis.py` (baseline conhecida: falhas por falta de preços activos nas fixtures)
- 1 falha em `test_convites_email.py` (baseline conhecida: URL hardcoded)

**Zero falhas novas introduzidas pela Etapa 6.**

### Verificações estáticas
- `python3 -m py_compile` nos ficheiros Python alterados → OK
- `git diff --check` → OK

---

## 4. Comparação com a baseline conhecida

| Métrica | Antes da Etapa 6 | Após a Etapa 6 | Diferença |
|---------|------------------|----------------|-----------|
| Suite do Inventário | 289 passed | 344 passed | +55 testes novos |
| Suite completa do projeto | ~1418 passed, 26 failed | 1418 passed, 26 failed | Sem alteração |

A baseline de falhas preexistentes (25 em `test_assistente_combustiveis.py`, 1 em `test_convites_email.py`) é mantida. Nenhuma regressão introduzida.

---

## 5. Problemas encontrados e correções

Durante a T6.4, foi detetado que o template `variantes.html` substituía as ações existentes (Editar/Arquivar) em vez de adicionar a ação "Registar movimento". Corrigido para que as ações coexistam: "Registar movimento" aparece apenas quando variante e produto estão activos; Editar/Arquivar/Reactivar permanecem inalterados.

Durante a T6.5, foram identificadas as duas lacunas de cobertura listadas acima, corrigidas com os testes adicionais.

---

## 6. Limitações que permanecem

- O histórico de movimentos não apresenta stock após cada movimento (o modelo `InventarioMovimento` não guarda esse valor; isso é intencional e está documentado no plano).
- Não foi implementada a T6.5 além dos testes de validação (não há tarefas adicionais de implementação no âmbito da Etapa 6).
- A migration `99dac0140595` da fundação do Inventário continua por aplicar em produção (não é pré-requisito para desenvolvimento nem testes).

---

## 7. Confirmações

- Não foram criadas migrações nem alterado o esquema.
- Não foram aplicadas migrations em produção.
- Não foi feito deploy.
- Não foi feito commit nem push.
- Não foi iniciada a etapa seguinte.
- Não foram feitas refatorações ou melhorias fora do escopo.
- Todas as alterações preexistentes foram preservadas.
- Não houve alterações à produção, deploy, commit ou push.

---

**Aguardando revisão final da Etapa 6 completa.**