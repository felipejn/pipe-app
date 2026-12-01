"""Agendamentos do sistema de tarefas.

Suporta diário, semanal, mensal, intervalo e expressões cron. As expressões
cron são validadas pelo `CronTrigger` do APScheduler 3.11 — não existe um
parser próprio. Todos os agendamentos usam `Europe/Lisbon`, para que as
mudanças de horário de verão/inverno não alterem a hora local prevista.

Nota: `CronTrigger` numera os dias com 0 = segunda-feira; por isso os dias
são sempre convertidos para nomes (`mon`, `tue`, …) e nunca escritos como
números.
"""
from dataclasses import dataclass, field
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

FUSO_PADRAO = ZoneInfo('Europe/Lisbon')
TIPOS = ('diario', 'semanal', 'mensal', 'intervalo', 'cron')

# Dias em português → nome usado pelo APScheduler (0=seg, mas evitamos números)
_DIAS_PT = {
    'seg': 'mon', 'ter': 'tue', 'qua': 'wed', 'qui': 'thu',
    'sex': 'fri', 'sab': 'sat', 'dom': 'sun',
}
_DIAS_EN = frozenset(_DIAS_PT.values())


class ErroAgendamento(ValueError):
    """Agendamento inválido (tipo, parâmetros ou expressão cron)."""


@dataclass(frozen=True)
class Agendamento:
    """Descrição declarativa de um agendamento (persistível por dict)."""

    tipo: str
    parametros: Mapping[str, Any] = field(default_factory=dict)


def _inteiro(valor: Any, nome: str, minimo: int, maximo: int) -> int:
    if not isinstance(valor, int) or isinstance(valor, bool) \
            or not (minimo <= valor <= maximo):
        raise ErroAgendamento(
            f'{nome} tem de ser um inteiro entre {minimo} e {maximo} '
            f'(recebido: {valor!r}).')
    return valor


def _dia_semana(valor: Any) -> str:
    chave = str(valor).strip().lower()
    if chave in _DIAS_PT:
        return _DIAS_PT[chave]
    if chave in _DIAS_EN:
        return chave
    raise ErroAgendamento(
        f'Dia da semana inválido: {valor!r} '
        '(use seg, ter, qua, qui, sex, sab ou dom).')


def _parametros(agg: Agendamento) -> dict:
    return dict(agg.parametros or {})


def validar_agendamento(agg: Agendamento) -> None:
    """Valida um agendamento; levanta `ErroAgendamento` em caso de problema."""
    if not isinstance(agg, Agendamento):
        raise ErroAgendamento(f'Agendamento inválido: {agg!r}.')
    if agg.tipo not in TIPOS:
        raise ErroAgendamento(
            f'Tipo de agendamento desconhecido: {agg.tipo!r} '
            f'(esperado um de: {", ".join(TIPOS)}).')

    p = _parametros(agg)
    if agg.tipo == 'diario':
        _inteiro(p.get('hora'), 'hora', 0, 23)
        _inteiro(p.get('minuto'), 'minuto', 0, 59)
    elif agg.tipo == 'semanal':
        dias = p.get('dias')
        if not isinstance(dias, (list, tuple)) or not dias:
            raise ErroAgendamento('semanal exige uma lista não vazia de dias.')
        for dia in dias:
            _dia_semana(dia)
        _inteiro(p.get('hora'), 'hora', 0, 23)
        _inteiro(p.get('minuto'), 'minuto', 0, 59)
    elif agg.tipo == 'mensal':
        _inteiro(p.get('dia'), 'dia', 1, 31)
        _inteiro(p.get('hora'), 'hora', 0, 23)
        _inteiro(p.get('minuto'), 'minuto', 0, 59)
    elif agg.tipo == 'intervalo':
        segundos = p.get('segundos')
        if not isinstance(segundos, int) or isinstance(segundos, bool) \
                or segundos <= 0:
            raise ErroAgendamento(
                f'intervalo exige um número inteiro de segundos > 0 '
                f'(recebido: {segundos!r}).')
    elif agg.tipo == 'cron':
        _validar_cron(p.get('expressao'))


