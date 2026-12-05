---
name: coros-voicepack
description: Use when the user wants to replace, customize, or repair the voice prompts on a COROS watch (PACE 4 and likely siblings), when a `90_full_voice_resource_*.bin` needs unpacking or repacking, or when a replaced voice pack makes the watch report a corrupted resource. Covers the HF container format, the firmware's structural validation rules, and the three TTS pitfalls (int16 clipping, resampling, numeral front-end) that make otherwise-correct audio sound like radio static.
---

# COROS 语音包替换

把高驰手表里的中文语音包换成自定义音色。核心原理：`90_full_voice_resource_cn.bin`
是一个「52 字节头 + 12 字节索引 + 拼接 WAV」的容器，固件**只校验结构与总大小，不校验
内容哈希**，所以只要重新打包时保持结构自洽，就能整体替换音频。

## 适用范围

- 机型：COROS PACE 4（U 盘卷标 `PACE 4`，FAT32）
- 已验证固件：`3.2008.0`
- 已验证资源：551 段（27,818,112 字节）与 539 段（27,074,558 字节）两个版本
- 其它机型/固件：格式可能一致，但**必须先做第 0.3 步的单字节测试**

## 红线（违反任何一条都会导致失败或设备异常）

1. 输出的总文件大小必须**精确等于**原包
2. 头部 `0x0A` = round(音频区字节数 ÷ 65536)
3. 头部 `0x14` = 索引表条数
4. 写入前必须有原包备份，否则无法回滚
5. 单条音频的 RIFF 声明长度必须等于它在容器里占用的跨度
6. TTS 输出套进 PCM_16 之前必须确认幅度在 [-1, 1]（见「坑 1」）

## 音色（默认用大肥鱼）

**只有「大肥鱼」这一套完整跑通过**，优先用它。它在 `model\` 目录下（用
`下载大肥鱼.cmd` 获取），对应的参数固定为：

| 参数 | 值 |
|---|---|
| `--gpt-weights` | `model\da_fei_yu-e12.ckpt` |
| `--sovits-weights` | `model\da_fei_yu_e15_s300.pth` |
| `--ref-audio` | `model\dafeiyu_ref.wav` |
| `--prompt-text` | `什么嘛，这么简单的事情，你居然专门跑来问我。` |

用户要用自己的音色时，把这四项换成对应的文件即可；但如果出现音质/发音异常，
先切回大肥鱼，以区分「模型问题」和「工具问题」。

## 工作目录约定

下文用几个变量，执行时按实际情况替换：

| 变量 | 含义 | 示例 |
|---|---|---|
| `$SKILL` | 本 skill 目录 | `%USERPROFILE%\.dsh\skills\coros-voicepack` |
| `$WORK` | 本次工作的临时目录 | `%TEMP%\coros-work` |
| `$WATCH` | 手表资源目录 | `F:\Voice resource` |
| `$PY` | Python 3.10+ 解释器（需要 numpy、soundfile、soxr） | 任意 venv |

脚本都在 `$SKILL\scripts\` 下；路径参数一律显式传入，脚本内部不写死机器路径。

---

## 0. 预检

```powershell
& $PY "$SKILL\scripts\preflight.py" --watch "F:" --repo <GPT-SoVITS 仓库> --model-dir <模型权重目录>
```

**通过标准**：输出全为 `OK`。

**失败处理**：
- `watch: FAIL` → 手表没连上或没挂载成 U 盘，先解决连接
- `torch/cuda: FAIL` → 需要装对应 CUDA 版本的 torch；显存 < 6 GB 时改用 `--device cpu`（慢 5–10 倍）
- `repo/models: FAIL` → GPT-SoVITS 源码或预训练模型缺失，见 `docs/FORMAT.md` 的「环境准备」

> **不要**在预检失败时继续后续步骤。

## 1. 备份

```powershell
$BK = "$WORK\backup-$(Get-Date -Format yyyyMMdd)"
New-Item -ItemType Directory -Path $BK -Force | Out-Null
Copy-Item "$WATCH\90_full_voice_resource_*.bin" $BK
Get-ChildItem $BK | ForEach-Object { Get-FileHash $_.FullName -Algorithm SHA256 | Select-Object Hash, Path }
```

**通过标准**：4 个文件（cn/en/fr/jp）复制完成，哈希已记录。

**回滚命令**（任何阶段都可以用）：

```powershell
Copy-Item "$BK\90_full_voice_resource_cn.bin" "$WATCH\90_full_voice_resource_cn.bin" -Force
```

## 2. 解包与往返校验

```powershell
& $PY "$SKILL\scripts\coros_voice.py" info    "$WATCH\90_full_voice_resource_cn.bin"
& $PY "$SKILL\scripts\coros_voice.py" extract "$WATCH\90_full_voice_resource_cn.bin" "$WORK\clips"
& $PY "$SKILL\scripts\coros_voice.py" verify  "$WATCH\90_full_voice_resource_cn.bin" "$WORK\clips"
```

**通过标准**：`info` 显示所有片段合法；`verify` 打印 `BYTE-EXACT: True`。

**意义**：这一步证明解包/打包逻辑对当前资源版本成立。**如果这里不是 True，立刻停止**——
说明格式假设不适用于这个资源版本。

## 3. 文本

容器里**没有文本表**，只有 ID 和音频。三条路，按可靠性排序：

1. **用户提供**（最可靠）
2. **ASR 转写**：Whisper medium 中文，长句尚可，短词不可靠
3. **结构推断**：同类资源有固定顺序（数字 → 序数 → 小数 → 时分秒 → 语句），但不要盲目相信

产出格式：`idx<TAB>id<TAB>时长<TAB>文本`，一行一条，索引与解包顺序一致。

先跑数字规范化：

```powershell
& $PY "$SKILL\scripts\num2cn.py" --in "$WORK\texts.tsv" --out "$WORK\texts-cn.tsv"
```

**为什么必须做**：GPT-SoVITS 的文本前端会把独立数字当小数（`6` → 零点六，`100` → 幺零零）。
这一步把 `6`→六、`60`→六十、`1万`→一万、`5分`→五分。

## 4. TTS 生成

```powershell
& $PY "$SKILL\scripts\gen_tts.py" `
    --repo <GPT-SoVITS 仓库> `
    --gpt-weights    "$SKILL\model\da_fei_yu-e12.ckpt" `
    --sovits-weights "$SKILL\model\da_fei_yu_e15_s300.pth" `
    --ref-audio      "$SKILL\model\dafeiyu_ref.wav" `
    --prompt-text    "什么嘛，这么简单的事情，你居然专门跑来问我。" `
    --texts "$WORK\texts-cn.tsv" `
    --base  "$WATCH\90_full_voice_resource_cn.bin" `
    --outdir "$WORK\gen" `
    --device cuda
```

