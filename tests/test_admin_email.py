"""Testes dos emails pontuais enviados pela administração."""
import os
import sys
from types import SimpleNamespace

import pytest
import requests
from werkzeug.security import generate_password_hash

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app import create_app, db
from app.auth.models import User
from app.admin.models import AdminEmailMessage
from app.notifications.channels.email import EmailChannel
from app.notifications.email_templates import compor_email


@pytest.fixture
def app(tmp_path):
    app = create_app('testing')
    with app.app_context():
        assert 'memory' in str(db.engine.url)
        db.create_all()
        app.config.update(
            ZOHO_CLIENT_ID='id-teste', ZOHO_CLIENT_SECRET='segredo-teste',
            ZOHO_REFRESH_TOKEN='refresh-teste', ZOHO_ACCOUNT_ID='conta-teste',
            ZOHO_FROM_EMAIL='PIPE <pipe@exemplo.pt>', ZOHO_DC='eu',
            ZOHO_TOKEN_CACHE_PATH=str(tmp_path / 'zoho-token.json'),
        )
        yield app
        db.session.remove()


@pytest.fixture
def client(app):
    return app.test_client()


def _criar_utilizador(app, username, email, admin=False, activo=True):
    with app.app_context():
        user = User(username=username, email=email, is_admin=admin, activo=activo)
        user.password_hash = generate_password_hash('password-de-teste-123')
        db.session.add(user)
        db.session.commit()
        return user.id


def _iniciar_sessao(client, user_id):
    with client.session_transaction() as sess:
        sess['_user_id'] = user_id


def test_pagina_de_emails_so_apresenta_destinatarios_activos(app, client):
    admin_id = _criar_utilizador(app, 'admin-email', 'admin@example.test', admin=True)
    _criar_utilizador(app, 'destino-activo', 'activo@example.test')
    _criar_utilizador(app, 'destino-inactivo', 'inactivo@example.test', activo=False)
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/emails')

    assert resposta.status_code == 200
    assert b'activo@example.test' in resposta.data
    assert b'inactivo@example.test' not in resposta.data


def test_pagina_de_emails_exige_sessao_de_administrador(app, client):
    user_id = _criar_utilizador(app, 'utilizador-email', 'user@example.test')
    _iniciar_sessao(client, user_id)

    assert client.get('/admin/emails').status_code == 403


def test_compositor_email_admin_preserva_assunto_e_escapa_html(app):
    conteudo = 'Linha 1\n<script>alert("x")</script>'
    with app.app_context():
        assunto, texto, html = compor_email('email_admin', {
            'assunto': 'Aviso de manutenção', 'texto': conteudo,
        })

    assert assunto == 'Aviso de manutenção'
    assert conteudo in texto
    assert '&lt;script&gt;alert(&#34;x&#34;)&lt;/script&gt;' in html
    assert '<script>alert("x")</script>' not in html
    assert 'white-space:pre-line' in html
    assert 'Email enviado pela administração do PIPE.' in html
    assert 'Podes gerir as notificações' not in html


def test_envio_guarda_aceitacao_zoho_sem_afirmar_entrega(app, client, monkeypatch):
    admin_id = _criar_utilizador(app, 'admin-envia', 'admin@example.test', admin=True)
    destino_id = _criar_utilizador(app, 'destino-envia', 'destino@example.test')
    _iniciar_sessao(client, admin_id)

    def enviar(canal, utilizador, assunto, corpo, dados=None, html=None):
        assert utilizador.email == 'destino@example.test'
        assert assunto == 'Aviso de serviço'
        assert 'Mensagem de teste.' in corpo
        assert 'Mensagem de teste.' in html
        assert '<h1' in html
        canal.ultimo_estado = 'aceite'
        canal.ultimo_resultado = {
            'sucesso': True, 'message_id': 'zoho-123', 'erro': None,
        }
        return True

    monkeypatch.setattr(EmailChannel, 'enviar', enviar)
    resposta = client.post('/admin/emails/enviar', data={
        'destinatario_id': str(destino_id), 'assunto': 'Aviso de serviço',
        'corpo': 'Mensagem de teste.', 'confirmar': '1',
        'chave_idempotencia': 'envio-original-1',
    })

    assert resposta.status_code == 302
    with app.app_context():
        registo = AdminEmailMessage.query.one()
        assert registo.estado == 'aceite'
        assert registo.message_id == 'zoho-123'
        assert registo.destinatario_email == 'destino@example.test'


