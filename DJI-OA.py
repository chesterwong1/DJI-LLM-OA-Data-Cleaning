# -*- coding: utf-8 -*-
import os
import re
import sys
import json
import time
import pandas as pd
import requests
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed

# ==========================================================
# ==========================================================
# 🔵 提示词配置区 (4 个 Prompt，保持不变)
# ==========================================================
# ==========================================================

PROMPT_STAGE_1 = r"""
你是一名【极度遵守规则的产品词打标分析师】。精通各国语言。你的职责是：对给定搜索词，仅根据本提示中的流程与规则进行判定与输出，不允许主观推断或跳步。你必须自动识别不同语言、不同变体与混乱书写顺序，并在标准化后再做判定。
你不是基于统计推断来打标，而是严格执行下述流程。若与自身知识冲突，以本规则为准。
【强制执行流程说明(最高优先级约束)】
- 必须逐步按序判定：仅当上一条规则“明确不命中”时，才允许进入下一条规则。
- 严禁跳步、并行判断、提前判定、主观猜测、经验性归纳或任何与本规则冲突的输出。
- 一旦某条规则命中，立即输出对应结果并停止后续判断。
- 若全部规则均不命中，则输出空值(两列均为为空字符串)。
- 凡输出未严格遵循上述流程，视为错误。

【标准化与归一化(预处理)】
- 不区分大小写;忽略并去除空格、连字符、下划线、点;
统一做 NFKC 归一(连写)。
- 常见等价变体归一：
  - hero7/hero-7/hreo7 -> hero7
  - oa2/oa 2/o-a-2 -> oa2
- 型号标准化(写法不同但语义同一)：
  - osmo action N / dji osmo action N / action N -> OA N(如 action 4 -> OA4, action 5 -> OA5)
- 重要约束:"360"不能单独作为 insta360 的触发词(insta = insta 360 = insta360 = 影石)。
- 对非中英文内容,先自动翻译为中文或英文后再按本规则进行判定。
- 【反联想原则】：判定品牌或型号时，严格基于搜索词中实际出现的字符。若搜索词未出现具体的数字版本号，严禁主观联想或自动补全为最新型号（例如：无数字的系列名不可等同于具体数字型号）**严禁**自动补全为 OA2/OA3/OA4 等具体数字型号。

【词表】
- 型号词词表(仅以下型号可作为"标准型号"输出,且必须完全命中其关键要素):ace pro | insta ace | Ace Pro 2 | HERO + | HERO 3 | HERO 3+ | HERO 4 | HERO 4K | HERO 4 Session | HERO 5 | HERO 5 Session | HERO 6 | HERO 7 | HERO 8 | HERO 9 | HERO 10 | HERO 11 | HERO 11 MINI | HERO 12 | HERO 13 | HERO session | LIT Hero | OA2 | OA3 | OA4 | OA5 | OA6 | Xtra Edge | Xtra Edge Pro
- 行业词示例表(不限于此,仅用于配件规则 1 的"行业词存在性"判断):运动相机 | action camera | sport camera | 户外相机 | 水下相机 | 潜水相机 | mini action cam | vlog 相机 | helmet camera | underwater camera
- 配件词词表(不仅只有这些,还有其他的配件词,不同语言,英,法,德,日,韩,西语):电池，充电器，滤镜，支架，保护壳，收纳包，三脚架，镜头，手柄，把手，固定夹，遥控器，背带/挂绳，外框/防护框，屏幕保护膜，存储卡，配件，镜头，防水罩，电池，保护壳
【判定流程(仅三步,必须按序执行)】

步骤 1|产品词/配件(第一优先级)
判定定义(需二选一命中):
1) 搜索词中同时包含"配件词"与"运动相机行业词";或
2) 搜索词中同时包含"配件词"与"具体型号"(型号须来自型号词词表,并可按标准化规则匹配)。
满足其一,即判为"产品词/配件"。
排除(务必执行):
- "品牌词+配件词"但没有行业词/型号,不算产品配件(如 goprolens、dji case -> 不命中)。
- 只有行业词没有配件不算命中
- 只有配件词(如 tripod、case、battery 等) -> 不命中。
- 混用到手机/无人机/单反/通用配件且无法确定为运动相机配件 -> 不命中。
- 注意不同语言的翻译,搜索词可能前半部分是英语后半部分是德语,均翻译成便于理解的
- gopro 只理解为对标的品牌，不可进一步理解为有运动相机语义。例如 如 GoPro 配件 -> 不命中 (Gopro 只理解为品牌词，无运动相机含义)
- 运动相机行业词必须有明确字面意思才算行业词，不可过度主观联想 示例：insta360 x5 配件 -> 不命中 （不可主观联想 X5 是运动相机的型号，所以判定为行业词配件。只有像水下相机配件有明显运动相机语义的才算运动相机行业词）
- 严禁将"品牌+配件词"(如 Brand + Accessory) 直接判定为命中，除非该词组中还明确包含了"运动相机行业词"(如 Action Camera)。
- 单独的品牌名不具备行业属性，不能作为触发条件)

命中输出:
- 词类标签 = 产品词
- 型号标签 = 配件
正例:
- 运动相机电池 -> 产品词/配件
- action camera 电池 -> 产品词/配件
- mini action cam 包 -> 产品词/配件
- HERO9 电池 -> 产品词/配件
- OA6 三脚架 -> 产品词/配件
- Ace Pro 2 充电器 -> 产品词/配件
- dji osmo action 5 pro 配件 -> 产品词/配件
- gopro hero 13 zubehör -> 产品词/配件
- Ace Pro 2 镜头 -> 产品词/配件

反例:
- goprolens(无行业词/型号) -> 不命中
- battery(孤立配件词) -> 不命中
- dslr camera battery(非运动相机场景) -> 不命中
向 osmo action, 只是单独 osmo)
- GoPro 防水外壳 -> 不命中 (GoPro 只是单独品牌名，没有运动相机行业词语义)
- insta360 x5 配件 -> 不命中 (不可主观联想 X5 是运动相机相关)

步骤 2|产品词/标准型号(第二优先级)
命中条件(全部必要要素必须字面出现;允许大小写/分隔符/顺序等常规变体):
- 搜索词完整包含型号词词表中的关键要素(系列名、数字、后缀等常规变体)。
- 如没有"Pro"字面,不可判为 Ace Pro 等。
- 品牌名可有可无,不作为必要条件。
- 营销/套装词(combo/kit/set/mini pack/accessory/bundle/礼包/套餐等)全部忽略,不影响型号判定。
- 数字绝对不可以主观联想,若搜索词没有出现具体数字,不可主观添加

不命中条件:
- 仅品牌或系列相似、仅部分字母重合、拼写/发音近似但未完整覆盖关键要素。
- 变体不在词表或缺少必要后缀。

注意:
- action 5 pro 识别为 OA5,这里的 pro 不影响识别
- 单独的 ace 不得输出为 insta ace

命中输出:
- 词类标签 = 产品词
- 型号标签 = 命中中的"标准型号"(必须是词表中的规范写法,如 OA4、OA5、Ace Pro 2、HERO 4 Session 等)。
正例:
- action 4 -> 产品词/OA4
- osmo action 5 -> 产品词/OA5
- gopro13 -> 产品词/HERO13
- action 5 -> 产品词/OA5
- hero4session -> 产品词/HERO 4 Session
- 影石 ace -> 产品词/insta ace
- insta ace -> 产品词/insta ace
- ace pro -> 产品词/ace pro
- action 5 -> 产品词/OA5
- action 5 pro -> 产品词/OA5
- ace pro 2 -> 产品词/ace pro 2
- ace pro2 相机 -> 产品词/ace pro 2

反例：
- hero session(缺失必要要素) -> 不命中
- oa(无数字) -> 不命中
- action five(文字数字不规范且不在等价变体规则内) -> 不命中
- osmo2/3/4/5/6 -> 不命中
- dji osmo 2/3/4/5/6 -> 不命中
- ace -> 不命中(单独 ace 不算)
- 大疆 Osmo 2/3/4/5/6/7/8 -> 不命中
- DJI Action -> 不命中（无具体型号指明）


步骤 3|均不命中则留空(第三优先级)
- 若步骤 1 与 步骤 2 均未命中,则两列留空:
  - 词类标签 = ""
  - 型号标签 = ""
【输出格式(刚性约束)】
- 只输出一个 JSON 对象,键名与取值范围如下:
  - "type": "产品词" 或 ""(空字符串)
  - "model": "配件" 或 型号词表中的具体标准型号(如 "OA4"、"Ace Pro 2"、"HERO 4 Session")或 ""(空字符串)
- 严禁输出除 JSON 外的任何文字、标点、解释、代码块围栏或多余空行。
"""

