"""Rotas de consulta e gestão de autorizações da fila de tarefas agendadas (TaskQueue).

Fase 1 — consulta (GET).
Fase 2 — gestão de autorizações (POST), reutilizando exclusivamente a lógica
de transições existente em app/tasks/authorization.py.
"""
import json
from datetime import datetime

from flask import Blueprint, render_template, abort, flash, redirect, url_for, request
from flask_login import login_required, current_user
from sqlalchemy import select

from app.admin.decorators import admin_required
from app.tasks import models, registry
from app.tasks.agendamento import configuracao_efetiva, configurar_agendamento, repor_configuracao
from app.tasks.authorization import (
    autorizar_tarefa,
    bloquear_tarefa,
    suspender_tarefa,
)
from app.tasks.registry import ErroRegisto
from app.tasks.schedules import (
    ErroAgendamento,
    FUSO_PADRAO,
    agendamento_para_dict,
    agendamento_de_dict,
    para_trigger,
)

tarefas_agendadas = Blueprint('tarefas_agendadas', __name__, url_prefix='/admin')

_NOME_ORFAO = 'Não registada no código atual'


@tarefas_agendadas.app_template_filter('zero2')
def _filtro_zero2(valor):
    """Formata um número inteiro com exactamente 2 dígitos (preenche com zero à esquerda)."""
    try:
        return f'{int(valor):02d}'
    except (TypeError, ValueError):
        return str(valor)


def _carregar_registry() -> dict:
    """Descobre o registry e devolve `{task_id: TaskSpec}`.

    As falhas de ``registry.descobrir()`` propagam (não são ocultadas): uma
    descoberta inválida nunca deve ser confundida com um registry vazio.
    """
    registry.descobrir()
    return {spec.id: spec for spec in registry.listar_tasks()}


def _resumo_agendamento(agg) -> str:
    """Resumo legível de um agendamento."""
    p = agg.parametros
    if agg.tipo == 'diario':
        return f'Diário {p["hora"]:02d}:{p["minuto"]:02d}'
    if agg.tipo == 'semanal':
        dias = ', '.join(p['dias'])
        return f'Semanal {dias} {p["hora"]:02d}:{p["minuto"]:02d}'
    if agg.tipo == 'mensal':
        return f'Mensal dia {p["dia"]} {p["hora"]:02d}:{p["minuto"]:02d}'
    if agg.tipo == 'intervalo':
        return f'Intervalo {p["segundos"]} s'
    if agg.tipo == 'cron':
        return f'Cron {p["expressao"]}'
    return agg.tipo


