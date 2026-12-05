"""Executor das tarefas: integração da autorização individual (Etapa 3).

Testes isolados com bases de dados temporárias (ficheiros em tmp_path) — nunca
tocam em instance/ nem em bases de dados de produção.
"""
import threading
import time
from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.tasks import models, registry
from app.tasks.executor import Executor
from app.tasks.process_identity import PROCESSO_TERMINADO
from app.tasks.reservation import ResultadoLiberacao
from app.tasks.registry import ErroRegisto, task
from app.tasks.authorization import (
    autorizar_tarefa,
    bloquear_tarefa,
    garante_registos_para_registry,
    suspender_tarefa,
)


@pytest.fixture(autouse=True)
def _isolar(monkeypatch):
    """Nenhum teste toca na BD real: cache limpo e registry vazio a cada teste.

    PIPE_TASKS_ARMADO=1 por omissão; testes da barreira global sobrescrevem
    explicitamente para '0' quando necessário.
    """
    monkeypatch.setenv('PIPE_TASKS_ARMADO', '1')
    models.limpar_cache()
    registry.limpar_registo()
    yield
    registry.limpar_registo()
    models.limpar_cache()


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


def _registar_tarefa(tarefa_id: str, nome: str = None,
                     categoria: str = ''):
    """Regista uma tarefa de teste no registry."""
    @task(id=tarefa_id, nome=nome or tarefa_id, categoria=categoria)
    def _corpo():
        return None
    return _corpo


def _configurar_tarefa(uri, task_id: str, categoria: str,
                       estado_autorizacao: str = 'bloqueada') -> None:
    """Garante registo em task_queue e define autorização para uma tarefa já
    registada no registry (via @task no próprio teste).

    estado_autorizacao: 'bloqueada', 'suspensa' ou 'autorizada'.
    """
    sessao = models.obter_sessao(uri)
    try:
        garante_registos_para_registry(sessao)
        if estado_autorizacao == 'autorizada':
            autorizar_tarefa(sessao, task_id, 'operador')
        elif estado_autorizacao == 'suspensa':
            autorizar_tarefa(sessao, task_id, 'operador')
            suspender_tarefa(sessao, task_id, 'operador')
        elif estado_autorizacao == 'bloqueada':
            autorizar_tarefa(sessao, task_id, 'operador')
            bloquear_tarefa(sessao, task_id, 'operador')
        sessao.commit()
    finally:
        sessao.close()


def _ler_autorizacao(uri, task_id: str) -> str:
    with models.obter_sessao(uri) as sessao:
        linha = sessao.get(models.TaskQueue, task_id)
        return linha.autorizacao if linha is not None else None


def _ler_estado_operacional(uri, task_id: str) -> str:
    with models.obter_sessao(uri) as sessao:
        linha = sessao.get(models.TaskQueue, task_id)
        return linha.estado_operacional if linha is not None else None


def _ler_reserva(uri, task_id: str):
    with models.obter_sessao(uri) as sessao:
        linha = sessao.get(models.TaskQueue, task_id)
        if linha is None:
            return None
        return {campo: getattr(linha, campo)
                for campo in models._CAMPOS_RESERVA}


def _criar_pedido(uri, task_id: str) -> int:
    sessao = models.obter_sessao(uri)
    try:
        pedido = models.criar_pedido(sessao, task_id=task_id, tipo='manual')
        sessao.commit()
        return pedido.id
    finally:
        sessao.close()


# ═════════════════════════════════════════════════════════════════════════════
# Testes existentes — mecânica do executor (categoria='sistema' para isolar
# a autorização individual e testar apenas retries, timeouts, locks, idempotência)
# ═════════════════════════════════════════════════════════════════════════════

def test_execucao_bem_sucedida_regista_sucesso(uri):
    chamadas = []

    @task(id='t_ok', nome='Tarefa OK', categoria='sistema', timeout_s=5)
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

    @task(id='t_falha', nome='Tarefa Falha', categoria='sistema')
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

    @task(id='t_retry', nome='Retry', categoria='sistema',
          tentativas_max=3)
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
    """REGRA 1: timeout + thread viva → sem retry, estado `bloqueada`.

    A TaskRun permanece `em_execucao` (sem fim/duracao_ms) enquanto a thread
    continua viva; a monitora (Bloco 2) finalizará o desfecho.
    """
    libertar = threading.Event()
    chamadas = []

    @task(id='t_lenta', nome='Lenta', categoria='sistema',
          timeout_s=0.1, tentativas_max=3)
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
    assert run.estado == 'em_execucao'
    assert run.fim is None
    assert run.duracao_ms is None


def test_timeout_com_thread_terminada_permitte_retry(uri):
    """Se a thread termina dentro da janela de graça, o retry é permitido."""
    chamadas = []

    @task(id='t_devagar', nome='Devagar', categoria='sistema',
          timeout_s=0.1, tentativas_max=2)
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
    """Timeout na última tentativa com thread viva → `bloqueada`.

    A TaskRun fica `em_execucao` (não finalizada) até a thread terminar.
    """
    libertar = threading.Event()

    @task(id='t_sem_retry', nome='Sem retry', categoria='sistema',
          timeout_s=0.1, tentativas_max=1)
    def t_sem_retry():
        libertar.wait(5)

    executor = Executor(uri, janela_espera=0.05)
    r = executor.executar('t_sem_retry')
    libertar.set()

    assert r.estado == 'bloqueada'
    assert 'timeout' in r.erro
    assert r.tentativas == 1

    run = _ler_run(uri, r.execucao_id)
    assert run.estado == 'em_execucao'
    assert run.fim is None
    assert run.duracao_ms is None


def test_execucoes_simultaneas_da_mesma_tarefa_sao_bloqueadas(uri):
    comecou = threading.Event()
    libertar = threading.Event()

    @task(id='t_bloqueio', nome='Bloqueio', categoria='sistema', timeout_s=10)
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

    @task(id='t_bloq_a', nome='A bloqueada', categoria='sistema', timeout_s=10)
    def t_bloq_a():
        comecou.set()
        libertar.wait(5)
        return 'a-ok'

    @task(id='t_livre_b', nome='B livre', categoria='sistema')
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

    @task(id='t_ver_reserva', nome='Vê reserva', categoria='sistema')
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

    @task(id='t_um_vez', nome='Só uma vez', categoria='sistema')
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

    @task(id='t_sem_chave', nome='Sem chave', categoria='sistema')
    def t_sem_chave():
        chamadas.append(1)

    executor = Executor(uri)
    r1 = executor.executar('t_sem_chave')
    r2 = executor.executar('t_sem_chave')

    assert r1.estado == 'sucesso' and r2.estado == 'sucesso'
    assert len(_runs(uri, 't_sem_chave')) == 2
    assert len(chamadas) == 2


def test_origem_manual_fica_registada(uri):
    @task(id='t_manual', nome='Manual', categoria='sistema')
    def t_manual():
        return 'ok'

    executor = Executor(uri)
    r = executor.executar('t_manual', origem='manual')

    assert r.estado == 'sucesso'
    assert _ler_run(uri, r.execucao_id).origem == 'manual'


