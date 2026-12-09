from collections.abc import Generator
from calendar import monthrange
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
import re

import httpx

from planning_aux.auth import AuthenticationError, LogoutError
from planning_aux.planning import Intervention, UnknownPlanningInfo
from planning_aux.secrets import get_password


API_URL = "https://prod-back.ext.a2micile.com/api"
LOGIN_ENTRY = "Service/Azae/login"
PASSWORD_ENTRY = "Service/Azae"
CALENDAR_PREFIX = "AuxiliaireDeViePlanning/DeuxiemeSociete"


@dataclass(frozen=True)
class Account:
    agency: str
    matricule: str


@contextmanager
def authenticated_session(login: str) -> Generator[tuple[httpx.Client, Account], None, None]:
    """Connecte le compte usager et révoque son jeton à la sortie."""
    if not login.strip():
        raise ValueError("L'identifiant de connexion Azaé est obligatoire.")
    with httpx.Client(base_url=API_URL, timeout=30.0) as client:
        response = client.post("/login", json={
            "email": login,
            "password": get_password(PASSWORD_ENTRY),
        })
        if response.status_code != 200:
            raise AuthenticationError(f"Connexion Azaé refusée (HTTP {response.status_code}).")
        try:
            payload = response.json()
        except ValueError as exc:
            raise AuthenticationError("La réponse de connexion Azaé n'est pas un JSON valide.") from exc
        data = payload.get("data") if isinstance(payload, dict) else None
        user = data.get("user") if isinstance(data, dict) else None
        if not isinstance(user, dict):
            raise AuthenticationError("La réponse de connexion Azaé ne contient pas de compte.")
        token = user.get("token")
        if not isinstance(token, str) or not token:
            raise AuthenticationError("La connexion Azaé n'a pas fourni de jeton.")
        client.headers["Authorization"] = f"Bearer {token}"
        try:
            if user.get("user_type") != "Usager":
                raise UnknownPlanningInfo("Le type de compte Azaé n'est pas un compte Usager.")
            contacts = user.get("usagers_contact")
            if not isinstance(contacts, (dict, list)) or len(contacts) > 1:
                raise UnknownPlanningInfo("Le compte Azaé contient un contexte bénéficiaire non reconnu.")
            agency, infos = user.get("agence"), user.get("infos")
            code = agency.get("code_etablissement") if isinstance(agency, dict) else None
            matricule = infos.get("matricule") if isinstance(infos, dict) else None
            if not isinstance(code, str) or not code or not isinstance(matricule, str) or not matricule:
                raise UnknownPlanningInfo("Le contexte agence/bénéficiaire Azaé est incomplet.")
            yield client, Account(code, matricule)
        finally:
            response = client.get("/logout")
            if response.status_code != 200:
                raise LogoutError(f"Déconnexion Azaé non confirmée (HTTP {response.status_code}).")
            client.headers.pop("Authorization", None)


def parse_interventions(payload: object, *, month: str) -> list[Intervention]:
    """Convertit les prestations Azaé, sans les prestations annulées."""
    if not isinstance(payload, list):
        raise UnknownPlanningInfo("Le planning Azaé n'est pas une liste de prestations.")
    interventions = []
    seen_ids = set()
    for index, row in enumerate(payload, start=1):
        if not isinstance(row, dict):
            raise UnknownPlanningInfo(f"Ligne Azaé {index} : prestation non reconnue.")
        source_id = row.get("id")
        if type(source_id) is not int or source_id <= 0 or source_id in seen_ids:
            raise UnknownPlanningInfo(f"Ligne Azaé {index} : identifiant absent, invalide ou dupliqué.")
        seen_ids.add(source_id)
        if type(row.get("type_planning")) is not int or row["type_planning"] != 0:
            raise UnknownPlanningInfo(
                f"Ligne Azaé {index} : type de planning non reconnu ({row.get('type_planning')!r})."
            )
        if row.get("type_intervention") != "MAD-Direct 5.5% 2024":
            raise UnknownPlanningInfo(
                f"Ligne Azaé {index} : type de prestation non reconnu ({row.get('type_intervention')!r})."
            )
        status = row.get("presta_status")
        if not isinstance(status, str) or status not in {"not_started", "in_progress", "completed", "error"}:
            raise UnknownPlanningInfo(f"Ligne Azaé {index} : statut de prestation non reconnu ({status!r}).")
        validated, effective = row.get("validated"), row.get("effective")
        if type(validated) is not bool or type(effective) is not bool:
            raise UnknownPlanningInfo(f"Ligne Azaé {index} : état de validation non reconnu.")
        name = row.get("beneficiaire")
        if not isinstance(name, str):
            raise UnknownPlanningInfo(f"Ligne Azaé {index} : intervenant non reconnu.")
        try:
            start = datetime.strptime(row["start"], "%Y-%m-%d %H:%M:%S")
            end = datetime.strptime(row["end"], "%Y-%m-%d %H:%M:%S")
        except (KeyError, TypeError, ValueError) as exc:
            raise UnknownPlanningInfo(f"Ligne Azaé {index} : date ou horaire non reconnu.") from exc
        if start.strftime("%Y-%m") != month or end <= start:
            raise UnknownPlanningInfo(f"Ligne Azaé {index} : date hors du mois ou durée invalide.")
        if validated and not effective:
            continue
        interventions.append(Intervention(
            source_id=str(source_id),
            intervenant=" ".join(name.split()) or None,
            debut=start,
            duree=end - start,
            doublure=False,
        ))
    return interventions


def get_interventions(login: str, *, month: str) -> list[Intervention]:
    """Récupère le mois demandé via l'API utilisée par le planning Azaé."""
    if re.fullmatch(r"[0-9]{4}-(?:0[1-9]|1[0-2])", month) is None:
        raise ValueError("Le mois Azaé doit être au format AAAA-MM.")
    year, number = map(int, month.split("-"))
    start = datetime(year, number, 1)
    end = datetime(year, number, monthrange(year, number)[1])
    with authenticated_session(login) as (client, account):
        response = client.post("/get_liste_heures", json={
            "type": "Usager",
            "code_agence": account.agency,
            "matricule": account.matricule,
            "matricules": None,
            "start": start.strftime("%Y-%m-%d"),
            "end": end.strftime("%Y-%m-%d"),
        })
        response.raise_for_status()
        try:
            payload = response.json()
        except ValueError as exc:
            raise UnknownPlanningInfo("La réponse du planning Azaé n'est pas un JSON valide.") from exc
        return parse_interventions(payload, month=month)
