from enum import StrEnum

HOSPEDES_POR_CHALE = 2


class Chale(StrEnum):
    MAISON = "maison"
    VILLETTA = "villetta"
    PIEMONT = "piemont"

    @property
    def nome(self) -> str:
        return self.value.capitalize()
