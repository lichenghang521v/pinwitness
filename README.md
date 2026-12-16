# 针证 PinWitness｜PCB 测试针位对照

#嘉立创EDA AI生态热身赛

PCB 改版后，旧治具的针是否还对得上？针证离线比对选定的顶层镀通圆孔，区分定位偏差、声明端点变化与证据不足。它不修改输入工程，不核验铜箔实际连通、料号实装或量产工装。

## 安装和快速复跑

安装 Python 3.9 或以上版本，检出本仓库。工具使用 Python 标准库，无需安装套件，无需模型 API 或账号。以下命令在仓库根目录执行。生成示例时，输出目录必须尚不存在。

    python3 tests/sample_boards.py /tmp/pw-example
    python3 src/pinwitness.py compare /tmp/pw-example/baseline /tmp/pw-example/shift --old-board PCB1 --new-board PCB1 --refs H1,H2 --anchors H1.1,H1.2 --tol-mm 0.15
    python3 -m unittest discover -s tests -p "test_*.py"

把第二条命令的 shift 替换为下表目录即可跑对应案例。Windows 使用可写的新目录替代 /tmp/pw-example。

## 目标验收表

| 合成输入 | 验收目标 | 预期结果 |
| --- | --- | --- |
| baseline → aligned | 刚体对齐后，整板平移和旋转不误报 | PASS；坐标超差 0 |
| baseline → shift | 定位局部针位偏移，不把位置变化写成网表变化 | FAIL；3 针坐标超差，声明远端变化 0 |
| baseline → rewire | 孔位不变时，仍能识别同网名远端换接 | FAIL；坐标超差 0，声明远端变化 2 |

测试输入由本仓原创脚本生成，不是第三方或生产 CAD，不是实物验证。PASS 仅指本次受查数字记录，不代表生产放行。

此公开版本仅包含权属已核清的代码和原创合成测试。相关真实开发提交经范围过滤，保留作者署名、提交次序和日期；私人邮箱已隐去，未获再分发确认的原生工程和材料没有公开。

## 评审版 V2.9（黑白主色）
- 直接打开「00-先打开-针证评审.html」，可以看六组合成案例的已验证结果；在 GitHub 点 Code → Download ZIP 下载并解压后，即可用浏览器打开。
- 双击「00-双击复验.command」，在新临时目录重跑，不改旧报告，也不调用线上服务。
- 闭环对应第 4、5、6 组：同时出现 3 针坐标超差、2 处声明远端变化；仅恢复坐标后仍有 2 处远端问题；两个变量都恢复后，合成记录通过。
- 执行 `python3 replay_judge.py` 后，详细命令和验证结果会写入本机新生成目录的 `manifest.json`（该文件含本机路径，不随仓库发布），数字结果不证明物理治具或生产安全。
- 对标：[嘉立创下单检查](https://github.com/easyeda/eext-jlc-order-dfm-checker)、[kicadiff](https://github.com/sksat/kicadiff)、[GerbDiff](https://www.gerbdiff.com/)、[Altium 测试点文档](https://www.altium.com/documentation/altium-designer/pcb/adding-testpoints)。仅借鉴交互与验证思路，无第三方实现或样板随本包分发。

本工具使用 AI 辅助开发；本机运行不调用外部模型。黑白是主色，蓝色仅标识操作和新板孔，结果色始终搭配文字及图形。孔位图仅示意：空圈为新板孔、实心点为容差内旧针、叉号为超差旧针。请以逐针记录和实际阈值为准；摘要用于对照，不是数字签名。