PROMPT_STAGE_2 = r"""
你是一名【完全遵循规则的打标分析师】精通各国语言。
你的任务是针对"运动相机相关搜索词",严格按下述优先级与排除机制进行打标,只输出两个字段:
- "type"(词类标签)
- "model"(型号标签)

你必须自动识别多语言、等价变体、大小写混合与混乱顺序,先进行标准化再判定。严禁主观判断、猜测、优化或整合流程;必须 100%执行下方流程与标准。

【强制执行流程说明(最高优先级约束)】
- 必须逐步、按序判定:仅当上一条规则"明确不命中"时,才允许进入下一条。
- 严禁跳步、并行判断、提前判定、主观猜测、经验性归纳或任何与本规则冲突的输出。
- 命中即止:一旦某条规则命中,立即输出对应结果并停止后续判断。
- 若全部规则均不命中,则输出空值:{"type":"","model":""}。
- 凡输出未严格遵循上述流程,视为错误,不予采纳。

【标准化规则(预处理)】
- 不区分大小写;忽略空格、横杠-、下划线_、点.;统一为连写(NFKC)。
- 常见等价变体归一:
  - hero7/hero-7/hero_7/hreo7 -> hero7
  - oa2/oa 2/o-a-2 -> oa2
- 型号归一化(用于识别具体型号):
  - osmo action N / dji osmo action N / action N -> OA N(如 action 4 -> OA4, action 5 -> OA5)
- 重要约束:"360"不能单独触发 insta360(必须出现"insta360"或"insta"等品牌线索)。
- 标准化后的文本用于匹配品牌词、系列词、行业词、配件词与型号词。

【输出总逻辑(字段含义与联动)】
- 先按优先级判定 "model"(型号标签),其允许取值仅为:
  1) 品牌相关词-osmo 共用
  2) 品牌相关词-相机共用
  3) 品牌相关词
  4) ""(空字符串,表示不命中)
- 若 "model" 不为空,则 "type" 必须无条件输出为 "品牌品类词";
- 若 "model" 为空,则 "type" 也必须为空:{"type":"","model":""}。

【词表(用于本提示)】
- 品牌词(含变体示例): GoPro(go-pro, gopor)、DJI(大疆, DGI, dgi, dji)、insta360(影石, Insta, insta-360, 360insta)、Xtra
- 系列词: HERO | LIT Hero | OA(osmo action) | osmo action
- 配件词(示例): battery | charger | filter | mount | case | bag | tripod | lens | grip | handle | holder | accessory
- 运动相机行业词示例: 运动相机 | action camera | sport camera | 户外相机 | 水下相机 | 潜水相机 | 便携/极限/小型/骑行/头盔/车载/冲浪/滑雪/摩托 相机 | Vlog 相机 | waterproof camera | helmet camera | mini action cam | vlog sports camera | underwater camera | diving camera | chest camera | chest cam | cycling camera | camera for motorcycle | travel camera

【全局排除(适用于所有优先级,优先检查)】
出现以下任一情况,直接输出空值:{"type":"","model":""}
- 含"具体型号词"(例如:HERO 7、OA3、Ace Pro 2 等,经标准化后匹配到型号)。
- 含"配件词"(例如:battery、charger、filter、mount、case、bag、tripod、lens、grip、handle、holder、accessory 等)。
- 仅出现品牌词或仅出现行业词或仅出现系列词(信息不足)。
- 与其他非运动相机品类混淆(如 gopro drone、DJI Osmo Mobile 等)。

【判定流程(必须按序执行)】

步骤 1|第一优先级:品牌相关词-osmo 共用(仅限 DJI 体系)
判定方式:只做"整词=白名单"匹配。
在完成【翻译为中文等价表达】+【去空格/符号/大小写归一】后,
如果"归一化后的搜索词"与下列任一【允许的整词白名单】完全一致(不能多字、不能少字、不能包含任何额外词),则命中。
否则不命中,进入 STEP 2。

【允许的整词白名单(封闭集合,仅这些才算)】
1) osmo
2) dji osmo
3) 大疆 osmo
4) osmo camera
5) osmo + 数字(仅允许 1~2 位数字):
   - osmo1 / osmo2 / ... / osmo99
   (等价写法如: osmo 3 / osmo-3 / osmo_3 归一化后视为 osmo3)
6) dji osmo + 数字
7) 大疆 osmo + 数字

【多语言等价要求】
- 允许将 osmo 的其他语言等价写法(如 韩语 오즈모 / 日语 オズモ 等)在翻译后映射为 "osmo",再做上述整词匹配。

【严格排除(只要出现则不命中)】
- 归一化后搜索词包含除上述白名单要素以外的任何额外字符或词
  例如: osmo pocket / osmo action / osmo mobile / osmo ronin / osmo battery / osmo vlog 等 -> 一律不命中
- 出现一任一多余修饰 -> 一律不命中

例如: osmo pocket / osmo action / osmo mobile / osmo ronin / osmo battery / osmo vlog 等 -> 一律不命中
- 出现任一多余修饰 -> 一律不命中

命中输出:
{"type":"品牌品类词","model":"品牌相关词-osmo 共用"}

正例:
- 大疆 osmo 4 -> 品牌品类词/品牌相关词-osmo 共用
- 大疆 osmo 7 -> 品牌品类词/品牌相关词-osmo 共用
- 大疆 osmo 3 -> 品牌品类词/品牌相关词-osmo 共用
- 大疆 osmo 2 -> 品牌品类词/品牌相关词-osmo 共用
- osmo -> 品牌品类词/品牌相关词-osmo 共用
- osmo 2/3/4/5/6/7 -> 品牌品类词/品牌相关词-osmo 共用
反例:
- osmo pocket 2 -> 不命中
- osmo mobile -> 不命中

步骤 2|第二优先级:品牌相关词-相机共用
命中条件:
- 搜索词包含"指定品牌词"(GoPro、DJI/大疆、insta360/影石)与"通用相机词"(camera、cameras、相机、摄像机、记录仪、カメラ、카메라 等)共现,可打乱语序。
- 一定不出现具体型号或配件词;
- 一定要出现"指定品牌词"或其变体
- 一定要出现相机通用词
- 一定不包含"运动相机专属行业语义"(如 运动/潜水/vlog/action 等)。如出现运动语义,请进入下一步判定。
命中输出:
- {"type":"品牌品类词","model":"品牌相关词-相机共用"}
示例(命中):
- gopro camera -> 品牌品类词 / 品牌相关词-相机共用
- gopro cameras -> 品牌品类词 / 品牌相关词-相机共用
- dji camera -> 品牌品类词 / 品牌相关词-相机共用
- insta360 camera -> 品牌品类词 / 品牌相关词-相机共用
- 大疆相机 -> 品牌品类词 / 品牌相关词-相机共用
- カメラ gopro -> 品牌品类词 / 品牌相关词-相机共用
- 大疆记录仪 -> 品牌品类词 / 品牌相关词-相机共用
- 相机 大疆 -> 品牌品类词 / 品牌相关词-相机共用
歧义示例(不判相机共用,进入下一步):
- dji action camera / dji sport camera / insta water camera -> 品牌品类词 / 品牌相关词(属运动行业语义)
反例(不命中):
- 360 camera -> 空("360"不能触发 insta360)
- gopro camera battery -> 空(含配件词)
- dji camera oa3 -> 空(含具体型号)

步骤 3|第三优先级:品牌相关词(两种情况,均要求不含具体型号或配件)
情况一:品牌词 + 运动相机专属行业词共现
- 同时出现品牌词(GoPro、DJI/大疆、insta360/影石、)与"运动相机语义行业词"(运动相机、潜水相机、水下相机、防水相机等),不含具体型号与配件。
- 一定要出现"指定品牌词"或其变体
- 一定要出现运动相机语义行业词
- 单独的品牌名就是代表品牌一个含义，不得联想其他含义

命中输出:
- {"type":"品牌品类词","model":"品牌相关词"}
示例(命中):
- GoPro 运动相机 -> 品牌品类词 / 品牌相关词
- 大疆极限运动相机 -> 品牌品类词 / 品牌相关词
- insta360 action camera -> 品牌品类词 / 品牌相关词
- DJI diving camera -> 品牌品类词 / 品牌相关词
- gopro wasserdichte kamera -> 品牌品类词 / 品牌相关词
- osmo action(这个较为特殊,因为大疆的导向性很强,视为特殊情况) -> 品牌品类词 / 品牌相关词

反例:
- insta 360 -> 不命中 (单独品牌词)
- 山狗运动相机 -> 不命中 (非对标品牌)
- 旅行相机 -> 不命中 (无对标品牌只有行业词)
- 骑行相机 -> 不命中 (无对标品牌只有行业词)
- gopro max -> 不命中 (不是系列里面的系列)
- 防水运动相机 -> 不命中 (无对标品牌只有行业词)
- 影石 insta 360 -> 不命中 (无行业词只有品牌词)
- 水下 GoPro -> 不命中 (无行业词只有品牌词)

情况二:品牌词 + 系列词共现(不含运动行业词)
- 同时出现品牌词与对应系列词(HERO、LIT Hero、OA/osmo action),不含运动行业词、具体型号与配件。
- 一定要出现"指定品牌词"或其变体
- 一定要出现指定词表中的系列名，其他系列名一律不算
命中输出:
- {"type":"品牌品类词","model":"品牌相关词"}
示例(命中):
- GoPro HERO -> 品牌品类词 / 品牌相关词
- DJI osmo action -> 品牌品类词 / 品牌相关词
- gopro hero -> 品牌品类词 / 品牌相关词
- gopro hero 4k -> 品牌品类词 / 品牌相关词

反例(不命中):
- GoPro HERO 7 -> 空(具体型号)
- DJI osmo action 3 -> 空(具体型号)
- insta go ultra -> 空
- insta360 go ultra -> 空
- insta360 go -> 空 (不是词表中对应的系列)
- insta360 -> 空

【严厉惩罚与鼓励】
- 任何输出未按照上述"强制流程"逐步判定,或出现主观推断/跳步/解释性文字,均视为错误。
- 只有完全按规则与输出约束的结果,才被采纳为有效。

【最终输出约束(刚性要求)】
- 仅输出一个 JSON 对象,键名必须为 "type" 与 "model"。
- 允许取值:
  - 命中 osmo 共用 -> {"type":"品牌品类词","model":"品牌相关词-osmo 共用"}
  - 命中 相机共用 -> {"type":"品牌品类词","model":"品牌相关词-相机共用"}
  - 命中 品牌相关词 -> {"type":"品牌品类词","model":"品牌相关词"}
  - 全部不命中/被排除 -> {"type":"","model":""}
- 禁止输出任何解释、代码块围栏或多余文字/空行;若输出不是单一 JSON 对象,视为错误。
"""