def test_reconciliar_orfaos_no_arranque(uri):
    """Reconciliação segura no arranque: apenas execuções com processo
    terminado e reserva são tratadas; sem reserva, nada se altera."""
    with models.obter_sessao(uri) as sessao:
        # TaskRun em_execucao SEM reserva → permanece inalterada.
        orfa_sem_reserva = models.criar_execucao(
            sessao, task_id='t_orfa_sem_reserva', estado='em_execucao',
            origem='auto', agora=models.agora())
        # TaskRun em_execucao COM reserva + processo terminado → interrompida.
        orfa_com_reserva = models.criar_execucao(
            sessao, task_id='t_orfa_com_reserva', estado='em_execucao',
            origem='auto', agora=models.agora())
        sessao.add(models.TaskQueue(
            task_id='t_orfa_com_reserva', autorizacao='autorizada',
            estado_operacional='em_execucao', reserva_versao=1,
            reservado_por='worker-antigo', reservado_por_pid=1234,
            reservado_por_boot_id='boot-antigo',
            reservado_por_starttime_ticks=1000,
            reservado_por_starttime_hz=100,
            reservado_por_pid_namespace='ns-antigo',
            reservado_por_container_id='ctr-antigo',
            reserva_expira_em=models.agora()))
        sessao.commit()
        orfa_sem_id = orfa_sem_reserva.id
        orfa_com_id = orfa_com_reserva.id

    executor = Executor(uri)
    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO):
        assert executor.reconciliar_orfaos() == 1

    run_sem = _ler_run(uri, orfa_sem_id)
    assert run_sem.estado == 'em_execucao'  # inalterada (sem reserva)

    run_com = _ler_run(uri, orfa_com_id)
    assert run_com.estado == 'interrompida'
    assert run_com.fim is not None
    assert 'reconciliação segura' in (run_com.erro or '')

    # Segunda arranque não repete
    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO):
        assert executor.reconciliar_orfaos() == 0


def test_task_desconhecida_levanta_erro_registo(uri):
    executor = Executor(uri)
    with pytest.raises(ErroRegisto):
        executor.executar('t_nao_existe')


# ═════════════════════════════════════════════════════════════════════════════
# Barreira de segurança: PIPE_TASKS_ARMADO=0
# ═════════════════════════════════════════════════════════════════════════════

def test_categoria_sistema_executa_desarmado(uri, monkeypatch):
    """Com PIPE_TASKS_ARMADO=0, uma tarefa categoria sistema é executada."""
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
    """Com PIPE_TASKS_ARMADO=0, uma tarefa categoria negocio é ignorada."""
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
    """Com PIPE_TASKS_ARMADO=0, uma tarefa categoria notificacoes é ignorada."""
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
    """Com PIPE_TASKS_ARMADO=1, sistema executa; negocio/notificacoes precisam
    de autorização individual."""
    monkeypatch.setenv('PIPE_TASKS_ARMADO', '1')

    # Sistema executa sem autorização individual
    @task(id='t_sistema_a', nome='Sistema', categoria='sistema')
    def t_sistema_a():
        return 'ok'

    executor = Executor(uri)
    assert executor.executar('t_sistema_a').estado == 'sucesso'

    # Negocio e notificacoes precisam de autorização individual
    @task(id='t_negocio_a', nome='Negocio', categoria='negocio')
    def t_negocio_a():
        return 'ok'

    @task(id='t_notif_a', nome='Notificacoes', categoria='notificacoes')
    def t_notif_a():
        return 'ok'

    _configurar_tarefa(uri, 't_negocio_a', 'negocio', 'autorizada')
    _configurar_tarefa(uri, 't_notif_a', 'notificacoes', 'autorizada')

    assert executor.executar('t_negocio_a').estado == 'sucesso'
    assert executor.executar('t_notif_a').estado == 'sucesso'


def test_tarefa_desconhecida_continua_erro_desarmado(uri, monkeypatch):
    """Tarefa desconhecida levanta ErroRegisto mesmo com PIPE_TASKS_ARMADO=0."""
    monkeypatch.setenv('PIPE_TASKS_ARMADO', '0')
    executor = Executor(uri)
    with pytest.raises(ErroRegisto):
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


# ═════════════════════════════════════════════════════════════════════════════
# Autorização individual (Etapa 3)
# ═════════════════════════════════════════════════════════════════════════════

def test_tarefa_bloqueada_nao_executa(uri):
    """5. Tarefa bloqueada não executa (PIPE_TASKS_ARMADO=1)."""

    @task(id='t_bloq', nome='Bloqueada', categoria='negocio')
    def t_bloq():
        return 'não deve correr'

    _configurar_tarefa(uri, 't_bloq', 'negocio', 'bloqueada')

    executor = Executor(uri)
    r = executor.executar('t_bloq')

    assert r.estado == 'ignorada'
    assert 'nao_autorizada' in r.erro
    assert len(_runs(uri, 't_bloq')) == 0  # não cria reserva/execução


def test_tarefa_suspensa_nao_executa(uri):
    """6. Tarefa suspensa não executa (PIPE_TASKS_ARMADO=1)."""

    @task(id='t_susp', nome='Suspensa', categoria='negocio')
    def t_susp():
        return 'não deve correr'

    _configurar_tarefa(uri, 't_susp', 'negocio', 'suspensa')

    executor = Executor(uri)
    r = executor.executar('t_susp')

    assert r.estado == 'ignorada'
    assert 'nao_autorizada' in r.erro
    assert len(_runs(uri, 't_susp')) == 0


def test_tarefa_autorizada_executa_quando_armado(uri):
    """7. Tarefa autorizada pode executar quando o interruptor global está em 1."""
    chamadas = []

    @task(id='t_auth', nome='Autorizada', categoria='negocio')
    def t_auth():
        chamadas.append(1)
        return 'feito'

    _configurar_tarefa(uri, 't_auth', 'negocio', 'autorizada')

    executor = Executor(uri)
    r = executor.executar('t_auth')

    assert r.estado == 'sucesso'
    assert chamadas == [1]


def test_tarefa_sem_registo_task_queue_nao_executa(uri):
    """8. Tarefa sem registo em task_queue é rejeitada (falhar em segurança)."""

    @task(id='t_sem_reg', nome='Sem registo', categoria='negocio')
    def t_sem_reg():
        return 'não deve correr'
    # Não garante registo em task_queue — fica sem registo.

    executor = Executor(uri)
    r = executor.executar('t_sem_reg')

    assert r.estado == 'ignorada'
    assert 'nao_autorizada' in r.erro
    assert len(_runs(uri, 't_sem_reg')) == 0


def test_autorizada_para_suspensa_impede_execucao(uri):
    """9. Alterar autorizada → suspensa impede a execução seguinte."""

    @task(id='t_trans', nome='Transição', categoria='negocio')
    def t_trans():
        return 'não deve correr'

    _configurar_tarefa(uri, 't_trans', 'negocio', 'autorizada')

    executor = Executor(uri)
    r1 = executor.executar('t_trans')
    assert r1.estado == 'sucesso'

    # Suspender e tentar executar novamente
    sessao = models.obter_sessao(uri)
    suspender_tarefa(sessao, 't_trans', 'operador')
    sessao.commit()
    sessao.close()

    r2 = executor.executar('t_trans')
    assert r2.estado == 'ignorada'
    assert 'nao_autorizada' in r2.erro


