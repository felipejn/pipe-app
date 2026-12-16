# Relatório de correção — Tarefa 4.2.3 do Inventário

**Data:** 2026-12-10

## Alteração

Foi corrigida exclusivamente a secção CSS do Inventário em `app/static/css/pipe.css`.

- A grelha dos filtros parte de uma coluna, evitando overflow em telemóveis estreitos.
- A partir de 700 px, usa duas colunas: a pesquisa ocupa a linha, Categoria e Estado partilham a seguinte, e as ações ficam numa linha própria alinhada à direita.
- A partir de 1024 px, os quatro elementos directos do formulário ocupam quatro colunas, com larguras mínimas adequadas à pesquisa, selects e par de botões. Este breakpoint evita forçar quatro colunas em larguras intermédias.
- A lista de produtos parte de uma coluna e só ganha grelha a partir de 560 px.
- Os botões mantêm altura mínima de 44 px e, em ecrãs estreitos, as ações ficam empilhadas e com largura integral.
- As novas regras usam `min-width`, variáveis de tema e cores existentes. Não foram alterados HTML, comportamento, JavaScript ou dependências.

## Validação

- `pytest -q tests/test_inventario_routes.py`: **28 passaram**, 141 avisos. Os avisos são de APIs/dependências descontinuadas e da cache pytest sem permissão de escrita.
- `git diff --check`: passou.
- Verificação manual do diff: a correção afecta apenas regras específicas do Inventário no CSS e este relatório.
- Não foi executada inspeção num browser; portanto, não se declara validação visual renderizada a 360 px, tablet ou desktop. A prevenção de overflow foi avaliada pela estrutura CSS e pelos limites `minmax(0, 1fr)` na disposição base.

## Git e limites

- Foram preservadas as alterações preexistentes das tarefas anteriores. O único ficheiro de implementação alterado nesta correção foi `app/static/css/pipe.css`.
- Não foram alterados rotas, serviços, modelos, formulários ou testes; não foram feitas migrations, deploy, commit ou push.
- A Tarefa 4.2.4 não foi iniciada.
