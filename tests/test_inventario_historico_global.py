# -*- coding: utf-8 -*-
"""Testes do histórico global de movimentos (Fase 4.1 — Inventário)."""
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from app import create_app, db
from app.auth.models import User
from app.inventario import services
from app.inventario.models import (
    InventarioMovimento,
    InventarioProduto,
    InventarioVariante,
)
from app.modulos.models import UserModulo


@pytest.fixture
def app():
    app = create_app('testing')
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def _criar_utilizador(app, nome, inventario=True):
    with app.app_context():
        utilizador = User(
            username=nome,
            email=f'{nome}@example.test',
            password_hash='hash-de-teste',
        )
        db.session.add(utilizador)
        db.session.flush()
        if inventario:
            db.session.add(UserModulo(
                user_id=utilizador.id, modulo_slug='inventario', ativo=True,
            ))
        db.session.commit()
        return utilizador.id


def _autenticar(client, user_id):
    with client.session_transaction() as sessao:
        sessao['_user_id'] = str(user_id)
        sessao['_fresh'] = True


def _setup_produto_variante(app, uid, *, nome_produto, sku, tamanho=None, cor=None):
    with app.app_context():
        produto = services.criar_produto(uid, nome=nome_produto)
        variante = services.criar_variante(
            uid, produto.id, sku=sku, tamanho=tamanho, cor=cor)
        return produto.id, variante.id


def _registar_movimento(app, uid, variante_id, *, tipo, motivo,
                        data_movimento, quantidade=Decimal('1.000'),
                        sentido=None, nota=None):
    with app.app_context():
        if tipo == 'entrada':
            services.registar_entrada(
                uid, variante_id, quantidade, motivo=motivo,
                nota=nota, data_movimento=data_movimento)
        elif tipo == 'saida':
            services.registar_saida(
                uid, variante_id, quantidade, motivo=motivo,
                nota=nota, data_movimento=data_movimento)
        elif tipo == 'ajuste':
            services.registar_ajuste(
                uid, variante_id, quantidade, sentido=sentido, motivo=motivo,
                nota=nota, data_movimento=data_movimento)


def _total_com_filtros(app, uid, **filtros):
    """Chama o serviço directamente para obter a contagem total."""
    with app.app_context():
        return services.listar_movimentos_global(uid, **filtros)['total']


def _modelos_mais_recente(app, uid):
    """Devolve (mov, var, prod) do movimento mais recente do utilizador."""
    with app.app_context():
        mov = db.session.query(InventarioMovimento).filter_by(
            user_id=uid).order_by(InventarioMovimento.id.desc()).first()
        var = db.session.get(InventarioVariante, mov.variante_id)
        prod = db.session.get(InventarioProduto, var.produto_id)
        return mov, var, prod


def _html(resposta):
    return resposta.data.decode('utf-8')


# ── 1. Acesso autenticado ──────────────────────────────────────────────

def test_acesso_autenticado(app, client):
    uid = _criar_utilizador(app, 'user_hist_aut', True)
    _autenticar(client, uid)
    resposta = client.get('/inventario/historico')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'Histórico' in html
    assert 'Todos os movimentos de stock' in html


# ── 2. Acesso anónimo ──────────────────────────────────────────────────

def test_acesso_anonimo_redirecciona_login(client):
    resposta = client.get('/inventario/historico')
    assert resposta.status_code == 302
    assert '/auth/login' in resposta.headers['Location']


# ── 3. Sem módulo inventário ───────────────────────────────────────────

def test_acesso_sem_modulo_403(app, client):
    uid = _criar_utilizador(app, 'user_hist_sem_mod', False)
    _autenticar(client, uid)
    resposta = client.get('/inventario/historico')
    assert resposta.status_code == 403


# ── 4. Lista vazia ─────────────────────────────────────────────────────

def test_lista_vazia_estrutura_correta(app, client):
    uid = _criar_utilizador(app, 'user_hist_vazio', True)
    _autenticar(client, uid)
    resposta = client.get('/inventario/historico')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'Sem movimentos' in html
    assert 'movimento(s)' in html