def test_autorizada_para_bloqueada_impede_execucao(uri):
    """10. Alterar autorizada → bloqueada impede a execução seguinte."""

    @task(id='t_trans2', nome='Transição 2', categoria='negocio')
    def t_trans2():
        return 'não deve correr'

    _configurar_tarefa(uri, 't_trans2', 'negocio', 'autorizada')

    executor = Executor(uri)
    r1 = executor.executar('t_trans2')
    assert r1.estado == 'sucesso'

    # Bloquear e tentar executar novamente
    sessao = models.obter_sessao(uri)
    bloquear_tarefa(sessao, 't_trans2', 'operador')
    sessao.commit()
    sessao.close()

    r2 = executor.executar('t_trans2')
    assert r2.estado == 'ignorada'
    assert 'nao_autorizada' in r2.erro


# ═════════════════════════════════════════════════════════════════════════════
# Ausência de efeitos colaterais (Etapa 3)
# ═════════════════════════════════════════════════════════════════════════════

def test_rejeitada_nao_cria_reserva_execucao(uri):
    """11. Uma tarefa rejeitada não cria reserva de execução."""

    @task(id='t_sem_reserva', nome='Sem reserva', categoria='negocio')
    def t_sem_reserva():
        return 'não deve correr'

    _configurar_tarefa(uri, 't_sem_reserva', 'negocio', 'bloqueada')

    executor = Executor(uri)
    r = executor.executar('t_sem_reserva')

    assert r.estado == 'ignorada'
    assert len(_runs(uri, 't_sem_reserva')) == 0


def test_rejeitada_nao_consome_idempotencia(uri):
    """12. Uma tarefa rejeitada não consome idempotência."""

    @task(id='t_idem', nome='Idempotência', categoria='negocio')
    def t_idem():
        return 'não deve correr'

    _configurar_tarefa(uri, 't_idem', 'negocio', 'bloqueada')

    executor = Executor(uri)
    chave = 'chave-idem-1'

    r1 = executor.executar('t_idem', chave=chave)
    r2 = executor.executar('t_idem', chave=chave)

    assert r1.estado == 'ignorada'
    assert r2.estado == 'ignorada'
    assert len(_runs(uri, 't_idem')) == 0  # nenhuma execução registada

    # Após autorizar, a chave ainda pode ser usada (não foi consumida)
    sessao = models.obter_sessao(uri)
    autorizar_tarefa(sessao, 't_idem', 'operador')
    sessao.commit()
    sessao.close()

    r3 = executor.executar('t_idem', chave=chave)
    assert r3.estado == 'sucesso'
    assert len(_runs(uri, 't_idem')) == 1


def test_rejeitada_nao_executa_corpo(uri):
    """13. Uma tarefa rejeitada não executa o corpo da função."""

    chamadas = []

    @task(id='t_corpo', nome='Corpo', categoria='negocio')
    def t_corpo():
        chamadas.append(1)
        return 'não deve correr'

    _configurar_tarefa(uri, 't_corpo', 'negocio', 'bloqueada')

    executor = Executor(uri)
    r = executor.executar('t_corpo')

    assert r.estado == 'ignorada'
    assert chamadas == []


def test_rejeitada_nao_altera_estado_operacional(uri):
    """14. Uma tarefa rejeitada não altera os estados operacionais da fila."""

    @task(id='t_estado', nome='Estado', categoria='negocio')
    def t_estado():
        return 'não deve correr'

    _configurar_tarefa(uri, 't_estado', 'negocio', 'bloqueada')

    executor = Executor(uri)
    r = executor.executar('t_estado')

    assert r.estado == 'ignorada'
    assert _ler_estado_operacional(uri, 't_estado') == 'ocioso'


def test_rejeitada_nao_altera_campos_reserva(uri):
    """15. Uma tarefa rejeitada não altera campos de reserva."""

    @task(id='t_reserva', nome='Reserva', categoria='negocio')
    def t_reserva():
        return 'não deve correr'

    _configurar_tarefa(uri, 't_reserva', 'negocio', 'bloqueada')

    antes = _ler_reserva(uri, 't_reserva')

    executor = Executor(uri)
    r = executor.executar('t_reserva')

    assert r.estado == 'ignorada'
    depois = _ler_reserva(uri, 't_reserva')
    assert antes == depois
    assert all(v is None for v in depois.values())


# ═════════════════════════════════════════════════════════════════════════════
# Pedidos manuais (Etapa 3)
# ═════════════════════════════════════════════════════════════════════════════

def test_pedido_manual_nao_autorizado_eh_rejeitado(uri):
    """16. Pedido manual de tarefa não autorizada é rejeitado."""

    @task(id='t_pedido', nome='Pedido', categoria='negocio')
    def t_pedido():
        return 'não deve correr'

    _configurar_tarefa(uri, 't_pedido', 'negocio', 'bloqueada')

    pedido_id = _criar_pedido(uri, 't_pedido')
    executor = Executor(uri)
    r = executor.executar_pedido(pedido_id)

    assert r is not None
    assert r.estado == 'ignorada'
    assert 'nao_autorizada' in r.erro


def test_pedido_rejeitado_nao_fica_pendente(uri):
    """17. O pedido rejeitado não fica pendente para execução futura."""

    @task(id='t_pedido2', nome='Pedido 2', categoria='negocio')
    def t_pedido2():
        return 'não deve correr'

    _configurar_tarefa(uri, 't_pedido2', 'negocio', 'bloqueada')

    pedido_id = _criar_pedido(uri, 't_pedido2')
    executor = Executor(uri)
    executor.executar_pedido(pedido_id)

    with models.obter_sessao(uri) as sessao:
        pedido = sessao.get(models.TaskPedido, pedido_id)
        assert pedido is not None
        assert pedido.estado == 'falhou'  # estado terminal, não 'pendente'


def test_autorizar_depois_nao_executa_pedido_antigo(uri):
    """18. Autorizar posteriormente a tarefa não executa o pedido antigo."""

    chamadas = []

    @task(id='t_pedido3', nome='Pedido 3', categoria='negocio')
    def t_pedido3():
        chamadas.append(1)
        return 'ok'

    _configurar_tarefa(uri, 't_pedido3', 'negocio', 'bloqueada')

    pedido_id = _criar_pedido(uri, 't_pedido3')
    executor = Executor(uri)

    # Pedido rejeitado (não autorizada)
    r = executor.executar_pedido(pedido_id)
    assert r.estado == 'ignorada'

    # Autorizar a tarefa depois
    sessao = models.obter_sessao(uri)
    autorizar_tarefa(sessao, 't_pedido3', 'operador')
    sessao.commit()
    sessao.close()

    # O pedido antigo permanece em 'falhou' — não é reexecutado
    with models.obter_sessao(uri) as sessao:
        pedido = sessao.get(models.TaskPedido, pedido_id)
        assert pedido.estado == 'falhou'

    # O corpo não foi executado pelo pedido antigo
    assert chamadas == []


def test_nova_solicitacao_depois_da_autorizacao_executa(uri):
    """19. Uma nova solicitação explícita, depois da autorização, segue o fluxo normal."""

    chamadas = []

    @task(id='t_pedido4', nome='Pedido 4', categoria='negocio')
    def t_pedido4():
        chamadas.append(1)
        return 'ok'

    _configurar_tarefa(uri, 't_pedido4', 'negocio', 'bloqueada')

    pedido_id_antigo = _criar_pedido(uri, 't_pedido4')
    executor = Executor(uri)

    # Pedido antigo rejeitado
    executor.executar_pedido(pedido_id_antigo)

    # Autorizar a tarefa
    sessao = models.obter_sessao(uri)
    autorizar_tarefa(sessao, 't_pedido4', 'operador')
    sessao.commit()
    sessao.close()

    # Novo pedido explícito após autorização
    pedido_id_novo = _criar_pedido(uri, 't_pedido4')
    r = executor.executar_pedido(pedido_id_novo)

    assert r.estado == 'sucesso'
    assert chamadas == [1]

    # O pedido antigo permanece em 'falhou'
    with models.obter_sessao(uri) as sessao:
        pedido_antigo = sessao.get(models.TaskPedido, pedido_id_antigo)
        assert pedido_antigo.estado == 'falhou'


