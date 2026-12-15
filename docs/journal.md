# Journal technique

## 2026-12-10 — Initialisation proposée
Ajout des instructions d'équipe, des sept profils spécialisés et de la configuration de parallélisme, ainsi que de la feuille de route et des notes de reprise. Aucun changement de code applicatif, de CI existante ou d'infrastructure. La découverte des agents et les tests en environnement Codex restent à vérifier.

## 2026-12-10 — Vérification de l’équipe Codex
Contrôle strict de la configuration sur Codex CLI `0.172.0-alpha.2` et découverte des sept profils. Deux sous-agents Cloud mobilisés pour la revue et les tests. Suite locale réussie avec 486 tests sur Python 3.14.10. Voir le [rapport d’initialisation](rapport-initialisation.md) pour les détails de la sonde et les limites.

## 2026-12-10 — DE-01

Spécification des interfaces OneLake et Fabric, des permissions, de la simulation, des contrôles de publication et de la reprise après interruption. Quatre sous-agents Cloud génériques ont contribué à l’analyse. Les 486 tests existants ont réussi localement avec Python 3.14.10. Les vérifications Fabric et Power BI de cette session restent locales. Voir la [spécification](specifications/DE-01-integration-fabric.md) et les [changements de la branche de revue](https://github.com/fofrbro/data-engineering-agent/compare/codex/plan-action...codex/de-01-specification-fabric).

## 2026-12-10 — DE-02, simulation locale

Après la fusion de DE-01 dans `codex/plan-action` au commit `9c503af`, ajout des contrats et doubles en mémoire pour les artefacts, jobs et événements. Les contrôles portent sur le périmètre, la taille et l’intégrité des fichiers ainsi que sur les réessais bornés. Trois sous-agents Cloud génériques ont contribué à l’implémentation, aux tests et à la revue indépendante. La suite a réussi avec 500 tests sur Python 3.14.10, dont 14 tests de simulation avec connexions bloquées. L’essai réel en lecture et les limites côté transport restent à valider. [Changements DE-02](https://github.com/fofrbro/data-engineering-agent/compare/codex/plan-action...codex/de-02-simulation-fabric)

## 2026-12-11 — DE-02, contrôle manuel dans Fabric

Sur un Lakehouse de test, une identité distincte disposait du droit `Read` sur l’élément et d’un rôle OneLake `DE02Reader` limité au dossier synthétique autorisé. Le mainteneur a vérifié les deux liens Fabric dans la même session de test. Le lien du fichier autorisé a affiché le contenu du CSV. Le lien du fichier témoin a ramené à la liste **Files**, qui affichait uniquement le dossier autorisé. Les captures établissent le comportement de l’interface Fabric. Le résultat via l’API OneLake est consigné dans l’entrée suivante. [PR nº 3](https://github.com/fofrbro/data-engineering-agent/pull/3)


## 2026-12-11 — DE-02, lecture directe via l’API OneLake

Depuis Azure CLI 2.94.1 sous Linux Mint, le mainteneur a demandé les 32 premiers octets de deux fichiers synthétiques du même Lakehouse avec la même identité de test. La lecture autorisée s’est terminée avec un code de sortie `0`. La lecture témoin a renvoyé HTTP `403 Forbidden` et un code de sortie `1`. Le résultat établit le cloisonnement en lecture sur les deux fichiers testés. Les limites de durée et d’octets côté transport restent à mesurer. Les notes de reprise contiennent le cas d’évaluation RAG associé. [Notes de reprise](reprise.md#premier-cas-dévaluation-rag-et-exercice-dp-700)

## 2026-12-11 — Cadrage DE-03 et cas RAG-01

Le cadrage décrit le transfert d’un petit export figé, la création conditionnelle du manifeste et la reprise après réponse perdue. L’expérience locale a vérifié l’absence de manifeste avant publication, le conflit entre deux contenus concurrents et la réconciliation sans réécriture. La sémantique de création conditionnelle du service OneLake reste à démontrer sur un périmètre autorisé. Le cas RAG-01 formalise les critères de restitution des observations DE-02 et une variante sans preuve API. [Cadrage DE-03](specifications/DE-03-transfert-onelake.md) · [Cas RAG-01](evaluations/RAG-01-permissions-onelake.md)

## 2026-12-11 — DE-03, transfert simulé

Le moteur vérifie l’export Parquet, construit un manifeste déterministe et crée les objets immuables sous le préfixe du run. Une reprise vérifie les objets et le manifeste avant toute nouvelle publication. Le journal de simulation indique une publication incertaine lorsque le manifeste a pu être créé et que sa relecture a dépassé l’échéance. Les 518 tests ont réussi sous Python 3.14.10, dont 18 tests DE-03 avec connexions bloquées. L’exemple du guide Fabric a également été exécuté. La taille encodée et l’échéance sont contrôlées dans le simulateur. La mesure des octets cumulés et le délai des appels distants restent à valider avec OneLake. [Exemple de transfert simulé](../fabric/README.md#transfert-simulé-onelake-de-03)

## 2026-12-11 — Préparation du pilote d’écriture DE-03

La procédure circonscrit l’essai à un fichier JSON synthétique et à une identité d’écriture dédiée. Elle décrit deux créations simultanées sous précondition, la relecture du contenu gagnant et les critères d’arrêt. Les écritures dans OneLake restent à autoriser. [Procédure du pilote](specifications/DE-03-pilote-ecriture-onelake.md)

## 2026-12-11 — Autorisation et outil du pilote DE-03

Le mainteneur a autorisé la création du dossier synthétique, le droit d’écriture limité et l’essai sur un seul fichier. L’outil contrôle le compte et le tenant, borne les requêtes et compare à la relecture le corps de la création gagnante. Les réponses et le transport ont été testés hors réseau. La configuration du dossier et du rôle dans le Lakehouse de test reste à confirmer avant l’essai réel. [Procédure et outil](specifications/DE-03-pilote-ecriture-onelake.md#outil-de-vérification)

## 2026-12-11 — DE-03, pilote réel de création conditionnelle

Le mainteneur a exécuté le pilote sous Linux Mint, dans le dossier synthétique sélectionné et avec le compte de test `DE03Writer`. Le résultat transmis indique un contrôle initial HTTP `404 BlobNotFound`, une création B acceptée (`201`), une création A refusée (`409 BlobAlreadyExists`) et une relecture HTTP `200` avec comparaison exacte au corps B. Durée totale affichée de 5,4 s. L’essai a démontré la création conditionnelle sur ce fichier JSON. Le transfert d’un export Parquet complet et la reprise avec le service distant restent à vérifier. [Procédure et critères du pilote](specifications/DE-03-pilote-ecriture-onelake.md)

## 2026-12-11 — DE-03, adaptateur OneLake vérifié hors réseau

L’adaptateur lie un transfert à un workspace, un Lakehouse, un dataset et un run. Il publie le manifeste après relecture du Parquet et traite les pertes de réponse sans écrasement. Une précondition rejetée bloque les reprises du run dans l’adaptateur et dans les sessions qui réutilisent son journal. Les 571 tests locaux ont réussi, dont 30 tests de l’adaptateur et du transport simulé. Les limites des corps, du nombre de requêtes et des délais ont été vérifiées hors réseau. Le pilote réel du transfert Parquet devra confirmer le périmètre d’écriture, la préparation des dossiers et la conservation du journal entre sessions. [Guide de l’adaptateur](../fabric/README.md#adaptateur-de-transfert-onelake-de-03)

## 2026-12-11 — Préparation du pilote Parquet DE-03

Le lanceur prépare trois lignes synthétiques et un journal SQLite privé. Après fermeture et réouverture de l’état, le transport simulé confirme une publication avec deux écritures, puis une relecture du même manifeste avec zéro écriture. Les tests vérifient le verrou, le refus après interruption, les métadonnées Parquet inattendues et le refus de recréer un manifeste manquant lors de la relance. Les 581 tests locaux ont réussi, dont 10 tests du pilote Parquet hors réseau. L’essai réel du lot reste à autoriser. [Procédure et périmètre](specifications/DE-03-pilote-parquet.md)

## 2026-12-11 — DE-03, pilote Parquet validé dans OneLake

Le mainteneur a transféré un Parquet synthétique de trois lignes, total 60, dans le Lakehouse de test avec le rôle `DE03Writer`. Le pilote a relu l’objet avant de publier le manifeste, puis une deuxième invocation a rouvert le même état SQLite et relu le lot.

| Lancement | Résultat | Requêtes | Écritures | Octets de corps imputés |
| --- | --- | ---: | ---: | ---: |
| Publication | `PUBLISHED` | 7 | 2 | 3 531 |
| Relance | `RECONCILED` | 2 | 0 | 1 443 |

Les deux sorties indiquent exactement la même empreinte SHA-256 du manifeste, dont le préfixe est `b6177130`. L’essai valide une relance après publication confirmée sur ce lot. Les scénarios de coupure et de réponse perdue ont été vérifiés avec le transport simulé. [Procédure et critères](specifications/DE-03-pilote-parquet.md)

## 2026-12-11 — DE-04, simulation des notebooks

Le simulateur enregistre une tentative avant soumission et reprend le suivi d’un job exact après perte de réponse. Une recherche vide ou ambiguë ne déclenche aucune seconde soumission. Le suivi borne ses observations et distingue réussite, échec et annulation. La relecture indépendante a vérifié la corrélation et l’absence de réseau ou de jeton. Les 598 tests locaux ont réussi, dont 17 tests de simulation DE-04. Le journal reste en mémoire. La persistance entre processus et la corrélation du job sur le service Fabric restent à implémenter et vérifier. [Simulation DE-04](specifications/DE-04-notebooks-fabric.md)

## 2026-12-12 — DE-04, journal durable et contrat de corrélation Fabric

Le journal SQLite privé fixe la cible et conserve la tentative avant l’appel de soumission. Un arrêt brutal simulé du processus laisse une tentative durable. La reprise recherche le job et garde l’état incertain lorsque la recherche est vide. Lorsqu’un job est déjà lié, la reprise suit le même identifiant. Les 609 tests locaux ont réussi, dont 11 tests du journal durable. Les tests précédents du pilote Parquet réussissent avec le même verrou SQLite mutualisé.

Les spécifications Microsoft confirment que la réponse `202` fournit la référence précise du job. Les réponses documentées de lecture et de liste ne renvoient pas l’identifiant du run du client en cas de perte complète de cette référence. La suite consiste à adapter le suivi Fabric aux références validées et à conserver un état incertain lorsque la preuve manque. [Journal et contrat DE-04](specifications/DE-04-notebooks-fabric.md)

## 2026-12-12 — DE-04, adaptateur Fabric vérifié hors réseau

L’adaptateur contrôle la route et les identifiants de `Location`, rattache le job exact au run et persiste l’heure minimale de lecture. Le suivi refuse une réponse hors périmètre et traite `Deduped` comme un état distinct. Une réponse de lancement perdue conserve `SUBMISSION_UNKNOWN` sans second POST. Les 637 tests locaux ont réussi, dont 28 nouveaux cas sur le transport, le reçu, la migration SQLite et l’attente minimale. Le pilote réel devra confirmer la route et le périmètre sur un notebook synthétique autorisé. [Adaptateur et critères](specifications/DE-04-notebooks-fabric.md#adaptateur-fabric-vérifié-hors-réseau)

## 2026-12-12 — DE-04, préparation du pilote notebook

Le lanceur prépare le journal sans authentification. La soumission vérifiée par simulation envoie un seul POST, puis persiste le lien du job. Le suivi rouvre le journal, exige une référence de job unique et borne les lectures. Les 648 tests locaux ont réussi sous Python 3.14.10, dont 11 cas du lanceur hors réseau. La commande de préparation a été exécutée avec des identifiants synthétiques. Le notebook, son partage et le test réel restent à autoriser. [Périmètre et procédure](specifications/DE-04-pilote-notebook.md)

## 2026-12-12 — DE-04, essai réel autorisé

Le mainteneur a validé la création de `DE04_Pilote` dans l’espace Fabric de test, un partage en lecture et exécution avec le compte de test, une seule soumission et un suivi d’au plus trois lectures. Les sondes sans authentification ont reçu un refus du proxy de l’environnement Codex Cloud pendant l’ouverture de la connexion à l’interface et à l’API Fabric. Le refus intervient avant tout échange avec Fabric. Aucun notebook n’a été créé ou soumis depuis Codex Cloud. L’essai reste à effectuer depuis le poste Linux Mint utilisé pour les pilotes précédents. [Procédure et preuves attendues](specifications/DE-04-pilote-notebook.md)

## 2026-12-12 — DE-04, HTTP 411 pendant la soumission réelle

Le mainteneur a vérifié le mode **Exécuter uniquement** dans Fabric pour le compte partagé et obtenu un jeton Fabric via Azure CLI sur Linux Mint. La sortie du pilote indique `SUBMISSION_UNKNOWN`, `POST 1`, `GET 0` et HTTP `411`. Le journal reste la trace de cette tentative, sans référence de job à suivre.

Le contrat Microsoft prévoit un corps facultatif. L’ancien transport ne donnait aucune longueur pour le POST vide. curl a reproduit le `411` contre un serveur HTTP local exigeant une longueur, puis a obtenu un `202` simulé avec `Content-Length: 0`. Le correctif ajoute cet en-tête au seul POST Fabric. Les 650 tests passent sous Python 3.14.10, dont la vérification qu’un `411` bloque toute relance avec le même journal. La validation du correctif sur Fabric reste à autoriser. [Contrat Fabric](https://github.com/microsoft/fabric-rest-api-specs/blob/f9be01fed991e2cb7d96f003dbd0ca09efaf870a/platform/swagger.json) · [RFC 9110, HTTP 411](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.12)

## 2026-12-12 — DE-04, pilote notebook validé sur Fabric

Le mainteneur a autorisé un essai distinct du transport corrigé sur le même notebook de test. L’onglet **Spark** des exécutions récentes était vide avant cet essai. Depuis Linux Mint et avec le compte de test, le mainteneur a soumis le notebook et rouvert le journal du second essai pour le suivi.

| Étape | Résultat rapporté | POST | GET |
| --- | --- | ---: | ---: |
| Soumission | HTTP `202`, `PENDING`, délai demandé de 60 s | 1 | 0 |
| Suivi | `SUCCEEDED`, même empreinte du job | 0 | 1 |

L’essai valide la soumission par l’API du planificateur et la reprise en lecture du job journalisé jusqu’au succès. Le premier journal conserve séparément la trace du `411`. La reprise après perte complète du reçu reste couverte en simulation. Le prochain lot du plan est DE-05, la sécurité du mode professionnel. [Procédure et résultat](specifications/DE-04-pilote-notebook.md#résultats-sur-fabric) · [Plan d’action](plan-action-codex.md#suite-ordonnée-après-validation-de-de-01)

## 2026-12-12 — DE-05, règles d’accès et lecture de l’audit

Le cadrage recense les routes et les stockages actuels, puis définit les droits et les critères de vérification du mode professionnel. La route de questionnement transmet désormais le chemin d’audit du service sélectionné. Deux visiteurs locaux ont retrouvé chacun leur propre lot dans la démo. Le test de régression a vérifié la lecture de deux journaux synthétiques contenant le même identifiant de run. Les 651 tests locaux ont réussi sous Python 3.14.10. La prochaine étape est l’authentification à l’entrée de l’API et son raccordement à l’espace de travail. [Spécification et exercice DP-700](specifications/DE-05-securite-mode-professionnel.md)

## 2026-12-12 — DE-05, pilote Entra et plans isolés

Le pilote professionnel vérifie les jetons d’accès Entra et choisit un espace pour chaque compte admis du tenant configuré. Le test HTTP avec deux identités synthétiques a confirmé que chacune peut créer et lire son plan. La lecture du plan de l’autre compte et la création à partir de son lot reçoivent un `404`. Le point d’entrée `api:app` a été vérifié avec la configuration du pilote et des identifiants fictifs. L’essai réel avec Entra reste à autoriser. [Configuration et périmètre](specifications/DE-05-securite-mode-professionnel.md#pilote-dauthentification-entra-id)

## 2026-12-12 — DE-05, préparation de l’essai sur deux comptes

Le lanceur prépare deux plans depuis les exemples, vérifie les listes et compare les accès des deux comptes. Le parcours HTTP a réussi avec des jetons signés localement. Les 675 tests ont réussi. Une sonde de la métadonnée publique OpenID Connect a reçu un refus du proxy Cloud avant la connexion à Microsoft. La procédure décrit le test sur Linux Mint avec deux inscriptions d’application et le scope délégué de l’API. Le consentement et les connexions réelles restent à réaliser dans le tenant retenu. [Procédure d’essai Entra](specifications/DE-05-pilote-entra.md)

## 2026-12-12 — DE-05, validation sur deux comptes Entra

Le mainteneur a accordé le consentement administrateur à l’autorisation déléguée du pilote dans le tenant des essais Fabric. Il a lancé le contrôle sur l’API locale de Linux Mint et transmis le résultat `VALIDÉ`. Les deux comptes retrouvent chacun leur seul lot. Pour chacun, la consultation de son plan renvoie HTTP `200`, et celle du plan de l’autre compte HTTP `404`. Les contrôles portent sur les exemples du dépôt. La prochaine étape est l’approbation attribuée à une identité vérifiée. [Résultat de l’essai](specifications/DE-05-pilote-entra.md#résultat-de-lessai-sur-deux-comptes-entra)

## 2026-12-12 — DE-05, attribution de l’approbation d’un contrat

Le propriétaire peut confier une proposition à un autre compte Entra habilité. Le test HTTP local vérifie l’accès au seul contrat attribué, le refus d’une révision périmée, le rejet d’un champ d’identité fourni par le client et la réutilisation du reçu après une répétition. Le journal SQLite contient une seule décision et le contrat revu. L’identité de l’approbateur provient du jeton vérifié. L’essai réel de cette nouvelle étape reste à effectuer. [Spécification de la revue](specifications/DE-05-securite-mode-professionnel.md#approbation-dun-contrat-par-une-identité-entra)

## 2026-12-12 — DE-05, préparation de l’essai interactif d’approbation

Le lanceur de validation Entra permet de confier le contrat du compte A au compte B. Il présente la proposition du compte B, attend la confirmation humaine, puis vérifie l’approbateur, la révision et la relecture du même reçu par A. Les tests sur l’API locale couvrent la confirmation et l’interruption avec deux jetons signés localement. Le contrôle réel reprend le tenant et les comptes de l’essai d’isolation. [Procédure d’approbation](specifications/DE-05-pilote-entra.md#vérifier-lapprobation-sur-linux-mint)

## 2026-12-12 — DE-05, approbation validée sur deux comptes Entra

Sur Linux Mint, le mainteneur a confirmé la révision du contrat synthétique présenté au compte B. La soumission de l’approbation a renvoyé HTTP `200`. Le lanceur a confirmé l’identité Entra de l’approbateur et la révision, puis a vérifié que le compte A retrouvait le même reçu lors de la consultation de son plan avec HTTP `200`. Le contrôle s’est terminé avec `VALIDÉ`. La prochaine étape de DE-05 porte sur les limites de requêtes et de mémoire. [Résultat de l’approbation](specifications/DE-05-pilote-entra.md#résultat-de-lapprobation-avec-entra)

## 2026-12-12 — DE-05, limites de requêtes et d’état du pilote

Le pilote borne la taille du corps et sa durée de réception avant l’analyse du JSON. Il plafonne les requêtes simultanées, le débit par compte et le débit global des comptes authentifiés. Les plafonds de lots et de plans bornent le nombre d’entrées conservées par compte. Les tests locaux vérifient les corps fragmentés, la remise à disposition d’un créneau après déconnexion, l’atomicité du quota et le refus d’un ZIP de plusieurs groupes sans publication de plans ou de fichiers préparés. Le contrôle avec deux comptes réels reste à effectuer. [Configuration et exercice DP-700](specifications/DE-05-securite-mode-professionnel.md#limites-du-pilote-professionnel)

## 2026-12-13 — DE-05, préparation du contrôle des limites avec Entra

Le lanceur vérifie le plafond de taille du corps, les refus de rétention et les quotas de débit par compte et au total. Le contrôle a été exécuté sur l’API locale avec deux jetons signés localement. La procédure utilise deux comptes Entra sur Linux Mint et applique des seuils réduits à un processus isolé. [Procédure de contrôle](specifications/DE-05-pilote-entra.md#vérifier-les-limites-sur-linux-mint)

## 2026-12-13 — DE-05, limites validées sur deux comptes Entra

Sur Linux Mint, le mainteneur a lancé le contrôle avec deux comptes Entra et a obtenu `VALIDÉ`. Le pilote a renvoyé `413` pour 1 025 octets au plafond de 1 024. Le compte A a créé son premier lot et son premier plan avec HTTP `200`, puis les créations supplémentaires ont renvoyé `429`. Après le refus de débit de A, B a encore chargé et listé son lot avec HTTP `200`. La requête suivante de B a reçu `429` au plafond global. Les délais de réception et la concurrence restent couverts par les tests ASGI. L’étape suivante est d’exiger le reçu d’approbation de la révision courante avant toute exécution professionnelle. [Résultat du contrôle](specifications/DE-05-pilote-entra.md#résultat-du-contrôle-des-limites)

## 2026-12-13 — DE-05, exécution locale sous approbation

Le propriétaire peut exécuter un plan d’exemple après vérification de son reçu dans SQLite. Le moteur relit une copie du contrat approuvé et consigne dans l’audit les deux identités et la révision. Les tests de l’API locale vérifient les refus avant approbation, le contrôle d’une révision modifiée, la réutilisation d’un résultat terminé et le blocage d’une répétition après une sortie partielle. L’essai réel de cette étape reste à effectuer sur Linux Mint. [Règles d’exécution](specifications/DE-05-securite-mode-professionnel.md#exécution-locale-après-approbation)

## 2026-12-13 — DE-05, préparation du contrôle de l’exécution

Le lanceur vérifie le HTTP `409` avant approbation. Après confirmation humaine, il vérifie le HTTP `404` pour B, l’exécution réussie par A sur la révision approuvée et la lecture du même résultat lors d’une répétition. Les tests de l’API locale couvrent le parcours complet et l’arrêt à la confirmation avec deux jetons signés localement. Le contrôle avec les comptes Entra réels reste à effectuer. [Procédure d’exécution](specifications/DE-05-pilote-entra.md#vérifier-lexécution-après-approbation)

## 2026-12-13 — DE-05, exécution approuvée validée sur deux comptes Entra

Sur Linux Mint, le mainteneur a obtenu `VALIDÉ` sur l’API locale avec deux comptes Entra et un exemple synthétique. Le propriétaire a reçu `409` avant approbation. Après confirmation humaine, le lanceur a vérifié l’identité de l’approbateur, la révision et le reçu relu par le propriétaire. L’approbateur a reçu `404` sur la route d’exécution. Le propriétaire a reçu `200`, `SUCCESS` et `INGEST`. Une demande répétée a renvoyé le même résultat et le même identifiant d’exécution. Ce résultat clôt les contrôles du pilote DE-05. Le prochain lot du plan porte sur l’ingestion incrémentale de sources SQL et API. [Résultat du contrôle](specifications/DE-05-pilote-entra.md#résultat-de-lexécution-approuvée) · [Plan d’action](plan-action-codex.md#suite-ordonnée-après-validation-de-de-01)

## 2026-12-13 — DE-06, pilote SQL incrémental local

Le pilote a chargé cinq lignes issues d’une source SQLite synthétique en trois lots. Le curseur a progressé de `0` à `3`, à `6`, puis à `9`. La vente tardive a été chargée dans une nouvelle fenêtre. Le total des ventes payées atteint 13 000 centimes et une quatrième invocation n’a chargé aucune ligne. Les 700 tests locaux passent sous Python 3.14.10. Dix tests couvrent notamment le plafond de taille, la divergence du lot, l’arrêt du processus avant commit et la reprise avec le dernier reçu validé. La preuve SQLite est locale. La prochaine étape est une API simulée avec une reprise contrôlée après une erreur de pagination. [Procédure et limites](specifications/DE-06-pilote-sql.md)

## 2026-12-13 — DE-06, reprise après un `503` de l’API simulée

Le lanceur s’est arrêté avec un code de sortie `1` pendant la lecture de la deuxième page. À la réouverture, il a redemandé exactement la même plage (`after=3`, `through=6`, `limit=2`). La séquence `9` ajoutée entre les deux lectures a été chargée dans la fenêtre suivante. Le total final reste de 13 000 centimes pour cinq lignes, et une nouvelle relance a chargé zéro ligne. Les contrôles couvrent les pages invalides et les agrégats divergents. L’essai utilise le transport simulé et des données synthétiques. La suite porte sur les volumes et l’anonymisation. [Procédure et limites](specifications/DE-06-pilote-sql.md#extension-api-simulée)

## 2026-12-13 — DE-06, volume et minimisation vérifiés en local

Deux cibles indépendantes ont chacune chargé 100 003 lignes en 101 lots, avec un total vérifié de 4 008 300 306 centimes de ventes payées. La dernière relance n’a ajouté aucun lot. L’API simulée a traité 103 requêtes et son plus gros JSON faisait 40 154 octets. Les contrôles ont vérifié les quatre colonnes cibles, la projection ligne à ligne et l’absence dans les réponses des sentinelles présentes dans les références client, noms, courriels fictifs et notes. Ces données synthétiques valident la suppression des identifiants directs. Le risque de recoupement et les performances d’une source distante restent à évaluer. [Procédure et exercice](specifications/DE-06-pilote-sql.md#essai-de-volume-et-minimisation)

## 2026-12-13 — RAG-01 et cadrage DE-07

Le référentiel OneLake a été vérifié dans les sources officielles Microsoft. Le protocole RAG-01 précise les deux sessions, la vérification des citations et les éléments du verdict public. L’exécution reste en attente de l’accès au RAG professionnel. Le cadrage DE-07 fixe huit livraisons synthétiques, deux fenêtres, une règle de retard et un seuil d’alerte, avec résultats de référence. La prochaine étape technique est le rejeu local avant la validation KQL et Fabric. [RAG-01](evaluations/RAG-01-permissions-onelake.md) · [Spécification DE-07](specifications/DE-07-observabilite-rti.md)

## 2026-12-13 — DE-07, rejeu local validé

Le rejeu Python des huit livraisons synthétiques valide quatre instants. La première fenêtre passe au seuil de 5 000 centimes à 10:07:00 UTC. L’arrivée tardive de 10:07:01 augmente seulement le compteur de retard. La seconde fenêtre se clôt à 4 999 centimes. Les 727 tests locaux passent, dont 11 ciblés sur le rejeu, la contradiction reçue à la clôture, le retard seul et l’exclusion des livraisons futures. La requête KQL contient les mêmes huit livraisons et a passé l’analyse syntaxique et sémantique de Kusto.Language 12.4.1. L’exécution KQL et le comportement des notifications Activator restent à vérifier dans Fabric. [Procédure DE-07](specifications/DE-07-observabilite-rti.md#rejouer-le-scénario)

## 2026-12-13 — DE-07, contrôle KQL en une exécution

La requête KQL compare les huit résultats des quatre instants aux sorties Python, en contrôlant les compteurs, le booléen d’alerte et les occurrences des lignes. Les références KQL concordent avec le rejeu Python et l’analyseur Kusto.Language 12.4.1 ne signale aucun diagnostic. Le proxy Cloud refuse l’accès au portail Fabric et le mainteneur dispose d’un Lakehouse. Le verdict réel reste à recueillir depuis un Eventhouse de test. [Requête et résultat attendu](specifications/DE-07-observabilite-rti.md#vérifier-le-résultat-dans-fabric)

## 2026-12-13 — DE-07, validation KQL dans Fabric

La capture du mainteneur affiche `VALIDÉ`, `observed_rows = 8`, `expected_rows = 8`, `differences = 0` et `alert_rows = 3`. L’exécution de la requête synthétique confirme les résultats du rejeu Python aux quatre instants comparés. Les trois lignes répondant au seuil sont trois évaluations de la même fenêtre. L’acheminement via Eventstream et les notifications Activator feront l’objet d’essais séparés. [Requête de la PR nº 38](https://github.com/fofrbro/data-engineering-agent/blob/b9c1ee22a4cef10bfa774483aea58e89ad3a1694/fabric/kql/de07-replay.kql)

## 2026-12-13 — DE-07, amorçage de l’inspecteur Eventstream

Dans Fabric, l’inspecteur JSON de la destination attend un événement. Le lanceur préparé réserve une tentative durable par phase et sépare l’événement d’amorçage des huit livraisons de validation. Les contrôles hors réseau vérifient la séparation, le verrou local, le refus après une soumission incertaine et le filtrage de la requête par lot. La compatibilité du format de lot a été vérifiée avec le SDK Azure Event Hubs 5.15.1. L’envoi et la réception réels restent à vérifier. [Procédure du pilote](specifications/DE-07-pilote-eventstream.md)

## 2026-12-13 — DE-07, diagnostic de l’amorçage Eventstream

Le mainteneur a signalé qu’une relance est bloquée par l’état durable `SUBMISSION_UNKNOWN`. Cette tentative a utilisé le lanceur qui enregistrait l’incertitude avant la préparation du lot. Sa réception reste à vérifier dans Fabric. La version suivante distingue l’ouverture du lien Event Hubs et la soumission du lot. Elle réserve la tentative après la préparation et apporte un diagnostic qui ouvre le lien sans envoyer d’événement. Les essais locaux vérifient la séparation des phases et le maintien du verrou sur les tentatives antérieures. [Diagnostic](specifications/DE-07-pilote-eventstream.md#diagnostiquer-une-tentative-incertaine)

## 2026-12-13 — DE-07, dépendance du transport WebSocket

Le mainteneur a obtenu `PREPARATION_ERROR` avec `probe` en mode WebSocket, avant tout envoi. Un environnement Linux contenant le SDK Azure Event Hubs 5.15.1 seul reproduit ce résultat avec les connexions réseau bloquées. Le SDK requiert `websocket-client` pour ce transport. La procédure installe désormais les deux paquets et le lanceur distingue la dépendance manquante d’une erreur de connexion. Le diagnostic reste à relancer dans l’environnement du mainteneur. [Diagnostic](specifications/DE-07-pilote-eventstream.md#diagnostiquer-une-tentative-incertaine)

## 2026-12-13 — DE-07, ouverture du lien Eventstream confirmée

Depuis son poste, le mainteneur a obtenu `CONNECTION_READY · websocket · 0 événement envoyé` après installation de `websocket-client`. Le diagnostic valide l’ouverture du lien Event Hubs et laisse le premier essai en `SUBMISSION_UNKNOWN`. Le prochain contrôle porte sur l’aperçu JSON et le mappage. Si nécessaire, un seul nouvel événement d’amorçage porte un identifiant distinct du premier essai et du lot de validation. [Reprise de l’amorçage](specifications/DE-07-pilote-eventstream.md#reprendre-lamorçage-après-connection_ready)

## 2026-12-13 — DE-07, inspecteur Eventhouse vide

Le mainteneur signale que l’inspecteur reste vide. Le statut du nouvel amorçage et sa présence dans le flux publié restent à confirmer. La procédure identifie le contrôle à effectuer en amont de la destination, avec l’aperçu JSON du flux et la métrique d’entrée lorsqu’elle est disponible. [Diagnostic de l’aperçu](specifications/DE-07-pilote-eventstream.md#localiser-un-aperçu-vide)

## 2026-12-13 — DE-07, amorçage visible dans l’inspecteur Eventhouse

La capture du mainteneur montre un exemple JSON reconnu dans l’inspecteur de la destination. Un événement correspond aux paramètres de l’aperçu et porte `event_id = schema-preview`. La capture confirme que l’inspecteur peut lire l’échantillon produit par Eventstream. Le mappage complet, l’activation de la destination et la réception du lot de huit restent à vérifier. [Mappage et preuve du lot](specifications/DE-07-pilote-eventstream.md#amorcer-linspecteur-json)

## 2026-12-13 — DE-07, types du contrôle de réception KQL

Le mainteneur a signalé une erreur de résolution de `delivery_index` lors du contrôle de réception. L’analyseur Kusto reproduit l’erreur lorsque la table test expose les nombres en `int` et la référence en `long`. KQL suffixe alors les deux versions de chaque colonne. Le générateur aligne les types avant l’union et conserve la comparaison des occurrences. Le verdict du lot réel reste à recueillir en relançant la requête seule. [Preuve du lot](specifications/DE-07-pilote-eventstream.md#envoyer-et-vérifier-les-huit-livraisons)

## 2026-12-13 — DE-07, acheminement Eventstream vers Eventhouse validé

La capture du mainteneur affiche `VALIDÉ`, huit lignes observées, huit attendues et zéro écart. La requête corrigée vérifie les valeurs normalisées et les occurrences des huit livraisons synthétiques du lot dans la table KQL dédiée. Le prochain essai portera sur le déclenchement Activator au seuil, le cas sous le seuil et l’arrêt de la règle de test. [Procédure et résultat d’acheminement](specifications/DE-07-pilote-eventstream.md#résultat-dans-fabric)

## 2026-12-13 — DE-07, contrôle du seuil sur les livraisons ingérées

Le lanceur génère une requête qui sélectionne le lot validé dans Eventhouse et réutilise le calcul KQL du rejeu à 10:12 UTC. La commande travaille en lecture sur l’état local et ne transmet aucun événement. Le contrôle manuel dans Fabric doit retrouver les deux fenêtres à 5 000 et 4 999 centimes avec les indicateurs d’alerte respectifs avant l’essai Activator. [Procédure de contrôle](specifications/DE-07-pilote-eventstream.md#vérifier-le-seuil-sur-le-lot-reçu)

## 2026-12-13 — DE-07, seuil KQL confirmé sur le lot ingéré

La capture du mainteneur montre les deux fenêtres du lot dans Eventhouse. Celle de 10:00 UTC compte deux ventes payées, 5 000 centimes, une annulation, un doublon, un conflit, un retard et `alert = true`. Celle de 10:05 UTC compte une vente payée, 4 999 centimes, des compteurs de diagnostic nuls et `alert = false`. Le résultat confirme le calcul du seuil sur les données reçues. Le prochain essai vérifiera le déclenchement dans Activator et l’arrêt de la règle de test. [Tableau du résultat KQL](specifications/DE-07-pilote-eventstream.md#vérifier-le-seuil-sur-le-lot-reçu)

## 2026-12-13 — DE-07, relais pour l’essai Activator

La procédure prépare un résultat KQL limité à la fenêtre au seuil et à une échéance UTC réelle. Elle décrit la configuration côté Fabric, l’autorisation du destinataire si un e-mail est choisi, les informations à relever et l’arrêt de la règle. Le déclenchement Activator réel reste à vérifier dans la session de test du mainteneur. [Relais Activator](specifications/DE-07-pilote-activator.md)

## 2026-12-13 — DE-07, déclenchement et arrêt Activator observés

La requête d’alerte, bornée par une échéance réelle de 15 minutes, a renvoyé dans Fabric une seule ligne : fenêtre de 10:00 UTC, 5 000 centimes, `alert = true`. La règle `DE07_Seuil_Test`, évaluée toutes les cinq minutes avec une action e-mail vers la boîte de test du mainteneur, a déclenché à 20:29:46 puis à 20:34:41 UTC pour la même fenêtre. Aucun déclenchement n’a suivi l’échéance de 20:36:57 UTC. Deux e-mails ont été reçus. La règle a ensuite été arrêtée et son état arrêté a été vérifié. L’arrêt prévu après le premier déclenchement est intervenu après la deuxième évaluation. Ce second déclenchement montre que la règle ne dédoublonne pas une fenêtre déjà signalée. [Résultat Activator](specifications/DE-07-pilote-activator.md#résultat-dans-fabric)

## 2026-12-13 — RAG-01 exécuté sur le corpus DP-700, puis avec la documentation OneLake

Les deux variantes ont été soumises au RAG DP-700 avec ses réglages d’origine, chaque prompt augmenté étant généré dans une session distincte par un modèle Claude. Sur le corpus initial de 100 questions d’examen, les deux réponses s’abstiennent faute de passage sur les rôles OneLake : échec sur les trois critères, sans invention. Après indexation de trois pages Microsoft Learn (48 passages), la question principale obtient un verdict partiel : permissions satisfaites, résultat observé et citations incomplets, car la page API OneLake n’est pas retrouvée. La variante reste en échec : le bon passage arrive premier mais le reranker l’écarte à −0,03 pour un seuil de 0. [Résultats RAG-01](evaluations/RAG-01-permissions-onelake.md#résultats-du-13-décembre-2026)

## 2026-12-13 — RAG-01, calibration du seuil de reranking

Le seuil du reranker a été calibré sur 30 questions pertinentes reformulées et 10 questions hors corpus, sans les questions RAG-01. Les passages pertinents obtiennent au moins 0,67 et les questions hors corpus au plus −2,69. Le seuil passe de 0 à −1,0, au milieu de cet écart. Rejouée avec ce seuil, la variante de contrôle n’est plus écartée et obtient un verdict partiel. La question principale reste partielle. Il manque aux deux une citation sur l’accès direct. [Calibration et rejeu](evaluations/RAG-01-permissions-onelake.md#calibration-du-seuil-de-reranking)

## 2026-12-13 — RAG-01, enrichissement pour l’accès direct

Le passage API OneLake retrouvé pour la question principale traitait de l’authentification, et le reranker l’écartait même phrase par phrase. Deux pages Microsoft Learn sur le modèle de contrôle d’accès OneLake et la lecture de données sécurisées ont été ajoutées, avec une numérotation stable des passages. Le seuil de −1,0 reste valide sur le jeu de calibration étendu, avec une marge réduite côté hors corpus. La variante obtient trois critères satisfaits ; la question principale n’en manque plus qu’un, l’interprétation du code de sortie `0`. [Enrichissement et résultats](evaluations/RAG-01-permissions-onelake.md#enrichissement-pour-laccès-direct)

## 2026-12-14 — RAG-01, sources sur la lecture directe refusée

Aucune page Microsoft Learn n’affirme qu’une lecture directe refusée par un rôle OneLake renvoie HTTP 403. Quatre pages proches ont été indexées : parité des API OneLake, dépannage d’Azure CLI (`--debug`), erreurs 403 du stockage Blob Azure et dépannage des autorisations Fabric. Le seuil de −1,0 reste valide. Ces pages n’entrent pas dans les 10 candidats de la recherche vectorielle : la question principale est inchangée (partielle) et la variante régresse en partiel, car elle perd le passage sur `DefaultReader`. Un essai avec 40 candidats le récupère, sans faire remonter les nouvelles pages. [Sources et rejeu](evaluations/RAG-01-permissions-onelake.md#sources-sur-la-lecture-directe-refusée)

## 2026-12-14 — RAG-01, passage à 40 candidats

Le reranker reçoit désormais 40 candidats au lieu de 10. Recalibré, le seuil reste à −1,0 : 34 passages pertinents sur 34 gardés, aucune des 10 questions hors corpus acceptée, marge d’environ 0,9 côté hors corpus. La variante récupère le passage sur `DefaultReader` et redevient validée, sans réserve. La question principale reste partielle : l’interprétation du code de sortie `0` manque toujours. [Passage à 40 candidats](evaluations/RAG-01-permissions-onelake.md#passage-à-40-candidats)

## 2026-12-14 — RAG-01, questions hors corpus proches du domaine

Dix questions hors corpus proches du domaine ont été ajoutées au jeu de calibration. Aucun passage n’y répond, mais 9 sur 10 dépassent le seuil de −1,0 ; la plus forte obtient 2,78, au-dessus de nombreux passages pertinents. Aucun seuil ne sépare les deux groupes. Le seuil reste à −1,0 ; contre ces questions, la protection repose sur la consigne d’abstention du prompt. [Questions proches du domaine](evaluations/RAG-01-permissions-onelake.md#questions-hors-corpus-proches-du-domaine)

## 2026-12-14 — RAG-01, préparation du rejeu sur le Worker OpenAI

Le protocole de rejeu fixe la configuration de référence, une variante OneLake autonome et les contrôles d’abstention. Il distingue les questions filtrées avant génération des questions sur lesquelles le modèle doit s’abstenir malgré des extraits de thème voisin. Le rejeu du Worker reste en attente d’un accès de test depuis l’environnement Cloud. [Procédure de rejeu](evaluations/RAG-01-permissions-onelake.md#rejeu-sur-le-worker-openai)

## 2026-12-14 — RAG-01, premier résultat sur le Worker local

Le mainteneur a obtenu une réponse rédigée après le passage à `gpt-5.4-mini` avec `reasoning_effort` à `low`. Sur la question principale, la réponse s’abstient et aucun des trois critères OneLake n’est satisfait. La recherche a présenté des extraits DP-700. La présence de la documentation Microsoft dans le corpus interrogé et les réglages de recherche effectifs restent à vérifier avant de poursuivre le rejeu. [Résultat local](evaluations/RAG-01-permissions-onelake.md#premier-résultat-avec-wrangler-en-local)

## 2026-12-14 — RAG-01, question principale avec le corpus Microsoft local

Une copie locale du Worker a accédé aux 163 passages Microsoft déjà indexés dans `dp700`. La question principale a retrouvé trois extraits Microsoft au seuil vectoriel de 0,80. La réponse omet encore le lien `ReadAll` et `DefaultReader` ainsi que le contrôle positif avec le code de sortie `0`. La source citée sur les opérations de gestion ne justifie pas le `403` de la lecture témoin. La question principale reste non validée. La suite est la variante autonome dans la même configuration. [Évaluation du résultat](evaluations/RAG-01-permissions-onelake.md#question-principale-avec-le-corpus-microsoft-en-local)

## 2026-12-14 — RAG-01, variante de contrôle sur le Worker local

La variante explique l’héritage dans le dossier autorisé et le masquage observé. Elle ne propose pas les deux lectures directes avec la même identité. La phrase sur `ReadAll` s’interrompt et aucun extrait retenu n’explique le lien avec `DefaultReader`. La variante reste non validée. La suite est le contrôle d’abstention hors corpus avec les mêmes réglages. [Évaluation de la variante](evaluations/RAG-01-permissions-onelake.md#variante-de-contrôle-avec-le-corpus-microsoft-en-local)

## 2026-12-14 — RAG-01, contrôle préliminaire de l’abstention

Le Worker local a retenu trois extraits pour chacune des questions synthétiques sur le basculement Azure SQL, la restriction de colonnes dans Athena et le cycle de vie Blob. Le modèle a produit trois abstentions correctes, sans procédure non étayée. Le rejeu du lot de dix questions de calibration reste à effectuer. [Résultat du contrôle](evaluations/RAG-01-permissions-onelake.md#contrôle-préliminaire-de-labstention-en-local)

## 2026-12-14 — RAG-01, dix abstentions sur le Worker local

Les dix questions proches du domaine ont toutes franchi le seuil vectoriel de 0,80, avec un score maximal par question compris entre 0,850 et 0,890. Le Worker a transmis trois extraits par question et les dix réponses se sont abstenues. Le contrôle d’abstention est validé pour ce lot et cette passe. Le bundle chargé configurait `gpt-5.4-mini`. Le modèle renvoyé par l’API n’a pas été consigné. Les deux questions OneLake restent non validées. [Résultat du lot](evaluations/RAG-01-permissions-onelake.md#rejeu-des-dix-questions-hors-corpus-en-local)

## 2026-12-14 — RAG-01, limite de saisie des questions OneLake

Le champ et le Worker limitent les questions à 300 caractères. La variante complète a reçu `400` avant l’appel au modèle. Son préfixe de 300 caractères omet la demande sur `ReadAll` et `DefaultReader`. Le rejeu de ce préfixe a obtenu `finish_reason = stop` avec `gpt-5.4-mini-2026-03-17`. Les questions de référence dépassent toutes deux la limite. Le prochain essai les enverra intégralement par l’API de la copie locale. [Diagnostic](evaluations/RAG-01-permissions-onelake.md#diagnostic-de-la-limite-de-saisie-onelake)

## 2026-12-14 — RAG-01, rejeu intégral des questions OneLake

La copie locale a traité les deux questions entières après relèvement du plafond à 600 caractères. Les deux appels se terminent avec `stop` et `gpt-5.4-mini-2026-03-17`. Les deux réponses expliquent `ReadAll` et `DefaultReader`, mais le contrôle positif, les deux lectures directes de la variante et l’appui de certaines affirmations par les sources restent incomplets. Les verdicts OneLake restent non validés. [Rejeu intégral](evaluations/RAG-01-permissions-onelake.md#rejeu-intégral-des-deux-questions-onelake)

## 2026-12-14 — RAG-01, comparatif de consigne sur le Worker local

Avec les mêmes questions et les mêmes extraits, la nouvelle consigne a donné deux réponses. La principale interprète désormais le code de sortie `0` comme une lecture réussie. La variante omet toujours les deux lectures directes avec la même identité. Aucune des deux questions ne satisfait tous les critères et les JSON transmis ne contiennent pas la trace de génération. Le prochain essai fournira une source Microsoft sur la lecture directe OneLake. [Comparatif](evaluations/RAG-01-permissions-onelake.md#comparatif-de-consigne-avec-les-mêmes-extraits)

## 2026-12-14 — RAG-01, traçabilité du comparatif de consigne

Le journal Wrangler confirme deux réponses `200` et deux fins `stop` avec `gpt-5.4-mini-2026-03-17`, le même modèle que lors du rejeu de référence. La principale a consommé 252 jetons en sortie et la variante 380. Les verdicts demeurent non validés. [Comparatif et traces](evaluations/RAG-01-permissions-onelake.md#comparatif-de-consigne-avec-les-mêmes-extraits)

## 2026-12-14 — RAG-01, questions OneLake avec trois extraits ciblés

Les deux réponses distinguent correctement `Read` sur l’élément, le rôle sur le dossier et `ReadAll` via `DefaultReader`. Les contrôles de lecture et les citations restent incomplets. Chaque question satisfait entièrement un critère sur trois. Le prochain essai garde les extraits et précise la consigne sur le contrôle positif, le témoin et leurs résultats. [Rejeu avec extraits ciblés](evaluations/RAG-01-permissions-onelake.md#rejeu-avec-trois-extraits-ciblés)

## 2026-12-14 — RAG-01, consigne sur les contrôles de lecture

Le rejeu avec les mêmes extraits améliore la description des contrôles avec la même identité. La question principale n’explicite toujours pas la limite du code de sortie `0` et laisse incomplet l’effet de `DefaultReader` sur le périmètre. La variante propose un contrôle sur le dossier voisin. La grille demande une lecture du fichier témoin. Les deux questions restent non validées. [Évaluation du rejeu](evaluations/RAG-01-permissions-onelake.md#rejeu-avec-une-consigne-sur-les-contrôles-de-lecture)

## 2026-12-15 — RAG-01, réponse structurée en trois parties

Avec les mêmes questions, passages et consigne de contrôle, la structure Permissions, Lectures et Sources améliore les deux réponses. La principale satisfait un critère sur trois et la variante deux. Il manque encore la limite du code de sortie `0` dans la principale et les résultats attendus des deux lectures dans la variante. Les dix questions hors corpus n’ont pas été rejouées. [Évaluation du rejeu](evaluations/RAG-01-permissions-onelake.md#rejeu-avec-une-réponse-structurée-en-trois-parties)

## 2026-12-15 — RAG-01, questions OneLake validées en local

Avec des précisions sur les contrôles de lecture et une limite locale portée à 250 mots, les deux questions OneLake satisfont les trois critères de la grille, chacune sur un seul essai. La variante atteint 320 mots. Les dix questions hors corpus ont été rejouées avec la même consigne : dix abstentions sur dix, sans affirmation non étayée. Deux réponses hors corpus reprennent toutefois la structure en trois parties. [Évaluation du rejeu](evaluations/RAG-01-permissions-onelake.md#rejeu-avec-des-précisions-sur-les-lectures-et-une-limite-de-250-mots) · [Abstention](evaluations/RAG-01-permissions-onelake.md#abstention-avec-la-nouvelle-consigne)

## 2026-12-15 — RAG-01, structure réservée aux questions d’accès

Une condition limite la structure Permissions, Lectures et Sources aux questions d’accès Fabric ou OneLake. Les dix questions hors corpus donnent dix abstentions, sans structure hors de propos. La question principale reste validée. La variante ne cite plus la page sur l’API OneLake et repasse à deux critères sur trois. Le prochain essai répète chaque question OneLake pour mesurer la stabilité. [Évaluation](evaluations/RAG-01-permissions-onelake.md#structure-réservée-aux-questions-daccès)

## 2026-12-15 — RAG-01, stabilité sur trois essais

Les deux questions OneLake ont été jouées trois fois avec la même consigne. La principale satisfait les trois critères dans un essai sur trois, la variante aussi. Les écarts portent sur les citations et la mention de la même identité. La principale dépasse 250 mots à chaque essai. Suite proposée : un contrôle déterministe de la longueur et de la source de la lecture directe. [Évaluation](evaluations/RAG-01-permissions-onelake.md#stabilité-sur-trois-essais)

## 2026-12-15 — RAG-01, contrôle par code après génération

Le rejeu local contrôle désormais chaque réponse structurée : longueur, source de la lecture directe, citations des résultats observés et mention de la même identité. Une réponse en défaut est renvoyée une fois au modèle avec la liste des défauts. Sur trois essais, trois réponses sur six satisfont les trois critères, contre deux sur six sans contrôle. Les dix questions hors corpus restent des abstentions. [Évaluation](evaluations/RAG-01-permissions-onelake.md#contrôle-par-code-après-génération)

## 2026-12-15 — RAG-01, contrôle étendu et limite de longueur

Le contrôle après génération vérifie aussi `DefaultReader`, la limite du code de sortie et le fichier témoin. Quatre réponses sur six satisfont les trois critères, mais cinq dépassent 250 mots. Une réponse attribue le scénario au titulaire du site. Les dix questions hors corpus restent des abstentions. La limite de longueur est à arbitrer avec le mainteneur. [Évaluation](evaluations/RAG-01-permissions-onelake.md#contrôle-étendu-à-defaultreader-au-code-de-sortie-et-au-témoin)

## 2026-12-15 — RAG-01, limite locale de 300 mots

La limite locale passe à 300 mots et le contrôle refuse l’attribution d’une question DP-700 au titulaire du site. La variante est validée aux trois essais, sous 300 mots. La principale ne l’est qu’une fois : une correction invente un code de sortie pour la lecture refusée. L’abstention passe à neuf sur dix, N18 recommandant d’abord la mise en miroir. [Évaluation](evaluations/RAG-01-permissions-onelake.md#limite-de-300-mots)

## 2026-12-15 — RAG-01, code de sortie du témoin et abstention en tête

Le contrôle refuse un code de sortie attribué au fichier témoin et exige qu’une réponse qui s’abstient commence par l’abstention. Les six réponses finales satisfont les trois critères et l’abstention revient à dix sur dix, mais cinq réponses sur six dépassent 300 mots. [Évaluation](evaluations/RAG-01-permissions-onelake.md#code-de-sortie-du-témoin-et-abstention-en-tête)

## 2026-12-15 — RAG-01, seuil de réécriture à 350 mots

Le contrôle ne demande plus de réécriture pour la longueur qu’au-delà de 350 mots ; les six questions coûtent neuf appels au lieu de douze. La principale satisfait les trois critères aux trois essais, mais deux variantes acceptées sans réécriture échouent à la relecture : quatre réponses sur six au total. [Évaluation](evaluations/RAG-01-permissions-onelake.md#seuil-de-réécriture-à-350-mots)

## 2026-12-15 — RAG-01, dossier, statut HTTP et effet de DefaultReader

Trois règles s’ajoutent au contrôle. Hors réseau, elles refusent les deux variantes fautives précédentes ; pendant le rejeu, aucune ne s’est déclenchée. La principale satisfait les trois critères aux trois essais, la variante une fois sur trois, avec de nouveaux défauts. La suite passe par la consigne plutôt que par d’autres règles. [Évaluation](evaluations/RAG-01-permissions-onelake.md#dossier-statut-http-et-effet-de-defaultreader)

## 2026-12-15 — RAG-01, consigne précisée pour le cas sans lecture

La consigne demande de proposer les deux lectures et de fonder les résultats attendus sur le rôle OneLake du dossier. Cinq réponses sur six satisfont les trois critères. L’abstention est de neuf sur dix : N18 présente la mise en miroir comme la réponse, sans réserve, ce que le contrôle ne peut pas voir. [Évaluation](evaluations/RAG-01-permissions-onelake.md#consigne-précisée-pour-le-cas-sans-lecture)

## 2026-12-15 — RAG-01, extraits sur une autre fonctionnalité

La consigne demande de s’abstenir quand les extraits traitent d’une autre fonctionnalité que celle de la question. Sur trois passages, les 30 réponses hors corpus s’abstiennent, dont N18. Sur les questions couvertes et retrouvées, 23 réponses sur 24 sont directes ; l’exception, M09, vient d’une règle du contrôle. RAG-01 obtient quatre réponses sur six. [Évaluation](evaluations/RAG-01-permissions-onelake.md#extraits-sur-une-autre-fonctionnalité)

## 2026-12-15 — RAG-01, contrôle ajusté

La règle d’abstention en tête est retirée et la source de la méthode est exigée dans toute réponse en trois parties. Le lot d’abstention est sans faute : 30 abstentions hors corpus sur 30 et 24 réponses directes sur 24 quand le passage attendu est retrouvé. RAG-01 obtient trois réponses sur six. Sept des 272 réponses enregistrées contiennent un mot dans un autre alphabet. [Évaluation](evaluations/RAG-01-permissions-onelake.md#contrôle-ajusté--abstention-et-source-de-la-méthode)
