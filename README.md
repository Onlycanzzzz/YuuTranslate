# YuuTranslate

![logo](assets/logo.png)

**在屏幕上划一块区域，鼠标停在任意英文单词上超过 0.5 秒，就弹出中文释义。**

> 不想装 Python？去 [Releases](../../releases) 下 `YuuTranslate.exe` 直接双击运行。

专为「浏览器在线看英美剧/动画、字幕烧死在画面里」这种场景做的：
拿不到播放器的时间轴，所以不靠字幕文件对齐，而是**直接对屏幕做 OCR**，
读到哪个词就是哪个词，天然跟播放同步。

```
┌──────────────────────────────────────────────┐
│  I don't think I understand what you mean.   │  ← 你框选的区域，持续 OCR
└──────────────────────────────────────────────┘
                        ┌───────────────────┐
                        │ understand        │  ← 鼠标停留 0.5s 后弹出
                        │ /ˌʌndəˈstænd/     │
                        │ vt. 理解, 领会, 懂 │
                        │ 本地词典           │
                        └───────────────────┘
```

## 进度条 / 控制条问题（重要）

B 站这类播放器，**鼠标一进画面就弹控制条和进度条**，正好压在底部字幕上。
这意味着只要你想悬停取词，就必须把鼠标挪到字幕上，一挪就盖住 —— 死循环，
外面任何程序都拦不住（那是网页自己的行为）。

所以默认开了「取词条」：把 OCR 认出来的当前台词，用自己的置顶窗口重新渲染一遍，
贴在字幕区域**上方**（不遮挡原字幕）。鼠标在这条上悬停取词，播放器收不到鼠标，
自然不弹控制条。

```
┌─────────────────────────────────────────────┐
│  It's strange how quickly the ordinary …    │  ← 取词条（可悬停，可拖动）
└─────────────────────────────────────────────┘
   How quickly the ordinary becomes precious.    ← 原视频字幕（不被遮挡）
   ━━━━━━━━━●━━━━━━━━━━━━━  10:03 / 16:11       ← B 站进度条（不会弹出来）
```

- 不想要就按 `Ctrl+Alt+T` 或点控制条上的「条」关掉，`--no-strip` 也能关。
- **位置**：默认贴在字幕区域正上方居中。鼠标按住取词条就能拖走（左边有 ⋮⋮ 拖动点，
  光标会变成移动样式），拖过后位置写进 `settings.json` 的 `strip_pos`，下次启动还在那儿。
  双击取词条可以退回自动位置。
- 关了之后仍然可以在原画面上悬停，只是控制条弹出来那几秒查不到词（会沿用 1.5s 内的历史识别结果）。

## 它怎么工作

1. **框选**：拖出一块矩形（一般就是字幕带）。
2. **OCR**：每秒 5~6 次截图 → 放大 2 倍、提对比度 → 调 Windows 自带 OCR
   （`Windows.Media.Ocr`），拿到**每个单词的坐标框**。不用下载模型、不联网。
3. **命中**：全局轮询鼠标位置，换算进区域坐标，判断落在哪个词框里。
4. **停留**：同一个词连续命中超过 `hover_ms`（默认 550ms）才查词，避免扫一眼就弹。
5. **查词**：先查本地词典（ECDICT，0.2ms），没有再走在线；结果缓存，重复悬停不再请求。
6. **气泡**：置顶、点击穿透、不抢焦点，贴在鼠标右下方，离开单词 0.26s 后收起。

## 快速开始

### 方式一：下载 exe（推荐给普通用户）

到 [Releases](../../releases) 下载：

| 文件 | 说明 |
| --- | --- |
| `YuuTranslate.exe` | 单文件，双击即用（首次启动会自动生成 `data/` 放词典和缓存） |
| `YuuTranslate-win64.zip` | 文件夹版，解压后运行里面的 exe；单文件版被安全软件拦时用这个 |

首次运行没有离线词典，会自动走在线翻译；想要离线查词快，把 exe 放在一个可写目录，
再执行 `python tools\fetch_ecdict.py`（或直接把 `data/ecdict.db` 拷到 exe 旁边）。

