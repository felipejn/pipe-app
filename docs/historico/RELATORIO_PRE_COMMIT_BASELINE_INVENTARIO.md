# Relatório pré-commit — baseline do Inventário

## Git

- Branch criada a partir de `1c03928`: `refactor/inventario-frontend`.
- A branch contém os commits da Fase 4.1: `9360524` (histórico global) e `1c03928` (documentação).
- Suite actual do Inventário: **415 passed**, 3135 avisos em 58,68 s. Avisos incluem depreciações SQLAlchemy/`datetime.utcnow()` e impossibilidade de actualizar a cache do pytest por permissão.
- Inicialmente não havia ficheiros tracked modificados nem staged. Existiam 95 ficheiros não rastreados, incluindo templates/testes locais de Inventário, relatórios/planos, `docker-compose.yml.bak`, `inventario_agregado.txt` e `scripts/backup_pre_deploy.py`.
- `docker-compose.yml.bak` define serviços Docker `pipe` e `pipe-worker`, recursos, volumes, logging e referência a `.env`; a leitura encontrou zero marcadores de segredos com valores inline. Não foi lido nem incluído o conteúdo de `.env`.
- `inventario_agregado.txt` é um dump de código do módulo Inventário concatenado. `scripts/backup_pre_deploy.py` faz backups consistentes de `pipe.db` e `tasks.db`, verifica integridade SQLite e calcula SHA-256.
- `ls -ld`: `.git` = `drwxrwxr-x` e `.git/FETCH_HEAD` = `-rw-rw-r--`, dono `felipejn`. A falta de escrita observada anteriormente é compatível com a política do sandbox que monta `.git` só para leitura; permissões não foram alteradas.

## Stage selectivo para baseline

O stage contém exclusivamente 14 ficheiros novos do Inventário: 10 templates (`app/templates/inventario/`) e 4 testes (`tests/test_inventario_*.py`). Nenhum ficheiro excluído foi staged.

Saída de `git diff --cached --stat`:

```text
 app/templates/inventario/correcao_confirmar.html |  28 ++
 app/templates/inventario/correcao_form.html      |  60 ++++
 app/templates/inventario/correcao_igual.html     |  19 +
 app/templates/inventario/correcao_resultado.html |  20 ++
 app/templates/inventario/inicio.html             |  55 +++
 app/templates/inventario/operacao_confirmar.html |  37 ++
 app/templates/inventario/operacao_form.html      |  76 ++++
 app/templates/inventario/operacao_pesquisa.html  |  52 +++
 app/templates/inventario/operacao_resultado.html |  23 ++
 app/templates/inventario/stock.html              |  78 +++++
 tests/test_inventario_correcao.py                | 424 +++++++++++++++++++++++
 tests/test_inventario_inicio.py                  | 124 +++++++
 tests/test_inventario_operacoes.py               | 222 ++++++++++++
 tests/test_inventario_stock.py                   | 166 +++++++++
 14 files changed, 1384 insertions(+)
```

`app/inventario/forms.py`, `routes.py`, `services.py` e `app/static/css/pipe.css` não aparecem neste stage porque já estão commitados na Fase 4.1 e não tinham alterações locais.

**Estado:** nenhum commit criado e nenhum push feito. Aguarda-se aprovação explícita do stage antes do commit baseline; a implementação do refactor permanece parada até esse commit.
