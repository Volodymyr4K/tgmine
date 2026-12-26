"""Сховище подій: класифікація, ідентифікатори цілей, межа доби."""
import json
import unittest
from datetime import datetime, timedelta, timezone

from tests.helpers import GAZ, ROOT, load_script, needs_gazetteer, needs_store
from tgmine import geocode as GC
from tgmine import store as ST


class TestKindNegation(unittest.TestCase):
    """«Ложные фиксации» — це спростування, а не спостереження.

    Правило вимагає заперечення ВПРИТУЛ перед тригером. У корпусі 28 постів зі
    словом «ложн*», але лише 3 — справжні спростування; решта це довгі зведення,
    де слово трапилось мимохідь (відстань до тригера 239-2275 символів проти 1).
    Правило «є заперечення будь-де» зіпсувало б 11 коректно розібраних подій.
    """

    def test_retraction_is_not_a_sighting(self):
        for text in ["Пензенская область / Ложные фиксации",
                     "Владимирская область / Ложные фиксации",
                     "Ковровский район / Владимирская область / Ложные фиксации"]:
            with self.subTest(text=text):
                self.assertEqual(ST.kind_of(text), "інше")

    def test_plain_sighting_still_classified(self):
        self.assertEqual(ST.kind_of("Белгород фиксации БПЛА"), "фіксація")
        self.assertEqual(ST.kind_of("Сбит БПЛА над городом"), "збиття")
        self.assertEqual(ST.kind_of("Тревога по БПЛА"), "тривога")

    def test_distant_negation_does_not_suppress(self):
        """Слово «ложн» за 300 символів від тригера не стосується його."""
        text = ("#Сводка на утро: ночью сбито несколько БПЛА. " + "х" * 300 +
                " ложные сообщения в сети.")
        self.assertEqual(ST.kind_of(text), "збиття")

    def test_later_unnegated_match_still_counts(self):
        """Перший збіг заперечений, далі є справжній — тип чинний."""
        self.assertEqual(ST.kind_of("Ложные фиксации, но были фиксации БПЛА"),
                         "фіксація")


class TestExpectedShootdownIsAWarning(unittest.TestCase):
    """«Приготовиться к сбитию» — попередження, а не збиття (15 жовтня 2026).

    Тексти дослівно зі сховища. До правки всі були точковим `збиття`:
    vrv_radar 87+62, radar_plus_bpla ~60, locatorru 11, lpr1/kupol по 3.
    """

    def test_preparation_is_an_alarm(self):
        for text in ["Таганрог и близлежащие / Ростовская область / "
                     "Приготовиться к сбитию / Меры безопасности",
                     "Кстово / Нижегородская область / Готовность к сбитию / Меры безопасности",
                     "Тула / Щекино / Алексин / Приготовится к сбитиям групп БПЛА.",
                     "Санкт-Петербург / Приготовиться к сбитию / Меры безопасности",
                     "Приготовится еще к сбитиям",
                     "Карачев, Брянская область - соблюдаем меры предосторожности, "
                     "возможно сбитие БПЛА.",
                     "Кстово / Дзержинск / Будут сбития. Отойдите от окон на ближайшие 30 минут."]:
            with self.subTest(text=text):
                self.assertEqual(ST.kind_of(text), "тривога")

    def test_stated_sighting_wins(self):
        """Пост, що каже про фіксації, лишається фіксацією, а не тривогою."""
        self.assertEqual(ST.kind_of("Невинномысск / Ставропольский край / Ещё фиксации "
                                    "БПЛА / Готовность к сбитиям"), "фіксація")

    def test_uncertain_report_stays_a_shootdown(self):
        """«Возможно сбит» — дієприкметник, звіт про минуле, як «возможно были пуски»."""
        for text in ["Возможно сбит авиацией.", "Возможно сбиты. Меры предосторожности."]:
            with self.subTest(text=text):
                self.assertEqual(ST.kind_of(text), "збиття")

    def test_real_shootdown_beside_a_warning(self):
        self.assertEqual(ST.kind_of("Сбит 1 БПЛА. Возможны ещё сбития."), "збиття")

    def test_advice_for_the_case_is_an_alarm(self):
        """«при сбитиях» — порада на випадок збиття (критична перевірка v37)."""
        for text in ["Алексин, Тульская область - соблюдаем меры безопасности при сбитиях.",
                     "Железногорск / Курская область / Займите укрытия / "
                     "При сбитиях, не попадите под осколки",
                     "Керчь и близлежащие / Соблюдайте меры безопасности / При сбитиях БПЛА"]:
            with self.subTest(text=text):
                self.assertEqual(ST.kind_of(text), "тривога")
        self.assertEqual(ST.kind_of("Ещё фиксации БПЛА. Соблюдаем меры безопасности "
                                    "при сбитиях БПЛА."), "фіксація")

    def test_expected_flyover_is_an_alarm(self):
        """«Приготовиться к массовым пролётам», «Ожидаем фиксации» — те саме
        попередження (рецензія v37: 73 крапки-фіксації)."""
        for text in ["Борисоглебский район Воронежской области - приготовится к "
                     "массовым пролётам БПЛА в тыл.",
                     "Севастополь / Ожидаем фиксации с Севера/Северо-Востока/Восток",
                     "Рязанская область - готовность к массовому пролёту БПЛА от "
                     "Тамбовской области.",
                     "Алексин, Тульская область - приготовится к массовым пролётам и "
                     "сбитиям БПЛА.",
                     "Тула / Щёкино / Переодически будут идти сбития.",
                     "Тула / Приготовится к новой волне сбитий."]:
            with self.subTest(text=text):
                self.assertEqual(ST.kind_of(text), "тривога")

    def test_possibly_sighted_is_left_to_the_owner(self):
        """«Возможно фиксации» лишається фіксацією свідомо: у locatorru це
        радше невпевнене спостереження (466 подій), рішення за власником."""
        self.assertEqual(ST.kind_of("Трубчевский район, Брянская область - возможно "
                                    "фиксации чужих БПЛА."), "фіксація")

    def test_purpose_is_not_a_warning(self):
        """«средства для уничтожения» (новина) — не збиття і не тривога."""
        self.assertEqual(ST.kind_of("У НАТО есть необходимые средства для "
                                    "уничтожения российских баз в эксклаве"), "інше")


class TestNegatedSighting(unittest.TestCase):
    """«Больше не фиксируем БПЛА …» — заперечення, а не спостереження.

    Заперечення стоїть у реченні де завгодно, тож NEG_BEFORE (впритул) його не
    бачить. До правки 15 жовтня 2026 такі пости ставали фіксацією або
    збиттям: radar_plus_bpla ~30, по кілька в lpr1, kupol, locatorru, vrv.
    """

    def test_negation_is_not_a_sighting(self):
        for text in ["Больше не фиксируем БПЛА над Тюменской областью.",
                     "Больше не фиксируем БПЛА в направлении Перми.",
                     "Ярославль - фиксаций нет в вашу сторону.",
                     "Над Республикой Башкортостан больше нет фиксаций БПЛА.",
                     "Фиксации не подтвердились.",
                     "Массовых запусков на данный момент не фиксируем. / Прогнозируем тихую ночь.",
                     "МО Раменское / Московская область / Сбитие не подтверждается / "
                     "Просим прощения за дезинформацию.",
                     "На данный момент вражеских БПЛА не фиксируем в воздушном "
                     "пространстве России. / В случае фиксаций - оповестим."]:
            with self.subTest(text=text):
                self.assertNotIn(ST.kind_of(text), ST.POINT_KINDS)

    def test_call_to_report_is_not_a_sighting(self):
        # заклик — не попередження: не тривога, а «інше»
        self.assertEqual(ST.kind_of("При фиксациях БПЛА, сообщайте в чат-бот"), "інше")
        for text in ["При фиксациях БПЛА, сообщайте в чат-бот — @locatorrubot",
                     "Брянск / Сельцо / И ближайшие населенные пункты / При фиксации "
                     "БПЛА соблюдайте меры предосторожности!!!",
                     "Орел / Орловская область / Без фиксаций",
                     "Ростовская область - грозы, сбитий не было.",
                     "МО Раменское / Московская область / Работы ПВО по БПЛА не было"]:
            with self.subTest(text=text):
                self.assertNotIn(ST.kind_of(text), ST.POINT_KINDS)

    def test_negation_with_words_between(self):
        for text in ["Нижегородская область / Чувашская Республика / Фиксаций в вашу "
                     "сторону нет, все идут южнее.",
                     "Рязань и область - чисто. Без новых фиксаций БПЛА."]:
            with self.subTest(text=text):
                self.assertNotIn(ST.kind_of(text), ST.POINT_KINDS)

    def test_no_danger_is_not_an_alarm(self):
        """«опасность не фиксируем» — ні тривога, ні спостереження."""
        for text in ["Таганрог, опасность пока не фиксируем.",
                     "Нижний Ломов, Пензенская область - опасность не фиксируем."]:
            with self.subTest(text=text):
                self.assertEqual(ST.kind_of(text), "інше")

    def test_alarm_and_all_clear_survive_the_negation(self):
        self.assertEqual(ST.kind_of("Оренбургская область / На данный момент фиксаций "
                                    "не наблюдаем, опасность сохраняется"), "тривога")
        self.assertEqual(ST.kind_of("Белгородская область - отбой ракетной опасности! "
                                    "Не подтвердилась фиксация."), "відбій")
        self.assertEqual(ST.kind_of("Отбой опасности БПЛА — больше не фиксируем"), "відбій")

    def test_unnegated_clause_still_counts(self):
        """Гаситься речення із запереченням, а не пост — межа і « / », і кома."""
        for text, kind in [
                ("Волгоградская область / Все 3 БПЛА сбито / На данный момент более "
                 "фиксаций не наблюдаем", "збиття"),
                ("Волгоградская область\nВсе 3 БПЛА сбито\nБольше не фиксируем", "збиття"),
                ("Массовости в регионах не наблюдаем. Единичные фиксации от Брянской "
                 "области.", "фіксація"),
                ("Также над Нижегородской областью были единичные сбития, больше не "
                 "фиксируем", "збиття"),
                ("Евпатория / Массовых фиксаций нет. / Уничтожен. / Республика Крым",
                 "збиття")]:
            with self.subTest(text=text):
                self.assertEqual(ST.kind_of(text), kind)

    def test_negated_intent_still_guards_the_monitoring(self):
        """Намір рахується з усього тексту: заперечене речення про пуски не
        робить «наблюдаем за самолётами» спостереженням."""
        self.assertEqual(
            ST.kind_of("На данный момент мы не видим опасности по подготовке к "
                       "возможным пускам Штормов в направлении Краснодарского края. / "
                       "Очень внимательно наблюдаем за самолётами противника в воздухе."),
            "інше")


class TestNamedDroneWithoutTrigger(unittest.TestCase):
    """Апарат названий, тригера нема: присутність — фіксація, підліт — тривога.

    Тексти — дослівно зі сховища (серпень–вересень 2026). Вид — як їх
    прочитали обидва незалежні розмітники з контекстом (22.09.2026), а
    тактичні дрони — рішення оператора того ж дня.
    """

    def test_presence_is_a_sighting(self):
        for text in ["Сольцы, Новгородская область - группа БПЛА на север, северо-восток.",
                     "От Узловая на Новомосковск БПЛА, Тульская область.",
                     "Электросталь, Московская область - много БПЛА в небе.",
                     "Симферопольский район, СНТ возле с .Трудовое,очень низко летит БПЛА",
                     "Орловская область - от Хотынец на Болхов 3 БПЛА.",
                     "БПЛА над Железнодорожным районом, г.Воронеж.",
                     "Два БПЛА от Войково на Гвардейское вдоль трассы"]:
            with self.subTest(text=text):
                self.assertEqual(ST.kind_of(text), "фіксація")

    def test_heading_here_is_an_alert(self):
        """«В вашем направлении» — апарат летить СЮДИ, ще не тут (7 із 10
        хибних фіксацій першої версії); «возможно», «будет» — ще не тут."""
        for text in ["Батайск\nРостовская область\n5 БПЛА в вашем направлении",
                     "Стародуб, Брянская область - в вашу сторону БПЛА с юга.",
                     "Причерноморье Краснодарский край\nВозможно группа БПЛА в обход Крыма",
                     "Ярославская область - будет много БПЛА от Ивановской и Владимирской областей.",
                     "Мелитополь приготовиться к массовой атаке БПЛА",
                     "Южные районы Севастополь готовность к атаке группы БПЛА к 17:55"]:
            with self.subTest(text=text):
                self.assertEqual(ST.kind_of(text), "тривога")

    def test_tactical_only_near_front(self):
        """Тактика (назви моделей, ФПВ, розвідники) — «інше» лише біля фронту."""
        T = ST.tactical
        # фронт: Горлівка 84 км (поріг Донеччини 90), Токмак 67 (Запоріжжя 70),
        # Каховка 38, Шебекино 8
        self.assertTrue(T("Горловка опасность по БПЛА и ФПВ", None, [(48.30, 38.05)]))
        self.assertTrue(T("Токмак / Опасность по ФПВ", None, [(47.25, 35.71)]))
        self.assertTrue(T("Каховка БПЛА разведчик", None, [(46.81, 33.49)]))
        self.assertTrue(T("Шебекино / Активность Фпв", None, [(50.41, 36.89)]))
        # не фронт: Мелітополь 83, Каланчак 73, Севастополь, Шахтарськ 113,
        # Луганськ 129, Джанкой — і для назв моделей теж
        self.assertFalse(T("Мелитополь / Тревога по БПЛА с Фпв", None, [(46.85, 35.37)]))
        self.assertFalse(T("Каланчак / Опасность по Фпв", None, [(46.25, 33.29)]))
        self.assertFalse(T("Севастополь / Тревога по БПЛА с Фпв", "Крим", [(44.60, 33.52)]))
        self.assertFalse(T("Шахтерск ДНР тревога по БПЛА и ФПВ", "ТОТ_Донецьк", [(48.05, 38.49)]))
        self.assertFalse(T("Луганск тревога по БПЛА со сбросами ФПВ", "ТОТ_Луганськ", [(48.57, 39.31)]))
        self.assertFalse(T("АПП Джанкой / Тревога по БПЛА Хорнет", "Крим", [(45.71, 34.39)]))
        # область — за крапкою, не за словом «ДНР» у тексті
        self.assertTrue(T("Авдеевка и близлежащие опасность по фпв", None, [(48.14, 37.75)]))
        # кілька місць: прифронтове хоч одне
        self.assertTrue(T("Климово тревога по ФПВ / Брянск опасность по БПЛА", "Брянська",
                          [(53.24, 34.36), (52.38, 31.72)]))
        # без надійної крапки — прикордонні області й слова прикордоння
        self.assertTrue(T("Приграничные районы Брянской области - FPV", "Брянська", sure=False))
        self.assertFalse(T("Краснодарский край / Опасность по ФПВ", "Краснодарський", sure=False))
        self.assertTrue(T("БПЛА-разведка над Белой Березкой", None, sure=False))
        self.assertFalse(T("Все районы Херсонской области - носители ФПВ", "ТОТ_Херсон", sure=False))
        # довге зведення — не пост про тактичний дрон
        self.assertFalse(T("#Сводка на утро: в Москве сбиты БПЛА. " + "Горловка ФПВ. " * 20,
                           "Московська", [(55.75, 37.62), (48.30, 38.05)]))
        # слова прикордоння не діють, коли крапка надійна й далеко
        self.assertFalse(T("#Сводка: по приграничным районам FPV; в Пензе сбит БПЛА",
                           "Пензенська", [(53.2, 45.0)]))
        for name in ("Чаклун", "Майя", "Мавик", "Дартс", "Баба Яга", "Хорнет", "Шарк"):
            with self.subTest(name=name):
                self.assertTrue(T(f"Горловка БПЛА {name}", None, [(48.30, 38.05)]))
        # Шарканський район Удмуртії — не «Шарк»; «fpvпротивника» — ФПВ
        self.assertFalse(ST.TACTICAL.search("Шарканский район / Республика Удмуртия"))
        self.assertTrue(ST.TACTICAL.search("активность fpvпротивника"))

    def test_plain_kind_sees_tactical_as_other(self):
        """Шум і дзеркало: тактичні слова — «інше» (збори зі словом «ФПВ»)."""
        self.assertEqual(ST.plain_kind("Сбит БПЛА. Помогите собрать на ФПВ"), "інше")
        self.assertEqual(ST.plain_kind("Сбит БПЛА"), "збиття")

    def test_long_range_types_stay(self):
        self.assertEqual(ST.kind_of("Карачев опасность по БПЛА лютый"), "тривога")

    def test_launch_is_not_a_sighting_over_the_place(self):
        for text in ["Возможно пуски 3 БПЛА от Чугуев",
                     "Выход 2 БПЛА в море от Затоки на восток"]:
            with self.subTest(text=text):
                self.assertNotEqual(ST.kind_of(text), "фіксація")

    def test_capital_letter_really_required(self):
        """«от … на» з малої — не «від місця до місця»: `re.I` робив
        `[А-ЯЁ]` будь-якою літерою («от БПЛА на сложных участках»)."""
        self.assertEqual(ST.kind_of("Работают специалисты от БПЛА на сложных участках"),
                         "інше")
        self.assertEqual(ST.kind_of("От Яковлево на Прохоровку БПЛА"), "фіксація")

    def test_long_post_is_left_alone(self):
        """Довше за DRONE_MAXLEN — звернення й огляди, а не спостереження."""
        body = "Уважаемые жители! Над городом 3 БПЛА. "
        self.assertEqual(ST.kind_of(body), "фіксація")
        self.assertEqual(ST.kind_of(body + "Просим не снимать работу ПВО. " * 7), "інше")

    def test_guard_words_block_the_fallback(self):
        self.assertEqual(ST.kind_of("#Сводка: над городом 3 БПЛА"), "інше")

    def test_trigger_still_wins(self):
        self.assertEqual(ST.kind_of("Белгород фиксации 3 БПЛА в вашем направлении"),
                         "фіксація")

    def test_fallback_can_be_switched_off(self):
        """Дедуплікація дзеркала бачить вид без фолбеку."""
        self.assertEqual(ST.kind_of("БПЛА над Воронежем", fallback=False), "інше")


