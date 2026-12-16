# Plano da Fase 4.1 — Inventário: Histórico Global

**Versão:** 1.2 (2026-12-14) — Final  
**Estado:** Aguarda aprovação para implementação  
**Base:** Fase 3 aprovada (395 testes a passar)  
**Restrição:** Sem commits, push, deploy ou migrações até autorização explícita

---

## Objetivo

Criar a página `/inventario/historico` que apresente **todos os movimentos de stock** do utilizador autenticado, independentemente do produto ou variante, com pesquisa, filtros, ordenação e paginação.

---

## Âmbito (Inclui / Exclui)

| Inclui | Exclui |
|--------|--------|
| `HistoricoGlobalDTO` próprio | Exportação CSV |
| Serviço `listar_movimentos_global()` com JOIN explícito | Fotografias |
| Rota `GET /inventario/historico` | Atalho «Contei X» |
| Template com pesquisa + 6 filtros + paginação | Migrações / alterações de modelos |
| Adição de «Histórico» à navegação diária | Alterações a funcionalidades existentes fora do necessário |
| Testes completos (auth, permissões, filtros, paginação, ordenação, isolamento, DTO, contagem, preservação filtros, limite superior exclusivo) | Commits, push, deploy |

---

## 1. Ficheiros a Alterar / Criar

| Ficheiro | Tipo | Descrição |
|----------|------|-----------|
| `app/inventario/services.py` | **Alterar** | Novo `HistoricoGlobalDTO` + `listar_movimentos_global()` com SELECT explícito de 3 modelos + ajuste `data_ate` |
| `app/inventario/forms.py` | **Alterar** | `HistoricoFiltrosForm` (validação de parâmetros) |
| `app/inventario/routes.py` | **Alterar** | Rota `GET /inventario/historico` + passar `produtos_disponiveis` e `variantes_disponiveis` |
| `app/templates/inventario/historico.html` | **Criar** | Template da página |
| `app/templates/inventario/_navegacao.html` | **Alterar** | Adicionar «Histórico» no grupo diário |
| `app/templates/inventario/_componentes.html` | **Alterar** | Macro `render_movimento_global_linha()` |
| `tests/test_inventario_historico_global.py` | **Criar** | Suite de testes (20 testes) |

---

## 2. Especificação Técnica

### 2.1 `HistoricoGlobalDTO` (em `services.py`)

```python
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

@dataclass(slots=True)
class HistoricoGlobalDTO:
    id: int
    data_movimento: datetime
    tipo: str                    # 'entrada' | 'saida' | 'ajuste'
    sentido: str | None          # 'aumentar' | 'diminuir' | None
    quantidade: Decimal
    motivo: str                  # 'compra' | 'venda' | 'producao' | 'perda' | 'contagem' | 'outro'
    nota: str | None
    # Contexto do produto/variante
    produto_id: int
    produto_nome: str
    variante_id: int
    variante_sku: str
    variante_tamanho: str | None
    variante_cor: str | None
    unidade: str
```

> **Regra**: Não alterar `MovimentoDTO` existente (usado pelo histórico individual).

### 2.2 `listar_movimentos_global()` (em `services.py`) — FINAL