### 方式二：从源码跑

需要 Windows 10/11 + Python 3.11+。

```bat
:: 1. 装依赖（不经过 pip，直接解包 wheel，受限环境也能装）
python tools\bootstrap_deps.py

:: 2. 下离线词典（约 200MB 下载，装完 330MB，只需一次）
python tools\fetch_ecdict.py

:: 3. 启动
run.cmd
```

第一次启动会全屏暗化，**按住左键框住字幕区域**（回车或松手确认，ESC 取消）。
之后每次启动都会记住这块区域。

不想开 B 站也能试：先跑 `python tools\demo_window.py` 弹一块假字幕，
再把 YuuTranslate 框选到它上面。

## 操作

| 操作 | 说明 |
| --- | --- |
| 鼠标停在单词上 0.5s | 弹出中文释义 |
| **在取词条上停 0.5s** | 同上，但不用把鼠标挪到视频上（见下文「进度条」一节） |
| 顶部控制条「条」 | 开关取词条（`Ctrl+Alt+T`） |
| 顶部控制条「框选」 | 重新选区（`Ctrl+Alt+Q`） |
| 控制条「❚❚」 | 暂停/继续识别（`Ctrl+Alt+S`） |
| 控制条「✕」 | 退出（`Ctrl+Alt+X`） |
| 拖动控制条 / 取词条 | 挪到顺手的位置 |
| **拖动取词条** | 调整位置；拖过之后就不再自动贴区域，位置记在 `settings.json` |
| **双击取词条** | 回到自动位置（字幕正上方居中） |

命令行：

```bat
python main.py                      :: 正常启动
python main.py --debug              :: 控制条上显示命中的词和释义
python main.py --region 100,900,1200,120
python main.py --hover-ms 800       :: 停久一点才弹
python main.py --ocr-test           :: 只对当前区域跑一次 OCR，排查识别问题
```

## 配置

同目录的 `settings.json`（首次运行自动生成）：

| 字段 | 默认值 | 说明 |
| --- | --- | --- |
| `region` | `null` | 框选结果 `[x, y, w, h]`，物理像素 |
| `hover_ms` | `550` | 悬停多久弹释义，觉得太灵敏就调大 |
| `ocr_interval_ms` | `150` | OCR 间隔，调大省 CPU |
| `ocr_scale` | `0` | **0 = 自动**（按字高决定要不要放大）；填正数则固定倍率 |
| `ocr_language` | `en-US` | 需系统装了对应 OCR 语言包 |
| `mirror_strip` | `true` | 取词条开关 |
| `strip_pos` | `null` | 取词条位置 `[x, y]`，拖过一次就会写入；`null` = 自动贴区域上方 |
| `translator.chain` | `["ecdict","google_free"]` | 依次尝试的查词后端 |

## 翻译后端

`translator.chain` 里按顺序尝试，前一个没查到才走下一个：

- `ecdict` —— 本地离线，77 万词条，命中 0.2ms。**推荐主力**
- `google_free` —— 谷歌翻译的免费接口，不用 key，适合查短语/整句
- `mymemory` —— 备用免费接口
- `openai` —— 任意 OpenAI 兼容接口（DeepSeek、OneAPI 等），填 `translator.api`：

```json
"translator": {
  "chain": ["ecdict", "openai"],
  "api": {
    "base_url": "https://api.deepseek.com/v1",
    "api_key": "sk-xxx",
    "model": "deepseek-chat"
  }
}
```

在线结果会缓存到 `data/cache.json`，同一个词只请求一次。

## 常见问题

**识别不到字 / 识别错**
先 `python main.py --ocr-test`，它会把区域截图存到 `data/_last_capture.png`
并打印识别结果。多半是：区域没框准、字幕太小、或者系统缺 `en-US` 的 OCR 语言包
（设置 → 时间和语言 → 语言和区域 → 添加英语）。

