"""Interactive 46-input assembly inspector. Start in conda environment koda."""
import csv
import os
import sys
import traceback
from datetime import datetime
from functools import partial
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtCore import Qt
import numpy as np
import mujoco as mj
from koda_view import BASE, View, surface
from skin_view import ramp
from pose_library import PoseLibrary, BUILTINS, TAGS as EXPRESSIONS, eye_pose
from pose_mirror import PAIRS, linked_angles
from koda_i18n import t, bind, configure, language, apply_bindings
from pose_track import PreviewEdit
from pose_editor import PairBar, Expressions, Timeline, Check, EDITOR_CSS
from slider_kin import INPUT, LIMITS, set_angles

LOG=BASE/'checks'/'inspector.log'

def log(msg):
    with LOG.open('a',encoding='utf-8') as f:
        f.write(f'{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}\n')

def failure(kind,error,tb):
    text=''.join(traceback.format_exception(kind,error,tb))
    log(text)
    if sys.stderr:print(text,file=sys.stderr)
    if W.QApplication.instance() is not None:
        W.QMessageBox.critical(None,'Koda',f'{error}\n\n{LOG}')
        W.QApplication.quit()

def box(parent=None,vertical=False,gap=0,inset=(0,0,0,0)):
    l=W.QVBoxLayout(parent) if vertical else W.QHBoxLayout(parent)
    l.setContentsMargins(*inset)
    l.setSpacing(gap)
    return l

def label(text,name=''):
    w=W.QLabel(text)
    w.setObjectName(name)
    return w

def btn(text,fn=None,tip='',name=''):
    widget=W.QPushButton(text)
    widget.setCursor(Qt.PointingHandCursor)
    widget.setAutoDefault(False)
    widget.setObjectName(name)
    if tip:widget.setToolTip(tip)
    if fn:widget.clicked.connect(lambda checked=False:fn())
    return widget

def panel(name):
    w=W.QFrame()
    w.setObjectName(name)
    return w

def tabs(titles,handler,isnav=False):
    root=panel('nav' if isnav else 'segment')
    l=box(root,gap=3,inset=(4,4,4,4))
    root.group=group=W.QButtonGroup(root)
    for i,text in enumerate(titles):
        b=btn(text,name='tab')
        b.setCheckable(True)
        b.setMinimumHeight(33 if isnav else 29)
        group.addButton(b,i)
        l.addWidget(b,1)
    group.button(0).setChecked(True)
    group.idClicked.connect(handler)
    return root

def load_records(path):
    with (BASE/path).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f,delimiter='\t'))

MOTORS={r['coordinate']:r for r in load_records('checks/motion_motors.tsv')}

def eye_groups(side):
    return [('转睛与眼睑',[(side+'_'+k,n) for k,n in [
        ('Gaze_Yaw','水平转睛'),('Gaze_Pitch','垂直转睛'),('Blink_Upper','上睑闭合'),('Blink_Lower','下睑闭合')]])]+[
        (title,[(f'{side}_{tag}{k}',f'{tag}{k}    齿条 {k}') for k in range(1,7)])
        for title,tag in [('上眼周   ·   鼻侧 → 外侧','U'),('下眼周   ·   鼻侧 → 外侧','D')]]
LEG=[('hip_yaw','髋 · 偏航'),('hip_roll','髋 · 横滚'),('hip_pitch','髋 · 俯仰'),('knee_pitch','膝 · 俯仰'),('ankle_pitch','踝 · 俯仰')]
PAGES=[[('头颈与嘴部',[('neck_yaw','颈 · 偏航'),('neck_roll','颈 · 横滚'),('neck_pitch','颈 · 俯仰'),('jaw','下嘴开合')]),
        ('左腿',[('left_'+a,b) for a,b in LEG]),('右腿',[('right_'+a,b) for a,b in LEG])],
        eye_groups('A'),eye_groups('B')]
CAMERAS={'整机':'all','正面':'front','侧面':'side','头部':'head','颈部':'neck','双腿':'legs','双眼':'eyes','左眼':'eyeA','右眼':'eyeB'}