```python
from datetime import timedelta

def listar_movimentos_global(user_id, *, termo=None, produto_id=None, variante_id=None,
                            tipo=None, motivo=None, data_de=None, data_ate=None,
                            pagina=1, por_pagina=25):
    """
    Lista todos os movimentos do utilizador com JOIN a variantes e produtos.
    Seleciona explicitamente os 3 modelos para construção do DTO.
    O filtro `data_ate` usa limite superior exclusivo (acrescenta 1 minuto)
    para incluir todos os segundos do minuto selecionado no `datetime-local`.
    Retorna dict: {itens: list[HistoricoGlobalDTO], total, pagina, por_pagina, total_paginas}
    """
    user_id = _id_utilizador(user_id)
    
    # Validação de paginação (reutilizar lógica existente)
    try:
        pagina = int(pagina)
    except (TypeError, ValueError):
        raise ValidacaoInventario('Página inválida.')
    if pagina < 1:
        raise ValidacaoInventario('A página deve ser superior a zero.')
    
    try:
        por_pagina = int(por_pagina)
    except (TypeError, ValueError):
        raise ValidacaoInventario('Resultados por página inválidos.')
    if por_pagina < 1:
        raise ValidacaoInventario('Resultados por página devem ser superiores a zero.')
    if por_pagina > 100:
        por_pagina = 100
    
    # Validação de filtros controlados
    if tipo is not None and tipo not in {'entrada', 'saida', 'ajuste'}:
        raise ValidacaoInventario('Tipo de movimento inválido.')
    if motivo is not None and motivo not in _MOTIVOS:
        raise ValidacaoInventario('Motivo de movimento inválido.')
    
    # Parsing de datas
    if data_de is not None:
        if isinstance(data_de, str):
            try:
                data_de = datetime.fromisoformat(data_de)
            except ValueError:
                raise ValidacaoInventario('Data de início inválida.')
        elif not isinstance(data_de, datetime):
            raise ValidacaoInventario('Data de início inválida.')
    if data_ate is not None:
        if isinstance(data_ate, str):
            try:
                data_ate = datetime.fromisoformat(data_ate)
            except ValueError:
                raise ValidacaoInventario('Data de fim inválida.')
        elif not isinstance(data_ate, datetime):
            raise ValidacaoInventario('Data de fim inválida.')
        # Ajuste: limite superior exclusivo — acrescenta 1 minuto
        # datetime-local tem precisão de minutos; assim incluímos todos os segundos do minuto selecionado
        data_ate = data_ate + timedelta(minutes=1)
    if data_de is not None and data_ate is not None and data_de >= data_ate:
        # data_ate já tem +1min; comparar com >= para detectar intervalo inválido ou vazio
        raise ValidacaoInventario('A data de início não pode ser posterior ou igual à data de fim.')
    
    def consulta(sessao):
        # Base query com SELECT explícito dos 3 modelos + JOINs
        base = select(
            InventarioMovimento,
            InventarioVariante,
            InventarioProduto
        ).join(
            InventarioVariante,
            (InventarioVariante.id == InventarioMovimento.variante_id) &
            (InventarioVariante.user_id == InventarioMovimento.user_id)
        ).join(
            InventarioProduto,
            (InventarioProduto.id == InventarioVariante.produto_id) &
            (InventarioProduto.user_id == InventarioVariante.user_id)
        ).where(
            InventarioMovimento.user_id == user_id
        )
        
        # Filtros
        if termo:
            termo_like = f'%{termo}%'
            base = base.where(
                or_(
                    InventarioProduto.nome.ilike(termo_like),
                    InventarioVariante.sku.ilike(termo_like),
                    InventarioVariante.tamanho.ilike(termo_like),
                    InventarioVariante.cor.ilike(termo_like),
                )
            )
        if produto_id is not None:
            base = base.where(InventarioVariante.produto_id == produto_id)
        if variante_id is not None:
            base = base.where(InventarioMovimento.variante_id == variante_id)
        if tipo is not None:
            base = base.where(InventarioMovimento.tipo == tipo)
        if motivo is not None:
            base = base.where(InventarioMovimento.motivo == motivo)
        if data_de is not None:
            base = base.where(InventarioMovimento.data_movimento >= data_de)
        if data_ate is not None:
            # Limite superior EXCLUSIVO: data_movimento < data_ate (já ajustado +1min)
            base = base.where(InventarioMovimento.data_movimento < data_ate)
        
        # Total para paginação (count na subquery mantém JOINs e filtros)
        total = sessao.scalar(select(func.count()).select_from(base.subquery())) or 0
        
        # Ordenação determinística + paginação
        stmt = base.order_by(
            InventarioMovimento.data_movimento.desc(),
            InventarioMovimento.id.desc(),
        ).offset((pagina - 1) * por_pagina).limit(por_pagina)
        
        # Converter para DTO — row é tuplo (mov, var, prod)
        itens = [_to_historico_global_dto(row) for row in sessao.execute(stmt).all()]
        
        total_paginas = (total + por_pagina - 1) // por_pagina if total else 0
        
        return {
            'itens': itens,
            'total': total,
            'pagina': pagina,
            'por_pagina': por_pagina,
            'total_paginas': total_paginas,
        }
    
    return _ler(consulta)
```