# ── 5. Pesquisa por termo ──────────────────────────────────────────────

def test_pesquisa_termo_filtra_corretamente(app, client):
    uid = _criar_utilizador(app, 'user_hist_pesquisa', True)
    _autenticar(client, uid)

    _, var1 = _setup_produto_variante(
        app, uid, nome_produto='Camisa Azul', sku='CAM-M-AZ', tamanho='M', cor='Azul')
    _, var2 = _setup_produto_variante(
        app, uid, nome_produto='Calção Verde', sku='CAL-VER', tamanho='L', cor='Verde')

    agora = datetime.utcnow()
    _registar_movimento(app, uid, var1, tipo='entrada', motivo='compra',
                        data_movimento=agora, nota='n1')
    _registar_movimento(app, uid, var2, tipo='entrada', motivo='compra',
                        data_movimento=agora, nota='n2')

    # Por nome do produto (case-insensitive)
    resposta = client.get('/inventario/historico?q=camisa')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'Camisa Azul' in html
    assert _total_com_filtros(app, uid, termo='camisa') == 1

    # Por SKU
    resposta = client.get('/inventario/historico?q=CAL-VER')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'Calção Verde' in html
    assert _total_com_filtros(app, uid, termo='cal-ver') == 1

    # Por cor (case-insensitive)
    resposta = client.get('/inventario/historico?q=azul')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'Camisa Azul' in html
    assert _total_com_filtros(app, uid, termo='azul') == 1


# ── 6. Filtro por produto ──────────────────────────────────────────────

def test_filtro_produto_id(app, client):
    uid = _criar_utilizador(app, 'user_hist_prod', True)
    _autenticar(client, uid)

    prod1, var1 = _setup_produto_variante(
        app, uid, nome_produto='Produto A', sku='SKU-A')
    prod2, var2 = _setup_produto_variante(
        app, uid, nome_produto='Produto B', sku='SKU-B')

    agora = datetime.utcnow()
    _registar_movimento(app, uid, var1, tipo='entrada', motivo='compra',
                        data_movimento=agora)
    _registar_movimento(app, uid, var2, tipo='entrada', motivo='compra',
                        data_movimento=agora)

    resposta = client.get(f'/inventario/historico?produto_id={prod1}')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'Produto A' in html
    assert _total_com_filtros(app, uid, produto_id=prod1) == 1
    assert _total_com_filtros(app, uid, produto_id=prod2) == 1


# ── 7. Filtro por variante ─────────────────────────────────────────────

def test_filtro_variante_id(app, client):
    uid = _criar_utilizador(app, 'user_hist_var', True)
    _autenticar(client, uid)

    _, var1 = _setup_produto_variante(
        app, uid, nome_produto='P1', sku='VAR-1')
    _, var2 = _setup_produto_variante(
        app, uid, nome_produto='P2', sku='VAR-2')

    agora = datetime.utcnow()
    _registar_movimento(app, uid, var1, tipo='entrada', motivo='compra',
                        data_movimento=agora)
    _registar_movimento(app, uid, var2, tipo='entrada', motivo='compra',
                        data_movimento=agora)

    resposta = client.get(f'/inventario/historico?variante_id={var2}')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'P2' in html
    assert _total_com_filtros(app, uid, variante_id=var2) == 1


# ── 8. Filtro por tipo ─────────────────────────────────────────────────

