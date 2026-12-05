"""Testes isolados do serviço de autorização (Etapa 2).

Toda a base de dados é temporária (memória ou ficheiro em tmp_path) — nunca
toca em instance/ nem em bases de dados de produção.
"""
import threading
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError

from app.tasks import models, registry
from app.tasks.registry import ErroRegisto, task
from app.tasks.authorization import (
    autorizar_tarefa,
    bloquear_tarefa,
    garante_registos_para_registry,
    suspender_tarefa,
)


@pytest.fixture(autouse=True)
def _isolar(monkeypatch):
    """Nenhum teste cria ficheiros em instance/: URI em memória por omissão
    e cache de engines limpo a cada teste."""
    monkeypatch.setenv('TASKS_DATABASE_URI', 'sqlite:///:memory:')
    models.limpar_cache()
    registry.limpar_registo()
    yield
    registry.limpar_registo()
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


@pytest.fixture
def sessao_dupla(tmp_path):
    """Duas sessões independentes sobre o mesmo ficheiro SQLite (concorrência)."""
    uri = f'sqlite:///{tmp_path}/dupla.db'
    models.criar_esquema(uri)
    s1 = models.obter_sessao(uri)
    s2 = models.obter_sessao(uri)
    yield s1, s2
    s1.close()
    s2.close()


def _registar_tarefa(tarefa_id: str, nome: str = None, categoria: str = ''):
    """Regista uma tarefa de teste no registry."""
    @task(id=tarefa_id, nome=nome or tarefa_id, categoria=categoria)
    def _corpo():
        return None
    return _corpo


def _contar_auditorias(sessao, task_id: str) -> int:
    return sessao.query(models.TaskQueueAudit).filter_by(
        task_id=task_id).count()


def _ler_autorizacao(sessao, task_id: str) -> str:
    linha = sessao.get(models.TaskQueue, task_id)
    assert linha is not None
    return linha.autorizacao


def _ler_estado_operacional(sessao, task_id: str) -> str:
    linha = sessao.get(models.TaskQueue, task_id)
    assert linha is not None
    return linha.estado_operacional


def _ler_ordem_ativacao(sessao, task_id: str):
    linha = sessao.get(models.TaskQueue, task_id)
    assert linha is not None
    return linha.ordem_ativacao


def _ler_ultima_auditoria(sessao, task_id: str):
    return sessao.query(models.TaskQueueAudit).filter_by(
        task_id=task_id).order_by(models.TaskQueueAudit.id.desc()).first()


def _criar_trigger_auditoria_que_falha(sessao) -> None:
    """Instala um trigger temporário que rejeita qualquer INSERT em
    task_queue_audit com RAISE(ABORT). Usado apenas para testar rollback."""
    sessao.execute(
        text(
            "CREATE TRIGGER test_audit_raises_abort "
            "BEFORE INSERT ON task_queue_audit "
            "BEGIN "
            "    SELECT RAISE(ABORT, 'auditoria bloqueada para teste'); "
            "END"
        )
    )
    sessao.commit()


def _remover_trigger_auditoria_que_falha(sessao) -> None:
    sessao.execute(
        text("DROP TRIGGER IF EXISTS test_audit_raises_abort")
    )
    sessao.commit()


# ── 1. Registo de todas as tarefas do registry como bloqueadas ──────────────

def test_registo_todas_tarefas_do_registry_bloqueadas(sessao):
    _registar_tarefa('tarefa_a')
    _registar_tarefa('tarefa_b')

    criados = garante_registos_para_registry(sessao)
    sessao.commit()

    assert criados == 2
    assert _ler_autorizacao(sessao, 'tarefa_a') == 'bloqueada'
    assert _ler_autorizacao(sessao, 'tarefa_b') == 'bloqueada'
    assert _ler_estado_operacional(sessao, 'tarefa_a') == 'ocioso'
    assert _ler_estado_operacional(sessao, 'tarefa_b') == 'ocioso'


# ── 2. Inicialização repetida sem alterar autorizações existentes ───────────

def test_inicializacao_repetida_nao_altera_autorizacoes(sessao):
    _registar_tarefa('tarefa_a')

    autorizar_tarefa(sessao, 'tarefa_a', 'operador', motivo='primeira')
    sessao.commit()
    assert _ler_autorizacao(sessao, 'tarefa_a') == 'autorizada'

    # Segunda inicialização: não deve sobrepôr a autorização existente
    criados = garante_registos_para_registry(sessao)
    sessao.commit()
    assert criados == 0
    assert _ler_autorizacao(sessao, 'tarefa_a') == 'autorizada'


