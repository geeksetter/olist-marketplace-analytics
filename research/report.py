"""Portable figures, a Russian report, and bounded reviewed data for its UI."""

import json
from decimal import Decimal

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import FuncFormatter

from research.extract import OUTPUT, ROOT, save_json

BLUE,TEAL,VIOLET,AMBER,RED,GRAY = "#2563EB","#0F766E","#7C3AED","#D97706","#DC2626","#64748B"
MONTHS=["янв","фев","мар","апр","май","июн","июл","авг","сен","окт","ноя","дек"]
MODEL_LABELS={"raw":"Без поправок", "adjusted":"Штат, категория, месяц, корзина",
              "after_receipt":"Только отзывы после получения",
              "with_duration":"Поправки + длительность доставки"}


def num(value,digits=0):
    return f"{float(value):,.{digits}f}".replace(",","\u202f").replace(".",",")


def pct(value,digits=2):
    return num(float(value)*100,digits)+"%"


def ci(row,percent=False):
    f=pct if percent else lambda value:num(value,2)
    return f"[{f(row['ci_low'])}; {f(row['ci_high'])}]"


def category(value):
    return "Без категории" if value=="__unknown__" else value.replace("_"," ")


def texts(r):
    d,ret,t=r["delivery"],r["retention"],r["time"]
    on,late=d["groups"]
    models={row["model"]:row for row in d["models"]}
    raw,adjusted,after=models["raw"],models["adjusted"],models["after_receipt"]
    rf=ret["funnel"]
    a,b=ret["category_rates"][:2]
    pair=ret["model"]["illustrative_pair"]
    pair_after=ret["after_day0_model"]["model"]["illustrative_pair"]
    standard={row["category"]:row for row in ret["standardized"]}
    raw_after={row["category"]:row for row in ret["after_day0_model"]["standardized"]}
    p0,p1=t["periods"]
    g=t["growth"]
    def pp(value):return num(float(value)*100,2)+" п.п."
    section1={
      "title":"Опоздания связаны с низкими оценками, но момент отзыва сильно меняет величину различия",
      "body":f"У {num(on['orders'])} заказов вовремя средняя последняя оценка — **{num(on['mean_score'],2)} из 5**, у {num(late['orders'])} опоздавших — **{num(late['mean_score'],2)}**. Разность «поздно минус вовремя» — {num(raw['estimate'],2)} балла, 95% ДИ {ci(raw)}. Оценки 1–2 встречаются в {pct(late['low_score_rate'])} против {pct(on['low_score_rate'])}; разрыв — {pp(late['low_score_rate']-on['low_score_rate'])}.\n\nПосле учёта штата, основной категории, месяца, стоимости и состава корзины разность составляет {num(adjusted['estimate'],2)} балла, 95% ДИ {ci(adjusted)}. Однако **{pct(late['before_receipt_reviews']/late['orders'])} отзывов опоздавших заказов оставлены раньше получения** ({num(late['before_receipt_reviews'])} из {num(late['orders'])}); для своевременных — {pct(on['before_receipt_reviews']/on['orders'])}.\n\nЕсли брать только отзывы после фактического получения, остаются {num(after['late_orders'])} опоздавших и {num(after['on_time_orders'])} своевременных заказов. С теми же поправками разность — **{num(after['estimate'],2)} балла**, 95% ДИ {ci(after)}. Направление связи сохраняется, величина существенно зависит от выбранного момента оценки.",
      "method":"Вопрос: связаны ли нарушение обещанного срока и длительность доставки с оценкой? Единица — заказ. Период покупок 01.02.2017–31.07.2018; только доставленные с позициями, известными покупкой/получением/обещанием, неотрицательной длительностью и оценкой. Опоздание — получение позднее обещанной календарной даты. Средние и доли 1–2; линейные модели средней оценки с фиксированными категориями, штатами и месяцами, log(1+стоимость), log(1+число позиций), числом категорий. 95% интервалы коэффициента кластеризованы по customer_unique_id. Доли имеют Wilson 95% интервалы. Отдельная модель добавляет фактическую длительность; это условное сравнение, не полный причинный эффект. Последний отзыв выбирается строго действующим ROW_NUMBER: ответ, создание, review_id по убыванию; все остальные отзывы остаются в core.",
      "limits":f"Из {num(d['funnel']['stable_completed_orders'])} доставленных заказов периода исключены {num(d['funnel']['missing_or_invalid_necessary_dates'])} без необходимых допустимых дат и {num(d['funnel']['missing_review_among_valid_dates'])} без оценки. У {num(d['funnel']['multiple_review_orders'])} анализируемых заказов несколько отзывов; заказ учитывается один раз. Исключение ранних отзывов меняет выборку и само может вносить смещение. Модели не устраняют различия ожиданий, продавцов, проблем товара и коммуникаций; шкала оценок порядковая. Корреляция не доказывает, сколько баллов принесёт ускорение доставки.",
      "action":"Проверить пилот более точного обещания срока и уведомлений о задержке. Заранее разделить оценку ожидания и оценку после получения, зафиксировать момент опроса; эффект на удовлетворённость оценивать экспериментом. На историческом разрыве нельзя обещать рост оценки на два балла."}
    section2={
      "title":"Категориальные различия повторов есть, но преимущество двух крупнейших категорий неустойчиво к правилу первого дня",
      "body":f"Полное 90-дневное окно имеют **{num(rf['eligible_people'])} человек**. Следующий доставленный заказ в любой категории сделали {num(rf['repeaters_90'])}, или **{pct(rf['rate_90'])}**, Wilson 95% ДИ [{pct(rf['rate_ci_low'])}; {pct(rf['rate_ci_high'])}]. Если повтор должен быть позже первого календарного дня, остаётся **{num(rf['after_day0_repeaters'])} человек — {pct(rf['after_day0_rate'])}**.\n\nДве крупнейшие по размеру когорты категории: {a['category']} — {num(a['repeaters_90'])}/{num(a['customers'])}, **{pct(a['rate_90'])}**, ДИ {ci(a,True)}; {b['category']} — {num(b['repeaters_90'])}/{num(b['customers'])}, **{pct(b['rate_90'])}**, ДИ {ci(b,True)}. После приведения к одинаковому составу по месяцу первой покупки, штату, стоимости и корзине — {pct(standard[a['category']]['standardized_rate'])} и {pct(standard[b['category']]['standardized_rate'])}. Разность второй категории с первой — {pp(pair['second_minus_first'])}, 95% ДИ [{pp(pair['ci_low'])}; {pp(pair['ci_high'])}].\n\nПри требовании возврата после первого дня эти стандартизованные доли — {pct(raw_after[a['category']]['standardized_rate'])} и {pct(raw_after[b['category']]['standardized_rate'])}; разность — **{pp(pair_after['second_minus_first'])}**, ДИ [{pp(pair_after['ci_low'])}; {pp(pair_after['ci_high'])}]. Интервал включает ноль: устойчивое преимущество первой из этой пары не подтверждено. В совокупности категориальные различия сохраняются: общий тест категории после поправок для этого строгого правила даёт p={ret['after_day0_model']['model']['omnibus_p_value']:.2g}. Это не означает, что каждая пара различается.",
      "method":"Гипотеза: частота следующего доставленного заказа за одинаковые 90 суток различается между категориями первого наблюдаемого заказа. Единица — человек customer_unique_id. Первая покупка найдена во всей истории; при совпадении времени первым служит наименьший order_id. Интервал следующей покупки [время первой; время первой+90 суток), индексный order_id исключён; другие заказы в то же мгновение допускаются. Начало когорты — 01.02.2017, окно должно полностью закончиться к 01.08.2018. Категория назначается по наибольшей стоимости позиций первой корзины, ничья — по ключу категории; так аудитории не пересекаются. Основной исход — повтор в любой категории, повтор в исходной категории рассчитан отдельно. Среди категорий с >=1000 зрелых людей применена логистическая модель; малые категории объединены только в модели в Other и сохранены отдельно в исходной таблице. Стандартизация усредняет модельную вероятность на общей зрелой популяции, 95% ДИ — дельта-метод с HC1; p сравнений с крупнейшей категорией скорректированы Holm. Иллюстративная пара выбрана по объёму, не по доле повторов.",
      "limits":f"Исключены {num(rf['first_purchase_before_start'])} человек с первой наблюдаемой покупкой до начала когорты и {num(rf['insufficient_90_day_followup_after_start'])} с недостаточным продолжением наблюдения. Фактические первые покупки от {rf['first_index_at'][:10]} до {rf['last_index_at'][:10]}; это не дата регистрации. Ранние заказы могут быть не видны в выгрузке. Несколько заказов первого дня могут быть разделением одной покупки; причина из этих таблиц неизвестна. Тесты исследовательские, не случайное назначение категории. Модели не измеряют рекламный канал, потребность в пополнении запасов или покупки за пределами Olist. Нет основания выбирать категорию-«победителя» для бюджета только по этой таблице.",
      "action":"Для теста повторной покупки использовать зрелые 90-дневные когорты и заранее решить, считается ли возврат в день первой покупки отдельным удержанием. Сегментацию по категории проверять внутри эксперимента с одинаковым сроком наблюдения, а не масштабировать кампанию по сырому рейтингу."}
    section3={
      "title":"Рост февраля–июля 2018 года в этой выборке объясняется прежде всего числом заказов",
      "body":f"В одинаковые шесть месяцев стоимость товаров выросла с **{num(p0['item_sales_brl'],2)} до {num(p1['item_sales_brl'],2)} BRL — на {pct(g['sales'])}**. Доставленных заказов стало {num(p1['orders'])} против {num(p0['orders'])}, рост {pct(g['orders'])}. Средний чек изменился с {num(p0['average_order_value_brl'],2)} до {num(p1['average_order_value_brl'],2)} BRL, или на {pct(g['aov'])}. Во всех шести сопоставимых месячных парах сумма 2018 года выше.\n\nСимметричная арифметическая декомпозиция относит **{pct(g['order_count_contribution_share'])} прироста стоимости** к числу заказов: {num(g['order_count_contribution_brl'],2)} из {num(g['sales_delta_brl'],2)} BRL. Остальные {num(g['aov_contribution_brl'],2)} BRL связаны с изменением среднего чека. Это разложение суммы, а не причина увеличения спроса.\n\nСостав тоже важен: сдвиг веса основных категорий × штатов даёт {num(g['mix_aov_contribution_brl'],2)} BRL изменения среднего чека, а изменения внутри тех же групп — {num(g['within_cell_aov_contribution_brl'],2)} BRL; вместе — {num(g['aov_delta_brl'],2)} BRL. Поэтому небольшой общий рост чека не следует трактовать как рост цены одинаковых товаров. Количество позиций на заказ изменилось с {num(p0['items_per_order'],3)} до {num(p1['items_per_order'],3)}, средняя стоимость позиции — с {num(p0['mean_item_price_brl'],2)} до {num(p1['mean_item_price_brl'],2)} BRL.",
      "method":"Единица — доставленный заказ с позициями, стоимость товаров без доставки. Сравниваются февраль–июль 2017 и 2018: в каждом месяце есть исходные покупки во все календарные дни. Январь 2017 исключён из парного сравнения из-за отсутствия дней 1–4; август и хвост — отдельно. S=N×A: вклад числа заказов ΔN×(A0+A1)/2, вклад чека ΔA×(N0+N1)/2. Для среднего чека используются непересекающиеся группы: десять основных категорий по общему числу заказов обоих периодов + Other, три крупнейших штата + Other. Основная категория назначается всей корзине по наибольшей стоимости, остальные категории не дублируют заказ. Mix=ΣΔw×среднее A; within=ΣΔA×среднее w. Ячейки и точные слагаемые сохранены. Для денежных итогов используется Decimal; суммы сверены с core.",
      "limits":"Это номинальные BRL и наблюдаемая выборка платформы, не весь рынок. Присутствие всех дней — диагностический признак, а не подтверждённый журнал полноты. Неизвестны трафик, рекламные расходы, изменения числа участников и охвата выгрузки. Прирост есть в шести парных месяцах и не сводится к одному пику; это не доказывает постоянный темп роста и не даёт прогноза. Доверительный интервал для полной суммы этой выгрузки не добавляется: основная неопределённость здесь — покрытие, а не случайная выборочная ошибка.",
      "action":"При обсуждении роста сначала проверять охват продавцов, трафик и конверсию; отдельно исследовать число заказов и корзину. Для проверки ценового решения сравнивать одинаковые товары и условия, а не общий средний чек разных корзин."}
    last_months=t["monthly"][-3:]
    aug,sep,oct=last_months
    section4={
      "title":"Нули продаж после августа и один ноябрьский пик не подтверждают падение спроса или сезонность",
      "body":f"В августе 2018 есть **{num(aug['source_orders'])} исходных заказов**, в сентябре — **{num(sep['source_orders'])}**, в октябре — **{num(oct['source_orders'])}**. В последних двух месяцах доставленных заказов нет. Последняя покупка с итоговым статусом delivered — **{t['last_completed_purchase'][:10]}**; после её времени наблюдаются ещё {num(t['orders_after_last_completed_purchase'])} заказов других статусов. Уже в конце августа дневной поток резко затухает: это видно по всем статусам, а не только по фильтру delivered.\n\nКалендарные даты источника заканчиваются 17.10.2018, но это **не означает полный период продаж до октября**. Сентябрь имеет покупки только в {num(sep['observed_days'])} из {num(sep['calendar_days'])} дней, октябрь — в {num(oct['observed_days'])} из {num(oct['calendar_days'])}. В ранней истории ноябрь 2016 отсутствует, январь 2017 начинается 5-го числа.\n\nДля основного сопоставления оставлены регулярные месяцы 01.02.2017–31.07.2018. В них только один ноябрь и нет двух полных годовых циклов. Гипотеза об устойчивой ежегодной сезонности **не подтверждена достаточным покрытием**; прогнозировать ежегодный ноябрьский всплеск по этому набору нельзя.",
      "method":"Единица — календарный день и месяц покупки. Отдельно считаются заказы всех статусов и доставленные, фактические дни с событиями, границы и распределение статусов. Месячный календарь включает отсутствующие месяцы с нулём наблюдаемых строк; это отсутствие в выгрузке, не доказательство отсутствия спроса. Дневной график дополняется нулевыми наблюдаемыми счётчиками в днях без строк, сохраняя пометку о непроверенной полноте. Консервативная граница наблюдения повторов — начало августа; данные не обрезаются и не исправляются.",
      "limits":"Без журнала выгрузки нельзя отличить прекращение сбора, изменение охвата и реальную остановку активности. Конец окна доставки также может смещать итоговые статусы. Отсутствующий ноябрь 2016 и слабая ранняя история исключают простое сравнение трёх ноября/годов. Никакое нулевое заполнение не восстанавливает пропущенные события.",
      "action":"До бизнес-вывода о падении получить журнал покрытия и сверку с независимым источником заказов. В отчётах помечать хвост как непригодный для сопоставления спроса; сезонность проверять на нескольких подтверждённых полных циклах."}
    duration=models["with_duration"]
    section1["body"]+=f"\n\nДлительность тоже связана с оценкой: средний срок — {num(on['mean_delivery_days'],2)} суток вовремя и {num(late['mean_delivery_days'],2)} при опоздании. В модели с одновременным учётом опоздания и состава заказа дополнительным суткам соответствует {num(duration['duration_estimate'],3)} балла, 95% ДИ [{num(duration['duration_ci_low'],3)}; {num(duration['duration_ci_high'],3)}]. Это условная линейная связь; она не означает, что сокращение срока на сутки причинно повысит оценку на эту величину."
    for section in (section1,section2,section3,section4):
        section["body"]=section["body"].replace("п.п..","п.п.")
    return {"lead":"Ниже — четыре вывода на исторических данных Olist. Самые важные различия зависят от того, когда измеряется оценка и что считается повторной покупкой. Рост сопоставимых месяцев наблюдается, но хвост выгрузки нельзя использовать как доказательство падения спроса.",
            "sections":[section1,section2,section3,section4]}


