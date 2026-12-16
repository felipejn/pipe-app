"""Testes funcionais da interface de consulta da TaskQueue (Fase 1)."""
import json
import os
import re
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
    """Tarefa de categoria sistema apresenta badge e nota por página."""
    admin_id = _criar_utilizador(app, 'admin3', 'admin3@example.test', admin=True)
    _inserir_taskqueue(app, 'backup_bd', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta)
    assert resposta.status_code == 200
    assert 'backup_bd' in texto
    assert 'Sistema' in texto
    # Badge com title e nota visível por página (não repetida por linha).
    assert 'a autorização individual não controla a execução' in texto.lower()
    assert texto.count('autorização individual não controla a execução') == 1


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


# ── Bloco 4.1: listagem e detalhe de agendamentos ─────────────────────────

def _inserir_config(app, task_id, agendamento=None, activa=True,
                    timeout_s=None, tentativas_max=None):
    with app.app_context():
        sessao = models.obter_sessao()
        try:
            models.guardar_config(
                sessao, task_id=task_id, agendamento=agendamento,
                activa=activa, timeout_s=timeout_s,
                tentativas_max=tentativas_max)
            sessao.commit()
        finally:
            sessao.close()


def _registar_tarefa_4_1(task_id, agendamento=None, activa=True):
    from app.tasks.registry import TaskSpec, registar_task
    registar_task(TaskSpec(
        id=task_id, nome=task_id, funcao=lambda: None,
        categoria='teste', agendamento=agendamento, activa=activa,
        manual=True))


def test_listagem_uniao_sem_duplicados(app, client):
    """União registry + task_config + TaskQueue, sem duplicados."""
    admin_id = _criar_utilizador(app, 'admin_u', 'u@example.test', admin=True)
    _inserir_taskqueue(app, 'combustiveis', 'bloqueada', 'ocioso')
    _inserir_config(
        app, 'euromilhoes',
        agendamento='{"tipo": "diario", "parametros": {"hora": 7, "minuto": 0}}')
    _inserir_taskqueue(app, 'z_orphan', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta)
    assert resposta.status_code == 200
    # Cada tarefa aparece exactamente uma vez (link de detalhe).
    assert texto.count('href="/admin/tarefas-agendadas/combustiveis"') == 1
    assert texto.count('href="/admin/tarefas-agendadas/euromilhoes"') == 1
    assert texto.count('href="/admin/tarefas-agendadas/z_orphan"') == 1


def test_listagem_tarefa_registada_sem_taskqueue(app, client):
    """Tarefa do registry sem TaskQueue aparece na listagem."""
    admin_id = _criar_utilizador(app, 'admin_v', 'v@example.test', admin=True)
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta)
    assert resposta.status_code == 200
    assert 'combustiveis' in texto


def test_detalhe_tarefa_registada_sem_taskqueue(app, client):
    """Detalhe de tarefa registada sem TaskQueue: 200, sem ações de autorização."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin_w', 'w@example.test', admin=True)
    _registar_tarefa_4_1('t41_sem_tq', agendamento=diario(7, 0))
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas/t41_sem_tq')
    texto = _texto_resposta(resposta)
    assert resposta.status_code == 200
    assert 't41_sem_tq' in texto
    assert '/autorizar' not in texto
    assert '/suspender' not in texto
    assert '/bloquear' not in texto


def test_detalhe_registo_orphan_read_only(app, client):
    """Órfão da TaskQueue: visível, identificado, sem edição."""
    admin_id = _criar_utilizador(app, 'admin_x', 'x@example.test', admin=True)
    _inserir_taskqueue(app, 'z_orphan', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas/z_orphan')
    texto = _texto_resposta(resposta)
    assert resposta.status_code == 200
    assert 'Não registada no código atual' in texto
    assert '/autorizar' not in texto


def test_detalhe_estados_agendamento(app, client):
    """Os quatro estados: desativada, sem_agendamento, invalida, agendada."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin_y', 'y@example.test', admin=True)

    _registar_tarefa_4_1('t41_desativada', agendamento=diario(7, 0))
    _inserir_config(app, 't41_desativada', activa=False)

    _registar_tarefa_4_1('t41_sem', agendamento=None)

    _registar_tarefa_4_1('t41_invalida', agendamento=diario(7, 0))
    _inserir_config(app, 't41_invalida', agendamento='{json invalido')

    _registar_tarefa_4_1('t41_agendada', agendamento=diario(7, 0))

    _iniciar_sessao(client, admin_id)

    for task_id, estado in [
        ('t41_desativada', 'desativada'),
        ('t41_sem', 'sem_agendamento'),
        ('t41_invalida', 'invalida'),
        ('t41_agendada', 'agendada'),
    ]:
        resposta = client.get(f'/admin/tarefas-agendadas/{task_id}')
        texto = _texto_resposta(resposta)
        assert resposta.status_code == 200
        assert estado in texto