class TestPlannedLaunchIsNotALaunch(unittest.TestCase):
    """«Приготовиться к пускам» — це попередження, а не пуск.

    Знайдено 20 вересня 2026 при критичній перевірці власної правки: пуски
    підсвітили в редакторі, і на ночі 2026-09-08 усі чотири виявились хибними
    — два попередження, одна ціль («в направлении Сватово») і одне «Юг», де
    слово «юг» стало селом Югський у Вологодській області.

    Заміряно на сховищі (1156 подій класу): 363 переїхали — 173 в «інше»,
    129 у «тривогу», 51 у «відбій», 10 у «фіксацію».
    """

    def test_preparation_is_not_a_launch(self):
        for text in ["Гуляйполе и близлежащие / Приготовиться к пускам Уаб "
                     "самолётами противника",
                     "Возможно подготовка к массовым пускам БПЛА",
                     "Готовность к возможным пускам Штормов из Харьковской области",
                     # найчастіша форма наміру: 65 подій одним шаблоном, і
                     # перша версія правила її пропустила — «готовит» не
                     # підпадало ні під «готовност», ні під «готовьт»
                     "Противник готовит пуски БПЛА от Николаевской области"]:
            with self.subTest(text=text):
                self.assertNotEqual(ST.kind_of(text), "пуск")

    def test_expected_launch_does_not_become_a_sighting(self):
        """Інакше попередження просто переїжджає в інший клас і лишається крапкою.

        «в направлении» — єдиний тригер фіксації, який спостереженням не є;
        у пості про очікуваний пуск він називає задум.
        """
        self.assertNotIn(
            ST.kind_of("Ожидаем пуски УАБ или ПРР в направлении Сватово, Северск"),
            ("пуск", "фіксація"))
        self.assertNotIn(
            ST.kind_of("Николаевская область подготовка к пускам БПЛА "
                       "в направлении Великой Лепетихи и далее в тыл"),
            ("пуск", "фіксація"))

    def test_real_launch_survives(self):
        for text in ["Пуски БПЛА от Одесской области",
                     "Суджанский район, Курская область - ракетная опасность! "
                     "Пуски с авиации.",
                     "Ещё пуски БПЛА от Чернигов в сторону Брянской области"]:
            with self.subTest(text=text):
                self.assertEqual(ST.kind_of(text), "пуск")

    def test_uncertainty_after_the_trigger_is_not_a_plan(self):
        """«возможно» стосується типу апарата й стоїть ПІСЛЯ слова «пуски»."""
        self.assertEqual(ST.kind_of("Пуски БПЛА от Одессы, возможно реактивные"),
                         "пуск")

    def test_past_tense_stays_a_launch(self):
        """«возможно были» — звіт із невпевненістю, а не план."""
        self.assertEqual(
            ST.kind_of("Возможно были пуски Штормов от Вознесенск"), "пуск")

    def test_cancellation_reads_as_cancellation(self):
        self.assertEqual(
            ST.kind_of("Отбой внимания по возможной подготовке к пускам Штормов"),
            "відбій")

    def test_guard_pattern_matches_the_kind_list(self):
        """LAUNCH_RX — це той самий обʼєкт, що в KIND, а не копія."""
        self.assertIs(ST.LAUNCH_RX, dict(ST.KIND)["пуск"])

    # ---- друга ітерація, 21 вересня 2026: критична перевірка першої ----

    def test_threat_of_launch_is_a_warning(self):
        """«Угроза пусков» — те саме попередження, лише іншим словом. 11 подій."""
        self.assertNotEqual(
            ST.kind_of("В воздухе тактическая авиация противника. / Угроза пусков "
                       "крылатых ракет «Storm Shadow» или аналог."), "пуск")

    def test_negation_after_the_trigger(self):
        """«пусков не было» — заперечення стоїть ПІСЛЯ, NEG_BEFORE його не бачить."""
        self.assertNotEqual(
            ST.kind_of("Ранее была ракетная опасность в регионах из-за тактической "
                       "авиации противника, пусков не было."), "пуск")

    def test_launcher_adjective_is_equipment(self):
        """«пусковых установок» — обладнання, не подія; «пусков» — іменник, тригер."""
        self.assertNotEqual(
            ST.kind_of("Суземский район, Брянская область активность пусковых "
                       "установок РСЗО."), "пуск")
        self.assertEqual(ST.kind_of("Серия пусков БПЛА от Одессы"), "пуск")

    def test_monitoring_in_a_warning_is_not_a_sighting(self):
        """«Наблюдаем направление» у попередженні — «стежимо», а не «бачимо».

        Саме так хибна крапка Штормове (Шторм — ракета Storm Shadow) пережила
        першу версію правила: перестала бути пуском і стала фіксацією.
        """
        for text in ["Возможны пуски Штормов от 6 единиц. Наблюдаем направление",
                     "Все приграничные регионы фиксируем подготовку к возможным "
                     "пускам Штормов / Наблюдаем за направлением"]:
            with self.subTest(text=text):
                self.assertNotIn(ST.kind_of(text), ("пуск", "фіксація"))

    def test_monitoring_word_outside_a_warning_still_counts(self):
        """Поза попередженням «наблюдаем» лишається спостереженням."""
        self.assertEqual(ST.kind_of("Белгород наблюдаем БПЛА"), "фіксація")
        self.assertEqual(ST.kind_of("Наблюдаем за пролетом БПЛА над Курском"),
                         "фіксація")

    def test_new_guards_do_not_overreach(self):
        """Кожне нове правило має межу — і тут вона перевірена.

        Заперечення «впритул» не ловить «не прекращаются» і «нетипичные»;
        «Угроза!» окремим реченням і рядок-розділювач не роблять пуск наміром;
        орудний відмінок «пуском» — іменник, не прикметник.
        """
        for text in ["Пуски не прекращаются, от Одессы",
                     "Пуски нетипичные, от Николаевской области",
                     "Угроза! Пуски БПЛА от Одессы",
                     "Угроза / Пуски БПЛА от Одессы",
                     "Серия пусков с пусковой площадки под Одессой",
                     "Пуском ракет от Очакова"]:
            with self.subTest(text=text):
                self.assertEqual(ST.kind_of(text), "пуск")
        self.assertNotEqual(ST.kind_of("Пуски не зафиксированы"), "пуск")

    def test_trailing_plan_does_not_erase_a_launch(self):
        """Намір — по кожній згадці: речення про майбутнє не знищує пуск, що йде.

        Спершу прапорець був на весь пост (через брянський огляд), і з
        «запуском» у тригері «Продолжаются пуски … не исключаем, что противник
        готовит массовый запуск на 12 июня» ставало «інше».
        """
        text = ("Продолжаются пуски БПЛА от Черниговской области в сторону "
                "Брянской области. / Налёт продолжается более 3 суток, не "
                "исключаем что противник готовит массовый запуск БПЛА на 12 июня")
        self.assertEqual(ST.kind_of(text), "пуск")

    def test_intent_reaches_over_fillers(self):
        """«готовит очередной массовый запуск» — 27 символів до тригера.

        24-символьне вікно не діставало до «готовит», і такий намір був
        підсвічений у редакторі як пуск (29 подій).
        """
        self.assertNotEqual(
            ST.kind_of("Противник готовит очередной массовый запуск БПЛА от "
                       "Черниговской области"), "пуск")

    def test_zapusk_is_a_launch(self):
        """«запуск» — той самий пуск; «готовит запуски» — намір, не крапка."""
        self.assertEqual(ST.kind_of("Массовый запуск БПЛА из-под Чернигов в сторону "
                                    "Брянской области."), "пуск")
        self.assertNotIn(ST.kind_of("Противник готовит запуски БПЛА в направлении "
                                    "Брянской области"), ("пуск", "фіксація"))
        self.assertNotEqual(ST.kind_of("Материалы для самосборки РЭБ и "
                                       "автоматического запуска."), "пуск")


class TestYoNormalisation(unittest.TestCase):
    """«пролёт» — те саме слово, що «пролет», і те саме спостереження.

    Патерни KIND написані без «ё», тому пости з нею падали в «інше» й губили
    scope="точка": на карту не йшли, у жар цілей не рахувались. Виміряно на
    корпусі — 2942 події міняють тип, з них 2690 «інше» -> «фіксація»; на
    останніх повних добах це +15.2% точкових спостережень, бо locatorru
    пише саме з «ё».

    Тексти взято дослівно з `data/` — перевірено `grep -F`. Вигаданий приклад
    тут коштує дорого: розбір залежить від сусідніх слів у рядку, і на
    придуманій фразі тест тримає не те правило, яке працює на корпусі.
    """

    def test_yo_trigger_is_a_sighting(self):
        for text in [
            "Папино, Жуковский район, Калужская область - пролёт от 5 БПЛА "
            "в сторону Московской области",
            "От Верхнесадовое на юг возможно пролёт БПЛА",
            "Никольское, Троснянский район, Орловская область - ещё пролёт "
            "1 БПЛА в сторону Орла или Змиёвка.",
        ]:
            with self.subTest(text=text):
                self.assertEqual(ST.kind_of(text), "фіксація")

    def test_yo_sighting_is_a_point(self):
        """Тип без scope нічого не дає: сенс правки саме в точковому шарі."""
        self.assertIn(ST.kind_of("Брянская область - массовый пролёт БПЛА"),
                      ST.POINT_KINDS)

    def test_negation_survives_normalisation(self):
        """Заміна «ё» не має відкривати спростування як спостереження."""
        self.assertEqual(
            ST.kind_of("По ракетной были ложные цели. Прилётов нет. / "
                       "📡 / Локатор России - / @locatorru"), "інше")

    def test_explosion_stays_on_raw_text(self):
        """«прилёт» у ё-формі — це переказ, а не подія.

        Перевірено поіменно всі 16 подій корпусу, які нормалізація перевела б
        у «вибух»: зведення «#Сводка», попередження «возможны прилёты»,
        звернення до підписників і удар по Одесі. Жодного справжнього вибуху.
        Клас «вибух» у корпусі 89 подій, тож 16 хибних — це +18% до єдиного
        класу про наслідки.
        """
        for text in ["Множественные прилёты в окраины Одессы",
                     "По ЛБС, ДНР высокая активность РСЗО! возможны прилёты.",
                     "В разгар тревог, прилётов и сбитий — пост добра"]:
            with self.subTest(text=text):
                self.assertNotEqual(ST.kind_of(text), "вибух")

    def test_explosion_without_yo_untouched(self):
        """Звуження не має погасити те, що працювало."""
        self.assertEqual(ST.kind_of("Мелитополь - взрыв / Тревога по БПЛА"),
                         "вибух")
        self.assertEqual(
            ST.kind_of("Внимание, Козинка! / Объявлена опасность сбросов "
                       "с «Бабы-Яги», будьте бдительны, так же прилеты "
                       "в районе мапа / Белгород"), "вибух")


class TestMovementFallback(unittest.TestCase):
    """«Апарат названий і сказано, куди він іде» — це фіксація.

    Такі пости лежали в «іншому» зі `scope="область"`, тобто не бачила ні
    карта, ні жар цілей: 1709 подій по сховищу, 84 за 15 діб, 82 зі 84 з
    координатою.

    Чому фолбеком, а не тригером у KIND: додати «в сторону» просто до
    «фіксації» — виміряно — перекидає 127 ТРИВОГ у точкові спостереження
    («опасность по БПЛА и в сторону Саратов»). Це те саме змішування тривоги
    зі спостереженням, від якого карта стає безінформативною.

    Тексти дослівні з `data/`.
    """

    def test_movement_without_trigger_word(self):
        self.assertEqual(
            ST.kind_of("От Светлодарска в сторону Дебальцево группа БПЛА\nДНР"),
            "фіксація")

    def test_alarm_with_direction_stays_an_alarm(self):
        """Саме цих 127 подій правка не має чіпати."""
        self.assertEqual(ST.kind_of(
            "Елань, Рудня, Жирновск, Волгоградская область - опасность по "
            "БПЛА и в сторону Саратов, Энгельс, Саратовской области.\n📡\n"
            "Локатор России -\n@locatorru"), "тривога")

    def test_explicit_trigger_still_wins(self):
        self.assertEqual(ST.kind_of(
            "Сельцо, Брянская область - пролёт БПЛА в сторону Калужской "
            "области.\n📡\nЛокатор России -\n@locatorru"), "фіксація")

    def test_writing_about_drones_is_not_seeing_them(self):
        """Критична перевірка знайшла 9 хибних із 1709: усі — не спостереження.

        Збір на квадрокоптери, довідка про можливі цілі, зведення й шаблон
        «Дорожное направление» (перелік трас, із якого freeform ще й бере село
        Дорожне). Запобіжник стоїть лише у фолбеку — фіксації з тригером KIND
        він не чіпає.
        """
        for text in [
            "Возможные цели БПЛА Севастополь, кроме военных объектов:\n"
            "Подстанции\nБалаклавская ТЭС\nЖД и автовокзал\n"
            "Соблюдаем меры безопасности",
            "Дорожное направление Акимовка - Мелитополь - Объездная - Север "
            "Мелитополя - Приазовское - Владимировка - Приморск - Бердянск "
            "и близлежащие тревога по БПЛА Хорнет",
        ]:
            with self.subTest(text=text[:30]):
                self.assertNotEqual(ST.kind_of(text), "фіксація")

    def test_road_advice_with_a_sighting_is_still_a_sighting(self):
        """«Ограничить движение» — порада, але дрон над трасою — спостереження."""
        self.assertEqual(ST.kind_of(
            "Район Охотниково по трассе ищет цели БПЛА (Сакский район) "
            "кружит.\nОграничить движение автомобилей группы риска"), "фіксація")

    def test_movement_without_drone_is_not_a_sighting(self):
        """Рух без апарата — не спостереження."""
        self.assertEqual(ST.kind_of("Движение автотранспорта по Крымскому "
                                    "мосту возобновлено."), "інше")


