"""Testes de rotas da Tarefa 4.1 — acesso e categorias."""
import re
from decimal import Decimal
from html import unescape
from urllib.parse import parse_qs, urlparse

import pytest

from app import create_app, db
from app.auth.models import User
from app.inventario import services
from app.modulos.models import UserModulo


@pytest.fixture
def app():
    app = create_app('testing')
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()


@pytest.fixture
def client(app):
    return app.test_client()


def _criar_utilizador(app, nome, inventario=None):
    with app.app_context():
        utilizador = User(
            username=nome,
            email=f'{nome}@example.test',
            password_hash='hash-de-teste',
        )
        db.session.add(utilizador)
        db.session.flush()
        if inventario is not None:
            db.session.add(UserModulo(
                user_id=utilizador.id,
                modulo_slug='inventario',
                ativo=inventario,
            ))
        db.session.commit()
        return utilizador.id


def _autenticar(client, user_id):
    with client.session_transaction() as sessao:
        sessao['_user_id'] = str(user_id)
        sessao['_fresh'] = True


def _token_csrf(client):
    resposta = client.get('/modulos/loja')
    assert resposta.status_code == 200
    correspondencia = re.search(
        rb'<meta name="csrf-token" content="([^"]+)"', resposta.data,
    )
    assert correspondencia is not None
    return correspondencia.group(1).decode()


def test_utilizador_anonimo_e_redireccionado_para_login(client):
    resposta = client.get('/inventario/categorias')

    assert resposta.status_code == 302
    assert '/auth/login' in resposta.headers['Location']


@pytest.mark.parametrize('estado_modulo', [None, False])
def test_utilizador_sem_modulo_activo_recebe_403_na_listagem(app, client, estado_modulo):
    user_id = _criar_utilizador(app, f'sem_modulo_{estado_modulo}', estado_modulo)
    _autenticar(client, user_id)

    resposta = client.get('/inventario/categorias')
    resposta_produtos = client.get('/inventario/produtos')

    assert resposta.status_code == 403
    assert resposta_produtos.status_code == 403


def test_post_sem_modulo_activo_com_csrf_valido_nao_cria_categoria(app, client):
    user_id = _criar_utilizador(app, 'sem_modulo_post')
    _autenticar(client, user_id)
    app.config['WTF_CSRF_ENABLED'] = True
    token = _token_csrf(client)

    resposta = client.post('/inventario/categorias/nova', data={
        'csrf_token': token,
        'nome': 'Bloqueada',
    })

    assert resposta.status_code == 403
    with app.app_context():
        assert services.listar_categorias(user_id) == []


def test_modulo_activo_abre_dashboard_indice_e_listagem(app, client):
    user_id = _criar_utilizador(app, 'com_modulo', True)
    _autenticar(client, user_id)

    dashboard = client.get('/')
    indice = client.get('/inventario/')
    listagem = client.get('/inventario/categorias')
    produtos = client.get('/inventario/produtos')

    assert dashboard.status_code == 200
    assert b'href="/inventario/"' in dashboard.data
    # Fase 1 do redesign: `/inventario/` é o ecrã inicial de tarefas (200),
    # já não um redireccionamento para a listagem de produtos.
    assert indice.status_code == 200
    assert b'Receber produtos' in indice.data
    assert listagem.status_code == 200
    assert produtos.status_code == 200


def test_listagem_produtos_exige_login(client):
    resposta = client.get('/inventario/produtos')

    assert resposta.status_code == 302
    assert '/auth/login' in resposta.headers['Location']


def test_listagem_produtos_apresenta_nome_categoria_e_filtros(app, client):
    user_id = _criar_utilizador(app, 'produtos_template', True)
    categoria = services.criar_categoria(user_id, 'Calçado')
    services.criar_produto(user_id, nome='Bota', categoria_id=categoria.id)
    services.criar_produto(user_id, nome='Sandália')
    _autenticar(client, user_id)

    resposta = client.get('/inventario/produtos')

    assert resposta.status_code == 200
    assert b'Bota' in resposta.data
    assert 'Calçado'.encode() in resposta.data
    assert 'Sandália'.encode() in resposta.data
    assert b'Sem categoria' in resposta.data
    assert b'name="termo"' in resposta.data
    assert b'name="categoria_id"' in resposta.data
    assert b'name="estado"' in resposta.data
    assert b'value="activos" selected' in resposta.data
    assert b'aria-current="page"' in resposta.data
    assert b'href="/inventario/categorias"' in resposta.data
    assert b'href="/inventario/produtos"' in resposta.data
    assert b'Nova categoria' not in resposta.data
    assert b'Adicionar produto' not in resposta.data


def test_navegacao_identifica_categorias_como_secao_activa(app, client):
    user_id = _criar_utilizador(app, 'navegacao_categorias', True)
    _autenticar(client, user_id)

    resposta = client.get('/inventario/categorias')

    assert resposta.status_code == 200
    assert b'aria-current="page"' in resposta.data
    assert b'href="/inventario/produtos"' in resposta.data
    assert b'href="/inventario/categorias"' in resposta.data