def test_detalhe_proxima_execucao_e_timezone(app, client):
    """Próxima execução calculada localmente em Europe/Lisbon."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin_z', 'z@example.test', admin=True)
    _registar_tarefa_4_1('t41_tz', agendamento=diario(7, 0))
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas/t41_tz')
    texto = _texto_resposta(resposta)
    assert resposta.status_code == 200
    assert 'Europe/Lisbon' in texto
    assert 'agendada' in texto
    # Próxima execução não é '—' (foi calculada).
    assert 'Próxima execução' in texto


# ── Correção: falha de registry.descobrir() não é ocultada ────────────────

def test_carregar_registry_propaga_falha_descobrir():
    """_carregar_registry() propaga a excepção de registry.descobrir()."""
    from unittest.mock import patch
    from app.admin.tarefas_agendadas import _carregar_registry

    with patch('app.admin.tarefas_agendadas.registry.descobrir',
               side_effect=RuntimeError('falha na descoberta')):
        with pytest.raises(RuntimeError, match='falha na descoberta'):
            _carregar_registry()


def test_listagem_nao_devolve_200_quando_descobrir_falha(app, client):
    """A listagem não devolve 200 quando a descoberta do registry falha."""
    from unittest.mock import patch

    admin_id = _criar_utilizador(app, 'admin_rd', 'rd@example.test', admin=True)
    _iniciar_sessao(client, admin_id)

    with patch('app.admin.tarefas_agendadas.registry.descobrir',
               side_effect=RuntimeError('falha na descoberta')):
        try:
            resposta = client.get('/admin/tarefas-agendadas')
        except RuntimeError:
            pass  # propagado em TESTING — nunca 200
        else:
            assert resposta.status_code != 200


def test_rota_faz_rollback_e_propaga_em_falha_registry(app, client):
    """O tratamento de excepções da rota faz rollback e propaga o erro."""
    from unittest.mock import Mock, patch

    admin_id = _criar_utilizador(app, 'admin_rbk', 'rbk@example.test', admin=True)
    _iniciar_sessao(client, admin_id)
    sessao_mock = Mock()

    with patch('app.admin.tarefas_agendadas.models.obter_sessao',
               return_value=sessao_mock), \
            patch('app.admin.tarefas_agendadas._carregar_registry',
                  side_effect=RuntimeError('boom')):
        with pytest.raises(RuntimeError, match='boom'):
            client.get('/admin/tarefas-agendadas')

    assert sessao_mock.rollback.called
    assert sessao_mock.close.called


# ── Bloco 4.2: guardar configuração do agendamento (POST) ─────────────────

def _csrf_token_da_pagina(client, task_id):
    """Obtém o token CSRF da página de detalhe (CSRF deve estar ativo)."""
    texto = client.get(f'/admin/tarefas-agendadas/{task_id}').data.decode(
        'utf-8')
    correspondencia = re.search(
        r'<meta name="csrf-token" content="([^"]+)"', texto)
    assert correspondencia is not None, 'token CSRF não encontrado na página'
    return correspondencia.group(1)


def _contar_auditoria_reconfigurar(app, task_id):
    with app.app_context():
        sessao = models.obter_sessao()
        try:
            return sessao.execute(
                select(models.TaskQueueAudit).where(
                    models.TaskQueueAudit.task_id == task_id,
                    models.TaskQueueAudit.acao == 'reconfigurar')).scalars().all()
        finally:
            sessao.close()


def test_configurar_agendamento_sucesso(app, client):
    """POST autorizado com configuração válida → 302, config persistida."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin42', 'admin42@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t42_ok', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't42_ok', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    agendamento = json.dumps({'tipo': 'diario', 'parametros': {
        'hora': 8, 'minuto': 30}})

    resposta = client.post(
        '/admin/tarefas-agendadas/t42_ok/configurar',
        data={
            'agendamento': agendamento,
            'versao_esperada': '0',
            'motivo': 'teste configuracao',
            'csrf_token': _csrf_token_da_pagina(client, 't42_ok'),
        },
        follow_redirects=True,
    )
    assert resposta.status_code == 200
    assert 'Configuração de agendamento guardada com sucesso' in \
        _texto_resposta(resposta)

    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't42_ok')
            assert config is not None
            assert config.agendamento == agendamento
            assert config.versao == 0
        finally:
            sessao.close()


def test_configurar_nao_admin_rejeitado(app, client):
    """Utilizador sem privilégios administrativos → 403."""
    from app.tasks.schedules import diario
    user_id = _criar_utilizador(app, 'user42', 'user42@example.test',
                                admin=False)
    _registar_tarefa_4_1('t42_na', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't42_na', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, user_id)

    resposta = client.post(
        '/admin/tarefas-agendadas/t42_na/configurar',
        data={'agendamento': '{"tipo": "diario", "parametros": {}}',
              'versao_esperada': '0'},
        follow_redirects=False,
    )
    assert resposta.status_code in (403, 302)


def test_configurar_rejeita_sem_csrf(app, client):
    """CSRF ativo e sem token → rejeitado (400)."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin43', 'admin43@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t42_csrf', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't42_csrf', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    resposta = client.post(
        '/admin/tarefas-agendadas/t42_csrf/configurar',
        data={'agendamento': '{"tipo": "diario", "parametros": {}}',
              'versao_esperada': '0'},
        follow_redirects=False,
    )
    assert resposta.status_code == 400


def test_configurar_versao_desatualizada_sem_alteracao(app, client):
    """Versão desatualizada → erro, config e auditoria inalteradas."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin44', 'admin44@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t42_ver', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't42_ver', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    agendamento_v0 = json.dumps({'tipo': 'diario', 'parametros': {
        'hora': 7, 'minuto': 0}})

    # Cria a config (versão 0).
    resposta = client.post(
        '/admin/tarefas-agendadas/t42_ver/configurar',
        data={
            'agendamento': agendamento_v0,
            'versao_esperada': '0',
            'motivo': 'criacao',
            'csrf_token': _csrf_token_da_pagina(client, 't42_ver'),
        },
        follow_redirects=True,
    )
    assert resposta.status_code == 200

    antes = _contar_auditoria_reconfigurar(app, 't42_ver')

    # Versão desatualizada (99 != versão actual 0) → erro.
    agendamento_v1 = json.dumps({'tipo': 'diario', 'parametros': {
        'hora': 8, 'minuto': 0}})
    resposta = client.post(
        '/admin/tarefas-agendadas/t42_ver/configurar',
        data={
            'agendamento': agendamento_v1,
            'versao_esperada': '99',
            'motivo': 'desatualizada',
            'csrf_token': _csrf_token_da_pagina(client, 't42_ver'),
        },
        follow_redirects=True,
    )
    assert resposta.status_code == 200

    texto = _texto_resposta(resposta)
    assert 'não corresponde' in texto.lower() or 'conflito' in texto.lower()

    # Config não foi alterada.
    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't42_ver')
            assert config.agendamento == agendamento_v0
            assert config.versao == 0
        finally:
            sessao.close()

    # Nenhuma auditoria de reconfiguração adicional.
    depois = _contar_auditoria_reconfigurar(app, 't42_ver')
    assert len(depois) == len(antes)


