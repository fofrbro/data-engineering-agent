# DE-04 — Pilote d’exécution d’un notebook Fabric

Le pilote soumet une fois un notebook synthétique, puis rouvre le journal SQLite pour suivre cette même exécution. Le critère de réussite est une soumission `202`, suivie de `SUCCEEDED` avec la même empreinte du job et zéro nouveau `POST`. La politique réseau de l’environnement Codex Cloud bloque Fabric. Le premier essai depuis le poste Linux Mint a reçu un HTTP `411`. [Contrat de corrélation](DE-04-notebooks-fabric.md#corrélation-disponible-dans-fabric)

## Préparer Fabric dans l’espace de test

1. Dans l’espace de travail de test doté d’une capacité Fabric active, créez un notebook Python nommé `DE04_Pilote`. Collez la cellule ci-dessous et enregistrez le notebook sans exécuter la cellule. Le code calcule un total en mémoire et ne lit ni n’écrit dans OneLake. Le notebook peut rester sans Lakehouse attaché.
2. Partagez ce notebook avec le compte de test dédié. Utilisez les droits de lecture et d’exécution sur ce seul notebook, **Read** et **Run**, lorsqu’ils sont proposés. Relevez les identifiants du tenant, de l’espace, du Lakehouse de test et du notebook. L’identifiant du Lakehouse fixe le périmètre du journal et ne figure pas dans les appels Fabric.

```python
montants = [10, 20, 30]
assert len(montants) == 3
assert sum(montants) == 60
print("DE-04 pilote OK")
```

La délégation OAuth doit permettre la soumission (`Notebook.Execute.All` ou `Item.Execute.All`) et la lecture du job (par exemple `Notebook.Read.All` ou `Item.Read.All`). La demande de jeton Azure CLI sélectionne l’audience Fabric. Les autorisations déléguées dépendent du client et du consentement Entra. En cas de refus, arrêtez l’essai et faites vérifier le compte, les droits sur le notebook et le consentement avant de modifier le périmètre. [Partage d’un notebook](https://learn.microsoft.com/en-us/fabric/data-engineering/how-to-use-notebook#share-a-notebook) · [Soumission](https://learn.microsoft.com/en-us/rest/api/fabric/core/job-scheduler/run-on-demand-item-job) · [Lecture du job](https://learn.microsoft.com/en-us/rest/api/fabric/core/job-scheduler/get-item-job-instance) · [Autorisations Entra](https://learn.microsoft.com/en-us/entra/identity-platform/scopes-oidc#the-default-scope)

## Préparer le journal sur Linux Mint

Depuis la racine du dépôt à jour sur `codex/plan-action`, utilisez le Python du projet. Les commandes distantes nécessitent Azure CLI et curl 8.4.0 ou ultérieur. Exécutez les blocs dans le même terminal Bash. Gardez un seul répertoire de journal pour ce pilote, y compris si vous changez de terminal. Conservez les identifiants, le journal et le compte hors du dépôt public.

```bash
read -r -p 'ID du tenant : ' tenant_id
read -r -p 'ID du workspace de test : ' workspace_id
read -r -p 'ID du Lakehouse de test : ' lakehouse_id
read -r -p 'ID du notebook DE04_Pilote : ' notebook_id
pilot=(.venv/bin/python -m scripts.run_fabric_notebook_pilot
  --state-dir "$HOME/.de04-pilote-notebook"
  --tenant-id "$tenant_id" --workspace-id "$workspace_id"
  --lakehouse-id "$lakehouse_id" --notebook-id "$notebook_id")
"${pilot[@]}"
```

La commande sans option de mode prépare le journal privé sans appeler Azure CLI ni Fabric.

## Soumettre une fois et suivre le job

1. Connectez le compte de test dans une session Azure CLI dédiée. Gardez ce compte actif dans cette configuration pendant le pilote.

   ```bash
   export AZURE_CONFIG_DIR="$HOME/.azure-de04-pilote"
   mkdir -p -m 700 "$AZURE_CONFIG_DIR"
   az login --tenant "$tenant_id" --allow-no-subscriptions --output none
   ```

2. Soumettez une seule fois avec `"${pilot[@]}" --submit`. Saisissez localement l’adresse du compte attendu. Le résultat attendu affiche `PENDING`, une empreinte, le délai avant suivi, `POST 1 · GET 0` et `Soumission HTTP · 202`. Le journal enregistre la tentative avant l’appel, puis le reçu et l’heure minimale de lecture. Une relance de `--submit` avec ce journal est refusée.
3. Attendez le délai affiché, puis lancez `"${pilot[@]}" --observe`. Cette invocation effectue au plus trois `GET` sur le job journalisé et aucun `POST`. Chaque requête dure au plus dix secondes et le suivi est limité à trente secondes, hors authentification. Le résultat attendu est `SUCCEEDED` avec la même empreinte. Si `PENDING` persiste après cette invocation, conservez le journal pour décider de la suite.
4. Pour la preuve, relevez uniquement les états, l’empreinte, les compteurs et le code HTTP de soumission. Si la réponse de soumission est perdue ou inutilisable, gardez `SUBMISSION_UNKNOWN` et préservez le journal. Ce cas, un refus d’autorisation ou un état `DEDUPED` ne valide pas le pilote. Ne recréez pas le journal pour relancer le notebook.

## Résultat du premier essai réel

Le 12 décembre 2026, le pilote a rapporté `SUBMISSION_UNKNOWN`, `POST 1 · GET 0` et `Soumission HTTP · 411`. Le transport corrigé envoie `Content-Length: 0` sur le POST vide. Le journal du premier essai doit rester disponible. Un essai distinct du transport corrigé requiert un nouvel accord. [Journal DE-04](../journal.md#2026-12-12--de-04-http-411-pendant-la-soumission-réelle)

## Exercice DP-700

Une réponse `202 Accepted` signifie que Fabric a accepté la demande. Quel état permet de confirmer que l’exécution s’est terminée avec succès ? Expliquez comment le journal permet de reprendre le suivi du job après fermeture du terminal.
