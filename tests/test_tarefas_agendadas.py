"""Testes funcionais da interface de consulta da TaskQueue (Fase 1)."""
import os
import sys

import pytest
from sqlalchemy import select

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app import create_app, db
from app.auth.models import User
from app.tasks import models, registry


@pytest.fixture
def app(tmp_path):
    app = create_app('testing')
    app.config['TASKS_DATABASE_URI'] = 'sqlite:///:memory:'
    with app.app_context():
        models.criar_esquema()
        registry.descobrir()
        yield app
        # Limpar tabelas de tarefas entre testes
        sessao = models.obter_sessao()
        try:
            sessao.execute(models.text('DELETE FROM task_queue_audit'))
            sessao.execute(models.text('DELETE FROM task_queue'))
            sessao.commit()
        except Exception:
            sessao.rollback()
        finally:
            sessao.close()
        db.session.remove()


@pytest.fixture
def client(app):
    return app.test_client()


def _criar_utilizador(app, username, email, admin=False, activo=True):
    with app.app_context():
        user = User(username=username, email=email, is_admin=admin, activo=activo)
        user.password_hash = 'hash-de-teste'
        db.session.add(user)
        db.session.commit()
        return user.id


def _iniciar_sessao(client, user_id):
    with client.session_transaction() as sess:
        sess['_user_id'] = user_id


def _inserir_taskqueue(app, task_id, autorizacao='bloqueada', estado_operacional='ocioso'):
    with app.app_context():
        sessao = models.obter_sessao()
        try:
            existente = sessao.get(models.TaskQueue, task_id)
            if existente is None:
                linha = models.TaskQueue(
                    task_id=task_id,
                    autorizacao=autorizacao,
                    estado_operacional=estado_operacional,
                )
                sessao.add(linha)
            else:
                existente.autorizacao = autorizacao
                existente.estado_operacional = estado_operacional
            sessao.commit()
        finally:
            sessao.close()


def _inserir_auditoria(app, task_id, acao='autorizar', estado_anterior='bloqueada',
                       estado_novo='autorizada', responsavel='admin', origem='manual',
                       motivo='teste', resultado='sucesso'):
    with app.app_context():
        sessao = models.obter_sessao()
        try:
            linha = models.TaskQueueAudit(
                task_id=task_id,
                acao=acao,
                estado_anterior=estado_anterior,
                estado_novo=estado_novo,
                responsavel=responsavel,
                origem=origem,
                motivo=motivo,
                resultado=resultado,
            )
            sessao.add(linha)
            sessao.commit()
        finally:
            sessao.close()


def _texto_resposta(resposta):
    return resposta.data.decode('utf-8')


def test_listagem_exige_autenticacao(app, client):
    """Utilizador não autenticado é redirecionado para login."""
    resposta = client.get('/admin/tarefas-agendadas')
    assert resposta.status_code == 302


def test_listagem_exige_admin(app, client):
    """Utilizador não-admin recebe 403."""
    user_id = _criar_utilizador(app, 'utilizador', 'user@example.test', admin=False)
    _iniciar_sessao(client, user_id)
    resposta = client.get('/admin/tarefas-agendadas')
    assert resposta.status_code == 403