关于 `ocr_scale`：**默认 0 = 自动**。实测放大对大字有害、对小字有益，
现在先按原尺寸认一遍，只有字高 < 18px 才放大重认：

| 字号 | 自动 | 固定 2.0 |
| --- | --- | --- |
| 34px | **100%** / 14ms | 70.1% / 63ms |
| 28px | **100%** / 18ms | 99% / 64ms |
| 14px | 100% / 142ms | 100% / 59ms |

**双行字幕只显示了一行**
已修。取词条现在最多显示两行（高度自适应），并且按字高重新聚类分行，
不完全依赖 Windows OCR 自己的 line 分组——行距小的时候它会把两行并成一行。

**识别出 `OOOOOQQQOOOOOC` 这种鬼东西**
是旧版预处理里的锐化（UnsharpMask）在渐变背景上造光晕造成的，
实测会把整行糊掉（准确率 100% → 53%）。已经去掉。

**识别出 `hayen't` / `a.club` / `qpuncil` 这种错字**
旧版只做灰度，Windows OCR 在「白字 + 黑描边」的字幕上会认错
（同一张真实字幕：`If you hayen't decided on a.club … qpuncil?`）。
现在预处理多了一步**二值化**——把最亮的那层像素抠出来，黑描边和背景全部压掉，
同一张图立刻变成 `If you haven't decided on a club … council?`，100%。

阈值不是固定值，而是「最亮像素 − 40」：固定 220 遇到灰白字幕（亮度 200）
会把整行打成全黑，自适应就没这个问题。

**背景有碎点 / 压缩噪点，字还是糊**
大字号（≥ 20px）会再叠一道中值滤波，把细碎背景压掉。录屏实测：

| | 旧管线 | + 中值滤波 |
| --- | --- | --- |
| 四段真实字幕平均 | 87.2% | **94.9%** |
| 最差的一帧 | 70.6% | **89.7%** |

小字号（12~16px）**不能**加：3x3 中值会把细笔画直接抹平（100% → 0%），
所以按字高分流的，逻辑在 `yuu/ocr.py`。

**怎么验证识别效果是不是退步了**
拿一段录屏跑：

```bat
python tools\eval_video.py --video "E:\Bilibili\xxx.mkv" --band 300,715,1210,895 --count 10
```

会打印每帧的识别文本和耗时，并生成 `data/_eval_sheet.png` 对照图。
比合成图靠谱得多——真实字幕有渐变背景、压缩噪点、双行、换景。

**B 站鼠标移到画面底部，控制条盖住字幕**
用取词条（默认开）：把鼠标放到字幕**上方**那条深色横栏上取词，播放器不会弹控制条。
如果控制条已经弹出来了、把字幕盖住，程序会在 1.5 秒内沿用上一次的识别结果兜底，
另外框选时把区域框紧一点、别把进度条框进去，能明显减少误识别。

**热键没反应 / 框选不出来**
先用顶部控制条的「框选」按钮，那条路径不依赖热键。热键走 `RegisterHotKey`，
被别的软件占了会自动退回 `GetAsyncKeyState` 轮询，但轮询对极快的按键可能漏。

**`run.cmd` 报 'tlocal' / 一堆乱码**
cmd.exe 只认 CRLF 换行和 ANSI 编码，`run.cmd` 必须是 ASCII + CRLF。
仓库里已经用 `.gitattributes` 钉住 `*.cmd eol=crlf`；如果你是手动复制粘贴改过这个文件，
记得保存成「CRLF + ANSI/ASCII」。

**高 DPI / 缩放 150%**
程序启动时声明了 per-monitor DPI aware，坐标按物理像素走，多屏也能框选。

**双屏 / 竖屏**
框选覆盖整个虚拟桌面，可以选到任意一块屏。

**占用**
OCR 一帧约 50ms（1100×170 的区域），CPU 占用很低；不识别时会空闲。
`data/ecdict.db` 是 330MB，不想要就删掉，会自动退化成在线查词。

## 自己打 exe

```bat
python tools\bootstrap_deps.py --with-build   :: 额外装 PyInstaller
build.cmd                                      :: 产物在 dist\YuuTranslate.exe
```

