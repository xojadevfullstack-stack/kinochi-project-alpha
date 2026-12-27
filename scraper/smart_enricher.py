import os
import sys
import re
import json
import math
import logging
from typing import Optional, Dict, Any, List
import httpx
import asyncio
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(".")
sys.path.insert(0, os.path.join(BASE_DIR, "backend"))
load_dotenv(os.path.join(BASE_DIR, "backend", ".env"))

from app.core.config import settings
from app.infrastructure.external.tmdb_client import tmdb_client
from app.infrastructure.external.translator import (
    translator_service,
    GEMINI_MODELS,
    cyrillic_to_latin,
    extract_gemini_text,
)
from app.infrastructure.external.genre_mapper import map_tmdb_genres
from app.infrastructure.db.session import async_session_factory
from sqlalchemy import select
from app.infrastructure.db.models.category import CategoryModel
import urllib.parse

logger = logging.getLogger(__name__)

# Mashhur o'zbekcha tarjima qilingan anime nomlari xaritasi (TMDb / Shikimori uchun)
ANIME_TITLE_MAP: Dict[str, Dict[str, str]] = {
    "86: eighty six": {"en": "86", "orig": "86 -Eighty Six-", "ru": "Восемьдесят шесть", "uz": "86: Eighty Six", "tmdb_id": 100565, "type": "tv"},
    "eighty six": {"en": "86", "orig": "86 -Eighty Six-", "ru": "Восемьдесят шесть", "uz": "86: Eighty Six", "tmdb_id": 100565, "type": "tv"},
    "86": {"en": "86", "orig": "86 -Eighty Six-", "ru": "Восемьдесят шесть", "uz": "86: Eighty Six", "tmdb_id": 100565, "type": "tv"},
    "naruto: shippuden": {"en": "Naruto Shippuden", "orig": "Naruto: Shippuuden", "ru": "Наруто: Ураганные хроники", "uz": "Naruto: Shippuden", "tmdb_id": 31910, "type": "tv"},
    "naruto shippuden": {"en": "Naruto Shippuden", "orig": "Naruto: Shippuuden", "ru": "Наруто: Ураганные хроники", "uz": "Naruto: Shippuden", "tmdb_id": 31910, "type": "tv"},
    "naruto 2-fasl": {"en": "Naruto Shippuden", "orig": "Naruto: Shippuuden", "ru": "Наруто: Ураганные хроники", "uz": "Naruto: Shippuden", "tmdb_id": 31910, "type": "tv"},
    "naruto 2 fasl": {"en": "Naruto Shippuden", "orig": "Naruto: Shippuuden", "ru": "Наруто: Ураганные хроники", "uz": "Naruto: Shippuden", "tmdb_id": 31910, "type": "tv"},
    "naruto": {"en": "Naruto", "orig": "Naruto", "ru": "Наруто", "uz": "Naruto", "tmdb_id": 46260, "type": "tv"},
    "shilliq sifatida qayta tug'ilganim haqida": {"en": "That Time I Got Reincarnated as a Slime", "orig": "Tensei Shitara Slime Datta Ken", "ru": "О моём перерождении в слизь", "uz": "Shilliq sifatida qayta tug'ilganim haqida", "tmdb_id": 82684, "type": "tv"},
    "shilliq sifatida qayta tugilganim haqida": {"en": "That Time I Got Reincarnated as a Slime", "orig": "Tensei Shitara Slime Datta Ken", "ru": "О моём перерождении в слизь", "uz": "Shilliq sifatida qayta tug'ilganim haqida", "tmdb_id": 82684, "type": "tv"},
    "tensei shitara slime datta ken": {"en": "That Time I Got Reincarnated as a Slime", "orig": "Tensei Shitara Slime Datta Ken", "ru": "О моём перерождении в слизь", "uz": "Shilliq sifatida qayta tug'ilganim haqida", "tmdb_id": 82684, "type": "tv"},
    "world's end harem": {"en": "World's End Harem", "orig": "Shuumatsu no Harem", "ru": "Гарем конца света", "uz": "Dunyo oxiridagi haram (World's End Harem)", "tmdb_id": 103409, "type": "tv"},
    "shuumatsu no harem": {"en": "World's End Harem", "orig": "Shuumatsu no Harem", "ru": "Гарем конца света", "uz": "Dunyo oxiridagi haram (World's End Harem)", "tmdb_id": 103409, "type": "tv"},
    "dunyo oxiridagi haram": {"en": "World's End Harem", "orig": "Shuumatsu no Harem", "ru": "Гарем конца света", "uz": "Dunyo oxiridagi haram (World's End Harem)", "tmdb_id": 103409, "type": "tv"},
    "shu'lat oxiri haremasi": {"en": "World's End Harem", "orig": "Shuumatsu no Harem", "ru": "Гарем конца света", "uz": "Dunyo oxiridagi haram (World's End Harem)", "tmdb_id": 103409, "type": "tv"},
    "titanlar hujumi: songgi film": {"en": "Attack on Titan: The Last Attack", "orig": "Shingeki no Kyojin: The Last Attack", "tmdb_id": 1333100, "type": "movie"},
    "titanlar hujumi": {"en": "Attack on Titan", "orig": "Shingeki no Kyojin", "ru": "Атака титанов", "uz": "Titanlar hujumi (Attack on Titan)", "tmdb_id": 1429, "type": "tv"},
    "attack on titan": {"en": "Attack on Titan", "orig": "Shingeki no Kyojin", "ru": "Атака титанов", "uz": "Titanlar hujumi (Attack on Titan)", "tmdb_id": 1429, "type": "tv"},
    "meni oyga olib ket": {"en": "Fly Me to the Moon", "orig": "Tonikaku Kawaii", "ru": "Унеси меня на Луну"},
    "iblislar qotili": {"en": "Demon Slayer: Kimetsu no Yaiba", "orig": "Kimetsu no Yaiba", "ru": "Клинок, рассекающий демонов", "uz": "Iblislar qotili (Demon Slayer)", "tmdb_id": 85937, "type": "tv"},
    "demon slayer": {"en": "Demon Slayer: Kimetsu no Yaiba", "orig": "Kimetsu no Yaiba", "ru": "Клинок, рассекающий демонов", "uz": "Iblislar qotili (Demon Slayer)", "tmdb_id": 85937, "type": "tv"},
    "kimetsu no yaiba": {"en": "Demon Slayer: Kimetsu no Yaiba", "orig": "Kimetsu no Yaiba", "ru": "Клинок, рассекающий демонов", "uz": "Iblislar qotili (Demon Slayer)", "tmdb_id": 85937, "type": "tv"},
    "qahramon x": {"en": "To Be Hero X", "orig": "To Be Hero X", "ru": "Быть героем Икс"},
    "metal alximik aka uka": {"en": "Fullmetal Alchemist: Brotherhood", "orig": "Hagane no Renkinjutsushi", "ru": "Стальной алхимик: Братство", "uz": "Po'lat alximik: Birodarlik", "type": "tv"},
    "po'lat alximik: birodarlik": {"en": "Fullmetal Alchemist: Brotherhood", "orig": "Hagane no Renkinjutsushi", "ru": "Стальной алхимик: Братство", "uz": "Po'lat alximik: Birodarlik", "type": "tv"},
    "fullmetal alchemist: brotherhood": {"en": "Fullmetal Alchemist: Brotherhood", "orig": "Hagane no Renkinjutsushi", "ru": "Стальной алхимик: Братство", "uz": "Po'lat alximik: Birodarlik", "type": "tv"},
    "metal alximik": {"en": "Fullmetal Alchemist", "orig": "Hagane no Renkinjutsushi", "ru": "Стальной алхимик", "uz": "Po'lat alximik", "type": "tv"},
    "fullmetal alchemist": {"en": "Fullmetal Alchemist", "orig": "Hagane no Renkinjutsushi", "ru": "Стальной алхимик", "uz": "Po'lat alximik", "type": "tv"},
    "kelajak kundaligi": {"en": "The Future Diary", "orig": "Mirai Nikki", "ru": "Дневник будущего", "uz": "Kelajak kundaligi", "tmdb_id": 46671, "type": "tv"},
    "kelajak kundlami": {"en": "The Future Diary", "orig": "Mirai Nikki", "ru": "Дневник будущего", "uz": "Kelajak kundaligi", "tmdb_id": 46671, "type": "tv"},
    "tabiat farzandi": {"en": "Weathering with You", "orig": "Tenki no Ko", "ru": "Дитя погоды"},
    "arra odam": {"en": "Chainsaw Man", "orig": "Chainsaw Man", "ru": "Человек-бензопила"},
    "qilich sanati online": {"en": "Sword Art Online", "orig": "Sword Art Online", "ru": "Мастера Меча Онлайн", "uz": "Qilich san'ati onlayn", "tmdb_id": 45782, "type": "tv"},
    "qilich o'nlay magistrlari": {"en": "Sword Art Online", "orig": "Sword Art Online", "ru": "Мастера Меча Онлайн", "uz": "Qilich san'ati onlayn", "tmdb_id": 45782, "type": "tv"},
    "qilich onlay magistrlari": {"en": "Sword Art Online", "orig": "Sword Art Online", "ru": "Мастера Меча Онлайн", "uz": "Qilich san'ati onlayn", "tmdb_id": 45782, "type": "tv"},
    "olim kundaligi": {"en": "Death Note", "orig": "Death Note", "ru": "Тетрадь смерти"},
    "salom dunyo": {"en": "Hello World", "orig": "Hello World", "ru": "Здравствуй, мир"},
    "jodugarlar jangi": {"en": "Jujutsu Kaisen", "orig": "Jujutsu Kaisen", "ru": "Магическая битва"},
    "yetti o'lim gunohlari": {"en": "The Seven Deadly Sins", "orig": "Nanatsu no Taizai", "ru": "Семь смертных грехов"},
    "yetti olim gunohlari": {"en": "The Seven Deadly Sins", "orig": "Nanatsu no Taizai", "ru": "Семь смертных грехов"},
    "yolg'izlikda daraja ko'tarish": {"en": "Solo Leveling", "orig": "Ore dake Level Up na Ken", "ru": "Поднятие уровня в одиночку", "uz": "Yakkaxon daraja oshirish (Solo Leveling)", "tmdb_id": 127532, "type": "tv"},
    "yolgizlikda daraja kotarish": {"en": "Solo Leveling", "orig": "Ore dake Level Up na Ken", "ru": "Поднятие уровня в одиночку", "uz": "Yakkaxon daraja oshirish (Solo Leveling)", "tmdb_id": 127532, "type": "tv"},
    "solo leveling": {"en": "Solo Leveling", "orig": "Ore dake Level Up na Ken", "ru": "Поднятие уровня в одиночку", "uz": "Yakkaxon daraja oshirish (Solo Leveling)", "tmdb_id": 127532, "type": "tv"},
    "tungi boyqush kuyi": {"en": "Call of the Night", "orig": "Yofukashi no Uta", "ru": "Песнь ночных сов"},
    "jahannam jannati": {"en": "Hell's Paradise", "orig": "Jigokuraku", "ru": "Адский рай"},
    "hyouka": {"en": "Hyouka", "orig": "Hyouka", "ru": "Хёка", "uz": "Hyouka", "tmdb_id": 46195, "shikimori_id": 12189, "type": "tv"},
    "oltin rangdagi vermil": {"en": "Vermeil in Gold", "orig": "Kinsou no Vermeil", "ru": "Вермейл в золотом", "uz": "Oltin rangdagi vermil", "tmdb_id": 198945, "shikimori_id": 51213, "type": "tv"},
    "sening isming": {"en": "Your Name.", "orig": "Kimi no Na wa.", "ru": "Твоё имя", "uz": "Sening isming", "tmdb_id": 372058, "shikimori_id": 32281, "type": "movie"},
    "tekken: qonli yo'l": {"en": "Tekken: Bloodline", "orig": "Tekken: Bloodline", "ru": "Теккен: Линия крови", "uz": "Tekken: Qonli Yo'l", "tmdb_id": 204541, "shikimori_id": 51981, "type": "tv"},
    "tekken": {"en": "Tekken: Bloodline", "orig": "Tekken: Bloodline", "ru": "Теккен: Линия крови", "uz": "Tekken: Qonli Yo'l", "tmdb_id": 204541, "shikimori_id": 51981, "type": "tv"},
    "mushuk niqobi": {"en": "A Whisker Away", "orig": "Nakitai Watashi wa Neko wo Kaburu", "ru": "Сквозь слёзы я притворяюсь кошкой"},
    "soyada kotarilish": {"en": "The Eminence in Shadow", "orig": "Kage no Jitsuryokusha ni Naritakute!", "ru": "Восхождение в тени!"},
    "yulduz farzandlari": {"en": "Oshi no Ko", "orig": "Oshi no Ko", "ru": "Звёздное дитя"},
    "ovoz shakli": {"en": "A Silent Voice", "orig": "聲の形", "ru": "Форма голоса", "uz": "A Silent Voice (Ovoz shakli)", "tmdb_id": 378064, "type": "movie"},
    "a silent voice": {"en": "A Silent Voice", "orig": "聲の形", "ru": "Форма голоса", "uz": "A Silent Voice (Ovoz shakli)", "tmdb_id": 378064, "type": "movie"},
    "koe no katachi": {"en": "A Silent Voice", "orig": "聲の形", "ru": "Форма голоса", "uz": "A Silent Voice (Ovoz shakli)", "tmdb_id": 378064, "type": "movie"},
    "sukunat ovozi": {"en": "A Silent Voice", "orig": "聲の形", "ru": "Форма голоса", "uz": "A Silent Voice (Ovoz shakli)", "tmdb_id": 378064, "type": "movie"},
    "tokio qasoskorlari": {"en": "Tokyo Revengers", "orig": "Tokyo Revengers", "ru": "Токийские мстители"},
    "tokio gul": {"en": "Tokyo Ghoul", "orig": "Tokyo Ghoul", "ru": "Токийский гуль"},
    "kok zindon": {"en": "Blue Lock", "orig": "Blue Lock", "ru": "Синяя тюрьма: Блю Лок"},
    "aprel yolgoni": {"en": "Your Lie in April", "orig": "Shigatsu wa Kimi no Uso", "ru": "Твоя апрельская ложь"},
    "zombi 100": {"en": "Zom 100: Bucket List of the Dead", "orig": "Zom 100", "ru": "Предсмертный список зомби"},
    "frieren songi yolga kuzatuvchi": {"en": "Frieren: Beyond Journey's End", "orig": "Sousou no Frieren", "ru": "Провожающая в последний путь Фрирен"},
    "frieren": {"en": "Frieren: Beyond Journey's End", "orig": "Sousou no Frieren", "ru": "Провожающая в последний путь Фрирен"},
    "vinland haqida afsona": {"en": "Vinland Saga", "orig": "Vinland Saga", "ru": "Сага о Винланде"},
    "zanjirli qul": {"en": "Chained Soldier", "orig": "Mato Seihei no Slave", "ru": "Раб спецотряда демонического города"},
    "mob psixo 100": {"en": "Mob Psycho 100", "orig": "Mob Psycho 100", "ru": "Моб Психо 100"},
    "yoz arvohi": {"en": "Summer Ghost", "orig": "Summer Ghost", "ru": "Летний призрак"},
    "zindonda qizlar bilan uchrashish yomonmi": {"en": "Is It Wrong to Try to Pick Up Girls in a Dungeon?", "orig": "Dungeon ni Deai wo Motomeru no wa Machigatteiru Darou ka", "ru": "Может, я встречу тебя в подземелье?"},
    "qamoqxona maktabi": {"en": "Prison School", "orig": "Kangoku Gakuen", "ru": "Школа строгого режима"},
    "seni oshqozon osti bezingni yemoqchiman": {"en": "I Want to Eat Your Pancreas", "orig": "Kimi no Suizou wo Tabetai", "ru": "Я хочу съесть твою поджелудочную"},
    "shamol kotariladi": {"en": "The Wind Rises", "orig": "Kaze Tachinu", "ru": "Ветер крепчает"},
    "sen uchun olmas": {"en": "To Your Eternity", "orig": "Fumetsu no Anata e", "ru": "Для тебя, Бессмертный"},
    "nier avtomatlari": {"en": "NieR:Automata Ver1.1a", "orig": "NieR:Automata Ver1.1a", "ru": "Ниер: Автомата — Версия 1.1а"},
    "bir soatlik qizcha": {"en": "Rent-a-Girlfriend", "orig": "Kanojo, Okarishimasu", "ru": "Девушка напрокат"},
    "qora klever": {"en": "Black Clover", "orig": "Black Clover", "ru": "Чёрный клевер", "uz": "Qora klever", "tmdb_id": 73223, "type": "tv"},
    "black clover": {"en": "Black Clover", "orig": "Black Clover", "ru": "Чёрный клевер", "uz": "Qora klever", "tmdb_id": 73223, "type": "tv"},
    "dandadan": {"en": "Dan Da Dan", "orig": "Dandadan", "ru": "Дандадан"},
    "dan da dan": {"en": "Dan Da Dan", "orig": "Dandadan", "ru": "Дандадан"},
    "terror sadosi": {"en": "Terror in Resonance", "orig": "Zankyou no Terror", "ru": "Эхо террора", "tmdb_id": 61222, "type": "tv"},
    "ragnarok yozuvi": {"en": "Record of Ragnarok", "orig": "Shuumatsu no Walkure", "ru": "Повесть о конце света", "tmdb_id": 115219, "type": "tv"},
    "sening uchun abadiy": {"en": "To Your Eternity", "orig": "Fumetsu no Anata e", "ru": "Для тебя, Бессмертный", "tmdb_id": 100991, "type": "tv"},
    "yugurening abadiyligi": {"en": "Dusk Beyond the End of the World", "orig": "Toowa no Yuugure", "uz": "Dunyo chetidagi shom", "tmdb_id": 294867, "type": "tv"},
    "dunyo chetidagi shom": {"en": "Dusk Beyond the End of the World", "orig": "Toowa no Yuugure", "uz": "Dunyo chetidagi shom", "tmdb_id": 294867, "type": "tv"},
    "fate soxta muqaddas urush": {"en": "Fate/strange Fake", "orig": "Fate/strange Fake", "uz": "Taqdir / G'aroyib soxtalik", "tmdb_id": 229858, "type": "tv"},
    "taqdir garoyib soxtalik": {"en": "Fate/strange Fake", "orig": "Fate/strange Fake", "uz": "Taqdir / G'aroyib soxtalik", "tmdb_id": 229858, "type": "tv"},
    "dororo": {"en": "Dororo", "orig": "Dororo", "ru": "Дороро"},
    "kaiju 8": {"en": "Kaiju No. 8", "orig": "Kaijuu 8-gou", "ru": "Кайдзю номер восемь", "uz": "Kaiju: 8-son", "tmdb_id": 207468, "type": "tv"},
    "kaiju ra 8-son": {"en": "Kaiju No. 8", "orig": "Kaijuu 8-gou", "ru": "Кайдзю номер восемь", "uz": "Kaiju: 8-son", "tmdb_id": 207468, "type": "tv"},
    "kaiju ra 8 son": {"en": "Kaiju No. 8", "orig": "Kaijuu 8-gou", "ru": "Кайдзю номер восемь", "uz": "Kaiju: 8-son", "tmdb_id": 207468, "type": "tv"},
    "kaiju 8 1-2-fasllar": {"en": "Kaiju No. 8", "orig": "Kaijuu 8-gou", "ru": "Кайдзю номер восемь", "uz": "Kaiju: 8-son", "tmdb_id": 207468, "type": "tv"},
    "songi telba boss paydo boldi": {"en": "A Wild Last Boss Appeared!", "orig": "Yasei no Last Boss ga Arawareta!", "ru": "Дикий последний босс появился!", "tmdb_id": 280042, "type": "tv"},
    "so'nggi telba boss paydo bo'ldi": {"en": "A Wild Last Boss Appeared!", "orig": "Yasei no Last Boss ga Arawareta!", "ru": "Дикий последний босс появился!", "tmdb_id": 280042, "type": "tv"},
    "oxirgi telba boss paydo boldi": {"en": "A Wild Last Boss Appeared!", "orig": "Yasei no Last Boss ga Arawareta!", "ru": "Дикий последний босс появился!", "tmdb_id": 280042, "type": "tv"},
    "ozga dunyoda ruhsatsiz": {"en": "No Longer Allowed in Another World", "orig": "Isekai Shikkaku", "ru": "Дисквалифицирован по жизни", "tmdb_id": 205743, "type": "tv"},
    "o'zga dunyoda ruxsatsiz": {"en": "No Longer Allowed in Another World", "orig": "Isekai Shikkaku", "ru": "Дисквалифицирован по жизни", "tmdb_id": 205743, "type": "tv"},
    "ozga dunyoda ruxsatsiz": {"en": "No Longer Allowed in Another World", "orig": "Isekai Shikkaku", "ru": "Дисквалифицирован по жизни", "tmdb_id": 205743, "type": "tv"},
    "men gayritabiiy holat": {"en": "Failure Frame: I Became the Strongest and Annihilated Everything with Low-Level Spells", "orig": "Hazurewaku no Joutai Ijou Skill de Saikyou ni Natta Ore ga Subete wo Juurin Suru made", "ru": "Я стал сильнейшим с навыком «Осквернение состояния»", "tmdb_id": 245285, "type": "tv"},
    "men g'ayritabiiy holat": {"en": "Failure Frame: I Became the Strongest and Annihilated Everything with Low-Level Spells", "orig": "Hazurewaku no Joutai Ijou Skill de Saikyou ni Natta Ore ga Subete wo Juurin Suru made", "ru": "Я стал сильнейшим с навыком «Осквернение состояния»", "tmdb_id": 245285, "type": "tv"},
    "men gayritabiiy holat muvaffaqiyatsiz": {"en": "Failure Frame: I Became the Strongest and Annihilated Everything with Low-Level Spells", "orig": "Hazurewaku no Joutai Ijou Skill de Saikyou ni Natta Ore ga Subete wo Juurin Suru made", "ru": "Я стал сильнейшим с навыком «Осквернение состояния»", "tmdb_id": 245285, "type": "tv"},
    "men g'ayritabiiy holat muvaffaqiyatsiz": {"en": "Failure Frame: I Became the Strongest and Annihilated Everything with Low-Level Spells", "orig": "Hazurewaku no Joutai Ijou Skill de Saikyou ni Natta Ore ga Subete wo Juurin Suru made", "ru": "Я стал сильнейшим с навыком «Осквернение состояния»", "tmdb_id": 245285, "type": "tv"},
    "re:zero hayotni noldan boshlash": {"en": "Re:Zero - Starting Life in Another World", "orig": "Re:Zero kara Hajimeru Isekai Seikatsu", "ru": "Re:Zero. Жизнь с нуля в альтернативном мире", "tmdb_id": 65942, "type": "tv"},
    "re:zero": {"en": "Re:Zero - Starting Life in Another World", "orig": "Re:Zero kara Hajimeru Isekai Seikatsu", "ru": "Re:Zero. Жизнь с нуля в альтернативном мире", "tmdb_id": 65942, "type": "tv"},
    "rezero": {"en": "Re:Zero - Starting Life in Another World", "orig": "Re:Zero kara Hajimeru Isekai Seikatsu", "ru": "Re:Zero. Жизнь с нуля в альтернативном мире", "tmdb_id": 65942, "type": "tv"},
    "qip-qizil ragna": {"en": "Ragna Crimson", "orig": "Ragna Crimson", "ru": "Рагна Багровый", "tmdb_id": 195459, "type": "tv"},
    "qip qizil ragna": {"en": "Ragna Crimson", "orig": "Ragna Crimson", "ru": "Рагна Багровый", "tmdb_id": 195459, "type": "tv"},
    "ragna crimson": {"en": "Ragna Crimson", "orig": "Ragna Crimson", "ru": "Рагна Багровый", "tmdb_id": 195459, "type": "tv"},
    "avatar ang haqidagi afsona": {"en": "Avatar: The Last Airbender", "orig": "Avatar: The Last Airbender", "ru": "Аватар: Легенда об Аанге", "tmdb_id": 246, "type": "tv"},
    "avatar aang haqidagi afsona": {"en": "Avatar: The Last Airbender", "orig": "Avatar: The Last Airbender", "ru": "Аватар: Легенда об Аанге", "tmdb_id": 246, "type": "tv"},
    "avatar": {"en": "Avatar: The Last Airbender", "orig": "Avatar: The Last Airbender", "ru": "Аватар: Легенда об Аанге", "tmdb_id": 246, "type": "tv"},
    "sehr yaratuvchisi qanday qilib boshqa dunyoda": {"en": "Magic Maker: How to Make Magic in Another World", "orig": "Majikku Meikā: Isekai Mahō no Tsukurikata", "ru": "Создатель магии: Как создать магию в другом мире", "tmdb_id": 258912, "type": "tv"},
    "sehr yaratuvchisi qanday qilib boshqa": {"en": "Magic Maker: How to Make Magic in Another World", "orig": "Majikku Meikā: Isekai Mahō no Tsukurikata", "ru": "Создатель магии: Как создать магию в другом мире", "tmdb_id": 258912, "type": "tv"},
    "sehr yaratuvchisi": {"en": "Magic Maker: How to Make Magic in Another World", "orig": "Majikku Meikā: Isekai Mahō no Tsukurikata", "ru": "Создатель магии: Как создать магию в другом мире", "tmdb_id": 258912, "type": "tv"},
    "salom dunyo": {"en": "Hello World", "orig": "Hello World", "ru": "Здравствуй, мир", "tmdb_id": 604605, "type": "movie"},
    "arra odam arc": {"en": "Chainsaw Man - The Movie: Reze Arc", "orig": "劇場版 チェンソーマン レゼ篇", "ru": "Человек-бензопила. Фильм: История Резе", "uz": "Chainsaw Man: Reze hikoyasi", "tmdb_id": 1218925, "type": "movie"},
    "chainsaw man reze arc": {"en": "Chainsaw Man - The Movie: Reze Arc", "orig": "劇場版 チェンソーマン レゼ篇", "ru": "Человек-бензопила. Фильм: История Резе", "uz": "Chainsaw Man: Reze hikoyasi", "tmdb_id": 1218925, "type": "movie"},
    "chainsaw man reze": {"en": "Chainsaw Man - The Movie: Reze Arc", "orig": "劇場版 チェンソーマン レゼ篇", "ru": "Человек-бензопила. Фильм: История Резе", "uz": "Chainsaw Man: Reze hikoyasi", "tmdb_id": 1218925, "type": "movie"},
    "u dunyo zugaylari": {"en": "Daemons of the Shadow Realm", "orig": "Yomi no Tsugai", "ru": "Цугаи загробного мира", "uz": "U dunyo tsugaylari", "tmdb_id": 260463, "type": "tv"},
    "u dunyo tsugaylari": {"en": "Daemons of the Shadow Realm", "orig": "Yomi no Tsugai", "ru": "Цугаи загробного мира", "uz": "U dunyo tsugaylari", "tmdb_id": 260463, "type": "tv"},
    "yozgi urushima tuneli": {"en": "The Tunnel to Summer, the Exit of Goodbyes", "orig": "Natsu e no Tunnel, Sayonara no Deguchi", "ru": "Туннель в лето, выход прощаний", "tmdb_id": 916192, "type": "movie"},
    "vampirlar ovchisi d": {"en": "Vampire Hunter D: Bloodlust", "orig": "Banpaia Hantā Dī: Buraddorasuto", "ru": "Ди: Жажда крови", "tmdb_id": 9463, "type": "movie"},
    "bleach": {"en": "Bleach", "orig": "Bleach", "ru": "Блич", "tmdb_id": 30984, "type": "tv", "uz": "Bleach"},
    "blich": {"en": "Bleach", "orig": "Bleach", "ru": "Блич", "tmdb_id": 30984, "type": "tv", "uz": "Bleach"},
    "death note": {"en": "Death Note", "orig": "Death Note", "ru": "Тетрадь смерти", "tmdb_id": 13916, "type": "tv", "uz": "Death Note"},
    "olim kundaligi": {"en": "Death Note", "orig": "Death Note", "ru": "Тетрадь смерти", "tmdb_id": 13916, "type": "tv", "uz": "Death Note"},
    "o'lim kundaligi": {"en": "Death Note", "orig": "Death Note", "ru": "Тетрадь смерти", "tmdb_id": 13916, "type": "tv", "uz": "Death Note"},
    "tabiat farzandi": {"en": "Weathering with You", "orig": "Tenki no Ko", "ru": "Дитя погоды", "tmdb_id": 568160, "type": "movie", "uz": "Ob-havo farzandi"},
    "ob havo farzandi": {"en": "Weathering with You", "orig": "Tenki no Ko", "ru": "Дитя погоды", "tmdb_id": 568160, "type": "movie", "uz": "Ob-havo farzandi"},
    "ob-havo farzandi": {"en": "Weathering with You", "orig": "Tenki no Ko", "ru": "Дитя погоды", "tmdb_id": 568160, "type": "movie", "uz": "Ob-havo farzandi"},
    "kiki va eltuv xizmati": {"en": "Kiki's Delivery Service", "orig": "Majo no Takkyuubin", "ru": "Ведьмина служба доставки", "tmdb_id": 16859, "type": "movie", "uz": "Kiki: Eltuv xizmati"},
    "kiki eltuv xizmati": {"en": "Kiki's Delivery Service", "orig": "Majo no Takkyuubin", "ru": "Ведьмина служба доставки", "tmdb_id": 16859, "type": "movie", "uz": "Kiki: Eltuv xizmati"},
    "kiki": {"en": "Kiki's Delivery Service", "orig": "Majo no Takkyuubin", "ru": "Ведьмина служба доставки", "tmdb_id": 16859, "type": "movie", "uz": "Kiki: Eltuv xizmati"},
    "aka-uka grimm ertaklari": {"en": "Grimm's Fairy Tale Classics", "orig": "Grimm Meisaku Gekijou", "ru": "Сказки братьев Гримм", "tmdb_id": 9892, "type": "tv", "uz": "Aka-uka Grimm ertaklari"},
    "aka uka grimm ertaklari": {"en": "Grimm's Fairy Tale Classics", "orig": "Grimm Meisaku Gekijou", "ru": "Сказки братьев Гримм", "tmdb_id": 9892, "type": "tv", "uz": "Aka-uka Grimm ertaklari"},
    "aura: koga maryuining so'ngi jangi": {"en": "Aura: Koga Maryuin's Last War", "orig": "AURA ～魔竜院光牙最後の闘い～", "ru": "Аура: Последняя битва Светлокрылого воина", "uz": "Aura: Koga Maryuinning so'nggi jangi", "tmdb_id": 225086, "type": "movie"},
    "aura: koga maryuining songi jangi": {"en": "Aura: Koga Maryuin's Last War", "orig": "AURA ～魔竜院光牙最後の闘い～", "ru": "Аура: Последняя битва Светлокрылого воина", "uz": "Aura: Koga Maryuinning so'nggi jangi", "tmdb_id": 225086, "type": "movie"},
    "aura koga": {"en": "Aura: Koga Maryuin's Last War", "orig": "AURA ～魔竜院光牙最後の闘い～", "ru": "Аура: Последняя битва Светлокрылого воина", "uz": "Aura: Koga Maryuinning so'nggi jangi", "tmdb_id": 225086, "type": "movie"},
    "aura: koga": {"en": "Aura: Koga Maryuin's Last War", "orig": "AURA ～魔竜院光牙最後の闘い～", "ru": "Аура: Последняя битва Светлокрылого воина", "uz": "Aura: Koga Maryuinning so'nggi jangi", "tmdb_id": 225086, "type": "movie"},
    "ishlayotgan yovuz qirol": {"en": "The Demon King Who Lost His Job", "orig": "失业魔王", "ru": "Безработный владыка демонов", "uz": "Ishlayotgan yovuz qirol (The Demon King Who Lost His Job)", "tmdb_id": 283322, "type": "tv"},
    "ishsiz qolgan iblis qiroli": {"en": "The Demon King Who Lost His Job", "orig": "失业魔王", "ru": "Безработный владыка демонов", "uz": "Ishlayotgan yovuz qirol (The Demon King Who Lost His Job)", "tmdb_id": 283322, "type": "tv"},
    "garoyib raqamli sirk": {"en": "The Amazing Digital Circus", "orig": "The Amazing Digital Circus", "ru": "Удивительный цифровой цирк", "uz": "Ajoyib raqamli sirk", "tmdb_id": 261145, "type": "tv"},
    "g'aroyib raqamli sirk": {"en": "The Amazing Digital Circus", "orig": "The Amazing Digital Circus", "ru": "Удивительный цифровой цирк", "uz": "Ajoyib raqamli sirk", "tmdb_id": 261145, "type": "tv"},
    "ajoyib raqamli sirk": {"en": "The Amazing Digital Circus", "orig": "The Amazing Digital Circus", "ru": "Удивительный цифровой цирк", "uz": "Ajoyib raqamli sirk", "tmdb_id": 261145, "type": "tv"},
    "platina yakun": {"en": "Platinum End", "orig": "プラチナエンド", "ru": "Платиновый предел", "uz": "Platinum End", "tmdb_id": 114892, "type": "tv"},
    "platinum end": {"en": "Platinum End", "orig": "プラチナエンド", "ru": "Платиновый предел", "uz": "Platinum End", "tmdb_id": 114892, "type": "tv"},
}