# ── 3. Autorização de uma tarefa bloqueada ──────────────────────────────────

def test_autorizar_tarefa_bloqueada(sessao):
    _registar_tarefa('tarefa_a')
    garante_registos_para_registry(sessao)
    sessao.commit()

    alterado = autorizar_tarefa(
        sessao, 'tarefa_a', 'operador', origem='manual', motivo='ativacao')
    sessao.commit()

    assert alterado is True
    assert _ler_autorizacao(sessao, 'tarefa_a') == 'autorizada'


# ── 4. Suspensão de uma tarefa autorizada ───────────────────────────────────

def test_suspender_tarefa_autorizada(sessao):
    _registar_tarefa('tarefa_a')
    garante_registos_para_registry(sessao)
    autorizar_tarefa(sessao, 'tarefa_a', 'operador', motivo='ativacao')
    sessao.commit()

    alterado = suspender_tarefa(
        sessao, 'tarefa_a', 'operador', origem='manual', motivo='manutencao')
    sessao.commit()

    assert alterado is True
    assert _ler_autorizacao(sessao, 'tarefa_a') == 'suspensa'


# ── 5. Reautorização de uma tarefa suspensa (preserva ordem) ────────────────

def test_reautorizar_tarefa_suspensa_preserva_ordem(sessao):
    _registar_tarefa('tarefa_a')
    _registar_tarefa('tarefa_b')
    garante_registos_para_registry(sessao)

    autorizar_tarefa(sessao, 'tarefa_a', 'operador', motivo='a')
    autorizar_tarefa(sessao, 'tarefa_b', 'operador', motivo='b')
    sessao.commit()
    ordem_a_inicial = _ler_ordem_ativacao(sessao, 'tarefa_a')

    suspender_tarefa(sessao, 'tarefa_a', 'operador', motivo='suspensao')
    sessao.commit()

    alterado = autorizar_tarefa(
        sessao, 'tarefa_a', 'operador', motivo='reautorizacao')
    sessao.commit()

    assert alterado is True
    assert _ler_autorizacao(sessao, 'tarefa_a') == 'autorizada'
    # Ordem preservada após suspensão e reautorização
    assert _ler_ordem_ativacao(sessao, 'tarefa_a') == ordem_a_inicial


# ── 6. Bloqueio de uma tarefa autorizada ────────────────────────────────────

def test_bloquear_tarefa_autorizada(sessao):
    _registar_tarefa('tarefa_a')
    garante_registos_para_registry(sessao)
    autorizar_tarefa(sessao, 'tarefa_a', 'operador', motivo='ativacao')
    sessao.commit()

    alterado = bloquear_tarefa(
        sessao, 'tarefa_a', 'operador', origem='manual', motivo='desativacao')
    sessao.commit()

    assert alterado is True
    assert _ler_autorizacao(sessao, 'tarefa_a') == 'bloqueada'


# ── 7. Reautorização depois de bloqueio (nova posição) ──────────────────────

def test_reautorizar_depois_de_bloqueio_nova_posicao(sessao):
    _registar_tarefa('tarefa_a')
    _registar_tarefa('tarefa_b')
    garante_registos_para_registry(sessao)

    autorizar_tarefa(sessao, 'tarefa_a', 'operador', motivo='a')
    autorizar_tarefa(sessao, 'tarefa_b', 'operador', motivo='b')
    sessao.commit()
    ordem_a_primeira = _ler_ordem_ativacao(sessao, 'tarefa_a')
    ordem_b = _ler_ordem_ativacao(sessao, 'tarefa_b')

    bloquear_tarefa(sessao, 'tarefa_a', 'operador', motivo='desativacao')
    sessao.commit()

    alterado = autorizar_tarefa(
        sessao, 'tarefa_a', 'operador', motivo='reautorizacao')
    sessao.commit()

    assert alterado is True
    assert _ler_autorizacao(sessao, 'tarefa_a') == 'autorizada'
    # Nova posição (no final), diferente da primeira
    ordem_a_nova = _ler_ordem_ativacao(sessao, 'tarefa_a')
    assert ordem_a_nova is not None
    assert ordem_a_nova != ordem_a_primeira
    assert ordem_a_nova > ordem_b


