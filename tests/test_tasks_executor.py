"""Executor das tarefas: tentativas, timeout sem sobreposição e histórico.

Regras centrais da Etapa 1:
- A chave de idempotência é reservada (e commitada) ANTES do corpo correr.
- Um timeout NUNCA permite iniciar retry enquanto a thread da tentativa
  anterior ainda estiver activa — nesse caso a execução fica `bloqueada`.
- Falhas de uma tarefa nunca bloqueiam as restantes (lock por tarefa).
"""
import threading
import time

import pytest
from sqlalchemy import select

from app.tasks import models, registry
from app.tasks.executor import Executor
from app.tasks.registry import task


@pytest.fixture(autouse=True)
def _registo_limpo(monkeypatch):
    # Estes testes validam o executor em cenário autorizado; os testes da
    # barreira de segurança fixam o modo desarmado explicitamente.
    monkeypatch.setenv('PIPE_TASKS_ARMADO', '1')
    registry.limpar_registo()
    yield
    registry.limpar_registo()


@pytest.fixture
def uri(tmp_path):
    models.limpar_cache()
    u = f'sqlite:///{tmp_path}/executor.db'
    models.criar_esquema(u)
    yield u
    models.limpar_cache()


def _ler_run(uri, run_id):
    with models.obter_sessao(uri) as sessao:
        return sessao.get(models.TaskRun, run_id)


def _runs(uri, task_id):
    with models.obter_sessao(uri) as sessao:
        return sessao.execute(
            select(models.TaskRun).where(
                models.TaskRun.task_id == task_id)).scalars().all()


def test_execucao_bem_sucedida_regista_sucesso(uri):
    chamadas = []

    @task(id='t_ok', nome='Tarefa OK', timeout_s=5)
    def t_ok():
        chamadas.append(1)
        return 'feito'

    executor = Executor(uri)
    r = executor.executar('t_ok')

    assert r.estado == 'sucesso'
    assert r.mensagem == 'feito'
    assert r.tentativas == 1
    assert chamadas == [1]

    run = _ler_run(uri, r.execucao_id)
    assert run.estado == 'sucesso'
    assert run.origem == 'auto'
    assert run.fim is not None
    assert run.duracao_ms is not None and run.duracao_ms >= 0
    assert run.mensagem == 'feito'
    assert run.erro is None


def test_falha_regista_erro_e_nao_repete_por_omissao(uri):
    chamadas = []

    @task(id='t_falha', nome='Tarefa Falha')
    def t_falha():
        chamadas.append(1)
        raise RuntimeError('Explodi')

    executor = Executor(uri)
    r = executor.executar('t_falha')

    assert r.estado == 'falha'
    assert 'Explodi' in r.erro
    assert r.tentativas == 1
    assert chamadas == [1]

    run = _ler_run(uri, r.execucao_id)
    assert run.estado == 'falha'
    assert 'Explodi' in run.erro
    assert run.fim is not None


def test_tentativas_repetem_ate_o_sucesso(uri):
    chamadas = []

    @task(id='t_retry', nome='Retry', tentativas_max=3)
    def t_retry():
        chamadas.append(1)
        if len(chamadas) == 1:
            raise ValueError('falha transitória')
        return 'ok'

    executor = Executor(uri)
    r = executor.executar('t_retry')

    assert r.estado == 'sucesso'
    assert r.tentativas == 2
    assert len(chamadas) == 2

    run = _ler_run(uri, r.execucao_id)
    assert run.estado == 'sucesso'
    assert run.tentativas == 2


def test_timeout_nao_inicia_retry_com_a_tentativa_activa(uri):
    """REGRA 1: timeout + thread viva → sem retry, estado `bloqueada`."""
    libertar = threading.Event()
    chamadas = []

    @task(id='t_lenta', nome='Lenta', timeout_s=0.1, tentativas_max=3)
    def t_lenta():
        chamadas.append(1)
        libertar.wait(5)

    executor = Executor(uri, janela_espera=0.05)
    r = executor.executar('t_lenta')
    libertar.set()  # liberta a thread presa para o teste terminar limpo

    assert r.estado == 'bloqueada'
    assert r.tentativas == 1
    assert chamadas == [1], 'não pode haver retry com a tentativa activa'
    assert 'activa' in r.erro

    run = _ler_run(uri, r.execucao_id)
    assert run.estado == 'bloqueada'
    assert 'activa' in run.erro


def test_timeout_com_thread_terminada_permitte_retry(uri):
    """Se a thread termina dentro da janela de graça, o retry é permitido."""
    chamadas = []

    @task(id='t_devagar', nome='Devagar', timeout_s=0.1, tentativas_max=2)
    def t_devagar():
        chamadas.append(1)
        if len(chamadas) == 1:
            time.sleep(0.4)   # excede o timeout mas termina na janela
        return 'ok'

    executor = Executor(uri, janela_espera=1.5)
    r = executor.executar('t_devagar')

    assert r.estado == 'sucesso'
    assert r.tentativas == 2
    assert len(chamadas) == 2


