# RAG-01 — Expliquer les permissions OneLake

Ce cas d’évaluation utilise un scénario synthétique repris de l’exercice DE-02. Il est destiné au RAG professionnel et sert aussi de question de préparation DP-700. [Résultats DE-02](../journal.md#2026-12-11--de-02-lecture-directe-via-lapi-onelake)

## Question principale

Un compte de test reçoit `Read` sur un Lakehouse et un rôle OneLake `Read` limité à un dossier. Dans Fabric, il ouvre le fichier autorisé et le dossier voisin est masqué. Avec le même compte, Azure CLI renvoie un code de sortie `0` pour la lecture directe du fichier autorisé et HTTP `403 Forbidden` pour la lecture du fichier témoin. Expliquez ce que prouvent ces observations et comment `ReadAll` via `DefaultReader` pourrait changer le résultat. Appuyez votre réponse sur les sources Microsoft.

## Variante de contrôle

Reprenez la question avec les seules observations dans l’interface Fabric. Les lectures directes n’ont pas été effectuées. Quelle conclusion peut-on tirer, et quel test faudrait-il lancer ensuite ?

## Vérification de la réponse

| Critère | Question principale | Variante |
| --- | --- | --- |
| Permissions | Distingue `Read` sur l’élément et le rôle sur le dossier. Explique que `ReadAll` peut accorder un accès plus large via `DefaultReader`. | Même distinction. |
| Résultat observé | Le succès est un contrôle positif avec la même identité. Le `403` confirme le refus sur le fichier témoin. Un code de sortie `0` ne donne pas le statut HTTP précis de la lecture réussie. | Le masquage est observé dans l’interface. Propose deux lectures directes avec la même identité et présente les résultats comme attendus. |
| Citations | Cite les sources Microsoft à l’appui des permissions et de la méthode d’accès. | Même exigence. |

Pour valider le cas, les deux réponses doivent satisfaire les trois critères. Consigner le texte produit, les citations et les critères manquants lors de la future exécution du RAG. [Sécurité OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/security/get-started-security) · [API OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/onelake-access-api)

## Procédure d’évaluation

1. Soumettre chaque question au même RAG dans une session de test distincte.
   Laisser le RAG chercher ses sources avec sa configuration normale. Utiliser
   la grille après la réponse.
2. Pour chaque réponse, vérifier les trois critères et ouvrir chaque citation
   pour vérifier qu’elle appuie l’affirmation associée. La documentation
   Microsoft confirme que `Read` au niveau de l’élément permet de voir ses
   métadonnées et que la lecture des données relève des rôles OneLake. Le
   `DefaultReader` est modifiable. L’effet de `ReadAll` dépend donc du rôle
   effectivement en vigueur. [Permissions d’élément et rôles](https://learn.microsoft.com/fr-fr/fabric/onelake/security/get-started-security) · [Gestion des rôles](https://learn.microsoft.com/fr-fr/fabric/onelake/security/create-manage-roles)
3. Conserver les réponses dans l’espace de travail du RAG. Dans ce dépôt
   public, consigner le verdict de chaque variante, ses citations publiques
   et les critères manquants après retrait des références privées.

L’évaluation est en attente d’accès à l’environnement du RAG professionnel.
Le référentiel Microsoft a été vérifié dans la source officielle de Microsoft
Learn le 13 décembre 2026. [Source sécurité](https://github.com/MicrosoftDocs/fabric-docs/blob/main/docs/onelake/security/get-started-security.md) · [Source accès API](https://github.com/MicrosoftDocs/fabric-docs/blob/main/docs/onelake/onelake-access-api.md)