# ── 8. Operações repetidas e idempotência ───────────────────────────────────

def test_operacoes_repetidas_idempotentes_sem_auditoria_duplicada(sessao):
    _registar_tarefa('tarefa_a')
    garante_registos_para_registry(sessao)
    sessao.commit()

    autorizar_tarefa(sessao, 'tarefa_a', 'operador', motivo='ativacao')
    sessao.commit()
    auditorias_apos_primeira = _contar_auditorias(sessao, 'tarefa_a')

    # Autorizar novamente (já autorizada): idempotente, sem auditoria nova
    alterado = autorizar_tarefa(sessao, 'tarefa_a', 'operador', motivo='repetido')
    sessao.commit()
    assert alterado is False
    assert _contar_auditorias(sessao, 'tarefa_a') == auditorias_apos_primeira

    # Suspender duas vezes (segunda idempotente)
    suspender_tarefa(sessao, 'tarefa_a', 'operador', motivo='suspensao')
    sessao.commit()
    auditorias_apos_suspensao = _contar_auditorias(sessao, 'tarefa_a')

    alterado = suspender_tarefa(sessao, 'tarefa_a', 'operador', motivo='repetido')
    sessao.commit()
    assert alterado is False
    assert _contar_auditorias(sessao, 'tarefa_a') == auditorias_apos_suspensao

    # Estado final correto
    assert _ler_autorizacao(sessao, 'tarefa_a') == 'suspensa'


# ── 9. Rejeição de tarefa inexistente no registry ───────────────────────────

def test_autorizar_tarefa_inexistente_no_registry_rejeitada(sessao):
    _registar_tarefa('tarefa_existente')
    garante_registos_para_registry(sessao)
    sessao.commit()

    with pytest.raises(ErroRegisto):
        autorizar_tarefa(sessao, 'tarefa_inexistente', 'operador', motivo='x')
    sessao.rollback()

    # Não deve ter criado registo nem auditoria para a inexistente
    assert sessao.get(models.TaskQueue, 'tarefa_inexistente') is None
    assert _contar_auditorias(sessao, 'tarefa_inexistente') == 0


# ── 10. Rejeição de identificadores inválidos ───────────────────────────────

def test_identificador_invalido_rejeitado(sessao):
    # task_id vazio não passa na validação do registry (_ID_RE)
    with pytest.raises(ErroRegisto):
        autorizar_tarefa(sessao, '', 'operador', motivo='x')
    sessao.rollback()

    # task_id com espaços / maiúsculas não é um identificador válido do registry
    with pytest.raises(ErroRegisto):
        autorizar_tarefa(sessao, 'TAREFA Invalida', 'operador', motivo='x')
    sessao.rollback()


# ── 11. Ordem de ativação coerente ──────────────────────────────────────────

def test_ordem_ativacao_coerente(sessao):
    _registar_tarefa('tarefa_primeira')
    _registar_tarefa('tarefa_segunda')
    _registar_tarefa('tarefa_terceira')
    garante_registos_para_registry(sessao)
    sessao.commit()

    autorizar_tarefa(sessao, 'tarefa_primeira', 'operador', motivo='1')
    autorizar_tarefa(sessao, 'tarefa_segunda', 'operador', motivo='2')
    autorizar_tarefa(sessao, 'tarefa_terceira', 'operador', motivo='3')
    sessao.commit()

    ordens = {
        'tarefa_primeira': _ler_ordem_ativacao(sessao, 'tarefa_primeira'),
        'tarefa_segunda': _ler_ordem_ativacao(sessao, 'tarefa_segunda'),
        'tarefa_terceira': _ler_ordem_ativacao(sessao, 'tarefa_terceira'),
    }
    assert all(o is not None for o in ordens.values())
    assert ordens['tarefa_primeira'] < ordens['tarefa_segunda'] < ordens[
        'tarefa_terceira']


# ── 12. Auditoria correta para cada transição efetiva ───────────────────────

