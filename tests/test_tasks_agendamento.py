"""Testes do serviço de agendamento (Fase 2, Bloco 1).

Cobre `obter_config_tarefa`, `configurar_agendamento`, `repor_configuracao`,
`configuracao_efetiva` e `listar_configuracoes`.

A BD usa URI em memória (`sqlite:///:memory:`), cache de engines limpo a
cada teste. Nenhuma tabela nem migration é criada aqui: `criar_esquema()`
cria as tabelas necessárias.
"""
import pytest

from app.tasks import models
from app.tasks import registry
from app.tasks.registry import TaskSpec, ErroRegisto, registar_task
from app.tasks.schedules import (
    ErroAgendamento, diario, agendamento_para_dict, agendamento_de_dict,
)
from app.tasks import agendamento as servico


@pytest.fixture(autouse=True)
def _isolar(monkeypatch):
    """URI em memória, cache de engines e registry limpos a cada teste."""
    monkeypatch.setenv('TASKS_DATABASE_URI', 'sqlite:///:memory:')
    models.limpar_cache()
    registry.limpar_registo()
    yield
    models.limpar_cache()
    registry.limpar_registo()


@pytest.fixture
def sessao():
    """Sessão com esquema criado; fechada após o teste."""
    uri = 'sqlite:///:memory:'
    models.criar_esquema(uri)
    sessao = models.obter_sessao(uri)
    yield sessao
    sessao.close()


def _registar_tarefa(task_id='t_teste', nome='Tarefa Teste',
                     categoria='teste', activa=True,
                     ag=None, timeout_s=300.0, tentativas_max=1):
    """Regista uma tarefa no registry para uso nos testes."""
    registar_task(TaskSpec(
        id=task_id, nome=nome, funcao=lambda: None,
        categoria=categoria, agendamento=ag,
        timeout_s=timeout_s, tentativas_max=tentativas_max,
        activa=activa, manual=True))


def _commit(sessao):
    sessao.commit()


# ── obter_config_tarefa ──────────────────────────────────────────────────

def test_obter_config_tarefa_devolve_none_quando_nao_existe(sessao):
    _registar_tarefa('t_sem_config')
    assert servico.obter_config_tarefa(sessao, 't_sem_config') is None


def test_obter_config_tarefa_devolve_config_existente(sessao):
    _registar_tarefa('t_com_config')
    agora = models.agora()
    models.configurar_config(
        sessao, task_id='t_com_config',
        agendamento='{"tipo": "diario", "parametros": {"hora": 7, "minuto": 0}}',
        activa=True, responsavel='admin', origem='web', motivo='inicial',
        agora=agora)
    _commit(sessao)

    config = servico.obter_config_tarefa(sessao, 't_com_config')
    assert config is not None
    assert config.task_id == 't_com_config'
    assert config.activa is True


# ── configurar_agendamento ──────────────────────────────────────────────

def test_configurar_agendamento_valido_cria_versao_zero(sessao):
    """Criação inicial: versão 0, auditoria gravada, commit feito."""
    _registar_tarefa('t_nova')
    agora = models.agora()

    config, alterado = servico.configurar_agendamento(
        task_id='t_nova',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 7, 'minuto': 0}},
        activa=False, timeout_s=600, tentativas_max=1,
        responsavel='admin', origem='web', motivo='inicial',
    )

    assert alterado is True
    assert config.versao == 0
    assert config.activa is False
    assert config.timeout_s == 600
    assert config.tentativas_max == 1
    assert config.agendamento is not None

    # Auditoria gravada na mesma sessão (antes do commit do serviço).
    auditoria = sessao.query(models.TaskQueueAudit).filter_by(
        task_id='t_nova', acao='reconfigurar').all()
    assert len(auditoria) == 1
    assert auditoria[0].responsavel == 'admin'
    assert auditoria[0].origem == 'web'
    assert auditoria[0].motivo == 'inicial'
    assert auditoria[0].resultado == 'sucesso'