def test_listagem_produtos_normaliza_filtros_e_usa_id_autenticado(
        app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'filtros_produtos', True)
    categoria = services.criar_categoria(user_id, 'Ténis')
    _autenticar(client, user_id)
    chamadas = []
    pesquisar_real = services.pesquisar_produtos

    def pesquisar_observada(recebido_user_id, **filtros):
        chamadas.append((recebido_user_id, filtros))
        return pesquisar_real(recebido_user_id, **filtros)

    monkeypatch.setattr(services, 'pesquisar_produtos', pesquisar_observada)
    resposta = client.get(
        '/inventario/produtos',
        query_string={
            'termo': '  corrida  ',
            'categoria_id': str(categoria.id),
            'estado': 'activos',
            'user_id': '999999',
        },
    )

    assert resposta.status_code == 200
    assert chamadas == [(user_id, {
        'termo': 'corrida', 'categoria_id': categoria.id, 'estado': 'activos',
    })]
    assert b'value="corrida"' in resposta.data
    assert f'value="{categoria.id}" selected'.encode() in resposta.data
    assert b'value="activos" selected' in resposta.data


def test_listagem_produtos_aceita_termo_unico(app, client):
    user_id = _criar_utilizador(app, 'termo_unico', True)
    services.criar_produto(user_id, nome='Caneca azul')
    services.criar_produto(user_id, nome='Copo verde')
    _autenticar(client, user_id)

    resposta = client.get('/inventario/produtos?termo=Caneca')

    assert resposta.status_code == 200
    assert 'Caneca azul'.encode() in resposta.data
    assert b'Copo verde' not in resposta.data


@pytest.mark.parametrize('query', [
    'termo=Caneca&termo=Copo',
    'termo=Caneca&termo=Caneca',
])
def test_listagem_produtos_rejeita_termo_repetido(app, client, query):
    user_id = _criar_utilizador(app, 'termo_repetido', True)
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos?{query}')

    assert resposta.status_code == 400


def test_parametros_vazios_equivalem_a_ausencia_de_filtros(app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'filtros_vazios', True)
    _autenticar(client, user_id)
    chamadas = []
    pesquisar_real = services.pesquisar_produtos

    def pesquisar_observada(recebido_user_id, **filtros):
        chamadas.append((recebido_user_id, filtros))
        return pesquisar_real(recebido_user_id, **filtros)

    monkeypatch.setattr(services, 'pesquisar_produtos', pesquisar_observada)
    resposta = client.get('/inventario/produtos', query_string={
        'termo': '   ', 'categoria_id': '',
    })

    assert resposta.status_code == 200
    assert chamadas == [(user_id, {
        'termo': None, 'categoria_id': None, 'estado': 'activos',
    })]


@pytest.mark.parametrize('categoria_id', ['abc', '0', '-1'])
def test_listagem_produtos_rejeita_categoria_id_invalido(app, client, categoria_id):
    user_id = _criar_utilizador(app, f'categoria_invalida_{categoria_id}', True)
    _autenticar(client, user_id)

    resposta = client.get('/inventario/produtos', query_string={
        'categoria_id': categoria_id,
    })

    assert resposta.status_code == 400


@pytest.mark.parametrize('categoria_alheia', [False, True])
def test_listagem_produtos_esconde_categoria_inexistente_ou_alheia(
        app, client, categoria_alheia):
    user_id = _criar_utilizador(app, f'categoria_filtro_{categoria_alheia}', True)
    outro_id = _criar_utilizador(app, f'categoria_dona_{categoria_alheia}', True)
    categoria = services.criar_categoria(outro_id, 'Privada') if categoria_alheia else None
    categoria_id = categoria.id if categoria else 999999
    _autenticar(client, user_id)

    resposta = client.get('/inventario/produtos', query_string={
        'categoria_id': str(categoria_id),
    })

    assert resposta.status_code == 404


def test_listagem_produtos_rejeita_estado_explicitamente_invalido(app, client):
    user_id = _criar_utilizador(app, 'estado_invalido', True)
    _autenticar(client, user_id)

    resposta = client.get('/inventario/produtos', query_string={'estado': 'activos,all'})

    assert resposta.status_code == 400


@pytest.mark.parametrize(
    ('estado', 'esperados'),
    [
        ('todos', ('Activo', 'Arquivado')),
        ('activos', ('Activo',)),
        ('arquivados', ('Arquivado',)),
    ],
)
def test_listagem_produtos_aplica_estado(app, client, estado, esperados):
    user_id = _criar_utilizador(app, f'estado_{estado}', True)
    services.criar_produto(user_id, nome='Activo')
    produto_arquivado = services.criar_produto(user_id, nome='Arquivado')
    services.arquivar_produto(user_id, produto_arquivado.id)
    _autenticar(client, user_id)

    resposta = client.get('/inventario/produtos', query_string={'estado': estado})

    assert resposta.status_code == 200
    for nome in ('Activo', 'Arquivado'):
        marcador = f'>{nome}</a></h3>'.encode()
        assert (marcador in resposta.data) is (nome in esperados)


