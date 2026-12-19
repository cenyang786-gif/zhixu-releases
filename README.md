# 知序刷题

Windows 桌面刷题工具。导入学习资料，按学科整理题库，按题型练习或模拟考试。每个人的题库、作答记录和 AI 配置独立保存在本机。

## 下载安装

**[国内下载最新版 Windows 安装向导](https://gitee.com/szg66666/zhixu-releases/releases/download/latest/Zhixu-Setup.exe)**　·　[GitHub 备用下载](https://github.com/cenyang786-gif/zhixu-releases/releases/latest/download/Zhixu-Setup.exe)

1. 新用户只需下载 `Zhixu-Setup.exe`，双击运行，按向导完成安装，可勾选创建桌面快捷方式。
2. 已有用户打开「设置 → 检查更新 → 下载更新」，保存作答后退出全部知序窗口，再重新打开软件。1.3.4 起启动时自动检查更新，发现新版会显示红点。练习和考试时不会弹窗打断。
3. 如需免安装版，在 [Gitee 发行页](https://gitee.com/szg66666/zhixu-releases/releases) 或 [GitHub 发行页](https://github.com/cenyang786-gif/zhixu-releases/releases) 下载 `zhixu-windows-x64.zip`，完整解压后打开「知序刷题.exe」。更新补丁、清单和源码压缩包无需单独下载。

适用于 Windows 10/11 x64，桌面版需要 .NET Framework 4.8 和 Microsoft Edge WebView2 运行时。当前安装程序没有 Windows 发布者证书。请从上述发行页获取文件并对照发行说明核验 SHA-256。

## 练习与数据

- 「按学科分别导入」支持直接选择多份资料，不用填写题库名称。同名学科会归到同一张卡片，在「我的题库」点击卡片即可练习。选择「导入题库」仍可把多个学科放在同一个题库。
- 一级页面保留「回到首页」，题库详情、练习和导入报告等子页面还可返回上一页。离开练习页会保存草稿，模拟考试继续计时。

- 在题库的「管理 → 批量选择题目」中，可跨页勾选同一题库的多道题。点「查看已选」逐题检查，再点「删除所选」。也可按学科或题型删除。
- 从 1.4.0 起，删除题目、资料或整个题库后可点「撤销」。重启后仍可在「我的题库 → 回收站」恢复。彻底删除、重置进度和单独删除学习记录无法撤销。

- 可在导航栏或「设置 → 外观与导航」切换左侧导航、顶部横向导航、白天模式和黑夜模式，重启自动沿用。
- 导入资料时可选择或拖放文件夹，自动读取子目录，提交前可以移除个别文件并修改学科。单批最多 499 份，合计需小于 512 MB（含上传表单）。
- 支持单选、多选、判断、填空和简答等题型。导入后请核对原件，尤其是扫描件、答案冲突和选项缺失的题目。
- 可单独练收藏夹、不会的题、已掌握的题，支持筛选和随机练习。连续答对 3 次或手动标记后进入已掌握。
- 智能复习仅包含已到复习时间或标记不会的题。设置练习时可查看可练数量，暂无到期题时可直接练当前筛选范围。
- 点击「结束做题」查看本轮报告。未提交的答案保留为草稿，可在学习记录中继续。
- 在「连接 AI」中点击当前连接可以编辑。云端识别与批改会向所选服务发送相关内容，可能产生费用。请使用自己的密钥。
- 备份时先退出程序，再复制原目录的 `data` 和 `.env`（如有）。手动覆盖安装请选择原程序目录。换电脑或 Windows 账户后可能需要重新配置密钥。请勿分享使用过的程序目录。

更多操作见 [使用说明](使用说明.txt)。

## 从源码运行

在 Windows x64 安装 Python 3.13 后，在仓库根目录使用 PowerShell 执行以下命令。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -B launch.py
```

浏览器版使用本机服务。以下命令可构建免安装版和安装向导，不需要发布者私钥。

```powershell
.\.venv\Scripts\python.exe -B bundle.py --build-exe --zip
$version = (Get-Content -Raw update-channel.json | ConvertFrom-Json).version
Copy-Item -LiteralPath "dist\知序刷题-Windows-x64.zip" -Destination "dist\知序刷题-$version-Windows-x64.zip"
.\.venv\Scripts\python.exe -B build_setup.py $version
```

## 源码与测试

| 路径 | 内容 |
| --- | --- |
| `desktop/` | 桌面窗口、中文安装向导、卸载程序 |
| `static/` | 前端页面、样式和交互，`prompt_*.txt` 为可编辑的 AI 提示词 |
| `app.py`、`storage.py` | 服务接口、练习逻辑与本地 SQLite 存储 |
| `engine.py`、`extract.py`、`word_import.py`、`grade.py` | 云端连接、题干识别、答案匹配与批改 |
| `bundle.py`、`build_setup.py`、`release.py`、`updates.py` | 打包、安装向导构建、签名与在线更新 |
| `tests/` | 自动测试。unpacked 子目录是旧版升级测试样本 |

运行以下回归测试需要本机安装 Chrome。安装和升级测试还需要对应版本的发行文件。

```powershell
.\.venv\Scripts\python.exe -B tests\extraction_check.py
.\.venv\Scripts\python.exe -B tests\favorites_check.py
.\.venv\Scripts\python.exe -B tests\update_notice.py
```

发行工具只使用本机持有的签名私钥。仓库中的 `update-channel.json` 只包含公开的验证配置。自行分发修改版时，请使用独立更新源和签名密钥。