class TestNoDuplicateClassifier(unittest.TestCase):
    """Класифікація має жити в одному місці.

    `raid.py` тримав власну копію `kind_of` з часів, коли розбір робився там.
    Копія тихо розійшлась: після виправлення заперечення жива версія віддавала
    для «Ложные фиксации» тип «інше», а копія — «фіксація», тобто той самий баг.
    Ніхто її не викликав, але вона лишалась готовою пасткою.
    """

    def _definitions_of(self, *names):
        import ast
        out = []
        for p in sorted(ROOT.glob("*.py")) + sorted((ROOT / "tgmine").glob("*.py")):
            tree = ast.parse(p.read_text(encoding="utf-8"))
            for n in ast.walk(tree):
                if isinstance(n, ast.FunctionDef) and n.name in names:
                    out.append(f"{p.name}:{n.lineno} {n.name}")
        return out

    def test_kind_of_defined_once(self):
        found = self._definitions_of("kind_of")
        self.assertEqual(len(found), 1, f"копії класифікатора: {found}")
        self.assertTrue(found[0].startswith("store.py:"), found)

    def test_drones_of_defined_once(self):
        """Раніше тест вимагав, щоб такої функції не було ніде.

        Причина була в тому, що витяг числа жив прямо в `raid.py` окремою
        копією. Тепер він один і в `store.py` — а вимога лишається та сама:
        рівно одне визначення. Число апаратів іде у видах числом, і дві
        версії правила означали б два різні «найбільша група» на сайті.
        """
        found = self._definitions_of("drones_of")
        self.assertEqual(len(found), 1, f"копії витягу числа: {found}")
        self.assertTrue(found[0].startswith("store.py:"), found)


class TestTargetId(unittest.TestCase):
    """Прив'язка до цілі за ідентифікатором, не за назвою.

    На 4659 обʼєктів припадає лише ~1983 унікальні назви, тому join за назвою
    роздавав кожному тезці ПОВНИЙ лік імені: 13197 hits проти 4694 реальних.
    """

    def test_osm_id_is_the_identifier(self):
        o = {"osm": "w123", "cat": "airfield", "lat": 50.0, "lon": 36.0}
        self.assertEqual(ST.target_id(o), "w123")

    def test_curated_objects_fall_back_to_coordinates(self):
        o = {"osm": "", "cat": "refinery", "lat": 48.66, "lon": 44.42}
        self.assertEqual(ST.target_id(o), "c:refinery:48.66:44.42")

    def test_same_name_different_objects_get_different_ids(self):
        a = {"osm": "w1", "name": "Склад БК (Sevastopol)", "cat": "ammo_depot",
             "lat": 44.6, "lon": 33.5}
        b = {"osm": "w2", "name": "Склад БК (Sevastopol)", "cat": "ammo_depot",
             "lat": 44.5, "lon": 33.5}
        self.assertNotEqual(ST.target_id(a), ST.target_id(b))

    def test_nearest_returns_a_tid(self):
        idx = ST.TargetIndex([{"osm": "w1", "name": "Аеродром", "cat": "airfield",
                               "lat": 50.0, "lon": 36.0}])
        hit = idx.nearest(50.01, 36.01)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["tid"], "w1")

    def test_tie_break_is_independent_of_input_order(self):
        """Сусідні будівлі одного обʼєкта на рівній відстані перекидались між
        запусками, бо вигравав перший у targets.json, а rank_targets його
        пересортовує."""
        twins = [{"osm": "w1088757379", "name": "Склад БК", "cat": "ammo_depot",
                  "lat": 50.0, "lon": 36.0},
                 {"osm": "w1088757380", "name": "Склад БК", "cat": "ammo_depot",
                  "lat": 50.0, "lon": 36.0}]
        a = ST.TargetIndex(twins).nearest(50.0, 36.0)
        b = ST.TargetIndex(list(reversed(twins))).nearest(50.0, 36.0)
        self.assertEqual(a, b)


class TestDayWindow(unittest.TestCase):
    """Оперативна доба 12:00 -> 12:00 МСК, не календарна.

    Було 16:00 -> 12:00, і проміжок 12:00-16:00 не входив у жодне вікно.
    """

    @classmethod
    def setUpClass(cls):
        cls.site = load_script("site.py")

    def test_window_starts_and_ends_at_noon_msk(self):
        lo, hi = self.site.day_window("2026-07-17")
        self.assertEqual((lo.hour, hi.hour), (12, 12))
        self.assertEqual(hi - lo, timedelta(days=1))
        self.assertEqual(lo.utcoffset(), timedelta(hours=3))

    def test_consecutive_windows_touch_without_gap_or_overlap(self):
        _, hi = self.site.day_window("2026-07-17")
        lo2, _ = self.site.day_window("2026-07-18")
        self.assertEqual(hi, lo2, "між добами не має бути ні дірки, ні накладання")

    def test_night_raid_is_not_split(self):
        lo, hi = self.site.day_window("2026-07-17")
        MSK = timezone(timedelta(hours=3))
        for h in (22, 23, 0, 3, 5):
            day = 17 if h >= 12 else 18
            t = datetime(2026, 7, day, h, 30, tzinfo=MSK)
            with self.subTest(hour=h):
                self.assertTrue(lo <= t < hi, "нічний наліт розірвано межею доби")


@needs_store
class TestStoreInvariants(unittest.TestCase):
    """Інваріанти вже зібраного сховища."""

    @classmethod
    def setUpClass(cls):
        cls.events = []
        for f in sorted((ROOT / "store" / "events").glob("*.jsonl")):
            with f.open(encoding="utf-8") as fh:
                for line in fh:
                    if line.strip():
                        cls.events.append((f.stem, json.loads(line)))

    def test_ids_are_unique(self):
        ids = [e["id"] for _, e in self.events]
        self.assertEqual(len(ids), len(set(ids)), "дубльовані id подій")

    def test_event_lands_in_the_file_of_its_own_date(self):
        for day, e in self.events:
            self.assertEqual(e["date_msk"], day)

    def test_near_always_carries_a_tid(self):
        missing = [e["id"] for _, e in self.events
                   if e.get("near") and not e["near"].get("tid")]
        self.assertEqual(missing[:5], [],
                         "сховище зібране конвеєром < v9 — треба --rebuild")

    def test_coordinates_stay_near_their_region_or_inside_the_theater(self):
        """Точка події або лежить у 400 км від центру названої області, або
        (коли області в пості нема) не далі 400 км від рамки THEATER.

        До 9 вересня 2026 тут вимагалась рамка для всіх, і Урал із Західним
        Сибіром були заборонені як клас. Тепер далека точка законна рівно
        тоді, коли пост сам назвав далеку область: санітарну межу тримає
        store._event, а тут — перевірка, що вона справді тримається.

        Без області межа — не сама рамка, а рамка плюс радіус пошуку: якір і
        точка узгодження беруться В рамці, але `lookup` далі шукає навколо них
        у радіусі `max_km`=400 без рамки. Так Махачкала (42.98°, під нижнім
        краєм) знаходиться від якоря «Дагестан», і це правильно. Вимагати тут
        саму рамку означало б класти погодинний прогін CI на першому ж пості
        про Осетію без області в конфізі.
        """
        from tgmine import extract as E
        from tgmine.geocode import THEATER, haversine
        cfg = E.Config.load(ROOT / "configs" / "ru-monitor.yaml")

        def near_theater(lat, lon):
            # відстань до найближчої точки рамки: затискаємо координату в
            # рамку й міряємо гаверсинусом до затиснутої
            clat = min(max(lat, THEATER[0]), THEATER[1])
            clon = min(max(lon, THEATER[2]), THEATER[3])
            return haversine((lat, lon), (clat, clon)) <= 400

        bad = []
        for _, e in self.events:
            if e.get("lat") is None:
                continue
            c = cfg.geo.get(e.get("region") or "")
            # Два законні винятки, обидва — свідомо далекі точки.
            # Пуск стоїть на ДЖЕРЕЛІ, а область поста — ціль: Одеса від
            # Брянська ~790 км. Межа для нього — театр, як для постів без
            # області. Площа цілого субʼєкта, якого нема в конфізі, —
            # «Мурманская область», «Новосибирская область» — розвʼязується в
            # сам субʼєкт (REGION_AFTER) і лежить за рамкою по праву; до
            # 21 вересня тест проходив лише тому, що такі пости ставали
            # селами-тезками всередині рамки.
            if e.get("kind") == "пуск" and e.get("scope") == "точка":
                ok = near_theater(e["lat"], e["lon"])
            elif not c and e.get("geo_conf") == "centroid":
                ok = True
            else:
                ok = (haversine((e["lat"], e["lon"]), c) <= cfg.geo_km.get(e["region"], 400) if c
                      else near_theater(e["lat"], e["lon"]))
            if not ok:
                bad.append((e["id"], e.get("region"), e["lat"], e["lon"]))
        self.assertEqual(bad[:5], [])

    def test_schema_is_uniform(self):
        keys = {frozenset(e) for _, e in self.events}
        self.assertEqual(len(keys), 1, "рядки з різним набором полів")

    def test_event_carries_how_the_coordinate_was_found(self):
        """`geo_conf` рахувався в geocode й викидався перед записом.

        Через це в сховищі точка, підтверджена областю з того ж поста,
        виглядала точнісінько як вгадана за населенням, і жоден вид не міг їх
        розрізнити. Поле має бути в КОЖНОМУ рядку (навіть None — інакше
        падає test_schema_is_uniform) і мати осмислені значення.
        """
        # source — джерело пуску, знайдене за прийменником «от/из-под»
        # (21 вересня 2026): розвʼязання за граматикою, а не здогад.
        KNOWN = {"region", "consensus", "global", "alias",
                 "city-marker", "centroid", "region-snap", "source", None}
        seen = {e.get("geo_conf") for _, e in self.events}
        self.assertTrue(all("geo_conf" in e for _, e in self.events),
                        "подія без geo_conf")
        self.assertEqual(seen - KNOWN, set(), "невідома позначка впевненості")
        # Контроль, що поле не заповнене однією заглушкою: у сховищі мають
        # бути і слабкі розвʼязання, і підтверджені узгодженням.
        for want in ("region", "global", "consensus"):
            self.assertIn(want, seen, f"жодної події з geo_conf={want}")

    def test_coordinate_bearing_events_are_not_mostly_guesswork(self):
        """Точкове спостереження з координатою має спиратись на щось.

        Сторожа проти тихої деградації: якщо частка найслабшої гілки
        («найбільший однойменний за населенням») поповзе вгору, карта почне
        брехати рівно так, як брехала до узгодження. На момент введення
        порогу частка була 3.7% (315 з 8485).
        """
        pts = [e for _, e in self.events
               if e.get("scope") == "точка" and e.get("lat") is not None]
        self.assertGreater(len(pts), 100, "замало точкових подій для оцінки")
        guessed = sum(1 for e in pts if e.get("geo_conf") == "global")
        self.assertLess(guessed / len(pts), 0.10,
                        f"{guessed} з {len(pts)} точок вгадано за населенням")


if __name__ == "__main__":
    unittest.main()


class TestPromoIsNoise(unittest.TestCase):
    """Заклики про донати не мають потрапляти на публічні сторінки.

    Стояло правило «після чистки не лишилось нічого змістовного»
    (`len(clean) < 25`), і воно пропустило банер збору коштів російського
    каналу просто на сторінку «Що зараз»: із десяти рядків патерни зняли три,
    решта 145 символів пройшла як звичайна подія.

    Патерн не спрацював через порядок слів — «Радару требуется ваша
    поддержка» проти «поддержка радара». Латати формулювання марно, тому
    ознакою стало поєднання: є промо-рядок І жоден бойовий тег не спрацював.

    Текст укладено дослівно з data/vrv_radar.jsonl (пост 74180) РАЗОМ із
    переносами рядків: strip_promo працює порядково, плаский переказ дає інший
    результат.
    """

    PROMO = ("❤️\nРадару требуется ваша поддержка!\n"
             "Мы не размещаем рекламу и не зарабатываем на тревогах.\n"
             "Проект держится на поддержке подписчиков.\n🙌\n"
             "Если канал вам полезен —\nподдержите\nлюбой суммой.\n"
             "Даже небольшой донат помогает нам продолжать.\n👉\n"
             "https://pay.cloudtips.ru/p/01396e10")

    def setUp(self):
        from tgmine import extract as E
        self.cfg = E.Config.load(str(ROOT / "configs" / "ru-monitor.yaml"))

    def _event(self, text):
        st = ST.Store.__new__(ST.Store)      # без диска: потрібен лише розбір
        post = {"channel": "vrv_radar", "id": 1, "text": text,
                "date": "2026-07-19T18:02:00+00:00",
                "url": "https://t.me/vrv_radar/1", "entities": []}
        return ST.Store._event(st, post, self.cfg)

    def test_donation_banner_is_marked_noise(self):
        self.assertTrue(self._event(self.PROMO)["noise"],
                        "банер збору коштів пройшов як звичайна подія")

    def test_real_sighting_with_promo_line_survives(self):
        # Найнебезпечніший бік правила: спостереження з рекламним хвостом.
        # Бойовий тег спрацював, отже kind != «інше», отже подія лишається.
        text = ("Фиксация БПЛА в районе Клоково, курс на Тулу\n"
                "Подписывайтесь на наш канал")
        e = self._event(text)
        self.assertNotEqual(e["kind"], "інше")
        self.assertFalse(e["noise"], "справжнє спостереження позначено шумом")

    def test_clean_post_without_promo_is_not_noise(self):
        e = self._event("Фиксация БПЛА в районе Клоково, курс на Тулу")
        self.assertFalse(e["noise"])