def test_configurar_agendamento_atualiza_e_incrementa_versao(sessao):
    """Alteração efetiva incrementa a versão e grava auditoria."""
    _registar_tarefa('t_existente')
    agora = models.agora()

    servico.configurar_agendamento(
        task_id='t_existente',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 7, 'minuto': 0}},
        activa=False, responsavel='admin', origem='web', motivo='desativar',
    )
    v1 = sessao.get(models.TaskConfig, 't_existente').versao

    servico.configurar_agendamento(
        task_id='t_existente',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 8, 'minuto': 0}},
        activa=True, responsavel='admin', origem='web', motivo='reativar',
    )
    v2 = sessao.get(models.TaskConfig, 't_existente').versao

    assert v2 == v1 + 1
    assert sessao.get(models.TaskConfig, 't_existente').activa is True


def test_configurar_agendamento_task_id_inexistente_lanca_erro_registo(sessao):
    """task_id não registado: ErroRegisto antes de qualquer escrita."""
    with pytest.raises(ErroRegisto):
        servico.configurar_agendamento(
            task_id='tarefa_inexistente',
            agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 7, 'minuto': 0}},
            activa=True, responsavel='admin', origem='web', motivo='x')

    # Nada persistido.
    assert sessao.get(models.TaskConfig, 'tarefa_inexistente') is None


def test_configurar_agendamento_agendamento_invalido_lanca_erro_agendamento(sessao):
    """agendamento_dict inválido: ErroAgendamento, sem escrita."""
    _registar_tarefa('t_valida')
    with pytest.raises(ErroAgendamento):
        servico.configurar_agendamento(
            task_id='t_valida',
            agendamento_dict={'tipo': 'inexistente', 'parametros': {}},
            activa=True, responsavel='admin', origem='web', motivo='x')

    assert sessao.get(models.TaskConfig, 't_valida') is None


def test_configurar_agendamento_sessao_fechada_apos_excecao(sessao):
    """Em caso de exceção, a sessão própria é fechada."""
    _registar_tarefa('t_sessao')
    sessao_servico = None

    try:
        servico.configurar_agendamento(
            task_id='t_sessao',
            agendamento_dict={'tipo': 'inexistente', 'parametros': {}},
            activa=True, responsavel='admin', origem='web', motivo='x')
    except ErroAgendamento:
        pass

    # A sessão do chamador continua utilizável (não foi fechada pelo serviço).
    assert sessao.get(models.TaskConfig, 't_sessao') is None


# ── repor_configuracao ──────────────────────────────────────────────────

def test_repor_configuracao_remove_override_e_recupera_spec(sessao):
    """Reposição: agendamento NULL, activa do spec, versão incrementa."""
    _registar_tarefa('t_repor', activa=True,
                     ag=diario(hora=8, minuto=0))
    agora = models.agora()

    # Primeiro configura um override personalizado.
    servico.configurar_agendamento(
        task_id='t_repor',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 9, 'minuto': 0}},
        activa=False, timeout_s=120, tentativas_max=3,
        responsavel='admin', origem='web', motivo='override',
    )
    _commit(sessao)
    config_antes = sessao.get(models.TaskConfig, 't_repor')
    assert config_antes.agendamento is not None
    assert config_antes.activa is False
    assert config_antes.timeout_s == 120

    # Repõe a configuração original.
    config, alterado = servico.repor_configuracao(
        task_id='t_repor',
        responsavel='admin', origem='web', motivo='reposicao',
    )
    _commit(sessao)

    assert alterado is True
    assert config.agendamento is None  # override removido
    assert config.activa is True       # valor do spec
    assert config.timeout_s is None    # limpo
    assert config.tentativas_max is None  # limpo
    assert config.versao == config_antes.versao + 1


def test_repor_configuracao_task_id_inexistente_lanca_erro_registo(sessao):
    """task_id não registado: ErroRegisto."""
    with pytest.raises(ErroRegisto):
        servico.repor_configuracao(
            task_id='tarefa_inexistente',
            responsavel='admin', origem='web', motivo='x')


def test_repor_configuracao_sem_override_nao_altera(sessao):
    """Se já não há override, reposição não altera (alterado=False)."""
    _registar_tarefa('t_sem_override', activa=True)
    agora = models.agora()

    config, alterado = servico.repor_configuracao(
        task_id='t_sem_override',
        responsavel='admin', origem='web', motivo='reposicao')
    _commit(sessao)

    # Criação inicial com valores do spec: alterado=True (versão 0).
    assert alterado is True
    assert config.versao == 0
    assert config.agendamento is None
    assert config.activa is True

    # Segunda reposição: sem alteração efetiva.
    config2, alterado2 = servico.repor_configuracao(
        task_id='t_sem_override',
        responsavel='admin', origem='web', motivo='reposicao2')
    _commit(sessao)
    assert alterado2 is False
    assert config2.versao == 0


