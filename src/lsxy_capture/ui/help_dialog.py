"""使用说明对话框：初始化、自动采集、单项重采、未解锁、导出预览/维护。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget


HELP_HTML = """
<style>
h2 { margin: 14px 0 6px; font-size: 16px; color: #1e3a5c; }
p, li { font-size: 13px; line-height: 1.75; color: #405466; }
ul { margin: 4px 0 8px 18px; }
.note { color: #7c6a3a; background: #faf5e6; border-radius: 8px; padding: 8px 10px; }
</style>
<h2>第一次使用</h2>
<ol>
<li>启动游戏并登录，停在游戏内任意界面。</li>
<li>打开「采集」页，选中 Unity 游戏窗口，点「初始化」。工具会截图并显示当前状态：登录页 / 加载中 / 游戏内 / 菜单 / 子页面。</li>
<li>勾选要采集的数据项，点「开始自动采集」。如果还在登录页，工具会自动点击「开始旅程」进入游戏。</li>
</ol>
<p class="note">初始化只连接已经运行的游戏窗口，不会自动启动启动器。自动采集需要管理员权限，否则游戏会拦截鼠标点击。</p>

<h2>自动采集</h2>
<ul>
<li><b>玩家名片</b>：菜单里的 UID / 昵称；创号日期不再采集。</li>
<li><b>角色 + 装备</b>：角色页逐个角色详情与装备页。</li>
<li><b>灵子</b>：背包 → 灵子，逐格点击 9×5 网格。</li>
<li><b>奇波</b>：奇波小屋 6×4 网格，按屋翻页；首次羁绊引导会自动点掉。</li>
<li><b>抽卡历史</b>：观测 → 观测详情 → 历史记录，自动切 5 个卡池逐页采集。</li>
<li><b>探索</b>：M 打开冒险地图，采集区域探索度。</li>
</ul>
<p>只点菜单、页签、列表和网格；不会点抽卡、购买、分解、放生、整理等按钮。全过程约 3~5 分钟。</p>

<h2>单项重采</h2>
<p>每个采集项右侧有「重采」，只重跑该数据域。重采会先保存本机旧数据快照，完成才替换；中途停止或失败会自动恢复原数据。</p>

<h2>功能还没解锁</h2>
<p>如果账号还在主线早期，角色/奇波/灵子/抽卡/探索入口可能尚未开放：</p>
<ul>
<li>该项会显示「未解锁 · 待开启」，其他已开放项继续采集，不会整体失败。</li>
<li>先推进主线/达到开启条件，再回来点该项「重采」。</li>
<li>也可以点「补录」到「我的数据」手动添加角色/奇波/灵子、填写数量或探索度；抽卡记录只能等历史页开放后重采。</li>
<li>未解锁项不会阻塞导出；导出预览会标明哪些域被跳过。</li>
</ul>

<h2>校对与导出</h2>
<ul>
<li>「我的数据」按玩家、角色装备、名录、数量、探索、抽卡逐项校对；表格可双击编辑。</li>
<li>「导出 → 结果预览」查看最终 JSON 的结构化内容；「结果维护」可删除单条角色/奇波/灵子/抽卡记录、修改玩家/探索/养成字段。</li>
<li>维护改动只影响本次导出；点「恢复自动生成」可回到源数据生成的结果。</li>
<li>最后「复制 JSON」或「保存文件」，所有数据只在本机。</li>
</ul>

<h2>常见问题</h2>
<ul>
<li><b>提示未找到游戏</b>：确认游戏已启动并登录，不是只开了启动器；点「刷新窗口」。</li>
<li><b>点击无效</b>：工具和游戏都要管理员运行；点「以管理员重启」。</li>
<li><b>全屏无法调整窗口</b>：先在游戏设置里切「窗口」；窗口化采集默认 1600×900。</li>
<li><b>抽卡记录少</b>：历史记录有约 1 小时延迟；确认停在历史页后重采。</li>
<li><b>导出没有拥有列表</b>：名录未收齐；到「角色/奇波/灵子」页补录并勾选完整。</li>
</ul>
"""


class HelpDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("使用说明")
        self.resize(760, 680)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        title = QLabel("PC 采集工具使用说明")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        browser = QLabel(HELP_HTML)
        browser.setTextFormat(Qt.TextFormat.RichText)
        browser.setWordWrap(True)
        browser.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        browser.setOpenExternalLinks(False)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        holder = QWidget()
        holder_layout = QVBoxLayout(holder)
        holder_layout.setContentsMargins(4, 4, 4, 4)
        holder_layout.addWidget(browser)
        holder_layout.addStretch(1)
        scroll.setWidget(holder)
        layout.addWidget(scroll, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        close = QPushButton("知道了")
        close.clicked.connect(self.accept)
        buttons.addWidget(close)
        layout.addLayout(buttons)