def test_listagem_todos_identifica_produto_arquivado_sem_marcar_activo(app, client):
    user_id = _criar_utilizador(app, 'listagem_estado_cartoes', True)
    activo = services.criar_produto(user_id, nome='Produto activo')
    arquivado = services.criar_produto(user_id, nome='Produto arquivado')
    services.arquivar_produto(user_id, arquivado.id)
    _autenticar(client, user_id)

    resposta = client.get('/inventario/produtos?estado=todos')

    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    cartoes = re.findall(
        r'<article class="cartao-modulo inventario-produto-cartao">(.*?)</article>',
        html,
        flags=re.DOTALL,
    )
    cartao_activo = next(
        cartao for cartao in cartoes
        if f'/inventario/produtos/{activo.id}?' in cartao
    )
    cartao_arquivado = next(
        cartao for cartao in cartoes
        if f'/inventario/produtos/{arquivado.id}?' in cartao
    )

    assert 'Produto activo' in cartao_activo
    assert 'inventario-estado-produto' not in cartao_activo
    assert 'Produto arquivado' in cartao_arquivado
    assert '<span class="inventario-estado-produto arquivado"' in cartao_arquivado
    assert 'aria-label="Estado do produto: arquivado"' in cartao_arquivado
    assert '>Arquivado</span>' in cartao_arquivado


def test_listagem_produtos_isola_produtos_e_categorias_e_ignora_user_id_get(
        app, client):
    user_id = _criar_utilizador(app, 'dono_lista_produtos', True)
    outro_id = _criar_utilizador(app, 'outro_dono_lista', True)
    categoria_propria = services.criar_categoria(user_id, 'Própria')
    categoria_alheia = services.criar_categoria(outro_id, 'Categoria secreta')
    services.criar_produto(user_id, nome='Produto próprio', categoria_id=categoria_propria.id)
    services.criar_produto(outro_id, nome='Produto alheio', categoria_id=categoria_alheia.id)
    _autenticar(client, user_id)

    resposta = client.get('/inventario/produtos', query_string={'user_id': outro_id})

    assert resposta.status_code == 200
    assert 'Produto próprio'.encode() in resposta.data
    assert b'Produto alheio' not in resposta.data
    assert 'Própria'.encode() in resposta.data
    assert b'Categoria secreta' not in resposta.data


def test_listagem_produtos_sem_produtos_mostra_estado_vazio(app, client):
    user_id = _criar_utilizador(app, 'lista_sem_produtos', True)
    _autenticar(client, user_id)

    resposta = client.get('/inventario/produtos')

    assert resposta.status_code == 200
    assert 'Ainda não tens produtos.'.encode() in resposta.data
    assert b'categorias' in resposta.data.lower()


def test_listagem_produtos_sem_resultados_mostra_mensagem_adequada(app, client):
    user_id = _criar_utilizador(app, 'sem_resultados_produtos', True)
    services.criar_produto(user_id, nome='Produto existente')
    _autenticar(client, user_id)

    sem_resultados = client.get(
        '/inventario/produtos', query_string={'termo': 'inexistente'},
    )

    assert sem_resultados.status_code == 200
    assert b'Produto existente' not in sem_resultados.data
    assert 'Não foram encontrados produtos com estes filtros.'.encode() in sem_resultados.data


def test_loja_apresenta_inventario_instalavel(app, client):
    user_id = _criar_utilizador(app, 'loja_inventario')
    _autenticar(client, user_id)

    resposta = client.get('/modulos/loja')

    assert resposta.status_code == 200
    assert 'Inventário'.encode() in resposta.data
    assert b'data-slug="inventario"' in resposta.data


def test_listagem_mostra_apenas_categorias_do_utilizador(app, client):
    user_id = _criar_utilizador(app, 'dono_categorias', True)
    outro_id = _criar_utilizador(app, 'outro_dono', True)
    services.criar_categoria(user_id, 'Roupa')
    services.criar_categoria(outro_id, 'Segredo')
    _autenticar(client, user_id)

    resposta = client.get('/inventario/categorias')

    assert resposta.status_code == 200
    assert 'Roupa'.encode() in resposta.data
    assert 'Segredo'.encode() not in resposta.data


def test_criacao_rejeita_nome_vazio_e_duplicado(app, client):
    user_id = _criar_utilizador(app, 'criar_categoria', True)
    _autenticar(client, user_id)

    vazio = client.post('/inventario/categorias/nova', data={'nome': '  '})
    criada = client.post('/inventario/categorias/nova', data={'nome': 'Roupa'})
    duplicada = client.post('/inventario/categorias/nova', data={'nome': 'roupa'})

    assert vazio.status_code == 200
    assert b'Nome' in vazio.data
    assert criada.status_code == 302
    assert duplicada.status_code == 200
    assert 'Já existe uma categoria com esse nome.'.encode() in duplicada.data
    with app.app_context():
        assert [c.nome for c in services.listar_categorias(user_id)] == ['Roupa']


def test_edicao_actualiza_categoria_propria_e_nao_revela_categoria_alheia(app, client):
    user_id = _criar_utilizador(app, 'editar_categoria', True)
    outro_id = _criar_utilizador(app, 'categoria_alheia', True)
    propria = services.criar_categoria(user_id, 'Antiga')
    alheia = services.criar_categoria(outro_id, 'Privada')
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/categorias/{propria.id}/editar',
        data={'nome': 'Nova'},
    )
    alheia_get = client.get(f'/inventario/categorias/{alheia.id}/editar')
    alheia_post = client.post(
        f'/inventario/categorias/{alheia.id}/editar',
        data={'nome': 'Alterada'},
    )

    assert resposta.status_code == 302
    assert alheia_get.status_code == 404
    assert alheia_post.status_code == 404
    with app.app_context():
        assert [c.nome for c in services.listar_categorias(user_id)] == ['Nova']
        assert [c.nome for c in services.listar_categorias(outro_id)] == ['Privada']