_LABELS = {
    '整机':'Full', '正面':'Front', '侧面':'Side', '头部':'Head', '颈部':'Neck',
    '双腿':'Legs', '双眼':'Eyes', '左眼':'Left eye', '右眼':'Right eye',
    '转睛与眼睑':'Gaze and eyelids', '水平转睛':'Gaze yaw', '垂直转睛':'Gaze pitch',
    '上睑闭合':'Upper lid', '下睑闭合':'Lower lid',
    '上眼周   ·   鼻侧 → 外侧':'Upper racks   ·   Inner → outer',
    '下眼周   ·   鼻侧 → 外侧':'Lower racks   ·   Inner → outer',
    '髋 · 偏航':'Hip yaw', '髋 · 横滚':'Hip roll', '髋 · 俯仰':'Hip pitch',
    '膝 · 俯仰':'Knee pitch', '踝 · 俯仰':'Ankle pitch',
    '头颈与嘴部':'Neck and beak', '颈 · 偏航':'Neck yaw', '颈 · 横滚':'Neck roll',
    '颈 · 俯仰':'Neck pitch', '下嘴开合':'Jaw opening', '左腿':'Left leg', '右腿':'Right leg',
    **{f'{bank}{i}    齿条 {i}':f'{bank}{i}    Rack {i}' for bank in 'UD' for i in range(1,7)},
}


def joint_titles():
    return {key:t(zh,_LABELS[zh]) for page in PAGES for _,items in page for key,zh in items}


class ViewTools(W.QFrame):
    """Keep both tool groups above the viewport, wrapping on narrow screens."""
    def __init__(self):
        super().__init__()
        self.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Fixed)
        self.bar=box(self,inset=(16,8,16,8))
        self.cameras=box(gap=4)
        self.display=box(gap=16)
        self.bar.addLayout(self.cameras)
        self.bar.addLayout(self.display)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.reflow()

    def reflow(self):
        margins=self.bar.contentsMargins()
        available=self.width()-margins.left()-margins.right()
        wrapped=self.cameras.minimumSize().width()+self.display.minimumSize().width()+16>available
        self.bar.setDirection(W.QBoxLayout.TopToBottom if wrapped else W.QBoxLayout.LeftToRight)
        self.bar.setSpacing(5 if wrapped else 16)

class AngleBar(W.QSlider):
    """Absolute-position dragging. The zero marker also works for asymmetric ranges."""
    def __init__(self,key):
        super().__init__(Qt.Horizontal)
        self.setObjectName('slider_'+key)
        a,b=LIMITS[key]
        self.setRange(round(a*100),round(b*100))
        self.setSingleStep(10)
        self.setPageStep(100)
        self.setValue(0)
        self.setMinimumSize(100,29)
        self.setCursor(Qt.PointingHandCursor)
        self.grabbed=False
        self.preview=None
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(key)
    def location(self,value):
        return 10+(self.width()-20)*(value-self.minimum())/(self.maximum()-self.minimum())
    def paintEvent(self,e):
        p=G.QPainter(self)
        p.setRenderHint(G.QPainter.Antialiasing)
        y=self.height()/2
        val=self.value() if self.preview is None else self.preview
        cx=self.location(val)
        zero=self.location(0)
        def stroke(x1,y1,x2,y2,color,w):
            pen=G.QPen(G.QColor(color),w,Qt.SolidLine,Qt.RoundCap)
            p.setPen(pen)
            p.drawLine(C.QPointF(x1,y1),C.QPointF(x2,y2))
        stroke(10,y,self.width()-10,y,'#c9d5de',4)
        stroke(zero,y-5,zero,y+5,'#8a9cab',1.5)
        if val:stroke(zero,y,cx,y,'#078378',4)
        pt=C.QPointF(cx,y)
        if self.underMouse() or self.hasFocus():
            p.setBrush(G.QColor(0,148,131,35));p.setPen(Qt.NoPen)
            p.drawEllipse(pt,11,11)
        p.setBrush(G.QColor('#078378' if self.grabbed else '#ffffff'))
        p.setPen(G.QPen(G.QColor('#078378' if val or self.hasFocus() else '#607787'),2.2))
        p.drawEllipse(pt,6.3,6.3)
        p.end()
    def set_at(self,e):
        f=(e.position().x()-10)/max(1,self.width()-20)
        self.setValue(round(self.minimum()+f*(self.maximum()-self.minimum())))
    def mousePressEvent(self,e):
        if e.button()==Qt.LeftButton:
            self.setFocus()
            self.grabbed=True
            self.setSliderDown(True)
            self.set_at(e)
            self.update()
    def mouseMoveEvent(self,e):
        if self.grabbed:self.set_at(e)
    def mouseReleaseEvent(self,e):
        if self.grabbed:
            self.set_at(e)
            self.grabbed=False
            self.setSliderDown(False)
            self.update()
    def wheelEvent(self,e):e.ignore()
    def enterEvent(self,e):self.update()
    def leaveEvent(self,e):self.update()

