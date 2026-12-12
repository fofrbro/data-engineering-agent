"""Vérifie le pilote professionnel sur un serveur local avec deux comptes Entra."""

import argparse
import os
from uuid import UUID

import httpx


class PilotError(RuntimeError):
    """Le parcours de validation a rencontré un résultat inattendu."""


def expect(client, method, path, status, step, **kwargs):
    response = client.request(method, path, **kwargs)
    if response.status_code != status:
        raise PilotError(f"{step} · HTTP {response.status_code}, attendu {status}.")
    return response


def check_server(client):
    expect(client, "GET", "/health", 200, "Santé de l’API")
    anonymous = expect(client, "GET", "/api/config", 401, "Contrôle sans jeton")
    if anonymous.headers.get("WWW-Authenticate") != "Bearer":
        raise PilotError("L’API locale ne demande pas un jeton Bearer.")
    print("Sans jeton · HTTP 401")


def check_accounts(client, first_token: str, second_token: str) -> None:
    accounts = [
        ("A", "ventes", {"Authorization": f"Bearer {first_token}"}),
        ("B", "rejet", {"Authorization": f"Bearer {second_token}"}),
    ]
    for label, _, headers in accounts:
        config = expect(client, "GET", "/api/config", 200, f"Configuration {label}", headers=headers)
        if config.json().get("professional") is not True:
            raise PilotError("L’API locale doit démarrer en mode professionnel.")
        files = expect(client, "GET", "/api/files", 200, f"Lots initiaux {label}", headers=headers)
        if files.json()["files"]:
            raise PilotError("Le pilote attend deux espaces vides dans un processus neuf.")

    plan_ids = []
    file_ids = []
    for label, sample, headers in accounts:
        batch = expect(client, "POST", f"/api/samples/{sample}", 200, f"Exemple {label}", headers=headers)
        file_id = str(UUID(batch.json()["file_id"]))
        planned = expect(
            client, "POST", "/api/workflow/plan", 200, f"Planification {label}",
            headers=headers, json={"file_id": file_id},
        ).json()["plans"]
        if len(planned) != 1:
            raise PilotError(f"La planification du compte {label} doit produire un seul plan.")
        plan_ids.append(str(UUID(planned[0]["plan_id"])))
        file_ids.append(file_id)

    for index, (label, _, headers) in enumerate(accounts):
        files = expect(client, "GET", "/api/files", 200, f"Liste {label}", headers=headers).json()["files"]
        if [item["file_id"] for item in files] != [file_ids[index]]:
            raise PilotError(f"La liste du compte {label} doit contenir son seul lot.")
        plan_id = plan_ids[index]
        own = expect(client, "GET", f"/api/workflow/{plan_id}", 200, f"Plan propre {label}", headers=headers)
        if own.json()["plan_id"] != plan_id:
            raise PilotError(f"Le plan retourné au compte {label} ne correspond pas au plan créé.")
        other = f"/api/workflow/{plan_ids[1 - index]}"
        expect(client, "GET", other, 404, f"Plan de l’autre compte vu par {label}", headers=headers)
        print(f"Compte {label} · lot isolé · plan propre HTTP 200 · plan de l’autre compte HTTP 404")


def sign_in(msal, tenant: UUID, caller: UUID, scope: str, label: str) -> str:
    print(f"Connexion du compte de test {label} dans le navigateur.", flush=True)
    application = msal.PublicClientApplication(
        str(caller), authority=f"https://login.microsoftonline.com/{tenant}", timeout=15,
    )
    result = application.acquire_token_interactive(scopes=[scope], prompt="select_account", timeout=180)
    token = result.get("access_token")
    if not isinstance(token, str) or not token:
        error_codes = result.get("error_codes") or []
        code = next((f" AADSTS{value}" for value in error_codes if type(value) is int), "")
        raise PilotError(f"Connexion {label} interrompue ou refusée par Entra.{code}")
    return token


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("Le port doit être compris entre 1 et 65535.")

    try:
        import msal
    except ImportError:
        print("Pilote arrêté · installez msal dans l’environnement Python du pilote.")
        return 2
    try:
        tenant = UUID(os.environ["ENTRA_TENANT_ID"])
        audience = UUID(os.environ["ENTRA_API_CLIENT_ID"])
        caller = UUID(os.environ["ENTRA_CALLER_CLIENT_ID"])
        scope = f"api://{audience}/DataEngineering.Access"
        with httpx.Client(
            base_url=f"http://127.0.0.1:{args.port}", trust_env=False, follow_redirects=False, timeout=30,
        ) as client:
            check_server(client)
            tokens = [sign_in(msal, tenant, caller, scope, label) for label in ("A", "B")]
            check_accounts(client, *tokens)
    except PilotError as error:
        print(f"Pilote arrêté · {error}")
        return 1
    except (httpx.HTTPError, KeyError, ValueError, TypeError, OSError):
        print("Pilote arrêté · vérifiez la configuration, le navigateur et le serveur local.")
        return 1
    print("Résultat · VALIDÉ · deux comptes et deux plans isolés")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