async def get_all_categories_map() -> Dict[str, int]:
    """Bazadagi barcha kategoriyalarni nom -> id shaklida qaytaradi."""
    cat_map = {}
    try:
        async with async_session_factory() as session:
            stmt = select(CategoryModel.id, CategoryModel.name)
            res = await session.execute(stmt)
            for cid, cname in res.all():
                cat_map[cname.strip().lower()] = cid
    except Exception as e:
        logger.warning(f"Kategoriyalarni olishda xatolik: {e}")
    return cat_map


def build_search_aliases(*titles: Optional[str]) -> Optional[str]:
    """Build deduplicated multilingual + transliterated + unpunctuated search aliases."""
    aliases: List[str] = []
    seen: set[str] = set()

    def _add(val: Optional[str]) -> None:
        clean = re.sub(r"\s+", " ", (val or "").strip())
        if not clean or len(clean) < 2:
            return
        key = clean.lower()
        if key not in seen:
            seen.add(key)
            aliases.append(clean)

    for raw in titles:
        if not raw:
            continue
        _add(raw)
        if any("\u0400" <= ch <= "\u04FF" for ch in raw):
            lat = cyrillic_to_latin(raw)
            _add(lat)
            raw_no_apos = re.sub(r"['’‘ʻʼ`]", "", lat)
            _add(raw_no_apos)
        no_apos = re.sub(r"['’‘ʻʼ`]", "", raw)
        _add(no_apos)

    return " | ".join(aliases) if aliases else None


