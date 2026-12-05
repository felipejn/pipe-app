"""Pedidos manuais: claim atómico, execução responsável e recuperação.

O pedido nasce na aplicação web (`pendente`), é reclamado atomicamente pelo
worker (`reclamado`), ligado à execução que o processou (`execucao_id`) e
termina em `processado`/`falhou`. Leases expiradas são recuperados:
reenfileirados até 3 tentativas, depois `abandonado`.
"""
import threading
from datetime import timedelta

import pytest

from app.tasks import models, registry
from app.tasks.executor import Executor
from app.tasks.registry import task


@pytest.fixture(autouse=True)
def _registo_limpo(monkeypatch):
    # A fila só pode encaminhar pedidos nos testes que simulam o worker armado.
    monkeypatch.setenv('PIPE_TASKS_ARMADO', '1')
    registry.limpar_registo()
    yield
    registry.limpar_registo()


@pytest.fixture
def uri(tmp_path):
    models.limpar_cache()
    u = f'sqlite:///{tmp_path}/pedidos.db'
    models.criar_esquema(u)
    yield u
    models.limpar_cache()


def _criar_pedido(uri, task_id='t_manual'):
    with models.obter_sessao(uri) as sessao:
        pedido = models.criar_pedido(sessao, task_id=task_id,
                                     agora=models.agora())
        sessao.commit()
        return pedido.id


def _ler_pedido(uri, pedido_id):
    with models.obter_sessao(uri) as sessao:
        return sessao.get(models.TaskPedido, pedido_id)


def test_pedido_manual_executa_e_liga_a_execucao(uri):
    @task(id='t_manual', nome='Manual', categoria='sistema', timeout_s=5)
    def t_manual():
        return 'ok'

    pedido_id = _criar_pedido(uri)
    executor = Executor(uri)
    r = executor.executar_pedido(pedido_id)

    assert r is not None
    assert r.estado == 'sucesso'

    pedido = _ler_pedido(uri, pedido_id)
    assert pedido.estado == 'processado'
    assert pedido.execucao_id == r.execucao_id
    assert pedido.worker_id == executor.worker_id
    assert pedido.tentativas == 1
    assert pedido.lease_expira_em is None
    assert pedido.erro is None

    # A execução é identificada como manual e aponta para o pedido
    with models.obter_sessao(uri) as sessao:
        run = sessao.get(models.TaskRun, r.execucao_id)
    assert run.origem == 'manual'
    assert run.pedido_id == pedido_id
    assert run.chave_idempotencia == f'pedido:{pedido_id}:1'


def test_pedido_de_tarefa_desconhecida_fica_falhou(uri):
    pedido_id = _criar_pedido(uri, task_id='t_nao_existe')
    executor = Executor(uri)

    r = executor.executar_pedido(pedido_id)

    assert r is not None
    assert r.estado == 'falha'
    pedido = _ler_pedido(uri, pedido_id)
    assert pedido.estado == 'falhou'
    assert 'desconhecida' in pedido.erro


def test_pedido_ja_reclamado_nao_e_reclamado_novamente(uri):
    @task(id='t_manual', nome='Manual')
    def t_manual():
        pass

    pedido_id = _criar_pedido(uri)
    with models.obter_sessao(uri) as sessao:
        primeiro = models.reclamar_pedido(
            sessao, pedido_id=pedido_id, worker_id='outro-worker',
            lease_s=600, agora=models.agora())
        sessao.commit()
    assert primeiro is not None

    executor = Executor(uri)
    assert executor.executar_pedido(pedido_id) is None


def test_pedido_inexistente_devolve_none(uri):
    executor = Executor(uri)
    assert executor.executar_pedido(99999) is None


def test_falha_do_corpo_marcada_no_pedido(uri):
    @task(id='t_quebra', nome='Quebra', categoria='sistema')
    def t_quebra():
        raise OSError('disco cheio')

    pedido_id = _criar_pedido(uri, task_id='t_quebra')
    executor = Executor(uri)
    r = executor.executar_pedido(pedido_id)

    assert r.estado == 'falha'
    pedido = _ler_pedido(uri, pedido_id)
    assert pedido.estado == 'falhou'
    assert 'disco cheio' in pedido.erro
    assert pedido.execucao_id == r.execucao_id