class TestNearNeedsARealCoordinate(unittest.TestCase):
    """Привʼязка до цілі — лише для координат, які вказують на місце.

    Регіональні відкати (centroid/region/region-snap) означають «десь у цій
    області», а область це десятки тисяч кв. км. Ставити їм найближчу ціль —
    вигадувати точність, якої в даних нема.

    Виміряно до правки: 64% усіх привʼязок (8182 з 12800) стояли на такій
    координаті, і перекіс був нерівномірний, тому рейтинг брехав. Аеродром
    Клокове був №1 із 571 привʼязкою, з яких 71% — центр Тули за 5 км, куди
    падали «Ясногорский район» і «Чернский район» за 50-80 км звідти. Після
    правки він восьмий зі 167. Сума привʼязок 12759 -> 4629.
    """

    @needs_store
    def test_no_target_is_attached_to_a_regional_fallback(self):
        bad = []
        for f in sorted((ROOT / "store" / "events").glob("*.jsonl")):
            with f.open(encoding="utf-8") as fh:
                for line in fh:
                    if not line.strip():
                        continue
                    e = json.loads(line)
                    if e.get("near") and e.get("geo_conf") in ST.REGIONAL_FALLBACK:
                        bad.append((e["id"], e.get("geo_conf"), e["near"]["name"]))
        self.assertEqual(bad[:5], [],
                         "ціль привʼязана до центру області — жар цілей роздується")

    @needs_store
    def test_city_level_attribution_is_the_weakest_mode_left(self):
        """Межа методу, а не помилка — але вона має лишатись видимою.

        Після відсіву регіональних відкатів решта привʼязок спирається на
        `city-marker`: «БПЛА над Волгоградом» дає центр Волгограда, а звідти
        найближча ціль першого ярусу в радіусі 18 км — НПЗ. Це «увага до
        міста», а не влучання в обʼєкт, і сторінка цілей саме так і написана.

        Тест не забороняє такі привʼязки, а стежить, щоб вони не почали
        мовчки спиратись на щось слабше за рівень міста.
        """
        import collections
        modes = collections.Counter()
        for f in sorted((ROOT / "store" / "events").glob("*.jsonl")):
            with f.open(encoding="utf-8") as fh:
                for line in fh:
                    if not line.strip():
                        continue
                    e = json.loads(line)
                    if e.get("near") and e.get("scope") == "точка":
                        modes[e.get("geo_conf")] += 1
        weak = sum(v for k, v in modes.items() if k in ("global",))
        total = sum(modes.values()) or 1
        self.assertLess(weak / total, 0.10,
                        f"забагато привʼязок на здогадах за населенням: {modes}")


class TestDeclaredProfile(unittest.TestCase):
    """Профіль заявлених апаратів: чому сума не показується.

    Виміряно на корпусі: 50% подій із числом мають сусіда в межах 20 хв і
    200 км, тобто одну групу фіксують кілька районів поспіль. Сума складає її
    по два-три рази — «411 апаратів» у ніч на 24.07 це 58 повідомлень.
    Кластеризацію повторів пробували й відкинули: без межі діаметра ланцюг
    злипався через 874 км, з межею перевага над сирою сумою падала до шуму,
    а сама кількість груп на переборі 324 конфігурацій гуляла ±55%.
    Тому у видах — лише параметронезалежні числа.
    """

    def test_swarm_seen_in_three_districts_is_not_multiplied(self):
        """Той самий рій у трьох районах не має давати потрійне число."""
        swarm = [{"drones": 12, "place": p, "region": "Калузька"}
                 for p in ("Жиздра", "Людиново", "Сухиничі")]
        d = ST.declared(swarm)
        self.assertEqual(d["largest"], 12, "найбільша група — це 12, не 36")
        self.assertEqual(d["raw"], 36, "сира сума лишається доступною для звірки")
        self.assertEqual(d["with_count"], 3)

    def test_places_and_regions_are_deduplicated(self):
        """Замінник «кількості груп» рахує РІЗНІ місця, а не повідомлення."""
        evs = [{"drones": 2, "place": "Жиздра", "region": "Калузька"},
               {"drones": 3, "place": "Жиздра", "region": "Калузька"},
               {"drones": 4, "place": "Ржев", "region": "Тверська"}]
        d = ST.declared(evs)
        self.assertEqual(d["with_count"], 3)
        self.assertEqual(d["count_places"], 2)
        self.assertEqual(d["count_regions"], 2)

    def test_events_without_a_number_are_ignored(self):
        d = ST.declared([{"place": "Тула", "region": "Тульська"}])
        self.assertEqual(d, {"raw": 0, "largest": 0, "with_count": 0,
                             "count_places": 0, "count_regions": 0, "median": 0})

    def test_two_nights_differ_by_largest_group_not_by_volume(self):
        """Головна знахідка: ночі розрізняє маса групи, а не кількість подій.

        23.07 — 58 повідомлень, найбільша група 50, 9 областей.
        09.06 — 62 повідомлення, найбільша група 10, 18 областей.
        Обсяг майже однаковий, тактика протилежна. Сира сума це ховала.
        """
        concentrated = ([{"drones": 50, "place": "A", "region": "R1"}]
                        + [{"drones": 3, "place": f"p{i}", "region": "R1"}
                           for i in range(20)])
        dispersed = [{"drones": 3, "place": f"q{i}", "region": f"R{i}"}
                     for i in range(21)]
        a, b = ST.declared(concentrated), ST.declared(dispersed)
        self.assertEqual(a["with_count"], b["with_count"])
        self.assertGreater(a["largest"], b["largest"] * 4)
        self.assertGreater(b["count_regions"], a["count_regions"] * 4)


class TestDirectionTargetIsNotThePlace(unittest.TestCase):
    """Куди летить — не там, де спостерігають.

    Координата події береться як топонім із найбільшим населенням, і саме
    тому в крапку перетворювалась ЦІЛЬ РУХУ: місто, куди летить, майже завжди
    більше за село, звідки дивляться. Виміряно на 15 добах — 286 із 8414
    координат (3.4%). Напрямки й так витягує `vectors.py` окремо.

    Тексти дослівні з `data/`. Координати й населення — літерали, щоб тест
    ішов без газетира (132 МБ, у .gitignore); що вони СПРАВЖНІ, стереже
    `TestDirectionFixtureMatchesGazetteer` нижче. Першу версію цього тесту я
    написав із памʼяті, і шість констант із семи були вигадані — «Белгорода»
    відрізнялось у чотири рази, бо газетир на цей запит віддає Бєлгородську
    ОБЛАСТЬ (1.5 млн, 72 км від міста), а не місто.
    """

    #: (запит, lat, lon, населення) — найвагоміший кандидат вузького набору.
    GAZ = {
        "Тыловое": (44.44134, 33.73228, 573),
        "Севастополь": (44.60795, 33.52134, 547820),
        "Трубчевск": (52.58031, 33.76574, 16100),
        "Брянск": (53.27096, 34.32143, 427236),
        "Приморско-Ахтарск": (46.04847, 38.17899, 33102),
        "Томаровки": (50.68337, 36.23443, 7916),
        "Белгорода": (50.83333, 37.54167, 1549876),
        "Почепский": (52.91488, 33.4993, 38742),
        "Жуковку": (53.53381, 33.73075, 19690),
    }

    def _post(self, text, names):
        """Пост із розвʼязаними топонімами; позиції беруться з самого тексту."""
        return {"text": text, "entities": [
            {"type": "нп", "match": n, "pos": text.index(n),
             "lat": self.GAZ[n][0], "lon": self.GAZ[n][1],
             "geo_pop": self.GAZ[n][2], "geo_conf": "region"}
            for n in names]}

    def test_origin_wins_over_destination(self):
        p = self._post("Тыловое БПЛА в направлении Севастополь",
                       ["Тыловое", "Севастополь"])
        self.assertEqual(ST.point_entity(p)["match"], "Тыловое")

    def test_further_in_direction_also_counts(self):
        p = self._post("Трубчевск и далее в направлении Брянск тревога по БПЛА",
                       ["Трубчевск", "Брянск"])
        self.assertEqual(ST.point_entity(p)["match"], "Трубчевск")

    def test_lone_destination_is_kept(self):
        """Як не лишається нічого — краще неточна крапка, ніж втрата події."""
        p = self._post("В направлении Приморско-Ахтарск через Азовское море "
                       "крылатая ракета ПКР Нептун или реактивный БПЛА",
                       ["Приморско-Ахтарск"])
        self.assertEqual(ST.point_entity(p)["match"], "Приморско-Ахтарск")

    def test_enumeration_after_the_preposition(self):
        """Прийменник стоїть лише перед першою назвою переліку.

        Без цього кроку правило ловило перший пункт, а крапка переїжджала на
        другий: заміряно 168 постів із 1026 (16%).
        """
        p = self._post("Почепский район и далее на Жуковку, Брянск "
                       "опасность по БПЛА",
                       ["Почепский", "Жуковку", "Брянск"])
        self.assertEqual(ST.point_entity(p)["match"], "Почепский")

    def test_from_is_a_place_not_a_direction(self):
        """«От X» — це місце спостереження, і воно таким лишається."""
        p = self._post("От Томаровки в сторону Белгорода группа БПЛА.",
                       ["Томаровки", "Белгорода"])
        self.assertEqual(ST.point_entity(p)["match"], "Томаровки")


class TestBearingFromWords(unittest.TestCase):
    """Курс словами: «на восток» — курс, «с юго-запада» — звідки, тобто курс
    протилежний, «на востоке области» — місце, не рух. Тексти дослівні."""

    def test_heading_words(self):
        for text, want in [
            ("Ерахтур, Шиловский район - пролёты БПЛА на север, в сторону "
             "Владимирской области", 0),
            ("Колыбелка - пролёт от 7 БПЛА на северо-восток примерно Бобров", 45),
            ("Приазовское и далее на Юг фиксации БПЛА", 180),
            ("Подгоренский - пролёт БПЛА на восток примерно на Павловск", 90),
            ("Симферопольский район в направлении Перевальное с "
             "северо-востока", 225),
            ("Симферополь и близлежащие / С юго-запада фиксации БПЛА", 45),
            ("Бердянск с севера ещё фиксации БПЛА", 180),
            ("пролёты в направлении северо-запада", 315),
        ]:
            with self.subTest(text=text[:40]):
                self.assertEqual(ST.bearing_of(text), want)

    def test_location_and_absence_are_none(self):
        for text in ["на востоке области фиксации БПЛА",
                     "Севернее Нижнегорский тревога по БПЛА",
                     "Курская область / Опасность по БПЛА",
                     "Западные районы Брянская область",
                     # «на юг від» і «на север області» — місце, не рух;
                     # спіймано перевіркою на корпусі
                     "Фиксации БПЛА на юг от Джанкой / Возможно в направлении "
                     "Красногвардейское",
                     "На юг от Красноперекопск в направлении Первомайское БПЛА",
                     "Крайне большое количество БПЛА на север области"]:
            with self.subTest(text=text):
                self.assertIsNone(ST.bearing_of(text))

    def test_direction_deep_in_a_long_text_is_ignored(self):
        """«#Сводка» на пів екрана з «на запад» у сьомому абзаці — не курс
        точки події. Шукається лише початок повідомлення."""
        text = "#Сводка / на утро. " + "Ночью противник атаковал. " * 12 + \
               "Продолжается продвижение на запад."
        self.assertGreater(len(text), ST.BEARING_SPAN)
        self.assertIsNone(ST.bearing_of(text))
        self.assertEqual(ST.bearing_of("Унеча - пролёт БПЛА на север. " + "х" * 300), 0)

    def test_first_direction_wins(self):
        self.assertEqual(ST.bearing_of("пролёты БПЛА на север, северо-восток"), 0)


class TestSourceRegionIsNotThePlace(unittest.TestCase):
    """«От <області>» — звідки летять; «в направлении г.X» — куди.

    Обидва випадки спіймано 9 вересня 2026 на Уралі: «Тобольск, Тюмень …
    от Свердловской области» ставило крапку в Єкатеринбурзі, а «от
    Михайловки в направлении г.Мелитополь» — у Мелітополі, бо «г.» рвало
    збіг прийменника з назвою. Значення сутностей — з газетира
    (`lookup` при центроїді області), не з памʼяті.
    """

    def _ent(self, text, etype, match, lat, lon, pop):
        return {"type": etype, "match": match, "pos": text.index(match),
                "lat": lat, "lon": lon, "geo_pop": pop,
                "geo_conf": "city-marker" if etype == "регіон" else "region"}

    def test_from_region_marker_is_a_source(self):
        t = ("Астраханская область - опасность по БПЛА от Волгоградской "
             "области.")
        p = {"text": t, "entities": [
            self._ent(t, "регіон", "Астраханская", 46.34968, 48.04076, 533925),
            self._ent(t, "регіон", "Волгоградской", 48.71378, 44.4976, 1013533)]}
        self.assertEqual(ST.point_entity(p)["match"], "Астраханская")

    def test_city_abbreviation_does_not_break_the_direction(self):
        t = "Группа БПЛА от Михайловки в направлении г.Мелитополь"
        p = {"text": t, "entities": [
            self._ent(t, "нп", "Михайловки", 47.26566, 35.22092, 28150),
            self._ent(t, "регіон", "Мелитополь", 46.84735, 35.38196, 148851)]}
        self.assertEqual(ST.point_entity(p)["match"], "Михайловки")

    def test_from_village_is_still_the_place(self):
        """Село після «от» — місце спостереження, правило на нього не діє."""
        t = "От Михайловки в сторону Мелитополь группа БПЛА"
        p = {"text": t, "entities": [
            self._ent(t, "нп", "Михайловки", 47.26566, 35.22092, 28150),
            self._ent(t, "регіон", "Мелитополь", 46.84735, 35.38196, 148851)]}
        self.assertEqual(ST.point_entity(p)["match"], "Михайловки")

    def test_first_city_marker_after_from_is_the_place(self):
        """Маркер міста на початку поста після «От» — місце, не джерело.

        Спіймано порівнянням сховищ до/після: «От Мариуполь в направлении
        Новоазовск, Таганрог» віддавало Таганрог, бо Маріуполь (тип «регіон»,
        маркер ТОТ_Донецьк) виключався як джерело, а решта — цілі руху.
        """
        t = "От Мариуполь в направлении Новоазовск, Таганрог"
        p = {"text": t, "entities": [
            self._ent(t, "регіон", "Мариуполь", 47.09514, 37.54131, 481626),
            self._ent(t, "нп", "Новоазовск", 47.11162, 38.08453, 12000),
            self._ent(t, "нп", "Таганрог", 47.23617, 38.89688, 253040)]}
        self.assertEqual(ST.point_entity(p)["match"], "Мариуполь")

    def test_drone_type_before_the_first_toponym_does_not_count(self):
        """«Хорнет: от Чаплынки в направлении Армянск» — тип апарата стоїть
        першим і має позицію, але перший ТОПОНІМ — Чаплинка, і вона місце."""
        t = "Хорнет: от Чаплынки в направлении Армянск"
        p = {"text": t, "entities": [
            {"type": "тип_бпла", "value": "Хорнет", "match": "Хорнет", "pos": 0},
            self._ent(t, "регіон", "Чаплынки", 46.36361, 33.53694, 9000),
            self._ent(t, "нп", "Армянск", 46.10905, 33.69248, 22000)]}
        self.assertEqual(ST.point_entity(p)["match"], "Чаплынки")

    def test_unresolved_word_before_the_first_toponym_does_not_count(self):
        """«Трассы от Мариуполь до Новоазовск»: «Трассы» витягується як назва
        без координати; перший РОЗВʼЯЗАНИЙ топонім — Маріуполь, і він місце."""
        t = "Трассы от Мариуполь до Новоазовск"
        p = {"text": t, "entities": [
            {"type": "нп", "value": "Трассы", "match": "Трассы", "pos": 0},
            self._ent(t, "регіон", "Мариуполь", 47.09514, 37.54131, 481626),
            self._ent(t, "нп", "Новоазовск", 47.11162, 38.08453, 12000)]}
        self.assertEqual(ST.point_entity(p)["match"], "Мариуполь")

    def test_city_marker_at_the_end_after_from_is_a_source(self):
        """«Знаменск / Астраханская область / … от Г. Волгоград» — джерело."""
        t = "Знаменск / Астраханская область / Еще БПЛА от Г. Волгоград"
        p = {"text": t, "entities": [
            self._ent(t, "нп", "Знаменск", 48.58333, 45.75, 29000),
            self._ent(t, "регіон", "Астраханская", 46.34968, 48.04076, 533925),
            self._ent(t, "регіон", "Волгоград", 48.71378, 44.4976, 1013533)]}
        self.assertEqual(ST.point_entity(p)["match"], "Астраханская")

    def test_lone_source_region_is_kept(self):
        """Як більше нічого нема — краще неточна крапка, ніж втрата події."""
        t = "Опасность по БПЛА от Волгоградской области"
        p = {"text": t, "entities": [
            self._ent(t, "регіон", "Волгоградской", 48.71378, 44.4976, 1013533)]}
        self.assertEqual(ST.point_entity(p)["match"], "Волгоградской")


