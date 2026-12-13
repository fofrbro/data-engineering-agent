# DE-05 — Validation Entra avec deux comptes

L’essai utilise deux comptes Entra distincts et autorisés, les exemples du dépôt et un serveur FastAPI sur la boucle locale du poste Linux Mint. Le proxy de l’environnement Codex Cloud bloque l’accès à l’émetteur Entra. Les inscriptions d’applications et le consentement s’effectuent dans le tenant retenu pour l’essai par une personne habilitée.

## Préparer le tenant

1. Dans le centre d’administration Microsoft Entra, ouvrez **Identité → Applications → Inscriptions d’applications**. Créez `DE05-API-Pilote` pour les comptes de cet annuaire uniquement. Relevez l’ID d’annuaire et l’ID d’application. Dans le manifeste Microsoft Graph de l’API, fixez `api.requestedAccessTokenVersion` à `2`. Sous **Exposer une API**, définissez l’URI `api://<ID de DE05-API-Pilote>` et ajoutez le scope délégué `DataEngineering.Access`. Choisissez les personnes habilitées à consentir selon la politique du tenant. [Inscription et exposition de l’API](https://learn.microsoft.com/fr-fr/entra/identity-platform/quickstart-configure-app-expose-web-apis) · [Manifeste](https://learn.microsoft.com/fr-fr/entra/identity-platform/reference-microsoft-graph-app-manifest#api-attribute)
2. Créez `DE05-Client-Pilote` dans le même annuaire. Dans **Authentification → Ajouter une plateforme**, choisissez **Applications mobiles et de bureau** et ajoutez `http://localhost`. MSAL utilise cette redirection locale avec PKCE. Dans **Autorisations de l’API → Ajouter une autorisation → Mes API**, choisissez `DE05-API-Pilote` et le scope délégué `DataEngineering.Access`. Faites accorder le consentement selon la politique du tenant. Le client public utilise la connexion interactive. [Configuration du client](https://learn.microsoft.com/fr-fr/entra/identity-platform/scenario-desktop-app-configuration) · [Permissions déléguées](https://learn.microsoft.com/fr-fr/entra/identity-platform/quickstart-configure-app-access-web-apis)
3. Dans **Utilisateurs**, relevez l’**ID d’objet** de chacun des deux comptes de test. Conservez les cinq identifiants dans le terminal local. Le serveur compare le tenant et l’ID d’objet du jeton vérifié à sa configuration. [Validation des revendications Entra](https://learn.microsoft.com/fr-fr/entra/identity-platform/claims-validation)

## Démarrer le serveur sur Linux Mint

Depuis la racine du dépôt à jour sur `codex/plan-action`, préparez un environnement Python 3.14 et installez les dépendances du projet et le client MSAL. Exécutez les commandes suivantes dans le même terminal Bash.

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt 'msal>=1.30,<2'
```

```bash
read -r -p 'ID du tenant Entra : ' ENTRA_TENANT_ID
read -r -p 'ID d’application de DE05-API-Pilote : ' ENTRA_API_CLIENT_ID
read -r -p 'ID d’application de DE05-Client-Pilote : ' ENTRA_CALLER_CLIENT_ID
read -r -p 'ID d’objet du compte de test A : ' de05_user_a
read -r -p 'ID d’objet du compte de test B : ' de05_user_b
export ENTRA_TENANT_ID ENTRA_API_CLIENT_ID ENTRA_CALLER_CLIENT_ID
export ENTRA_ALLOWED_USERS="$de05_user_a,$de05_user_b"
export PROFESSIONAL_MODE=true DEMO_MODE=false
PROFESSIONAL_WORKSPACE_ROOT=$(mktemp -d /tmp/de05-entra.XXXXXXXX)
export PROFESSIONAL_WORKSPACE_ROOT

.venv/bin/python -m uvicorn api:app --host 127.0.0.1 --port 8765 &
de05_server_pid=$!
```

Le pilote attend un processus neuf et deux espaces vides. Si le serveur signale un port occupé, utilisez le même port local libre dans la commande Uvicorn et dans `check_professional_entra --port`. Le serveur contacte Entra pour obtenir les clés publiques nécessaires à la vérification des jetons.

## Lancer le contrôle

Quand l’instance Uvicorn que vous venez de lancer indique qu’elle écoute sur `127.0.0.1:8765`, lancez le contrôle depuis le même terminal.

```bash
kill -0 "$de05_server_pid" && .venv/bin/python -m scripts.check_professional_entra
```

Le navigateur demande les connexions A puis B. Sélectionnez les deux comptes attendus. Le lanceur conserve leurs jetons en mémoire et les transmet à FastAPI sur `127.0.0.1`. Il vérifie d’abord le `401` sans jeton, puis prépare un plan par compte. Le succès exige une liste contenant le seul lot du compte, un HTTP `200` pour son plan et un HTTP `404` pour celui de l’autre compte, dans les deux sens.

Relevez la ligne **Sans jeton**, les deux lignes **Compte** et la ligne **Résultat**. En cas d’arrêt, relevez uniquement le statut HTTP ou le code `AADSTS` donné par le lanceur. Arrêtez le processus du pilote avec `kill "$de05_server_pid"` une fois les preuves relevées. Conservez le dossier temporaire si le diagnostic est encore en cours.

## Résultat de l’essai sur deux comptes Entra

Le mainteneur a inscrit l’API et le client dans le tenant utilisé pour les essais Fabric et a accordé le consentement administrateur au scope délégué `DataEngineering.Access`. Sur Linux Mint, le lanceur a terminé avec `VALIDÉ` après les deux connexions.

| Compte | Liste des lots | Plan propre | Plan de l’autre compte |
| --- | --- | --- | --- |
| A | Un seul lot, celui créé par A | HTTP `200` | HTTP `404` |
| B | Un seul lot, celui créé par B | HTTP `200` | HTTP `404` |

Ce résultat valide l’authentification Entra et l’isolation des lots et des plans synthétiques sur l’API locale. La suite de DE-05 couvre l’approbateur authentifié et les limites de requêtes et de mémoire. [Journal technique](../journal.md#2026-12-12--de-05-validation-sur-deux-comptes-entra)

## Vérifier l’approbation sur Linux Mint

Utilisez les mêmes inscriptions Entra, le même consentement et les deux comptes du premier essai. Relisez la configuration ci-dessus dans le terminal qui lancera le serveur et le contrôle. Le compte A crée le plan. Le compte B est le seul approbateur déclaré pour cet essai. Arrêtez l’instance précédente du pilote si elle tourne encore, mettez le dépôt à jour sur `codex/plan-action`, puis démarrez un processus neuf.

```bash
export ENTRA_APPROVER_USERS="$de05_user_b"
PROFESSIONAL_WORKSPACE_ROOT=$(mktemp -d /tmp/de05-approbation.XXXXXXXX)
export PROFESSIONAL_WORKSPACE_ROOT

.venv/bin/python -m uvicorn api:app --host 127.0.0.1 --port 8765 &
de05_server_pid=$!
```

Une fois le serveur à l’écoute, lancez le contrôle avec l’ID d’objet du compte B.

```bash
kill -0 "$de05_server_pid" &&
.venv/bin/python -m scripts.check_professional_entra --approver-id "$de05_user_b"
```

Le navigateur ouvre les connexions A et B. Le lanceur reproduit le test d’isolation, puis A confie son contrat à B. Relisez la proposition affichée dans le terminal. Tapez `APPROUVER` pour enregistrer la décision ou appuyez sur Entrée pour interrompre le test. Après validation, le lanceur vérifie l’identité et la révision du reçu et confirme que A retrouve ce même reçu.

Relevez les lignes **Approbation** et **Résultat**. Elles suffisent pour consigner le résultat du pilote. En cas d’arrêt, relevez uniquement le message d’arrêt. Une interruption avant confirmation laisse l’attribution en mémoire. Un nouvel essai commence avec un processus neuf et un autre répertoire temporaire. Le journal de décision se trouve dans l’espace temporaire du compte A. [Contrat de l’API](DE-05-securite-mode-professionnel.md#approbation-dun-contrat-par-une-identité-entra)

## Résultat de l’approbation avec Entra

Le 12 décembre 2026, le mainteneur a vérifié l’approbation d’un contrat synthétique avec deux comptes Entra sur l’API locale. Après avoir lu la proposition, il a saisi `APPROUVER`. Le POST du compte B et la lecture du compte A ont chacun renvoyé HTTP `200`. Le lanceur a affiché `VALIDÉ` après avoir vérifié l’identité de l’approbateur et la révision, puis comparé les deux reçus. [Journal technique](../journal.md#2026-12-12--de-05-approbation-validée-sur-deux-comptes-entra) · [Exécution après approbation](DE-05-securite-mode-professionnel.md#exécution-locale-après-approbation)

## Vérifier les limites sur Linux Mint

Utilisez le dépôt à jour sur `codex/plan-action`, les mêmes inscriptions Entra, les mêmes comptes et les variables de connexion définies pour le premier essai. Arrêtez le serveur de l’essai précédent s’il tourne encore. Démarrez un processus neuf et appliquez les seuils réduits à cette seule commande.

```bash
export PROFESSIONAL_MODE=true DEMO_MODE=false
PROFESSIONAL_WORKSPACE_ROOT=$(mktemp -d /tmp/de05-limites.XXXXXXXX)
export PROFESSIONAL_WORKSPACE_ROOT

PRO_LIMIT_BODY_BYTES=1024 PRO_LIMIT_BATCHES_PER_ACCOUNT=1 PRO_LIMIT_PLANS_PER_ACCOUNT=1 \
PRO_LIMIT_REQUESTS_PER_MINUTE=6 PRO_LIMIT_GLOBAL_REQUESTS_PER_MINUTE=8 \
.venv/bin/python -m uvicorn api:app --host 127.0.0.1 --port 8765 &
de05_server_pid=$!
```

Quand Uvicorn indique que le serveur écoute sur `127.0.0.1:8765`, lancez le contrôle dans le même terminal.

```bash
kill -0 "$de05_server_pid" && .venv/bin/python -m scripts.check_professional_entra --check-limits
```

Connectez-vous avec A, puis avec B. Le lanceur vérifie qu’un corps de 1 024 octets atteint l’authentification et qu’à 1 025 octets l’API renvoie `413`. Le premier lot et le premier plan de A réussissent. Les créations suivantes atteignent les plafonds de rétention avec `429`. Après six requêtes admises pour A, B peut encore charger et lister son lot. Sa demande suivante atteint le plafond global de huit. Le contrôle doit se terminer dans une seule fenêtre de quota de 60 secondes à partir de la première requête authentifiée.

Relevez les lignes **Taille du corps**, **Capacité du compte A**, **Débit** et **Résultat**, ou le message d’arrêt. Arrêtez le serveur avec `kill "$de05_server_pid"` après le contrôle. [Règles et seuils du pilote](DE-05-securite-mode-professionnel.md#limites-du-pilote-professionnel)

## Résultat du contrôle des limites

Le 13 décembre 2026, le mainteneur a exécuté le contrôle sur Linux Mint avec deux comptes Entra. Le lanceur a terminé avec `VALIDÉ`. Le corps au plafond de 1 024 octets a atteint l’étape d’authentification et l’octet supplémentaire a déclenché HTTP `413`. Le premier lot et le premier plan de A ont obtenu HTTP `200`, puis les créations suivantes ont reçu `429`. Quand A a épuisé son quota, B a pu charger et lister son lot avant que le compteur global déclenche `429`. [Journal technique](../journal.md#2026-12-13--de-05-limites-validées-sur-deux-comptes-entra)

## Vérifier l’exécution après approbation

Mettez le dépôt à jour sur `codex/plan-action`. Utilisez la [configuration de l’essai d’approbation](#vérifier-lapprobation-sur-linux-mint) avec un nouveau répertoire temporaire, un serveur local neuf et les limites par défaut. Le compte A crée le plan. Le compte B est déclaré dans `ENTRA_APPROVER_USERS`.

```bash
kill -0 "$de05_server_pid" &&
.venv/bin/python -m scripts.check_professional_entra --approver-id "$de05_user_b" --execute-approved
```

Le lanceur vérifie le refus de l’exécution par A avant approbation. Après les deux connexions, il affiche le contrat d’exemple et attend la saisie `APPROUVER`. En poursuivant, B approuve la révision et A lance le traitement local. Le lanceur vérifie le refus pour B, le résultat `SUCCESS` et la décision `INGEST` pour A, puis confirme qu’une répétition restitue le même résultat et le même identifiant d’exécution.

Relevez les lignes **Avant approbation**, **Approbation**, **Exécution**, **Répétition** et **Résultat**, ou le message d’arrêt. Les sorties et l’audit sont conservés dans le sous-dossier `executions` de l’espace temporaire du compte A. Arrêtez le pilote avec `kill "$de05_server_pid"` après le contrôle. [Règles d’exécution](DE-05-securite-mode-professionnel.md#exécution-locale-après-approbation)

## Résultat de l’exécution approuvée

Le 13 décembre 2026, le mainteneur a lancé le contrôle sur Linux Mint. Avant la confirmation, le compte A a reçu HTTP `409`. Le lanceur a confirmé l’identité de B, la révision approuvée et le reçu relu par A. Après l’approbation, l’API a renvoyé HTTP `404` pour B et HTTP `200`, `SUCCESS` et `INGEST` pour A. La répétition a renvoyé le même résultat et le même identifiant d’exécution. La ligne finale indique `VALIDÉ`. Le contrôle portait sur l’API locale et le contrat d’un exemple synthétique. [Journal technique](../journal.md#2026-12-13--de-05-exécution-approuvée-validée-sur-deux-comptes-entra)