def test_auditoria_para_transicao_bloqueada_para_autorizada(sessao):
    _registar_tarefa('tarefa_a')
    garante_registos_para_registry(sessao)
    sessao.commit()

    autorizar_tarefa(
        sessao, 'tarefa_a', 'operador', origem='manual', motivo='ativacao')
    sessao.commit()

    auditorias = sessao.query(models.TaskQueueAudit).filter_by(
        task_id='tarefa_a').order_by(
        models.TaskQueueAudit.id).all()
    assert len(auditorias) == 1
    a = auditorias[0]
    assert a.acao == 'autorizar'
    assert a.estado_anterior == 'bloqueada'
    assert a.estado_novo == 'autorizada'
    assert a.responsavel == 'operador'
    assert a.origem == 'manual'
    assert a.motivo == 'ativacao'
    assert a.resultado == 'sucesso'
    assert a.ocorrido_em is not None
    # Ordem anterior None (não havia), ordem nova preenchida
    assert 'ordem_ativacao_anterior=None' in (a.detalhes or '')
    assert 'ordem_ativacao_nova=1' in (a.detalhes or '')


def test_auditoria_valores_ordem_anterior_e_nova(sessao):
    """A auditoria regista a ordem anterior e a nova corretamente."""
    _registar_tarefa('tarefa_a')
    _registar_tarefa('tarefa_b')
    garante_registos_para_registry(sessao)
    sessao.commit()

    autorizar_tarefa(sessao, 'tarefa_a', 'op1', motivo='a')
    autorizar_tarefa(sessao, 'tarefa_b', 'op2', motivo='b')
    sessao.commit()

    # tarefa_a: ordem 1, tarefa_b: ordem 2
    suspender_tarefa(sessao, 'tarefa_a', 'op3', motivo='s')
    sessao.commit()
    autorizar_tarefa(sessao, 'tarefa_a', 'op4', motivo='r')
    sessao.commit()

    a = _ler_ultima_auditoria(sessao, 'tarefa_a')
    assert a.acao == 'autorizar'
    assert a.estado_anterior == 'suspensa'
    assert a.estado_novo == 'autorizada'
    # Suspender não muda a ordem; reautorizar após suspensão preserva a ordem
    assert 'ordem_ativacao_anterior=1' in (a.detalhes or '')
    assert 'ordem_ativacao_nova=1' in (a.detalhes or '')


def test_auditoria_para_todas_as_transicoes(sessao):
    _registar_tarefa('tarefa_a')
    garante_registos_para_registry(sessao)
    sessao.commit()

    autorizar_tarefa(sessao, 'tarefa_a', 'op1', motivo='a')
    sessao.commit()
    suspender_tarefa(sessao, 'tarefa_a', 'op2', motivo='s')
    sessao.commit()
    autorizar_tarefa(sessao, 'tarefa_a', 'op3', motivo='r')
    sessao.commit()
    bloquear_tarefa(sessao, 'tarefa_a', 'op4', motivo='b')
    sessao.commit()

    auditorias = sessao.query(models.TaskQueueAudit).filter_by(
        task_id='tarefa_a').order_by(
        models.TaskQueueAudit.id).all()
    assert len(auditorias) == 4
    transicoes = [(a.estado_anterior, a.estado_novo, a.acao) for a in auditorias]
    assert transicoes == [
        ('bloqueada', 'autorizada', 'autorizar'),
        ('autorizada', 'suspensa', 'suspender'),
        ('suspensa', 'autorizada', 'autorizar'),
        ('autorizada', 'bloqueada', 'bloquear'),
    ]


# ── Nova: transições não permitidas são rejeitadas explicitamente ───────────

def test_transicao_nao_permitida_rejeitada(sessao):
    """Suspender uma tarefa bloqueada não é uma transição permitida."""
    _registar_tarefa('tarefa_a')
    garante_registos_para_registry(sessao)
    sessao.commit()

    with pytest.raises(ErroRegisto):
        suspender_tarefa(sessao, 'tarefa_a', 'operador', motivo='x')
    sessao.rollback()

    # Estado não alterado
    assert _ler_autorizacao(sessao, 'tarefa_a') == 'bloqueada'
    assert _contar_auditorias(sessao, 'tarefa_a') == 0


def test_bloquear_tarefa_bloqueada_idempotente_sem_auditoria(sessao):
    """Bloquear uma tarefa já bloqueada é idempotente e não gera auditoria."""
    _registar_tarefa('tarefa_a')
    garante_registos_para_registry(sessao)
    sessao.commit()

    alterado = bloquear_tarefa(sessao, 'tarefa_a', 'operador', motivo='x')
    sessao.commit()

    assert alterado is False
    assert _ler_autorizacao(sessao, 'tarefa_a') == 'bloqueada'
    assert _contar_auditorias(sessao, 'tarefa_a') == 0