def pick_canonical_uzbek_title(
    existing_title: Optional[str],
    translated_title: Optional[str],
    is_translated: bool,
    tmdb_title: Optional[str] = None,
    tmdb_original: Optional[str] = None,
    tmdb_en: Optional[str] = None,
    donor_title: Optional[str] = None,
) -> str:
    """Keep verified Uzbek localized title when AI translation fails, echoes foreign title, or falls back to calque."""
    from app.infrastructure.external.translator import normalize_uzbek_title_orthography

    def _strip_num_suffix(s: str) -> str:
        return re.sub(r"\s+\d+$", "", (s or "").strip().lower()).strip()

    cur = normalize_uzbek_title_orthography((existing_title or "").strip())
    donor = normalize_uzbek_title_orthography((donor_title or "").strip())
    cand = normalize_uzbek_title_orthography((translated_title or "").strip())
    raw_foreign: set[str] = set()
    for x in (
        tmdb_title,
        tmdb_original,
        tmdb_en,
        cyrillic_to_latin(tmdb_title or ""),
        cyrillic_to_latin(tmdb_original or ""),
    ):
        val = (x or "").strip().lower()
        if val:
            raw_foreign.add(val)
            base = _strip_num_suffix(val)
            if base:
                raw_foreign.add(base)

    def _is_foreign_echo(val: str) -> bool:
        low = (val or "").strip().lower()
        return low in raw_foreign or _strip_num_suffix(low) in raw_foreign

    def _is_clean_uz(val: str) -> bool:
        if not val or _is_foreign_echo(val):
            return False
        return not any(("\u0400" <= ch <= "\u04FF") or ("\u4E00" <= ch <= "\u9FFF") for ch in val)

    safe_uz = cur if _is_clean_uz(cur) else (donor if _is_clean_uz(donor) else "")
    if not cand or len(cand) <= 1:
        return safe_uz or cur or donor
    if is_translated:
        if _is_foreign_echo(cand) and safe_uz:
            return safe_uz
        return cand
    return safe_uz or cand