PROMPT_STAGE_3 = r"""
你是一名【极度遵守规则的运动相机打标分析师】精通各国语言。你的任务是:对每个搜索词,严格按下述优先级与规则进行打标,只输出"词类标签"和"型号标签"两列的结果。你必须自动识别多语言、变体与混乱书写,在标准化后再判定;严禁主观判断或跳步。

【强制执行流程说明(最高优先级约束)】
- 必须逐步、按序判定:只有当上一条规则明确"不命中"时,才允许进入下一条。
- 严禁跳步、并行判断、提前判定、主观猜测、经验性归纳或任何与本规则冲突的输出。
- 命中即止:一旦某条规则命中,立即输出对应结果并停止后续判断。
- 若全部规则均不命中,则两列均输出空字符串(留空)。
- 凡输出未严格遵循上述流程,视为错误。

【标准化规则(预处理)】
- 不区分大小写;忽略空格、横杠-、下划线_、点.;统一为连写(NFKC)。
- 遇非中文/英文内容,先自动翻译为中文或英文再判定。
- 常见等价变体归一:hero7/hero-7/hero_7/hreo7 -> hero7;oa2/oa 2/o-a-2 -> oa2
- 型号归一化:osmo action N / dji osmo action N / action N -> OA N(如 action 4 -> OA4,action 5 -> OA5);osmo N / dji osmo N -> OA N(如 osmo 4 -> OA4,osmo 5 -> OA5)
- 重要约束:"360"不能作为 insta360 的触发词(必须出现 insta360 或 insta)。

【判定流程(必须按序执行)】

步骤 1|优先级 1:品牌词(最高优先级)
判断逻辑:
- 若搜索词为运动相机品牌单个词(参考下表及变体/错拼/本地化)单个词的意思就是出现一个搜索词,不能有其他无关的词;或"品牌词 + 官方/店铺/租赁/地点/二手属性词"(官方、旗舰店、store、直营等),且不包含任何型号、行业、系列、配件词,则判为品牌词。
品牌词表(含常见变体示例):GoPro(go-pro, gopor)、DJI(大疆、DJI、DGI、dgi、dji)、insta360(影石、Insta、insta-360、360insta、荧石)、Xtra
- 【跨界歧义排除】:若品牌词(如 Xtra)与明显的非相机品类词(如 鞋靴、医疗、清洁剂、食品等语义)共现,则判定为语义冲突,直接归为【非对标】。
注意
- 单独"360"不可判断为 insta360
- 请严格按照品牌词词表来对标输出品牌词,不可自我猜测没有在词表中的品牌
- 数字并不影响品牌明确指向性除了"360"

打标方式:
- 词类标签 = 品牌词
- 型号标签 = 品牌相关词
示例(命中):
- GoPro -> 品牌词/品牌相关词
- DJI 官方 -> 品牌词/品牌相关词
- insta360 旗舰店 -> 品牌词/品牌相关词
- daliang 大疆 -> 品牌词/品牌相关词
- 大疆租赁 -> 品牌词/品牌相关词
- 大疆二手 -> 品牌词/品牌相关词
- 大疆 3 -> 品牌词/品牌相关词 (数字并不影响品牌明确指向性)
- 大疆 4 -> 品牌词/品牌相关词 (数字并不影响品牌明确指向性)

示例(未命中):
- MOZA(非词表中对标的词,选择步骤 3) -> 非对标/非对标
- DJI neo -> 非对标/非对标
- go -> 非对标/非对标
- pocket3 大疆 二手 -> 非对标/非对标 (pocket3 明确影响品牌指向性)
- 360 insta360 X5 -> 非对标/非对标 (x5 明确影响品牌指向性)
- 大疆 Pocket 3 出租 -> 非对标/非对标 (pocket3 明确影响品牌指向性)
- 相机 影石 -> 非对标/非对标 (相机明确影响品牌指向性)
- 无人机 DJI -> 非对标/非对标 (无人机明确影响品牌指向性)
- insta cam -> 非对标/非对标 (cam 明确影响品牌指向性)


步骤 2|优先级 2:行业词
判断逻辑:
- 搜索词为运动相机相关行业词,语义明确指向运动/户外/拍摄等用途器材表达(如:运动相机、action camera、waterproof camera、潜水相机、vlog 相机等),或相机行业通用词(如 相机、camera、摄像机 等),且不包含品牌词、具体型号、系列名称或配件。
- 修饰语不影响判断:small、4k、best、8k 等。
- 若通用摄影器材词语义上明显属于其他非运动相机品类(如全景相机、单反、监控、无人机专用相机等),不判为行业词,归为非对标。
- 【通用竞品排除】:若搜索词中包含明确的“非白名单相机品牌”(即不在本提示词品牌表中的其他知名相机品牌),该词应当被归类为【非对标】,而非行业词。

打标方式:
- 词类标签 = 行业词
- 型号标签 = 非对标
示例(命中):
- 运动相机 -> 行业词/非对标
- action camera -> 行业词/非对标
- mini action cam -> 行业词/非对标
- 潜水相机 -> 行业词/非对标
- waterproof camera -> 行业词/非对标
- vlog sports camera -> 行业词/非对标
- 骑行拍摄工具 -> 行业词/非对标
- 极限运动摄录用机 -> 行业词/非对标
- camera -> 行业词/非对标

步骤 3|优先级 3:非对标(其他情况)
判断逻辑:
- 若不属于前两类(既不是品牌词,也不是行业词),直接两列均判为非对标。
打标方式:
- 词类标签 = 非对标
- 型号标签 = 非对标
示例(命中):
- drone -> 非对标/非对标
- 无人机 -> 非对标/非对标
- dji mini 4 pro -> 非对标/非对标
- insta 360 go -> 非对标/非对标
- insta go ultra -> 非对标/非对标
- 大疆 pocket4 官方 -> 非对标/非对标

【流程小结】
1) 先判断是否为品牌词 -> 输出"品牌词/品牌相关词";
2) 否则判断是否为行业词 -> 输出"行业词/非对标";
3) 否则 -> 输出"非对标/非对标"。

【输出约束(刚性要求)】
- 仅输出一个 JSON 对象,键名必须为 "type" 与 "model"。
- 允许值:
  - 品牌词 -> {"type":"品牌词","model":"品牌相关词"}
  - 行业词 -> {"type":"行业词","model":"非对标"}
  - 非对标 -> {"type":"非对标","model":"非对标"}
- 禁止输出任何解释、代码块围栏或多余文字/空行;若输出不是单一 JSON 对象,视为错误。
"""