class Degrees(W.QDoubleSpinBox):
    def wheelEvent(self,e):e.ignore()

class Row(W.QFrame):
    def __init__(self,key,title,ui):
        super().__init__()
        self.key=key
        self.ui=ui
        self.setObjectName('row')
        self.setMinimumHeight(42)
        self.setMaximumHeight(65)
        self.setSizePolicy(W.QSizePolicy.Expanding,W.QSizePolicy.Expanding)
        layout=box(self,gap=6,inset=(10,1,6,1))
        caption=bind(label('','jointName'), title, _LABELS[title])
        caption.setFixedWidth(102)
        caption.setCursor(Qt.PointingHandCursor)
        layout.addWidget(caption)
        lo,hi=LIMITS[key]
        self.bar=AngleBar(key)
        layout.addWidget(self.bar,1)
        self.spin=Degrees()
        self.spin.setLineEdit(PreviewEdit())
        self.spin.installEventFilter(self)
        self.spin.setObjectName('degrees_'+key)
        self.spin.setButtonSymbols(W.QAbstractSpinBox.NoButtons)
        self.spin.setDecimals(2)
        self.spin.setSingleStep(.1)
        self.spin.setRange(lo,hi)
        self.spin.setValue(0.)
        self.spin.setSuffix('°')
        self.spin.setFixedSize(85,31)
        self.spin.setAlignment(Qt.AlignCenter)
        self.spin.setKeyboardTracking(False)
        bind(self.spin,key+' 角度',key+' angle','setAccessibleName')
        layout.addWidget(self.spin)
        self.zero=btn('↺',lambda:ui.zero_joint(key),name='zero')
        bind(self.zero,'此关节归零，联动时两侧一同归零',
             'Reset this joint and its linked partner.','setToolTip')
        bind(self.zero,'归零 '+key,'Reset '+key,'setAccessibleName')
        self.zero.setFixedSize(27,29)
        layout.addWidget(self.zero)
        bounds=f'{key}   ·   {lo:g}°  ~  {hi:g}°\n'
        bind(self, bounds+'点击名称选中，双击名称聚焦',
             bounds+'Click the name to select. Double-click to focus.','setToolTip')
        self.bar.valueChanged.connect(lambda i:ui.change(key,i/100))
        self.bar.sliderPressed.connect(lambda:ui.begin_drag(key))
        self.spin.valueChanged.connect(lambda x:ui.change(key,x))
    def eventFilter(self,obj,event):
        if event.type()==C.QEvent.FocusIn and obj is self.spin:
            self.ui.timeline.pause()
        return super().eventFilter(obj,event)

    def sync(self,x,preview=False):
        if preview:
            v=round(x*100)
            if v!=self.bar.preview:
                self.bar.preview=v
                self.bar.update()
                self.spin.lineEdit().show_number(f'{x:.2f}°')
                self.zero.setEnabled(abs(x)>1e-10)
            return
        if self.bar.preview is not None:
            self.bar.preview=None
            self.bar.update()
            self.spin.lineEdit().show_number(None)
        for ctrl,v in [(self.bar,round(x*100)),(self.spin,x)]:
            block=ctrl.blockSignals(True)
            ctrl.setValue(v)
            ctrl.blockSignals(block)
        self.zero.setEnabled(abs(x)>1e-10)
    def mark(self,on):
        self.setProperty('active',on)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()
    def mousePressEvent(self,e):
        self.ui.select(self.key)
    def mouseDoubleClickEvent(self,e):
        self.ui.select(self.key)
        self.ui.focus_joint()