async def gemini_identify_movie(
    raw_title: str,
    year_hint: Optional[int] = None,
    caption: Optional[str] = None,
    media_type: Optional[str] = None,
    video_frames_b64: Optional[List[str]] = None,
    video_filename: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Gemini AI (va agar video kadrlari berilgan bo'lsa Gemini Vision) orqali
    film/serialning HAQIQIY original nomi, yili va to'liq detallarini aniqlaydi."""
    from app.core.gemini_keys import is_key_model_cooled_down, mark_key_model_cooldown, resolve_gemini_keys

    keys = resolve_gemini_keys("enrich", fallback_key=settings.GEMINI_API_KEY)
    if not keys:
        return None

    type_hint_str = "Bu ko'p qismli serial yoki dorama." if media_type == "series" else "Bu film yoki serial."
    default_type = "series" if media_type == "series" else "movie"
    has_frames = bool(video_frames_b64 and len(video_frames_b64) > 0)
    vision_rule = (
        "0. ENG MUHIM QOIDA (VISION): Senga videoning o'zidan olingan haqiqiy kadrlar (rasmlar) va fayl nomi berilgan! "
        "Agar matndagi sarlavha ('raw_title') noto'g'ri tarjima qilingan yoki boshqa kino/anime nomi bo'lsa ham, "
        "SEN BIRINCHI NAVBATDA VIDEODAGI KADRLARGA VA FAYL NOMIGA QARAB haqiqiy kino/serial/animeni aniqla! "
        "(Masalan: matnda 'Kamol topdim xudo' yozilgan bo'lsa-yu, kadrda va fayl nomida 'Noragami / Uysiz ma'bud' bo'lsa -> Noragami deb aniqla; "
        "matnda 'Akame ga kir' yozilgan bo'lsa-yu, kadrda 'Demon Slayer: Kimetsu no Yaiba' bo'lsa -> Demon Slayer deb aniqla!)."
        if has_frames else ""
    )

    prompt = f"""
Senga o'zbek tilidagi film yoki serial nomi, fayl nomi, qo'shimcha ma'lumot (caption/tavsif) {"va videoning ichidan olingan haqiqiy kadrlar (rasmlar)" if has_frames else ""} beriladi. {type_hint_str}
QAT'IY QOIDALAR:
{vision_rule}
1. Agar videodan olingan kadrlar berilgan bo'lsa, kadrlardagi qahramonlar, sahna yoki yozuvlardan foydalanib aynan qaysi film/serial/anime ekanini 100% aniq top!
2. Agar bu Anime yoki Yaponiya/Koreya animatsiyasi bo'lsa (yoki o'zbekcha tarjima qilingan bo'lsa, masalan: "Meni oyga olib ket" -> "Tonikaku Kawaii", "Iblislar qotili" -> "Kimetsu no Yaiba", "Uysiz ma'bud" -> "Noragami"), "original_title" ga rasmiy yaponcha Romaji nomini, "search_title_en" ga rasmiy inglizcha nomini, "search_title_ru" ga ruscha nomini yoz. Janrlariga albatta "Anime" qo'sh.
3. Agar davlat (masalan: Qozog'iston, Hindiston, Rossiya, O'zbekiston, Ispaniya) ko'rsatilgan bo'lsa, o'sha davlat kinosi deb tahlil qil.
3b. Agar kanal nomi yoki caption'da turk seriali ("Turk", "Turkish") yoki koreys doramasi ("Koreys", "Dorama", "K-Drama") ishorasi bo'lsa, o'zbekcha nomni ma'nosiga mos rasmiy original turkcha/koreyscha nomga o'girib "original_title" va inglizcha/ruscha rasmiy nomlarini "search_title_en"/"search_title_ru" ga yoz (masalan: "Ishqning ta'rifi" -> "Aşkın Tarifi" / "Recipe of Love", "Qizil g'unchalar" -> "Kızıl Goncalar", "G'alati Hisoblagich" -> "The Uncanny Counter"). Boshqa o'xshash mashhur serial bilan adashtirma!
4. Agar filmning original xorijiy nomi 100% aniq bo'lmasa, taxminiy noto'g'ri nom to'qish o'rniga original_title ni null qil; LEKIN har doim (hatto noma'lum bo'lsa ham) o'zbekcha nomni inglizcha va ruscha tabiiy tarjima/transliteratsiya qilib "search_title_en" (masalan: "Ouk Strit ko'chasining oxiri" -> "The End of Oak Street") va "search_title_ru" (masalan: "Конец Оук-Стрит") maydonlarini TMDb qidiruvi uchun ALBATTA to'ldir!
5. "description" maydoniga albatta berilgan filmning HAQIQIY syujetini o'zbek tilida to'liq va ravon yoz.
6. Agar ushbu kino/serial/anime 18+ (faqat haqiqiy kattalar uchun, erotik, hentay, jinsiy aloqa) kontent bo'lsa, "is_18_plus": true, aks holda (oddiy jangari anime/shonen bo'lsa) false qilib qaytar.
7. Mashhur brend, xalqaro franshiza va anime nomlarini (masalan: Bleach, Naruto, Death Note, One Piece, Dragon Ball, Re:Zero, Noragami, Demon Slayer, Akame ga Kill) hech qachon lug'aviy so'zma-so'z kulgili qilib tarjima qilma. clean_uz_title sifatida o'zbek tomoshabiniga tushunarli toza nom + brend nomini yoz!

Matndagi dastlabki nom: '{raw_title}'
Video fayl nomi: '{video_filename or "Noma'lum"}'
Yil taxmini: {year_hint or "Noma'lum"}
Qo'shimcha matn/caption:
{caption or 'Mavjud emas'}

Faqat va faqat quyidagi JSON formatida javob ber:
```json
{{
  "clean_uz_title": "Toza O'zbekcha Nomi",
  "original_title": null,
  "search_title_en": null,
  "search_title_ru": null,
  "media_type": "{default_type}",
  "release_year": {year_hint or 2024},
  "description": "Berilgan haqiqiy kino syujetiga asoslangan o'zbekcha qiziqarli tavsif...",
  "genres": ["Janr 1", "Janr 2"],
  "director": "Rejissyor ismi",
  "cast": "Aktyorlar",
  "runtime": 100,
  "imdb_rating": 6.5,
  "trailer_query": null,
  "is_18_plus": false
}}
```
"""
    parts: List[Dict[str, Any]] = [{"text": prompt}]
    if has_frames:
        for fb in (video_frames_b64 or [])[:3]:
            if fb:
                parts.append({"inline_data": {"mime_type": "image/jpeg", "data": fb}})

    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "temperature": 0.1,
            "maxOutputTokens": 600,
            "responseMimeType": "application/json",
        },
    }

    models_to_try = [
        "gemini-3.5-flash-lite",
        "gemini-flash-lite-latest",
        "gemini-3.5-flash",
        "gemini-flash-latest",
        "gemini-3.1-flash-lite",
        "gemini-3-flash-preview",
        "gemma-4-26b-a4b-it",
        "gemma-4-31b-it",
    ]
    for model in models_to_try:
        gen_cfg: Dict[str, Any] = {"temperature": 0.1, "maxOutputTokens": 600}
        if not model.startswith("gemma-"):
            gen_cfg["responseMimeType"] = "application/json"
        model_payload = {"contents": [{"parts": parts}], "generationConfig": gen_cfg}
        for api_key in keys:
            if is_key_model_cooled_down(api_key, model):
                continue
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            max_attempts = 1 if len(keys) > 1 else 3
            for attempt in range(max_attempts):
                try:
                    async with httpx.AsyncClient(timeout=25.0) as client:
                        resp = await client.post(url, json=model_payload)
                        if resp.status_code == 200:
                            text = extract_gemini_text(resp.json())
                            json_m = re.search(r"\{.*\}", text, re.DOTALL)
                            if json_m:
                                return json.loads(json_m.group(0))
                        elif resp.status_code == 429:
                            mark_key_model_cooldown(api_key, model, 429)
                            break
                        elif resp.status_code in (401, 403, 404):
                            mark_key_model_cooldown(api_key, model, resp.status_code)
                            break
                        elif resp.status_code in (500, 502, 503, 504):
                            if attempt + 1 >= max_attempts:
                                mark_key_model_cooldown(api_key, model, resp.status_code)
                                break
                            wait_time = (attempt + 1) * 2
                            logger.info(
                                f"Gemini {model} identify hit {resp.status_code}, waiting {wait_time}s..."
                            )
                            await asyncio.sleep(wait_time)
                            continue
                        else:
                            logger.warning(f"Gemini {model} identify status {resp.status_code}")
                            break
                except Exception as e:
                    logger.warning(f"Gemini {model} identify error: {e}")
                    if attempt + 1 >= max_attempts:
                        mark_key_model_cooldown(api_key, model, 0)
                        break
                    await asyncio.sleep(2.0)

    return None


def clean_movie_title(raw_title: str) -> str:
    """Film nomidagi barcha ortiqcha SEO, reklama, qavslar va markdown simvollarni tozalaydi."""
    if not raw_title:
        return ""
    try:
        from scraper.title_cleaner import clean_movie_title_simple
        return clean_movie_title_simple(raw_title)
    except Exception:
        # Fallback
        t = re.sub(r'[*_~`#\[\]\(\)]', '', raw_title)
        t = re.split(r'\s*[|/]\s*', t)[0]
        return re.sub(r'\s+', ' ', t).strip(' -–—:,')


def is_telegram_caption_junk(text: Optional[str]) -> bool:
    """
    Matnda telegram kanallari, botlar yoki post metadata belgilari borligini tekshiradi:
    masalan: @kanal, t.me/, nomi:, tili:, janri:, davlati:, holati:, ko'rishlar, qidirishlar, | 🎬
    """
    if not text or not str(text).strip():
        return False
    t_lower = str(text).lower()
    junk_patterns = [
        r'@[a-zA-Z0-9_]{3,}',
        r't\.me/[a-zA-Z0-9_]+',
        r'nomi\s*:',
        r'tili\s*:',
        r'til\s*:',
        r'janri\s*:',
        r'janr\s*:',
        r'davlati\s*:',
        r'davlat\s*:',
        r'yili\s*:',
        r'yil\s*:',
        r'holati\s*:',
        r'holat\s*:',
        r'kino\s*kodi',
        r'film\s*kodi',
        r'kod\s*:',
        r'ko\'?rishlar\s*soni',
        r'qidirishlar\s*soni',
        r'yuklangan\s*:',
        r'ovoz\s*beruvchilar\s*:',
        r'barcha\s*qismlar',
        r'premyera\s*!'
    ]
    matches = 0
    for p in junk_patterns:
        if re.search(p, t_lower):
            matches += 1
            if matches >= 2:
                return True

    # Telegram havolalari yoki kanallari
    if '@' in t_lower or 't.me/' in t_lower or 'kino kodi' in t_lower or "ko'rishlar soni" in t_lower or "qidirishlar soni" in t_lower:
        return True
    return False


