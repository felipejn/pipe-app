"""Registo de emails pontuais enviados pela administração."""
from datetime import datetime

from app import db


class AdminEmailMessage(db.Model):
    __tablename__ = 'admin_emails'

    id = db.Column(db.Integer, primary_key=True)
    destinatario_id = db.Column(db.Integer, nullable=False, index=True)
    destinatario_username = db.Column(db.String(64), nullable=False)
    destinatario_email = db.Column(db.String(120), nullable=False)
    assunto = db.Column(db.String(250), nullable=False)
    corpo = db.Column(db.Text, nullable=False)
    estado = db.Column(db.String(16), nullable=False, default='a_enviar')
    motivo = db.Column(db.String(500), nullable=True)
    message_id = db.Column(db.String(128), nullable=True)
    criado_por_id = db.Column(db.Integer, nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    chave_idempotencia = db.Column(db.String(64), nullable=False, unique=True)
    reenvio_de_id = db.Column(
        db.Integer, db.ForeignKey('admin_emails.id'), nullable=True, index=True)

    reenvio_de = db.relationship(
        'AdminEmailMessage', remote_side=[id], backref='reenvios')

    def estado_email(self):
        return {
            'aceite': ('Aceite pelo Zoho', 'badge-activo'),
            'falhou': ('Falhou', 'badge-expirado'),
            'incerto': ('Resultado incerto', 'badge-pendente'),
            'a_enviar': ('Por confirmar', 'badge-pendente'),
        }.get(self.estado, ('Desconhecido', 'badge-inactivo'))
