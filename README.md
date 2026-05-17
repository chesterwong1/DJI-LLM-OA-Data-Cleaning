# DJI-OA 大模型数据清洗标注系统

多语言运动相机搜索词打标系统，支持 4 阶段规则引擎与批量并发处理。

## 功能

- 自动识别多语言搜索词（中/英/日/韩/德/法等）
- 4 阶段瀑布流判定：产品词/配件 → 品牌品类词 → 行业词 → 品牌独立
- 批量并发处理 + 唯一查询去重优化
- 降级处理：单条兜底、重试机制

## 技术栈

- Python 3.8+
- pandas, requests, openpyxl
- ThreadPoolExecutor 并发
- LLM API（Gemini 1.5 Flash）

## 运行方法

```bash
pip install pandas requests openpyxl
python DJI-OA.py input.xlsx