def test_configurar_versao_invalida(app, client):
    """Versão inválida (abc, -1, 1.5) → erro, sem escrita."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin45', 'admin45@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t42_vi', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't42_vi', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    for versao in ['abc', '-1', '1.5', '']:
        resposta = client.post(
            '/admin/tarefas-agendadas/t42_vi/configurar',
            data={
                'agendamento': '{"tipo": "diario", "parametros": {}}',
                'versao_esperada': versao,
                'csrf_token': _csrf_token_da_pagina(client, 't42_vi'),
            },
            follow_redirects=False,
        )
        assert resposta.status_code == 200  # render direto do formulário com erro

    # Nada foi escrito.
    with app.app_context():
        sessao = models.obter_sessao()
        try:
            assert models.obter_config(sessao, 't42_vi') is None
        finally:
            sessao.close()


def test_configurar_tarefa_inexistente_registry(app, client):
    """Tarefa inexistente no registry → rejeitada, sem escrita."""
    admin_id = _criar_utilizador(app, 'admin46', 'admin46@example.test',
                                 admin=True)
    _inserir_taskqueue(app, 't42_inexistente', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    resposta = client.post(
        '/admin/tarefas-agendadas/t42_inexistente/configurar',
        data={
            'agendamento': '{"tipo": "diario", "parametros": {}}',
            'versao_esperada': '0',
            'csrf_token': _csrf_token_da_pagina(client,
                                                  't42_inexistente'),
        },
        follow_redirects=True,
    )
    assert resposta.status_code == 200
    assert 'não registada no código atual' in \
        _texto_resposta(resposta).lower()

    with app.app_context():
        sessao = models.obter_sessao()
        try:
            assert models.obter_config(sessao, 't42_inexistente') is None
        finally:
            sessao.close()


def test_configurar_agendamento_invalido(app, client):
    """Agendamento inválido (JSON malformado / não-dict) → erro, sem escrita."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin47', 'admin47@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t42_ai', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't42_ai', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    for agendamento in ['{json invalido', '[1, 2, 3]', '"apenas uma string"']:
        resposta = client.post(
            '/admin/tarefas-agendadas/t42_ai/configurar',
            data={
                'agendamento': agendamento,
                'versao_esperada': '0',
                'csrf_token': _csrf_token_da_pagina(client, 't42_ai'),
            },
            follow_redirects=False,
        )
        assert resposta.status_code == 200  # render direto do formulário com erro

    with app.app_context():
        sessao = models.obter_sessao()
        try:
            assert models.obter_config(sessao, 't42_ai') is None
        finally:
            sessao.close()


def test_configurar_falha_inesperada_propaga(app, client):
    """Falha inesperada no serviço propaga (sem config parcial)."""
    from unittest.mock import patch
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin48', 'admin48@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t42_falha', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't42_falha', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    with patch('app.admin.tarefas_agendadas.configurar_agendamento',
               side_effect=RuntimeError('erro inesperado')):
        try:
            client.post(
                '/admin/tarefas-agendadas/t42_falha/configurar',
                data={
                    'agendamento': '{"tipo": "diario", "parametros": {}}',
                    'versao_esperada': '0',
                    'csrf_token': _csrf_token_da_pagina(client, 't42_falha'),
                },
                follow_redirects=False,
            )
        except RuntimeError as erro:
            assert str(erro) == 'erro inesperado'
        else:
            raise AssertionError('exceção esperada não foi propagada')


def test_configurar_tarefa_orfao_task_config_rejeitada(app, client):
    """task_config órfão (task_id ausente do registry) é rejeitado no POST."""
    admin_id = _criar_utilizador(app, 'admin49', 'admin49@example.test',
                                 admin=True)
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True

    # 1. task_config para task_id que não existe no registry nem na TaskQueue.
    _inserir_config(
        app, 't42_orfao_tc',
        agendamento='{"tipo": "diario", "parametros": {"hora": 7, "minuto": 0}}')

    # Obter token CSRF de uma página acessível (o detalhe daria 404 neste caso).
    texto_listagem = client.get('/admin/tarefas-agendadas').data.decode('utf-8')
    correspondencia = re.search(
        r'<meta name="csrf-token" content="([^"]+)"', texto_listagem)
    assert correspondencia is not None, 'token CSRF não encontrado'
    csrf_token = correspondencia.group(1)

    # 2. POST para configurar (sem seguir o redirect: o detalhe daria 404
    #    para um órfão sem TaskQueue).
    resposta = client.post(
        '/admin/tarefas-agendadas/t42_orfao_tc/configurar',
        data={
            'agendamento': '{"tipo": "diario", "parametros": {"hora": 8, "minuto": 0}}',
            'versao_esperada': '0',
            'csrf_token': csrf_token,
        },
        follow_redirects=False,
    )
    # 3. Rejeitada com redirect (não tratada como tarefa válida).
    assert resposta.status_code == 302

    # Mensagem de erro no flash da sessão.
    with client.session_transaction() as sessao_flash:
        flashes = sessao_flash.get('_flashes', [])
    mensagens_erro = [m for cat, m in flashes if cat == 'erro']
    assert any('não registada no código atual' in m.lower()
               for m in mensagens_erro)

    # 4. Nenhuma escrita nem auditoria.
    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't42_orfao_tc')
            assert config is not None  # linha original mantida
            assert config.agendamento == \
                '{"tipo": "diario", "parametros": {"hora": 7, "minuto": 0}}'
            assert config.versao == 0
            auditoria = sessao.execute(
                select(models.TaskQueueAudit).where(
                    models.TaskQueueAudit.task_id == 't42_orfao_tc',
                    models.TaskQueueAudit.acao == 'reconfigurar')).scalars().all()
            assert len(auditoria) == 0
        finally:
            sessao.close()


# ── Bloco 4.3: repor configuração original (POST) ──────────────────────────

def _repor_csrf_token(client, task_id):
    """Obtém o token CSRF da página de detalhe (CSRF deve estar ativo)."""
    texto = client.get(f'/admin/tarefas-agendadas/{task_id}').data.decode(
        'utf-8')
    correspondencia = re.search(
        r'<meta name="csrf-token" content="([^"]+)"', texto)
    assert correspondencia is not None, 'token CSRF não encontrado na página'
    return correspondencia.group(1)


