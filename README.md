# COROS 语音包替换工具箱

> **免责声明**
>
> 本项目是**非官方**的互操作性研究工具，与 COROS（高驰）无任何关联，也未获其授权。
>
> - 本仓库**不包含**任何厂商固件、语音资源或版权音频，只包含格式分析与自建工具
> - 修改设备资源可能违反厂商服务条款，**风险由使用者自行承担**
> - 写入前请务必备份；手表在资源被拒时通常会自动联网恢复，但无法保证
> - 仓库中引用的第三方语音模型由其作者独立授权（推荐的大肥鱼音色**仅限非商业使用**）

## 兼容性

| 机型 | 状态 | 说明 |
|---|---|---|
| **COROS PACE 4** | ✅ 已验证 | 固件 3.2008.0，551 段资源，已实机替换成功 |
| COROS PACE 3 | ⚠️ 实验性 | 资源结构与 PACE 4 相同，但 505–537 段的 ID 顺序不同，必须按 ID 匹配 |
| 其他机型 | ❌ 未测试 | 请先做单字节测试确认格式 |

> 换机型的具体差异与操作见 [docs/MODELS.md](docs/MODELS.md)。
>
> **注意**：不同机型/固件版本的索引顺序可能不同。按序号直接替换可能导致语音错位，
> 建议一律按厂商 ID 匹配。


把高驰（COROS）手表里的中文语音提示换成自定义音色。

本文件夹既给人看，也给 AI 看：把整个文件夹发给对方，让对方连同这句话一起丢给 AI 即可。

---

## 一句话用法（把这句发给 AI）

> 我下载了 coros-voicepack 文件夹，路径在 `____`。
> 请先读 `README.md` 和 `SKILL.md`，检查环境缺什么就装，
> 然后帮我把手表语音包换成 **大肥鱼** 音色。

AI 会按 `SKILL.md` 的七步流程执行：预检 → 备份 → 解包校验 → 文本 → 生成 → 打包 → 写入。

---

## 这个包里有什么 / 没有什么

| 有 | 没有 |
|---|---|
| 完整操作流程（`SKILL.md`） | ❌ 任何语音模型权重文件 |
| 容器格式规范（`docs/FORMAT.md`） | ❌ 任何厂商音频数据 |
| 排坑手册（`docs/PITFALLS.md`） | ❌ GPT-SoVITS 源码与预训练模型 |
| 5 个 Python 脚本（`scripts/`） | ❌ Python 运行环境 |

也就是说：**格式和工具在这里，模型和环境要自己准备。** 下面是清单。

---

## 准备一：语音模型（推荐大肥鱼）

目前**只有大肥鱼这一套完整跑通过**，建议先用它。它跑通之后再考虑换别的音色。

### 自动下载（Windows）

双击 `下载大肥鱼.cmd`，会下载到本文件夹下的 `model\` 目录。

### 手动下载

| 文件 | 下载后放到 |
|---|---|
| [da_fei_yu-e12.ckpt](https://www.modelscope.cn/datasets/sirmn6/da-fei-yu-gpt-sovits/resolve/master/weights/da_fei_yu-e12.ckpt)（148 MB） | `model\da_fei_yu-e12.ckpt` |
| [da_fei_yu_e15_s300.pth](https://www.modelscope.cn/datasets/sirmn6/da-fei-yu-gpt-sovits/resolve/master/weights/da_fei_yu_e15_s300.pth)（81 MB） | `model\da_fei_yu_e15_s300.pth` |
| [dafeiyu_ref.wav](https://www.modelscope.cn/datasets/sirmn6/da-fei-yu-gpt-sovits/resolve/master/ref/dafeiyu_ref.wav)（270 KB） | `model\dafeiyu_ref.wav` |
| [prompt.txt](https://www.modelscope.cn/datasets/sirmn6/da-fei-yu-gpt-sovits/resolve/master/ref/prompt.txt) | `model\prompt.txt` |

数据集主页：<https://www.modelscope.cn/datasets/sirmn6/da-fei-yu-gpt-sovits>

> **许可提醒**：该音色由第三方训练并标注为**非商业使用**（CC BY-NC 4.0）。
> 自己玩可以，**不要拿去卖或商用**。

### 用自己的音色

只要准备四样东西即可，流程完全一样：

1. GPT-SoVITS 训练出的 `.ckpt`
2. SoVITS 训练出的 `.pth`
3. 一段 3–10 秒的干净参考音频（16k/24k/32k 都行，单声道更好）
4. 那段参考音频的准确文字

**注意**：未验证过的音色可能出现音质或发音问题，那属于模型本身，不是本工具的问题。
遇到问题时可以先换回大肥鱼确认工具链是否正常。

---

## 准备二：GPT-SoVITS 与预训练模型

### 1. 源码

```powershell
git clone https://github.com/RVC-Boss/GPT-SoVITS.git
```

国内访问 GitHub 慢的话用镜像：

```powershell
git clone https://gitee.com/mirrors/GPT-SoVITS.git
```

### 2. 预训练模型（约 4.35 GB，解压后 4.6 GB）

<https://www.modelscope.cn/models/XXXXRT/GPT-SoVITS-Pretrained/resolve/master/pretrained_models.zip>

下载后解压，把里面的 `pretrained_models` 目录**合并**到：

```
GPT-SoVITS\GPT_SoVITS\pretrained_models\
```

确认这两个目录存在：

- `chinese-hubert-base\`
- `chinese-roberta-wwm-ext-large\`

### 3. Python 环境

需要一个装有这些包的 Python 3.10+（**建议独立 venv**，因为 GPT-SoVITS 要求
`numpy<2`，可能和你其它工具冲突）：

```powershell
python -m venv C:\gsv-venv
C:\gsv-venv\Scripts\python.exe -m pip install "numpy==1.26.4" soundfile soxr
```

再装 torch。**显卡是 RTX 50 系（Blackwell）必须用 cu128**，装错会报
`no kernel image is available`：

```powershell
# Blackwell（RTX 5060/5070/5080/5090）
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128

