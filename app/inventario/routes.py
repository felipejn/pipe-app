"""Rotas web de categorias, produtos e variantes do Inventário."""
from decimal import Decimal
import unicodedata

from flask import abort, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required

from app.extensions import limiter
from app.inventario import bp
from app.inventario.forms import (
    CategoriaForm,
    CorrecaoForm,
    HistoricoFiltrosForm,
    MovimentoForm,
    OperacaoStockForm,
    ProdutoForm,
    VarianteForm,
    VarianteLoteForm,
)
from app.inventario import services


def _categoria_propria(categoria_id):
    return next(
        (categoria for categoria in services.listar_categorias(current_user.id)
         if categoria.id == categoria_id),
        None,
    )


def _filtros_listagem_produtos():
    """Preserva apenas os filtros conhecidos ao regressar à listagem."""
    return {
        campo: request.args.get(campo)
        for campo in ('termo', 'categoria_id', 'estado')
        if campo in request.args
    }


@bp.route('/')
@login_required
def index():
    """Ecrã inicial do Inventário (Fase 1 do redesign): tarefas e avisos."""
    produtos = services.listar_produtos(current_user.id, incluir_arquivados=False)
    return render_template(
        'inventario/inicio.html',
        total_produtos=len(produtos),
        total_em_falta=len(services.listar_esgotadas(current_user.id)),
        total_baixo=len(services.listar_stock_baixo(current_user.id)),
    )


@bp.route('/produtos')
@login_required
def produtos():
    termos_recebidos = request.args.getlist('termo')
    if len(termos_recebidos) > 1:
        abort(400)
    termo = (termos_recebidos[0] if termos_recebidos else '').strip()

    categorias_recebidas = request.args.getlist('categoria_id')
    if len(categorias_recebidas) > 1:
        abort(400)
    categoria_recebida = categorias_recebidas[0] if categorias_recebidas else None
    if categoria_recebida is None or not categoria_recebida.strip():
        categoria_id = None
    else:
        categoria_texto = categoria_recebida.strip()
        if not categoria_texto.isascii() or not categoria_texto.isdecimal():
            abort(400)
        try:
            categoria_id = int(categoria_texto)
        except ValueError:
            abort(400)
        if categoria_id <= 0:
            abort(400)

    estados_recebidos = request.args.getlist('estado')
    if len(estados_recebidos) > 1:
        abort(400)
    estado = estados_recebidos[0] if estados_recebidos else 'activos'
    if estado not in {'todos', 'activos', 'arquivados'}:
        abort(400)

    try:
        resultados = services.pesquisar_produtos(
            current_user.id,
            termo=termo or None,
            categoria_id=categoria_id,
            estado=estado,
        )
    except services.NaoEncontrado:
        abort(404)
    except services.ValidacaoInventario:
        abort(400)

    categorias = services.listar_categorias(current_user.id)
    categorias_por_id = {categoria.id: categoria.nome for categoria in categorias}
    tem_arquivados = False
    if (not resultados and not termo and categoria_id is None
            and estado == 'activos'):
        tem_arquivados = any(
            produto.arquivado
            for produto in services.listar_produtos(current_user.id))
    return render_template(
        'inventario/produtos.html',
        produtos=resultados,
        categorias=categorias,
        categorias_por_id=categorias_por_id,
        termo=termo,
        categoria_id=categoria_id,
        estado=estado,
        tem_arquivados=tem_arquivados,
        total=len(resultados),
        filtros_ativos=bool(termo or categoria_id is not None or estado != 'activos'),
    )


