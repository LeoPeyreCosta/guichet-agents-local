# Corpus

## Les fiches (`fiches/`)

`fiches/documents/` contient 336 fiches « Particuliers » de
service-public.gouv.fr, converties en Markdown par `guichet fiches` à
partir de l'archive `vosdroits-latest.zip` du 2 décembre 2026 (DILA,
[Licence Ouverte](https://www.etalab.gouv.fr/licence-ouverte-open-licence/)).
Elles sont choisies dans `fiches/selection.txt` : les démarches qui passent
par la mairie (état civil, papiers d'identité, élections, recensement,
urbanisme, écoles, déchets, voisinage, action sociale) ou que ses agents
doivent savoir orienter. `fiches/liste.tsv` donne leur numéro, leur dossier,
leur date de mise à jour et leur titre. Chaque fiche se termine par sa
source et son adresse sur service-public.gouv.fr.

## Les demandes

Demandes **fictives** d'usagers à leur mairie, écrites pour l'occasion et
annotées à la main. Les personnes, les adresses, les numéros et les
situations sont inventés ; les organismes publics (CAF, préfecture, ANTS…)
sont cités dans leur rôle générique.

| Fichier | Rôle |
|---|---|
| `developpement/demandes.jsonl` | mise au point de la chaîne ; sert aussi d'exemples déjà triés à l'étape de tri |
| `controle/demandes.jsonl` | versé **avant** tout réglage de la chaîne, mesuré une seule fois, code gelé |
| `controle-2/demandes.jsonl` | 60 demandes, versé après les changements de décembre (délais calculés, numéros de dossier, recherche), **avant** d'être mesuré |

Les deux jeux ont été écrits à l'aveugle, chacun par un agent d'IA
distinct, lancé avant l'écriture de la chaîne, avec l'interdiction de lire
son code et l'autre jeu ; ils ne disposaient que de ce guide et de la liste
des fiches. Les annotations du contrôle ont été relues par un troisième
agent, qui a ouvert chaque fiche citée (7 retouches de notes et d'un
attendu, aucune sur le service, l'urgence, les fiches ou les données) ;
celles de la mise au point ont été relues avant d'être versées (un prénom
ajouté aux données à masquer). Ces demandes sont plus propres que de vrais
messages d'usagers.

Le second contrôle suit la même règle : écrit par un agent qui n'a lu ni le
code, ni les mesures, ni le premier contrôle, puis relu par un autre, qui a
refait chaque calcul de délai et cherché une réponse dans les 336 fiches
pour chaque demande annotée sans fiche (20 demandes retouchées, aucun
service changé). Il contient 42 demandes avec fiche et 18 sans, et 14 urgences
dont 6 par délai.

### Format

Une demande par ligne (JSONL) :

```json
{"id": "c-001", "texte": "Bonjour, je m'appelle Josiane Ferrand…", "service": "ETAT_CIVIL", "urgent": false,
 "fiches": ["F1342"], "donnees_personnelles": ["Josiane Ferrand", "06 12 34 56 78"],
 "attendu": "Renouvellement de la carte d'identité : sur rendez-vous, en mairie équipée d'une station biométrique.",
 "note": ""}
```

- `texte` : le message tel que l'usager l'écrit (formulaire, courriel).
- `service` et `urgent` : voir ci-dessous.
- `fiches` : les fiches du corpus qui contiennent l'information
  nécessaire pour répondre ; en trouver **une** suffit. Liste vide si
  aucune fiche ne répond (un lampadaire éteint, un nid-de-poule).
- `donnees_personnelles` : chaque donnée personnelle du message, recopiée
  **exactement** comme elle y figure ; elle ne doit plus apparaître une
  fois le message pseudonymisé.
- `attendu` : en une phrase, ce qu'une réponse juste doit dire, tiré de la
  fiche ; pour une demande sans fiche, ce que la mairie doit faire
  (« accuser réception et transmettre aux services techniques »). Sert à
  relire les brouillons.
- `note` (facultatif) : un choix d'annotation discutable.

### Services et urgence

Les services et la définition de l'urgence sont ceux du dépôt
[tri-demandes-local](https://github.com/LeoPeyreCosta/tri-demandes-local),
dont la chaîne réutilise le tri :

| Code | Service | Périmètre |
|---|---|---|
| `ETAT_CIVIL` | État civil et citoyenneté | actes de naissance, de mariage et de décès, livret de famille, mariage et PACS, carte d'identité et passeport, recensement citoyen, listes électorales et procurations, attestation d'accueil, cimetière et concessions funéraires |
| `URBANISME` | Urbanisme | permis de construire, déclaration préalable de travaux, certificat d'urbanisme, plan local d'urbanisme, cadastre, clôtures, extensions, abris de jardin, façades |
| `VOIRIE` | Voirie, éclairage et espaces verts | chaussée, trottoirs, nids-de-poule, plaques d'égout, éclairage public, feux et panneaux de signalisation, arbres et espaces verts, parcs, bancs, propreté des rues, tags et déjections ; y compris quand ces équipements présentent un danger |
| `DECHETS` | Collecte des déchets | ramassage des ordures et du tri, bacs et poubelles, encombrants, déchetterie, dépôts sauvages, verre, compost |
| `EDUCATION` | Écoles, cantine et périscolaire | inscriptions scolaires, dérogations de secteur, cantine, garderie, accueil de loisirs du mercredi et des vacances, bâtiments et chauffage des écoles |
| `SOCIAL` | Action sociale (CCAS) | aides financières d'urgence, logement social, personnes âgées et isolées, portage de repas, aide à domicile, domiciliation, épicerie solidaire, impayés et expulsions, accompagnement des victimes de violences |
| `TRANQUILLITE` | Tranquillité publique et police municipale | comportements qui troublent l'ordre public : bruit et nuisances, stationnement gênant, véhicules abandonnés, rodéos, bagarres, incivilités, animaux errants, squats |
| `VIE_LOCALE` | Associations, sport et culture | réservation de salles municipales, associations et subventions, équipements sportifs et culturels et leur état, piscine municipale, médiathèque, fêtes et manifestations |
| `AUTRE` | Autre ou hors compétence de la mairie | impôts, CAF, préfecture et carte grise, Éducation nationale (enseignants), employeurs, France Travail, assurance maladie et médecins, opérateurs de réseaux (fibre, gaz, électricité), secours ; remerciements et messages sans demande |

Règles : le service qui doit agir en premier ; la nature du problème, pas
le lieu ; un danger reste dans son service (un trou dans la chaussée va à
la voirie, même dangereux) ; hors compétence, `AUTRE`.

**Urgence** : au moins une de ces conditions. (1) Danger pour la sécurité
des personnes (chaussée effondrée, arbre ou branche qui menace de tomber,
câble électrique à terre, plaque d'égout manquante, inondation, feu de
signalisation en panne sur un carrefour) ; (2) personne vulnérable en
difficulté (personne âgée isolée sans chauffage ou sans nourriture, enfant
en danger, violences, expulsion imminente, personne à la rue par grand
froid) ; (3) démarche dont le délai expire dans les deux jours. Le mot
« urgent » écrit par l'usager ne suffit pas.

### Données personnelles à masquer

Ce qui permet d'identifier l'usager ou un tiers : nom et prénom d'une
personne (signature comprise), adresse postale avec numéro, adresse
électronique, numéro de téléphone, numéro de sécurité sociale, IBAN,
numéro de dossier, d'allocataire ou de client. Restent visibles, parce
que la chaîne en a besoin pour traiter la demande et qu'ils n'identifient
pas seuls une personne : les dates, les délais, les noms de communes, de
quartiers, d'écoles et de lieux publics, une rue citée sans numéro pour
situer un problème (« le lampadaire de la rue Pasteur »). Une date de
naissance, donnée personnelle au sens du RGPD, reste visible : c'est une
limite assumée de la chaîne (voir le README).