def test_repor_configuracao_sucesso(app, client):
    """POST válido com override → 302, config reposta para valores do registry."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin50', 'admin50@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t43_ok', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't43_ok', 'bloqueada', 'ocioso')
    # Override persistido: agendamento diferente do registry.
    _inserir_config(
        app, 't43_ok',
        agendamento='{"tipo": "diario", "parametros": {"hora": 8, "minuto": 30}}',
        activa=False, timeout_s=100, tentativas_max=5)
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    resposta = client.post(
        '/admin/tarefas-agendadas/t43_ok/repor',
        data={
            'versao_esperada': '0',
            'motivo': 'reposicao para valores do registry',
            'csrf_token': _repor_csrf_token(client, 't43_ok'),
        },
        follow_redirects=True,
    )
    assert resposta.status_code == 200
    assert 'Configuração de agendamento reposta com sucesso.' in \
        _texto_resposta(resposta)

    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't43_ok')
            assert config is not None
            assert config.agendamento is None  # override limpo
            assert config.activa is True  # valor do registry
            assert config.timeout_s is None
            assert config.tentativas_max is None
            assert config.versao == 1
            auditoria = sessao.execute(
                select(models.TaskQueueAudit).where(
                    models.TaskQueueAudit.task_id == 't43_ok',
                    models.TaskQueueAudit.acao == 'reconfigurar')).scalars().all()
            assert len(auditoria) == 1
        finally:
            sessao.close()


def test_repor_nao_admin_rejeitado(app, client):
    """Utilizador sem privilégios administrativos → 403/302."""
    from app.tasks.schedules import diario
    user_id = _criar_utilizador(app, 'user50', 'user50@example.test',
                                admin=False)
    _registar_tarefa_4_1('t43_na', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't43_na', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, user_id)

    resposta = client.post(
        '/admin/tarefas-agendadas/t43_na/repor',
        data={'versao_esperada': '0',
              'motivo': 'reposicao nao autorizada'},
        follow_redirects=False,
    )
    assert resposta.status_code in (403, 302)


def test_repor_rejeita_sem_csrf(app, client):
    """CSRF ativo e sem token → rejeitado (400)."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin51', 'admin51@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t43_csrf', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't43_csrf', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    resposta = client.post(
        '/admin/tarefas-agendadas/t43_csrf/repor',
        data={'versao_esperada': '0',
              'motivo': 'sem csrf'},
        follow_redirects=False,
    )
    assert resposta.status_code == 400


def test_repor_motivo_obrigatorio(app, client):
    """Motivo em falta ou vazio → erro, sem escrita nem auditoria."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin52', 'admin52@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t43_motivo', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't43_motivo', 'bloqueada', 'ocioso')
    _inserir_config(
        app, 't43_motivo',
        agendamento='{"tipo": "diario", "parametros": {"hora": 9, "minuto": 0}}')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    for motivo in [None, '', '   ']:
        resposta = client.post(
            '/admin/tarefas-agendadas/t43_motivo/repor',
            data={
                'versao_esperada': '0',
                'motivo': motivo,
                'csrf_token': _repor_csrf_token(client, 't43_motivo'),
            },
            follow_redirects=False,
        )
        assert resposta.status_code == 302
        with client.session_transaction() as sessao_flash:
            flashes = sessao_flash.get('_flashes', [])
        mensagens = [m for cat, m in flashes if cat == 'erro']
        assert any('motivo é obrigatório' in m.lower()
                   for m in mensagens)

    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't43_motivo')
            assert config is not None
            assert config.agendamento == \
                '{"tipo": "diario", "parametros": {"hora": 9, "minuto": 0}}'
            assert config.versao == 0
            auditoria = sessao.execute(
                select(models.TaskQueueAudit).where(
                    models.TaskQueueAudit.task_id == 't43_motivo',
                    models.TaskQueueAudit.acao == 'reconfigurar')).scalars().all()
            assert len(auditoria) == 0
        finally:
            sessao.close()


def test_repor_versao_desatualizada_sem_alteracao(app, client):
    """Versão desatualizada → erro, config e auditoria inalteradas."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin53', 'admin53@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t43_ver', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't43_ver', 'bloqueada', 'ocioso')
    _inserir_config(
        app, 't43_ver',
        agendamento='{"tipo": "diario", "parametros": {"hora": 7, "minuto": 0}}')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    antes = len(_contar_auditoria_reconfigurar(app, 't43_ver'))

    # Versão desatualizada (99 != versão actual 0) → erro.
    resposta = client.post(
        '/admin/tarefas-agendadas/t43_ver/repor',
        data={
            'versao_esperada': '99',
            'motivo': 'versao desatualizada',
            'csrf_token': _repor_csrf_token(client, 't43_ver'),
        },
        follow_redirects=True,
    )
    assert resposta.status_code == 200
    texto = _texto_resposta(resposta)
    assert 'não corresponde' in texto.lower() or 'conflito' in texto.lower()

    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't43_ver')
            assert config.versao == 0
            assert len(_contar_auditoria_reconfigurar(app, 't43_ver')) == antes
        finally:
            sessao.close()