class Inspector(W.QMainWindow):
    def __init__(self, library_path=None):
        super().__init__()
        bind(self,'Koda  |  MuJoCo  ·  装配检查 · 表情时间轴 · 46 自由度   —   Koda.xml',
             'Koda  |  MuJoCo  ·  Assembly Inspector · Expression Timeline · 46 DOF   —   Koda.xml',
             'setWindowTitle')
        self.setMinimumSize(1040,690)
        library_error=None
        try:
            self.library=PoseLibrary(library_path)
        except (OSError,ValueError) as exc:
            # Keep the inspector usable without writing over corrupt data.
            from types import SimpleNamespace
            self.library=SimpleNamespace(expressions=BUILTINS,frames=[])
            library_error=str(exc)
            log(library_error)
        self.view=v=View()
        self.timer=C.QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.next_frame)
        self.angles=dict.fromkeys(INPUT,0.)
        self.rows={}
        self.selected=None
        self.err=0.
        self.titles=joint_titles()
        assert set(self.titles)==set(INPUT)==set(MOTORS)
        main=panel('base')
        self.setCentralWidget(main)
        root=box(main,True)
        head=panel('head')
        h=box(head,gap=16,inset=(22,13,22,13))
        stamp=label('K','stamp')
        stamp.setAlignment(Qt.AlignCenter)
        stamp.setFixedSize(38,38)
        h.addWidget(stamp)
        h.addWidget(label('Koda','brand'))
        h.addWidget(bind(label('','pageTitle'),'装配检查','Assembly Inspector'))
        h.addSpacing(10)
        h.addWidget(label('Koda.xml    /    MuJoCo '+mj.__version__,'subtle'))
        h.addStretch()
        self.state=label('','state')
        h.addWidget(self.state)
        self.home=bind(btn('',self.reset,name='action'),'全部归零','Reset all')
        bind(self.home,'46 个输入恢复闭嘴初始姿态',
             'Reset all 46 inputs to the starting pose with the beak closed.','setToolTip')
        h.addWidget(self.home)
        self.languages=panel('languages')
        switcher=box(self.languages,gap=1,inset=(3,3,3,3))
        self.lang_buttons={}
        group=W.QButtonGroup(self.languages)
        for code,title,full in [('en','EN','English'),('zh','中文','简体中文')]:
            choice=btn(title,partial(self.set_language,code),full,'language')
            choice.setAccessibleName(full)
            choice.setCheckable(True)
            choice.setChecked(code==language())
            choice.setFixedSize(52,30)
            choice.setFocusPolicy(Qt.TabFocus)
            group.addButton(choice)
            self.lang_buttons[code]=choice
            switcher.addWidget(choice)
        h.addWidget(self.languages)
        root.addWidget(head)
        body=box(gap=1)
        root.addLayout(body,1)
        vp=panel('left')
        l=box(vp,True)
        body.addWidget(vp,1)
        self.tools=ViewTools()
        l.addWidget(self.tools)
        self.cams={}
        for text,k in CAMERAS.items():
            b=bind(btn('',partial(self.camera,k),name='camera'),text,_LABELS[text])
            b.setCheckable(True)
            b.setChecked(k=='all')
            self.cams[k]=b
            self.tools.cameras.addWidget(b)
        self.tools.cameras.addStretch()
        self.tools.display.addStretch()
        self.modes=tabs(['']*3,self.mode)
        for i,(zh,en) in enumerate([('外观','Solid'),('半透明','X-ray'),('内部','Inside')]):
            bind(self.modes.group.button(i),zh,en)
        self.modes.setMinimumWidth(216)
        self.modes.setSizePolicy(W.QSizePolicy.Fixed,W.QSizePolicy.Preferred)
        self.tools.display.addWidget(self.modes)
        self.hi=bind(Check(),'高亮活动件','Highlight parts')
        self.draw=bind(Check(),'显示转轴','Show axis')
        for option in (self.hi,self.draw):
            option.setCursor(Qt.PointingHandCursor)
            option.toggled.connect(self.overlay)
            self.tools.display.addWidget(option)
        self.container=W.QWidget.createWindowContainer(v)
        self.container.setMinimumSize(230,175)
        self.container.setFocusPolicy(Qt.StrongFocus)
        l.addWidget(self.container,1)
        v.cameraDragged.connect(self.clear_camera)
        self.timeline=Timeline(self)
        l.addWidget(self.timeline)
        right=panel('right')
        self.right=right
        self.right.setMinimumWidth(416)
        rail=box(right,True,0,(12,14,12,10))
        body.addWidget(right)
        self.nav=tabs(['']*3,self.switch,True)
        for i,(zh,en) in enumerate([('颈嘴与双腿    14','Body   14'),('左眼 A    16','Left eye A   16'),
                                    ('右眼 B    16','Right eye B   16')]):
            bind(self.nav.group.button(i),zh,en)
        bind(self.nav.group.button(0),'颈部、下嘴和双腿','Neck, beak and legs','setToolTip')
        rail.addWidget(self.nav)
        self.pairs=PairBar(self)
        rail.addWidget(self.pairs)
        self.stack=W.QStackedWidget()
        rail.addWidget(self.stack,1)
        self.groups=[]
        for page in PAGES:
            scroller=W.QScrollArea()
            scroller.setWidgetResizable(True)
            scroller.setFrameShape(W.QFrame.NoFrame)
            scroller.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            sheet=panel('sheet')
            sheet.setMinimumHeight(sum(42*len(items)+41 for _,items in page))
            stack=box(sheet,True)
            for name,items in page:
                names=[n for n,_ in items]
                section=box(gap=6,inset=(10,6,6,2))
                section.addWidget(bind(label('','section'),name,_LABELS[name]))
                section.addStretch()
                reset=bind(btn('',partial(self.group_reset,names),name='minor'),'组内归零','Reset group')
                section.addWidget(reset)
                self.groups.append(reset)
                stack.addLayout(section)
                for n,title in items:
                    row=Row(n,title,self)
                    self.rows[n]=row
                    row.sync(0.)
                    stack.addWidget(row,1)
            scroller.setWidget(sheet)
            self.stack.addWidget(scroller)
        self.examples=Expressions(self)
        self.expression=self.examples.combo
        rail.addWidget(self.examples)
        self.examples.hide()
        if library_error:
            self.timeline.setEnabled(False)
            C.QTimer.singleShot(0,lambda:W.QMessageBox.warning(self,t('表情库只读','Read-only expression library'),library_error))
        self.note=label('','hint')
        self.update_note()
        self.note.setAlignment(Qt.AlignCenter)
        self.note.setMinimumHeight(32)
        rail.addWidget(self.note)
        foot=panel('foot')
        line=box(foot,gap=18,inset=(20,12,20,12))
        self.info=label('','info')
        self.info.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Preferred)
        line.addWidget(self.info,1)
        self.status=label('','status')
        line.addWidget(self.status)
        root.addWidget(foot)
        self.shortcuts=[]
        for key,fn in [('F',self.focus_joint),('Home',partial(self.camera,'all')),('Ctrl+0',self.reset)]:
            s=G.QShortcut(G.QKeySequence(key),self)
            s.activated.connect(fn)
            self.shortcuts.append(s)
        self.refresh()
        self.setWindowIcon(icon())
        area=G.QGuiApplication.primaryScreen().availableGeometry()
        self.resize(min(2150,round(area.width()*.89)),min(1260,round(area.height()*.91)))
        self.move(area.center()-self.rect().center())

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'right'):
            self.right.setFixedWidth(max(418,min(628,round(self.width()*.305))))
            self.findChild(W.QLabel,'subtle').setVisible(self.width()>1220)

    def camera(self,name):
        for k,b in self.cams.items():b.setChecked(k==name)
        self.view.preset(name)
    def clear_camera(self):
        for b in self.cams.values():b.setChecked(False)

    def focus_joint(self):
        if not self.selected:return
        if len(self.selected)==4 and self.selected[0] in 'AB':
            self.mode(2)
            self.hi.setChecked(True)
        elif self.selected.startswith('neck_') or '_Blink_' in self.selected:
            if self.view.mode==0:self.mode(1)
        self.camera('focus')

    def set_language(self,code):
        if code==language():
            return
        app=W.QApplication.instance()
        configure(app,code,remember=True)
        for window in app.topLevelWidgets():
            if isinstance(window,Inspector):
                window.retranslate()

    def retranslate(self):
        self.lang_buttons[language()].setChecked(True)
        self.titles=joint_titles()
        apply_bindings(self)
        self.update_note()
        self.pairs.retranslate()
        self.examples.retranslate()
        self.timeline.retranslate()
        self.refresh()
        self.tools.reflow()
        self.view.requestUpdate()

    def update_note(self):
        self.note.setText(
            t('选择「眨眼」预览一次，自动避让后恢复当前姿态。',
              'Blink shifts the gaze down, then restores the pose.')
            if self.stack.currentIndex() else
            t('角度单位为度。下嘴限位 0–15°，其余为检查范围。',
              'Jaw limit 0–15°. Other ranges are for inspection.'))

    def switch(self,i):
        self.stack.setCurrentIndex(i)
        self.examples.setVisible(i!=0)
        self.update_note()

    def mode(self,i):
        self.modes.group.button(i).setChecked(True)
        self.view.mode=i
        self.view.decor()

    def overlay(self):
        self.view.highlight=self.hi.isChecked()
        self.view.axis=self.draw.isChecked()
        self.view.decor()

    def select(self,key):
        if key==self.selected:return
        if self.selected:self.rows[self.selected].mark(False)
        self.selected=key
        if key:self.rows[key].mark(True)
        self.view.selected=key
        self.view.decor()
        self.refresh()

    def refresh(self):
        n=self.selected
        self.pairs.refresh()
        self.examples.sync()
        edits=sum(abs(a)>1e-9 for a in self.angles.values())
        self.state.setText(t(f'已调整  {edits} / 46', f'Adjusted  {edits} / 46') if edits
                           else t('初始姿态   ·   46 自由度','Home pose   ·   46 DOF'))
        if n:
            lo,hi=LIMITS[n]
            entry=MOTORS[n]
            a=float(np.degrees(self.view.d.joint(entry['driven_hinge']).qpos[0]))
            s=int(entry['motor_angle_per_driven_hinge'])
            motor=entry['motor'].split('/')[-1]
            desc=f'{n}     ·     {lo:g}° 至 {hi:g}°     |     {motor}     ·     局部 {entry["motor_local_axis"]}  {a*s:+.2f}°'
            desc=t(desc,f'{n}     ·     {lo:g}° to {hi:g}°     |     {motor}     ·     Local {entry["motor_local_axis"]}  {a*s:+.2f}°')
            self.info.setToolTip(desc)
            self.info.setText(desc)
        else:
            self.info.setText(t('拖动滑块或输入角度    ·    双击关节名称聚焦    ·    Home 回到整机视角',
                                'Drag a slider or enter an angle    ·    Double-click a joint to focus    ·    Home for full view'))
            self.info.setToolTip(self.info.text())
        s=self.view.skin
        invalid=t('、',', ').join(side for side,valid in zip('AB',s.state['valid']) if not valid)
        if 'G10_pair' in s.risks:
            status=t('两眼眼白有干涉风险，请减小内转角度','Sclera overlap risk. Reduce inward gaze.')
        elif s.risks:
            status=t('眼白与眼睑支架有干涉风险，请减小闭合角度或调整视线',
                     'Lid clearance risk. Open the lids or adjust gaze.')
        elif invalid:
            status=t(f'{invalid} 眼齿条接触或皮肤折叠，请调整',f'Eye {invalid} · Rack contact or skin folding')
        else:
            status=t('闭环正常   /   眼周 24 点联动','Linkages OK   /   24 eye anchors')
        self.status.setText('●   '+status)
        self.status.setStyleSheet('color:#b64c10' if not s.valid else '')
        tip=[t(f'24 对齿轮、4 组四连杆  ·  残差 {self.err:.2e}',
               f'24 gear pairs, 4 four-bar linkages  ·  Residual {self.err:.2e}'),
             t('眼白与支架的保守余量，已扣 0.30 mm',
               'Sclera clearance after a 0.30 mm allowance')]
        tip.extend(f'{k}    {v:.2f} mm' for k,v in s.margins.items())
        error=np.max(s.state['anchor_error_mm'])
        strain=np.max(s.state['strain'])
        tip.append(t(f'固定点最大偏差 {error:.3g} mm',f'Max. anchor error {error:.3g} mm'))
        tip.append(t(f'弹性网格最大工程应变 {strain:.0%}',f'Peak skin strain {strain:.0%}'))
        tip.append(t('材料参数待实物标定。风险姿态不宜直接作为训练目标。',
                     'Material calibration pending. Avoid flagged poses as training targets.'))
        self.status.setToolTip('\n'.join(tip))

    def apply(self,changes,dt=None):
        if dt is None:
            self.timer.stop()
            self.timeline.interrupt()
        candidate={**self.angles,**changes}
        try:self.err=set_angles(self.view.m,self.view.d,candidate)
        except ValueError as exc:
            log(str(exc))
            for n in changes:self.rows[n].sync(self.angles[n])
            self.status.setText(t('超出可解范围，保持前一姿态','Outside solver range. Previous pose retained.'))
            return False
        self.view.skin.apply(self.view.d,dt=dt)
        self.angles=candidate
        for n in changes:
            self.rows[n].sync(candidate[n], self.timeline.previewing())
        self.view.requestUpdate()
        self.refresh()
        return True

    def begin_drag(self,key):
        self.timer.stop()
        self.timeline.interrupt()
        self.select(key)

    def change(self,key,value):
        self.select(key)
        self.apply(linked_angles(key,float(value),self.pairs.mode))
    def zero_joint(self,key):
        self.select(key)
        self.group_reset([key])
    def group_reset(self,names):
        targets=dict.fromkeys(names,0.)
        if self.pairs.mode!='off':
            targets.update({PAIRS[n][0]:0. for n in names if n in PAIRS})
        self.apply(targets)
    def reset(self):
        self.select(None)
        self.apply(dict.fromkeys(INPUT,0.))
        self.examples.select_home()
    def apply_preset(self):
        target=self.library.expressions.get(self.examples.current_name())
        if target:
            # A library selection is an exact pose. Static apply also interrupts playback.
            self.apply(eye_pose(target))

    def finish_motion(self):
        self.timeline.pause()
        if self.timer.isActive():
            self.apply(self.preset_target)

    def animate(self,target):
        self.timeline.interrupt()
        self.timer.stop()
        self.preset_target=target.copy()
        self.motion=ramp(self.angles.copy(),target)
        self.timer.start(9)

    def next_frame(self):
        frame=next(self.motion,None)
        if frame is None:
            self.timer.stop()
            self.apply({})
        else:
            self.apply(frame,dt=1/120)
    def closeEvent(self,event):
        self.timeline.pause()
        self.timer.stop()
        self.view.shutting_down=True
        self.view.release()
        log('Inspector closed')
        super().closeEvent(event)