# ── configuracao_efetiva ────────────────────────────────────────────────

def test_configuracao_efetiva_sem_override_devolve_spec(sessao):
    """Sem registo em task_config: devolve valores do TaskSpec."""
    _registar_tarefa('t_efetiva_sem', activa=True,
                     ag=diario(hora=8, minuto=0))

    efetiva = servico.configuracao_efetiva('t_efetiva_sem')

    assert efetiva['task_id'] == 't_efetiva_sem'
    assert efetiva['nome'] == 'Tarefa Teste'
    assert efetiva['categoria'] == 'teste'
    assert efetiva['agendamento'] == agendamento_para_dict(diario(hora=8, minuto=0))
    assert efetiva['activa'] is True
    assert efetiva['timeout_s'] == 300.0
    assert efetiva['tentativas_max'] == 1
    assert efetiva['versao'] == 0
    assert efetiva['override_personalizado'] is False
    assert efetiva['fonte'] == 'registry'
    assert efetiva['tem_config'] is False


def test_configuracao_efetiva_com_override_devolve_personalizado(sessao):
    """Com override em task_config: devolve o agendamento personalizado."""
    _registar_tarefa('t_efetiva_com', activa=True,
                     ag=diario(hora=8, minuto=0))
    agora = models.agora()
    servico.configurar_agendamento(
        task_id='t_efetiva_com',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 9, 'minuto': 30}},
        activa=False, timeout_s=900, tentativas_max=5,
        responsavel='admin', origem='web', motivo='override',
    )
    _commit(sessao)

    efetiva = servico.configuracao_efetiva('t_efetiva_com')

    assert efetiva['agendamento'] == {
        'tipo': 'diario', 'parametros': {'hora': 9, 'minuto': 30}}
    assert efetiva['activa'] is False
    assert efetiva['timeout_s'] == 900
    assert efetiva['tentativas_max'] == 5
    assert efetiva['override_personalizado'] is True
    assert efetiva['fonte'] == 'override'
    assert efetiva['tem_config'] is True


def test_configuracao_efetiva_tarefa_desativada_indica_activa_false(sessao):
    """Tarefa desativada no override: activa=False."""
    _registar_tarefa('t_desativada', activa=True)
    agora = models.agora()
    servico.configurar_agendamento(
        task_id='t_desativada',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 7, 'minuto': 0}},
        activa=False, responsavel='admin', origem='web', motivo='desativar',
    )
    _commit(sessao)

    efetiva = servico.configuracao_efetiva('t_desativada')
    assert efetiva['activa'] is False


def test_configuracao_efetiva_task_id_inexistente_lanca_erro_registo(sessao):
    with pytest.raises(ErroRegisto):
        servico.configuracao_efetiva('tarefa_inexistente')


# ── versão e erro ────────────────────────────────────────────────────────

def test_configurar_agendamento_versao_incrementa_sequencial(sessao):
    """Duas alterações sequenciais incrementam a versão sem lost update."""
    _registar_tarefa('t_versao_seq')
    agora = models.agora()

    servico.configurar_agendamento(
        task_id='t_versao_seq',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 7, 'minuto': 0}},
        activa=False, responsavel='admin', origem='web', motivo='v1',
    )
    _commit(sessao)
    assert sessao.get(models.TaskConfig, 't_versao_seq').versao == 0

    servico.configurar_agendamento(
        task_id='t_versao_seq',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 8, 'minuto': 0}},
        activa=True, timeout_s=900, responsavel='admin', origem='web', motivo='v2',
    )
    _commit(sessao)
    assert sessao.get(models.TaskConfig, 't_versao_seq').versao == 1
    assert sessao.get(models.TaskConfig, 't_versao_seq').activa is True
    assert sessao.get(models.TaskConfig, 't_versao_seq').timeout_s == 900


