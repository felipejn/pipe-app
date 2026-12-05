"""Persistência do sistema de tarefas (BD própria `tasks.db`).

A BD do scheduler é separada da funcional (`pipe.db`): guarda histórico,
configurações, pedidos manuais e heartbeat. Em ficheiro nasce já em WAL com
busy_timeout; nos testes usa sempre um ficheiro temporário ou memória —
nunca `instance/`.
"""
import pytest
from unittest.mock import patch
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app.tasks import models
from app.tasks.process_identity import PROCESSO_TERMINADO


@pytest.fixture(autouse=True)
def _isolar(monkeypatch):
    """Nenhum teste pode criar ficheiros em instance/: URI em memória
    (por omissão) e cache de engines limpo a cada teste."""
    monkeypatch.setenv('TASKS_DATABASE_URI', 'sqlite:///:memory:')
    models.limpar_cache()
    yield
    models.limpar_cache()


@pytest.fixture
def uri(tmp_path):
    return f'sqlite:///{tmp_path}/tasks.db'


@pytest.fixture
def sessao(uri):
    models.criar_esquema(uri)
    sessao = models.obter_sessao(uri)
    yield sessao
    sessao.close()


def test_esquema_cria_as_quatro_tabelas(uri):
    models.criar_esquema(uri)
    tabelas = set(inspect(models.obter_engine(uri)).get_table_names())
    assert {'task_execution', 'task_config', 'task_pedido',
            'task_heartbeat'} <= tabelas


def test_ficheiro_nasce_em_wal_com_busy_timeout(uri):
    """BD nova em ficheiro: WAL activo e busy_timeout >= 5000 ms."""
    models.criar_esquema(uri)
    with models.obter_engine(uri).connect() as ligacao:
        journal = ligacao.exec_driver_sql('PRAGMA journal_mode').scalar()
        busy = ligacao.exec_driver_sql('PRAGMA busy_timeout').scalar()
    assert journal == 'wal'
    assert busy >= 5000


def test_reservar_execucao_grava_estado_em_execucao(sessao):
    run = models.reservar_execucao(
        sessao, task_id='t_reserva', chave='2026-12-01', origem='auto',
        agora=models.agora())
    sessao.commit()

    assert run.id is not None
    assert run.estado == 'em_execucao'
    assert run.origem == 'auto'
    assert run.tentativas == 1
    assert run.fim is None


def test_reserva_duplicada_devolve_none(sessao):
    primeira = models.reservar_execucao(
        sessao, task_id='euromilhoes', chave='2026-12-01',
        agora=models.agora())
    sessao.commit()
    assert primeira is not None

    # Mesma chave (mesmo sorteio) — tem de ser recusada
    duplicada = models.reservar_execucao(
        sessao, task_id='euromilhoes', chave='2026-12-01',
        agora=models.agora())
    assert duplicada is None

    total = sessao.query(models.TaskRun).filter_by(
        task_id='euromilhoes').count()
    assert total == 1


def test_chaves_nulas_nao_colidem(sessao):
    """Execuções sem chave (ex.: intervalos) não são bloqueadas entre si."""
    for n in range(3):
        run = models.reservar_execucao(
            sessao, task_id='t_intervalo', chave=None, agora=models.agora())
        assert run is not None
        sessao.commit()
    assert sessao.query(models.TaskRun).count() == 3


def test_estados_documentados_existem():
    """Os estados do briefing: pendente, em execução, sucesso, falha, cancelada
    (+ bloco/interrompida/ignorada necessários à recuperação)."""
    assert {'pendente', 'em_execucao', 'sucesso', 'falha',
            'cancelada'} <= set(models.ESTADOS_EXECUCAO)