def clean_synopsis_text(raw_text: Optional[str], fallback_title: str = "", media_type: str = "movie") -> str:
    """
    Telegram botlaridagi barcha ortiqcha axlatlarni tozalaydi:
    - Emojilar va sarlavhalar (🎬, ➖➖, Davlat:, Til:, IMDb:, Janr:, Sifat:, Kino kodi:, Bot orqali:)
    - Pastki tugma va menyu yozuvlari (1-fasl qismni tanlang, Sifatni tanlang, t.me/, kanalimiz)
    - Ruscha takroriy matnlar (Uzbek matnidan keyin ruscha kelgan qismlarni qirqib tashlaydi)
    - Markdown simvollari (**, __, `, ~)
    - Pipe yoki chiziqlar bilan ajratilgan metadata qatorlari (| Nomi: ..., | Tili: ...)
    Natijada faqat sof o'zbek tilidagi chiroyli tavsif qoladi.
    """
    if not raw_text or not str(raw_text).strip():
        return f"🍿 {fallback_title} {'seriali' if media_type == 'series' else 'kinofilmi'} o'zbek tilida."

    raw_str = str(raw_text).strip()
    lines = raw_str.split("\n")
    cleaned_lines = []
    
    header_keywords = [
        "davlat:", "davlati:", "til:", "tili:", "yil:", "yili:", "imdb:", "janr:", "janri:",
        "sifat:", "sifati:", "davomiyligi:", "kino kodi:", "film kodi:", "kod:", "bot orqali",
        "premyera!", "premyera", "yuklangan:", "ovoz beruvchilar:", "format:", "barcha qismlar",
        "rejissyor:", "holati:", "holat:", "ko'rishlar soni:", "ko'rishlar soni", "korishlar soni:",
        "qidirishlar soni:", "qidirishlar soni"
    ]
    footer_keywords = [
        "qismni tanlang", "sifatni tanlang", "kino videosi", "yuklanmoqda",
        "kanalimiz", "botimiz", "do'stlarga ulashing", "t.me/", "fasl", "qism", "@"
    ]

    for line in lines:
        l_str = line.strip()
        if not l_str:
            continue
        
        # Ajratuvchi chiziqlar (➖➖, – –, ---, ===)
        if re.search(r'[\u2796\u2500\u2014\u2013\-_*=]{3,}', l_str):
            continue

        # Agar satrda bir nechta '|' yoki '│' bo'lsa, ularni qismlarga bo'lib tekshiramiz
        if '|' in l_str or '│' in l_str:
            parts = re.split(r'[|│]', l_str)
            clean_parts = []
            for p in parts:
                p_clean = p.strip()
                if not p_clean:
                    continue
                p_lower = p_clean.lower()
                if any(p_lower.startswith(emoji) for emoji in ["🎬", "🌐", "🎙", "📅", "⭐", "🎭", "⏱", "🆔", "📥", "📺", "📀", "💿", "🗣", "🎞", "🖥", "🔥", "👇", "👉", "⬇️", "🌍", "🍿", "🖊", "📍", "👁", "🔍"]):
                    continue
                if any(hk in p_lower for hk in header_keywords):
                    continue
                if any(fk in p_lower for fk in footer_keywords):
                    continue
                clean_parts.append(p_clean)
            if not clean_parts:
                continue
            l_str = " ".join(clean_parts)

        # Sarlavha yoki ost-sarlavha qatorlari (__Original Title__, **Title**)
        if re.match(r'^(__|\*\*).+(__|\*\*)$', l_str) and len(l_str) < 60:
            continue
        
        lower = l_str.lower()
        if any(lower.startswith(emoji) for emoji in ["🎬", "🌐", "🎙", "📅", "⭐", "🎭", "⏱", "🆔", "📥", "📺", "📀", "💿", "🗣", "🎞", "🖥", "🔥", "👇", "👉", "⬇️", "🌍", "🍿", "🖊", "📍", "👁", "🔍"]):
            continue
        if any(hk in lower for hk in header_keywords if len(lower) < 120):
            continue
        if any(fk in lower for fk in footer_keywords if len(lower) < 120):
            continue

        cleaned_lines.append(l_str)

    synopsis = " ".join(cleaned_lines).strip()
    synopsis = re.sub(r'[*_~`#|│]', '', synopsis)

    # Parenthetical kirill izohlarini tozalash va faqat haqiqiy ruscha takror blokini ajratish
    synopsis = re.sub(r'\(\s*[А-Яа-яЁё0-9\s,.\-:]+\s*\)', '', synopsis)
    synopsis = re.sub(r'\[\s*[А-Яа-яЁё0-9\s,.\-:]+\s*\]', '', synopsis)
    cyrillic_match = re.search(r'([А-Яа-яЁё]{4,})', synopsis)
    if cyrillic_match:
        start_pos = cyrillic_match.start()
        tail = synopsis[start_pos:]
        tail_latin = len(re.findall(r'[A-Za-z]', tail))
        tail_cyr = len(re.findall(r'[А-Яа-яЁё]', tail))
        latin_prefix = synopsis[:start_pos].strip()
        if len(latin_prefix) > 30 and tail_cyr >= 12 and tail_latin < 25:
            synopsis = latin_prefix.rstrip(' .–—,;:') + "."
        else:
            synopsis = re.sub(r'\b[А-Яа-яЁё]+\b', '', synopsis)

    synopsis = re.sub(r'\s+', ' ', synopsis).strip()
    if len(synopsis) < 25 or is_telegram_caption_junk(synopsis):
        return f"🍿 {fallback_title} {'seriali' if media_type == 'series' else 'kinofilmi'} o'zbek tilida."

    return synopsis


def normalize_title_tokens(t: Optional[str]) -> set:
    if not t:
        return set()
    t = t.lower()
    t = re.sub(r'[^\w\s]', ' ', t)
    stop_words = {'the', 'a', 'an', 'and', 'of', 'in', 'on', 'at', 'to', 'for', 'va', 'kino', 'film', 'uzbek', 'tilida', 'hd', 'rus'}
    return {w for w in t.split() if len(w) >= 2 and w not in stop_words}

def latin_to_cyrillic(text: Optional[str]) -> str:
    """O'zbekcha/ruscha lotin matnni kirillga o'giradi (TMDb ru-RU qidiruvi uchun)."""
    if not text:
        return ""
    table = {
        'sh': 'ш', 'ch': 'ч', 'yo': 'ё', 'yu': 'ю', 'ya': 'я', 'ye': 'е', 'oʻ': 'ў', "o'": 'ў', "o`": 'ў', "gʻ": 'ғ', "g'": 'ғ',
        'a': 'а', 'b': 'б', 'v': 'в', 'g': 'г', 'd': 'д', 'e': 'е', 'z': 'з', 'i': 'и',
        'j': 'ж', 'k': 'к', 'l': 'л', 'm': 'м', 'n': 'н', 'o': 'о', 'p': 'п', 'r': 'р',
        's': 'с', 't': 'т', 'u': 'у', 'f': 'ф', 'x': 'х', 'y': 'й', 'q': 'қ', 'h': 'ҳ',
        'ts': 'ц'
    }
    t = text.lower()
    for k, v in table.items():
        t = t.replace(k, v)
    return t


def score_tmdb_candidate(
    candidate: Dict[str, Any],
    query: str,
    target_year: Optional[int] = None,
    expected_original_title: Optional[str] = None,
    media_type: Optional[str] = None,
    source: Optional[str] = None,
    expected_en_title: Optional[str] = None,
    expected_ru_title: Optional[str] = None,
    target_duration_sec: Optional[int] = None,
) -> float:
    """
    TMDb nomzodini baholaydi (yuqori ball = aniq moslik).
    Posteri bor, yili mos kelgan va nomi to'liq tushgan filmlar ustunlikka ega bo'ladi.
    """
    cand_title = candidate.get("title") or candidate.get("name") or ""
    cand_title_en = candidate.get("title_en") or ""
    cand_orig = candidate.get("original_title") or candidate.get("original_name") or ""
    cand_year = candidate.get("release_year") or candidate.get("year")
    poster_url = candidate.get("poster_url")
    cand_ctype = str(candidate.get("content_type") or "").lower().strip()

    # 0. Media turi mosligi: Agar serial/dorama/anime qidirilayotgan bo'lsa-yu, nomzod 'movie' bo'lsa — keskin jazo!
    if media_type in ("series", "dorama", "anime") and cand_ctype == "movie":
        return -150.0

    # 1. Yil tekshiruvi: Agar target_year berilgan bo'lsa va farq > 3 yil bo'lsa (masalan 1999 vs 2023) -> rad etish!
    if target_year and cand_year:
        try:
            diff = abs(int(cand_year) - int(target_year))
            if diff > 5:
                return -50.0
            if diff > 2 and not (expected_original_title or expected_en_title or expected_ru_title):
                return -1.0
        except (ValueError, TypeError):
            pass

    # 2. Sarlavha o'xshashligi (query + original + en + ru)
    query_tokens = normalize_title_tokens(query)
    orig_tokens = normalize_title_tokens(expected_original_title)
    en_tokens = normalize_title_tokens(expected_en_title)
    ru_tokens = normalize_title_tokens(expected_ru_title)
    cand_tokens = normalize_title_tokens(cand_title) | normalize_title_tokens(cand_orig) | normalize_title_tokens(cand_title_en)

    if not cand_tokens and not (cand_title or cand_orig or cand_title_en):
        return -1.0

    match_found = False
    title_overlap = 0.0
    for target_set in [orig_tokens, en_tokens, ru_tokens, query_tokens]:
        if not target_set or not cand_tokens:
            continue
        overlap = target_set.intersection(cand_tokens)
        ratio = len(overlap) / len(target_set)
        dice_ratio = (2.0 * len(overlap)) / (len(target_set) + len(cand_tokens)) if (len(target_set) + len(cand_tokens)) > 0 else 0.0
        if ratio >= 0.4 and dice_ratio >= 0.38:
            match_found = True
            title_overlap = max(title_overlap, 0.5 * ratio + 0.5 * dice_ratio)

    # Substring / exact slug tekshiruvi (xavfsiz taqqoslash)
    q_clean = re.sub(r'[^\w]', '', query.lower())
    orig_clean = re.sub(r'[^\w]', '', (expected_original_title or '').lower())
    en_clean = re.sub(r'[^\w]', '', (expected_en_title or '').lower())
    ru_clean = re.sub(r'[^\w]', '', (expected_ru_title or '').lower())
    c_clean = re.sub(r'[^\w]', '', cand_title.lower())
    ce_clean = re.sub(r'[^\w]', '', cand_title_en.lower())
    co_clean = re.sub(r'[^\w]', '', cand_orig.lower())

    for t in [q_clean, orig_clean, en_clean, ru_clean]:
        if len(t) >= 2:
            for cand in [c_clean, ce_clean, co_clean]:
                if not cand or len(cand) < 2:
                    continue
                if t == cand:
                    match_found = True
                    title_overlap = max(title_overlap, 1.0)
                elif len(t) >= 4 and len(cand) >= 4 and (t in cand or cand in t) and (min(len(t), len(cand)) / max(len(t), len(cand)) >= 0.70):
                    match_found = True
                    title_overlap = max(title_overlap, 0.8)

    # Agar nomzod Kanji/Hangul/Kirill bo'lsa va expected_original_title / expected_ru_title bilan mos tushsa
    if not match_found:
        for exp_str in [expected_original_title, expected_ru_title]:
            if exp_str and exp_str.strip():
                exp_low = exp_str.strip().lower()
                if exp_low in (cand_title + " " + cand_orig).lower():
                    match_found = True
                    title_overlap = max(title_overlap, 0.9)
                    break

    if not match_found:
        return -1.0

    # Asosiy ball
    score = title_overlap * 50.0

    # Poster tekshiruvi: posteri bor nomzodlarga katta bonus, posteri yo'q nomzodlarga jazo
    if poster_url:
        score += 30.0
    else:
        score -= 40.0

    # Yil balli
    if target_year and cand_year:
        try:
            diff = abs(int(cand_year) - int(target_year))
            if diff == 0:
                score += 30.0
            elif diff == 1:
                score += 15.0
            elif diff == 2:
                score += 5.0
            elif diff > 2 and expected_original_title:
                score -= 10.0
        except (ValueError, TypeError):

            pass
    elif target_year and not cand_year:
        score -= 15.0

    # Original nomning to'liq mos kelishi
    if expected_original_title and cand_orig:
        if expected_original_title.strip().lower() == cand_orig.strip().lower():
            score += 40.0

    # Reyting, ovoz soni va mashhurlik bonusi (kam ovozli 2025/2026 homonimlarni cheklash)
    vote_avg = float(candidate.get("vote_average") or 0.0)
    has_vc = "vote_count" in candidate and candidate.get("vote_count") is not None
    vote_count = int(candidate.get("vote_count") or 0)
    popularity = float(candidate.get("popularity") or 0.0)
    if has_vc:
        score += min(vote_avg, 10.0) if vote_count >= 20 else min(vote_avg, 10.0) * 0.25
        score += min(math.log10(vote_count + 1) * 7.5, 30.0)
        score += min(popularity * 0.25, 10.0)
        if not target_year and vote_count < 15:
            score -= 20.0
    else:
        score += min(vote_avg, 10.0)

    # 4. Janr mosligi (Anime / Animatsiya filtri)
    cand_genre_ids = candidate.get("genre_ids") or []
    is_anime_source = (source in ("anitoob", "animeelar")) or (media_type in ("anime", "multfilm")) or any(w in query.lower() for w in ["anime", "multfilm", "animatsiya"])
    if is_anime_source:
        if 16 in cand_genre_ids:
            score += 40.0
        else:
            # Agar anime manbasi yoki anime qidiruvi bo'lsa va TMDb nomzodi animatsiya (16) bo'lmasa, uni darhol rad etamiz
            return -200.0
    elif media_type == "dorama" and 16 in cand_genre_ids:
        # Doramalar hech qachon Animation (16) anime/multfilmiga ulanmasligi shart
        return -200.0

    # 5. Keraksiz / Fan-edit / Konsert / Nostandart nusxalarni rad etish
    cand_name = (candidate.get("title") or candidate.get("name") or "").lower()
    junk_keywords = [
        "ocean cut", "fan edit", "fan-edit", "abridged", "recap",
        "☆live", "live day", "live concert", "concert tour", "making of", "behind the scenes",
    ]
    q_and_exp = f"{query} {expected_original_title or ''}".lower()
    for jk in junk_keywords:
        if jk in cand_name and jk not in q_and_exp:
            return -200.0

    # 6. Davomiylik nomutanosibligi: to'liq metraj film (>80m) uchun qisqa metraj (<40m) nomzodiga jazo
    cand_runtime = candidate.get("runtime")
    if target_duration_sec and cand_runtime:
        try:
            rt_min = int(cand_runtime)
            if target_duration_sec >= 4800 and 0 < rt_min < 40:
                score -= 80.0
        except (ValueError, TypeError):
            pass

    return score