def figures(r):
    folder=OUTPUT/"figures"
    folder.mkdir(exist_ok=True)
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":11,"axes.spines.top":False,"axes.spines.right":False,
        "axes.edgecolor":"#CBD5E1","axes.labelcolor":"#334155","text.color":"#172554","xtick.color":"#475569",
        "ytick.color":"#475569","figure.facecolor":"white","axes.facecolor":"white","savefig.facecolor":"white"})
    def finish(fig,name,note):
        fig.text(.01,.01,note,fontsize=9,color=GRAY,va="bottom")
        fig.tight_layout(rect=[0,.065,1,.99])
        for extension in ("png","svg"):
            fig.savefig(folder/f"{name}.{extension}",dpi=180)
        plt.close(fig)
    d=r["delivery"]
    fig,axes=plt.subplots(1,2,figsize=(12.8,5.4),gridspec_kw={"width_ratios":[.75,1.5]})
    axes[0].bar([x["delivery"] for x in d["groups"]],[x["mean_score"] for x in d["groups"]],color=[TEAL,RED],width=.58)
    axes[0].set_ylim(0,5);axes[0].set_ylabel("Последняя оценка, из 5")
    axes[0].set_title("Вся выборка с необходимыми датами",loc="left",fontsize=12)
    for i,row in enumerate(d["groups"]):
        axes[0].text(i,row["mean_score"]+.12,f"{num(row['mean_score'],2)}\nn={num(row['orders'])}",ha="center",fontsize=10)
    rows=d["models"][::-1]
    for i,row in enumerate(rows):
        axes[1].errorbar(row["estimate"],i,xerr=[[row["estimate"]-row["ci_low"]],[row["ci_high"]-row["estimate"]]],
            fmt="o",color=VIOLET if row["model"]=="after_receipt" else BLUE,capsize=4,markersize=7)
    axes[1].set_yticks(range(len(rows)),[MODEL_LABELS[row["model"]].replace(", ",",\n",1) for row in rows],fontsize=10)
    axes[1].axvline(0,color=GRAY,lw=1);axes[1].set_xlim(-2.35,.08)
    axes[1].set_xlabel("Разность оценки: поздно − вовремя, баллы; 95% ДИ")
    axes[1].set_title("Направление сохраняется, величина зависит от момента отзыва",loc="left",fontsize=12)
    finish(fig,"01_delivery","Покупки 01.02.2017–31.07.2018. Один последний отзыв на заказ. Интервалы кластеризованы по человеку; связь наблюдательная.")

    rows=r["retention"]["category_rates"][:10][::-1]
    fig,ax=plt.subplots(figsize=(12.2,6))
    for i,row in enumerate(rows):
        ax.errorbar(row["rate_90"]*100,i+.11,xerr=[[(row["rate_90"]-row["ci_low"])*100],[(row["ci_high"]-row["rate_90"])*100]],fmt="o",color=BLUE,capsize=3)
        ax.errorbar(row["after_day0_rate"]*100,i-.11,
            xerr=[[(row["after_day0_rate"]-row["after_ci_low"])*100],[(row["after_ci_high"]-row["after_day0_rate"])*100]],
            fmt="s",mfc="white",color=VIOLET,capsize=3,markersize=6,zorder=4)
    ax.plot([],[],"o",color=BLUE,label="Все следующие заказы; Wilson 95% ДИ")
    ax.plot([],[],"s",mfc="white",mec=VIOLET,label="После первого дня; Wilson 95% ДИ")
    ax.set_yticks(range(len(rows)),[f"{category(row['category'])}   n={num(row['customers'])}" for row in rows])
    ax.set_xlim(0,6);ax.set_xlabel("Люди с повторным заказом за 90 суток, %")
    ax.set_title("Частота повторов чувствительна к правилу первого дня",loc="left",pad=16)
    ax.grid(axis="x",alpha=.22);ax.legend(loc="lower right",fontsize=9,frameon=False)
    finish(fig,"02_retention","10 крупнейших когорт по объёму, порядок не зависит от исхода. Повтор может быть в любой категории; срок наблюдения одинаковый.")

    fig,axes=plt.subplots(1,2,figsize=(12.4,5.1),gridspec_kw={"width_ratios":[1.7,1]})
    paired=r["time"]["paired_months"];x=np.arange(len(paired));width=.35
    axes[0].bar(x-width/2,[float(row["sales_2017"])/1e6 for row in paired],width,color=GRAY,label="2017")
    axes[0].bar(x+width/2,[float(row["sales_2018"])/1e6 for row in paired],width,color=BLUE,label="2018")
    axes[0].set_xticks(x,[MONTHS[row["month"]-1] for row in paired]);axes[0].set_ylabel("Стоимость товаров, млн BRL")
    axes[0].set_title("Каждый сопоставимый месяц 2018 года выше",loc="left",fontsize=12)
    axes[0].legend(frameon=False);axes[0].grid(axis="y",alpha=.15)
    g=r["time"]["growth"]
    values=[float(g["order_count_contribution_brl"])/1e6,float(g["aov_contribution_brl"])/1e6]
    axes[1].bar(["Число\nзаказов","Средний\nчек"],values,color=[TEAL,AMBER],width=.55)
    for i,value in enumerate(values):axes[1].text(i,value+.06,num(value,2),ha="center")
    axes[1].set_ylim(0,max(values)*1.18);axes[1].set_ylabel("Вклад в прирост, млн BRL")
    axes[1].set_title("Арифметическое разложение прироста",loc="left",fontsize=12)
    finish(fig,"03_sales","Февраль–июль обоих лет; delivered с позициями, без доставки. Номинальные BRL. Декомпозиция не устанавливает причину роста.")

    fig,axes=plt.subplots(2,1,figsize=(12,7.2),gridspec_kw={"height_ratios":[1,1.1]})
    rows=r["time"]["monthly"];dates=pd.to_datetime([row["month"] for row in rows])
    axes[0].bar(dates,[row["source_orders"] for row in rows],width=22,
        color=[BLUE if row["regular_comparison_month"] else GRAY for row in rows])
    axes[0].set_ylabel("Заказы всех статусов");axes[0].set_title("Наблюдаемая дата не гарантирует полноценный месяц",loc="left")
    ticks=list(dates[::3])
    if ticks[-1]!=dates[-1]:
        if (dates[-1]-ticks[-1]).days<60:ticks.pop()
        ticks.append(dates[-1])
    axes[0].set_xticks(ticks);axes[0].xaxis.set_major_formatter(mdates.DateFormatter("%m.%Y"))
    daily=pd.DataFrame(r["time"]["tail_daily"]).set_index("purchase_date")
    daily.index=pd.to_datetime(daily.index)
    daily=daily[["source_orders","orders"]].reindex(pd.date_range("2018-07-01","2018-10-17"),fill_value=0)
    axes[1].plot(daily.index,daily.source_orders,color=BLUE,lw=2,label="Все статусы")
    axes[1].plot(daily.index,daily.orders,color=TEAL,lw=1.5,ls="--",label="Доставленные")
    axes[1].axvline(pd.Timestamp("2018-08-01"),color=GRAY,ls=":",label="Консервативная граница исследования")
    axes[1].set_ylim(bottom=0);axes[1].set_ylabel("Наблюдаемые заказы за день")
    axes[1].set_xticks(pd.to_datetime(["2018-07-01","2018-07-15","2018-08-01","2018-08-15","2018-09-01","2018-09-15","2018-10-01","2018-10-17"]))
    axes[1].xaxis.set_major_formatter(mdates.DateFormatter("%d.%m"))
    axes[1].set_xlim(pd.Timestamp("2018-07-01"),pd.Timestamp("2018-10-17"));axes[1].legend(frameon=False,fontsize=9)
    axes[1].grid(axis="y",alpha=.18)
    finish(fig,"04_coverage","Нули означают отсутствие строк в этой выгрузке. Журнала полноты нет; нельзя интерпретировать хвост как измеренный нулевой спрос.")