# ═════════════════════════════════════════════════════════════════════════════
# Regressão (Etapa 3)
# ═════════════════════════════════════════════════════════════════════════════

def test_tarefas_sistema_mantem_comportamento_anterior(uri):
    """20. Todas as tarefas de sistema existentes mantêm o comportamento anterior."""
    chamadas = []

    @task(id='t_sist', nome='Sistema', categoria='sistema')
    def t_sist():
        chamadas.append(1)
        return 'feito'

    executor = Executor(uri)
    r = executor.executar('t_sist')

    assert r.estado == 'sucesso'
    assert chamadas == [1]
    assert len(_runs(uri, 't_sist')) == 1


def test_idempotencia_e_reserva_continuam_para_tarefas_autorizadas(uri):
    """21. Os mecanismos de idempotência e reserva continuam a funcionar como antes
    para tarefas autorizadas."""

    chamadas = []

    @task(id='t_idem2', nome='Idem 2', categoria='negocio')
    def t_idem2():
        chamadas.append(1)
        return 'feito'

    _configurar_tarefa(uri, 't_idem2', 'negocio', 'autorizada')

    executor = Executor(uri)

    # Primeira execução com chave
    r1 = executor.executar('t_idem2', chave='chave-x')
    assert r1.estado == 'sucesso'
    assert chamadas == [1]

    # Segunda execução com mesma chave → ignorada (idempotência)
    r2 = executor.executar('t_idem2', chave='chave-x')
    assert r2.estado == 'ignorada'
    assert chamadas == [1]  # corpo não executado novamente

    # Uma execução sem chave funciona
    r3 = executor.executar('t_idem2')
    assert r3.estado == 'sucesso'
    assert chamadas == [1, 1]


def test_barreira_global_continua_a_funcionar(uri, monkeypatch):
    """22. A barreira global continua a funcionar como antes."""
    monkeypatch.setenv('PIPE_TASKS_ARMADO', '0')

    chamadas = []

    @task(id='t_barreira', nome='Barreira', categoria='negocio')
    def t_barreira():
        chamadas.append(1)
        return 'feito'

    executor = Executor(uri)
    r = executor.executar('t_barreira')

    assert r.estado == 'ignorada'
    assert chamadas == []
    assert 'bloqueada' in r.erro


# ═════════════════════════════════════════════════════════════════════════════
# Falha na consulta a tasks.db (fail-safe) — extra
# ═════════════════════════════════════════════════════════════════════════════

def test_falha_consulta_tasks_db_rejeita_execucao(uri, monkeypatch):
    """Erro de ligação/leitura a tasks.db resulta em rejeição (fail-safe)."""

    @task(id='t_fail', nome='Falha consulta', categoria='negocio')
    def t_fail():
        return 'não deve correr'

    _configurar_tarefa(uri, 't_fail', 'negocio', 'autorizada')

    # Executor com URI inválido → _esta_autorizada lança exceção → rejeição
    executor_invalido = Executor('sqlite:///caminho/inexistente/bd.db')
    r = executor_invalido.executar('t_fail')

    assert r.estado == 'ignorada'
    assert 'nao_autorizada' in r.erro


# ═════════════════════════════════════════════════════════════════════════════
# Etapa 4.2.2.2 Bloco 1 — Integração aquisição/libertação no executor
# ═════════════════════════════════════════════════════════════════════════════

_CAMPOS_RESERVA_EXEC = (
    'reservado_por', 'reservado_por_pid', 'reservado_por_boot_id',
    'reservado_por_starttime_ticks', 'reservado_por_starttime_hz',
    'reservado_por_pid_namespace', 'reservado_por_container_id',
    'reserva_expira_em',
)


def _estado_reserva(uri, task_id):
    """Devolve (estado_operacional, reserva_versao, reservado_por, autorizacao,
    campos_reserva_preenchidos)."""
    with models.obter_sessao(uri) as s:
        linha = s.get(models.TaskQueue, task_id)
        if linha is None:
            return None
        preenchidos = any(
            getattr(linha, c) is not None for c in _CAMPOS_RESERVA_EXEC)
        return (linha.estado_operacional, linha.reserva_versao,
                linha.reservado_por, linha.autorizacao, preenchidos)


def _ocupar_reserva(uri, task_id, versao=1, responsavel='worker-antigo'):
    """Deixa uma reserva preenchida na fila (em_execucao)."""
    with models.obter_sessao(uri) as s:
        linha = s.get(models.TaskQueue, task_id)
        linha.estado_operacional = 'em_execucao'
        linha.reserva_versao = versao
        linha.reservado_por = responsavel
        linha.reservado_por_pid = 999
        linha.reservado_por_boot_id = 'boot-x'
        linha.reservado_por_starttime_ticks = 1
        linha.reservado_por_starttime_hz = 100
        linha.reservado_por_pid_namespace = 'ns-x'
        linha.reservado_por_container_id = 'ctr-x'
        linha.reserva_expira_em = models.agora()
        s.commit()


def _contar_auditoria(uri, task_id, acao=None):
    with models.obter_sessao(uri) as s:
        q = s.query(models.TaskQueueAudit).filter_by(task_id=task_id)
        if acao is not None:
            q = q.filter_by(acao=acao)
        return q.count()


# ── 1. Aquisição antes da idempotência/TaskRun ───────────────────────────────

def test_aquisicao_antes_da_idempotencia(uri, monkeypatch):
    """A reserva de tarefa já está preenchida quando a idempotência corre."""
    @task(id='t_ordem', nome='Ordem', categoria='sistema')
    def t_ordem():
        return 'ok'

    _configurar_tarefa(uri, 't_ordem', 'sistema', 'bloqueada')

    estados_vistos = []
    original = models.reservar_execucao

    def _wrapper(sessao, **kwargs):
        estados_vistos.append(_estado_reserva(uri, 't_ordem')[0])
        return original(sessao, **kwargs)

    monkeypatch.setattr(models, 'reservar_execucao', _wrapper)

    r = Executor(uri).executar('t_ordem', chave='k-ordem')

    assert r.estado == 'sucesso'
    assert estados_vistos == ['em_execucao'], (
        'a reserva deve estar preenchida antes da idempotência')


# ── 2. Sistema com PIPE_TASKS_ARMADO=0 adquire e liberta ─────────────────────

def test_sistema_desarmado_adquire_e_liberta(uri, monkeypatch):
    """Tarefa sistema executa desarmada, adquire e liberta a reserva."""
    monkeypatch.setenv('PIPE_TASKS_ARMADO', '0')

    @task(id='t_sis', nome='Sistema', categoria='sistema')
    def t_sis():
        return 'ok'

    _configurar_tarefa(uri, 't_sis', 'sistema', 'bloqueada')

    r = Executor(uri).executar('t_sis')

    assert r.estado == 'sucesso'
    estado, versao, dono, autoriz, preenchidos = _estado_reserva(uri, 't_sis')
    assert estado == 'ocioso'
    assert preenchidos is False
    assert autoriz == 'bloqueada'  # inalterada
    assert _contar_auditoria(uri, 't_sis', 'libertar') == 1


