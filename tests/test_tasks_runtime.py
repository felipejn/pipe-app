"""Infra-estrutura da Etapa 2 sempre isolada da BD funcional."""
import threading
import os
import time

import pytest

from app import create_app
from app.tasks import models, registry
from app.tasks.executor import Executor
from app.tasks.registry import task


@pytest.fixture
def runtime(tmp_path):
    app = create_app('testing')
    uri = f'sqlite:///{tmp_path}/tasks.db'
    app.config['TASKS_DATABASE_URI'] = uri
    app.config['PIPE_TASKS_ARMADO'] = '0'
    models.limpar_cache()
    models.criar_esquema(uri)
    registry.limpar_registo()
    yield app, uri
    registry.limpar_registo()
    models.limpar_cache()


def _criar_pedido(uri, task_id='teste'):
    with models.obter_sessao(uri) as sessao:
        pedido = models.criar_pedido(sessao, task_id=task_id)
        sessao.commit()
        return pedido.id


def test_executor_bloqueia_execucao_com_app_desarmada(runtime):
    app, uri = runtime
    chamadas = []

    @task(id='teste', nome='Teste')
    def executar():
        chamadas.append(True)

    with app.app_context():
        resultado = Executor(uri).executar('teste')

    assert resultado.estado == 'ignorada'
    assert chamadas == []
    with models.obter_sessao(uri) as sessao:
        assert sessao.query(models.TaskRun).count() == 0


def test_pedido_manual_permanece_pendente_desarmado(runtime):
    app, uri = runtime
    chamadas = []

    @task(id='teste', nome='Teste')
    def executar():
        chamadas.append(True)

    pedido_id = _criar_pedido(uri)
    with app.app_context():
        resultado = Executor(uri).executar_pedido(pedido_id)

    assert resultado is None
    assert chamadas == []
    with models.obter_sessao(uri) as sessao:
        pedido = sessao.get(models.TaskPedido, pedido_id)
        assert pedido.estado == 'pendente'
        assert pedido.tentativas == 0


def test_pedido_bloqueado_por_concorrencia_volta_a_pendente(runtime):
    app, uri = runtime
    app.config['PIPE_TASKS_ARMADO'] = '1'

    @task(id='teste', nome='Teste')
    def executar():
        raise AssertionError('a execução concorrente não deve correr')

    executor = Executor(uri)
    pedido_id = _criar_pedido(uri)
    lock = executor._lock_da_tarefa('teste')
    lock.acquire()
    try:
        with app.app_context():
            resultado = executor.executar_pedido(pedido_id)
    finally:
        lock.release()

    assert resultado.estado == 'bloqueada'
    with models.obter_sessao(uri) as sessao:
        pedido = sessao.get(models.TaskPedido, pedido_id)
        assert pedido.estado == 'pendente'
        assert pedido.tentativas == 0
        assert pedido.lease_expira_em is None
        assert pedido.worker_id is None


def test_scheduler_regista_agendamentos_com_fuso_lisboa(runtime):
    from app.tasks.scheduler import SchedulerTarefas
    from app.tasks.schedules import diario

    app, uri = runtime

    @task(id='diaria', nome='Diária', agendamento=diario(7, 30))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    with app.app_context():
        scheduler = SchedulerTarefas(app, Executor(uri))
        scheduler.carregar()
        job = scheduler.scheduler.get_job('task:diaria')
        assert job is not None
        assert str(job.trigger.timezone) == 'Europe/Lisbon'
        assert job.coalesce is True
        assert job.max_instances == 1
        assert job.misfire_grace_time == 60
        scheduler.encerrar()


def test_falha_no_arranque_do_scheduler_e_propaga(runtime):
    from unittest.mock import Mock

    from app.tasks.scheduler import SchedulerTarefas

    app, uri = runtime
    scheduler = SchedulerTarefas(app, Executor(uri))
    scheduler.scheduler.start = Mock(side_effect=RuntimeError('falha'))

    with pytest.raises(RuntimeError, match='Scheduler não iniciou'):
        scheduler.iniciar()

    assert not scheduler.ativo


def test_callback_do_scheduler_respeita_modo_desarmado(runtime):
    from app.tasks.scheduler import SchedulerTarefas

    app, uri = runtime
    chamadas = []

    @task(id='teste', nome='Teste')
    def executar():
        chamadas.append(True)

    with app.app_context():
        scheduler = SchedulerTarefas(app, Executor(uri))
        resultado = scheduler._executar('teste')

    assert resultado.estado == 'ignorada'
    assert chamadas == []
    with models.obter_sessao(uri) as sessao:
        assert sessao.query(models.TaskRun).count() == 0


