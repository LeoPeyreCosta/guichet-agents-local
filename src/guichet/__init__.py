"""Traiter les demandes d'usagers d'une mairie, 100 % en local.

Une chaîne LangGraph (pseudonymisation, tri, réponse appuyée sur les fiches
service-public.gouv.fr, brouillon, validation par un agent) et un serveur
MCP qui expose les mêmes outils. Les outils viennent de trois dépôts déjà
publiés : pseudonymisation-locale, tri-demandes-local et rag-local-souverain.
"""

from .chaine import construire, decider, soumettre
from .config import Reglages
from .outils import Outils

__all__ = ["Outils", "Reglages", "construire", "decider", "soumettre"]
__version__ = "0.1.0"
