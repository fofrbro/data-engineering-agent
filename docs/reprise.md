# Reprise — Data Engineering Agent

## État initial (10 décembre 2026)
Le dépôt dispose d'une chaîne PLAN / VALIDATE / EXECUTE / VERIFY / AUDIT, d'une démo limitée aux exemples et de tests GitHub Actions. Le dernier contrôle pytest connu sur main (commit 2d6a64c) est réussi. Les expérimentations Fabric documentées dans fabric/README.md comprennent le chargement Delta incrémental et idempotent, la reprise après interruption et la vérification des agrégats. Ces résultats historiques n'ont pas été reproduits dans cette session.

## Prochain chantier
Spécifier une intégration OneLake/Fabric progressive : accès en lecture seule, environnement de test, authentification à privilèges minimaux, transfert de petits exports, déclenchement contrôlé des notebooks, suivi d'état et reprise sans doublon. Aucun accès cloud ni déploiement dans la PR d'initialisation.

## Équipe
Lire AGENTS.md et les définitions .codex/agents/. Vérifier leur découverte dans une session Codex compatible avant de considérer l'équipe opérationnelle. Les sous-agents héritent des permissions du parent ; une revue indépendante nécessite une session isolée en lecture seule.

## Vérification de l’initialisation
La configuration a été validée sur Codex CLI `0.172.0-alpha.2`. Les sept profils apparaissent dans l’outil de délégation du CLI quand la configuration du projet est chargée. Deux sous-agents Cloud ont été mobilisés et la suite locale a réussi avec 486 tests sous Python 3.14.10. Voir le [rapport d’initialisation](rapport-initialisation.md) pour les limites de la vérification.

## DE-01 — Spécification Fabric et OneLake