# ── 3. Rejeição de aquisição não cria TaskRun nem corre o corpo ──────────────

def test_rejeicao_aquisicao_nao_cria_taskrun_nem_corpo(uri):
    """Reserva já existente: bloqueada, sem TaskRun e sem correr o corpo."""
    chamadas = []

    @task(id='t_ocupada', nome='Ocupada', categoria='sistema')
    def t_ocupada():
        chamadas.append(1)
        return 'não deve correr'

    _configurar_tarefa(uri, 't_ocupada', 'sistema', 'bloqueada')
    _ocupar_reserva(uri, 't_ocupada', versao=7, responsavel='worker-antigo')

    r = Executor(uri).executar('t_ocupada')

    assert r.estado == 'bloqueada'
    assert r.execucao_id is None
    assert chamadas == [], 'o corpo não pode correr'
    assert _runs(uri, 't_ocupada') == []
    # Reserva original intacta.
    estado, versao, dono, _, preenchidos = _estado_reserva(uri, 't_ocupada')
    assert estado == 'em_execucao'
    assert versao == 7
    assert dono == 'worker-antigo'
    assert preenchidos is True


# ── 4. Sucesso com libertação ────────────────────────────────────────────────

def test_sucesso_liberta_reserva(uri):
    """Sucesso: TaskRun sucesso e reserva libertada (ocioso)."""
    @task(id='t_ok', nome='Ok', categoria='sistema')
    def t_ok():
        return 'resultado'

    _configurar_tarefa(uri, 't_ok', 'sistema', 'bloqueada')

    r = Executor(uri).executar('t_ok')

    assert r.estado == 'sucesso'
    run = _ler_run(uri, r.execucao_id)
    assert run.estado == 'sucesso'
    estado, _, _, _, preenchidos = _estado_reserva(uri, 't_ok')
    assert estado == 'ocioso'
    assert preenchidos is False


# ── 5. Falha do corpo com libertação ─────────────────────────────────────────

def test_falha_corpo_liberta_reserva(uri):
    """Falha do corpo: TaskRun falha e reserva libertada."""
    @task(id='t_falha', nome='Falha', categoria='sistema')
    def t_falha():
        raise ValueError('boom')

    _configurar_tarefa(uri, 't_falha', 'sistema', 'bloqueada')

    r = Executor(uri).executar('t_falha')

    assert r.estado == 'falha'
    run = _ler_run(uri, r.execucao_id)
    assert run.estado == 'falha'
    estado, _, _, _, preenchidos = _estado_reserva(uri, 't_falha')
    assert estado == 'ocioso'
    assert preenchidos is False


# ── 6. Retry mantém a mesma versão ───────────────────────────────────────────

def test_retry_mantem_mesma_versao(uri):
    """Várias tentativas: uma única aquisição (mesma reserva_versao)."""
    chamadas = []

    @task(id='t_retry', nome='Retry', categoria='sistema',
          tentativas_max=3)
    def t_retry():
        chamadas.append(1)
        if len(chamadas) < 3:
            raise RuntimeError('ainda não')
        return 'ok'

    _configurar_tarefa(uri, 't_retry', 'sistema', 'bloqueada')

    r = Executor(uri).executar('t_retry')

    assert r.estado == 'sucesso'
    assert r.tentativas == 3
    # Uma única aquisição de reserva (versão 1).
    estado, versao, _, _, _ = _estado_reserva(uri, 't_retry')
    assert versao == 1
    assert _contar_auditoria(uri, 't_retry', 'reservar') == 1
    assert _contar_auditoria(uri, 't_retry', 'libertar') == 1


# ── 7. Idempotência já utilizada liberta ─────────────────────────────────────

def test_idempotencia_usada_liberta(uri):
    """Segunda execução com a mesma chave: liberta e devolve ignorada."""
    @task(id='t_idem', nome='Idem', categoria='sistema')
    def t_idem():
        return 'ok'

    _configurar_tarefa(uri, 't_idem', 'sistema', 'bloqueada')
    executor = Executor(uri)

    r1 = executor.executar('t_idem', chave='mesma-chave')
    assert r1.estado == 'sucesso'

    r2 = executor.executar('t_idem', chave='mesma-chave')
    assert r2.estado == 'ignorada'
    # Reserva libertada após a compensação.
    estado, _, _, _, preenchidos = _estado_reserva(uri, 't_idem')
    assert estado == 'ocioso'
    assert preenchidos is False


# ── 8. Criação de TaskRun falha e liberta ────────────────────────────────────

def test_criacao_taskrun_falha_liberta(uri, monkeypatch):
    """Falha ao criar a TaskRun: propaga e liberta a reserva."""
    @task(id='t_semrun', nome='Sem run', categoria='sistema')
    def t_semrun():
        return 'ok'

    _configurar_tarefa(uri, 't_semrun', 'sistema', 'bloqueada')

    def _raise(*args, **kwargs):
        raise RuntimeError('falha ao criar run')

    monkeypatch.setattr(models, 'criar_execucao', _raise)

    with pytest.raises(RuntimeError):
        Executor(uri).executar('t_semrun')

    estado, _, _, _, preenchidos = _estado_reserva(uri, 't_semrun')
    assert estado == 'ocioso'
    assert preenchidos is False


# ── 9. Exceção antes de thread.start liberta ─────────────────────────────────

def test_excecao_antes_thread_start_liberta(uri, monkeypatch):
    """Falha ao iniciar a thread: corpo não começa e a reserva é libertada."""
    chamadas = []

    @task(id='t_start', nome='Start', categoria='sistema')
    def t_start():
        chamadas.append(1)
        return 'ok'

    _configurar_tarefa(uri, 't_start', 'sistema', 'bloqueada')

    def _raise_start(self):
        raise RuntimeError('não foi possível iniciar a thread')

    monkeypatch.setattr(threading.Thread, 'start', _raise_start)

    r = Executor(uri).executar('t_start')

    assert r.estado == 'falha'
    assert chamadas == []
    estado, _, _, _, preenchidos = _estado_reserva(uri, 't_start')
    assert estado == 'ocioso'
    assert preenchidos is False


# ── 10. Timeout com thread viva mantém reserva e TaskRun em_execucao ─────────

def test_timeout_thread_viva_mantem_reserva(uri):
    """Timeout + thread viva: reserva mantida e TaskRun em_execucao."""
    libertar = threading.Event()

    @task(id='t_viva', nome='Viva', categoria='sistema',
          timeout_s=0.1, tentativas_max=3)
    def t_viva():
        libertar.wait(5)

    _configurar_tarefa(uri, 't_viva', 'sistema', 'bloqueada')

    r = Executor(uri, janela_espera=0.05).executar('t_viva')
    libertar.set()

    assert r.estado == 'bloqueada'
    run = _ler_run(uri, r.execucao_id)
    assert run.estado == 'em_execucao'
    assert run.fim is None
    estado, versao, dono, _, preenchidos = _estado_reserva(uri, 't_viva')
    assert estado == 'em_execucao'
    assert versao == 1
    assert dono is not None
    assert preenchidos is True
    # Não houve libertação.
    assert _contar_auditoria(uri, 't_viva', 'libertar') == 0


