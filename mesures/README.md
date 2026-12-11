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

Le tri et la pseudonymisation sont ceux des dépôts publiés, sans réglage :
leurs chiffres ne changent pas d'une version à l'autre (service juste
66/80, urgences repérées 15/19, fausses alertes 10/61, demandes sans fuite
73/80). Seule la question envoyée au RAG a été réglée.

| Version | Changement | Fiche attendue parmi les passages lus | Réponse donnée, quand une fiche répond | Source de la réponse parmi les fiches attendues | Temps moyen | Décision |
|---|---|---|---|---|---|---|
| v0 | première version : « la question administrative, en une phrase » | 39/55 | 7/55 | 6/7 | 17,3 s | référence |
| v1 | une seule question principale, 25 mots au plus, sans mise en forme, rien d'ajouté ; drapeau « autres questions » (alerte pour l'agent) | **44/55** | **11/55** | **11/11** | 16,4 s | **retenue, gelée** |
| v2 | v1 resserrée : 20 mots au plus, pas de « et », aucune précision inventée | 39/55 | 10/55 | 7/10 | 16,3 s | écartée : des questions trop courtes perdent le contexte |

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

<!-- CONTROLE -->