#### Função auxiliar `_to_historico_global_dto(row)`

```python
def _to_historico_global_dto(row) -> HistoricoGlobalDTO:
    """
    Constrói DTO a partir do tuplo (InventarioMovimento, InventarioVariante, InventarioProduto).
    """
    mov, var, prod = row  # tuplo do SELECT explícito
    return HistoricoGlobalDTO(
        id=mov.id,
        data_movimento=mov.data_movimento,
        tipo=mov.tipo,
        sentido=mov.sentido,
        quantidade=mov.quantidade,
        motivo=mov.motivo,
        nota=mov.nota,
        produto_id=prod.id,
        produto_nome=prod.nome,
        variante_id=var.id,
        variante_sku=var.sku,
        variante_tamanho=var.tamanho,
        variante_cor=var.cor,
        unidade=var.unidade,
    )
```

### 2.3 `HistoricoFiltrosForm` (em `forms.py`)

```python
class HistoricoFiltrosForm(FlaskForm):
    q = StringField('Pesquisa', validators=[Optional(), Length(max=200)])
    produto_id = IntegerField('Produto', validators=[Optional(), NumberRange(min=1)])
    variante_id = IntegerField('Variante', validators=[Optional(), NumberRange(min=1)])
    tipo = SelectField('Tipo', choices=[
        ('', 'Todos'), ('entrada', 'Entrada'), ('saida', 'Saída'), ('ajuste', 'Ajuste')
    ], validators=[Optional()])
    motivo = SelectField('Motivo', choices=[
        ('', 'Todos'), ('compra', 'Compra'), ('venda', 'Venda'),
        ('producao', 'Produção'), ('perda', 'Perda'), ('contagem', 'Contagem'), ('outro', 'Outro')
    ], validators=[Optional()])
    data_de = StringField('Data de início', validators=[Optional()])  # ISO format
    data_ate = StringField('Data de fim', validators=[Optional()])    # ISO format
    pagina = IntegerField('Página', default=1, validators=[NumberRange(min=1)])
    por_pagina = IntegerField('Por página', default=25, validators=[NumberRange(min=1, max=100)])
```

### 2.4 Rota `GET /inventario/historico` (em `routes.py`)

```python
@bp.route('/historico')
@login_required
def historico_global():
    """Página de histórico global de movimentos."""
    form = HistoricoFiltrosForm(request.args, meta={'csrf': False})
    
    # Validar formulário (apenas para capturar erros de validação)
    if not form.validate():
        # Se parâmetros inválidos, usar valores por defeito e mostrar erro
        flash('Parâmetros de filtro inválidos.', 'erro')
        form = HistoricoFiltrosForm(meta={'csrf': False})
    
    try:
        resultado = services.listar_movimentos_global(
            current_user.id,
            termo=form.q.data or None,
            produto_id=form.produto_id.data or None,
            variante_id=form.variante_id.data or None,
            tipo=form.tipo.data or None,
            motivo=form.motivo.data or None,
            data_de=form.data_de.data or None,
            data_ate=form.data_ate.data or None,
            pagina=form.pagina.data,
            por_pagina=form.por_pagina.data,
        )
    except services.ValidacaoInventario as e:
        flash(str(e), 'erro')
        resultado = {'itens': [], 'total': 0, 'pagina': 1, 'por_pagina': 25, 'total_paginas': 0}
    
    # Carregar listas para selects dos filtros (v1: todas as variantes activas do utilizador)
    produtos_disponiveis = services.listar_produtos(current_user.id, incluir_arquivados=False)
    # Variantes: apenas activas e não arquivadas, de produtos activos e não arquivados
    variantes_disponiveis = services.listar_variantes_para_filtro(current_user.id)
    
    # Preparar filtros para template (preservar na paginação)
    filtros = {
        'q': form.q.data or '',
        'produto_id': form.produto_id.data or '',
        'variante_id': form.variante_id.data or '',
        'tipo': form.tipo.data or '',
        'motivo': form.motivo.data or '',
        'data_de': form.data_de.data or '',
        'data_ate': form.data_ate.data or '',
    }
    
    return render_template(
        'inventario/historico.html',
        movimentos=resultado['itens'],
        total=resultado['total'],
        pagina=resultado['pagina'],
        por_pagina=resultado['por_pagina'],
        total_paginas=resultado['total_paginas'],
        filtros=filtros,
        produtos_disponiveis=produtos_disponiveis,
        variantes_disponiveis=variantes_disponiveis,
    )
```