def test_configurar_agendamento_propaga_value_error_configurar_config(monkeypatch):
    """configurar_agendamento propaga ValueError de configurar_config."""
    from unittest.mock import patch

    _registar_tarefa('t_erro_propaga')

    def _boom(*args, **kwargs):
        raise ValueError('Conflito de concorrência simulado')

    with patch.object(models, 'configurar_config', side_effect=_boom):
        with pytest.raises(ValueError, match='Conflito de concorrência simulado'):
            servico.configurar_agendamento(
                task_id='t_erro_propaga',
                agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 7, 'minuto': 0}},
                activa=True, responsavel='admin', origem='web', motivo='x',
            )


# ── listar_configuracoes ────────────────────────────────────────────────

def test_listar_configuracoes_devolve_todas_as_tarefas(sessao):
    """Lista todas as tarefas do registry com estado efetivo."""
    _registar_tarefa('t_alfa', categoria='categoria_a', ag=diario(hora=7, minuto=0))
    _registar_tarefa('t_beta', categoria='categoria_b', activa=False)

    resultado = servico.listar_configuracoes(sessao)

    ids = {item['task_id'] for item in resultado}
    assert ids == {'t_alfa', 't_beta'}

    alfa = next(i for i in resultado if i['task_id'] == 't_alfa')
    assert alfa['categoria'] == 'categoria_a'
    assert alfa['activa'] is True
    assert alfa['override_personalizado'] is False
    assert alfa['fonte'] == 'registry'
    assert alfa['tem_config'] is False

    beta = next(i for i in resultado if i['task_id'] == 't_beta')
    assert beta['activa'] is False


def test_listar_configuracoes_inclui_override(sessao):
    """Lista inclui override de task_config quando existe."""
    _registar_tarefa('t_com_override', ag=diario(hora=7, minuto=0))
    agora = models.agora()
    servico.configurar_agendamento(
        task_id='t_com_override',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 8, 'minuto': 0}},
        activa=False, responsavel='admin', origem='web', motivo='override',
    )
    _commit(sessao)

    resultado = servico.listar_configuracoes(sessao)
    item = next(i for i in resultado if i['task_id'] == 't_com_override')

    assert item['override_personalizado'] is True
    assert item['fonte'] == 'override'
    assert item['tem_config'] is True
    assert item['agendamento'] == {
        'tipo': 'diario', 'parametros': {'hora': 8, 'minuto': 0}}
    assert item['activa'] is False


def test_listar_configuracoes_inclui_registo_orfao(sessao):
    """Registo em task_config sem task_id no registry aparece na listagem."""
    _registar_tarefa('t_registada', ag=diario(hora=7, minuto=0))
    agora = models.agora()
    # Registo órfão criado diretamente (configurar_config valida o registry).
    models.guardar_config(
        sessao, task_id='t_orfa',
        agendamento='{"tipo": "diario", "parametros": {"hora": 9, "minuto": 0}}',
        activa=False, timeout_s=120, tentativas_max=3, agora=agora)
    _commit(sessao)

    resultado = servico.listar_configuracoes(sessao)

    orfa = next(i for i in resultado if i['task_id'] == 't_orfa')
    assert orfa['tem_config'] is True
    assert orfa['nome'] == 'Não registada no código atual'
    assert orfa['categoria'] == ''
    assert orfa['agendamento'] == {
        'tipo': 'diario', 'parametros': {'hora': 9, 'minuto': 0}}
    assert orfa['activa'] is False
    assert orfa['timeout_s'] == 120
    assert orfa['tentativas_max'] == 3
    assert orfa['override_personalizado'] is True
    assert orfa['fonte'] == 'override'


def test_listar_configuracoes_nao_duplica_tarefa_registada(sessao):
    """Tarefa presente no registry e em task_config aparece uma só vez."""
    _registar_tarefa('t_dupla', ag=diario(hora=7, minuto=0))
    servico.configurar_agendamento(
        task_id='t_dupla',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 8, 'minuto': 0}},
        activa=False, responsavel='admin', origem='web', motivo='override',
    )
    _commit(sessao)

    resultado = servico.listar_configuracoes(sessao)

    ocorrencias = [i for i in resultado if i['task_id'] == 't_dupla']
    assert len(ocorrencias) == 1
    assert ocorrencias[0]['tem_config'] is True
    assert ocorrencias[0]['fonte'] == 'override'


# ── versao_esperada (concorrencia otimista) ──────────────────────────────────

