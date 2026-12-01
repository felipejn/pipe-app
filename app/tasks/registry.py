"""Registo central de tarefas (Task Registry).

Cada tarefa é registada com um decorador `@task(...)` e fica visível para o
scheduler, para a API e para a futura interface de administração, sem que o
núcleo precise de conhecer os jobs concretos. Adicionar uma tarefa = criar
`app/tasks/jobs/<tarefa>.py` com um `@task`; nada mais.
"""
import importlib
import pkgutil
import re
from dataclasses import dataclass
from typing import Callable, Optional

from app.tasks.schedules import Agendamento, validar_agendamento

# Identificador em minúsculas: letra inicial, depois letras/números/sublinhado
_ID_RE = re.compile(r'^[a-z][a-z0-9_]*$')


class ErroRegisto(ValueError):
    """Metadados de tarefa inválidos ou id duplicado."""


@dataclass(frozen=True)
class TaskSpec:
    """Metadados completos de uma tarefa registada."""

    id: str
    nome: str
    funcao: Callable
    descricao: str = ''
    categoria: str = ''
    agendamento: Optional[Agendamento] = None
    timeout_s: float = 300.0
    tentativas_max: int = 1
    activa: bool = True
    manual: bool = True


_REGISTO: dict = {}


def _validar(spec: TaskSpec) -> None:
    if not isinstance(spec.id, str) or not _ID_RE.match(spec.id):
        raise ErroRegisto(
            f'Identificador de tarefa inválido: {spec.id!r} '
            '(use minúsculas, sem espaços, ex.: «combustiveis»).')
    if not isinstance(spec.nome, str) or not spec.nome.strip():
        raise ErroRegisto(f'Tarefa {spec.id!r} sem nome.')
    if not callable(spec.funcao):
        raise ErroRegisto(f'Tarefa {spec.id!r} não tem função executável.')
    if not isinstance(spec.timeout_s, (int, float)) or spec.timeout_s <= 0:
        raise ErroRegisto(
            f'Tarefa {spec.id!r}: timeout_s tem de ser > 0 '
            f'(recebido: {spec.timeout_s!r}).')
    if not isinstance(spec.tentativas_max, int) or spec.tentativas_max < 1:
        raise ErroRegisto(
            f'Tarefa {spec.id!r}: tentativas_max tem de ser >= 1 '
            f'(recebido: {spec.tentativas_max!r}).')
    if spec.agendamento is not None:
        try:
            validar_agendamento(spec.agendamento)
        except ValueError as erro:
            raise ErroRegisto(
                f'Tarefa {spec.id!r}: agendamento inválido — {erro}') from None


def registar_task(spec: TaskSpec) -> TaskSpec:
    """Valida e regista uma tarefa; rejeita ids duplicados."""
    _validar(spec)
    if spec.id in _REGISTO:
        raise ErroRegisto(
            f'Tarefa {spec.id!r} já registada '
            f'por {getattr(_REGISTO[spec.id].funcao, "__name__", "?")}.')
    _REGISTO[spec.id] = spec
    return spec


def task(id: str = None, nome: str = None, descricao: str = '',
         categoria: str = '', agendamento: Agendamento = None,
         timeout_s: float = 300.0, tentativas_max: int = 1,
         activa: bool = True, manual: bool = True):
    """Decorador que regista uma função como tarefa do PIPE.

    Campos obrigatórios: `id` (ou o nome da função) e `nome`. O resto é
    opcional — cada tarefa define apenas o que precisa.
    """
    def decorador(funcao: Callable) -> Callable:
        spec = TaskSpec(
            id=id or funcao.__name__,
            nome=nome or funcao.__name__,
            funcao=funcao,
            descricao=descricao,
            categoria=categoria,
            agendamento=agendamento,
            timeout_s=timeout_s,
            tentativas_max=tentativas_max,
            activa=activa,
            manual=manual,
        )
        registar_task(spec)
        funcao.task_spec = spec
        return funcao

    return decorador


def obter_task(task_id: str) -> TaskSpec:
    try:
        return _REGISTO[task_id]
    except KeyError:
        raise ErroRegisto(f'Tarefa desconhecida: {task_id!r}.') from None


def listar_tasks() -> list:
    """Todas as tarefas registadas, por ordem de id."""
    return [_REGISTO[chave] for chave in sorted(_REGISTO)]


def limpar_registo() -> None:
    """Esvazia o registo (apenas para testes)."""
    _REGISTO.clear()


def descobrir(pacote: str = 'app.tasks.jobs') -> list:
    """Importa o pacote de jobs para registar automaticamente as tarefas.

    Devolve a lista de tarefas registadas. Se o pacote ainda não existir
    (arranque inicial, antes da migração dos jobs), devolve lista vazia.
    """
    try:
        modulo = importlib.import_module(pacote)
        # A reposição do registry em testes/reload não deve tornar jobs já
        # importados invisíveis. Só recarrega submódulos cujos IDs faltam.
        if hasattr(modulo, '__path__'):
            submodulos = [nome for _, nome, _ in pkgutil.iter_modules(
                modulo.__path__, pacote + '.')]
            if submodulos:
                prefixo = pacote + '.'
                nomes_jobs = getattr(
                    modulo, 'TASK_MODULES',
                    tuple(nome[len(prefixo):] for nome in submodulos))
                modulos = [prefixo + nome for nome in nomes_jobs]
                esperados = set(nomes_jobs)
                presentes = {getattr(spec.funcao, '__module__', '').rsplit('.', 1)[-1]
                             for spec in listar_tasks()}
                if esperados - presentes:
                    for nome in modulos:
                        submodulo = importlib.import_module(nome)
                        for spec in list(_REGISTO.values()):
                            if getattr(spec.funcao, '__module__', None) == nome:
                                _REGISTO.pop(spec.id, None)
                        importlib.reload(submodulo)
    except ModuleNotFoundError as erro:
        # Só tolera o pacote em si a faltar; uma dependência em falta de um
        # job tem de rebentar à vista, não ser engolida silenciosamente.
        if erro.name in (pacote, pacote.split('.')[0]):
            return listar_tasks()
        raise
    return listar_tasks()