def test_filtro_tipo(app, client):
    uid = _criar_utilizador(app, 'user_hist_tipo', True)
    _autenticar(client, uid)

    _, var = _setup_produto_variante(app, uid, nome_produto='X', sku='SKU-X')
    agora = datetime.utcnow()
    _registar_movimento(app, uid, var, tipo='entrada', motivo='compra',
                        data_movimento=agora)
    _registar_movimento(app, uid, var, tipo='saida', motivo='venda',
                        data_movimento=agora + timedelta(minutes=1))
    _registar_movimento(app, uid, var, tipo='ajuste', motivo='contagem',
                        sentido='aumentar', data_movimento=agora + timedelta(minutes=2))

    resposta = client.get('/inventario/historico?tipo=entrada')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'Entrada de stock' in html
    assert _total_com_filtros(app, uid, tipo='entrada') == 1

    resposta = client.get('/inventario/historico?tipo=saida')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'Saída de stock' in html
    assert _total_com_filtros(app, uid, tipo='saida') == 1

    resposta = client.get('/inventario/historico?tipo=ajuste')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'Ajuste de contagem' in html
    assert _total_com_filtros(app, uid, tipo='ajuste') == 1


# ── 9. Filtro por motivo ───────────────────────────────────────────────

def test_filtro_motivo(app, client):
    uid = _criar_utilizador(app, 'user_hist_motivo', True)
    _autenticar(client, uid)

    _, var = _setup_produto_variante(app, uid, nome_produto='Y', sku='SKU-Y')
    agora = datetime.utcnow()
    _registar_movimento(app, uid, var, tipo='entrada', motivo='compra',
                        data_movimento=agora)
    _registar_movimento(app, uid, var, tipo='saida', motivo='venda',
                        data_movimento=agora + timedelta(minutes=1))
    # Ajuste de perda precisa de stock prévio: entrada antes de diminuir
    _registar_movimento(app, uid, var, tipo='entrada', motivo='compra',
                        data_movimento=agora + timedelta(minutes=2))
    _registar_movimento(app, uid, var, tipo='ajuste', motivo='perda',
                        sentido='diminuir', data_movimento=agora + timedelta(minutes=3))

    resposta = client.get('/inventario/historico?motivo=compra')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'Compra' in html
    assert _total_com_filtros(app, uid, motivo='compra') == 2

    resposta = client.get('/inventario/historico?motivo=perda')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'Perda' in html
    assert _total_com_filtros(app, uid, motivo='perda') == 1

    resposta = client.get('/inventario/historico?motivo=contagem')
    assert resposta.status_code == 200
    assert _total_com_filtros(app, uid, motivo='contagem') == 0


# ── 10. Filtro por datas ───────────────────────────────────────────────

def test_filtro_datas(app, client):
    uid = _criar_utilizador(app, 'user_hist_datas', True)
    _autenticar(client, uid)

    _, var = _setup_produto_variante(app, uid, nome_produto='Z', sku='SKU-Z')
    inicio = datetime(2026, 1, 10, 10, 0, 0)
    meio = datetime(2026, 1, 10, 12, 0, 0)
    fim = datetime(2026, 1, 10, 14, 0, 0)
    _registar_movimento(app, uid, var, tipo='entrada', motivo='compra',
                        data_movimento=inicio)
    _registar_movimento(app, uid, var, tipo='entrada', motivo='compra',
                        data_movimento=meio)
    _registar_movimento(app, uid, var, tipo='entrada', motivo='compra',
                        data_movimento=fim)

    # data_de inclusivo (>=) e data_ate exclusivo (< +1min): todos os 3 entram
    # em [10:00, 14:01)
    total = _total_com_filtros(
        app, uid,
        data_de='2026-01-10T10:00', data_ate='2026-01-10T14:00')
    assert total == 3

    # data_de a partir das 10:01 exclui o movimento das 10:00
    total = _total_com_filtros(
        app, uid,
        data_de='2026-01-10T10:01', data_ate='2026-01-10T14:00')
    assert total == 2

    # data_ate=12:00 → < 12:01 → inclui 10:00 e 12:00, exclui 14:00
    total = _total_com_filtros(
        app, uid, data_ate='2026-01-10T12:00')
    assert total == 2


# ── 11. Paginação ──────────────────────────────────────────────────────