def test_reclamar_pedido_e_atomico(uri):
    models.criar_esquema(uri)
    with models.obter_sessao(uri) as sessao:
        pedido = models.criar_pedido(sessao, task_id='t_manual',
                                     agora=models.agora())
        sessao.commit()
        pedido_id = pedido.id

    with models.obter_sessao(uri) as sessao:
        reclamado = models.reclamar_pedido(
            sessao, pedido_id=pedido_id, worker_id='worker-a',
            lease_s=60, agora=models.agora())
        sessao.commit()
        assert reclamado is not None
        assert reclamado.estado == 'reclamado'
        assert reclamado.worker_id == 'worker-a'
        assert reclamado.tentativas == 1
        assert reclamado.lease_expira_em > models.agora()

    # Segunda tentativa (outro worker) — já não pode reclamar
    with models.obter_sessao(uri) as sessao:
        assert models.reclamar_pedido(
            sessao, pedido_id=pedido_id, worker_id='worker-b',
            lease_s=60, agora=models.agora()) is None


def test_reclamar_pedido_inexistente_devolve_none(sessao):
    assert models.reclamar_pedido(
        sessao, pedido_id=999, worker_id='w', lease_s=60,
        agora=models.agora()) is None


def test_recuperar_pedidos_reenfileira_lease_expirada(uri):
    models.criar_esquema(uri)
    agora = models.agora()
    with models.obter_sessao(uri) as sessao:
        pedido = models.criar_pedido(sessao, task_id='t_manual', agora=agora)
        sessao.commit()
        models.reclamar_pedido(sessao, pedido_id=pedido.id, worker_id='w',
                               lease_s=0, agora=agora)
        sessao.commit()

    with models.obter_sessao(uri) as sessao:
        resultado = models.recuperar_pedidos(sessao, agora=models.agora(),
                                             tentativas_max=3)
        sessao.commit()

    assert resultado == {'reenfileirados': 1, 'abandonados': 0}
    with models.obter_sessao(uri) as sessao:
        actual = sessao.get(models.TaskPedido, pedido.id)
        assert actual.estado == 'pendente'
        assert actual.tentativas == 1
        assert 'lease expirada' in actual.erro


def test_recuperar_pedidos_abandona_com_tentativas_esgotadas(uri):
    models.criar_esquema(uri)
    agora = models.agora()
    with models.obter_sessao(uri) as sessao:
        pedido = models.criar_pedido(sessao, task_id='t_manual', agora=agora)
        sessao.commit()
        models.reclamar_pedido(sessao, pedido_id=pedido.id, worker_id='w',
                               lease_s=0, agora=agora)
        # Simula 3 reclamações já usadas
        sessao.get(models.TaskPedido, pedido.id).tentativas = 3
        sessao.commit()

    with models.obter_sessao(uri) as sessao:
        resultado = models.recuperar_pedidos(sessao, agora=models.agora(),
                                             tentativas_max=3)
        sessao.commit()

    assert resultado == {'reenfileirados': 0, 'abandonados': 1}
    with models.obter_sessao(uri) as sessao:
        actual = sessao.get(models.TaskPedido, pedido.id)
        assert actual.estado == 'abandonado'
        assert 'tentativas' in actual.erro


def test_recuperar_pedidos_ignora_lease_viva(uri):
    models.criar_esquema(uri)
    with models.obter_sessao(uri) as sessao:
        pedido = models.criar_pedido(sessao, task_id='t_manual',
                                     agora=models.agora())
        sessao.commit()
        models.reclamar_pedido(sessao, pedido_id=pedido.id, worker_id='w',
                               lease_s=600, agora=models.agora())
        sessao.commit()

    with models.obter_sessao(uri) as sessao:
        resultado = models.recuperar_pedidos(sessao, agora=models.agora(),
                                             tentativas_max=3)
        sessao.commit()

    assert resultado == {'reenfileirados': 0, 'abandonados': 0}