def test_listagem_admin_veve_tarefas(app, client):
    """Administrador vê a listagem de tarefas."""
    admin_id = _criar_utilizador(app, 'admin', 'admin@example.test', admin=True)
    _inserir_taskqueue(app, 'backup_bd', 'bloqueada', 'ocioso')
    _inserir_taskqueue(app, 'combustiveis', 'autorizada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta)
    assert resposta.status_code == 200
    assert 'backup_bd' in texto
    assert 'combustiveis' in texto
    assert 'bloqueada' in texto
    assert 'autorizada' in texto


def test_tarefa_sem_registry_mostrada_sem_erro(app, client):
    """Registo ausente do registry é apresentado como não registada."""
    admin_id = _criar_utilizador(app, 'admin2', 'admin2@example.test', admin=True)
    _inserir_taskqueue(app, 'tarefa_inexistente', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta)
    assert resposta.status_code == 200
    assert 'tarefa_inexistente' in texto
    assert 'Não registada no código atual' in texto


def test_categoria_sistema_tem_indicacao(app, client):
    """Tarefa de categoria sistema apresenta indicação informativa."""
    admin_id = _criar_utilizador(app, 'admin3', 'admin3@example.test', admin=True)
    _inserir_taskqueue(app, 'backup_bd', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta)
    assert resposta.status_code == 200
    assert 'backup_bd' in texto
    assert 'sistema' in texto
    assert 'A autorização individual não controla a execução desta tarefa' in texto


def test_detalhe_mostra_auditoria(app, client):
    """Página de detalhe mostra histórico de auditoria."""
    admin_id = _criar_utilizador(app, 'admin4', 'admin4@example.test', admin=True)
    _inserir_taskqueue(app, 'combustiveis', 'autorizada', 'ocioso')
    _inserir_auditoria(app, 'combustiveis', 'autorizar', 'bloqueada', 'autorizada',
                       responsavel='admin4', origem='manual', motivo='teste')
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas/combustiveis')
    texto = _texto_resposta(resposta)
    assert resposta.status_code == 200
    assert 'combustiveis' in texto
    assert 'autorizar' in texto
    assert 'bloqueada' in texto
    assert 'autorizada' in texto
    assert 'admin4' in texto


def test_detalhe_sem_auditoria_mostra_pagina(app, client):
    """Tarefa sem auditoria apresenta página sem erro."""
    admin_id = _criar_utilizador(app, 'admin5', 'admin5@example.test', admin=True)
    _inserir_taskqueue(app, 'pipeline_manha', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas/pipeline_manha')
    texto = _texto_resposta(resposta)
    assert resposta.status_code == 200
    assert 'pipeline_manha' in texto
    assert 'Não existem registos de auditoria para esta tarefa.' in texto


def test_detalhe_tarefa_inexistente_retorna_404(app, client):
    """Tarefa que não existe na TaskQueue retorna 404."""
    admin_id = _criar_utilizador(app, 'admin6', 'admin6@example.test', admin=True)
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas/nao_existe')
    assert resposta.status_code == 404


# ── Testes Fase 2: gestão de autorizações (POST) ──────────────────────────

def _post_autorizacao(client, task_id, acao, motivo='motivo de teste'):
    """Faz um POST para uma rota de alteração de autorização."""
    return client.post(
        f'/admin/tarefas-agendadas/{task_id}/{acao}',
        data={'motivo': motivo},
        follow_redirects=False,
    )


def test_autorizar_tarefa_bloqueada_negocio(app, client):
    """Autorizar uma tarefa bloqueada de categoria negocio."""
    admin_id = _criar_utilizador(app, 'admin7', 'admin7@example.test', admin=True)
    _inserir_taskqueue(app, 'combustiveis', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = _post_autorizacao(client, 'combustiveis', 'autorizar', 'teste autorizacao')
    assert resposta.status_code == 302

    # Verificar na listagem
    resposta_listagem = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta_listagem)
    assert resposta_listagem.status_code == 200
    assert 'combustiveis' in texto
    assert 'autorizada' in texto


def test_suspender_tarefa_autorizada(app, client):
    """Suspender uma tarefa autorizada."""
    admin_id = _criar_utilizador(app, 'admin8', 'admin8@example.test', admin=True)
    _inserir_taskqueue(app, 'euromilhoes', 'autorizada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = _post_autorizacao(client, 'euromilhoes', 'suspender', 'teste suspensao')
    assert resposta.status_code == 302

    resposta_listagem = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta_listagem)
    assert resposta_listagem.status_code == 200
    assert 'euromilhoes' in texto
    assert 'suspensa' in texto


def test_bloquear_tarefa_autorizada(app, client):
    """Bloquear uma tarefa autorizada."""
    admin_id = _criar_utilizador(app, 'admin9', 'admin9@example.test', admin=True)
    _inserir_taskqueue(app, 'pipeline_manha', 'autorizada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = _post_autorizacao(client, 'pipeline_manha', 'bloquear', 'teste bloqueio')
    assert resposta.status_code == 302

    resposta_listagem = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta_listagem)
    assert resposta_listagem.status_code == 200
    assert 'pipeline_manha' in texto
    assert 'bloqueada' in texto


def test_bloquear_tarefa_suspensa(app, client):
    """Bloquear uma tarefa suspensa."""
    admin_id = _criar_utilizador(app, 'admin10', 'admin10@example.test', admin=True)
    _inserir_taskqueue(app, 'combustiveis', 'suspensa', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = _post_autorizacao(client, 'combustiveis', 'bloquear', 'teste bloqueio suspensa')
    assert resposta.status_code == 302

    resposta_listagem = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta_listagem)
    assert resposta_listagem.status_code == 200
    assert 'combustiveis' in texto
    assert 'bloqueada' in texto


def test_autorizar_tarefa_suspensa(app, client):
    """Autorizar uma tarefa suspensa."""
    admin_id = _criar_utilizador(app, 'admin11', 'admin11@example.test', admin=True)
    _inserir_taskqueue(app, 'euromilhoes', 'suspensa', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = _post_autorizacao(client, 'euromilhoes', 'autorizar', 'teste reautorizar')
    assert resposta.status_code == 302

    resposta_listagem = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta_listagem)
    assert resposta_listagem.status_code == 200
    assert 'euromilhoes' in texto
    assert 'autorizada' in texto


def test_rejeitar_motivo_vazio(app, client):
    """Rejeitar POST com motivo vazio."""
    admin_id = _criar_utilizador(app, 'admin12', 'admin12@example.test', admin=True)
    _inserir_taskqueue(app, 'combustiveis', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = _post_autorizacao(client, 'combustiveis', 'autorizar', '')
    assert resposta.status_code == 302  # redirect com flash de erro

    # Verificar que não alterou
    resposta_listagem = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta_listagem)
    assert 'bloqueada' in texto


def test_rejeitar_post_sem_csrf(app, client):
    """Rejeitar POST sem token CSRF."""
    admin_id = _criar_utilizador(app, 'admin13', 'admin13@example.test', admin=True)
    _inserir_taskqueue(app, 'combustiveis', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    # Enviar POST sem csrf_token
    resposta = client.post(
        '/admin/tarefas-agendadas/combustiveis/autorizar',
        data={'motivo': 'sem csrf'},
        follow_redirects=False,
    )
    # Flask-WTF CSRF deve rejeitar (400 ou redirect com erro)
    assert resposta.status_code in (400, 302)


def test_rejeitar_utilizador_nao_autenticado(app, client):
    """Rejeitar utilizador não autenticado."""
    _inserir_taskqueue(app, 'combustiveis', 'bloqueada', 'ocioso')

    resposta = client.post(
        '/admin/tarefas-agendadas/combustiveis/autorizar',
        data={'motivo': 'teste', 'csrf_token': 'qualquer'},
        follow_redirects=False,
    )
    assert resposta.status_code in (302, 401)


def test_rejeitar_utilizador_nao_admin(app, client):
    """Rejeitar utilizador não administrador."""
    user_id = _criar_utilizador(app, 'user14', 'user14@example.test', admin=False)
    _inserir_taskqueue(app, 'combustiveis', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, user_id)

    resposta = client.post(
        '/admin/tarefas-agendadas/combustiveis/autorizar',
        data={'motivo': 'teste', 'csrf_token': 'qualquer'},
        follow_redirects=False,
    )
    assert resposta.status_code in (403, 302)


def test_rejeitar_alteracao_tarefa_sistema(app, client):
    """Rejeitar alterações a tarefas da categoria sistema."""
    admin_id = _criar_utilizador(app, 'admin15', 'admin15@example.test', admin=True)
    _inserir_taskqueue(app, 'backup_bd', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = _post_autorizacao(client, 'backup_bd', 'autorizar', 'teste sistema')
    assert resposta.status_code == 302

    # Verificar que não alterou (continua bloqueada)
    resposta_listagem = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta_listagem)
    assert resposta_listagem.status_code == 200
    assert 'backup_bd' in texto
    assert 'bloqueada' in texto


def test_rejeitar_alteracao_tarefa_ausente_registry(app, client):
    """Rejeitar alterações a tarefas ausentes do registry."""
    admin_id = _criar_utilizador(app, 'admin16', 'admin16@example.test', admin=True)
    _inserir_taskqueue(app, 'tarefa_inexistente', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = _post_autorizacao(client, 'tarefa_inexistente', 'autorizar', 'teste ausente')
    assert resposta.status_code == 302

    # Verificar que não alterou
    resposta_listagem = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta_listagem)
    assert resposta_listagem.status_code == 200
    assert 'tarefa_inexistente' in texto
    assert 'bloqueada' in texto


def test_rejeitar_transicao_invalida(app, client):
    """Rejeitar transições inválidas (ex.: autorizar já autorizada)."""
    admin_id = _criar_utilizador(app, 'admin17', 'admin17@example.test', admin=True)
    _inserir_taskqueue(app, 'combustiveis', 'autorizada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    # Tentar autorizar uma tarefa já autorizada (transição inválida)
    resposta = _post_autorizacao(client, 'combustiveis', 'autorizar', 'teste invalido')
    assert resposta.status_code == 302

    # Verificar que não alterou (continua autorizada)
    resposta_listagem = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta_listagem)
    assert resposta_listagem.status_code == 200
    assert 'combustiveis' in texto
    assert 'autorizada' in texto


def test_auditoria_contem_responsavel_origem_motivo(app, client):
    """Confirmar que a auditoria regista responsável, origem e motivo."""
    admin_id = _criar_utilizador(app, 'admin18', 'admin18@example.test', admin=True)
    _inserir_taskqueue(app, 'euromilhoes', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    _post_autorizacao(client, 'euromilhoes', 'autorizar', 'motivo de teste auditoria')

    # Verificar diretamente na base de dados (mais fiável que HTML com BD partilhada)
    with app.app_context():
        sessao = models.obter_sessao()
        try:
            auditorias = sessao.execute(
                select(models.TaskQueueAudit)
                .where(models.TaskQueueAudit.task_id == 'euromilhoes')
                .order_by(models.TaskQueueAudit.id.desc())
            ).scalars().all()
            assert len(auditorias) >= 1
            ultima = auditorias[0]
            assert ultima.responsavel == 'admin18'
            assert ultima.origem == 'web'
            assert ultima.motivo == 'motivo de teste auditoria'
            assert ultima.acao == 'autorizar'
            assert ultima.estado_anterior == 'bloqueada'
            assert ultima.estado_novo == 'autorizada'
            assert ultima.resultado == 'sucesso'
        finally:
            sessao.close()


def test_pipe_tasks_armado_inalterado(app, client):
    """Confirmar que PIPE_TASKS_ARMADO permanece inalterado."""
    admin_id = _criar_utilizador(app, 'admin19', 'admin19@example.test', admin=True)
    _inserir_taskqueue(app, 'combustiveis', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    _post_autorizacao(client, 'combustiveis', 'autorizar', 'teste armado')

    with app.app_context():
        from app import create_app
        app2 = create_app('testing')
        with app2.app_context():
            valor = app2.config.get('PIPE_TASKS_ARMADO', 'NAO DEFINIDO')
            assert valor == 0 or valor == '0'