def test_paginacao(app, client):
    uid = _criar_utilizador(app, 'user_hist_pag', True)
    _autenticar(client, uid)

    _, var = _setup_produto_variante(app, uid, nome_produto='PAG', sku='PAG-SKU')
    base = datetime(2026, 2, 1, 10, 0, 0)
    for i in range(30):
        _registar_movimento(
            app, uid, var, tipo='entrada', motivo='compra',
            data_movimento=base + timedelta(seconds=i))

    resposta = client.get('/inventario/historico?por_pagina=10')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'Página 1 de 3' in html
    assert 'Seguinte' in html
    assert 'Anterior' not in html

    resposta = client.get('/inventario/historico?por_pagina=10&pagina=2')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'Página 2 de 3' in html
    assert 'Anterior' in html
    assert 'Seguinte' in html

    # Página fora do intervalo → sem itens na tabela (paginação não renderizada)
    resposta = client.get('/inventario/historico?por_pagina=10&pagina=999')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert _total_com_filtros(app, uid) == 30


# ── 12. Ordenação descendente ──────────────────────────────────────────

def test_ordenacao_descendente(app, client):
    uid = _criar_utilizador(app, 'user_hist_ord', True)
    _autenticar(client, uid)

    _, var = _setup_produto_variante(app, uid, nome_produto='ORD', sku='ORD-SKU')
    d1 = datetime(2026, 3, 1, 10, 0, 0)
    d2 = datetime(2026, 3, 1, 11, 0, 0)
    d3 = datetime(2026, 3, 1, 11, 0, 1)  # mesma hora que d2, id maior
    _registar_movimento(app, uid, var, tipo='entrada', motivo='compra',
                        data_movimento=d1, nota='mais_antigo')
    _registar_movimento(app, uid, var, tipo='entrada', motivo='compra',
                        data_movimento=d2, nota='mesma_hora')
    _registar_movimento(app, uid, var, tipo='entrada', motivo='compra',
                        data_movimento=d3, nota='mais_recente')

    resposta = client.get('/inventario/historico')
    html = _html(resposta)
    pos_recente = html.find('mais_recente')
    pos_hora = html.find('mesma_hora')
    pos_antigo = html.find('mais_antigo')
    assert 0 <= pos_recente < pos_hora < pos_antigo


# ── 13. Isolamento entre utilizadores ──────────────────────────────────

def test_isolamento_utilizador(app, client):
    uid_a = _criar_utilizador(app, 'isol_a', True)
    uid_b = _criar_utilizador(app, 'isol_b', True)

    _, var_a = _setup_produto_variante(
        app, uid_a, nome_produto='Apenas A', sku='SKU-A')
    _, var_b = _setup_produto_variante(
        app, uid_b, nome_produto='Apenas B', sku='SKU-B')

    agora = datetime.utcnow()
    _registar_movimento(app, uid_a, var_a, tipo='entrada', motivo='compra',
                        data_movimento=agora)
    _registar_movimento(app, uid_b, var_b, tipo='entrada', motivo='compra',
                        data_movimento=agora)

    _autenticar(client, uid_a)
    resposta = client.get('/inventario/historico')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'Apenas A' in html
    assert _total_com_filtros(app, uid_a) == 1
    assert _total_com_filtros(app, uid_b) == 1


# ── 14. Parâmetros inválidos ───────────────────────────────────────────

def test_parametros_invalidos(app, client):
    uid = _criar_utilizador(app, 'user_hist_inval', True)
    _autenticar(client, uid)

    # Via serviço: página 0 inválida
    with pytest.raises(services.ValidacaoInventario) as excinfo:
        services.listar_movimentos_global(uid, pagina=0)
    assert 'superior a zero' in str(excinfo.value)

    # Via serviço: tipo inválido
    with pytest.raises(services.ValidacaoInventario) as excinfo:
        services.listar_movimentos_global(uid, tipo='inexistente')
    assert 'Tipo de movimento inválido' in str(excinfo.value)

    # Via serviço: datas invertidas
    with pytest.raises(services.ValidacaoInventario) as excinfo:
        services.listar_movimentos_global(
            uid, data_de='2026-01-10T12:00', data_ate='2026-01-10T10:00')
    assert 'data de início não pode ser posterior' in str(excinfo.value)

    # Via rota: não gera erro 500
    resposta = client.get('/inventario/historico?pagina=0')
    assert resposta.status_code == 200


