"""Agendamentos do sistema de tarefas: tipos, validação e triggers.

A validação de expressões cron é delegada ao `CronTrigger` do APScheduler 3.11
(em vez de um parser próprio), conforme a decisão do utilizador.
"""
from datetime import datetime

import pytest
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.tasks.schedules import (
    FUSO_PADRAO,
    TIPOS,
    Agendamento,
    ErroAgendamento,
    agendamento_de_dict,
    agendamento_para_dict,
    cron,
    diario,
    intervalo,
    mensal,
    para_trigger,
    semanal,
    validar_agendamento,
)


def test_diario_devolve_tipo_e_parametros():
    agg = diario(hora=7, minuto=30)
    assert agg.tipo == 'diario'
    assert agg.parametros == {'hora': 7, 'minuto': 30}


def test_diario_com_minuto_por_omissao():
    assert diario(hora=7).parametros == {'hora': 7, 'minuto': 0}


def test_hora_invalida_no_diario_e_rejeitada():
    with pytest.raises(ErroAgendamento) as erro:
        diario(hora=24)
    assert 'hora' in str(erro.value).lower()

    with pytest.raises(ErroAgendamento):
        diario(hora=7, minuto=-1)


def test_trigger_diario_usa_o_fuso_de_lisboa():
    gatilho = para_trigger(diario(hora=7))
    assert isinstance(gatilho, CronTrigger)
    assert 'Europe/Lisbon' in str(gatilho.timezone)


def test_semanal_aceita_dias_em_portugues():
    agg = semanal(dias=['ter', 'sex'], hora=7)
    assert agg.parametros == {'dias': ['tue', 'fri'], 'hora': 7, 'minuto': 0}

    gatilho = para_trigger(agg)
    # Segunda 30/11/2026 06:00 (Lisboa) → próxima terça 01/12/2026 07:00
    proximo = gatilho.get_next_fire_time(
        None, datetime(2026, 11, 30, 6, 0, tzinfo=FUSO_PADRAO))
    assert (proximo.year, proximo.month, proximo.day, proximo.hour) == (2026, 12, 1, 7)


def test_semanal_aceita_dias_em_ingles():
    agg = semanal(dias=['mon'], hora=8)
    assert agg.parametros['dias'] == ['mon']


def test_semanal_com_dia_invalido_e_rejeitado():
    with pytest.raises(ErroAgendamento) as erro:
        semanal(dias=['sexta'], hora=7)
    assert 'dia' in str(erro.value).lower()


def test_semanal_sem_dias_e_rejeitado():
    with pytest.raises(ErroAgendamento):
        semanal(dias=[], hora=7)


def test_mensal_valido_e_trigger():
    agg = mensal(dia=1, hora=7)
    assert agg.parametros == {'dia': 1, 'hora': 7, 'minuto': 0}
    assert isinstance(para_trigger(agg), CronTrigger)


def test_mensal_com_dia_fora_de_intervalo_e_rejeitado():
    with pytest.raises(ErroAgendamento):
        mensal(dia=32, hora=7)
    with pytest.raises(ErroAgendamento):
        mensal(dia=0, hora=7)


def test_intervalo_normaliza_minutos_para_segundos():
    agg = intervalo(minutos=30)
    assert agg.tipo == 'intervalo'
    assert agg.parametros == {'segundos': 1800}
    gatilho = para_trigger(agg)
    assert isinstance(gatilho, IntervalTrigger)
    assert gatilho.interval.total_seconds() == 1800


def test_intervalo_sem_valor_ou_zero_e_rejeitado():
    with pytest.raises(ErroAgendamento):
        intervalo()
    with pytest.raises(ErroAgendamento):
        intervalo(segundos=0)


def test_cron_valido_produz_um_crontrigger():
    agg = cron('0 7 * * tue')
    assert agg.tipo == 'cron'
    assert agg.parametros == {'expressao': '0 7 * * tue'}
    assert isinstance(para_trigger(agg), CronTrigger)


def test_cron_invalido_e_rejeitado_pelo_apscheduler():
    with pytest.raises(ErroAgendamento) as erro:
        cron('0 7 * *')          # só 4 campos
    assert 'cron' in str(erro.value).lower()

    with pytest.raises(ErroAgendamento):
        cron('99 7 * * *')       # minuto fora de range

    with pytest.raises(ErroAgendamento):
        cron('0 7 * * * *')      # 6 campos (segundos) não são crontab


def test_cron_nao_string_e_rejeitado():
    with pytest.raises(ErroAgendamento):
        cron(12345)


def test_validar_agendamento_rejeita_tipo_desconhecido():
    with pytest.raises(ErroAgendamento) as erro:
        validar_agendamento(Agendamento('trimestral', {}))
    assert 'trimestral' in str(erro.value)


def test_validar_agendamento_rejeita_parametros_invalidos():
    with pytest.raises(ErroAgendamento):
        validar_agendamento(Agendamento('diario', {'hora': 99}))


def test_round_trip_por_dict_preserva_o_agendamento():
    original = semanal(dias=['ter', 'sex'], hora=7, minuto=15)
    recuperado = agendamento_de_dict(agendamento_para_dict(original))
    assert recuperado == original


def test_agendamento_de_dict_sem_tipo_e_rejeitado():
    with pytest.raises(ErroAgendamento):
        agendamento_de_dict({'parametros': {}})


def test_agendamento_de_dict_valida_os_parametros():
    with pytest.raises(ErroAgendamento):
        agendamento_de_dict({'tipo': 'diario', 'parametros': {'hora': 98}})


def test_constantes_publicas():
    assert set(TIPOS) == {'diario', 'semanal', 'mensal', 'intervalo', 'cron'}
    assert str(FUSO_PADRAO) == 'Europe/Lisbon'
