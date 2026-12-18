"""The hand-made effects: module, movie name on the tree (14 characters at most), title and description for the panel."""
from dataclasses import dataclass


@dataclass(frozen=True)
class LibraryEffect:
    effect_id: str
    movie_name: str
    title: str
    description: str

    @property
    def module(self):
        return f"treelab.effects.{self.effect_id}"


LIBRARY = (
    LibraryEffect("fire_violet", "Fire Violet", "Фиолетовый огонь", "Угли внизу, пламя вверх, фиолетовые языки на макушке"),
    LibraryEffect("fire", "Fire", "Огонь", "Короткий бесшовный огонь, 8 секунд: самый простой пример эффекта"),
    LibraryEffect("crowd", "Crowd Wave", "Yandex Crowd", "Розово-оранжево-жёлтая волна по фиолетовой базе, розовые блики"),
    LibraryEffect("bf6", "Battlefield 6", "Battlefield 6", "Зарево снизу, неоновая дымка, вспышки стрельбы, пролёт джета"),
    LibraryEffect("tennis", "Tennis", "Теннис", "Жёлтый мяч в розыгрыше над синим хардом, белые линии корта"),
    LibraryEffect("hunt", "Hunt: Showdown", "Hunt: Showdown", "Болото в дымке, охотники в тёмном зрении обходят ёлку, улики, кровь"),
    LibraryEffect("gpf", "GP Final 2026", "Финал Гран-при 2026",
                  "Фигурное катание: неоновые башни, пара с лентами, вращение, прыжки с кругами, блёстки"),
    LibraryEffect("rtr", "Rise to Ruins", "Rise to Ruins", "Карта игры: день, порча, ночная атака, очищение, зима, весенний дождь"),
    LibraryEffect("beer", "Beer", "Бокал пива",
                  "Пустой бокал, золотая струя, пена оседает в шапку, пузырьки, 3–4 глотка с кружевом на стекле, и снова"),
    LibraryEffect("lotr", "Middle-earth", "Властелин колец",
                  "3 минуты пути Кольца: Шир с фейерверками, Кольцо, Лориэн, Балрог, Око, Хельмова падь, Роковая гора, Серые гавани"),
)
