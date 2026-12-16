# Relatório de implementação — Tarefa 4.1: Blueprint, acesso e Categorias

## Resumo

Foi implementada exclusivamente a Tarefa 4.1 do plano aprovado. O Blueprint do Inventário está registado na aplicação, surge na Loja de Módulos e bloqueia o acesso directo de utilizadores autenticados que não tenham o módulo activo. Foram acrescentadas as rotas e páginas de gestão de categorias. A pesquisa/listagem e as restantes operações de produtos não foram iniciadas.

## Alterações

- `app/inventario/__init__.py`: Blueprint com prefixo `/inventario` e `before_request` que reutiliza `get_modulos_ativos`; utilizadores sem o módulo activo recebem 403. As views usam `login_required`, pelo que utilizadores anónimos são redireccionados para login.
- `app/__init__.py`: registo do Blueprint na Application Factory, antes da inicialização do limiter.
- `app/modulos/config.py`: módulo Inventário adicionado à Loja e ao dashboard, com endpoint de entrada `inventario.index`.
- `app/inventario/routes.py`: índice, listagem, criação, edição e eliminação de categorias. As rotas usam os serviços existentes, `current_user.id`, CSRF dos formulários, limiter nas escritas e 404 para recursos de outros utilizadores.
- `app/templates/inventario/categorias.html`, `categoria_form.html` e `_navegacao.html`: páginas de categorias, estado vazio, erros junto ao campo e confirmação antes de eliminar.
- `tests/test_inventario_routes.py`: 11 casos de rota e acesso, incluindo autenticação, módulo ausente/inactivo, criação/duplicação, edição, eliminação, associação a produtos e isolamento entre utilizadores.

Não foram alterados serviços, modelos, formulários, migrations, base de dados, CSS ou JavaScript.

## Validação

- Baseline anterior à implementação: `pytest -q` — 28 falhados, 1200 aprovados, 1 ignorado.
- `pytest -q tests/test_inventario_routes.py` — **11 aprovados** (54 avisos).
- `pytest -q tests/test_inventario_routes.py tests/test_inventario_forms.py tests/test_inventario_models.py tests/test_inventario_integridade.py tests/test_inventario_decimal.py tests/test_inventario_services.py` — **139 aprovados** (603 avisos).
- `PYTHONPYCACHEPREFIX=/tmp/pipe-pycache python3 -m py_compile app/inventario/__init__.py app/inventario/routes.py app/__init__.py app/modulos/config.py tests/test_inventario_routes.py` — passou.
- `git diff --check` — passou.
- `pytest -q` após as alterações — **28 falhados, 1211 aprovados, 1 ignorado** (3021 avisos). As 11 aprovações adicionais correspondem aos novos testes. As falhas continuam concentradas nos mesmos ficheiros da baseline: 25 em `tests/test_assistente_combustiveis.py`, 1 em `tests/test_convites_email.py` e 2 em `tests/test_tasks_reservation.py`. Não surgiram falhas na suite do Inventário.

Os avisos incluem depreciações já existentes (SQLAlchemy e `datetime.utcnow`) e avisos do pytest por não conseguir escrever a cache em `.pytest_cache`. A primeira chamada directa a `py_compile` também não conseguiu gravar em `__pycache__`; foi repetida com a cache em `/tmp` e passou.

## Git e ficheiros preexistentes

A branch continua `main`, alinhada com `origin/main`. Os ficheiros da Tarefa 4.1 aparecem como alterações/ficheiros novos. Foram preservados os restantes ficheiros não rastreados que já existiam no checkout, incluindo relatórios, planos, cópia de `docker-compose.yml` e script de backup. Não houve commit nem push.

## Estado da tarefa

A Tarefa 4.1 está implementada e validada. A validação visual manual em vários tamanhos de ecrã não foi realizada nesta subtarefa; está prevista para a Tarefa 4.5. A implementação pára aqui e aguarda revisão. A Tarefa 4.2 não foi iniciada.