def test_eliminacao_permite_categoria_livre_e_rejeita_categoria_em_uso(app, client):
    user_id = _criar_utilizador(app, 'eliminar_categoria', True)
    livre = services.criar_categoria(user_id, 'Livre')
    em_uso = services.criar_categoria(user_id, 'Em uso')
    services.criar_produto(user_id, nome='Produto associado', categoria_id=em_uso.id)
    _autenticar(client, user_id)

    eliminada = client.post(f'/inventario/categorias/{livre.id}/eliminar')
    bloqueada = client.post(
        f'/inventario/categorias/{em_uso.id}/eliminar', follow_redirects=True,
    )

    assert eliminada.status_code == 302
    assert bloqueada.status_code == 200
    assert 'A categoria ainda está associada a produtos.'.encode() in bloqueada.data
    with app.app_context():
        assert [c.id for c in services.listar_categorias(user_id)] == [em_uso.id]


def test_eliminacao_de_categoria_de_outro_utilizador_devolve_404(app, client):
    user_id = _criar_utilizador(app, 'tenta_eliminar', True)
    outro_id = _criar_utilizador(app, 'dono_categoria', True)
    alheia = services.criar_categoria(outro_id, 'Privada')
    _autenticar(client, user_id)

    resposta = client.post(f'/inventario/categorias/{alheia.id}/eliminar')

    assert resposta.status_code == 404
    with app.app_context():
        assert [c.nome for c in services.listar_categorias(outro_id)] == ['Privada']


def _capturar_render_produto(monkeypatch):
    chamadas = []

    def renderizar(template, **contexto):
        chamadas.append((template, contexto))
        return 'produto renderizado', 200

    monkeypatch.setattr('app.inventario.routes.render_template', renderizar)
    return chamadas


@pytest.mark.parametrize(('categoria', 'categoria_id'), [(False, None), (True, '1')])
def test_produto_novo_get_e_post_criam_com_user_id_autenticado(
        app, client, monkeypatch, categoria, categoria_id):
    user_id = _criar_utilizador(app, f'produto_novo_{categoria}', True)
    if categoria:
        categoria_obj = services.criar_categoria(user_id, 'Calçado')
        categoria_id = str(categoria_obj.id)
    _autenticar(client, user_id)
    chamadas_render = _capturar_render_produto(monkeypatch)
    chamadas_servico = []
    criar_real = services.criar_produto

    def criar_observado(recebido_user_id, **campos):
        chamadas_servico.append((recebido_user_id, campos))
        return criar_real(recebido_user_id, **campos)

    monkeypatch.setattr(services, 'criar_produto', criar_observado)
    get = client.get('/inventario/produtos/novo')
    dados = {
        'nome': 'Bota', 'descricao': 'Pele', 'custo_padrao': '12.3456',
        'preco_padrao': '19.99',
    }
    if categoria_id:
        dados['categoria_id'] = categoria_id
    post = client.post('/inventario/produtos/novo', data=dados)

    assert get.status_code == 200
    assert chamadas_render[0][0] == 'inventario/produto_form.html'
    assert post.status_code == 302
    assert '/inventario/produtos/1' in post.headers['Location']
    assert chamadas_servico == [(user_id, {
        'nome': 'Bota', 'categoria_id': int(categoria_id) if categoria_id else None,
        'descricao': 'Pele', 'custo_padrao': Decimal('12.3456'),
        'preco_padrao': Decimal('19.99'),
    })]
    assert chamadas_render[0][1]['categorias'] == services.listar_categorias(user_id)


def test_produto_novo_formulario_invalido_preserva_valores_e_nao_chama_servico(
        app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'produto_novo_invalido', True)
    _autenticar(client, user_id)
    renders = _capturar_render_produto(monkeypatch)
    monkeypatch.setattr(
        services, 'criar_produto',
        lambda *args, **kwargs: pytest.fail('serviço não devia ser chamado'),
    )

    resposta = client.post('/inventario/produtos/novo', data={
        'nome': '', 'custo_padrao': '-1.0000', 'preco_padrao': 'NaN',
    })

    assert resposta.status_code == 200
    form = renders[-1][1]['form']
    assert form.nome.data is None
    assert form.custo_padrao.errors
    assert form.preco_padrao.errors


def test_produto_novo_apresenta_erro_de_dominio_e_preserva_submissao(
        app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'produto_novo_dominio', True)
    _autenticar(client, user_id)
    renders = _capturar_render_produto(monkeypatch)
    chamadas = []

    def rejeitar(recebido_user_id, **campos):
        chamadas.append((recebido_user_id, campos))
        raise services.ValidacaoInventario('Nome rejeitado pelo serviço.')

    monkeypatch.setattr(services, 'criar_produto', rejeitar)
    resposta = client.post('/inventario/produtos/novo', data={'nome': 'Submetido'})

    assert resposta.status_code == 200
    assert chamadas[0][0] == user_id
    assert renders[-1][1]['form'].nome.data == 'Submetido'
    with client.session_transaction() as sessao:
        assert ('erro', 'Nome rejeitado pelo serviço.') in sessao['_flashes']