def test_repor_versao_invalida(app, client):
    """versao_esperada inválida → erro, sem escrita."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin54', 'admin54@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t43_vi', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't43_vi', 'bloqueada', 'ocioso')
    _inserir_config(app, 't43_vi',
                    agendamento='{"tipo": "diario", "parametros": {}}')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    for versao in ['abc', '-1', '1.5', '', '0x1']:
        resposta = client.post(
            '/admin/tarefas-agendadas/t43_vi/repor',
            data={
                'versao_esperada': versao,
                'motivo': 'versao invalida',
                'csrf_token': _repor_csrf_token(client, 't43_vi'),
            },
            follow_redirects=False,
        )
        assert resposta.status_code == 302

    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't43_vi')
            assert config.versao == 0
            auditoria = sessao.execute(
                select(models.TaskQueueAudit).where(
                    models.TaskQueueAudit.task_id == 't43_vi',
                    models.TaskQueueAudit.acao == 'reconfigurar')).scalars().all()
            assert len(auditoria) == 0
        finally:
            sessao.close()


def test_repor_tarefa_inexistente_registry(app, client):
    """Tarefa não registada no registry → rejeitada, redirect para listagem."""
    admin_id = _criar_utilizador(app, 'admin55', 'admin55@example.test',
                                 admin=True)
    _inserir_config(
        app, 't43_inexistente',
        agendamento='{"tipo": "diario", "parametros": {"hora": 7, "minuto": 0}}')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    texto_listagem = client.get('/admin/tarefas-agendadas').data.decode('utf-8')
    correspondencia = re.search(
        r'<meta name="csrf-token" content="([^"]+)"', texto_listagem)
    csrf_token = correspondencia.group(1)

    resposta = client.post(
        '/admin/tarefas-agendadas/t43_inexistente/repor',
        data={
            'versao_esperada': '0',
            'motivo': 'reposicao inexistente',
            'csrf_token': csrf_token,
        },
        follow_redirects=False,
    )
    assert resposta.status_code == 302
    # Redirect para a listagem (não para detalhe, que daria 404).
    assert resposta.headers['Location'].endswith('/admin/tarefas-agendadas')

    with client.session_transaction() as sessao_flash:
        flashes = sessao_flash.get('_flashes', [])
    mensagens = [m for cat, m in flashes if cat == 'erro']
    assert any('não registada no código atual' in m.lower()
               for m in mensagens)

    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't43_inexistente')
            assert config is not None  # linha original mantida
            assert config.versao == 0
            auditoria = sessao.execute(
                select(models.TaskQueueAudit).where(
                    models.TaskQueueAudit.task_id == 't43_inexistente',
                    models.TaskQueueAudit.acao == 'reconfigurar')).scalars().all()
            assert len(auditoria) == 0
        finally:
            sessao.close()


def test_repor_task_config_orfao_rejeitada(app, client):
    """task_config órfão (task_id ausente do registry) → rejeitado, sem escrita."""
    admin_id = _criar_utilizador(app, 'admin56', 'admin56@example.test',
                                 admin=True)
    _inserir_config(
        app, 't43_orfao_tc',
        agendamento='{"tipo": "diario", "parametros": {"hora": 7, "minuto": 0}}')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    texto_listagem = client.get('/admin/tarefas-agendadas').data.decode('utf-8')
    correspondencia = re.search(
        r'<meta name="csrf-token" content="([^"]+)"', texto_listagem)
    csrf_token = correspondencia.group(1)

    resposta = client.post(
        '/admin/tarefas-agendadas/t43_orfao_tc/repor',
        data={
            'versao_esperada': '0',
            'motivo': 'reposicao orfao',
            'csrf_token': csrf_token,
        },
        follow_redirects=False,
    )
    assert resposta.status_code == 302
    assert resposta.headers['Location'].endswith('/admin/tarefas-agendadas')

    with client.session_transaction() as sessao_flash:
        flashes = sessao_flash.get('_flashes', [])
    mensagens = [m for cat, m in flashes if cat == 'erro']
    assert any('não registada no código atual' in m.lower()
               for m in mensagens)

    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't43_orfao_tc')
            assert config is not None  # linha original mantida
            assert config.agendamento == \
                '{"tipo": "diario", "parametros": {"hora": 7, "minuto": 0}}'
            assert config.versao == 0
            auditoria = sessao.execute(
                select(models.TaskQueueAudit).where(
                    models.TaskQueueAudit.task_id == 't43_orfao_tc',
                    models.TaskQueueAudit.acao == 'reconfigurar')).scalars().all()
            assert len(auditoria) == 0
        finally:
            sessao.close()


def test_repor_sem_config_previa(app, client):
    """Tarefa registada sem task_config → cria config com valores do registry."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin57', 'admin57@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t43_sem', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't43_sem', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    resposta = client.post(
        '/admin/tarefas-agendadas/t43_sem/repor',
        data={
            'versao_esperada': '0',
            'motivo': 'reposicao sem config previa',
            'csrf_token': _repor_csrf_token(client, 't43_sem'),
        },
        follow_redirects=True,
    )
    assert resposta.status_code == 200
    assert 'Configuração de agendamento reposta com sucesso.' in \
        _texto_resposta(resposta)

    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't43_sem')
            assert config is not None
            assert config.agendamento is None
            assert config.activa is True
            assert config.timeout_s is None
            assert config.tentativas_max is None
            assert config.versao == 0  # criação começa em 0
            auditoria = sessao.execute(
                select(models.TaskQueueAudit).where(
                    models.TaskQueueAudit.task_id == 't43_sem',
                    models.TaskQueueAudit.acao == 'reconfigurar')).scalars().all()
            assert len(auditoria) == 1
        finally:
            sessao.close()


def test_repor_falha_inesperada_propaga(app, client):
    """Falha inesperada no serviço propaga (sem config parcial)."""
    from unittest.mock import patch
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin58', 'admin58@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t43_falha', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't43_falha', 'bloqueada', 'ocioso')
    _inserir_config(app, 't43_falha',
                    agendamento='{"tipo": "diario", "parametros": {}}')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    with patch('app.admin.tarefas_agendadas.repor_configuracao',
               side_effect=RuntimeError('erro inesperado')):
        try:
            client.post(
                '/admin/tarefas-agendadas/t43_falha/repor',
                data={
                    'versao_esperada': '0',
                    'motivo': 'falha inesperada',
                    'csrf_token': _repor_csrf_token(client, 't43_falha'),
                },
                follow_redirects=False,
            )
        except RuntimeError as erro:
            assert str(erro) == 'erro inesperado'
        else:
            raise AssertionError('exceção esperada não foi propagada')


# ── Bloco 4.4: interface de configuração de agendamento (GET/POST) ──────────

def _configurar_csrf_token(client, task_id):
    """Obtém o token CSRF da página de configurar (CSRF deve estar ativo)."""
    texto = client.get(f'/admin/tarefas-agendadas/{task_id}/configurar').data.decode(
        'utf-8')
    correspondencia = re.search(
        r'<meta name="csrf-token" content="([^"]+)"', texto)
    assert correspondencia is not None, 'token CSRF não encontrado na página'
    return correspondencia.group(1)