# ── 15. Navegação destaca Histórico ────────────────────────────────────

def test_navegacao_destaque_historico(app, client):
    uid = _criar_utilizador(app, 'user_hist_nav', True)
    _autenticar(client, uid)
    resposta = client.get('/inventario/historico')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'class="btn-filtro activo"' in html
    assert '/inventario/historico' in html
    assert 'aria-current="page"' in html


# ── 16. Construção do DTO a partir dos 3 modelos ───────────────────────

def test_dto_construcao_correta_tres_modelos(app, client):
    uid = _criar_utilizador(app, 'user_hist_dto', True)
    _, var = _setup_produto_variante(
        app, uid, nome_produto='DTO Prod', sku='DTO-SKU', tamanho='M', cor='R')
    data = datetime(2026, 4, 1, 9, 30, 0)
    _registar_movimento(app, uid, var, tipo='ajuste', motivo='contagem',
                        sentido='aumentar', data_movimento=data,
                        nota='nota dto')

    mov, var_mod, prod_mod = _modelos_mais_recente(app, uid)
    dto = services._to_historico_global_dto((mov, var_mod, prod_mod))

    assert dto.id == mov.id
    assert dto.data_movimento == data
    assert dto.tipo == 'ajuste'
    assert dto.sentido == 'aumentar'
    assert dto.quantidade == Decimal('1.000')
    assert dto.motivo == 'contagem'
    assert dto.nota == 'nota dto'
    assert dto.produto_id == prod_mod.id
    assert dto.produto_nome == 'DTO Prod'
    assert dto.variante_id == var_mod.id
    assert dto.variante_sku == 'DTO-SKU'
    assert dto.variante_tamanho == 'M'
    assert dto.variante_cor == 'R'
    assert dto.unidade == 'un'


# ── 17. Contagem total respeita filtros ────────────────────────────────

def test_contagem_total_com_filtros(app, client):
    uid = _criar_utilizador(app, 'user_hist_cont', True)
    _autenticar(client, uid)

    prod1, var1 = _setup_produto_variante(app, uid, nome_produto='Cont A', sku='C-A')
    prod2, var2 = _setup_produto_variante(app, uid, nome_produto='Cont B', sku='C-B')
    agora = datetime.utcnow()
    # Produto A: 2 entradas (precisa de stock para saídas, mas só usamos entradas)
    _registar_movimento(app, uid, var1, tipo='entrada', motivo='compra',
                        data_movimento=agora)
    _registar_movimento(app, uid, var1, tipo='entrada', motivo='compra',
                        data_movimento=agora + timedelta(seconds=1))
    # Produto B: 1 entrada + 1 saída (entrada primeiro para permitir saída)
    _registar_movimento(app, uid, var2, tipo='entrada', motivo='compra',
                        data_movimento=agora + timedelta(seconds=2))
    _registar_movimento(app, uid, var2, tipo='saida', motivo='venda',
                        data_movimento=agora + timedelta(seconds=3))

    resposta = client.get('/inventario/historico')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert '4 movimento(s)' in html

    resposta = client.get(f'/inventario/historico?produto_id={prod1}')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert '2 movimento(s)' in html

    resposta = client.get(f'/inventario/historico?produto_id={prod2}')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert '2 movimento(s)' in html


# ── 18. Filtro por variante de outro utilizador → 0 resultados ─────────