def test_produto_novo_categoria_alheia_resulta_em_404(app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'produto_categoria_alheia', True)
    outro_id = _criar_utilizador(app, 'dono_categoria_nova', True)
    categoria = services.criar_categoria(outro_id, 'Privada')
    _autenticar(client, user_id)
    monkeypatch.setattr(
        'app.inventario.routes.render_template',
        lambda *args, **kwargs: ('renderizado', 200),
    )

    resposta = client.post('/inventario/produtos/novo', data={
        'nome': 'Tentativa', 'categoria_id': str(categoria.id),
    })

    assert resposta.status_code == 404
    assert services.listar_produtos(user_id) == []


def test_formulario_novo_disponibiliza_apenas_categorias_proprias(
        app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'categorias_form_proprias', True)
    outro_id = _criar_utilizador(app, 'categorias_form_alheias', True)
    propria = services.criar_categoria(user_id, 'Própria')
    services.criar_categoria(outro_id, 'Privada')
    _autenticar(client, user_id)
    renders = _capturar_render_produto(monkeypatch)

    resposta = client.get('/inventario/produtos/novo')

    assert resposta.status_code == 200
    assert renders[0][1]['categorias'] == [propria]


def test_detalhe_produto_proprio_inexistente_alheio_e_arquivado(
        app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'produto_detalhe', True)
    outro_id = _criar_utilizador(app, 'dono_produto_detalhe', True)
    proprio = services.criar_produto(user_id, nome='Próprio')
    alheio = services.criar_produto(outro_id, nome='Privado')
    arquivado = services.criar_produto(user_id, nome='Arquivado')
    services.arquivar_produto(user_id, arquivado.id)
    _autenticar(client, user_id)
    renders = _capturar_render_produto(monkeypatch)

    detalhe = client.get(f'/inventario/produtos/{proprio.id}')
    detalhe_arquivado = client.get(f'/inventario/produtos/{arquivado.id}')
    inexistente = client.get('/inventario/produtos/999999')
    alheio_get = client.get(f'/inventario/produtos/{alheio.id}')
    alheio_post = client.post(f'/inventario/produtos/{proprio.id}')

    assert detalhe.status_code == 200
    assert renders[0][0] == 'inventario/produto_detalhe.html'
    assert renders[0][1]['produto'].id == proprio.id
    assert detalhe_arquivado.status_code == 200
    assert renders[1][1]['produto'].arquivado is True
    assert inexistente.status_code == 404
    assert alheio_get.status_code == 404
    assert alheio_post.status_code == 405


def test_edicao_produto_get_preenche_formulario_e_post_preserva_campos_omitidos(
        app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'editar_produto_preservar', True)
    categoria = services.criar_categoria(user_id, 'Roupa')
    original = services.criar_produto(
        user_id, nome='Casaco', categoria_id=categoria.id, descricao='Lã',
        custo_padrao=Decimal('10.2500'),
        preco_padrao=Decimal('20.50'),
    )
    _autenticar(client, user_id)
    renders = _capturar_render_produto(monkeypatch)
    chamadas = []
    editar_real = services.editar_produto

    def editar_observado(recebido_user_id, produto_id, **campos):
        chamadas.append((recebido_user_id, produto_id, campos))
        return editar_real(recebido_user_id, produto_id, **campos)

    monkeypatch.setattr(services, 'editar_produto', editar_observado)
    get = client.get(f'/inventario/produtos/{original.id}/editar')
    post = client.post(f'/inventario/produtos/{original.id}/editar', data={
        'nome': 'Casaco novo',
    })

    assert get.status_code == 200
    form = renders[0][1]['form']
    assert form.nome.data == 'Casaco'
    assert form.categoria_id.data == categoria.id
    assert form.descricao.data == 'Lã'
    assert form.custo_padrao.data == Decimal('10.2500')
    assert form.preco_padrao.data == Decimal('20.50')
    assert post.status_code == 302
    assert chamadas == [(user_id, original.id, {'nome': 'Casaco novo'})]
    actualizado = services.obter_produto(user_id, original.id)
    assert actualizado.nome == 'Casaco novo'
    assert actualizado.categoria_id == categoria.id
    assert actualizado.descricao == 'Lã'
    assert actualizado.custo_padrao == Decimal('10.2500')
    assert actualizado.preco_padrao == Decimal('20.50')