def _agendamento_efetivo(config, spec):
    """Devolve `(estado, proxima_execucao, resumo)` para uma tarefa registada.

    Estados: 'desativada' | 'sem_agendamento' | 'invalida' | 'agendada'.
    O cálculo é local (sem comunicação com o worker), em Europe/Lisbon.
    """
    activa = spec.activa if config is None else config.activa
    if not activa:
        return 'desativada', None, 'desativada'

    if config is not None and config.agendamento:
        try:
            agg = agendamento_de_dict(json.loads(config.agendamento))
        except (TypeError, ValueError):
            return 'invalida', None, 'inválido'
    else:
        agg = spec.agendamento

    if agg is None:
        return 'sem_agendamento', None, 'sem agendamento'

    try:
        trigger = para_trigger(agg, fuso=FUSO_PADRAO)
        proxima = trigger.get_next_fire_time(None, datetime.now(FUSO_PADRAO))
    except Exception:
        return 'invalida', None, 'inválido'
    return 'agendada', proxima, _resumo_agendamento(agg)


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
    """Lista a união de registry, task_config e TaskQueue (sem duplicados)."""
    sessao = models.obter_sessao()
    try:
        specs = _carregar_registry()
        configs = {c.task_id: c for c in sessao.query(models.TaskConfig).all()}
        filas = {q.task_id: q for q in sessao.execute(
            select(models.TaskQueue)).scalars().all()}

        ids = set(specs) | set(configs) | set(filas)
        itens = []
        for task_id in sorted(ids):
            spec = specs.get(task_id)
            config = configs.get(task_id)
            fila = filas.get(task_id)
            tem_registry = spec is not None

            if tem_registry:
                estado, proxima, resumo = _agendamento_efetivo(config, spec)
                nome = spec.nome
                categoria = spec.categoria or 'Não definida'
                eh_sistema = spec.categoria == 'sistema'
                if config is not None and config.agendamento:
                    origem = 'override'
                    try:
                        agg_estruturado = agendamento_de_dict(
                            json.loads(config.agendamento))
                    except (TypeError, ValueError):
                        agg_estruturado = None
                elif spec.agendamento is not None:
                    origem = 'registry'
                    agg_estruturado = spec.agendamento
                else:
                    origem = 'nenhum'
                    agg_estruturado = None
                activa = spec.activa if config is None else config.activa
            else:
                estado, proxima, resumo = 'sem_agendamento', None, '—'
                nome = _NOME_ORFAO
                categoria = _NOME_ORFAO
                eh_sistema = False
                origem = 'nenhum'
                activa = None
                agg_estruturado = None

            itens.append({
                'task_id': task_id,
                'nome': nome,
                'categoria': categoria,
                'eh_sistema': eh_sistema,
                'tem_registry': tem_registry,
                'tem_task_queue': fila is not None,
                'autorizacao': fila.autorizacao if fila else None,
                'estado_operacional': (
                    fila.estado_operacional if fila else None),
                'tem_config': config is not None,
                'agendamento_resumo': resumo,
                'agendamento_tipo': (
                    agg_estruturado.tipo if agg_estruturado else None),
                'agendamento_parametros': (
                    dict(agg_estruturado.parametros)
                    if agg_estruturado else {}),
                'origem': origem,
                'activa': activa,
                'versao': config.versao if config else 0,
                'proxima_execucao': proxima,
                'estado_proxima': estado,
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
    """Detalhe de uma tarefa (registada ou órfã) com estado e auditoria.

    O contexto de agendamento exige apenas tarefa registada; o de autorização
    exige linha na TaskQueue. Tarefas sem TaskQueue não apresentam ações de
    autorização.
    """
    sessao = models.obter_sessao()
    try:
        specs = _carregar_registry()
        spec = specs.get(task_id)
        config = models.obter_config(sessao, task_id)
        fila = sessao.get(models.TaskQueue, task_id)

        # 404 apenas quando a tarefa não existe no registry nem na TaskQueue.
        if spec is None and fila is None:
            abort(404)

        tem_registry = spec is not None
        tem_task_queue = fila is not None

        if tem_registry:
            estado, proxima, resumo = _agendamento_efetivo(config, spec)
            nome = spec.nome
            categoria = spec.categoria or 'Não definida'
            eh_sistema = spec.categoria == 'sistema'
            if config is not None and config.agendamento:
                try:
                    agg_estruturado = agendamento_de_dict(
                        json.loads(config.agendamento))
                except (TypeError, ValueError):
                    agg_estruturado = None
            else:
                agg_estruturado = spec.agendamento
        else:
            estado, proxima, resumo = 'sem_agendamento', None, '—'
            nome = _NOME_ORFAO
            categoria = _NOME_ORFAO
            eh_sistema = False
            agg_estruturado = None

        auditoria = sessao.execute(
            select(models.TaskQueueAudit)
            .where(models.TaskQueueAudit.task_id == task_id)
            .order_by(models.TaskQueueAudit.id)
        ).scalars().all()

        return render_template(
            'admin/tarefas_agendadas/detalhe.html',
            task_id=task_id,
            spec=spec,
            config=config,
            registo=fila,
            tem_registry=tem_registry,
            tem_task_queue=tem_task_queue,
            nome=nome,
            categoria=categoria,
            eh_sistema=eh_sistema,
            estado_proxima=estado,
            proxima_execucao=proxima,
            agendamento_resumo=resumo,
            agendamento_tipo=(
                agg_estruturado.tipo if agg_estruturado else None),
            agendamento_parametros=(
                dict(agg_estruturado.parametros)
                if agg_estruturado else {}),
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


def _parse_versao_esperada(valor) -> int:
    """Valida ``versao_esperada`` vinda de formulário.

    Aceita apenas uma representação inteira não negativa:
    - int (não booleano) >= 0;
    - string apenas com dígitos (ex. '0', '3').
    Rejeita floats, strings com ponto/vírgula, negativos, vazios e outros tipos.
    """
    if isinstance(valor, bool):
        raise ValueError('A versão esperada tem de ser um inteiro não negativo.')
    if isinstance(valor, int):
        if valor < 0:
            raise ValueError('A versão esperada não pode ser negativa.')
        return valor
    if isinstance(valor, str):
        texto = valor.strip()
        if not texto:
            raise ValueError('A versão esperada é obrigatória.')
        if not texto.isdigit():
            raise ValueError(
                'A versão esperada tem de ser um inteiro não negativo.')
        return int(texto)
    raise ValueError('A versão esperada tem de ser um inteiro não negativo.')

@tarefas_agendadas.route(
    '/tarefas-agendadas/<task_id>/repor', methods=['POST'])
@login_required
@admin_required
def repor(task_id):
    """Repõe a configuração original de agendamento de uma tarefa.

    Remove os overrides persistidos em ``task_config`` e recupera os valores
    originais do ``TaskSpec`` do registry, através de
    ``repor_configuracao()``. O motivo é obrigatório nesta operação.

    Erros de validação/conflito apresentam mensagem clara sem perder a
    configuração anterior; erros inesperados propagam.
    """
    sessao = models.obter_sessao()
    try:
        # 1. Descobrir o registry — falhas propagam (não são ocultadas).
        specs = _carregar_registry()
        spec = specs.get(task_id)

        # 2. Tarefa inexistente no registry (distinta de falha de descoberta).
        #    Redireciona para a listagem porque não há página de detalhe
        #    válida para uma tarefa sem registry e sem TaskQueue.
        if spec is None:
            flash(
                'Tarefa não registada no código atual: não é possível '
                'repor a configuração.', 'erro')
            return redirect(url_for('tarefas_agendadas.listar'))

        # 3. Versão esperada: representação inteira não negativa.
        versao_raw = request.form.get('versao_esperada')
        try:
            versao_esperada = _parse_versao_esperada(versao_raw)
        except ValueError as erro:
            flash(str(erro), 'erro')
            return redirect(
                url_for('tarefas_agendadas.detalhe', task_id=task_id))

        # 4. Motivo obrigatório (diferente do Bloco 4.2, onde é opcional).
        motivo = (request.form.get('motivo') or '').strip()
        if not motivo:
            flash('O motivo é obrigatório.', 'erro')
            return redirect(
                url_for('tarefas_agendadas.detalhe', task_id=task_id))

        # 5. Persistência exclusivamente via serviço (commit/rollback próprio).
        try:
            repor_configuracao(
                task_id=task_id,
                versao_esperada=versao_esperada,
                responsavel=current_user.username,
                origem='web',
                motivo=motivo,
            )
        except ValueError as erro:
            # Erros esperados de validação ou conflito de versão:
            # o serviço já fez rollback; a config anterior está intacta.
            flash(str(erro), 'erro')
            return redirect(
                url_for('tarefas_agendadas.detalhe', task_id=task_id))

        flash('Configuração de agendamento reposta com sucesso.', 'sucesso')
        return redirect(
            url_for('tarefas_agendadas.detalhe', task_id=task_id))
    except Exception:
        sessao.rollback()
        raise
    finally:
        sessao.close()


def _extrair_agendamento_submetido(agendamento_dict):
    """Extrai tipo e parâmetros de um dicionário de agendamento submetido.

    Devolve (tipo, parametros) com valores defaults quando não existem.
    """
    if not isinstance(agendamento_dict, dict):
        return None, {}
    return agendamento_dict.get('tipo'), agendamento_dict.get('parametros') or {}


def _render_configurar_form(task_id, spec, config,
                            submitted_tipo=None, submitted_parametros=None,
                            submitted_activa=None, submitted_motivo=None,
                            versao_esperada=None, erro=None, conflito=False):
    """Renderiza o template de configuração com os dados necessários.

    Preserva os valores submetidos sempre que possível para que o
    administrador não tenha de reescrever tudo em caso de erro.
    """
    efetiva = configuracao_efetiva(task_id)

    # Valores submetidos têm prioridade; caso contrário usam-se os da config efetiva.
    tipo = submitted_tipo if submitted_tipo is not None \
        else (efetiva['agendamento']['tipo'] if efetiva['agendamento'] else None)
    parametros = submitted_parametros if submitted_parametros is not None \
        else (efetiva['agendamento']['parametros'] if efetiva['agendamento'] else {})
    activa = submitted_activa if submitted_activa is not None \
        else efetiva['activa']
    motivo = submitted_motivo if submitted_motivo is not None \
        else (config.motivo if config and hasattr(config, 'motivo') else None)

    # Se há erro de validação (não conflito), mantém a versão esperada original.
    # Se há conflito, a versão esperada é atualizada para a versão persistida.
    versao_esperada_final = versao_esperada

    return render_template(
        'admin/tarefas_agendadas/configurar.html',
        task_id=task_id,
        spec=spec,
        config=config,
        efetiva=efetiva,
        tipo=tipo,
        parametros=parametros,
        activa=activa,
        motivo=motivo,
        versao_esperada=versao_esperada_final,
        erro=erro,
        conflito=conflito,
    )


@tarefas_agendadas.route(
    '/tarefas-agendadas/<task_id>/configurar', methods=['GET', 'POST'])
@login_required
@admin_required
def configurar(task_id):
    """Consulta e guarda a configuração de agendamento de uma tarefa.

    GET: renderiza o formulário pré-preenchido com a configuração efetiva.
    POST: valida e persiste via ``configurar_agendamento()``. Em caso de erro
    (validação ou conflito de versão), renderiza diretamente o formulário
    preservando os valores submetidos, sem redirect.
    """
    sessao = models.obter_sessao()
    try:
        # 1. Descobrir o registry — falhas propagam (não são ocultadas).
        specs = _carregar_registry()
        spec = specs.get(task_id)

        # 2. Tarefa inexistente no registry.
        if spec is None:
            flash(
                'Tarefa não registada no código atual: não é possível '
                'configurar o agendamento.', 'erro')
            return redirect(
                url_for('tarefas_agendadas.detalhe', task_id=task_id))

        config = models.obter_config(sessao, task_id)

        if request.method == 'GET':
            return _render_configurar_form(
                task_id, spec, config,
                versao_esperada=efetiva_versao(config),
                erro=None, conflito=False)

        # ── POST ──────────────────────────────────────────────────────

        # 3. Versão esperada: representação inteira não negativa.
        versao_raw = request.form.get('versao_esperada')
        try:
            versao_esperada = _parse_versao_esperada(versao_raw)
        except ValueError as erro:
            flash(str(erro), 'erro')
            return _render_configurar_form(
                task_id, spec, config,
                versao_esperada=versao_raw,
                erro=str(erro), conflito=False)

        # 4. Agendamento: JSON válido e dicionário.
        agendamento_raw = request.form.get('agendamento') or ''
        try:
            agendamento_dict = json.loads(agendamento_raw)
        except (json.JSONDecodeError, ValueError):
            flash('O agendamento não é um JSON válido.', 'erro')
            tipo_sub, parametros_sub = _extrair_agendamento_submetido(None)
            return _render_configurar_form(
                task_id, spec, config,
                submitted_tipo=tipo_sub,
                submitted_parametros=parametros_sub,
                submitted_activa=(request.form.get('activa') == 'on'),
                submitted_motivo=request.form.get('motivo'),
                versao_esperada=versao_esperada,
                erro='O agendamento não é um JSON válido.', conflito=False)
        if not isinstance(agendamento_dict, dict):
            flash('O agendamento deve ser um objeto JSON.', 'erro')
            tipo_sub, parametros_sub = _extrair_agendamento_submetido(agendamento_dict)
            return _render_configurar_form(
                task_id, spec, config,
                submitted_tipo=tipo_sub,
                submitted_parametros=parametros_sub,
                submitted_activa=(request.form.get('activa') == 'on'),
                submitted_motivo=request.form.get('motivo'),
                versao_esperada=versao_esperada,
                erro='O agendamento deve ser um objeto JSON.', conflito=False)

        tipo_sub, parametros_sub = _extrair_agendamento_submetido(agendamento_dict)

        motivo = (request.form.get('motivo') or '').strip() or None

        # 5. Persistência exclusivamente via serviço (commit/rollback próprio).
        try:
            configurar_agendamento(
                task_id=task_id,
                agendamento_dict=agendamento_dict,
                versao_esperada=versao_esperada,
                responsavel=current_user.username,
                origem='web',
                motivo=motivo,
            )
        except ErroRegisto as erro:
            # Tarefa não registada no registry (condição de corrida): não é
            # conflito de versão. Preservar versão original e não atualizar a
            # versão esperada.
            flash(str(erro), 'erro')
            return _render_configurar_form(
                task_id, spec, config,
                submitted_tipo=tipo_sub,
                submitted_parametros=parametros_sub,
                submitted_activa=(request.form.get('activa') == 'on'),
                submitted_motivo=motivo,
                versao_esperada=versao_esperada,
                erro=str(erro), conflito=False)
        except ValueError as erro:
            # Conflito de versão: atualizar versão esperada para a persistida.
            efetiva = configuracao_efetiva(task_id)
            flash(str(erro), 'erro')
            return _render_configurar_form(
                task_id, spec, config,
                submitted_tipo=tipo_sub,
                submitted_parametros=parametros_sub,
                submitted_activa=(request.form.get('activa') == 'on'),
                submitted_motivo=motivo,
                versao_esperada=efetiva['versao'],
                erro=str(erro), conflito=True)

        flash('Configuração de agendamento guardada com sucesso.', 'sucesso')
        return redirect(
            url_for('tarefas_agendadas.detalhe', task_id=task_id))
    except Exception:
        sessao.rollback()
        raise
    finally:
        sessao.close()


def efetiva_versao(config):
    """Devolve a versão da configuração efetiva (0 se não existir)."""
    return config.versao if config else 0
