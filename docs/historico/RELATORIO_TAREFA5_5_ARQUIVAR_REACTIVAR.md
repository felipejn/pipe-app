# Relatório — Tarefa 5.5: Arquivar e Reativar Variantes

**Estado:** implementado e validado.  
**Âmbito:** rotas `variante_arquivar` e `variante_reactivar` (POST), ações na listagem de variantes, testes de arquivo/reativar.

---

## Ficheiros alterados

| Ficheiro | Alteração |
|----------|-----------|
| `app/inventario/routes.py` | Reutiliza serviços existentes; novas rotas `variante_arquivar` e `variante_reactivar` (POST apenas), helper `_variante_ou_404`. |
| `app/templates/inventario/variantes.html` | Coluna "Ações" mostra "Editar" + "Arquivar" para variantes ativas, e "Reactivar" para variantes arquivadas. Formulários inline POST com confirmação via `confirm()` e CSRF. |
| `app/static/css/pipe.css` | Estilos `.acao-inlinia` para alinhar os formulários de ação na linha da tabela. |
| `tests/test_inventario_variantes_form.py` | Acrescentados 19 testes de arquivo/reativar. |
| `tests/test_inventario_variantes.py` | Atualizado teste de ligações (arquivar agora existe para variantes ativas). |

**Não alterados:** `app/inventario/services.py` (`eliminar_variante` e `reactivar_variante` já existiam e são reutilizados tal qual), `app/inventario/forms.py`.

---

## Implementação

### Rotas

#### `POST /variantes/<int:variante_id>/arquivar` (`variante_arquivar`)

- `@login_required` + rate limit 10/min em POST.
- Localiza a variante via `services.listar_variantes(user_id, produto_id=None, incluir_arquivadas=True)` → 404 se inexistente ou alheia.
- Chama `services.eliminar_variante(current_user.id, variante_id)`. O serviço decide: elimina fisicamente se não houver movimentos, ou arquiva preservando o histórico.
- Flash: "Variante arquivada. O histórico de movimentos foi preservado." ou "Variante eliminada."
- Erros: `NaoEncontrado` → 404; `ValidacaoInventario` → flash erro; `ConflitoConcorrencia` → flash ocupado; `IntegridadeInventario` → log + flash genérico.
- Redirect para a listagem de variantes do produto.

#### `POST /variantes/<int:variante_id>/reactivar` (`variante_reactivar`)

- Mesma autenticação, isolamento e tratamento de erros.
- Chama `services.reactivar_variante(current_user.id, variante_id)`. O serviço rejeita se o produto estiver arquivado/inativo.
- Flash: "Variante reactivada."
- Redirect para a listagem de variantes do produto.

### Regras de negócio (sem duplicação nas rotas)

- A decisão entre eliminar e arquivar pertence ao serviço `eliminar_variante()`.
- Variante com movimentos → arquivada (histórico preservado).
- Variante sem movimentos → eliminada fisicamente.
- Reativação bloqueada se o produto estiver arquivado (serviço `reactivar_variante` lança `ValidacaoInventario`).
- Variantes arquivadas não podem ser editadas (template não mostra "Editar" para arquivadas).
- Isolamento por utilizador: 404 para variantes alheias ou inexistentes.

---

## Interface

- Ações exclusivamente por POST, com proteção CSRF (`{{ csrf_token() }}` nos formulários inline).
- Confirmação de intenção via `onsubmit="return confirm('...')"`.
- Mensagens de sucesso/erro através de flash.
- Após a operação, regresso à listagem do produto.
- Design mobile-first, consistente com o restante módulo (botões `.btn-pequeno`, formulários inline).

---

## Testes (`tests/test_inventario_variantes_form.py`)

19 testes, todos a passar:

| Teste | O que valida |
|-------|-------------|
| `test_arquivar_exige_login` | Sem login → redirect. |
| `test_reactivar_exige_login` | Sem login → redirect. |
| `test_arquivar_exige_modulo_activo` | Módulo inativo (`None` / `False`) → 403 (parametrizado). |
| `test_reactivar_exige_modulo_activo` | Módulo inativo → 403 (parametrizado). |
| `test_arquivar_variante_inexistente_devolve_404` | Variante inexistente → 404. |
| `test_reactivar_variante_inexistente_devolve_404` | Variante inexistente → 404. |
| `test_arquivar_variante_alheia_devolve_404` | Variante alheia → 404. |
| `test_reactivar_variante_alheia_devolve_404` | Variante alheia → 404. |
| `test_arquivar_rejeita_get` | GET na ação → 405. |
| `test_reactivar_rejeita_get` | GET na ação → 405. |
| `test_post_arquivar_exige_csrf` | POST sem CSRF → 400. |
| `test_post_reactivar_exige_csrf` | POST sem CSRF → 400. |
| `test_arquivar_variante_sem_movimentos_elimina` | Sem movimentos → eliminada fisicamente, zero variantes. |
| `test_arquivar_variante_com_movimentos_arquiva_e_preserva_historico` | Com movimentos → arquivada, histórico preservado na BD. |
| `test_reactivar_variante_arquivada` | Variante arquivada → reactivada com sucesso. |
| `test_reactivar_bloqueado_se_produto_arquivado` | Produto arquivado → reativação rejeitada. |
| `test_listagem_apresenta_acoes_arquivar_reactivar` | Listagem mostra Arquivar (ativa) / Reactivar (arquivada). |

---

## Regras respeitadas

- **Não há alteração de modelos, serviços ou migrações.** Os serviços existentes são reutilizados tal qual.
- **Não há duplicação de regras de negócio nas rotas.** A decisão eliminar-vs-arquivar pertence ao serviço.
- **Sem commit, push, migration nem deploy.**

---

## Resultados de validação

- `python3 -m py_compile app/inventario/routes.py` — OK (CSS não se compila com `py_compile`).
- `git diff --check` — limpo.
- `pytest tests/test_inventario_variantes_form.py -q` — **62 passed** (43 anteriores + 19 de arquivo/reativar).
- `pytest tests/test_inventario_*.py -q` (suite do Inventário) — **282 passed**, sem regressões.

---

## Limitações / por validar

- A confirmação usa `confirm()` do JavaScript; sem JavaScript, o POST ainda funciona (a confirmação simplesmente não aparece).
- Não houve validação visual interativa (sem navegador disponível no ambiente).

---

## Publicação

Envio para qurl.sh com `curl -T` e apresento o link direto abaixo.