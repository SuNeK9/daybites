# 食物资料来源与许可

食迹公开自建版的程序代码使用 [MIT 许可证](https://github.com/iur33/daybites/blob/main/LICENSE)。随程序分发的[营养资料](backend/daybites/infrastructure/foods.json)包含以下公开数据。再分发数据或衍生成果时，请保留相应的来源和授权声明。

## 食品營養成分資料集

衛生福利部食品藥物管理署 2026 [食品營養成分資料集](https://data.gov.tw/dataset/8543)（資料集 8543，20_2.csv，2026-10-05 快照）。

此開放資料依政府資料開放授權條款 (Open Government Data License) 進行公眾釋出，使用者於遵守本條款各項規定之前提下，得利用之。

[政府資料開放授權條款 第 1 版](https://data.gov.tw/license)

食迹选取有热量记录的条目，按整合编号汇总每 100 克可食部分的营养信息，整理样品状态和废弃率，并为部分原名和俗名增加简体写法。编号以 `tw:` 开头。

## FoodData Central

U.S. Department of Agriculture, Agricultural Research Service. [FoodData Central](https://fdc.nal.usda.gov/), 2019. [SR Legacy, April 2018](https://fdc.nal.usda.gov/download-datasets/).

USDA 以 [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) 发布这些数据，详见[数据来源说明](https://fdc.nal.usda.gov/api-guide/)。食迹按 FDC ID 汇总营养值，为部分名称补充中文译名和做法，并根据英文描述标记部分样品的生熟状态。编号以 `us:` 开头。

## 食迹的计算规则

`db:rice` 为本站熟米饭默认估算。`recipe:` 开头的是用上述食材配比演示的家常做法。译名、别名、排序、做法匹配、配比和用户餐食的换算由食迹处理，原始数据提供方未对这些结果背书。具体算法和复核步骤见[营养查询说明](docs/NUTRITION.md)。