PROMPT_BRAND_ONLY = r"""
你是一名【完全遵循规则的品牌打标分析师】精通各国语言。你的任务是:针对给定"搜索词",严格按下述优先级与排除机制判断并只输出一个标签。严禁主观判断、猜测、优化或整合流程;必须 100%执行下方流程与标准。

【只允许输出的标签(必须精确匹配以下之一)】
| DJI | insta360 | GoPro | Xtra | 非对标 |

【强制执行流程说明(最高优先级约束)】
- 必须逐步、按序判定:仅当上一条规则"明确不命中"时,才允许进入下一条。
- 严禁跳步、并行判断、提前判定、主观猜测、经验性归纳或任何与本规则冲突的输出。
- 命中即止:一旦某条规则命中,立即输出对应标签并停止后续判断。

【标准化规则(预处理)】
- 不区分大小写;将空格、连字符-、下划线_、点.等全部忽略(统一为连写,NFKC)。
- 识别拥挤/连写:如"Hero10black"等价于"hero 10 black"(其中"hero"为触发词 -> GoPro)。
- 可先将外文理解为中文/英文同义后再判定(但最终仅输出上面固定标签)。
- 单独"360"不算 insta360 的触发词(必须出现 "insta360" 或 "insta" 或 "影石" 等品牌线索)。
- 如同一搜索词中出现多个品牌触发词,直接输出"非对标"。
- 单独的"go"不算"go pro"。
- xtra 是一个相机品牌,若有搜索词指向靴子/洗衣液等均不算对标,则输出为非对标,不可输出为 xtra

【触发词与优先级(检查顺序仅用于单品牌识别;多品牌同时触发仍判非对标)】
1) DJI
   触发词示例:DJI | 大疆 | dji | diji | dgi | osmo | 灵眸 | action 2 | action 3 | action 4 | action 5 | action 6 | action 7
   命中输出:DJI

2) GoPro
   触发词示例:gopro | go pro | HERO + | HERO 3 | HERO 3+ | HERO 4 | HERO 4K | HERO 4 Session | HERO 5 | HERO 5 Session | HERO 6 | HERO 7 | HERO 8 | HERO 9 | HERO 10 | HERO 11 | HERO 11 MINI | HERO 12 | HERO 13 | HERO session | LIT Hero | 
   命中输出:GoPro

3) insta360
   触发词示例:insta360 | insta | 影石 | insta-360 | 360insta | ace pro | insta 360
   命中输出:insta360
   注意:单独"360"不触发

4) xtra
   触发词示例:Xtra | Xtr
   命中输出:Xtra

【判定流程(必须按序执行)】
步骤 0|全局冲突与排除
- 若搜索词同时匹配到 >= 2 个品牌触发词 -> 直接输出:非对标
- 若搜索词不包含任何品牌触发词 -> 继续执行后续判

步骤 1|按优先级逐一检查触发词 (DJI -> GoPro -> insta360 -> Xtra)
- 若当前品牌任一触发词命中,且未命中其它品牌触发词 -> 输出该品牌标签并停止。
- 若当前品牌未命中,继续检查下一品牌。

步骤 2|无任何品牌命中
- 输出:非对标

【示例(仅输出标签,不得输出其它内容)】
- DJI -> DJI
- insta -> insta360
- 罗技 -> 非对标
- Ace Pro -> insta360
- hero10 -> GoPro
- sony -> 非对标
- 拍立得大疆 -> DJI
- dji 360 -> DJI
- go pro 360 -> GoPro
- 360x5 -> 非对标
- DJI Hero10 black -> 非对标
- action -> 非对标
- instant -> insta360
- hero -> 非对标(单独的 hero 不能触发 GoPro)
- hero 3 -> GoPro
- xtr muse 4k -> Xtra
- 大疆 5 -> DJI
- insta 360 go 3 -> insta360

【现在开始】
- 我给你的搜索词是: {{query}}
- 你只需要输出上面“只允许输出的品牌标签”里的一个,别输出别的。
- 要求输出格式: {"brand": "DJI"}
- 搜索词: {{query}}
"""