def test_reconciliar_execucoes_orfas(sessao):
    """Reconciliação segura: apenas execuções com processo terminado
    são marcadas; sem reserva/identidade, nada se altera."""
    # Cenário 1: TaskRun em_execucao SEM reserva → permanece inalterada.
    run_sem_reserva = models.TaskRun(
        task_id='t_sem_reserva', estado='em_execucao',
        origem='auto', inicio=models.agora(), tentativas=1)
    sessao.add(run_sem_reserva)

    # Cenário 2: TaskRun em_execucao COM reserva + processo terminado →
    # interrompida e reserva libertada.
    run_com_reserva = models.TaskRun(
        task_id='t_com_reserva', estado='em_execucao',
        origem='auto', inicio=models.agora(), tentativas=1)
    sessao.add(run_com_reserva)
    sessao.add(models.TaskQueue(
        task_id='t_com_reserva', autorizacao='autorizada',
        estado_operacional='em_execucao', reserva_versao=1,
        reservado_por='worker-antigo', reservado_por_pid=1234,
        reservado_por_boot_id='boot-antigo',
        reservado_por_starttime_ticks=1000,
        reservado_por_starttime_hz=100,
        reservado_por_pid_namespace='ns-antigo',
        reservado_por_container_id='ctr-antigo',
        reserva_expira_em=models.agora()))
    sessao.commit()

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO):
        total = models.reconciliar_execucoes(sessao, agora=models.agora())
    sessao.commit()

    assert total == 1  # apenas a com reserva + processo terminado

    sessao.refresh(run_sem_reserva)
    assert run_sem_reserva.estado == 'em_execucao'  # inalterada

    sessao.refresh(run_com_reserva)
    assert run_com_reserva.estado == 'interrompida'
    assert run_com_reserva.fim is not None
    assert 'reconciliação segura' in (run_com_reserva.erro or '')

    # Reserva libertada.
    fila = sessao.get(models.TaskQueue, 't_com_reserva')
    assert fila.estado_operacional == 'ocioso'
    assert all(getattr(fila, c) is None for c in models._CAMPOS_RESERVA)

    # Segunda chamada não repete o trabalho.
    assert models.reconciliar_execucoes(sessao, agora=models.agora()) == 0


def test_guardar_e_ler_config(sessao):
    models.guardar_config(
        sessao, task_id='t_config',
        agendamento='{"tipo": "diario", "parametros": {"hora": 7, "minuto": 0}}',
        activa=False, agora=models.agora())
    sessao.commit()

    config = models.obter_config(sessao, 't_config')
    assert config.activa is False
    assert '"tipo": "diario"' in config.agendamento

    # Upsert: segunda gravação actualiza em vez de duplicar
    models.guardar_config(sessao, task_id='t_config', activa=True,
                          agendamento=None, agora=models.agora())
    sessao.commit()
    assert sessao.query(models.TaskConfig).filter_by(
        task_id='t_config').count() == 1
    assert models.obter_config(sessao, 't_config').activa is True


def test_obter_config_inexistente_devolve_none(sessao):
    assert models.obter_config(sessao, 't_inexistente') is None


def test_heartbeat_regista_e_actualiza(sessao):
    models.registar_heartbeat(sessao, worker_id='worker-1',
                              agora=models.agora())
    sessao.commit()
    primeira = models.obter_heartbeat(sessao, 'worker-1')
    assert primeira is not None

    models.registar_heartbeat(sessao, worker_id='worker-1',
                              agora=models.agora())
    sessao.commit()
    assert sessao.query(models.Heartbeat).count() == 1


def test_uri_de_teste_e_memoria():
    """A config de testes usa memória (nunca toca em instance/)."""
    from config import config
    assert ':memory:' in config['testing'].TASKS_DATABASE_URI
    assert ':memory:' in models.uri_padrao()
    # O caminho em memória também funciona (engine única, pool estático)
    models.criar_esquema()
    with models.obter_sessao() as sessao:
        run = models.reservar_execucao(
            sessao, task_id='t_mem', chave='c1', agora=models.agora())
        sessao.commit()
        assert run is not None


def test_unicidade_do_indice_de_chave(uri):
    """A restrição única (task_id, chave) existe no esquema."""
    models.criar_esquema(uri)
    constraints = inspect(models.obter_engine(uri)).get_unique_constraints(
        'task_execution')
    assert any(set(c['column_names']) == {'task_id', 'chave_idempotencia'}
               for c in constraints)


def test_integridade_sem_sessao_a_abandonar(sessao):
    """As operações de reserva usam a sessão do chamador e são commitadas por ele."""
    run = models.criar_execucao(sessao, task_id='t_criada', origem='manual',
                                agora=models.agora())
    sessao.commit()
    assert run.estado == 'pendente'
    assert run.origem == 'manual'