或者直接用 CI：推 `v1.0.0` 这样的 tag，GitHub Actions 会自动打包并创建 Release
（见 `.github/workflows/build.yml`），产物有单文件 exe 和文件夹版 zip。

打包有两个坑，都写在 `YuuTranslate.spec` 里了：

1. **winrt 的 `.pywinrt` 表文件是运行时按路径读盘的**
   （`winrt/runtime/_internals.py`：`Path(spec.origin).parent / "_table.pywinrt"`）。
   所以 `noarchive=True` 让模块以真实文件存在，spec 里再把 6 个 `_table.pywinrt`
   摆到对应包目录旁边。少了这一步，进打包版就会 `FileNotFoundError`。
2. **配置/词典不能跟着 `__file__` 走**。打包后 `__file__` 在临时解包目录里，退出即丢；
   `yuu/paths.py` 里区分了「可写数据跟着 exe 走、只读资源跟着 `_MEIPASS` 走」。

图标：`tools/make_logo.py` 从 `assets/logo-source.png` 裁脸 → 放大锐化 → 圆角 →
导出 `assets/logo.png` 和 `assets/logo.ico`（16~256 多尺寸）。

## 目录结构

```
YuuTranslate/
├─ main.py              入口 + CLI
├─ run.cmd              一键启动
├─ build.cmd            打包 exe
├─ YuuTranslate.spec    PyInstaller 配置（winrt 表文件的坑在这里处理）
├─ assets/              logo.png / logo.ico / logo-source.png
├─ .github/workflows/   CI：打 exe + 发 Release
├─ yuu/
│  ├─ app.py            主循环：OCR 线程 / 查词线程 / 热键 / 悬停状态机
│  ├─ ocr.py            Windows OCR 封装，输出带坐标的单词
│  ├─ capture.py        屏幕抓取（mss，退化到 Pillow）
│  ├─ lookup.py         查词：ECDICT + 在线 + 缓存 + 词形还原 + 缩写
│  ├─ bubble.py         释义气泡（圆角卡片，点击穿透）
│  ├─ strip.py          取词条（避开播放器控制条的关键）
│  ├─ bar.py            顶部控制条
│  ├─ picker.py         框选遮罩
│  ├─ store.py          settings.json / 缓存
│  ├─ paths.py          源码/打包两种模式下的路径解析
│  └─ winapi.py         DPI、鼠标、窗口样式、热键
├─ tools/
│  ├─ bootstrap_deps.py 装依赖（解包 wheel，不用 pip）
│  ├─ fetch_ecdict.py   下载并瘦身离线词典
│  ├─ make_logo.py      生成图标
│  ├─ check_cmd_files.py 防 .cmd 变 LF/UTF-8 的检查（CI 会跑）
│  ├─ demo_window.py    假字幕窗口，方便测试
│  ├─ selftest_ocr.py   OCR 精度/耗时自检
│  ├─ eval_video.py     拿录屏评测识别效果（出对照图）
│  └─ e2e_check.py      端到端自检（自动悬停 + 截图）
└─ data/                ecdict.db、缓存、截图（git 忽略）
```

## 已知限制

- 只支持 Windows（依赖 `Windows.Media.Ocr`）。
- 只按**单词**取词，不处理句子级语法/语境；整句翻译请把 `chain` 里加上 `google_free`。
- OCR 对**艺术字/描边字幕**较吃力，普通白字黑边效果最好。
- **字幕比背景还暗**（比如白底黑字，但背景更亮）时二值化会把字吃掉，
  程序会自动退回灰度再认一次，但准确率不如正常字幕。
- 竖排或倾斜字幕不支持（Windows OCR 的固有局限）。

## Roadmap

- [ ] 整行/整句联动翻译（悬停单词时顺便给出这句的中文）
- [ ] 生词本：悬停过的词自动记录，导出 Anki
- [ ] 发音（本地 TTS / 有道音频）
- [ ] 鼠标穿透模式：按住右键锁住取词，不触发播放器控制条