@needs_gazetteer
class TestDirectionFixtureMatchesGazetteer(unittest.TestCase):
    """Літерали в TestDirectionTargetIsNotThePlace мають бути справжніми.

    Перша версія тих тестів була написана з памʼяті: шість констант із семи
    не збігались із газетиром, а «Белгорода» відрізнялось у чотири рази.
    Тест на вигаданих числах перевіряє не той відбір, що працює на даних.
    """

    def test_fixture_is_real(self):
        from tests.helpers import GAZ as GAZDIR
        gaz = GC.Gazetteer.load(GAZDIR / "RU.txt", GAZDIR / "UA.txt")
        for q, (lat, lon, pop) in TestDirectionTargetIsNotThePlace.GAZ.items():
            with self.subTest(query=q):
                cands = gaz.candidates(q, GC.THEATER)
                self.assertTrue(cands, f"{q}: газетир не дає кандидатів")
                best = max(cands, key=lambda c: c["pop"])
                self.assertEqual(best["pop"], pop)
                self.assertLess(GC.haversine((lat, lon),
                                             (best["lat"], best["lon"])), 1.0)


class TestDroneCount(unittest.TestCase):
    """Число апаратів — єдине число, яке йде у видах як число.

    `declared()["largest"]` друкується на сторінці, тому ціна хибного збігу
    тут найвища в проєкті. Стара регулярка `от\\s+(\\d+)\\s*БПЛА` брала 67.1%
    постів, де число взагалі є; решту locatorru пише інакше — «Фиксация 2
    БПЛА» (402), «пролёт 2 БПЛА» (328), «ещё 2 БПЛА» (34). Стало 83.4%.

    Заміряно на 15 добах: `largest` не змінився ЖОДНОЇ ночі — нове ловить
    лише дрібні числа (медіана 2), а `with_count` виріс (25 -> 51 за добу).

    Тексти дослівні з `data/`.
    """

    def test_locatorru_phrasings(self):
        for text, want in [
            ("Бабынинский район\nКалужская область\nФиксация 2 БПЛА", 2),
            ("Серпейск, Мещовский район, Калужская область - пролёт 2 БПЛА "
             "на северо-восток.\n📡\nЛокатор России -\n@locatorru", 2),
            ("Мигулинская, Верхнедонской район, Ростовская область - ещё "
             "2 БПЛА на Вешенская.\n📡\nЛокатор России -\n@locatorru", 2),
        ]:
            with self.subTest(text=text[:40]):
                self.assertEqual(ST.drones_of(text), want)

    def test_old_phrasing_still_works(self):
        self.assertEqual(ST.drones_of(
            "Шумячи, Смоленская область - фиксация от 2 БПЛА на север.\n📡\n"
            "Локатор России -\n@locatorru"), 2)

    def test_ministry_digest_is_not_a_sighting(self):
        """1629 збігів «N БПЛА» у корпусі — це саме такі зведення."""
        self.assertIsNone(ST.drones_of(
            "За прошедшую ночь силами противовоздушной обороны было "
            "уничтожено 76 БПЛА:\n🔺\n33 БПЛА над Саратовской областью;\n🔺\n"
            "17 БПЛА над акваторией Чёрного моря;"))

    def test_analytic_prose_is_not_a_sighting(self):
        """Ця фраза й показала, що тригеру потрібні межі слова.

        Без `\\b` тригер «от» збігався всередині «сосредот-от-очить», і
        аналітичний абзац зі зведення віддавав 1600 — тобто «найбільша група»
        тієї ночі стала б у дванадцять разів більшою за реальний максимум
        корпусу (130).
        """
        self.assertIsNone(ST.drones_of(
            "киевские дроны летят в таком количестве, что и тактическая "
            "ядерка им не нужна, если сосредоточить 1600 БПЛА "
            "(подтвержденный антирекорд, кстати) на узком тыловом участке"))

    def test_ban_words_must_touch_the_number(self):
        """Широка заборона зʼїдала спостереження — заміряно, 3 пости.

        «Приготовиться к сбитию» і «Всего от …» це не зведення, а звичайні
        повідомлення; слово зведення має стояти ВПРИТУЛ перед числом
        («было уничтожено 76 БПЛА»), а не будь-де у вікні.
        """
        self.assertEqual(ST.drones_of(
            "Кстово\nНижегородская область\nПриготовиться к сбитию\n"
            "Меры безопасности\nФиксация от 3 БПЛА в вашем направлении"), 3)
        self.assertEqual(ST.drones_of(
            "Всего от Днепропетровска вылетело от 15 БПЛА"), 15)

    def test_largest_number_of_the_post_wins(self):
        """Постів із двома валідними числами 12, у двох перше не найбільше."""
        self.assertEqual(ST.drones_of(
            "Бетлица — Хвастовичи\nИ далее в тыл\nКалужская область\n"
            "Фиксация 8 БПЛА\nЕще от 20 БПЛА в вашу сторону\n"
            "Соблюдаем меры безопасности!"), 20)

    def test_no_number_no_count(self):
        self.assertIsNone(ST.drones_of("Брянская область\nТревога по БПЛА"))


class TestUtype(unittest.TestCase):
    """Тип засобу — найточніше, що назвав текст: модель перед класом, УАБ
    перед ракетою, генеричний БпЛА — останній. Пастки — з вимірів по 268 565
    сирих постах (11 вересня 2026)."""

    def u(self, text):
        return ST.utype_of(text)

    def test_model_beats_class(self):
        self.assertEqual(self.u("Ракетная тревога связана с ракетами Фламинго"), "Фламінго")
        self.assertEqual(self.u("Ракетная опасность по ПКР Нептун с севера"), "Нептун")
        self.assertEqual(self.u("Тревога по БПЛА Хорнет"), "Хорнет")
        self.assertEqual(self.u("До утра возможны пуски КР «Фламинго», FP-9."), "Фламінго")
        self.assertEqual(self.u("ЗБИТО/ПОДАВЛЕНО РАКЕТУ Х-59"), "Х-59")

    def test_classes_in_order(self):
        self.assertEqual(self.u("Ракетная опасность"), "ракета")
        self.assertEqual(self.u("отбой ракетной опасности"), "ракета")
        self.assertEqual(self.u("ракетная опасность по крылатым ракетам"), "крилата ракета")
        self.assertEqual(self.u("Балістика на Київ!"), "балістична ракета")
        self.assertEqual(self.u("Пуски КАБ на Донеччину"), "УАБ")
        self.assertEqual(self.u("Работа РСЗО"), "РСЗО")
        self.assertEqual(self.u("Реактивний БпЛА курсом на Київ"), "реактивний БпЛА")
        self.assertEqual(self.u("Опасность по БПЛА и ФПВ"), "ФПВ")
        self.assertEqual(self.u("Тревога по БПЛА"), "БпЛА")
        self.assertEqual(self.u("Опасность по МРШ со сбросами"), "МРШ")

    def test_guided_bomb_is_not_a_missile(self):
        """«Авиационная ракетная бомбовая опасность» — УАБ, не ракета: те
        саме правило, що в routes.CLASSES і tags конфігу."""
        self.assertEqual(self.u("Авиационная ракетная бомбовая опасность"), "УАБ")
        self.assertEqual(self.u("Авиационная ракетно бомбовая опасность"), "УАБ")

    def test_place_names_are_not_weapons(self):
        """«Штормовое» — село в Криму (1173 пости), «Бобров» — місто на
        Воронежчині, «маршрута» містить «рута»."""
        self.assertEqual(self.u("Штормовое / Тревога по БПЛА"), "БпЛА")
        self.assertEqual(self.u("фиксация крылатых ракет «Storm Shadow»"), "Storm Shadow / SCALP")
        self.assertEqual(self.u("Бобров, Воронежская область - пролёт БПЛА."), "БпЛА")
        self.assertIsNone(self.u("по маршруту"))
        self.assertEqual(self.u("реактивной системы залпового огня"), "РСЗО")

    def test_jet_drone_beats_formal_missile_siren(self):
        """«Ракетная опасность» у РФ — формальний сигнал, який вмикають і на
        реактивні БпЛА: 284 пости з обома словами, обʼєкт названо явно."""
        self.assertEqual(self.u("Ракетная опасность / По реактивным БПЛА"), "реактивний БпЛА")
        self.assertEqual(self.u("отбой ракетной опасности. Опасность по реактивным БПЛА сохраняется"),
                         "реактивний БпЛА")
        # ракета з класом чи моделлю і далі вища за реактивний БпЛА
        self.assertEqual(self.u("реактивные БпЛА либо крылатые ракеты"), "крилата ракета")
        self.assertEqual(self.u("реактивные БпЛА, Фламинго"), "Фламінго")

    def test_jet_engine_is_not_always_a_drone(self):
        """«Реактивний» описує двигун, а не обʼєкт. Замір на 6105 постах зі
        словом «реактивн» дав чотири чужі контексти — літак (10), снаряд (6),
        «выходы» РСЗО (6), звук (5); усі вони не БпЛА."""
        # пілотований літак — не апарат (усі 10 постів про Одесу)
        self.assertIsNone(self.u("Одесса реактивный самолёт в направлении моря"))
        self.assertIsNone(self.u("Одесса фиксация реактивного самолёта"))
        self.assertIsNone(self.u("Одеса, реактивний літак у бік моря"))
        # пуски РСЗО з-під Слов'янська: «выход» — це постріл, не апарат
        self.assertIsNone(self.u("От Славянска реактивные выходы продолжаются"))
        self.assertIsNone(self.u("тяжёлый реактивный выход в направлении Горловки"))
        # почутий звук — не побачений обʼєкт
        self.assertIsNone(self.u("Реактивный звук от Бердянска ушел в направлении Ейск"))
        self.assertIsNone(self.u("Бердянский район Осипенко реактивный гул"))
        # той самий клас слів, що спіймана пастка «самолёт» (у даних 0 разів)
        self.assertIsNone(self.u("реактивная авиация ВКС"))
        self.assertIsNone(self.u("реактивный истребитель над Азовом"))
        # …але якщо обʼєкт названо поруч, виграє він, а не тиша
        self.assertEqual(self.u("возможно пролёты крылатых ракет «Фламинго». Реактивный звук."),
                         "Фламінго")
        self.assertEqual(self.u("20 реактивных снарядов РСЗО «HIMARS»"), "HIMARS")
        # СВІДОМО лишається реактивним БпЛА: швидка ціль у тилу РФ і пряма назва
        self.assertEqual(self.u("Беловский район, Курская область - реактивный пролёт"),
                         "реактивний БпЛА")
        self.assertEqual(self.u("реактивная воздушная цель в направлении Липецк"),
                         "реактивний БпЛА")
        self.assertEqual(self.u("группа БПЛА на реактивной тяге"), "реактивний БпЛА")

    def test_drone_with_rockets_is_a_drone(self):
        """«Тревога по БПЛА с неуправляемыми ракетами (Неуправляемый
        реактивный снаряд)» — Крим, 3 пости: обʼєкт це дрон, ракети на ньому
        це озброєння. Без правила тривога по дрону читалась як ракетна."""
        self.assertEqual(
            self.u("Мирное и близлежащие Тревога по БПЛА с неуправляемыми "
                   "ракетами ( Неуправляемый реактивный снаряд) Республика Крым"),
            "БпЛА")
        self.assertEqual(self.u("БпЛА з ракетами"), "БпЛА")
        # ТІЛЬКИ іменник: «с ракетной опасностью» — це дві загрози поруч,
        # і ракета серед них вища; прикметник дрону не належить
        self.assertEqual(self.u("Опасность по БПЛА с ракетной опасностью"), "ракета")
        self.assertEqual(self.u("Отбой по БПЛА — с ракетным ударом"), "ракета")
        # названа модель і далі вища за клас
        self.assertEqual(self.u("БПЛА с ракетами, Фламинго"), "Фламінго")

    def test_geran_copies_are_not_shaheds(self):
        """«Копии Герань» у російських каналах — українські апарати; підпис
        «Шахед» на карті ударів по РФ був би брехнею."""
        self.assertEqual(self.u("Джанкой с севера тревога по БПЛА. Возможны копии Герань"), "копія Герані")
        self.assertEqual(self.u("Отбой опасности по копии Герань Донецк ДНР"), "копія Герані")
        self.assertEqual(self.u("Работа БПЛА «Герань-2» (более 100 ед)"), "Шахед")

    def test_nothing_named_is_none(self):
        self.assertIsNone(self.u("Взрывы в городе"))
        self.assertIsNone(self.u("Отработала ПВО"))
        self.assertIsNone(self.u(""))

    def test_event_carries_utype(self):
        cfg = ST.E.Config.load("configs/ru-monitor.yaml")
        st = ST.Store.__new__(ST.Store)
        post = {"channel": "vrv_radar", "id": 1, "date": "2026-09-11T00:38:00+00:00",
                "url": "https://t.me/vrv_radar/1", "entities": [],
                "text": "Старобельск / Ракетная опасность / Фиксации Фламинго"}
        self.assertEqual(ST.Store._event(st, post, cfg)["utype"], "Фламінго")


@needs_gazetteer
class TestWholeSubjectEventKeepsCoordinates(unittest.TestCase):
    """Подія про цілий субʼєкт не втрачає координат, але й не стає крапкою.

    Сторожа проти регресу, який я сам ледь не вкотив: перша версія правила
    «цілий субʼєкт — не крапка» ВІДСІВАЛА таке розвʼязання геть, і 1321 пост
    у вікні сховища лишався без координат зовсім — «Республика Чувашия —
    опасность по БПЛА», «Пуски БПЛА Одесса» (місто лежить у газетирі під
    записом області). Тепер координата є, а `geo_conf` — `centroid`, тож у
    привʼязку до цілей вона не йде (REGIONAL_FALLBACK).
    """

    @classmethod
    def setUpClass(cls):
        from tgmine import extract as E, geocode as GC
        cls.E, cls.GC = E, GC
        cls.cfg = E.Config.load(str(ROOT / "configs" / "ru-monitor.yaml"))
        cls.gaz = GC.Gazetteer.load(GAZ / "RU.txt", GAZ / "UA.txt")
        cls.a1 = cls.gaz.region_codes(cls.cfg.entities["регіон"], cls.cfg.geo)

    def _geocoded(self, text):
        posts = self.E.enrich([{"channel": "vrv_radar", "id": 1, "text": text,
                                "date": "2026-07-19T18:02:00+00:00",
                                "url": "https://t.me/vrv_radar/1"}], self.cfg)
        self.GC.geocode_posts(posts, self.gaz, self.cfg.geo,
                              aliases=self.cfg.geo_aliases, region_a1=self.a1)
        return posts

    def _event(self, text):
        st = ST.Store.__new__(ST.Store)
        return ST.Store._event(st, self._geocoded(text)[0], self.cfg)

    def test_subject_only_post_keeps_a_coordinate(self):
        """Головне тут — що координата НЕ зникає. Саме це я ледь не зламав."""
        for text in ("Республика Чувашия - опасность по БПЛА",
                     "Республика Адыгея - опасность по БПЛА."):
            with self.subTest(text=text):
                self.assertIsNotNone(self._event(text)["lat"], "координата зникла")

    def test_subject_is_area_not_point(self):
        """А тут — що це саме ПЛОЩА.

        Перевірено на пакеті з `git show`: до правки такий пост мав
        `geo_conf="region"` і повноцінну крапку, тобто цілий субʼєкт виглядав
        як розвʼязане місце. `assertIn(..., REGIONAL_FALLBACK)` тут не
        годиться — `region` до нього теж входить, і тест нічого не стеріг би.
        """
        for text in ("Республика Чувашия - опасность по БПЛА",
                     "Республика Адыгея - опасность по БПЛА."):
            with self.subTest(text=text):
                posts = self._geocoded(text)
                self.assertIsNone(ST.point_entity(posts[0]),
                                  "цілий субʼєкт не може бути крапкою події")
                st = ST.Store.__new__(ST.Store)
                self.assertEqual(ST.Store._event(st, posts[0], self.cfg)["geo_conf"],
                                 "centroid")

    def test_area_does_not_bind_to_a_target(self):
        """`near` рахується лише для координат, які справді вказують місце."""
        e = self._event("Республика Чувашия - опасность по БПЛА")
        self.assertIsNone(e["near"], "площа не привʼязується до цілі")


