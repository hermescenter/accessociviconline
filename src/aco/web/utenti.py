# SPDX-License-Identifier: AGPL-3.0-or-later
"""Collegamento fra l'account di django.contrib.auth (password, sessione) e ``utente`` di 01 § 5.1.

Si collegano per email: l'account Django ha username = email. Niente 2FA (decisione di Fabio).
"""
from datetime import datetime, timezone
from functools import wraps

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404

from aco.core.models import Utente
from aco.pratiche.models import RuoloUtente


def crea_account(email: str, password: str, nome: str = "", *, amministratore: bool = False) -> Utente:
    email = email.strip().lower()
    with transaction.atomic():
        u, _ = Utente.objects.get_or_create(email=email, defaults={"nome_visibile": nome or email,
                                                                    "creato_il": datetime.now(timezone.utc)})
        User = get_user_model()
        a = User.objects.filter(username=email).first() or User(username=email, email=email)
        a.set_password(password)
        a.is_superuser = a.is_staff = amministratore or a.is_superuser
        a.save()
        RuoloUtente.objects.get_or_create(utente=u, ruolo="utente")
        if amministratore:
            RuoloUtente.objects.get_or_create(utente=u, ruolo="amministratore")
    return u


def utente(request) -> Utente:
    """L'``utente`` di dominio della sessione (creato al primo accesso se l'account esiste già)."""
    if not hasattr(request, "_utente_aco"):
        email = (request.user.email or request.user.username).lower()
        request._utente_aco, _ = Utente.objects.get_or_create(
            email=email, defaults={"nome_visibile": email, "creato_il": datetime.now(timezone.utc)})
    return request._utente_aco


def e_amministratore(request) -> bool:
    return request.user.is_superuser or RuoloUtente.objects.filter(utente=utente(request), ruolo="amministratore").exists()


def solo_amministratore(vista):
    @login_required
    @wraps(vista)
    def avvolta(request, *a, **k):
        if not e_amministratore(request):
            raise Http404
        return vista(request, *a, **k)
    return avvolta


def nessun_account() -> bool:
    return not get_user_model().objects.exists()