# 没有独显时也可以用 CPU 版（慢 5–10 倍）
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
```

GPT-SoVITS 自身的依赖见它仓库的 `requirements.txt`。本工具只需要其中的推理部分。

---

## 准备三：手表

1. 用数据线连电脑，手表会挂载成 U 盘
2. 确认能看到 `X:\Voice resource\90_full_voice_resource_cn.bin`
3. **先备份**（`SKILL.md` 第 1 步会自动做）

---

## 验证环境

```powershell
python scripts\preflight.py --watch "F:" --repo "C:\GPT-SoVITS" ^
  --gpt-weights "model\da_fei_yu-e12.ckpt" ^
  --sovits-weights "model\da_fei_yu_e15_s300.pth" ^
  --ref-audio "model\dafeiyu_ref.wav" ^
  --prompt-text "什么嘛，这么简单的事情，你居然专门跑来问我。"
```

全部 `OK` 才继续。任何 `FAIL` 都会说明缺什么。

---

## 已验证的环境

| 项目 | 版本 |
|---|---|
| 系统 | Windows 11 |
| Python | 3.12.14 |
| torch | 2.8.0+cu128 |
| GPU | RTX 5060 Laptop 8 GB（算力 12.0） |
| 手表 | COROS PACE 4，固件 3.2008.0 |
| 资源 | 551 段，27,818,112 字节 |

其它组合预计可用，但**未验证**。换机型或换固件版本时，请先按 `SKILL.md` 第 2 步做
往返校验，确认格式没变再继续。

---

## 目录结构

```
coros-voicepack\
├── README.md              ← 你在读的这个
├── SKILL.md               ← AI 执行用的完整流程
├── 下载大肥鱼.cmd          ← 一键下载音色
├── model\                 ← 下载的音色放这里
├── docs\
│   ├── FORMAT.md          ← HF 容器格式规范
│   ├── PITFALLS.md        ← 排坑手册（三个坑的诊断方法）
│   ├── TEXTS.md           ← 551 条片段内容对照表
│   └── MODELS.md          ← 多机型差异与按 ID 匹配方法
└── scripts\
    ├── coros_voice.py     ← info / extract / verify / repack
    ├── preflight.py       ← 环境自检
    ├── gen_tts.py         ← TTS 生成
    ├── build_pack.py      ← 打包（按序号）
    ├── build_pack_by_id.py ← 打包（按 ID，换机型用）
    └── num2cn.py          ← 数字转中文
```

---

## 常见问题

**手表提示"语音文件资源损毁"？**
包有问题。先回滚备份，再按 `docs/PITFALLS.md` 的"校验失败排查"逐项核对。
手表本身会在联网后自动恢复原版，不会变砖。

**生成的声音像收音机杂音？**
经典坑，`docs/PITFALLS.md` 的"坑 1"。几乎都是音频写入时削波导致的。

**数字念成小数（6 → 零点六）？**
`docs/PITFALLS.md` 的"坑 3"。用 `scripts/num2cn.py` 转换成中文数字再合成。

**要多久？**
环境齐全时，全量 539 条在 GPU 上约 15–25 分钟；CPU 约 3–4 小时。

**安全吗？**
- 只改用户可见的语音资源，不碰固件
- 写入前强制备份
- 被拒绝时手表会联网自恢复
- 但仍属于非官方修改，**风险自担**

---

## 许可

本工具的代码与文档可用于任何用途。**但其中的格式信息来自对公开设备的逆向分析，
不包含任何厂商版权内容。**

语音模型的许可各自独立：大肥鱼为 CC BY-NC 4.0（非商业），使用前请自行确认。
