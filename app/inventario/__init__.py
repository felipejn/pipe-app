"""Blueprint e controlo de acesso do módulo Inventário."""
from flask import Blueprint, abort
from flask_login import current_user

from app.modulos.models import get_modulos_ativos


bp = Blueprint('inventario', __name__, url_prefix='/inventario')


@bp.before_request
def exigir_modulo_activo():
    """Recusa URLs directas quando o utilizador não instalou o módulo."""
    if (current_user.is_authenticated
            and 'inventario' not in get_modulos_ativos(current_user.id)):
        abort(403)


from app.inventario import routes  # noqa: E402,F401