# ── 11. Pedido manual com reserva ocupada volta a pendente ───────────────────

def test_pedido_manual_reserva_ocupada_volta_pendente(uri):
    """Pedido reclamado mas reserva ocupada → pedido reposto pendente."""
    @task(id='t_pedido_ocup', nome='Pedido ocupado', categoria='sistema')
    def t_pedido_ocup():
        return 'ok'

    _configurar_tarefa(uri, 't_pedido_ocup', 'sistema', 'bloqueada')
    _ocupar_reserva(uri, 't_pedido_ocup', versao=3, responsavel='outro')

    with models.obter_sessao(uri) as s:
        pedido = models.criar_pedido(s, task_id='t_pedido_ocup')
        s.commit()
        pedido_id = pedido.id

    r = Executor(uri).executar_pedido(pedido_id)

    assert r is not None
    assert r.estado == 'bloqueada'
    with models.obter_sessao(uri) as s:
        pedido = s.get(models.TaskPedido, pedido_id)
        assert pedido.estado == 'pendente'
        assert pedido.tentativas == 0


# ── 12. TaskRun inexistente: não liberta reserva (atomicidade) ───────────────

def test_taskrun_inexistente_nao_liberta_reserva(uri):
    """Se a TaskRun não existe (ou não está em_execucao), a reserva não é
    libertada: atomicidade integral da transação."""
    @task(id='t_inex', nome='Inex', categoria='sistema')
    def t_inex():
        return 'ok'

    _configurar_tarefa(uri, 't_inex', 'sistema', 'bloqueada')
    _ocupar_reserva(uri, 't_inex', versao=1, responsavel='worker-teste')

    # execucao_id que não existe.
    r = Executor(uri)._finalizar_e_libertar(
        't_inex', execucao_id=99999, tentativas=1,
        estado='sucesso', reserva_versao=1, responsavel='worker-teste')

    assert r.estado == 'falha'
    assert 'task_run_nao_encontrada' in r.erro
    # Reserva permanece ocupada.
    estado, _, _, _, preenchidos = _estado_reserva(uri, 't_inex')
    assert estado == 'em_execucao'
    assert preenchidos is True
    assert _contar_auditoria(uri, 't_inex', 'libertar') == 0


# ── 13. Versão obsoleta: rollback integral ───────────────────────────────────

def test_versao_obsoleta_rollback_integral(uri):
    """Versão de reserva obsoleta: rollback integral, TaskRun não fica
    terminal, reserva mantida, sem auditoria."""
    @task(id='t_versao', nome='Versao', categoria='sistema')
    def t_versao():
        return 'ok'

    _configurar_tarefa(uri, 't_versao', 'sistema', 'bloqueada')
    _ocupar_reserva(uri, 't_versao', versao=5, responsavel='worker-antigo')

    # Criar TaskRun em_execucao para que o passo A tenha sucesso.
    sessao = models.obter_sessao(uri)
    try:
        run = models.criar_execucao(
            sessao, task_id='t_versao', origem='auto',
            estado='em_execucao', agora=models.agora())
        sessao.commit()
        execucao_id = run.id
    finally:
        sessao.close()

    # Tentar finalizar com versão obsoleta (1 != 5).
    r = Executor(uri)._finalizar_e_libertar(
        't_versao', execucao_id=execucao_id, tentativas=1,
        estado='sucesso', reserva_versao=1, responsavel='worker-antigo')

    assert r.estado == 'falha'
    assert 'reserva_incompativel' in r.erro
    # Reserva mantida (versão 5, ocupada).
    estado, versao, dono, _, preenchidos = _estado_reserva(uri, 't_versao')
    assert estado == 'em_execucao'
    assert versao == 5
    assert dono == 'worker-antigo'
    assert preenchidos is True
    assert _contar_auditoria(uri, 't_versao', 'libertar') == 0


# ═════════════════════════════════════════════════════════════════════════════
# Etapa 4.2.2.2 Bloco 2 — Monitorização de threads após timeout
# ═════════════════════════════════════════════════════════════════════════════

def _esperar_estado_run(uri, execucao_id, estado_esperado, timeout_s=5.0):
    """Espera (com polling) que a TaskRun atinja o estado esperado."""
    instante_fim = time.monotonic() + timeout_s
    while time.monotonic() < instante_fim:
        run = _ler_run(uri, execucao_id)
        if run is not None and run.estado == estado_esperado:
            return run
        time.sleep(0.02)
    raise AssertionError(
        f'TaskRun {execucao_id} nunca atingiu o estado {estado_esperado!r}')


def _esperar_estado_reserva(uri, task_id, estado_esperado, timeout_s=5.0):
    """Espera (com polling) que a reserva atinja o estado esperado."""
    instante_fim = time.monotonic() + timeout_s
    while time.monotonic() < instante_fim:
        estado = _estado_reserva(uri, task_id)
        if estado is not None and estado[0] == estado_esperado:
            return estado
        time.sleep(0.02)
    raise AssertionError(
        f'Reserva de {task_id} nunca atingiu o estado {estado_esperado!r}')


class _ThreadFalsa:
    """Thread falsa que simula já ter terminado (join não faz nada)."""
    def join(self, timeout=None):
        return None


# ── 1. Timeout com thread viva → bloqueado, TaskRun em execução, reserva ocupada (reforço Bloco 2) ──

def test_timeout_thread_viva_monitora_criada(uri):
    """Timeout + thread viva: resultado bloqueado, TaskRun em_execucao, reserva ocupada, monitora criada."""
    libertar_thread = threading.Event()
    chamadas = []

    @task(id='t_mon_viva', nome='Monitora viva', categoria='sistema',
          timeout_s=0.1, tentativas_max=3)
    def t_mon_viva():
        chamadas.append(1)
        libertar_thread.wait(5)

    _configurar_tarefa(uri, 't_mon_viva', 'sistema', 'bloqueada')

    r = Executor(uri, janela_espera=0.05).executar('t_mon_viva')
    libertar_thread.set()  # permite a thread terminar para limpeza

    assert r.estado == 'bloqueada'
    assert r.tentativas == 1
    assert chamadas == [1], 'não pode haver retry com a tentativa activa'
    run = _ler_run(uri, r.execucao_id)
    assert run.estado == 'em_execucao'
    assert run.fim is None
    estado, versao, dono, _, preenchidos = _estado_reserva(uri, 't_mon_viva')
    assert estado == 'em_execucao'
    assert versao == 1
    assert dono is not None
    assert preenchidos is True
    # A monitora está a correr; ainda não libertou.
    assert _contar_auditoria(uri, 't_mon_viva', 'libertar') == 0


# ── 2. Thread termina posteriormente com sucesso → monitor atualiza e liberta ──