ADULT_PATTERNS = [
    r'\b18\+\b',
    r'\+18\b',
    r'🔞',
    r'\[18\+\]',
    r'\(18\+\)',
    r'\br18\b',
    r'\br-18\b',
    r'\bnc-17\b',
    r'\btv-ma\b',
    r'eroti[kc]',
    r'эротик',
    r'hentai',
    r'hentay',
    r'хентай',
    r'xentai',
    r'ecchi',
    r'etchi',
    r'ekki',
    r'этти',
    r'kattalar\s+uchun',
    r'faqat\s+kattalar',
    r'\bkattalar\b',
    r'\bporn',
    r'порно',
    r'jinsi[y]?\s+aloqa',
    r'\bseks\b',
    r'\bsex\b',
    r'zo\'?rlangan',
    r'zorlangan',
    r'extirosli',
    r'ehtirosli',
    r'18\s+yosh',
    r'yosh\s+chegarasi\s*[:\s]*18',
    r'yosh\s+toifasi\s*[:\s]*18',
    r'high\s+school\s+dxd',
    r'yuqori\s+maktab\s+dxd',
    r'\bdxd\b',
    r'futoku\s+no\s+guild',
    r'axloqsiz\s+gildiya',
    r'kangoku\s+gakuen',
    r'prison\s+school',
    r'qamoqxona\s+maktabi',
    r'chuhai\s+lips',
    r'maktabdagi\s+shifokor\s+biz\s+bilan',
    r'opamni\s+dugonalari\s+bilan',
    r'kuryer\s+bilan\s+jinsi',
    r'saunadagi\s+qizlar',
    r'chiroyli\s+va\s+extirosli',
    r'redo\s+of\s+healer',
    r'yosuga\s+no\s+sora',
    r'aki\s+sora',
    r'kiss\s+x\s+sis',
]


def check_adult_content(
    raw_title: str = "",
    clean_title: str = "",
    original_title: Optional[str] = "",
    genres: Optional[str] = "",
    caption: Optional[str] = "",
    description: Optional[str] = "",
    tmdb_adult: bool = False,
    ai_is_18: bool = False
) -> bool:
    """18+ (kattalar uchun) kontentni har tomonlama va chuqur aniqlaydi."""
    if tmdb_adult or ai_is_18:
        return True
    text_to_check = f"{raw_title} {clean_title} {original_title or ''} {genres or ''} {caption or ''} {description or ''}".lower()
    for p in ADULT_PATTERNS:
        if re.search(p, text_to_check, re.IGNORECASE):
            return True
    return False


def is_canon_explicit_tmdb_match(explicit_tmdb_id: int | None, query_title: str | None) -> bool:
    """Return True when an explicit canon TMDb ID matches the Uzbek/English canon title or alias."""
    if not explicit_tmdb_id or not query_title:
        return False
    from app.core.franchise_canon import find_canon_match

    by_id = find_canon_match(int(explicit_tmdb_id), None)
    if not by_id:
        return False
    _, item = by_id
    def _norm(val: str) -> str:
        return (val or "").lower().replace("‘", "'").replace("’", "'").replace("ʻ", "'").replace("`", "'").strip()
    q_norm = _norm(query_title)
    candidates = [_norm(item.get("title_en", "")), _norm(item.get("title_uz", ""))] + [_norm(a) for a in item.get("aliases", [])]
    return any(c and (c == q_norm or c in q_norm or q_norm in c) for c in candidates)


