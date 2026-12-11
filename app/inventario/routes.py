"""Rotas web de categorias e listagem de produtos do Inventário."""
from flask import abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import limiter
from app.inventario import bp
from app.inventario.forms import CategoriaForm, ProdutoForm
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