def test_monitora_atualiza_sucesso_e_liberta(uri):
    """Thread termina com sucesso depois do timeout: monitor atualiza TaskRun e liberta reserva."""
    libertar_thread = threading.Event()
    chamadas = []

    @task(id='t_mon_sucesso', nome='Monitora sucesso', categoria='sistema',
          timeout_s=0.1, tentativas_max=1)
    def t_mon_sucesso():
        chamadas.append(1)
        libertar_thread.wait(5)
        return 'resultado real'

    _configurar_tarefa(uri, 't_mon_sucesso', 'sistema', 'bloqueada')

    r = Executor(uri, janela_espera=0.05).executar('t_mon_sucesso')
    assert r.estado == 'bloqueada'

    # A TaskRun ainda está em_execucao e a reserva ocupada.
    run = _ler_run(uri, r.execucao_id)
    assert run.estado == 'em_execucao'
    estado, _, _, _, preenchidos = _estado_reserva(uri, 't_mon_sucesso')
    assert estado == 'em_execucao'
    assert preenchidos is True

    # Terminar a thread original.
    libertar_thread.set()

    # A monitora deve atualizar a TaskRun para sucesso e libertar a reserva.
    run_final = _esperar_estado_run(uri, r.execucao_id, 'sucesso')
    assert run_final.mensagem == 'resultado real'
    assert run_final.fim is not None
    assert run_final.duracao_ms is not None
    estado_final, _, _, _, preenchidos_f = _esperar_estado_reserva(
        uri, 't_mon_sucesso', 'ocioso')
    assert estado_final == 'ocioso'
    assert preenchidos_f is False
    assert _contar_auditoria(uri, 't_mon_sucesso', 'libertar') == 1


# ── 3. Thread termina posteriormente com erro → monitor atualiza para falha e liberta ──

def test_monitora_atualiza_falha_e_liberta(uri):
    """Thread termina com erro depois do timeout: monitor atualiza TaskRun para falha e liberta reserva."""
    libertar_thread = threading.Event()
    chamadas = []

    @task(id='t_mon_erro', nome='Monitora erro', categoria='sistema',
          timeout_s=0.1, tentativas_max=1)
    def t_mon_erro():
        chamadas.append(1)
        libertar_thread.wait(5)
        raise ValueError('erro real')

    _configurar_tarefa(uri, 't_mon_erro', 'sistema', 'bloqueada')

    r = Executor(uri, janela_espera=0.05).executar('t_mon_erro')
    assert r.estado == 'bloqueada'

    libertar_thread.set()

    run_final = _esperar_estado_run(uri, r.execucao_id, 'falha')
    assert run_final.erro is not None
    assert 'erro real' in run_final.erro
    assert run_final.fim is not None
    assert run_final.duracao_ms is not None
    estado_final, _, _, _, preenchidos_f = _esperar_estado_reserva(
        uri, 't_mon_erro', 'ocioso')
    assert estado_final == 'ocioso'
    assert preenchidos_f is False


# ── 4. Monitor não atualiza TaskRun já num estado terminal ──

def test_monitora_taskrun_ja_terminal_nao_liberta_reserva(uri):
    """TaskRun já terminal: transação não altera nada, reserva permanece
    ocupada (atomicidade integral)."""
    libertar_thread = threading.Event()

    @task(id='t_mon_terminal', nome='Monitora terminal', categoria='sistema',
          timeout_s=0.1, tentativas_max=1)
    def t_mon_terminal():
        libertar_thread.wait(5)
        return 'ok'

    _configurar_tarefa(uri, 't_mon_terminal', 'sistema', 'bloqueada')

    r = Executor(uri, janela_espera=0.05).executar('t_mon_terminal')
    assert r.estado == 'bloqueada'
    execucao_id = r.execucao_id

    # Colocar a TaskRun num estado terminal manualmente.
    with models.obter_sessao(uri) as s:
        run = s.get(models.TaskRun, execucao_id)
        run.estado = 'sucesso'
        run.fim = models.agora()
        run.mensagem = 'ja terminal'
        s.commit()

    libertar_thread.set()

    # A TaskRun deve manter o estado terminal (não sobrescrito pelo monitor).
    run_final = _ler_run(uri, execucao_id)
    assert run_final.estado == 'sucesso'
    assert run_final.mensagem == 'ja terminal'
    # A reserva permanece ocupada (não é libertada porque a TaskRun não
    # estava em_execucao — atomicidade integral da transação).
    estado_final, _, _, _, preenchidos_f = _estado_reserva(uri, 't_mon_terminal')
    assert estado_final == 'em_execucao'
    assert preenchidos_f is True
    assert _contar_auditoria(uri, 't_mon_terminal', 'libertar') == 0


# ── 5. Proprietário diferente: rollback integral ──

def test_proprietario_diferente_rollback_integral(uri):
    """Proprietário diferente: rollback integral, TaskRun não fica terminal,
    reserva mantida, sem auditoria."""
    @task(id='t_dono', nome='Dono', categoria='sistema')
    def t_dono():
        return 'ok'

    _configurar_tarefa(uri, 't_dono', 'sistema', 'bloqueada')
    _ocupar_reserva(uri, 't_dono', versao=1, responsavel='worker-antigo')

    # Criar TaskRun em_execucao para que o passo A tenha sucesso.
    sessao = models.obter_sessao(uri)
    try:
        run = models.criar_execucao(
            sessao, task_id='t_dono', origem='auto',
            estado='em_execucao', agora=models.agora())
        sessao.commit()
        execucao_id = run.id
    finally:
        sessao.close()

    # Tentar libertar com responsável diferente.
    r = Executor(uri)._finalizar_e_libertar(
        't_dono', execucao_id=execucao_id, tentativas=1,
        estado='sucesso', reserva_versao=1, responsavel='worker-outro')

    assert r.estado == 'falha'
    assert 'reserva_incompativel' in r.erro
    # Reserva mantida.
    estado, versao, dono, _, preenchidos = _estado_reserva(uri, 't_dono')
    assert estado == 'em_execucao'
    assert versao == 1
    assert dono == 'worker-antigo'
    assert preenchidos is True
    assert _contar_auditoria(uri, 't_dono', 'libertar') == 0


# ── 6. Estado operacional incompatível: rollback integral ──

def test_estado_operacional_incompativel_rollback_integral(uri):
    """Reserva já ociosa (estado incompatível): rollback integral, sem
    alterar nada, sem auditoria."""
    @task(id='t_est', nome='Estado', categoria='sistema')
    def t_est():
        return 'ok'

    _configurar_tarefa(uri, 't_est', 'sistema', 'bloqueada')
    # Reserva já ociosa (sem campos preenchidos).
    with models.obter_sessao(uri) as s:
        linha = s.get(models.TaskQueue, 't_est')
        linha.estado_operacional = 'ocioso'
        for campo in models._CAMPOS_RESERVA:
            setattr(linha, campo, None)
        s.commit()

    # Criar TaskRun em_execucao para que o passo A tenha sucesso.
    sessao = models.obter_sessao(uri)
    try:
        run = models.criar_execucao(
            sessao, task_id='t_est', origem='auto',
            estado='em_execucao', agora=models.agora())
        sessao.commit()
        execucao_id = run.id
    finally:
        sessao.close()

    r = Executor(uri)._finalizar_e_libertar(
        't_est', execucao_id=execucao_id, tentativas=1,
        estado='sucesso', reserva_versao=1, responsavel='worker-teste')

    assert r.estado == 'falha'
    assert 'reserva_incompativel' in r.erro
    # Reservas permanece ociosa.
    estado, _, _, _, preenchidos = _estado_reserva(uri, 't_est')
    assert estado == 'ocioso'
    assert preenchidos is False
    assert _contar_auditoria(uri, 't_est', 'libertar') == 0