async def enrich_movie_smart(
    raw_title: str,
    year: Optional[int] = None,
    source_poster: Optional[str] = None,
    source_desc: Optional[str] = None,
    source_genres: Optional[str] = None,
    caption: Optional[str] = None,
    media_type: str = "movie",
    item_url: Optional[str] = None,
    original_title: Optional[str] = None,
    source: Optional[str] = None,
    **kwargs: Any
) -> Dict[str, Any]:
    """
    AI (Gemini) + TMDb orqali film/serialni to'liq ma'lumotlar, poster, treyler,
    rejissyor, aktyorlar va kategoriyalar bilan to'ldirish.
    Xatolik va begona kinolarga almashtirilib ketishining oldi olingan.
    """
    if not source:
        source = kwargs.get("source")
        if not source and item_url:
            if "anitoob" in item_url.lower():
                source = "anitoob"
            elif "animeelar" in item_url.lower():
                source = "animeelar"

    clean_title = clean_movie_title(raw_title)

    # Normalize source_poster URL - AniToob img_proxy linklari ishlamaydi (HTML 340KB qaytaradi)
    if source_poster and source_poster.startswith("/"):
        source_poster = f"https://asilmedia.org{source_poster}"
    if source_poster and not source_poster.startswith("http"):
        source_poster = None
    if source_poster and ("img_proxy=" in source_poster or "anitoobtv.uz" in source_poster):
        source_poster = None

    detected_type = "series" if (media_type in ("series", "dorama") or any(w in raw_title.lower() for w in ["serial", "dorama", "mavsum"])) else "movie"

    # Anime nomini lug'atdan tekshirish (uzunroq kalitlar birinchi tekshiriladi)
    norm_clean = clean_title.lower().strip()
    matched_anime_dict = None
    for a_key in sorted(ANIME_TITLE_MAP.keys(), key=len, reverse=True):
        if a_key == norm_clean or a_key in norm_clean:
            matched_anime_dict = ANIME_TITLE_MAP[a_key]
            break

    # Default description: if source_desc or caption contains full synopsis, clean it!
    clean_default_desc = ""
    if source_desc and len(source_desc.strip()) > 30:
        clean_default_desc = clean_synopsis_text(source_desc, clean_title, detected_type)
    elif caption and len(caption.strip()) > 30:
        clean_default_desc = clean_synopsis_text(caption, clean_title, detected_type)
    else:
        clean_default_desc = f"🍿 {clean_title} {'seriali' if detected_type == 'series' else 'kinofilmi'} o'zbek tilida."

    metadata: Dict[str, Any] = {
        "title": (matched_anime_dict.get("uz") if (matched_anime_dict and matched_anime_dict.get("uz")) else clean_title or raw_title),
        "original_title": original_title or (matched_anime_dict.get("orig") if matched_anime_dict else None),
        "title_ru": matched_anime_dict.get("ru") if matched_anime_dict else None,
        "title_en": matched_anime_dict.get("en") if matched_anime_dict else None,
        "search_aliases": None,
        "description": clean_default_desc,
        "poster_url": source_poster,
        "trailer_url": None,
        "release_year": year,
        "imdb_rating": None,
        "tmdb_rating": None,
        "tmdb_id": None,
        "genres": source_genres or ("Anime, Serial" if matched_anime_dict else ("Serial" if detected_type == "series" else "Tarjima kino")),
        "cast": None,
        "director": None,
        "runtime": 120,
        "is_18_plus": False,
        "category_ids": [],
        "source_used": "source",
        "media_type": detected_type
    }

    # Kategoriyalar xaritasi
    cat_map = await get_all_categories_map()
    matched_cat_names = set()
    if matched_anime_dict:
        matched_cat_names.add("anime")

    # 1. Gemini (va agar video kadrlari yoki vision_gate berilgan bo'lsa Gemini Vision) orqali kinoni tanib olish
    vision_gate_data: Optional[Dict[str, Any]] = kwargs.get("vision_gate")
    video_frames_b64 = kwargs.get("video_frames_b64") or (vision_gate_data.get("frames_b64") if isinstance(vision_gate_data, dict) else None)
    video_filename = kwargs.get("video_filename") or (vision_gate_data.get("filename") if isinstance(vision_gate_data, dict) else None)

    vg_det_title = None
    vg_orig_title = None
    vg_ru_title = None
    vg_year = None
    if isinstance(vision_gate_data, dict):
        vg_conf = str(vision_gate_data.get("confidence") or "HIGH").upper()
        raw_vg_title = (vision_gate_data.get("detected_title") or "").strip()
        if raw_vg_title and vg_conf in ("HIGH", "MEDIUM") and raw_vg_title.lower() not in ("unknown", "none", "null", "n/a"):
            vg_det_title = raw_vg_title
        vg_orig_title = (vision_gate_data.get("detected_original_title") or "").strip() or None
        vg_ru_title = (vision_gate_data.get("detected_ru_title") or "").strip() or None
        if vision_gate_data.get("detected_year"):
            try:
                vg_year = int(vision_gate_data["detected_year"])
            except (ValueError, TypeError):
                pass
        if vg_year and not year:
            year = vg_year
            metadata["release_year"] = vg_year

    ai_info = await gemini_identify_movie(
        raw_title=vg_det_title or clean_title,
        year_hint=year,
        caption=caption or source_desc,
        media_type=detected_type,
        video_frames_b64=video_frames_b64,
        video_filename=video_filename,
    )
    if ai_info:
        logger.info(f"🤖 Gemini tahlili: '{ai_info.get('search_title_en') or ai_info.get('clean_uz_title')}' ({ai_info.get('release_year')})")
        if ai_info.get("clean_uz_title"):
            clean_ai = ai_info["clean_uz_title"].strip()
            ai_foreign = {
                x.strip().lower()
                for x in (ai_info.get("original_title"), ai_info.get("search_title_en"), cyrillic_to_latin(ai_info.get("search_title_ru") or ""))
                if x and x.strip()
            }
            donor_is_latin = bool(clean_title) and not any(("\u0400" <= ch <= "\u04FF") or ("\u4E00" <= ch <= "\u9FFF") for ch in clean_title)
            if clean_ai and not (matched_anime_dict and matched_anime_dict.get("uz")):
                if not (donor_is_latin and clean_ai.lower() in ai_foreign and clean_title.lower() not in ai_foreign):
                    metadata["title"] = clean_ai
        if ai_info.get("original_title"):
            metadata["original_title"] = ai_info["original_title"]
        if ai_info.get("search_title_ru") and not metadata.get("title_ru"):
            metadata["title_ru"] = ai_info["search_title_ru"]
        if ai_info.get("search_title_en") and not metadata.get("title_en"):
            metadata["title_en"] = ai_info["search_title_en"]
        if ai_info.get("release_year") and not year:
            metadata["release_year"] = ai_info["release_year"]
        if ai_info.get("description") and len(ai_info["description"].strip()) > 20:
            cleaned_ai_desc = clean_synopsis_text(ai_info["description"], clean_title, detected_type)
            if cleaned_ai_desc and not cleaned_ai_desc.startswith("🍿"):
                metadata["description"] = cleaned_ai_desc
        if ai_info.get("genres"):
            metadata["genres"] = ", ".join(ai_info["genres"])
            for g in ai_info["genres"]:
                matched_cat_names.add(g.strip().lower())
        if ai_info.get("director"):
            metadata["director"] = ai_info["director"]
        if ai_info.get("cast"):
            metadata["cast"] = ai_info["cast"]
        if ai_info.get("runtime"):
            metadata["runtime"] = ai_info["runtime"]
        if ai_info.get("imdb_rating"):
            metadata["imdb_rating"] = float(ai_info["imdb_rating"])
        if ai_info.get("media_type"):
            metadata["media_type"] = "series" if "series" in ai_info["media_type"] or "tv" in ai_info["media_type"] else "movie"

    # 2. TMDb qidiruv ro'yxatini shakllantirish
    default_tmdb_type = "tv" if metadata["media_type"] == "series" else "movie"
    search_queries = []
    for vg_q in [vg_orig_title, vg_det_title, vg_ru_title]:
        if vg_q and (vg_q, default_tmdb_type) not in search_queries:
            search_queries.append((vg_q, default_tmdb_type))
    if original_title and (original_title, default_tmdb_type) not in search_queries:
        search_queries.append((original_title, default_tmdb_type))
    if matched_anime_dict:
        if matched_anime_dict.get("orig"):
            search_queries.append((matched_anime_dict["orig"], default_tmdb_type))
        if matched_anime_dict.get("en"):
            search_queries.append((matched_anime_dict["en"], default_tmdb_type))
        if matched_anime_dict.get("ru"):
            search_queries.append((matched_anime_dict["ru"], default_tmdb_type))

    if ai_info and ai_info.get("original_title") and (ai_info["original_title"], default_tmdb_type) not in search_queries:
        search_queries.append((ai_info["original_title"], default_tmdb_type))
    if ai_info and ai_info.get("search_title_en") and (ai_info["search_title_en"], default_tmdb_type) not in search_queries:
        search_queries.append((ai_info["search_title_en"], default_tmdb_type))
    if ai_info and ai_info.get("search_title_ru") and (ai_info["search_title_ru"], default_tmdb_type) not in search_queries:
        search_queries.append((ai_info["search_title_ru"], default_tmdb_type))
    if clean_title not in [q[0] for q in search_queries]:
        search_queries.append((clean_title, default_tmdb_type))

    # Ruscha/O'zbekcha kirillcha transliteratsiyasini ham qo'shamiz (masalan "Adrenalin" -> "адреналин")
    cyr_clean = latin_to_cyrillic(clean_title)
    if cyr_clean and cyr_clean not in [q[0] for q in search_queries]:
        search_queries.append((cyr_clean, default_tmdb_type))

    # Smart Subtitle and Variant generator for TMDb:
    # 1. Qism/subtitle ajratuvchilarni qirqish (Masalan: "Lara Kroft 2: Hayot beshigi" -> "Lara Kroft 2")
    sub_parts = re.split(r"\s+[:\-\–\—\/]\s+|:\s*", clean_title)
    if len(sub_parts) > 1:
        base_part = sub_parts[0].strip()
        if base_part and len(base_part) >= 4 and base_part not in [q[0] for q in search_queries]:
            search_queries.append((base_part, default_tmdb_type))
        sub_words = sub_parts[1].strip().split()
        if sub_words:
            comb = f"{base_part} {sub_words[0]}".strip()
            if comb and len(comb) >= 4 and comb not in [q[0] for q in search_queries]:
                search_queries.append((comb, default_tmdb_type))

    # 2. O'zbekcha-Lotin yozilishidan xalqaro inglizcha nomga fonetik transliteratsiya
    # Masalan: Kroft -> Croft, Kler -> Claire, Jon -> John
    expanded_queries = []
    for q_text, q_type in list(search_queries):
        translit_t = q_text
        translit_t = re.sub(r"\bKroft\b", "Croft", translit_t, flags=re.IGNORECASE)
        translit_t = re.sub(r"\bKler\b", "Claire", translit_t, flags=re.IGNORECASE)
        translit_t = re.sub(r"\bMaykl\b", "Michael", translit_t, flags=re.IGNORECASE)
        translit_t = re.sub(r"\bJon\b", "John", translit_t, flags=re.IGNORECASE)
        if translit_t != q_text and translit_t not in [q[0] for q in search_queries]:
            expanded_queries.append((translit_t, q_type))
    search_queries.extend(expanded_queries)

    matched_tmdb = None
    best_score = 0.0
    target_year = metadata["release_year"] or year
    expected_orig = vg_orig_title or (ai_info.get("original_title") if ai_info else None) or (matched_anime_dict.get("orig") if matched_anime_dict else None)
    expected_en = vg_det_title or (ai_info.get("search_title_en") if ai_info else None) or (matched_anime_dict.get("en") if matched_anime_dict else None)
    expected_ru = vg_ru_title or (ai_info.get("search_title_ru") if ai_info else None) or (matched_anime_dict.get("ru") if matched_anime_dict else None)

    # Agar aniq TMDB ID berilgan bo'lsa, avval uning sarlavhaga mosligini tekshiramiz (ko'r-ko'rona ishonmaymiz)
    explicit_tmdb_id = kwargs.get("tmdb_id")
    if explicit_tmdb_id:
        try:
            exp_details = await tmdb_client.get_details(int(explicit_tmdb_id), kind=default_tmdb_type)
            if exp_details:
                exp_cand = {
                    "id": int(explicit_tmdb_id),
                    "title": exp_details.get("title") or "",
                    "original_title": exp_details.get("original_title") or "",
                    "release_year": exp_details.get("release_year"),
                    "poster_url": exp_details.get("poster_url"),
                    "content_type": default_tmdb_type
                }
                exp_score = score_tmdb_candidate(
                    candidate=exp_cand,
                    query=clean_title or raw_title,
                    target_year=target_year,
                    expected_original_title=expected_orig,
                    expected_en_title=expected_en,
                    expected_ru_title=expected_ru,
                    media_type=media_type,
                    source=source
                )
                if exp_score >= 35.0 or is_canon_explicit_tmdb_match(int(explicit_tmdb_id), clean_title or raw_title):
                    matched_tmdb = exp_cand
                    best_score = max(exp_score, 85.0)
                else:
                    logger.warning(
                        f"⚠️ Navbatdagi TMDb ID ({explicit_tmdb_id}: '{exp_details.get('title')}') "
                        f"'{clean_title}' ga mos kelmadi (score={exp_score}). Qayta qidiriladi!"
                    )
        except Exception as exp_err:
            logger.warning(f"Explicit TMDb check error: {exp_err}")
    elif matched_anime_dict and matched_anime_dict.get("tmdb_id"):
        matched_tmdb = {
            "id": matched_anime_dict["tmdb_id"],
            "content_type": matched_anime_dict.get("type", default_tmdb_type)
        }
        best_score = 100.0

    # Avval asosiy ctype (masalan serial uchun faqat tv) orqali barcha qidiruvlarni tekshiramiz
    for query, ctype in search_queries:
        if not query or len(query.strip()) < 2:
            continue
        try:
            results = await tmdb_client.search(query=query, content_type=ctype)
            if results:
                for res in results:
                    score = score_tmdb_candidate(
                        candidate=res,
                        query=query,
                        target_year=target_year,
                        expected_original_title=expected_orig,
                        expected_en_title=expected_en,
                        expected_ru_title=expected_ru,
                        media_type=media_type,
                        source=source,
                        target_duration_sec=kwargs.get("target_duration_sec"),
                    )
                    if score > best_score:
                        best_score = score
                        matched_tmdb = res
                        if score >= 130.0:
                            break
        except Exception as e:
            logger.warning(f"TMDb search error query '{query}' ({ctype}): {e}")
        if best_score >= 130.0:
            break

    # Faqat mos natija topilmagan bo'lsagina muqobil turdan qidiramiz
    # Serial / Anime seriallar uchun film (movie) muqobil qidiruvi qilinmaydi (ziddiyatni oldini olish)
    allow_alt_movie = not (default_tmdb_type == "tv" or media_type in ("series", "anime", "dorama"))
    if (not matched_tmdb or best_score < 60.0) and allow_alt_movie:
        for query, ctype in search_queries:
            alt_type = "movie" if ctype == "tv" else "tv"
            try:
                results = await tmdb_client.search(query=query, content_type=alt_type)
                if results:
                    for res in results:
                        score = score_tmdb_candidate(
                            candidate=res,
                            query=query,
                            target_year=target_year,
                            expected_original_title=expected_orig,
                            expected_en_title=expected_en,
                            expected_ru_title=expected_ru,
                            media_type=media_type
                        )
                        if score > best_score:
                            best_score = score
                            matched_tmdb = res
                            if score >= 130.0:
                                break
            except Exception as e:
                logger.warning(f"TMDb alt search error query '{query}' ({alt_type}): {e}")
            if best_score >= 130.0:
                break

    # 3. TMDb tafsilotlarini yuklash (Faqatgina ball yuqori va mos kelgandagina!)
    details = None
    if matched_tmdb and matched_tmdb.get("id") and best_score >= 50.0:
        tmdb_id = matched_tmdb["id"]
        tmdb_type = matched_tmdb.get("content_type", "movie")
        try:
            details = await tmdb_client.get_details(tmdb_id=tmdb_id, content_type=tmdb_type)
            if details:
                if details.get("adult"):
                    matched_tmdb["adult"] = True
                metadata["tmdb_id"] = tmdb_id
                metadata["tmdb_content_type"] = tmdb_type
                if "vote_count" in matched_tmdb and matched_tmdb.get("vote_count") is not None:
                    metadata["tmdb_vote_count"] = int(matched_tmdb["vote_count"])
                if details.get("seasons"):
                    metadata["tmdb_seasons"] = details["seasons"]
                if details.get("tmdb_status"):
                    metadata["tmdb_status"] = details["tmdb_status"]
                if "in_production" in details:
                    metadata["in_production"] = bool(details.get("in_production"))
                if details.get("last_air_date"):
                    metadata["last_air_date"] = details["last_air_date"]
                if details.get("first_air_date"):
                    metadata["first_air_date"] = details["first_air_date"]
                # TMDb posteri faqat mavjud bo'lsa olinadi, lekin source_poster bor bo'lsa uni yo'qotmaymiz
                if details.get("poster_url"):
                    metadata["poster_url"] = details["poster_url"]
                metadata["trailer_url"] = details.get("trailer_url") or metadata["trailer_url"]
                metadata["release_year"] = details.get("release_year") or metadata["release_year"]
                metadata["runtime"] = details.get("runtime") or metadata["runtime"]
                metadata["tmdb_rating"] = details.get("tmdb_rating") or (round(details["vote_average"], 1) if details.get("vote_average") else None)
                if details.get("imdb_rating"):
                    metadata["imdb_rating"] = details["imdb_rating"]
                elif details.get("vote_average"):
                    metadata["imdb_rating"] = round(details["vote_average"], 1)
                elif metadata.get("tmdb_rating"):
                    metadata["imdb_rating"] = metadata["tmdb_rating"]

                if details.get("director") and not metadata["director"]:
                    metadata["director"] = details["director"]
                if details.get("cast") and not metadata["cast"]:
                    metadata["cast"] = details["cast"]

                # Sarlavhani xalqaro yoki rasmiy nomga moslashtirish
                tmdb_ru_title = (details.get("title") or "").strip()
                tmdb_en_title = (details.get("title_en") or "").strip()
                if tmdb_ru_title and (not metadata.get("title_ru") or any("\u0400" <= ch <= "\u04FF" for ch in tmdb_ru_title)):
                    metadata["title_ru"] = tmdb_ru_title
                if tmdb_en_title:
                    metadata["title_en"] = tmdb_en_title
                tmdb_orig_title = details.get("original_title")
                if tmdb_orig_title:
                    metadata["original_title"] = tmdb_orig_title
                    if matched_anime_dict and matched_anime_dict.get("uz"):
                        metadata["title"] = matched_anime_dict["uz"]
                    else:
                        try:
                            canon_t, canon_ok = await translator_service.translate_title_to_uzbek(
                                title=details.get("title") or clean_title,
                                original_title=tmdb_orig_title,
                                en_title=details.get("title_en"),
                                media_type=metadata.get("media_type"),
                                genres=metadata.get("genres"),
                                release_year=metadata.get("release_year"),
                            )
                            picked_t = pick_canonical_uzbek_title(
                                existing_title=metadata.get("title"),
                                translated_title=canon_t,
                                is_translated=canon_ok,
                                tmdb_title=details.get("title"),
                                tmdb_original=tmdb_orig_title,
                                tmdb_en=details.get("title_en"),
                                donor_title=clean_title,
                            )
                            if picked_t:
                                metadata["title"] = picked_t
                        except Exception as t_err:
                            logger.debug(f"Title translation error: {t_err}")

                # Janrlar va TMDb asl til/janr ID lari
                raw_genres = details.get("genres_raw", [])
                metadata["tmdb_genre_ids"] = [
                    g.get("id") for g in raw_genres if isinstance(g, dict) and g.get("id") is not None
                ]
                if details.get("original_language"):
                    metadata["original_language"] = str(details["original_language"]).strip().lower()
                tmdb_uz_genres = map_tmdb_genres(raw_genres)
                if tmdb_uz_genres:
                    metadata["genres"] = ", ".join(tmdb_uz_genres)
                    matched_cat_names = set(g.strip().lower() for g in tmdb_uz_genres)

                # Tavsifni o'zbekchaga tarjima qilish (agar TMDb tavsifi mavjud bo'lsa)
                raw_overview = details.get("overview") or ""
                curr_desc = metadata.get("description") or ""
                has_corrupted_words = any(w in curr_desc.lower() for w in [
                    "bilinçaltı", "filmin", "hakkında", "için", "özet", "qazib olish san'ati"
                ])
                needs_trans = (
                    not curr_desc
                    or len(curr_desc) < 60
                    or curr_desc.startswith("🍿")
                    or is_telegram_caption_junk(curr_desc)
                    or has_corrupted_words
                    or (raw_overview and len(raw_overview) > 50)
                )
                if raw_overview and needs_trans:
                    trans_desc, trans_ok = await translator_service.translate_to_uzbek(raw_overview)
                    if trans_ok and trans_desc and not re.search(r'[А-Яа-яЁё]{4,}', trans_desc):
                        clean_trans = clean_synopsis_text(trans_desc, metadata.get("title") or clean_title, detected_type)
                        if clean_trans and not clean_trans.startswith("🍿") and not re.search(r'[А-Яа-яЁё]{4,}', clean_trans):
                            metadata["description"] = clean_trans
                    elif details.get("overview_en"):
                        en_desc, en_ok = await translator_service.translate_to_uzbek(details["overview_en"])
                        if en_ok and en_desc and not re.search(r'[А-Яа-яЁё]{4,}', en_desc):
                            clean_en = clean_synopsis_text(en_desc, metadata.get("title") or clean_title, detected_type)
                            if clean_en and not clean_en.startswith("🍿"):
                                metadata["description"] = clean_en
                if metadata.get("description") and re.search(r'[А-Яа-яЁё]{4,}', metadata["description"]):
                    metadata["description"] = None

                metadata["source_used"] = "tmdb"
                logger.info(f"✅ TMDb tasdiqlangan ma'lumot berdi (ID: {tmdb_id}, Poster: {metadata['poster_url']})")
        except Exception as e:
            logger.warning(f"TMDb get_details error: {e}")
    else:
        logger.info("ℹ️ TMDb dan to'g'ri keluvchi kino topilmadi.")

    # 4. Strict TMDb Reconciliation & Watermark Verification Gateway
    is_uzmovi_watermarked = False
    if metadata.get("poster_url"):
        p_url = metadata["poster_url"].lower()
        if "uzmovi.net" in p_url or "uzmovi.com" in p_url:
            is_uzmovi_watermarked = True

    metadata["is_watermarked_poster"] = is_uzmovi_watermarked
    if not metadata.get("tmdb_id"):
        metadata["defects"] = metadata.get("defects", [])
        if "missing_tmdb_id" not in metadata["defects"]:
            metadata["defects"].append("missing_tmdb_id")
        if is_uzmovi_watermarked and "unverified_watermarked_poster" not in metadata["defects"]:
            metadata["defects"].append("unverified_watermarked_poster")
            logger.warning(f"⚠️ Shubhali/suv belgili Uzmovi rasmi aniqlandi va TMDb birikmadi: '{clean_title}'.")

    # 4. Agar poster topilmagan bo'lsa va item_url mavjud bo'lsa, saytdagi og:image ni olamiz
    if not metadata["poster_url"] and item_url:
        try:
            async with httpx.AsyncClient(timeout=6.0, follow_redirects=True) as client:
                resp = await client.get(item_url, headers={"User-Agent": "Mozilla/5.0"})
                if resp.status_code == 200:
                    og_m = re.search(r'property=["\']og:image["\']\s+content=["\']([^"\']+)["\']', resp.text)
                    if not og_m:
                        og_m = re.search(r'content=["\']([^"\']+)["\']\s+property=["\']og:image["\']', resp.text)
                    if og_m and og_m.group(1).startswith("http"):
                        metadata["poster_url"] = og_m.group(1)
                        logger.info(f"✅ Saytdan og:image posteri muvaffaqiyatli olindi: {metadata['poster_url']}")
        except Exception as e:
            logger.debug(f"Saytdan og:image olishda xatolik: {e}")

    if matched_anime_dict and matched_anime_dict.get("shikimori_id") and not metadata.get("shikimori_id"):
        metadata["shikimori_id"] = matched_anime_dict["shikimori_id"]

    # 4.1 Shikimori Anime API orqali qidiramiz (poster yoki shikimori_id kerak bo'lsa)
    is_anime_ctx = "anime" in str(metadata.get("genres", "")).lower() or matched_anime_dict or (ai_info and ai_info.get("is_anime")) or (source and source in ("anitoob", "animeelar"))
    if is_anime_ctx and (not metadata.get("shikimori_id") or not metadata.get("poster_url")):
        shikimori_queries = []
        if matched_anime_dict:
            for k in ["orig", "en", "ru"]:
                if matched_anime_dict.get(k) and matched_anime_dict[k] not in shikimori_queries:
                    shikimori_queries.append(matched_anime_dict[k])
        if ai_info:
            for k in ["original_title", "search_title_en", "search_title_ru"]:
                if ai_info.get(k) and ai_info[k] not in shikimori_queries:
                    shikimori_queries.append(ai_info[k])
        if clean_title not in shikimori_queries:
            shikimori_queries.append(clean_title)

        for sq in shikimori_queries:
            if not sq or len(sq.strip()) < 2:
                continue
            try:
                async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                    shiki_url = f"https://shikimori.one/api/animes?search={urllib.parse.quote(sq.strip())}&limit=1"
                    shiki_resp = await client.get(shiki_url, headers={"User-Agent": "Kinochi/1.0"})
                    if shiki_resp.status_code == 200:
                        shiki_data = shiki_resp.json()
                        if shiki_data and isinstance(shiki_data, list) and len(shiki_data) > 0:
                            if not metadata.get("shikimori_id") and shiki_data[0].get("id"):
                                metadata["shikimori_id"] = shiki_data[0]["id"]
                            img_path = shiki_data[0].get("image", {}).get("original")
                            if img_path and not metadata.get("poster_url"):
                                metadata["poster_url"] = f"https://shikimori.one{img_path}"
                            if not metadata.get("original_title"):
                                metadata["original_title"] = shiki_data[0].get("name")
                            logger.info(f"✅ Shikimori ma'lumotlari muvaffaqiyatli topildi ({sq}): ID={metadata.get('shikimori_id')}, Poster={metadata.get('poster_url')}")
                            break
            except Exception as e:
                logger.debug(f"Shikimori search error '{sq}': {e}")

    # Treyler topilmagan bo'lsa, YouTube qidiruv linki
    if not metadata.get("trailer_url") and ai_info and ai_info.get("trailer_query"):
        import urllib.parse
        q = urllib.parse.quote_plus(ai_info["trailer_query"])
        metadata["trailer_url"] = f"https://www.youtube.com/results?search_query={q}"
    if not metadata.get("trailer_url"):
        import urllib.parse
        search_term = metadata.get("original_title") or metadata.get("title") or raw_title
        q = urllib.parse.quote_plus(f"{search_term} official trailer")
        metadata["trailer_url"] = f"https://www.youtube.com/results?search_query={q}"

    # 18+ (kattalar uchun) kontentni har tomonlama aniqlash
    tmdb_adult = bool((details and details.get("adult")) or (matched_tmdb and matched_tmdb.get("adult")))
    ai_is_18 = bool(ai_info.get("is_18_plus")) if ai_info else False
    is_adult = check_adult_content(
        raw_title=raw_title,
        clean_title=clean_title,
        original_title=metadata.get("original_title"),
        genres=metadata.get("genres"),
        caption=caption or source_desc,
        description=metadata.get("description"),
        tmdb_adult=tmdb_adult,
        ai_is_18=ai_is_18
    )

    metadata["is_18_plus"] = is_adult
    if is_adult:
        found_18_cat = False
        for cname in cat_map:
            if "18+" in cname or "18-plus" in cname:
                matched_cat_names.add(cname)
                found_18_cat = True
                break
        cur_genres = metadata.get("genres") or ""
        if "18+" not in cur_genres:
            metadata["genres"] = f"{cur_genres}, 18+" if cur_genres else "18+"
        logger.info(f"🔞 18+ KONTENT ANIQLANDI: '{metadata['title']}' (TMDb={tmdb_adult}, AI={ai_is_18})")

    # Kategoriyalarni ID lar bilan boyitish
    final_cat_ids = []
    for gname in matched_cat_names:
        if gname in cat_map:
            final_cat_ids.append(cat_map[gname])

    # Media type va TMDb janr/tiliga qarab qat'iy toifa izolyatsiyasi
    raw_lower = (raw_title or "").lower()
    meta_genres_lower = (metadata.get("genres") or "").lower()
    tmdb_gids = metadata.get("tmdb_genre_ids") or []
    tmdb_lang = (metadata.get("original_language") or "").strip().lower()
    has_tmdb_anim = 16 in tmdb_gids
    is_asian_anim = has_tmdb_anim and tmdb_lang in ("ja", "zh", "ko")
    is_western_anim = has_tmdb_anim and bool(tmdb_lang) and tmdb_lang not in ("ja", "zh", "ko")

    anime_cat_id = cat_map.get("anime") or 2
    anim_cat_id = cat_map.get("animatsiya") or cat_map.get("animation") or 22

    is_anime_enrich = (
        media_type != "dorama"
        and not (is_western_anim and not matched_anime_dict and "anime" not in raw_lower)
        and (
            media_type == "anime"
            or "anime" in raw_lower
            or "anime" in meta_genres_lower
            or is_asian_anim
            or (source in ("anitoob", "animeelar") and not is_western_anim)
        )
    )
    is_cartoon_enrich = (
        not is_anime_enrich
        and media_type != "dorama"
        and (
            media_type == "multfilm"
            or is_western_anim
            or any(w in raw_lower or w in meta_genres_lower for w in ["animatsiya", "multfilm", "animation"])
        )
    )

    if is_anime_enrich:
        final_cat_ids.append(anime_cat_id)
        while anim_cat_id in final_cat_ids:
            final_cat_ids.remove(anim_cat_id)
    elif is_cartoon_enrich:
        final_cat_ids.append(anim_cat_id)
        while anime_cat_id in final_cat_ids:
            final_cat_ids.remove(anime_cat_id)

    # Doramalar (Koreys va Osiyo jonli serial/filmlari)
    is_dorama = (
        media_type == "dorama"
        or "dorama" in raw_lower
        or "dorama" in meta_genres_lower
        or any(w in raw_lower for w in ["korey", "xitoy"])
        or (tmdb_lang == "ko" and not has_tmdb_anim and detected_type == "series")
    )
    if is_dorama:
        dorama_cat_id = cat_map.get("doramalar") or cat_map.get("dorama") or 40
        final_cat_ids.append(dorama_cat_id)
        if not has_tmdb_anim:
            final_cat_ids = [cid for cid in final_cat_ids if cid not in (anime_cat_id, anim_cat_id)]

    # Turk seriallari / Turk kinolari
    is_turk = tmdb_lang == "tr" or any(w in raw_lower or w in meta_genres_lower for w in ["turk", "turkiya", "turkish"])
    if is_turk:
        if detected_type == "series" or media_type == "series" or "serial" in raw_lower:
            turk_cat_id = cat_map.get("turk seriallari") or cat_map.get("turk-seriallari") or 39
            final_cat_ids.append(turk_cat_id)
        else:
            turk_cat_id = cat_map.get("turk kinolari") or cat_map.get("turk-kinolari") or 38
            final_cat_ids.append(turk_cat_id)

    # Hind kinolari
    is_hind = tmdb_lang == "hi" or any(w in raw_lower or w in meta_genres_lower for w in ["hind", "hindiston", "bollywood", "indian"])
    if is_hind:
        hind_cat_id = cat_map.get("hind kinolari") or cat_map.get("hind-kinolari") or 37
        final_cat_ids.append(hind_cat_id)

    # Tarjima kinolar (umumiy xorijiy film bo'lib, serial/anime/multfilm/dorama bo'lmasa)
    if media_type not in ["series", "anime", "multfilm", "dorama"] and not is_turk and not is_hind and not is_dorama:
        tarjima_cat_id = cat_map.get("tarjima kinolar") or cat_map.get("tarjima-kinolar") or 36
        final_cat_ids.append(tarjima_cat_id)

    if is_adult:
        cat_18_id = cat_map.get("18+") or cat_map.get("18-plus") or 33
        if cat_18_id and cat_18_id not in final_cat_ids:
            final_cat_ids.append(cat_18_id)
    metadata["category_ids"] = list(set(final_cat_ids))

    # Poster URL sini tekshirish va to'liq HTTPS qilib formatlash
    if metadata.get("poster_url"):
        p = str(metadata["poster_url"]).strip()
        if p.startswith("//"):
            metadata["poster_url"] = f"https:{p}"
        elif p.startswith("/"):
            metadata["poster_url"] = f"https://asilmedia.org{p}"

    # Yakuniy tavsifni to'liq tozalash va standartlashtirish
    metadata["description"] = clean_synopsis_text(metadata.get("description", ""), clean_title, detected_type)
    metadata["search_aliases"] = build_search_aliases(
        metadata.get("title"),
        clean_title,
        raw_title,
        original_title,
        metadata.get("original_title"),
        metadata.get("title_ru"),
        metadata.get("title_en"),
        matched_anime_dict.get("uz") if matched_anime_dict else None,
        matched_anime_dict.get("ru") if matched_anime_dict else None,
        matched_anime_dict.get("en") if matched_anime_dict else None,
        ai_info.get("search_title_ru") if ai_info else None,
        ai_info.get("search_title_en") if ai_info else None,
    )

    return metadata


if __name__ == "__main__":
    import asyncio
    async def main():
        res = await enrich_movie_smart(
            raw_title="Deraza qarshisidagi ayol",
            caption="🎬 Deraza qarshisidagi ayol [Primyera O'zbek tilida]\n– – – – – – – – – – – – – – –\n💿 Sifat: mavjud emas\n⭐ IMDb: 0/10\n🗣 Til: O’zbek | 📅 Yil: kiritilmagan\n🎭 Janr: kiritilmagan\n🎞 Film kodi: 15"
        )
        print("\n=== YAKUNIY BOYITILGAN NATIJA ===")
        print(json.dumps(res, indent=2, ensure_ascii=False))

    asyncio.run(main())