#### Nova função de serviço `listar_variantes_para_filtro()` (em `services.py`)

```python
def listar_variantes_para_filtro(user_id):
    """
    Retorna todas as variantes activas e não arquivadas do utilizador,
    para popular o select de filtro no histórico global.
    Inclui info do produto para agrupamento/ordenação no template.
    """
    user_id = _id_utilizador(user_id)
    
    def consulta(sessao):
        return sessao.scalars(select(InventarioVariante).join(
            InventarioProduto,
            (InventarioProduto.id == InventarioVariante.produto_id) &
            (InventarioProduto.user_id == InventarioVariante.user_id),
        ).where(
            InventarioVariante.user_id == user_id,
            InventarioVariante.ativo.is_(True),
            InventarioVariante.arquivada.is_(False),
            InventarioProduto.ativo.is_(True),
            InventarioProduto.arquivado.is_(False),
        ).order_by(
            InventarioProduto.nome,
            InventarioVariante.sku,
        )).all()
    
    return _ler(consulta)
```

### 2.5 Template `historico.html` — ATUALIZADO

```jinja2
{% extends "base.html" %}
{% import "inventario/_componentes.html" as inv %}
{% block titulo %}Histórico - Inventário{% endblock %}

{% block conteudo %}
<section class="pagina-modulos inventario-historico">
    {% include "inventario/_navegacao.html" %}
    <header class="pagina-cabecalho">
        <div>
            <h1>Histórico</h1>
            <p class="subtitulo">Todos os movimentos de stock.</p>
        </div>
    </header>

    <!-- Pesquisa -->
    <form method="get" class="formulario inv-pesquisa" role="search">
        <div class="campo-formulario">
            <label for="q">Procurar por produto, variante, SKU, tamanho ou cor</label>
            <input id="q" class="form-control inv-pesquisa-input" type="search" name="q"
                   value="{{ filtros.q }}" placeholder="Ex.: T-shirt azul M" autofocus>
        </div>
        <button class="btn-primario inv-pesquisa-btn" type="submit">Procurar</button>
    </form>

    <!-- Filtros avançados (colapsável em mobile) -->
    <details class="inv-filtros-avancados">
        <summary>Filtros avançados</summary>
        <form method="get" class="formulario inv-filtros-form" role="search">
            <input type="hidden" name="q" value="{{ filtros.q }}">
            
            <div class="filtros-grid">
                <div class="campo-formulario">
                    <label for="produto_id">Produto</label>
                    <select id="produto_id" class="form-control" name="produto_id">
                        <option value="">Todos</option>
                        {% for p in produtos_disponiveis %}
                        <option value="{{ p.id }}" {% if filtros.produto_id == p.id|string %}selected{% endif %}>{{ p.nome }}</option>
                        {% endfor %}
                    </select>
                </div>
                <div class="campo-formulario">
                    <label for="variante_id">Variante</label>
                    <select id="variante_id" class="form-control" name="variante_id">
                        <option value="">Todas</option>
                        {% for v in variantes_disponiveis %}
                        <option value="{{ v.id }}" {% if filtros.variante_id == v.id|string %}selected{% endif %}>
                            {{ v.sku }} {% if v.tamanho or v.cor %}({% if v.tamanho %}{{ v.tamanho }}{% endif %}{% if v.tamanho and v.cor %} / {% endif %}{% if v.cor %}{{ v.cor }}{% endif %}){% endif %}
                        </option>
                        {% endfor %}
                    </select>
                </div>
                <div class="campo-formulario">
                    <label for="tipo">Tipo</label>
                    <select id="tipo" class="form-control" name="tipo">
                        <option value="" {% if not filtros.tipo %}selected{% endif %}>Todos</option>
                        <option value="entrada" {% if filtros.tipo == 'entrada' %}selected{% endif %}>Entrada</option>
                        <option value="saida" {% if filtros.tipo == 'saida' %}selected{% endif %}>Saída</option>
                        <option value="ajuste" {% if filtros.tipo == 'ajuste' %}selected{% endif %}>Ajuste</option>
                    </select>
                </div>
                <div class="campo-formulario">
                    <label for="motivo">Motivo</label>
                    <select id="motivo" class="form-control" name="motivo">
                        <option value="" {% if not filtros.motivo %}selected{% endif %}>Todos</option>
                        <option value="compra" {% if filtros.motivo == 'compra' %}selected{% endif %}>Compra</option>
                        <option value="venda" {% if filtros.motivo == 'venda' %}selected{% endif %}>Venda</option>
                        <option value="producao" {% if filtros.motivo == 'producao' %}selected{% endif %}>Produção</option>
                        <option value="perda" {% if filtros.motivo == 'perda' %}selected{% endif %}>Perda</option>
                        <option value="contagem" {% if filtros.motivo == 'contagem' %}selected{% endif %}>Contagem</option>
                        <option value="outro" {% if filtros.motivo == 'outro' %}selected{% endif %}>Outro</option>
                    </select>
                </div>
                <div class="campo-formulario">
                    <label for="data_de">Data de início</label>
                    <input id="data_de" class="form-control" type="datetime-local" name="data_de"
                           value="{{ filtros.data_de }}">
                </div>
                <div class="campo-formulario">
                    <label for="data_ate">Data de fim</label>
                    <input id="data_ate" class="form-control" type="datetime-local" name="data_ate"
                           value="{{ filtros.data_ate }}">
                </div>
            </div>
            <div class="secao-acoes inv-filtros-acoes">
                <button class="btn-primario" type="submit">Filtrar</button>
                <a class="btn-secundario" href="{{ url_for('inventario.historico_global') }}">Limpar filtros</a>
            </div>
        </form>
    </details>

    <!-- Tabela de resultados -->
    <section class="inventario-resultados" aria-labelledby="titulo-resultados">
        <header class="inventario-resultados-cabecalho">
            <h2 id="titulo-resultados">Movimentos</h2>
            <p class="inventario-contagem" aria-live="polite">{{ total }} movimento(s)</p>
        </header>
        
        {% if movimentos %}
        <div class="inventario-tabela-wrap">
            <table class="inventario-tabela">
                <thead>
                    <tr>
                        <th scope="col">Data / Hora</th>
                        <th scope="col">Produto</th>
                        <th scope="col">Variante</th>
                        <th scope="col">Tipo</th>
                        <th scope="col">Sentido</th>
                        <th scope="col">Quantidade</th>
                        <th scope="col">Motivo</th>
                        <th scope="col">Nota</th>
                    </tr>
                </thead>
                <tbody>
                    {% for mov in movimentos %}
                    {{ inv.render_movimento_global_linha(mov) }}
                    {% endfor %}
                </tbody>
            </table>
        </div>

        <!-- Paginação — preserva TODOS os filtros -->
        <div class="inventario-paginacao">
            {% if pagina > 1 %}
            <a class="btn-secundario btn-pequeno" 
               href="{{ url_for('inventario.historico_global', pagina=pagina-1, por_pagina=por_pagina, **filtros) }}">Anterior</a>
            {% endif %}
            <span class="inventario-pagina-atual">Página {{ pagina }} de {{ total_paginas }}</span>
            {% if pagina < total_paginas %}
            <a class="btn-secundario btn-pequeno" 
               href="{{ url_for('inventario.historico_global', pagina=pagina+1, por_pagina=por_pagina, **filtros) }}">Seguinte</a>
            {% endif %}
        </div>
        
        {% elif filtros.q or filtros.tipo or filtros.motivo or filtros.data_de or filtros.data_ate or filtros.produto_id or filtros.variante_id %}
        <div class="cartao-modulo inventario-estado-vazio" role="status">
            <div class="modulo-info">
                <h3>Sem resultados</h3>
                <p>Não foram encontrados movimentos com estes filtros.</p>
            </div>
        </div>
        {% else %}
        <div class="cartao-modulo inventario-estado-vazio" role="status">
            <div class="modulo-info">
                <h3>Sem movimentos</h3>
                <p>Os movimentos aparecerão aqui quando forem registados.</p>
            </div>
        </div>
        {% endif %}
    </section>
</section>
{% endblock %}
```