def test_monitora_versao_obsoleta_rollback_integral(uri):
    """Monitor com versão de reserva obsoleta: rollback integral, TaskRun
    mantém-se em_execucao, reserva ocupada, sem auditoria."""
    # Criar TaskRun e reserva com versão 5 diretamente na BD.
    sessao = models.obter_sessao(uri)
    try:
        run = models.criar_execucao(
            sessao, task_id='t_mon_versao', origem='auto',
            estado='em_execucao', agora=models.agora())
        sessao.add(models.TaskQueue(
            task_id='t_mon_versao', autorizacao='autorizada',
            estado_operacional='em_execucao', reserva_versao=5,
            reservado_por='worker-antigo', reservado_por_pid=1234,
            reservado_por_boot_id='boot-antigo',
            reservado_por_starttime_ticks=1000,
            reservado_por_starttime_hz=100,
            reservado_por_pid_namespace='ns-antigo',
            reservado_por_container_id='ctr-antigo',
            reserva_expira_em=models.agora()))
        sessao.commit()
        execucao_id = run.id
    finally:
        sessao.close()

    _registar_tarefa('t_mon_versao', categoria='sistema')

    # Tentar finalizar com versão obsoleta (1 != 5).
    r = Executor(uri)._finalizar_e_libertar(
        't_mon_versao', execucao_id=execucao_id, tentativas=1,
        estado='sucesso', reserva_versao=1, responsavel='worker-antigo')

    assert r.estado == 'falha'
    assert 'reserva_incompativel' in r.erro
    # A TaskRun mantém-se em_execucao (rollback da transação).
    run_db = _ler_run(uri, execucao_id)
    assert run_db.estado == 'em_execucao'
    # A reserva permanece ocupada (versão 5).
    estado_final, versao_f, dono_f, _, preenchidos_f = _estado_reserva(uri, 't_mon_versao')
    assert estado_final == 'em_execucao'
    assert versao_f == 5
    assert dono_f == 'worker-antigo'
    assert preenchidos_f is True
    assert _contar_auditoria(uri, 't_mon_versao', 'libertar') == 0


# ── 7. Falha ao criar ou iniciar o monitor: reserva e TaskRun intactas ──

def test_monitora_falha_criacao_reserva_intacta(uri, monkeypatch):
    """Se a criação/início do monitor falhar, reserva e TaskRun permanecem intactas."""
    libertar_thread = threading.Event()

    @task(id='t_mon_fc', nome='Monitora fc', categoria='sistema',
          timeout_s=0.1, tentativas_max=1)
    def t_mon_fc():
        libertar_thread.wait(5)
        return 'ok'

    _configurar_tarefa(uri, 't_mon_fc', 'sistema', 'bloqueada')

    original_start = threading.Thread.start

    def _erro_start_monitora(self, *args, **kwargs):
        if getattr(self, 'name', '').startswith('monitor-'):
            raise RuntimeError('não foi possível iniciar o monitor')
        return original_start(self, *args, **kwargs)

    monkeypatch.setattr(threading.Thread, 'start', _erro_start_monitora)

    r = Executor(uri, janela_espera=0.05).executar('t_mon_fc')
    assert r.estado == 'bloqueada'

    # Reserva e TaskRun intactas.
    estado, _, _, _, preenchidos = _estado_reserva(uri, 't_mon_fc')
    assert estado == 'em_execucao'
    assert preenchidos is True
    run = _ler_run(uri, r.execucao_id)
    assert run.estado == 'em_execucao'
    assert run.fim is None

    libertar_thread.set()


# ── 8. Resultado partilhado ausente ou inválido → TaskRun termina em falha explícita ──

def test_monitora_resultado_invalido_falha_explicita(uri):
    """Resultado partilhado inválido: TaskRun termina em falha explícita,
    reserva libertada, sem inventar sucesso."""
    libertar_thread = threading.Event()

    @task(id='t_mon_ri', nome='Monitora ri', categoria='sistema',
          timeout_s=0.1, tentativas_max=1)
    def t_mon_ri():
        libertar_thread.wait(5)
        return 'ok'

    _configurar_tarefa(uri, 't_mon_ri', 'sistema', 'bloqueada')
    _ocupar_reserva(uri, 't_mon_ri', versao=1, responsavel='worker-teste')

    executor = Executor(uri, janela_espera=0.05)

    # Criar TaskRun manualmente em em_execucao.
    with models.obter_sessao(uri) as s:
        run = models.criar_execucao(
            s, task_id='t_mon_ri', origem='manual',
            estado='em_execucao', pedido_id=None, agora=models.agora())
        s.commit()
        execucao_id = run.id

    # Chamar o monitor diretamente com resultado inválido (sem 'estado').
    executor._monitorar_thread(
        _ThreadFalsa(), {}, 't_mon_ri', execucao_id, 1, 1,
        'worker-teste', uri, time.monotonic())

    run_final = _ler_run(uri, execucao_id)
    assert run_final.estado == 'falha'
    assert run_final.erro is not None
    assert 'não disponível' in run_final.erro
    # A reserva deve ser libertada.
    estado_final, _, _, _, preenchidos_f = _estado_reserva(uri, 't_mon_ri')
    assert estado_final == 'ocioso'
    assert preenchidos_f is False


# ── 9. Monitor não inicia novas tentativas nem executa novamente o corpo ──

def test_monitora_sem_retry_nem_reexecucao(uri):
    """O monitor não inicia retries nem reexecuta o corpo."""
    libertar_thread = threading.Event()
    chamadas = []

    @task(id='t_mon_sr', nome='Monitora sem retry', categoria='sistema',
          timeout_s=0.1, tentativas_max=3)
    def t_mon_sr():
        chamadas.append(1)
        libertar_thread.wait(5)
        return 'ok'

    _configurar_tarefa(uri, 't_mon_sr', 'sistema', 'bloqueada')

    r = Executor(uri, janela_espera=0.05).executar('t_mon_sr')
    assert r.estado == 'bloqueada'
    assert r.tentativas == 1
    assert chamadas == [1]

    libertar_thread.set()
    _esperar_estado_run(uri, r.execucao_id, 'sucesso')

    # O corpo foi executado apenas uma vez; não houve retry.
    assert chamadas == [1], 'o monitor não deve reexecutar o corpo'
    estado_final, versao_f, _, _, preenchidos_f = _estado_reserva(uri, 't_mon_sr')
    assert estado_final == 'ocioso'
    assert versao_f == 1  # mesma versão, não re-adquirida
    assert preenchidos_f is False


# ── 10. Reserva não é libertada antes de a thread original terminar ──

def test_monitora_nao_liberta_antes_da_thread_terminar(uri):
    """Durante o timeout, a reserva não é libertada antes da thread terminar."""
    libertar_thread = threading.Event()

    @task(id='t_mon_nlt', nome='Monitora nlt', categoria='sistema',
          timeout_s=0.1, tentativas_max=1)
    def t_mon_nlt():
        libertar_thread.wait(10)

    _configurar_tarefa(uri, 't_mon_nlt', 'sistema', 'bloqueada')

    r = Executor(uri, janela_espera=0.05).executar('t_mon_nlt')
    assert r.estado == 'bloqueada'

    # Enquanto a thread está activa, a reserva não deve ser libertada.
    estado, _, _, _, preenchidos = _estado_reserva(uri, 't_mon_nlt')
    assert estado == 'em_execucao'
    assert preenchidos is True
    assert _contar_auditoria(uri, 't_mon_nlt', 'libertar') == 0

    libertar_thread.set()
    _esperar_estado_reserva(uri, 't_mon_nlt', 'ocioso')