def test_configurar_agendamento_versao_esperada_correta(sessao):
    _registar_tarefa('t_ve_ag')
    servico.configurar_agendamento(
        task_id='t_ve_ag',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 7, 'minuto': 0}},
        responsavel='admin', origem='web', motivo='criar')
    v = models.obter_config(sessao, 't_ve_ag').versao

    config, alterado = servico.configurar_agendamento(
        task_id='t_ve_ag',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 9, 'minuto': 0}},
        versao_esperada=v, responsavel='admin', origem='web', motivo='editar')

    assert alterado is True
    assert config.versao == v + 1


def test_configurar_agendamento_versao_esperada_desatualizada(sessao):
    _registar_tarefa('t_ve_ag_stale')
    servico.configurar_agendamento(
        task_id='t_ve_ag_stale',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 7, 'minuto': 0}},
        responsavel='admin', origem='web', motivo='criar')
    v = models.obter_config(sessao, 't_ve_ag_stale').versao

    with pytest.raises(ValueError, match='Conflito de concorrencia'):
        servico.configurar_agendamento(
            task_id='t_ve_ag_stale',
            agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 9, 'minuto': 0}},
            versao_esperada=v + 5, responsavel='admin', origem='web', motivo='x')

    assert models.obter_config(sessao, 't_ve_ag_stale').versao == v
    auditorias = sessao.query(models.TaskQueueAudit).filter_by(
        task_id='t_ve_ag_stale', acao='reconfigurar').all()
    assert len(auditorias) == 1  # apenas a criacao


def test_repor_configuracao_versao_esperada_correta(sessao):
    _registar_tarefa('t_ve_rep', ag=diario(7, 0))
    servico.configurar_agendamento(
        task_id='t_ve_rep',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 9, 'minuto': 0}},
        responsavel='admin', origem='web', motivo='override')
    v = models.obter_config(sessao, 't_ve_rep').versao

    config, alterado = servico.repor_configuracao(
        't_ve_rep', responsavel='admin', origem='web', motivo='restaurar',
        versao_esperada=v)

    assert alterado is True
    assert config.versao == v + 1
    assert config.agendamento is None


def test_repor_configuracao_versao_esperada_desatualizada(sessao):
    _registar_tarefa('t_ve_rep_stale', ag=diario(7, 0))
    servico.configurar_agendamento(
        task_id='t_ve_rep_stale',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 9, 'minuto': 0}},
        responsavel='admin', origem='web', motivo='override')
    v = models.obter_config(sessao, 't_ve_rep_stale').versao

    with pytest.raises(ValueError, match='Conflito de concorrencia'):
        servico.repor_configuracao(
            't_ve_rep_stale', responsavel='admin', origem='web', motivo='x',
            versao_esperada=v + 5)

    assert models.obter_config(sessao, 't_ve_rep_stale').versao == v
    auditorias = sessao.query(models.TaskQueueAudit).filter_by(
        task_id='t_ve_rep_stale', acao='reconfigurar').all()
    assert len(auditorias) == 1


def test_configurar_agendamento_sem_versao_esperada_compatibilidade(sessao):
    _registar_tarefa('t_compat_ag')
    servico.configurar_agendamento(
        task_id='t_compat_ag',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 7, 'minuto': 0}},
        responsavel='admin', origem='web', motivo='a')
    v1 = models.obter_config(sessao, 't_compat_ag').versao
    servico.configurar_agendamento(
        task_id='t_compat_ag',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 8, 'minuto': 0}},
        responsavel='admin', origem='web', motivo='b')
    v2 = models.obter_config(sessao, 't_compat_ag').versao
    assert v1 == 0
    assert v2 == 1


# ── Novos testes para backup_tasks_db ────────────────────────────────────────

def test_configuracao_efetiva_backup_tasks_db_sem_override(sessao):
    """backup_tasks_db sem override devolve spec do registry."""
    _registar_tarefa('backup_tasks_db', ag=diario(3, 30))
    efetiva = servico.configuracao_efetiva('backup_tasks_db')

    assert efetiva['task_id'] == 'backup_tasks_db'
    assert efetiva['agendamento'] == {'tipo': 'diario', 'parametros': {'hora': 3, 'minuto': 30}}
    assert efetiva['activa'] is True
    assert efetiva['fonte'] == 'registry'
    assert efetiva['override_personalizado'] is False
    assert efetiva['tem_config'] is False
