"""Presentation language for the inspector. Keep storage keys and joint IDs unchanged.

Qt is imported only for the GUI so headless users of pose_library remain lightweight.
"""
import re

_language = 'en'
SETTINGS_KEY = 'ui/language'


def t(zh, en):
    return zh if _language == 'zh' else en


def language():
    return _language


def configure(app, code=None, *, remember=False):
    """Select the process language and translate Qt's built-in dialogs and menus."""
    from PySide6 import QtCore as C
    global _language
    if not hasattr(app, '_koda_settings'):
        app._koda_settings = C.QSettings('KodaDuck', 'KodaInspector')
        app._koda_translator = C.QTranslator(app)
        folder = C.QLibraryInfo.path(C.QLibraryInfo.TranslationsPath)
        app._koda_translator.load('qtbase_zh_CN', folder)
    if code is None:
        code = app._koda_settings.value(SETTINGS_KEY, 'en')
    _language = 'zh' if code == 'zh' else 'en'
    translator = app._koda_translator
    if getattr(app, '_koda_language', None) != _language:
        if _language == 'zh':
            app.installTranslator(translator)
        elif getattr(app, '_koda_language', None) == 'zh':
            app.removeTranslator(translator)
        app._koda_language = _language
    if remember:
        app._koda_settings.setValue(SETTINGS_KEY, _language)
        app._koda_settings.sync()


def bind(widget, zh, en, method='setText'):
    """Attach a text pair to a Qt setter for the lifetime of its widget or action."""
    bindings = widget.property('_koda_strings') or {}
    bindings[method] = (zh, en)
    widget.setProperty('_koda_strings', bindings)
    getattr(widget, method)(t(zh, en))
    return widget


def apply_bindings(root):
    from PySide6.QtCore import QObject
    for obj in [root, *root.findChildren(QObject)]:
        for method, pair in (obj.property('_koda_strings') or {}).items():
            getattr(obj, method)(t(*pair))


# Stock expressions, automatic key names, and demo timelines supplied with the project.
# Free-form names not in this list are displayed exactly as entered.
_NAMES = {
    '中位': 'Neutral', '生气': 'Angry', '俏皮': 'Playful', '好奇': 'Curious',
    '恳求': 'Pleading', '弯月': 'Crescent', '微笑': 'Smile', '眨眼': 'Blink',
    '起始姿态': 'Start pose', '当前姿态': 'Current pose',
    '01_咦，叫我吗': '01_Did you call me?', '02_哼，逗你的': '02_Just teasing',
    '03_我才没睡': '03_I was awake', 'V2_01_发现小秘密': 'V2_01_A little secret',
    'V2_02_这就哄好了': 'V2_02_All better', 'V2_03_再来一口': 'V2_03_One more bite',
    '静候': 'Wait', '走神': 'Drift', '闻声': 'Listen', '盯住': 'Focus',
    '是你吗': 'You?', '细看': 'Look closer', '迟疑': 'Hesitate', '又响了': 'Again?',
    '看左边': 'Look left', '真的': 'Really?', '是我呀': 'Me?', '会意': 'Got it',
    '忍不住': 'Hold in', '笑弯眼': 'Grin', '抬眼': 'Look up', '看你': 'Eye contact',
    '余韵': 'Settle', '正经': 'Serious', '察觉': 'Notice', '挑眉': 'Brow raise',
    '不许笑': 'No laughs', '哼': 'Hmph', '不理你': 'Look away', '偷看': 'Peek',
    '被发现': 'Caught', '憋笑': 'Smirk', '凑近': 'Lean in', '预备': 'Ready',
    '单眼眨': 'Wink', '得意': 'Proud', '笑出声': 'Laugh', '吸气': 'Inhale',
    '又笑': 'Giggle', '收声': 'Quiet', '和好': 'Make up', '抿笑': 'Soft smile',
    '收心': 'Refocus', '值班': 'On duty', '瞟一眼': 'Glance', '发沉': 'Drowsy',
    '打盹': 'Doze', '撑住': 'Stay alert', '眼皮沉': 'Heavy lids', '哈欠': 'Yawn',
    '呼气': 'Exhale', '合嘴': 'Close beak', '点瞌睡': 'Nod off', '睡着了': 'Asleep',
    '惊醒': 'Wake up', '弹起': 'Jolt', '定住': 'Freeze', '谁看见了': 'Anyone?',
    '往右看': 'Look right', '扫视': 'Scan', '往左看': 'Look left', '心虚': 'Sheepish',
    '装乖': 'Innocent', '坐好': 'Sit up', '看右边': 'Look right', '跟上': 'Follow',
    '往左': 'Left', '跑哪了': 'Where?', '对视': 'Eye contact', '悄悄看': 'Peek',
    '睁眼': 'Open eyes', '听见': 'Listen', '抿嘴': 'Purse', '移开视线': 'Look away',
    '真': 'Real', '停顿': 'Pause', '的呀': 'Really?', '等回答': 'Wait',
    '笑眯眼': 'Squint', '换气': 'Breathe', '再笑': 'Giggle', '睁开': 'Open eyes',
    '收尾': 'Finish', '有动静': 'Notice', '盯紧': 'Focus', '跟着抬眼': 'Track up',
    '张嘴': 'Open beak', '接住': 'Catch', '咬一口': 'Bite', '再嚼': 'Chew',
    '咽下': 'Swallow', '回味': 'Savor', '还有吗': 'More?', '抬眼看你': 'Look up',
    '可以吗': 'Please?', '轻点头': 'Nod',
}


def display_name(raw_name):
    if _language == 'zh' or not raw_name:
        return raw_name
    if raw_name in _NAMES:
        return _NAMES[raw_name]
    if re.fullmatch(r'姿态 [0-9]+', raw_name):
        return 'Pose ' + raw_name[3:]
    return raw_name