def test_lease_expirada_e_reenfileirada_e_executada(uri):
    """Recuperação de pedidos abandonados: reenfileira e volta a correr."""
    @task(id='t_manual', nome='Manual', categoria='sistema')
    def t_manual():
        return 'ok'

    pedido_id = _criar_pedido(uri)
    # Worker morre: pedido reclamado com lease já expirada
    with models.obter_sessao(uri) as sessao:
        models.reclamar_pedido(sessao, pedido_id=pedido_id,
                               worker_id='morto', lease_s=0,
                               agora=models.agora())
        sessao.commit()

    executor = Executor(uri)
    recuperacao = executor.recuperar_pedidos(tentativas_max=3)
    assert recuperacao == {'reenfileirados': 1, 'abandonados': 0}
    assert _ler_pedido(uri, pedido_id).estado == 'pendente'

    # Nova execução: 2.ª tentativa, nova chave e histórico ligado
    r = executor.executar_pedido(pedido_id)
    assert r.estado == 'sucesso'
    pedido = _ler_pedido(uri, pedido_id)
    assert pedido.estado == 'processado'
    assert pedido.tentativas == 2
    with models.obter_sessao(uri) as sessao:
        run = sessao.get(models.TaskRun, r.execucao_id)
    assert run.chave_idempotencia == f'pedido:{pedido_id}:2'


def test_lease_expirada_com_tentativas_esgotadas_abandona(uri):
    @task(id='t_manual', nome='Manual')
    def t_manual():
        pass

    pedido_id = _criar_pedido(uri)
    with models.obter_sessao(uri) as sessao:
        models.reclamar_pedido(sessao, pedido_id=pedido_id,
                               worker_id='morto', lease_s=0,
                               agora=models.agora())
        sessao.get(models.TaskPedido, pedido_id).tentativas = 3
        sessao.commit()

    executor = Executor(uri)
    recuperacao = executor.recuperar_pedidos(tentativas_max=3)

    assert recuperacao == {'reenfileirados': 0, 'abandonados': 1}
    pedido = _ler_pedido(uri, pedido_id)
    assert pedido.estado == 'abandonado'
    assert 'tentativas' in pedido.erro

    # Abandonado nunca mais é reclamado
    assert executor.executar_pedido(pedido_id) is None


def test_lease_viva_nao_e_recuperada(uri):
    pedido_id = _criar_pedido(uri)
    with models.obter_sessao(uri) as sessao:
        models.reclamar_pedido(sessao, pedido_id=pedido_id,
                               worker_id='activo', lease_s=600,
                               agora=models.agora())
        sessao.commit()

    executor = Executor(uri)
    assert executor.recuperar_pedidos() == {'reenfileirados': 0,
                                            'abandonados': 0}
    assert _ler_pedido(uri, pedido_id).estado == 'reclamado'


def test_lease_do_pedido_cobre_a_execucao_completa(uri):
    """A lease cobre todas as tentativas para a recuperação não disparar
    enquanto o worker ainda está a processar."""
    @task(id='t_lenta', nome='Lenta', categoria='sistema', timeout_s=0.3,
          tentativas_max=2)
    def t_lenta():
        import time
        time.sleep(0.1)
        return 'ok'

    pedido_id = _criar_pedido(uri, task_id='t_lenta')
    executor = Executor(uri, janela_espera=1.0)
    r = executor.executar_pedido(pedido_id)

    assert r.estado == 'sucesso'
    pedido = _ler_pedido(uri, pedido_id)
    # Lease limpa ao concluir — nada a recuperar
    assert pedido.lease_expira_em is None
    with models.obter_sessao(uri) as sessao:
        assert models.recuperar_pedidos(sessao, agora=models.agora()) == {
            'reenfileirados': 0, 'abandonados': 0}


def test_pedido_concorrente_só_um_ganha(uri):
    """Dois pedidos iguais ao mesmo tempo: atomicidade do claim."""
    @task(id='t_manual', nome='Manual', timeout_s=5)
    def t_manual():
        import time
        time.sleep(0.2)
        return 'ok'

    pedido_id = _criar_pedido(uri)
    executor = Executor(uri, janela_espera=0.05)
    resultados = []
    barrier = threading.Barrier(2)

    def correr(worker):
        barrier.wait()
        # Reclamação directa: dois workers disputam o mesmo pedido
        with models.obter_sessao(uri) as sessao:
            ganho = models.reclamar_pedido(
                sessao, pedido_id=pedido_id, worker_id=worker,
                lease_s=60, agora=models.agora())
            sessao.commit()
            resultados.append((worker, ganho is not None))

    threads = [threading.Thread(target=correr, args=(f'w{n}',))
               for n in (1, 2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)

    assert sorted(r for _, r in resultados) == [False, True]


def test_estado_do_pedido_no_pedido_inalistado(uri):
    """Um pedido nunca reclamado mantém-se `pendente` e sem execução."""
    pedido_id = _criar_pedido(uri)
    pedido = _ler_pedido(uri, pedido_id)
    assert pedido.estado == 'pendente'
    assert pedido.execucao_id is None
    assert pedido.tentativas == 0