def test_executor_preserva_contexto_flask_na_thread_da_tarefa(runtime):
    from flask import current_app

    app, uri = runtime
    app.config['PIPE_TASKS_ARMADO'] = '1'
    vistos = []

    @task(id='contexto_flask', nome='Contexto Flask', categoria='sistema')
    def executar():
        vistos.append(current_app.name)

    with app.app_context():
        resultado = Executor(uri).executar('contexto_flask')

    assert resultado.estado == 'sucesso'
    assert vistos == [app.name]


def test_polling_deixa_fila_intacta_quando_desarmado(runtime):
    from app.tasks.polling import PollerPedidos

    app, uri = runtime
    pedido_id = _criar_pedido(uri)
    with app.app_context():
        poller = PollerPedidos(app, Executor(uri), intervalo_s=0.01)
        assert poller.processar_pendentes() == 0

    with models.obter_sessao(uri) as sessao:
        assert sessao.get(models.TaskPedido, pedido_id).estado == 'pendente'


def test_polling_reclama_e_encaminha_pedido_quando_armado(runtime):
    from app.tasks.polling import PollerPedidos

    app, uri = runtime
    app.config['PIPE_TASKS_ARMADO'] = '1'
    chamadas = []

    @task(id='teste', nome='Teste', categoria='sistema')
    def executar():
        chamadas.append(True)
        return 'ok'

    pedido_id = _criar_pedido(uri)
    with app.app_context():
        poller = PollerPedidos(app, Executor(uri), intervalo_s=0.01)
        assert poller.processar_pendentes() == 1

    assert chamadas == [True]
    with models.obter_sessao(uri) as sessao:
        assert sessao.get(models.TaskPedido, pedido_id).estado == 'processado'


def test_encerramento_do_poller_espera_ciclo_activo(runtime):
    from app.tasks.polling import PollerPedidos
    from unittest.mock import call, patch

    app, uri = runtime
    _criar_pedido(uri)
    iniciou = threading.Event()
    libertar = threading.Event()

    class ExecutorBloqueado:
        @staticmethod
        def _armado():
            return True

        @staticmethod
        def recuperar_pedidos():
            return {'reenfileirados': 0, 'abandonados': 0}

        def executar_pedido(self, _pedido_id):
            iniciou.set()
            libertar.wait(timeout=2)
            return None

    poller = PollerPedidos(app, ExecutorBloqueado(), intervalo_s=0.01)
    poller.iniciar()
    assert iniciou.wait(timeout=1)
    with patch.object(poller._thread, 'join',
                      wraps=poller._thread.join) as join:
        encerramento = threading.Thread(target=poller.encerrar)
        encerramento.start()
        time.sleep(0.02)
        assert encerramento.is_alive()
        assert join.call_args == call()
        libertar.set()
        encerramento.join(timeout=1)
        assert not encerramento.is_alive()
    assert not poller.ativo


def test_poller_recupera_lease_expirada_apos_reinicio(runtime):
    from app.tasks.polling import PollerPedidos

    app, uri = runtime
    pedido_id = _criar_pedido(uri)
    with models.obter_sessao(uri) as sessao:
        models.reclamar_pedido(sessao, pedido_id=pedido_id,
                               worker_id='worker-antigo', lease_s=0)
        sessao.commit()
    app.config['PIPE_TASKS_ARMADO'] = '1'

    @task(id='teste', nome='Teste', categoria='sistema')
    def executar():
        return 'recuperado'

    with app.app_context():
        poller = PollerPedidos(app, Executor(uri), intervalo_s=0.01)
        poller.processar_pendentes()

    with models.obter_sessao(uri) as sessao:
        pedido = sessao.get(models.TaskPedido, pedido_id)
        assert pedido.estado == 'processado'
        assert pedido.tentativas == 2


def test_worker_actualiza_heartbeat_e_encerramento_e_controlado(runtime):
    from app.tasks.worker import WorkerTarefas

    app, uri = runtime
    app.config['PIPE_TASKS_ARMADO'] = '0'
    worker = WorkerTarefas(app=app, intervalo_polling_s=0.02,
                           intervalo_heartbeat_s=0.02)
    worker.inicializar(uri=uri)
    assert app.config['PIPE_TASKS_ARMADO'] == '0'
    with models.obter_sessao(uri) as sessao:
        anterior = models.obter_heartbeat(sessao, worker.worker_id)
        instante_anterior = anterior.atualizado_em
    worker.iniciar_servicos()
    time.sleep(0.06)
    worker.encerrar()

    with models.obter_sessao(uri) as sessao:
        batida = models.obter_heartbeat(sessao, worker.worker_id)
        assert batida is not None
        assert batida.atualizado_em is not None
        assert batida.atualizado_em > instante_anterior
    assert not worker.poller.ativo
    assert not worker.scheduler.ativo