def test_configurar_get_apresenta_formulario(app, client):
    """GET /configurar para tarefa com override → 200, formulário preenchido."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin44a', 'a44@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t44a', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't44a', 'bloqueada', 'ocioso')
    _inserir_config(
        app, 't44a',
        agendamento='{"tipo": "semanal", "parametros": {"dias": ["seg", "qua"], "hora": 8, "minuto": 30}}',
        activa=True)
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    resposta = client.get(
        '/admin/tarefas-agendadas/t44a/configurar',
        follow_redirects=False,
    )
    assert resposta.status_code == 200
    texto = resposta.data.decode('utf-8')
    assert 'csrf-token' in texto
    assert 'name="versao_esperada"' in texto
    assert 'name="agendamento"' in texto
    assert 'semanal' in texto
    assert '8' in texto
    assert '30' in texto


def test_configurar_get_sem_agendamento_sem_tipo_preselecionado(app, client):
    """GET /configurar para tarefa sem agendamento → select sem tipo selecionado."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin44b', 'b44@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t44b', agendamento=None)
    _inserir_taskqueue(app, 't44b', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    resposta = client.get(
        '/admin/tarefas-agendadas/t44b/configurar',
        follow_redirects=False,
    )
    assert resposta.status_code == 200
    texto = resposta.data.decode('utf-8')
    assert 'Sem agendamento definido' in texto
    assert '<option value="">— Selecione um tipo —</option>' in texto
    import re as _re
    opcoes = _re.findall(r'<option value="([^"]+)"([^>]*)>', texto)
    selecionados = [v for v, attrs in opcoes if v and 'selected' in attrs]
    assert selecionados == [], f'tipos não devem estar pré-selecionados: {selecionados}'


def test_configurar_get_tarefa_nao_registada(app, client):
    """GET /configurar para task_id ausente do registry → rejeitado."""
    admin_id = _criar_utilizador(app, 'admin44c', 'c44@example.test',
                                 admin=True)
    _iniciar_sessao(client, admin_id)

    resposta = client.get(
        '/admin/tarefas-agendadas/nao_registada/configurar',
        follow_redirects=False,
    )
    assert resposta.status_code in (302, 404)


def test_configurar_post_diario_valido(app, client):
    """POST diario válido → 302, task_config persistida, versão incrementada."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin44d', 'd44@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t44d', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't44d', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    token = _configurar_csrf_token(client, 't44d')
    resposta = client.post(
        '/admin/tarefas-agendadas/t44d/configurar',
        data={
            'versao_esperada': '0',
            'agendamento': json.dumps({'tipo': 'diario', 'parametros': {'hora': 6, 'minuto': 0}}),
            'activa': 'on',
            'motivo': 'ajuste horario',
            'csrf_token': token,
        },
        follow_redirects=False,
    )
    assert resposta.status_code == 302

    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't44d')
            assert config is not None
            agg = json.loads(config.agendamento)
            assert agg['tipo'] == 'diario'
            assert agg['parametros']['hora'] == 6
            assert agg['parametros']['minuto'] == 0
            assert config.activa is True
            assert config.versao == 0  # criação inicial começa em 0
        finally:
            sessao.close()


def test_configurar_post_semanal_valido(app, client):
    """POST semanal válido → persistido corretamente."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin44e', 'e44@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t44e', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't44e', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    token = _configurar_csrf_token(client, 't44e')
    resposta = client.post(
        '/admin/tarefas-agendadas/t44e/configurar',
        data={
            'versao_esperada': '0',
            'agendamento': json.dumps({'tipo': 'semanal', 'parametros': {'dias': ['seg', 'qui'], 'hora': 9, 'minuto': 15}}),
            'activa': 'on',
            'csrf_token': token,
        },
        follow_redirects=False,
    )
    assert resposta.status_code == 302

    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't44e')
            agg = json.loads(config.agendamento)
            assert agg['tipo'] == 'semanal'
            assert set(agg['parametros']['dias']) == {'seg', 'qui'}
            assert agg['parametros']['hora'] == 9
            assert agg['parametros']['minuto'] == 15
        finally:
            sessao.close()


def test_configurar_post_mensal_valido(app, client):
    """POST mensal válido → persistido corretamente."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin44f', 'f44@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t44f', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't44f', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    token = _configurar_csrf_token(client, 't44f')
    resposta = client.post(
        '/admin/tarefas-agendadas/t44f/configurar',
        data={
            'versao_esperada': '0',
            'agendamento': json.dumps({'tipo': 'mensal', 'parametros': {'dia': 15, 'hora': 22, 'minuto': 0}}),
            'activa': 'on',
            'csrf_token': token,
        },
        follow_redirects=False,
    )
    assert resposta.status_code == 302

    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't44f')
            agg = json.loads(config.agendamento)
            assert agg['tipo'] == 'mensal'
            assert agg['parametros']['dia'] == 15
            assert agg['parametros']['hora'] == 22
            assert agg['parametros']['minuto'] == 0
        finally:
            sessao.close()


def test_configurar_post_intervalo_valido(app, client):
    """POST intervalo válido → persistido corretamente."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin44g', 'g44@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t44g', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't44g', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    token = _configurar_csrf_token(client, 't44g')
    resposta = client.post(
        '/admin/tarefas-agendadas/t44g/configurar',
        data={
            'versao_esperada': '0',
            'agendamento': json.dumps({'tipo': 'intervalo', 'parametros': {'segundos': 3600}}),
            'activa': 'on',
            'csrf_token': token,
        },
        follow_redirects=False,
    )
    assert resposta.status_code == 302

    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't44g')
            agg = json.loads(config.agendamento)
            assert agg['tipo'] == 'intervalo'
            assert agg['parametros']['segundos'] == 3600
        finally:
            sessao.close()