脚本会：逐条合成 → **按 int16 量级判断并归一化** → 静音裁剪 → 按原片段时长微调语速
（最多 2 轮）→ 写 32 kHz WAV + `report.csv`。

**通过标准**：
- `report.csv` 的 `ratio`（生成时长 ÷ 原时长）中位数在 0.95–1.05
- 抽查若干 WAV：`peak` 在 0.6–0.9、`rms` 在 0.1–0.3、**没有样本贴着 ±1.0**

**失败处理**：
- 若 `ratio` 普遍 >1.3 或 <0.7 → 文本与音频不匹配，回到第 3 步
- 若 WAV 听起来是「沙沙声」→ 检查是否漏了归一化（见「坑 1」）

## 5. 打包与校验

```powershell
& $PY "$SKILL\scripts\build_pack.py" --base "$WATCH\90_full_voice_resource_cn.bin" --clips "$WORK\gen" --out "$WORK\cn-new.bin"
```

**通过标准**：
- 输出行显示 `size` 等于原包大小
- `valid` 等于 `clips`（例如 `551/551`）
- `0x0A` 与 `0x14` 与预期一致

**回读确认**：

```powershell
& $PY "$SKILL\scripts\coros_voice.py" info "$WORK\cn-new.bin"
```

## 6. 写入与真机验证

```powershell
Copy-Item "$WORK\cn-new.bin" "$WATCH\90_full_voice_resource_cn.bin" -Force
Get-FileHash "$WATCH\90_full_voice_resource_cn.bin", "$WORK\cn-new.bin"
```

**通过标准**：两者哈希一致。

然后让用户：安全弹出 → 手表开机 → 进运动模式 → 试听。

**失败处理**：手表报「语音文件资源损毁」→ 先回滚（第 1 步），再按 `docs/PITFALLS.md`
的「校验失败排查」逐项比对大小、`0x0A`、`0x14`。

## 7. 收尾

- 状态正常：把 `cn-new.bin` 与 `report.csv` 归档，记录固件版本与资源段数
- 有异常：回滚并保留现场

---

## 三个必须避开的坑

### 坑 1：int16 量级的浮点直接写 PCM_16 → 削波成方波

GPT-SoVITS 返回的采样是 **int16 量级**（峰值约 25000），不是 [-1,1]。`soundfile.write`
按 PCM_16 写出时会把所有值截成 ±1，结果是满幅方波，听起来像收音机杂音。

```python
a = np.asarray(audio, dtype=np.float32)
if float(np.abs(a).max()) > 1.5:      # 说明是 int16 量级
    a = a / 32768.0
sf.write(path, a, sr)
```

判断方法：读回 WAV，`peak == 32767` 且 `rms > 25000` 就是削波了（正常语音 rms 在
2000–10000）。

### 坑 2：用索引取整做重采样 → 混叠

```python
# 错误：看似线性插值，其实是最近样本抽取，无抗混叠滤波
idx = np.linspace(0, len(a) - 1, n).astype(int)

# 正确：带限重采样
soxr.resample(a, sr, target)
```

表现：24 kHz 版本比 32 kHz 原版更「毛躁」，高频有沙感。

### 坑 3：文本前端把独立数字当小数

`6` → 零点六、`60` → 零点六零、`100` → 幺零零、`1万` → 零点一万。
对策：数字全部写成中文（`num2cn.py`）。

---

## 参考

- `docs/FORMAT.md`：`HF` 容器的完整字段表、长度计算规则、校验机制实验
- `docs/PITFALLS.md`：三个坑的详细诊断方法、校验失败排查清单、噪声问题定位流程
