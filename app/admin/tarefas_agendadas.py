"""Rotas de consulta e gestão de autorizações da fila de tarefas agendadas (TaskQueue).

Fase 1 — consulta (GET).
Fase 2 — gestão de autorizações (POST), reutilizando exclusivamente a lógica
de transições existente em app/tasks/authorization.py.
"""
from flask import Blueprint, render_template, abort, flash, redirect, url_for, request
from flask_login import login_required, current_user
from sqlalchemy import select

from app.admin.decorators import admin_required
from app.tasks import models, registry
from app.tasks.authorization import (
    autorizar_tarefa,
    bloquear_tarefa,
    suspender_tarefa,
)
from app.tasks.registry import ErroRegisto

tarefas_agendadas = Blueprint('tarefas_agendadas', __name__, url_prefix='/admin')


def _obter_contexto_tarefa(sessao, task_id):
    """Devolve (registo, spec, categoria, eh_sistema) para uma task_id.

    levanta abort(404) se o registo não existir na TaskQueue.
    """
    try:
        registry.descobrir()
    except Exception:
        pass

    tarefas_registry = {t.id: t for t in registry.listar_tasks()}
    spec = tarefas_registry.get(task_id)

    registo = sessao.execute(
        select(models.TaskQueue).where(models.TaskQueue.task_id == task_id)
    ).scalars().first()

    if registo is None:
        abort(404)

    if spec is None:
        categoria = 'Não registada no código atual'
        eh_sistema = False
    else:
        categoria = spec.categoria or 'Não definida'
        eh_sistema = spec.categoria == 'sistema'

    return registo, spec, categoria, eh_sistema


@tarefas_agendadas.route('/tarefas-agendadas')
@login_required
@admin_required
def listar():
    """Lista todos os registos da TaskQueue, incluindo os ausentes do registry."""
    sessao = models.obter_sessao()
    try:
        tarefas_registry = {t.id: t for t in registry.listar_tasks()}

        registos = sessao.execute(
            select(models.TaskQueue).order_by(models.TaskQueue.task_id)
        ).scalars().all()

        itens = []
        for r in registos:
            spec = tarefas_registry.get(r.task_id)
            if spec is None:
                categoria = 'Não registada no código atual'
                eh_sistema = False
            else:
                categoria = spec.categoria or 'Não definida'
                eh_sistema = spec.categoria == 'sistema'

            itens.append({
                'task_id': r.task_id,
                'categoria': categoria,
                'eh_sistema': eh_sistema,
                'autorizacao': r.autorizacao,
                'estado_operacional': r.estado_operacional,
            })

        return render_template(
            'admin/tarefas_agendadas/index.html',
            itens=itens,
        )
    except Exception:
        sessao.rollback()
        raise
    finally:
        sessao.close()


@tarefas_agendadas.route('/tarefas-agendadas/<task_id>')
@login_required
@admin_required
def detalhe(task_id):
    """Detalhe de uma tarefa com histórico de auditoria (somente leitura)."""
    sessao = models.obter_sessao()
    try:
        registo, spec, categoria, eh_sistema = _obter_contexto_tarefa(sessao, task_id)

        auditoria = sessao.execute(
            select(models.TaskQueueAudit)
            .where(models.TaskQueueAudit.task_id == task_id)
            .order_by(models.TaskQueueAudit.id)
        ).scalars().all()

        return render_template(
            'admin/tarefas_agendadas/detalhe.html',
            registo=registo,
            categoria=categoria,
            eh_sistema=eh_sistema,
            auditoria=auditoria,
        )
    except Exception:
        sessao.rollback()
        raise
    finally:
        sessao.close()


def _alterar_autorizacao(task_id, acao, funcao_alteracao):
    """Executa uma alteração de autorização via POST.

    Validações:
    - Tarefa deve existir na TaskQueue.
    - Tarefa deve estar registada no registry.
    - Tarefa não pode ser da categoria sistema.
    - Motivo obrigatório e não vazio.
    - CSRF validado pelo Flask-WTF (decorador/implícito no form).
    """
    sessao = models.obter_sessao()
    try:
        registo, spec, categoria, eh_sistema = _obter_contexto_tarefa(sessao, task_id)

        # Rejeitar alterações a tarefas da categoria sistema.
        if eh_sistema:
            flash(
                'Não é possível alterar a autorização de uma tarefa da categoria '
                'sistema: a autorização individual não controla a sua execução.',
                'erro',
            )
            return redirect(url_for('tarefas_agendadas.detalhe', task_id=task_id))

        # Rejeitar registos ausentes do registry (spec is None já tratado acima,
        # mas manter clareza).
        if spec is None:
            flash(
                'Não é possível alterar a autorização de uma tarefa que não está '
                'registada no código atual.',
                'erro',
            )
            return redirect(url_for('tarefas_agendadas.detalhe', task_id=task_id))

        motivo = (request.form.get('motivo') or '').strip()
        if not motivo:
            flash('O motivo é obrigatório.', 'erro')
            return redirect(url_for('tarefas_agendadas.detalhe', task_id=task_id))

        try:
            alterado = funcao_alteracao(
                sessao,
                task_id=task_id,
                responsavel=current_user.username,
                origem='web',
                motivo=motivo,
            )
        except ErroRegisto as erro:
            sessao.rollback()
            flash(str(erro), 'erro')
            return redirect(url_for('tarefas_agendadas.detalhe', task_id=task_id))

        if not alterado:
            flash('A autorização já se encontra neste estado.', 'info')
        else:
            sessao.commit()
            flash('Autorização atualizada com sucesso.', 'sucesso')

        return redirect(url_for('tarefas_agendadas.detalhe', task_id=task_id))
    except Exception:
        sessao.rollback()
        raise
    finally:
        sessao.close()


@tarefas_agendadas.route('/tarefas-agendadas/<task_id>/autorizar', methods=['POST'])
@login_required
@admin_required
def autorizar(task_id):
    """Autoriza uma tarefa (bloqueada/suspensa → autorizada)."""
    return _alterar_autorizacao(task_id, 'autorizar', autorizar_tarefa)


@tarefas_agendadas.route('/tarefas-agendadas/<task_id>/suspender', methods=['POST'])
@login_required
@admin_required
def suspender(task_id):
    """Suspende uma tarefa (autorizada → suspensa)."""
    return _alterar_autorizacao(task_id, 'suspender', suspender_tarefa)


@tarefas_agendadas.route('/tarefas-agendadas/<task_id>/bloquear', methods=['POST'])
@login_required
@admin_required
def bloquear(task_id):
    """Bloqueia uma tarefa (autorizada/suspensa → bloqueada)."""
    return _alterar_autorizacao(task_id, 'bloquear', bloquear_tarefa)
