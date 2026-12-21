"""Check live language changes in the inspector with a disposable library and settings."""
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from PySide6.QtTest import QTest
from inspect_koda import BASE, Inspector, app_instance, C, W, Qt, G, mj
from koda_i18n import configure, language, SETTINGS_KEY
from blink_motion import CLOSED


def check_header(w):
    assert w.windowTitle() == 'KODA | MuJoCo — Koda.xml', w.windowTitle()
    head = w.findChild(W.QFrame, 'head')
    assert head.findChild(W.QLabel, 'pageTitle') is None
    assert head.findChild(W.QLabel, 'state') is None
    stamp = head.findChild(W.QLabel, 'stamp')
    assert stamp.isVisible() and not stamp.text() and not stamp.pixmap().isNull()
    assert stamp.pixmap().toImage() == w.windowIcon().pixmap(256, 256).toImage()
    for size in (16, 24, 38):
        bitmap = w.windowIcon().pixmap(C.QSize(size, size), 1.).toImage()
        assert bitmap.width() == bitmap.height() == size
        assert bitmap.pixelColor(0, 0).alpha() < 10
        assert bitmap.pixelColor(size//2, size//2).value() < 30
        assert bitmap.pixelColor(size//5, size//4).red() > 220
    brand = head.findChild(W.QLabel, 'brand')
    assert brand.isVisible() and brand.text() == 'KODA'
    assert brand.fontInfo().family() == 'Lilita One', brand.fontInfo().family()
    assert brand.width() >= brand.sizeHint().width()
    info = head.findChild(W.QLabel, 'subtle')
    assert ' '.join(info.text().split()) == f'Koda.xml / MuJoCo {mj.__version__}'
    assert info.isVisible() and info.width() >= info.sizeHint().width()
    assert brand.geometry().right() < info.x()
    assert info.geometry().right() < w.home.x()


def check_english(w):
    # This fixture contains only stock expressions. The language chooser shows both names.
    han = re.compile(r'[\u3400-\u9fff]')
    bad = []
    for obj in [w, *w.findChildren(W.QWidget), *w.findChildren(G.QAction)]:
        if obj in w.lang_buttons.values():
            continue
        values = [obj.toolTip()]
        if isinstance(obj, (W.QLabel, W.QAbstractButton, G.QAction)):
            values.append(obj.text())
        if isinstance(obj, W.QWidget):
            values.extend([obj.windowTitle(), obj.accessibleName(), obj.statusTip()])
        if isinstance(obj, W.QComboBox):
            values.extend(obj.itemText(i) for i in range(obj.count()))
        bad.extend((obj.objectName(), item) for item in values if han.search(item))
    assert not bad, bad


def test(folder):
    app = app_instance('en')
    ini = str(folder/'settings.ini')
    app._koda_settings = C.QSettings(ini, C.QSettings.IniFormat)
    configure(app)
    assert language() == 'en'
    errors = []
    def fail(*info):
        errors.append(str(info[1]))
        sys.__excepthook__(*info)
    sys.excepthook = fail
    path = folder/'poses.json'
    w = Inspector(library_path=path)
    w.setAttribute(Qt.WA_ShowWithoutActivating)
    w.setWindowOpacity(.01)
    w.resize(1480, 960)
    w.show()
    QTest.qWait(380)
    try:
        assert w.view.isValid() and w.view.frames
        check_header(w)
        assert w.home.text() == 'Reset all' and w.lang_buttons['en'].isChecked()
        w.nav.group.button(1).click()
        w.camera('eyes')
        t, e = w.timeline, w.examples
        t.insert('中位', 0)
        t.insert('好奇', 1700)
        t.insert('生气', 3700)
        t.set_blinks([{'start_ms': 800, 'duration_ms': 200}], 800)
        t.scrub(900)
        assert all(w.angles[k] == v for k, v in CLOSED.items())
        t.scrub(1700)
        assert e.current_name() == '好奇' and e.combo.currentText() == 'Curious'
        w.pairs.mirror.click()
        w.change('A_Gaze_Yaw', 6.)
        assert e.dirty
        stored = path.read_bytes()

        def switch(code):
            before = (w.angles.copy(), t.cursor, e.current_name(), e.dirty, w.pairs.mode,
                      w.view.camtype, w.selected, t.timer.isActive(), w.stack.currentIndex())
            w.lang_buttons[code].click()
            assert language() == code and w.lang_buttons[code].isChecked()
            assert C.QSettings(ini, C.QSettings.IniFormat).value(SETTINGS_KEY) == code
            assert (w.angles, t.cursor, e.current_name(), e.dirty, w.pairs.mode,
                    w.view.camtype, w.selected, t.timer.isActive(), w.stack.currentIndex()) == before
            assert path.read_bytes() == stored
            assert not errors, errors

        def snapshot(size):
            if '--snapshots' in sys.argv:
                for key, widget in [('timeline', t), ('panel', w.right), ('tools', w.tools),
                                    ('header', w.findChild(W.QFrame, 'head'))]:
                    widget.grab().scaledToWidth(widget.width(), Qt.SmoothTransformation).save(
                        str(BASE/'checks'/f'language_{language()}_{size}_{key}.png'))

        for width, height in [(1040, 690), (1480, 960), (2140, 1250)]:
            w.resize(width, height)
            QTest.qWait(75)
            check_header(w)
            check_english(w)
            snapshot(width)
            switch('zh')
            QTest.qWait(75)
            check_header(w)
            assert w.home.text() == '全部归零' and e.combo.currentText() == '好奇'
            assert t.blink_tile.text() == '眨眼' and '未保存' in e.help.text()
            assert not any(b.text() in ('闭眼避让', '联动示例') for b in w.findChildren(W.QAbstractButton))
            switch('en')
            QTest.qWait(75)
            check_header(w)
            assert e.combo.currentText() == 'Curious' and t.blink_tile.text() == 'Blink'
            assert 'Unsaved' in e.help.text()
            assert any(item[2] == 'Curious' for item in t.track.labels)
            check_english(w)

        # Exercise a language change at peak closure, then verify exact recovery.
        start = w.angles.copy()
        e.combo.setCurrentIndex(e.blink_index)
        assert t.blink_preview is not None
        closed = False
        for _ in range(10):
            t.last -= .06
            t.tick()
            if not closed and all(w.angles[k] == v for k, v in CLOSED.items()):
                closed = True
                switch('zh')
                switch('en')
        assert closed and not t.timer.isActive() and w.angles == start
        t.scrub(800)
        t.play.click()
        assert t.timer.isActive()
        switch('zh')
        assert '暂停' in t.play.text()
        switch('en')
        assert 'Pause' in t.play.text()
        for _ in range(2):
            t.last -= .06
            t.tick()
        assert all(w.angles[k] == v for k, v in CLOSED.items())
        t.pause()
        assert path.read_bytes() == stored and not errors
        w.home.click()
        w.change('A_Blink_Upper', 30.)
        assert w.view.skin.risks and 'clearance' in w.status.text()
        switch('zh')
        assert '干涉' in w.status.text() and '闭眼避让' not in w.status.text()
        configure(app, 'en')
        configure(app)
        assert language() == 'zh'
        switch('en')
        w.library.save_expression('我的表情', w.angles)
        e.reload('我的表情')
        stored = path.read_bytes()
        switch('zh')
        switch('en')
        assert e.current_name() == e.combo.currentText() == '我的表情'
        assert not errors, errors
        print('PASS: slim header, EN default, live EN/zh, preferences, edits, keyframe links, playback, '
              'blink clearance and recovery, risk status, custom names.')
    finally:
        w.close()
        app.processEvents()


if __name__ == '__main__':
    with TemporaryDirectory() as tmp:
        test(Path(tmp))