@bp.route('/produtos/novo', methods=['GET', 'POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def produto_novo():
    form = ProdutoForm()
    categorias = services.listar_categorias(current_user.id)
    if form.validate_on_submit():
        try:
            produto = services.criar_produto(
                current_user.id,
                nome=form.nome.data,
                categoria_id=form.categoria_id.data,
                descricao=form.descricao.data,
                custo_padrao=form.custo_padrao.data,
                preco_padrao=form.preco_padrao.data,
            )
        except services.NaoEncontrado:
            abort(404)
        except services.ValidacaoInventario as erro:
            flash(str(erro), 'erro')
        except services.ConflitoConcorrencia:
            flash('A base de dados está temporariamente ocupada. Tenta novamente.', 'erro')
        except services.IntegridadeInventario:
            current_app.logger.exception('Falha de integridade ao criar produto.')
            flash('Não foi possível guardar o produto. Verifica os dados e tenta novamente.', 'erro')
        else:
            flash('Produto criado.', 'sucesso')
            return redirect(url_for(
                'inventario.produto_detalhe', produto_id=produto.id,
                **_filtros_listagem_produtos(),
            ))
    return render_template(
        'inventario/produto_form.html', form=form, categorias=categorias,
        titulo='Novo produto', produto=None,
    )


@bp.route('/produtos/<int:produto_id>')
@login_required
def produto_detalhe(produto_id):
    try:
        produto = services.obter_produto(current_user.id, produto_id)
    except services.NaoEncontrado:
        abort(404)
    categorias = services.listar_categorias(current_user.id)
    categoria = next(
        (item for item in categorias if item.id == produto.categoria_id), None,
    )
    return render_template(
        'inventario/produto_detalhe.html', produto=produto, categoria=categoria,
        tem_movimentos=services.tem_movimentos_produto(
            current_user.id, produto.id),
    )


@bp.route('/produtos/<int:produto_id>/editar', methods=['GET', 'POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def produto_editar(produto_id):
    try:
        produto = services.obter_produto(current_user.id, produto_id)
    except services.NaoEncontrado:
        abort(404)

    categorias = services.listar_categorias(current_user.id)
    if request.method == 'GET':
        form = ProdutoForm(data={
            'nome': produto.nome,
            'categoria_id': produto.categoria_id,
            'descricao': produto.descricao,
            'custo_padrao': produto.custo_padrao,
            'preco_padrao': produto.preco_padrao,
        })
        return render_template(
            'inventario/produto_form.html', form=form, categorias=categorias,
            titulo='Editar produto', produto=produto,
        )

    form = ProdutoForm()
    if form.validate_on_submit():
        campos = {'nome': form.nome.data}
        opcionais = ('categoria_id', 'descricao', 'custo_padrao', 'preco_padrao')
        for campo in opcionais:
            if campo in request.form:
                campos[campo] = getattr(form, campo).data
        try:
            services.editar_produto(current_user.id, produto_id, **campos)
        except services.NaoEncontrado:
            abort(404)
        except services.ValidacaoInventario as erro:
            flash(str(erro), 'erro')
        except services.ConflitoConcorrencia:
            flash('A base de dados está temporariamente ocupada. Tenta novamente.', 'erro')
        except services.IntegridadeInventario:
            current_app.logger.exception('Falha de integridade ao editar produto %s.', produto_id)
            flash('Não foi possível guardar o produto. Verifica os dados e tenta novamente.', 'erro')
        else:
            flash('Produto actualizado.', 'sucesso')
            return redirect(url_for(
                'inventario.produto_detalhe', produto_id=produto_id,
                **_filtros_listagem_produtos(),
            ))
    return render_template(
        'inventario/produto_form.html', form=form, categorias=categorias,
        titulo='Editar produto', produto=produto,
    )


def _produto_ou_404(produto_id):
    try:
        return services.obter_produto(current_user.id, produto_id)
    except services.NaoEncontrado:
        abort(404)


def _dados_confirmacao_produto(produto):
    stock = services.obter_stock_produto(current_user.id, produto.id)
    return {
        'stock_fmt': _fmt_quantidade(stock),
        'stock_positivo': stock > 0,
        'tem_movimentos': services.tem_movimentos_produto(
            current_user.id, produto.id),
    }


def _confirmar_produto(produto_id, acao):
    produto = _produto_ou_404(produto_id)
    if acao == 'reactivar' and not produto.arquivado:
        flash('Este produto já está activo.', 'aviso')
        return redirect(url_for('inventario.produto_detalhe', produto_id=produto_id))
    if acao == 'arquivar' and produto.arquivado:
        flash('Este produto já está arquivado.', 'aviso')
        return redirect(url_for('inventario.produto_detalhe', produto_id=produto_id))
    return render_template(
        'inventario/produto_confirmar.html',
        produto=produto,
        acao=acao,
        titulo={'arquivar': 'Arquivar produto',
                'reactivar': 'Reactivar produto',
                'eliminar': 'Eliminar produto'}[acao],
        **_dados_confirmacao_produto(produto),
    )


def _executar_acao_produto(produto_id, acao):
    resultado = None
    try:
        if acao == 'arquivar':
            services.arquivar_produto(current_user.id, produto_id)
        elif acao == 'reactivar':
            services.reactivar_produto(current_user.id, produto_id)
        else:
            resultado = services.eliminar_produto(current_user.id, produto_id)
    except services.NaoEncontrado:
        abort(404)
    except services.ValidacaoInventario as erro:
        flash(str(erro), 'erro')
    except services.ConflitoConcorrencia:
        flash('A base de dados está temporariamente ocupada. Tenta novamente.', 'erro')
    except services.IntegridadeInventario:
        current_app.logger.exception(
            'Falha de integridade ao %s o produto %s.', acao, produto_id)
        flash('Não foi possível concluir a operação. Tenta novamente.', 'erro')
    else:
        if acao == 'arquivar':
            flash('Produto arquivado. As variantes mantêm o estado que tinham.', 'sucesso')
        elif acao == 'reactivar':
            flash('Produto reactivado.', 'sucesso')
        elif resultado.arquivado:
            flash('Produto arquivado. O histórico de movimentos foi preservado.', 'sucesso')
        else:
            flash('Produto eliminado.', 'sucesso')
    if acao == 'eliminar' and resultado is not None and not resultado.arquivado:
        return redirect(url_for('inventario.produtos'))
    return redirect(url_for(
        'inventario.produto_detalhe', produto_id=produto_id,
        **_filtros_listagem_produtos(),
    ))


@bp.route('/produtos/<int:produto_id>/arquivar', methods=['GET', 'POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def produto_arquivar(produto_id):
    if request.method == 'POST':
        return _executar_acao_produto(produto_id, 'arquivar')
    return _confirmar_produto(produto_id, 'arquivar')


@bp.route('/produtos/<int:produto_id>/reactivar', methods=['GET', 'POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def produto_reactivar(produto_id):
    if request.method == 'POST':
        return _executar_acao_produto(produto_id, 'reactivar')
    return _confirmar_produto(produto_id, 'reactivar')


@bp.route('/produtos/<int:produto_id>/eliminar', methods=['GET', 'POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def produto_eliminar(produto_id):
    if request.method == 'POST':
        return _executar_acao_produto(produto_id, 'eliminar')
    return _confirmar_produto(produto_id, 'eliminar')


@bp.route('/produtos/<int:produto_id>/variantes')
@login_required
def variantes_listagem(produto_id):
    """Lista as variantes de um produto com stock, estado e preços efetivos."""
    try:
        produto = services.obter_produto(current_user.id, produto_id)
    except services.NaoEncontrado:
        abort(404)

    try:
        variantes = services.listar_variantes(
            current_user.id, produto_id=produto_id,
            incluir_arquivadas=True,
        )
    except services.NaoEncontrado:
        abort(404)

    estado = request.args.get('estado', 'todos')
    if estado not in ('todos', 'activos', 'arquivados'):
        abort(400)

    if estado == 'activos':
        variantes = [v for v in variantes if v.ativo and not v.arquivada]
    elif estado == 'arquivados':
        variantes = [v for v in variantes if v.arquivada]

    variante_ids = [variante.id for variante in variantes]
    stocks = services.obter_stocks_variantes(current_user.id, variante_ids) if variante_ids else {}

    enriquecidas = []
    for variante in variantes:
        stock = stocks.get(variante.id, Decimal('0.000'))
        if stock == 0:
            estado_stock = 'esgotado'
        elif stock <= variante.stock_minimo:
            estado_stock = 'stock_baixo'
        else:
            estado_stock = 'normal'

        if variante.custo is not None:
            custo_efetivo = variante.custo
            origem_custo = 'variante'
        elif produto.custo_padrao is not None:
            custo_efetivo = produto.custo_padrao
            origem_custo = 'produto'
        else:
            custo_efetivo = None
            origem_custo = None

        if variante.preco is not None:
            preco_efetivo = variante.preco
            origem_preco = 'variante'
        elif produto.preco_padrao is not None:
            preco_efetivo = produto.preco_padrao
            origem_preco = 'produto'
        else:
            preco_efetivo = None
            origem_preco = None

        enriquecidas.append({
            'variante': variante,
            'stock': stock,
            'estado_stock': estado_stock,
            'custo_efetivo': custo_efetivo,
            'origem_custo': origem_custo,
            'preco_efetivo': preco_efetivo,
            'origem_preco': origem_preco,
        })

    return render_template(
        'inventario/variantes.html',
        produto=produto,
        variantes=enriquecidas,
        estado=estado,
        total=len(variantes),
        filtros_ativos=estado != 'todos',
    )


@bp.route('/produtos/<int:produto_id>/variantes/nova', methods=['GET', 'POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def variante_nova(produto_id):
    try:
        produto = services.obter_produto(current_user.id, produto_id)
    except services.NaoEncontrado:
        abort(404)

    form = VarianteForm()
    if form.validate_on_submit():
        sku = form.sku.data
        campos = {}
        if sku:
            campos['sku'] = sku
        opcionais = ('tamanho', 'cor', 'custo', 'preco', 'stock_minimo', 'unidade')
        for campo in opcionais:
            if campo in request.form:
                campos[campo] = getattr(form, campo).data
        try:
            variante = services.criar_variante(
                current_user.id, produto_id, **campos,
            )
        except services.NaoEncontrado:
            abort(404)
        except services.ValidacaoInventario as erro:
            flash(str(erro), 'erro')
        except services.ConflitoConcorrencia:
            flash('A base de dados está temporariamente ocupada. Tenta novamente.', 'erro')
        except services.IntegridadeInventario:
            current_app.logger.exception('Falha de integridade ao criar variante.')
            flash('Não foi possível guardar a variante. Verifica os dados e tenta novamente.', 'erro')
        else:
            flash('Variante criada.', 'sucesso')
            return redirect(url_for(
                'inventario.variantes_listagem', produto_id=produto_id,
                estado=request.args.get('estado', 'todos'),
            ))
    return render_template(
        'inventario/variante_form.html', form=form, produto=produto,
        titulo='Nova variante', variante=None,
    )


@bp.route('/variantes/<int:variante_id>/editar', methods=['GET', 'POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def variante_editar(variante_id):
    # Buscar a variante para validar isolamento e existência do utilizador
    variantes = services.listar_variantes(
        current_user.id, produto_id=None, incluir_arquivadas=True,
    )
    variante = next(
        (v for v in variantes if v.id == variante_id), None,
    )
    if variante is None:
        abort(404)

    produto = services.obter_produto(current_user.id, variante.produto_id)

    if request.method == 'GET':
        form = VarianteForm(data={
            'sku': variante.sku,
            'tamanho': variante.tamanho,
            'cor': variante.cor,
            'custo': variante.custo,
            'preco': variante.preco,
            'stock_minimo': variante.stock_minimo,
            'unidade': variante.unidade,
        })
        return render_template(
            'inventario/variante_form.html', form=form, produto=produto,
            titulo='Editar variante', variante=variante,
        )

    form = VarianteForm()
    if form.validate_on_submit():
        sku = form.sku.data
        campos = {}
        if sku:
            campos['sku'] = sku
        opcionais = ('tamanho', 'cor', 'custo', 'preco', 'stock_minimo', 'unidade')
        for campo in opcionais:
            if campo in request.form:
                campos[campo] = getattr(form, campo).data
        try:
            services.editar_variante(current_user.id, variante_id, **campos)
        except services.NaoEncontrado:
            abort(404)
        except services.ValidacaoInventario as erro:
            flash(str(erro), 'erro')
        except services.ConflitoConcorrencia:
            flash('A base de dados está temporariamente ocupada. Tenta novamente.', 'erro')
        except services.IntegridadeInventario:
            current_app.logger.exception('Falha de integridade ao editar variante %s.', variante_id)
            flash('Não foi possível guardar a variante. Verifica os dados e tenta novamente.', 'erro')
        else:
            flash('Variante actualizada.', 'sucesso')
            return redirect(url_for(
                'inventario.variantes_listagem', produto_id=variante.produto_id,
                estado=request.args.get('estado', 'todos'),
            ))
    return render_template(
        'inventario/variante_form.html', form=form, produto=produto,
        titulo='Editar variante', variante=variante,
    )


def _variante_ou_404(variante_id):
    """Localiza a variante do utilizador autenticado ou devolve 404."""
    variantes = services.listar_variantes(
        current_user.id, produto_id=None, incluir_arquivadas=True,
    )
    variante = next((v for v in variantes if v.id == variante_id), None)
    if variante is None:
        abort(404)
    return variante


@bp.route('/variantes/<int:variante_id>/arquivar', methods=['POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def variante_arquivar(variante_id):
    variante = _variante_ou_404(variante_id)
    try:
        resultado = services.eliminar_variante(current_user.id, variante_id)
    except services.NaoEncontrado:
        abort(404)
    except services.ValidacaoInventario as erro:
        flash(str(erro), 'erro')
    except services.ConflitoConcorrencia:
        flash('A base de dados está temporariamente ocupada. Tenta novamente.', 'erro')
    except services.IntegridadeInventario:
        current_app.logger.exception('Falha de integridade ao arquivar variante %s.', variante_id)
        flash('Não foi possível arquivar a variante. Tenta novamente.', 'erro')
    else:
        if resultado.arquivado:
            flash('Variante arquivada. O histórico de movimentos foi preservado.', 'sucesso')
        else:
            flash('Variante eliminada.', 'sucesso')
    return redirect(url_for(
        'inventario.variantes_listagem', produto_id=variante.produto_id,
        estado=request.args.get('estado', 'todos'),
    ))


@bp.route('/variantes/<int:variante_id>/reactivar', methods=['POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def variante_reactivar(variante_id):
    variante = _variante_ou_404(variante_id)
    try:
        services.reactivar_variante(current_user.id, variante_id)
    except services.NaoEncontrado:
        abort(404)
    except services.ValidacaoInventario as erro:
        flash(str(erro), 'erro')
    except services.ConflitoConcorrencia:
        flash('A base de dados está temporariamente ocupada. Tenta novamente.', 'erro')
    except services.IntegridadeInventario:
        current_app.logger.exception('Falha de integridade ao reactivar variante %s.', variante_id)
        flash('Não foi possível reactivar a variante. Tenta novamente.', 'erro')
    else:
        flash('Variante reactivada.', 'sucesso')
    return redirect(url_for(
        'inventario.variantes_listagem', produto_id=variante.produto_id,
        estado=request.args.get('estado', 'todos'),
    ))


@bp.route('/variantes/<int:variante_id>/movimentos', methods=['GET', 'POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def movimento_regista(variante_id):
    """Regista entrada, saída ou ajuste de stock de uma variante."""
    variante = _variante_ou_404(variante_id)
    produto = services.obter_produto(current_user.id, variante.produto_id)

    if not variante.ativo or variante.arquivada:
        flash('Não é possível registar movimentos: a variante está arquivada ou inactiva.', 'erro')
        return redirect(url_for(
            'inventario.variantes_listagem', produto_id=variante.produto_id,
            estado=request.args.get('estado', 'todos'),
        ))
    if not produto.ativo or produto.arquivado:
        flash('Não é possível registar movimentos: o produto está arquivado ou inactivo.', 'erro')
        return redirect(url_for(
            'inventario.variantes_listagem', produto_id=variante.produto_id,
            estado=request.args.get('estado', 'todos'),
        ))

    form = MovimentoForm()
    if form.validate_on_submit():
        tipo = form.tipo.data
        quantidade = form.quantidade.data
        motivo = form.motivo.data
        nota = form.nota.data
        data_movimento = form.data_movimento.data
        sentido = form.sentido.data

        try:
            if tipo == 'entrada':
                services.registar_entrada(
                    current_user.id, variante_id, quantidade,
                    motivo=motivo, nota=nota, data_movimento=data_movimento,
                )
            elif tipo == 'saida':
                services.registar_saida(
                    current_user.id, variante_id, quantidade,
                    motivo=motivo, nota=nota, data_movimento=data_movimento,
                )
            elif tipo == 'ajuste':
                services.registar_ajuste(
                    current_user.id, variante_id, quantidade,
                    sentido=sentido, motivo=motivo, nota=nota,
                    data_movimento=data_movimento,
                )
        except services.NaoEncontrado:
            abort(404)
        except services.ValidacaoInventario as erro:
            flash(str(erro), 'erro')
        except services.StockInsuficiente as erro:
            flash(str(erro), 'erro')
        except services.ConflitoConcorrencia:
            flash('A base de dados está temporariamente ocupada. Tenta novamente.', 'erro')
        except services.IntegridadeInventario:
            current_app.logger.exception('Falha de integridade ao registar movimento.')
            flash('Não foi possível registar o movimento. Verifica os dados e tenta novamente.', 'erro')
        else:
            flash('Movimento registado.', 'sucesso')
            return redirect(url_for(
                'inventario.variantes_listagem', produto_id=variante.produto_id,
                estado=request.args.get('estado', 'todos'),
            ))

    return render_template(
        'inventario/movimento_form.html', form=form, produto=produto,
        variante=variante, titulo='Registar movimento',
    )


@bp.route('/variantes/<int:variante_id>/movimentos/historico')
@login_required
def movimentos_historico(variante_id):
    """Lista o histórico de movimentos de uma variante."""
    variante = _variante_ou_404(variante_id)
    produto = services.obter_produto(current_user.id, variante.produto_id)

    try:
        pagina = int(request.args.get('pagina', 1))
    except (TypeError, ValueError):
        pagina = 1
    if pagina < 1:
        pagina = 1

    try:
        por_pagina = int(request.args.get('por_pagina', 25))
    except (TypeError, ValueError):
        por_pagina = 25
    if por_pagina < 1:
        por_pagina = 25
    if por_pagina > 100:
        por_pagina = 100

    filtros = {
        'tipo': request.args.get('tipo') or None,
        'motivo': request.args.get('motivo') or None,
        'data_de': request.args.get('data_de') or None,
        'data_ate': request.args.get('data_ate') or None,
    }

    try:
        resultado = services.listar_movimentos(
            current_user.id, variante_id,
            tipo=filtros['tipo'], motivo=filtros['motivo'],
            data_de=filtros['data_de'], data_ate=filtros['data_ate'],
            pagina=pagina, por_pagina=por_pagina,
        )
    except services.NaoEncontrado:
        abort(404)
    except services.ValidacaoInventario as erro:
        flash(str(erro), 'erro')
        return redirect(url_for(
            'inventario.movimentos_historico', variante_id=variante_id,
            tipo=filtros['tipo'], motivo=filtros['motivo'],
            data_de=filtros['data_de'], data_ate=filtros['data_ate'],
            pagina=1, por_pagina=por_pagina,
        ))
    except services.ConflitoConcorrencia:
        flash('A base de dados está temporariamente ocupada. Tenta novamente.', 'erro')
        return redirect(url_for(
            'inventario.movimentos_historico', variante_id=variante_id,
            tipo=filtros['tipo'], motivo=filtros['motivo'],
            data_de=filtros['data_de'], data_ate=filtros['data_ate'],
            pagina=1, por_pagina=por_pagina,
        ))
    except services.IntegridadeInventario:
        current_app.logger.exception('Falha de integridade ao listar movimentos.')
        flash('Não foi possível carregar o histórico. Tenta novamente.', 'erro')
        return redirect(url_for(
            'inventario.movimentos_historico', variante_id=variante_id,
            tipo=filtros['tipo'], motivo=filtros['motivo'],
            data_de=filtros['data_de'], data_ate=filtros['data_ate'],
            pagina=1, por_pagina=por_pagina,
        ))

    try:
        stock_atual = services.obter_stock_variante(current_user.id, variante_id)
        estado_stock = services.obter_estado_stock(current_user.id, variante_id)
    except services.NaoEncontrado:
        abort(404)

    return render_template(
        'inventario/movimentos.html',
        produto=produto, variante=variante,
        movimentos=resultado['itens'], total=resultado['total'],
        pagina=resultado['pagina'], por_pagina=resultado['por_pagina'],
        total_paginas=resultado['total_paginas'],
        stock_atual=stock_atual, estado_stock=estado_stock,
        filtros=filtros,
        titulo='Histórico de movimentos',
    )


@bp.route('/produtos/<int:produto_id>/variantes/lote', methods=['GET', 'POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def variantes_lote(produto_id):
    try:
        produto = services.obter_produto(current_user.id, produto_id)
    except services.NaoEncontrado:
        abort(404)

    form = VarianteLoteForm()
    if form.validate_on_submit():
        tamanhos = form.tamanhos.data or None
        cores = form.cores.data or None
        campos = {
            'tamanhos': tamanhos,
            'cores': cores,
            'custo': form.custo.data,
            'preco': form.preco.data,
            'stock_minimo': form.stock_minimo.data,
            'unidade': form.unidade.data,
        }
        try:
            variantes = services.criar_variantes_lote(
                current_user.id, produto_id, **campos,
            )
        except services.NaoEncontrado:
            abort(404)
        except services.ValidacaoInventario as erro:
            flash(str(erro), 'erro')
        except services.ConflitoConcorrencia:
            flash('A base de dados está temporariamente ocupada. Tenta novamente.', 'erro')
        except services.IntegridadeInventario:
            current_app.logger.exception('Falha de integridade ao criar variantes em lote.')
            flash('Não foi possível guardar as variantes. Verifica os dados e tenta novamente.', 'erro')
        else:
            flash(f'{len(variantes)} variante(s) criada(s).', 'sucesso')
            return redirect(url_for(
                'inventario.variantes_listagem', produto_id=produto_id,
                estado=request.args.get('estado', 'todos'),
            ))
    return render_template(
        'inventario/variantes_lote.html', form=form, produto=produto,
    )


@bp.route('/categorias')
@login_required
def categorias():
    return render_template(
        'inventario/categorias.html',
        categorias=services.listar_categorias(current_user.id),
    )


@bp.route('/categorias/nova', methods=['GET', 'POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def categoria_nova():
    form = CategoriaForm()
    if form.validate_on_submit():
        try:
            services.criar_categoria(current_user.id, form.nome.data)
        except services.ValidacaoInventario as erro:
            form.nome.errors.append(str(erro))
        else:
            flash('Categoria criada.', 'sucesso')
            return redirect(url_for('inventario.categorias'))
    return render_template('inventario/categoria_form.html', form=form, titulo='Nova categoria')


@bp.route('/categorias/<int:categoria_id>/editar', methods=['GET', 'POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def categoria_editar(categoria_id):
    categoria = _categoria_propria(categoria_id)
    if categoria is None:
        abort(404)

    form = CategoriaForm(obj=categoria)
    if form.validate_on_submit():
        try:
            services.alterar_categoria(current_user.id, categoria_id, form.nome.data)
        except services.NaoEncontrado:
            abort(404)
        except services.ValidacaoInventario as erro:
            form.nome.errors.append(str(erro))
        else:
            flash('Categoria actualizada.', 'sucesso')
            return redirect(url_for('inventario.categorias'))
    return render_template(
        'inventario/categoria_form.html', form=form,
        titulo='Editar categoria', categoria=categoria,
    )


# ── Fase 2 do redesign: Receber / Entregar (uma operação de cada vez) ─────
# Rotas finas sobre registar_entrada/registar_saida existentes: sem regras
# novas, sem stock negativo (o serviço já o impede), movimentos imutáveis.

_TITULO_OPERACAO = {'entrada': 'Receber produtos', 'saida': 'Entregar produtos'}
_MOTIVOS_OPERACAO = {
    'entrada': [('compra', 'Chegou uma compra'),
                ('producao', 'Produzi eu próprio'),
                ('outro', 'Outro motivo')],
    'saida': [('venda', 'Entreguei ou vendi'),
              ('perda', 'Perdeu-se ou estragou-se'),
              ('outro', 'Outro motivo')],
}
_ROTULO_MOTIVO = {valor: rotulo for opcoes in _MOTIVOS_OPERACAO.values()
                  for valor, rotulo in opcoes}
_ROTULO_MOTIVO['compra'] = 'Chegou uma compra'


def _fmt_quantidade(valor):
    """Quantidade para ecrã em PT-PT, sem zeros decimais supérfluos."""
    return format(Decimal(valor).normalize(), 'f').replace('.', ',')


def _fmt_quantidade_input(valor):
    """Quantidade para value de input, com ponto decimal e sem zeros finais."""
    return format(Decimal(valor).normalize(), 'f')


def _fmt_valor(valor, casas=2):
    """Valor monetário para ecrã em PT-PT, com casas fixas e vírgula decimal."""
    return format(Decimal(valor), f'.{casas}f').replace('.', ',')


@bp.app_template_filter('quantidade')
def filtro_quantidade(valor):
    return _fmt_quantidade(valor)


@bp.app_template_filter('valor')
def filtro_valor(valor, casas=2):
    return _fmt_valor(valor, casas)


def _normalizar_pesquisa(texto):
    sem_acentos = ''.join(
        c for c in unicodedata.normalize('NFD', texto or '')
        if unicodedata.category(c) != 'Mn'
    )
    return sem_acentos.casefold()


def _rotulo_opcao(produto, variante):
    partes = [p for p in (variante.tamanho, variante.cor) if p]
    return produto.nome + (f" ({' · '.join(partes)})" if partes else '')


def _opcoes_correspondentes(termo):
    """Devolve lista de dicts {produto, variante, stock, stock_fmt, rotulo}
    para opções activas do utilizador que correspondem ao termo.
    Usada por Receber, Entregar e Stock — mesma lógica, mesmo template de resultados."""
    if not termo:
        return []
    produtos = {p.id: p for p in services.listar_produtos(
        current_user.id, incluir_arquivados=False)}
    variantes = [v for v in services.listar_variantes(
        current_user.id, incluir_arquivadas=False)
        if v.ativo and v.produto_id in produtos]
    chave = _normalizar_pesquisa(termo)
    chave_compacta = ''.join(c for c in chave if c.isalnum())

    def corresponde(variante):
        produto = produtos[variante.produto_id]
        campos = [produto.nome, variante.sku, variante.tamanho, variante.cor,
                  _rotulo_opcao(produto, variante)]
        for campo in campos:
            if not campo:
                continue
            normalizado = _normalizar_pesquisa(campo)
            if chave in normalizado:
                return True
            if chave_compacta and chave_compacta in ''.join(
                    c for c in normalizado if c.isalnum()):
                return True
        return False

    correspondentes = [v for v in variantes if corresponde(v)]
    if not correspondentes:
        return []
    stocks = services.obter_stocks_variantes(
        current_user.id, [v.id for v in correspondentes])
    return [{
        'produto': produtos[v.produto_id],
        'variante': v,
        'stock': stocks.get(v.id, Decimal('0')),
        'stock_fmt': _fmt_quantidade(stocks.get(v.id, Decimal('0'))),
        'rotulo': _rotulo_opcao(produtos[v.produto_id], v),
    } for v in correspondentes]


def _pesquisa_operacao(tipo):
    termo = request.args.get('q', '').strip()
    resultados = _opcoes_correspondentes(termo) if termo else []
    return render_template(
        'inventario/operacao_pesquisa.html', tipo=tipo, termo=termo,
        titulo=_TITULO_OPERACAO[tipo], resultados=resultados,
    )


@bp.route('/receber')
@login_required
def receber():
    return _pesquisa_operacao('entrada')


@bp.route('/entregar')
@login_required
def entregar():
    return _pesquisa_operacao('saida')


@bp.route('/stock')
@login_required
def stock():
    """Stock global: pesquisa + filtros + quantidade + ações."""
    termo = request.args.get('q', '').strip()
    filtro = request.args.get('filtro', 'todos')
    if filtro not in ('todos', 'com-stock', 'baixo', 'esgotados'):
        abort(400)

    produtos = {p.id: p for p in services.listar_produtos(
        current_user.id, incluir_arquivados=False)}
    variantes = [v for v in services.listar_variantes(
        current_user.id, incluir_arquivadas=False)
        if v.ativo and v.produto_id in produtos]

    if termo:
        chave = _normalizar_pesquisa(termo)
        chave_compacta = ''.join(c for c in chave if c.isalnum())

        def corresponde(variante):
            produto = produtos[variante.produto_id]
            campos = [produto.nome, variante.sku, variante.tamanho, variante.cor,
                      _rotulo_opcao(produto, variante)]
            for campo in campos:
                if not campo:
                    continue
                normalizado = _normalizar_pesquisa(campo)
                if chave in normalizado:
                    return True
                if chave_compacta and chave_compacta in ''.join(
                        c for c in normalizado if c.isalnum()):
                    return True
            return False
        variantes = [v for v in variantes if corresponde(v)]

    stocks = services.obter_stocks_variantes(
        current_user.id, [v.id for v in variantes]) if variantes else {}

    itens = []
    for v in variantes:
        stock = stocks.get(v.id, Decimal('0'))
        if stock == 0:
            estado = 'esgotados'
        elif stock <= v.stock_minimo:
            estado = 'baixo'
        else:
            estado = 'com-stock'
        if filtro != 'todos' and estado != filtro:
            continue
        itens.append({
            'produto': produtos[v.produto_id],
            'variante': v,
            'stock': stock,
            'stock_fmt': _fmt_quantidade(stock),
            'rotulo': _rotulo_opcao(produtos[v.produto_id], v),
            'estado': estado,
        })

    # Ordenação: produto (A–Z), depois opção
    itens.sort(key=lambda x: (x['produto'].nome.lower(), x['rotulo'].lower()))

    return render_template(
        'inventario/stock.html', termo=termo, filtro=filtro, itens=itens,
        total=len(itens),
    )


def _preparar_operacao(variante_id, tipo):
    """(variante, produto, stock) ou redirect para a pesquisa se inactiva."""
    variante = _variante_ou_404(variante_id)
    produto = services.obter_produto(current_user.id, variante.produto_id)
    if (not variante.ativo or variante.arquivada
            or not produto.ativo or produto.arquivado):
        flash('Este artigo já não está disponível para operações.', 'erro')
        destino = 'inventario.receber' if tipo == 'entrada' else 'inventario.entregar'
        return redirect(url_for(destino))
    stock = services.obter_stock_variante(current_user.id, variante_id)
    if tipo == 'saida' and stock <= 0:
        flash('Este artigo está sem stock. Não é possível entregar. '
              'Recebe primeiro para repor.', 'erro')
        return redirect(url_for('inventario.entregar'))
    return variante, produto, stock


def _form_operacao(tipo):
    form = OperacaoStockForm()
    form.motivo.choices = _MOTIVOS_OPERACAO[tipo]
    return form


def _ecra_operacao(tipo, variante, produto, stock, form):
    return render_template(
        'inventario/operacao_form.html', tipo=tipo, form=form,
        produto=produto, variante=variante, stock=stock,
        stock_fmt=_fmt_quantidade(stock),
        rotulo=_rotulo_opcao(produto, variante),
        titulo=_TITULO_OPERACAO[tipo],
        motivos=_MOTIVOS_OPERACAO[tipo],
    )


def _opcao_pagina(tipo, variante_id):
    preparado = _preparar_operacao(variante_id, tipo)
    if not isinstance(preparado, tuple):
        return preparado
    variante, produto, stock = preparado
    return _ecra_operacao(tipo, variante, produto, stock, _form_operacao(tipo))


@bp.route('/receber/<int:variante_id>')
@login_required
def receber_opcao(variante_id):
    return _opcao_pagina('entrada', variante_id)


@bp.route('/entregar/<int:variante_id>')
@login_required
def entregar_opcao(variante_id):
    return _opcao_pagina('saida', variante_id)


# ── Tarefa 3.4/3.5: Correção de quantidade (preview + token + serviço atómico) ──
from itsdangerous import TimestampSigner, BadSignature, SignatureExpired
import json
import base64

_CORR_SIGNER = lambda: TimestampSigner(current_app.config['SECRET_KEY'])
_CORR_MAX_AGE = 600  # 10 minutos


def _corrigir_preparar(variante_id):
    """(variante, produto, stock) ou redirect para stock se inactiva/alheia."""
    variante = _variante_ou_404(variante_id)
    produto = services.obter_produto(current_user.id, variante.produto_id)
    if (not variante.ativo or variante.arquivada
            or not produto.ativo or produto.arquivado):
        flash('Este artigo já não está disponível para operações.', 'erro')
        return redirect(url_for('inventario.stock'))
    stock = services.obter_stock_variante(current_user.id, variante_id)
    return variante, produto, stock


def _gerar_token_correcao(user_id, variante_id, stock_esperado, quantidade_contada):
    payload = json.dumps({
        'u': user_id, 'v': variante_id,
        'e': str(stock_esperado), 'c': str(quantidade_contada),
    }).encode()
    signed = _CORR_SIGNER().sign(payload)
    return base64.urlsafe_b64encode(signed).decode()


def _validar_token_correcao(token, user_id, variante_id):
    try:
        signed = base64.urlsafe_b64decode(token.encode())
        payload = _CORR_SIGNER().unsign(signed, max_age=_CORR_MAX_AGE)
        dados = json.loads(payload.decode())
    except (BadSignature, SignatureExpired, json.JSONDecodeError, ValueError):
        return None
    if int(dados.get('u', -1)) != user_id or int(dados.get('v', -1)) != variante_id:
        return None
    try:
        stock_esperado = Decimal(dados['e'])
        quantidade_contada = Decimal(dados['c'])
    except (KeyError, ValueError):
        return None
    return stock_esperado, quantidade_contada


@bp.route('/corrigir/<int:variante_id>')
@login_required
def corrigir_opcao(variante_id):
    preparado = _corrigir_preparar(variante_id)
    if isinstance(preparado, tuple):
        variante, produto, stock = preparado
        return render_template(
            'inventario/correcao_form.html',
            produto=produto, variante=variante,
            stock=stock, stock_fmt=_fmt_quantidade(stock),
            rotulo=_rotulo_opcao(produto, variante),
        )
    return preparado


@bp.route('/corrigir/<int:variante_id>', methods=['POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def corrigir_preview(variante_id):
    """Passo 1: recebe 'quantidade contada', valida e mostra preview com token."""
    preparado = _corrigir_preparar(variante_id)
    if not isinstance(preparado, tuple):
        return preparado
    variante, produto, stock = preparado
    form = CorrecaoForm()
    if form.validate_on_submit():
        quantidade = form.quantidade.data
        if quantidade == stock:
            return render_template(
                'inventario/correcao_igual.html',
                produto=produto, variante=variante,
                stock_fmt=_fmt_quantidade(stock), unidade=variante.unidade,
            )
        # Gera token assinado com stock_esperado e quantidade_contada
        token = _gerar_token_correcao(current_user.id, variante_id, stock, quantidade)
        # Calcula preview para o template
        if quantidade > stock:
            diff_fmt = '+' + _fmt_quantidade(quantidade - stock)
            msg = f'Faltam registar {diff_fmt}. Passamos a ter {_fmt_quantidade(quantidade)}.'
        else:
            diff_fmt = _fmt_quantidade(stock - quantidade)
            msg = f'Sobram registadas {diff_fmt}. Passamos a ter {_fmt_quantidade(quantidade)}.'
        return render_template(
            'inventario/correcao_confirmar.html',
            produto=produto, variante=variante,
            stock_fmt=_fmt_quantidade(stock), unidade=variante.unidade,
            contada_fmt=_fmt_quantidade(quantidade),
            novo_stock_fmt=_fmt_quantidade(quantidade),
            mensagem=msg,
            token=token,
        )
    return render_template(
        'inventario/correcao_form.html',
        produto=produto, variante=variante,
        stock=stock, stock_fmt=_fmt_quantidade(stock),
        rotulo=_rotulo_opcao(produto, variante),
        form=form,
    )


@bp.route('/corrigir/<int:variante_id>/confirmar', methods=['POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def corrigir_confirmar(variante_id):
    """Passo 2: recebe token, valida e chama serviço atómico."""
    token = request.form.get('token', '')
    validado = _validar_token_correcao(token, current_user.id, variante_id)
    if not validado:
        flash('Token inválido ou expirado. Tente novamente.', 'erro')
        return redirect(url_for('inventario.corrigir_opcao', variante_id=variante_id))
    stock_esperado, quantidade_contada = validado
    try:
        res = services.corrigir_stock_para(
            current_user.id, variante_id, quantidade_contada, stock_esperado)
    except services.StockAlterado:
        # Stock mudou: mostra nova pré-visualização com stock actual
        variante = _variante_ou_404(variante_id)
        produto = services.obter_produto(current_user.id, variante.produto_id)
        stock_actual = services.obter_stock_variante(current_user.id, variante_id)
        if quantidade_contada == stock_actual:
            return render_template(
                'inventario/correcao_igual.html',
                produto=produto, variante=variante,
                stock_fmt=_fmt_quantidade(stock_actual), unidade=variante.unidade,
            )
        if quantidade_contada > stock_actual:
            diff_fmt = '+' + _fmt_quantidade(quantidade_contada - stock_actual)
            msg = f'Faltam registar {diff_fmt}. Passamos a ter {_fmt_quantidade(quantidade_contada)}.'
        else:
            diff_fmt = _fmt_quantidade(stock_actual - quantidade_contada)
            msg = f'Sobram registadas {diff_fmt}. Passamos a ter {_fmt_quantidade(quantidade_contada)}.'
        novo_token = _gerar_token_correcao(current_user.id, variante_id, stock_actual, quantidade_contada)
        flash('O stock foi alterado. Confira e confirme novamente.', 'aviso')
        return render_template(
            'inventario/correcao_confirmar.html',
            produto=produto, variante=variante,
            stock_fmt=_fmt_quantidade(stock_actual), unidade=variante.unidade,
            contada_fmt=_fmt_quantidade(quantidade_contada),
            novo_stock_fmt=_fmt_quantidade(quantidade_contada),
            mensagem=msg,
            token=novo_token,
        )
    except services.NaoEncontrado:
        abort(404)
    except services.ValidacaoInventario as erro:
        flash(str(erro), 'erro')
        return redirect(url_for('inventario.corrigir_opcao', variante_id=variante_id))
    except services.ConflitoConcorrencia:
        flash('A base de dados está temporariamente ocupada. Tenta novamente.', 'erro')
        return redirect(url_for('inventario.corrigir_opcao', variante_id=variante_id))

    variante = _variante_ou_404(variante_id)
    produto = services.obter_produto(current_user.id, variante.produto_id)
    stock_final = services.obter_stock_variante(current_user.id, variante_id)
    if res.movimento is None:
        return render_template(
            'inventario/correcao_igual.html',
            produto=produto, variante=variante,
            stock_fmt=_fmt_quantidade(stock_final), unidade=variante.unidade,
        )
    return render_template(
        'inventario/correcao_resultado.html',
        produto=produto, variante=variante,
        stock_anterior_fmt=_fmt_quantidade(res.stock_anterior),
        contada_fmt=_fmt_quantidade(res.quantidade_contada),
        stock_final_fmt=_fmt_quantidade(stock_final),
        unidade=variante.unidade,
        movimento=res.movimento,
    )


def _confirmar_operacao(tipo, variante_id):
    """Passo 1 (POST): valida e mostra a confirmação — ainda não grava."""
    preparado = _preparar_operacao(variante_id, tipo)
    if not isinstance(preparado, tuple):
        return preparado
    variante, produto, stock = preparado
    form = _form_operacao(tipo)
    if form.validate_on_submit():
        quantidade = form.quantidade.data
        if tipo == 'saida' and quantidade > stock:
            flash(f'Só temos {_fmt_quantidade(stock)} deste artigo. '
                  'Entrega uma quantidade menor.', 'erro')
        else:
            novo_stock = stock + quantidade if tipo == 'entrada' else stock - quantidade
            return render_template(
                'inventario/operacao_confirmar.html', tipo=tipo, form=form,
                produto=produto, variante=variante,
                rotulo=_rotulo_opcao(produto, variante),
                quantidade_fmt=_fmt_quantidade(quantidade),
                quantidade_input=_fmt_quantidade_input(quantidade),
                stock_fmt=_fmt_quantidade(stock),
                novo_stock_fmt=_fmt_quantidade(novo_stock),
                motivo_rotulo=_ROTULO_MOTIVO.get(form.motivo.data, form.motivo.data),
                unidade=variante.unidade,
            )
    return _ecra_operacao(tipo, variante, produto, stock, form)


@bp.route('/receber/<int:variante_id>', methods=['POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def receber_confirmar_passo1(variante_id):
    return _confirmar_operacao('entrada', variante_id)


@bp.route('/entregar/<int:variante_id>', methods=['POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def entregar_confirmar_passo1(variante_id):
    return _confirmar_operacao('saida', variante_id)


def _gravar_operacao(tipo, variante_id):
    """Passo 2 (POST): grava uma única operação via serviço existente."""
    preparado = _preparar_operacao(variante_id, tipo)
    if not isinstance(preparado, tuple):
        return preparado
    variante, produto, stock = preparado
    form = _form_operacao(tipo)
    destino_form = ('inventario.entregar_opcao' if tipo == 'saida'
                    else 'inventario.receber_opcao')
    if not form.validate_on_submit():
        return redirect(url_for(destino_form, variante_id=variante_id))
    try:
        if tipo == 'entrada':
            services.registar_entrada(
                current_user.id, variante_id, form.quantidade.data,
                motivo=form.motivo.data, nota=form.nota.data or None)
        else:
            services.registar_saida(
                current_user.id, variante_id, form.quantidade.data,
                motivo=form.motivo.data, nota=form.nota.data or None)
    except services.NaoEncontrado:
        abort(404)
    except services.StockInsuficiente:
        flash(f'Só temos {_fmt_quantidade(stock)} deste artigo. '
              'Entrega uma quantidade menor.', 'erro')
        return redirect(url_for(destino_form, variante_id=variante_id))
    except services.ValidacaoInventario as erro:
        flash(str(erro), 'erro')
        return redirect(url_for(destino_form, variante_id=variante_id))
    except services.ConflitoConcorrencia:
        flash('A base de dados está temporariamente ocupada. Tenta novamente.', 'erro')
        return redirect(url_for(destino_form, variante_id=variante_id))
    session['ultima_operacao_inv'] = {
        'tipo': tipo, 'variante_id': variante_id,
        'quantidade': str(form.quantidade.data), 'motivo': form.motivo.data,
    }
    return redirect(url_for('inventario.operacao_resultado',
                            variante_id=variante_id))


@bp.route('/receber/<int:variante_id>/confirmar', methods=['POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def receber_gravar(variante_id):
    return _gravar_operacao('entrada', variante_id)


@bp.route('/entregar/<int:variante_id>/confirmar', methods=['POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def entregar_gravar(variante_id):
    return _gravar_operacao('saida', variante_id)


@bp.route('/operacao/<int:variante_id>/resultado')
@login_required
def operacao_resultado(variante_id):
    dados = session.pop('ultima_operacao_inv', None)
    if not dados or dados.get('variante_id') != variante_id:
        return redirect(url_for('inventario.index'))
    variante = _variante_ou_404(variante_id)
    produto = services.obter_produto(current_user.id, variante.produto_id)
    stock = services.obter_stock_variante(current_user.id, variante_id)
    return render_template(
        'inventario/operacao_resultado.html', tipo=dados['tipo'],
        produto=produto, variante=variante,
        rotulo=_rotulo_opcao(produto, variante),
        quantidade_fmt=_fmt_quantidade(Decimal(dados['quantidade'])),
        stock_fmt=_fmt_quantidade(stock), unidade=variante.unidade,
        motivo_rotulo=_ROTULO_MOTIVO.get(dados['motivo'], dados['motivo']),
    )


@bp.route('/categorias/<int:categoria_id>/eliminar', methods=['POST'])
@login_required
@limiter.limit('10/minute', methods=['POST'])
def categoria_eliminar(categoria_id):
    try:
        services.eliminar_categoria(current_user.id, categoria_id)
    except services.NaoEncontrado:
        abort(404)
    except services.RecursoEmUso as erro:
        flash(str(erro), 'erro')
    else:
        flash('Categoria eliminada.', 'sucesso')
    return redirect(url_for('inventario.categorias'))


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