# ── 13. Rollback integral com falha real no INSERT da auditoria (trigger) ────

def test_rollback_integral_quando_auditoria_falha_trigger_real(sessao):
    """Falha REAL no INSERT da auditoria (trigger RAISE(ABORT)) faz rollback
    da autorização. Confirma que não fica alteração parcial e que a sessão
    fica num estado conhecido."""
    _registar_tarefa('tarefa_a')
    garante_registos_para_registry(sessao)
    sessao.commit()

    # Instalar trigger que rejeita qualquer INSERT em task_queue_audit
    _criar_trigger_auditoria_que_falha(sessao)

    try:
        with pytest.raises(IntegrityError):
            autorizar_tarefa(sessao, 'tarefa_a', 'operador', motivo='x')
        # O flush falhou; a sessão deve estar num estado conhecido (rollback
        # já feito dentro de _alterar_autorizacao). Fazemos outro rollback
        # para garantir limpeza completa.
        sessao.rollback()
    finally:
        _remover_trigger_auditoria_que_falha(sessao)

    # Verificar que não há alteração parcial
    assert _ler_autorizacao(sessao, 'tarefa_a') == 'bloqueada'
    assert _contar_auditorias(sessao, 'tarefa_a') == 0

    # A sessão continua utilizável após o rollback
    autorizar_tarefa(sessao, 'tarefa_a', 'operador', motivo='apos falha')
    sessao.commit()
    assert _ler_autorizacao(sessao, 'tarefa_a') == 'autorizada'


# ── 14. Estado operacional não é alterado ───────────────────────────────────

def test_estado_operacional_nao_alterado_por_autorizacao(sessao):
    _registar_tarefa('tarefa_a')
    garante_registos_para_registry(sessao)
    sessao.commit()

    assert _ler_estado_operacional(sessao, 'tarefa_a') == 'ocioso'

    autorizar_tarefa(sessao, 'tarefa_a', 'operador', motivo='a')
    sessao.commit()
    suspender_tarefa(sessao, 'tarefa_a', 'operador', motivo='s')
    sessao.commit()
    bloquear_tarefa(sessao, 'tarefa_a', 'operador', motivo='b')
    sessao.commit()

    assert _ler_estado_operacional(sessao, 'tarefa_a') == 'ocioso'


# ── 15. Campos de reserva não são alterados ─────────────────────────────────

def test_campos_reserva_nao_alterados_por_autorizacao(sessao):
    _registar_tarefa('tarefa_a')
    garante_registos_para_registry(sessao)
    sessao.commit()

    linha = sessao.get(models.TaskQueue, 'tarefa_a')
    assert linha.reservado_por is None
    assert linha.reserva_versao == 0
    assert linha.reserva_expira_em is None

    autorizar_tarefa(sessao, 'tarefa_a', 'operador', motivo='a')
    sessao.commit()
    bloquear_tarefa(sessao, 'tarefa_a', 'operador', motivo='b')
    sessao.commit()

    linha = sessao.get(models.TaskQueue, 'tarefa_a')
    assert linha.reservado_por is None
    assert linha.reserva_versao == 0
    assert linha.reserva_expira_em is None


# ── Concorrência: duas sessões independentes atribuem ordens únicas ─────────