def snapshot(r,story):
    metadata=json.loads((OUTPUT/"source.json").read_text())
    queries={}
    def add(name,rows,base,grain,definitions,methods):
        if name.startswith("delivery"):
            filters=["Покупки [2017-02-01, 2018-08-01)","delivered с позициями; необходимые допустимые даты и последняя оценка",
                     "Воронка исключений и вариант только после получения явно обозначены в строках/методе"]
        elif name.startswith("retention"):
            filters=["Первая наблюдаемая delivered покупка >= 2017-02-01","Полные 90 суток до 2018-08-01",
                     "Один человек — одна основная категория первой корзины; повтор может быть в любой категории",
                     "Для моделей: категории >=1000 зрелых людей, прочие в Other; исходные таблицы сохраняют все категории"]
        elif name.startswith("sales"):
            filters=["Февраль–июль 2017 и 2018","delivered с позициями; стоимость товаров без доставки, BRL"]
        else:
            filters=["Вся наблюдаемая история покупок 04.09.2016–17.10.2018","Все статусы и delivered отмечены отдельно",
                     "Для дневного хвоста: июль–октябрь 2018" if name=="coverage_daily" else "Наличие строк не является журналом полноты"]
        queries[name]={"rows":rows,"source":{"provider":"PostgreSQL","label":"Olist · существующий аналитический слой",
            "sql":metadata["queries"][base]["sql"],"tables":["core.orders","core.customers","core.order_items","core.products","core.sellers","core.order_payments","core.order_reviews",
                 "analytics.order_facts","analytics.item_facts","analytics.order_category_facts"],
            "files":["analytics/views.sql","docs/metrics.md","research/extract.sql","research/config.json","research/run.py","reports/research/results.json"],
            "grain":grain,"filters":filters,"metricDefinitions":definitions,
            "evidenceFlow":[{"title":"Источник","detail":"Семь оригинальных CSV Olist v2 → core → analytics. Запросы выполнены в одном REPEATABLE READ READ ONLY снимке."},
              {"title":"Расчёт Python","detail":methods},{"title":"Время чтения","detail":r["source_extracted_at_utc"]},
              {"title":"Связанные параметры SQL","detail":json.dumps(metadata["parameters"],ensure_ascii=False,default=str)}]},
            "methods":[{"language":"python","code":methods}]}
    models=[{**row,"label":MODEL_LABELS[row["model"]]} for row in r["delivery"]["models"]]
    add("delivery_groups",r["delivery"]["groups"],"orders","одна группа опоздания",[
        {"label":"Последняя оценка","definition":"Средняя последняя оценка по заказам с допустимыми датами; один заказ — один отзыв.","componentIds":["finding-delivery","chart-delivery"]}],
        "research.delivery.analyze: stable purchases [2017-02-01,2018-08-01); valid receipt and promised date, non-null last score; group by calendar lateness. See research/delivery.py.")
    add("delivery_models",models,"orders","одна модель разности оценки",[
        {"label":"Разность оценки","definition":"Коэффициент late в модели средней оценки; 95% кластерный ДИ по customer_unique_id.","componentIds":["finding-delivery","delivery-intervals"]}],
        "research/delivery.py: OLS score ~ late, then calendar/category/state/log basket controls, after-receipt subset, and duration sensitivity. Cluster covariance by person.")
    add("delivery_funnel",[d for d in [r["delivery"]["funnel"]]],"orders","одна воронка исключений по доставке",[
        {"label":"Анализируемые заказы","definition":"Регулярный период, delivered, допустимые необходимые даты, затем наличие последней оценки.","componentIds":["finding-delivery"]}],"research/delivery.py analyze: sequential sample predicates; counts reconcile to the stable completed population.")
    rates=[]
    standard={row["category"]:row for row in r["retention"]["standardized"]}
    for row in r["retention"]["category_rates"]:
        rates.append({**row,"label":category(row["category"]),"repeatRate":row["rate_90"],"afterDayRate":row["after_day0_rate"],
            "standardized_rate":standard.get(row["category"],{}).get("standardized_rate")})
    add("retention_rates",rates,"cohorts","одна основная категория первого заказа",[
        {"label":"Повтор за 90 суток","definition":"Человек с другим delivered заказом в [первая покупка, +90 суток), первое order_id исключено. Только зрелые люди; категория первичной корзины назначена один раз.","componentIds":["finding-retention","chart-retention","retention-intervals"]}],
        "research/retention.py: start_eligible & mature_90; aggregate people/events, Wilson 95% CI; GLM Binomial controlling first-month/state/log value/basket; standardized predictions on same eligible population; HC1 delta method; Holm for category contrasts.")
    model_rows=[]
    for variant,container in (("all_orders",r["retention"]),("after_first_day",r["retention"]["after_day0_model"])):
        pair=container["model"]["illustrative_pair"]
        lookup={row["category"]:row["standardized_rate"] for row in container["standardized"]}
        model_rows.append({"variant":variant,**pair,"first_standardized_rate":lookup[pair["first"]],
                           "second_standardized_rate":lookup[pair["second"]],"omnibus_p_value":container["model"]["omnibus_p_value"]})
    add("retention_models",model_rows,"cohorts","один исход иллюстративного сравнения",[
        {"label":"Разность вероятностей","definition":"Вторая по объёму категория минус крупнейшая, стандартизованные вероятности на общей зрелой популяции.","componentIds":["finding-retention"]}],"research/retention.py fit_comparison; two largest categories chosen by eligible N, same people in both outcome variants.")
    add("retention_funnel",[{**r["retention"]["funnel"],"after_day0_omnibus_p":r["retention"]["after_day0_model"]["model"]["omnibus_p_value"]}],"cohorts","одна воронка зрелости людей",[
        {"label":"Зрелая когорта","definition":"Первая наблюдаемая покупка не раньше 01.02.2017, полные 90 суток до 01.08.2018.","componentIds":["finding-retention"]}],"research/retention.py: mutually exclusive early/mature/immature classifications; no automatic deletion of input rows.")
    paired=[{**row,"label":MONTHS[row["month"]-1],"sales2017":float(row["sales_2017"])/1e6,"sales2018":float(row["sales_2018"])/1e6} for row in r["time"]["paired_months"]]
    add("sales_pairs",paired,"orders","одна пара одноимённых месяцев",[
        {"label":"Стоимость товаров","definition":"Сумма item_sales_brl доставленных заказов с позициями; в графике миллионы BRL, без доставки.","componentIds":["finding-sales","chart-sales"]}],
        "research/time_series.py: compare February–July 2017 and 2018, assert observed days match calendar days; sum Decimal item amounts, one order per row.")
    add("sales_summary",[{**r["time"]["growth"]}],"orders","одна симметричная декомпозиция двух периодов",[
        {"label":"Вклад количества и чека","definition":"ΔS=ΔN×(A0+A1)/2 + ΔA×(N0+N1)/2. Категория×штат: ΔA=ΣΔw×среднее A+ΣΔA×среднее w.","componentIds":["finding-sales"]}],
        "research/time_series.py: exact Decimal symmetric bridge; mutually exclusive primary-category top10+Other x state top3+Other cells; all contributions reconcile.")
    monthly=[{**row,"month":str(row["month"])[:10]} for row in r["time"]["monthly"]]
    add("coverage_monthly",monthly,"monthly","один календарный месяц всех статусов",[
        {"label":"Наблюдаемое покрытие","definition":"Число исходных заказов и дней с событиями. Наличие дней не является подтверждённой полнотой.","componentIds":["finding-coverage","chart-coverage","coverage-table"]}],
        "research/extract.sql monthly: calendar generate_series LEFT JOIN monthly counts, source and delivered separate. No-event month is zero observed rows, completeness unverified.")
    daily=[{**row,"date":str(row["purchase_date"])[:10]} for row in r["time"]["tail_daily"]]
    add("coverage_daily",daily,"daily","один день с исходными заказами",[
        {"label":"Дневной поток","definition":"Наблюдаемые исходные заказы всех статусов и delivered, дата покупки. Строки не доказывают полноту.","componentIds":["finding-coverage","chart-tail"]}],"research/extract.sql daily; no inferred demand or synthetic transactions; source rows retained at daily grain.")
    add("coverage_summary",[{"last_completed_purchase":r["time"]["last_completed_purchase"],
                            "orders_after_last_completed_purchase":r["time"]["orders_after_last_completed_purchase"]}],"orders","одна граница доставленных покупок",[
        {"label":"Последняя завершённая покупка","definition":"Максимальное время покупки среди delivered с позициями; другие статусы после этого времени считаются отдельно.","componentIds":["finding-coverage"]}],"research/time_series.py: max completed purchase timestamp; count subsequent raw orders, without treating them as measured demand coverage.")
    add("quality",[{"metric":key,"value":value} for key,value in r["quality"].items() if key!="original_controls"],"orders","одна проверка качества",[
        {"label":"Качество выборок","definition":"Ключи и пропуски проверяются на уровне заказа; исходные суммы независимо сверены с core.","componentIds":["report-quality"]}],"research/run.py analyze: assertions, missingness counts, raw controls. research/checks.sql independently reconstructs core samples.")
    return {"title":"Olist: доставка, повторы и границы роста", "status":"reviewed", "generatedAt":r["generated_at_utc"],
            "surface":"report","report":{},"filters":[],"queries":queries,"narratives":story}