def test_edicao_produto_campos_opcionais_vazios_limpam_valores(app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'editar_produto_limpar', True)
    categoria = services.criar_categoria(user_id, 'Calçado')
    produto = services.criar_produto(
        user_id, nome='Bota', categoria_id=categoria.id, descricao='Descrição',
        custo_padrao=Decimal('5.0000'),
        preco_padrao=Decimal('9.99'),
    )
    _autenticar(client, user_id)
    _capturar_render_produto(monkeypatch)
    chamadas = []
    editar_real = services.editar_produto

    def editar_observado(recebido_user_id, produto_id, **campos):
        chamadas.append((recebido_user_id, produto_id, campos))
        return editar_real(recebido_user_id, produto_id, **campos)

    monkeypatch.setattr(services, 'editar_produto', editar_observado)
    resposta = client.post(f'/inventario/produtos/{produto.id}/editar', data={
        'nome': 'Bota', 'categoria_id': '', 'descricao': '',
        'custo_padrao': '', 'preco_padrao': '',
    })

    assert resposta.status_code == 302
    assert chamadas == [(user_id, produto.id, {
        'nome': 'Bota', 'categoria_id': None, 'descricao': None,
        'custo_padrao': None, 'preco_padrao': None,
    })]
    actualizado = services.obter_produto(user_id, produto.id)
    assert actualizado.categoria_id is None
    assert actualizado.descricao is None
    assert actualizado.custo_padrao is None
    assert actualizado.preco_padrao is None


def test_edicao_produto_actualiza_campos_opcionais_preenchidos(
        app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'editar_produto_preenchidos', True)
    categoria_original = services.criar_categoria(user_id, 'Original')
    categoria_nova = services.criar_categoria(user_id, 'Nova')
    produto = services.criar_produto(
        user_id, nome='Produto', categoria_id=categoria_original.id,
        descricao='Descrição antiga', custo_padrao=Decimal('2.0000'),
        preco_padrao=Decimal('3.00'),
    )
    _autenticar(client, user_id)
    _capturar_render_produto(monkeypatch)
    chamadas = []
    editar_real = services.editar_produto

    def editar_observado(recebido_user_id, produto_id, **campos):
        chamadas.append((recebido_user_id, produto_id, campos))
        return editar_real(recebido_user_id, produto_id, **campos)

    monkeypatch.setattr(services, 'editar_produto', editar_observado)
    resposta = client.post(f'/inventario/produtos/{produto.id}/editar', data={
        'nome': 'Produto actualizado', 'categoria_id': str(categoria_nova.id),
        'descricao': 'Descrição nova', 'custo_padrao': '4.1250',
        'preco_padrao': '8.75',
    })

    assert resposta.status_code == 302
    assert chamadas == [(user_id, produto.id, {
        'nome': 'Produto actualizado', 'categoria_id': categoria_nova.id,
        'descricao': 'Descrição nova', 'custo_padrao': Decimal('4.1250'),
        'preco_padrao': Decimal('8.75'),
    })]
    actualizado = services.obter_produto(user_id, produto.id)
    assert actualizado.categoria_id == categoria_nova.id
    assert actualizado.descricao == 'Descrição nova'
    assert actualizado.custo_padrao == Decimal('4.1250')
    assert actualizado.preco_padrao == Decimal('8.75')


def test_edicao_produto_categoria_alheia_inexistente_ou_produto_alheio_devolve_404(
        app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'editar_produto_404', True)
    outro_id = _criar_utilizador(app, 'outro_produto_404', True)
    produto = services.criar_produto(user_id, nome='Próprio')
    produto_alheio = services.criar_produto(outro_id, nome='Privado')
    categoria_alheia = services.criar_categoria(outro_id, 'Privada')
    _autenticar(client, user_id)
    _capturar_render_produto(monkeypatch)

    categoria_post = client.post(f'/inventario/produtos/{produto.id}/editar', data={
        'nome': 'Tentativa', 'categoria_id': str(categoria_alheia.id),
    })
    inexistente = client.get('/inventario/produtos/999999/editar')
    alheio_get = client.get(f'/inventario/produtos/{produto_alheio.id}/editar')
    alheio_post = client.post(
        f'/inventario/produtos/{produto_alheio.id}/editar',
        data={'nome': 'Alterado'},
    )

    assert categoria_post.status_code == 404
    assert inexistente.status_code == 404
    assert alheio_get.status_code == 404
    assert alheio_post.status_code == 404
    assert services.obter_produto(user_id, produto.id).nome == 'Próprio'
    assert services.obter_produto(outro_id, produto_alheio.id).nome == 'Privado'


def test_edicao_produto_arquivado_e_permitida(app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'editar_produto_arquivado', True)
    produto = services.criar_produto(user_id, nome='Antigo')
    services.arquivar_produto(user_id, produto.id)
    _autenticar(client, user_id)
    _capturar_render_produto(monkeypatch)

    resposta = client.post(
        f'/inventario/produtos/{produto.id}/editar',
        data={'nome': 'Actualizado'},
    )

    assert resposta.status_code == 302
    actualizado = services.obter_produto(user_id, produto.id)
    assert actualizado.nome == 'Actualizado'
    assert actualizado.arquivado is True


@pytest.mark.parametrize('caminho', [
    '/inventario/produtos/novo', '/inventario/produtos/1',
    '/inventario/produtos/1/editar',
])
def test_rotas_produto_exigem_autenticacao(client, caminho):
    resposta = client.get(caminho)

    assert resposta.status_code == 302
    assert '/auth/login' in resposta.headers['Location']


@pytest.mark.parametrize('caminho', [
    '/inventario/produtos/novo', '/inventario/produtos/1/editar',
])
def test_post_produto_exige_autenticacao(client, caminho):
    resposta = client.post(caminho, data={'nome': 'Não autenticado'})

    assert resposta.status_code == 302
    assert '/auth/login' in resposta.headers['Location']


