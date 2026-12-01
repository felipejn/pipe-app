"""Sistema modular de tarefas do PIPE (Task Scheduler).

Núcleo (Etapa 1): registo de tarefas, agendamentos, persistência própria
(`tasks.db`) e executor. O scheduler e os jobs concretos entram nas etapas
seguintes — ver o plano aprovado.
"""
from app.tasks.registry import (
    ErroRegisto,
    TaskSpec,
    descobrir,
    listar_tasks,
    obter_task,
    registar_task,
    task,
)
from app.tasks.schedules import (
    FUSO_PADRAO,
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

__all__ = [
    'Agendamento',
    'ErroAgendamento',
    'ErroRegisto',
    'FUSO_PADRAO',
    'TaskSpec',
    'agendamento_de_dict',
    'agendamento_para_dict',
    'cron',
    'descobrir',
    'diario',
    'intervalo',
    'listar_tasks',
    'mensal',
    'obter_task',
    'para_trigger',
    'registar_task',
    'semanal',
    'task',
    'validar_agendamento',
]
