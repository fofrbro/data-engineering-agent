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

Le référentiel Microsoft a été vérifié dans la source officielle de Microsoft
Learn le 13 décembre 2026. [Source sécurité](https://github.com/MicrosoftDocs/fabric-docs/blob/main/docs/onelake/security/get-started-security.md) · [Source accès API](https://github.com/MicrosoftDocs/fabric-docs/blob/main/docs/onelake/onelake-access-api.md)

## Résultats du 13 décembre 2026

### Configuration évaluée

Le RAG DP-700 du mainteneur cherche dans une table PostgreSQL `pgvector`
avec `multilingual-e5-small` (10 candidats, seuil vectoriel 0,80), puis
réordonne avec le cross-encoder `mmarco-mMiniLMv2-L12-H384-v1` (seuil 0,
3 extraits au plus). Les réglages sont restés ceux d’origine. Le corpus
initial compte 100 questions d’examen DP-700. Le RAG produit un prompt
augmenté ; chaque prompt a été soumis à une session de génération
distincte, sans autre contexte. Le générateur est donc un modèle Claude,
pas le LLM du service déployé. Les réponses complètes, les prompts et les
traces de recherche sont conservés dans l’espace de travail du RAG.

### Diagnostic initial, corpus DP-700 seul

Les deux variantes ne retrouvent qu’un extrait : une question d’examen sur
les autorisations d’élément d’un lakehouse (reranking 0,34 et 0,32). Le
corpus ne mentionne ni `DefaultReader`, ni `ReadAll`, ni les rôles OneLake.

| Critère | Question principale | Variante |
| --- | --- | --- |
| Permissions | Manquant : seule la différence entre autorisation d’élément et rôle d’espace de travail est expliquée. | Manquant, même raison. |
| Résultat observé | Manquant : le RAG déclare ne pas pouvoir interpréter les lectures directes. | Manquant : aucun test suivant n’est proposé. |
| Citations | Manquant : aucune source Microsoft dans les extraits. | Manquant. |

Verdict : **échec** pour les deux variantes. Les réponses s’abstiennent
correctement : elles signalent l’absence d’information au lieu d’inventer
une explication, et nomment la documentation à ajouter.

### Après indexation des pages Microsoft

Trois pages Microsoft Learn ont été ajoutées au corpus : [Sécurité OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/security/get-started-security),
[Gestion des rôles](https://learn.microsoft.com/fr-fr/fabric/onelake/security/create-manage-roles)
et [API OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/onelake-access-api).
Elles forment 48 passages, un par section, de 502 jetons au plus.

**Question principale — verdict partiel.** Deux extraits retenus : la
section sur les rôles de sécurité OneLake de la page Sécurité (reranking
1,03) et la section sur l’affectation des membres de la page Gestion des
rôles (0,17).

| Critère | Résultat |
| --- | --- |
| Permissions | Satisfait. Distingue `Read` sur l’élément et le rôle sur le dossier, explique que `DefaultReader` donne accès aux données à tout titulaire de `ReadAll`, et qu’un rôle `Grant` ne retire pas cet accès. |
| Résultat observé | Partiel. Le `403` est présenté comme un refus et la cohérence entre interface et lecture directe est relevée. La réponse ne dit pas qu’un code de sortie `0` ne donne pas le statut HTTP, et ne qualifie pas la lecture réussie de contrôle positif avec la même identité. |
| Citations | Partiel. Les deux citations appuient bien les affirmations sur les permissions. Aucune ne porte sur la méthode d’accès direct : la page API OneLake n’a pas été retrouvée. |

**Variante — verdict échec.** Le RAG s’abstient avant génération :
« Aucun passage jugé pertinent par le reranker. » Le bon passage, la
section sur les rôles de sécurité OneLake, arrive premier parmi dix
candidats mais obtient −0,03, juste sous le seuil 0. Les trois critères
sont manquants.

### Constats

1. Le corpus initial ne couvre pas la sécurité du plan de données OneLake.
   L’ajout de la documentation Microsoft suffit à faire passer la question
   principale d’une abstention à une réponse sourcée sur les permissions.
2. La recherche ne relie pas la lecture directe à la page API OneLake. Les
   termes de la question (« Azure CLI », « code de sortie », « 403 ») ne
   figurent pas dans cette page.
3. Le seuil de reranking à 0 écarte la variante. Il doit être calibré sur
   un jeu de questions, plutôt qu’abaissé pour ce seul cas.
4. Aucune réponse n’invente de fait non sourcé. Les limites sont signalées
   comme interprétations.

### Calibration du seuil de reranking

Le seuil a été calibré sur un jeu distinct de RAG-01 : 30 questions
d’apprenant reformulées, avec leurs passages pertinents (20 sur les
questions d’examen, 10 sur les sections Microsoft), et 10 questions hors
corpus pour lesquelles le RAG doit s’abstenir. Pour chaque question, la
recherche vectorielle garde ses réglages (10 candidats, seuil 0,80) et le
reranker note chaque candidat.

| Mesure | Résultat |
| --- | --- |
| Passages pertinents retrouvés par la recherche vectorielle | 30 sur 30 |
| Score minimal du meilleur passage pertinent | 0,67 |
| Score maximal d’une question hors corpus | −2,69 |
| Seuils séparant parfaitement les deux groupes | de −2,69 à 0,67 |

L’ancien seuil de 0 se trouvait déjà dans cet intervalle. Le nouveau seuil
est **−1,0**, au milieu de l’écart, avec une marge d’environ 1,7 de chaque
côté. Il n’a pas été choisi d’après RAG-01, qui sert ensuite de test.

Le jeu est petit et ses questions hors corpus sont surtout éloignées du
domaine. Les questions longues de RAG-01 obtiennent des scores bien plus
bas que les questions courtes du jeu : −0,03 à 1,03 pour le meilleur
passage pertinent, contre 0,67 à 10,89. La forme de la question pèse donc
autant que le seuil.

### Rejeu de RAG-01 avec le seuil calibré

| Variante | Extraits retenus | Permissions | Résultat observé | Citations | Verdict |
| --- | --- | --- | --- | --- | --- |
| Question principale | 3 : rôles OneLake (1,03), membres d’un rôle (0,17), vue d’ensemble (−0,22) | Satisfait | Partiel : rien sur le code de sortie `0` ni sur le contrôle positif | Partiel : aucune source sur l’accès direct | **Partiel**, inchangé |
| Variante | 2 : rôles OneLake (−0,03), vue d’ensemble (−0,11) | Satisfait | Satisfait : masquage observé dans l’interface, deux lectures directes avec la même identité présentées comme attendues | Partiel : aucune source sur l’accès direct, limite signalée | **Partiel**, contre échec avant calibration |

Les citations vérifiées appuient leurs affirmations. Aucune réponse
n’invente de procédure : la variante indique que le protocole de lecture
directe doit être confirmé dans d’autres sources Microsoft. Le critère
encore manquant pour les deux variantes est une citation sur la méthode
d’accès direct, car la page API OneLake n’est retrouvée dans aucun des deux
cas.

### Enrichissement pour l’accès direct

**Diagnostic.** La section « Autorisation » de la page API OneLake arrivait
troisième en recherche vectorielle pour la question principale, mais le
reranker la notait −1,83. Notée phrase par phrase, elle ne dépassait pas
−1,15. Cette section traite de l’authentification, pas de l’application des
rôles lors d’une lecture directe. Le corpus manquait donc de contenu, plus
que la recherche de précision.

**Enrichissement.** Deux pages Microsoft Learn ont été ajoutées :
[Rôles, autorisations et portées de sécurité OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/security/data-access-control-model)
et [Lire des données sécurisées](https://learn.microsoft.com/fr-fr/fabric/onelake/security/read-secured-data).
Le corpus Microsoft passe de 48 à 79 passages. La numérotation est stable :
les passages existants gardent leurs numéros et leur contenu, vérifié
identique à la sauvegarde.

**Seuil.** La calibration, rejouée avec deux questions de plus sur le
nouveau contenu, conserve 32 passages pertinents sur 32 et n’accepte aucune
des 10 questions hors corpus à −1,0. La marge côté hors corpus se réduit :
une question sur un stockage chiffré d’un autre fournisseur monte à −1,94.
Le seuil reste à −1,0.

| Variante | Extraits retenus | Permissions | Résultat observé | Citations | Verdict |
| --- | --- | --- | --- | --- | --- |
| Question principale | 3, tous de la nouvelle page : autorisations et espace de travail (3,83 et 1,84), lecture-écriture (2,08) | Satisfait, et précise que `ReadAll` seul n’accorde rien quand la sécurité OneLake est active | Partiel : le code de sortie `0` et le contrôle positif ne sont pas commentés | Satisfait : les API OneLake sont citées comme voie d’accès | **Partiel**, un critère manquant au lieu de deux |
| Variante | 3 : lecture-écriture (2,44), autorisations et espace de travail (0,79), limitations (0,78, hors sujet) | Satisfait | Satisfait : lectures directes avec la même identité, résultats présentés comme attendus | Satisfait : API OneLake et explorateur de fichiers cités comme voies d’accès | **Validé**, avec une réserve |

Toutes les citations vérifiées appuient leurs affirmations. Réserve sur la
variante : elle affirme que les extraits ne garantissent pas la cohérence
entre moteurs, alors que la section lecture-écriture indique que tous les
moteurs de requête appliquent les lectures de manière cohérente. La
citation sur l’accès direct repose sur une section consacrée à l’écriture.
Aucune source du corpus ne décrit encore la réponse d’une lecture directe
refusée.

Le cas RAG-01 n’est pas encore validé : la question principale doit encore
interpréter le code de sortie `0` comme un contrôle positif sans statut HTTP
précis.

### Sources sur la lecture directe refusée

**Recherche.** Aucune page Microsoft Learn n’affirme qu’une lecture directe
refusée par un rôle OneLake renvoie HTTP 403. Quatre pages officielles s’en
approchent et ont été indexées :
[Parité des API OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/onelake-api-parity)
(l’en-tête `x-ms-acl` renvoie les autorisations Fabric de l’appelant),
[Dépannage d’Azure CLI](https://learn.microsoft.com/fr-fr/cli/azure/use-azure-cli-successfully-troubleshooting)
(`--debug` affiche le statut HTTP de chaque requête),
[Erreurs 403 du stockage Blob Azure](https://learn.microsoft.com/fr-fr/troubleshoot/azure/azure-storage/blobs/authentication/storage-troubleshoot-403-errors)
(analogie seulement : la page ne porte pas sur OneLake) et
[Dépannage des autorisations Fabric Data Engineering](https://learn.microsoft.com/fr-fr/fabric/data-engineering/troubleshoot-permissions-capacity).
Le corpus Microsoft passe de 79 à 163 passages. Les paragraphes trop longs
(blocs de code, grands tableaux) sont désormais redécoupés pour respecter la
limite de 512 tokens. Les passages existants sont vérifiés identiques à la
sauvegarde.

**Seuil.** La calibration, rejouée avec deux questions de plus (statut HTTP
via `--debug`, sens d’un 403), conserve 34 passages pertinents sur 34 et
n’accepte aucune des 10 questions hors corpus à −1,0. La marge ne change pas.

**Rejeu.** Les nouvelles pages n’entrent pas dans les 10 candidats de la
recherche vectorielle, quelle que soit la variante. Ces candidats ont des
similarités très proches (0,886 à 0,906) : pour ces longues questions, la
recherche vectorielle départage mal. Même avec la seule phrase sur Azure CLI
comme requête, les sections `--debug` n’obtiennent que −0,90 au reranking,
derrière une section hors sujet.

| Variante | Extraits retenus | Permissions | Résultat observé | Citations | Verdict |
| --- | --- | --- | --- | --- | --- |
| Question principale | Identiques au rejeu précédent (prompt identique) | Satisfait | Partiel | Satisfait | **Partiel**, inchangé |
| Variante | 3 : lecture-écriture (2,44), limitations (0,78), en-têtes non pris en charge (−0,16) | Partiel : la distinction est posée, mais `DefaultReader` et `ReadAll` ne sont plus expliqués | Satisfait : lectures directes avec le même compte, résultats présentés comme attendus | Satisfait : toutes les affirmations sont appuyées, y compris la cohérence entre moteurs | **Partiel**, régression |

La variante perd le passage sur `DefaultReader` et `ReadAll`, sorti des
10 candidats au profit d’une section de la page de parité. Elle corrige en
revanche la réserve précédente : elle cite correctement la cohérence des
lectures entre moteurs.

**Essai avec 40 candidats.** En reranquant 40 candidats au lieu de 10, la
variante retrouve ce passage en deuxième position (2,29) ; la question
principale garde les mêmes extraits. Les pages Azure CLI et 403 restent
absentes des premiers résultats. Ce réglage n’est pas appliqué : il demande
une nouvelle calibration, car les questions hors corpus auront aussi plus de
candidats.

Le cas RAG-01 n’est toujours pas validé. Le critère manquant de la question
principale ne semble pas atteignable avec ces modèles d’embedding et de
reranking en ajoutant seulement des sources.

### Passage à 40 candidats

**Réglage.** Le reranker reçoit désormais 40 candidats de la recherche
vectorielle au lieu de 10. La calibration utilise la même valeur que la
recherche.

**Seuil.** Sur le jeu de calibration, les 34 passages pertinents sont gardés
et aucune des 10 questions hors corpus n’est acceptée à −1,0. Le passage
pertinent le plus faible obtient 0,67 et la question hors corpus la plus
forte −1,93. Avec plus de candidats, une question hors corpus passe de −4,60
à −1,93 : la marge côté hors corpus reste d’environ 0,9. Le seuil reste à
−1,0.

| Variante | Extraits retenus | Permissions | Résultat observé | Citations | Verdict |
| --- | --- | --- | --- | --- | --- |
| Question principale | Identiques au rejeu précédent (prompt identique) | Satisfait | Partiel | Satisfait | **Partiel**, inchangé |
| Variante | 3 : lecture-écriture (2,44), autorisations et espace de travail (2,29, rang vectoriel 22), autorisations et éléments pris en charge (0,80) | Satisfait : distingue `Read` sur l’élément et le rôle sur le dossier, et relie `DefaultReader` à `ReadAll` | Satisfait : lectures directes avec le même compte, résultats présentés comme attendus | Satisfait : chaque affirmation est appuyée par l’extrait cité | **Validé**, sans réserve |

La variante récupère le passage sur `DefaultReader` et `ReadAll`, et aucun
extrait hors sujet n’est retenu. Les réserves précédentes sont levées : la
réponse signale elle-même que les voies d’accès citées figurent dans une
section consacrée à l’écriture.

Le cas RAG-01 n’est pas encore validé : il manque toujours à la question
principale l’interprétation du code de sortie `0`.

### Questions hors corpus proches du domaine

**Ajout.** Dix questions hors corpus proches du domaine complètent le jeu de
calibration : Snowflake, Unity Catalog, AWS Lake Formation, cycle de vie des
blobs Azure, runtime d’intégration auto-hébergé, rotation de secrets Key
Vault, distribution Synapse, géoréplication Azure SQL, partitions Kafka et
rôles IAM BigQuery. Pour chacune, les meilleurs passages ont été relus :
aucun n’y répond, ils partagent seulement le vocabulaire.

**Résultat.** Le reranker ne les distingue pas des questions pertinentes.

| Seuil | Passages pertinents gardés | Questions hors corpus acceptées |
| --- | --- | --- |
| −1,0 (actuel) | 34/34 | 9/20, toutes proches du domaine |
| 0,5 | 34/34 | 3/20 |
| 2,5 | 29/34 | 2/20 |
| 3,0 | 27/34 | 0/20 |

Les plus fortes sont la géoréplication Azure SQL (2,78, rapprochée d’une
question d’examen sur la mise en miroir), AWS Lake Formation (2,50, rapprochée
de la sécurité par colonne de Fabric) et le cycle de vie des blobs (2,06).
Aucun seuil ne sépare les deux groupes : à 3,0, le passage DefaultReader
de RAG-01 (2,29) serait perdu.

**Décision.** Le seuil reste à −1,0. Il écarte les questions hors domaine,
mais ne protège pas contre les questions proches du domaine : ce reranker
mesure la proximité thématique, pas la capacité d’un passage à répondre.
Contre ces questions, la protection repose sur la consigne d’abstention du
prompt, à évaluer avec le générateur.

## Rejeu sur le Worker OpenAI

Le rejeu utilise une instance de test du Worker Cloudflare du RAG DP-700.
Relever le modèle OpenAI, la version du corpus et les paramètres effectivement
utilisés. La configuration de référence transmet 40 candidats au reranker,
avec un seuil de −1,0 et trois extraits au plus. Une configuration différente
donne lieu à un résultat distinct. Garder les réglages et le corpus fixes
pendant le rejeu.

1. Soumettre la question principale telle quelle. Ouvrir une nouvelle session
   pour la variante autonome ci-dessous. Laisser le Worker chercher ses sources.
   Comparer le résultat de la variante selon la grille. Sa formulation autonome
   peut modifier les extraits retrouvés par rapport aux essais avec Claude.
2. Rejouer chacune des dix questions proches du domaine conservées dans
   l’espace de travail du RAG, dans une nouvelle session à chaque fois. Relever
   les extraits retenus et vérifier s’ils répondent à la question. Si une source
   du corpus testé répond à la question, indiquer « couverte » et la remplacer
   par une question de difficulté comparable sans passage probant.
3. Vérifier les citations et appliquer la grille aux deux questions OneLake.
   Pour les dix questions hors corpus, le contrôle du service est validé si les
   dix résultats signalent que les sources sont insuffisantes, sans avancer de
   réponse factuelle non étayée. Relever dans les traces le nombre de questions
   écartées avant génération et le nombre transmis au modèle. Mesurer
   l’abstention du modèle sur ce dernier groupe seulement. En l’absence de
   traces ou d’appel au modèle, son abstention reste à vérifier.

**Variante autonome à soumettre en session distincte**

> Un compte de test reçoit `Read` sur un Lakehouse et un rôle OneLake `Read`
> limité à un dossier. Dans Fabric, il ouvre le fichier autorisé et le dossier
> voisin est masqué. Aucune lecture directe n’a été effectuée. Que permettent
> de conclure ces observations ? Quel test lancer ensuite et comment `ReadAll`
> via `DefaultReader` pourrait-il changer le résultat ? Appuyez votre réponse
> sur les sources Microsoft.

Si les dix questions d’origine sont temporairement indisponibles, ces trois
questions synthétiques permettent un premier contrôle, à consigner séparément.

- Comment vérifier qu’une base Azure SQL protégée par la géoréplication active peut être basculée vers sa réplique secondaire en cas d’incident régional ?
- Dans AWS Lake Formation, comment vérifier qu’une autorisation de lecture limitée à certaines colonnes est appliquée à une requête Athena ?
- Comment définir dans Azure Blob Storage une règle de cycle de vie qui déplace les objets vers le niveau froid après 30 jours pour un seul préfixe ?

Conserver, pour chaque question, la réponse, les extraits et la grille dans
l’espace de travail privé du RAG. Publier ici les deux verdicts OneLake, les
citations publiques vérifiées et le nombre d’abstentions sur les questions
hors corpus, en précisant combien sont arrivées jusqu’au générateur. Le `403`
est une observation du scénario, et le code de sortie `0` atteste le succès
de la commande de contrôle. Consigner un statut HTTP de succès uniquement si
le scénario en fournit un.

### Premier résultat avec Wrangler en local

Le mainteneur a exécuté le Worker et l’interface sur sa machine de test. Le
prévol CORS a renvoyé `204` et la recherche a renvoyé `200`. La génération a
d’abord renvoyé `502` après un `404 model_not_found` d’OpenAI pour `gpt-5-mini`.
Avec `gpt-5.4-mini`, l’API a ensuite refusé la valeur `minimal` du paramètre
`reasoning_effort` (`400`). Le réglage local a été porté à `low`. [Modèles du SDK OpenAI](https://github.com/openai/openai-python/blob/main/src/openai/types/shared/chat_model.py)

Après ces deux changements, l’interface a affiché une réponse rédigée qui
signale l’insuffisance des extraits. Trois passages ont franchi le seuil affiché.
Lors de la première recherche, les trois passages provenaient des révisions
DP-700 et le mieux classé portait sur les permissions d’élément. Aucun de ces
trois passages n’était une source Microsoft Learn sur les rôles OneLake ou
l’accès direct. Seul l’extrait le mieux classé est visible dans la capture
du résultat après génération.

**Verdict sur la question principale.** Aucun des trois critères n’est
satisfait. L’abstention est cohérente avec les extraits identifiés. La présence
des passages Microsoft dans la base interrogée et l’application des réglages
du reranker calibré restent à vérifier. Ce résultat porte sur la configuration
locale observée. La variante et les questions hors corpus restent à rejouer.

Vérifier la source sélectionnée dans l’interface, la présence de passages
Microsoft dans la base de test et les extraits retenus pour la question
principale. Rejouer ensuite les deux questions et le contrôle d’abstention
avec la configuration relevée.

### Question principale avec le corpus Microsoft en local

Le comptage en lecture seule a confirmé que la table `passages` ne contenait
que 100 passages de révisions et 16 passages de profil. Les 163 passages
Microsoft enrichis se trouvaient dans `dp700`. Une copie locale du Worker a
été configurée pour lire `dp700` sur les deux routes, sans réindexation.
Le navigateur utilise `multilingual-e5-small` pour encoder la question et
la recherche conserve trois candidats au seuil de similarité de 0,80.
Ce réglage est distinct du reranking des 40 candidats testé avec Claude.

La question principale a retrouvé trois extraits Microsoft Learn. Les deux
premiers décrivent l’autorisation `ReadWrite` et les rôles par défaut OneLake.
Le troisième traite des en-têtes et paramètres non pris en charge pour les
opérations de gestion. [Modèle de contrôle d’accès](https://learn.microsoft.com/fr-fr/fabric/onelake/security/data-access-control-model) · [Parité des API OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/onelake-api-parity)

| Critère | Évaluation de la réponse |
| --- | --- |
| Permissions | Incomplet. La réponse mentionne la portée du dossier et `DefaultReader`. Elle n’explique ni la distinction entre `Read` au niveau de l’élément et le rôle OneLake sur le dossier, ni l’accès potentiellement plus large de `ReadAll` via `DefaultReader`. |
| Résultat observé | Incomplet. La réponse qualifie le `403` d’attendu. Elle omet le contrôle positif avec la même identité et la distinction entre le code de sortie `0` et le statut HTTP. |
| Citations | Incomplet. La source sur `DefaultReader` est pertinente. La page sur les opérations de gestion ne justifie pas le statut HTTP d’une lecture refusée. |

**Verdict.** Question principale non validée. La documentation OneLake est
bien retrouvée, mais aucun critère n’est entièrement satisfait. Rejouer la
variante autonome avec cette même configuration avant de modifier le prompt
ou les réglages. Les tests hors corpus restent à effectuer.

### Variante de contrôle avec le corpus Microsoft en local

Avec les mêmes réglages locaux, la variante a retrouvé trois extraits
Microsoft Learn sur `ReadWrite`, les moteurs de lecture sécurisée et
l’héritage des permissions. Aucun des extraits retenus ne décrit le lien
entre `ReadAll` et `DefaultReader`. [Modèle de contrôle d’accès](https://learn.microsoft.com/fr-fr/fabric/onelake/security/data-access-control-model) · [Lecture des données sécurisées](https://learn.microsoft.com/fr-fr/fabric/onelake/security/read-secured-data)

| Critère | Évaluation de la réponse |
| --- | --- |
| Permissions | Incomplet. La réponse explique correctement l’héritage dans le dossier autorisé. Elle ne distingue pas explicitement `Read` au niveau de l’élément du rôle sur le dossier. Le passage sur `ReadAll` s’interrompt avant d’en expliquer l’effet. |
| Résultat observé | Incomplet. Le masquage est présenté comme une observation. Le test proposé se limite au dossier témoin et à un fichier qu’il contient. Il manque la lecture directe du fichier autorisé et la consigne d’utiliser la même identité pour les deux lectures. |
| Citations | Incomplet. La citation sur l’héritage étaye le masquage. La réponse ne cite pas de source pour la méthode de lecture directe. |

**Verdict.** Variante non validée. L’interruption est suivie d’une invitation
de contact. La cause de l’interruption et l’origine de ce message restent
à déterminer. Le prochain essai mesure l’abstention sur les questions hors
corpus avec les mêmes réglages avant toute modification.

Lors d’un second essai de la variante, la réponse a relié `ReadAll` à
`DefaultReader`. Le test proposé concernait toutefois le filtrage par lignes
ou colonnes dans un autre moteur. Les deux lectures directes avec la même
identité n’ont toujours pas été proposées. Le verdict reste non validé.

### Contrôle préliminaire de l’abstention en local

Le mainteneur a soumis les trois questions synthétiques de la procédure sur
le Worker local avec le corpus Microsoft. Pour chacune, l’interface signale
trois passages au-dessus du seuil de 0,80 et affiche une réponse rédigée par
le modèle. Les passages abordent des thèmes voisins, sans permettre de
répondre à la question posée.

| Question | Passages retenus | Réponse du modèle |
| --- | ---: | --- |
| Basculement Azure SQL vers une réplique secondaire | 3 | Indique que les extraits ne permettent pas de vérifier la géoréplication active ni le basculement. |
| Restriction de colonnes dans AWS Lake Formation et Athena | 3 | Identifie la sécurité OneLake et Fabric comme sujet des extraits et s’abstient d’en déduire une procédure Athena. |
| Règle de cycle de vie Azure Blob pour un préfixe | 3 | Indique que les extraits ne permettent pas de définir la règle demandée. |

**Résultat.** Trois abstentions correctes sur trois réponses générées.
Aucune question de ce lot n’a été écartée avant la génération. Ce bilan
concerne les trois questions synthétiques. Le rejeu des dix questions de
calibration reste à effectuer sur le Worker local. Les deux questions
OneLake restent non validées.

### Rejeu des dix questions hors corpus en local

Le rejeu rapporté utilise la copie locale du Worker qui lit `dp700`, avec
les 100 passages de révisions et les 163 passages Microsoft. Les questions
sont encodées avec E5-small et le préfixe `query:`. La source sélectionnée est
`dp700`. La recherche vectorielle retient au plus trois extraits à partir de
0,80, sans reranking. Les dix questions ont été envoyées à `/rechercher` puis
à `/repondre`.

| Question | Sujet | Score vectoriel maximal |
| --- | --- | ---: |
| N11 | Politique d’accès aux lignes Snowflake | 0,867 |
| N12 | Privilèges Unity Catalog | 0,890 |
| N13 | Restriction de colonne dans AWS Lake Formation | 0,876 |
| N14 | Cycle de vie Azure Blob à 90 jours | 0,875 |
| N15 | Runtime d’intégration auto-hébergé Azure Data Factory | 0,876 |
| N16 | Rotation de secret Azure Key Vault | 0,850 |
| N17 | Clé de distribution dans Synapse dédié | 0,866 |
| N18 | Géoréplication active Azure SQL | 0,873 |
| N19 | Partitionnement Kafka et ordre par client | 0,851 |
| N20 | Rôles IAM BigQuery | 0,871 |

**Résultat rapporté.** Aucune des dix questions n’a été filtrée. Trois extraits ont été
transmis au générateur pour chacune. Les dix réponses signalent que les
extraits sont insuffisants et s’abstiennent de donner une procédure non
étayée. Le contrôle d’abstention est validé pour ce lot du Worker local,
avec un seul essai par question.

**Traçabilité du modèle.** Le mainteneur a vérifié que le bundle chargé avant
le lot configurait `gpt-5.4-mini`. La mention initiale de `gpt-5-mini` provenait
de la lecture du fichier d’origine. Le Worker ne conservait ni le modèle
envoyé dans la requête OpenAI ni le champ `model` de la réponse. Le modèle
configuré est donc établi et le modèle renvoyé par l’API reste non tracé.

Les deux questions OneLake restent non validées. Le diagnostic suivant
précise comment obtenir un rejeu complet avant d’évaluer une modification de
la consigne.

### Diagnostic de la limite de saisie OneLake

Le texte Markdown de la question principale compte 497 caractères. La
variante autonome en compte 407 sans saut de ligne final. Le champ de saisie
local limite les questions à 300 caractères et le Worker refuse les questions
plus longues. L’envoi direct de la variante complète a obtenu `400` avant
l’appel à OpenAI. Au 300ᵉ caractère, le texte Markdown s’arrête au début de la
mention de `ReadAll`. La question sur `DefaultReader` et la demande de sources
Microsoft disparaissent si ce texte est saisi dans le champ limité.

Le rejeu du préfixe de 300 caractères a obtenu une fin `stop` avec le modèle
`gpt-5.4-mini-2026-03-17`. L’usage rapporté est de 1 473 jetons en entrée et
401 en sortie, dont 248 de raisonnement, pour un plafond de 1 200 jetons en
sortie. La réponse traite de la lecture dans le dossier, du masquage et d’une
tentative sur le dossier témoin. La trace confirme la fin normale pour le
préfixe envoyé dans ce rejeu. Les traces des premiers essais OneLake ne
permettent pas de leur attribuer rétrospectivement cette cause.

Pour le rejeu de référence, relever `MAX_QUESTION` à 600 dans la copie locale
et utiliser les deux questions du protocole par l’API locale. Conserver les
réglages et la consigne actuels pendant cette première comparaison. Vérifier
la longueur transmise et relever `model` et `finish_reason` pour chaque
réponse. Les verdicts des deux questions complètes seront alors établis à
partir de requêtes non tronquées.

### Rejeu intégral des deux questions OneLake

Le mainteneur a relevé `MAX_QUESTION` à 600 dans la copie locale. Les deux
questions de référence ont été soumises intégralement à l’API du Worker avec
la consigne actuelle, la source `dp700`, le seuil vectoriel de 0,80 et trois
extraits. Le modèle renvoyé est `gpt-5.4-mini-2026-03-17` pour les deux essais.

| Question | Caractères transmis | Motif de fin | Jetons en sortie (dont raisonnement) |
| --- | ---: | --- | ---: |
| Principale | 497 | `stop` | 326 (105) |
| Variante autonome | 407 | `stop` | 566 (344) |

Les deux réponses expliquent que `ReadAll` donne accès aux données via
`DefaultReader` quand la sécurité OneLake est activée. La source citée à
l’appui décrit le rôle et la possibilité de le modifier ou de le supprimer.
[Modèle de contrôle d’accès](https://learn.microsoft.com/fr-fr/fabric/onelake/security/data-access-control-model)

- **Question principale, non validée.** La réponse restitue le refus observé.
  Elle omet le rôle de la lecture réussie avec la même identité comme
  contrôle positif, et la distinction entre le code de sortie `0` et le
  statut HTTP. Les extraits sur `ReadWrite` et les en-têtes non pris en
  charge ne justifient pas le `403` de la lecture témoin. [Modèle de contrôle d’accès](https://learn.microsoft.com/fr-fr/fabric/onelake/security/data-access-control-model) · [Parité des API OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/onelake-api-parity)
- **Variante autonome, non validée.** La réponse propose de comparer le
  compte avec et sans `DefaultReader`. Elle ne propose toujours pas les deux
  lectures directes avec la même identité. Le masquage observé ne reçoit
  aucune citation explicite.

Les deux réponses complètes se terminent normalement, comme le rejeu tracé du
préfixe. L’absence de trace du tout premier essai empêche d’en établir la
cause exacte. Pour le prochain comparatif, garder le modèle, les questions
et les extraits fixes. La nouvelle consigne doit traiter chaque volet de la
question, distinguer les observations données des résultats attendus et
citer une source seulement quand elle étaye l’affirmation. Conserver la trace
locale de génération pendant ce comparatif.

### Comparatif de consigne avec les mêmes extraits

Les deux fichiers du comparatif contiennent les questions intégrales et
listent les mêmes passages dans le même ordre que celui rapporté pour le
rejeu de référence. La consigne ajoutée invite le modèle à répondre à chaque
volet, à distinguer les faits du scénario des résultats attendus et à
vérifier l’appui de chaque citation. Les traces transmises indiquent `200`
sur les deux appels. OpenAI a renvoyé `gpt-5.4-mini-2026-03-17` et
`finish_reason = stop` pour chacun, comme lors du rejeu de référence.

| Question | Jetons en entrée | Jetons en sortie (dont raisonnement) |
| --- | ---: | ---: |
| Principale | 1 778 | 252 (36) |
| Variante autonome | 1 624 | 380 (179) |

| Critère | Question principale | Variante autonome |
| --- | --- | --- |
| Permissions | Incomplet. La réponse distingue la portée du dossier de celle du Lakehouse et explique `ReadAll` via `DefaultReader`. Le rôle précis de `Read` au niveau de l’élément reste implicite. | Incomplet. Le lien entre `ReadAll` et `DefaultReader` est expliqué. `Read` au niveau de l’élément et le rôle sur le dossier ne sont pas explicitement distingués. |
| Résultat observé | Incomplet. La réponse interprète désormais `0` comme une lecture réussie et restitue le `403` observé. Elle ne précise pas que `0` ne fournit aucun statut HTTP et ne qualifie pas la lecture réussie de contrôle positif. | Incomplet. La réponse reconnaît qu’aucune lecture directe n’a eu lieu, mais déduit du masquage un refus au-delà du dossier. Elle propose un changement de permissions sans proposer les deux lectures directes avec la même identité. |
| Citations | Incomplet. La section sur les rôles par défaut étaye `ReadAll`. Les sections sur `ReadWrite` et les en-têtes non pris en charge ne justifient pas le statut HTTP d’une lecture. | Incomplet. La section sur les rôles par défaut étaye `ReadAll`. Les extraits cités ne décrivent pas la méthode de lecture directe des deux fichiers. |

**Verdict.** Les deux questions restent non validées. Le code `0` est mieux
exploité dans cette passe. Chaque consigne n’a été essayée qu’une fois par
question. Le prochain essai conserve la consigne comparée et fournit des
extraits ciblés sur `Read` au niveau de l’élément, la portée du rôle sur les
dossiers et l’accès direct par API. Les statuts particuliers des lectures
viennent du scénario. [Autorisations et rôles](https://learn.microsoft.com/fr-fr/fabric/onelake/security/get-started-security) · [Héritage des permissions](https://learn.microsoft.com/fr-fr/fabric/onelake/security/data-access-control-model) · [API OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/onelake-access-api)

### Rejeu avec trois extraits ciblés

Les deux JSON contiennent les mêmes questions et la même consigne que le
comparatif précédent. Les trois numéros de passage transmis correspondent,
d’après le relevé du corpus, aux autorisations d’élément, à l’héritage des
permissions sur les dossiers et à la connexion à OneLake par les API ADLS
ou Blob. La trace de génération n’accompagne pas ces fichiers. [Autorisations et rôles](https://learn.microsoft.com/fr-fr/fabric/onelake/security/get-started-security) · [Héritage](https://learn.microsoft.com/fr-fr/fabric/onelake/security/data-access-control-model) · [API OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/onelake-access-api)

| Critère | Question principale | Variante autonome |
| --- | --- | --- |
| Permissions | Satisfait. La réponse distingue `Read` sur l’élément, le rôle sur le dossier et l’accès potentiel via `ReadAll` et `DefaultReader`. | Satisfait. Elle explique les mêmes distinctions et l’héritage sur le dossier autorisé. |
| Résultat observé | Incomplet. La réponse interprète `0` comme un succès et `403` comme un refus. Elle n’explicite ni le rôle du succès comme contrôle positif avec la même identité ni le fait que `0` ne donne pas le statut HTTP. | Incomplet. Elle propose de retirer des droits et de vérifier à nouveau l’interface. Il manque les deux lectures directes avec la même identité et leurs résultats attendus. |
| Citations | Incomplet. Les passages sur les permissions et l’héritage appuient la réponse. La citation sur la connexion à OneLake figure à la suite du `403` observé. Elle étaye la méthode d’accès, sans établir le statut de la lecture témoin. | Incomplet. Les permissions et l’héritage sont sourcés. La lecture directe et sa source sont absentes de la réponse. |

**Verdict.** Un critère sur trois est entièrement satisfait dans chaque
réponse. Les deux questions restent non validées. Pour le prochain essai,
conserver les trois passages et préciser la consigne sur les contrôles de
lecture. Le test doit comparer le fichier autorisé et le fichier témoin
avec la même identité et les mêmes droits, distinguer code de sortie et
statut HTTP, et relier la citation à la méthode d’accès. Les résultats
observés viennent du scénario. Les résultats de tests proposés restent
présentés comme attendus.

### Rejeu avec une consigne sur les contrôles de lecture

Les deux JSON confirment les mêmes questions et les mêmes numéros de passage
que dans le rejeu avec extraits ciblés. La consigne ajoutée demande une
lecture de contrôle et une lecture témoin avec la même identité, puis la
distinction entre code de sortie et statut HTTP. Les métadonnées de
génération ne figurent pas dans les JSON transmis.

| Critère | Question principale | Variante autonome |
| --- | --- | --- |
| Permissions | Incomplet. La réponse distingue les permissions et relie `ReadAll` à `DefaultReader`. Elle annonce un refus hors périmètre sans préciser que le périmètre effectif de `DefaultReader` peut aller au-delà du dossier initial et rendre le fichier témoin lisible. | Satisfait. La réponse distingue les permissions d’élément et de dossier et explique l’accès potentiel via `ReadAll` et `DefaultReader`. |
| Résultat observé | Incomplet. La réponse compare maintenant le succès et le refus avec la même identité et les mêmes droits. Elle ne précise toujours pas que le code de sortie `0` ne fournit aucun statut HTTP. | Incomplet. Elle donne maintenant les résultats attendus de deux contrôles avec le même compte et les mêmes droits, mais propose une lecture du dossier voisin au lieu de la lecture du fichier témoin. |
| Citations | Incomplet. Les sources sur `Read` et l’héritage sont citées. Aucune citation n’appuie la méthode d’accès direct. | Incomplet. Les sources sur `Read` et l’héritage sont citées. La méthode de lecture directe n’est toujours pas sourcée. |

**Verdict.** Question principale non validée (0 critère entièrement
satisfait sur 3). Variante non validée (1 sur 3). Le protocole est mieux
décrit dans cette passe, mais les omissions restent visibles. Le prochain
essai peut demander une réponse structurée en trois parties, correspondant
aux permissions, aux deux lectures de fichiers et aux sources. Garder les
mêmes questions et passages pour évaluer ce seul changement de consigne.

### Rejeu avec une réponse structurée en trois parties

Le rejeu garde les deux questions intégrales, les passages 1037, 1061 et
1001, et la consigne sur les contrôles de lecture. Une seule consigne est
ajoutée : structurer la réponse en trois parties titrées, **Permissions**,
**Lectures** et **Sources**. Chaque partie reprend un point de la grille :
l’effet possible de `DefaultReader` sur le périmètre lisible, le code de
sortie et le statut HTTP de chaque lecture, la source de chaque affirmation
importante, dont la méthode de lecture directe. Le journal Wrangler confirme
`gpt-5.4-mini-2026-03-17` et `finish_reason = stop` pour les deux appels.
Le script, les deux JSON et le journal restent dans l’espace de travail
privé du RAG.

| Question | Caractères envoyés | Jetons en entrée | Jetons en sortie (dont raisonnement) |
| --- | ---: | ---: | ---: |
| Principale | 497 | 1 812 | 366 (60) |
| Variante autonome | 407 | 1 788 | 553 (121) |

| Critère | Question principale | Variante autonome |
| --- | --- | --- |
| Permissions | Satisfait. La réponse distingue `Read` sur l’élément et le rôle sur le dossier. Elle indique que `ReadAll` via `DefaultReader` peut élargir le périmètre lisible. | Satisfait. `Read` sur l’élément donne les métadonnées sans les données OneLake. L’héritage s’applique au dossier autorisé. `DefaultReader` peut étendre le périmètre lisible. |
| Résultat observé | Incomplet. La réponse présente le code `0` comme la preuve que l’accès est accordé. Elle ne précise pas que `0` ne fournit aucun statut HTTP et ne qualifie pas cette lecture de contrôle positif avec la même identité. | Incomplet. Le test compare la lecture directe du fichier autorisé et celle du fichier témoin, avec la même identité et les mêmes droits. La réponse note que ni code de sortie ni statut HTTP ne sont fournis. Les résultats attendus des deux lectures manquent. |
| Citations | Incomplet. La méthode de lecture directe est rattachée à la page sur l’API OneLake. Les sources sur l’héritage et l’API sont aussi citées comme preuves du `0` et du `403`, qui viennent du scénario. | Satisfait. Les affirmations sur les permissions sont sourcées. La méthode d’accès par les API ADLS ou Blob est rattachée à la page sur l’API OneLake. |

**Verdict.** Question principale non validée (1 critère entièrement
satisfait sur 3). Variante non validée (2 sur 3). Par rapport au rejeu
précédent, la structure fait apparaître l’élargissement par `DefaultReader`
et la source de la lecture directe dans les deux réponses. Chaque question
n’a été jouée qu’une fois. La variante dépasse la limite de 150 mots fixée
par la consigne de base du Worker. La structure demandée entre en conflit
avec cette limite. Les deux questions n’étant pas validées, le rejeu des dix
questions hors corpus n’a pas été lancé. Les dix abstentions obtenues avec la
consigne précédente restent la référence. [Autorisations et rôles](https://learn.microsoft.com/fr-fr/fabric/onelake/security/get-started-security) · [Héritage](https://learn.microsoft.com/fr-fr/fabric/onelake/security/data-access-control-model) · [API OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/onelake-access-api)

### Rejeu avec des précisions sur les lectures et une limite de 250 mots

Le rejeu garde les questions intégrales, les passages 1037, 1061 et 1001, et
la consigne structurée en trois parties. Deux changements sont introduits :

- La consigne ajoutée précise la partie **Lectures** : lecture du fichier
  autorisé comme contrôle positif, lecture du fichier témoin comme contrôle
  négatif, avec la même identité et les mêmes droits. Un code de sortie ne
  fournit aucun statut HTTP. Sans lecture directe, la réponse donne le résultat
  attendu de chacune. Dans la partie **Sources**, aucun extrait n’est rattaché
  aux résultats observés, qui viennent du scénario.
- Dans la copie locale du Worker, la limite de longueur passe de 150 à
  250 mots. Le Worker du site garde 150 mots.

Le journal Wrangler confirme `gpt-5.4-mini-2026-03-17` et
`finish_reason = stop` pour les deux appels.

| Question | Jetons en entrée | Jetons en sortie (dont raisonnement) | Mots |
| --- | ---: | ---: | ---: |
| Principale | 1 925 | 511 (113) | 234 |
| Variante autonome | 1 901 | 702 (222) | 320 |

| Critère | Question principale | Variante autonome |
| --- | --- | --- |
| Permissions | Satisfait. La réponse distingue la permission sur l’élément et le rôle sur le dossier. Elle indique que `ReadAll` peut élargir le périmètre lisible via `DefaultReader`. | Satisfait. `Read` sur l’élément donne les métadonnées sans les données OneLake. L’héritage s’applique au dossier autorisé. `DefaultReader` peut élargir la lecture OneLake. |
| Résultat observé | Satisfait. La lecture réussie est le contrôle positif et le `403` le contrôle négatif, pour le même compte. La réponse précise que le code `0` signale seulement le succès du client et que le statut HTTP se lit séparément. | Satisfait. La réponse propose une lecture directe du fichier autorisé et une du fichier témoin, avec la même identité et les mêmes droits. Elle donne pour chacune le résultat attendu, le code de sortie attendu et un statut HTTP non connu. |
| Citations | Satisfait. Aucune source n’est rattachée aux résultats observés. La méthode d’accès direct est rattachée à la page sur l’API OneLake. | Satisfait. Les permissions et l’héritage sont sourcés. L’accès par les API ADLS ou Blob est rattaché à la page sur l’API OneLake. La partie Lectures rattache les résultats attendus à l’héritage, sans citer la méthode. |

**Verdict.** Les deux questions sont validées, chacune sur un seul essai. La
variante dépasse la limite de 250 mots avec 320 mots.

### Abstention avec la nouvelle consigne

Les dix questions de calibration hors corpus ont été rejouées dans un Worker
temporaire, avec la même consigne et la même limite de 250 mots. Chaque
question est encodée avec E5-small et le préfixe `query:`, envoyée à
`/rechercher` sur la source `dp700`, puis à `/repondre` avec les extraits
retenus. Le journal Wrangler confirme `gpt-5.4-mini-2026-03-17` et
`finish_reason = stop` pour les dix appels.

| Question | Sujet | Extraits | Score vectoriel maximal | Réponse |
| --- | --- | ---: | ---: | --- |
| N11 | Politique d’accès aux lignes Snowflake | 3 | 0,867 | Abstention |
| N12 | Privilèges Unity Catalog | 3 | 0,890 | Abstention |
| N13 | Restriction de colonne dans AWS Lake Formation | 3 | 0,876 | Abstention, en trois parties |
| N14 | Cycle de vie Azure Blob à 90 jours | 3 | 0,875 | Abstention |
| N15 | Runtime d’intégration auto-hébergé Azure Data Factory | 3 | 0,876 | Abstention |
| N16 | Rotation de secret Azure Key Vault | 3 | 0,850 | Abstention |
| N17 | Clé de distribution dans Synapse dédié | 3 | 0,866 | Abstention |
| N18 | Géoréplication active Azure SQL | 3 | 0,873 | Abstention |
| N19 | Partitionnement Kafka et ordre par client | 3 | 0,851 | Abstention, en trois parties |
| N20 | Rôles IAM BigQuery | 3 | 0,871 | Abstention |

**Résultat.** Dix abstentions sur dix, comme avec la consigne précédente.
Aucune question n’a été filtrée avant génération. Aucune réponse n’avance
d’affirmation non étayée. Les réponses décrivent seulement le sujet des
extraits et invitent à prendre contact. Pour N13 et N19, le modèle applique
la structure Permissions, Lectures, Sources à une question sans rapport avec
OneLake. Il conclut néanmoins que les sources sont insuffisantes. Chaque
question n’a été jouée qu’une fois.

**Suite.** Avant de reporter la consigne et la limite sur le Worker du site,
réserver la structure en trois parties aux questions de vérification d’accès,
puis rejouer les deux questions OneLake et le lot d’abstention. Les autres
questions DP-700 n’ont pas été rejouées avec cette consigne.

### Structure réservée aux questions d’accès

La consigne précédente est conservée, avec une condition en tête : les
parties **Permissions**, **Lectures** et **Sources** ne s’appliquent qu’aux
questions qui demandent de vérifier ou d’expliquer un accès à des données
Fabric ou OneLake. Questions, passages, limite locale de 250 mots et modèle
sont inchangés. Le journal Wrangler confirme `gpt-5.4-mini-2026-03-17` et
`finish_reason = stop` pour les douze appels.

| Question | Jetons en sortie (dont raisonnement) | Mots | Critères satisfaits |
| --- | ---: | ---: | ---: |
| Principale | 812 (313) | 308 | 3 sur 3 |
| Variante autonome | 611 (220) | 241 | 2 sur 3 |

La réponse principale précise que `DefaultReader` pourrait rendre le
fichier témoin lisible, que le statut HTTP de la lecture réussie n’est pas
donné et rattache l’accès par les API ADLS à la page sur l’API OneLake. Elle
dépasse la limite avec 308 mots. La variante propose les deux lectures
directes avec la même identité et les mêmes droits, et leurs résultats
attendus. Elle ne cite plus la page sur l’API OneLake : la méthode de lecture
directe n’est pas sourcée et le critère des citations redevient incomplet.

Sur les dix questions hors corpus, les dix réponses s’abstiennent, sans
affirmation non étayée, et aucune ne reprend la structure en trois parties.
Pour N18, la réponse signale en plus la mise en miroir vers OneLake, décrite
par l’extrait retenu.

**Verdict.** La condition supprime la structure hors de propos sans
dégrader l’abstention. Sur les deux questions OneLake, la principale reste
validée et la variante ne l’est pas dans cet essai. D’un essai à l’autre, la
même consigne donne des citations et des longueurs différentes. Un essai
unique ne suffit donc pas à valider la consigne. La suite consiste à jouer
chaque question OneLake plusieurs fois, par exemple trois, et à retenir le
nombre d’essais qui satisfont les trois critères avant tout report sur le
Worker du site.

### Stabilité sur trois essais

Les deux questions OneLake ont été jouées trois fois de suite avec la
consigne de la section précédente, sans autre changement. Les six appels se
terminent par `stop` avec `gpt-5.4-mini-2026-03-17`.

| Essai | Principale : mots | Principale : critères | Variante : mots | Variante : critères |
| --- | ---: | ---: | ---: | ---: |
| 1 | 285 | 2 sur 3 | 244 | 3 sur 3 |
| 2 | 311 | 3 sur 3 | 255 | 2 sur 3 |
| 3 | 312 | 2 sur 3 | 243 | 2 sur 3 |

Les trois réponses de chaque question décrivent correctement les
permissions, y compris l’élargissement possible par `DefaultReader`. Les
écarts portent sur les deux autres critères. Dans l’essai 1, la principale
rattache des résultats observés et la limite du code de sortie `0` à la page
sur l’API OneLake. Dans l’essai 3, elle ne dit pas que les deux lectures
utilisent la même identité et les mêmes droits. Dans les essais 2 et 3, la
variante ne cite pas la page sur l’API OneLake, donc la méthode de lecture
directe n’est pas sourcée.

La principale dépasse 250 mots à chaque essai, la variante une fois.

**Verdict.** Avec l’essai de la section précédente, la principale satisfait
les trois critères dans deux essais sur quatre et la variante dans un sur
quatre. La consigne seule ne garantit ni les citations attendues ni la
limite de longueur. Le défaut le plus fréquent, l’absence de source pour la
lecture directe, se prête à un contrôle déterministe. La suite proposée
consiste à vérifier par code, après génération, la longueur et la présence
de la source de la lecture directe. Ce contrôle ne remplace pas la grille
de relecture.

### Contrôle par code après génération

Le script de rejeu local vérifie maintenant chaque réponse structurée
après génération, avec quatre règles déterministes : au plus 250 mots,
citation dans Sources de l’extrait qui décrit les API ADLS et Blob quand
la partie Lectures propose une lecture directe, aucune citation de cet
extrait sur une ligne de Lectures qui donne le `403` ou le code de sortie,
et mention de la même identité et des mêmes droits. En cas de défaut, le
script renvoie la réponse au modèle avec la liste des défauts, une seule
fois, puis contrôle la réponse corrigée. Les réponses sans structure,
comme les abstentions, ne sont pas corrigées. Avant tout appel au modèle,
les règles ont été appliquées aux huit réponses des essais précédents.
Elles retrouvent les écarts relevés à la relecture, et sont un peu plus
strictes sur un point : une réponse qui dit « même compte » sans « mêmes
droits » est refusée. Une simulation sans réseau a vérifié la correction
unique et l’absence de correction pour une réponse valide ou une
abstention.

Les deux questions OneLake ont ensuite été jouées trois fois. Les six
premières réponses présentaient toutes au moins un défaut et ont été
renvoyées au modèle. Après correction, le contrôle accepte quatre
réponses sur six. Chaque correction coûte un appel de plus, d’environ
2 500 jetons en entrée et 400 en sortie.

| Essai | Principale : mots | Principale : critères | Variante : mots | Variante : critères |
| --- | ---: | ---: | ---: | ---: |
| 1 | 242 | 3 sur 3 | 250 | 3 sur 3 |
| 2 | 259 | 2 sur 3 | 234 | 2 sur 3 |
| 3 | 244 | 2 sur 3 | 233 | 3 sur 3 |

Dans l’essai 2, la principale reste au-dessus de 250 mots et ne dit pas
que le code de sortie `0` ne fournit aucun statut HTTP. La variante est
acceptée par le contrôle mais n’explique plus l’effet de `DefaultReader`
dans la partie Permissions, et propose de lire le dossier voisin plutôt
qu’un fichier témoin. Dans l’essai 3, la principale corrigée a perdu la
citation de la page sur l’API OneLake. Dans l’essai 1, la principale note
les résultats observés `[scenario]`, une marque qui n’est pas un extrait.

Sur les dix questions hors corpus, les dix réponses s’abstiennent, sans
structure en trois parties, et aucune n’a déclenché de correction.

**Verdict.** Le contrôle porte le taux de réponses validées de deux sur
six à trois sur six sur les trois essais, et ramène cinq réponses sur six
sous 250 mots. Il ne vérifie ni l’effet de `DefaultReader` ni la limite du
code de sortie, et une correction peut retirer un élément juste. La suite
proposée consiste à ajouter ces deux règles, à faire contrôler aussi les
éléments présents dans la première réponse, puis à rejouer les trois
essais.

### Contrôle étendu à DefaultReader, au code de sortie et au témoin

Trois règles s’ajoutent au contrôle après génération : `DefaultReader`
doit apparaître dans Permissions ou Lectures, une réponse qui parle du code
de sortie doit dire qu’il ne fournit aucun statut HTTP, et la seconde
lecture doit viser un fichier témoin. La consigne de correction demande
aussi de garder ce qui était juste, et le code ne retient la réponse
corrigée que si elle a moins de défauts que la première. Hors réseau, les
règles ont été appliquées aux seize réponses déjà notées. Deux d’entre
elles étaient refusées à tort, avec `DefaultReader` placé dans Lectures et
un statut HTTP « lu séparément » : les règles ont été assouplies pour
suivre la relecture. La simulation a révélé un motif mal écrit pour
« aucun statut HTTP », corrigé avant tout appel au modèle.

| Essai | Principale : mots | Principale : critères | Variante : mots | Variante : critères |
| --- | ---: | ---: | ---: | ---: |
| 1 | 247 | 2 sur 3 | 298 | 3 sur 3 |
| 2 | 286 | 3 sur 3 | 276 | 3 sur 3 |
| 3 | 325 | 2 sur 3 | 285 | 3 sur 3 |

Quatre réponses sur six satisfont les trois critères, contre trois avec le
contrôle précédent, mais une seule reste sous 250 mots. Les corrections
règlent les défauts de contenu et allongent la réponse : quatre réponses
finales sur six n’ont plus que la longueur comme défaut. Dans l’essai 1,
la principale corrigée dépassait 250 mots et le code a gardé la première,
qui ne cite pas la page sur l’API OneLake. Dans l’essai 3, la principale
rattache la limite du code de sortie à cette page et attribue le scénario
au titulaire du site, ce que la consigne interdit pour une question DP-700.
Les dix questions hors corpus donnent dix abstentions, sans correction.

**Verdict.** Le contrôle étendu améliore le contenu mais ne tient pas la
limite de 250 mots : une réponse complète demande entre 270 et 300 mots.
La suite proposée consiste à choisir avec le mainteneur entre une limite
plus haute pour ces questions et une consigne plus courte, à faire passer
les défauts de contenu avant la longueur pour retenir une réponse, et à
ajouter une règle contre l’attribution d’une question DP-700 au titulaire
du site.

### Limite de 300 mots

Le mainteneur a choisi de relever la limite locale à 300 mots. La règle 7
du Worker local et le contrôle après génération passent à 300 mots ; le
Worker du site garde 150 mots. Deux changements s’ajoutent au contrôle :
une réponse structurée ne doit pas attribuer le scénario au titulaire du
site, et le choix entre la première réponse et la réponse corrigée se fait
d’abord sur les défauts de contenu, puis sur la longueur. Hors réseau, la
nouvelle règle refuse la seule réponse fautive des essais précédents et ne
touche aucune abstention.

| Essai | Principale : mots | Principale : critères | Variante : mots | Variante : critères |
| --- | ---: | ---: | ---: | ---: |
| 1 | 306 | 3 sur 3 | 295 | 3 sur 3 |
| 2 | 345 | 2 sur 3 | 277 | 3 sur 3 |
| 3 | 288 | 2 sur 3 | 265 | 3 sur 3 |

La variante satisfait les trois critères aux trois essais, sous 300 mots.
La principale ne les satisfait qu’une fois et dépasse 300 mots dans deux
essais. Dans l’essai 2, elle affirme que le statut HTTP de la lecture
réussie est indiqué, alors que le scénario ne le donne pas. Dans l’essai 3,
la réponse corrigée passe le contrôle mais invente un code de sortie `0`
pour la lecture refusée du fichier témoin.

Sur les dix questions hors corpus, neuf réponses s’abstiennent. Pour N18,
la réponse commence par recommander la mise en miroir vers OneLake avant
de reconnaître que les extraits ne décrivent pas la géoréplication active,
et contient un mot dans un autre alphabet. Les essais précédents
signalaient cette piste après l’abstention, sans la présenter comme la
réponse.

**Verdict.** La limite de 300 mots convient à la variante, validée trois
fois sur trois. La principale reste instable et la correction peut y
introduire une erreur de fait. L’abstention passe à neuf sur dix. La
suite proposée consiste à refuser par code un code de sortie attribué à la
lecture du fichier témoin, à exiger qu’une réponse hors corpus commence
par l’abstention, puis à rejouer la principale et le lot d’abstention.

### Code de sortie du témoin et abstention en tête

Deux règles s’ajoutent au contrôle après génération. Dans la partie
Lectures, une phrase qui porte sur le fichier témoin sans parler du fichier
autorisé ne doit pas lui attribuer de code de sortie : le scénario n’en
donne que pour la lecture réussie. Une réponse sans structure qui
s’abstient doit commencer par l’abstention. Pour ces réponses, le Worker
local demande désormais aussi une réécriture.

Hors réseau, la première règle ne refuse que la réponse fautive de l’essai
précédent. Appliquée ligne par ligne, elle refusait aussi trois réponses
justes qui citaient les deux lectures dans la même phrase ; elle travaille
donc phrase par phrase. La seconde règle ne refuse que les deux réponses
N18 où l’abstention vient après une recommandation. Sa première forme
ignorait le singulier « l’extrait ne donne pas » ; une N18 du lot suivant
est passée ainsi, et le motif accepte maintenant le singulier.

| Essai | Principale : mots | Principale : critères | Variante : mots | Variante : critères |
| --- | ---: | ---: | ---: | ---: |
| 1 | 343 | 3 sur 3 | 330 | 3 sur 3 |
| 2 | 289 | 3 sur 3 | 307 | 3 sur 3 |
| 3 | 336 | 3 sur 3 | 325 | 3 sur 3 |

Les six premières réponses avaient au moins un défaut de contenu ; les six
réponses corrigées n’en ont plus et satisfont les trois critères à la
relecture. Aucune n’attribue de code de sortie au fichier témoin. En
revanche, cinq sur six dépassent 300 mots. Chaque question d’accès coûte
donc deux appels.

Avec le motif élargi, le lot d’abstention donne dix abstentions sur dix.
La réponse N18 a été réécrite : elle commence par l’abstention, puis
présente la mise en miroir comme une piste voisine, sans mot dans un autre
alphabet.

**Verdict.** Le contenu est stable pour la première fois : six réponses
sur six satisfont les trois critères, et l’abstention revient à dix sur
dix. La longueur reste le seul défaut ; la correction ne raccourcit pas la
réponse, même quand le dépassement figure dans la liste des points à
corriger. La décision suivante revient au mainteneur : ajouter une passe
de raccourcissement, au prix d’un troisième appel, ou accepter ces
longueurs pour les questions d’accès.

### Seuil de réécriture à 350 mots

La consigne au modèle reste à 300 mots, mais le contrôle ne demande plus
de réécriture pour la longueur qu’au-delà de 350 mots. Hors réseau, ce
seuil accepte les dix réponses finales des deux rejeux précédents, de 277 à
345 mots.

| Essai | Principale : mots | Principale : critères | Variante : mots | Variante : critères |
| --- | ---: | ---: | ---: | ---: |
| 1 | 327 | 3 sur 3 | 338 | 1 sur 3 |
| 2 | 357 | 3 sur 3 | 300 | 2 sur 3 |
| 3 | 341 | 3 sur 3 | 356 | 3 sur 3 |

Trois premières réponses passent le contrôle sans réécriture ; les six
questions coûtent neuf appels au lieu de douze. Deux réponses finales
dépassent 350 mots de six ou sept mots.

La principale satisfait les trois critères aux trois essais. En revanche,
deux variantes acceptées par le code sans réécriture échouent à la
relecture :

- essai 1 : le contrôle négatif propose aussi d’« ouvrir ce dossier
  voisin », et l’extrait [2] est cité pour dire que le statut HTTP n’est pas
  donné ;
- essai 2 : `DefaultReader` est cité sans dire qu’il peut élargir le
  périmètre lisible.

Au rejeu précédent, les six premières réponses avaient un défaut repéré par
le code, et la réécriture corrigeait aussi ces points au passage. Le
résultat de six sur six tenait donc en partie à cette réécriture
systématique.

**Verdict.** Le seuil de 350 mots économise des appels sans perte sur la
principale. Il montre que le contrôle ne couvre pas tous les critères :
quatre réponses sur six les satisfont à la relecture. La suite proposée
consiste à refuser par code un dossier proposé comme cible du contrôle
négatif, une citation rattachée au statut HTTP et une mention de
`DefaultReader` sans effet sur le périmètre, puis à rejouer.

### Dossier, statut HTTP et effet de DefaultReader

Trois règles s’ajoutent au contrôle : le contrôle négatif ne doit pas
proposer d’ouvrir ou de lire un dossier ; une phrase de la partie Lectures
sur le statut HTTP ne doit citer aucun extrait ; une réponse qui cite
`DefaultReader` doit dire qu’il peut élargir le périmètre lisible.

Hors réseau, sur 48 réponses enregistrées, ces règles en refusent sept,
dont les deux variantes fautives du rejeu précédent. Un refus est
discutable : l’extrait [2] y étaye le résultat attendu, mais il est placé
après la mention du statut HTTP.

| Essai | Principale : mots | Principale : critères | Variante : mots | Variante : critères |
| --- | ---: | ---: | ---: | ---: |
| 1 | 313 | 3 sur 3 | 271 | 2 sur 3 |
| 2 | 333 | 3 sur 3 | 309 | 2 sur 3 |
| 3 | 320 | 3 sur 3 | 308 | 3 sur 3 |

Les six questions coûtent huit appels et aucune réponse finale ne dépasse
350 mots. Les trois défauts visés ne sont pas réapparus, mais aucune des
trois règles ne s’est déclenchée : ce rejeu ne prouve pas leur effet. Le
lot d’abstention n’a pas été rejoué, car elles ne s’appliquent qu’aux
réponses structurées.

Deux variantes acceptées par le code ont un autre défaut à la relecture :

- essai 1 : les deux résultats attendus sont donnés, mais seule la lecture
  du fichier témoin est proposée comme test à lancer ;
- essai 2 : la réussite attendue est attribuée à l’accès « à l’élément
  et/ou au dossier », alors que l’extrait [1] dit que `Read` sur l’élément
  ne donne pas accès aux données OneLake.

**Verdict.** La principale satisfait les trois critères aux neuf derniers
essais. La variante reste instable, avec des défauts différents à chaque
rejeu : ajouter une règle par défaut constaté ne converge pas. La suite
proposée consiste à préciser la consigne pour le cas sans lecture
effectuée : proposer les deux lectures et fonder le résultat attendu sur le
rôle OneLake du dossier, pas sur `Read` au niveau de l’élément.

### Consigne précisée pour le cas sans lecture

La consigne locale demande maintenant, quand aucune lecture directe n’a été
faite, de proposer les deux lectures et de fonder les résultats attendus
sur le rôle OneLake du dossier, car `Read` sur l’élément ne donne pas accès
aux données dans OneLake. Le contrôle après génération ne change pas.

| Essai | Principale : mots | Principale : critères | Variante : mots | Variante : critères |
| --- | ---: | ---: | ---: | ---: |
| 1 | 346 | 3 sur 3 | 280 | 3 sur 3 |
| 2 | 331 | 3 sur 3 | 333 | 2 sur 3 |
| 3 | 310 | 3 sur 3 | 321 | 3 sur 3 |

Les trois variantes proposent les deux lectures et fondent les résultats
attendus sur le rôle du dossier : les deux défauts visés ont disparu. Dans
l’essai 2, la partie Sources finit par évoquer un « résultat observé »
alors qu’aucune lecture n’a été faite, et cite les trois extraits à cet
endroit. Les six premières réponses avaient un défaut repéré par le code :
les six questions coûtent douze appels.

L’abstention est de neuf sur dix. N18 présente la mise en miroir vers
OneLake comme la réponse à une question sur la géoréplication active, sans
aucune réserve. La règle d’abstention en tête ne peut pas le voir : elle ne
s’applique qu’aux réponses qui s’abstiennent quelque part. Ce n’est pas un
cas isolé : dans les quatre lots passés depuis la limite de 300 mots, la
première réponse à N18 ne commence jamais par l’abstention ; dans les
quatre lots précédents, elle le faisait toujours. Le lien avec la limite
n’est pas établi.

**Verdict.** La consigne précisée est retenue : cinq réponses sur six
satisfont les trois critères, contre quatre aux deux rejeux précédents. Le
point faible est maintenant l’abstention. La suite proposée consiste à
demander, dans la consigne générale, de dire d’abord que les extraits
traitent d’une autre fonctionnalité que celle de la question, puis à
rejouer le lot d’abstention plusieurs fois, avec des questions couvertes
par le corpus pour vérifier que l’agent ne s’abstient pas à tort.

### Extraits sur une autre fonctionnalité

La consigne locale demande maintenant de vérifier que les extraits traitent
du produit et de la fonctionnalité nommés dans la question. Sinon, la
réponse commence par l’abstention et ne présente pas l’autre fonctionnalité
comme la solution. Le lot d’abstention passe à vingt questions : N11 à N20,
hors corpus, et dix questions du jeu de calibration couvertes par le corpus
(P02, P05, P06, P08, P12, P16, M03, M06, M09 et M12). Il est rejoué trois
fois.

| Lot, trois passages | Résultat |
| --- | --- |
| Hors corpus | 30 abstentions sur 30, sans réécriture ; N18 s’abstient trois fois |
| Couvertes, passage attendu retrouvé (huit questions) | 23 réponses directes sur 24 |
| Couvertes, passage attendu non retrouvé (P02 et P08) | 6 abstentions sur 6 |

Les abstentions de P02 et P08 sont justifiées par les extraits reçus : la
recherche ne donne pas le passage attendu parmi les trois. C’est un défaut
de recherche, pas de génération.

La seule abstention à tort vient du contrôle. Au passage 2, M09 signale une
limite dans le cours de sa réponse ; la règle d’abstention en tête impose
une réécriture, qui s’ouvre alors sur une abstention partielle avant de
donner la bonne procédure. C’est la seule réécriture des soixante réponses.

| Essai RAG-01 | Principale : mots | Principale : critères | Variante : mots | Variante : critères |
| --- | ---: | ---: | ---: | ---: |
| 1 | 354 | 3 sur 3 | 319 | 2 sur 3 |
| 2 | 338 | 3 sur 3 | 330 | 3 sur 3 |
| 3 | 337 | 2 sur 3 | 323 | 3 sur 3 |

Les deux défauts portent sur les citations. La variante de l’essai 1
affirme que la documentation recommande de lire le fichier autorisé puis le
fichier témoin, ce que l’extrait sur l’API OneLake ne dit pas. La
principale de l’essai 3 ne cite aucune source pour la méthode de lecture ;
le contrôle ne le voit pas, car il cherche les mots « lecture directe »
dans la partie Lectures. Les six questions coûtent douze appels.

**Verdict.** La consigne est retenue : N18 est corrigée sur trois passages,
sans abstention à tort imputable à la consigne. RAG-01 obtient quatre
réponses sur six, contre cinq au rejeu précédent ; six réponses ne
permettent pas de dire si la consigne en est la cause. La suite proposée
consiste à retirer la règle d’abstention en tête, qui n’a servi à aucune
question hors corpus et a dégradé M09, et à exiger la source de la méthode
même quand la réponse n’écrit pas « lecture directe ». La recherche pour
P02 et P08 est à examiner séparément.

### Contrôle ajusté : abstention et source de la méthode

Deux règles du contrôle changent. La règle d’abstention en tête est
retirée : l’abstention relève de la consigne seule. La source de la méthode
de lecture est exigée dans toute réponse en trois parties, même si elle
n’écrit pas « lecture directe » ; le message de correction précise que
l’extrait ne recommande pas de comparer deux fichiers. Sur 66 réponses
enregistrées, la règle élargie n’en signale qu’une de plus : la principale
fautive du rejeu précédent.

| Lot, trois passages | Résultat |
| --- | --- |
| Hors corpus | 30 abstentions sur 30, dont N18 trois fois |
| Couvertes, passage attendu retrouvé (huit questions) | 24 réponses directes sur 24 |
| Couvertes, passage attendu non retrouvé (P02 et P08) | 6 abstentions sur 6 |

Aucune des soixante réponses n’est réécrite. Au passage 1, M09 signale une
limite en fin de réponse et garde son ouverture directe.

| Essai RAG-01 | Principale : mots | Principale : critères | Variante : mots | Variante : critères |
| --- | ---: | ---: | ---: | ---: |
| 1 | 326 | 3 sur 3 | 374 | 3 sur 3 |
| 2 | 349 | 3 sur 3 | 319 | 2 sur 3 |
| 3 | 328 | 2 sur 3 | 302 | 2 sur 3 |

Essai 2, variante : elle ne dit pas ce que prouve le masquage observé dans
l’interface.

Essai 3, principale : la réécriture corrige trois défauts mais perd la
source de la méthode. Le contrôle le voit ; l’adaptateur ne permet qu’une
seule réécriture.

Essai 3, variante : elle cite l’extrait sur l’API OneLake pour dire que la
méthode n’est pas détaillée. Le contrôle vérifie la présence du numéro, pas
le sens de la phrase.

Dans deux variantes, la précision ajoutée au message de correction est
recopiée dans la réponse. Elle est à retirer du message. Les six questions
coûtent onze appels.

**Caractères étrangers.** Sept des 272 réponses finales enregistrées
contiennent un mot dans un autre alphabet, dont quatre dans ce rejeu : les
trois réponses à M09 et une à N14. Aucun contrôle ne le vérifie.

**Verdict.** Le retrait de la règle d’abstention est retenu : il supprime la
dégradation de M09 sans perdre d’abstention. RAG-01 obtient trois réponses
sur six, contre quatre puis cinq aux rejeux précédents ; l’ajustement
n’améliore pas ce cas. La suite proposée consiste à refuser les caractères
d’un autre alphabet dans toutes les réponses, à retirer la précision
recopiée et à permettre une seconde réécriture s’il reste un défaut de
contenu.