def test_configurar_post_cron_valido(app, client):
    """POST cron válido → persistido corretamente."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin44h', 'h44@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t44h', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't44h', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    token = _configurar_csrf_token(client, 't44h')
    resposta = client.post(
        '/admin/tarefas-agendadas/t44h/configurar',
        data={
            'versao_esperada': '0',
            'agendamento': json.dumps({'tipo': 'cron', 'parametros': {'expressao': '0 2 * * 1-5'}}),
            'activa': 'on',
            'csrf_token': token,
        },
        follow_redirects=False,
    )
    assert resposta.status_code == 302

    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't44h')
            agg = json.loads(config.agendamento)
            assert agg['tipo'] == 'cron'
            assert agg['parametros']['expressao'] == '0 2 * * 1-5'
        finally:
            sessao.close()


def test_configurar_versao_desatualizada_renderiza_formulario_preservando_valores(app, client):
    """Conflito de versão → renderiza formulário (200), preserva valores, atualiza versão esperada."""
    from app.tasks.schedules import diario
    from unittest.mock import patch
    admin_id = _criar_utilizador(app, 'admin44i', 'i44@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t44i', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't44i', 'bloqueada', 'ocioso')
    _inserir_config(
        app, 't44i',
        agendamento='{"tipo": "diario", "parametros": {"hora": 7, "minuto": 0}}',
        activa=True)
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    token = _configurar_csrf_token(client, 't44i')

    # Forçar conflito: alterar a versão na BD para 1 enquanto o formulário
    # ainda tem versao_esperada=0.
    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't44i')
            config.versao = 1
            sessao.commit()
        finally:
            sessao.close()

    with patch('app.admin.tarefas_agendadas.configurar_agendamento',
               side_effect=ValueError(
                   'Conflito de concorrencia em task_config para '
                   '\'t44i\': versao esperada=0 nao corresponde '
                   'a versao actual na BD.')):
        resposta = client.post(
            '/admin/tarefas-agendadas/t44i/configurar',
            data={
                'versao_esperada': '0',
                'agendamento': json.dumps({'tipo': 'diario', 'parametros': {'hora': 6, 'minuto': 0}}),
                'activa': 'on',
                'motivo': 'ajuste',
                'csrf_token': token,
            },
            follow_redirects=False,
        )
    assert resposta.status_code == 200
    texto = resposta.data.decode('utf-8')
    assert 'Conflito de versão' in texto
    assert '6' in texto  # hora submetida preservada
    assert '0' in texto  # minuto submetido preservado
    assert 'name="versao_esperada" value="1"' in texto  # versão atualizada para 1

    # Configuração persistida deve permanecer inalterada (versão 1).
    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't44i')
            assert config.versao == 1
            agg = json.loads(config.agendamento)
            assert agg['parametros']['hora'] == 7  # não alterado para 6
        finally:
            sessao.close()


def test_configurar_agendamento_invalido_renderiza_formulario_preservando_valores(app, client):
    """Agendamento inválido → renderiza formulário (200), preserva versão e dados, config intacta."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin44j', 'j44@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t44j', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't44j', 'bloqueada', 'ocioso')
    _inserir_config(
        app, 't44j',
        agendamento='{"tipo": "diario", "parametros": {"hora": 7, "minuto": 0}}',
        activa=True)
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    token = _configurar_csrf_token(client, 't44j')

    resposta = client.post(
        '/admin/tarefas-agendadas/t44j/configurar',
        data={
            'versao_esperada': '0',
            'agendamento': json.dumps({'tipo': 'intervalo', 'parametros': {'segundos': 0}}),
            'activa': 'on',
            'motivo': 'intervalo invalido',
            'csrf_token': token,
        },
        follow_redirects=False,
    )
    assert resposta.status_code == 200
    texto = resposta.data.decode('utf-8')
    assert 'Erro de validação' in texto or 'intervalo' in texto.lower()
    assert '0' in texto  # valor submetido preservado

    # Configuração persistida deve permanecer inalterada.
    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't44j')
            assert config.versao == 0
            agg = json.loads(config.agendamento)
            assert agg['parametros']['hora'] == 7  # não alterado
        finally:
            sessao.close()


def test_configurar_nao_admin_rejeitado(app, client):
    """Não-admin → 403/302."""
    from app.tasks.schedules import diario
    user_id = _criar_utilizador(app, 'user44', 'user44@example.test',
                                admin=False)
    _registar_tarefa_4_1('t44na', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't44na', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, user_id)

    resposta = client.get(
        '/admin/tarefas-agendadas/t44na/configurar',
        follow_redirects=False,
    )
    assert resposta.status_code in (403, 302)


def test_configurar_rejeita_sem_csrf(app, client):
    """CSRF ativo, sem token → 400."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin44k', 'k44@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t44k', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't44k', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    resposta = client.post(
        '/admin/tarefas-agendadas/t44k/configurar',
        data={
            'versao_esperada': '0',
            'tipo': 'diario',
            'diario_hora': '6',
            'diario_minuto': '0',
            'activa': 'on',
            'csrf_token': '',  # token vazio
        },
        follow_redirects=False,
    )
    assert resposta.status_code == 400


def test_repor_desde_formulario_motivo_obrigatorio(app, client):
    """POST /repor sem motivo → erro, sem escrita, config intacta."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin44l', 'l44@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t44l', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't44l', 'bloqueada', 'ocioso')
    _inserir_config(
        app, 't44l',
        agendamento='{"tipo": "diario", "parametros": {"hora": 8, "minuto": 0}}',
        activa=True)
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    token = _repor_csrf_token(client, 't44l')
    resposta = client.post(
        '/admin/tarefas-agendadas/t44l/repor',
        data={
            'versao_esperada': '0',
            'motivo': '',
            'csrf_token': token,
        },
        follow_redirects=False,
    )
    assert resposta.status_code in (302, 400)

    # Configuração persistida deve permanecer inalterada.
    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't44l')
            assert config.versao == 0
            agg = json.loads(config.agendamento)
            assert agg['parametros']['hora'] == 8  # não repuesto
        finally:
            sessao.close()