@pytest.mark.parametrize(
    ('estado', 'sucesso'), [('falhou', False), ('incerto', False)],
)
def test_envio_regista_falha_definitiva_e_resultado_incerto(
        app, client, monkeypatch, estado, sucesso):
    admin_id = _criar_utilizador(app, f'admin-{estado}', f'admin-{estado}@example.test', admin=True)
    destino_id = _criar_utilizador(app, f'destino-{estado}', f'{estado}@example.test')
    _iniciar_sessao(client, admin_id)

    def enviar(canal, utilizador, assunto, corpo, dados=None, html=None):
        canal.ultimo_estado = estado
        canal.ultimo_resultado = {
            'sucesso': False, 'message_id': None,
            'erro': 'envio: HTTP 403; código Zoho 5501' if estado == 'falhou' else 'envio: Timeout',
        }
        return sucesso

    monkeypatch.setattr(EmailChannel, 'enviar', enviar)
    resposta = client.post('/admin/emails/enviar', data={
        'destinatario_id': str(destino_id), 'assunto': 'Aviso',
        'corpo': 'Texto', 'confirmar': '1',
        'chave_idempotencia': f'envio-{estado}',
    })

    assert resposta.status_code == 302
    with app.app_context():
        assert AdminEmailMessage.query.one().estado == estado


def test_reenvio_cria_nova_tentativa_sem_duplicar_post_repetido(app, client, monkeypatch):
    admin_id = _criar_utilizador(app, 'admin-reenvio', 'admin-reenvio@example.test', admin=True)
    destino_id = _criar_utilizador(app, 'destino-reenvio', 'reenvio@example.test')
    _iniciar_sessao(client, admin_id)
    with app.app_context():
        original = AdminEmailMessage(
            destinatario_id=destino_id,
            destinatario_username='destino-reenvio',
            destinatario_email='reenvio@example.test',
            assunto='Aviso', corpo='Texto original', estado='falhou',
            criado_por_id=admin_id, chave_idempotencia='falhou-original',
        )
        db.session.add(original)
        db.session.commit()
        original_id = original.id

    chamadas = []

    def enviar(canal, utilizador, assunto, corpo, dados=None, html=None):
        chamadas.append((utilizador.email, assunto, corpo, html))
        canal.ultimo_estado = 'aceite'
        canal.ultimo_resultado = {'sucesso': True, 'message_id': 'zoho-retry', 'erro': None}
        return True

    monkeypatch.setattr(EmailChannel, 'enviar', enviar)
    primeiro = client.post(f'/admin/emails/{original_id}/reenviar', data={
        'confirmar': '1', 'chave_idempotencia': 'reenvio-1',
    })
    repetido = client.post(f'/admin/emails/{original_id}/reenviar', data={
        'confirmar': '1', 'chave_idempotencia': 'reenvio-1',
    })

    assert primeiro.status_code == 302
    assert repetido.status_code == 302
    assert len(chamadas) == 1
    assert chamadas[0][:2] == ('reenvio@example.test', 'Aviso')
    assert 'Texto original' in chamadas[0][2]
    assert 'Texto original' in chamadas[0][3]
    with app.app_context():
        assert AdminEmailMessage.query.count() == 2
        tentativa = AdminEmailMessage.query.filter_by(chave_idempotencia='reenvio-1').one()
        assert tentativa.reenvio_de_id == original_id
        assert tentativa.estado == 'aceite'


