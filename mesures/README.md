# Mesures

Chaque fichier `.jsonl` donne, demande par demande, ce qu'a fait la chaîne
(texte pseudonymisé, service, urgence, question comprise, passages lus,
réponse du modèle avant et après la prudence, brouillon, alertes, durée de
chaque étape). Chaque `.log` est le journal écrit pendant la mesure, une
ligne par demande, suivi du bilan. `guichet bilan <fichier>` refait le
bilan.

Modèles : mistral 7B (pseudonymisation, tri), ministral-3 8B (question,
réponse), bge-m3 (embeddings), servis par Ollama sur une RTX 3080 (10 Go).
Le tri reçoit les 5 demandes de mise au point les plus proches comme
exemples ; sur le jeu de mise au point, une demande n'est jamais son propre
exemple.

## Mise au point (`developpement/`, 80 demandes)

De v0 à v2, le tri et la pseudonymisation sont ceux des dépôts publiés, sans
réglage : leurs chiffres ne changent pas d'une version à l'autre (service
juste 66/80, urgences repérées 15/19, fausses alertes 10/61, demandes sans
fuite 73/80). Seule la question envoyée au RAG a été réglée.

| Version | Changement | Fiche attendue parmi les passages lus | Réponse donnée, quand une fiche répond | Source de la réponse parmi les fiches attendues | Temps moyen | Décision |
|---|---|---|---|---|---|---|
| v0 | première version : « la question administrative, en une phrase » | 39/55 | 7/55 | 6/7 | 17,3 s | référence |
| v1 | une seule question principale, 25 mots au plus, sans mise en forme, rien d'ajouté ; drapeau « autres questions » (alerte pour l'agent d'accueil) | **44/55** | **11/55** | **11/11** | 16,4 s | **retenue, gelée** |
| v2 | v1 resserrée : 20 mots au plus, pas de « et », aucune précision inventée | 39/55 | 10/55 | 7/10 | 16,3 s | écartée : des questions trop courtes perdent le contexte |
| décembre | v1 avec les versions du 15 décembre des trois outils | 45/55 | 12/55 | 12/12 | 21,7 s | **retenue, gelée** |

La version de décembre masque aussi les numéros de dossier de forme libre
(demandes sans fuite : 76/80 au lieu de 73) et calcule les délais (urgences
repérées : 19/19 au lieu de 15, mêmes 10 fausses alertes). Ces 80 demandes
ont servi à régler les deux : ces gains sont flatteurs, le second contrôle
le montre. Le temps moyen n'est pas comparable à celui du 11 décembre : la
carte graphique servait aussi à d'autres logiciels.

En v0, les questions faisaient 35 mots en moyenne et en enchaînaient
souvent plusieurs, avec du gras ; le RAG répondait à tout, et sa prudence
écartait la réponse parce qu'une seule phrase des fiches ne pouvait pas
l'appuyer en entier. En v1, 18 mots en moyenne.

Sur ces 80 demandes, une demande vaut un peu plus d'un point ; d'un passage
à l'autre, sans rien changer, la réponse du modèle peut varier un peu : les
écarts d'une ou deux demandes ne disent rien.

