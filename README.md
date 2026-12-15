# Guichet d'agents local

[![Tests](https://github.com/LeoPeyreCosta/guichet-agents-local/actions/workflows/tests.yml/badge.svg)](https://github.com/LeoPeyreCosta/guichet-agents-local/actions/workflows/tests.yml)

**Une chaîne d'outils d'IA 100 % locale qui traite les messages que les
habitants envoient à leur mairie : pseudonymisation, tri par service et
urgence, réponse appuyée sur les fiches de service-public.gouv.fr,
brouillon, puis validation par un agent d'accueil avant tout envoi.**

Elle assemble trois outils déjà publiés, installés depuis GitHub sans en
copier le code ([Projets liés](#projets-liés)), de deux façons :

- un **serveur MCP** (SDK Python officiel `mcp`) qui expose ces outils à
  n'importe quel client MCP (assistant de code, application de bureau,
  programme écrit avec le SDK) ;
- une **chaîne orchestrée avec LangGraph**, qui s'arrête avant l'envoi
  tant qu'un agent d'accueil n'a pas accepté, corrigé ou rejeté le
  brouillon.

Une petite API HTTP locale permet aussi de la piloter depuis un outil
d'automatisation : deux workflows **n8n** d'exemple, essayés de bout en
bout ([plus bas](#brancher-n8n)).

**En bref**

- **Tout tourne sur la machine** (Ollama, carte graphique de 10 Go) :
  pseudonymisation, tri, recherche dans 336 fiches, brouillon. Un graphe
  à étapes fixes orchestré par **LangGraph**, arrêt obligatoire avant
  l'envoi ; un **serveur MCP** écrit avec le SDK Python officiel, testé
  avec un client MCP.
- **Mesurée sur 60 demandes neuves**, versées avant d'être mesurées, une
  seule fois (15 décembre) : service juste **56/60**, urgences repérées
  **12/14** (6 fausses alertes sur 46), **50/60** demandes sans donnée
  personnelle lue par les modèles (43 avec la version précédente).
- **Elle trie et prépare, elle ne répond pas à la place de l'agent
  d'accueil.** La bonne fiche est parmi les passages qu'il a sous les yeux
  **36 fois sur 42**, mais une réponse toute faite n'est gardée que 5 fois :
  les vérifications écartent le reste, souvent faux ou mal appuyé.
- **Brouillons relus un à un** : 9/60 envoyables tels quels, 49 à compléter,
  **2 faux**, dont un « Oui » qui répondait à la question reformulée et non à
  celle de l'usagère (corrigé depuis). Demande entière : 6/60 justes de bout
  en bout. D'où la validation obligatoire avant tout envoi.
- Le premier contrôle (60 autres demandes, 11 décembre) donnait 59/60,
  10/13, 53/60, 19 brouillons envoyables et aucun faux : d'un jeu à l'autre,
  les chiffres bougent beaucoup. Détail et limites
  [plus bas](#évaluation).

## Le problème

Une mairie reçoit chaque jour des messages : une carte d'identité à
refaire, un lampadaire éteint, un voisin bruyant, une personne âgée qu'on
ne voit plus. Il faut les lire, les envoyer au bon service, repérer les
urgences et répondre, souvent par une information qui figure déjà sur
service-public.gouv.fr. Ces messages contiennent des données personnelles :
les confier à un service d'IA en ligne pose problème.

La question du dépôt : **en enchaînant des outils locaux déjà mesurés un par
un, quelle part des demandes arrive juste jusqu'à l'agent d'accueil, et
quelle part lui demande une correction ?** Chaque outil a ses erreurs ;
enchaînés, elles s'additionnent.

## La chaîne

```text
demande ─→ pseudonymiser ─→ trier ─┬─ urgent ─→ alerter ─┐
                                   └─────────────────────┴─→ question ─┬─ question posée ─→ répondre ─┐
                                                                       └── simple signalement ────────┴─→ rédiger ─→ valider
                                                                                                                       │
                                                                     accepté ou corrigé ─→ envoyer ◄──────────────────┤
                                                                     rejeté ──────────────→ traiter à la main ◄────────┘
```

| Étape | Ce qu'elle fait | Outil |
|---|---|---|
| pseudonymiser | masque noms, adresses, courriels, téléphones, NIR, IBAN, numéros de dossier par des étiquettes (`[PERSONNE_1]`) ; les modèles ne lisent plus que ce texte | [pseudonymisation-locale](https://github.com/LeoPeyreCosta/pseudonymisation-locale) : règles + mistral 7B |
| trier | service destinataire (9 services) et urgence, avec le passage de la demande qui les justifie | [tri-demandes-local](https://github.com/LeoPeyreCosta/tri-demandes-local), méthode « modèle + exemples » : mistral 7B à qui l'on montre les 5 demandes déjà triées les plus proches (bge-m3) |
| alerter | une demande urgente est marquée pour passer en tête de la file de validation | code |
| question | la question principale du message, en une phrase courte (vide pour un simple signalement), et s'il en pose d'autres | ministral-3 8B |
| répondre | réponse tirée des fiches, avec la phrase qui l'appuie ; écartée si cette phrase n'est pas retrouvée ou ne couvre pas le cas | [rag-local-souverain](https://github.com/LeoPeyreCosta/rag-local-souverain), prudence « couverture » : ministral-3 8B + bge-m3 |
| rédiger | le brouillon : un cadre fixe écrit par le code (accusé de réception, service, politesse) autour de la question comprise, de la seule réponse vérifiée et de sa source | code |
| valider | **interruption** : l'agent d'accueil voit le message d'origine, le service, l'urgence, la phrase citée et le brouillon, puis accepte, corrige ou rejette | LangGraph (`interrupt`) |
| envoyer | **simulé** : la réponse validée est écrite dans un fichier | code |

Choix de conception :

- **Le modèle ne rédige pas le courrier.** Un brouillon libre lu en vitesse
  par un agent d'accueil pressé peut faire passer une erreur. Ici, seules
  deux choses viennent d'un modèle : la question telle qu'il l'a comprise,
  écrite comme telle, et la réponse appuyée sur une fiche, après les
  contrôles du RAG ; quand elle est écartée, le brouillon dit que le
  service répondra, et l'agent d'accueil sait qu'il doit écrire la
  réponse.
- **Un graphe à étapes fixes, pas un agent autonome.** Les embranchements
  (urgence, question posée ou non, décision de l'agent d'accueil) sont
  décidés par le code. Le modèle ne choisit ni ses outils ni l'ordre des étapes : c'est
  plus prévisible et plus facile à mesurer.
- **La validation survit à l'arrêt du programme.** L'état de chaque demande
  est enregistré à chaque étape (checkpointer SQLite de LangGraph) :
  `guichet traiter` s'arrête à la validation, `guichet valider` la reprend
  plus tard, dans un autre processus.
- **Les mêmes fonctions** servent au serveur MCP et à la chaîne
  ([`outils.py`](src/guichet/outils.py)).

## Le serveur MCP

Quatre outils, en transport stdio :

| Outil | Entrée | Sortie |
|---|---|---|
| `pseudonymiser` | texte (`avec_modele=false` : règles seules, sans modèle) | texte pseudonymisé, nombre de données masquées par type ; la table de correspondance n'est jamais renvoyée |
| `trier_demande` | texte | service (code et libellé), urgence, passage qui justifie |
| `chercher_dans_les_fiches` | question, nombre de passages | passages avec fiche, titre, adresse, section |
| `repondre_avec_source` | question | réponse, phrase citée, source ; ou raison pour laquelle elle est écartée, et passages lus |

Le client lance la commande `guichet serveur-mcp` et lui parle sur son
entrée et sa sortie standard. Déclaration type, au format `mcpServers` que
reprennent la plupart des clients :
[`exemples/mcp.json`](exemples/mcp.json) (sous Windows, la commande est
`...\.venv\Scripts\guichet.exe`). Vérifié avec un assistant de code du
commerce : serveur reconnu et connecté.

**Attention aux données.** Un client MCP envoie le texte au serveur. Si le
modèle du client tourne hors de la machine (c'est le cas des assistants
en ligne), le message de l'usager est passé par ce modèle avant d'arriver à
l'outil : la pseudonymisation ne protège alors que ce qui suit. Pour garder les données
sur la machine, il faut un client MCP local, comme la chaîne elle-même ou le
client Python du SDK utilisé dans les tests.

Les tests interrogent le serveur avec le client du SDK officiel, en mémoire
(faux modèles) et dans un processus lancé sur stdio, comme le ferait un
client réel ([`tests/test_serveur_mcp.py`](tests/test_serveur_mcp.py)).

## Évaluation

Mesures faites sur une seule carte graphique grand public (RTX 3080,
10 Go), avec des modèles qui tiennent dans sa mémoire : voir
[Matériel](#matériel).

Méthode, la même que pour les outils assemblés ici :

- **Trois jeux de demandes fictives annotées** ([`corpus/`](corpus/README.md)) :
  80 de mise au point, deux contrôles de 60. Pour chacune : service attendu,
  urgence, fiches qui répondent (aucune pour un simple signalement),
  données personnelles à masquer, ce qu'une bonne réponse devrait dire.
  Ils ont été écrits par des agents d'IA distincts, sans accès au code ni
  aux autres jeux.
- **Chaque contrôle est versé avant d'être mesuré** (historique git), puis
  passé **une seule fois** par version, code gelé. Les réglages se font sur
  la mise au point seulement ([`mesures/`](mesures/README.md)).
- **Le second contrôle compare deux versions** sur les mêmes demandes, le
  même jour : celle du 11 décembre, et celle du 15, qui reprend les
  dernières versions des trois outils (numéros de dossier de forme libre
  masqués, délais calculés par le code, recherche par le sens et par les
  mots).
- **Chaque étape est comptée séparément**, puis la demande entière, après
  relecture de chaque brouillon.

Résultats par étape :

| Étape | Mesure | Second contrôle (60), version du 11 décembre | **Second contrôle (60), version actuelle** | Premier contrôle (60), version du 11 décembre |
|---|---|---|---|---|
| pseudonymiser | demandes sans aucune donnée personnelle visible | 43/60 | **50/60** | 53/60 |
| | données encore visibles en entier, ou en partie | 16 et 1 sur 131 | **9 et 1 sur 131** | 7 et 2 sur 140 |
| trier | service juste | 56/60 | **56/60** | 59/60 |
| | urgences repérées | 12/14 | **12/14** | 10/13 |
| | fausses alertes | 6/46 | **6/46** | 7/47 |
| question | question comprise, quand une fiche répond | 38/42 | **38/42** | 40/42 |
| chercher | fiche attendue parmi les 4 passages lus | 34/42 | **36/42** | 30/42 |
| répondre | réponse gardée, quand une fiche répond | 7/42 | **5/42** | 5/42 |
| | réponse gardée, quand aucune fiche ne répond | 0/18 | **0/18** | 0/18 |
| | source de la réponse parmi les fiches attendues | 7/7 | **5/5** | 4/5 |
| | temps par demande, moyen (maximum) | 21 s (28 s) | **21 s (33 s)** | 16 s (24 s) |

**Relecture des brouillons** (un verdict et un commentaire par demande, dans
[`mesures/`](mesures/README.md)), faite par un agent d'IA distinct, fiche à
l'appui, sans accès au code ; pour le second contrôle, les deux versions
étaient mêlées. « Envoyable » : rien de faux et ce que le message appelle (un
accusé de réception au bon service suffit pour un signalement ; une question
à laquelle une fiche répond demande la réponse).

| | Second contrôle, version du 11 décembre | **Second contrôle, version actuelle** | Premier contrôle |
|---|---|---|---|
| brouillon envoyable tel quel | 9 | **9** | 19 |
| brouillon à compléter (réponse à écrire, organisme à nommer, autre question) | 48 | **49** | 41 |
| brouillon faux ou trompeur | 3 | **2** | 0 |
| demande entière juste : pas de fuite, bon service, bonne urgence, brouillon envoyable | 5 | **6** | 12 |

Les deux brouillons faux de la version actuelle :

- c2-024 : une habitante demande s'il est légal de réserver la cantine aux
  enfants dont les parents travaillent. La chaîne reformule (« un enfant
  peut-il être inscrit si son parent est au chômage ? »), répond « Oui » avec
  la bonne règle, et le brouillon ne montrait pas la reformulation : lu tel
  quel, il dit l'inverse de la fiche ;
- c2-006 : un message de remerciement recevait « votre demande ne relève pas
  des compétences de la commune ».

**Corrigés après cette mesure**, sans nouvelle mesure : le brouillon écrit
désormais la question comprise avant la réponse, et n'affirme plus qu'un
message sans question comprise est hors compétence ; les codes de permis dont le département est écrit
sur deux chiffres (3 des 10 demandes avec fuite) sont masqués ; « mardi 15 »
sans le mois est lu comme une date. Les chiffres ci-dessus sont ceux d'avant
ces corrections.

Ce que disent ces chiffres :

- **Les numéros de dossier sont mieux masqués** : 10 demandes avec une
  donnée visible au lieu de 17. Il reste surtout des noms (6 demandes sur
  10 : une signature entière, un prénom seul) que le modèle n'a pas vus.
- **Le calcul des délais ne change pas le total.** Il repère une déclaration
  de naissance que le modèle ne voyait pas urgente (c2-005), mais dans la
  même passe le modèle en manque une autre qu'il avait vue (c2-052, un refus
  d'inscription électorale). Le code connaissait ce délai : il n'a pas su
  lire « nous sommes mardi 15 », sans le mois. L'autre urgence manquée, un
  renouvellement de demande de logement (c2-007), n'est pas dans sa liste.
  Aucune fausse alerte ajoutée.
- **Une meilleure recherche ne suffit pas.** Seule, elle fait gagner dix
  réponses justes sur 76 dans
  [rag-local-souverain](https://github.com/LeoPeyreCosta/rag-local-souverain) ;
  ici, la bonne fiche est lue deux fois de plus et aucune réponse de plus
  n'est gardée (5 au lieu de 7, un écart trop petit pour conclure). Les
  habitants demandent « comment faire » : le petit modèle répond par des
  listes de pièces et d'étapes qu'une seule phrase des fiches ne peut pas
  appuyer. Sur la mise au point, la plupart des réponses écartées étaient
  fausses ou incomplètes : les vérifications font leur travail.
- **Deux contrôles écrits de la même façon donnent des résultats
  différents** : 19 brouillons envoyables au premier, 9 au second. L'écart
  vient surtout des demandes sans fiche (16 envoyables sur 18, puis 8 sur
  18) : le second jeu en compte davantage hors compétence de la commune, où
  l'agent d'accueil doit nommer le bon organisme, et les deux relectures
  n'ont pas forcément la même sévérité. Seule la comparaison de deux versions
  sur les mêmes demandes dit ce qu'apporte un changement.

## Matériel

Mesures faites sur une seule carte graphique grand public, NVIDIA RTX 3080
(10 Go), sous Windows 11 avec Ollama, avec des modèles de taille modeste qui
tiennent dans cette mémoire :

- `mistral` 7B quantifié (4,4 Go) : pseudonymisation et tri ;
- `ministral-3:8b` quantifié (6,0 Go) : question et réponse ;
- `bge-m3` (1,2 Go) : recherche dans les fiches, exemples du tri.

Les deux modèles de langue ne tiennent pas ensemble dans 10 Go : d'après les
durées par étape, le passage de l'un à l'autre fait l'essentiel des 16 à 21 s
par demande (voir [Limites](#limites)).

**Des résultats liés à ce matériel.** Une installation professionnelle, avec
plus de mémoire graphique, garderait les modèles chargés ensemble et
permettrait de faire tourner des modèles plus grands, dont on peut attendre
de meilleurs résultats et une chaîne plus rapide ; rien de cela n'a été
mesuré ici.

## Installation

Prérequis : Python 3.11 ou plus récent, [Ollama](https://ollama.com), une
carte graphique (mesures faites sur une RTX 3080, 10 Go).

```sh
git clone https://github.com/LeoPeyreCosta/guichet-agents-local.git
cd guichet-agents-local
python -m venv .venv
.venv/bin/python -m pip install -e .     # Windows : .venv\Scripts\python -m pip install -e .
ollama pull mistral          # pseudonymisation et tri (4,4 Go)
ollama pull ministral-3:8b   # question et réponse (6,0 Go)
ollama pull bge-m3           # embeddings (1,2 Go)
guichet indexer              # index des 336 fiches (une fois, quelques minutes)
```

## Utilisation

```sh
# Une demande, jusqu'à la validation
guichet traiter demande.txt            # ou : guichet traiter --texte "..." --id d-42
guichet a-valider                      # demandes en attente, urgentes en tête
guichet valider d-42 --accepter        # ou --corriger reponse.txt, ou --rejeter ; --service CODE pour corriger le service

# Mesurer la chaîne sur des demandes annotées
guichet evaluer corpus/controle/demandes.jsonl --sortie mesures/controle/resultats.jsonl \
    --relecture mesures/controle/relecture.csv --journal mesures/controle/mesure.log
guichet bilan mesures/controle/resultats.jsonl --relecture mesures/controle/relecture.csv

# Refaire le corpus de fiches à partir d'une archive plus récente de la DILA
guichet fiches vosdroits-latest.zip
```

Réglages par variables d'environnement : `OLLAMA_URL` (par défaut
`http://127.0.0.1:11434`), `GUICHET_MODELE_PSEUDO`, `GUICHET_MODELE_TRI`,
`GUICHET_MODELE_REPONSE`, `GUICHET_PRUDENCE`, `GUICHET_INDEX`,
`GUICHET_EXEMPLES`, `GUICHET_BASE`, `GUICHET_ENVOIS`
([`config.py`](src/guichet/config.py)).

## Brancher n8n

`guichet api` ouvre une API HTTP sur `127.0.0.1:8077`
([`api.py`](src/guichet/api.py)), avec la même base que la ligne de
commande (une demande soumise par l'API se valide aussi avec
`guichet valider`) :

| Requête | Effet |
|---|---|
| `POST /demandes` `{"texte": "...", "id": "d-42"}` | passe la demande dans la chaîne jusqu'à la validation ; renvoie ce que voit l'agent d'accueil (201) |
| `GET /demandes` | demandes en attente de validation, urgentes en tête |
| `POST /demandes/<id>/decision` `{"action": "accepter" \| "corriger" \| "rejeter", "texte": "...", "service": "..."}` | reprend la chaîne : envoi simulé ou traitement à la main |

Erreurs en JSON : 400 (corps ou décision mal formés), 404 (aucune demande
en attente sous cet identifiant), 409 (identifiant déjà utilisé), 500
(chaîne en échec, par exemple Ollama arrêté).

Deux workflows n8n d'exemple, dans [`exemples/n8n/`](exemples/n8n) :

- **Guichet : nouvelle demande** : webhook `POST /webhook/guichet/demande`
  → appel de l'API → si la chaîne a accepté la demande, branchement sur
  l'urgence (champ `file` : `urgente` ou `normale`) → réponse ; sinon le
  code et le message d'erreur de l'API sont renvoyés tels quels ;
- **Guichet : décision de l'agent d'accueil** : webhook
  `POST /webhook/guichet/decision` `{"id", "action", "texte", "service"}`
  → décision transmise à l'API → réponse.

Essayés le 11/12/2026 avec n8n 2.50.9 (paquet npm, Node 24), API et n8n sur
la même machine, sur une poignée de demandes fictives : une demande de
danger sur la voirie et une fuite de gaz sont parties dans la file
urgente, une demande d'acte de naissance et une inscription à l'école dans
la file normale ; acceptation, correction et rejet
sont passés ; doublon (409), texte absent (400), correction sans texte
(400) et identifiant inconnu (404) sont revenus avec le code de l'API.
C'est un essai de branchement, pas une mesure : les chiffres de la chaîne
sont ceux de l'[évaluation](#évaluation).

```sh
guichet api                                        # terminal 1
npx n8n import:workflow --input=exemples/n8n/guichet-nouvelle-demande.json
npx n8n import:workflow --input=exemples/n8n/guichet-decision.json
npx n8n publish:workflow --id=GuichetDemande01
npx n8n publish:workflow --id=GuichetDecision1
N8N_LISTEN_ADDRESS=127.0.0.1 npx n8n start         # terminal 2
curl -X POST http://127.0.0.1:5678/webhook/guichet/demande \
     -H "Content-Type: application/json" -d '{"id": "d-1", "texte": "..."}'
```

## Garanties

- **Les messages restent sur la machine** quand la chaîne est utilisée en
  ligne de commande : ils ne sont envoyés qu'au serveur Ollama de
  `OLLAMA_URL`. Voir plus haut le cas d'un client MCP distant.
- **L'API n'écoute que sur 127.0.0.1**, sans authentification : elle ne
  doit pas être exposée hors de la machine.
- **Rien n'est envoyé sans validation.** L'envoi est le seul chemin après
  une acceptation ou une correction ; il est simulé (fichier).
- **Données hors du dépôt.** Le `.gitignore` exclut la base des demandes en
  attente (`guichet.sqlite`), les réponses (`sortie/`) et l'index.

## Limites

- **Des demandes fictives**, écrites et annotées par des agents d'IA,
  plus propres que de vrais messages (pas de pièce jointe, une commune
  fictive par jeu, des cas choisis pour couvrir les neuf services). Les
  chiffres portent sur deux fois 60 demandes : une demande vaut près de 2
  points, et les deux jeux ne donnent pas les mêmes résultats.
- **La relecture des brouillons a été faite par un agent d'IA**, fiche à
  l'appui, pas par un agent de mairie.
- **Peu de réponses** : 5 fois sur 42 quand une fiche répond, sur les deux
  contrôles. La chaîne trie et prépare ; la plupart des réponses restent à
  écrire.
- **Des brouillons parfois faux** : 2 sur 60 au second contrôle. La
  validation par un agent d'accueil n'est pas une formalité.
- **Une seule question par message** est envoyée aux fiches ; une alerte
  prévient l'agent d'accueil quand le message en pose d'autres.
- **Les fiches sont nationales** : elles ne connaissent ni le plan local
  d'urbanisme, ni les horaires de la déchetterie, ni les tarifs des salles
  de la commune.
- **Pseudonymisation incomplète** : 10 demandes sur 60 laissent voir une
  donnée, surtout des noms isolés ou écrits autrement ; les dates (y compris de naissance), les
  lieux et les organismes restent visibles par choix.
- **Urgences de délai manquées** quand le délai légal n'est pas dans la liste
  du code (dix délais), fausses alertes sur un « URGENT » écrit.
- **Le brouillon d'une urgence sociale reste un accusé de réception** : il
  ne donne pas les numéros d'urgence (115, 3919, 17), que l'agent
  d'accueil doit ajouter. Même chose, lors de l'essai avec n8n, pour une
  fuite de gaz devant une école : urgente, mais classée hors compétence,
  sans le numéro d'urgence gaz ni le 112.
- **Lent** : 16 s par demande le 11 décembre, 21 s le 15 sur un poste où
  d'autres logiciels occupaient une partie de la carte. D'après les durées par étape, l'essentiel est
  le passage d'un modèle à l'autre (mistral puis ministral-3) sur une carte
  de 10 Go qui ne garde pas les deux : l'étape « question », un seul
  échange, prend 9 s en médiane, l'étape « répondre », deux à trois
  échanges, 3 s.
- **Un client MCP distant voit le message** avant l'outil (voir plus haut).
- **L'envoi est simulé**, la validation se fait en ligne de commande ou
  par l'API : pas d'interface, pas de messagerie branchée.
- **n8n n'a été essayé que sur quelques demandes** et en local, sans
  messagerie ni formulaire réel en amont. L'API traite une requête à la
  fois, sans authentification ni file d'attente ;
  Docker n'a pas été utilisé.

## Structure

```text
src/guichet/
  fiches.py        conversion des fiches XML de la DILA en Markdown
  outils.py        les outils : pseudonymiser, trier, chercher, répondre (appels aux trois dépôts)
  redaction.py     question posée, brouillon, alertes pour l'agent d'accueil
  chaine.py        le graphe LangGraph, l'interruption avant envoi
  serveur_mcp.py   le serveur MCP
  api.py           l'API HTTP locale (pour n8n)
  evaluation.py    mesure par étape, relecture, bilan
  config.py        réglages
  __main__.py      ligne de commande
corpus/
  fiches/          336 fiches service-public.gouv.fr (Licence Ouverte) et leur sélection
  developpement/   demandes fictives de mise au point (et exemples du tri)
  controle/        premier contrôle, versé avant tout réglage
  controle-2/      second contrôle, versé avant d'être mesuré
mesures/           résultats publiés, demande par demande, et relecture
exemples/          déclaration MCP type, workflows n8n
tests/             tests sans GPU ni modèle
```

## Tests et qualité

```sh
python -m pip install -e ".[dev]"
python -m pytest --cov
```

67 tests, sans GPU ni réseau : de faux modèles remplacent Ollama. Ils
couvrent la conversion des fiches, chaque outil, la rédaction du brouillon,
le graphe
(chemins urgent, sans question, hors compétence ; accepter, corriger,
rejeter ; reprise de la validation dans un second processus via SQLite), le
serveur MCP (en mémoire et sur stdio), l'API HTTP (requêtes et codes
d'erreur, sur un vrai port local) et la mesure. La CI (Python 3.11 à
3.13) exécute aussi une analyse statique (pyflakes), une vérification des
types (mypy) et exige au moins 85 % de couverture.

## Projets liés

Quatre outils d'IA locale, construits et évalués de la même façon (corpus
fictifs annotés, corpus de contrôle versé avant la mesure) ; les trois
premiers sont les briques de ce dépôt :

- [pseudonymisation-locale](https://github.com/LeoPeyreCosta/pseudonymisation-locale) :
  masquer les données personnelles d'un document ;
- [tri-demandes-local](https://github.com/LeoPeyreCosta/tri-demandes-local) :
  orienter les demandes d'usagers vers le bon service et repérer les urgences ;
- [rag-local-souverain](https://github.com/LeoPeyreCosta/rag-local-souverain) :
  interroger ses documents internes, avec une interface web accessible ;
- [compte-rendu-local](https://github.com/LeoPeyreCosta/compte-rendu-local) :
  transcrire une réunion et en rédiger le compte rendu ;
- guichet-agents-local (ce dépôt) : les trois premiers, enchaînés.

## Licence

Code : MIT. Fiches de service-public.gouv.fr (`corpus/fiches/`) : DILA,
[Licence Ouverte](https://www.etalab.gouv.fr/licence-ouverte-open-licence/),
archive du 2 décembre 2026.