def icon():
    pix=G.QPixmap(96,96)
    pix.fill(Qt.transparent)
    p=G.QPainter(pix)
    p.setRenderHint(G.QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(G.QColor('#ffcf38'))
    p.drawRoundedRect(C.QRectF(0,0,96,96),22,22)
    p.setPen(G.QColor('#142337'))
    p.setFont(G.QFont('Segoe UI',42,G.QFont.Black))
    p.drawText(pix.rect(),Qt.AlignCenter,'K')
    p.end()
    return G.QIcon(pix)

CSS="""
QWidget {color:#263b50;font-family:"Microsoft YaHei UI","Segoe UI"; font-size:14px;}
QFrame#base {background:#d6dee5;}
QFrame#head {background:#142536;}
QLabel#stamp {font:900 25px "Segoe UI"; background:#ffcf38; color:#142536; border-radius:10px;}
QLabel#brand {font:700 24px "Segoe UI"; color:white;}
QLabel#pageTitle {font-size:18px; font-weight:600;color:white;}
QLabel#subtle {color:#a5b7c9;font:14px "Segoe UI";}
QLabel#state {color:#cee4e7;font-size:14px;}
QFrame#foot {background:#f5f8fa;border-top:1px solid #dbe2e8;}
QLabel#status {color:#087766;font-weight:600;font-size:13px;}
QLabel#info {color:#36536a;font-size:13px;}
QLabel#hint {color:#617489;font-size:13px;}
QFrame#left {background:#f8fafc;}
QFrame#right,QFrame#sheet,QScrollArea {background:white;border:0;}
QPushButton {color:#41596b;background:transparent;border:0;font-size:14px;border-radius:6px;padding:5px 9px;}
QPushButton:hover {background:#e3edf2;color:#073e50;}
QPushButton:pressed {background:#d1e5e9;}
QPushButton#action {font-weight:600;padding:9px 18px;}
QPushButton#action {background:#ffcf38;color:#152636;}
QPushButton#action:hover {background:#ffe083;}
QFrame#languages {background:#293f52;border:1px solid #405466;border-radius:8px;}
QPushButton#language {padding:0;border-radius:5px;color:#d1dee6;font-weight:600;font-size:13px;}
QPushButton#language:hover {background:#42596f;color:white;}
QPushButton#language:checked {background:#f5fafc;color:#006e64;}
QPushButton#language:focus {border:1px solid #ffcd30;}
QPushButton#camera {padding:7px 9px;}
QPushButton#camera:checked {background:#d9eeeb;color:#056d62;font-weight:600;}
QFrame#nav,QFrame#segment {border-radius:9px;background:#edf2f6;}
QPushButton#tab {color:#52687a;padding:3px 4px;font-weight:600;}
QPushButton#tab:checked {background:#fff;color:#007a70;border:1px solid #dbe5e9;}
QLabel#section {font-size:15px; font-weight:700;color:#193548;}
QPushButton#minor {color:#597589;font-size:13px;}
QFrame#row {border-radius:6px;border:1px solid transparent; background:white;}
QFrame#row:hover {background:#f1f6f8;}
QFrame#row[active="true"] {background:#e6f7f4;border:1px solid #cdeee8;}
QLabel#jointName {font-size:14px;color:#354b5b;}
QDoubleSpinBox {font:15px "Consolas";padding:2px 3px; border-radius:5px; border:1px solid #dfe7ec; background:#f8fafc; color:#1d3448;selection-background-color:#087e72;}
QDoubleSpinBox:focus {border:1px solid #078378;background:white;}
QPushButton#zero {font:20px "Segoe UI Symbol";color:#0b7d73;padding:0;}
QPushButton#zero:disabled {color:#bdcad3;}
QCheckBox {spacing:7px;font-size:14px;}
QCheckBox::indicator {width:15px;height:15px;border:1px solid #a7b7c4;border-radius:4px;background:white;}
QCheckBox::indicator:checked {background:#098679;border:1px solid #098679;}
QComboBox {border:1px solid #d3dee5;border-radius:6px;background:white;padding:5px 10px;min-width:62px;}
QComboBox QAbstractItemView {background:white;color:#183043;selection-background-color:#e3f6f2;selection-color:#06756b;}
QScrollBar:vertical {width:8px;background:transparent;}
QScrollBar::handle:vertical {background:#cbd6dd;min-height:28px;border-radius:4px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QToolTip {background:#172d40; color:white; border:0; padding:6px;}
"""

def app_instance(lang=None):
    C.QCoreApplication.setAttribute(Qt.AA_UseDesktopOpenGL)
    surface()
    app=W.QApplication(sys.argv)
    configure(app,lang)
    app.setStyle('Fusion')
    pal=app.palette()
    for role,color in [(G.QPalette.Window,'#ffffff'),(G.QPalette.WindowText,'#152737'),
                       (G.QPalette.Text,'#162836'),(G.QPalette.Base,'#ffffff'),
                       (G.QPalette.Button,'#ffffff'),(G.QPalette.ButtonText,'#152737'),
                       (G.QPalette.Highlight,'#087c70'),(G.QPalette.HighlightedText,'#ffffff')]:
        pal.setColor(role,G.QColor(color))
    app.setPalette(pal)
    app.setStyleSheet(CSS+EDITOR_CSS)
    return app

def main():
    sys.excepthook=failure
    app=app_instance()
    ui=Inspector()
    ui.show()
    if '--eyes' in sys.argv:
        ui.nav.group.button(1).click()
        ui.camera('eyes')
    ui.raise_()
    ui.activateWindow()
    C.QTimer.singleShot(0,ui.view.show_controls_once)
    def started():
        log(f'PID {os.getpid()} | {sys.executable} | MuJoCo {mj.__version__} | {BASE / "Koda.xml"} | '
            f'GL {ui.view.isValid()} | frames {ui.view.frames} | rows {len(ui.rows)} | view {ui.view.camtype} | expressions {len(ui.library.expressions)} | blinks {len(ui.timeline.blinks)} | frames saved {len(ui.library.frames)} | residual {ui.err:.3g}')
    C.QTimer.singleShot(1300,started)
    return app.exec()

if __name__=='__main__':sys.exit(main())