### 2.6 Macro `render_movimento_global_linha()` (em `_componentes.html`)

```jinja2
{% macro render_movimento_global_linha(mov) %}
<tr>
    <td>{{ mov.data_movimento.strftime('%d/%m/%Y %H:%M') if mov.data_movimento else '—' }}</td>
    <td>
        <a href="{{ url_for('inventario.movimentos_historico', variante_id=mov.variante_id) }}">
            {{ mov.produto_nome }}
        </a>
    </td>
    <td>
        {{ mov.variante_sku }}
        {% if mov.variante_tamanho or mov.variante_cor %}
        ({% if mov.variante_tamanho %}{{ mov.variante_tamanho }}{% endif %}
        {% if mov.variante_tamanho and mov.variante_cor %} / {% endif %}
        {% if mov.variante_cor %}{{ mov.variante_cor }}{% endif %})
        {% endif %}
    </td>
    <td>{{ {'entrada': 'Entrada de stock', 'saida': 'Saída de stock', 'ajuste': 'Ajuste de contagem'}[mov.tipo] }}</td>
    <td>{{ {'aumentar': 'Aumenta', 'diminuir': 'Diminui'}.get(mov.sentido, '—') }}</td>
    <td>{{ '{:.3f}'.format(mov.quantidade).replace('.', ',') }} {{ mov.unidade }}</td>
    <td>{{ mov.motivo | title }}</td>
    <td>{{ mov.nota or '—' }}</td>
</tr>
{% endmacro %}
```

