# DE-03 — Pilote Parquet avec reprise entre deux lancements

Ce pilote transfère trois lignes synthétiques dont la somme est de 60. Il conserve localement le même run, les octets Parquet d’origine et le journal entre les deux lancements. Le pilote JSON précédent a démontré la création conditionnelle d’un seul fichier. Celui-ci vérifie le transfert d’un lot avec son manifeste. [Pilote JSON](DE-03-pilote-ecriture-onelake.md)

## Périmètre du futur essai réel

- Utiliser le Lakehouse de test et l’identité `DE03Writer` déjà vérifiée. Le dossier dédié est `Files/de03-pilote`. L’autorisation du pilote JSON portait sur un fichier différent. Ce nouveau périmètre requiert son propre accord.
- Prévoir un run neuf généré par la préparation locale. Pour ce seul run, autoriser la création de ses dossiers parents dans Fabric, puis deux créations conditionnelles au plus. Les fichiers sont le Parquet sous `objects/` et `manifest.json`.
- Chaque lancement est limité à 10 appels, 512 Kio de corps imputés et 120 secondes de transfert, avec 10 secondes au plus par appel. Le pilote utilise une tentative par opération. Les écritures sont désactivées lors d’une relance après publication confirmée.
- Le compte administrateur prépare l’arborescence. Les lectures et écritures du pilote passent par le compte restreint. Conserver les fichiers de preuve pour la revue. Un nettoyage demanderait une autorisation séparée.

## Préparer le run sur Linux Mint

Depuis la racine du dépôt, utilisez le Python de l’environnement du projet avec PyArrow installé. Le pilote utilise aussi Azure CLI et curl 8.4.0 ou ultérieur pour l’essai réel.

```bash
read -r -p 'ID du tenant : ' tenant_id
read -r -p 'ID du workspace de test : ' workspace_id
read -r -p 'ID du Lakehouse de test : ' lakehouse_id
state_dir="$HOME/.de03-pilote-parquet"
python -m scripts.run_onelake_parquet_pilot --state-dir "$state_dir" --tenant-id "$tenant_id" --workspace-id "$workspace_id" --lakehouse-id "$lakehouse_id"
```

Cette commande prépare le Parquet et le journal SQLite sans réseau. Elle affiche le run et le chemin OneLake à préparer. Le répertoire local est privé. Le journal contient le périmètre, le fichier synthétique et les événements. Conservez ce répertoire et la même version de PyArrow pour les deux lancements. Ne versez pas le journal dans Git.

## Exécuter après autorisation

1. Dans Fabric, créez les dossiers indiqués par la préparation sous `Files/de03-pilote/de03-ventes/<run>/objects`. Vérifiez que `DE03Writer` reste limité au dossier de test.
2. Sur Linux Mint, connectez Azure CLI au compte `DE03Writer`. Relancez la commande de préparation avec `--execute`. À l’invite, indiquez localement le compte attendu. Le pilote vérifie le compte et le tenant avant de demander le jeton Storage.
3. Le résultat attendu est `PUBLISHED`, deux écritures et un SHA-256 du manifeste. Les deux créations doivent porter sur l’objet Parquet puis sur le manifeste, après relecture de l’objet.
4. Relancez la même commande `--execute` avec le même répertoire local. Le résultat attendu est `RECONCILED`, le même SHA-256 et zéro écriture. Les lectures vérifient le manifeste et les octets de l’objet.
5. Conservez les lignes **Résultat** et **Requêtes** pour chaque lancement. En cas d’arrêt après une écriture possible, gardez le journal et inspectez le run. Un lancement interrompu sans résultat enregistré, ou une précondition rejetée, bloque toute relance automatique.

Les vérifications locales couvrent les deux lancements avec transport simulé, la fermeture puis réouverture du journal, le refus après interruption et le refus de recréer un manifeste manquant lors de la relance. La validation sur OneLake dépend du futur essai réel.

## Résultat de l’essai réel

Le 11 décembre 2026, le premier lancement a renvoyé `PUBLISHED` avec deux écritures. La relance avec le même journal a renvoyé `RECONCILED` avec zéro écriture et la même empreinte du manifeste. La reprise après une coupure réelle reste hors du périmètre de cet essai. [Journal DE-03](../journal.md#2026-12-11--de-03-pilote-parquet-validé-dans-onelake)