@pytest.mark.parametrize('caminho', [
    '/inventario/produtos/novo', '/inventario/produtos/1/editar',
])
def test_rotas_produto_exigem_modulo_activo(app, client, monkeypatch, caminho):
    user_id = _criar_utilizador(app, f'modulo_inactivo_{caminho[-1]}', False)
    _autenticar(client, user_id)
    _capturar_render_produto(monkeypatch)

    get = client.get(caminho)
    post = client.post(caminho, data={'nome': 'Bloqueado'})

    assert get.status_code == 403
    assert post.status_code == 403
    assert services.listar_produtos(user_id) == []


def test_detalhe_produto_e_somente_get():
    app = create_app('testing')
    resposta = app.test_client().post('/inventario/produtos/1')

    assert resposta.status_code == 405


def test_rotas_produto_rejeitam_post_sem_token_csrf(app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'csrf_produto', True)
    produto = services.criar_produto(user_id, nome='Produto')
    _autenticar(client, user_id)
    _capturar_render_produto(monkeypatch)
    app.config['WTF_CSRF_ENABLED'] = True

    novo = client.post('/inventario/produtos/novo', data={'nome': 'Novo'})
    editar = client.post(
        f'/inventario/produtos/{produto.id}/editar', data={'nome': 'Editado'},
    )

    assert novo.status_code == 400
    assert editar.status_code == 400
    assert services.listar_produtos(user_id)[0].nome == 'Produto'


def test_edicao_erro_de_dominio_preserva_valores_submetidos(app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'edicao_dominio', True)
    produto = services.criar_produto(user_id, nome='Original')
    _autenticar(client, user_id)
    renders = _capturar_render_produto(monkeypatch)
    chamadas = []

    def rejeitar(recebido_user_id, produto_id, **campos):
        chamadas.append((recebido_user_id, produto_id, campos))
        raise services.ValidacaoInventario('Nome rejeitado pelo serviço.')

    monkeypatch.setattr(services, 'editar_produto', rejeitar)
    resposta = client.post(
        f'/inventario/produtos/{produto.id}/editar',
        data={'nome': 'Submetido'},
    )

    assert resposta.status_code == 200
    assert chamadas == [(user_id, produto.id, {'nome': 'Submetido'})]
    assert renders[-1][1]['form'].nome.data == 'Submetido'
    with client.session_transaction() as sessao:
        assert ('erro', 'Nome rejeitado pelo serviço.') in sessao['_flashes']
    with client.session_transaction() as sessao:
        assert ('erro', 'Nome rejeitado pelo serviço.') in sessao['_flashes']


@pytest.mark.parametrize(
    ('operacao', 'tipo_erro', 'mensagem_interna'),
    [
        ('criar', services.ConflitoConcorrencia, None),
        ('editar', services.ConflitoConcorrencia, None),
        ('criar', services.IntegridadeInventario, 'detalhe técnico secreto'),
        ('editar', services.IntegridadeInventario, 'detalhe técnico secreto'),
    ],
)
def test_erros_transitorios_e_integridade_nao_expoem_detalhes(
        app, client, monkeypatch, caplog, operacao, tipo_erro, mensagem_interna):
    user_id = _criar_utilizador(app, f'erro_{operacao}_{tipo_erro.__name__}', True)
    produto = services.criar_produto(user_id, nome='Original') if operacao == 'editar' else None
    _autenticar(client, user_id)
    renders = _capturar_render_produto(monkeypatch)
    chamadas = []

    def falhar(*args, **kwargs):
        chamadas.append((args, kwargs))
        detalhe = mensagem_interna or 'bloqueio transitório'
        raise tipo_erro(detalhe)

    nome_servico = 'criar_produto' if operacao == 'criar' else 'editar_produto'
    monkeypatch.setattr(services, nome_servico, falhar)
    if operacao == 'criar':
        resposta = client.post('/inventario/produtos/novo', data={'nome': 'Novo'})
    else:
        resposta = client.post(
            f'/inventario/produtos/{produto.id}/editar', data={'nome': 'Alterado'},
        )

    assert resposta.status_code == 200
    assert len(chamadas) == 1
    with client.session_transaction() as sessao:
        mensagens = [mensagem for _, mensagem in sessao.get('_flashes', [])]
    assert any('temporariamente ocupada' in mensagem for mensagem in mensagens) == (
        tipo_erro is services.ConflitoConcorrencia
    )
    if tipo_erro is services.IntegridadeInventario:
        assert any('Não foi possível guardar o produto.' in mensagem for mensagem in mensagens)
        assert mensagem_interna in caplog.text
        assert mensagem_interna not in resposta.get_data(as_text=True)
    assert renders[-1][1]['form'].nome.data in {'Novo', 'Alterado'}