> **Nota sobre link para histórico individual**: A rota existente `inventario.movimentos_historico` é específica de **uma variante** (`/variantes/<variante_id>/movimentos/historico`). O link no nome do produto abre o histórico da variante correspondente à linha clicada. Para filtrar por todas as variantes de um produto, seria necessário estender a rota existente (fora do âmbito desta fase) ou criar uma nova rota. Na v1, o link leva ao histórico da variante — consistente com a arquitectura actual.

### 2.7 Navegação (`_navegacao.html`)

Adicionar «Histórico» entre «Stock» e «Produtos» no grupo diário:

```jinja2
{% set diario = ('inventario.index', 'inventario.stock', 'inventario.historico_global',
                 'inventario.produtos', 'inventario.produto_novo', 'inventario.produto_detalhe',
                 'inventario.produto_editar', 'inventario.variantes_listagem',
                 'inventario.variante_nova', 'inventario.variante_editar',
                 'inventario.variantes_lote', 'inventario.variante_arquivar',
                 'inventario.variante_reactivar', 'inventario.movimento_regista',
                 'inventario.movimentos_historico', 'inventario.corrigir_opcao') %}

<div class="inv-nav-grupo">
    <a class="btn-filtro{% if endpoint == 'inventario.index' %} activo{% endif %}"
       href="{{ url_for('inventario.index') }}">Início</a>
    <a class="btn-filtro{% if endpoint == 'inventario.stock' %} activo{% endif %}"
       href="{{ url_for('inventario.stock') }}">Stock</a>
    <a class="btn-filtro{% if endpoint == 'inventario.historico_global' %} activo{% endif %}"
       href="{{ url_for('inventario.historico_global') }}">Histórico</a>
    <a class="btn-filtro{% if endpoint in diario and endpoint not in ('inventario.index', 'inventario.stock', 'inventario.historico_global') %} activo{% endif %}"
       href="{{ url_for('inventario.produtos') }}">Produtos</a>
</div>
```