class TestRepeatedRegionMatch(unittest.TestCase):
    """Другий збіг тієї самої області — місце, лише коли іншого нема (BACKLOG §7).

    `entities_of` лишав із поста тільки ПЕРШИЙ збіг області, і місто-маркер
    після назви області губилось: «Саратовская область / Энгельс» падало на
    центр області. Тепер повторний збіг є (`extra`), але місцем стає лише
    запасним: далі в пості він здебільшого ціль чи перелік під загрозою, і
    за населенням перебивав село з першого рядка (126 регресів арбітра
    «названий район» на першій версії правки).
    """

    @classmethod
    def setUpClass(cls):
        from tgmine import extract as E, geocode as GC
        cls.E, cls.GC = E, GC
        cls.cfg = E.Config.load(str(ROOT / "configs" / "ru-monitor.yaml"))
        cls.gaz = GC.Gazetteer.load(GAZ / "RU.txt", GAZ / "UA.txt")
        cls.a1 = cls.gaz.region_codes(cls.cfg.entities["регіон"], cls.cfg.geo)

    def _event(self, text):
        posts = self.E.enrich([{"channel": "locatorru", "id": 1, "text": text,
                                "date": "2026-07-19T18:02:00+00:00",
                                "url": "https://t.me/locatorru/1"}], self.cfg)
        self.GC.geocode_posts(posts, self.gaz, self.cfg.geo,
                              aliases=self.cfg.geo_aliases, region_a1=self.a1)
        st = ST.Store.__new__(ST.Store)
        return ST.Store._event(st, posts[0], self.cfg)

    def test_city_after_region_name_is_the_place(self):
        for text, place in (("Саратовская область\nЭнгельс\nТревога по БПЛА", "Engels"),
                            ("Рязанская область\nРязань\nФиксация БПЛА", "Ryazan’")):
            with self.subTest(text=text):
                e = self._event(text)
                self.assertEqual(e["place"], place)
                self.assertEqual(e["geo_conf"], "city-marker")

    def test_later_city_does_not_beat_the_first_line(self):
        """Реальні пости locatorru, на яких перша версія правки ламалась."""
        for text, bad in (
                ("Лобановка, Климовский район, Брянская область - пролёты БПЛА со "
                 "стороны гг в сторону Унеча и далее в тыл, могут пройти через Клинцы.",
                 "Klintsy"),
                ("Алексеевка, Знаменский район, Тамбовская область - пролёт БПЛА.\n"
                 "Котовск, Тамбов, Дмитриевка, Мичуринск - внимание с указанного "
                 "направления.", "Tambov")):
            with self.subTest(text=text[:30]):
                e = self._event(text)
                self.assertNotEqual(e["place"], bad)
                self.assertNotIn(e["geo_conf"], ("centroid", "region-snap"))


class TestHomeRegion(unittest.TestCase):
    """Область поста — своя, а не перша названа (BACKLOG §7).

    Перша часто ціль: «… далее на Воронежскую область. / Белгородская
    область». Мітка й контекст пошуку НП брались із неї. Випадки — реальні
    пости; «лишається перша» стереже від зворотного: область-ціль, коли
    своєї пост не називає, міняти нема на що.
    """

    @classmethod
    def setUpClass(cls):
        from tgmine import extract as E, geocode as GC
        cls.E, cls.GC = E, GC
        cls.cfg = E.Config.load(str(ROOT / "configs" / "ru-monitor.yaml"))

    def _home(self, text):
        p = self.E.enrich([{"channel": "lpr1_treugolnik", "id": 1, "text": text,
                            "date": "2026-07-19T18:02:00+00:00", "url": ""}], self.cfg)[0]
        return self.GC.home_region(p)

    def test_label_line_beats_target(self):
        for text, want in (
                ("Скородное Губкинский ГО фиксации БПЛА на Губкин, и  далее возможно "
                 "на Воронежскую область.\nБелгородская область", "Бєлгородська"),
                ("От Великая Лепетиха в направлении на Мелитополь\nТревога по БПЛА\n"
                 "Херсонская область РФ", "ТОТ_Херсон"),
                ("Многочисленные фиксации БПЛА от Брянской области в направлении "
                 "Смоленской области\nКалужская область", "Калузька"),
                ("Козельский район\nУльяновский район\nКалужская область\n"
                 "Фиксация группы БПЛА", "Калузька"),
                # «на территории» — місце, а не рух
                ("Фиксации БПЛА на территории Белгородской области\nКурская область",
                 "Бєлгородська"),
                # «От X» першим — не завжди своє: Казантип маркер узяв за Казань
                ("От Казантипа на юго-восток\nФиксация БПЛА\nРеспублика Крым", "Крим"),
                ("От Орловское (район Воинка) в направлении Первомайское БПЛА. Низко\n"
                 "Республика Крым", "Крим")):
            with self.subTest(text=text[:40]):
                self.assertEqual(self._home(text), want)

    def test_target_lists_keep_the_first(self):
        """Переліки цілей і загроз — не підпис, мітка лишається першою."""
        for text, want in (
                ("Трубчевск и далее в направлении Брянск", "Брянська"),
                ("Навлинский район и далее на Брянск, Жуковку,\nСмоленскую область\n"
                 "Возможно фиксации реактивных БПЛА", "Брянська"),
                ("Массовые фиксации БПЛА в направлении\nТульская область\n"
                 "Калужская область и далее\nМосковская область\nТверская область",
                 "Тульська"),
                ("Очередная волна БПЛА в направлении Калужская область\n"
                 "Смоленская область\nТульская область и далее.", "Калузька"),
                ("Массовые фиксации БПЛА от Брянской области\nКурской области\n"
                 "Орловской области и далее в тыловые регионы", "Брянська"),
                ("Нижнетеплое\nСтанично-луганский МО\nТревога по БПЛА\n"
                 "И далее в направлении\nСтаница Луганская,\nТарасовский район\n"
                 "Ростовская область", "ТОТ_Луганськ"),
                ("Через Инжавино прошло более 4 БПЛА в сторону Кирсаново, Тамбовской "
                 "области.\nРеспублика Мордовия, Рязанская область - опасность по БПЛА",
                 "Тамбовська"),
                ("Опасность по БПЛА сохраняется:\n🔻\nКурская область;\n🔻\n"
                 "Брянская область;\n🔻\nКраснодарский край.", "Курська"),
                # місто-маркер сам у рядку — ціль, а не підпис
                ("Волноваха\nИ близлежащие\nТревога по БПЛА сохраняется\n"
                 "И далее в направлении Мариуполь\nНовоазовск\nТаганрог", "ТОТ_Донецьк"),
                ("Литвиновка\nБеловодский район ЛНР\nИ далее в направлении Чертковский "
                 "район\nРостовская область\nЕще группа БПЛА", "ТОТ_Луганськ"),
                ("Новотроицкое и близлежащие\nТревога по БПЛА\nИ далее на Геническ, "
                 "Арбатскую Стрелку,\nРеспублику Крым", "ТОТ_Херсон"),
                # підпис другого блоку зведеного поста не переписує перший
                ("Ленинский район\nБагерово\nКерченский полуостров\nКерчь\n"
                 "Крымский Мост\nОпасность по БПЛА\nТаманский полуостров\n"
                 "Тамань и близлежащие\nОпасность по БПЛА\nКраснодарский край", "Крим"),
                # «ЛДНР» — дві області, підписом не є
                ("Северодонецк, Лисичанск и близлежащие и далее на Луганск, Старобельск\n"
                 "Тревога по БПЛА\nот Кременной\nЛДНР", "ТОТ_Луганськ")):
            with self.subTest(text=text[:40]):
                self.assertEqual(self._home(text), want)


class TestRepeatedMatchAfterFromIsNotATarget(TestRepeatedRegionMatch):
    """Повторний збіг після «от» — джерело, а не «курс на X» (критична
    перевірка 22 вересня: 106 нових знаків прицілу, серед них у протилежний
    бік — «курс на Каховку» з «От Каховки в направлении Чаплынка»)."""

    def test_source_city_is_not_aimed(self):
        for text, city in (
                ("Херсонская область РФ\nОт Каховки в направлении Чаплынка, Скадовск и "
                 "близлежащие\nТревога по БПЛА", "Kakhovka"),
                ("Краснодарский край - ракетная опасность!\nОт Новороссийска до "
                 "Геленджика.", "Novorossiysk")):
            with self.subTest(text=text[:30]):
                e = self._event(text)
                self.assertFalse(e["aim"] and e["place"] == city, e["place"])

    def test_repeated_match_does_not_hide_launch_source(self):
        """Повторний збіг не займає позицію: джерело пуску лишається."""
        e = self._event("ДНР\nПуски БПЛА от Красноармейска в сторону Донецка")
        self.assertEqual(e["geo_conf"], "source", e["place"])
        self.assertEqual(e["scope"], "точка")

    test_city_after_region_name_is_the_place = None
    test_later_city_does_not_beat_the_first_line = None


class TestHomeRegionIsSearchContext(TestRepeatedRegionMatch):
    """Своя область — ще й контекст пошуку НП, не лише мітка (BACKLOG §7).

    «Ульяновский район / Калужская область» — у Калузькій є свій Ульяновський
    район, а маркер Ульяновської ловить прикметник першим. Доки контекстом
    пошуку була перша названа область, район знаходився в Ульяновській за
    600 км (136 подій vrv_radar), «Дзержинский район / Калужская» — у
    Нижегородській (57).
    """

    def test_district_is_searched_in_the_named_region(self):
        for text in ("Ульяновский район\nКалужская область\nФиксация БПЛА",
                     "Дзержинский район\nКалужская область\nФиксация БПЛА"):
            with self.subTest(text=text):
                e = self._event(text)
                self.assertEqual(e["region"], "Калузька")
                # не відкат на центр області за санітарною межею — сам район
                self.assertNotIn(e["geo_conf"], ("centroid", "region-snap"), e["place"])
                # Калузька область: ~53.3–55.3 пн., 33.5–37.3 сх.
                self.assertTrue(53.0 < e["lat"] < 55.5 and 33.0 < e["lon"] < 37.5,
                                (e["place"], e["lat"], e["lon"]))

    test_city_after_region_name_is_the_place = None
    test_later_city_does_not_beat_the_first_line = None


class TestReplyInheritsParentPlace(unittest.TestCase):
    """Відповідь на власний пост без свого місця — місце батька.

    Тексти — дослівні з locatorru (86704 -> 86705, 84168). Координати —
    літерали, як у `TestDirectionTargetIsNotThePlace`: тест не тягне газетир.
    """

    def _parent(self):
        t = ("Кучуры, Сенгилеевский район, Ульяновская область - ещё пролёты БПЛА "
             "на восток в сторону Сенгилей")
        return {"channel": "locatorru", "id": 1, "text": t, "entities": [
            {"type": "регіон", "value": "Ульяновська", "match": "Ульяновская",
             "pos": t.index("Ульяновская"), "lat": 54.3, "lon": 48.4, "geo_conf": "centroid"},
            {"type": "нп", "value": "Кучуры", "match": "Кучуры", "pos": 0,
             "lat": 54.02, "lon": 48.63, "geo_pop": 300, "geo_conf": "region"}]}

    def _reply(self, text, to="https://t.me/locatorru/1"):
        return {"channel": "locatorru", "id": 2, "text": text, "reply_to": to,
                "entities": []}

    def test_placeless_update_takes_parent_point_and_region(self):
        par, rep = self._parent(), self._reply("Продолжаются пролёты БПЛА.")
        self.assertEqual(ST.link_replies([par, rep]), 1)
        self.assertEqual(ST.point_entity(rep)["value"], "Кучуры")
        self.assertEqual(GC.home_region(rep), "Ульяновська")
        self.assertEqual(rep["_reply_of"], "locatorru/1")

    def test_reply_with_own_place_is_left_alone(self):
        par = self._parent()
        rep = self._reply("Сызрань - опасность")
        rep["entities"] = [{"type": "нп", "value": "Сызрань", "match": "Сызрань",
                            "pos": 0, "lat": 53.15, "lon": 48.47, "geo_conf": "region"}]
        self.assertEqual(ST.link_replies([par, rep]), 0)
        self.assertEqual(ST.point_entity(rep)["value"], "Сызрань")

    def test_reply_to_other_channel_is_not_linked(self):
        par, rep = self._parent(), self._reply("Ещё фиксации БПЛА.",
                                               to="https://t.me/other/1")
        self.assertEqual(ST.link_replies([par, rep]), 0)

    def test_retraction_does_not_take_parent_place(self):
        par = self._parent()
        rep = self._reply("Ложные - на момент написания поста этих фиксаций уже не существовало")
        self.assertEqual(ST.link_replies([par, rep]), 0)

    def test_launch_parent_gives_its_source_not_target(self):
        t = "Пуски БПЛА от Днепропетровской области в сторону ЛДНР"
        par = {"channel": "locatorru", "id": 1, "text": t, "entities": [
            {"type": "регіон", "value": "Дніпропетровська", "match": "Днепропетровской",
             "pos": t.index("Днепропетровской"), "lat": 48.4, "lon": 35.0,
             "geo_conf": "source", "cc": "UA"},
            {"type": "регіон", "value": "ТОТ_Донецьк", "match": "ЛДНР",
             "pos": t.index("ЛДНР"), "lat": 48.0, "lon": 37.8, "geo_conf": "centroid"}]}
        rep = self._reply("Ещё пуски БПЛА, много.")
        ST.link_replies([par, rep])
        got = [e["value"] for e in rep["entities"] if e.get("inherited")]
        # лише джерело: область-ціль батька не успадковується
        self.assertEqual(got, ["Дніпропетровська"])