def test_templates_produto_form_detalhe_e_listagem_renderizam_ligacoes(
        app, client):
    app.config['WTF_CSRF_ENABLED'] = True
    user_id = _criar_utilizador(app, 'templates_produto', True)
    categoria = services.criar_categoria(user_id, 'Calçado')
    produto = services.criar_produto(
        user_id, nome='Bota de caminhada', categoria_id=categoria.id,
        descricao='Uso exterior', custo_padrao=Decimal('12.3456'),
        preco_padrao=Decimal('24.90'),
    )
    _autenticar(client, user_id)

    novo = client.get('/inventario/produtos/novo')
    editar = client.get(f'/inventario/produtos/{produto.id}/editar')
    detalhe = client.get(f'/inventario/produtos/{produto.id}')
    listagem = client.get('/inventario/produtos')

    assert novo.status_code == editar.status_code == 200
    assert detalhe.status_code == listagem.status_code == 200
    assert b'name="csrf_token"' in novo.data
    assert b'Nome' in novo.data and b'Custo padr' in novo.data
    assert b'Bota de caminhada' in editar.data
    assert b'12.3456' in editar.data and b'24.90' in editar.data
    assert b'Bota de caminhada' in detalhe.data
    assert 'Calçado'.encode() in detalhe.data
    assert b'12,3456' in detalhe.data and b'24,90' in detalhe.data
    marcador_navegacao_activa = b'class="btn-filtro activo"'
    assert marcador_navegacao_activa in novo.data
    assert marcador_navegacao_activa in editar.data
    assert marcador_navegacao_activa in detalhe.data
    assert f'/inventario/produtos/{produto.id}'.encode() in listagem.data
    assert f'/inventario/produtos/{produto.id}/editar'.encode() in listagem.data
    assert b'/inventario/produtos/novo' in listagem.data


def test_template_produto_sem_categoria_e_arquivado_mostra_estado_claro(
        app, client):
    user_id = _criar_utilizador(app, 'template_produto_arquivado', True)
    produto = services.criar_produto(
        user_id, nome='Produto independente', descricao='Linha\nseguinte',
    )
    services.arquivar_produto(user_id, produto.id)
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos/{produto.id}')

    assert resposta.status_code == 200
    assert b'Sem categoria' in resposta.data
    assert b'Arquivado' in resposta.data
    assert b'Linha' in resposta.data and b'seguinte' in resposta.data
    assert b'Editar produto' in resposta.data
    assert b'Voltar' in resposta.data or b'Produtos' in resposta.data
    assert b'Eliminar' not in resposta.data
    assert b'>Reactivar</a>' in resposta.data


def test_template_formulario_mostra_erros_e_mensagem_flash(
        app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'template_produto_erros', True)
    _autenticar(client, user_id)

    resposta_validacao = client.post(
        '/inventario/produtos/novo', data={'nome': '', 'custo_padrao': '-2'},
    )
    assert resposta_validacao.status_code == 200
    assert b'id="produto-nome-erros"' in resposta_validacao.data
    assert 'não pode ser negativo'.encode() in resposta_validacao.data

    def rejeitar(*args, **kwargs):
        raise services.ValidacaoInventario('Nome rejeitado pelo serviço.')

    monkeypatch.setattr(services, 'criar_produto', rejeitar)
    resposta_dominio = client.post(
        '/inventario/produtos/novo', data={'nome': 'Submetido'},
    )
    assert resposta_dominio.status_code == 200
    assert 'Nome rejeitado pelo serviço.'.encode() in resposta_dominio.data


def test_templates_escapam_conteudo_de_produto(app, client):
    user_id = _criar_utilizador(app, 'template_escape_produto', True)
    produto = services.criar_produto(
        user_id, nome='<script>alert("x")</script>',
    )
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos/{produto.id}')

    assert resposta.status_code == 200
    assert b'<script>alert("x")</script>' not in resposta.data
    assert b'&lt;script&gt;' in resposta.data


def test_filtros_da_listagem_sao_preservados_ao_consultar_e_editar(
        app, client):
    user_id = _criar_utilizador(app, 'template_filtros_preservados', True)
    categoria = services.criar_categoria(user_id, 'Calçado')
    produto = services.criar_produto(
        user_id, nome='Bota', categoria_id=categoria.id,
    )
    _autenticar(client, user_id)
    filtros = f'?termo=Bota&categoria_id={categoria.id}&estado=activos'

    listagem = client.get('/inventario/produtos' + filtros)
    url_detalhe = f'/inventario/produtos/{produto.id}' + filtros
    detalhe = client.get(url_detalhe)
    url_edicao = f'/inventario/produtos/{produto.id}/editar' + filtros
    edicao = client.get(url_edicao)
    guardado = client.post(url_edicao, data={'nome': 'Bota nova'})

    assert listagem.status_code == detalhe.status_code == edicao.status_code == 200
    links_listagem = unescape(listagem.get_data(as_text=True))
    html_detalhe = unescape(detalhe.get_data(as_text=True))
    html_edicao = unescape(edicao.get_data(as_text=True))
    query = f'termo=Bota&categoria_id={categoria.id}&estado=activos'
    assert f'/inventario/produtos/{produto.id}?{query}' in links_listagem
    assert f'/inventario/produtos/{produto.id}/editar?{query}' in links_listagem
    assert f'/inventario/produtos?{query}' in html_detalhe
    assert f'/inventario/produtos/{produto.id}?{query}' in html_edicao
    assert guardado.status_code == 302
    assert parse_qs(urlparse(guardado.headers['Location']).query) == {
        'termo': ['Bota'], 'categoria_id': [str(categoria.id)],
        'estado': ['activos'],
    }