---

## 3. Estratégia de Testes

**Ficheiro:** `tests/test_inventario_historico_global.py` (novo)

| # | Teste | Descrição |
|---|-------|-----------|
| 1 | `test_acesso_autenticado` | GET 200 com utilizador autenticado + módulo activo |
| 2 | `test_acesso_anonimo_redirecciona_login` | GET 302 → `/auth/login` sem autenticação |
| 3 | `test_acesso_sem_modulo_403` | GET 403 com utilizador sem módulo inventario activo |
| 4 | `test_lista_vazia_estrutura_correta` | Utilizador sem movimentos → lista vazia, contagem 0, paginação 0 |
| 5 | `test_pesquisa_termo_filtra_corretamente` | `q=camisa` filtra por nome produto, SKU, tamanho, cor |
| 6 | `test_filtro_produto_id` | `produto_id=X` retorna só movimentos desse produto |
| 7 | `test_filtro_variante_id` | `variante_id=Y` retorna só movimentos dessa variante |
| 8 | `test_filtro_tipo` | `tipo=entrada` / `saida` / `ajuste` |
| 9 | `test_filtro_motivo` | `motivo=compra` / `venda` / `producao` / `perda` / `contagem` / `outro` |
| 10 | `test_filtro_datas` | `data_de`, `data_ate`, intervalo inclusivo (início) / exclusivo (fim +1min) |
| 11 | `test_paginacao` | 25 por página, navegação anterior/seguinte, página fora do intervalo → vazio |
| 12 | `test_ordenacao_descendente` | `data_movimento DESC, id DESC` determinística |
| 13 | `test_isolamento_utilizador` | Utilizador A não vê movimentos de B |
| 14 | `test_parametros_invalidos_400` | Página 0, por_pagina 101, tipo inválido, datas invertidas → erro/flash |
| 15 | `test_navegacao_destaque_historico` | Endpoint `inventario.historico_global` destaca botão «Histórico» |
| **16** | `test_dto_construcao_correta_tres_modelos` | `_to_historico_global_dto` recebe tuplo (mov, var, prod) e preenche todos os campos |
| **17** | `test_contagem_total_com_filtros` | `total` reflete contagem com filtros aplicados (não total sem filtros) |
| **18** | `test_isolamento_filtro_variante_outro_utilizador` | Filtrar por `variante_id` de outro utilizador → 0 resultados (não 404) |
| **19** | `test_preservacao_todos_filtros_paginacao` | Links Anterior/Seguinte incluem `q, produto_id, variante_id, tipo, motivo, data_de, data_ate, por_pagina` |
| **20** | `test_data_ate_limite_superior_exclusivo` | Movimento às 18:30:45 é incluído quando `data_ate=18:30` (ajuste +1min → `< 18:31`) |

> **Total: 20 testes** (15 base + 4 exigidos anteriormente + 1 novo para limite superior exclusivo)

---

## 4. Riscos e Mitigação