def test_timeout_na_ultima_tentativa_e_falha(uri):
    libertar = threading.Event()

    @task(id='t_sem_retry', nome='Sem retry', timeout_s=0.1,
          tentativas_max=1)
    def t_sem_retry():
        libertar.wait(5)

    executor = Executor(uri, janela_espera=0.05)
    r = executor.executar('t_sem_retry')
    libertar.set()

    assert r.estado == 'falha'
    assert 'timeout' in r.erro
    assert r.tentativas == 1


def test_execucoes_simultaneas_da_mesma_tarefa_sao_bloqueadas(uri):
    comecou = threading.Event()
    libertar = threading.Event()

    @task(id='t_bloqueio', nome='Bloqueio', timeout_s=10)
    def t_bloqueio():
        comecou.set()
        libertar.wait(5)
        return 'ok'

    executor = Executor(uri, janela_espera=0.05)
    resultados = {}

    def correr():
        resultados['principal'] = executor.executar('t_bloqueio')

    thread = threading.Thread(target=correr)
    thread.start()
    assert comecou.wait(3)

    # Mesma instância, mesma tarefa: tem de ser recusada de imediato
    r2 = executor.executar('t_bloqueio')
    assert r2.estado == 'bloqueada'
    assert 'activa' in r2.erro

    libertar.set()
    thread.join(5)
    assert resultados['principal'].estado == 'sucesso'


def test_tarefas_distintas_nao_se_bloqueiam_entre_si(uri):
    comecou = threading.Event()
    libertar = threading.Event()

    @task(id='t_bloq_a', nome='A bloqueada', timeout_s=10)
    def t_bloq_a():
        comecou.set()
        libertar.wait(5)
        return 'a-ok'

    @task(id='t_livre_b', nome='B livre')
    def t_livre_b():
        return 'b-ok'

    executor = Executor(uri, janela_espera=0.05)
    resultados = {}

    def correr_a():
        resultados['a'] = executor.executar('t_bloq_a')

    thread = threading.Thread(target=correr_a)
    thread.start()
    assert comecou.wait(3)

    # A tarefa A está activa; B tem de correr sem problemas
    r_b = executor.executar('t_livre_b')
    assert r_b.estado == 'sucesso'
    assert r_b.mensagem == 'b-ok'

    libertar.set()
    thread.join(5)
    assert resultados['a'].estado == 'sucesso'


def test_reserva_da_chave_ocorre_antes_do_corpo(uri):
    """REGRA 3: o corpo vê a chave já reservada e commitada (outra sessão)."""
    estados_vistos = []

    @task(id='t_ver_reserva', nome='Vê reserva')
    def t_ver_reserva():
        with models.obter_sessao(uri) as sessao:
            run = sessao.execute(
                select(models.TaskRun).where(
                    models.TaskRun.task_id == 't_ver_reserva',
                    models.TaskRun.chave_idempotencia == '2026-12-01')
            ).scalar_one()
            estados_vistos.append(run.estado)

    executor = Executor(uri)
    r = executor.executar('t_ver_reserva', chave='2026-12-01')

    assert r.estado == 'sucesso'
    assert estados_vistos == ['em_execucao'], (
        'o corpo só pode correr depois da reserva commitada')


def test_segunda_execucao_com_a_mesma_chave_e_ignorada(uri):
    chamadas = []

    @task(id='t_um_vez', nome='Só uma vez')
    def t_um_vez():
        chamadas.append(1)

    executor = Executor(uri)
    r1 = executor.executar('t_um_vez', chave='2026-12-01')
    r2 = executor.executar('t_um_vez', chave='2026-12-01')

    assert r1.estado == 'sucesso'
    assert r2.estado == 'ignorada'
    assert r2.execucao_id is None
    assert 'reservada' in r2.erro
    assert len(chamadas) == 1
    assert len(_runs(uri, 't_um_vez')) == 1


def test_execucoes_sem_chave_nao_colidem(uri):
    chamadas = []

    @task(id='t_sem_chave', nome='Sem chave')
    def t_sem_chave():
        chamadas.append(1)

    executor = Executor(uri)
    r1 = executor.executar('t_sem_chave')
    r2 = executor.executar('t_sem_chave')

    assert r1.estado == 'sucesso' and r2.estado == 'sucesso'
    assert len(_runs(uri, 't_sem_chave')) == 2
    assert len(chamadas) == 2


def test_origem_manual_fica_registada(uri):
    @task(id='t_manual', nome='Manual')
    def t_manual():
        return 'ok'

    executor = Executor(uri)
    r = executor.executar('t_manual', origem='manual')

    assert r.estado == 'sucesso'
    assert _ler_run(uri, r.execucao_id).origem == 'manual'