Le comptage des fuites a été corrigé après v0 (une rue citée sans numéro
ailleurs dans le message comptait à tort comme une fuite de l'adresse) ; le
fichier `v0.jsonl` est recompté, son journal `v0.log` garde l'ancien
comptage (70/80 demandes sans fuite au lieu de 73/80).

## Contrôle (`controle/`, 60 demandes)

Versé avant tout réglage (commit `0257a33`), mesuré **une seule fois** avec
la version gelée `d5c73c9` : [`controle/resultats.jsonl`](controle/resultats.jsonl),
journal [`controle/mesure.log`](controle/mesure.log).

| Mesure | Contrôle |
|---|---|
| demandes sans donnée personnelle visible | 53/60 |
| données encore visibles en entier / en partie | 7 / 2 sur 140 |
| service juste | 59/60 |
| urgences repérées / fausses alertes | 10/13 / 7 sur 47 |
| question comprise, quand une fiche répond | 40/42 |
| fiche attendue parmi les passages lus | 30/42 |
| réponse gardée, quand une fiche répond / quand aucune ne répond | 5/42 / 0/18 |
| source de la réponse parmi les fiches attendues | 4/5 |
| temps par demande : moyen, médian, maximum | 16,1 s, 16,4 s, 24,4 s |

Sur les 60 demandes : 11 sans question pour les fiches (signalements),
19 refus (le modèle dit que les passages ne répondent pas), 25 réponses
écartées par la prudence (15 sans phrase d'appui retrouvée, 9 dont la
phrase ne couvre pas le cas, 1 appuyée sur le silence des passages),
5 réponses gardées.

### Relecture

[`controle/relecture.csv`](controle/relecture.csv) : pour chaque demande, le
verdict sur le brouillon (`juste` : envoyable tel quel ; `a_completer` :
rien de faux, mais l'agent d'accueil doit ajouter quelque chose ; `faux`)
et un commentaire. Le code proposait un verdict quand il pouvait le donner
sans lire (accusé de réception seul) ; un agent d'IA distinct, qui n'avait
pas accès au code ni aux autres mesures, a relu les 60 lignes, fiche à
l'appui, et changé 2 propositions (c-031 et c-058 : une question ou un
organisme manquaient).

Résultat : 19 justes, 41 à compléter, 0 faux ; demande entière : 12 justes
de bout en bout, 45 demandent une intervention de l'agent d'accueil, 3
n'ont rien à corriger mais une donnée personnelle a été lue par les
modèles (`guichet bilan controle/resultats.jsonl --relecture
controle/relecture.csv`).

## Second contrôle (`controle-2/`, 60 demandes)

Versé avant d'être mesuré (commit `0c9f250`), passé **une seule fois** par
version, le 15 décembre, l'une après l'autre :

- `precedente` : la version publiée le 11 décembre, avec les trois outils
  dans leur version d'alors ;
- `decembre` : la même chaîne (commit `d616c47`) avec les versions du 15
  décembre (tri `9c4da47`, pseudonymisation `22485d9`, RAG `9ca62ea`).

| Mesure | Précédente | Décembre |
|---|---|---|
| demandes sans donnée personnelle visible | 43/60 | **50/60** |
| données encore visibles en entier / en partie | 16 / 1 sur 131 | **9 / 1** sur 131 |
| service juste | 56/60 | 56/60 |
| urgences repérées / fausses alertes | 12/14 / 6 sur 46 | 12/14 / 6 sur 46 |
| question comprise, quand une fiche répond | 38/42 | 38/42 |
| fiche attendue parmi les passages lus | 34/42 | **36/42** |
| réponse gardée, quand une fiche répond / quand aucune ne répond | 7/42 / 0/18 | 5/42 / 0/18 |
| source de la réponse parmi les fiches attendues | 7/7 | 5/5 |
| brouillons justes / à compléter / faux | 9 / 48 / 3 | 9 / 49 / 2 |
| demande entière juste de bout en bout | 5/60 | 6/60 |
| temps par demande : moyen, médian, maximum | 21,1 s, 21,6 s, 27,6 s | 21,1 s, 20,9 s, 32,9 s |

Fichiers : `resultats-*.jsonl`, `mesure-*.log`, `relecture-*.csv` dans
[`controle-2/`](controle-2/).

La relecture a été faite par un agent d'IA distinct, fiche à l'appui, sans
accès au code ni aux résultats. Les brouillons des deux versions étaient
mêlés au hasard et un brouillon identique dans les deux n'a été jugé qu'une
fois : 69 brouillons différents pour 120. Verdicts discutables, laissés tels
quels : c2-060 (version précédente, « née en France » pour « née
Française », compté faux) ; c2-011, c2-016 et c2-054, simples transmissions
au bon service, comptées à compléter parce que l'habitant demandait plus.

Trois corrections ont suivi cette mesure, sans nouvelle mesure : la question
comprise est écrite dans le brouillon avant la réponse, un message sans
question comprise (un remerciement) n'est plus déclaré hors compétence, et les versions suivantes
des outils masquent les codes de permis au département écrit sur deux
chiffres et lisent « mardi 15 » sans le mois.