| Risco | Probabilidade | Impacto | Mitigação |
|-------|---------------|---------|-----------|
| Performance do JOIN em bases grandes | Baixa | Médio | Índice `ix_inventario_movimento_user_id_data_movimento` já existe; medir em staging; adicionar índice composto `(user_id, variante_id, data_movimento)` se necessário |
| Parâmetros de URL longos (muitos filtros) | Baixa | Baixo | GET com query string padrão; limite natural do browser (~2KB) suficiente |
| Filtro `produto_id`/`variante_id` sem validação de existência | Baixa | Baixo | Serviço ignora IDs inexistentes (retorna 0 resultados) — comportamento consistente |
| Select de variantes pode ter muitas opções | Média | Baixo | v1 carrega todas as variantes activas do utilizador (ord. produto + SKU); aceitável até ~500 |
| Regressão em `MovimentoDTO` / histórico individual | Baixa | Alto | `HistoricoGlobalDTO` é **novo e separado**; testes de regressão da Fase 3 garantem isolamento |
| Link para histórico individual só abre variante, não produto | Baixa | Baixo | Consistente com rota existente; extensão futura se necessário |

---

## 5. Decisões Confirmadas

1. **Select de variantes no filtro avançado (v1)**: Carregar **todas as variantes activas e não arquivadas do utilizador** via `listar_variantes_para_filtro()`, ordenadas por `produto.nome, variante.sku`. Preserva seleção via `filtros.variante_id`. Melhoria futura com HTMX/JS para filtrar variantes por produto seleccionado.

2. **Lista de produtos para select `produto_id`**: Rota passa `produtos_disponiveis = services.listar_produtos(user_id, incluir_arquivados=False)`.

3. **Formato de data no filtro**: `datetime-local` envia `YYYY-MM-DDTHH:MM`. Serviço faz `fromisoformat()` — compatível.

4. **Rota `inventario.movimentos_historico` existente**: É específica de **uma variante**. Link no histórico global abre o histórico dessa variante. Não altera a rota existente. Filtro por produto completo seria nova rota (fase futura).

5. **SELECT explícito de 3 modelos**: Query usa `select(InventarioMovimento, InventarioVariante, InventarioProduto)` para que `_to_historico_global_dto` receba tuplo `(mov, var, prod)`.

6. **Limite superior exclusivo para `data_ate`**: `datetime-local` tem precisão de minutos. O serviço acrescenta 1 minuto ao valor recebido e aplica `data_movimento < data_ate_ajustada`. Assim, movimentos às 18:30:45 são incluídos quando o utilizador seleciona 18:30.

---

## 6. Critérios de Aceitação

1. Página `/inventario/historico` carrega com 200 para utilizador autenticado com módulo activo
2. Pesquisa `q` filtra por nome produto, SKU, tamanho, cor (case-insensitive)
3. Filtros `produto_id`, `variante_id`, `tipo`, `motivo`, `data_de`, `data_ate` funcionam isolados e combinados
4. Ordenação: data descendente, depois ID descendente (determinística)
5. Paginação: 25 registos/página (máx 100), navegação anterior/seguinte, **preserva todos os filtros**
6. Isolamento: utilizador A só vê os seus movimentos; filtro por variante de B → 0 resultados
7. Navegação diária mostra «Histórico» entre «Stock» e «Produtos», destacado quando activo
8. Template responsivo (mobile-first), acessível (aria-live, scope, labels)
9. Link no nome do produto abre histórico individual da variante correspondente
10. `HistoricoGlobalDTO` construído corretamente a partir dos 3 modelos (teste unitário)
11. Contagem `total` respeita filtros aplicados
12. Filtro `data_ate` inclui todos os segundos do minuto selecionado (limite superior exclusivo)
13. 20 testes passam; suite completa Fase 1–3 (395) continua a passar

---

## 7. Próximos Passos (Após Aprovação)

1. Criar branch/worktree `feature/fase-4-1-historico-global`
2. Implementar por ordem: DTO → Serviço (`listar_movimentos_global`, `listar_variantes_para_filtro`, `_to_historico_global_dto`) → Form → Rota → Template → Navegação → Macro → Testes
3. Executar testes após cada passo + suite completa no fim
4. Relatório de implementação
5. Aguardar aprovação para commit/push/deploy

---

**Fim do Plano Final — Fase 4.1**  
*Documento guardado em: `docs/superpowers/plans/2026-12-13-inventario-fase4-1-historico-global.md`*  
*Versão anterior: v1.1 (2026-12-13)*