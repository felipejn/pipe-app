# Plano — primeira etapa de refactor do frontend do Inventário

**Estado:** proposta para aprovação; não inicia implementação.

## Objectivo

Corrigir a base visual dos controlos, melhorar a listagem de variantes em mobile e resolver problemas de navegação, formatação e acesso às operações de stock, mantendo Flask + Jinja, JavaScript vanilla, tokens e classes existentes, sem alterar lógica de negócio ou esquema.

## Plano de trabalho

1. **Base visual e controlos**
   - Comparar tipografia, campos, selects e botões globais com as regras do Inventário.
   - Uniformizar controlos com classes/tokens globais, texto legível, cantos coerentes e alvos de toque de pelo menos 44 px.
   - Rever foco, erro e estado desactivado nos temas claro e escuro.
   - Evitar destacar “Início” como activo no próprio ecrã inicial.

2. **Variantes**
   - Manter tabela em desktop e apresentar cartões em mobile.
   - Destacar nome/estado e stock; manter SKU secundário e acções acessíveis.
   - Omitir atributos vazios e evitar quebra do SKU.
   - Centralizar formatação numérica PT-PT no módulo: vírgula decimal e sem casas desnecessárias para unidade `un`.

3. **Navegação e atalhos**
   - Propor navegação mobile compacta com Início, Stock, Histórico e Produtos; preservar navegação desktop.
   - Integrar Categorias na área de Produtos/configuração sem duplicar os atalhos do início.
   - Tornar os atalhos de configuração do painel inicial maiores e com contraste adequado.

4. **Stock e acções de saída**
   - Indicar “sem stock” na pesquisa e nas listas e desactivar a entrega com razão explícita.
   - Impedir também a entrada no formulário de entrega quando o stock é zero, com retorno útil.
   - Fazer o cartão “em falta” abrir Stock filtrado pelos artigos esgotados.
   - Substituir cor fixa e opacidade global por tokens/estados legíveis em temas claro e escuro.

5. **Validação e relatório**
   - Actualizar/acrescentar testes para apresentação mobile, omissão de valores vazios, formatação, filtro de esgotados e bloqueio de entrega sem stock.
   - Executar testes focados e, se viável, a suite do Inventário.
   - Produzir relatório final e partilhá-lo via qurl.sh.
   - Não criar commit nem fazer push.

## Ficheiros previstos

`app/static/css/pipe.css`; templates de navegação, início, variantes, stock e pesquisa/operação; formatação e rotas em `app/inventario/routes.py`; testes relacionados. A lista final pode ajustar-se após inspeccionar os pontos concretos durante a implementação aprovada.

## Aprovação

A implementação só começa após aprovação explícita deste plano. O trabalho permanece limitado ao frontend e aos comportamentos de interface pedidos, sem alteração de esquema ou regras de negócio.