def render(r):
    story=texts(r)
    figures(r)
    lines=["# Marketplace Analytics — исследование Olist","",story["lead"],"",
      "Источник: существующая PostgreSQL; исторические данные Olist v2. Аналитические определения из `docs/metrics.md` сохранены. Полная выгрузка: 99 441 заказ, 96 478 доставленных с позициями, 93 358 людей; границы покупок 04.09.2016–17.10.2018. Основной регулярный период: февраль 2017 — июль 2018. Это не данные о текущем состоянии рынка.",""]
    names=["01_delivery","02_retention","03_sales","04_coverage"]
    for i,(section,name) in enumerate(zip(story["sections"],names),1):
        lines += [f"## {i}. {section['title']}","",section["body"],"",f"![{section['title']}](figures/{name}.png)","",
                  "**Вопрос и метод.** "+section["method"],"","**Ограничения.** "+section["limits"],"",
                  "**Практическое значение.** "+section["action"],""]
    sensitivity=r["retention"]["same_population_90_vs_120"]
    lines += ["## Дополнительная проверка окна повторов","",
       f"На одной и той же базе из {num(sensitivity['people'])} людей, имеющих полные 120 суток, повтор за 90 суток есть у {num(sensitivity['repeaters_90'])} ({pct(sensitivity['rate_90'])}), за 120 — у {num(sensitivity['repeaters_120'])} ({pct(sensitivity['rate_120'])}). Нельзя сравнивать окна на разных зрелых популяциях как изменение поведения. Повтор в исходной категории за 90 суток есть у {num(r['retention']['funnel']['same_category_repeaters'])} из {num(r['retention']['funnel']['eligible_people'])}; это отдельная метрика, не общий повтор.","",
       "## Пригодность и прослеживаемость","",
       f"Ключ order_id уникален: {num(r['quality']['unique_order_ids'])} из {num(r['quality']['source_orders'])}. Среди delivered: нет фактической даты у {num(r['quality']['missing_delivery_date'])}, некорректных отрицательных сроков — {num(r['quality']['invalid_delivery_date'])}, нет последнего отзыва у {num(r['quality']['missing_latest_review'])}; основная категория неизвестна у {num(r['quality']['completed_unknown_category'])} заказов. Неизвестные категории сохранены. Заказов с несколькими категориями — {num(r['quality']['completed_multi_category_orders'])}. Дочерние связи агрегированы до заказа до соединения; денежные итоги согласуются с core. Исходные CSV не изменены.","",
       "95% интервалы описывают статистическую неопределённость при принятых предпосылках, а не полноту выгрузки и не причинность. Модели предполагают выбранную функциональную форму; стандартизация не делает категории случайно назначенными. Финальные статусы и последний отзыв известны на момент выгрузки, а не обязательно на дату окончания окна. Даты PostgreSQL без часового пояса сохраняются как в источнике; произвольные сдвиги не применяются.","",
       "- [Точные результаты и параметры](results.json).","- [SQL, параметры снимка и происхождение](source.json).",
       "- [Независимая сверка с core](validation.json).","- [Словарь и запуск воспроизводимого анализа](../../research/README.md).",
       "- [Выполненный ноутбук с кодом и графиками](analysis.ipynb).",
       "- Таблицы CSV рядом с отчётом содержат размеры всех групп, оценки, интервалы и декомпозиции; денежные суммы — в BRL, ставки — доли от 0 до 1.",""]
    (OUTPUT/"report.md").write_text("\n".join(lines))
    save_json(OUTPUT/"reviewed.json",snapshot(r,story))
    save_json(OUTPUT/"story.json",story)


if __name__=="__main__":
    render(json.loads((OUTPUT/"results.json").read_text()))