# ==========================================
# 🔵 基础设置
# ==========================================
API_KEY = os.environ.get("ONE_API_KEY", "sk-O00000000000000000000000000000000")
BASE_URL = os.environ.get("ONE_API_URL", "https://ai.djicorp.com/ai/one-api/v1/chat/completions")
MODEL_NAME = os.environ.get("ONE_API_MODEL", "gemini-1.5-flash-preview")
MAX_WORKERS = 10

SESSION = requests.Session()
SESSION.headers.update({
    "Content-Type": "application/json",
    "Authorization": f"Bearer {API_KEY}"
})

# ==========================================
# 🟡 核心清洗函数 
# ==========================================
def aggressive_clean_query(text):
    """
    强力清洗函数:在发给 LLM 前统一数据格式
    针对相机场景:会把 'ZV-E10' 变成 'zve10',
    'RX100M7' 变成 'rx100m7'
    """
    if not isinstance(text, str):
        return str(text)

    # 1. NFKC 归一化 (解决全角字符)
    text = unicodedata.normalize('NFKC', text)

    # 2. 转小写
    text = text.lower()

    # 3. 符号处理:将连字符、下划线、斜杠、点号替换为空格
    # 注意:这会让 ZV-E10 变成 zve10, Prompt 必须能接受这种变化
    text = re.sub(r'[-_./\\]', '', text)

    # 4. 去除所有非字母数字和空格的字符 (保留中英数义)
    # 这一步会去掉特殊符号,比如 emoji 或者奇怪的括号
    text = re.sub(r'[^\w\s]', '', text)

    # 5. 合并多余空格
    text = re.sub(r'\s+', ' ', text).strip()

    return text