class TestMovingWordInSentence(unittest.TestCase):
    """Слово руху раніше в реченні — ціль, навіть не впритул (§16.2)."""

    def _post(self, text, names):
        ents = []
        for n, lat, lon, pop in names:
            ents.append({"type": "нп", "value": n, "match": n, "pos": text.index(n),
                         "lat": lat, "lon": lon, "geo_pop": pop, "geo_conf": "region"})
        return {"text": text, "entities": ents}

    def test_bare_na_after_from_is_target(self):
        p = self._post("От Вилино на Бахчисарай фиксация БПЛА",
                       [("Вилино", 44.85, 33.63, 1500), ("Бахчисарай", 44.75, 33.86, 27000)])
        self.assertEqual(ST.point_entity(p)["value"], "Вилино")

    def test_flight_na_is_target(self):
        p = self._post("Новая Мельница - пролёт БПЛА на Острогожск.",
                       [("Новая Мельница", 50.93, 39.1, 300), ("Острогожск", 50.86, 39.08, 33000)])
        self.assertEqual(ST.point_entity(p)["value"], "Новая Мельница")

    def test_city_abbreviation_does_not_end_sentence(self):
        t = "Нижний Поселок - пролёты далее на г.Ярославль."
        self.assertTrue(ST._moving_to(t, t.index("Ярославль")))

    def test_territory_is_not_movement(self):
        t = "БЕСПИЛОТНАЯ ОПАСНОСТЬ на территории муниципальных образований: г. Анапа"
        self.assertFalse(ST._moving_to(t, t.index("Анапа")))

    def test_line_under_dangling_direction_is_target(self):
        t = "Вилино\nТревога по БПЛА\nИ далее в направлении\nБахчисарай"
        self.assertTrue(ST._moving_to(t, t.index("Бахчисарай")))
        self.assertFalse(ST._moving_to(t, t.index("Вилино")))


class TestAlsoPlaces(unittest.TestCase):
    def _post(self, text, names, area=()):
        ents = []
        for n, lat, lon in names:
            ents.append({"type": "нп", "value": n, "match": n, "pos": text.index(n),
                         "lat": lat, "lon": lon, "geo_pop": 1000, "geo_conf": "region",
                         "geo_area": n in area})
        return {"text": text, "entities": ents}

    def test_list_gives_other_places(self):
        p = self._post("Шацк, Сасово, Касимов - опасность по БПЛА",
                       [("Шацк", 54.02, 41.7), ("Сасово", 54.35, 41.92), ("Касимов", 54.94, 41.39)])
        got = [e["value"] for e in ST.also_places(p, p["entities"][0])]
        self.assertEqual(got, ["Сасово", "Касимов"])

    def test_district_after_place_is_a_label(self):
        p = self._post("Клименково, Ровеньский район - пролёты БПЛА",
                       [("Клименково", 50.05, 38.9), ("Ровеньский", 49.9, 38.88)], area=("Ровеньский",))
        # у самого Клименкового крапка; район — підпис, навіть якщо далі 40 км
        p["entities"][1]["lat"] = 49.5
        self.assertEqual(ST.also_places(p, p["entities"][0]), [])

    def test_launch_post_has_no_also(self):
        p = self._post("Пуски самолётами от Коротич, Харьков",
                       [("Коротич", 49.95, 36.03), ("Харьков", 49.99, 36.23)])
        self.assertEqual(ST.also_places(p, p["entities"][0]), [])


class TestKurskIsNotACourse(unittest.TestCase):
    def test_kursk_words_are_not_movement(self):
        t = "Курская область - Льгов, Курчатов, Курск - опасность по БПЛА"
        for w in ("Льгов", "Курчатов", "Курск -"):
            self.assertFalse(ST._moving_to(t, t.index(w)), w)

    def test_course_on_is_movement(self):
        t = "От Санжаровки курсом на Красный луч"
        self.assertTrue(ST._moving_to(t, t.index("Красный")))

    def test_na_in_compound_names_is_not_movement(self):
        t = "Славянск на Кубани, Крымск, Абинск / Тревога по БПЛА"
        self.assertFalse(ST._moving_to(t, t.index("Крымск")))
        t = "Опасность на побережье: Анапа, Геленджик"
        self.assertFalse(ST._moving_to(t, t.index("Анапа")))


class TestLegs(unittest.TestCase):
    """Ланки руху поста (`legs_of`) — ті самі ролі, що й для крапки."""

    def _p(self, text, ents):
        out = []
        for n, typ, lat, lon, conf, area in ents:
            out.append({"type": typ, "value": n, "match": n, "pos": text.index(n), "lat": lat,
                        "lon": lon, "geo_conf": conf, "geo_area": area, "geo_pop": 1000})
        return {"text": text, "entities": out}

    def _legs(self, p):
        return [(a["match"], b["match"]) for a, b in ST.legs_of(p, ST.point_entity(p))]

    def test_place_to_target_and_chain(self):
        t = "Юдановка, Воронежская область - пролёт на Анна, Эртиль и далее на Тамбовскую область"
        p = self._p(t, [("Юдановка", "нп", 51.3, 40.1, "region", False),
                        ("Анна", "нп", 51.48, 40.43, "region", False),
                        ("Эртиль", "нп", 51.83, 40.8, "region", False),
                        ("Тамбовскую", "регіон", 52.7, 41.4, "centroid", True)])
        self.assertEqual(self._legs(p), [("Юдановка", "Анна"), ("Юдановка", "Эртиль"),
                                         ("Эртиль", "Тамбовскую")])

    def test_labels_after_target_are_not_targets(self):
        t = "Шептуховка и далее направлением на Кутейниково, Чертковский район, Ростовская область"
        p = self._p(t, [("Шептуховка", "нп", 49.4, 40.2, "region", False),
                        ("Кутейниково", "нп", 49.6, 40.6, "region", False),
                        ("Чертковский", "нп", 49.3, 40.2, "region", True),
                        ("Ростовская", "регіон", 47.7, 40.7, "centroid", True)])
        self.assertEqual(self._legs(p), [("Шептуховка", "Кутейниково")])

    def test_district_after_movement_is_a_target(self):
        t = "Верхнее Кузькино, Чернянский район - пролёты БПЛА примерно на Старооскольский район"
        p = self._p(t, [("Верхнее Кузькино", "нп", 50.9, 37.9, "region", False),
                        ("Старооскольский", "нп", 51.3, 37.8, "region", True)])
        self.assertEqual(self._legs(p), [("Верхнее Кузькино", "Старооскольский")])

    def test_word_before_is_not_a_label_owner(self):
        t = "Продолжается пролёт от Харьковской области в сторону Белгородской области"
        p = self._p(t, [("Харьковской", "нп", 49.6, 36.5, "centroid", True),
                        ("Белгородской", "регіон", 50.6, 36.6, "centroid", True)])
        p["entities"].insert(0, {"type": "нп", "value": "Продолжается", "match": "Продолжается",
                                 "pos": 0})
        self.assertEqual(self._legs(p), [("Харьковской", "Белгородской")])

    def test_summary_has_no_legs(self):
        t = "За прошедшую ночь уничтожено 512 БПЛА над территориями Белгородской, Курской областей"
        p = self._p(t, [("Белгородской", "регіон", 50.6, 36.6, "centroid", True),
                        ("Курской", "регіон", 51.7, 36.2, "centroid", True)])
        self.assertEqual(self._legs(p), [])