def test_worker_encerra_poller_config_ao_terminar(runtime):
    """O worker arranca o PollerConfig e encerra-o antes do scheduler."""
    from app.tasks.worker import WorkerTarefas

    app, uri = runtime
    worker = WorkerTarefas(app=app, intervalo_polling_s=0.02,
                           intervalo_heartbeat_s=0.02, intervalo_config_s=0.02)
    worker.inicializar(uri=uri)
    worker.iniciar_servicos()
    time.sleep(0.06)
    assert worker.poller_config.ativo
    worker.encerrar()
    assert not worker.poller_config.ativo
    assert not worker.scheduler.ativo


def test_worker_respeita_armamento_do_ambiente(runtime, monkeypatch):
    """O worker cria a app via create_app() e respeita PIPE_TASKS_ARMADO do ambiente."""
    import os
    from app import create_app
    import app.tasks.worker as modulo_worker
    from app.tasks.worker import WorkerTarefas

    _, uri = runtime

    # O worker chama create_app() sem app injetada; create_app lê o ambiente
    # via config.py. Para simular, definimos o valor na app criada e o worker
    # deve preservá-lo sem sobrescrever.
    app_criada = create_app('testing')
    app_criada.config['TASKS_DATABASE_URI'] = uri
    app_criada.config['PIPE_TASKS_ARMADO'] = '1'
    monkeypatch.setattr(modulo_worker, 'create_app', lambda: app_criada)

    worker = WorkerTarefas()
    worker.inicializar(uri=uri)

    assert worker.app.config['PIPE_TASKS_ARMADO'] == '1'
    worker.encerrar()


def test_worker_nao_sobrescreve_app_injetada(runtime):
    """Quando a app é injetada, o worker não altera PIPE_TASKS_ARMADO."""
    from app.tasks.worker import WorkerTarefas

    app, uri = runtime
    app.config['PIPE_TASKS_ARMADO'] = '1'

    worker = WorkerTarefas(app=app)
    worker.inicializar(uri=uri)

    assert app.config['PIPE_TASKS_ARMADO'] == '1'
    worker.encerrar()


def test_armamento_variavel_ausente_valor_default_zero(monkeypatch):
    """Sem PIPE_TASKS_ARMADO no ambiente, create_app() usa o default '0'."""
    import os
    from app import create_app

    monkeypatch.delenv('PIPE_TASKS_ARMADO', raising=False)
    app = create_app('testing')
    assert app.config['PIPE_TASKS_ARMADO'] == '0'


def test_armamento_variavel_zero_desarmado(monkeypatch):
    """PIPE_TASKS_ARMADO='0' → worker desarmado."""
    import os
    from app import create_app

    monkeypatch.setenv('PIPE_TASKS_ARMADO', '0')
    app = create_app('testing')
    assert app.config['PIPE_TASKS_ARMADO'] == '0'


def test_armamento_variavel_um_armado(monkeypatch):
    """PIPE_TASKS_ARMADO='1' → executor reconhece como armado."""
    import os
    from app.tasks.executor import Executor

    monkeypatch.setenv('PIPE_TASKS_ARMADO', '1')
    assert Executor._armado() is True


def test_executor_recusa_execucao_desarmado(runtime):
    """Executor recusa executar quando PIPE_TASKS_ARMADO != '1'."""
    from app.tasks.registry import task

    app, uri = runtime

    @task(id='t_desarmado', nome='Desarmado')
    def executar():
        raise AssertionError('o corpo da tarefa não deve correr desarmado')

    executor = Executor(uri)
    r = executor.executar('t_desarmado')

    assert r.estado == 'ignorada'
    assert 'não está activo' in r.erro


@pytest.mark.parametrize('valor_invalido', ['2', 'true', '', '0', 'FALSE', 'sim'])
def test_executor_recusa_execucao_valor_invalido(monkeypatch, runtime, valor_invalido):
    """Qualquer valor diferente de '1' bloqueia a execução."""
    import os
    from app.tasks.registry import task

    app, uri = runtime
    monkeypatch.setenv('PIPE_TASKS_ARMADO', valor_invalido)

    @task(id='t_invalido', nome='Valor inválido')
    def executar():
        raise AssertionError('o corpo da tarefa não deve correr com valor inválido')

    executor = Executor(uri)
    r = executor.executar('t_invalido')

    assert r.estado == 'ignorada'
    assert 'não está activo' in r.erro