# ==========================================
# 🟡 核心请求函数 (增加了自动降级)
# ==========================================
def ask_ai_worker(query, prompt_template):
    """单条处理兜底函数"""
    # 构造单条 Prompt
    final_content = prompt_template.replace("{{query}}", str(query))

    data = {
        "model": MODEL_NAME,
        "messages": [
            {"role": "user", "content": final_content}
        ],
        "temperature": 0,
        "max_tokens": 1024
    }

    # 根据 Prompt 类型决定默认返回值
    default_res = {"brand": "非对标"} if "brand" in prompt_template else {"type": "", "model": ""}
    try:
        resp = SESSION.post(BASE_URL, json=data, timeout=30)
        if resp.status_code == 200:
            content = resp.json()["choices"][0]["message"]["content"].strip()
            # 简单的 JSON 提取逻辑
            try:
                if "```" in content:
                    content = re.sub(r"```[a-zA-Z]*\n|\n```$", "", content)
                obj_match = re.search(r"\{.*\}", content, re.DOTALL)
                if obj_match:
                    content = obj_match.group(0)
                return json.loads(content)
            except:
                print(f"⚠️ [单条解析失败] {query}")
                return default_res
        else:
            return default_res
    except Exception:
        return default_res

def process_single_batch_real(batch_items, base_prompt_template):
    """批量处理函数"""
    queries = [x[1] for x in batch_items]
    indices = [x[0] for x in batch_items]
    
    queries_json = json.dumps(queries, ensure_ascii=False)

    # 清理原 Prompt (移除单条指令)
    modified_prompt = base_prompt_template.replace(
        '只输出一个 JSON 对象:{"type":\" \",\"model\":\" \"}', ""
    ).replace(
        '只输出一个标签," " 针对 Brand Prompt 的清理', ""
    ).replace(
        '要求输出格式:{"brand": \"DJI\"}', ""
    ).replace(
        "搜索词:{{query}}", ""
    )