def _validar_cron(expressao: Any) -> None:
    if not isinstance(expressao, str):
        raise ErroAgendamento(
            f'expressao tem de ser uma string crontab de 5 campos '
            f'(recebido: {expressao!r}).')
    if len(expressao.split()) != 5:
        raise ErroAgendamento(
            f'expressao tem de ter exactamente 5 campos crontab '
            f'(minuto hora dia-mês mês dia-semana); recebido: {expressao!r}.')
    try:
        CronTrigger.from_crontab(expressao, timezone=FUSO_PADRAO)
    except Exception as erro:  # APScheduler levanta várias excepções
        raise ErroAgendamento(
            f'Expressão cron inválida {expressao!r}: {erro}') from None


def para_trigger(agg: Agendamento,
                 fuso: ZoneInfo = FUSO_PADRAO) -> CronTrigger | IntervalTrigger:
    """Converte um agendamento num trigger do APScheduler (valida primeiro)."""
    validar_agendamento(agg)
    p = _parametros(agg)

    if agg.tipo == 'diario':
        return CronTrigger(hour=p['hora'], minute=p['minuto'], timezone=fuso)
    if agg.tipo == 'semanal':
        dias = ','.join(_dia_semana(d) for d in p['dias'])
        return CronTrigger(day_of_week=dias, hour=p['hora'],
                           minute=p['minuto'], timezone=fuso)
    if agg.tipo == 'mensal':
        return CronTrigger(day=p['dia'], hour=p['hora'],
                           minute=p['minuto'], timezone=fuso)
    if agg.tipo == 'intervalo':
        return IntervalTrigger(seconds=p['segundos'], timezone=fuso)
    # tipo 'cron' — já validado
    return CronTrigger.from_crontab(p['expressao'], timezone=fuso)


def agendamento_para_dict(agg: Agendamento) -> dict:
    """Serializa para persistência (JSON em `task_config.agendamento`)."""
    validar_agendamento(agg)
    return {'tipo': agg.tipo, 'parametros': _parametros(agg)}


def agendamento_de_dict(dados: Mapping[str, Any]) -> Agendamento:
    """Reconstrói a partir do dict persistido, validando os parâmetros."""
    if not isinstance(dados, Mapping) or 'tipo' not in dados:
        raise ErroAgendamento(
            f'Dicionário de agendamento sem campo «tipo»: {dados!r}.')
    agg = Agendamento(tipo=str(dados['tipo']),
                      parametros=dict(dados.get('parametros') or {}))
    validar_agendamento(agg)
    return agg


# ── Fábricas legíveis (validam ao construir) ──────────────────────────────

def diario(hora: int, minuto: int = 0) -> Agendamento:
    agg = Agendamento('diario', {'hora': hora, 'minuto': minuto})
    validar_agendamento(agg)
    return agg


def semanal(dias, hora: int, minuto: int = 0) -> Agendamento:
    normalizados = [_dia_semana(d) for d in dias]
    agg = Agendamento('semanal', {'dias': normalizados,
                                  'hora': hora, 'minuto': minuto})
    validar_agendamento(agg)
    return agg


def mensal(dia: int, hora: int, minuto: int = 0) -> Agendamento:
    agg = Agendamento('mensal', {'dia': dia, 'hora': hora, 'minuto': minuto})
    validar_agendamento(agg)
    return agg


def intervalo(segundos: int = None, minutos: int = None,
              horas: int = None) -> Agendamento:
    especificados = [v for v in (segundos, minutos, horas) if v is not None]
    if len(especificados) != 1:
        raise ErroAgendamento(
            'intervalo exige exactamente um de: segundos, minutos ou horas.')
    if segundos is not None:
        total = segundos
    elif minutos is not None:
        total = minutos * 60
    else:
        total = horas * 3600
    agg = Agendamento('intervalo', {'segundos': total})
    validar_agendamento(agg)
    return agg


def cron(expressao: str) -> Agendamento:
    agg = Agendamento('cron', {'expressao': expressao})
    validar_agendamento(agg)
    return agg
