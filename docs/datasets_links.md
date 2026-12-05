# Источники изображений в fruits-v011 и fruits-v012

Датасеты
https://drive.google.com/drive/folders/1NGybx2GQXQijF7hMF_LxMjuKUHzd1BRD?usp=sharing

Список составлен по `manifest.csv` и `archive-manifest.csv` внутри
`data/fruits-v011.zip` и `data/fruits-v012.zip`. В таблице указано число
кадров из каждого источника во всех размеченных разделах основного
манифеста. В скобках — число кадров в `train`. Обрезки отнесены к источнику
родительского изображения, а кадры из `images.zip` учтены как отдельная
поставка. Вложенная папка `archive/images` описана ниже.

| Исходный набор | Папка или метка в происхождении | v011 | v012 | Ссылка |
| --- | --- | ---: | ---: | --- |
| Duhok-FruitVeg16 (DFV16), YOLO Detection v1.0 | `01_YOLO_Detection`, `dfv16` | 1062 (608) | 1794 (1340) | [Zenodo](https://zenodo.org/records/22783222) |
| Fruits — Better Version Balance, v2 | `fruits-roboflow`, `roboflow` | 1445 (417) | 3713 (2685) | Точная публичная страница проекта не подтверждена |
| Fruit Images for Object Detection, Muhammed Buyukkinaci | `fruits-kaggle-`, `kaggle` | 171 (111) | 300 (240) | [Kaggle](https://www.kaggle.com/datasets/mbkinaci/fruit-images-for-object-detection) |
| FruitDet — Object Detection Dataset, sirunchained | `fruits-fruitdet`, `fruitdet` | 44 (34) | 57 (47) | [Размеченный набор на Hugging Face](https://huggingface.co/datasets/sirunchained/fruit-dataset-annotation), [исходные изображения](https://huggingface.co/datasets/sirunchained/fruit-dataset) |
| MetaFruit | `MetaFruit`, `metafruit` | 319 (15) | 633 (329) | [Kaggle](https://www.kaggle.com/datasets/jiajiali/metafruit) |
| LVIS Fruits And Vegetables Dataset, подборка Henning Heyen | `63 kinds of fruits`, `lvis_curated`, `lvis_reviewed` | 80 (67) | 109 (96) | [Kaggle](https://www.kaggle.com/datasets/henningheyen/lvis-fruits-and-vegetables-dataset) |
| Fruit Detection Dataset, Lakshay Tyagi | `Apple, Grapes, Pineapple, Orange, Banana, and Watermelon`, `fruit6` | 233 (233) | 1662 (1662) | [Kaggle](https://www.kaggle.com/datasets/lakshaytyagi01/fruit-detection) |
| 13 kinds of fruits | `13 kinds of fruits`, `fruit13` | 379 (379) | 5179 (5179) | Публичная страница не установлена. Исходный `sources/fruit13-SOURCE.txt` описывает набор как подборку из интернета |
| Pear640, проекты RTA и LatHort | `fruit-hard-datasets/03-pear640`, `pear640` | 112 (112) | 289 (289) | [Kaggle](https://www.kaggle.com/datasets/projectlzp201910094/pear640) |
| MinneApple, University of Minnesota | `fruit-hard-datasets/02-minneapple`, `minneapple` | 131 (131) | 131 (131) | [Репозиторий данных, DOI 10.13020/8ecp-3r13](https://doi.org/10.13020/8ecp-3r13), [страница университета](https://experts.umn.edu/en/datasets/minneapple-a-benchmark-dataset-for-apple-detection-and-segmentati/) |
| FruitSeg30 | `FruitSeg30`, `seg30`, `seg30_background` | 50 (50) | 335 (335) | [Публикация набора на Mendeley Data](https://data.mendeley.com/datasets/vkht8pfsp3/3) |
| fruits-detection, версия 2, workspace `fruits-cjt8j` | `fruits-detection.v2i.yolo26`, `rf_v2` | 23 (23) | 36 (36) | [Roboflow Universe](https://universe.roboflow.com/fruits-cjt8j/fruits-detection-gfeiq) |
| Переданный архив `images.zip` | `images.zip!`, `telegram_archive` | 320 (320) | 320 (320) | Происхождение кадров описано ниже |
| **Всего по основному манифесту** | | **4369 (2500)** | **14558 (12689)** | |

## Изображения из images.zip

Оба ZIP содержат по 528 кадров из переданного архива в `archive/images`.
Часть этих кадров и их обрезки также входят в основной манифест, поэтому
числа из таблицы и вложенного архива пересекаются. Префиксы исходных имён
и поле `annotation_source` в `archive-manifest.csv` позволяют проследить
происхождение и разметку каждого кадра.

- **440 файлов `dfv-*`** — кадры и обрезки DFV16. [Zenodo](https://zenodo.org/records/22783222)
- **39 файлов `oi-*`** — изображения Google Open Images. Ссылки на
  фотографии для перечисленных в атрибуции ID указаны в
  `sources/OpenImages-ATTRIBUTION.txt` внутри обоих ZIP. [Google Open Images](https://storage.googleapis.com/openimages/web/download.html)
- **41 файл `replay-*`** — повторно использованные кадры из Pear640 и
  шестиклассового Fruit Detection Dataset. [Pear640](https://www.kaggle.com/datasets/projectlzp201910094/pear640),
  [Fruit Detection Dataset](https://www.kaggle.com/datasets/lakshaytyagi01/fruit-detection)
- **8 файлов `reported-*`** — изображение одного банана и его
  производные варианты. Публичная ссылка на оригинал не установлена.