def test_reenvio_de_resultado_incerto_exige_confirmacao(app, client, monkeypatch):
    admin_id = _criar_utilizador(app, 'admin-incerto', 'admin-incerto@example.test', admin=True)
    destino_id = _criar_utilizador(app, 'destino-incerto', 'incerto@example.test')
    _iniciar_sessao(client, admin_id)
    with app.app_context():
        registo = AdminEmailMessage(
            destinatario_id=destino_id,
            destinatario_username='destino-incerto',
            destinatario_email='incerto@example.test', assunto='Aviso',
            corpo='Texto', estado='incerto', criado_por_id=admin_id,
            chave_idempotencia='incerto-original',
        )
        db.session.add(registo)
        db.session.commit()
        registo_id = registo.id

    confirmacao = client.get(f'/admin/emails/{registo_id}/reenviar')
    assert b'pode receber uma mensagem duplicada' in confirmacao.data
    resposta = client.post(f'/admin/emails/{registo_id}/reenviar', data={
        'chave_idempotencia': 'reenvio-incerto',
    })

    assert resposta.status_code == 302
    assert b'Nenhum email foi enviado' in client.get('/admin/emails').data
    with app.app_context():
        assert AdminEmailMessage.query.count() == 1


def test_limite_persistente_bloqueia_sexto_envio_na_hora(app, client, monkeypatch):
    admin_id = _criar_utilizador(app, 'admin-limite', 'admin-limite@example.test', admin=True)
    destino_id = _criar_utilizador(app, 'destino-limite', 'limite@example.test')
    _iniciar_sessao(client, admin_id)
    with app.app_context():
        for numero in range(5):
            db.session.add(AdminEmailMessage(
                destinatario_id=destino_id,
                destinatario_username='destino-limite',
                destinatario_email='limite@example.test', assunto='Aviso',
                corpo='Texto', estado='falhou', criado_por_id=admin_id,
                chave_idempotencia=f'limite-{numero}',
            ))
        db.session.commit()

    envio_real = []
    monkeypatch.setattr(EmailChannel, 'enviar', lambda *args, **kwargs: envio_real.append(True))
    resposta = client.post('/admin/emails/enviar', data={
        'destinatario_id': str(destino_id), 'assunto': 'Novo aviso',
        'corpo': 'Novo texto', 'confirmar': '1',
        'chave_idempotencia': 'limite-sexto',
    })

    assert resposta.status_code == 302
    assert not envio_real
    with app.app_context():
        assert AdminEmailMessage.query.count() == 5


@pytest.mark.parametrize(
    ('http', 'codigo_api', 'esperado'), [
        (429, 429, 'falhou'),
        (403, 5501, 'falhou'),
        (503, 503, 'incerto'),
        (200, 500, 'incerto'),
        (200, None, 'incerto'),
    ],
)
def test_canal_classifica_recusas_e_respostas_incertas(http, codigo_api, esperado):
    resposta = SimpleNamespace(status_code=http)
    dados = {'status': {'code': codigo_api}} if codigo_api is not None else {}

    assert EmailChannel._classificar_resposta(resposta, dados) == esperado


def test_excepcao_de_rede_apos_pedido_fica_incerta(app, monkeypatch, tmp_path):
    with app.app_context():
        canal = EmailChannel(
            client_id='id', client_secret='segredo', refresh_token='refresh',
            account_id='conta', remetente='pipe@example.test',
            cache_path=str(tmp_path / 'token.json'),
        )
        monkeypatch.setattr(canal, '_obter_access_token', lambda **kwargs: 'token')
        monkeypatch.setattr(
            canal, '_enviar_pedido',
            lambda *args: (_ for _ in ()).throw(requests.Timeout()),
        )

        assert not canal.enviar(SimpleNamespace(email='destino@example.test'), 'Assunto', 'Texto')
        assert canal.ultimo_estado == 'incerto'
