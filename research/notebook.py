"""Create and execute the companion notebook with this Python interpreter."""

import json
import sys
from pathlib import Path

import nbformat as nbf
from nbclient import NotebookClient
from nbconvert import HTMLExporter
from jupyter_client import KernelManager

from research.extract import ROOT, OUTPUT, save_json
from research.report import texts


def main():
    result=json.loads((OUTPUT/"results.json").read_text())
    story=texts(result)
    md=nbf.v4.new_markdown_cell
    code=nbf.v4.new_code_cell
    cells=[md("# Marketplace Analytics: воспроизводимое исследование Olist\n\n## Краткие выводы\n\n"
        +"\n".join(f"{i}. {section['title']}." for i,section in enumerate(story["sections"],1))),
        md("## Контекст и методы\n\nИсточник — существующая PostgreSQL и определения `analytics`. Таблицы не меняются. SQL и параметры находятся в `research/extract.sql` и `research/config.json`.\n\n### Ключевые предпосылки\n\nОдин последний отзыв на заказ. 90 суток наблюдения для каждого человека; категория первого заказа назначается один раз. Сопоставимые продажи — февраль–июль 2017/2018. Статусы финальные, а не известные на дату покупки. Интервалы не исправляют неполноту и смещение отбора."),
        code("from pathlib import Path\nimport sys, json, math\nimport pandas as pd\nfrom IPython.display import display, Markdown, Image\n\nROOT = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p/'research/extract.sql').exists())\nif str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))\nfrom research.extract import load, save_json, OUTPUT\nfrom research.run import analyze\nfrom research.report import figures, texts, render\nfrom analytics.queries import json_value\nconfig = json.loads((ROOT/'research/config.json').read_text())\ndisplay(pd.DataFrame([{'Параметр': k, 'Значение': str(v)} for k,v in config.items()]))"),
        md("## Данные\n\nПри наличии проверенного частного кеша воспроизводится записанный снимок. На новом checkout сначала выполни `python -m research.run --env-file .env`, либо настрой `.env`: ячейка ниже прочитает PostgreSQL. Исходные идентификаторы не выводятся и не встраиваются в публичный отчёт."),
        code("offline = all((OUTPUT/'_cache'/f'{name}.parquet').exists() for name in ('orders','cohorts','monthly','daily'))\ndata, provenance = load(config, from_cache=offline)\nprint('Режим:', 'сохранённый снимок, SHA-256 проверены' if offline else 'новое чтение PostgreSQL')\nprint('Время исходного чтения UTC:', provenance['extracted_at_utc'])\ndisplay(pd.DataFrame([{'Набор': name, 'Строки': len(frame)} for name,frame in data.items()]))"),
        md("### Повторить расчёты и проверить совпадение\n\nМодели обучаются заново, а не читаются из сохранённого результата. Независимая сверка с исходными core выполняется отдельным `research.verify`."),
        code("computed = analyze(data, provenance, config)\nreference = json.loads((OUTPUT/'results.json').read_text())\nnormalized = json.loads(json.dumps(computed, default=json_value))\ndef equal_values(a, b):\n    if isinstance(a, dict):\n        return a.keys() == b.keys() and all(equal_values(a[k], b[k]) for k in a)\n    if isinstance(a, list):\n        return len(a)==len(b) and all(equal_values(x,y) for x,y in zip(a,b))\n    if isinstance(a, (int,float)) and not isinstance(a,bool):\n        return math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-10)\n    return a == b\nfor key in ('quality','delivery','retention','time'):\n    assert equal_values(normalized[key],reference[key]), key\nsave_json(OUTPUT/'results.json',computed)\nrender(computed)\nprint('Расчёты совпали с сохранёнными результатами; графики и отчёт обновлены.')\ndisplay(pd.DataFrame([{'Проверка': x, 'Статус': 'пройдена'} for x in computed['checks']]))"),
        md("## Результаты")]
    names=["01_delivery","02_retention","03_sales","04_coverage"]
    expressions=["pd.DataFrame(computed['delivery']['models'])[['model','n','late_orders','estimate','ci_low','ci_high']]",
                 "pd.DataFrame(computed['retention']['category_rates']).head(10)[['category','customers','repeaters_90','rate_90','ci_low','ci_high','after_day0_rate']]",
                 "pd.DataFrame(computed['time']['periods'])",
                 "pd.DataFrame(computed['time']['monthly']).tail(3)[['month','source_orders','orders','observed_days','calendar_days']]"]
    for i,(section,name,expression) in enumerate(zip(story["sections"],names,expressions)):
        cells += [md(f"### {i+1}. {section['title']}\n\n{section['method']}"),
                  code(f"display({expression})\ndisplay(Image(filename=str(OUTPUT/'figures/{name}.png')))"),
                  md(section["body"]+"\n\n**Ограничения.** "+section["limits"]+"\n\n**Практическое значение.** "+section["action"])]
    cells += [md("## Что делать с результатом\n\nПроверять точность обещания и коммуникации о задержках экспериментом; не переносить исторический разрыв оценки в обещанный эффект. Для удержания заранее зафиксировать правило первого дня и одинаковое окно. Рост суммы рассматривать через число заказов и состав корзины. Хвост и сезонность требуют подтверждённого покрытия.\n\nТочные результаты: `results.json`, независимые сверки: `validation.json`, SQL и параметры: `source.json`; инструкция в `research/README.md`."),
              code("validation = json.loads((OUTPUT/'validation.json').read_text())\nassert validation['status']=='passed'\nprint('Независимые raw-core сверки:', validation['status'])\nprint('Версии:', computed['versions'])")]
    nb=nbf.v4.new_notebook(cells=cells,metadata={"kernelspec":{"name":"python3","display_name":"Python (Marketplace Analytics)","language":"python"}})
    path=OUTPUT/"analysis.ipynb"
    nbf.validate(nb)
    manager=KernelManager(kernel_name="python3")
    manager.kernel_spec.argv=[sys.executable,"-m","ipykernel_launcher","-f","{connection_file}"]
    try:
        executed=NotebookClient(nb,km=manager,timeout=180,resources={"metadata":{"path":str(ROOT)}}).execute()
    finally:
        if manager.has_kernel:
            manager.shutdown_kernel(now=True)
    nbf.validate(executed)
    nbf.write(executed,path)
    html,_=HTMLExporter(template_name="lab",extra_template_basedirs=[
        str(Path(sys.prefix)/"share/jupyter/nbconvert/templates")],extra_template_paths=[
        str(Path(sys.prefix)/"share/jupyter/nbconvert/templates")]).from_notebook_node(executed)
    folder=OUTPUT/"notebook_preview"
    folder.mkdir(exist_ok=True)
    (folder/"index.html").write_text(html)
    save_json(OUTPUT/"notebook_validation.json",{"status":"passed","executed_top_to_bottom":True,
        "code_cells":sum(cell.cell_type=="code" for cell in executed.cells),
        "errors":sum(output.output_type=="error" for cell in executed.cells if cell.cell_type=="code" for output in cell.outputs),
        "recalculated_results_match":True,"kernel_python_version":executed.metadata.get("language_info",{}).get("version")})
    print("PASS executed notebook; reports/research/analysis.ipynb",flush=True)


if __name__=="__main__":
    main()
