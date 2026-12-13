"""Rotas web de categorias, produtos e variantes do Inventário."""
from decimal import Decimal

from flask import abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import limiter
from app.inventario import bp
from app.inventario.forms import (
    CategoriaForm,
    MovimentoForm,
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
    return redirect(url_for('inventario.produtos'))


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
    estado = estados_recebidos[0] if estados_recebidos else 'todos'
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
    return render_template(
        'inventario/produtos.html',
        produtos=resultados,
        categorias=categorias,
        categorias_por_id=categorias_por_id,
        termo=termo,
        categoria_id=categoria_id,
        estado=estado,
        total=len(resultados),
        filtros_ativos=bool(termo or categoria_id is not None or estado != 'todos'),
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