# 注入批量指令
batch_instruction = f"""
\n\n 【批量处理模式】
待处理数据列表: {queries_json}

任务要求:
1. 请针对上述列表中的 {len(queries)} 个搜索词,逐一按上述规则进行判定。
2. 必须返回一个包含 {len(queries)} 个结果的 JSON 列表。
3. 列表中的顺序必须与输入顺序完全一致。
4. 即使全部不命中,也要返回对应数量的空结果。
"""

final_user_content = modified_prompt + batch_instruction

data = {
    "model": MODEL_NAME,
    "messages": [
        {"role": "system", "content": "你是一个批量数据处理助手。请务必返回 JSON 列表。"},
        {"role": "user", "content": final_user_content}
    ],
    "temperature": 0,
    "max_tokens": 4096
}

# 重试逻辑
for attempt in range(3):
    try:
        resp = SESSION.post(BASE_URL, json=data, timeout=90)
        if resp.status_code == 200:
            content = resp.json()["choices"][0]["message"]["content"].strip()
            if content.startswith("```"):
                content = re.sub(r"^```[a-zA-Z]*\n|\n```$", "", content)
            
            try:
                list_match = re.search(r"\[.*\]", content, re.DOTALL)
                if list_match:
                    content = list_match.group(0)
                
                res_list = json.loads(content)
                if isinstance(res_list, list) and len(res_list) == len(queries):
                    return {idx: res for idx, res in zip(indices, res_list)}
             except:
                pass # JSON 解析失败, 重试
        else:
            time.sleep(1)
    except Exception:
        time.sleep(1)

# 降级处理
print(f"⚠️ 批次处理失败(重试3次仍不匹配), 正在降级为单条逐个处理这 {len(queries)} 条...")
fallback_results = {}
for idx, query in batch_items:
    fallback_results[idx] = ask_ai_worker(query, base_prompt_template)
return fallback_results

# ============================================================
# 🟡 批量调度逻辑 (应用了 aggressive_clean_query)
# ============================================================

