"""Saisies : les espaces autour d'un texte sont ôtés avant de vérifier sa longueur.

Sans cela, un « pourquoi » fait d'espaces passe la vérification et la base le refuse ensuite
(erreur interne), ou un nom vide est enregistré. Pas pour un mot de passe ni un message.
"""

from pydantic import BaseModel, ConfigDict


class EntryModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