def test_isolamento_filtro_variante_outro_utilizador(app, client):
    uid_a = _criar_utilizador(app, 'iso_filtro_a', True)
    uid_b = _criar_utilizador(app, 'iso_filtro_b', True)

    _, var_a = _setup_produto_variante(app, uid_a, nome_produto='A', sku='VAR-A')
    _, var_b = _setup_produto_variante(app, uid_b, nome_produto='B', sku='VAR-B')
    agora = datetime.utcnow()
    _registar_movimento(app, uid_b, var_b, tipo='entrada', motivo='compra',
                        data_movimento=agora)

    _autenticar(client, uid_a)
    resposta = client.get(f'/inventario/historico?variante_id={var_b}')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'Sem resultados' in html or '0 movimento(s)' in html


# ── 19. Preservação de filtros na paginação ────────────────────────────

def test_preservacao_todos_filtros_paginacao(app, client):
    uid = _criar_utilizador(app, 'user_hist_pres', True)
    _autenticar(client, uid)

    _, var = _setup_produto_variante(app, uid, nome_produto='Pres', sku='PRES')
    base = datetime(2026, 5, 1, 10, 0, 0)
    for i in range(30):
        _registar_movimento(
            app, uid, var, tipo='entrada', motivo='compra',
            data_movimento=base + timedelta(seconds=i))

    resposta = client.get(
        '/inventario/historico?q=pres&tipo=entrada&motivo=compra'
        '&por_pagina=10&pagina=2')
    assert resposta.status_code == 200
    html = _html(resposta)
    assert 'q=pres' in html
    assert 'tipo=entrada' in html
    assert 'motivo=compra' in html
    assert 'por_pagina=10' in html
    assert 'pagina=' in html


# ── 20. Limite superior exclusivo de data_ate ──────────────────────────

def test_data_ate_limite_superior_exclusivo(app, client):
    uid = _criar_utilizador(app, 'user_hist_limite', True)
    _autenticar(client, uid)

    _, var = _setup_produto_variante(app, uid, nome_produto='Limite', sku='LIM')
    # Movimento às 18:30:45 (dentro do minuto 18:30)
    movimento_segundos = datetime(2026, 6, 1, 18, 30, 45)
    # Movimento exactamente às 18:31:00 (fora do minuto 18:30)
    movimento_proximo_minuto = datetime(2026, 6, 1, 18, 31, 0)
    _registar_movimento(app, uid, var, tipo='entrada', motivo='compra',
                        data_movimento=movimento_segundos)
    _registar_movimento(app, uid, var, tipo='entrada', motivo='compra',
                        data_movimento=movimento_proximo_minuto)

    # data_ate=18:30 → serviço acrescenta 1 min → filtra data_movimento < 18:31
    # → inclui 18:30:45, exclui 18:31:00 → total 1
    total = _total_com_filtros(app, uid, data_ate='2026-06-01T18:30')
    assert total == 1

    # Sem data_ate → inclui ambos
    total_sem_limite = _total_com_filtros(app, uid)
    assert total_sem_limite == 2


def test_movimentos_de_produto_arquivado_continuam_visiveis_com_badge(app, client):
    uid = _criar_utilizador(app, 'hist_arquivado')
    produto_id, variante_id = _setup_produto_variante(
        app, uid, nome_produto='Produto arquivado', sku='ARQ-1')
    with app.app_context():
        services.registar_entrada(uid, variante_id, Decimal('1'), motivo='compra')
        services.arquivar_produto(uid, produto_id)
    _autenticar(client, uid)

    resposta = client.get('/inventario/historico')

    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'Produto arquivado' in html
    assert 'inventario-estado-produto arquivado' in html
    assert '>Arquivado</span>' in html


def test_filtros_do_historico_nao_oferecem_produto_arquivado(app, client):
    uid = _criar_utilizador(app, 'hist_filtros_arquivado')
    produto_id, _ = _setup_produto_variante(
        app, uid, nome_produto='Produto filtro', sku='FIL-1')
    with app.app_context():
        services.arquivar_produto(uid, produto_id)
    _autenticar(client, uid)

    html = client.get('/inventario/historico').get_data(as_text=True)

    assert 'Produto filtro' not in html
    assert 'FIL-1' not in html