@needs_gazetteer
class TestBarePostKindFromContext(unittest.TestCase):
    """Голий пост (лише місця) — тривога; відповідь — вид батька (v27).

    До 22.09.2026 такий пост ставав «іншим» і на карту не йшов. Розмітка з
    контекстом (два розмітники, дві вибірки) читає його здебільшого
    тривогою; фіксацію від сусіда про те саме місце НЕ успадковуємо — на
    свіжій вибірці 7 правильних і 5 хибних (див. коментар у store.py).
    """

    @classmethod
    def setUpClass(cls):
        from tgmine import extract as E
        cls.E = E
        cls.cfg = E.Config.load(str(ROOT / "configs" / "ru-monitor.yaml"))
        cls.gaz = GC.Gazetteer.load(GAZ / "RU.txt", GAZ / "UA.txt")
        cls.a1 = cls.gaz.region_codes(cls.cfg.entities["регіон"], cls.cfg.geo)

    def _posts(self, rows):
        posts = [{"channel": ch, "id": i, "text": text, "reply_to": reply,
                  "date": f"2026-09-10T20:{i:02d}:00+00:00",
                  "url": f"https://t.me/{ch}/{i}"} for ch, i, text, reply in rows]
        posts = self.E.enrich(posts, self.cfg)
        GC.geocode_posts(posts, self.gaz, self.cfg.geo,
                         aliases=self.cfg.geo_aliases, region_a1=self.a1)
        ST.link_replies(posts)
        return posts

    def _events(self, rows):
        st = ST.Store.__new__(ST.Store)
        evs = [ST.Store._event(st, p, self.cfg) for p in self._posts(rows)]
        ST.context_kinds(evs)
        return evs

    def test_bare_detection(self):
        texts = {"Климово и близлежащие\nБрянская область": True,
                 "Оренбург\nОренбургская область\nМеры безопасности": True,
                 # «Учения» freeform ловить як назву, але в газетирі її нема
                 "Феодосия\nРеспублика Крым\nУчения": False,
                 "Белая Березка обстрел\nБрянская область": False}
        posts = self._posts([("lpr1_treugolnik", i + 1, t, None)
                             for i, t in enumerate(texts)])
        for p, (text, want) in zip(posts, texts.items()):
            with self.subTest(text=text):
                self.assertEqual(ST.is_bare(p), want)

    def test_bare_post_is_an_alert(self):
        e, = self._events([("lpr1_treugolnik", 1,
                            "Климово и близлежащие\nБрянская область", None)])
        self.assertEqual((e["kind"], e["scope"], e["kind_ctx"]),
                         ("тривога", "область", "—"))
        self.assertNotIn("_bare", e)

    def test_bare_reply_takes_parent_kind(self):
        par, rep = self._events([
            ("locatorru", 1, "Климово, Брянская область - фиксации БПЛА", None),
            ("locatorru", 2, "Климово, Брянская область",
             "https://t.me/locatorru/1")])
        self.assertEqual(par["kind"], "фіксація")
        self.assertEqual((rep["kind"], rep["scope"], rep["kind_ctx"]),
                         ("фіксація", "точка", par["id"]))

    def test_nearby_sighting_does_not_make_it_a_sighting(self):
        """Фіксація поруч у часі — не причина ставити крапку «тут бачили»."""
        _, e = self._events([
            ("vrv_radar", 1, "Климовский район\nБрянская область\nФиксация БПЛА", None),
            ("lpr1_treugolnik", 2, "Климово и близлежащие\nБрянская область", None)])
        self.assertEqual(e["kind"], "тривога")

    def test_reply_to_tactical_stays_off_the_map(self):
        """«Ещё 1.» під «Баба яга» — той самий тактичний дрон, а не тривога."""
        par, rep = self._events([
            ("lpr1_treugolnik", 1, "Климово Баба яга\nБрянская область", None),
            ("lpr1_treugolnik", 2, "Климово и близлежащие\nБрянская область",
             "https://t.me/lpr1_treugolnik/1")])
        self.assertEqual((par["kind"], rep["kind"], rep["kind_ctx"]), ("інше", "інше", None))

    def test_reply_takes_parent_type(self):
        par, rep = self._events([
            ("locatorru", 1, "Климово, Брянская область - фиксации Фламинго", None),
            ("locatorru", 2, "Климово, Брянская область",
             "https://t.me/locatorru/1")])
        self.assertEqual(rep["utype"], par["utype"])
        self.assertIsNotNone(rep["utype"])

    def test_parent_outside_the_batch_is_looked_up(self):
        """Щогодинний `--since 2d` бачить батька лише у своєму вікні."""
        par, = self._events([("locatorru", 1, "Климово, Брянская область - фиксации БПЛА", None)])
        st = ST.Store.__new__(ST.Store)
        rep = ST.Store._event(st, self._posts([("locatorru", 2, "Климово, Брянская область",
                                                 "https://t.me/locatorru/1")])[0], self.cfg)
        ST.context_kinds([rep], lookup={par["id"]: par}.get)
        self.assertEqual((rep["kind"], rep["kind_ctx"]), ("фіксація", par["id"]))

    def test_other_channel_is_not_a_parent(self):
        _, rep = self._events([
            ("vrv_radar", 1, "Климово, Брянская область - фиксации БПЛА", None),
            ("locatorru", 2, "Климово, Брянская область", "https://t.me/vrv_radar/1")])
        self.assertEqual(rep["kind_ctx"], "—")

    def test_parent_kind_maps_to_a_sighting(self):
        """ППО у батька — апарат там був: відповідь-продовження — фіксація."""
        par, rep = self._events([
            ("vrv_radar", 1, "Брянск\nБрянская область\nРабота ПВО по БПЛА", None),
            ("vrv_radar", 2, "Брянск\nБрянская область", "https://t.me/vrv_radar/1")])
        self.assertEqual((par["kind"], rep["kind"]), ("ППО", "фіксація"))

    def test_direction_word_is_not_bare(self):
        """«На Краснодар.» — ціль, а не місце: «на» не заповнювач."""
        p, = self._posts([("locatorru", 1, "На Краснодар.", None)])
        self.assertFalse(ST.is_bare(p))

    def test_area_only_bare_post_is_left_alone(self):
        e, = self._events([("lpr1_treugolnik", 1, "Брянская область", None)])
        self.assertEqual((e["kind"], e["kind_ctx"]), ("інше", None))

    def test_weak_geocode_does_not_make_an_event(self):
        """«Северный Кавказ» -> Severnyy у Москві (global): голий пост не стає
        тривогою з крапкою там."""
        e, = self._events([("kupolrussia", 1, "Северный Кавказ", None)])
        self.assertEqual(e["kind"], "інше")

    def test_fallback_sighting_not_in_ukraine(self):
        """Крапка фолбеку на підконтрольній Україні території — не подія."""
        e, = self._events([("locatorru", 1, "Ромны, Сумская область - 3 БПЛА на восток.", None)])
        self.assertEqual(e["depth"], 0)
        self.assertEqual(e["kind"], "інше")
        e, = self._events([("locatorru", 1, "Курск - над городом 3 БПЛА.", None)])
        self.assertEqual(e["kind"], "фіксація")

    def test_fallback_does_not_rescue_promo_from_noise(self):
        e, = self._events([("vrv_radar", 1, "Над городом Курск сейчас 3 БПЛА, будьте внимательны."
                            "\nПоддержите канал донатом https://pay.cloudtips.ru/p/01396e10", None)])
        self.assertTrue(e["promo_lines"] > 0)
        self.assertGreaterEqual(len(e["text"]), 25)
        self.assertTrue(e["noise"])

    def test_tactical_promo_stays_noise(self):
        """Збір коштів зі словом «ФПВ» — шум, хоч у ньому й «сбит»."""
        e, = self._events([("lpr1_treugolnik", 1, "Сбит очередной БПЛА над Севастополем, "
                            "ребятам нужны ФПВ и антидроновые ружья.\nПоддержите донатом "
                            "https://pay.cloudtips.ru/p/01396e10", None)])
        self.assertTrue(e["promo_lines"] > 0)
        self.assertTrue(e["noise"])

    def test_mirror_pair_stays_one_voice(self):
        """kupol переписує lpr1 без рядка загрози: копія з фолбеком ставала
        фіксацією при тривозі-оригіналі, і пара розбивалась (30 пар у v27)."""
        import tempfile
        posts = [{"channel": ch, "id": i, "text": text, "reply_to": None,
                  "date": f"2026-09-10T20:00:{s:02d}+00:00", "url": f"https://t.me/{ch}/{i}"}
                 for ch, i, s, text in [
                     ("lpr1_treugolnik", 1, 0, "4 БПЛА на Мелитополь с Запада\nТревога по БПЛА"),
                     ("kupolrussia", 2, 20, "4 БПЛА на Мелитополь с Запада")]]
        with tempfile.TemporaryDirectory() as d:
            st = ST.Store(root=d)
            st.build(posts, self.cfg, self.gaz, log=lambda *a: None)
            evs = [json.loads(l) for f in sorted(st.ev.glob("*.jsonl"))
                   for l in f.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([e["dup_of"] for e in evs if e["channel"] == "kupolrussia"],
                         ["lpr1_treugolnik/1"])

    def test_tactical_near_front_is_off_the_map(self):
        """Рішення оператора: тактичні дрони біля фронту — не на карту."""
        for text in ["Енакиево ДНР Баба Яга",
                     "Горловка ДНР опасность по БПЛА и ФПВ",
                     "Токмак\nОпасность по БПЛА и ФПВ\nЗапорожская область РФ",
                     "Погар Дартс подходит к Белевице! Срочно укрытия!\nБрянская область"]:
            with self.subTest(text=text):
                e, = self._events([("lpr1_treugolnik", 1, text, None)])
                self.assertEqual(e["kind"], "інше")

    def test_weak_geocode_does_not_decide_the_front(self):
        """«Любимовка» під Севастополем -> Любимівка на Херсонщині (global, 44
        км): найслабший геокод прифронт не визначає — ФПВ лишається."""
        e, = self._events([("lpr1_treugolnik", 1, "Любимовка\nОпасность по ФПВ", None)])
        self.assertEqual((e["geo_conf"], e["kind"]), ("global", "тривога"))

    def test_any_front_place_of_the_post_counts(self):
        """Крапка на Брянську (109 км), але Климово з того ж поста — кордон."""
        e, = self._events([("lpr1_treugolnik", 1, "Климово и близлежащие тревога по ФПВ\n"
                            "Брянск и близлежащие опасность по БПЛА действует", None)])
        self.assertEqual(e["place"], "Bryansk")
        self.assertEqual(e["kind"], "інше")

    def test_border_area_post_without_point_is_off_the_map(self):
        """Подія на центрі Брянської (107 км) — але пост про прикордоння."""
        e, = self._events([("locatorru", 1, "Брянская область - опасность по ФПВ", None)])
        self.assertIn(e["geo_conf"], ("centroid", "region-snap", None))
        self.assertEqual(e["kind"], "інше")

    def test_carrier_fpv_far_from_front_stays(self):
        """ФПВ із дронів-носіїв у Криму — удар у глибину, лишається."""
        e, = self._events([("lpr1_treugolnik", 1, "Севастополь\nТревога по БПЛА с Фпв", None)])
        self.assertEqual((e["kind"], e["region"]), ("тривога", "Крим"))
        e, = self._events([("vrv_radar", 1, "Новороссийск\nКраснодарский край\nФиксация FPV", None)])
        self.assertEqual(e["kind"], "фіксація")

    def test_kherson_front_by_distance(self):
        """Херсонщина: Олешки біля Дніпра — прифронт, Генічеськ — ні."""
        e, = self._events([("lpr1_treugolnik", 1, "Олешки\nОпасность по ФПВ\nХерсонская область РФ", None)])
        self.assertEqual(e["kind"], "інше")
        e, = self._events([("lpr1_treugolnik", 1, "Геническ\nТревога по БПЛА с Фпв", None)])
        self.assertEqual(e["kind"], "тривога")

    def test_worded_post_is_left_alone(self):
        e, = self._events([("lpr1_treugolnik", 1,
                            "Феодосия\nРеспублика Крым\nУчения", None)])
        self.assertEqual((e["kind"], e["kind_ctx"]), ("інше", None))


@needs_gazetteer
class TestRegionsOfPlaces(unittest.TestCase):
    """Область поста, коли текст її не назвав або назвав хибно (24.09.2026)."""

    @classmethod
    def setUpClass(cls):
        from tgmine import extract as E
        cls.E = E
        cls.cfg = E.Config.load(str(ROOT / "configs" / "ru-monitor.yaml"))
        cls.gaz = GC.Gazetteer.load(GAZ / "RU.txt", GAZ / "UA.txt")
        cls.a1 = cls.gaz.region_codes(cls.cfg.entities["регіон"], cls.cfg.geo)

    def _post(self, text, channel="lpr1_treugolnik"):
        posts = self.E.enrich([{"channel": channel, "id": 1, "text": text,
                                "date": "2026-09-14T18:02:00+00:00",
                                "url": f"https://t.me/{channel}/1"}], self.cfg)
        GC.geocode_posts(posts, self.gaz, self.cfg.geo, aliases=self.cfg.geo_aliases,
                         region_a1=self.a1, region_km=self.cfg.geo_km)
        return posts[0]

    def _event(self, text, channel="lpr1_treugolnik"):
        st = ST.Store.__new__(ST.Store)
        st._tidx = None
        return ST.Store._event(st, self._post(text, channel), self.cfg)

    def test_krymsk_is_kuban_not_crimea(self):
        """«Крымск» — місто Кубані; `Крым\\w*` забирав його в Крим (283 події)."""
        for text in ("Крымск и близлежащие / Краснодарский край / Тревога по БПЛА",
                     "Новороссийск и близлежащие от Абинска, Крымска / Опасность по БПЛА"):
            with self.subTest(text=text[:20]):
                regs = {x["value"] for x in self.E.entities_of(text, self.cfg)
                        if x["type"] == "регіон"}
                self.assertNotIn("Крим", regs)
                self.assertIn("Краснодарський", regs)
        regs = {x["value"] for x in self.E.entities_of(
            "Фиксации БПЛА на Крымском полуострове", self.cfg) if x["type"] == "регіон"}
        self.assertEqual(regs, {"Крим"})
        # кубанський Крымский район і в переліку районів — не Крим
        for text in ("Абинский, Крымский и Северский районы",
                     "Темрюкский, Крымский, Абинский  районы"):
            with self.subTest(text=text):
                self.assertNotIn("Крим", {x["value"] for x in self.E.entities_of(text, self.cfg)
                                          if x["type"] == "регіон"})

    def test_region_from_the_point_when_text_names_none(self):
        """«Курортный район / Санкт-Петербург», «Краснодар и близлежащие» —
        область з полігона (`region_pt`), бо крапку підпирає велике місто
        поста. Текстова `region` лишається порожньою: за нею маршрути
        відсівають тезок."""
        for text, reg in (("Курортный район\nСанкт-Петербург\nРабота ПВО по БПЛА",
                           "Ленінградська"),
                          ("Краснодар и близлежащие\nТревога по БПЛА", "Краснодарський"),
                          ("Кронштадтский район\nСанкт-Петербург\nРабота ПВО по БПЛА",
                           "Ленінградська")):
            with self.subTest(text=text[:20]):
                e = self._event(text, "vrv_radar")
                self.assertEqual((e["region"], e["region_pt"]), (None, reg))

    def test_namesake_guess_gives_no_region(self):
        """Без названої області крапка — вгаданий тезка: кримський
        «Красногвардейский район» — район Пітера, «Очаков» — село в Марій Ел.
        Такі області не дістають (рецензія v34)."""
        for text in ("Красногвардейский район опасность по БПЛА",
                     "Очаков фиксации БПЛА с выходом в Чёрное море",
                     "Трасса Таврида от Дубки до Комсомольское тревога по БПЛА"):
            with self.subTest(text=text[:20]):
                self.assertIsNone(self._event(text)["region_pt"])

    def test_weak_point_gives_no_region(self):
        """Вгадане за населенням (global) область не дає."""
        e = self._event("Любимовка\nОпасность по БПЛА")
        self.assertEqual(e["geo_conf"], "global")
        self.assertIsNone(e["region_pt"])

    def test_wide_radius_does_not_leave_the_subject(self):
        """Коло 750 км — лише для тезок у самій області: «Октябрьский,
        Республика Коми» не їде за Урал, «Архангельск, Республика Карелия» —
        не Архангельськ."""
        e = self._event("Октябрьский, Республика Коми - опасность по БПЛА", "locatorru")
        self.assertIn(e["region"], ("Комі",))
        if e["geo_conf"] not in ("centroid", "region-snap"):
            self.assertEqual(ST.point_region(e["lat"], e["lon"]), "Комі")
        e = self._event("Архангельск, Республика Карелия - опасность по БПЛА", "locatorru")
        self.assertNotEqual(e["place"], "Arkhangel’sk")

    def test_district_list_when_post_region_is_the_source(self):
        """«… Каменский районы … от ЛНР» — область поста джерело, район
        шукається в колі, а не в ЛНР (інакше — волгоградське село)."""
        p = self._post("Миллеровский, Чертковский, Тарасовский, Каменский районы / "
                       "Тревога по БПЛА от ЛНР")
        e, = [e for e in p["entities"] if e["type"] == "нп" and e["value"] == "Каменский"]
        self.assertTrue(e.get("geo_area"))
        self.assertEqual(ST.point_region(e["lat"], e["lon"]), "Ростовська")

    def test_wide_subject_reaches_its_far_towns(self):
        """Від якоря Комі до Воркути 716 км, від Петрозаводська до Лоухів 481:
        коло 400 км їх не діставало, і пост падав на центр субʼєкта."""
        for text, name in (("г.Воркута, Республика Коми - опасность по БПЛА", "Vorkuta"),
                           ("Инта, Республика Коми - опасность по БПЛА", "Inta"),
                           ("Лоухи, Республика Карелия - опасность по БПЛА", "Loukhi")):
            with self.subTest(name=name):
                e = self._event(text, "locatorru")
                self.assertEqual(e["place"], name)
                self.assertNotIn(e["geo_conf"], ("centroid", "region-snap"))

    def test_plural_districts_word_covers_the_list(self):
        """«Белоглинский, …, Кавказский, …, Тихорецкий  районы» — кожен пункт
        район, а не хутір-тезка на Ростовщині."""
        p = self._post("Экстренная информация РСЧС: БЕСПИЛОТНАЯ ОПАСНОСТЬ на территории "
                       "муниципальных образований: Белоглинский, Брюховецкий, Кавказский, "
                       "Новопокровский, Тихорецкий  районы. 14.09.2026")
        got = {e["value"]: e for e in p["entities"] if e["type"] == "нп" and "lat" in e}
        for name in ("Кавказский", "Белоглинский", "Тихорецкий"):
            with self.subTest(name=name):
                self.assertTrue(got[name].get("geo_area"), "має бути район")
                self.assertEqual(ST.point_region(got[name]["lat"], got[name]["lon"]),
                                 "Краснодарський")

    def test_district_list_after_a_city_is_not_its_label(self):
        """Кубанські райони за 100+ км від Армавіра — не підписи Армавіра, а
        райони Донецька — підписи Донецька."""
        e = self._event("Экстренная информация РСЧС: БЕСПИЛОТНАЯ ОПАСНОСТЬ на территории "
                        "муниципальных образований: г. Армавир, Белоглинский, Новопокровский, "
                        "Кавказский районы.")
        self.assertEqual(e["place"], "Armavir")
        self.assertGreaterEqual(len(e["also"]), 2)
        e = self._event("Донецк ДНР Петровский, Кировский районы и близлежащие / Опасность по БПЛА")
        self.assertEqual((e["place"], e["also"]), ("Donetsk", []))

    def test_single_far_district_stays_a_label(self):
        """Одиночне «Село, X район» лишається підписом і коли далеко:
        там далеко через хибний розвʼязок однієї з назв."""
        e = self._event("Ильичево,  Ленинский район  в сторону  Тавриды / Фиксация БПЛА / "
                        "Республика Крым")
        self.assertEqual(e["also"], [])

    def test_repeated_marker_after_from_is_a_source(self):
        """«…от Крымск, Абинск»: «Крымск» — повторний маркер області поста, і
        ланцюг джерел має дійти через нього до Абинська."""
        e = self._event("Ильский, Афипский, Краснодарский край - опасность по БПЛА от Крымск, "
                        "Абинск.", "locatorru")
        self.assertEqual(e["place"], "Il’skiy")

    def test_region_marker_in_a_district_list_is_a_district(self):
        """«Красноармейский» — маркер Кубані; у переліку «… районы» він має
        стати районом, а не хутором-тезкою на Ростовщині."""
        p = self._post("Экстренная информация РСЧС: БЕСПИЛОТНАЯ ОПАСНОСТЬ на территории "
                       "муниципальных образований: Абинский, Калининский, Красноармейский, "
                       "Северский  районы.")
        e, = [e for e in p["entities"] if e["type"] == "нп" and e["value"] == "Красноармейский"]
        self.assertTrue(e.get("geo_area"))
        self.assertEqual(ST.point_region(e["lat"], e["lon"]), "Краснодарський")

    def test_city_before_a_district_list_stays_a_city(self):
        """«г.Анапа, г. Новороссийск, Абинский, … районы»: Новоросійськ —
        місто, перелік районів після нього не робить його пунктом переліку
        (інакше він перебивав Анапу з першого місця)."""
        e = self._event("Экстренная информация РСЧС: БЕСПИЛОТНАЯ ОПАСНОСТЬ на территории "
                        "муниципальных образований: г.Анапа, г. Новороссийск, Абинский, "
                        "Крымский, Темрюкский районы.")
        self.assertEqual(e["place"], "Anapa")

    def test_source_list_gives_no_leg_between_sources(self):
        """«от Дубна, Клин», «со стороны Цимлянск, Волгодонск» — обидва
        джерела: ланки між ними нема (376 подій архіву мали таку). Стрілка —
        від ПЕРШОГО джерела, як і досі («От Туапсе, Агой, Небуг в сторону
        Сочи»)."""
        e = self._event("Редкино, Тверь, Конаково, Тверская область - опасность по БПЛА от "
                        "Дубна, Клин.", "locatorru")
        self.assertEqual(e["legs"], [])
        e = self._event("Опасность по БПЛА со стороны Цимлянск, Волгодонск в направлении "
                        "Зимовники, Ростовская область.", "locatorru")
        self.assertEqual([(l[0], l[4]) for l in e["legs"]], [("Tsimlyansk", "Zimovniki")])
        e = self._event("От Туапсе, Агой, Небуг в сторону Сочи, Адлер, Краснодарский край - "
                        "опасность по БПЛА.", "locatorru")
        self.assertEqual({(l[0], l[4]) for l in e["legs"]}, {("Tuapse", "Sochi"), ("Tuapse", "Adler")})

    def test_dash_between_sources_is_a_path(self):
        """«от Энергодар - Днепрорудное - Васильевка» — шлях, не перелік
        джерел: ланки лишаються."""
        e = self._event("Запорожская область РФ, еще фиксации БпЛА от Энергодар - Днепрорудное - "
                        "Васильевка и далее на юг")
        self.assertIn(("Enerhodar", "Dniprorudne"), [(l[0], l[4]) for l in e["legs"]])

    def test_target_point_gives_no_region(self):
        """Крапка-ціль руху («в направлении Краснодар») — не область поста,
        хоч місто й велике."""
        e = self._event("Опасность по БПЛА в направлении Краснодар", "locatorru")
        self.assertTrue(e["aim"])
        self.assertIsNone(e["region_pt"])

    def test_marker_inside_a_name_is_not_the_next_source(self):
        """Маркер «каховки» всередині «Новой каховки» — не наступне джерело."""
        e = self._event("От  Новой каховки в направлении Геническа фиксации БПЛА.\n"
                        "Херсонская область РФ")
        self.assertEqual([(l[0], l[4]) for l in e["legs"]], [("Nova Kakhovka", "Henichesk")])

    def test_same_leg_once(self):
        """Дві назви одного місця-цілі — одна ланка."""
        e = self._event("От Камышового шоссе в направлении Балаклавы, Балаклавской ТЭС\n"
                        "Фиксации БПЛА")
        pairs = [(l[1], l[2], l[5], l[6]) for l in e["legs"]]
        self.assertEqual(len(pairs), len(set(pairs)))
        self.assertTrue(pairs)