def test_concorrencia_duas_sessoes_ordens_unicas(sessao_dupla, tmp_path):
    """Duas sessões concorrentes (threads reais) autorizam tarefas diferentes
    sobre o mesmo ficheiro SQLite. Verifica que as ordens atribuídas são
    únicas, ou que uma operação falha de forma controlada (sem alterações
    parciais), graças ao busy_timeout + transação atómica."""
    _registar_tarefa('tarefa_a')
    _registar_tarefa('tarefa_b')

    s1, s2 = sessao_dupla
    garante_registos_para_registry(s1)
    s1.commit()  # commit para que s2 veja as linhas

    resultados = {}
    excecoes = {}

    def worker(sess, tarefa, chave):
        try:
            alterado = autorizar_tarefa(sess, tarefa, 'op', motivo='x')
            sess.commit()
            resultados[chave] = ('ok', alterado)
        except (IntegrityError, OperationalError) as e:
            sess.rollback()
            excecoes[chave] = type(e).__name__

    t1 = threading.Thread(target=worker, args=(s1, 'tarefa_a', 'a'))
    t2 = threading.Thread(target=worker, args=(s2, 'tarefa_b', 'b'))
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)

    assert not t1.is_alive() and not t2.is_alive(), 'uma das threads travou'

    # Ler ordens através de uma sessão nova (evita cache)
    uri = f'sqlite:///{tmp_path}/dupla.db'
    with models.obter_sessao(uri) as s3:
        o1 = s3.get(models.TaskQueue, 'tarefa_a').ordem_ativacao
        o2 = s3.get(models.TaskQueue, 'tarefa_b').ordem_ativacao

    ordens_atribuidas = {o for o in (o1, o2) if o is not None}
    # As ordens devem ser únicas. Se ambas tiveram sucesso, são {1, 2};
    # se uma falhou por SQLITE_BUSY_SNAPSHOT, fica com apenas uma ordem.
    assert ordens_atribuidas == {1, 2} or ordens_atribuidas == {1}

    # Nenhuma tarefa ficou em estado inconsistente
    assert _ler_autorizacao(s3, 'tarefa_a') in ('autorizada', 'bloqueada')
    assert _ler_autorizacao(s3, 'tarefa_b') in ('autorizada', 'bloqueada')


# ── Idempotência: preserva alterações pendentes não relacionadas ────────────

def test_idempotencia_preserva_alteracoes_pendentes_na_sessao(sessao):
    """Uma operação idempotente não faz commit nem rollback, preservando
    alterações pendentes não relacionadas na sessão do chamador."""
    _registar_tarefa('tarefa_a')
    garante_registos_para_registry(sessao)
    autorizar_tarefa(sessao, 'tarefa_a', 'operador', motivo='ativacao')
    sessao.commit()

    # Alteração pendente não relacionada: mudar o motivo/ordem_ativacao
    # diretamente na linha existente (sem commit ainda).
    linha = sessao.get(models.TaskQueue, 'tarefa_a')
    linha.ordem_ativacao = 999  # alteração pendente não relacionada

    n_auditorias_antes = _contar_auditorias(sessao, 'tarefa_a')

    # Operação idempotente (já autorizada): deve devolver False sem tocar na sessão.
    alterado = autorizar_tarefa(sessao, 'tarefa_a', 'operador', motivo='repetido')
    assert alterado is False

    # A alteração pendente continua presente (não foi revertida por rollback).
    linha_apos = sessao.get(models.TaskQueue, 'tarefa_a')
    assert linha_apos.ordem_ativacao == 999

    # Não foi criada auditoria adicional.
    assert _contar_auditorias(sessao, 'tarefa_a') == n_auditorias_antes

    # Commit persiste a alteração pendente não relacionada.
    sessao.commit()
    linha_final = sessao.get(models.TaskQueue, 'tarefa_a')
    assert linha_final.ordem_ativacao == 999
    assert _ler_autorizacao(sessao, 'tarefa_a') == 'autorizada'


# ── Transição inválida: não deixa registos pendentes na sessão ──────────────

def test_transicao_invalida_nao_deixa_registos_pendentes(sessao):
    """Uma transição inválida não deixa registo de task_queue pendente na
    sessão do chamador (mesmo quando a tarefa ainda não tem registo)."""
    _registar_tarefa('tarefa_a')
    # Não chamamos garante_registos_para_registry: a tarefa ainda não tem
    # registo em task_queue.

    n_auditorias_antes = _contar_auditorias(sessao, 'tarefa_a')
    n_task_queue_antes = sessao.query(models.TaskQueue).filter_by(
        task_id='tarefa_a').count()

    # Tentar suspender uma tarefa que está bloqueada (transição inválida).
    with pytest.raises(ErroRegisto):
        suspender_tarefa(sessao, 'tarefa_a', 'operador', motivo='x')

    # Não deve ter criado registo pendente em task_queue.
    n_task_queue_depois = sessao.query(models.TaskQueue).filter_by(
        task_id='tarefa_a').count()
    assert n_task_queue_depois == n_task_queue_antes == 0

    # Não deve ter criado auditoria.
    assert _contar_auditorias(sessao, 'tarefa_a') == n_auditorias_antes

    # A sessão continua limpa (não há objetos pendentes inesperados).
    sessao.expunge_all()
    assert sessao.query(models.TaskQueue).filter_by(
        task_id='tarefa_a').count() == 0

