"""Библиотека реакций по категориям.

Все реакции — оригинальная графика, которую рисует сам движок (мультяшное лицо + подпись),
поэтому нет проблем с правами и водяными знаками. Можно добавить свои картинки:
assets/memes/<категория>/*.png (только свои или разрешённые материалы).
"""
from __future__ import annotations

REACTIONS: dict[str, dict] = {
    "surprise": {"captions": ["ЧЕГО?!", "СКОЛЬКО?!", "ЭТО ЖЕ ОГРОМНО"], "face": "shock", "color": (255, 205, 60),
                 "sfx": "pop", "anim": "pop", "duration": 1.3},
    "disbelief": {"captions": ["ДА ЛАДНО", "СЕРЬЁЗНО?", "НЕ ВЕРЮ"], "face": "squint", "color": (140, 200, 255),
                  "sfx": "comedic", "anim": "slide", "duration": 1.4},
    "disappointment": {"captions": ["НУ ВОТ...", "ЭХ", "ЗРЯ"], "face": "sad", "color": (170, 170, 190),
                       "sfx": "comedic_down", "anim": "drop", "duration": 1.5},
    "laugh": {"captions": ["АХАХА", "НУ ЭТО СИЛЬНО", "ХА"], "face": "laugh", "color": (255, 220, 90),
              "sfx": "pop", "anim": "bounce", "duration": 1.3},
    "awkward": {"captions": ["НЕЛОВКО...", "КХМ", "ОЙ"], "face": "awkward", "color": (255, 170, 150),
                "sfx": "click", "anim": "slide", "duration": 1.5},
    "absurd": {"captions": ["ЭТО ВООБЩЕ ЗАКОННО?", "ЧТО ПРОИСХОДИТ", "АБСУРД"], "face": "dizzy", "color": (200, 150, 255),
               "sfx": "comedic", "anim": "spin", "duration": 1.5},
    "unexpected": {"captions": ["ПОВОРОТ!", "А ВОТ И НЕТ", "ВНЕЗАПНО"], "face": "shock", "color": (120, 230, 170),
                   "sfx": "impact", "anim": "pop", "duration": 1.2},
    "irony": {"captions": ["ГЕНИАЛЬНО.", "ОТЛИЧНЫЙ ПЛАН", "НУ КОНЕЧНО"], "face": "smirk", "color": (255, 190, 110),
              "sfx": "click", "anim": "slide", "duration": 1.5},
    "fail": {"captions": ["ПРОВАЛ", "ЧТО-ТО ПОШЛО НЕ ТАК", "МИНУС"], "face": "sad", "color": (255, 110, 110),
             "sfx": "comedic_down", "anim": "shake", "duration": 1.5},
    "success": {"captions": ["ПОБЕДА", "ЕСТЬ!", "КРАСАВЦЫ"], "face": "happy", "color": (120, 230, 120),
                "sfx": "success", "anim": "bounce", "duration": 1.3},
}