def test_reconciliar_orfaos_no_arranque(uri):
    """Um processo morto não deixa a tarefa «ocupada» para sempre."""
    with models.obter_sessao(uri) as sessao:
        orfa = models.criar_execucao(
            sessao, task_id='t_orfa', estado='em_execucao',
            origem='auto', agora=models.agora())
        sessao.commit()
        orfa_id = orfa.id

    executor = Executor(uri)
    assert executor.reconciliar_orfaos() == 1

    run = _ler_run(uri, orfa_id)
    assert run.estado == 'interrompida'
    assert run.fim is not None
    # Segunda arranque não repete
    assert executor.reconciliar_orfaos() == 0


def test_task_desconhecida_levanta_erro_registo(uri):
    executor = Executor(uri)
    with pytest.raises(registry.ErroRegisto):
        executor.executar('t_nao_existe')


# ── Barreira de segurança: PIPE_TASKS_ARMADO=0 ─────────────────────────────


def test_categoria_sistema_executa_desarmado(uri, monkeypatch):
    """Com PIPE_TASKS_ARMADO=0, uma tarefa categoria sistema e executada."""
    monkeypatch.setenv('PIPE_TASKS_ARMADO', '0')
    chamadas = []

    @task(id='t_sistema', nome='Sistema', categoria='sistema')
    def t_sistema():
        chamadas.append(1)
        return 'feito'

    executor = Executor(uri)
    r = executor.executar('t_sistema')

    assert r.estado == 'sucesso'
    assert r.mensagem == 'feito'
    assert chamadas == [1]


def test_categoria_negocio_ignorada_desarmado(uri, monkeypatch):
    """Com PIPE_TASKS_ARMADO=0, uma tarefa categoria negocio e ignorada."""
    monkeypatch.setenv('PIPE_TASKS_ARMADO', '0')
    chamadas = []

    @task(id='t_negocio', nome='Negocio', categoria='negocio')
    def t_negocio():
        chamadas.append(1)
        return 'feito'

    executor = Executor(uri)
    r = executor.executar('t_negocio')

    assert r.estado == 'ignorada'
    assert chamadas == []
    assert 'bloqueada' in r.erro


def test_categoria_notificacoes_ignorada_desarmado(uri, monkeypatch):
    """Com PIPE_TASKS_ARMADO=0, uma tarefa categoria notificacoes e ignorada."""
    monkeypatch.setenv('PIPE_TASKS_ARMADO', '0')
    chamadas = []

    @task(id='t_notif', nome='Notificacoes', categoria='notificacoes')
    def t_notif():
        chamadas.append(1)
        return 'feito'

    executor = Executor(uri)
    r = executor.executar('t_notif')

    assert r.estado == 'ignorada'
    assert chamadas == []
    assert 'bloqueada' in r.erro


def test_todas_categorias_executam_armado(uri, monkeypatch):
    """Com PIPE_TASKS_ARMADO=1, sistema, negocio e notificacoes executam."""
    monkeypatch.setenv('PIPE_TASKS_ARMADO', '1')
    chamadas = []

    @task(id='t_sistema_a', nome='Sistema', categoria='sistema')
    def t_sistema_a():
        chamadas.append(('sistema',))
        return 'ok'

    @task(id='t_negocio_a', nome='Negocio', categoria='negocio')
    def t_negocio_a():
        chamadas.append(('negocio',))
        return 'ok'

    @task(id='t_notif_a', nome='Notificacoes', categoria='notificacoes')
    def t_notif_a():
        chamadas.append(('notificacoes',))
        return 'ok'

    executor = Executor(uri)
    assert executor.executar('t_sistema_a').estado == 'sucesso'
    assert executor.executar('t_negocio_a').estado == 'sucesso'
    assert executor.executar('t_notif_a').estado == 'sucesso'
    assert len(chamadas) == 3


def test_tarefa_desconhecida_continua_erro_desarmado(uri, monkeypatch):
    """Tarefa desconhecida levanta ErroRegisto mesmo com PIPE_TASKS_ARMADO=0."""
    monkeypatch.setenv('PIPE_TASKS_ARMADO', '0')
    executor = Executor(uri)
    with pytest.raises(registry.ErroRegisto):
        executor.executar('t_nao_existe')


def test_lock_continua_funcionar_desarmado(uri, monkeypatch):
    """Lock por tarefa continua a funcionar com PIPE_TASKS_ARMADO=0."""
    monkeypatch.setenv('PIPE_TASKS_ARMADO', '0')
    comecou = threading.Event()
    libertar = threading.Event()

    @task(id='t_lock', nome='Lock', categoria='sistema', timeout_s=10)
    def t_lock():
        comecou.set()
        libertar.wait(5)
        return 'ok'

    executor = Executor(uri, janela_espera=0.05)
    resultados = {}

    def correr():
        resultados['principal'] = executor.executar('t_lock')

    thread = threading.Thread(target=correr)
    thread.start()
    assert comecou.wait(3)

    # Mesma tarefa activa: bloqueada
    r2 = executor.executar('t_lock')
    assert r2.estado == 'bloqueada'
    assert 'activa' in r2.erro

    libertar.set()
    thread.join(5)
    assert resultados['principal'].estado == 'sucesso'