La [spécification DE-01](specifications/DE-01-integration-fabric.md) a été validée et fusionnée dans `codex/plan-action` au commit `9c503af`. [PR nº 2](https://github.com/fofrbro/data-engineering-agent/pull/2) La suite existante a réussi avec 486 tests sous Python 3.14.10. Quatre sous-agents Cloud génériques ont contribué. Les profils TOML correspondants et les accès Fabric distants restent à vérifier dans les environnements concernés.

## DE-02 — Simulation locale

La simulation lit un artefact synthétique et vérifie son périmètre exact, sa taille et son empreinte SHA-256. Les contrats et les doubles en mémoire couvrent le stockage, les jobs et le journal. Les lectures transitoires ont une échéance et un plafond de tentatives. Voir l’[exemple exécutable](../fabric/README.md#simulation-locale-onelake-de-02).

La suite complète a réussi avec 500 tests sous Python 3.14.10, dont 14 tests ciblés sur la simulation. Le lot local a été fusionné dans `codex/plan-action` au commit `021a17f`. La simulation travaille sur des données en mémoire. Le journal en mémoire est limité à la session. [PR nº 3](https://github.com/fofrbro/data-engineering-agent/pull/3)

Exercice DP-700 à faire dans ChatGPT. Simuler une lecture qui reçoit une demande d’attente de trois secondes avec deux secondes restantes. Expliquer pourquoi le second appel est évité, quelle preuve consigner et comment distinguer ce cas d’un refus de permissions.

### Contrôle en lecture dans Fabric et OneLake

Avec la même identité de test, le fichier synthétique autorisé est lisible dans Fabric et le dossier témoin est masqué. En lecture directe via l’API OneLake, Azure CLI a renvoyé un code de sortie `0` pour le fichier autorisé et HTTP `403 Forbidden` avec un code de sortie `1` pour le témoin. Les requêtes demandaient les 32 premiers octets. L’essai couvre les permissions de lecture. Les limites de durée et d’octets côté transport restent à mesurer lors de la validation de l’adaptateur distant. [Journal DE-02](journal.md#2026-12-11--de-02-lecture-directe-via-lapi-onelake) · [API OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/onelake-access-api)

### Premier cas d’évaluation RAG et exercice DP-700

Le cas RAG-01 propose un scénario avec preuve de refus API et une variante avec seules observations dans Fabric. Les critères vérifient les sources, l’explication des permissions et la distinction entre preuve et attente. [Cas RAG-01](evaluations/RAG-01-permissions-onelake.md)

### DE-03 — Cadrage du transfert

Le cadrage définit la publication conditionnelle du manifeste et la reprise. L’expérience locale a confirmé qu’une interruption avant publication laisse le manifeste absent, que deux publications concurrentes de contenus différents produisent un seul manifeste et que la reprise de son contenu retourne un succès sans réécriture. Le moteur de transfert local prépare le manifeste déterministe à partir du Parquet, vérifie les objets et publie le manifeste en dernier. Les 518 tests existants et nouveaux passent sous Python 3.14.10, dont 18 tests DE-03 avec connexions bloquées. Ils couvrent notamment une publication incertaine, le conflit concurrent et la reprise sans écrasement.

Le pilote réel a réussi sur un seul fichier JSON synthétique. OneLake a accepté une seule des deux créations conditionnelles concurrentes et la relecture a confirmé exactement le contenu gagnant. [Résultat du pilote](journal.md#2026-12-11--de-03-pilote-réel-de-création-conditionnelle)

L’adaptateur de transfert OneLake a été validé hors réseau avec un export Parquet synthétique. Il vérifie l’intégrité après transfert, publie le manifeste en dernier et borne le temps, les requêtes et les octets. Un rejet de la précondition entraîne un arrêt distinct d’une perte de réponse. [Guide de l’adaptateur](../fabric/README.md#adaptateur-de-transfert-onelake-de-03) Le pilote Parquet est validé sur OneLake dans le Lakehouse de test. L’état SQLite a conservé le lot entre les deux lancements. Le premier a publié le Parquet et son manifeste, puis le second a retrouvé la même empreinte avec zéro écriture. La reprise après interruption reste démontrée en simulation. [Résultat du pilote Parquet](journal.md#2026-12-11--de-03-pilote-parquet-validé-dans-onelake) [Procédure du pilote Parquet](specifications/DE-03-pilote-parquet.md) Le cas RAG-01 reste prêt à exécuter sur le RAG professionnel. [Procédure du pilote](specifications/DE-03-pilote-ecriture-onelake.md) [Cadrage DE-03](specifications/DE-03-transfert-onelake.md)


### DE-04 — Pilote notebook validé sur Fabric

Le journal SQLite conserve la tentative et le lien vers le job après arrêt ou redémarrage. Le contrat Fabric fournit l’identifiant d’instance dans la réponse `202`, ce qui permet de reprendre les lectures. En cas de perte complète de cette réponse, la liste des jobs ne suffit pas à prouver la corrélation. L’adaptateur Fabric est vérifié hors réseau. Il borne le transport, valide le reçu et conserve l’heure minimale de suivi dans SQLite. [Simulation DE-04](specifications/DE-04-notebooks-fabric.md)

Après un premier essai `411`, le transport corrigé a obtenu HTTP `202` avec un seul POST sur le notebook synthétique. Le délai de suivi annoncé était de 60 secondes. Après réouverture du journal, une seule lecture a renvoyé `SUCCEEDED` avec la même empreinte et zéro nouveau POST. Les deux journaux restent privés. La perte complète du reçu reste vérifiée en simulation. [Preuve DE-04](journal.md#2026-12-12--de-04-pilote-notebook-validé-sur-fabric) · [Procédure du pilote](specifications/DE-04-pilote-notebook.md)

### DE-05 — Pilote professionnel validé

Sur Linux Mint, les essais Entra ont validé l’isolation des plans, l’attribution de l’approbation et les seuils réduits du pilote. L’exécution de l’exemple a été refusée avant approbation et a réussi après confirmation humaine avec le compte propriétaire. La répétition a rendu le même résultat. [Preuve du contrôle des limites](specifications/DE-05-pilote-entra.md#résultat-du-contrôle-des-limites) · [Résultat de l’exécution](specifications/DE-05-pilote-entra.md#résultat-de-lexécution-approuvée)

### DE-06 — Pilote SQL incrémental local

Le pilote SQLite charge cinq ventes synthétiques en trois lots et obtient un total de 13 000 centimes sur les ventes payées. Les processus successifs reprennent à la dernière séquence validée, y compris pour une vente dont la date métier est ancienne. Une relance à jour charge zéro ligne. Les tests vérifient le retour au curseur précédent en cas d’écart ou d’arrêt avant commit. [Procédure et exercice DP-700](specifications/DE-06-pilote-sql.md)

L’API simulée applique le même contrat. Après un `503`, la relance redemande la page avec le curseur `3` et la borne `6`. Une vente arrivée entre les deux tentatives est chargée dans la fenêtre suivante. Les validations de format et d’agrégat bloquent l’avancement si la réponse diverge. [Procédure API et exercice DP-700](specifications/DE-06-pilote-sql.md#extension-api-simulée)

L’essai de volume a chargé 100 003 lignes en 101 lots sur chacun des parcours SQL et API. Chaque cible a retrouvé 4 008 300 306 centimes de ventes payées. Les identifiants directs fictifs et la note libre restent confinés à la source. La projection conserve la date et le montant, dont le risque de recoupement devra être examiné sur un jeu réel. Les résultats concernent le pilote local. [Procédure et exercice DP-700](specifications/DE-06-pilote-sql.md#essai-de-volume-et-minimisation)

Toute validation de DE-06 sur une source distante dépendra d’un périmètre approuvé. [Plan d’action](plan-action-codex.md#suite-ordonnée-après-validation-de-de-01)

### RAG-01 — Questions OneLake sur le Worker local, réponses instables

Claude a terminé le calibrage du RAG DP-700 avec 40 candidats et un seuil de −1,0. Le filtre conserve 34 passages pertinents sur 34 et laisse passer 9 des 10 questions hors corpus proches du domaine. Les réponses générées avec Claude valident la variante OneLake. La question principale reste partielle car elle omet le rôle du code de sortie `0` comme contrôle positif. [Résultats du calibrage](evaluations/RAG-01-permissions-onelake.md#questions-hors-corpus-proches-du-domaine) · [Verdicts OneLake](evaluations/RAG-01-permissions-onelake.md#passage-à-40-candidats)

Avec `gpt-5.4-mini` et `reasoning_effort` à `low`, le Worker local a retrouvé trois passages Microsoft Learn pour chaque question OneLake. La principale reste incomplète sur les permissions et le contrôle positif. La variante décrit le masquage et relie `ReadAll` à `DefaultReader` dans un second essai, mais omet toujours les deux lectures directes avec la même identité. Les deux verdicts restent non validés. [Question principale](evaluations/RAG-01-permissions-onelake.md#question-principale-avec-le-corpus-microsoft-en-local) · [Variante de contrôle](evaluations/RAG-01-permissions-onelake.md#variante-de-contrôle-avec-le-corpus-microsoft-en-local)

Après le contrôle préliminaire, le Worker local a généré dix abstentions correctes sur les dix questions de calibration hors corpus. Aucune question du lot n’a été filtrée avant génération. Le bundle chargé configurait `gpt-5.4-mini`. [Résultat du lot complet](evaluations/RAG-01-permissions-onelake.md#rejeu-des-dix-questions-hors-corpus-en-local)

Avec un plafond local de 600 caractères, les deux questions de référence ont été rejouées en entier. Le comparatif de consigne s’est terminé avec `stop` et `gpt-5.4-mini-2026-03-17` pour chacune. Les trois extraits ciblés ont amélioré l’explication des permissions. La consigne sur le contrôle positif et le témoin a amélioré la description du test, mais la variante propose toujours une lecture du dossier voisin. La principale omet la limite du code de sortie `0` et l’élargissement possible par `DefaultReader`. Les deux verdicts restent non validés. [Rejeu avec extraits ciblés](evaluations/RAG-01-permissions-onelake.md#rejeu-avec-trois-extraits-ciblés) · [Consigne sur les contrôles](evaluations/RAG-01-permissions-onelake.md#rejeu-avec-une-consigne-sur-les-contrôles-de-lecture)

Avec une réponse structurée en trois parties (Permissions, Lectures, Sources), et les mêmes questions, passages et consigne de contrôle, la question principale satisfait un critère sur trois et la variante deux. L’élargissement par `DefaultReader` et la source de la lecture directe apparaissent désormais. La principale ne dit toujours pas que le code de sortie `0` ne fournit aucun statut HTTP. La variante ne donne pas les résultats attendus des deux lectures et dépasse la limite de 150 mots de la consigne de base. Les dix questions hors corpus n’ont pas été rejouées. Suite proposée : préciser ces deux points dans la partie Lectures, arbitrer entre la structure et la limite de 150 mots, puis rejouer les deux questions avant le lot d’abstention. [Réponse structurée](evaluations/RAG-01-permissions-onelake.md#rejeu-avec-une-réponse-structurée-en-trois-parties)

Avec des précisions sur les contrôles de lecture et une limite locale de 250 mots, les deux questions OneLake sont validées en local, chacune sur un seul essai. La variante atteint 320 mots. Avec la même consigne, les dix questions hors corpus donnent dix abstentions sur dix. Deux d’entre elles reprennent la structure en trois parties hors de propos. Le Worker du site garde la consigne d’origine et la limite de 150 mots. Suite proposée : limiter la structure aux questions de vérification d’accès, rejouer une fois les deux questions et le lot d’abstention pour confirmer, puis décider avec le mainteneur du report sur le Worker du site. [Questions validées](evaluations/RAG-01-permissions-onelake.md#rejeu-avec-des-précisions-sur-les-lectures-et-une-limite-de-250-mots) · [Abstention](evaluations/RAG-01-permissions-onelake.md#abstention-avec-la-nouvelle-consigne)

Avec la structure réservée aux questions d’accès, les dix questions hors corpus donnent dix abstentions sans structure hors de propos. La question principale reste validée, mais la variante ne source plus la lecture directe dans cet essai. La validation dépend donc de l’essai. Suite proposée : jouer trois fois chaque question OneLake avec la même consigne, retenir le nombre d’essais valides et la longueur des réponses, puis décider avec le mainteneur du report sur le Worker du site. [Structure réservée](evaluations/RAG-01-permissions-onelake.md#structure-réservée-aux-questions-daccès)

Sur trois essais supplémentaires avec la même consigne, la principale satisfait les trois critères une fois et la variante une fois. Avec l’essai précédent, cela donne deux sur quatre et un sur quatre. La source de la lecture directe manque souvent dans la variante et la principale dépasse toujours 250 mots. Suite proposée : vérifier par code, après génération, la longueur et la citation de la page sur l’API OneLake quand une lecture directe est proposée, puis rejouer les trois essais. Le report sur le Worker du site reste à décider avec le mainteneur. [Stabilité](evaluations/RAG-01-permissions-onelake.md#stabilité-sur-trois-essais)

Un contrôle par code après génération, avec une correction unique, porte les réponses validées à trois sur six sur trois essais et garde dix abstentions sur dix. Il ne vérifie pas encore l’effet de `DefaultReader` ni la limite du code de sortie, et une correction peut retirer un élément juste. Suite proposée : ajouter ces deux règles, vérifier que la correction conserve les éléments déjà acceptés, puis rejouer les trois essais. [Contrôle après génération](evaluations/RAG-01-permissions-onelake.md#contrôle-par-code-après-génération)

Avec trois règles de plus (`DefaultReader`, code de sortie, fichier témoin), quatre réponses sur six satisfont les trois critères, mais cinq dépassent 250 mots et une attribue le scénario au titulaire du site. Les dix abstentions sont conservées. Décision attendue du mainteneur : relever la limite pour ces questions ou raccourcir la consigne. Suite proposée ensuite : retenir la réponse selon ses défauts de contenu avant sa longueur, et refuser l’attribution d’une question DP-700 au titulaire du site. [Contrôle étendu](evaluations/RAG-01-permissions-onelake.md#contrôle-étendu-à-defaultreader-au-code-de-sortie-et-au-témoin)

Le mainteneur a retenu une limite locale de 300 mots. La variante est alors validée aux trois essais ; la principale une fois sur trois, avec un code de sortie inventé après correction. L’abstention passe à neuf sur dix (N18). Suite proposée : refuser par code un code de sortie attribué au fichier témoin, exiger qu’une réponse hors corpus commence par l’abstention, puis rejouer la principale et le lot d’abstention. [Limite de 300 mots](evaluations/RAG-01-permissions-onelake.md#limite-de-300-mots)

Avec les règles sur le code de sortie du témoin et sur l’abstention en tête, les six réponses finales satisfont les trois critères et l’abstention revient à dix sur dix. Cinq réponses sur six dépassent encore 300 mots, et chaque question d’accès coûte deux appels. Décision attendue du mainteneur : ajouter une passe de raccourcissement ou accepter ces longueurs. [Code de sortie du témoin](evaluations/RAG-01-permissions-onelake.md#code-de-sortie-du-témoin-et-abstention-en-tête)

Le mainteneur a retenu un seuil de réécriture à 350 mots, la consigne restant à 300. Les six questions coûtent neuf appels au lieu de douze, mais deux variantes acceptées sans réécriture échouent à la relecture : quatre réponses sur six satisfont les trois critères. Suite proposée : refuser par code un dossier comme cible du contrôle négatif, une citation rattachée au statut HTTP et une mention de `DefaultReader` sans effet sur le périmètre, puis rejouer. [Seuil de 350 mots](evaluations/RAG-01-permissions-onelake.md#seuil-de-réécriture-à-350-mots)

Trois règles sur le dossier, le statut HTTP et l’effet de `DefaultReader` sont ajoutées. La principale satisfait les trois critères aux neuf derniers essais ; la variante une fois sur trois au dernier rejeu, avec de nouveaux défauts. Suite proposée : préciser la consigne pour le cas sans lecture effectuée (proposer les deux lectures, fonder le résultat attendu sur le rôle OneLake du dossier) plutôt qu’ajouter des règles. [Trois règles](evaluations/RAG-01-permissions-onelake.md#dossier-statut-http-et-effet-de-defaultreader)

Avec la consigne précisée pour le cas sans lecture, cinq réponses sur six satisfont les trois critères. L’abstention est de neuf sur dix : N18 recommande la mise en miroir sans réserve. Suite proposée : demander dans la consigne générale de signaler d’abord que les extraits traitent d’une autre fonctionnalité, puis rejouer plusieurs fois le lot d’abstention avec des questions couvertes par le corpus. [Consigne sans lecture](evaluations/RAG-01-permissions-onelake.md#consigne-précisée-pour-le-cas-sans-lecture)

Avec la consigne sur les extraits traitant d’une autre fonctionnalité, les 30 réponses hors corpus s’abstiennent, dont N18 ; 23 réponses couvertes sur 24 sont directes et RAG-01 obtient quatre réponses sur six. Suite proposée : retirer du contrôle la règle d’abstention en tête, qui a dégradé M09, et exiger la source de la méthode de lecture dans tous les cas. À examiner séparément : la recherche ne retrouve pas le passage attendu pour P02 et P08. [Autre fonctionnalité](evaluations/RAG-01-permissions-onelake.md#extraits-sur-une-autre-fonctionnalité)

Avec le contrôle ajusté, le lot d’abstention est sans faute sur trois passages, mais RAG-01 obtient trois réponses sur six. Suite proposée : refuser les caractères d’un autre alphabet, retirer du message de correction la précision recopiée dans les réponses et permettre une seconde réécriture s’il reste un défaut de contenu. La recherche pour P02 et P08 reste à examiner séparément. [Contrôle ajusté](evaluations/RAG-01-permissions-onelake.md#contrôle-ajusté--abstention-et-source-de-la-méthode)

### DE-07 — Calcul KQL et acheminement Eventstream validés dans Fabric

Le rejeu Python confirme 5 000 centimes pour la première fenêtre et 4 999 pour la seconde. Le mainteneur a obtenu le verdict KQL `VALIDÉ` dans Fabric aux quatre instants de référence, avec huit lignes observées, huit attendues, zéro différence et trois lignes répondant au seuil pour la même fenêtre. [Procédure Fabric](specifications/DE-07-observabilite-rti.md#vérifier-le-résultat-dans-fabric)

La première tentative d’amorçage est restée en `SUBMISSION_UNKNOWN`. Après installation de `websocket-client`, le diagnostic a confirmé l’ouverture du lien WebSocket. Un échantillon distinct est ensuite apparu dans l’inspecteur JSON de la destination. [Diagnostic et amorçage Eventstream](specifications/DE-07-pilote-eventstream.md#diagnostiquer-une-tentative-incertaine)

Après alignement des types KQL, le lot Eventstream a obtenu `VALIDÉ` dans Fabric avec huit lignes observées, huit attendues et zéro écart. Les valeurs normalisées et leurs occurrences concordent dans la table de test. [Résultat d’acheminement](specifications/DE-07-pilote-eventstream.md#résultat-dans-fabric)

Le contrôle `alert-query` exécuté par le mainteneur confirme les deux fenêtres dans Eventhouse à 10:12 UTC. La fenêtre ouverte à 10:00 atteint le seuil à 5 000 centimes (`alert = true`). Celle de 10:05 reste à 4 999 (`alert = false`). [Relais Activator](specifications/DE-07-pilote-activator.md)

L’essai Activator est validé dans Fabric. La règle `DE07_Seuil_Test`, évaluée toutes les cinq minutes, a déclenché deux fois pour la fenêtre de 10:00 UTC à 5 000 centimes, à 20:29:46 et 20:34:41 UTC. Deux e-mails de test ont été reçus. Aucun déclenchement n’a suivi l’échéance de la requête. La règle est arrêtée. Une même fenêtre redéclenche à chaque évaluation tant que la requête la renvoie. Une alerte de production devra donc dédoublonner par fenêtre. [Résultat Activator](specifications/DE-07-pilote-activator.md#résultat-dans-fabric)