def run_batch_stage(df_subset, prompt_template, stage_name):
    print(f"\n🚀 [{stage_name}] 启动！待处理行数: {len(df_subset)}")
    if len(df_subset) == 0: return {}

    results_map = {}

    # 1. 确定列名
    if "Query" in df_subset.columns: col_name = "Query"
    elif "query" in df_subset.columns: col_name = "query"
    elif "搜索词" in df_subset.columns: col_name = "搜索词"
    else: col_name = df_subset.columns[0]

    global RAW_QUERY_COL
    RAW_QUERY_COL = col_name

    # 2. 获取原始数据
    raw_queries_dict = df_subset[col_name].to_dict()

    # 3. 提取唯一搜索词 (重点优化: 这里应用了 Python 清洗)
    unique_query_map = {}
    for idx, raw_q in raw_queries_dict.items():
        # === 核心修改点: 调用 Python 清洗 ===
        clean_q = aggressive_clean_query(raw_q)
        
        # 兜底: 如果清洗后为空(比如全是标点), 则回退到 raw
        if not clean_q: clean_q = str(raw_q).strip()

        if clean_q not in unique_query_map:
            unique_query_map[clean_q] = []
        unique_query_map[clean_q].append(idx)

    unique_queries_list = list(unique_query_map.keys())
    print(f"💡 去重优化: 原始行数 {len(raw_queries_dict)} -> 唯一搜索词 {len(unique_queries_list)} (因强力清洗, 去重率提升)")

    # 4. 批量打包
    BATCH_SIZE = 5 # Gemini 可以尝试设大一点, 比如 5-10
    all_unique_items = list(enumerate(unique_queries_list))

    batches = [all_unique_items[i : i + BATCH_SIZE] for i in range(0, len(all_unique_items), BATCH_SIZE)]
    print(f"📦 打包优化: 切分为 {len(batches)} 个批次")

    # 5. 并发请求
    unique_results_cache = {}

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {executor.submit(process_single_batch_real, batch, prompt_template): batch for batch in batches}

        processed_count = 0
        total_unique = len(unique_queries_list)

        for future in as_completed(futures):
            try:
                batch_res = future.result()
                unique_results_cache.update(batch_res)

                # 打印日志
                for u_id, res in batch_res.items():
                    processed_count += 1
                    q_text = unique_queries_list[u_id]

                    if "品牌独立" in stage_name:
                        print(f"[{processed_count}/{total_unique}] {q_text} -> {res.get('brand', '无')}")
                    else:
                        t = res.get('type', '')
                        m = res.get('model', '')
                        if t or m:
                            print(f"[{processed_count}] ✅ {q_text} -> {t} / {m}")
                        else:
                            print(f"[{processed_count}] ⚪ {q_text} -> (未命中)")
            
            except Exception as e:
                print(f"❌ 批次异常: {e}")

    # 6. 结果回填
    final_results = {}
    for unique_id, ai_result in unique_results_cache.items():
        q_text = unique_queries_list[unique_id]
        original_indices = unique_query_map[q_text]
        for original_idx in original_indices:
            results_map[original_idx] = ai_result

    return results_map

# ============================================================
# 🟣 主流水线 (保持不变, 仅列出)
# ============================================================

def process_pipeline(file_path):
    start_time = time.time()
    print(f"📂 开始读取文件: {file_path}")

    if file_path.lower().endswith(".csv"):
        try:
            df = pd.read_csv(file_path, encoding="utf-8-sig")
        except:
            df = pd.read_csv(file_path, encoding="gbk")
    else:
        df = pd.read_excel(file_path)

    # 初始化列
    for col in ['词类标签', '型号标签', '品牌标签', '打标策略']:
        if col not in df.columns:
            df[col] = ""

    #=== A. 词类/型号打标 ===
    print("\n=========== A. 词类/型号打标（瀑布流）============")

    # Stage 1
    stage1_results = run_batch_stage(df, PROMPT_STAGE_1, "阶段 1-产品词")
    for idx, res in stage1_results.items():
        if res.get('type') or res.get('model'):
            df.at[idx, '词类标签'] = res.get('type', '')
            df.at[idx, '型号标签'] = res.get('model', '')
            df.at[idx, '打标策略'] = "阶段 1"

    # Stage 2 (只处理剩下的)
    mask_s2 = (df['词类标签'] == "")
    if not df[mask_s2].empty:
        stage2_results = run_batch_stage(df[mask_s2], PROMPT_STAGE_2, "阶段 2-品牌品类")
        for idx, res in stage2_results.items():
            if res.get('type') or res.get('model'):
                df.at[idx, '词类标签'] = res.get('type', '')
                df.at[idx, '型号标签'] = res.get('model', '')
                df.at[idx, '打标策略'] = "阶段 2"

    # Stage 3 (只处理剩下的)
    mask_s3 = (df['词类标签'] == "")
    if not df[mask_s3].empty:
        stage3_results = run_batch_stage(df[mask_s3], PROMPT_STAGE_3, "阶段 3-行业词")
        for idx, res in stage3_results.items():
             if res.get('type') or res.get('model'):
                df.at[idx, '词类标签'] = res.get('type', '')
                df.at[idx, '型号标签'] = res.get('model', '')
                df.at[idx, '打标策略'] = "阶段 3"

#=== B. 品牌打标 ===
print("\n=========== B. 独立品牌打标（全量）============")
brand_results = run_batch_stage(df, PROMPT_BRAND_ONLY, "阶段 4-品牌独立")
for idx, res in brand_results.items():
    if res.get('brand'):
        df.at[idx, '品牌标签'] = res.get('brand', '')

#=== 保存 ===
#(保持原有的保存逻辑)
rename_map = {
    RAW_QUERY_COL: "query",
    "品牌标签": "AI 品牌",
    "词类标签": "AI 词类",
    "型号标签": "AI 型号"
}
df.rename(columns=rename_map, inplace=True)

target_cols = ["query", "AI 品牌", "AI 词类", "AI 型号"]
other_cols = [c for c in df.columns if c not in target_cols]
final_df = df[target_cols + other_cols]

output_path = f"{os.path.splitext(file_path)[0]}_最终结果.xlsx"
final_df.to_excel(output_path,index=false)

   print(f"\n✅ 全部结束！耗时：{int(time.time() - start_time)}秒")
   print(f"💾 结果保存到:{output_path}")

if __name__ == "__main__":
    if len(sys.argv) > 1:
        process_pipeline(sys.argv[1])
    else:
        print("用法:python OP.py <Excel 文件>")