def test_repor_desde_formulario_sucesso(app, client):
    """POST /repor válido → agendamento=NULL, valores do registry, auditoria."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin44m', 'm44@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t44m', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't44m', 'bloqueada', 'ocioso')
    _inserir_config(
        app, 't44m',
        agendamento='{"tipo": "diario", "parametros": {"hora": 8, "minuto": 0}}',
        activa=True)
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    token = _repor_csrf_token(client, 't44m')
    resposta = client.post(
        '/admin/tarefas-agendadas/t44m/repor',
        data={
            'versao_esperada': '0',
            'motivo': 'repor para original',
            'csrf_token': token,
        },
        follow_redirects=False,
    )
    assert resposta.status_code == 302

    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't44m')
            assert config.agendamento is None  # repuesto para NULL
            assert config.versao == 1
        finally:
            sessao.close()


def test_configurar_erro_registo_nao_entra_em_conflito(app, client):
    """ErroRegisto (tarefa desaparecida do registry) não é tratado como conflito de versão."""
    from app.tasks.schedules import diario
    from app.tasks.registry import ErroRegisto
    from unittest.mock import patch
    admin_id = _criar_utilizador(app, 'admin44n', 'n44@example.test',
                                 admin=True)
    _registar_tarefa_4_1('t44n', agendamento=diario(7, 0))
    _inserir_taskqueue(app, 't44n', 'bloqueada', 'ocioso')
    _inserir_config(
        app, 't44n',
        agendamento='{"tipo": "diario", "parametros": {"hora": 7, "minuto": 0}}',
        activa=True)
    _iniciar_sessao(client, admin_id)

    app.config['WTF_CSRF_ENABLED'] = True
    token = _configurar_csrf_token(client, 't44n')

    with patch('app.admin.tarefas_agendadas.configurar_agendamento',
               side_effect=ErroRegisto('tarefa desaparecida do registry')):
        resposta = client.post(
            '/admin/tarefas-agendadas/t44n/configurar',
            data={
                'versao_esperada': '0',
                'agendamento': json.dumps({'tipo': 'diario',
                                           'parametros': {'hora': 6,
                                                          'minuto': 0}}),
                'activa': 'on',
                'motivo': 'erro registo',
                'csrf_token': token,
            },
            follow_redirects=False,
        )
    assert resposta.status_code == 200  # render direto, não redirect
    texto = resposta.data.decode('utf-8')
    assert 'Conflito de versão' not in texto  # não é tratado como conflito

    # Versão esperada NÃO atualizada (mantém o valor submetido original).
    assert 'name="versao_esperada" value="0"' in texto

    # Configuração persistida permanece inalterada.
    with app.app_context():
        sessao = models.obter_sessao()
        try:
            config = models.obter_config(sessao, 't44n')
            assert config.versao == 0
            agg = json.loads(config.agendamento)
            assert agg['parametros']['hora'] == 7  # não alterado para 6
        finally:
            sessao.close()


# ── Regressão: apresentação da listagem e detalhe ──────────────────────────

def _registar_tarefa_com_nome(task_id, nome, agendamento=None, activa=True,
                              categoria='teste'):
    from app.tasks.registry import TaskSpec, registar_task
    registar_task(TaskSpec(
        id=task_id, nome=nome, funcao=lambda: None,
        categoria=categoria, agendamento=agendamento, activa=activa,
        manual=True))


def test_listagem_mostra_nome_legivel_tarefa(app, client):
    """Listagem apresenta o nome legível da tarefa (não só o identificador)."""
    admin_id = _criar_utilizador(app, 'admin_nl', 'nl@example.test',
                                 admin=True)
    _registar_tarefa_com_nome('t_nome_legivel', 'Cópia de Segurança da BD',
                              categoria='sistema')
    _inserir_taskqueue(app, 't_nome_legivel', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta)
    assert resposta.status_code == 200
    assert 'Cópia de Segurança da BD' in texto
    assert 't_nome_legivel' in texto


def test_listagem_categoria_com_acento(app, client):
    """Categorias aparecem com grafia acentuada em PT-PT."""
    admin_id = _criar_utilizador(app, 'admin_cat', 'cat@example.test',
                                 admin=True)
    _registar_tarefa_com_nome('t_cat_sistema', 'Tarefa Sistema',
                              categoria='sistema')
    _registar_tarefa_com_nome('t_cat_negocio', 'Tarefa Negocio',
                              categoria='negocio')
    _registar_tarefa_com_nome('t_cat_notif', 'Tarefa Notif',
                              categoria='notificacoes')
    _inserir_taskqueue(app, 't_cat_sistema', 'bloqueada', 'ocioso')
    _inserir_taskqueue(app, 't_cat_negocio', 'autorizada', 'ocioso')
    _inserir_taskqueue(app, 't_cat_notif', 'bloqueada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta)
    assert resposta.status_code == 200
    assert 'Sistema' in texto
    assert 'Negócio' in texto
    assert 'Notificações' in texto


def test_listagem_badges_estado_operacional(app, client):
    """Autorização e estado operacional aparecem como badges."""
    admin_id = _criar_utilizador(app, 'admin_badge', 'badge@example.test',
                                 admin=True)
    _registar_tarefa_com_nome('t_badge', 'Tarefa Badge', categoria='negocio')
    _inserir_taskqueue(app, 't_badge', 'autorizada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas')
    texto = _texto_resposta(resposta)
    assert resposta.status_code == 200
    assert 'autorizada' in texto
    assert 'ocioso' in texto


def test_detalhe_nome_legivel_no_titulo(app, client):
    """Título do detalhe mostra o nome legível; identificador técnico é secundário."""
    admin_id = _criar_utilizador(app, 'admin_dt', 'dt@example.test',
                                 admin=True)
    _registar_tarefa_com_nome('t_titulo_detalhe', 'Sorteio Euromilhões',
                              categoria='negocio')
    _inserir_taskqueue(app, 't_titulo_detalhe', 'autorizada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas/t_titulo_detalhe')
    texto = _texto_resposta(resposta)
    assert resposta.status_code == 200
    assert 'Sorteio Euromilhões' in texto
    assert 't_titulo_detalhe' in texto


def test_detalhe_formularios_tem_csrf_e_motivo(app, client):
    """Formulários de alterar autorização no detalhe mantêm CSRF e motivo obrigatório."""
    admin_id = _criar_utilizador(app, 'admin_csrf', 'csrf@example.test',
                                 admin=True)
    _registar_tarefa_com_nome('t_csrf_motivo', 'Combustíveis',
                              categoria='negocio')
    _inserir_taskqueue(app, 't_csrf_motivo', 'autorizada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas/t_csrf_motivo')
    texto = _texto_resposta(resposta)
    assert resposta.status_code == 200
    # Cada formulário independente tem o seu csrf_token e campo motivo.
    assert texto.count('name="csrf_token"') >= 2
    assert texto.count('name="motivo"') >= 2
    assert 'required' in texto


def test_detalhe_versao_apresentada_forma_discreta(app, client):
    """Versão do agendamento aparece com estilo discreto no detalhe."""
    from app.tasks.schedules import diario
    admin_id = _criar_utilizador(app, 'admin_ver', 'ver@example.test',
                                 admin=True)
    _registar_tarefa_com_nome('t_ver', 'Tarefa Versão',
                              agendamento=diario(7, 0), categoria='negocio')
    _inserir_taskqueue(app, 't_ver', 'autorizada', 'ocioso')
    _iniciar_sessao(client, admin_id)

    resposta = client.get('/admin/tarefas-agendadas/t_ver')
    texto = _texto_resposta(resposta)
    assert resposta.status_code == 200
    assert 'Versão' in texto
    assert '0' in texto
